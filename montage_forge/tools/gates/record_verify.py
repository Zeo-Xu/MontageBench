#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]  # tools/{lib,heldout,gates}
import argparse, importlib, json, os, sys, time
try: sys.stdout.reconfigure(line_buffering=True)
except Exception: pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_pass, oracle_contract as oc
import demos as DM
try: import frames_check as fc
except Exception: fc = None

def _fc_check(mp4, states, t0, **kw):
    return fc.check(mp4, states, t0, **kw)

def _run_once(mech, task, log, reveal=None, tc=None):
    if reveal is not None:
        import reveal_hook as _RH
        _RH.arm(mech, task, reveal, tc)
        try: return _run_once(mech, task, log)
        finally: mech._mf_reveal_last = _RH.disarm(mech)
    t0 = time.time(); states = []; errs = []
    if hasattr(type(mech), "replay") and type(mech).replay is not __import__("mech_base").Mechanic.replay:
        snaps, errs = mech.replay(task); derive = getattr(type(mech), "showing_from_snapshot", None)
        for sn in snaps or []:
            sn = sn if isinstance(sn, dict) else {}; show = set()
            if derive:
                try: show = set(derive(sn) or [])
                except Exception: pass
            states.append({"snap": sn, "show": show})
        for e in errs or []: log.append("op %s exc %s" % (e.get("op"), e.get("err")))
        return states, list(errs or []), time.time() - t0
    mech.reset()
    states.append({"snap": mech.snapshot() or {}, "show": set(mech.showing() or [])})
    for i, s in enumerate(task.get("clean_steps", [])):
        try: mech.do(s.get("op"), s.get("args") or {})
        except Exception as e: errs.append({"i": i, "op": s.get("op"), "err": repr(e)[:200]}); log.append("op %s exc %r" % (s.get("op"), e))
        states.append({"snap": mech.snapshot() or {}, "show": set(mech.showing() or [])})
    return states, errs, time.time() - t0

def _eval(task, states):
    res = {}
    if hasattr(oc, "set_task"): oc.set_task(task)
    for t in task.get("tests") or []:
        def ev(a):
            i = int(a.get("at", len(states) - 1)); i = max(1, min(i, len(states) - 1)); j = int(a.get("from", i - 1)); j = max(0, min(j, i - 1))
            return oc.eval_assert(a, states[j], states[i])
        lg_ = [a for a in (t.get("logic") or []) if a.get("kind") != "pin"]
        g = [ev(a) for a in (t.get("gate") or [])]; l = [ev(a) for a in lg_]
        res[t["id"]] = {"gate": all(g), "logic": all(l) and bool(l), "score": 1 if (all(g) and all(l) and l) else 0, "detail": {"gate": g, "logic": l}}
    return res

def _states_from_json(og_runs, derive=None):
    out = []
    for r in og_runs:
        sts = []
        for s in (r.get("states") or []):
            snap = s if isinstance(s, dict) else {}
            show = set(snap.get("_show") or [])
            if not show and derive:
                try: show = set(derive(snap) or [])
                except Exception: pass
            sts.append({"snap": snap, "show": show})
        out.append(sts)
    return out

