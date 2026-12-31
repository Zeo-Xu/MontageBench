#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("lib", "heldout")]
sys.dont_write_bytecode = True
os.environ.setdefault("JUDGING_COMPARATORS_DIR", os.path.join(TOOLS, "lib"))
import oracle_selftest as OS, comparators as CM
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
D = {"cmp": "css_color"}
def tf(v, d=D): return {name: (nv, want) for name, nv, want, _ in OS.transforms(v, d, "eq")}
x = tf("rgb(0, 0, 0)")
ck("css_color 颜色值不再用'改一位数字'", "digit" in x, False)
ck("css_color 有 color_shift", "color_shift" in x, True)
ck("color_shift 比较器判不等(超出 ±2)", CM.compare5(x["color_shift"][0], "eq", "rgb(0, 0, 0)", D), False)
y = tf("rgba(0, 0, 0, 0)")
ck("alpha=0:color_shift 改 alpha(透明→不透明)", y["color_shift"][0], "rgba(0, 0, 0, 1)")
ck("alpha=0:比较器判不等", CM.compare5(y["color_shift"][0], "eq", "rgba(0, 0, 0, 0)", D), False)
z = tf("#AABBCC")
ck("hex:color_shift 判不等", CM.compare5(z["color_shift"][0], "eq", "#AABBCC", D), False)
ck("hex 大小写仍是'看起来一样'", z["hex_case"][1], True)
w = tf("1px solid")
ck("css_color 字段里不是颜色的串仍用'改一位数字'", "digit" in w and "color_shift" not in w, True)
t = tf("rgb(0, 0, 0)", {"cmp": "text"})
ck("text 字段不受影响(仍有 digit,无 color_shift)", ("digit" in t, "color_shift" in t), (True, False))
class Decls:
    def lookup(self, p): return D
H = [{"id": "TP1", "tests": [{"id": "t1", "rt": "valid", "logic": [{"path": "cellStyles/2:4/backgroundColor", "op": "eq", "value": "rgb(0, 0, 0)", "at": 1}]}]},
     {"id": "TP2", "tests": [{"id": "t1", "rt": "valid", "logic": [{"path": "previewStyles/3:2/backgroundColor", "op": "eq", "value": "rgba(0, 0, 0, 0)", "at": 1}]}]},
     {"id": "TP3", "tests": [{"id": "t1", "rt": "valid", "logic": [{"path": "cellBorders/1:3", "op": "eq", "value": {"top": {"style": "solid", "width": 1, "color": "rgb(0, 0, 0)"}}, "at": 1}]}]}]
r = OS.transform_selftest(H, Decls(), CM)
ck("表格样式三组形态:0 违反", [(v["field"], v["transform"]) for v in r["violations"]], [])
ck("表格样式三组形态:做了变换", r["checked"] > 0, True)
bad = 0
for n, ok, g, w_ in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w_)))
print("test_xform_tolerance: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
