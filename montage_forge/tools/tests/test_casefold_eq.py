#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(T, "lib")]
import comparators as CM  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

NAME = "casefold_eq"
D = lambda **kw: dict({"cmp": NAME, "channel": "V"}, **kw)
PASS, FAIL = CM.PASS, CM.FAIL
c5 = lambda o, op, e, decl=None: CM.compare5(o, op, e, decl if decl is not None else D())

ck("已登记进 COMPARATORS / REGISTRY", (NAME in CM.COMPARATORS, NAME in CM.REGISTRY), (True, True))
ck("不在停用表 / 出题侧表里", (NAME in CM.DISABLED, NAME in CM.GENERATION_SIDE), (False, False))
ck("get_cmp 认这个名字", CM.get_cmp(D()).name, NAME)
ck("REGISTRY = 基础 7 个 + 登记制新增的(casefold_eq、 inline_reorder、"
   " separator_ws_insensitive);别的一个没动",
   sorted(CM.COMPARATORS),
   ["casefold_eq", "css_color", "exact", "inline_reorder", "json", "num", "prefix",
    "separator_ws_insensitive", "text", "ws"])
ck("字段登记走 field_decl 就能用", CM.FieldDecls({"field_decl": {"kind": {"cmp": NAME}}}).lookup("kind")["cmp"], NAME)
ck("不是缺省:没登记的字段还是 text", CM.FieldDecls({}).lookup("kind")["cmp"], "text")

ck("EXPENSE ≡ Expense(大小写等价)", c5("EXPENSE", "eq", "Expense"), PASS)
ck("expense ≡ Expense", c5("expense", "eq", "Expense"), PASS)
ck("一字不差时照旧过", c5("Expense", "eq", "Expense"), PASS)
ck("两侧都 casefold:反方向同样过", c5("Expense", "eq", "EXPENSE"), PASS)
ck("canon 的输出已经是全 casefold(单侧折叠会露馅)", CM.get_cmp(D()).canon("ExPense", D()), "expense")
ck("用 casefold 不是 lower('ß'.casefold()=='ss')", (c5("STRASSE", "eq", "Straße"), "ß".casefold()), (PASS, "ss"))

ck("不 trim:'EXPENSE ' ≠ 'Expense'", c5("EXPENSE ", "eq", "Expense"), FAIL)
ck("不 trim:'Expense' ≠ ' Expense'", c5("Expense", "eq", " Expense"), FAIL)
ck("不折空白:复刻件词间两个空格 ≠ 期望一个空格", c5("EXPENSE  TOTAL", "eq", "Expense total"), FAIL)
ck("不去首尾空行 / 行尾空白(没过 wl_text,W2 不生效)", (c5("EXPENSE\n", "eq", "Expense"), c5("EXPENSE\t", "eq", "Expense")), (FAIL, FAIL))
ck("不碰字形:'EXPENSE' ≠ 'Expense▾'", c5("EXPENSE", "eq", "Expense▾"), FAIL)
ck("不去图标字形(icon_glyphs 登记了也不生效)", c5("EXPENSE×", "eq", "Expense", D(icon_glyphs=["×"])), FAIL)
ck("不认 W1 换行符 / W3 NBSP / 零宽(那些是 text 的事)",
   (c5("EXPENSE\r\nA", "eq", "Expense\nA"), c5("A\xa0B", "eq", "a b"), c5("EXPEN​SE", "eq", "Expense")), (FAIL, FAIL, FAIL))
ck("不做子串包含(与停用的 token_contains 的根本区别)",
   (c5("Expense total", "eq", "Expense"), c5("Expense", "eq", "Expense total")), (FAIL, FAIL))
ck("不丢行、不按行切 token", c5("EXPENSE\nTOTAL", "eq", "Expense"), FAIL)
ck("措辞 / 少一个字母照样 FAIL", (c5("EXPENS", "eq", "Expense"), c5("EXPENSE1", "eq", "Expense")), (FAIL, FAIL))
ck("W2 / W5 等登记位对它无效(input_box 也不 trim)", c5("EXPENSE ", "eq", "Expense", D(input_box=True)), FAIL)

ck("None ≡ None", c5(None, "eq", None), PASS)
ck("None vs '' → FAIL", (c5(None, "eq", ""), c5("", "eq", None)), (FAIL, FAIL))
ck("空串 ≡ 空串", c5("", "eq", ""), PASS)
ck("数字:1 ≡ 1 / 1 ≠ '1'", (c5(1, "eq", 1), c5(1, "eq", "1"), c5("1", "eq", 1)), (PASS, FAIL, FAIL))
ck("bool 与数字不互等", (c5(True, "eq", 1), c5(1, "eq", True), c5(True, "eq", True)), (FAIL, FAIL, PASS))
ck("int / float 同值相等(JSON 里 1 与 1.0 是同一个数)", c5(1, "eq", 1.0), PASS)
ck("列表逐项折大小写", c5(["A", "Bc"], "eq", ["a", "bC"]), PASS)
ck("列表项数不同 → FAIL", (c5(["A"], "eq", ["a", "b"]), c5(["A", "B"], "eq", ["a"])), (FAIL, FAIL))
ck("列表顺序不同(eq)→ FAIL", c5(["A", "B"], "eq", ["b", "a"]), FAIL)
ck("嵌套列表 / 字典递归", c5({"a": ["X", {"b": "Y"}]}, "eq", {"a": ["x", {"b": "y"}]}), PASS)
ck("字典键不 casefold(键是结构,不是屏上文字)", c5({"K": "a"}, "eq", {"k": "a"}, D()), FAIL)
ck("字典键集不同 → FAIL", c5({"k": "A", "x": "1"}, "eq", {"k": "a"}), FAIL)
ck("列表与字符串不互等", (c5(["a"], "eq", "a"), c5("a", "eq", ["a"])), (FAIL, FAIL))
ck("非字符串不抛异常(五态扫描口径)", [c5(x, "eq", "a") for x in (None, 0, False, [], {}, 1.5)], [FAIL] * 6)

