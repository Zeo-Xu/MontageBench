#!/usr/bin/env python3
import copy, json, os, shutil, sys, tempfile
import test_env  # noqa: F401
import heldout_receipt as HR
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

CAT = {"pages": {"CSV": {"ops": {
    "paste_table": {"args": {"text": {"kind": "free", "seen": ["a", "b"]}}},
    "select_cells": {"args": {"row": {"kind": "name", "seen": [1, 2]}, "column": {"kind": "name", "seen": [1, 2]}}},
    "menu": {"args": {"item": {"kind": "enum", "seen": ["File", "Table > Set size"]}}},
    "download": {"args": {"css": {"kind": "enum", "seen": ["#toolbar-download-csv", ".dropdown-menu a"]}, "text": {"kind": "free", "seen": ["Download CSV"]}}},
    "set_field": {"args": {"field": {"kind": "enum", "seen": ["text", "Rows"]}, "nth": {"kind": "enum", "seen": [1]}, "text": {"kind": "free", "seen": ["6", "5"]},
                           "commit": {"kind": "enum", "seen": ["enter"]}}},
    "click": {"args": {"label": {"kind": "enum", "seen": ["Split across pages", "OK"]}}},
    "set_option": {"args": {"label": {"kind": "enum", "seen": ["Repeat the header rows on every page", "Booktabs"]}}},
    "edit_cell": {"args": {"row": {"kind": "name", "seen": [1, 2]}, "column": {"kind": "name", "seen": [1]}, "text": {"kind": "free", "seen": ["x", "y"]}}},
    "copy": {"args": {}}, "reload": {"args": {}}}}}}
TC = {"nav_ops": ["navigate"], "reload_op": {"op": "reload", "args": {}}}
K = HR.Kinds(CAT, TC)
NAV = {"op": "navigate", "args": {"format": "csv"}}; PASTE = {"op": "paste_table", "args": {"text": "P\tS\nN\tB"}}
DL = dict(dep_id="EC01", writer_page="CSV", reader_page="CSV", writer_op="download", reader_op=None, rep_edge="K1",
          setup_steps=[NAV, PASTE, {"op": "menu", "args": {"item": "File"}}], write_steps=[{"op": "download", "args": {"css": ".dropdown-menu a", "text": "Download CSV"}}], read_steps=[])
SP = dict(dep_id="EC02", writer_page="CSV", reader_page="CSV", writer_op="set_option", reader_op=None, rep_edge="K2",
          setup_steps=[NAV, PASTE, {"op": "select_cells", "args": {"row": 1, "column": 1}}, {"op": "click", "args": {"label": "Split across pages"}}],
          write_steps=[{"op": "set_option", "args": {"label": "Repeat the header rows on every page"}}], read_steps=[])
SZ = dict(dep_id="EC03", writer_page="CSV", reader_page="CSV", writer_op="set_field", reader_op="navigate", rep_edge="K3",
          setup_steps=[NAV, PASTE, {"op": "select_cells", "args": {"row": 2, "column": 2}}, {"op": "menu", "args": {"item": "Table > Set size"}}],
          write_steps=[{"op": "set_field", "args": {"field": "text", "nth": 1, "text": "6", "commit": "enter"}}], read_steps=[{"op": "navigate", "args": {"format": "CSV"}}])
RD = dict(SP, dep_id="EC9", read_steps=[{"op": "copy", "args": {}}, {"op": "edit_cell", "args": {"row": 1, "column": 1, "text": "x"}}])
S = lambda op, **a: {"page": "CSV", "op": op, "args": a}
sig = lambda xs: [(x["op"], json.dumps(x.get("args"), sort_keys=True)) for x in xs]

ck("download.text 只演示过 'Download CSV' → 身份", K.is_data("download", "text"), False)
ck("set_field.text 多取值 → 数据", K.is_data("set_field", "text"), True)
ck("select_cells 坐标(name)→ 纯数据步", K.is_content({"op": "select_cells", "args": {"row": 1, "column": 2}}), True)
ck("tier_config heldout_tstate_data_args 覆盖", HR.Kinds(CAT, dict(TC, heldout_tstate_data_args={"download": ["text"]})).is_data("download", "text"), True)
ck("tier_config heldout_tstate_locked_args 覆盖", HR.Kinds(CAT, dict(TC, heldout_tstate_locked_args={"set_field": ["text"]})).is_data("set_field", "text"), False)
ck("回执前置段 = 最后导航后去掉纯数据步", sig(HR.pre_tail(SP["setup_steps"], K, TC)), [("click", '{"label": "Split across pages"}')])

