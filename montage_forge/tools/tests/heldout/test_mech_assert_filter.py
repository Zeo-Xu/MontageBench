#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, re, sys
G = sys.argv[1]
sys.path.insert(0, G); sys.dont_write_bytecode = True
import heldout_gen as HGEN, heldout_precheck as PRE
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
src = open(os.path.join(G, "heldout_gen.py"), encoding="utf-8").read()
goals = re.findall(r'goal(?:"\s*:|\s*=)\s*\(?"([^"]+)"', src)
ck("目标句模板里不再有 'the result' / 'your own content' / 'process'", [g for g in goals if re.search(r"(?i)\bthe result\b|your own content|\bprocess\b", g)], [])
ck("action_text copy 不再写 'copy the result'", "copy the result" in src, False)
ck("_num 去千分位 / 货币", (HGEN._num("224,003"), HGEN._num("$1,110.21"), HGEN._num("6.5%"), HGEN._num("abc")), (224003.0, 1110.21, 6.5, None))
class EV: pass
ev = EV(); ev.pf = "page"; ev.files = []; ev.ctx = None; ev._demo_kind = {}
t = {"id": "X1", "clean_steps": [{"op": "open", "args": {"label": "Auto"}}, {"op": "set", "args": {"field": "salePrice", "value": "224003"}}],
     "step_pages": ["auto", "auto"], "tests": [{"logic": [{"path": "fields/salePrice", "op": "eq", "value": "224,003", "at": 2}]}]}
ck("弱断言:断言输入框自己(fields/salePrice)→ 拦", [x[0] for x in PRE.weak_asserts(ev, t, {})], ["fields/salePrice"])
t2 = json.loads(json.dumps(t)); t2["tests"][0]["logic"].append({"path": "monthlyPay", "op": "eq", "value": "$4,100", "at": 2})
ck("弱断言:有一条非回显断言 → 不拦", PRE.weak_asserts(ev, t2, {}), [])
t3 = json.loads(json.dumps(t)); t3["tests"][0]["logic"] = [{"path": "total", "op": "eq", "value": "224,003", "at": 2}]
ck("弱断言:期望值 = 输入字面量(千分位)→ 拦", [x[1] for x in PRE.weak_asserts(ev, t3, {})], ["echo:input_literal"])
ck("弱断言:field_class=logic 登记 → 不拦", PRE.weak_asserts(ev, t, {"field_class": {"fields": "logic"}}), [])
ev._demo_kind = {("auto", "fields/salePrice"): "subst"}
ck("弱断言:演示里该字段在本页有过实质变化 → 不拦", PRE.weak_asserts(ev, t, {}), [])
ok = sum(1 for x in R if x[1])
for n, g, got, want in R: print(("PASS " if g else "FAIL ") + n + ("" if g else "  got=%r want=%r" % (got, want)))
print("%d/%d" % (ok, len(R))); sys.exit(0 if ok == len(R) else 1)
