#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_effect_paths.py — 效果字段 / 投影字段的路径匹配(effect_fields 为子路径时的前缀/路径匹配)。"""
import os, sys
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import sc_common as SC
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
O = SC.path_overlap
ck("断言在父(cards),效果在子(cards/0/badges)", O("cards", "cards/0/badges"), True)
ck("断言在子(cards/0/badges/x),效果在父", O("cards/0/badges/x", "cards/0/badges"), True)
ck("下标通配(cards/1/badges ~ cards/0/badges)", O("cards/1/badges", "cards/0/badges"), True)
ck("同根不同分支不算(cards/0/title vs cards/0/badges)", O("cards/0/title", "cards/0/badges"), False)
ck("前缀字符不算(cardsX vs cards)", O("cardsX", "cards"), False)
ck("完全相同", O("clipboard", "clipboard"), True)
ck("空路径不算", O("", "cards"), False)
ck("alias 换根后匹配", SC.path_in("clipboardText", {"clipboard"}, {"clipboardText": "clipboard"}), True)
ck("alias 不相关字段不匹配", SC.path_in("doneCards/0", {"clipboard"}, {"clipboardText": "clipboard"}), False)
g = {"target": {"unit": "p::add_check_item", "conclusion": "effect", "effect_fields": ["checklists/0/progress", "checklists/0/items"]}}
ev = {"units": [{"p::add_check_item"}], "subs": [("t1", {"path": "checklists"}, 1, "p")]}
ck("cell_closed:断言根字段 + 效果子路径 → 关", SC.cell_closed(g, {}, ev)[0], True)
ev2 = {"units": [{"p::add_check_item"}], "subs": [("t1", {"path": "cards/0/title"}, 1, "p")]}
ck("cell_closed:断言落在无关字段 → 不关", SC.cell_closed(g, {}, ev2)[0], False)
ev3 = {"units": [{"p::add_check_item"}], "subs": [("t1", {"path": "checklists/2/items/0"}, 1, "p")]}
ck("cell_closed:断言更深 + 下标不同 → 关", SC.cell_closed(g, {}, ev3)[0], True)
bad = 0
for n, ok, gg, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (gg, w)))
print("test_effect_paths: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