# ② conform
sc = {"goal": "g", "steps": [S("paste_table", text="A\t1"), S("set_option", label="Semicolon"), S("download", css="#toolbar-download-csv", text="west.csv"), S("reload"), S("edit_cell", row=2, column=1, text="z", )]}
sc["steps"][-1]["check"] = True
out, notes = HR.conform(sc, DL, CAT, TC, K)
ck("download 写步换成回执结构(File 菜单 + .dropdown-menu a / Download CSV)", sig(out["steps"])[:5],
   [("paste_table", '{"text": "A\\t1"}'), ("set_option", '{"label": "Semicolon"}'), ("menu", '{"item": "File"}'), ("download", '{"css": ".dropdown-menu a", "text": "Download CSV"}'), ("reload", "{}")])
ck("conform 记 _receipt", out["_receipt"]["dep_id"], "EC01")
sc = {"steps": [S("paste_table", text="A\t1"), S("set_option", label="Repeat the header rows on every page"), S("set_option", label="Booktabs"), S("reload")]}
out, _ = HR.conform(sc, SP, CAT, TC, K)
ck("漏 Split across pages → 补在写步前;另一个 set_option(Booktabs)不动", sig(out["steps"]),
   [("paste_table", '{"text": "A\\t1"}'), ("click", '{"label": "Split across pages"}'), ("set_option", '{"label": "Repeat the header rows on every page"}'),
    ("set_option", '{"label": "Booktabs"}'), ("reload", "{}")])
sc = {"steps": [S("paste_table", text="A"), S("click", label="Split across pages"), S("set_option", label="Booktabs"), S("set_option", label="Repeat the header rows on every page")]}
out, notes = HR.conform(sc, SP, CAT, TC, K)
ck("已有前置挪到写步前、不重复点(开关类)", sig(out["steps"]),
   [("paste_table", '{"text": "A"}'), ("set_option", '{"label": "Booktabs"}'), ("click", '{"label": "Split across pages"}'), ("set_option", '{"label": "Repeat the header rows on every page"}')])
sc = {"steps": [S("paste_table", text="A"), S("click", label="Split across pages"), S("reload"), S("set_option", label="Repeat the header rows on every page")]}
out, _ = HR.conform(sc, SP, CAT, TC, K)
ck("前置在刷新之前不算(刷新后要重新点)", [x["op"] for x in out["steps"]], ["paste_table", "click", "reload", "click", "set_option"])
sc = {"steps": [S("paste_table", text="A"), S("menu", **{"item": "Table > Set size"}), S("set_field", field="Rows", nth=1, text="9", commit="enter"), S("reload")]}
out, _ = HR.conform(sc, SZ, CAT, TC, K)
ck("唯一的 set_field 当写步:身份参数照回执(field=Rows → text)、数据参数保留本题新输入", [x["args"] for x in out["steps"] if x["op"] == "set_field"],
   [{"field": "text", "nth": 1, "text": "9", "commit": "enter"}])
sc = {"steps": [S("paste_table", text="A"), S("set_field", field="Search for", nth=1, text="9", commit="enter"), S("reload"),
                S("set_field", field="text", nth=1, text="21", commit="enter")]}
