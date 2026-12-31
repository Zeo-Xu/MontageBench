#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rec_ffmpeg.py — Guest-side ffmpeg screen recorder and HostRecorder synchronization helper."""
import json, os, re, subprocess, sys, time

FPS = 10
RTT_HALF = 0.25
FIRST_FRAME_TIMEOUT_S = 30
STOP_CATCHUP_S = 60
STOP_SLACK_S = 0.3
NOWIN = 0x08000000

REC = {"proc": None, "path": None, "t0": None, "t_first": None, "cmd": None}


def build_cmd(path, fps=FPS, progress=None, legacy_vsync=False, ffmpeg="ffmpeg", src=("-f", "gdigrab", "-draw_mouse", "1"), inp="desktop"):
    pp = progress or (path + ".progress")
    cfr = ["-vsync", "cfr"] if legacy_vsync else ["-fps_mode", "cfr"]
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-progress", pp, "-stats_period", "0.1",
            *src, "-framerate", str(fps), "-i", inp, *cfr, "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", path]


def progress(pp):
    try:
        with open(pp, encoding="utf-8", errors="replace") as f: txt = f.read()
    except OSError: return 0, 0.0
    fr = re.findall(r"^frame=(\d+)", txt, re.M); us = re.findall(r"^out_time_us=(\d+)", txt, re.M)
    return (int(fr[-1]) if fr else 0), (int(us[-1]) / 1e6 if us else 0.0)


def _popen(cmd):
    kw = {"creationflags": NOWIN} if os.name == "nt" else {}
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **kw)


def _stderr(p):
    try: return (p.stderr.read() or b"")[:400].decode("utf-8", "replace")
    except Exception: return ""


def rec_start(path, fps=FPS, popen=None, mono=time.monotonic, wall=time.time, sleep=time.sleep, first_timeout=FIRST_FRAME_TIMEOUT_S, **_ignored):
    popen = popen or _popen
    if REC["proc"] is not None and REC["proc"].poll() is None: raise RuntimeError("recording already active")
    d = os.path.dirname(path)
    if d: os.makedirs(d, exist_ok=True)
    pp = path + ".progress"
    try: os.remove(pp)
    except OSError: pass
    for legacy in (False, True):
        cmd = build_cmd(path, fps, pp, legacy_vsync=legacy)
        p = popen(cmd); REC.update(proc=p, path=path, t0=wall(), t_first=None, cmd="vsync" if legacy else "fps_mode")
        t_end = mono() + first_timeout; err = None
        while mono() < t_end:
            if p.poll() is not None: err = _stderr(p); break
            fr, ot = progress(pp)
            if fr >= 1: REC["t_first"] = mono() - ot; break
            sleep(0.05)
        if REC["t_first"] is not None: break
        REC["proc"] = None
        if err is not None and not legacy and "fps_mode" in err: continue
        if err is not None: raise RuntimeError("ffmpeg exited: %s" % err)
        try: p.kill()
        except Exception: pass
        raise RuntimeError("ffmpeg produced no frame in %d s" % first_timeout)
    now_m, now_w = mono(), wall()
    lag = now_m - REC["t_first"]
    return {"path": path, "pid": getattr(REC["proc"], "pid", None), "lag": lag, "t0_wall": now_w - lag, "fps": fps, "cmd_mode": REC["cmd"]}


def rec_stop(mono=time.monotonic, sleep=time.sleep, catchup=STOP_CATCHUP_S):
    p = REC["proc"]
    if p is None: return None
    span = (mono() - REC["t_first"]) if REC.get("t_first") is not None else None
    pp = REC["path"] + ".progress"; lag0 = None; caught = None
    if span:
        t_end = mono() + catchup; caught = False
        while mono() < t_end and p.poll() is None:
            fr, ot = progress(pp)
            if lag0 is None: lag0 = span - ot
            if ot >= span - STOP_SLACK_S: caught = True; break
            sleep(0.2)
    try:
        p.stdin.write(b"q"); p.stdin.flush(); p.stdin.close()
    except Exception: pass
    try: p.wait(90)
    except Exception:
        try: p.kill(); p.wait(10)
        except Exception: pass
    REC["proc"] = None
    fr, ot = progress(pp); path = REC["path"]
    return {"path": path, "size": os.path.getsize(path) if path and os.path.exists(path) else 0, "rc": getattr(p, "returncode", None),
            "span": span, "frames": fr, "out_time": ot, "lag_at_stop": lag0, "caught_up": caught}


