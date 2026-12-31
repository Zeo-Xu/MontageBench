#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, json, os, sys, importlib, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import oracle_contract as OC
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--mech", default=None); ap.add_argument("--ids", default=None); ap.add_argument("--apply", action="store_true"); ap.add_argument("--also-inventory", action="store_true")
    ap.add_argument("--ledger", default="tasks/ledger.json", help="也可指 tasks/tier3_ledger.json({\"tasks\":[...]})"); ap.add_argument("--min-runs", type=int, default=2, help="至少几个干净 run 一致才回填")
    a = ap.parse_args(); app = os.path.abspath(a.app); sys.path.insert(0, app); sys.path.insert(0, os.path.join(app, "mech")); OC.use_app(app)
    derive = lambda sn: set()
    if a.mech:
        try: mod, cls = a.mech.split(":"); derive = getattr(importlib.import_module(mod), cls).showing_from_snapshot
        except Exception as e: print("derive unavailable:", e)
    only = set(a.ids.split(",")) if a.ids else None
    lp = os.path.join(app, a.ledger); raw = json.load(open(lp, encoding="utf-8")); L = raw["tasks"] if isinstance(raw, dict) else raw; rep = {"filled": 0, "dropped": [], "failing": [], "no_probe": []}
    filled_by_test = {}
    for t in L:
        tid = t["id"]
        if only and tid not in only: continue
        OC.set_task(t)
        pp = os.path.join(app, "oracle_generation_probe", tid + ".json")
        if not os.path.exists(pp): rep["no_probe"].append(tid); continue
        og = json.load(open(pp, encoding="utf-8"))
        sig = hashlib.sha256(json.dumps(t["clean_steps"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        if og.get("steps_sig") and og["steps_sig"] != sig: rep.setdefault("stale_probe", []).append(tid); rep["no_probe"].append(tid); continue
        runs = [r["states"] for r in og["runs"] if not r.get("op_errors") and len(r.get("states") or []) == len(t["clean_steps"]) + 1]
        if len(runs) < max(1, a.min_runs): rep["no_probe"].append(tid); continue
        is_held = OC.is_heldout_task(t)
        for tt in t["tests"]:
            keep = []
            for x in tt.get("logic") or []:
                vals_ = x.get("value") if x.get("op") == "in" and isinstance(x.get("value"), list) else None
                nn_ = [v for v in (vals_ or []) if v is not None]
                if is_held and vals_ and not x.get("behavior") and all(v in (None, "", [], {}) for v in vals_) and len({json.dumps(v) for v in nn_}) == 1:
                    x = dict(x, op="eq", value=nn_[0]); rep.setdefault("in_to_eq", []).append("%s/%s %s" % (tid, tt["id"], x.get("path")))
                if x.get("value") == "$GT":
                    at = int(x["at"]); vals = [OC.get_path(r[at], x["path"]) if at < len(r) else None for r in runs]
                    if any(v is None for v in vals) or any(json.dumps(v, sort_keys=True) != json.dumps(vals[0], sort_keys=True) for v in vals):
                        rep["dropped"].append("%s/%s %s@%d runs=%s" % (tid, tt["id"], x["path"], at, [str(v)[:30] for v in vals])); continue
                    if x.get("op") == "ne":
                        ref = int(x.get("from", at - 1)); rv = [OC.get_path(r[ref], x["path"]) for r in runs]
                        if any(json.dumps(v, sort_keys=True) != json.dumps(rv[0], sort_keys=True) for v in rv) or rv[0] is None or json.dumps(rv[0], sort_keys=True) == json.dumps(vals[0], sort_keys=True):
                            rep["dropped"].append("%s/%s ne %s@%d ref=%d same-as-at" % (tid, tt["id"], x["path"], at, ref)); continue
                        x = dict(x, value=rv[0]); x.pop("from", None)
                    elif x.get("from") is not None and x.get("op") in ("eq", "set_eq"):
                        ref = int(x["from"]); rv = [OC.get_path(r[ref], x["path"]) for r in runs]
                        if rv[0] is None or json.dumps(rv[0], sort_keys=True) != json.dumps(vals[0], sort_keys=True):
                            rep["dropped"].append("%s/%s %s %s@%d != ref@%d" % (tid, tt["id"], x["op"], x["path"], at, ref)); continue
                        x = dict(x, value=rv[0]); x.pop("from", None)
                    else: x = dict(x, value=vals[0])
                    rep["filled"] += 1
                keep.append(x)
            tt["logic"] = keep; filled_by_test[tt["id"]] = keep
        gone = [tt["id"] for tt in t["tests"] if not tt.get("logic") and tt.get("rt") != "setup"]
        if gone: rep.setdefault("dropped_tests", []).extend(gone); t["tests"] = [tt for tt in t["tests"] if tt["id"] not in gone]
        for ri, st in enumerate(runs):
            S = [{"snap": s, "show": set(derive(s) or [])} for s in st]
            for tt in t["tests"]:
                for kind in ("gate", "logic"):
                    for x in tt.get(kind) or []:
                        i = int(x["at"]); j = int(x.get("from", i - 1)) if x.get("from") is not None else i - 1
                        if i >= len(S): rep["failing"].append("%s/%s %s at=%d beyond states" % (tid, tt["id"], kind, i)); continue
                        if not OC.eval_assert(x, S[max(0, j)], S[i]): rep["failing"].append("%s/%s run%d %s %s %s %s exp=%s got=%s" % (tid, tt["id"], ri, kind, x["kind"], x.get("path") or x.get("target"), x.get("op", ""), str(x.get("value"))[:40], str(OC.get_path(S[i]["snap"], x.get("path") or "") if x.get("path") else "")[:40]))
    rep["failing"] = sorted(set(rep["failing"]))
    print(json.dumps({k: (v if k != "failing" else len(v)) for k, v in rep.items()}, ensure_ascii=False)[:600])
    for f in rep["failing"][:40]: print("  FAIL", f)
    os.makedirs(os.path.join(app, "logs"), exist_ok=True); json.dump(rep, open(os.path.join(app, "logs/fill_gt.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.apply:
        json.dump(raw if isinstance(raw, dict) else L, open(lp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("applied → %s" % a.ledger)
        if a.also_inventory:
            ip = os.path.join(app, "exploration/dependency_inventory.jsonl")
            if not os.path.exists(ip):
                print("inventory skipped: %s not present" % ip)
            else:
                rows = [json.loads(l) for l in open(ip, encoding="utf-8") if l.strip()]; n = 0
                tid_edge = {t["id"]: t.get("rep_edge") for t in L}
                for t in L:
                    e = next((r for r in rows if r["id"] == tid_edge.get(t["id"])), None)
                    if not e or not e.get("template"): continue
                    for tt in e["template"].get("tests") or []:
                        full = "%s_%s" % (t["id"], tt["id"])
                        if full in filled_by_test and any(x.get("value") == "$GT" for x in tt.get("logic") or []):
                            # map by index: same length assumed when template still has $GT (params subst is per-instance; store instance-0 value under "$GT_0")
                            for x, y in zip(tt["logic"], filled_by_test[full]):
                                if x.get("value") == "$GT": x["value_gt_instance0"] = y.get("value"); n += 1
                open(ip, "w", encoding="utf-8").write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)); print("inventory annotated %d $GT (value_gt_instance0)" % n)
if __name__ == "__main__": main()