out, _ = HR.conform(sc, SZ, CAT, TC, K)
ck("已有与回执一致的写步时,同 op 的其他控件(Search for)不动", [x["args"]["field"] for x in out["steps"] if x["op"] == "set_field"], ["Search for", "text"])
ck("set_field 写步前补 Set size 菜单(刷新后那次)", [x["op"] for x in out["steps"]][-2:], ["menu", "set_field"])
sc = {"steps": [S("paste_table", text="A"), S("set_field", field="text", nth=1, text="9", commit="enter"), S("reload"), S("set_field", field="text", nth=1, text="21", commit="enter")]}
out, _ = HR.conform(sc, SZ, CAT, TC, K)
ck("两处写步(accumulate)各补一次前置", [x["op"] for x in out["steps"]], ["paste_table", "menu", "set_field", "reload", "menu", "set_field"])
ck("没有回执 → 原样", HR.conform({"steps": [S("click", label="OK")]}, dict(SP, write_steps=[]), CAT, TC, K), ({"steps": [S("click", label="OK")]}, ["no_receipt"]))
ck("题里没有写步 → 拒", HR.conform({"steps": [S("click", label="OK")]}, DL, CAT, TC, K)[0], None)
sc = {"steps": [S("paste_table", text="A"), S("click", label="Split across pages"), S("set_option", label="Repeat the header rows on every page"), S("reload"), S("edit_cell", row=2, column=1, text="q")]}
out, _ = HR.conform(sc, RD, CAT, TC, K)
ck("回执非导航读步(copy + edit_cell)补在写后,数据参数取题里同 op 步", sig(out["steps"])[-3:],
   [("reload", "{}"), ("copy", "{}"), ("edit_cell", '{"column": 1, "row": 2, "text": "q"}')])
ck("读步最后一步 check", out["steps"][-1].get("check"), True)
out, notes = HR.conform({"steps": [S("paste_table", text="A"), S("set_field", field="text", nth=1, text="9", commit="enter"), S("navigate", format="CSV"), S("edit_cell", row=1, column=1, text="z")]}, SZ, CAT, TC, K)
ck("LLM 写出的导航步去掉(场景按 page 自动插导航)", [x["op"] for x in out["steps"]], ["paste_table", "menu", "set_field", "edit_cell"])
ck("提示词附回执原步骤与可换参数", ("VERIFIED STEPS" in HR.receipt_prompt(DL, K), "data args you may change: text" in HR.receipt_prompt(SZ, K)), (True, True))

# ③ opfail_design
DEPS = {d["dep_id"]: d for d in (DL, SP, SZ)}
T = lambda dep, steps: {"id": "TP1", "heldout_dep_ids": [dep], "clean_steps": steps}
r_ = lambda n, op: "op_errors(两趟都失败):%d %s RuntimeError('Expected one target'); %d %s RuntimeError('x')" % (n, op, n, op)
st = [NAV, PASTE, {"op": "download", "args": {"css": "#toolbar-download-csv", "text": "west.csv"}}]
ck("失败步选择器不在回执 → 设计失败", HR.opfail_design(T("EC01", st), r_(3, "download"), DEPS, K, TC)[0], True)
st = [NAV, PASTE, {"op": "set_option", "args": {"label": "Repeat the header rows on every page"}}]
ok, why = HR.opfail_design(T("EC02", st), r_(3, "set_option"), DEPS, K, TC)
ck("回执写步但漏 Split across pages → 设计失败", (ok, "漏了回执前置步" in why), (True, True))
st = [NAV, {"op": "paste_table", "args": {"text": "new\tdata"}}, {"op": "click", "args": {"label": "Split across pages"}}, {"op": "set_option", "args": {"label": "Repeat the header rows on every page"}}]
ck("回执原样(数据换了)真机失败 → 照常计次", HR.opfail_design(T("EC02", st), r_(4, "set_option"), DEPS, K, TC), (False, "失败步都在回执里"))
st = [NAV, PASTE, {"op": "edit_cell", "args": {"row": 4, "column": 1, "text": "x"}}]
ck("同页刷新后改已消失的行(edit_cell 不在回执)→ 设计失败", HR.opfail_design(T("EC02", st), r_(3, "edit_cell"), DEPS, K, TC)[0], True)
ck("不是 op_errors → 不判", HR.opfail_design(T("EC02", st), "site cannot", DEPS, K, TC), (False, ""))
ck("步号对不上题步 → 不判(照常计次)", HR.opfail_design(T("EC02", st), r_(9, "click"), DEPS, K, TC)[0], False)
ck("题没有 heldout_dep_ids → 不判", HR.opfail_design({"clean_steps": st}, r_(3, "edit_cell"), DEPS, K, TC)[0], False)

bad = [r for r in R if not r[1]]
for n, ok, got, want in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  got=%r want=%r" % (got, want)))
print("test_tstate_receipt: %d/%d ok" % (len(R) - len(bad), len(R)))
sys.exit(1 if bad else 0)
