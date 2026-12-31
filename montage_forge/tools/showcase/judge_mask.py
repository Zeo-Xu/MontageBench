#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, collections, copy, fnmatch, json, os, sys, time

VERSION = "judge_mask/1.0"
SCHEMA = "judge_mask/v1"
MASK_REL = os.path.join("logs", "showcase", "judge_mask.json")
SDIRS = ("oracle_generation", "oracle_generation_probe")
ID_KEYS = ("title", "name", "label", "id", "key", "text")


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _tc(app): return _load(os.path.join(app, "tier_config.json"), {}) or {}


def showcase_ledger(app):
    raw = _load(os.path.join(app, "tasks", "ledger.json"), []) or []
    L = raw["tasks"] if isinstance(raw, dict) else raw
    return [t for t in L if isinstance(t, dict) and t.get("src") == "showcase"]


def fclass(tc, root):
    fc = (tc or {}).get("field_class") or {}
    if root in fc: return fc[root]
    for k, v in fc.items():
        if any(ch in k for ch in "*?[") and fnmatch.fnmatchcase(root, k): return v
    return None


def selfcheck(app, tasks, tc=None, sdirs=SDIRS):
    import judge_selfcheck as JS
    app = os.path.abspath(app); tc = tc if tc is not None else _tc(app)
    r = JS.scan(app, list(tasks), list(sdirs), None, tc)
    items = [dict(i) for i in r["items"]]
    seen = {(i["task"], i["test"], i["kind"], i["idx"]) for i in items}
    for t in tasks:
        if t.get("nonscoring"): continue
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("void", "setup"): continue
            for xi, x in enumerate(tt.get("logic") or []):
                root = str(x.get("path") or "").split("/")[0]
                if not root or fclass(tc, root) not in ("presentation", "aux"): continue
                k = (t["id"], tt["id"], "logic", xi)
                if k in seen:
                    for i in items:
                        if (i["task"], i["test"], i["kind"], i["idx"]) == k and "presentation_field" not in i["why"]: i["why"] = sorted(set(i["why"]) | {"presentation_field"})
                    continue
                items.append({"task": t["id"], "test": tt["id"], "kind": "logic", "idx": xi, "path": x.get("path"), "op": x.get("op"),
                              "at": int(x.get("at", 0)), "why": ["presentation_field"], "value": J(x.get("value"))[:80], "observed": None, "states": None})
    overridden = list(r.get("overridden") or [])
    try:
        import review_override as RO
        SCO = RO.load_selfcheck(app)
        if SCO:
            tby = {t.get("id"): t for t in tasks}; keep = []
            for i in items:
                left, used = RO.selfcheck_resolve(app, tby.get(i["task"]) or {}, i, SCO) if i["task"] in SCO else (i["why"], [])
                if used:
                    ov = dict(i, overridden_why=sorted(set(i.get("overridden_why") or []) | (set(i["why"]) - set(left))),
                              override=(i.get("override") or []) + [{k: e.get(k) for k in ("decision", "reason", "by", "ts", "evidence", "attest")} for e in used])
                    if not left: overridden.append(ov); continue
                    i = dict(ov, why=sorted(set(left)))
                keep.append(i)
            items = keep
    except Exception:
        pass
    for i in items: i["reason"] = reason_of(i, tc)
    by = collections.defaultdict(list)
    for i in items: by[i["task"]].append(i)
    summ = {"assertions": r["stats"].get("assertions", 0), "tests": r["stats"].get("tests", 0), "items": len(items),
            "by_reason": dict(collections.Counter(i["reason"] for i in items)), "by_why": dict(collections.Counter(w for i in items for w in i["why"])),
            "tasks_with_issue": len(by), "tasks_without_states": len(r["no_states"]), "overridden": len(overridden)}
    return {"items": items, "by_task": dict(by), "summary": summ, "no_states": r["no_states"], "overridden": overridden}


def reason_of(i, tc):
    w = set(i.get("why") or [])
    root = str(i.get("path") or "").split("/")[0]
    if i.get("kind") == "logic" and ("presentation_field" in w or fclass(tc, root) in ("presentation", "aux")): return "presentation"
    if "nv" in w: return "nv"
    if "big_struct" in w: return "big_struct"
    return "other"


