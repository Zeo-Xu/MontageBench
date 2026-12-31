#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""split_struct.py — Split whole-structure dict/list assertions onto changed keys/items only."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, copy, hashlib, json, os, re, shutil, sys, time

SETTING_RX = re.compile(r"(?i)setting|config|pref|display|plugin|hotkey|option")


def ash(a):
    return hashlib.sha1(json.dumps(a, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def get_path(state, path):
    cur = state
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try:
                cur = cur[int(k)]
            except Exception:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return None
    return cur


def _k(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def dict_filter_of(tc, all_dicts=False):
    if all_dicts:
        return None
    reg = set((tc or {}).get("heldout_setting_fields") or []) | set((tc or {}).get("struct_split_dict_paths") or [])
    def f(path):
        p = str(path or "")
        r = p.split("/")[0]
        return p in reg or r in reg or bool(SETTING_RX.search(r))
    return f


def split_list(x, runs_states):
    i = int(x["at"])
    j = int(x.get("from", i - 1))
    added, removed = {}, {}
    seen = False
    for st in runs_states:
        if i >= len(st) or j < 0:
            continue
        a, b = get_path(st[i], x["path"]), get_path(st[j], x["path"])
        if not isinstance(a, list):
            continue
        seen = True
        b = b if isinstance(b, list) else []
        ka, kb = {_k(v): v for v in a}, {_k(v): v for v in b}
        for k in set(ka) - set(kb):
            added[k] = ka[k]
        for k in set(kb) - set(ka):
            removed[k] = kb[k]
    if not seen:
        return None, "split_no_gt_state"
    ev = {_k(v) for v in x["value"]}
    out = []
    for k, v in sorted(added.items()):
        if k in ev:
            out.append(dict({kk: vv for kk, vv in x.items() if kk not in ("op", "value")}, op="contains", value=v, _split_from=ash(x)))
    for k, v in sorted(removed.items()):
        if k not in ev:
            out.append(dict({kk: vv for kk, vv in x.items() if kk not in ("op", "value")}, op="not_contains", value=v, _split_from=ash(x)))
    if not out:
        return None, "split_static"
    return out, "split_list(+%d/-%d 项)" % (sum(1 for y in out if y["op"] == "contains"), sum(1 for y in out if y["op"] == "not_contains"))


def split_assert(x, runs_states, list_paths=(), dict_filter=None):
    if x.get("kind") == "value" and x.get("op", "eq") in ("eq", "set_eq") and isinstance(x.get("value"), list) and str(x.get("path", "")).split("/")[0] in list_paths:
        return split_list(x, runs_states)
    if x.get("kind") != "value" or x.get("op", "eq") != "eq" or not isinstance(x.get("value"), dict):
        return None, "n/a"
    if dict_filter is not None and not dict_filter(x.get("path")):
        return None, "n/a"
    if x.get("rel_date"):
        return None, "split_skip_rel_date"
    i = int(x["at"])
    j = int(x.get("from", i - 1))
    changed = set()
    seen = False
    for st in runs_states:
        if i >= len(st) or j < 0:
            continue
        a, b = get_path(st[i], x["path"]), get_path(st[j], x["path"])
        if not isinstance(a, dict):
            continue
        seen = True
        b = b if isinstance(b, dict) else {}
        for k in set(a) | set(b):
            if a.get(k, "\0absent") != b.get(k, "\0absent"):
                changed.add(k)
    if not seen:
        return None, "split_no_gt_state"
    keys = sorted(k for k in changed if k in x["value"])
    if not keys:
        return None, "split_static"
    if len(keys) == len(x["value"]):
        return None, "split_all_changed"
    if any("/" in k for k in keys):
        return None, "split_key_has_slash"
    out = []
    for k in keys:
        y = {kk: vv for kk, vv in x.items() if kk not in ("path", "value")}
        y.update(path="%s/%s" % (x["path"], k), value=x["value"][k], _split_from=ash(x))
        out.append(y)
    return out, "split_dict(%d/%d 键)" % (len(keys), len(x["value"]))


def split_task(task, runs_states, list_paths=(), dict_filter=None):
    rep = []
    t2 = copy.deepcopy(task)
    for tt in t2.get("tests") or []:
        new = []
        for idx, x in enumerate(tt.get("logic") or []):
            n, st = split_assert(x, runs_states, list_paths, dict_filter)
            if st != "n/a":
                rep.append({
                    "task": task["id"], "test": tt["id"], "idx": idx, "path": x.get("path"),
                    "status": st, "sha": ash(x),
                    "new": [{"path": y["path"], "op": y.get("op"), "value": y["value"]} for y in (n or [])],
                })
            new.extend(n if n else [x])
        tt["logic"] = new
    return t2, rep


def load_runs(pack, tid, n_steps, sdirs):
    for d in sdirs:
        p = os.path.join(pack, d, tid + ".json")
        if not os.path.exists(p):
            continue
        try:
            o = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        rs = [r.get("states") or [] for r in o.get("runs") or [] if not r.get("op_errors") and (n_steps is None or len(r.get("states") or []) == n_steps + 1)]
        if rs:
            return rs
    return []


def _oc(pack):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import oracle_contract as OC
    OC.use_app(pack)
    return OC


def run(pack, ledger="tasks/ledger.json", out=None, in_place=False, apply_to=None, tasks=None, list_paths="",
        states_dir="oracle_generation_probe,oracle_generation", all_dicts=False, include_main=False, quiet=False):
    pack = os.path.abspath(pack)
    tc = json.load(open(os.path.join(pack, "tier_config.json"), encoding="utf-8")) if os.path.exists(os.path.join(pack, "tier_config.json")) else {}
    if in_place:
        if tc.get("struct_split") is False:
            raise SystemExit("--in-place: tier_config.struct_split = false(已关闭整结构自动拆分)")
        if os.path.exists(os.path.join(pack, "FREEZE_NOTE.md")):
            raise SystemExit("%s 已冻结(有 FREEZE_NOTE.md)，拒绝改 ledger" % pack)
        if not list_paths:
            list_paths = ",".join(tc.get("struct_split_list_paths") or [])
    else:
        for p in (out, apply_to):
            if p and os.path.realpath(p).startswith(os.path.realpath(pack) + os.sep) and os.path.exists(os.path.join(pack, "FREEZE_NOTE.md")):
                raise SystemExit("不许写进冻结包")
    OC = _oc(pack)
    lp = os.path.join(pack, ledger)
    raw = json.load(open(lp, encoding="utf-8"))
    L = raw["tasks"] if isinstance(raw, dict) else raw
    only = set(tasks.split(",")) if tasks else None
    sdirs = [x for x in states_dir.split(",") if x]
    lpaths = [x for x in (list_paths or "").split(",") if x]
    dfil = dict_filter_of(tc, all_dicts)
    allrep = []
    newL = []
    for t in L:
        if (only and t["id"] not in only) or (not include_main and not OC.is_heldout_task(t)):
            newL.append(t)
            continue
        runs = load_runs(pack, t["id"], len(t.get("clean_steps") or []), sdirs)
        t2, rep = split_task(t, runs, lpaths, dfil)
        allrep += rep
        newL.append(t2)
    summ = collections.Counter(r["status"].split("(")[0] for r in allrep)
    res = {"pack": pack, "ledger": ledger, "summary": dict(summ), "items": allrep}
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
        json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not quiet:
        print("split_struct:", json.dumps(dict(summ), ensure_ascii=False))
    if apply_to:
        json.dump(dict(raw, tasks=newL) if isinstance(raw, dict) else newL, open(apply_to, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("写入副本", apply_to)
    n_changed = sum(1 for r in allrep if r["new"])
    if in_place and n_changed:
        bk = lp + ".pre_split_" + time.strftime("%m%d%H%M%S")
        shutil.copy2(lp, bk)
        json.dump(dict(raw, tasks=newL) if isinstance(raw, dict) else newL, open(lp + ".tmp_split", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(lp + ".tmp_split", lp)
        if not quiet:
            print("已改 %s(%d 条断言拆分；备份 %s)" % (lp, n_changed, bk))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--apply-to")
    ap.add_argument("--ledger", default="tasks/ledger.json", help="相对 --pack；候选用 tasks/heldout_candidates.json")
    ap.add_argument("--states-dir", default="oracle_generation_probe,oracle_generation")
    ap.add_argument("--tasks", help="逗号分隔，只处理这些题")
    ap.add_argument("--list-paths", default="", help="逗号分隔: 按集合语义拆的列表字段根；--in-place 缺省取 tier_config.struct_split_list_paths")
    ap.add_argument("--in-place", action="store_true", help="原地修改 <pack>/<ledger>(要求未冻结；tier_config.struct_split=false 时拒绝)")
    ap.add_argument("--all-dicts", action="store_true", help="不限设置类: 所有整 dict 都拆")
    ap.add_argument("--include-main", action="store_true", help="也处理非 held-out 任务")
    a = ap.parse_args()
    run(a.pack, a.ledger, a.out, a.in_place, a.apply_to, a.tasks, a.list_paths, a.states_dir, a.all_dicts, a.include_main)


if __name__ == "__main__":
    main()
