#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import comparators as CM, oracle_selftest as OS
R = []
def ck(n, g, w): R.append((n, g == w, g, w))

D = CM.FieldDecls({"field_cmp_default": "text", "field_cmp": {"total": "num", "ws1": "ws", "clip": "exact"},
                   "field_decl": {"lst": {"list_ordered": True}, "code": {"indent_tab_width": 4}}})
mk = lambda tid, path, op, v: {"id": tid, "src": "heldout", "tests": [{"id": tid + "_c", "logic": [{"kind": "value", "path": path, "op": op, "value": v, "at": 1}]}]}
H = [mk("A1", "out", "eq", "Hello World\nsecond line"), mk("A2", "total", "eq", "$1,234.50"), mk("A3", "ws1", "eq", "a  b c"),
     mk("A4", "lst", "set_eq", ["x", "y", "z"]), mk("A5", "tags", "set_eq", ["p", "q"]), mk("A6", "code", "eq", "def f():\n    return 1"),
     mk("A7", "out", "eq", "line\r\nnext"), mk("A8", "color", "eq", "#ff00aa")]
r = OS.transform_selftest(H, D, CM)
ck("当前比较器 + 正常登记:违反 0", [(v["field"], v["transform"]) for v in r["violations"]], [])
ck("hex 颜色用 text 比 → 只提示(可能一样)", sorted(h["transform"] for h in r["hints"]), ["hex_case"])
ck("变换次数 > 0", r["checked"] > 30, True)
for rule, tf in (("W1", "crlf"), ("W3n", "nbsp"), ("W3z", "zero_width"), ("W2a", "trail_ws"), ("W2b", "edge_newline"), ("ORDER", "swap_items")):
    CM.ABLATE.clear(); CM.ABLATE.add(rule)
    try: got = sorted({v["transform"] for v in OS.transform_selftest(H, D, CM)["violations"]})
    finally: CM.ABLATE.clear()
    ck("关掉 %s → 抓到 %s 违反" % (rule, tf), tf in got, True)
r2 = OS.transform_selftest([mk("B1", "code2", "eq", "x = 1\n    y = 2")], D, CM)
ck("代码字段没登 indent_tab_width → indent_tab 提示", [h["transform"] for h in r2["hints"]], ["indent_tab"])
tc = {"nonvisible_fields": ["sel"], "heldout_storage_fields": ["vault"]}
seed = {"vault": {"Bank": {"Password": "S3cret!x", "Note": "plain note"}}, "detail": {"Password": "••••••"}, "out": "hi"}
GT = {
    "S1": [[seed, dict(seed, out="shown"), dict(seed)]],
    "H1": [[seed, dict(seed, out="Total 42", _hidden_src={"out": ["SECRET5"]}), dict(seed, out="hello", _pseudo_src={"out": ['"']}, _nv=["res"])]],
}
shown = [{"id": "S1", "tests": []}]
Hs = [{"id": "H1", "src": "heldout", "clean_steps": [{"op": "x", "args": {}}], "tests": [{"id": "H1_c", "logic": [
    {"kind": "value", "path": "out", "op": "eq", "value": "Total 42 SECRET5", "at": 1},
    {"kind": "value", "path": "out", "op": "eq", "value": "hello", "at": 2},
    {"kind": "value", "path": "res", "op": "eq", "value": "r", "at": 2},
    {"kind": "value", "path": "sel", "op": "eq", "value": "row1", "at": 1},
    {"kind": "value", "path": "vault/Bank/Password", "op": "eq", "value": "S3cret!x", "at": 1},
    {"kind": "value", "path": "vault/Bank/Note", "op": "eq", "value": "plain note", "at": 1}]}]}]
v = OS.gt_visibility(Hs, shown, lambda tid: GT.get(tid), tc)
ck("② 五类各抓到(按断言顺序)", [(i["idx"], i["kind"]) for i in v["items"]],
   [(0, "hidden_element"), (1, "pseudo_element"), (2, "nv_step"), (3, "nonvisible_field"), (4, "masked_secret"), (5, "storage_only")])
ck("② 掩码标签按演示可见字段算", v["masking"], ["Password"])
Hs2 = [dict(Hs[0], clean_steps=[{"op": "type", "args": {"text": "S3cret!x"}}])]
ck("② 本题自己输入过的值不算密文", [i["kind"] for i in OS.gt_visibility(Hs2, shown, lambda tid: GT.get(tid), tc)["items"] if i["idx"] == 4], [])
HH = [mk("T%02d" % i, "f%d" % (i % 12), "eq", "v") for i in range(80)]
pick, meta = OS.select_by_field_coverage(HH)
ck("⑤ 字段 ≤30 → 30 题,贪心覆盖全部 12 个字段", (len(pick), meta["fields"], meta["greedy"], meta["uncoverable"]), (30, 12, 12, []))
HH2 = [mk("U%02d" % i, "g%d" % i, "eq", "v") for i in range(40)] + [mk("V%02d" % i, "g1", "eq", "v") for i in range(30)]
p2, m2 = OS.select_by_field_coverage(HH2)
ck("⑤ 字段 >30 → 50 题", (len(p2), m2["fields"], m2["n_target"]), (50, 40, 50))
p3, _ = OS.select_by_field_coverage(HH, prefer=lambda t: t["id"] in ("T05", "T17"))
ck("⑤ 新题 / 返工题同分优先(T05、T17 同覆盖 f5:一个进贪心、另一个排补齐第一)", {"T05", "T17"} <= set(p3[:13]), True)
ck("⑤ 同 seed 可复现", OS.select_by_field_coverage(HH)[0], pick)
t = {"id": "P1", "tests": [{"id": "P1_c", "logic": [{"kind": "value", "path": "list", "op": "eq", "value": ["A", "Ghost", "B"], "at": 1},
                                                   {"kind": "value", "path": "msg", "op": "eq", "value": "\"hi\"", "at": 2},
                                                   {"kind": "value", "path": "n", "op": "eq", "value": "5", "at": 2}]}]}
rec = {"snap0": {"list": []}, "per_step": [{"index": 0, "E": True, "snap": {"list": ["A", "B"]}}, {"index": 1, "E": True, "snap": {"list": ["A", "B"], "msg": "hi", "n": "6"}}]}
rows = OS.judge_reads(t, rec, CM.FieldDecls({}), CM)
ck("⑤ 判卷三条挂", [r["verdict"] for r in rows], ["FAIL", "FAIL", "FAIL"])
for r in rows: r["signal"] = OS.diff_signal(r, None, CM)
ck("⑤ 差异信号", [r["signal"][0] for r in rows], ["gt_extra", "quote_punct", "value"])
rows3 = [dict(rows[0], task="P%d" % k) for k in range(3)] + rows[1:]
C = {c["cluster"]: c["suggest"] for c in OS.cluster_rows(rows3)}
ck("⑤ 同一元素 3 题 GT 多出 → judging(读取层幻影);引号 → judging;值不同 → capability",
   (C.get('list|gt_extra|["Ghost"]'), C.get("msg|quote_punct"), C.get("n|value")), ("judging", "judging", "capability"))
rec2 = {"snap0": {}, "per_step": [{"index": 0, "E": False, "snap": None}, {"index": 1, "E": True, "snap": {}}]}
ck("⑤ 前面步骤没执行 → NOT_EXEC", [r["verdict"] for r in OS.judge_reads(t, rec2, CM.FieldDecls({}), CM)][0], "NOT_EXEC")

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_oracle_selftest: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
