#!/usr/bin/env python3
"""tool_hub 门1b:写操作要么有候选、要么有 NP 记录 —— ① 读视图纳入视口下方(滚动可见)的结果区字段;② "*" 跨页写格按实际所在页
生成同页候选(tool_hub);③ 只写剪贴板的写格自动记 NP-01。python3 test_writer_coverage.py"""
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps", "explore")]; sys.dont_write_bytecode = True
import candidates as CA
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
d = tempfile.mkdtemp(); [os.makedirs(os.path.join(d, x)) for x in ("exploration/probe_log", "deps", "mech")]
json.dump({"form": "tool_hub", "reload_op": {"op": "reload"}, "nonvisible_fields": ["clipboard", "secret_out"]}, open(os.path.join(d, "tier_config.json"), "w"))
def rec(cid, page, act, s2extra, nv):
    s1 = {"page": page, "in__x": "", "out__code": "", "secret_out": "", "clipboard": "", "_nv": nv}
    s2 = dict(s1, **s2extra)
    json.dump({"ctrl_id": cid, "s1": s1, "s2": s2, "act": act, "setup": [], "verdict": "effect"}, open(os.path.join(d, "exploration", "probe_log", cid + ".json"), "w"))
rec("C1", "gen", [{"op": "check", "args": {"id": "w"}}], {"out__code": "<table>"}, ["out__code", "secret_out", "clipboard"])
rec("C2", "calc", [{"op": "copy", "args": {}}], {"clipboard": "42"}, ["clipboard"])
rec("C3", "conv", [{"op": "click", "args": {"id": "swap"}}], {"in__x": "b"}, [])
json.dump({"controls": {
    "C1": {"conclusion": "effect", "units": ["gen::check:w"], "effect_fields": ["out__code"], "receipt": "exploration/probe_log/C1.json"},
    "C2": {"conclusion": "effect", "units": ["*::copy"], "effect_fields": ["clipboard"], "receipt": "exploration/probe_log/C2.json"},
    "C3": {"conclusion": "effect", "units": ["*::click:swap"], "effect_fields": ["in__x"], "receipt": "exploration/probe_log/C3.json"}}},
    open(os.path.join(d, "exploration", "controls.json"), "w"))
V = CA.learn_views(d)
ck("① 视口下方的结果区字段(out__code)纳入读视图投影;真不可见的(secret_out / clipboard)不纳入", "out__code" in V["gen"]["proj_fields"]
   and "secret_out" not in V["gen"]["proj_fields"] and "clipboard" not in V["gen"]["proj_fields"], V["gen"]["proj_fields"])
json.dump({"views": V}, open(os.path.join(d, "deps", "read_views.json"), "w"))
kept, removed, st = CA.build(d)
ws = {e["writer"] for e in kept}
ck("① gen 的写操作有同页足迹候选", "gen::check:w" in ws, sorted(ws))
ck("② '*' 写格按实际所在页(conv)生成同页候选,不配别的工具页", {e["reader_view"] for e in kept if e["writer"] == "*::click:swap"} == {"conv", "conv@reload"},
   sorted({e["reader_view"] for e in kept if e["writer"] == "*::click:swap"}))
ck("③ 只写剪贴板的写格记 NP-01(writer 级记录,不生成候选)", any(r["np"] == "NP-01" and r["evidence"]["writer"] == "*::copy" for r in removed) and "*::copy" not in ws, removed)
W = {u for v in json.load(open(os.path.join(d, "exploration", "controls.json")))["controls"].values() for u in v["units"]}
cov = ws | {r["evidence"]["writer"] for r in removed}
ck("门1b 口径:每个写操作都有候选或 NP 记录", W <= cov, sorted(W - cov))
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_writer_coverage: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