def item_key(i): return (i["task"], i["test"], i.get("kind", "logic"), int(i["idx"]))


def enforced(app, tc=None):
    tc = tc if tc is not None else _tc(app)
    m = ((tc or {}).get("showcase") or {}).get("judge_selfcheck")
    if m in ("enforce", "report"): return m == "enforce", "tier_config.showcase.judge_selfcheck=%s" % m
    return True, "enforce"


def load_mask(app, path=None):
    m = _load(path or os.path.join(app, MASK_REL))
    return m if isinstance(m, dict) and m.get("mask") is not None else None


def masked(item, mask_index):
    e = mask_index.get((item["task"], item["test"], int(item["idx"])))
    if item.get("kind", "logic") != "logic" or not e: return False
    return e.get("path") == item.get("path") and e.get("op") == item.get("op") and int(e.get("at", -1)) == int(item.get("at", -2)) and e.get("action") in ("skip", "split")


def mask_index(mask):
    return {(e["task"], e["test"], int(e["idx"])): e for e in (mask or {}).get("mask") or []}


def issues_text(items, mask=None):
    mi = mask_index(mask) if mask else {}
    out = []
    for i in items:
        if mi and masked(i, mi): continue
        hint = {"presentation": "断言落在 presentation / aux 字段(不计分;改断言处理结果字段)",
                "nv": "断言字段在该步快照 _nv(屏上看不见;换可见的结果字段或调整断言步)",
                "big_struct": "≥%s 项的整值 eq(held-out 拆分:只断言本题动过的项 / 子键)" % "8",
                "other": "held-out 同口径不合格 %s" % ",".join(i.get("why") or [])}[i["reason"]]
        out.append("%s/%s %s[%d] %s %s@%s:%s" % (i["task"], i["test"], i.get("kind", "logic"), int(i["idx"]), i.get("path"), i.get("op"), i.get("at"), hint))
    return out


def _id_key(tc, root, lists):
    cfgk = (((tc or {}).get("showcase") or {}).get("judge_mask") or {}).get("item_keys") or {}
    if cfgk.get(root): return cfgk[root]
    dicts = [c for L in lists for c in (L or []) if isinstance(c, dict)]
    if not dicts: return None
    for k in ID_KEYS:
        if all(k in c for c in dicts): return k
    return None


def _keyed(items, idk):
    seen = collections.Counter(); out = {}
    for k, c in enumerate(items or []):
        if not isinstance(c, dict): continue
        t = c.get(idk); n = seen[J(t)]; seen[J(t)] += 1; out[(J(t), n)] = (k, c)
    return out


def _diff_items(cur, init, idk):
    C, I = _keyed(cur, idk), _keyed(init, idk); ch = {}
    for key, (k, c) in C.items():
        if key not in I: ch[key] = None; continue
        c0 = I[key][1]; d = {s for s in set(c) | set(c0) if J(c.get(s)) != J(c0.get(s))}
        if d: ch[key] = d
    return ch, {key for key in I if key not in C}


def split_objlist(root, exp, init, mids, idk, absent_list):
    touched = {}; gone = set(); len_moved = len(exp or []) != len(init or [])
    for cur in list(mids) + [exp]:
        ch, rm = _diff_items(cur, init, idk); gone |= rm; len_moved |= len(cur or []) != len(init or [])
        for key, d in ch.items():
            if d is None or touched.get(key, set()) is None: touched[key] = None
            else: touched[key] = touched.get(key, set()) | d
    E = _keyed(exp, idk); I = _keyed(init, idk); out = []; moved = []
    for key in sorted(set(touched) | gone, key=lambda z: (E.get(z, (10 ** 6,))[0], str(z))):
        name = json.loads(key[0])
        if key in E:
            k, c = E[key]
            if key not in I:
                out.append({"kind": "value", "path": "%s/%d/%s" % (root, k, idk), "op": "eq", "value": c.get(idk), "_pin": True})
                out += [{"kind": "value", "path": "%s/%d/%s" % (root, k, x), "op": "eq", "value": c.get(x)} for x in sorted(c) if x != idk]
                moved.append("新项 %s" % name); continue
            subs = sorted(touched.get(key) or set())
            if not subs: continue
            out.append({"kind": "value", "path": "%s/%d/%s" % (root, k, idk), "op": "eq", "value": c.get(idk), "_pin": idk not in subs})
            out += [{"kind": "value", "path": "%s/%d/%s" % (root, k, x), "op": "eq", "value": c.get(x)} for x in subs if x != idk]
            moved.append("%s:%s" % (name, ",".join(subs)))
        elif absent_list and not any(json.loads(t) == name for t, _ in E):
            out.append({"kind": "value", "path": absent_list, "op": "not_contains", "value": name}); moved.append("不在 %s" % name)
    if len_moved: out.append({"kind": "value", "path": root, "op": "len_eq", "value": len(exp or [])})
    return out, moved


