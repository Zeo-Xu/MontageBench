#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)

META_MIN_N = 5
META_MIN_RATE = 0.9
TEXTLIKE = re.compile(r"(?=.*\d)(?=.*[A-Za-zÀ-ɏ一-鿿])")
APPROVED = re.compile(r"(?i)已批|批准|approved")


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)


def _asnum(v):
    if _num(v): return v
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", v):
        x = float(v); return int(x) if x.is_integer() else x
    return None


def _leaves(v, out=None):
    out = [] if out is None else out
    if isinstance(v, dict):
        for x in v.values(): _leaves(x, out)
    elif isinstance(v, list):
        for x in v: _leaves(x, out)
    else: out.append(v)
    return out


def textlike(v):
    return any(isinstance(x, str) and len(x) <= 200 and TEXTLIKE.match(x) for x in _leaves(v))


META_FNS = {
    "len": lambda s: len(s) if isinstance(s, str) else None,
    "len_bytes": lambda s: len(s.encode("utf-8")) if isinstance(s, str) else None,
    "len_strip": lambda s: len(s.strip()) if isinstance(s, str) else None,
    "len_crlf": lambda s: (len(s) + s.count("\n") - s.count("\r\n")) if isinstance(s, str) else None,
    "lines": lambda s: (len(s.split("\n")) if isinstance(s, str) else None),
    "lines_nonempty": lambda s: (len([l for l in s.split("\n") if l.strip()]) if isinstance(s, str) else None),
    "items": lambda s: len(s) if isinstance(s, (list, dict)) else None,
    "pipe_items": lambda s: (len(s.split(" | ")) if isinstance(s, str) and s else None),
}
META_MIN_DISTINCT = 3


def meta_relation(states, f, skip=()):
    obs = [st for st in states if isinstance(st, dict) and _asnum(st.get(f)) is not None]
    if len(obs) < META_MIN_N: return None
    if any(isinstance(_asnum(st.get(f)), float) for st in obs): return None
    best = None
    cand = collections.Counter()
    for st in obs:
        for g, v in st.items():
            if g == f or g in skip or g.startswith("_") or not isinstance(v, (str, list, dict)): continue
            cand[g] += 1
    for g, ng in cand.items():
        if ng < max(META_MIN_N, 0.3 * len(obs)): continue
        for fn_name, fn in META_FNS.items():
            n = ok = 0; vals = set()
            for st in obs:
                if g not in st: continue
                try: r = fn(st[g])
                except Exception: r = None
                if r is None: continue
                n += 1
                if r == _asnum(st[f]): ok += 1; vals.add(_asnum(st[f]))
            if n >= max(META_MIN_N, 0.3 * len(obs)) and ok / n >= META_MIN_RATE and len(vals) >= META_MIN_DISTINCT \
                    and (best is None or (ok / n, n) > (best["rate"], best["n"])):
                best = {"src": g, "fn": fn_name, "rate": round(ok / n, 3), "n": n, "of": len(obs)}
    return best


DUP_JOIN = ["; ", " | ", ", ", "\n", " ", ""]


def dup_relation(states, f, cands):
    obs = [st for st in states if isinstance(st, dict) and isinstance(st.get(f), str)]
    if len(obs) < META_MIN_N: return None
    best = None
    for g in cands:
        if g == f: continue
        for sep in [None] + DUP_JOIN:
            n = ok = 0; vals = set()
            for st in obs:
                if g not in st or st.get(g) is None: continue
                v = st[g]
                if sep is None: r = v if isinstance(v, str) else None
                elif isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v): r = sep.join(str(x) for x in v)
                else: r = None
                if r is None: continue
                n += 1
                a, b = re.sub(r"\s+", " ", r).strip(), re.sub(r"\s+", " ", st[f]).strip()
                if a == b or (len(b) >= 40 and a.startswith(b.rstrip("…").rstrip())):
                    ok += 1; vals.add(b)
            if n >= max(META_MIN_N, 0.3 * len(obs)) and ok / n >= META_MIN_RATE and len(vals) >= META_MIN_DISTINCT \
                    and (best is None or (ok / n, n) > (best["rate"], best["n"])):
                best = {"src": g, "fn": "same" if sep is None else "join(%r)" % sep, "rate": round(ok / n, 3), "n": n, "of": len(obs)}
    return best


def label_src(tc, f):
    out = []
    if f in set(tc.get("heldout_aux_fields") or []): out.append("heldout_aux_fields")
    c = (tc.get("field_class") or {}).get(f)
    if c in ("aux", "presentation"): out.append("field_class=%s" % c)
    return out


