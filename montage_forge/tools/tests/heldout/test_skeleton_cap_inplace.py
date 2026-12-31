#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_env  # noqa: F401  (sys.path)
import gen_heldout as GH
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

def task(tid, title, **kw):
    t = {"id": tid, "heldout_scope": "S", "step_pages": ["HTML", "HTML"],
         "clean_steps": [{"op": "paste", "args": {"text": title}}, {"op": "set_color", "args": {"color": "#fc0"}}],
         "tests": [{"id": tid + "_c1", "rt": "valid"}]}
    t.update(kw); return t

tc = {"heldout_skeleton_cap": 2}
L = [task("TP1", "a"), task("TP2", "b"), task("TP9", "z", step_pages=["CSV", "CSV"])]
keep, out, _ = GH.apply_caps(L, [task("TP2", "b2", fix_of="TP2")], tc, {})
ck("原地替换同号题不被 skeleton_cap 拒", ([t["id"] for t in keep], [w for _, w in out]), (["TP2"], []))
keep, out, _ = GH.apply_caps(L, [task("TP3", "c")], tc, {})
ck("新号同骨架、名额已满 → 拒", ([t["id"] for t in keep], [w.split(":")[0] for _, w in out]), ([], ["skeleton_cap"]))
keep, out, _ = GH.apply_caps(L, [task("TP1", "a2", fix_of="TP1"), task("TP2", "b2", fix_of="TP2"), task("TP4", "d")], tc, {})
ck("替换两道 + 新号一道 → 新号拒", (sorted(t["id"] for t in keep), [t.get("id") for t, _ in out]), (["TP1", "TP2"], ["TP4"]))
keep, out, _ = GH.apply_caps(L, [task("TP5", "e", fix_of="TP2")], tc, {})
ck("fix_of 指别的号 → 旧题仍占名额,拒", [t["id"] for t in keep], [])
keep, out, _ = GH.apply_caps(L, [task("TP6", "y", step_pages=["CSV", "CSV"])], tc, {})
ck("别的骨架照常并入", [t["id"] for t in keep], ["TP6"])
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_skeleton_cap_inplace: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