def _steps_sig(task):
    import hashlib
    return hashlib.sha256(json.dumps(task.get("clean_steps"), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

def _driver_sig(app, patterns):
    import glob as _g, hashlib
    dh = hashlib.sha256()
    for pat in patterns.split(","):
        for f in sorted(_g.glob(os.path.join(app, pat.strip()))): dh.update(open(f, "rb").read())
    return dh.hexdigest()[:16]

def _prior_runs(path, task, driver_sig, accept_sigs):
    if not os.path.exists(path): return [], None
    try: pr = json.load(open(path, encoding="utf-8"))
    except Exception as e: return [], "unreadable %s" % e
    if pr.get("steps_sig") != _steps_sig(task): return [], "steps_sig 不符(任务步骤改过)"
    if pr.get("driver_sig") != driver_sig and pr.get("driver_sig") not in accept_sigs and not (pr.get("driver_sig") is None and "none" in accept_sigs): return [], "driver_sig 不符(Mechanic 改过;确认不影响快照可用 --prior-accept-driver-sigs <sig>|none)"
    runs = pr.get("runs") or []
    if any(r.get("op_errors") for r in runs) or any("_err" in (st or {}) for r in runs for st in (r.get("states") or [])): return [], "probe 有 op_errors/_err 快照"
    return [dict(r, src="prior:" + os.path.basename(os.path.dirname(path))) for r in runs], None

def _freeze(task, results, runs_errs, min_tests):
    frozen = []; rj = {}
    def steps_of(tt):
        m = 0
        for a in (tt.get("gate") or []) + (tt.get("logic") or []): m = max(m, int(a.get("at", 0)))
        return m
    for tt in task.get("tests") or []:
        tid = tt["id"]
        if tt.get("rt") == "setup": rj[tid] = {"reason": "setup(铺垫,不计分)"}; continue
        if tt.get("rt") != "valid": rj[tid] = {"reason": "redteam void/unset"}; continue
        sc = [r.get(tid, {}).get("score", 0) for r in results]
        if sc and all(s == 1 for s in sc): frozen.append(tid); continue
        upto = steps_of(tt)
        rel = [e for es in runs_errs for e in es if isinstance(e, dict) and int(e.get("i", -1)) + 1 <= upto] or [e for es in runs_errs for e in es if not isinstance(e, dict)]
        rj[tid] = {"reason": "error" if rel else ("flaky" if any(sc) else "failed"), "scores": sc, "detail": [r.get(tid) for r in results], "ops_log": rel[:5]}
    return frozen, rj

def _atomic_json(path, obj, indent=None):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=indent)
    os.replace(tmp, path)

DEV_FILE = "logs/showcase/approved_gate_deviations.json"


def _gate2_or_approved_deviation(app):
    import hashlib, re as _re
    ok, msg = gate_pass.verify(2, app)
    if ok: return None
    def bad(why): print("[record_verify] gate2 未通过且不能按已批准偏差放行:%s(gate_pass: %s)" % (why, msg)); sys.exit(2)
    rp = os.path.join(app, "gate_pass_2.json")
    if not os.path.exists(rp): bad("gate_pass_2.json 不存在")
    rec = json.load(open(rp, encoding="utf-8"))
    if rec.get("result") != "FAIL": bad("gate_pass_2 result=%s" % rec.get("result"))
    G = os.path.dirname(os.path.abspath(gate_pass.__file__))
    w2 = rec.get("writer")
    if w2 not in gate_pass.writers(2) or rec.get("writer_sha256") not in gate_pass.accepted_shas(app, w2)[0]: bad("gate2 FAIL 记录的 writer / writer sha 与当前阶段 2 门脚本不符(门脚本改过,先重跑 gate2)")
    if rec.get("gate_pass_sha256") not in gate_pass.accepted_shas(app, "gate_pass.py")[0]: bad("gate_pass.py 在 gate2 运行后改过")
    cur = {}
    for rel in gate_pass.inputs_for(2, w2):
        cur[rel] = gate_pass.input_sha(app, rel)
        if cur[rel] != (rec.get("inputs") or {}).get(rel, {}).get("sha256"): bad("gate2 运行后输入 %s 变了(先重跑 gate2)" % rel)
    if rec.get("nonce") != gate_pass._nonce(rec.get("writer_sha256"), cur, rec.get("ts")): bad("gate_pass_2 nonce 不符")
    dp = os.path.join(app, DEV_FILE)
    if not os.path.exists(dp): bad("没有已批准偏差清单 %s" % DEV_FILE)
    dv = json.load(open(dp, encoding="utf-8")); lp = os.path.join(app, str(dv.get("gate2_log") or ""))
    if not dv.get("gate2_log") or not os.path.isfile(lp): bad("偏差清单的 gate2_log 不存在")
    if os.path.getmtime(lp) < os.path.getmtime(os.path.join(app, "tasks", "ledger.json")): bad("gate2 日志早于 tasks/ledger.json(不是这次 gate2 的输出)")
    txt = open(lp, encoding="utf-8", errors="replace").read()
    m = _re.search(r"(?:check_done_deps|showcase_gate2): FAIL \((\d+)\)\n((?:  - .*\n?)+)", txt)
    if not m or "result= FAIL" not in txt: bad("gate2 日志不是阶段 2 门脚本的 FAIL 运行")
    lines = [l[4:] for l in m.group(2).splitlines() if l.startswith("  - ")]
    if len(lines) != int(m.group(1)): bad("FAIL 计数 %s ≠ 列出的行 %d" % (m.group(1), len(lines)))
    rows = []
    for l in lines:
        hit = [d for d in dv.get("deviations") or [] if _re.search(d.get("match") or "(?!)", l)]
        d = hit[0] if hit else None
        okd = bool(d) and d.get("status") == "approved" and bool(str(d.get("ruling") or "").strip())
        rows.append({"line": l[:160], "deviation": (d or {}).get("id"), "status": (d or {}).get("status", "UNLISTED"), "approved": okd})
    nb = [r for r in rows if not r["approved"]]
    if nb: bad("%d 条失败行不在已批准偏差里:%s" % (len(nb), [r["line"][:80] for r in nb[:4]]))
    print("[record_verify] gate2 FAIL,%d 条失败行全部在人工复核已批准偏差里(%s)→ 按已批准偏差放行" % (len(rows), DEV_FILE))
    return {"mode": "FAIL_BY_APPROVED_DEVIATION", "note": "按已批准偏差放行", "deviations_file": DEV_FILE,
            "deviations_sha256": hashlib.sha256(open(dp, "rb").read()).hexdigest(), "gate2_log": dv.get("gate2_log"),
            "gate2_log_sha256": hashlib.sha256(open(lp, "rb").read()).hexdigest(), "gate2_nonce": rec.get("nonce"), "lines": rows}


def _rebuild_og_from_probe(app, tasks_all, deferred, probe_dir, driver_sig, accept, derive, min_tests, runs_need, orc):
    built, missing = [], []
    for t in tasks_all:
        if t["id"] in deferred or t.get("src") != "heldout" or t.get("inj_of"): continue
        tid = t["id"]
        pr, why = _prior_runs(os.path.join(app, probe_dir, tid + ".json"), t, driver_sig, accept)
        if len(pr) < runs_need:
            if not os.path.exists(os.path.join(orc, tid + ".json")): missing.append((tid, "可用 probe 次数 %d < %d%s" % (len(pr), runs_need, ";" + why if why else "")))
            continue
        runs = [{"states": _states_from_json([p_], derive)[0], "op_errors": p_.get("op_errors") or [], "dt": p_.get("dt"), "t0": p_.get("t0"), "src": p_.get("src")} for p_ in pr]
        results = [_eval(t, r["states"]) for r in runs]
        frozen, rj = _freeze(t, results, [r["op_errors"] for r in runs], min_tests)
        og = {"id": tid, "objective": t.get("objective"), "twin_of": t.get("twin_of"), "n_steps": len(t.get("clean_steps") or []),
              "runs": [dict({"states": [dict(s["snap"], _show=sorted(s["show"])) for s in r["states"]], "op_errors": r["op_errors"], "dt": r["dt"], "t0": r["t0"]}, **({"src": r["src"]} if r.get("src") else {})) for r in runs],
              "results": results, "frozen": frozen, "rejects": rj, "frames_check": None, "video": None, "ts": time.time(), "rebuilt_from": probe_dir}
        _atomic_json(os.path.join(orc, tid + ".json"), og); built.append(tid)
    return built, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="."); ap.add_argument("--mech", required=True); ap.add_argument("--endpoint", required=True)
    ap.add_argument("--runs", type=int, default=2, help="冻结所需总次数(含 --prior-dir 里可用的 probe 次数);默认 2"); ap.add_argument("--ledger", default="tasks/ledger.json"); ap.add_argument("--min-tests", type=int, default=3)
    ap.add_argument("--prior-dir", default=None, help="probe_states 输出目录(如 oracle_generation_probe):同 steps_sig/driver_sig、无 op 错的 probe 次数算作前几次,只补跑差额")
    ap.add_argument("--prior-driver-files", default="guest/*.py,mech/*.py", help="driver_sig 取这些文件(与 probe_states --driver-files 一致)")
    ap.add_argument("--prior-accept-driver-sigs", default="", help="逗号分隔:这些旧 driver_sig 的 probe 也可用(Mechanic 改动已确认不影响这些任务的快照)")
    ap.add_argument("--only", default=None); ap.add_argument("--force", action="store_true"); ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--pausable", action="store_true"); ap.add_argument("--seal", action="store_true", help="不跑真机,只从 oracle_generation 重建 manifest 并判门")
    ap.add_argument("--rebuild-og-from-probe", action="store_true", help="(配合 --seal)先从 --prior-dir(缺省 oracle_generation_probe)里 steps_sig / driver_sig 相同的 probe 离线重建 held-out 的 oracle_generation(不起 VM);缺的题显式列出并判门失败")
    ap.add_argument("--tier3-min-tests", type=int, default=1, help="tier=cross_feature 任务的冻结 test 下限(主干用 --min-tests)")
    ap.add_argument("--defer", default=None, help="搁置清单文件(每行一个任务 id);这些任务不跑、不计入判定、不进 manifest;记入 gate_pass_3.extra")
    ap.add_argument("--stamp-out", default=None, help="判卷版本戳另写一份到这里(冻结包目录;缺省只写 tasks/judge_version.json)")
    a = ap.parse_args(); app = os.path.abspath(a.app); oc.use_app(app)
    _tcp = os.path.join(app, "tier_config.json")
    _tc = json.load(open(_tcp, encoding="utf-8")) if os.path.exists(_tcp) else {}; import heldout_common as _HC; h_need = int(_HC.cfg(_tc, "heldout_min_valid"))
    gate2_dev = _gate2_or_approved_deviation(app)
    tasks_all = json.load(open(os.path.join(app, a.ledger), encoding="utf-8"))
    deferred = set(); defer_sha = None
    if a.defer:
        dp = os.path.join(app, a.defer); import hashlib
        deferred = {l.split("#")[0].strip() for l in open(dp, encoding="utf-8") if l.split("#")[0].strip()}; defer_sha = hashlib.sha256(open(dp, "rb").read()).hexdigest()[:16]
        print("record_verify: 搁置清单 %s → %d 任务不跑/不计/不进 manifest(sha %s)" % (a.defer, len(deferred), defer_sha))
    demos = os.path.join(app, "demos"); orc = os.path.join(app, "oracle_generation"); logs = os.path.join(app, "logs"); tdir = os.path.join(app, "tasks")
    for d in (demos, orc, logs, tdir): os.makedirs(d, exist_ok=True)
    lock = os.path.join(logs, "record.lock")
    if not a.seal:
        if os.path.exists(lock):
            try: pid = int(open(lock).read().strip() or 0)
            except Exception: pid = 0
            try:
                alive = pid > 0 and (os.kill(pid, 0) is None)
            except PermissionError:
                alive = True
            except OSError:
                alive = False
            if alive: print("record_verify: 另一进程 pid=%d 持锁 %s;同一 app 只能一个录制进程(manifest last-writer-wins)。" % (pid, lock)); sys.exit(3)
            print("record_verify: 发现残留锁(pid=%s 已死),接管续跑" % pid)
        open(lock, "w").write(str(os.getpid()))
    sys.path.insert(0, app); mod, cls = a.mech.split(":"); MechCls = getattr(importlib.import_module(mod), cls)
    mech = None if a.seal else MechCls(a.endpoint)
    import reveal_hook as _RH
    tc_rv = json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8")) if os.path.exists(os.path.join(app, "tier_config.json")) else {}
    rv_cfg = _RH.resolve(app, tc_rv)
    if not a.seal: print("record_verify: reveal %s(%s)" % ("开" if rv_cfg["on"] else "关", rv_cfg["why"]), flush=True)
    derive = getattr(MechCls, "showing_from_snapshot", None)
    tasks = [t for t in tasks_all if (not a.only or t["id"] in set(a.only.split(","))) and t["id"] not in deferred]
    logf = open(os.path.join(logs, "record.log"), "a")
    prior_dir = os.path.join(app, a.prior_dir) if a.prior_dir else None
    prior_sig = _driver_sig(app, a.prior_driver_files) if prior_dir else None
    prior_accept = {s for s in a.prior_accept_driver_sigs.split(",") if s}
    if prior_dir: print("record_verify: --prior-dir %s(driver_sig %s)→ 可用 probe 次数计入冻结,总次数 %d" % (a.prior_dir, prior_sig, a.runs), flush=True)
    try:
        for task in tasks:
            tid = task["id"]; is_std = not task.get("twin_of"); op = os.path.join(orc, tid + ".json"); mp4 = DM.find(app, tid) or DM.final_path(app, tid)   # spec
            want_video = is_std and not a.no_video and not a.seal
            if a.seal: continue
            if a.pausable:
                pf = os.path.join(logs, "record.pause"); w = 0
                while os.path.exists(pf):
                    if w == 0: print("  [pausable] logs/record.pause present — yielding Forge VM…", flush=True)
                    time.sleep(3); w += 3
            if not a.force and os.path.exists(op):
                og = json.load(open(op, encoding="utf-8")); need = a.tier3_min_tests if task.get("tier") == "cross_feature" else a.min_tests
                full = len(og.get("frozen") or []) >= (need if is_std else 1) and not any(v.get("reason") == "error" for v in (og.get("rejects") or {}).values())
                vid_ok = os.path.exists(mp4) and (og.get("frames_check") or {}).get("ok") and (og.get("ts") or 0) >= os.path.getmtime(mp4) - 5
                if full and (not want_video or vid_ok): print("skip", tid, flush=True); continue
            runs = []; frames = None; rv_armed = []; rv_last = None
            prior = []
            if prior_dir:
                prior, why = _prior_runs(os.path.join(prior_dir, tid + ".json"), task, prior_sig, prior_accept)
                if why: print("  [%s] prior 不可用:%s" % (tid, why), flush=True)
            n_new = max(a.runs - len(prior), 1 if want_video else 0)
            if prior: print("  [%s] prior %d 次 + 新跑 %d 次" % (tid, len(prior), n_new), flush=True)
            for i in range(n_new):
                record = want_video and i == 0
                for attempt in range(3 if record else 1):
                    if hasattr(mech, "health") and not mech.health(): print("  [%s] WARN health() false" % tid, flush=True)
                    if hasattr(mech, "prepare"):
                        try: mech.prepare(task)
                        except Exception as e: print("  [%s] prepare err %s" % (tid, e), flush=True)
                    t0 = None; log = []
                    if record:
                        try: t0 = mech.start_recording()
                        except Exception as e: print("  [%s] start_recording err %s" % (tid, e), flush=True); record = False
                    states, errs, dt = _run_once(mech, task, log, reveal=rv_cfg, tc=tc_rv)
                    rv_last = getattr(mech, "_mf_reveal_last", None)
                    video_bytes = None
                    if record:
                        try: video_bytes = mech.stop_recording()
                        except Exception as e: print("  [%s] stop_recording err %s" % (tid, e), flush=True)
                    r = {"states": states, "op_errors": errs, "dt": dt, "t0": t0}
                    print("  [%s] run%d states=%d op_errors=%d %.0fs%s" % (tid, i, len(states), len(errs), dt, " video=%dB" % len(video_bytes) if video_bytes else ""), flush=True)
                    if not record: break
                    got = bool(video_bytes) and b"moov" in video_bytes
                    mp4 = DM.attempt_path(app, tid, attempt)
                    if got: open(DM.ensure_dir(mp4), "wb").write(video_bytes)
                    else: print("  [%s] WARN mp4 missing/no moov" % tid, flush=True)
                    snaps = [s["snap"] for s in states]
                    frames = _fc_check(mp4, snaps, t0, keep_dir=os.path.join(orc, "frames", tid), slack=max(2.5, float(getattr(mech, "rec_t0_err", 0) or 0) + 1.5), steps=task.get("clean_steps")) if (got and fc) else {"ok": False, "why": ["no mp4" if not got else "frames_check 不可用"], "frames": []}
                    frames["attempt"] = attempt; print("  [%s] frames_check ok=%s %s" % (tid, frames["ok"], frames.get("why")), flush=True)
                    if frames["ok"]: mp4 = DM.promote(app, tid, mp4) or mp4; break
                    if os.path.exists(mp4): DM.reject(app, mp4, tid, attempt)
                runs.append(r); rv_armed.append(rv_last)
            for pr_ in prior:
                sts = _states_from_json([pr_], derive)[0]
                runs.append({"states": sts, "op_errors": pr_.get("op_errors") or [], "dt": pr_.get("dt"), "t0": pr_.get("t0"), "src": pr_.get("src")})
            results = [_eval(task, r["states"]) for r in runs]
            frozen, rj = _freeze(task, results, [r["op_errors"] for r in runs], a.min_tests)
            if want_video and not (frames or {}).get("ok"): frozen = []; rj["__video"] = {"reason": "error", "why": (frames or {}).get("why")}
            og = {"id": tid, "objective": task.get("objective"), "twin_of": task.get("twin_of"), "n_steps": len(task.get("clean_steps") or []),
                  "runs": [dict({"states": [dict(s["snap"], _show=sorted(s["show"])) for s in r["states"]], "op_errors": r["op_errors"], "dt": r["dt"], "t0": r["t0"]}, **({"src": r["src"]} if r.get("src") else {})) for r in runs],
                  "results": results, "frozen": frozen, "rejects": rj, "frames_check": frames, "video": (os.path.relpath(mp4, app) if os.path.exists(mp4) else None), "ts": time.time()}
            if rv_cfg.get("on"):
                import reveal_hook as _RH
                og["reveal"] = _RH.summary([[s["snap"] for s in r["states"]] for r in runs[:len(rv_armed)]], rv_armed, rv_cfg)
            _atomic_json(op, og)
            msg = "%s frozen=%d/%d rejects=%s" % (tid, len(frozen), len(task.get("tests") or []), {k: v["reason"] for k, v in rj.items()}); print("  " + msg, flush=True); logf.write(time.strftime("%F %T ") + msg + "\n"); logf.flush()
    finally:
        if not a.seal and os.path.exists(lock): os.remove(lock)
    og_missing = []; og_built = []
    if a.rebuild_og_from_probe:
        pdir = a.prior_dir or "oracle_generation_probe"
        og_built, og_missing = _rebuild_og_from_probe(app, tasks_all, deferred, pdir, _driver_sig(app, a.prior_driver_files), prior_accept, derive, a.min_tests, a.runs, orc)
        print("record_verify: 离线重建 held-out 期望结果 %d 题(来源 %s,driver_sig %s,另认 %s);缺失 %d 题%s" % (len(og_built), pdir, _driver_sig(app, a.prior_driver_files), sorted(prior_accept) or "无",
              len(og_missing), ":" + "; ".join("%s(%s)" % x for x in og_missing[:20]) if og_missing else ""))
    manifest = {"tasks": [], "total": 0}; rejects = {}; fails = []; want_video_global = not a.no_video
    try:
        _scd = os.path.join(_mf_T, "showcase")
        if _scd not in sys.path: sys.path.append(_scd)
        import sc_prune as _SP; pruned = _SP.pruned_ids(app)
    except Exception as _e: _SP = None; pruned = set(); print("record_verify: WARN sc_prune 载入失败 %r(按没有精简处理)" % (_e,))
    if pruned: print("record_verify: 展示视频精简清单 %d 题不进 manifest(logs/showcase/prune/FREEZE_CANDIDATES.json)" % len(pruned))
    for t in tasks_all:
        tid = t["id"]; op = os.path.join(orc, tid + ".json"); is_std = not t.get("twin_of")
        if tid in deferred: continue
        if tid in pruned and t.get("src") == "showcase": continue
        if not os.path.exists(op):
            if is_std: fails.append("%s: 无 oracle_generation 记录(未跑)" % tid)
            elif t.get("src") == "heldout" and not t.get("inj_of"):
                og_missing.append((tid, "无 oracle_generation 记录")) if tid not in {x[0] for x in og_missing} else None
            continue
        og = json.load(open(op, encoding="utf-8"))
        results = [_eval(t, st) for st in _states_from_json(og.get("runs") or [], derive)] if og.get("runs") else og.get("results") or []
        frozen, rj = _freeze(t, results, [r.get("op_errors") or [] for r in (og.get("runs") or [])], a.min_tests)
        if is_std and want_video_global:
            _ov = os.path.join(app, og["video"]) if og.get("video") else None
            if _ov and os.path.isfile(_ov) and DM.is_attempt(app, _ov) and not DM.same_file(_ov, DM.find(app, tid)):
                print("record_verify: %s 的 og 录像 %s 与 final 不是同一段 → 提升到 demos/final" % (tid, og["video"])); DM.promote(app, tid, _ov)
            mp4 = DM.find(app, tid) or DM.final_path(app, tid)
            if not os.path.exists(mp4) or not (og.get("frames_check") or {}).get("ok") or (og.get("ts") or 0) < os.path.getmtime(mp4) - 5: frozen = []; rj["__video"] = {"reason": "error", "why": (og.get("frames_check") or {}).get("why") or ["no mp4 / og 早于 mp4(录像未入账)"]}
        for k, v in rj.items(): rejects[k] = dict(v, task=tid)
        if t.get("nonscoring"): frozen = []
        if frozen: manifest["tasks"].append({"id": tid, "twin_of": t.get("twin_of"), "tests": frozen}); manifest["total"] += len(frozen)
        need = a.tier3_min_tests if t.get("tier") == "cross_feature" else a.min_tests
        if t.get("src") == "heldout" and not t.get("inj_of") and len(frozen) < h_need:
            fails.append("%s: held-out 冻结 test %d < %d(flaky 的断言先查 probe 两趟差异;确属不稳定的删掉后任务不足 3 条 → 回 gen_heldout 移出该题,重封 gate2)" % (tid, len(frozen), h_need))
        if is_std and len(frozen) < need and not t.get("nonscoring"): fails.append("%s: 冻结 test %d < %d(先修再删:换观察渠道/加等待/换定位,从真机 states 核对期望值)" % (tid, len(frozen), need))
    if any(v["reason"] == "error" for v in rejects.values()): fails.append("存在 op 异常/录像不过导致的 reject(不是逻辑差异,是驱动或录像坏了)")
    prune_info = None
    if _SP is not None and want_video_global:
        try:
            _src = {t["id"]: t.get("src") for t in tasks_all if isinstance(t, dict)}
            _act, _pf, prune_info = _SP.gate_check(app, _tc, [m["id"] for m in manifest["tasks"] if _src.get(m["id"]) == "showcase"])
            print("record_verify: 展示视频最小覆盖 %s" % json.dumps(prune_info, ensure_ascii=False))
            fails += _pf
        except Exception as _e: print("record_verify: WARN 展示视频最小覆盖检查出错 %r(不拦)" % (_e,))
    if og_missing:
        print("record_verify: %d 道 held-out 没有期望结果(不进 manifest):%s" % (len(og_missing), "; ".join("%s(%s)" % x for x in og_missing[:30])))
        if a.rebuild_og_from_probe: fails.append("held-out 缺期望结果 %d 题(probe 不够 / 没有 probe,要上真机补跑):%s" % (len(og_missing), [x[0] for x in og_missing[:10]]))
    manifest["manifest_sha"] = oc.manifest_sha({"tasks": manifest["tasks"], "total": manifest["total"]})
    _atomic_json(os.path.join(tdir, "manifest.json"), manifest, indent=1)
    _atomic_json(os.path.join(tdir, "manifest_rejects.json"), rejects, indent=1)
    print("=" * 60); print("  frozen tests=%d  tasks=%d  rejects=%d (%s)" % (manifest["total"], len(manifest["tasks"]), len(rejects),
          {k: sum(1 for v in rejects.values() if v["reason"] == k) for k in ("flaky", "failed", "error", "redteam void/unset", "setup(铺垫,不计分)")})); print("  manifest_sha=", manifest["manifest_sha"]); print("=" * 60)
    if fails: print("record_verify: FAIL (%d)" % len(fails)); [print("  -", f) for f in fails[:40]]; gate_pass.write_pass(3, app, "FAIL", dict(({"deferred": sorted(deferred)} if deferred else {}), **({"gate2": gate2_dev} if gate2_dev else {})) or None); sys.exit(2)
    extra = {"total": manifest["total"], "sha": manifest["manifest_sha"], "video": want_video_global, "runs": a.runs, "min_tests": a.min_tests}
    if deferred: extra["deferred"] = {"n": len(deferred), "file": a.defer, "sha": defer_sha, "ids": sorted(deferred)}
    if pruned: extra["pruned"] = {"n": len(pruned), "file": "logs/showcase/prune/FREEZE_CANDIDATES.json", "sha": _SP.file_sha(os.path.join(app, _SP.CANDS)) if _SP else None}
    if prune_info: extra["prune_gate"] = prune_info
    if gate2_dev: extra["gate2"] = gate2_dev
    if a.rebuild_og_from_probe: extra["og_rebuilt_from_probe"] = {"n": len(og_built), "prior_dir": a.prior_dir or "oracle_generation_probe", "accept_driver_sigs": sorted(prior_accept)}
    try:
        import overrides as _OV
        _st = _OV.judge_stamp(app=app); _st["by"] = "record_verify --seal" if a.seal else "record_verify"
        for _p in [os.path.join(tdir, "judge_version.json")] + ([a.stamp_out] if a.stamp_out else []): _atomic_json(_p, _st, indent=1)
        extra["judge_version"] = {"skill_commit": _st.get("skill_commit"), "file": "tasks/judge_version.json"}
    except Exception as _e:
        print("record_verify: WARN 判卷版本戳没写成 %r" % (_e,)); extra["judge_version"] = {"error": repr(_e)[:200]}
    print("record_verify: PASS%s" % (" (deferred=%d,见 %s)" % (len(deferred), a.defer) if deferred else "")); gate_pass.write_pass(3, app, "PASS", extra)

if __name__ == "__main__": main()
