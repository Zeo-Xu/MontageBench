#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import datetime as dt, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(T)
for d in ("lib", "heldout"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import mech_base as MB  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

VM = {"off": 0.0, "fail": set(), "n": 0, "cmds": []}
def now(): return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); cmd = self.rfile.read(n).decode("utf-8")
        VM["n"] += 1; VM["cmds"].append(cmd)
        if VM["n"] in VM["fail"]:
            self.send_response(500); self.end_headers(); return
        m = re.search(r"Set-Date -Date \(\[DateTimeOffset\]::Parse\('([^']+)'\)", cmd)
        if m: VM["off"] = (dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%SZ") - now()).total_seconds()
        m = re.search(r"Set-Date -Adjust \(\[TimeSpan\]::FromDays\((-?\d+)\)\)", cmd)
        if m: VM["off"] += int(m.group(1)) * 86400
        out = (now() + dt.timedelta(seconds=VM["off"])).isoformat() if "UtcNow" in cmd else ""
        b = json.dumps({"rc": 0, "out": out}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
EP = "http://127.0.0.1:%d" % srv.server_address[1]
def days(): return round(VM["off"] / 86400, 2)
def reset(): VM.update(off=0.0, fail=set(), n=0, cmds=[])

class Base(MB.Mechanic): pass
class OldRel(MB.Mechanic):
    def shift_clock(self, d): self.calls = getattr(self, "calls", []) + [d]; return True
class NoAbs(MB.Mechanic): CLOCK_ABSOLUTE = False
class Plain:
    pass
class PlainRel:
    def shift_clock(self, d): return True

reset(); m = Base(EP)
ck("① set_clock_offset(1) → 被测机 +1 天", (m.set_clock_offset(1), days()), (True, 1.0))
ck("① set_clock_offset(0) → 校回", (m.set_clock_offset(0), days()), (True, 0.0))
VM["off"] = 5 * 86400
r = m.normalize_clock(0)
ck("① normalize_clock:漂移 5 天 → 设回", (r["set"], r["ok"], days(), round(r["drift_s"] / 86400)), (True, True, 0.0, 5))
r = m.normalize_clock(0)
ck("① normalize_clock:已对齐 → 不再设", (r["set"], r["ok"]), (False, True))
reset(); m = Base(EP)
ck("① shift_clock(+1)(旧接口)= 绝对设置", (m.shift_clock(1), days(), any("-Adjust" in c for c in VM["cmds"])), (True, 1.0, False))
VM["fail"] = {VM["n"] + 1}
ck("① shift_clock(-1) 拨回失败 → False", m.shift_clock(-1), False)
ck("① 拨回失败后仍是 +1 天(不累积)", days(), 1.0)
ck("① 再 shift_clock(-1) → 回到 0", (m.shift_clock(-1), days()), (True, 0.0))
ck("① 非 http 端点 → False", Base("invalid-endpoint").set_clock_offset(1), False)
ck("① 非有限值 → False", Base(EP).set_clock_offset(float("nan")), False)

# ② clock_mode
ck("② 基类 → absolute", MB.clock_mode(Base(EP)), "absolute")
ck("② 只覆盖 shift_clock → relative", MB.clock_mode(OldRel(EP)), "relative")
ck("② CLOCK_ABSOLUTE=False → relative", MB.clock_mode(NoAbs(EP)), "relative")
ck("② 非 Mechanic 无拨钟 → None", MB.clock_mode(Plain()), None)
ck("② 非 Mechanic 只有 shift_clock → relative", MB.clock_mode(PlainRel()), "relative")

# ③ clock_begin / clock_end
reset(); m = Base(EP); VM["off"] = 6 * 86400
sh, info = MB.clock_begin(m, 0, 1)
ck("③ 第 1 趟:只校时(漂移 6 天 → 0),不拨", (sh, info["mode"], info["sync"]["set"], days()), (False, "absolute", True, 0.0))
sh, info = MB.clock_begin(m, 1, 1)
ck("③ 第 2 趟:拨快 1 天", (sh, info.get("set"), days()), (True, True, 1.0))
VM["fail"] = {VM["n"] + 1}
ck("③ 趟后拨回失败 → False(时钟仍 +1)", (MB.clock_end(m, sh, 1, info), days()), (False, 1.0))
sh, info = MB.clock_begin(m, 0, 1)
ck("③ 下一题第 1 趟开跑前被纠正", (info["sync"]["set"], days()), (True, 0.0))
reset(); o = OldRel(EP); sh, info = MB.clock_begin(o, 1, 1); MB.clock_end(o, sh, 1, info)
ck("③ relative 驱动:+1 / -1 照旧(驱动自己的 shift_clock)", (o.calls, info["mode"]), ([1, -1], "relative"))
ck("③ relative 驱动:开跑前先用基类校时(已对齐 → 只读不设)", ((info.get("sync") or {}).get("ok"), (info.get("sync") or {}).get("set"), any("Set-Date" in c for c in VM["cmds"])), (True, False, False))
o = OldRel(EP); sh, info = MB.clock_begin(o, 0, 1)
ck("③ relative 驱动第 1 趟:不拨", (sh, getattr(o, "calls", None)), (False, None))
class OldRelAdj(MB.Mechanic):
    def shift_clock(self, d): return self._clock_run("powershell -NoProfile -Command \"Set-Date -Adjust ([TimeSpan]::FromDays(%d)) | Out-Null\"" % d) is not None
reset(); o = OldRelAdj(EP)
sh, info = MB.clock_begin(o, 1, 1); ck("③ 自带 -Adjust 驱动:第 2 趟 +1", (sh, days()), (True, 1.0))
VM["fail"] = {VM["n"] + 1}
ck("③ 自带 -Adjust 驱动:拨回失败(仍 +1)", (MB.clock_end(o, sh, 1, info), days()), (False, 1.0))
sh, info = MB.clock_begin(o, 0, 1)
ck("③ 自带 -Adjust 驱动:下一题第 1 趟开跑前被校回", (sh, info["mode"], (info.get("sync") or {}).get("set"), days()), (False, "relative", True, 0.0))
sh, info = MB.clock_begin(o, 1, 1); MB.clock_end(o, sh, 1, info)
ck("③ 自带 -Adjust 驱动:再来一轮 +1 / -1 后回到 0(不累积)", days(), 0.0)
class OldRelNoSync(OldRelAdj): CLOCK_SYNC_RELATIVE = False
reset(); VM["off"] = 3 * 86400; o = OldRelNoSync(EP); sh, info = MB.clock_begin(o, 0, 1)
ck("③ CLOCK_SYNC_RELATIVE=False:不校时", ("sync" in info, days(), VM["n"]), (False, 3.0, 0))
class OwnNorm(MB.Mechanic):
    def shift_clock(self, d): return True
    def normalize_clock(self, force=False, tolerance_s=120): raise AssertionError("不该调")
reset(); o = OwnNorm(EP); sh, info = MB.clock_begin(o, 1, 1)
ck("③ 覆盖了 normalize_clock 的 relative 驱动:不调基类校时", (sh, "sync" in info, "sync_err" in info, VM["n"]), (True, False, False, 0))
ck("③ 无拨钟 mech:第 2 趟 shifted=False", MB.clock_begin(Plain(), 1, 1)[0], False)

app = tempfile.mkdtemp(prefix="clockabs_")
try:
    os.makedirs(os.path.join(app, "mech")); os.makedirs(os.path.join(app, "tasks")); os.makedirs(os.path.join(app, "logs"))
    open(os.path.join(app, "mech", "fake_mech.py"), "w").write(
        "import sys\nsys.path.insert(0, %r)\nimport mech_base as MB\n"
        "class M(MB.Mechanic):\n"
        " DRIVER_VERSION='1'; VIS_MAP=MB.ALL_VISIBLE; OP_CONTROLS={}; FIELD_READERS={}; TIMED_WRITERS=[]\n"
        " def prepare(self, t): return None\n"
        " def replay(self, t): return [{'_t': 1, '_nv': []}, {'_t': 2, '_nv': [], 'x': 1}], []\n" % os.path.join(TOOLS, "lib"))
    json.dump([{"id": "T1", "clean_steps": [{"op": "a", "args": {}}], "tests": []}], open(os.path.join(app, "tasks", "ledger.json"), "w"))
    json.dump({"wait_stable": {"enabled": False}}, open(os.path.join(app, "tier_config.json"), "w"))
    reset(); VM["off"] = 4 * 86400
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "heldout", "probe_states.py"), "--app", app, "--ids", "T1", "--endpoint", EP, "--mech", "fake_mech:M", "--no-layout-perturb"],
                       capture_output=True, text=True, timeout=120, env=dict(os.environ, RK_WAIT_STABLE="0", PYTHONDONTWRITEBYTECODE="1"))
    o = json.load(open(os.path.join(app, "oracle_generation_probe", "T1.json")))
    r0, r1 = o["runs"]
    ck("④ probe_states 退出 0", r.returncode, 0)
    ck("④ 第 1 趟:校时(漂移 4 天被纠正),不拨", ((r0.get("clock") or {}).get("mode"), ((r0.get("clock") or {}).get("sync") or {}).get("set"), "clock_shift_days" in r0), ("absolute", True, False))
    ck("④ 第 2 趟:clock_shift_days=1、拨回成功", (r1.get("clock_shift_days"), (r1.get("clock") or {}).get("restored")), (1, True))
    ck("④ 结束后被测机时钟 = 宿主", days(), 0.0)
    ck("④ 全程没用 Set-Date -Adjust", any("-Adjust" in c for c in VM["cmds"]), False)
finally:
    shutil.rmtree(app, ignore_errors=True); srv.shutdown()

bad = 0
for n, ok, got, want in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
