#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, subprocess, sys, tempfile, types
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import rec_ffmpeg as RF      # noqa: E402
import deploy_readkit as DR  # noqa: E402
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
def near(a, b, tol): return a is not None and abs(a - b) <= tol


class Clock:
    def __init__(self, t=100.0): self.t = t
    def mono(self): return self.t
    def sleep(self, s): self.t += s; self.hook()
    hook = lambda self: None


class FakeFF:
    def __init__(self, clk, pp, first, ot, exit_err=None):
        self.clk, self.pp, self.first, self.ot, self.exit_err = clk, pp, first, ot, exit_err
        self.pid = 4242; self.returncode = None; self.q_at = None
        self.stdin = types.SimpleNamespace(write=self._w, flush=lambda: None, close=lambda: None)
        self.stderr = types.SimpleNamespace(read=lambda: (exit_err or "").encode())
        if exit_err: self.returncode = 1
    def _w(self, b):
        if b == b"q": self.q_at = self.clk.t; self.returncode = 0
    def poll(self): return self.returncode
    def wait(self, t=None): return self.returncode
    def kill(self): self.returncode = -9
    def tick(self):
        if self.returncode is not None or self.clk.t < self.first: return
        o = self.ot(self.clk.t)
        with open(self.pp, "a") as f: f.write("frame=%d\nout_time_us=%d\nprogress=continue\n" % (max(1, int(o * 10)), int(o * 1e6)))


