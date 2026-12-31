#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_review_nonassert.py — spec(standards/POLICY.md):审题提示词写明 field_class = presentation / shell / aux 的字段不可断言、
不得据此判 fix / op_assert_match=false;payload 附该 app 的不可断言字段清单(通配按快照字段展开,logic 精确键不列)。只在临时目录里跑,不调 LLM。"""
import json, os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import heldout_llm_review as LR
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

TC = {"page_field": "page", "shell_paths": ["task_page", "task_titles"],
      "field_class": {"page": "presentation", "task_page": "presentation", "ui_windows": "presentation", "ui_popup_items": "presentation",
                      "task_titles": "logic", "focus_mode": "logic", "status_bar": "aux", "frame": "shell", "in__*": "presentation", "in__keep": "logic"},
      "heldout_aux_fields": ["byte_count"]}
na, pats = LR.non_assertable_fields(TC, ["in__a", "in__keep", "focus_mode", "ui_windows/0"])
ck("presentation / aux / shell 类字段都列", {"ui_windows", "ui_popup_items", "status_bar", "frame", "page", "task_page"} <= set(na))
ck("heldout_aux_fields 并入", "byte_count" in na)
ck("logic 精确键不列(task_titles 在 shell_paths 里但是 logic)", "task_titles" in na or "focus_mode" in na, False)
ck("通配按快照字段展开、logic 精确键优先", ("in__a" in na, "in__keep" in na), (True, False))
ck("通配模式单列", pats, ["in__*"])
ck("没有 field_class:只有页字段", LR.non_assertable_fields({}, []), (["page"], []))

d = tempfile.mkdtemp(prefix="mf_rna_")
try:
    os.makedirs(os.path.join(d, "oracle_generation"))
    S = {"id": "S1", "src": "showcase", "objective": "o", "clean_steps": [{"op": "open_win"}, {"op": "switch"}], "step_pages": ["main", "main"],
         "target_gaps": ["cell:main::open_win"],
         "tests": [{"id": "t1", "rt": "valid", "gate": [], "logic": [{"kind": "value", "path": "focus_mode", "op": "eq", "value": "Stopwatch", "at": 2}]}]}
    json.dump({"id": "S1", "runs": [{"states": [{"page": "main", "ui_windows": [], "focus_mode": "Pomo", "in__x": 1},
                                                {"page": "main", "ui_windows": ["W"], "focus_mode": "Pomo", "in__x": 1},
                                                {"page": "main", "ui_windows": ["W"], "focus_mode": "Stopwatch", "in__x": 2}], "op_errors": []}]},
              open(os.path.join(d, "oracle_generation", "S1.json"), "w"))
    p = LR.payload(d, TC, S)
    ck("payload 带 non_assertable_fields(ui_windows 在内、focus_mode 不在)", ("ui_windows" in p["non_assertable_fields"], "focus_mode" in p["non_assertable_fields"]), (True, False))
    ck("payload:快照里的通配字段展开进清单", "in__x" in p["non_assertable_fields"])
    ck("payload:有通配时附 non_assertable_patterns", p.get("non_assertable_patterns"), ["in__*"])
    tmpl = open(os.path.join(TOOLS, "heldout", "heldout_llm_review_prompt.txt"), encoding="utf-8").read()
    for layer in ("showcase", "heldout"):
        pr = LR.build_prompt(tmpl, LR.app_context(d, TC, {}), p, layer)
        ck("%s 提示词:有不可断言字段规则" % layer, "NON-ASSERTABLE FIELDS" in pr and "do not set op_assert_match=false" in pr)
        ck("%s 提示词:清单进了 payload" % layer, '"non_assertable_fields"' in pr)
        ck("%s 提示词:顺路操作豁免规则仍在" % layer, "does NOT" in pr)
    ck("模板:op_missing 不得列不可断言字段", "never name non_assertable_fields here" in tmpl)
    ck("模板:fix 阈值写明缺不可断言字段断言不是 fix 理由", 'non_assertable_fields field is NEVER a reason for "fix"' in tmpl)
    ck("模板:fix_plan 不得加不可断言字段断言", "never add an assertion on a non_assertable_fields field" in tmpl)
    ck("展示层:target_gaps 的效果断言要在不可断言字段以外", "NOT in non_assertable_fields" in LR.LAYER_RULES["showcase"])
finally:
    shutil.rmtree(d, ignore_errors=True)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_review_nonassert: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