def _gp(st, path):
    cur = st
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur


def _short(v, n=100):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def scan(app, tc=None, ledger=None, ctx=None, max_examples=4, gates=None):
    if gates and gates not in sys.path: sys.path.insert(0, gates)
    import heldout_gate as HG
    app = os.path.abspath(app)
    tc = tc if isinstance(tc, dict) else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    if ledger is None:
        raw = jload(os.path.join(app, "tasks", "ledger.json"), []) or []
        ledger = raw.get("tasks") if isinstance(raw, dict) else raw
    L = [t for t in ledger if isinstance(t, dict) and t.get("id")]
    ctx = ctx or HG.AppCtx(app, tc, ledger=L)
    held = [t for t in L if t.get("src") == "heldout" and not t.get("inj_of")]
    held_ids = {t["id"] for t in held}
    demo_ids = {x for pg in (ctx.cat.get("pages") or {}).values() for x in pg.get("main_tasks") or []}
    shown_ids = {t["id"] for t in L if t.get("src") != "heldout"} | (demo_ids & set(ctx.byid))
    new_held = [t["id"] for t in held]
    aux = sorted(ctx.aux)
    just = tc.get("aux_justification") or {}
    F = {}
    for f in aux:
        F[f] = {"labels": label_src(tc, f), "assertable": ctx.assertable(f), "events": 0, "event_tasks": set(), "heldout_event_tasks": set(),
                "shown_event_tasks": set(), "random_changes": 0, "single_run_changes": 0, "nonwrite_changes": 0, "echo_changes": 0, "cls": collections.Counter(),
                "examples": [], "shown_asserts": 0, "shown_assert_tasks": set(), "heldout_asserts": 0, "heldout_assert_tasks": set(),
                "heldout_subst_asserts": 0, "heldout_subst_tasks": set(), "textlike_change": False, "states": []}
    for t in L:
        tid = t["id"]; S = (ctx.runs(tid) or [[]])[0]; steps = t.get("clean_steps") or []
        for tt in t.get("tests") or []:
            for kind in ("gate", "logic"):
                for x in tt.get(kind) or []:
                    p = x.get("path"); r = HG.root(p)
                    if r not in F or x.get("kind") not in (None, "value"): continue
                    if tid in held_ids:
                        if kind != "logic" or tt.get("rt") in ("setup", "void"): continue
                        F[r]["heldout_asserts"] += 1; F[r]["heldout_assert_tasks"].add(tid)
                        if S:
                            c = ctx.classify(S, steps, p, x.get("at", 1))
                            if c.get("cls") in ("derived", "persist"): F[r]["heldout_subst_asserts"] += 1; F[r]["heldout_subst_tasks"].add(tid)
                    elif tid in shown_ids:
                        F[r]["shown_asserts"] += 1; F[r]["shown_assert_tasks"].add(tid)
    for t in L:
        tid = t["id"]; runs = ctx.runs(tid)
        if not runs: continue
        S = runs[0]; R2 = runs[1] if len(runs) > 1 else None; steps = t.get("clean_steps") or []
        present = [f for f in aux if any(isinstance(st, dict) and f in st for st in S)]
        for f in present:
            if len(F[f]["states"]) < 1500: F[f]["states"].extend(st for st in S if isinstance(st, dict) and f in st)
        for k in range(1, min(len(steps), len(S) - 1) + 1):
            st = steps[k - 1]; a, b = S[k - 1] or {}, S[k] or {}
            write = not (ctx.is_leave(st) or st.get("op") in ctx.entry or st.get("op") in ctx.filler)
            for f in present:
                v0, v1 = _gp(a, f), _gp(b, f)
                if HG.same(v0, v1) or v1 is None: continue
                if not write: F[f]["nonwrite_changes"] += 1; continue
                if R2 is None or k >= len(R2): F[f]["single_run_changes"] += 1; continue
                if not (HG.same(_gp(R2[k - 1] or {}, f), v0) and HG.same(_gp(R2[k] or {}, f), v1)): F[f]["random_changes"] += 1; continue
                c = ctx.classify(S, steps, f, k); cls = c.get("cls")
                F[f]["cls"][cls] += 1
                if cls not in ("derived", "persist"):
                    if cls == "echo": F[f]["echo_changes"] += 1
                    continue
                F[f]["events"] += 1; F[f]["event_tasks"].add(tid)
                if tid in held_ids: F[f]["heldout_event_tasks"].add(tid)
                if tid in shown_ids or tid in demo_ids:
                    F[f]["shown_event_tasks"].add(tid)
                    if textlike(v1): F[f]["textlike_change"] = True
                if len(F[f]["examples"]) < max_examples:
                    F[f]["examples"].append({"task": tid, "step": k, "op": st.get("op"), "before": _short(v0), "after": _short(v1), "cls": cls,
                                             "set": "held-out" if tid in held_ids else "shown"})
    out_f = {}; mis, pend, ok_just = [], [], []
    for f, x in F.items():
        sts = x.pop("states")
        meta = meta_relation(sts, f, skip=set(aux))
        dup = None if meta else dup_relation(sts, f, sorted({g for st in sts[:400] for g in st if g not in ctx.aux and ctx.assertable(g)}))
        fam = None
        try: fam = ctx.render_family(f)
        except Exception: fam = None
        visible_src = []
        if x["shown_asserts"]: visible_src.append("shown 断言 %d 条" % x["shown_asserts"])
        if x["shown_event_tasks"] and x["textlike_change"]: visible_src.append("演示题里随写步变化(屏上读数样式)%d 题" % len(x["shown_event_tasks"]))
        if not x["assertable"]: verdict, why = "skip", "壳子 / 易变 / 不可见字段(不可断言)"
        elif not x["events"]:
            if x["random_changes"] and not x["cls"]: verdict, why = "ok_random", "写步变化两趟不一致(随机)"
            elif x["nonwrite_changes"] and not x["cls"]: verdict, why = "ok_static", "只随进页 / 导航变化(静态参考值)"
            elif x["echo_changes"]: verdict, why = "ok_echo", "写步变化都是回显本步字面量"
            else: verdict, why = "ok_no_change", "没有被写步改变(本题操作无关)"
        elif meta: verdict, why = "ok_meta", "只反映 %s 的元数据(%s,%d 个状态里 %.0f%% 相等;驱动计算,不是屏上读数)" % (meta["src"], meta["fn"], meta["n"], 100 * meta["rate"])
        elif dup: verdict, why = "ok_dup", "是计分字段 %s 的重复序列化(%s,%d 个状态里 %.0f%% 相等):信息已由该字段计分,aux 不藏分" % (dup["src"], dup["fn"], dup["n"], 100 * dup["rate"])
        elif not visible_src: verdict, why = "ok_invisible", "写步会改变它,但没有 shown 断言、演示题里也不是屏上读数样式(疑为驱动计数,未见视频可见证据)"
        else: verdict, why = "mislabel", "由本题写步引起变化(%d 处,%d 题,两趟一致,分类 %s)且可见(%s)" % (x["events"], len(x["event_tasks"]), dict(x["cls"]), ";".join(visible_src))
        j = just.get(f)
        jtxt = j.get("why") if isinstance(j, dict) else j
        jst = (j.get("status") if isinstance(j, dict) else None) or ("待人工复核" if j else None)
        rec = {"field": f, "labels": x["labels"], "verdict": verdict, "why": why, "render_family": fam, "meta_of": meta, "dup_of": dup, "visible_evidence": visible_src,
               "write_changes": x["events"], "tasks_changed": len(x["event_tasks"]), "heldout_tasks_changed": len(x["heldout_event_tasks"]),
               "shown_tasks_changed": len(x["shown_event_tasks"]), "cls_counts": dict(x["cls"]), "random_changes": x["random_changes"], "nonwrite_changes": x["nonwrite_changes"],
               "single_run_changes": x["single_run_changes"], "shown_asserts": x["shown_asserts"], "heldout_asserts": x["heldout_asserts"],
               "heldout_assert_tasks": len(x["heldout_assert_tasks"]), "heldout_subst_asserts": x["heldout_subst_asserts"], "heldout_subst_tasks": len(x["heldout_subst_tasks"]),
               "render_subst": bool(fam), "examples": x["examples"], "justification": jtxt, "justification_status": jst}
        if verdict == "mislabel":
            if j and APPROVED.search(str(jst or "")): rec["level"] = "approved"; ok_just.append(f)
            elif j: rec["level"] = "pending_review"; pend.append(f)
            else: rec["level"] = "mislabel"; mis.append(f)
        else: rec["level"] = "ok"
        out_f[f] = rec
    return {"app": app, "n_tasks": len(L), "n_heldout": len(held), "n_new_heldout": len(new_held), "new_heldout_sample": new_held[:10],
            "aux_fields": aux, "fields": out_f, "mislabeled": mis, "pending_review": pend, "approved": ok_just,
            "block": bool(mis) and bool(new_held),
            "rule": "aux 字段若被本题写步改变(两趟一致、classify=derived/persist)且可见(shown 断言 / 演示题屏上读数 / H1 渲染族)，"
                    "又不是另一字段的元数据 → 误标；拦截要求改标，aux_justification 写明理由的转「待人工复核」"}


