#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, copy, importlib, json, os, re, sys, time, traceback

import record_verify as RV
import oracle_contract as oc
import sc_common as SC
import demos as DM
try: import rec_ffmpeg as RF
except Exception: RF = None

COMP_VER = "sc-1"
GT = "$GT"


def _rec_check(app, tid, attempt, h_start, h_stop, vb, mech):
    if RF is None or h_start is None or h_stop is None: return None
    try:
        vs = RF.mp4_duration(vb) if vb else None
        rep = RF.stop_report(h_stop - h_start, None, vs)
        rep.update(tid=tid, attempt=attempt, ts=time.strftime("%Y-%m-%d %H:%M:%S"), mech=type(mech).__name__, t0_err=getattr(mech, "rec_t0_err", None))
        with open(os.path.join(app, "logs", "rec_debug_sign.jsonl"), "a", encoding="utf-8") as f: f.write(json.dumps(rep, ensure_ascii=False) + "\n")
        if rep["warn"]: print("  [%s] 录像核对:%s" % (tid, "; ".join(rep["warn"])), flush=True)
        return rep
    except Exception: return None

def load_task(app, tid, task_file=None):
    p = task_file or os.path.join(app, "tasks", "pipe", tid + ".json")
    L = SC.jload(p if os.path.isabs(p) else os.path.join(app, p), None)
    L = (L.get("tasks") if isinstance(L, dict) else L) if L is not None else None
    if isinstance(L, list):
        for t in L:
            if isinstance(t, dict) and t.get("id") == tid: return t, p
    raise SystemExit("sign_record: 找不到题 %s(%s)" % (tid, p))


def fill_gt(task, states):
    n = 0; dropped = []
    for t in task.get("tests") or []:
        for part in ("gate", "logic"):
            keep = []
            for a in t.get(part) or []:
                if a.get("value") != GT: keep.append(a); continue
                at = int(a.get("at", len(states) - 1)); src = a.get("from") if (a.get("op") in ("ne", "unchanged") and a.get("from") is not None) else at
                src = max(0, min(int(src), len(states) - 1)) if states else None
                v = SC.get_path(states[src], a.get("path")) if states else None
                if v in (None, "", [], {}) and a.get("op") not in ("ne",):
                    dropped.append((t.get("id"), a.get("path"), "回填值为空")); continue
                a = dict(a, value=v, _gt_src={"run": "probe", "from": src}); keep.append(a); n += 1
            t[part] = keep
        if t.get("_step_effect"):
            keep = []
            for a in t.get("logic") or []:
                at = int(a.get("at", 0) or 0)
                if 1 <= at < len(states) and SC.J(SC.get_path(states[at], a.get("path"))) == SC.J(SC.get_path(states[at - 1], a.get("path"))):
                    dropped.append((t.get("id"), a.get("path"), "该步没改变此字段(步效果断言)")); continue
                keep.append(a)
            t["logic"] = keep
        if not t.get("logic") and t.get("rt", "valid") == "valid": t["rt"] = "void"; t["void_why"] = "回填后没有 logic 断言"
    return n, dropped


NO_PRUNE_OPS = ("type", "set_date")


def operr_reason(tag, errs, mech=None):
    es = [e for e in (errs or [])[:3] if isinstance(e, dict)]
    base = None
    try:
        import mech_base as MB
        base = MB.op_err_base(errs, mech)
    except Exception:
        base = None
    if base in (0, 1):
        body = "; ".join("%s %s %s" % ((e.get("i") + 1 - base) if isinstance(e.get("i"), int) else e.get("i"), e.get("op"), e.get("err")) for e in es)
        return "op_errors(%s,步号1起):%s" % (tag, body)
    return "op_errors(%s):%s" % (tag, "; ".join("%s %s %s" % (e.get("i"), e.get("op"), e.get("err")) for e in es))


def gap_unit_steps(task, app=None, tc=None):
    gaps = (task.get("_gaps") or []) + (task.get("target_gaps") or [])
    steps = task.get("clean_steps") or []
    if not gaps or not steps: return set()
    try:
        import units as UK, gapbook as GB
    except Exception:
        return set()
    units = [u for u in (str(g).partition(":")[2] for g in gaps) if u]
    if not units: return set()
    fields = SC.jload(os.path.join(app, "fields.json"), None) if app else None
    pages = task.get("step_pages") or []
    match = lambda a, b: (a == b) or GB.unit_match(a, b) or GB.unit_match(b, a)
    out = set()
    for i, st in enumerate(steps):
        pg = pages[i] if i < len(pages) else None
        try: cells = [UK.key(pg, c) for c in UK.used_cells(st, pg, fields)]
        except Exception: continue
        if any(match(u, c) for u in units for c in cells): out.add(i)
    return out


