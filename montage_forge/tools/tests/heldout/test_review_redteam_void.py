#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_review_redteam_void.py — spec:审题门提示词和输入带上红队判废清单与理由,不再要求补已判废的断言。
回归场景:任务包含实质断言但被红队表壳判废(rt=void)时,审题提示需明确区分布局与实质断言。
payload 原来直接滤掉 void test,审题看不到 → 当成缺断言。只在临时目录里跑,不调 LLM。"""
import json, os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import heldout_llm_review as LR
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

d = tempfile.mkdtemp(prefix="mf_rtv_")
try:
    os.makedirs(os.path.join(d, "oracle_generation"))
    A = {"id": "AB01", "src": "heldout", "objective": "o", "clean_steps": [{"op": "complete", "args": {"find": "c1"}}, {"op": "open_board"}], "step_pages": ["board", "board"],
         "tests": [{"id": "AB01_t1", "rt": "void", "gate": [], "logic": [{"kind": "value", "path": "doneCards", "op": "eq", "value": ["c1"], "at": 1}]},
                   {"id": "AB01_t2", "rt": "valid", "gate": [], "logic": [{"kind": "value", "path": "badges/c1", "op": "eq", "value": "1/1", "at": 2}]},
                   {"id": "AB01_t3", "rt": "setup", "gate": [], "logic": [{"kind": "value", "path": "page", "op": "eq", "value": "board", "at": 2}]}]}
    json.dump({"id": "AB01", "runs": [{"states": [{"page": "board", "doneCards": []}, {"page": "board", "doneCards": ["c1"]}, {"page": "board", "doneCards": ["c1"], "badges": {"c1": "1/1"}}], "op_errors": []}]},
              open(os.path.join(d, "oracle_generation", "AB01.json"), "w"))
    p = LR.payload(d, {}, A)
    ck("scoring_tests 仍不含 void / setup", [x["id"] for x in p["scoring_tests"]], ["AB01_t2"])
    ck("payload 带 redteam_voided(id + 断言 + 理由)", ([x["id"] for x in p.get("redteam_voided") or []], (p.get("redteam_voided") or [{}])[0].get("assertions")),
       (["AB01_t1"], [{"path": "doneCards", "op": "eq", "value": ["c1"], "at": 1}]))
    ck("理由写明表壳也过、按设计不计分", "shell" in p["redteam_voided"][0]["why"] and "excluded from scoring" in p["redteam_voided"][0]["why"])
    B = dict(A, tests=[A["tests"][1]])
    ck("没有 void test:payload 不带这个键(旧题 payload 不变)", "redteam_voided" in LR.payload(d, {}, B), False)
    tmpl = open(os.path.join(TOOLS, "heldout", "heldout_llm_review_prompt.txt"), encoding="utf-8").read()
    for layer in ("showcase", "heldout"):
        pr = LR.build_prompt(tmpl, LR.app_context(d, {}, {}), p, layer)
        ck("%s 提示词:有红队判废规则、不得补回" % layer, "RED-TEAM VOIDED ASSERTIONS" in pr and "Never ask to add back" in pr)
        ck("%s 提示词:清单进了 payload" % layer, '"redteam_voided"' in pr)
        ck("%s 提示词:不可断言字段规则仍在" % layer, "NON-ASSERTABLE FIELDS" in pr)
    ck("模板定义 redteam_voided", "redteam_voided (in the task" in tmpl)
    ck("模板 fix 阈值:已判废的不是 fix 理由", "nor is one that redteam_voided already lists" in tmpl)
    ck("模板 fix_plan:不得补回判废断言", "or one listed in redteam_voided" in tmpl)
    ck("原句保留(test_review_nonassert 依赖)", 'non_assertable_fields field is NEVER a reason for "fix"' in tmpl)
finally:
    shutil.rmtree(d, ignore_errors=True)
bad = 0
for n, ok, got, want in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