def split_scalars(root, exp, init, mids):
    out = []; moved = []; ci = collections.Counter(J(x) for x in init); touched = set(); len_moved = False; order_k = set()
    for cur in list(mids) + [exp]:
        cc = collections.Counter(J(x) for x in cur); len_moved |= len(cur) != len(init)
        touched |= {n for n in set(cc) | set(ci) if cc.get(n, 0) != ci.get(n, 0)}
        if cc == ci: order_k |= {k for k, n in enumerate(cur) if k >= len(init) or J(n) != J(init[k])}
    ce = collections.Counter(J(x) for x in exp)
    for n in sorted(touched, key=lambda z: str(json.loads(z))):
        v = json.loads(n)
        if ce.get(n, 0) > 0: out.append({"kind": "value", "path": root, "op": "contains", "value": v}); moved.append("+%s" % v)
        else: out.append({"kind": "value", "path": root, "op": "not_contains", "value": v}); moved.append("-%s" % v)
    if len_moved: out.append({"kind": "value", "path": root, "op": "len_eq", "value": len(exp)})
    if not touched:
        for k in sorted(order_k):
            if k < len(exp): out.append({"kind": "value", "path": "%s/%d" % (root, k), "op": "eq", "value": exp[k]}); moved.append("#%d=%s" % (k, exp[k]))
    return out, moved


def split_dict(root, exp, init, mids):
    keys = set()
    for cur in list(mids) + [exp]:
        if isinstance(cur, dict): keys |= {k for k in set(cur) | set(init or {}) if J(cur.get(k)) != J((init or {}).get(k))}
    out = [{"kind": "value", "path": "%s/%s" % (root, k), "op": "eq", "value": (exp or {}).get(k)} for k in sorted(keys)]
    return out, sorted(keys)


def _absent_list(tc, root, idk, runs):
    cfg = (((tc or {}).get("showcase") or {}).get("judge_mask") or {}).get("absent_list") or {}
    if root in cfg: return cfg[root]
    if not runs or not idk: return None
    for st in runs[0]:
        objs = st.get(root)
        if not isinstance(objs, list) or not objs: continue
        names = sorted(J(c.get(idk)) for c in objs if isinstance(c, dict))
        for k, v in st.items():
            if k == root or str(k).startswith("_") or not isinstance(v, list) or not v: continue
            if all(isinstance(x, str) for x in v) and sorted(J(x) for x in v) == names: return k
        return None
    return None


def vis_filter(sp, runs):
    keep, drop = [], []
    for x in sp:
        nv = any(x["path"] in set(r[min(int(x["at"]), len(r) - 1)].get("_nv") or []) for r in runs)
        if (x["op"] == "eq" and x.get("value") is None) or nv: drop.append(dict(x, why="null" if x.get("value") is None else "nv")); continue
        keep.append(x)
    if not any(not x.get("_pin") for x in keep): drop += [dict(x, why="pin_only") for x in keep]; keep = []
    for x in keep + drop: x.pop("_pin", None)
    return keep, drop


def selfjudge(x, runs):
    import oracle_contract as OC
    for r in runs:
        Sx = [{"snap": s, "show": set(s.get("_show") or [])} for s in r]
        i = max(1, min(int(x["at"]), len(Sx) - 1))
        if not OC.eval_assert(x, Sx[i - 1], Sx[i]): return False
    return True


def _mids(runs, root, at, also_nv=()):
    out = []
    for r in runs:
        for i in range(1, min(at, len(r))):
            st = r[i]; v = st.get(root); nv = set(st.get("_nv") or [])
            if root in nv or any(x in nv for x in also_nv): continue
            if isinstance(v, list) and any(it is None for it in v): continue
            if v is None: continue
            out.append(v)
    return out