def noop_steps(task, states, tc, app=None):
    nav = SC.reload_ops(tc); skip = SC.shell_fields(tc)
    pinned = set()
    for t in task.get("tests") or []:
        for a in (t.get("gate") or []) + (t.get("logic") or []):
            for k in ("at", "from"):
                if isinstance(a.get(k), int): pinned.add(a[k])
    gap_steps = gap_unit_steps(task, app, tc)
    out = []
    for i, st in enumerate(task.get("clean_steps") or []):
        if st.get("op") in nav or (i + 1) in pinned or i + 1 >= len(states): continue
        if i in gap_steps or st.get("op") in NO_PRUNE_OPS: continue                      # spec
        a, b = states[i], states[i + 1]
        ch = [k for k in set(a) | set(b) if not str(k).startswith("_") and k not in skip and SC.J(a.get(k)) != SC.J(b.get(k))]
        if not ch: out.append(i)
    return out


def drop_steps(task, idxs):
    t = copy.deepcopy(task); drop = set(idxs)
    keep = [i for i in range(len(t.get("clean_steps") or [])) if i not in drop]
    remap = {0: 0}
    for new_i, old_i in enumerate(keep, 1): remap[old_i + 1] = new_i
    t["clean_steps"] = [t["clean_steps"][i] for i in keep]
    if t.get("step_pages"): t["step_pages"] = [t["step_pages"][i] for i in keep if i < len(t["step_pages"])]
    for tt in t.get("tests") or []:
        for a in (tt.get("gate") or []) + (tt.get("logic") or []):
            for k in ("at", "from"):
                if isinstance(a.get(k), int): a[k] = remap.get(a[k], max([v for kk, v in remap.items() if kk <= a[k]] or [0]))
    t.setdefault("pruned_noop_steps", []).extend(sorted(drop))
    return t


def driver_sig(app):
    return RV._driver_sig(app, "guest/*.py,mech/*.py")


def receipt(rec, mech, task, states, errs):
    try:
        import receipts as RC, probe as _lp
        RC.COMPONENTS.setdefault("sign_record", {COMP_VER: "accepted"})
        RC.stamp(rec, _lp._secret(), mech=mech, steps=task.get("clean_steps") or [], states=None, op_errors=errs,
                 components={"sign_record": COMP_VER}, tool_files={"sign_record": os.path.abspath(__file__)})
    except SystemExit as e:
        rec["unsigned"] = "签名被拒:%s" % e
    except Exception as e:
        rec["unsigned"] = "%s: %s" % (type(e).__name__, e)
    return rec


def find_signed_source(app, task, exclude=()):
    ssig = RV._steps_sig(task); cands = []
    for k in ("fix_of", "review_fix_of"):
        if task.get(k): cands.append(os.path.join(app, "oracle_generation", task[k] + ".json"))
    import glob as _g
    cands += sorted(_g.glob(os.path.join(app, "oracle_generation", "*.json")))
    hits = []
    for p in dict.fromkeys(cands):
        if os.path.basename(p)[:-5] in set(exclude) or os.path.basename(p)[:-5] == task.get("id"): continue
        o = SC.jload(p, None)
        if o and o.get("steps_sig") == ssig and o.get("runs") and len(o["runs"]) >= 2: hits.append((p, o))
    if not hits: return None, None
    cur = driver_sig(app)
    hits.sort(key=lambda po: (po[1].get("driver_sig") == cur, bool((po[1].get("frames_check") or {}).get("ok")), po[1].get("ts") or 0), reverse=True)
    return hits[0]


