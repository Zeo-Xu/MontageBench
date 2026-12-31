#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_untestable_split.py — Verify held-out untestable share split into evidence-backed waived vs automatic no-change."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_env  # noqa: F401
import heldout_gate as HG, acceptance as ACC
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
W = {"untestable:u1": {"reason": "临时界面格: 关面板"}, "untestable:u2": {"rule": "ui_transient"}, "untestable:u3": {"reason": "换测法无效"},
     "cell:p::x": {"reason": "别的豁免"}}
u = HG.untestable_waived(W, 37)
ck("条数只数 untestable:", u["n"], 3)
ck("临时界面单列(rule=ui_transient 或 reason 含临时界面)", u["n_ui_transient"], 2)
ck("占比 = n /(单位 + n)", u["share"], round(3 / 40.0, 3))
ck("未超 15%", u["over"], False)
ck("超 15%", HG.untestable_waived({"untestable:%d" % i: {} for i in range(3)}, 10)["over"], True)
ck("空 waiver", HG.untestable_waived({}, 0)["share"], 0.0)
L = {"n_heldout": 1, "used": {"cells_missing": [], "pages_missing": []}, "tested": {"units_tested": 1, "units_live": 1, "rate": 1.0, "pages_untested": []},
     "untestable": {"share": 0.775}, "untestable_waived": u, "no_change_share": {"share": 0.775}, "deps": {"missing": []}, "interaction": {"missing": []},
     "anchors": {"over": []}, "llm_review": {"status": {}}}
ln = HG.ledger_line(L)
ck("ledger_line 两个字段", (ln["untestable_waived_share"], ln["no_change_share"], ln["untestable_share"]), (u["share"], 0.775, 0.775))
L.pop("untestable_waived"); L.pop("no_change_share")
ln = HG.ledger_line(L)
ck("缺字段账本: no_change_share 回退 untestable.share，waived 为 None", (ln["untestable_waived_share"], ln["no_change_share"]), (None, 0.775))
txt = ACC._uw_text(u)
ck("验收另报文字含两种口径数字", ("3 条" in txt and "临时界面 2 条" in txt), True)
ck("无数据文字 n/a", ACC._uw_text(None).startswith("n/a"), True)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_untestable_split: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
