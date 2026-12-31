#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import hashlib, argparse, json, os, sys, time
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--ids", required=True); ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--ledger", default="tasks/ledger.json"); ap.add_argument("--out-dir", default="oracle_generation_probe"); ap.add_argument("--endpoint", default=None); ap.add_argument("--mech", default="mech.app_mech:AppMech", help="module:Class")
    ap.add_argument("--lock", default="logs/record.lock", help="互斥锁文件(相对 --app)")
    ap.add_argument("--skip-fresh", action="store_true", help="跳过已有同 steps_sig、同 driver_sig、runs 数够且 op_errors 为空的 probe 文件(长跑可中断续跑)")
    ap.add_argument("--driver-files", default="guest/*.py,mech/*.py", help="driver_sig 取这些文件内容的 sha(逗号分隔 glob);driver 改了 → 旧 probe 视为过期")
    ap.add_argument("--clock-shift-days", type=int, default=1, help="第 2 趟起系统时钟拨快的天数(0 = 不平移)")
    ap.add_argument("--no-layout-perturb", action="store_true", help="第 2 趟不做版面扰动(mech.perturb_layout;未实现的 mech 本来就不扰动)")
    ap.add_argument("--accept-driver-sigs", default=None, help="逗号分隔:这些旧 driver_sig 的 probe 也算新鲜(driver 改动已确认不影响这些任务的快照语义;受影响任务应先挪走)")
    a = ap.parse_args(); app = os.path.abspath(a.app); sys.path.insert(0, app); sys.path.insert(0, os.path.join(app, "mech")); sys.path.insert(0, os.path.join(app, "tools"))
    lock = os.path.join(app, a.lock)
    if os.path.exists(lock):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive: print("probe_states: target VM busy (record.lock pid %d)" % pid); sys.exit(3)
    open(lock, "w").write(str(os.getpid()))
    try:
        import importlib; mod, cls = a.mech.split(":"); drv_cls = getattr(importlib.import_module(mod), cls); m = drv_cls(a.endpoint)
        import mech_base as _MB
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import read_stable as RS; m = RS.wrap(m, app, tool="probe_states")   # pre-read wait_stable
        tasks = {t["id"]: t for t in json.load(open(os.path.join(app, a.ledger), encoding="utf-8"))}
        od = os.path.join(app, a.out_dir); os.makedirs(od, exist_ok=True)
        import glob as _g; dh = hashlib.sha256()
        for pat in a.driver_files.split(","):
            for f in sorted(_g.glob(os.path.join(app, pat.strip()))): dh.update(open(f, "rb").read())
        driver_sig = dh.hexdigest()[:16]
        for tid in a.ids.split(","):
            t = tasks[tid]; runs = []
            sig = hashlib.sha256(json.dumps(t["clean_steps"], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
            if a.skip_fresh and os.path.exists(os.path.join(od, tid + ".json")):
                try: old = json.load(open(os.path.join(od, tid + ".json"), encoding="utf-8"))
                except Exception: old = {}
                sig_ok = old.get("driver_sig") == driver_sig or (a.accept_driver_sigs and old.get("driver_sig") in a.accept_driver_sigs.split(","))
                if old.get("steps_sig") == sig and sig_ok and len(old.get("runs") or []) >= a.runs and all(not r.get("op_errors") for r in old["runs"]) and not any("_err" in st_ for r in old["runs"] for st_ in r.get("states") or []):
                    print("  [%s] fresh, skip" % tid, flush=True); continue
            for i in range(a.runs):
                if m._ws: m._ws.ctx(task=tid, run=i); m._ws.only_steps = RS.assert_steps(t)
                if not m.health(): print("  [%s] health false" % tid, flush=True)
                sh = a.clock_shift_days if i >= 1 else 0
                shifted, cinfo = _MB.clock_begin(m, i, a.clock_shift_days)
                lay = i >= 1 and not a.no_layout_perturb and getattr(m, "perturb_layout", lambda on: False)(True)
                try:
                    m.prepare(t); t0 = time.time(); states, errs = m.replay(t)
                finally:
                    if shifted: cinfo["restored"] = _MB.clock_end(m, shifted, sh, cinfo)
                    if lay: m.perturb_layout(False)
                _wst = m._ws.take() if m._ws else None
                _b = _MB.op_err_base(errs, drv_cls)
                if _b is None and errs and any(isinstance(x, dict) and x.get("rule") == "R1-mode" and x.get("why") == "stepwise" for x in ((_wst or {}).get("events") or [])):
                    _b = 0
                runs.append(dict({"states": states, "op_errors": errs, "dt": time.time() - t0, "t0": None}, **({"op_err_base": _b} if _b is not None else {}), **({"clock_shift_days": sh} if shifted else ({"clock_shift_failed": sh} if sh else {})), **({"clock": cinfo} if cinfo.get("mode") else {}), **({"layout_perturbed": True} if lay else {}), **({"wait_stable": _wst} if m._ws else {})))
                print("  [%s] run%d states=%d op_errors=%s" % (tid, i, len(states), [(e.get("i"), e.get("op"), (e.get("err") or "")[:60]) for e in errs]), flush=True)
            json.dump({"id": tid, "runs": runs, "ts": time.time(), "probe": True, "steps_sig": sig, "driver_sig": driver_sig}, open(os.path.join(od, tid + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    finally:
        if os.path.exists(lock): os.remove(lock)
if __name__ == "__main__": main()
