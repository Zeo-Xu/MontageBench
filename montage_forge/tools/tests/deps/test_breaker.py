#!/usr/bin/env python3
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake as F                                   # noqa: F401
import breaker as BR, sign as SG
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


def E(i, v, op="w", err="boom", writer="main::w", setup=None, write=None, read=None):
    rec = {"verdict": v, "writer": writer, "errs": [{"op": op, "err": err}] if v == "probe_error" else [],
           "setup": setup or [], "write": write or [{"op": "w"}], "read": read or [{"op": "r"}]}
    if v == "precondition": rec["base_errs"] = [{"op": "r", "err": "reader missing"}]
    return BR.entry_of("K%03d" % i, v, rec, ts=1000 + i)


cases = [
    ({"op": "reset", "err": "URLError(ConnectionRefusedError(111, 'Connection refused'))"}, "cdp_conn"),
    ({"op": "focus_open", "err": "RuntimeError('actual UI state did not settle before deadline')"}, "timeout"),
    ({"op": "setup", "err": "setup_incomplete: 铺垫后整页快照里找不到写步引用的对象 ['Probe alpha']"}, "setup_incomplete"),
    ({"op": "organize_delete_task_context", "err": "ValueError(\"organize_delete_task_context argument mismatch; missing=['ref'], unknown=[]\")"}, "step_args"),
    ({"op": "read", "err": "read_fail: 业务字段只有空值互转"}, "read_fail"),
    ({"op": "focus_floating_open", "err": "RuntimeError('floating recipes require actual idle main timer')"}, "app_state"),
    ({"op": "reset", "err": "RuntimeError('main window missing/ambiguous: 0')"}, "reset"),
    ({"op": "task_add", "err": "RuntimeError('exact observed sidebar navigation item missing/ambiguous: 0')"}, "setup_missing"),
    ({"op": "w", "err": "RuntimeError('native click target disabled')"}, "control_not_found"),
    ({"op": "r", "err": "RuntimeError('weird')"}, "read_error"),
]
for e, want in cases:
    rec = {"verdict": "probe_error", "errs": [e], "setup": [{"op": "task_add"}], "write": [{"op": "w"}], "read": [{"op": "r"}]}
    got = BR.classify(rec)[0]
    ck("分类 %s → %s" % (e["err"][:40], want), got == want, got)
ck("precondition 单列", BR.classify({"verdict": "precondition", "base_errs": [{"op": "r", "err": "x"}], "read": [{"op": "r"}]})[0] == "precondition")
ck("阶段:写步 op → write", BR.classify({"verdict": "probe_error", "errs": [{"op": "w", "err": "x"}], "write": [{"op": "w"}]})[1] == "write")

ents = [E(i, "probe_error") for i in range(9)]
ck("样本 9 条全错 → 不熔断(样本 ≥10 才判)", not BR.tripped_on(ents)[0])
ents = [E(i, "no_dep") for i in range(8)] + [E(8, "probe_error"), E(9, "probe_error")]
ck("10 条错 2 条(20%)→ 不熔断(要 > 20%)", not BR.tripped_on(ents)[0])
ents = [E(i, "no_dep") for i in range(7)] + [E(7, "probe_error"), E(8, "precondition"), E(9, "probe_error")]
t, scope, seg = BR.tripped_on(ents)
ck("10 条错 3 条(30%,含 precondition)→ 一轮熔断", t and scope == "round", (t, scope))
ents = [E(i, "no_dep") for i in range(60)] + [E(60 + i, "probe_error" if i % 2 else "no_dep") for i in range(20)]
t, scope, seg = BR.tripped_on(ents)
ck("前 60 条干净、最近 20 条错一半 → 滚动窗口熔断(整轮 12.5% 不到线)", t and scope == "window" and len(seg) == 20, (t, scope))
rp = BR.replay([E(i, "probe_error" if i in (2, 5, 9) else "no_dep") for i in range(30)])
ck("replay:第 10 条时 3/10 → 在第 10 条熔断", rp["tripped"] and rp["at"] == 10, rp.get("at"))
s = BR.summarize([E(0, "probe_error", op="reset", err="URLError(ConnectionRefusedError(111))", writer="a"),
                  E(1, "probe_error", op="w", err="X('target missing')", writer="a"), E(2, "no_dep")])
ck("summarize:按原因 / top 写端", s["n_err"] == 2 and {r["reason"] for r in s["by_reason"]} == {"cdp_conn", "control_not_found"} and s["top_writers"][0] == ["a", 2], s)

