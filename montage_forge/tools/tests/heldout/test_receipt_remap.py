#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_env  # noqa: F401
import heldout_receipt as HR
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
CAT = {"pages": {"main": {"ops": {
    "add_task": {"args": {"text": {"kind": "free", "seen": ["a", "b"]}}},
    "context_task": {"args": {"item": {"kind": "enum", "seen": ["Task menu"]}}},
    "click_ctrl": {"args": {"label": {"kind": "enum", "seen": ["button|delete", "menu|x"]}}},
    "open_view": {"args": {"name": {"kind": "enum", "seen": ["Board", "List"]}}},
    "reload": {"args": {}}, "navigate": {"args": {"to": {"kind": "enum", "seen": ["main"]}}}}}}}
TC = {"nav_ops": ["navigate"], "reload_op": {"op": "reload", "args": {}}}
K = HR.Kinds(CAT, TC)
S = lambda op, **a: {"page": "main", "op": op, "args": a}
D = dict(dep_id="EC0001", writer_page="main", reader_page="main", writer_op="click_ctrl", reader_op="open_view", rep_edge="K1",
         setup_steps=[S("add_task", text="x"), S("context_task", item="Task menu")], write_steps=[S("click_ctrl", label="button|delete")],
         read_steps=[S("reload"), S("open_view", name="Board")])
ops = lambda sc: [s["op"] for s in sc["steps"]]
sc = {"steps": [S("navigate", to="main"), S("add_task", text="Q3 & v2"), S("click_ctrl", label="button|delete"), S("reload"), S("open_view", name="Board")],
      "logic_spec": [{"point": "D", "steps": [1], "target": 2}, {"point": "E", "step": 3}]}
out, notes = HR.conform(sc, D, CAT, TC, K)
st = out["steps"]; E = [x for x in out["logic_spec"] if x["point"] == "E"][0]; Dp = [x for x in out["logic_spec"] if x["point"] == "D"][0]
ck("步序 = add_task, context_task(补前置), click_ctrl, reload, open_view", ops(out), ["add_task", "context_task", "click_ctrl", "reload", "open_view"])
ck("E 指向 reload", st[E["step"]]["op"], "reload")
ck("D.target 指向写步 click_ctrl", st[Dp["target"]]["op"], "click_ctrl")
ck("D.steps 指向 add_task", [st[i]["op"] for i in Dp["steps"]], ["add_task"])
ck("说明里记重映射", any("logic_spec 下标重映射" in n for n in notes), True)
ck("临时键 _oi 不留在步骤里", any("_oi" in s for s in st), False)
D2 = dict(D, write_steps=[S("click_ctrl", label="menu|x"), S("click_ctrl", label="button|delete")], setup_steps=[])
sc = {"steps": [S("add_task", text="a"), S("click_ctrl", label="button|delete"), S("reload"), S("open_view", name="Board")],
      "logic_spec": [{"point": "D", "steps": [0], "target": 1}, {"point": "E", "step": 2}, {"point": "B", "blocks": [[0, 0], [2, 3]]}]}
out, _ = HR.conform(sc, D2, CAT, TC, K); st = out["steps"]; L = {x["point"]: x for x in out["logic_spec"]}
ck("写段两步", ops(out), ["add_task", "click_ctrl", "click_ctrl", "reload", "open_view"])
ck("E 指向 reload(+1)", st[L["E"]["step"]]["op"], "reload")
ck("D.target 指向写段最后一步", L["D"]["target"], 2)
ck("blocks 跟着移", L["B"]["blocks"], [[0, 0], [3, 4]])
sc = {"steps": [S("context_task", item="Task menu"), S("add_task", text="a"), S("click_ctrl", label="button|delete"), S("reload"), S("open_view", name="Board")],
      "logic_spec": [{"point": "C", "steps": [0, 2]}, {"point": "E", "step": 3}]}
out, _ = HR.conform(sc, D, CAT, TC, K); st = out["steps"]; L = {x["point"]: x for x in out["logic_spec"]}
ck("context_task 挪到写步前", ops(out), ["add_task", "context_task", "click_ctrl", "reload", "open_view"])
ck("C.steps 跟着挪([0,2] → [1,2])", L["C"]["steps"], [1, 2])
ck("E 仍指 reload", st[L["E"]["step"]]["op"], "reload")
sc = {"steps": [S("add_task", text="a"), S("context_task", item="Task menu"), S("click_ctrl", label="button|delete"), S("reload"), S("open_view", name="Board")],
      "logic_spec": [{"point": "E", "step": 3}]}
out, notes = HR.conform(sc, D, CAT, TC, K)
ck("步序不变时下标不变", out["logic_spec"], [{"point": "E", "step": 3}])
ck("不变时不记重映射", any("重映射" in n for n in notes), False)
sc2 = {"logic_spec": [{"point": "E", "step": 99}, {"point": "X", "step": "a"}]}
ck("越界 / 非整数原样", (HR.remap_logic_spec(sc2, [{"_oi": 0}], 1), sc2["logic_spec"]), ({}, [{"point": "E", "step": 99}, {"point": "X", "step": "a"}]))
bad = [r for r in R if not r[1]]
for n, ok, got, want in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
print("%d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
