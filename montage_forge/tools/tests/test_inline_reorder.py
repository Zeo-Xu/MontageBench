#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(T, "lib")]
import comparators as CM  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

NAME = "inline_reorder"
D = lambda **kw: dict({"cmp": NAME, "channel": "V"}, **kw)
PASS, FAIL = CM.PASS, CM.FAIL
c5 = lambda o, op, e, decl=None: CM.compare5(o, op, e, decl if decl is not None else D())

ck("已登记进 COMPARATORS / REGISTRY", (NAME in CM.COMPARATORS, NAME in CM.REGISTRY), (True, True))
ck("不在停用表 / 出题侧表", (NAME in CM.DISABLED, NAME in CM.GENERATION_SIDE), (False, False))
ck("get_cmp 认这个名字", CM.get_cmp(D()).name, NAME)
ck("REGISTRY 比较器集合", sorted(CM.COMPARATORS),
   ["casefold_eq", "css_color", "exact", "inline_reorder", "json", "num", "prefix", "separator_ws_insensitive", "text", "ws"])
ck("不是缺省:没登记的字段还是 text", CM.FieldDecls({}).lookup("row")["cmp"], "text")
ck("field_decl 登记后生效", CM.FieldDecls({"field_decl": {"row": {"cmp": NAME}}}).lookup("row")["cmp"], NAME)

ck("行内两个元素换位 → 判等", c5("Cancel Save", "eq", "Save Cancel"), PASS)
ck("行内多元素任意顺序 → 判等", c5("C A B", "eq", "A B C"), PASS)
ck("行内空格变多 / TAB → 判等", (c5("Save    Cancel", "eq", "Save Cancel"), c5("Save\tCancel", "eq", "Save Cancel")), (PASS, PASS))
ck("逐行各自重排 → 判等", c5("B A\nD C", "eq", "A B\nC D"), PASS)
ck("一字不差照旧判等", c5("A B\nC D", "eq", "A B\nC D"), PASS)
ck("W1 换行符 CRLF / CR → 判等(唯一保留的白名单)", (c5("A B\r\nC", "eq", "A B\nC"), c5("A B\rC", "eq", "A B\nC")), (PASS, PASS))

ck("【反向】行序互换 → 判不等", c5("C D\nA B", "eq", "A B\nC D"), FAIL)
ck("【反向】元素跨行移动 → 判不等", c5("A\nB C D", "eq", "A B\nC D"), FAIL)
ck("【反向】行数变了(两行并一行)→ 判不等", c5("A B C D", "eq", "A B\nC D"), FAIL)
ck("【反向】行数变了(多一个空行)→ 判不等", c5("A B\n\nC D", "eq", "A B\nC D"), FAIL)
ck("【反向】下标 / 序号变化 → 判不等", (c5("2. A", "eq", "1. A"), c5("item#2 x", "eq", "item#1 x")), (FAIL, FAIL))
ck("【反向】整行顺序反转(多行)→ 判不等", c5("C\nB\nA", "eq", "A\nB\nC"), FAIL)
ck("【反向】元素本身变了 → 判不等", (c5("Save Close", "eq", "Save Cancel"), c5("Save", "eq", "Save Cancel")), (FAIL, FAIL))
ck("【反向】元素多一个 / 少一个 → 判不等", (c5("A B C", "eq", "A B"), c5("A", "eq", "A B")), (FAIL, FAIL))
ck("【反向】同一元素重复次数不同(多重集,不是集合)", c5("A A B", "eq", "A B B"), FAIL)

ck("不折大小写(要忽略大小写登记 casefold_eq)", c5("save cancel", "eq", "Save Cancel"), FAIL)
ck("不 trim:行尾空白被切成元素前先去掉,但**首尾空行**会改变行数 → 判不等",
   (c5("A B ", "eq", "A B"), c5("A B\n", "eq", "A B")), (PASS, FAIL))
ck("不碰字形 / 零宽 / NBSP", (c5("A B▾", "eq", "A B"), c5("A​B C", "eq", "AB C")), (FAIL, FAIL))
ck("不折上下标(W5 不生效)", c5("m2 x", "eq", "m² x"), FAIL)
ck("行内配对不保证(docstring 已写明:只许登记在「一行就是一组独立元素」的字段上)", c5("A 2 B 1", "eq", "A 1 B 2"), PASS)

