#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("lib",)]
sys.dont_write_bytecode = True
import display_rules as DR, mech_base as MB
R = []
def ck(n, got, want): R.append((n, got == want, got, want))


ck("同年日期", DR.date_category("Dec 3"), ("date", "mon_d"))
ck("跨年日期带年份", DR.date_category("Jan 15, 2027"), ("date", "mon_d", "year"))
ck("带年份 + 时刻", DR.date_category("Jan 15, 2027, 3:00 PM"), ("date", "mon_d", "time", "year"))
ck("区间", DR.date_category("Dec 4 - Dec 11"), ("date", "mon_d", "range"))
ck("相对日期 + 时刻", DR.date_category("Today at 3:00 PM"), ("date", "rel", "time"))
ck("ISO", DR.date_category("2025-06-03"), ("date", "iso", "year"))
ck("数字三段日期", DR.date_category("12/03/2026"), ("date", "num", "year"))
ck("分数 / 进度不是日期", (DR.date_category("1/2"), DR.date_category("2/3+5/6")), (None, None))
ck("普通文字里的年份不是日期", DR.date_category("Tax filing prep 2027"), None)
ck("卡面徽标按行切出日期", DR.date_segments("Jan 15, 2027\n1/2"), [("date", "mon_d", "year")])
ck("千分位 + 定长小数", DR.number_category("1,234.50"), ("number", "dec_pad", "sep"))
ck("货币", DR.number_category("$1,234"), ("number", "cur", "sep"))
ck("百分号", DR.number_category("45%"), ("number", "pct"))
ck("括号负数", DR.number_category("(1,200.00)"), ("number", "dec_pad", "neg_paren", "sep"))
ck("计算结果的小数 / 负号不算显示规则", (DR.number_category("62.5"), DR.number_category("-15"), DR.number_category("42")), (None, None, None))
ck("十六进制不当单位", DR.number_category("97591A"), None)
ck("带空格的单位", DR.number_category("5 kg"), ("number", "unit"))
ck("路径模板:下标 / 坐标换 *", (DR.tmpl("cards/4/dueText"), DR.tmpl("cells/2:4")), ("cards/*/dueText", "cells/*"))


def task(tid, src, asserts, n=2):
    return {"id": tid, "src": src, "clean_steps": [{"op": "x", "args": {}}] * n, "tests": [{"id": tid + "_c", "rt": "valid", "logic": asserts}]}


RUNS = {
    "S1": [[{"due": None, "arch": None, "cards": [{"dueText": None}]}, {"due": "Dec 3", "arch": ["a"], "cards": [{"dueText": "Dec 3"}]},
            {"due": "Dec 3, 3:00 PM", "arch": ["a"], "cards": [{"dueText": "Dec 3"}], "amt": "$1,200"}]],
    "S2": [[{"parts": ["x"]}, {"parts": ["y", "x"]}, {"parts": ["z", "y", "x"]}]],
    "H1": [[{}, {"due": "Jan 15, 2027"}, {"due": "Jan 15, 2027"}]],
    "H2": [[{"arch": None}, {"arch": None}, {"arch": ["c", "b"]}]],
    "H3": [[{"parts": ["x"]}, {"parts": ["x", "y"]}, {"parts": ["x", "y", "z"]}]],
    "H4": [[{}, {"due": "Dec 9"}, {"amt": "$3,400"}]],
}
ro = lambda tid: RUNS.get(tid, [])
shown = [task("S1", "showcase", []), task("S2", "showcase", [])]
H = [task("H1", "heldout", [{"path": "due", "op": "eq", "value": "Jan 15, 2027", "at": 1}, {"path": "cards/4/dueText", "op": "eq", "value": "Jan 15, 2027", "at": 1},
                               {"path": "due", "op": "ne", "value": "Jan 15, 2026", "at": 2}]),
     task("H2", "heldout", [{"path": "arch", "op": "eq", "value": ["c", "b"], "at": 2}]),
     task("H3", "heldout", [{"path": "parts", "op": "eq", "value": ["x", "y", "z"], "at": 2}]),
     task("H4", "heldout", [{"path": "due", "op": "eq", "value": "Dec 9", "at": 1}, {"path": "amt", "op": "eq", "value": "$3,400", "at": 2}]),
     task("H5", "heldout", [{"path": "arch", "op": "set_eq", "value": ["c", "b"], "at": 2}])]
RUNS["H5"] = RUNS["H2"]
r = DR.check(H, shown, ro, {})
got = sorted((x["task"], x["path"], x["kind"], x["category"]) for x in r["items"])
ck("跨年日期(两个字段)、≥2 项归档、末尾插入命中;同类已演示的(同年日期 / 货币千分位)、ne、无序比较不命中", got,
   [("H1", "cards/4/dueText", "date", "mon_d/year"), ("H1", "due", "date", "mon_d/year"), ("H2", "arch", "seq", "multi"), ("H3", "parts", "seq", "insert_tail")])
