#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys, time
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "gates"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import readkit_js as J, mech_base as MB, reveal_hook as RH
from playwright.sync_api import sync_playwright

HTML = """<html><head><style>body{margin:0;font:16px sans-serif} .row{height:40px}</style></head><body>
<h1 id=h>Calculator</h1><form><input id=a value=3><button type=button id=calc>Calculate</button></form>
<div style="height:1600px">filler</div>
<div id=res style="padding:8px;border:1px solid #888">Result: <b id=out>42</b></div>
<div style="height:300px"></div>
<div id=box style="height:200px;overflow:auto;border:1px solid red"><div style="height:900px">inner filler</div><div id=deep>DEEP 7</div><div style="height:300px"></div></div>
<div style="height:1200px"></div>
<div id=hid style="display:none">HIDDEN</div>
<div id=cov style="position:relative;height:60px;margin-top:20px"><span id=under>UNDER</span><div style="position:absolute;inset:0;background:#fff">COVER</div></div>
<div style="height:1500px"></div>
<div id=g1>G1 result</div><div id=g2 style="margin-top:120px">G2 result</div>
<div style="height:1500px"></div><div id=far>FAR</div><div style="height:800px"></div>
</body></html>"""
R = []
def ck(n, g, w): R.append((n, g == w, g, w))
def ok(n, cond, info=""): R.append((n, bool(cond), info, True))


class FakeCDP(MB.CDPMechanic):
    DRIVER_VERSION = "t1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []
    FIELD_READERS = {"out__out": [{"v": 1, "reader": "rd"}]}
    REVEAL_LOCATORS = {"out__*": "#{rest}", "deep": "#deep", "hid": "#hid", "under": "#under", "h": "#h", "g1": "#g1", "g2": "#g2", "far": "#far"}
    REVEAL_DWELL_S = 1.0; REVEAL_SETTLE_S = 0.35
    def __init__(self, pg, invert=False):
        super().__init__("x"); self.pg = pg; self.invert = invert; self.input_log = []; self.ops = []
    def _eval(self, js): return self.pg.evaluate(js)
    def _input_cmds(self, cmds):
        for c in cmds:
            self.input_log.append(c)
            if c[0] == "glideto": self.pg.mouse.move(c[1], c[2])
            elif c[0] == "wheel":
                self.pg.mouse.move(c[1], c[2]); d = -c[3] * 100.0 / 120 * (-1 if self.invert else 1); self.pg.mouse.wheel(0, d)
        time.sleep(0.05)
    def reveal_origin(self): return [0, 0]
    def reset(self): self.pg.evaluate("window.scrollTo(0,0)"); self.ops.append("reset"); self.do("noop", {})
    def do(self, op, args):
        self.ops.append(op)
        if op == "compound": self.do("noop", {}); self.do("noop", {})
        if op == "boom": raise RuntimeError("boom")
    def rd(self): return self._raw.get("out")
    def read_raw(self):
        raw = self.pg.evaluate(J.RKG_JS + "\n;(function(){var e=document.getElementById('out');var m=RKG.meta({out__out:e, h: document.getElementById('h')});return {out:e.textContent, meta:m, sy:scrollY};})()")
        self._raw = raw
        return {"out__out": raw["out"]}, {"out__out": not ("out__out" in raw["meta"]["offview"])}, {"geom": raw["meta"]["geom"], "vp": raw["meta"]["vp"], "offview": raw["meta"]["offview"]}


