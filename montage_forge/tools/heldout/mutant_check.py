#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_contract as OC
import gen_heldout as GH
import probe_logic as PL

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/heldout_candidates.json"); ap.add_argument("--only-src", default=None)
    ap.add_argument("--twin-min-valid", type=int, default=1); ap.add_argument("--min-runs", type=int, default=2); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); app = os.path.abspath(a.app); P, tc, L = GH.load(app); OC.use_app(app); OC.heldout_process()
    raw, C = PL.load_cands(P, a.ledger)
    catp = P("exploration", "heldout", "catalog.json"); cat = json.load(open(catp, encoding="utf-8")) if os.path.exists(catp) else {"pages": {}, "page_field": "page"}
    pf = cat.get("page_field") or "page"
    ctl = json.load(open(P("exploration", "heldout", "logic_controls.json"), encoding="utf-8")) if os.path.exists(P("exploration", "heldout", "logic_controls.json")) else []
    ctl_of = collections.defaultdict(list)
    for c in ctl: ctl_of[c["of"]].append(c)
    in_f = tc.get("memo_input_fields") or ["text", "search", "query", "names"]
    res_f = sorted({f for p in cat["pages"].values() for fs in (p.get("result_fields") or {}).values() for f in fs} | {p.get("out_field") for p in cat["pages"].values() if p.get("out_field")})
    def key(s): return GH.J([s.get(pf), {f: s.get(f) for f in in_f if f in s}, {k: v for k, v in s.items() if k.startswith("ctl_")}])
    memo = {}
    for t in GH.main_tasks(L):
        for s in GH.probe_states(P, t["id"]):
            if isinstance(s, dict): memo.setdefault(key(s), {f: s.get(f) for f in res_f})
    def memorizer(states):
        fake = []
        for i, s in enumerate(states):
            f_ = dict(s); hit = memo.get(key(s))
            for f in res_f:
                if f in f_: f_[f] = hit[f] if hit is not None else (fake[i - 1].get(f) if i else s.get(f))
            fake.append(f_)
        return fake
    rep = {"tasks": {}, "summary": collections.Counter()}; keep = []; dropped = []
    for t in C:
        if (a.only_src and t.get("src") != a.only_src) or (not a.only_src and t.get("src") != "heldout") or t.get("inj_of"): keep.append(t); continue
        orig = PL.clean_runs(P("oracle_generation_probe", t["id"] + ".json"), len(t["clean_steps"]))
        if not orig or len(orig) < a.min_runs: rep["summary"]["no_orig_probe"] += 1; keep.append(t); continue
        tests = [tt for tt in t["tests"] if tt.get("rt") not in ("setup", "void")]
        if any(x.get("value") == "$GT" for tt in tests for x in tt.get("logic") or []): rep["summary"]["unfilled"] += 1; keep.append(t); continue
        kills = {tt["id"]: [] for tt in tests}
        for c in ctl_of.get(t["id"], []):
            cr = PL.clean_runs(P("exploration", "heldout", "logic_probe", "runs", c["id"] + ".json"), len(c["clean_steps"]))
            if not cr or len(cr) < a.min_runs: continue
            amap = lambda at, oi=c["orig_idx"]: PL.map_at(at, oi)
            for tt in tests:
                if min(int(x["at"]) for x in tt.get("logic") or [{"at": 0}]) - 1 < c["relevant_from"]: continue
                outs = [PL.eval_test(tt, r, amap) for r in cr]
                if len(set(outs)) == 1 and not outs[0]: kills[tt["id"]].append(c["kind"])
        mem = [memorizer(r) for r in orig]
        for tt in tests:
            if not all(PL.eval_test(tt, m) for m in mem): kills[tt["id"]].append("video_memorizer")
        gone = [tid for tid, k in kills.items() if not k]
        declared = set(t.get("logic_points") or t.get("logic_points_declared") or [])
        pt_of = {c["kind"]: c["point"] for c in ctl_of.get(t["id"], [])}
        for tt in t["tests"]:
            if tt["id"] in kills:
                tt["mutant_kills"] = sorted(set(kills[tt["id"]]))
                tt["kill_class"] = "logic" if any(pt_of.get(k) in declared for k in kills[tt["id"]]) else ("memo_only" if kills[tt["id"]] else None)
        n_logic = sum(1 for tt in t["tests"] if tt.get("kill_class") == "logic")
        left = n_logic
        t["mutant_summary"] = {"tests": len(tests), "killing": len(tests) - len(gone), "logic_kill": n_logic, "memo_only": sum(1 for tt in t["tests"] if tt.get("kill_class") == "memo_only"),
                               "removed": gone, "by_mutant": dict(collections.Counter(k for v in kills.values() for k in set(v)))}
        rep["tasks"][t["id"]] = t["mutant_summary"]; rep["summary"]["tests"] += len(tests); rep["summary"]["tests_removed"] += len(gone)
        for v in kills.values():
            for k in set(v): rep["summary"]["kill:" + k.split("_")[0] if k != "video_memorizer" else "kill:video_memorizer"] += 1
        if a.apply: t["tests"] = [tt for tt in t["tests"] if tt["id"] not in set(gone)]
        if left < a.twin_min_valid:
            rep["summary"]["tasks_dropped"] += 1; rep["summary"]["no_logic_kill"] += 1
            dropped.append({"task": t, "why": ["mutant_check: 杀死本任务逻辑点对照趟的 test %d < %d(只杀 video_memorizer 的不算)" % (left, a.twin_min_valid)], "by": "mutant_check"}); continue
        keep.append(t)
    rep["summary"] = dict(rep["summary"])
    os.makedirs(P("logs"), exist_ok=True); json.dump(rep, open(P("logs", "mutant_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("mutant_check:", GH.J(rep["summary"]))
    if a.apply:
        dp = P("logs", "heldout_dropped.json"); old = json.load(open(dp, encoding="utf-8")) if os.path.exists(dp) else []
        json.dump(old + dropped, open(dp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(dict(raw, tasks=keep) if isinstance(raw, dict) else keep, open(P(a.ledger), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("applied → %s(kept %d, dropped %d)" % (a.ledger, len(keep), len(dropped)))
if __name__ == "__main__": main()