def split_entry(app, tc, t, x, runs):
    """→ (action, extra);action ∈ split / skip"""
    root = str(x.get("path") or "").split("/")[0]; at = int(x.get("at", 0)); exp = x.get("value")
    if "/" in str(x.get("path") or ""): return "skip", {"note": "子路径整值断言,不拆(按 held-out 口径不计分)"}
    if not runs: return "skip", {"note": "没有可用的签收 states,无法定基线"}
    init = runs[0][0].get(root)
    if not all(J(r[0].get(root)) == J(init) for r in runs): return "skip", {"note": "各趟起点快照不一致,无法定基线"}
    rule = None
    mids = _mids(runs, root, at)
    if isinstance(exp, list) and any(isinstance(c, dict) for c in exp + list(init or [])):
        idk = _id_key(tc, root, [exp, init or []] + mids)
        if not idk: return "skip", {"note": "对象列表找不到身份键(tier_config.showcase.judge_mask.item_keys 可指定)"}
        absent = _absent_list(tc, root, idk, runs)
        if absent: mids = _mids(runs, root, at, (absent,))
        mids = [m for m in mids if isinstance(m, list) and all(not isinstance(c, dict) or c.get(idk) is not None for c in m)]
        sp, moved = split_objlist(root, exp, init or [], mids, idk, absent)
        rule = "%s 整值 eq → 只比本题动过的项:%s/<k>/%s 钉身份 + 变过的子键(新项 = 全部子键;k、期望值取自冻结期望;期望 null / 该步 _nv 的子路径不断言);动过但期望里没有的项 → %s;条数变过 → %s len_eq" % (
            root, root, idk, ("%s not_contains" % absent) if absent else "(无名字列表,只靠条数)", root)
    elif isinstance(exp, list):
        sp, moved = split_scalars(root, exp, init or [], [m for m in mids if isinstance(m, list)])
        rule = "%s 整值 eq → 动过的项按期望用 %s contains / not_contains(条数变过加 len_eq);只换序 → %s/<k> eq 序号变了的项" % (root, root, root)
    elif isinstance(exp, dict):
        sp, moved = split_dict(root, exp, init or {}, [m for m in mids if isinstance(m, dict)])
        rule = "%s 整值 eq → 变过的键 %s/<键> eq(值取冻结期望)" % (root, root)
    else:
        return "skip", {"note": "不是集合值,无法拆"}
    for s in sp: s["at"] = at
    sp, dropped = vis_filter(sp, runs)
    ex = {"split_dropped": dropped} if dropped else {}
    if not sp:
        ex["note"] = ("改动项的期望全是 null 或在该步 _nv(held-out 不断言预期为空 / 不可见的值)" if dropped else "split_static: 起点到断言步各趟各时刻都没动过任何项(静态值不进 logic 计分)")
        return "skip", ex
    bad = [s for s in sp if not selfjudge(s, runs)]
    if bad: ex.update(note="split 后真站自判不过(split_selfcheck_fail)，整条跳过", split_selfcheck_fail=bad); return "skip", ex
    ex.update(split_rule=rule, changed=moved, split=sp,
              split_nv_subpaths=[s["path"] for s in sp if any(s["path"] in set(r[min(int(s["at"]), len(r) - 1)].get("_nv") or []) for r in runs)],
              note="held-out big_struct 拆分(投影到改动项)；基线 = 任务起点 step 0，动过 = 起点到断言步任一时刻(各趟)与起点不同；split 各条已在真站各趟自判通过")
    return "split", ex


NOTES = {"presentation": "presentation / aux 字段(field_class);held-out 同口径不计分",
         "nv": "根字段在该步快照 _nv(屏上看不见);held-out DROP_PRE nv → drop",
         "other": "held-out 同口径不合格(judge_selfcheck);不计分"}


