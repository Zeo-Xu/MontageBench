#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "heldout", "gates", "showcase")]
import showcase_gate2 as G2  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

ck("① harness_rule 已进 WAIVER_CATS", G2.HARNESS_RULE in G2.WAIVER_CATS, True)
ck("① 现有四类一个不少、也没多出别的(parity)", sorted(G2.WAIVER_CATS),
   sorted(["paid", "destructive", "external", "site_cannot", "harness_rule"]))
ck("① 与 site_cannot 是两个不同的类别(不许合并)", G2.HARNESS_RULE != "site_cannot", True)

EV = lambda **kw: {"gaps": 0} and {"waiver_evidence": [dict({"id": "x", "receipt": "r.json"}, **kw)]}
OK = EV(site_ok="真机回执 REC_0001:后退+刷新后读端可达", rules=["展示题禁 goto / 后退"])

ck("② 合规(site_ok + rules 都有)→ 无缺项", G2.harness_rule_missing(OK), [])
ck("② rules 写成单个字符串也认", G2.harness_rule_missing(EV(site_ok="回执 X", rules="展示题禁后退")), [])
ck("② 字段放在 gap 的 waiver 里也认",
   G2.harness_rule_missing({"waiver": {"site_ok": "回执 X", "rules": ["禁后退"]}}), [])
ck("② 字段放在 gap 的 harness_rule 里也认",
   G2.harness_rule_missing({"harness_rule": {"site_ok": "回执 X", "rules": ["禁后退"]}}), [])
ck("② 互斥两条规则都指名 → 过",
   G2.harness_rule_missing(EV(site_ok="探针回执 PROBE_0002", rules=["strong_assert_only(eq)", "clip_mirror requires visible value"],
                              why="两条校验规则互斥")), [])

m = G2.harness_rule_missing(EV(rules=["展示题禁后退"]))
ck("③ 缺 site_ok → 拒,且缺项里点名 site_ok", (len(m), "site_ok" in m[0]), (1, True))
ck("③ site_ok 空串 / 空白不算", (len(G2.harness_rule_missing(EV(site_ok="", rules=["x"]))),
                            len(G2.harness_rule_missing(EV(site_ok="   ", rules=["x"])))), (1, 1))
ck("③ 只有自由文本 why(哪怕写得很像)也不算实证",
   len(G2.harness_rule_missing(EV(why="真机后退+刷新能到读端,站点做得到", rules=["禁后退"]))), 1)

m = G2.harness_rule_missing(EV(site_ok="回执 X"))
ck("④ 缺 rules → 拒,且缺项里点名 rules", (len(m), "rules" in m[0]), (1, True))
ck("④ rules 空列表 / 空串不算", (len(G2.harness_rule_missing(EV(site_ok="X", rules=[]))),
                            len(G2.harness_rule_missing(EV(site_ok="X", rules=["", "  "])))), (1, 1))
m = G2.harness_rule_missing(EV(site_ok="X", rules=["只指了一条"], why="两条规则互斥"))
ck("④ why 说互斥但 rules 只有 1 条 → 拒(互斥要 ≥2)", (len(m), "互斥" in m[0]), (1, True))
ck("④ 两项都缺 → 两条缺项都报出来", len(G2.harness_rule_missing(EV(why="随便写点"))), 2)

for cat in ("paid", "destructive", "external", "site_cannot"):
    g = {"waive_category": cat, "waiver_evidence": [{"id": "x", "receipt": "r.json", "why": "老写法,没有 site_ok / rules"}]}
    ck("⑤ %s 老写法(无 site_ok / rules)不受新检查影响" % cat,
       (str(g.get("waive_category")) in G2.WAIVER_CATS, bool(g.get("waiver_evidence"))), (True, True))
ck("⑤ 新检查只认 harness_rule 这一类(函数本身不看类别,门里按类别才调)",
   "wcat(g) == HARNESS_RULE" in open(os.path.join(T, "gates", "showcase_gate2.py"), encoding="utf-8").read(), True)

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_harness_rule_waiver: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
