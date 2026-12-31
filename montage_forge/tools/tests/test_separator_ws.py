#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(T, "lib")]
import comparators as CM

NAME = "separator_ws_insensitive"
D = {"separators": [":", "?", "$"]}
C = CM.COMPARATORS[NAME]
n = ok = 0


def ck(what, got, want):
    global n, ok
    n += 1
    if got == want:
        ok += 1; print("ok   " + what)
    else:
        print("FAIL " + what + "  got=%r want=%r" % (got, want))


def eq(a, b, d=D): return C.eq(a, b, d)


ck("已注册", NAME in CM.COMPARATORS, True)

ck("冒号前空格", eq("Event Date :", "Event Date:"), True)
ck("问号前空格", eq("Guest count 3 ?", "Guest count 3?"), True)
ck("货币符号后空格", eq("$ 650.00", "$650.00"), True)
ck("分隔符两侧都有空格", eq("a : b", "a:b"), True)
ck("TAB 也折", eq("a\t:\tb", "a:b"), True)
ck("两侧对称(反向也等)", eq("Event Date:", "Event Date :"), True)

ck("数字间空白不折:7 8 ≠ 78", eq("7 8", "78"), False)
ck("词间空白不折:New York ≠ NewYork", eq("New York", "NewYork"), False)
ck("不跨行折:a\\n: b ≠ a:b", eq("a\n: b", "a:b"), False)
ck("没登记的分隔符不折:a - b ≠ a-b", eq("a - b", "a-b"), False)
ck("不折大小写", eq("EXPENSE:", "Expense:"), False)
ck("行尾空白:跟 text 一致地放宽(不是本比较器的功劳,是 W2 的)", eq("a:b ", "a:b"), True)
ck("内容本身不同照样不等", eq("a : b", "a : c"), False)

for bad, why in (([" "], "空白字符"), (["7"], "数字"), (["a"], "字母"), (["ab"], "多字符"), ([], "空列表"), (None, "缺字段")):
    try:
        eq("x", "x", {"separators": bad}); ck("护栏挡住 " + why, "没挡", "CmpError")
    except CM.CmpError:
        ck("护栏挡住 " + why, "CmpError", "CmpError")

ck("列表逐项", eq(["a : b", "x"], ["a:b", "x"]), True)
ck("列表长度不同不等", eq(["a : b"], ["a:b", "x"]), False)
ck("字典值折、键不折", eq({"k : 1": "a : b"}, {"k : 1": "a:b"}), True)
ck("bool 与数字不互等", eq(True, 1), False)
ck("None 只等 None", eq(None, ""), False)

ck("W1 CRLF 归一", eq("a:b\r\nc", "a:b\nc"), True)


_TXT = CM.COMPARATORS["text"]
_INV = [("a ", "a"), ("x\ny", "x\ny"), ("Tab\t", "Tab"), ("a\u25be", "a\u25be"), ("  lead", "  lead"),
        ("line1\nline2 ", "line1\nline2"), ("same", "same"), ("A", "A")]
_bad = [(a, b) for a, b in _INV if _TXT.eq(a, b, D) and not eq(a, b)]
ck("不变式:text 判等的,本比较器必须也判等(超集)", _bad, [])

print("test_separator_ws: %d/%d ok" % (ok, n))
sys.exit(0 if ok == n else 1)