def build_mask(app, tasks=None, sc=None, sdirs=SDIRS):
    import judge_selfcheck as JS
    import oracle_contract as OC
    app = os.path.abspath(app); OC.use_app(app); tc = _tc(app)
    L = tasks if tasks is not None else showcase_ledger(app)
    sc = sc or selfcheck(app, L, tc, sdirs)
    why = {}
    for i in sc["items"]:
        if i.get("kind", "logic") == "logic": why[(i["task"], i["test"], int(i["idx"]))] = i
    entries = []; per_task = {}
    for t in L:
        OC.set_task(t)
        if t.get("nonscoring"): continue
        runs, _src = JS.load_runs(app, list(sdirs), t)
        o = _load(os.path.join(app, "oracle_generation", t["id"] + ".json"))
        fz = set((o or {}).get("frozen") or []) if o is not None else None
        n_score = n_left = 0; tests_left = {}
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("void", "setup"): continue
            left = 0
            for xi, x in enumerate(tt.get("logic") or []):
                n_score += 1; it = why.get((t["id"], tt["id"], xi))
                if it is None: left += 1; continue
                e = {"task": t["id"], "test": tt["id"], "idx": xi, "path": x.get("path"), "op": x.get("op"), "at": int(x.get("at", 0)),
                     "reason": it["reason"], "selfcheck_why": sorted(set(it["why"]) - {"presentation_field"}),
                     "in_frozen": (tt["id"] in fz) if fz is not None else None}
                if it["reason"] in ("presentation", "nv", "other"):
                    e.update(action="skip", note=NOTES[it["reason"]] + ("(同时是 ≥8 项整值 eq)" if it["reason"] == "nv" and "big_struct" in it["why"] else ""))
                else:
                    act, ex = split_entry(app, tc, t, x, runs); e.update(action=act, **ex)
                    if act == "split": left += 1
                entries.append(e)
            tests_left[tt["id"]] = left; n_left += left
        per_task[t["id"]] = {"scoring_asserts": n_score, "left_after_mask": n_left, "tests_without_scoring": sorted(k for k, v in tests_left.items() if v == 0)}
    summ = {"entries": len(entries), "by_reason": dict(collections.Counter(e["reason"] for e in entries)), "by_action": dict(collections.Counter(e["action"] for e in entries)),
            "by_reason_action": {"%s/%s" % k: v for k, v in collections.Counter((e["reason"], e["action"]) for e in entries).items()},
            "split_assertions_total": sum(len(e.get("split") or []) for e in entries),
            "category_counts_with_overlap": {"presentation": sum(e["reason"] == "presentation" for e in entries),
                                             "nv": sum("nv" in e["selfcheck_why"] for e in entries),
                                             "big_struct": sum("big_struct" in e["selfcheck_why"] for e in entries),
                                             "big_struct_and_nv(记为 nv/skip)": sum({"nv", "big_struct"} <= set(e["selfcheck_why"]) for e in entries)},
            "split_children_dropped": dict(collections.Counter(d["why"] for e in entries for d in e.get("split_dropped") or [])),
            "selfcheck_why_counts_logic": dict(collections.Counter(w for e in entries for w in e["selfcheck_why"])),
            "showcase_tasks": len(L), "scoring_asserts": sum(v["scoring_asserts"] for v in per_task.values())}
    empty = sorted(k for k, v in per_task.items() if v["left_after_mask"] == 0)
    empty_tests = {k: v["tests_without_scoring"] for k, v in per_task.items() if v["tests_without_scoring"] and v["left_after_mask"] > 0}
    summ["tasks_without_scoring_after_mask"] = len(empty); summ["tests_without_scoring_after_mask"] = sum(len(v) for v in empty_tests.values())
    return {"schema": SCHEMA, "app": os.path.basename(app.rstrip("/")), "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "version": VERSION,
            "decision": "standards/POLICY.md (Gate 2 self-check)",
            "source": {"tool": "tools/heldout/judge_selfcheck.py scan(不写盘，ledger = 只含 src=showcase 的 %d 题)" % len(L), "builder": "tools/showcase/judge_mask.py build"},
            "usage": [
                "适用范围: tasks/ledger.json 里 src=showcase 的题(冻结 test)；held-out 题不查本掩码。题文件 / 冻结 test 原样不动。",
                "定位: (task, test, idx) — idx 是该 test 的 logic 数组下标(0 起)；判卷前用 path / op / at 核对一致，不一致即掩码过期，停判报人工复核。",
                "action=skip: 该条断言不判、不进分子分母。",
                "action=split: 原整值断言不判，改判 split 列表里的每条(同 at、from 缺省 at-1；值取自冻结期望)，全部通过 = 原断言通过；计分权重仍按原 1 条算。",
                "其它断言照常判。test 的 gate 不受掩码影响。",
                "tasks_without_scoring_after_mask 里的题: 掩码后无计分断言，该题不进分母(题保留在冻结包)；tests_without_scoring_after_mask 里的 test 同理不进分母。",
                "重生成: 冻结 manifest / 展示题 tests 有任何变化，重跑 montage-forge showcase judge-mask build。判卷侧可用 tools/showcase/judge_mask.py 的 apply_mask(task, mask)。"],
            "summary": summ, "tasks_without_scoring_after_mask": empty, "tests_without_scoring_after_mask": empty_tests, "mask": entries}


