#!/usr/bin/env python3
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(T, "lib"), os.path.join(T, "deps"), os.path.join(T, "explore")]
from fake import FakeRunner
import sign as SG, mech_base as MB
os.environ["RK_WAIT_STABLE"] = "0"
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


class RevealRunner(FakeRunner):
    def __init__(self, table, reveal_map):
        super().__init__(table); self.rm = reveal_map; self.setups = {}
    def reveal(self, c):
        r = self.rm.get(c["cid"])
        return (r, {"tries": 1}) if r is not None else (None, {"why": self.rm.get("_why", "not_found")})
    def run(self, c, write, recheck=None):
        self.setups[c["cid"]] = list(c.get("setup_steps") or [])
        return super().run(c, write, recheck)


A = lambda: {"out": 1}; B = lambda: {"out": 2}
cands = {"K1": {"cid": "K1", "writer": "*::click:g26", "reader_view": "cc", "proj_fields": ["out"], "setup_steps": [{"op": "open", "args": {"page": "cc"}}],
                "write_steps": [{"op": "click", "args": {"id": "g26"}}], "needs_reveal": {"ident": "g26"}},
         "K2": {"cid": "K2", "writer": "*::click:g26", "reader_view": "dd", "proj_fields": ["out"], "setup_steps": [{"op": "open", "args": {"page": "dd"}}],
                "write_steps": [{"op": "click", "args": {"id": "g26"}}], "needs_reveal": {"ident": "g26"}}}
table = {"K1": {"R0": [{"out": 1}], "R1": [{"out": 2}]}, "K2": {"R0": [{"out": 1}], "R1": [{"out": 1}]}}
r = RevealRunner(table, {"K1": [{"op": "click", "args": {"id": "add_counter"}}]})
S = SG.Signer(r)
v = S.sign_all({"EC1": {"members": ["K1"], "order": ["K1"]}, "EC2": {"members": ["K2"], "order": ["K2"]}}, cands)
ck("找到铺垫 → 带铺垫签(铺垫末尾加 reveal 那一步),签出 dep", v["candidates"]["K1"]["verdict"] == "dep" and r.setups["K1"][-1] == {"op": "click", "args": {"id": "add_counter"}}
   and S.receipts["K1"].get("reveal_setup"), (v["candidates"]["K1"], r.setups.get("K1")))
ck("找不到 → absent,类判 absent(不算 no_dep、不进依赖)", v["candidates"]["K2"]["verdict"] == "absent" and v["classes"]["EC2"]["verdict"] == "absent", v["classes"]["EC2"])
cands3 = dict(cands); cands3["K3"] = dict(cands["K1"], cid="K3", reader_view="ee")
table3 = dict(table, K3={"R0": [{"out": 1}], "R1": [{"out": 1}]})
r3 = RevealRunner(table3, {"K3": []})
v3 = SG.Signer(r3).sign_all({"EC": {"members": ["K2", "K3"], "order": ["K2", "K3"]}}, cands3)
ck("代表 absent → 继续签下一个成员(本来就可见,铺垫为空)", v3["candidates"]["K3"]["verdict"] == "no_dep" and v3["classes"]["EC"]["verdict"] == "no_dep", v3["classes"]["EC"])
r4 = RevealRunner(table, {"_why": "driver_hooks_empty"})
S4 = SG.Signer(r4); v4 = S4.sign_all({"EC1": {"members": ["K1"], "order": ["K1"]}}, cands)
ck("驱动没实现钩子 → 告警 + absent(退回 star_pages / 测不了)", v4["candidates"]["K1"]["verdict"] == "absent" and v4["_meta"]["warnings"], v4["_meta"]["warnings"])
ck("普通候选不受影响", SG.Signer(FakeRunner({"K9": {"R0": [{"out": 1}], "R1": [{"out": 2}]}})).sign_all({"E": {"members": ["K9"], "order": ["K9"]}},
   {"K9": {"cid": "K9", "writer": "p::x", "reader_view": "p", "proj_fields": ["out"]}})["candidates"]["K9"]["verdict"] == "dep")

class M(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []; FIELD_READERS = {"out": [{"v": 1, "reader": "rd"}]}
    def rd(self): return None
    def reset(self): self.n = 1
    def do(self, op, args):
        if op == "click" and args.get("id") == "add_counter": self.n += 1
    def read_raw(self): return {"out": self.n}
    def is_visible(self, ident): return ident != "g26" or self.n >= 2
    def reveal_candidates(self): return [{"op": "click", "args": {"id": "noop"}}, {"op": "click", "args": {"id": "add_counter"}}]
class Empty(M):
    def is_visible(self, ident): return None
    def reveal_candidates(self): return []
mr = SG.MechRunner(M())
found, tele = mr.reveal(cands["K1"])
ck("MechRunner.reveal 用驱动钩子找到铺垫", found == [{"op": "click", "args": {"id": "add_counter"}}], (found, tele))
found2, tele2 = SG.MechRunner(Empty()).reveal(cands["K1"])
ck("模板缺省空实现 → driver_hooks_empty", found2 is None and tele2.get("why") == "driver_hooks_empty", tele2)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_sign_reveal: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