tmp = tempfile.mkdtemp(prefix="mf_rec_")
try:
    c = RF.build_cmd(r"C:\x\r.mp4", 10)
    ck("cmd:-fps_mode cfr -r 10", (c[c.index("-fps_mode") + 1], c[c.index("-r") + 1]), ("cfr", "10"))
    ck("cmd:没有 -use_wallclock_as_timestamps / vfr", ("-use_wallclock_as_timestamps" in c, "vfr" in c), (False, False))
    ck("cmd:-progress <mp4>.progress -stats_period 0.1", (c[c.index("-progress") + 1], c[c.index("-stats_period") + 1]), (r"C:\x\r.mp4.progress", "0.1"))
    ck("cmd:gdigrab desktop", (c[c.index("-f") + 1], c[c.index("-i") + 1]), ("gdigrab", "desktop"))
    cl = RF.build_cmd("r.mp4", 10, legacy_vsync=True)
    ck("cmd 老 ffmpeg:-vsync cfr", (cl[cl.index("-vsync") + 1], "-fps_mode" in cl), ("cfr", False))

    clk = Clock(100.0); path = os.path.join(tmp, "a", "recording.mp4"); pp = path + ".progress"
    ffs = []
    def popen(cmd):
        f = FakeFF(clk, pp, first=107.0, ot=lambda t: t - 107.0); ffs.append((cmd, f)); clk.hook = f.tick; return f
    t_call = clk.t
    r = RF.rec_start(path, 10, popen=popen, mono=clk.mono, wall=clk.mono, sleep=clk.sleep)
    t_ret = clk.t
    ck("rec_start 等到第一帧才返回(返回时刻 ≥ 107)", t_ret >= 107.0, True)
    ck("rec_start 返回 lag / t0_wall / cmd_mode", (sorted(k for k in r if k in ("lag", "t0_wall", "cmd_mode")), r["cmd_mode"]), (["cmd_mode", "lag", "t0_wall"], "fps_mode"))
    t0, err, how = RF.host_t0(t_ret + 0.25, r, t_call)
    ck("宿主 t0 = 返回时刻 − lag − 0.25 ≈ 视频 0 秒(107)误差 ≤0.15 s", (near(t0, 107.0, 0.15), how), (True, "lag"))
    lt0, lerr, lhow = RF.host_t0(t_ret + 0.25, {"path": path}, t_call)
    ck("兼容回包(无 lag 字段)→ 中点估(中点回退，早 ~3.5 s),不崩", (lhow, near(lt0, 103.6, 0.2), near(lerr, 3.6, 0.2)), ("legacy", True, True))
    g0, _, ghow = RF.host_t0(t_ret, r, t_call, clock="guest")
    ck("clock=guest → 用 t0_wall", (ghow, near(g0, 107.0, 0.06)), ("t0_wall", True))
    try: RF.rec_start(path, 10, popen=popen, mono=clk.mono, wall=clk.mono, sleep=clk.sleep); ck("重复开录报 already active", False, True)
    except RuntimeError as e: ck("重复开录报 already active", "already active" in str(e), True)

    f = ffs[-1][1]
    f.ot = lambda t: (t - 107.0) - 13.0 if t < 180 else min(t - 107.0, 60.0 + 2 * (t - 180.0))
    clk.t = 180.0; f.tick()
    s = RF.rec_stop(mono=clk.mono, sleep=clk.sleep)
    ck("rec_stop:span = 73 s", near(s["span"], 73.0, 0.01), True)
    ck("rec_stop:lag_at_stop ≈ 13 s", near(s["lag_at_stop"], 13.0, 0.05), True)
    ck("rec_stop:等 out_time 追到 span − 0.3 才发 q(不丢积压帧)", (s["caught_up"], f.q_at is not None and f.q_at >= 186.3), (True, True))
    ck("rec_stop:out_time ≥ 72.7(改前直接 q 只有 60 s)", s["out_time"] >= 72.7, True)
    ck("rec_stop 之后不在录", RF.REC["proc"], None)
    ck("没在录时 rec_stop → None", RF.rec_stop(mono=clk.mono, sleep=clk.sleep), None)
    clk2 = Clock(0.0); p2 = os.path.join(tmp, "b", "r.mp4")
    def popen2(cmd):
        f2 = FakeFF(clk2, p2 + ".progress", first=1.0, ot=lambda t: max(0.0, (t - 1.0) * 0.5)); clk2.hook = f2.tick; ffs.append((cmd, f2)); return f2
    RF.rec_start(p2, 10, popen=popen2, mono=clk2.mono, wall=clk2.mono, sleep=clk2.sleep)
    clk2.t = 50.0
    s2 = RF.rec_stop(mono=clk2.mono, sleep=clk2.sleep, catchup=5)
    ck("追不上:等满 catchup 后照样发 q 封口,caught_up=False", (s2["caught_up"], ffs[-1][1].q_at is not None), (False, True))

    clk3 = Clock(0.0); p3 = os.path.join(tmp, "c", "r.mp4"); calls = []
    def popen3(cmd):
        calls.append(cmd)
        if "-fps_mode" in cmd: return FakeFF(clk3, p3 + ".progress", first=0, ot=lambda t: 0, exit_err="Unrecognized option 'fps_mode'.")
        f3 = FakeFF(clk3, p3 + ".progress", first=0.5, ot=lambda t: t - 0.5); clk3.hook = f3.tick; return f3
    r3 = RF.rec_start(p3, 10, popen=popen3, mono=clk3.mono, wall=clk3.mono, sleep=clk3.sleep)
    ck("老 ffmpeg:第二次用 -vsync cfr,cmd_mode=vsync", (len(calls), "-vsync" in calls[1], r3["cmd_mode"]), (2, True, "vsync"))
    RF.rec_stop(mono=clk3.mono, sleep=clk3.sleep)
    clk4 = Clock(0.0); p4 = os.path.join(tmp, "d", "r.mp4")
    try: RF.rec_start(p4, popen=lambda cmd: FakeFF(clk4, p4 + ".progress", first=0, ot=lambda t: 0, exit_err="gdigrab: Could not get desktop"), mono=clk4.mono, wall=clk4.mono, sleep=clk4.sleep); ck("ffmpeg 退出 → 报错带 stderr", False, True)
    except RuntimeError as e: ck("ffmpeg 退出 → 报错带 stderr", "Could not get desktop" in str(e), True)
    def popen5(cmd):
        f5 = FakeFF(clk4, p4 + ".progress", first=1e9, ot=lambda t: 0); clk4.hook = f5.tick; return f5
    try: RF.rec_start(p4, popen=popen5, mono=clk4.mono, wall=clk4.mono, sleep=clk4.sleep); ck("30 s 没出帧 → 报错", False, True)
    except RuntimeError as e: ck("30 s 没出帧 → 报错、不留在录状态", ("no frame" in str(e), RF.REC["proc"]), (True, None))
    ck("dispatch rec_state", RF.dispatch({"op": "rec_state"})["active"], False)

    def mp4(sec, ver=0, ts=1000):
        if ver == 0: body = bytes([0, 0, 0, 0]) + b"\0" * 8 + ts.to_bytes(4, "big") + int(sec * ts).to_bytes(4, "big")
        else: body = bytes([1, 0, 0, 0]) + b"\0" * 16 + ts.to_bytes(4, "big") + int(sec * ts).to_bytes(8, "big")
        return b"\0\0\0\x18ftypisom" + b"\0" * 12 + b"\0\0\0\x08mdat" + b"x" * 64 + b"\0\0\0\x6cmoov\0\0\0\x6cmvhd" + body + b"\0" * 80
    ck("mp4_duration v0", near(RF.mp4_duration(mp4(72.2)), 72.2, 0.002), True)
    ck("mp4_duration v1", near(RF.mp4_duration(mp4(81.7, ver=1, ts=90000)), 81.7, 0.002), True)
    ck("mp4_duration 没有 mvhd → None", RF.mp4_duration(b"\0\0\0\x18ftypisom"), None)
    ck("stop_report:视频 72.2 / 实跑 71.65 → 不告警", RF.stop_report(71.65, None, 72.2)["warn"], [])
    ck("stop_report:视频 58.7 / 实跑 71 → 告警短", any("短" in w for w in RF.stop_report(71.0, None, 58.7)["warn"]), True)
    ck("stop_report:没追平 → 告警", any("追平" in w for w in RF.stop_report(10, {"caught_up": False}, 10)["warn"]), True)

    logp = os.path.join(tmp, "rec_debug.jsonl"); now = [1000.0]; seen = []
    def call_new(op, **kw):
        seen.append(op); now[0] += 7.3
        if op == "rec_start": return {"path": kw["path"], "lag": 0.1, "t0_wall": 5.0}
        return {"path": seen_path[0], "span": 40.35, "out_time": 41.1, "lag_at_stop": 0.4, "caught_up": True}
    seen_path = [None]
    hr = RF.HostRecorder(call_new, lambda p: mp4(41.1), r"C:\Windows\Temp\forge_rec", debug_log=logp, now=lambda: now[0])
    t0 = hr.start(); seen_path[0] = hr.path
    ck("HostRecorder 标准回包:t0 = 返回 − lag − 0.25", near(t0, 1007.3 - 0.1 - 0.25, 1e-6), True)
    ck("HostRecorder 标准回包:t0_err 小(0.5)", hr.t0_err, 0.5)
    ck("HostRecorder 路径在 guest_dir 下、每次新目录", hr.path.startswith("C:\\Windows\\Temp\\forge_rec\\") and hr.path.endswith("\\recording.mp4"), True)
    now[0] += 40
    data = hr.stop()
    line = json.loads(open(logp).read().splitlines()[-1])
    ck("HostRecorder stop → mp4 字节 + 调试行(t0_how / check)", (data[:12] == mp4(1)[:12], line["t0_how"], line["check"]["warn"]), (True, "lag", []))
    def call_old(op, **kw):
        now[0] += 7.0
        if op == "rec_start": return {"path": kw["path"], "pid": 1}
        return {"path": hr2.path_seen, "size": 10, "rc": 0}
    hr2 = RF.HostRecorder(call_old, lambda p: mp4(30), "C:\\r", now=lambda: now[0]); t_before = now[0]
    t0b = hr2.start(); hr2.path_seen = hr2.path
    ck("HostRecorder 兼容回包:中点估 t0、标 legacy、不崩", (near(t0b, t_before + 3.5, 1e-6), hr2.dbg["t0_how"], hr2.t0_err), (True, "legacy", 3.5))
    ck("HostRecorder 兼容回包:stop 正常(回包缺 span 只少核对项)", hr2.stop()[:4], mp4(1)[:4])
    st = {"active": True}
    def call_stale(op, **kw):
        if op == "rec_start":
            if st["active"]: raise RuntimeError("RuntimeError: recording already active")
            return {"path": kw["path"], "lag": 0.0}
        st["active"] = False; return {"path": "C:\\old\\recording.mp4"}
    hr3 = RF.HostRecorder(call_stale, lambda p: b"", "C:\\r", now=lambda: now[0])
    hr3.start(); ck("残留录像(already active)→ 先停再开", st["active"], False)
    hr4 = RF.HostRecorder(lambda op, **kw: {"path": kw.get("path")} if op == "rec_start" else {"path": "C:\\other\\x.mp4"}, lambda p: mp4(1), "C:\\r", now=lambda: now[0])
    hr4.start()
    try: hr4.stop(); ck("回包路径不是本次的 → 报错", False, True)
    except RuntimeError as e: ck("回包路径不是本次的 → 报错", "unowned" in str(e), True)
    hr5 = RF.HostRecorder(lambda op, **kw: {"path": kw.get("path")} if op == "rec_start" else {}, lambda p: b"\0\0\0\x18ftypisom", "C:\\r", now=lambda: now[0])
    hr5.start()
    try: hr5.stop(); ck("mp4 没封口(没有 moov)→ 报错", False, True)
    except RuntimeError as e: ck("mp4 没封口(没有 moov)→ 报错", "not finalized" in str(e), True)

    ck("缺省 FILES 不含 rec_ffmpeg(读取库 manifest 不变)", "rec_ffmpeg.py" in DR.FILES, False)
    dd = os.path.join(tmp, "dep"); m = DR.deploy_local(dd, files=("rec_ffmpeg.py",))
    ck("--files rec_ffmpeg.py 只部署这一个", (sorted(os.listdir(dd)), list(m["files"])), (["rec_ffmpeg.py", "rk_manifest.json"], ["rec_ffmpeg.py"]))
    pl = DR.deploy_endpoint("http://127.0.0.1:1", "C:\\readkit", files=("rec_ffmpeg.py",))
    ck("endpoint dry-run 路径 C:\\readkit\\rec_ffmpeg.py", [p["path"] for p in pl["plan"]][:1], ["C:\\readkit\\rec_ffmpeg.py"])
    rr = subprocess.run([sys.executable, os.path.join(TOOLS, "lib", "deploy_readkit.py"), "--dest", os.path.join(tmp, "dep2"), "--files", "nope.py"], capture_output=True, text=True)
    ck("--files 不认识的文件 → 报错退出", (rr.returncode != 0, "不认识" in rr.stderr), (True, True))

    import sign_record as SR
    app = os.path.join(tmp, "app"); os.makedirs(os.path.join(app, "logs"))
    rep = SR._rec_check(app, "S001", 0, 100.0, 171.65, mp4(72.2), types.SimpleNamespace(rec_t0_err=0.5))
    rep2 = SR._rec_check(app, "S002", 1, 100.0, 171.0, mp4(58.7), object())
    lines = [json.loads(x) for x in open(os.path.join(app, "logs", "rec_debug_sign.jsonl"))]
    ck("sign_record 核对:写 logs/rec_debug_sign.jsonl 两行", [x["tid"] for x in lines], ["S001", "S002"])
    ck("sign_record 核对:对齐的不告警、截尾的告警", (rep["warn"], bool(rep2["warn"]), rep["drift"]), ([], True, 0.55))
    ck("sign_record 核对:没录像 / 没时刻 → None 不报错", SR._rec_check(app, "S1", 0, None, None, None, object()), None)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

bad = 0
for n, ok, g, w in R:
    bad += not ok; print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_rec_ffmpeg: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
