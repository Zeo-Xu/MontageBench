#!/usr/bin/env python3
import os, sys, json, tempfile
GATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
sys.path.insert(0, GATES)
import readkit as RK
import read_stable as RS
ok = fail = 0
def check(name, cond, info=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, info)

class Clock:
    def __init__(s): s.t = 0.0
    def now(s): return s.t
    def sleep(s, d): s.t += d

def mk_read(clock, seq, cost=0.05):
    def read():
        clock.t += cost
        for tu, v in seq:
            if clock.t < tu: return v
        return seq[-1][1]
    return read

c = Clock(); r = mk_read(c, [(99, {"a": 1})])
v, t = RK.wait_stable(r, first={"a": 1}, first_t=0.0, clock=c.now, sleep=c.sleep)
check("stable_fast", t["stable"] and t["reads"] == 3 and 1.0 <= t["waited_s"] <= 1.3, t)
c = Clock(); r = mk_read(c, [(0.8, {"s": "Processing..."}), (99, {"s": "3 matches"})])
v, t = RK.wait_stable(r, first={"s": "Processing..."}, first_t=0.0, clock=c.now, sleep=c.sleep)
check("settles_late", v == {"s": "3 matches"} and t["stable"] and t["changed"] == 1 and t["waited_s"] < 2.5, t)
c = Clock(); r = mk_read(c, [(2.5, {"s": "Processing..."}), (99, {"s": "3 matches"})])
v, t = RK.wait_stable(r, first={"s": "Processing..."}, first_t=0.0, clock=c.now, sleep=c.sleep)
check("transient_no_probe", v == {"s": "Processing..."} and t["stable"], t)
c = Clock(); r = mk_read(c, [(2.5, {"s": "Processing..."}), (99, {"s": "3 matches"})])
pb2 = lambda: {"busy": "text:Processing..." if c.t < 2.5 else None, "inflight": 0, "net_idle_ms": 9999}
v, t = RK.wait_stable(r, probe=pb2, first={"s": "Processing..."}, first_t=0.0, clock=c.now, sleep=c.sleep)
check("transient_probe", v == {"s": "3 matches"} and t["stable"] and t["waited_s"] < 4.5, t)
c = Clock(); n = [0]
def r3():
    c.t += 0.05; n[0] += 1; return {"x": n[0]}
v, t = RK.wait_stable(r3, clock=c.now, sleep=c.sleep)
check("cap", (not t["stable"]) and t["why"] == "cap" and 8.0 <= t["waited_s"] <= 8.6, t)
c = Clock(); r = mk_read(c, [(99, {"a": 1})])
pb = lambda: {"busy": "text:Processing..." if c.t < 3 else None, "inflight": 0, "net_idle_ms": 9999}
v, t = RK.wait_stable(r, probe=pb, first={"a": 1}, first_t=0.0, clock=c.now, sleep=c.sleep)
check("busy_gate", t["stable"] and t["waited_s"] >= 4.0 and t.get("gate_block_n", 0) >= 3, t)
c = Clock(); r = mk_read(c, [(99, {"a": 1})])
pn = lambda: {"busy": None, "inflight": 1 if c.t < 2 else 0, "net_idle_ms": 0 if c.t < 2 else (c.t - 2) * 1000}
v, t = RK.wait_stable(r, probe=pn, clock=c.now, sleep=c.sleep)
check("net_gate", t["stable"] and t["waited_s"] >= 3.4, t)
c = Clock(); n = [0]
def r6():
    c.t += 0.05; n[0] += 1; return {"f": "x", "clock": n[0], "_t": c.t}