def changed_by_task(hctx, t, path, at=None):
    import heldout_gate as HG
    tid = t.get("id"); runs = hctx.runs(tid) if tid else []
    if not runs: return False, {"cls": "unknown", "why": "没有真机状态"}
    S = runs[0]; steps = t.get("clean_steps") or []
    at = len(S) - 1 if at is None else max(0, min(int(at), len(S) - 1))
    c = hctx.classify(S, steps, path, at)
    if c.get("cls") not in ("derived", "persist"): return False, c
    w = c.get("writer")
    if isinstance(w, int) and len(runs) > 1:
        R2 = runs[1]
        if w >= len(R2) or not (HG.same(_gp(R2[w - 1] or {}, path), _gp(S[w - 1] or {}, path)) and HG.same(_gp(R2[w] or {}, path), _gp(S[w] or {}, path))):
            return False, dict(c, why="写步变化两趟不一致")
    return True, c


DISPLAY_RX = re.compile(r"(?i)^(unit|units|label|format|fmt|currency|symbol)_|_(unit|units|label|format|fmt|currency|symbol)$|currencysymbol")
EMPTY_VALUES = (None, "", [], {})
CLEAR_OP_RX = re.compile(r"(?i)clear|reset|empty|erase|delete|remove|wipe|backspace|select_?all")


