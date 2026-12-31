#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, copy, hashlib, importlib, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_contract as OC
import gen_heldout as GH
import heldout_common as HC
import mech_base as _MB

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def steps_sig(steps): return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

def try_sign(rec):
    import contextlib, io
    try:
        import probe as P
        with contextlib.redirect_stdout(io.StringIO()): return P.sign(rec), None
    except SystemExit: return None, "gates 不在权威目录(CANON_GATES),未签名"
    except Exception as e: return None, repr(e)[:120]

def load_cands(P, ledger):
    raw = json.load(open(P(ledger), encoding="utf-8")); return raw, (raw["tasks"] if isinstance(raw, dict) else raw)

def controls_for(t, spec, enter_of):
    steps = t["clean_steps"]; base = list(enumerate(steps)); pt = spec.get("point"); out = []
    if pt == "A":
        combo = list(spec.get("steps") or [])
        for keep in combo: out.append(("A_only_%d" % keep, [(i, s) for i, s in base if i not in combo or i == keep]))
    elif pt == "B":
        (a0, a1), (b0, b1) = spec["blocks"][0], spec["blocks"][1]
        out.append(("B_swapped", base[:a0] + base[b0:b1 + 1] + base[a1 + 1:b0] + base[a0:a1 + 1] + base[b1 + 1:]))
    elif pt == "C":
        rep = list(spec.get("steps") or [])[1:]
        out.append(("C_once", [(i, s) for i, s in base if i not in rep]))
    elif pt == "D":
        ctx = sorted(spec.get("steps") or []); tg = spec["target"]
        if tg in ctx: return out
        lo = min(ctx + [tg]); hi = max(ctx + [tg])
        mid = [x for x in base[lo:hi + 1] if x[0] not in ctx and x[0] != tg]
        out.append(("D_clean", base[:lo] + [x for x in mid if x[0] < tg] + [base[tg]] + [x for x in mid if x[0] > tg] + [base[i] for i in ctx] + base[hi + 1:]))
    elif pt == "E":
        e = spec["step"]; ent = enter_of(t, e)
        out.append(("E_stateless", [(None, dict(s)) for s in ent] + base[e + 1:]))
    elif pt == "F":
        if spec.get("alt"):
            i0 = spec["step"]; out.append(("F_alt_upstream", [(i, ({"op": s["op"], "args": dict(s.get("args") or {}, **spec["alt"])} if i == i0 else s)) for i, s in base]))
        elif spec.get("drop"):
            out.append(("F_no_upstream", [(i, s) for i, s in base if i not in set(spec["drop"])]))
    return out

def relevant_from(spec):
    idx = list(spec.get("steps") or []) + [i for b in (spec.get("blocks") or []) for i in b] + [spec[k] for k in ("step", "target") if isinstance(spec.get(k), int)] + list(spec.get("drop") or [])
    return max(idx) if idx else 0

def map_at(at, orig_idx):
    if at <= 0: return 0
    pos = {o: p for p, o in enumerate(orig_idx) if o is not None}
    for k in range(at - 1, -1, -1):
        if k in pos: return pos[k] + 1
    return 0

