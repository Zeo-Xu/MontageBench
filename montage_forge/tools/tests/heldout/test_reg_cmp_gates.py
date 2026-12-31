#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "heldout")]
os.environ.setdefault("JUDGING_COMPARATORS_DIR", os.path.join(T, "lib"))
import oracle_selftest as OS, comparators as CM  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))


def tf(v, d, op="eq"):
    return {name: (nv, want) for name, nv, want, _ in OS.transforms(v, d, op)}


# ---------------------------------------------------------------- 1 transforms:casefold_eq
CD = {"cmp": "casefold_eq", "channel": "V"}
x = tf("Expense", CD)
ck("casefold_eq:case 变换的期望改成**判相等**", x["case"][1], True)
ck("casefold_eq:case 变换后比较器确实判等(自洽)", CM.compare5(x["case"][0], "eq", "Expense", CD), True)
ck("casefold_eq:红队反例仍在且期望判不等", {k: x[k][1] for k in ("digit", "drop_char", "add_word") if k in x},
   {"drop_char": False, "add_word": False})
ck("casefold_eq:drop_char / add_word 比较器确实判不等",
   (CM.compare5(x["drop_char"][0], "eq", "Expense", CD), CM.compare5(x["add_word"][0], "eq", "Expense", CD)), (False, False))
y = tf("Expense", {"cmp": "text", "channel": "V"})
ck("其余字段一律维持原样:text 的 case 仍期望判不等", y["case"][1], False)
ck("其余字段一律维持原样:css_color 仍没有 case 变换", "case" in tf("#AABBCC", {"cmp": "css_color", "channel": "V"}), False)

# ---------------------------------------------------------------- 2 transforms:inline_reorder
ID = {"cmp": "inline_reorder", "channel": "V"}
z = tf("Save Cancel\nDelete Close", ID)
ck("inline_reorder:行内换位 / 空格变多期望判相等", (z["inline_swap"][1], z["inline_space"][1]), (True, True))
ck("inline_reorder:行内变换后比较器确实判等",
   (CM.compare5(z["inline_swap"][0], "eq", "Save Cancel\nDelete Close", ID),
    CM.compare5(z["inline_space"][0], "eq", "Save Cancel\nDelete Close", ID)), (True, True))
ck("inline_reorder:**行序互换 / 元素跨行**期望判不等(红队反例)", (z["line_swap"][1], z["cross_line"][1]), (False, False))
ck("inline_reorder:行间变换后比较器确实判不等",
   (CM.compare5(z["line_swap"][0], "eq", "Save Cancel\nDelete Close", ID),
    CM.compare5(z["cross_line"][0], "eq", "Save Cancel\nDelete Close", ID)), (False, False))
ck("inline_reorder:大小写仍期望判不等(没混进 casefold)", z["case"][1], False)
ck("其余字段没有行内变换", ("inline_swap" in y, "line_swap" in y), (False, False))

class Decls:
    def __init__(self, d): self.d = d
    def lookup(self, p, page=None): return self.d


def H1(val="Expense", tid="T1"):
    return [{"id": tid, "tests": [{"id": "t1", "rt": "valid", "logic": [{"path": "entry/0/kind", "op": "eq", "value": val, "at": 1}]}]}]


def gates(decl, val="Expense"):
    r = OS.transform_selftest(H1(val), Decls(decl), CM)
    g = [v for v in r["violations"] if v["transform"] == "registered_cmp_gate"]
    return r, g


r, g = gates(dict(CD, casefold_why="两趟真机证据:该字段 DOM 大小写不稳定(原站 text-transform),屏上显示一致"))
ck("两道闸都过 → 没有 registered_cmp_gate 违反", g, [])
ck("两道闸都过 → ⑩ 其它项也没违反(自洽)", [v["transform"] for v in r["violations"]], [])
ck("gated 里记下了闸的状态", [(x_["field"], x_["cmp"], bool(x_["evidence"]), bool(x_["counterexample"])) for x_ in r["gated"]],
   [("entry", "casefold_eq", True, True)])

r, g = gates(dict(CD))
ck("闸①【只违反这一道】没写 casefold_why,红队反例是有的 → 只缺 1 道,且 why 里只提闸①",
   (len(g), "闸①" in g[0]["why"] if g else "", "闸②" in g[0]["why"] if g else "", g[0]["got"] if g else ""),
   (1, True, False, "缺 1 道"))
r, g = gates(dict(CD, casefold_why=""))
ck("闸①:casefold_why 是**空字符串**也要违反(不能用空串绕过)", (len(g), "闸①" in g[0]["why"] if g else ""), (1, True))
r, g = gates(dict(CD, casefold_why="   "))
ck("闸①:casefold_why 全空白同样违反", (len(g), "闸①" in g[0]["why"] if g else ""), (1, True))
r, g = gates(dict(CD, casefold_why=123))
ck("闸①:casefold_why 不是字符串也违反", len(g), 1)
r, g = gates(dict(CD, casefold_why="有依据"), val=5)
ck("闸②【仅违反此闸】依据写了、但值是数字造不出红队反例 → 只缺 1 道,且 why 里只提闸②",
   (len(g), "闸②" in g[0]["why"] if g else "", "闸①" in g[0]["why"] if g else "", g[0]["got"] if g else ""),
   (1, True, False, "缺 1 道"))
r, g = gates(dict(CD), val=5)
ck("两道都违反 → 缺 2 道,两条都写进 why(这条**单独存在时抓不住括号坑**,必须配上面两条)",
   (len(g), "闸①" in g[0]["why"] if g else "", "闸②" in g[0]["why"] if g else "", g[0]["got"] if g else ""),
   (1, True, True, "缺 2 道"))
r, g = gates(dict(ID))
ck("inline_reorder 同样走两道闸:缺 inline_reorder_why → 违反",
   (len(g), g[0]["cmp"] if g else "", "inline_reorder_why" in g[0]["why"] if g else False), (1, "inline_reorder", True))
r, g = gates(dict(ID, inline_reorder_why="站点按 flex 排版,行内元素顺序随窗宽变"), val="Save Cancel")
ck("inline_reorder 两道闸都过 → 没有违反", g, [])
r, g = gates({"cmp": "text", "channel": "V"})
ck("没登记这两个比较器的字段不走闸(text 字段无 gated / 无 gate 违反)", (len(g), len(r["gated"])), (0, 0))

r = OS.transform_selftest(H1(), Decls(dict(CD)), CM, gf=lambda t: True)
gv = [v for v in r["violations"] if v["transform"] == "registered_cmp_gate"]
ck("已签收题(gf=True):仍记违反,但 new_tasks = 0(preflight 只报告不 BLOCK)",
   (len(gv), gv[0]["new_tasks"] if gv else None), (1, 0))
r = OS.transform_selftest(H1(), Decls(dict(CD)), CM, gf=lambda t: False)
gv = [v for v in r["violations"] if v["transform"] == "registered_cmp_gate"]
ck("新题(gf=False):new_tasks = 1 → preflight ⑩ BLOCK", gv[0]["new_tasks"] if gv else None, 1)

bad = sum(1 for x in R if not x[1])
for n, ok, g_, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g_, w)))
print("test_reg_cmp_gates: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