def is_display_field(root, tc=None, aux=()):
    r = str(root or "").split("/")[0]
    return bool(DISPLAY_RX.search(r) or r in set((tc or {}).get("stub_calib_display_fields") or []) or r in set(aux or ()))


def display_changed(hctx, t, path, at, tc=None):
    tc = tc if tc is not None else (getattr(hctx, "tc", None) or {})
    if tc.get("stub_calib_display_changed", True) is False: return False
    if not is_display_field(path, tc, getattr(hctx, "aux", ())): return False
    try: return bool(changed_by_task(hctx, t, path, at)[0])
    except Exception: return False


def _empty(v): return v is None or v == "" or v == [] or v == {}


def cleared_by_task(hctx, t, path, at):
    runs = hctx.runs(t.get("id")) if t.get("id") else []
    if not runs: return False
    S = runs[0]; at = len(S) - 1 if at is None else max(0, min(int(at), len(S) - 1))
    if not all(_empty(_gp(R[min(at, len(R) - 1)] or {}, path)) for R in runs if R): return False
    if not any(not _empty(_gp(S[k] or {}, path)) for k in range(0, at)): return False
    return bool(changed_by_task(hctx, t, path, at)[0])


def cleared_provisional(t, at):
    steps = t.get("clean_steps") or []
    k = len(steps) if at is None else max(0, min(int(at), len(steps)))
    for st in steps[:k]:
        a_ = st.get("args") or {}
        if CLEAR_OP_RX.search(str(st.get("op") or "")): return True
        if any(kk in a_ and a_[kk] == "" for kk in ("value", "text")): return True
    return False


def empty_eq_ok(a, t, hctx=None):
    if not isinstance(a, dict) or a.get("kind") not in (None, "value") or not a.get("path"): return None
    if a.get("op", "eq") not in ("eq", "set_eq", "multiset", "set") or not _empty(a.get("value")) or t is None: return None
    tc = getattr(hctx, "tc", None) or {}
    if tc.get("heldout_cleared_eq_strong", True) is False: return False
    try:
        if hctx is not None and t.get("id") and hctx.runs(t["id"]): return cleared_by_task(hctx, t, a["path"], a.get("at"))
    except Exception: return False
    return cleared_provisional(t, a.get("at"))


def main():
    ap = argparse.ArgumentParser(description="aux 误标检查")
    ap.add_argument("--app", required=True); ap.add_argument("--json"); ap.add_argument("--gates", default=None)
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.app, "tasks", "ledger.json")): print("没有 tasks/ledger.json", file=sys.stderr); sys.exit(2)
    r = scan(a.app, gates=a.gates)
    for f in r["aux_fields"]:
        x = r["fields"][f]
        print("%-22s %-15s %s" % (f, x["level"] if x["level"] != "ok" else x["verdict"], x["why"][:160]))
    if a.json: json.dump(r, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    sys.exit(3 if (r["mislabeled"] or r["pending_review"]) else 0)


if __name__ == "__main__":
    main()