with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1000, "height": 600}); pg.set_content(HTML)
    pg.evaluate(J.RK_JS); pg.evaluate(J.RKG_JS); pg.evaluate(J.RKG_JS)
    q = lambda js: pg.evaluate(js)
    ck("RK.geom 挂到 RK 上", q("typeof RK.geom === 'function' && typeof RK.vp === 'function' && typeof RK.offview === 'function'"), True)
    ck("RK_JS 原样(版本 1)", q("RK.__v"), 1)
    ck("vp = [w,h,sx,sy]", q("RKG.vp()"), [1000, 600, 0, 0])
    ok("geom 是 4 个整数", q("RKG.geom(document.getElementById('out'))")[1] > 1600)
    ck("屏下结果 offview", q("RKG.offview(document.getElementById('out'))"), True)
    ck("屏上标题不是 offview", q("RKG.offview(document.getElementById('h'))"), False)
    ck("display:none 不算 offview(是隐藏不是屏外)", q("RKG.offview(document.getElementById('hid'))"), False)
    ck("reach:屏下元素滚动后能看到", q("RKG.reach(document.getElementById('out'))"), True)
    ck("reach:隐藏元素不算", q("RKG.reach(document.getElementById('hid'))"), False)
    m = q("RKG.meta({a: document.getElementById('out'), b: document.getElementById('h'), c: null})")
    ck("meta offview 列表", m["offview"], ["a"]); ck("meta geom 键", sorted(m["geom"]), ["a", "b"])
    M = FakeCDP(pg)
    r = M.reveal("out__out")
    ok("屏下结果:reveal 成功且滚过", r.get("ok") and r.get("scrolled"), r)
    ok("真实滚轮: guest input 有 wheel 命令、无 scrollTo", any(c[0] == "wheel" for c in M.input_log), M.input_log[:3])
    ok("每格 delta 是 WHEEL_DELTA 量级且往下为负", all(c[3] < 0 for c in M.input_log if c[0] == "wheel"), [c for c in M.input_log if c[0] == "wheel"])
    ck("复核:在视口内、不被遮挡", (q("RKG.check(document.getElementById('out'))")["inView"], q("RKG.check(document.getElementById('out'))")["occluded"]), (True, False))
    ok("停留 ≥1 s 记在结果里", r.get("dwell_s", 0) >= 1.0, r)
    n0 = len(M.input_log); r2 = M.reveal("out__out")
    ck("已在视口内:不滚、ok", (r2.get("ok"), r2.get("scrolled"), len(M.input_log) - n0), (True, False, 0))
    pg.evaluate("window.scrollTo(0,0)")
    r3 = M.reveal("deep")
    ok("嵌套滚动容器(容器本身在屏外):先滚容器再滚内部,成功", r3.get("ok") and r3.get("outer"), r3)
    ck("嵌套:目标在可见区", q("RKG.check(document.getElementById('deep'))")["inView"], True)
    r4 = M.reveal("hid"); ck("隐藏元素:复核失败(ok=False,不滚)", (r4.get("ok"), r4.get("scrolled")), (False, False))
    pg.evaluate("window.scrollTo(0,0)")
    r5 = M.reveal("under"); ck("被遮挡:滚到了但复核失败 occluded", (r5.get("ok"), r5.get("scrolled"), r5.get("why")), (False, True, "occluded"))
    ck("找不到定位:ok=None 不算失败", M.reveal("nolocator").get("ok"), None)
    pg.evaluate("window.scrollTo(0,0)")
    rg = M.reveal_many(["g1", "g2"])
    ck("一组(同步两条相邻结果):一起滚,两条都可见", [x.get("ok") for x in rg], [True, True])
    pg.evaluate("window.scrollTo(0,0)")
    rf = M.reveal_many(["g1", "far", "nolocator"])
    ck("一组放不下:保最后一条,前一条快照时刻不在视口(ok=False)但单独滚过去露出过(seen);没定位的 None", ([x.get("ok") for x in rf], rf[0].get("seen")), ([False, True, None], True))
    ck("一组放不下:最后滚回组的最后一条", q("RKG.check(document.getElementById('far'))")["inView"], True)
    pg.evaluate("window.scrollTo(0,0)")
    Mi = FakeCDP(pg, invert=True); r6 = Mi.reveal("out__out")
    ok("滚轮方向约定反了也能自动翻转", r6.get("ok"), r6)
    pg.evaluate("window.scrollTo(0,0)")
    s = M.snapshot()
    ck("快照带 _geom / _vp / _offview", (sorted(s["_geom"]), s["_vp"][:2], s["_offview"]), (["h", "out__out"], [1000, 600], ["out__out"]))
    ck("读值不变", s["out__out"], "42")
    ck("_nv 照旧按 step_visible(屏下 → _nv)", s["_nv"], ["out__out"])
    task = {"clean_steps": [{"op": "type"}, {"op": "compound"}, {"op": "click"}],
            "tests": [{"id": "r1", "rt": "valid", "gate": [{"path": "page", "at": 1, "op": "not_null"}],
                       "logic": [{"path": "out__out", "at": 3, "op": "eq", "value": "42"}, {"path": "clipboard", "at": 3, "op": "eq", "value": "x"}]}]}
    ck("paths_by_step:只取 logic、剪贴板不滚", RH.paths_by_step(task, {}), {3: ["out__out"]})
    st = RH.arm(M, task, {"on": True}, {})
    states, errs = M.replay_stepwise(task, only_steps=None)
    armed = RH.disarm(M)
    ck("compound 里递归 do 不计步(第 3 步才 reveal)", [i for i, x in enumerate(states) if x.get("_revealed")], [3])
    ok("第 3 步 _revealed 记成功", states[3]["_revealed"][0]["ok"] and states[3]["_revealed"][0]["path"] == "out__out", states[3].get("_revealed"))
    ck("reveal 后快照 _nv 不再有结果", states[3]["_nv"], [])
    ck("disarm 后实例方法复原", ("do" in M.__dict__, "reset" in M.__dict__), (False, False))
    sm = RH.summary([states], [armed], {"on": True, "why": "t"})
    ck("summary:生效、滚 1 次、无失败", (sm["runs"][0]["applied"], sm["runs"][0]["scrolled"], sm["runs"][0]["failed"]), (True, 1, []))
    import record_verify as RV
    sts, errs, dt = RV._run_once(M, task, [], reveal={"on": True}, tc={})
    ck("record_verify._run_once(reveal=…) 逐步回放也生效", [i for i, x in enumerate(sts) if x["snap"].get("_revealed")], [3])
    ok("_run_once 跑完留下挂钩状态", getattr(M, "_mf_reveal_last", None) and M._mf_reveal_last["calls"] == 1)
    task_err = dict(task, clean_steps=[{"op": "type"}, {"op": "compound"}, {"op": "boom"}])
    sts, errs, dt = RV._run_once(M, task_err, [], reveal={"on": True}, tc={})
    ck("该步 op 抛错:不 reveal(按 op_errors 处理)", ([i for i, x in enumerate(sts) if x["snap"].get("_revealed")], len(errs)), ([], 1))
    sts, errs, dt = RV._run_once(M, task, [], reveal={"on": False}, tc={})
    ck("开关关:不挂", [i for i, x in enumerate(sts) if x["snap"].get("_revealed")], [])
    task_nl = {"clean_steps": [{"op": "a"}], "tests": [{"id": "r", "rt": "valid", "logic": [{"path": "nolocator", "at": 1}]}]}
    sts, errs, dt = RV._run_once(M, task_nl, [], reveal={"on": True}, tc={})
    ck("驱动没给定位:快照不加 _revealed(og 与旧版同),汇总记 unsupported", ("_revealed" in sts[1]["snap"], M._mf_reveal_last.get("unsupported")), (False, 1))
    task_g = {"clean_steps": [{"op": "a"}], "tests": [{"id": "r", "rt": "valid", "logic": [{"path": "g1", "at": 1}, {"path": "g2", "at": 1}]}]}
    sts, errs, dt = RV._run_once(M, task_g, [], reveal={"on": True}, tc={})
    rv = sts[1]["snap"].get("_revealed") or []
    ck("钩子:同步两条路径走 reveal_many,时长只记一次", ([x["path"] for x in rv], [x["ok"] for x in rv], rv[1]["dt"] if len(rv) > 1 else None), (["g1", "g2"], [True, True], 0.0))
    b.close()