ck("ne:大小写不同算同一个值 → ne 不成立", c5("EXPENSE", "ne", "Expense"), FAIL)
ck("ne:真不一样 → 成立", c5("INCOME", "ne", "Expense"), PASS)
ck("in:候选里有大小写不同的也算命中", c5("EXPENSE", "in", ["Income", "Expense"]), PASS)
ck("set_eq / multiset:逐项折大小写(canon 一致)",
   (c5(["B", "a"], "set_eq", ["A", "b"]), c5(["B", "a"], "multiset", ["A", "b"]), c5(["B", "a"], "set", ["A", "b"])), (PASS, PASS, PASS))
ck("set_eq:项数不同仍 FAIL", c5(["A", "a"], "set_eq", ["a"]), FAIL)
ck("unchanged:前后只差大小写 = 没变", CM.compare5("EXPENSE", "unchanged", None, D(), before="Expense"), PASS)
ck("is_null / not_null 不受影响", (c5(None, "is_null", None), c5("A", "not_null", None)), (PASS, PASS))
ck("现状:contains 仍区分大小写(走 _view 的 text 视图)",
   (c5("Total EXPENSE", "contains", "Expense"), c5("Total EXPENSE", "contains", "EXPENSE")), (FAIL, PASS))
ck("现状:re 仍区分大小写", (c5("EXPENSE", "re", "Expense"), c5("EXPENSE", "re", "EXPENSE")), (FAIL, PASS))
ck("len_chars 不受 casefold 影响", c5("EXPENSE", "len_chars", 7), PASS)

ck("ABSENT:期望非空 → FAIL", CM.compare5(CM.ABSENT, "eq", "Expense", D()), FAIL)
ck("ABSENT:期望为空 → 按 W9 PASS", CM.compare5(CM.ABSENT, "eq", "", D()), PASS)
ck("UNREAD → ERROR", CM.compare5(CM.UNREAD, "eq", "Expense", D()), CM.ERROR)

VECTORS = [(("EXPENSE", "eq", "Expense"), PASS), (("Expense", "eq", "EXPENSE"), PASS),
           (("EXPENSE ", "eq", "Expense"), FAIL), (("EXPENSE", "eq", "Expense▾"), FAIL),
           (("Expense total", "eq", "Expense"), FAIL), (("EXPENSE  TOTAL", "eq", "Expense total"), FAIL),
           ((None, "eq", ""), FAIL), ((1, "eq", "1"), FAIL), ((True, "eq", 1), FAIL), (([True], "eq", [1]), FAIL)]


def catches(cls):
    good = CM.COMPARATORS[NAME]
    CM.COMPARATORS[NAME] = cls()
    try:
        return any(c5(*v) != want for v, want in VECTORS)
    finally:
        CM.COMPARATORS[NAME] = good


class OnlyExpectedSide(CM.Cmp):
    name = NAME
    def eq(self, e, o, decl): return (e.casefold() if isinstance(e, str) else e) == o


class OnlyObservedSide(CM.Cmp):
    name = NAME
    def eq(self, e, o, decl): return e == (o.casefold() if isinstance(o, str) else o)


class WithTrimAndGlyph(CM.Cmp):
    name = NAME
    G = "▾×⧉"
    def _n(self, x): return x.casefold().strip().strip(self.G) if isinstance(x, str) else x
    def eq(self, e, o, decl): return self._n(e) == self._n(o)


class LooseEq(CM.Cmp):
    name = NAME
    def canon(self, v, decl): return CM._rec(v, lambda x: x.casefold() if isinstance(x, str) else x)


ck("变异:只 casefold 期望侧 → 被测出", catches(OnlyExpectedSide), True)
ck("变异:只 casefold 复刻件侧 → 被测出", catches(OnlyObservedSide), True)
ck("变异:顺手 trim / 去字形 → 被测出", catches(WithTrimAndGlyph), True)
ck("变异:canon 后裸 ==(bool / 数字混判)→ 被测出", catches(LooseEq), True)
ck("变异测试跑完后注册表已复原", CM.COMPARATORS[NAME].__class__.__name__, "CasefoldEq")

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_casefold_eq: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
