#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import datetime as dt, os, sys
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import rules_content as RC  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

class Ctx:
    def __init__(self, runs, tc=None): self.tc = tc or {}; self._r = runs; self.app = "/nonexistent"
    def runs(self, t): return self._r
    def state_at(self, t, at): S = self._r[0]; return S[max(0, min(int(at), len(S) - 1))]

def ts_utc(h, m, day=3): return dt.datetime(2025, 6, day, h, m, tzinfo=dt.timezone.utc).timestamp()
def runs_at(*tss, val="Due Nov 5, 3:00 PM"):
    return [[{"_t": x - 5}, {"_t": x, "dueText": val}] for x in tss]
TASK = {"id": "AB01", "clean_steps": [{"op": "set_due", "args": {"date": "Nov 5"}}]}
A = {"kind": "value", "path": "dueText", "op": "eq", "value": "Due Nov 5, 3:00 PM", "at": 1}

c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 3)))
ck("① '3:00 PM' 在 UTC 03:01 签收:不再判 time(AM/PM 按 24 小时比)", "time" in RC.env_bound_kinds(c, TASK, A), False)
a2 = dict(A, value="Due Nov 5, 3:00 AM")
c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 3), val="Due Nov 5, 3:00 AM"))
ck("① '3:00 AM' 在 UTC 03:01 且两趟相近:仍判 time(真巧合 / 真绑定分不开,照旧)", "time" in RC.env_bound_kinds(c, TASK, a2), True)
c = Ctx(runs_at(ts_utc(15, 1), ts_utc(15, 2)))
ck("① '3:00 PM' 在 UTC 15:01:判 time(真对上)", "time" in RC.env_bound_kinds(c, TASK, A), True)
c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 30), val="Due Nov 5, 3:00 AM"))
ck("② '3:00 AM' 两趟值相同、录制时刻差 29 分钟 → 不随时钟走,不判", "time" in RC.env_bound_kinds(c, TASK, a2), False)
c = Ctx([[{"_t": ts_utc(3, 0)}, {"_t": ts_utc(3, 1), "dueText": "Edited 03:01"}], [{"_t": ts_utc(3, 20)}, {"_t": ts_utc(3, 21), "dueText": "Edited 03:21"}]])
a3 = dict(A, path="dueText", value="Edited 03:01")
ck("② 真环境绑定(值随录制时刻变):照旧判 time", "time" in RC.env_bound_kinds(c, TASK, a3), True)
c = Ctx(runs_at(ts_utc(3, 1), val="Due Nov 5, 3:00 AM"))
ck("② 只有一趟:按标准规则('3:00 AM' 判)", "time" in RC.env_bound_kinds(c, TASK, a2), True)
c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 3), val="3:00 p.m."))
ck("① 'p.m.' 写法也认", "time" in RC.env_bound_kinds(c, TASK, dict(A, value="3:00 p.m.")), False)
c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 3), val="at 3:00pm"))
ck("① '3:00pm' 无空格也认", "time" in RC.env_bound_kinds(c, TASK, dict(A, value="at 3:00pm")), False)
c = Ctx(runs_at(ts_utc(3, 1), ts_utc(3, 3), val="3:00 PST"))
ck("① 'PST' 不是 PM(照旧判)", "time" in RC.env_bound_kinds(c, TASK, dict(A, value="3:00 PST")), True)
ck("_meridiem 单元", [RC._meridiem(s, RC.HHMM_RE.search(s)) for s in ("3:00 PM", "3:00", "11:59 am", "3:00 Pmx")], ["pm", None, "am", None])

bad = 0
for n, ok, got, want in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