import tempfile, json
d = tempfile.mkdtemp(prefix="mf_reveal_")
ck("缺省:toolsite 开", RH.resolve(d, {"form": "toolsite"})["on"], True)
ck("缺省:single_webapp 开", RH.resolve(d, {"form": "single_webapp"})["on"], True)
ck("缺省:saas / native / electron 关", [RH.resolve(d, {"form": f})["on"] for f in ("saas", "native", "electron", "web_local", "tool_hub")], [False] * 5)
ck("显式开 native", RH.resolve(d, {"form": "native", "showcase": {"reveal": True}})["on"], True)
ck("显式关 toolsite", RH.resolve(d, {"form": "toolsite", "showcase": {"reveal": {"on": False}}})["on"], False)
ck("参数覆盖", RH.resolve(d, {"form": "toolsite", "showcase": {"reveal": {"dwell_s": 2}}})["dwell_s"], 2)
open(os.path.join(d, "gate_pass_3.json"), "w").write("{}")
ck("已过门3 一律关(即使显式开)", RH.resolve(d, {"form": "toolsite", "showcase": {"reveal": True}})["on"], False)
import frames_check as FC
ck("_reveal_s 只算滚过的", FC._reveal_s({"_revealed": [{"scrolled": True, "dt": 2.4}, {"scrolled": False, "dt": 0.3}]}), 2.4)
ck("_reveal_s 无记录 = 0", FC._reveal_s({}), 0)
ck("reveal_hook.reveal_seconds 同口径", RH.reveal_seconds({"_revealed": [{"scrolled": True, "dt": 2.4}]}), 2.4)

bad = sum(1 for x in R if not x[1])
for n, good, g, w in R: print("%-4s %s%s" % ("ok" if good else "FAIL", n, "" if good else "  got=%r want=%r" % (g, w)))
print("test_reveal: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
