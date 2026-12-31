# -*- coding: utf-8 -*-
"""离线签收用的假执行层:按表返回每趟读值(供离线单测共用)。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
for d in ("lib", "deps"):
    p = os.path.join(T, d)
    if p not in sys.path: sys.path.insert(0, p)
sys.dont_write_bytecode = True


class FakeDriver:
    DRIVER_VERSION = "fake-1"; FIELD_READERS = {}
    @classmethod
    def driver_sig(cls, fields=None): return "ds:fake"


class FakeRunner:
    """table: {cid: {"R0": [第 1 遍, 第 2 遍, …], "R1": [...], "base_err": bool, "err": bool, "recheck": {"R0":…, "R1":…}}}
    第 i 次基线趟返回 R0[i](超出则循环;值为 callable 时每次调用取新值,模拟随机读)。"""
    def __init__(self, table, rules=None):
        self.t = table; self.n = {}; self.rules = rules or {}; self.calls = []

    def _val(self, lst, i):
        if not lst: return None
        v = lst[i % len(lst)]
        return v() if callable(v) else v

    def run(self, c, write, recheck=None):
        cid = c["cid"]; row = self.t[cid]; side = "R1" if write else "R0"
        if recheck and row.get("recheck"):
            return {"R": row["recheck"][side], "errs": [], "base_errs": []}
        k = (cid, side); i = self.n.get(k, 0); self.n[k] = i + 1; self.calls.append((cid, side))
        if write and row.get("err"): return {"R": None, "errs": [{"op": "w", "err": "boom"}], "base_errs": []}
        if not write and row.get("base_err"): return {"R": {}, "errs": [], "base_errs": [{"op": "r", "err": "no reader"}]}
        return {"R": self._val(row.get(side), i), "errs": [], "base_errs": []}

    def recheck_rules(self, c): return self.rules.get(c["cid"])
    def ctx(self, cid, fields): pass
    def take_ws(self): return None
    def driver_cls(self): return FakeDriver