def rejudge_offline(app, task, tc=None, src=None):
    tc = tc if tc is not None else (SC.jload(os.path.join(app, "tier_config.json"), {}) or {})
    path, o = (src if src else find_signed_source(app, task))
    if not o: return None
    why = []
    if o.get("driver_sig") != driver_sig(app): why.append("驱动签名不一致(%s ≠ %s)" % (o.get("driver_sig"), driver_sig(app)))
    runs = RV._states_from_json(o.get("runs") or [])
    if len(runs) < 2: why.append("旧记录不足两趟")
    if why: return {"ok": None, "why": why}
    rec_states, probe_states = runs[0], runs[-1]
    keys = set().union(*[set(s["snap"]) for s in probe_states])
    need = {SC.root(a.get("path")) for t in task.get("tests") or [] for a in (t.get("gate") or []) + (t.get("logic") or []) if a.get("path")}
    miss = sorted(f for f in need if f not in keys)
    if miss: return {"ok": None, "why": ["新断言字段不在签收回执快照里:%s" % miss]}
    oc.use_app(app)
    task = copy.deepcopy(task); task.setdefault("_gt_src_tests", copy.deepcopy(task.get("tests")))
    n_fill, dropped = fill_gt(task, [s["snap"] for s in probe_states])
    results = [RV._eval(task, st) for st in runs]
    nmin = int(SC.cfg(tc, "min_valid_tests_per_task"))
    frozen, rj = RV._freeze(task, results, [r.get("op_errors") or [] for r in o.get("runs") or []], nmin)
    tid = task["id"]; src_id = os.path.basename(path)[:-5]
    vid = None
    sv = os.path.join(app, o["video"]) if o.get("video") else None
    if sv and os.path.exists(sv):
        dst = DM.attempt_path(app, tid, 0)
        if os.path.abspath(sv) != os.path.abspath(dst): DM._link_or_copy(sv, dst)
        vid = os.path.relpath(dst, app)
    og = dict(o, id=tid, objective=task.get("objective"), results=results, frozen=frozen, rejects=rj, video=vid, ts=time.time(),
              signer="sign_record(offline rejudge)", gt_filled=n_fill, gt_dropped=dropped,
              offline_rejudge={"from": src_id, "steps_sig": o.get("steps_sig"), "driver_sig": o.get("driver_sig"), "fields_checked": sorted(need)})
    og.pop("receipt", None)
    og["receipt"] = receipt({"tid": tid, "kind": "showcase_sign_offline", "from": src_id, "frozen": frozen, "steps_sig": o.get("steps_sig")}, None, task, None, [])
    RV._atomic_json(os.path.join(app, "oracle_generation", tid + ".json"), og)
    tf = os.path.join(app, "tasks", "pipe", tid + ".json")
    if os.path.exists(tf): SC.jdump([task], tf)
    ok = bool(vid) and len(frozen) >= nmin and (o.get("frames_check") or {}).get("ok", False)
    return {"ok": ok, "stage": "done" if ok else "freeze", "tid": tid, "frozen": len(frozen), "tests": sum(1 for t in task.get("tests") or [] if t.get("rt") == "valid"),
            "video": bool(vid), "reason": "" if ok else "离线重判后冻结 %d < %d 或旧录像不可用" % (len(frozen), nmin),
            "offline": {"from": src_id, "dropped": dropped}, "dt": {"total": 0}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="."); ap.add_argument("--tid", required=True); ap.add_argument("--mech", required=True); ap.add_argument("--endpoint", required=True)
    ap.add_argument("--task-file", default=None); ap.add_argument("--result", default=None); ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--min-valid", type=int, default=None); ap.add_argument("--record-retries", type=int, default=3)
    ap.add_argument("--keep-noop", action="store_true", help="不剪除探针趟里画面 / 结果都没变的步")
    ap.add_argument("--offline-first", action="store_true", help="先试离线重判(步骤与驱动签名都和某道已签收题一致时不上真机)")
    ap.add_argument("--no-reveal", action="store_true", help="本次不做 reveal(排查用;缺省按 tier_config.showcase.reveal)")
    a = ap.parse_args(argv); app = os.path.abspath(a.app); tid = a.tid
    tc = SC.jload(os.path.join(app, "tier_config.json"), {}) or {}
    import reveal_hook as RH
    rv_cfg = RH.resolve(app, tc)
    if a.no_reveal: rv_cfg = dict(rv_cfg, on=False, why="--no-reveal")
    rv_armed = {}
    need = a.min_valid if a.min_valid is not None else int(SC.cfg(tc, "min_valid_tests_per_task"))
    import hashlib as _hl
    ep_sig = _hl.sha256(str(a.endpoint or "").encode()).hexdigest()[:12]
    res = {"ok": False, "stage": "probe", "reason": "", "tid": tid, "frozen": 0, "tests": 0, "video": False, "dt": {}, "endpoint_sha12": ep_sig}
    rp = a.result or os.path.join(app, "logs", "showcase", "pipeline", "sign", tid + ".result.json")

    def out(**kw):
        res.update(kw); SC.jdump(res, rp); print("sign_record %s: %s" % (tid, json.dumps({k: res[k] for k in ("ok", "stage", "reason", "frozen", "tests", "video")}, ensure_ascii=False)), flush=True)
        return 0 if res["ok"] else 1

    try:
        task, tfile = load_task(app, tid, a.task_file)
        if a.offline_first:
            r = rejudge_offline(app, task, tc)
            if r and r.get("ok") is not None:
                res.update(r); return out(**{k: r[k] for k in ("ok", "stage", "reason")})
            if r: print("  [%s] 离线重判不适用:%s → 重签" % (tid, r.get("why")), flush=True)
        oc.use_app(app)
        sys.path.insert(0, app); mod, cls = a.mech.split(":"); MechCls = getattr(importlib.import_module(mod), cls)
        mech = MechCls(a.endpoint)
        log = []; t0 = time.time()
        if hasattr(mech, "prepare"):
            try: mech.prepare(task)
            except Exception as e: return out(stage="probe", reason="prepare 出错 %r" % (e,))
        st0, err0, dt0 = RV._run_once(mech, task, log, reveal=rv_cfg, tc=tc); res["dt"]["probe"] = round(dt0, 1); rv_armed["probe"] = getattr(mech, "_mf_reveal_last", None)
        if err0: return out(stage="probe", reason=operr_reason("探针趟", err0, mech))
        snaps0 = [s["snap"] for s in st0]
        nop = noop_steps(task, snaps0, tc, app) if not a.keep_noop else []
        if nop:
            task = drop_steps(task, nop); print("  [%s] 剪除空步 %s,重跑探针趟" % (tid, [i + 1 for i in nop]), flush=True)
            if len(task.get("clean_steps") or []) < int(SC.cfg(tc, "min_steps")) - 2:
                return out(stage="logic", reason="logic_not_effective:剪除空步 %s 后只剩 %d 步(设计问题)" % ([i + 1 for i in nop], len(task.get("clean_steps") or [])))
            if hasattr(mech, "prepare"):
                try: mech.prepare(task)
                except Exception as e: return out(stage="probe", reason="prepare 出错 %r" % (e,))
            st0, err0, dt0 = RV._run_once(mech, task, log, reveal=rv_cfg, tc=tc); res["dt"]["probe2"] = round(dt0, 1); rv_armed["probe"] = getattr(mech, "_mf_reveal_last", None)
            if err0: return out(stage="probe", reason=operr_reason("探针趟,剪除空步后", err0, mech))
            snaps0 = [s["snap"] for s in st0]
        task = copy.deepcopy(task); task.setdefault("_gt_src_tests", copy.deepcopy(task.get("tests")))
        n_fill, dropped = fill_gt(task, snaps0)
        r0 = RV._eval(task, st0)
        res["tests"] = sum(1 for t in task.get("tests") or [] if t.get("rt") == "valid")
        if not any(v.get("score") for v in r0.values()):
            return out(stage="logic", reason="logic_not_effective:探针趟回填后 0/%d 条 test 成立(gate 不过或断言写错)" % len(r0), dropped=dropped)
        dsig = driver_sig(app); ssig = RV._steps_sig(task)
        SC.jdump({"id": tid, "runs": [{"states": [dict(s["snap"], _show=sorted(s["show"])) for s in st0], "op_errors": err0, "dt": dt0, "t0": None}],
                  "ts": time.time(), "probe": "sign_record", "steps_sig": ssig, "driver_sig": dsig}, os.path.join(app, "oracle_generation_probe", tid + ".json"))
        L = SC.jload(tfile if os.path.isabs(tfile) else os.path.join(app, tfile), [])
        if isinstance(L, list): SC.jdump([task if (isinstance(x, dict) and x.get("id") == tid) else x for x in L], tfile if os.path.isabs(tfile) else os.path.join(app, tfile))
        runs = []; frames = None; stamp = time.strftime("%Y%m%d_%H%M%S")
        mp4 = DM.attempt_path(app, tid, 0, stamp)
        want_video = not a.no_video
        st1 = None; last_tr = None; last_dt = None
        for attempt in range(a.record_retries if want_video else 1):
            if hasattr(mech, "prepare"):
                try: mech.prepare(task)
                except Exception as e: return out(stage="record", reason="prepare 出错 %r" % (e,))
            tr = None; h_start = h_stop = None
            if want_video:
                try: tr = mech.start_recording(); h_start = time.time()
                except Exception as e: return out(stage="record", reason="start_recording 出错 %r" % (e,))
            st1, err1, dt1 = RV._run_once(mech, task, log, reveal=rv_cfg, tc=tc); last_tr = tr; last_dt = round(dt1, 1); res["dt"]["record_%d" % attempt] = last_dt; rv_armed["record"] = getattr(mech, "_mf_reveal_last", None)
            vb = None
            if want_video:
                h_stop = time.time()
                try: vb = mech.stop_recording()
                except Exception as e: log.append("stop_recording err %r" % (e,))
                _rec_check(app, tid, attempt, h_start, h_stop, vb, mech)
            if err1: return out(stage="record", reason=operr_reason("录像趟", err1, mech))
            if not want_video: break
            got = bool(vb) and b"moov" in vb
            mp4 = DM.attempt_path(app, tid, attempt, stamp)
            if got: open(DM.ensure_dir(mp4), "wb").write(vb)
            snaps = [s["snap"] for s in st1]
            frames = RV._fc_check(mp4, snaps, tr, keep_dir=os.path.join(app, "oracle_generation", "frames", tid), slack=max(2.5, float(getattr(mech, "rec_t0_err", 0) or 0) + 1.5),
                                  steps=task.get("clean_steps"),
                                  dead_zone_ok=RV.fc.load_dead_zone_ok(app, tid)) if (got and RV.fc) else \
                {"ok": False, "why": ["no mp4" if not got else "frames_check 不可用"], "frames": []}
            frames["attempt"] = attempt
            print("  [%s] record attempt %d frames_check ok=%s %s" % (tid, attempt, frames.get("ok"), frames.get("why")), flush=True)
            if frames.get("ok"): break
            if os.path.exists(mp4): DM.reject(app, mp4, tid, attempt)
        runs.append({"states": st1, "op_errors": [], "dt": last_dt, "t0": last_tr})
        runs.append({"states": st0, "op_errors": [], "dt": dt0, "t0": None, "src": "prior:probe"})
        results = [RV._eval(task, r["states"]) for r in runs]
        frozen, rj = RV._freeze(task, results, [r["op_errors"] for r in runs], need)
        if want_video and not (frames or {}).get("ok"): frozen = []; rj["__video"] = {"reason": "error", "why": (frames or {}).get("why")}
        og = {"id": tid, "objective": task.get("objective"), "twin_of": task.get("twin_of"), "n_steps": len(task.get("clean_steps") or []),
              "runs": [dict({"states": [dict(s["snap"], _show=sorted(s["show"])) for s in r["states"]], "op_errors": r["op_errors"], "dt": r["dt"], "t0": r["t0"]}, **({"src": r["src"]} if r.get("src") else {})) for r in runs],
              "results": results, "frozen": frozen, "rejects": rj, "frames_check": frames, "video": (os.path.relpath(mp4, app) if os.path.exists(mp4) and want_video else None),
              "ts": time.time(), "signer": "sign_record", "steps_sig": ssig, "driver_sig": dsig, "gt_filled": n_fill, "gt_dropped": dropped}
        if rv_cfg.get("on") or a.no_reveal:
            og["reveal"] = RH.summary([[s["snap"] for s in r["states"]] for r in runs], [rv_armed.get("record"), rv_armed.get("probe")], rv_cfg)
        og["receipt"] = receipt({"tid": tid, "kind": "showcase_sign", "endpoint_sha12": ep_sig, "frozen": frozen, "steps_sig": ssig}, mech, task, None, [])
        RV._atomic_json(os.path.join(app, "oracle_generation", tid + ".json"), og)
        res["video"] = bool(want_video and (frames or {}).get("ok")); res["frozen"] = len(frozen); res["dt"]["total"] = round(time.time() - t0, 1)
        if want_video and not res["video"]:
            if os.path.exists(mp4): DM.reject(app, mp4, tid, len(runs))
            return out(stage="record", reason="录像不过(重录 %d 次):%s" % (a.record_retries, (frames or {}).get("why")))
        if len(frozen) < need:
            return out(stage="freeze", reason="冻结 test %d < %d(两趟不一致或失败:%s)" % (len(frozen), need, {k: v.get("reason") for k, v in rj.items()}))
        return out(ok=True, stage="done", reason="")
    except SystemExit: raise
    except Exception as e:
        return out(reason="sign_record 出错 %s: %s | %s" % (type(e).__name__, e, traceback.format_exc()[-600:].replace("\n", " | ")))


if __name__ == "__main__":
    sys.exit(main())