ck("None ≡ None;None vs '' 判不等", (c5(None, "eq", None), c5(None, "eq", "")), (PASS, FAIL))
ck("bool 与数字不互等;字符串与数字不互等", (c5(True, "eq", 1), c5("1", "eq", 1)), (FAIL, FAIL))
ck("列表逐项(项内行内重排可以,项序不行)",
   (c5(["B A", "C"], "eq", ["A B", "C"]), c5(["C", "A B"], "eq", ["A B", "C"])), (PASS, FAIL))
ck("字典值逐项、键不动", (c5({"k": "B A"}, "eq", {"k": "A B"}), c5({"K": "A B"}, "eq", {"k": "A B"})), (PASS, FAIL))
ck("非字符串不抛异常", [c5(x, "eq", "A B") for x in (None, 0, False, [], {}, 1.5)], [FAIL] * 6)

ck("ne:行内重排算同一个值 → ne 不成立", c5("B A", "ne", "A B"), FAIL)
ck("ne:行序变了 → ne 成立", c5("C\nA", "ne", "A\nC"), PASS)
ck("in:候选里有行内重排的也算命中", c5("B A", "in", ["X", "A B"]), PASS)
ck("set_eq 逐项按行内重排比", c5(["B A", "D C"], "set_eq", ["A B", "C D"]), PASS)
ck("unchanged:前后只差行内顺序 = 没变", CM.compare5("B A", "unchanged", None, D(), before="A B"), PASS)
ck("现状:contains / re 仍走 _view 的 text 视图(逐字,不放宽)",
   (c5("Save Cancel", "contains", "Cancel Save"), c5("Save Cancel", "contains", "Cancel")), (FAIL, PASS))

ck("ABSENT:期望非空 → FAIL;期望为空 → W9 PASS",
   (CM.compare5(CM.ABSENT, "eq", "A B", D()), CM.compare5(CM.ABSENT, "eq", "", D())), (FAIL, PASS))
ck("UNREAD → ERROR", CM.compare5(CM.UNREAD, "eq", "A B", D()), CM.ERROR)

VECTORS = [(("Cancel Save", "eq", "Save Cancel"), PASS), (("Save    Cancel", "eq", "Save Cancel"), PASS),
           (("C D\nA B", "eq", "A B\nC D"), FAIL), (("A\nB C D", "eq", "A B\nC D"), FAIL),
           (("A B C D", "eq", "A B\nC D"), FAIL), (("save cancel", "eq", "Save Cancel"), FAIL),
           (("A A B", "eq", "A B B"), FAIL), ((True, "eq", 1), FAIL)]


def catches(cls):
    good = CM.COMPARATORS[NAME]; CM.COMPARATORS[NAME] = cls()
    try: return any(c5(*v) != want for v, want in VECTORS)
    finally: CM.COMPARATORS[NAME] = good


class WholeValueBag(CM.Cmp):
    name = NAME
    def canon(self, v, decl): return CM._rec(v, lambda x: " ".join(sorted(x.split())) if isinstance(x, str) else x)
    def eq(self, e, o, decl): return CM._strict_eq(self.canon(e, decl), self.canon(o, decl))


class SetNotMultiset(CM.Cmp):
    name = NAME
    def canon(self, v, decl):
        return CM._rec(v, lambda x: tuple(" ".join(sorted(set(l.split()))) for l in x.split("\n")) if isinstance(x, str) else x)
    def eq(self, e, o, decl): return CM._strict_eq(self.canon(e, decl), self.canon(o, decl))


class AlsoCasefold(CM.Cmp):
    name = NAME
    def canon(self, v, decl):
        return CM._rec(v, lambda x: tuple(" ".join(sorted(l.casefold().split())) for l in x.split("\n")) if isinstance(x, str) else x)
    def eq(self, e, o, decl): return CM._strict_eq(self.canon(e, decl), self.canon(o, decl))


ck("变异:整值当一个袋子(丢行结构)→ 被测出", catches(WholeValueBag), True)
ck("变异:行内按集合去重 → 被测出", catches(SetNotMultiset), True)
ck("变异:顺手折大小写 → 被测出", catches(AlsoCasefold), True)
ck("变异测试跑完后注册表已复原", CM.COMPARATORS[NAME].__class__.__name__, "InlineReorder")

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_inline_reorder: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