def apply_mask(task, mask):
    mi = {(e["task"], e["test"], int(e["idx"])): e for e in (mask or {}).get("mask") or [] if e.get("task") == task.get("id")}
    t = copy.deepcopy(task); stale = []
    for tt in t.get("tests") or []:
        new = []
        for xi, x in enumerate(tt.get("logic") or []):
            e = mi.get((t["id"], tt.get("id"), xi))
            if not e: new.append(x); continue
            if e.get("path") != x.get("path") or e.get("op") != x.get("op") or int(e.get("at", -1)) != int(x.get("at", 0)):
                stale.append((tt.get("id"), xi)); new.append(x); continue
            if e.get("action") == "split": new += [dict(s) for s in e.get("split") or []]
        tt["logic"] = new
    return t, stale


# ============================================================================ CLI
def compare(new, old):
    def ix(m): return {(e["task"], e["test"], int(e["idx"])): e for e in (m or {}).get("mask") or []}
    a, b = ix(new), ix(old)
    only_new = sorted(set(a) - set(b)); only_old = sorted(set(b) - set(a))
    act = sorted(k for k in set(a) & set(b) if a[k].get("action") != b[k].get("action") or a[k].get("reason") != b[k].get("reason"))
    spl = sorted(k for k in set(a) & set(b) if a[k].get("action") == b[k].get("action") == "split" and J(a[k].get("split")) != J(b[k].get("split")))
    return {"new_entries": len(a), "old_entries": len(b), "same_keys": len(set(a) & set(b)), "only_new": only_new[:50], "n_only_new": len(only_new),
            "only_old": only_old[:50], "n_only_old": len(only_old), "action_or_reason_diff": [(k, b[k].get("reason") + "/" + b[k].get("action"), a[k].get("reason") + "/" + a[k].get("action")) for k in act][:50],
            "n_action_or_reason_diff": len(act), "split_body_diff": spl[:50], "n_split_body_diff": len(spl),
            "old_summary": (old or {}).get("summary"), "new_summary": (new or {}).get("summary")}


def main(argv=None):
    ap = argparse.ArgumentParser(description="展示题判卷自检(held-out 同口径)/ 已冻结展示包判卷掩码")
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("check"); c.add_argument("--app", default="."); c.add_argument("--only", default=None); c.add_argument("--mask", default=None)
    b = sp.add_parser("build"); b.add_argument("--app", default="."); b.add_argument("--out", required=True); b.add_argument("--force", action="store_true")
    b.add_argument("--compare", default=None)
    a = ap.parse_args(argv); app = os.path.abspath(a.app)
    if a.cmd == "check":
        L = showcase_ledger(app)
        if a.only: L = [t for t in L if t["id"] in set(a.only.split(","))]
        r = selfcheck(app, L)
        mask = load_mask(app, a.mask)
        lines = issues_text(r["items"], mask)
        print("judge_mask check: %s%s" % (J(r["summary"]), ";掩码覆盖 %d 条" % (len(r["items"]) - len(lines)) if mask else ""))
        for x in lines[:40]: print("  -", x)
        return 2 if lines else 0
    out = os.path.abspath(a.out)
    if os.path.exists(out) and not a.force: print("judge_mask build: %s 已存在(不覆盖;--force 覆盖)" % out); return 2
    M = build_mask(app)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f: json.dump(M, f, ensure_ascii=False, indent=1)
    print("judge_mask build: %s → %s" % (J(M["summary"]), out))
    if a.compare:
        cmp_ = compare(M, _load(a.compare))
        print(json.dumps({k: v for k, v in cmp_.items() if k not in ("old_summary", "new_summary")}, ensure_ascii=False, indent=1)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
