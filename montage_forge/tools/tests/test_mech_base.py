#!/usr/bin/env python3
"""lib/mech_base:模板方法每步带 _nv、声明检查、按步读检查点、driver_sig 按读法版本、read_stable.wrap 兼容。python3 test_mech_base.py"""
import os, sys, tempfile, json
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "lib")); sys.dont_write_bytecode = True
import mech_base as MB, read_stable as RS
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

class Fake(MB.Mechanic):
    DRIVER_VERSION = "1"
    VIS_MAP = {"history*": {"page": "history"}}
    OP_CONTROLS = {"inc": {"control": "button|inc", "page": "main"}, "go": {"control": "menu|history", "page": "*"}}
    FIELD_READERS = {"count": [{"v": 1, "reader": "rd_count_v1"}], "history": [{"v": 1, "reader": "rd_hist_v1"}], "page": [{"v": 1, "reader": "rd_page_v1"}]}
    TIMED_WRITERS = [{"op": "copy", "delay_s": 5, "fields": ["clipboard"]}]
    def reset(self): self.n = 0; self.pg = "main"
    def do(self, op, args):
        if op == "inc": self.n += int(args.get("k", 1))
        elif op == "go": self.pg = args["page"]
        elif op == "boom": raise RuntimeError("x")
    def rd_count_v1(self): return self.n
    def rd_hist_v1(self): return [self.n]
    def rd_page_v1(self): return self.pg

m = Fake(); m.reset()
s = m.snapshot()
ck("每步都有 _nv(全可见步写 [] 之外的不可见字段)", s.get("_nv") == ["history"], s)
m.do("go", {"page": "history"}); s = m.snapshot()
ck("可见时 _nv = []", s.get("_nv") == [], s)
ck("声明完整 → 无问题", Fake.declaration_issues() == [], Fake.declaration_issues())

class NoVis(Fake): VIS_MAP = None
ck("缺 VIS_MAP → block", any(c == "missing_vis_map" and lv == "block" for lv, c, _ in NoVis.declaration_issues()))
try: NoVis().snapshot(); ck("缺 VIS_MAP 快照报错", False)
except RuntimeError: ck("缺 VIS_MAP 快照报错", True)
class Over(Fake):
    def snapshot(self): return {}
ck("覆盖 snapshot → block", any(c == "snapshot_overridden" for _, c, _ in Over.declaration_issues()))
class Bad(Fake): FIELD_READERS = {"count": [{"v": 1, "reader": "nope"}, {"v": 1, "reader": "rd_count_v1"}]}
codes = {c for _, c, _ in Bad.declaration_issues()}
ck("读法不存在 / 版本重复 → block", {"reader_missing", "dup_reader_version"} <= codes, codes)

class AllVis(Fake): VIS_MAP = MB.ALL_VISIBLE
a = AllVis(); a.reset(); ck("ALL_VISIBLE → _nv = []", a.snapshot()["_nv"] == [])

task = {"clean_steps": [{"op": "inc"}, {"op": "boom"}, {"op": "inc", "args": {"k": 2}}, {"op": "go", "args": {"page": "history"}}],
        "tests": [{"gate": [{"path": "count", "at": 1}]}, {"logic": [{"path": "count", "at": 3}]}, {"assert": []}]}
ck("checkpoint_steps", Fake.checkpoint_steps(task) == {1, 3, 4}, Fake.checkpoint_steps(task))
light = []
class L(Fake):
    def snapshot_light(self): light.append(self._step); return self.snapshot()
l = L(); st, errs = l.replay_stepwise(task)
ck("每步一个快照 + 初态", len(st) == 5 and all("_nv" in x and x["_step"] == i for i, x in enumerate(st)))
ck("失败步记 op_errors 仍快照", errs and errs[0]["i"] == 1 and st[2]["count"] == 1, errs)
ck("非检查点步走 snapshot_light", len(light) == 1, light)
cp = Fake.read_checkpoints(st, task)
ck("按步读检查点(不只末态)", [(k, at, x["count"]) for k, at, x in cp] == [(0, 1, 1), (1, 3, 3), (2, 4, 3)], [(k, at, x and x["count"]) for k, at, x in cp])

sig0 = Fake.driver_sig(); sigc = Fake.driver_sig(fields=["count"])
class F2(Fake):
    FIELD_READERS = dict(Fake.FIELD_READERS, history=[{"v": 1, "reader": "rd_hist_v1"}, {"v": 2, "reader": "rd_hist_v2"}])
    def rd_hist_v2(self): return []
ck("加 history 读法 v2:全量签名变", F2.driver_sig() != sig0)
ck("加 history 读法 v2:只读 count 的回执签名不变", F2.driver_sig(fields=["count"]) == sigc)
f2 = F2(); f2.reset(); ck("缺省取最新版本", f2.snapshot()["history"] == [])
f2.pin_readers({"history": 1}); ck("钉版本读", f2.snapshot()["history"] == [0] and f2.field_reads(["history"]) == {"history": 1})
ck("timed_writers", Fake.timed_writers() == [{"op": "copy", "delay_s": 5, "fields": ["clipboard"]}])
ck("reader_sources", set(Fake.reader_sources()) == {"count", "history", "page"})

d = tempfile.mkdtemp(); json.dump({"wait_stable": {"cap_s": 1, "min_span_s": 0.05, "poll_s": 0.02}}, open(os.path.join(d, "tier_config.json"), "w"))
w = Fake(); w.reset(); RS.wrap(w, d, tool="test"); s = w.snapshot()
ck("read_stable.wrap 包模板方法后仍带 _nv", "_nv" in s and w._ws is not None, s)

class U(MB.UIAMechanic, Fake): pass
vis, why = U.uia_step_visible({"a": {"rect": (0, 0, 10, 10)}, "b": None, "c": {"rect": (0, 0, 0, 5)}}, (0, 0, 100, 100))
ck("uia_step_visible", vis == {"a": True, "b": False, "c": False} and why == {"b": "missing", "c": "zero-size"}, (vis, why))
bad = [x for x in R if not x[1]]
for n, ok, info in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("test_mech_base: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