def cmd_plan(app, a):
    P = lambda *x: os.path.join(app, *x); _, C = load_cands(P, a.ledger)
    catp = P("exploration", "heldout", "catalog.json"); cat = json.load(open(catp, encoding="utf-8")) if os.path.exists(catp) else {"pages": {}}
    def enter_of(t, e):
        pg = (t.get("step_pages") or [None] * len(t["clean_steps"]))[e]
        ent = ((cat["pages"].get(pg) or {}).get("enter")) if pg else None
        if ent is not None: return ent
        lead = []
        for s in t["clean_steps"]:
            if s.get("op") in set(a.nav_ops): lead.append(s)
            else: break
        return lead
    ctl = []
    for t in C:
        if a.only_src and t.get("src") != a.only_src: continue
        for k, spec in enumerate(t.get("logic_spec") or []):
            if spec.get("point") not in (t.get("logic_points_declared") or t.get("logic_points") or []): continue
            for kind, lst in controls_for(t, spec, enter_of):
                cid = "%s__%s%d_%s" % (t["id"], spec["point"], k + 1, kind)
                ctl.append({"id": cid, "of": t["id"], "point": spec["point"], "spec_idx": k, "kind": kind, "relevant_from": relevant_from(spec),
                            "clean_steps": [s for _, s in lst], "orig_idx": [o for o, _ in lst], "tests": []})
    os.makedirs(P("exploration", "heldout"), exist_ok=True); cp = P("exploration", "heldout", "logic_controls.json")
    mine = {t["id"] for t in C}; old = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else []
    ctl = [c for c in old if c["of"] not in mine] + ctl
    json.dump(ctl, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("probe_logic plan: %d controls for %d tasks %s" % (len(ctl), len({c["of"] for c in ctl}), dict(collections.Counter(c["point"] for c in ctl))))

def cmd_run(app, a):
    P = lambda *x: os.path.join(app, *x)
    ctl = json.load(open(P("exploration", "heldout", "logic_controls.json"), encoding="utf-8"))
    only = set(a.only.split(",")) if a.only else None
    sys.path.insert(0, app); sys.path.insert(0, P("mech")); sys.path.insert(0, P("tools"))
    lock = P(a.lock)
    if os.path.exists(lock):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive: print("probe_logic: target VM busy pid", pid); sys.exit(3)
    os.makedirs(os.path.dirname(lock), exist_ok=True); open(lock, "w").write(str(os.getpid()))
    od = P("exploration", "heldout", "logic_probe", "runs"); os.makedirs(od, exist_ok=True)
    try:
        mod, cls = a.mech.split(":"); m = getattr(importlib.import_module(mod), cls)(a.endpoint)
        import read_stable as RS; m = RS.wrap(m, app, tool="probe_logic")
        for c in ctl:
            if only and c["of"] not in only and c["id"] not in only: continue
            fp = os.path.join(od, c["id"] + ".json"); sig = steps_sig(c["clean_steps"])
            if a.skip_fresh and os.path.exists(fp):
                try: old = json.load(open(fp, encoding="utf-8"))
                except Exception: old = {}
                if old.get("steps_sig") == sig and len(old.get("runs") or []) >= a.runs and all(not r.get("op_errors") for r in old["runs"]): print("  [%s] fresh, skip" % c["id"], flush=True); continue
            runs = []
            def one_run(i):
                if m._ws: m._ws.ctx(task=c["id"], run=i); m._ws.only_steps = RS.ctl_assert_steps(c, P)
                if hasattr(m, "health") and not m.health():
                    print("  [%s] health false → heal" % c["id"], flush=True); getattr(m, "heal", lambda: None)()
                sh = a.clock_shift_days if i >= 1 else 0
                shifted, cinfo = _MB.clock_begin(m, i, a.clock_shift_days)
                lay = i >= 1 and getattr(m, "perturb_layout", lambda on: False)(True)
                try:
                    m.prepare(c); t0 = time.time(); states, errs = m.replay(c)
                finally:
                    if shifted: cinfo["restored"] = _MB.clock_end(m, shifted, sh, cinfo)
                    if lay: m.perturb_layout(False)
                runs.append(dict({"states": states, "op_errors": errs, "dt": time.time() - t0}, **({"clock_shift_days": sh} if shifted else {}), **({"clock": cinfo} if cinfo.get("mode") else {}), **({"wait_stable": m._ws.take()} if m._ws else {})))
                print("  [%s] run%d states=%d op_errors=%s" % (c["id"], i, len(states), [(e.get("i"), e.get("op"), (e.get("err") or "")[:60]) for e in errs]), flush=True)
            for i in range(a.runs): one_run(i)
            need = min(a.runs, a.min_runs)
            n_clean = lambda: sum(1 for r in runs if not r.get("op_errors") and len(r.get("states") or []) == len(c["clean_steps"]) + 1)
            for _ in range(max(0, int(a.retry_dirty))):
                if n_clean() >= need: break
                print("  [%s] 干净趟 %d/%d(op 抖动)→ 补跑一趟" % (c["id"], n_clean(), need), flush=True)
                one_run(len(runs))
            json.dump({"id": c["id"], "of": c["of"], "runs": runs, "steps_sig": sig, "ts": time.time(), "probe_logic_sha256": sha(__file__)}, open(fp, "w", encoding="utf-8"), ensure_ascii=False)
    finally:
        if os.path.exists(lock): os.remove(lock)

def clean_runs(path, n_steps):
    if not os.path.exists(path): return None
    o = json.load(open(path, encoding="utf-8"))
    return [r["states"] for r in o.get("runs") or [] if not r.get("op_errors") and len(r.get("states") or []) == n_steps + 1]

def eval_test(tt, states, at_map=None):
    S = [{"snap": s if isinstance(s, dict) else {}, "show": set()} for s in states]
    for x in (tt.get("gate") or []) + (tt.get("logic") or []):
        at = int(x["at"]); fr = x.get("from")
        i = at_map(at) if at_map else at; j = (at_map(int(fr)) if at_map else int(fr)) if fr is not None else i - 1
        if i <= 0 or i >= len(S): return False
        if not OC.eval_assert(x, S[max(0, j)], S[i]): return False
    return True

def task_verdict(t, ctl_of, P, min_runs):
    orig = clean_runs(P("oracle_generation_probe", t["id"] + ".json"), len(t["clean_steps"]))
    if not orig or len(orig) < min_runs: return None, "no_orig_probe"
    tests = [tt for tt in t["tests"] if tt.get("rt") not in ("setup", "void") and not any(x.get("value") == "$GT" for x in tt.get("logic") or [])]
    if not tests: return None, "unfilled_or_no_tests"
    ok_orig = {tt["id"] for tt in tests if all(eval_test(tt, r) for r in orig)}
    res = {}; by_spec = {}
    for c in ctl_of.get(t["id"], []):
        pr = res.setdefault(c["point"], {"effective": False, "controls": {}})
        bs = by_spec.setdefault(c.get("spec_idx"), {"point": c["point"], "effective": False, "controls": []}); bs["controls"].append(c["id"])
        rp_ = P("exploration", "heldout", "logic_probe", "runs", c["id"] + ".json")
        cr = clean_runs(rp_, len(c["clean_steps"]))
        if (not cr or len(cr) < min_runs) and os.path.exists(rp_):
            ro = json.load(open(rp_, encoding="utf-8"))
            if ro.get("steps_sig") == steps_sig(c["clean_steps"]) and len(ro.get("runs") or []) >= min_runs and all(r.get("op_errors") for r in ro["runs"]):
                pr["controls"][c["id"]] = {"kind": c["kind"], "status": "not_executable", "errs": [(e.get("i"), e.get("op")) for e in ro["runs"][0]["op_errors"][:3]]}; continue
        if not cr or len(cr) < min_runs: pr["controls"][c["id"]] = {"kind": c["kind"], "status": "no_run"}; continue
        amap = lambda at, oi=c["orig_idx"]: map_at(at, oi)
        killed = []; vals = {}; unstable = []
        for tt in tests:
            if tt["id"] not in ok_orig: continue
            if min(int(x["at"]) for x in tt.get("logic") or [{"at": 0}]) - 1 < c["relevant_from"]: continue
            outs = [eval_test(tt, r, amap) for r in cr]
            if len(set(outs)) > 1: unstable.append(tt["id"]); continue
            if not outs[0]:
                killed.append(tt["id"])
                vals[tt["id"]] = {x["path"]: [x.get("value"), OC.get_path(cr[0][amap(int(x["at"]))], x["path"])] for x in tt["logic"] if x.get("kind") == "value" and x.get("path")}
        pr["controls"][c["id"]] = {"kind": c["kind"], "status": "ok", "killed": killed, "unstable": unstable, "values": vals}
        if killed: pr["effective"] = True; bs["effective"] = True
    res["_by_spec"] = by_spec
    return res, None

def cmd_check(app, a):
    P = lambda *x: os.path.join(app, *x); raw, C = load_cands(P, a.ledger)
    ctl = json.load(open(P("exploration", "heldout", "logic_controls.json"), encoding="utf-8")); ctl_of = collections.defaultdict(list)
    for c in ctl: ctl_of[c["of"]].append(c)
    rd = P("exploration", "heldout", "logic_probe"); os.makedirs(rd, exist_ok=True)
    tcp = P("tier_config.json"); tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    stats = collections.Counter(); dropped = []; keep = []
    for t in C:
        if (a.only_src and t.get("src") != a.only_src) or t.get("inj_of"): keep.append(t); continue
        res, why = task_verdict(t, ctl_of, P, a.min_runs)
        if res is None: stats[why] += 1; keep.append(t); print("  [%s] skip: %s" % (t["id"], why)); continue
        by_spec = res.pop("_by_spec", {})
        declared = t.get("logic_points_declared") or t.get("logic_points") or []
        eff = sorted(p for p in declared if (res.get(p) or {}).get("effective"))
        pending = [p for p in declared if any(v["status"] == "no_run" for v in ((res.get(p) or {}).get("controls") or {}).values())]
        rec = {"task": t["id"], "steps_sig": steps_sig(t["clean_steps"]), "declared": declared, "effective": eff, "points": res, "pending": pending,
               "by_spec": {str(k): v for k, v in by_spec.items()},
               "probe_logic_sha256": sha(__file__), "ts": time.time()}
        rec["sig"], rec["unsigned"] = try_sign(rec)
        rp = os.path.join(rd, t["id"] + ".json"); json.dump(rec, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        stats["tasks"] += 1; stats["points_declared"] += len(declared); stats["points_effective"] += len(eff); stats["pending"] += bool(pending)
        if pending: keep.append(t); continue
        if a.apply:
            t["logic_points"] = eff; t["logic_probe"] = {p: os.path.relpath(rp, app) for p in eff}
            for p in eff:
                done = False
                for cid, cv in res[p]["controls"].items():
                    for tid_ in cv.get("killed") or []:
                        tt = next(x for x in t["tests"] if x["id"] == tid_)
                        for x in list(tt["logic"]):
                            if x.get("op") not in ("eq", "set_eq") or not x.get("path"): continue
                            ov, cvv = (cv["values"].get(tid_) or {}).get(x["path"], [None, None])
                            if cvv is not None and J(cvv) != J(x.get("value")) and not any(y.get("src") == "logic_probe" and y.get("point") == p for y in tt["logic"]):
                                tt["logic"].append({"kind": "value", "path": x["path"], "op": "ne", "value": cvv, "at": x["at"], "src": "logic_probe", "point": p, "control": cid}); done = True; break
                        if done: break
                    if done: break
            if not eff: dropped.append({"task": t, "why": ["logic_not_effective"], "by": "probe_logic"}); continue
            for k, sp in enumerate(t.get("logic_spec") or []): sp["signed"] = bool((by_spec.get(k) or {}).get("effective"))
            mp = int(HC.cfg(tc, "heldout_min_points")); ns = HC.n_signed(t)
            if ns < mp: dropped.append({"task": t, "why": ["logic_points_lt_min:%d<%d" % (ns, mp)], "by": "probe_logic"}); stats["dropped_lt_min"] += 1; continue
            if t.get("chain") is True:
                ok, why_c = HC.chain_verdict(t, tc)
                if ok: t["chain_verified"] = True; stats["chain_verified"] += 1
                else: t["chain"] = False; t["chain_verified"] = False; t["chain_demoted"] = why_c; stats["chain_demoted"] += 1
        keep.append(t)
    print("probe_logic check:", J(dict(stats)), "dropped=%d" % len(dropped))
    if a.apply:
        dp = P("logs", "heldout_dropped.json"); old = json.load(open(dp, encoding="utf-8")) if os.path.exists(dp) else []
        json.dump(old + dropped, open(dp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(dict(raw, tasks=keep) if isinstance(raw, dict) else keep, open(P(a.ledger), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("applied → %s(kept %d)" % (a.ledger, len(keep)))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["plan", "run", "check"]); ap.add_argument("--app", default=".")
    ap.add_argument("--ledger", default="tasks/heldout_candidates.json"); ap.add_argument("--only-src", default=None)
    ap.add_argument("--mech", default=None); ap.add_argument("--endpoint", default=None); ap.add_argument("--runs", type=int, default=2); ap.add_argument("--only", default=None)
    ap.add_argument("--skip-fresh", action="store_true"); ap.add_argument("--lock", default="logs/record.lock"); ap.add_argument("--min-runs", type=int, default=2); ap.add_argument("--clock-shift-days", type=int, default=1)
    ap.add_argument("--retry-dirty", type=int, default=2, help="对照趟 op 抖动导致干净趟 < --min-runs 时最多补跑几趟(0 = 不补)")
    ap.add_argument("--nav-ops", default="nav_logo,nav_menu,home", help="plan:catalog 没有进页步时,任务开头连续的这些 op 作为 E 对照的进页步"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); a.nav_ops = a.nav_ops.split(","); app = os.path.abspath(a.app); OC.use_app(app); OC.heldout_process()
    if a.cmd == "run" and (not a.mech or not a.endpoint): print("run 需要 --mech/--endpoint"); sys.exit(2)
    {"plan": cmd_plan, "run": cmd_run, "check": cmd_check}[a.cmd](app, a)
if __name__ == "__main__": main()
