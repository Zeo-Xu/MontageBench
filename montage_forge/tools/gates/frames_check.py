#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""frames_check.py — Pure-video step-aligned recording verifier for Stage 3 showcase videos.

Verifies playability/duration, resolution (`record_screen`), timestamp alignment (`_t` vs `t0`),
non-blank frames, inter-step pixel change on state updates, dead-zone limits (with reveal &
declared `frames_dead_zone_ok` waivers), preamble/intro lag, and trailing delay.
Requires only `ffmpeg`/`ffprobe`, `Pillow`, and `numpy` (zero GPU/OCR dependencies).
"""
import json, os, re, subprocess, sys, tempfile, time


def _video_wh(mp4):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", mp4],
        capture_output=True, text=True,
    ).stdout.strip()
    m = re.match(r"(\d+)x(\d+)", out)
    return [int(m.group(1)), int(m.group(2))] if m else None


def duration(mp4):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", mp4],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        return float(out)
    except Exception:
        return 0.0


def grab(mp4, t, png):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-threads", "2", "-y", "-ss", "%.2f" % max(0.0, t), "-i", mp4, "-frames:v", "1", png],
        capture_output=True,
    )
    return r.returncode == 0 and os.path.exists(png) and os.path.getsize(png) > 0


def pre0_t(states, t0, dur, slack, t1):
    st0 = states[0] if states and isinstance(states[0], dict) else {}
    if t0 and st0.get("_t"):
        raw = st0["_t"] - t0
        if -slack <= raw <= dur:
            return min(max(raw, 0.0), dur - 0.1)
    return max(t1 - 0.6, 0.05)


def blank_score(png):
    from PIL import Image
    import numpy as np
    im = np.asarray(Image.open(png).convert("L"), dtype="float32")
    return float(im.std()), float(im.mean())


def _gray(png):
    from PIL import Image
    import numpy as np
    return np.asarray(Image.open(png).convert("L").resize((320, 180)), dtype="float32")


def frame_diff(png_a, png_b):
    import numpy as np
    a, b = _gray(png_a), _gray(png_b)
    return float((np.abs(a - b) > 12).mean())


def snap_changed(s0, s1):
    k = lambda d: {x: v for x, v in (d or {}).items() if not str(x).startswith("_")}
    return json.dumps(k(s0), sort_keys=True, ensure_ascii=False) != json.dumps(k(s1), sort_keys=True, ensure_ascii=False)


def _title(snap):
    return next((snap[k] for k in ("current", "title", "heading") if isinstance(snap, dict) and snap.get(k)), "")


def _names(snap):
    return next((list(snap[k]) for k in ("visibleNames", "names", "titles") if isinstance(snap, dict) and snap.get(k)), [])[:8]


TYPING_OP_WORDS = ("add", "create", "new_", "edit", "append", "rename", "type", "note")
TEXT_ARG_KEYS = ("text", "name", "query", "title", "content", "items")


def is_typing_step(step, snap_after=None):
    op = str((step or {}).get("op") or "")
    if any(k in op for k in TYPING_OP_WORDS):
        return True
    args = (step or {}).get("args") or {}
    texts = [v.strip() for k, v in args.items() if k in TEXT_ARG_KEYS and isinstance(v, str) and len(v.strip()) >= 2 and "$CLIP" not in v]
    if not texts or not isinstance(snap_after, dict):
        return False
    blob = json.dumps({k: v for k, v in snap_after.items() if not str(k).startswith("_")}, ensure_ascii=False)
    return any(t in blob for t in texts)


def _reveal_s(st):
    rv = st.get("_revealed") if isinstance(st, dict) else None
    try:
        return round(sum(float(r.get("dt") or 0) for r in rv or [] if isinstance(r, dict) and r.get("scrolled")), 2)
    except (TypeError, ValueError):
        return 0


def _app_of_keep(keep_dir):
    if not keep_dir:
        return None, None
    k = os.path.abspath(keep_dir)
    app = os.path.dirname(os.path.dirname(os.path.dirname(k)))
    return (app if os.path.exists(os.path.join(app, "tier_config.json")) else None), os.path.basename(k)


def _align_log(keep_dir, mp4, msg):
    line = "%s frames_check %s: %s" % (time.strftime("%F %T"), os.path.basename(str(mp4 or "?")), msg)
    print("[frames_check] " + msg, file=sys.stderr)
    app, _ = _app_of_keep(keep_dir)
    if not app:
        return
    try:
        os.makedirs(os.path.join(app, "logs"), exist_ok=True)
        with open(os.path.join(app, "logs", "frames_align.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _decision_exists(dec):
    if not dec or not isinstance(dec, str):
        return False
    try:
        _lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
        if _lib not in sys.path:
            sys.path.append(_lib)
        import gate_approvals as _GA
        return bool(_GA.decision_ok({"decision": dec})[0])
    except Exception:
        return os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), dec))


def load_dead_zone_ok(app_dir, tid=None):
    if not app_dir:
        return None
    try:
        tc = json.load(open(os.path.join(app_dir, "tier_config.json"), encoding="utf-8"))
    except Exception:
        return None
    e = ((tc or {}).get("showcase") or {}).get("frames_dead_zone_ok") if isinstance(tc, dict) else None
    if not isinstance(e, dict) or not e.get("ops"):
        return None
    cfg = dict(e)
    cfg["timing"] = []
    p = os.path.join(app_dir, "logs", "op_timing.jsonl")
    if tid and os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    if '"%s"' % tid not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(r, dict) and r.get("task") == tid:
                        cfg["timing"].append(r)
        except Exception:
            pass
    return cfg


def _step_ids(step):
    op = str((step or {}).get("op") or "")
    a = (step or {}).get("args") or {}
    out = {op}
    try:
        _lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
        if _lib not in sys.path:
            sys.path.append(_lib)
        import units as _U
        out.add(_U.control_cell(step))
    except Exception:
        pass
    for v in a.values():
        if isinstance(v, bool) or not isinstance(v, (str, int, float)) or v == "":
            continue
        out.add("%s:%s" % (op, v))
    return out


def dead_zone_waiver(cfg, step, gap, slack=2.5):
    if not isinstance(cfg, dict):
        return None, "未登记"
    ops = [str(x) for x in cfg.get("ops") or []]
    ids = _step_ids(step or {})
    hit = [x for x in ops if x in ids]
    if not hit:
        return None, "op 不在例外清单"
    mx = float(cfg.get("max_dead_s") or 40)
    if gap > mx:
        return None, "死区 %.0fs > max_dead_s %.0f" % (gap, mx)
    if not _decision_exists(cfg.get("decision")):
        return None, "decision 文件不存在(%s)" % cfg.get("decision")
    op = str((step or {}).get("op") or "")
    recs = [r for r in cfg.get("timing") or [] if r.get("op") == op and (r.get("tree") or 0) >= 1]
    if not recs:
        return None, "op_timing 没有本题 %s 的读树记录(tree ≥ 1)" % op
    if cfg.get("require_dt_cover"):
        recs = [r for r in recs if float(r.get("dt") or 0) >= gap - 2 * slack]
        if not recs:
            return None, "op_timing 记录的 dt 都不覆盖死区 %.0fs" % gap
    m = max(recs, key=lambda r: float(r.get("dt") or 0))
    return {
        "op": op,
        "entry": hit[0],
        "gap": round(gap, 1),
        "timing": {k: m.get(k) for k in ("t", "ep", "dt", "tree", "rpc")},
        "n_timing": len(recs),
        "decision": cfg.get("decision"),
    }, None


def check(
    mp4,
    states,
    t0,
    keep_dir=None,
    thr=0.004,
    dead_gap=8.0,
    preamble=4.0,
    tail=6.0,
    slack=2.5,
    steps=None,
    record_screen=None,
    dead_zone_ok="auto",
):
    out = {"ok": False, "frames": [], "steps": [], "why": [], "warn": []}
    if not os.path.exists(mp4) or os.path.getsize(mp4) < 1000:
        out["why"].append("mp4 缺失或过小")
        return out
    dur = duration(mp4)
    if dur <= 0:
        out["why"].append("ffprobe 读不到时长(moov 缺失?)")
        return out
    n = len(states)
    if n < 2:
        out["why"].append("states < 2")
        return out

    have_t = bool(t0) and all(isinstance(st, dict) and st.get("_t") for st in states)

    def t_of(i):
        st = states[i] if isinstance(states[i], dict) else {}
        if have_t:
            return min(max(st["_t"] - t0, 0.0), dur - 0.1)
        return dur * i / max(1, n - 1)

    out["duration"] = dur
    out["aligned"] = have_t
    if not have_t:
        out["align_fallback"] = True
        out["warn"].append(
            "[对齐降级] 快照没有 _t 或录像没有 t0 → %d 步的时刻按视频时长均分;步间变化 / 死区 / 前奏"
            "这些逐步判据可能整体错位。修 = 驱动每步快照带 _t、录像记 t0" % max(0, n - 1)
        )
        _align_log(keep_dir, mp4, out["warn"][-1])
        out["why"].append("快照没有 _t / 录像没有 t0:关键帧无法与快照时刻对齐(若驱动快照未带 _t 而按均分取帧,会导致每步取到更早画面)")
    else:
        raw = [(i, states[i]["_t"] - t0) for i in range(1, n)]
        bad = [(i, round(x, 1)) for i, x in raw if x < -slack or x > dur + slack]
        back = [i for i in range(2, n) if states[i]["_t"] < states[i - 1]["_t"] - 0.05]
        if bad:
            out["why"].append("快照时刻落在录像外 %s(时长 %.1fs;录像 t0 与快照 _t 不是同一时钟?)(时间对齐检查)" % (bad[:4], dur))
        if back:
            out["why"].append("快照 _t 倒退:步 %s(时间对齐检查)" % back[:4])

    tmp = keep_dir or tempfile.mkdtemp(prefix="frames_")
    os.makedirs(tmp, exist_ok=True)
    pngs = {}

    def frame(tv, tag):
        tv = min(max(tv, 0.05), dur - 0.05)
        p = os.path.join(tmp, "%s.png" % tag)
        if grab(mp4, tv, p):
            pngs[tag] = p
            return p
        return None

    step_pngs = []
    for i in range(n):
        tv = t_of(i) if i > 0 else pre0_t(states, t0, dur, slack, t_of(1))
        p = frame(tv, "s%02d" % i)
        rec = {"i": i, "t": round(tv, 2)}
        if not p:
            rec["grab"] = False
            out["why"].append("步 %d: 抽帧失败" % i)
            step_pngs.append(None)
            out["steps"].append(rec)
            continue
        std, _mean = blank_score(p)
        rec["std"] = round(std, 1)
        rec["blank"] = std < 4.0
        if rec["blank"]:
            out["why"].append("步 %d: 黑帧/纯色帧 std=%.1f" % (i, std))
        step_pngs.append(p)
        out["steps"].append(rec)

    def _toks(x):
        return {t for t in re.findall(r"[0-9a-z一-鿿]+", str(x or "").lower()) if len(t) >= 2}

    def _snap_txt(d):
        return _toks(_title(d)) | set().union(*[_toks(x) for x in _names(d)]) | _toks((d or {}).get("search"))

    for i in range(1, n):
        rec = out["steps"][i]
        ch = snap_changed(states[i - 1], states[i])
        rec["snap_changed"] = ch
        if not ch:
            continue
        exp_new = _snap_txt(states[i]) - _snap_txt(states[i - 1])
        exp_gone = _snap_txt(states[i - 1]) - _snap_txt(states[i])
        if not exp_new and not exp_gone:
            continue
        pb = step_pngs[i - 1]
        if not pb or not step_pngs[i]:
            continue
        mx = frame_diff(pb, step_pngs[i])
        if mx < thr / 4:
            for k_, dt_ in enumerate((1.0, slack)):
                q = frame(min(t_of(i) + dt_, dur - 0.05), "pa%02d_%d" % (i, k_))
                if q:
                    mx = max(mx, frame_diff(pb, q))
                if mx >= thr / 4:
                    break
        rec["px_change"] = round(mx, 4)
        if mx < thr / 4:
            out["why"].append(
                "步 %d: 快照文字变了(+%s -%s)但步前 / 步后画面像素几乎没变(%.4f)→ 隐形 op 未渲染/录错窗口(像素判据)"
                % (i, sorted(exp_new)[:3], sorted(exp_gone)[:3], mx)
            )

    if dead_zone_ok == "auto":
        dead_zone_ok = load_dead_zone_ok(*_app_of_keep(keep_dir))

    if have_t:
        for i in range(1, n):
            gap = t_of(i) - t_of(i - 1)
            if gap <= dead_gap:
                continue
            rv_s = _reveal_s(states[i])
            if rv_s:
                out["steps"][i]["reveal_s"] = rv_s
                if gap - rv_s <= dead_gap:
                    out.setdefault("reveal_waived", []).append({"step": i, "gap": round(gap, 1), "reveal_s": rv_s})
                    continue
            ia, ib = t_of(i - 1), t_of(i)
            k = max(3, min(24, int((ib - ia) / 1.5)))
            ps = [q for q in (frame(ia + (ib - ia) * j / k, "g%02d_%d" % (i, j)) for j in range(k + 1)) if q]
            ds = [frame_diff(ps[j], ps[j + 1]) for j in range(len(ps) - 1)]
            out["steps"][i]["gap"] = round(gap, 1)
            out["steps"][i]["gap_diffs"] = [round(x, 4) for x in ds]
            n_content = sum(1 for x in ds if x > thr)
            op_i = (steps[i - 1].get("op") if steps and i - 1 < len(steps) else None) or ""
            typing_op = is_typing_step(
                steps[i - 1] if steps and i - 1 < len(steps) else {"op": op_i},
                states[i] if isinstance(states[i], dict) else None,
            )
            steady = ds and sum(1 for x in ds if x > thr / 20) >= 0.6 * len(ds)
            if ds and n_content <= 1 and not (typing_op and steady):
                msg = "步 %d: 死区 %.0fs(期间内容级变化 %d 次,diffs=%s)→ 无效重试/卡顿" % (i, gap, n_content, [round(x, 4) for x in ds][:8])
                wv, deny = dead_zone_waiver(dead_zone_ok, steps[i - 1] if steps and i - 1 < len(steps) else {"op": op_i}, gap, slack) if dead_zone_ok else (None, None)
                if wv:
                    wv["step"] = i
                    out.setdefault("dead_zone_waived", []).append(wv)
                    out["warn"].append(msg + " —— 按 frames_dead_zone_ok 放行(%s,%s)" % (wv["entry"], wv["decision"]))
                else:
                    if deny and dead_zone_ok:
                        out.setdefault("dead_zone_denied", []).append({"step": i, "op": op_i, "gap": round(gap, 1), "why": deny})
                    out["why"].append(msg)

        end = min(t_of(1) + slack, dur - 0.05)
        k = max(2, int((end - 0.3) / 0.4))
        pp = [(0.3 + (end - 0.3) * j / k, frame(0.3 + (end - 0.3) * j / k, "pre%02d" % j)) for j in range(k + 1)]
        first_content = None
        wobble = 0

        def _bbox_wide(pa, pb):
            try:
                from PIL import Image
                import numpy as np
                a = np.asarray(Image.open(pa).convert("L"), dtype="float32")
                b = np.asarray(Image.open(pb).convert("L"), dtype="float32")
                m = np.abs(a - b) > 25
                xs = np.where(m.any(axis=0))[0]
                return int(xs.max() - xs.min()) if len(xs) else 0
            except Exception:
                return 0

        op1 = (steps[0].get("op") if steps else None) or ""
        typing1 = is_typing_step(steps[0] if steps else {"op": op1}, states[1] if n > 1 and isinstance(states[1], dict) else None)
        for j in range(len(pp) - 1):
            if not (pp[j][1] and pp[j + 1][1]):
                continue
            dd = frame_diff(pp[j][1], pp[j + 1][1])
            if dd >= thr or (typing1 and dd >= thr / 8 and _bbox_wide(pp[j][1], pp[j + 1][1]) < 150 and pp[j + 1][0] >= 1.0):
                first_content = pp[j + 1][0]
                break
            if dd >= thr / 4 and _bbox_wide(pp[j][1], pp[j + 1][1]) >= 150:
                wobble += 1

        pre = first_content if first_content is not None else t_of(1)
        out["preamble"] = round(pre, 1)
        out["preamble_wobble"] = wobble
        if pre > preamble + slack:
            out["why"].append(
                "前奏 %.1fs > %.0fs(视频开头到第一次内容变化;%s)→ health/prepare 挪到 start_recording 之前 / 减少录像窗口内的启动开销"
                % (pre, preamble + slack, "期间有 %d 次光标级抖动(清场 Escape/搜索框)" % wobble if wobble else "画面静止")
            )
        elif wobble >= 3:
            out["why"].append("前奏 %.1fs 内画面抖动 %d 次(光标/搜索框反复)→ 清场动作混进录像窗口" % (pre, wobble))
        tl = dur - t_of(n - 1)
        out["tail"] = round(tl, 1)
        if tl > tail:
            out["warn"].append("尾巴 %.1fs > %.0fs(stop_recording 延迟)" % (tl, tail))

    out["screen"] = _video_wh(mp4)
    if record_screen and out["screen"] and list(record_screen) != out["screen"]:
        out["why"].append("录像尺寸 %s ≠ record_screen %s(录制与重放客户区要一致)" % (out["screen"], list(record_screen)))
    out["ok"] = not out["why"]
    return out


_LEDGER_CACHE = {}


def _steps_of(app, tid):
    if app not in _LEDGER_CACHE:
        lp = os.path.join(app, "tasks", "ledger.json")
        _LEDGER_CACHE[app] = {t["id"]: t.get("clean_steps") or [] for t in json.load(open(lp, encoding="utf-8"))} if os.path.exists(lp) else {}
    return _LEDGER_CACHE[app].get(tid)


def _scan_one(args):
    app, f, kw = args
    tid = os.path.basename(f)[:-4]
    oj = os.path.join(app, "oracle_generation", tid + ".json")
    if not os.path.exists(oj):
        return tid, {"ok": False, "why": ["no oracle_generation"], "warn": []}
    o = json.load(open(oj, encoding="utf-8"))
    r0 = (o.get("runs") or [{}])[0]
    r = check(f, r0.get("states") or [], r0.get("t0"), keep_dir=os.path.join(app, "oracle_generation", "frames", tid), steps=_steps_of(app, tid), **kw)
    return tid, {
        "ok": r["ok"], "why": r["why"], "warn": r["warn"],
        "preamble": r.get("preamble"), "tail": r.get("tail"),
        "dead_zone_waived": r.get("dead_zone_waived") or [],
        "dead_zone_denied": r.get("dead_zone_denied") or [],
    }


def scan(app, workers=4, **kw):
    import collections, glob, multiprocessing as mp
    res = {}
    reasons = collections.Counter()
    by_name = {os.path.basename(p): p for p in glob.glob(os.path.join(app, "demos", "*.mp4"))}
    for p in glob.glob(os.path.join(app, "demos", "final", "*.mp4")):
        by_name[os.path.basename(p)] = p
    files = sorted(by_name.values())
    with mp.get_context("spawn").Pool(workers) as pool:
        for tid, r in pool.imap_unordered(_scan_one, [(app, f, kw) for f in files]):
            res[tid] = r
            for w in r["why"]:
                reasons[re.sub(r"\d+(\.\d+)?", "N", w.split("(")[0])[:40]] += 1
            print("%-8s %s %s" % (tid, "ok " if r["ok"] else "BAD", "; ".join(r["why"][:2])[:150]), flush=True)
    bad = [k for k, v in res.items() if not v["ok"]]
    print("\nscan: %d videos, %d bad. reasons: %s" % (len(res), len(bad), dict(reasons.most_common(8))))
    json.dump(res, open(os.path.join(app, "logs", "frames_scan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mp4", nargs="?")
    ap.add_argument("og", nargs="?")
    ap.add_argument("--scan", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--thr", type=float, default=0.004)
    ap.add_argument("--dead-gap", type=float, default=8.0)
    ap.add_argument("--preamble", type=float, default=4.0)
    a = ap.parse_args()
    if a.scan:
        scan(a.scan, workers=a.workers, thr=a.thr, dead_gap=a.dead_gap, preamble=a.preamble)
    else:
        o = json.load(open(a.og, encoding="utf-8"))
        r0 = o["runs"][0]
        app_dir = os.path.dirname(os.path.dirname(os.path.abspath(a.og)))
        _tid = o.get("id") or os.path.basename(a.og)[:-5]
        r = check(
            a.mp4, r0.get("states") or [], r0.get("t0"),
            thr=a.thr, dead_gap=a.dead_gap, preamble=a.preamble,
            steps=_steps_of(app_dir, _tid),
            dead_zone_ok=load_dead_zone_ok(app_dir if os.path.exists(os.path.join(app_dir, "tier_config.json")) else None, _tid),
        )
        print(json.dumps({k: v for k, v in r.items() if k != "frames"}, ensure_ascii=False, indent=1))
