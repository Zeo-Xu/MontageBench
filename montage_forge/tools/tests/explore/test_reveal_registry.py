#!/usr/bin/env python3
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore")]; sys.dont_write_bytecode = True
os.environ["RK_WAIT_STABLE"] = "0"
import mech_base as MB, reveal as RV, ctl_probe as CP
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

class Calc(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []
    FIELD_READERS = {"out": [{"v": 1, "reader": "rd"}]}
    def rd(self): return None
    def reset(self): self.s = {"phase": "single", "pf": "", "out": "", "rows": 1}
    def do(self, op, args):
        if op == "select" and args["id"] == "phase": self.s["phase"] = args["value"]
        elif op == "click" and args["id"] == "addrow": self.s["rows"] += 1
        elif op == "set":
            if args["id"] == "pf" and self.s["phase"] != "three": raise RuntimeError("locate failed: pf")
            self.s[args["id"]] = args["value"]; self.s["out"] = "P=%s" % args["value"]
    def is_visible(self, ident): return ident != "pf" or self.s["phase"] == "three"
    def reveal_candidates(self):
        return [{"op": "click", "args": {"id": "addrow"}}] + [{"op": "select", "args": {"id": "phase", "value": v}} for v in ("single", "two", "three")]
    def read_raw(self): return {"phase": self.s["phase"], "pf": self.s["pf"], "out": self.s["out"]}

m = Calc(); m.reset()
setup, tele = RV.find_setup(m, "pf")
ck("reveal 找到单步铺垫(选 three)", setup == [{"op": "select", "args": {"id": "phase", "value": "three"}}], (setup, tele))
ck("本来就可见 → []", RV.find_setup(m, "out")[0] == [])
class NoHook(MB.Mechanic): pass
ck("驱动没钩子 → None", RV.find_setup(NoHook(), "x")[0] is None)

d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "exploration"))
json.dump({"wait_stable": {"enabled": False}}, open(os.path.join(d, "tier_config.json"), "w"))
act = [{"op": "set", "args": {"id": "pf", "value": "0.9"}}]
r0 = CP.run_probe(d, "Cx", m, [], act, ["main", "input|pf", "-"])
ck("不开 reveal:定位失败 → error", r0["verdict"] == "error", r0["verdict"])
r1 = CP.run_probe(d, "Cx", m, [], act, ["main", "input|pf", "-"], reveal=True)
ck("开 reveal:带铺垫重探 → effect,回执记 reveal_setup 且签名有效", r1["verdict"] == "effect" and r1.get("reveal_setup") and CP.RC.verify(r1, CP.key(), registry=CP.REGISTRY)[0],
   (r1["verdict"], r1.get("reveal_setup")))

os.environ["ENDPOINT"] = "http://127.0.0.1:19101"
reg = MB.ObjectRegistry(d); reg.put("list:Probe A", {"loc": "x"}); reg.put("note:N1")
code = "import sys,json;sys.path.insert(0,%r);import os;os.environ['ENDPOINT']='http://127.0.0.1:19101';import mech_base as MB;r=MB.ObjectRegistry(%r);print(json.dumps(r.items('list:')));r.drop('list:Probe A')" % (os.path.join(T, "lib"), d)
out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip()
ck("新进程读到上一进程的登记", json.loads(out) == [["list:Probe A", {"loc": "x"}]], out)
reg2 = MB.ObjectRegistry(d)
ck("新进程 drop 后落盘", reg2.get("list:Probe A") is None and reg2.get("note:N1") is True and os.path.exists(os.path.join(d, "logs", "obj_state", "19101.json")))
ck("不同端点各一个文件", MB.ObjectRegistry(d, endpoint="http://127.0.0.1:19102").items() == [])
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_reveal_registry: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