ck("H1 dueText 别的字段见过同类?(没有)", [x["seen_elsewhere"] for x in r["items"] if x["path"] == "due"], [[]])
ck("scope=root 时按根字段:cards/4/dueText 归 cards", sorted({x["field"] for x in DR.check(H[:1], shown, ro, {"heldout_display_rules": {"scope": "root"}})["items"]}), ["cards", "due"])
ck("ignore_fields 通配", DR.check(H, shown, ro, {"heldout_display_rules": {"ignore_fields": ["arch", "parts", "cards"]}})["tasks"], ["H1"])
ck("kinds 只开 seq", sorted(DR.check(H, shown, ro, {"heldout_display_rules": {"kinds": ["seq"]}})["by_kind"]), ["seq:insert_tail", "seq:multi"])
ck("enable=false", DR.check(H, shown, ro, {"heldout_display_rules": {"enable": False}})["n"], 0)
ck("值是 $GT 时取原站该步", DR.check([task("H6", "heldout", [{"path": "due", "op": "eq", "value": "$GT", "at": 1}])], shown, lambda t: RUNS["H1"] if t == "H6" else ro(t), {})["n"], 1)
ck("排除标记透传", [x["excluded_legacy"] for x in DR.check(H[:1], shown, ro, {}, gf=lambda t: True)["items"]][:1], [True])


class Old(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []; FIELD_READERS = {"x": [{"v": 1, "reader": "rd"}]}
    def rd(self): return 1
    def reset(self): self.ensure_account_prefs()


class New(Old):
    ACCOUNT_PREFS_BASELINE = {"label_names": False, "shortcuts": True}
    def __init__(self, prefs, sticky=()):
        super().__init__(); self.prefs = dict(prefs); self.sticky = set(sticky); self.sets = []
    def read_account_prefs(self): return dict(self.prefs)
    def set_account_pref(self, k, v):
        self.sets.append((k, v))
        if k not in self.sticky: self.prefs[k] = v


o = Old(); o.reset(); s0 = o.snapshot()
ck("没声明基线:reset 无动作、快照无 _env.account_prefs", (getattr(o, "_account_prefs", "x"), "_env" in s0), (None, False))
n = New({"label_names": True, "shortcuts": True}); n.reset(); s0 = n.snapshot(); s1 = n.snapshot()
ck("声明了:不一致的设回(只设 label_names)", n.sets, [("label_names", False)])
ck("第 0 步快照 _env.account_prefs 留痕", (s0["_env"]["account_prefs"]["ok"], s0["_env"]["account_prefs"]["fixed"], s0["_env"]["account_prefs"]["values"]),
   (True, ["label_names"], {"label_names": False, "shortcuts": True}))
ck("第 1 步快照不带 _env", "_env" in s1, False)
bad = New({"label_names": True, "shortcuts": True}, sticky=["label_names"])
try: bad.reset(); ck("设不回 → 抛错", False, True)
except RuntimeError: ck("设不回 → 抛错", True, True)
ck("非 strict 设不回 → 记 ok=false", New({"label_names": True}, sticky=["label_names"]).ensure_account_prefs(strict=False)["ok"], False)
ck("无基线驱动签名不受影响 / 声明了基线签名改变", (Old.driver_sig() == Old.driver_sig(), New.driver_sig() != Old.driver_sig()), (True, True))
class Half(Old):
    ACCOUNT_PREFS_BASELINE = {"a": 1}
ck("声明了但没实现读写 → warn", [c for lvl, c, _ in Half.declaration_issues() if c.startswith("account")], ["account_prefs_unimplemented"] * 2)
ck("无基线驱动 declaration_issues 不新增条目", [c for lvl, c, _ in Old.declaration_issues() if c.startswith("account")], [])
RUNS2 = {"A": [[{"_env": {"account_prefs": {"baseline": {"a": 1}, "values": {"a": 1}, "ok": True}}}]],
         "B": [[{"_env": {"account_prefs": {"baseline": {"a": 1}, "values": {"a": 2}, "ok": False}}}]], "C": [[{}]]}
pc = DR.prefs_consistency([{"id": k} for k in "ABC"], lambda t: RUNS2[t])
ck("留痕一致性:有 2 / 3 趟、缺 1、没设回 1、取值不一 1 组", (pc["with"], pc["without"], len(pc["not_ok"]), len(pc["values_differ"])), (2, 1, 1, 1))
ck("全没有留痕(无基线驱动)不算缺", DR.prefs_consistency([{"id": "C"}], lambda t: RUNS2[t])["without"], 0)

bad = 0
for nm, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", nm, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_display_rules: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
