#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_positional_nth.py — spec:held-out 功能门(A6)不把按钮序号 nth 当取值查"演示过没有"。
位置参数 nth 回归场景:视频里只出现过 click_ctrl(label=Delete, nth=1),题目要点第二份清单的删除钮(nth=2)不应被误拦: 位置参数 nth(+ tier_config.heldout_positional_args)跳过;label 等真取值照查。离线、假 catalog。"""
import os, sys
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "eval"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import gen_heldout as GH, heldout_check as HCK, heldout_common as HC  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))
page = {"ops": {"click_ctrl": {"n": 3, "args": {"label": {"kind": "enum", "seen": ["Delete", "Archive"], "domain": None},
                                                 "nth": {"kind": "enum", "seen": [1], "domain": None}}},
                "set_mode": {"n": 1, "args": {"mode": {"kind": "enum", "seen": ["Any"], "domain": None},
                                               "slot": {"kind": "enum", "seen": [0], "domain": None}}}}}
cat = {"pages": {"board": page}, "tokens": [], "lifecycle": []}
st = lambda op, **a: {"op": op, "args": a}
GH.configure({})
ck("nth=2(视频只有 nth=1)→ 不算违规", GH.enum_violation(st("click_ctrl", label="Delete", nth=2), page), None)
ck("label 没演示过 → 照旧违规", GH.enum_violation(st("click_ctrl", label="Rename", nth=1), page), "click_ctrl.label='Rename'")
ck("nth 参数整个没出现在视频(只有 label)也不拦", HCK.check_function({"clean_steps": [st("click_ctrl", label="Delete", nth=3)], "step_pages": ["board"]}, {"pages": {"board": {"ops": {"click_ctrl": {"n": 1, "args": {"label": page["ops"]["click_ctrl"]["args"]["label"]}}}}}, "tokens": [], "lifecycle": []}, {}, [], {}), [])
ck("功能门 check_function:nth 参数跳过不拦", HCK.check_function({"clean_steps": [st("click_ctrl", label="Delete", nth=2)], "step_pages": ["board"]}, cat, {}, [], {}), [])
ck("功能门:真取值照拦", len(HCK.check_function({"clean_steps": [st("click_ctrl", label="Rename", nth=1)], "step_pages": ["board"]}, cat, {}, [], {})), 1)
GH.configure({"heldout_positional_args": ["slot"]})
ck("tier_config.heldout_positional_args 追加 slot", GH.enum_violation(st("set_mode", mode="Any", slot=4), page), None)
ck("追加后 mode 照查", GH.enum_violation(st("set_mode", mode="Exact", slot=0), page), "set_mode.mode='Exact'")
GH.configure({})
ck("缺省只有 nth(slot 照查)", GH.enum_violation(st("set_mode", mode="Any", slot=4), page), "set_mode.slot=4")
ck("positional_args 缺省", HC.positional_args({}), {"nth"})

bad = 0
for n, ok, got, want in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