with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "deps"))
    table = {}; cands = {}
    for i in range(30):
        cid = "K%03d" % i
        table[cid] = {"R0": [{"x": 0}], "R1": [{"x": 0}], "err": i in (1, 3, 4, 6)}
        cands[cid] = {"cid": cid, "writer": "main::w%d" % (i % 3), "reader_view": "v%d" % i, "proj_fields": ["x"], "setup_steps": [], "write_steps": [{"op": "w", "args": {"i": i}}], "read_steps": [{"op": "r"}]}
    S = SG.Signer(F.FakeRunner(table), session="s1"); S.breaker = BR.Breaker(d, "s1")
    got = None
    try:
        S.sign_cids(sorted(cands), cands)
    except BR.BreakerTripped as e:
        got = e
    ck("一轮 10 条里错 4 条 → 第 10 条签完抛 BreakerTripped", got is not None and len(S.cand) == 10, len(S.cand))
    st = BR.state(d)
    ck("熔断状态落盘 deps/sign_breaker.json(status=tripped,带分类 / top 写端)", st.get("status") == "tripped" and st["trip"]["segment"]["by_reason"] and st["trip"]["segment"]["top_writers"], st.get("trip", {}).get("scope"))
    ck("共享日志每条一行", len(open(os.path.join(d, "deps", BR.LOG)).read().splitlines()) == 10)
    ok, msg = BR.guard(d, False)
    ck("签收入口:熔断状态下没有 --resume-after-fix → 拒签(提示续签参数)", not ok and "--resume-after-fix" in msg, msg[:80])
    S2 = SG.Signer(F.FakeRunner(table), session="s2"); S2.breaker = BR.Breaker(d, "s2")
    try:
        S2.sign_candidate(cands["K020"]); ok2 = False
    except BR.BreakerTripped: ok2 = True
    ck("别的签收进程(新 Signer)下一条开始前读到熔断 → 也停", ok2 and "K020" not in S2.cand)
    ok, msg = BR.guard(d, True, "修了 w 的定位")
    ck("--resume-after-fix → 解除,history 记 resume + note", ok and BR.state(d)["status"] == "resumed" and BR.state(d)["history"][-1]["note"] == "修了 w 的定位")
    S3 = SG.Signer(F.FakeRunner({c: dict(v, err=False) for c, v in table.items()}), session="s3"); S3.breaker = BR.Breaker(d, "s3")
    S3.sign_cids(sorted(cands)[10:], cands)
    ck("续签后窗口从续签时刻起算(之前的错不计),干净签完不熔断", len(S3.cand) == 20 and BR.state(d)["status"] == "resumed")
    tc = {"deps_cfg": {"breaker": {"enabled": False}}}
    json.dump(tc, open(os.path.join(d, "tier_config.json"), "w"))
    ck("deps_cfg.breaker.enabled=false → Breaker 不记、guard 放行", not BR.Breaker(d).on and BR.guard(d)[0])

with tempfile.TemporaryDirectory() as d:
    sl = os.path.join(d, "deps", "sign_log"); os.makedirs(sl)
    t0 = time.time() - 1000
    for i in range(24):
        v = "probe_error" if i in (3, 7, 8, 12, 15, 16) else "no_dep"
        r = {"cid": "K%03d" % i, "verdict": v, "ts": t0 + i, "writer": "main::w%d" % (i % 2), "errs": [{"op": "focus_start", "err": "RuntimeError('Start requires idle')"}] if v == "probe_error" else [],
             "write": [{"op": "focus_start"}], "setup": [], "read": []}
        json.dump(r, open(os.path.join(sl, "K%03d.json" % i), "w"))
    res = BR.scan(d, t0 - 1)
    ck("scan:24 条错 6 条(25%)→ 会熔断,原因 = 应用状态残留", res["tripped"] and res["whole"]["by_reason"][0]["reason"] == "app_state", (res["at"], res["whole"]["by_reason"]))
    ck("scan 不带 --write 不改状态", BR.state(d) == {})
    res = BR.scan(d, t0 + 17)
    ck("scan --since 只看之后的回执(7 条,样本不足不熔断)", not res["tripped"] and res["whole"]["n"] == 7)
    BR.scan(d, t0 - 1, write=True, source="factorize")
    ck("scan --write → 记熔断(来源 factorize)", BR.state(d).get("status") == "tripped" and BR.state(d)["trip"]["source"] == "factorize")
    rc = BR.main(["status", "--app", d])
    ck("montage-forge deps breaker status:熔断时退出码 5", rc == BR.EXIT_TRIPPED)