def dispatch(a):
    op = a.get("op")
    if op == "rec_start": return rec_start(a["path"], int(a.get("fps", FPS)))
    if op == "rec_stop": return rec_stop()
    if op == "rec_state": return {"active": REC["proc"] is not None and REC["proc"].poll() is None, "path": REC["path"]}
    raise RuntimeError("unknown rec op %r" % op)


def host_t0(t_return, start_res, t_call=None, rtt_half=RTT_HALF, clock="host"):
    r = start_res if isinstance(start_res, dict) else {}
    if clock == "guest" and r.get("t0_wall") is not None: return float(r["t0_wall"]), 0.3, "t0_wall"
    if r.get("lag") is not None: return t_return - float(r["lag"]) - rtt_half, max(0.5, rtt_half * 2), "lag"
    if t_call is None: return t_return, 0.0, "legacy"
    return (t_call + t_return) / 2, (t_return - t_call) / 2, "legacy"


def mp4_duration(data):
    try:
        i = data.rfind(b"mvhd")
        if i < 4: return None
        ver = data[i + 4]
        if ver == 1: ts = int.from_bytes(data[i + 24:i + 28], "big"); du = int.from_bytes(data[i + 28:i + 36], "big")
        else: ts = int.from_bytes(data[i + 16:i + 20], "big"); du = int.from_bytes(data[i + 20:i + 24], "big")
        return du / ts if ts else None
    except Exception: return None


def stop_report(host_span, stop_res=None, video_s=None, tol=1.5):
    r = stop_res if isinstance(stop_res, dict) else {}
    out = {"host_span": host_span, "video_s": video_s, "guest_span": r.get("span"), "out_time": r.get("out_time"), "lag_at_stop": r.get("lag_at_stop"), "warn": []}
    if host_span is not None and video_s is not None:
        out["drift"] = round(video_s - host_span, 2)
        if video_s < host_span - tol: out["warn"].append("视频比实跑短 %.1fs(停录丢积压帧 / 帧率压缩?)" % (host_span - video_s))
        elif video_s > host_span + tol + 1.5: out["warn"].append("视频比实跑长 %.1fs(t0 早了?)" % (video_s - host_span))
    if r.get("caught_up") is False: out["warn"].append("停录前编码没追平(等了 %ds)" % STOP_CATCHUP_S)
    return out


class HostRecorder:
    def __init__(self, call, fetch, guest_dir, debug_log=None, fps=FPS, clock="host", now=time.time):
        self.call, self.fetch, self.guest_dir, self.debug_log, self.fps, self.clock, self.now = call, fetch, guest_dir, debug_log, fps, clock, now
        self.path = None; self.t0 = None; self.t0_err = None; self.dbg = {}

    def _path(self):
        import uuid
        sep = "\\" if ("\\" in self.guest_dir or ":" in self.guest_dir[:3]) else "/"
        return self.guest_dir.rstrip("\\/") + sep + uuid.uuid4().hex + sep + "recording.mp4"

    def start(self):
        path = self._path(); t_call = self.now()
        try: r = self.call("rec_start", path=path, fps=self.fps)
        except Exception as e:
            if "already active" not in str(e): raise
            try: self.call("rec_stop")
            except Exception: pass
            t_call = self.now(); r = self.call("rec_start", path=path, fps=self.fps)
        t_ret = self.now()
        self.t0, self.t0_err, how = host_t0(t_ret, r, t_call, clock=self.clock)
        self.path = (r.get("path") if isinstance(r, dict) else None) or path
        self.dbg = {"t0": self.t0, "t0_err": self.t0_err, "t0_how": how, "start": r, "t_call": t_call, "t_ret": t_ret}
        return self.t0

    def stop(self):
        if not self.path: return None
        t_stop = self.now()
        try: r = self.call("rec_stop")
        finally: path, self.path = self.path, None
        gp = (r or {}).get("path") if isinstance(r, dict) else None
        if gp and gp != path: raise RuntimeError("recorder returned unowned path %r" % gp)
        data = self.fetch(path)
        vs = mp4_duration(data) if data else None
        rep = stop_report((t_stop - self.t0) if self.t0 is not None else None, r, vs)
        if self.debug_log:
            try:
                with open(self.debug_log, "a", encoding="utf-8") as f: f.write(json.dumps(dict(self.dbg, stop=r, t_stop=t_stop, check=rep), ensure_ascii=False, default=str) + "\n")
            except Exception: pass
        self.dbg["check"] = rep
        if not data or b"ftyp" not in data[:64] or b"moov" not in data: raise RuntimeError("mp4 not finalized")
        return data


if __name__ == "__main__":
    print(__doc__)
