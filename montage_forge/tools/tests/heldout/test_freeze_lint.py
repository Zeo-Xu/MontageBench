#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("lib", "gates")]
sys.dont_write_bytecode = True
import freeze_lint as FL, driver_lint as DL
R = []
def ck(n, got, want): R.append((n, got == want, got, want))


def task(tid, steps, asserts, src="heldout"):
    return {"id": tid, "src": src, "clean_steps": [{"op": o, "args": a} for o, a in steps],
            "tests": [{"id": tid + "_c1", "rt": "valid", "gate": [{"path": "page", "op": "not_null", "at": 1}], "logic": asserts}]}


tc = {"heldout_shell_fields": ["page", "heading", "query"], "field_class": {"query": "logic", "heading": "presentation"}, "shell_paths": ["page", "heading"]}
t1 = task("H1", [("open", {"page": "x"})], [{"path": "query", "op": "eq", "value": "a=1", "at": 1}, {"path": "heading", "op": "eq", "value": "X", "at": 1},
                                            {"path": "res__out", "op": "eq", "value": "3", "at": 1}])
sa = FL.shell_asserts([t1], tc)
ck("显式 heldout_shell_fields:query(登 logic 也算)+ heading", sorted(x["field"] for x in sa), ["heading", "query"])
ck("gate 的 page 断言不算", any(x["field"] == "page" for x in sa), False)
tp = task("H0", [("open", {"page": "x"})], [{"path": "page", "op": "eq", "value": "x", "at": 1}])
ck("logic 的页字段断言(到达检查)不算", FL.shell_asserts([tp], tc), [])
tc2 = {"shell_paths": ["task_titles", "view_page"], "field_class": {"task_titles": "logic"}}
t2 = task("H2", [("x", {})], [{"path": "task_titles", "op": "eq", "value": ["a"], "at": 1}, {"path": "view_page/x", "op": "eq", "value": "Inbox", "at": 1}])
ck("回退 shell_paths:field_class=logic 的除外,子路径按根", [x["field"] for x in FL.shell_asserts([t2], tc2)], ["view_page"])
ck("setup / void test 不查", FL.shell_asserts([dict(t1, tests=[dict(t1["tests"][0], rt="void")])], tc), [])
T1, T2 = "Customer feedback praised the fast delivery.", "Action items for next week:"
steps = [("open", {"page": "text/word-counter"}), ("type", {"id": "txt", "text": T1}), ("type", {"id": "txt", "text": T2}), ("click", {"id": "paste"}), ("click", {"id": "updatebtn"})]
states = [{"page": "home"}, {"page": "w"}, {"in__txt": T1}, {"in__txt": T2}, {"in__txt": T2 + T1}, {"in__txt": T2 + T1, "res__bar": "9 words"}]
wc = task("T_CLIP1", steps, [{"path": "in__txt", "op": "eq", "value": T2 + T1, "at": 4}, {"path": "res__bar", "op": "eq", "value": "9 words", "at": 5},
                                {"path": "in__txt", "op": "ne", "value": T2 + "Other text here", "at": 4}])
cr = FL.clipboard_residual([wc], lambda tid: states)
ck("没复制就粘贴 + 期望含已被覆盖的键入 → 命中 1 条(ne 不算,res__bar 不含)", [(x["task"], x["path"], x["paste_step"], x["typed_step"]) for x in cr], [("T_CLIP1", "in__txt", 4, 2)])
ck("没有快照时按'同一控件被后来的键入覆盖'判,同样命中", len(FL.clipboard_residual([wc], None)), 1)
cp = task("C1", [steps[0], steps[1], ("click", {"id": "copy"}), steps[2], steps[3]], wc["tests"][0]["logic"][:1])
ck("粘贴前题内复制过 → 不算", FL.clipboard_residual([cp], None), [])
kc = task("C2", [steps[0], steps[1], ("key", {"keys": "ctrl+c"}), steps[2], ("key", {"keys": "ctrl+v"})], [{"path": "in__txt", "op": "eq", "value": T2 + T1, "at": 5}])
ck("Ctrl+C 再 Ctrl+V → 不算", FL.clipboard_residual([kc], None), [])
kv = task("C3", [steps[0], steps[1], steps[2], ("key", {"keys": "ctrl+v"})], [{"path": "in__txt", "op": "eq", "value": T2 + T1, "at": 4}])
ck("只有 Ctrl+V(没复制)→ 命中", len(FL.clipboard_residual([kv], None)), 1)
ps = task("C4", [("type_source", {"text": "title A\nX->Y:hello world"}), ("paste_source", {"text": "\nY->X:reply message"})],
          [{"path": "source", "op": "eq", "value": "title A\nX->Y:hello world\nY->X:reply message", "at": 2}])
ck("自带粘贴内容的 op(paste_source{text})→ 不算", FL.clipboard_residual([ps], lambda tid: [{}, {"source": "title A\nX->Y:hello world"}, {}]), [])
still = task("C5", steps[:2] + [("click", {"id": "paste"})], [{"path": "in__txt", "op": "eq", "value": T1 + T1, "at": 3}])
ck("粘贴前键入的文字还在屏上 → 不算(可能是合法的再贴一遍)", FL.clipboard_residual([still], lambda tid: [{}, {}, {"in__txt": T1}, {}]), [])
rt = task("C6", steps + [("type", {"id": "txt", "text": T1})], [{"path": "in__txt", "op": "eq", "value": T1, "at": 6}])
ck("粘贴后又键入同一段文字 → 不算", FL.clipboard_residual([rt], lambda tid: states + [{}]), [])
L = FL.lint([t1, wc], tc, lambda tid: states)
ck("lint 汇总", (L["n_shell"], L["n_clip"], L["clip_tasks"]), (2, 1, ["T_CLIP1"]))
ck("驱动 guest input ['text', …] + 有粘贴功能 → 提示", (DL.clipboard_typing_issue('def _do(self):\n    self._input([["text", t]])\n    PASTE_OPS = ("paste",)\n') or ("",))[1], "type_via_clipboard_risk")
ck("没有粘贴功能 → 不提示", DL.clipboard_typing_issue('self._input([["text", t]])\n'), None)
ck("逐字 type → 不提示", DL.clipboard_typing_issue('self._input("type " + s)\nPASTE = 1\n'), None)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_freeze_lint: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