c = {"cid": "K1", "setup_steps": [{"op": "task_add", "args": {"title": "{PREFIX}Probe alpha", "ref": "t1"}}], "write_steps": [{"op": "task_wont_do", "args": {"ref": "t1"}}]}
ck("setup_targets:写步引用 ref → 铺垫建的对象名(去掉占位符)", SG.setup_targets(c) == ["Probe alpha"], SG.setup_targets(c))
c2 = {"setup_steps": [{"op": "organize_add_list", "args": {"name": "{PREFIX}L1", "ref": "L1"}}, {"op": "organize_new_folder", "args": {"name": "{PREFIX}F1", "ref": "F1", "list_ref": "L1"}},
                      {"op": "organize_move_list", "args": {"ref": "L1", "folder_ref": None}}], "write_steps": [{"op": "organize_delete_folder", "args": {"ref": "F1"}}]}
ck("setup_targets:多个铺垫对象,只取写步引用的(F1)", SG.setup_targets(c2) == ["F1"], SG.setup_targets(c2))
c3 = {"setup_steps": [{"op": "task_add", "args": {"title": "{PREFIX}abc", "ref": "t1"}}, {"op": "task_delete", "args": {"ref": "t1"}}], "write_steps": [{"op": "task_restore", "args": {"ref": "t1"}}]}
ck("setup_targets:铺垫里之后被删 / 移走的对象不查", SG.setup_targets(c3) == [])
ck("setup_targets:没有 ref 引用 → 不查", SG.setup_targets({"setup_steps": [{"op": "nav"}], "write_steps": [{"op": "toggle", "args": {"on": True}}]}) == [])
ck("missing_targets:整页快照里找", SG.missing_targets(["Probe alpha"], {"titles": ["P_Probe alpha"]}) == [] and SG.missing_targets(["Probe alpha"], {"titles": []}) == ["Probe alpha"])


class SetupRunner(F.FakeRunner):
    def __init__(self, table, miss=(), serr=()):
        super().__init__(table); self.miss = set(miss); self.serr = set(serr)
    def run(self, c, write, recheck=None):
        if not write and c["cid"] in self.serr:
            self.calls.append((c["cid"], "R0")); return {"R": {"x": 0}, "errs": [{"op": "task_add", "err": "RuntimeError('composer missing')"}], "base_errs": []}
        r = super().run(c, write, recheck)
        if not write and c["cid"] in self.miss: r["setup_missing"] = ["Probe alpha"]
        return r


cs = {cid: {"cid": cid, "writer": "main::w", "reader_view": "v_" + cid, "proj_fields": ["x"], "setup_steps": [{"op": "task_add", "args": {"title": "x", "ref": "t1"}}],
            "write_steps": [{"op": "w", "args": {"ref": "t1"}}], "read_steps": [{"op": "r"}]} for cid in ("A", "B", "C")}
tb = {cid: {"R0": [{"x": 0}], "R1": [{"x": 1}]} for cid in cs}
run_ = SetupRunner(tb, miss={"A"}, serr={"B"})
S = SG.Signer(run_, session="t")
va, vb, vc = S.sign_candidate(cs["A"]), S.sign_candidate(cs["B"]), S.sign_candidate(cs["C"])
ck("铺垫对象不存在 → setup_incomplete(probe_error),不跑写趟", va == "probe_error" and ("A", "R1") not in run_.calls and S.receipts["A"]["setup_incomplete"]["kind"] == "target_missing", run_.calls)
ck("铺垫步骤报错 → setup_incomplete(probe_error),不跑写趟", vb == "probe_error" and ("B", "R1") not in run_.calls and "setup_incomplete" in S.receipts["B"]["errs"][0]["err"])
ck("铺垫正常 → 照常签(dep)", vc == "dep")
ck("setup_incomplete 回执归类为铺垫对象不存在", BR.classify(S.receipts["A"])[0] == "setup_incomplete" and BR.classify(S.receipts["B"])[0] == "setup_incomplete")
ck("铺垫有问题的基线不共享(不落共享基线)", not any(b.get("setup_missing") or b.get("errs") for b in S.baselines.values()))
S0 = SG.Signer(SetupRunner(tb, miss={"A"}), session="t0", setup_check=False)
ck("setup_check=False → 不查(旧行为)", S0.sign_candidate(cs["A"]) == "dep")

print("\n".join("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  %s" % (str(i)[:300],)) for n, ok, i in R))
print("test_breaker: %d/%d" % (sum(1 for _, ok, _ in R if ok), len(R)))
sys.exit(0 if all(ok for _, ok, _ in R) else 1)
