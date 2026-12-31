#!/usr/bin/env python3
"""readkit / readkit_js / read_stable unit smoke test."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); LIB = os.path.join(HERE, "..", "lib"); sys.path.insert(0, LIB); sys.dont_write_bytecode = True
import readkit as RK, readkit_js as RKJ, read_stable as RS
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

s = {"page": "main", "history": [1], "zoom": 2, "statusBar": False}
RK.finalize_snapshot(s, {"history*": {"page": "history"}, "zoom": {"field": "statusBar", "eq": True}}, {"x": False})
ck("finalize 写 _nv", s.get("_nv") == ["history", "x", "zoom"] or s.get("_nv") == ["history", "zoom"], s.get("_nv"))
s2 = {"page": "main"}; RK.finalize_snapshot(s2, {}, {})
ck("finalize 无不可见字段时不写 _nv(mech_base 负责强制写 _nv)", "_nv" not in s2)
ck("uia_visible2 遮挡", RK.uia_visible2({"rect": (10, 10, 20, 20)}, (0, 0, 100, 100), True, [(0, 0, 50, 50)]) == (False, "occluded"))
ck("find_literal_clip", RK.find_literal_clip([{"a": "x$CLIP"}]) == [(0, "a")])
ck("RK2_JS / RKW_JS 存在", "RK2" in RKJ.RK2_JS and len(RKJ.RKW_JS) > 100)
ck("read_stable 用 readkit", RS.RK is RK and RS.RKJ is RKJ)
bad = [x for x in R if not x[1]]
for n, ok, info in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("test_readkit_basic: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
