#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE] + [os.path.join(T, d) for d in ("lib", "deps")]; sys.dont_write_bytecode = True
import breaker as BR
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


def rec(v, err="boom", op="w"):
    r = {"verdict": v, "writer": "main::w", "errs": [{"op": op, "err": err}] if v == "probe_error" else [], "setup": [], "write": [{"op": "w"}], "read": [{"op": "r"}]}
    if v == "precondition": r["base_errs"] = [{"op": "r", "err": "reader missing"}]
    return r

ents = [BR.entry_of("K%d" % i, v, rec(v, e), ts=1000 + i) for i, (v, e) in enumerate(
    [("dep", ""), ("no_dep", ""), ("probe_error", "read_fail: x"), ("probe_error", "URLError(Connection refused)"), ("precondition", ""), ("dep", "")])]
rr = BR.round_report(ents)
ck("round_report 口径", rr["n"] == 6 and rr["n_signed"] == 3 and rr["n_no_result"] == 3, rr)
ck("by_reason 计数", rr["by_reason"].get("read_fail") == 1 and rr["by_reason"].get("cdp_conn") == 1 and sum(rr["by_reason"].values()) == 3, rr["by_reason"])
ck("空轮", BR.round_report([]) == {"n": 0, "n_signed": 0, "n_no_result": 0, "by_reason": {}})

d = tempfile.mkdtemp(prefix="brk_round_"); os.makedirs(os.path.join(d, "deps"))
b = BR.Breaker(d, "s1")
for i, v in enumerate(["dep", "no_dep", "dep"]): b.note("K%d" % i, v, rec(v))
r1 = b.close_round()
st = BR.state(d)
ck("close_round 记进 sign_breaker.json rounds", len(st.get("rounds") or []) == 1 and st["rounds"][0]["n_signed"] == 3 and st["rounds"][0]["session"] == "s1", st.get("rounds"))
ck("close_round 不改 status(没熔断仍无 status)", st.get("status") is None)
ck("render_round 一行", "有结论 3 / 无结论 0" in BR.render_round(r1))
ck("空的 Breaker 不记", BR.Breaker(d, "s2").close_round()["n"] == 0 and len(BR.state(d)["rounds"]) == 1)
b2 = BR.Breaker(None)
hit = None
try:
    for i in range(12): b2.note("E%d" % i, "probe_error" if i % 2 else "dep", rec("probe_error" if i % 2 else "dep"))
except BR.BreakerTripped: hit = i
ck("熔断判定不变(10 条 50% 出错在第 10 条熔断)", hit == 9, hit)
ck("熔断后 close_round 仍能出报告", b2.close_round(tripped=True)["n_no_result"] == 5)
shutil.rmtree(d, ignore_errors=True)
bad = 0
for n, ok, info in R:
    bad += not ok; print("%-4s %s %s" % ("ok" if ok else "FAIL", n, "" if ok else info))
print("test_breaker_round: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
