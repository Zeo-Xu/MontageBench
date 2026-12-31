#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, json, os, sys, time

import sign as S


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def pick_writers(app, cands, n=10):
    V = (_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates") or {}
    am = ((_load(os.path.join(app, "deps", "attr_map.json"), {}) or {}).get("writers")) or {}
    g = collections.defaultdict(list)
    for c in cands.values(): g[S.Signer.write_key(c)].append(c)
    rows = []
    for k, cs in g.items():
        if len(cs) < 5 or any(c.get("needs_reveal") for c in cs): continue
        w = cs[0]["writer"]
        d = [str((V.get(c["cid"]) or {}).get("verdict") or "") for c in cs]
        n_cl = sum(1 for x in d if x in ("dep", "no_dep")); n_dep = sum(1 for x in d if x == "dep")
        ent = str((am.get(w) or {}).get("vc") or cs[0].get("writer_entity") or w).split("=")[0].split(".")[0].split("@")[0]
        rows.append((-(n_cl + (3 if 0 < n_dep < n_cl else 0)), ent, w, k))
    out, seen = [], set()
    for _, ent, w, k in sorted(rows):
        if ent in seen: continue
        seen.add(ent); out.append(k)
        if len(out) >= n: break
    return out, g


def main(argv=None):
    ap = argparse.ArgumentParser(description="一写多读真机试签(单签 vs 一写多读)")
    ap.add_argument("--app", default="."); ap.add_argument("--mech"); ap.add_argument("--endpoint")
    ap.add_argument("--writers", default=None, help="写端单位键,逗号分隔(按写端组取全部候选)")
    ap.add_argument("--pick", type=int, default=10); ap.add_argument("--arms", default="single,multi")
    ap.add_argument("--out", default=None); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    import classes as CL
    app = os.path.abspath(a.app)
    cands = {c["cid"]: c for c in CL.load_jsonl(os.path.join(app, "deps", "candidates.jsonl")) if c.get("cid")}
    if a.writers:
        ws = set(a.writers.split(","))
        g = collections.defaultdict(list)
        for c in cands.values():
            if c["writer"] in ws: g[S.Signer.write_key(c)].append(c)
        keys = sorted(g)
    else:
        keys, g = pick_writers(app, cands, a.pick)
    sel = [c for k in keys for c in g[k]]
    plan = {"groups": [{"group": k, "writer": g[k][0]["writer"], "n": len(g[k]), "views": sorted(c["reader_view"] for c in g[k])} for k in keys], "n_candidates": len(sel)}
    est_single = len(sel) * 2.7; est_multi = len(keys) * 3.7
    plan["est_trips"] = {"single": round(est_single), "multi": round(est_multi), "note": "单签按 2.7 趟 / 条;一写多读按每组 2 对照 + 1 写 + ~0.7 确认,每趟读 n 个视图(趟更长)"}
    if a.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=1)); return 0
    if not a.mech or not a.endpoint: print("mr_trial: 需要 --mech / --endpoint(或 --dry-run)"); return 2
    import hashlib
    lock = os.path.join(app, "logs", "mr_trial.%s.lock" % hashlib.sha256(a.endpoint.encode()).hexdigest()[:8])
    if os.path.exists(lock):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive: print("mr_trial: target VM busy pid", pid); return 3
    os.makedirs(os.path.dirname(lock), exist_ok=True); open(lock, "w").write(str(os.getpid()))
    out = a.out or os.path.join(app, "deps", "mr_trial_%s" % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(out, exist_ok=True)
    json.dump(plan, open(os.path.join(out, "plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        import probe as P
        key = P._secret()
        mech = S.load_mech(a.mech, a.endpoint, app)
        runner = S.MechRunner(mech, app, CL.app_form(app))
        arms = a.arms.split(","); res = {}; shared = None
        ep_sig = hashlib.sha256(str(a.endpoint or "").encode()).hexdigest()[:12]
        for arm in arms:
            sg = S.Signer(runner, key=key, out=os.path.join(out, arm), session="mrtrial-" + arm, meta={"mech_class": a.mech, "endpoint_sha12": ep_sig, "mr_trial": arm})
            if shared is not None: sg.baselines, sg.views = shared
            t0 = time.time(); r0 = sg.runs_total
            got = sg.sign_cids([c["cid"] for c in sel], cands, multi_read=(arm == "multi"))
            res[arm] = {"verdicts": got, "runs": sg.runs_total - r0, "sec": round(time.time() - t0, 1), "mr_stats": dict(sg.mr_stats),
                        "receipts": {c: {k: (sg.receipts.get(c) or {}).get(k) for k in ("modes", "runs", "multi_read")} for c in got}}
            if arm == "single": shared = (sg.baselines, sg.views)
        prior = (_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates") or {}
        rows = []
        for c in sel:
            r = {"cid": c["cid"], "writer": c["writer"], "reader_view": c["reader_view"], "prior": (prior.get(c["cid"]) or {}).get("verdict")}
            for arm in arms: r[arm] = res[arm]["verdicts"].get(c["cid"])
            mr = ((res.get("multi") or {}).get("receipts") or {}).get(c["cid"]) or {}
            r["mr_pos"] = ((mr.get("multi_read") or {}) or {}).get("pos"); r["mr_fallback"] = "multi" in arms and not mr.get("multi_read")
            rows.append(r)
        pol = lambda v: "pos" if v in ("dep", "precondition") else ("neg" if v in ("no_dep", "random") else v)
        both = [r for r in rows if r.get("single") and r.get("multi")]
        agree = [r for r in both if pol(r["single"]) == pol(r["multi"])]
        summ = {"n": len(rows), "agree": len(agree), "agree_rate": round(len(agree) / max(1, len(both)), 3),
                "disagree": [r for r in both if pol(r["single"]) != pol(r["multi"])],
                "vs_prior": {arm: sum(1 for r in rows if r.get("prior") in ("dep", "no_dep") and pol(r.get(arm)) == pol(r["prior"])) for arm in arms},
                "n_prior": sum(1 for r in rows if r.get("prior") in ("dep", "no_dep")),
                "arms": {arm: {k: res[arm][k] for k in ("runs", "sec", "mr_stats")} for arm in arms},
                "multi_signed_by_multi_read": sum(1 for r in rows if r.get("multi") and not r["mr_fallback"])}
        json.dump({"summary": summ, "rows": rows, "plan": plan}, open(os.path.join(out, "compare.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        print(json.dumps({k: v for k, v in summ.items() if k != "disagree"}, ensure_ascii=False, indent=1))
        print("mr_trial: 不一致 %d 条 → %s" % (len(summ["disagree"]), os.path.join(out, "compare.json")))
        return 0
    finally:
        if os.path.exists(lock): os.remove(lock)


if __name__ == "__main__":
    sys.exit(main())