v, t = RK.wait_stable(r6, fields=["f"], clock=c.now, sleep=c.sleep)
check("fields", t["stable"] and t["waited_s"] < 1.4, t)
v, t = RK.wait_stable(r6, ignore=["clock"], clock=c.now, sleep=c.sleep)
check("ignore", t["stable"] and t["waited_s"] < 1.4, t)
c = Clock(); r = mk_read(c, [(99, {"a": 1})])
def pe(): raise RuntimeError("cdp gone")
v, t = RK.wait_stable(r, probe=pe, clock=c.now, sleep=c.sleep)
check("probe_err", t["stable"] and "probe_err" in t, t)
# 8 timed rules
reg = [{"op": "re:^copy_", "delay_s": 30, "fields": ["clipboard"]}, {"op": "set_autolock", "delay_s": 300, "delay_arg": "minutes", "arg_scale": 60}]
rs = RK.timed_rules_for([{"op": "select"}, {"op": "copy_password", "args": {}}], reg)
check("timed_hit", len(rs) == 1 and rs[0]["delay_s"] == 30 and rs[0]["i"] == 1, rs)
rs2 = RK.timed_rules_for([{"op": "set_autolock", "args": {"minutes": 5}}], reg)
check("timed_arg", rs2 and rs2[0]["delay_s"] == 300, rs2)
reg2 = [{"op": "settings_toggle", "args": {"name": "Clear Clipboard Content After"}, "delay_s": 30}, {"op": "settings_toggle", "args": {"name": "re:^App is idle"}, "delay_s": 60}]
check("timed_args", [r["delay_s"] for r in RK.timed_rules_for([{"op": "settings_toggle", "args": {"name": "Clear Clipboard Content After"}}, {"op": "settings_toggle", "args": {"name": "Hide Sensitive Fields"}}, {"op": "settings_toggle", "args": {"name": "App is idle for"}}], reg2)] == [30, 60])
check("timed_none", RK.timed_rules_for([{"op": "select"}], reg) == [] and RK.timed_rules_for([{"op": "copy_x"}], []) == [])
s, cut = RK.timed_wait_s(rs, None, since_s=5); check("timed_wait", abs(s - 31.0) < 1e-6 and not cut, s)
s, cut = RK.timed_wait_s(rs2 + [{"delay_s": 2000}], None); check("timed_cut", cut and s == 900, s)
# 9 wait_saved
c = Clock()
ps = lambda: {"saving": c.t < 3, "saved": c.t >= 3, "inflight": 0, "net_idle_ms": 999}
t = RK.wait_saved(ps, clock=c.now, sleep=c.sleep); check("saved", t["ok"] and t["via"] == "saved" and 3 <= t["waited_s"] <= 4.1, t)
c = Clock(); pn2 = lambda: {"saving": False, "saved": None, "inflight": 0, "net_idle_ms": 0 if c.t < 2 else 800}
t = RK.wait_saved(pn2, clock=c.now, sleep=c.sleep); check("saved_net", t["ok"] and t["via"] == "net_idle" and t["waited_s"] >= 2, t)
c = Clock(); t = RK.wait_saved(lambda: {"saving": True}, cfg={"saved_cap_s": 5}, clock=c.now, sleep=c.sleep); check("saved_cap", not t["ok"] and t["via"] == "cap", t)

class FakeMech:
    def __init__(s, endpoint=None): s.v = {"a": 0}; s.ops = []; s.flip_at = None; s.n = 0
    def reset(s): s.v = {"a": 0}
    def do(s, op, args): s.ops.append(op); s.v = {"a": s.v["a"] + 1}
    def snapshot(s):
        s.n += 1; d = dict(s.v)
        if s.n == 1: d["_env"] = {"w": 1}
        return d
    def prepare(s, task): s.prepared = dict(task)
    def replay(s, task):
        st = [s.snapshot()]
        for x in task["clean_steps"]: s.do(x["op"], {}); st.append(s.snapshot())
        return st, []
class GuestMech(FakeMech):
    def replay(s, task):
        st = [dict(s.v)]
        for x in task["clean_steps"]: s.ops.append(x["op"]); s.v = {"a": s.v["a"] + 1}; st.append(dict(s.v))
        s.v = {"a": 99}
        return st, []
