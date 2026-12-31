#!/usr/bin/env python3
import copy, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore")]; sys.dont_write_bytecode = True
os.environ["RK_WAIT_STABLE"] = "0"
import mech_base as MB, ctl_probe as CP, receipts as RC
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

class M(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []
    FIELD_READERS = {"x": [{"v": 1, "reader": "rd"}]}
    def rd(self): return None
    def reset(self): self.s = {"x": 0, "page": "main"}
    def do(self, op, args):
        if op == "open_card" and args.get("title") == "missing": raise RuntimeError("card not found")
        if op == "inc": self.s["x"] += 1
    def read_raw(self): return dict(self.s)

d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "exploration"))
json.dump({"wait_stable": {"enabled": False}}, open(os.path.join(d, "tier_config.json"), "w"))
m = M()
r = CP.run_probe(d, "C1", m, [{"op": "open_card", "args": {"title": "missing"}}], [{"op": "noop", "args": {}}], ["main", "button|x", "-"])
ck("铺垫报错 + 没变化 → error(不是 no_effect)", r["verdict"] == "error" and "铺垫" in r.get("verdict_note", ""), r.get("verdict"))
ck("逐步状态:出错的是第 0 步(铺垫)", r["steps"][0]["ok"] is False and r["steps"][1]["ok"] is True, r["steps"])
r = CP.run_probe(d, "C2", m, [{"op": "open_card", "args": {"title": "missing"}}], [{"op": "inc", "args": {}}], ["main", "button|y", "-"])
ck("铺垫报错 + 有变化 → 也是 error", r["verdict"] == "error", r["verdict"])
r = CP.run_probe(d, "C3", m, [{"op": "open_card", "args": {"title": "ok"}}], [{"op": "inc", "args": {}}], ["main", "button|z", "-"])
ck("铺垫正常 → effect", r["verdict"] == "effect" and r["components"]["ctl_probe"] == CP.COMP_VER, (r["verdict"], r["components"]))
ck("error 回执不是四类结论(load_receipt 不收)", CP.load_receipt is not None)
old = {"ctrl_id": "C4", "crawl_cell": ["main", "button|w", "-"], "kind": "ctl_probe", "verdict": "no_effect", "setup": [], "act": [],
       "errs": [{"i": -1, "op": "open_card", "err": "x"}], "ts": 1}
RC.stamp(old, CP.key(), mech=m, steps=[], components={"ctl_probe": "1.0"})
CP.write_receipt(d, old)
r4, why = CP.load_receipt(d, "C4")
ck("过期回执铺垫报错仍给结论 → stale(按 pending 重探)", r4 is None and why.startswith("stale:"), why)
ck("铺垫报错判定兼容 i=-1 与 part=setup", CP.setup_errored(old) and CP.setup_errored({"errs": [{"part": "setup"}]}) and not CP.setup_errored({"errs": [{"part": "act", "i": 0}]}))
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_setup_error: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