d = tempfile.mkdtemp()
json.dump({"volatile_fields": ["clock"], "wait_stable": {"cap_s": 3, "min_span_s": 0.2, "poll_s": 0.1}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(FakeMech(), d, tool="t"); m._ws.ctx(task="T1", run=0)
task = {"id": "T1", "clean_steps": [{"op": "x"}, {"op": "y"}]}
m.prepare(task); check("flag_in_prepare", "_wait_stable" in m.prepared)
st, er = m.replay(task); sm = m._ws.take()
check("wrap_host", [x["a"] for x in st] == [0, 1, 2] and sm["by_rule"].get("R1") == 3 and "_wait_stable" not in task, sm)
check("wrap_meta", st[0].get("_env") == {"w": 1}, st[0])
m = RS.wrap(GuestMech(), d, tool="t"); st, er = m.replay({"clean_steps": [{"op": "x"}]}); sm = m._ws.take()
check("wrap_guest_escalate", st[-1].get("_ws_escalated") == 1 and sm["by_rule"].get("R1-tail") == 1 and sm["by_rule"].get("R1-mode") == 1, (st, sm))
json.dump({"volatile_fields": ["clock"], "wait_stable": {"cap_s": 3, "min_span_s": 0.2, "poll_s": 0.1, "batch": "tail"}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(GuestMech(), d, tool="t"); st, er = m.replay({"clean_steps": [{"op": "x"}]}); sm = m._ws.take()
check("wrap_guest_tail", st[-1].get("_ws_tail", {}).get("fields_changed") == ["a"] and st[-1]["a"] == 1 and sm["by_rule"].get("R1-tail") == 1, (st, sm))
json.dump({"volatile_fields": ["clock"], "wait_stable": {"cap_s": 3, "min_span_s": 0.2, "poll_s": 0.1, "batch": "stepwise"}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(GuestMech(), d, tool="t"); st, er = m.replay({"clean_steps": [{"op": "x"}, {"op": "y"}]}); sm = m._ws.take()
check("wrap_stepwise", [x["a"] for x in st] == [0, 1, 2] and sm["by_rule"].get("R1") == 3, (st, sm))
m = RS.wrap(FakeMech(), d, tool="t"); m._ws.only_steps = {2}; m.reset(); st, er = m.replay({"clean_steps": [{"op": "x"}, {"op": "y"}]}); sm = m._ws.take()
check("only_steps", sm["by_rule"].get("R1") == 1 and sm["events"][0]["step"] == 2, sm)
os.environ["RK_WAIT_STABLE"] = "0"; m = RS.wrap(FakeMech(), d); check("env_off", m._ws is None); del os.environ["RK_WAIT_STABLE"]
json.dump({"wait_stable": {"enabled": False}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(FakeMech(), d); check("cfg_off", m._ws is None)
os.environ["RK_WAIT_STABLE"] = "1"; m = RS.wrap(FakeMech(), d); check("env_on", m._ws is not None); del os.environ["RK_WAIT_STABLE"]
json.dump({"reload_op": {"op": "reload_page"}, "wait_stable": {"rule3": True, "cap_s": 2, "min_span_s": 0.1, "poll_s": 0.05, "saved_cap_s": 1}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(FakeMech(), d); m._ws.saved_before_reload = True; m.do("reload_page", {}); m.do("x", {}); sm = m._ws.take()
check("r3_reload", sm["by_rule"].get("R3") == 1 and RS.has_reload(m, [{"op": "reload_page"}]) and not RS.has_reload(m, [{"op": "x"}]), sm)
json.dump({"reload_op": {"op": "reload_page"}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(FakeMech(), d); check("r3_not_saas", not RS.has_reload(m, [{"op": "reload_page"}])); m._ws.saw_save = True; check("r3_saw_save", RS.has_reload(m, [{"op": "reload_page"}]))
c = Clock(); n = [0]
def rt():
    c.t += 0.05; n[0] += 1; return {"out_current_time": "12:00:%02d" % n[0], "a": 1, "b": 2, "c": 3, "d": 4, "e": 5}
v, t = RK.wait_stable(rt, clock=c.now, sleep=c.sleep)
check("ticker_learn", t["stable"] and t.get("tickers") == ["out_current_time"] and t["waited_s"] < 1.5, t)
class TickGuest(FakeMech):
    def __init__(s, endpoint=None): super().__init__(endpoint); s.k = 0
    def snapshot(s): s.k += 1; return {"a": s.v["a"], "clock": s.k}
    def replay(s, task):
        st = [s.snapshot()]
        for x in task["clean_steps"]: s.ops.append(x["op"]); s.v = {"a": s.v["a"] + 1}; st.append(s.snapshot())
        return st, []
json.dump({"wait_stable": {"cap_s": 2, "min_span_s": 0.2, "poll_s": 0.1}}, open(os.path.join(d, "tier_config.json"), "w"))
m = RS.wrap(TickGuest(), d, tool="t"); st, er = m.replay({"clean_steps": [{"op": "x"}]}); sm = m._ws.take()
check("tail_ticker_no_escalate", "clock" in m._ws.tickers and not sm["by_rule"].get("R1-mode") and "_ws_tail" not in st[-1], (sm, st))
f1 = {"message": "Text downloaded", "toastText": "Processing...", "output": "stale", "res": "a"}; v1 = {"message": None, "toastText": None, "output": "", "res": "b"}
check("keep_transient", RS.keep_transient(f1, v1) == ["message"] and v1["message"] == "Text downloaded" and v1["toastText"] is None and v1["output"] == "" and v1["res"] == "b", v1)
f2 = {"t": "x"}; v2 = {"t": "y"}; check("keep_explicit", RS.keep_transient(f2, v2, {"t"}) == ["t"] and v2["t"] == "x")
class Bad(FakeMech):
    def snapshot(s):
        s.n += 1
        if s.n >= 2: raise RuntimeError("boom")
        return {"a": 1}
m = RS.wrap(Bad(), d); v = m.snapshot(); sm = m._ws.take(); check("err_fallback", v == {"a": 1} and sm["by_rule"].get("ERR") == 1, (v, sm))
c = Clock(); r = mk_read(c, [(99, {"a": 1})], cost=2.0)
pf = lambda: {"busy": None, "inflight": 0, "net_idle_ms": 9999, "fp": "h1"}
v, t = RK.wait_stable(r, probe=pf, first={"a": 1}, first_t=0.0, pre_fp="h1", clock=c.now, sleep=c.sleep)
check("fp_reuse_first", t["stable"] and t["reads"] == 1 and t["mode"] == "fp" and t["waited_s"] < 1.5, t)
c = Clock(); r = mk_read(c, [(99, {"a": 2})], cost=2.0)
pf2 = lambda: {"busy": None, "inflight": 0, "net_idle_ms": 9999, "fp": "h1" if c.t < 0.6 else "h2"}
v, t = RK.wait_stable(r, probe=pf2, first={"a": 1}, first_t=0.0, pre_fp="h0", clock=c.now, sleep=c.sleep)
check("fp_changed_reread", t["stable"] and t["reads"] == 2 and v == {"a": 2}, t)
c = Clock(); n = [0]; r = mk_read(c, [(99, {"a": 1})], cost=0.05)
def pf3(): n[0] += 1; return {"busy": None, "inflight": 0, "net_idle_ms": 9999, "fp": "x%d" % n[0]}
v, t = RK.wait_stable(r, probe=pf3, first={"a": 1}, first_t=0.0, pre_fp="x0", clock=c.now, sleep=c.sleep)
check("fp_ticking_switch", t["stable"] and t["mode"] == "value_forced" and t["waited_s"] < 4.5, t)
c = Clock(); r = mk_read(c, [(99, {"a": 1})], cost=2.0); k = [0]
def pslow(): c.t += 1.5; k[0] += 1; return {"busy": None, "inflight": 0, "net_idle_ms": 9999, "fp": "h1"}
v, t = RK.wait_stable(r, probe=pslow, first={"a": 1}, first_t=0.0, pre_fp="h1", pre_t=-2.0, clock=c.now, sleep=c.sleep)
check("fp_pre_seed", t["stable"] and t["reads"] == 1 and t["probes"] == 2, t)
print("test_wait_stable: %d/%d" % (ok, ok + fail)); sys.exit(1 if fail else 0)
