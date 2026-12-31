#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "gates")]; sys.dont_write_bytecode = True
import error_page as EP
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

d = EP.detect
ck("HTTP 404 → 错误页", d({"status": 404, "title": "ExampleTools"}) and "status 404" in d({"status": 404})["why"])
ck("HTTP 200 + 正常标题 → 不是", d({"status": 200, "title": "Percentage Calculator", "h1": "Percentage Calculator"}) is None)
ck("标题 Page Not Found → 是", d({"title": "Page Not Found - ExampleTools.test"}))
ck("标题 404 → 是", d({"title": "404 | ExampleTools"}))
ck("h1 找不到页面 → 是", d({"title": "某站", "h1": "抱歉,找不到页面"}))
ck("标题 页面不存在 → 是", d({"title": "页面不存在"}))
ck("工具标题含数字 4040 / 404.5 不误判", d({"title": "4040 to hex converter"}) is None and d({"title": "Convert 404.5 cm"}) is None)
ck("HTTP Status Codes 说明页标题不误判", d({"title": "HTTP Status Codes - ExampleTools.test"}) is None)
ck("短正文 page not found → 是", d({"title": "ExampleTools", "text": "Search ... Page not found. Try the search box."}))
long_body = "Error codes reference. " * 200 + " 404 Not Found means the page not found."
ck("长正文(>3000 字)里出现 not found 不算(工具内容本身)", d({"title": "HTTP Errors", "text": long_body}) is None)
ck("text_len 给全文长度时按全文判", d({"title": "x", "text": "page not found", "text_len": 50000}) is None)
ck("allow_pages 放过", d({"title": "404"}, page="web/404-tester") and d({"title": "404"}, dict(EP.DEFAULTS, allow_pages=["web/404-tester"]), page="web/404-tester") is None)
ck("extra_re 追加特征", d({"title": "Oops, nothing here"}, dict(EP.DEFAULTS, extra_re=[r"nothing here"])))
ck("enabled=false 关掉", d({"status": 500}, dict(EP.DEFAULTS, enabled=False)) is None)
ck("status_min 可调(410 起算)", d({"status": 404}, dict(EP.DEFAULTS, status_min=410)) is None)
tmp = tempfile.mkdtemp()
json.dump({"form": "toolsite", "error_page": {"extra_re": "gone fishing", "status_min": 500}}, open(os.path.join(tmp, "tier_config.json"), "w"))
c = EP.cfg(tmp)
ck("tier_config.error_page 逐键覆盖", c["status_min"] == 500 and c["extra_re"] == "gone fishing" and c["title_re"] == EP.DEFAULTS["title_re"]
   and d({"title": "Gone Fishing"}, c))

from engine.backend_cdp import CDPBackend, PAGE_JS
seen = []
b = CDPBackend(lambda js: (seen.append(js), {"status": 404, "title": "Not Found", "h1": None, "text": "x", "text_len": 1})[1], lambda c: None)
ck("CDPBackend.page_info 走 PAGE_JS(Navigation Timing responseStatus + 标题 / h1 / 正文)", b.page_info()["status"] == 404 and seen == [PAGE_JS] and "responseStatus" in PAGE_JS)
b2 = CDPBackend(lambda js: (_ for _ in ()).throw(RuntimeError("cdp down")), lambda c: None)
ck("page_info 取不到 → {}", b2.page_info() == {})

from engine.backend_sim import SimBackend
from engine.engine import Engine


class DirSim(SimBackend):
    broken = True; via_fine = False
    def goto(self, view): self.view = view
    def page_info(self):
        if self.via_fine: return {}
        return {"status": 404 if (self.broken and self.view.endswith("~")) else 200, "title": "ExampleTools"}
    def fine(self):
        m = SimBackend.fine(self)
        if self.via_fine: m["_title"] = "Page not found" if (self.broken and self.view.endswith("~")) else "Charge converter"
        return m


out = os.path.join(tmp, "exploration"); prof = {"vocab": {}}
sim = DirSim(); eng = Engine(sim, prof, out, budget=30, settle_ms=0)
m = eng.run_cell("convert~charge~", "E3", "P0", seed=0)
jl = os.path.join(out, "runs", "convert~charge~__E3_P0.jsonl")
ck("404 目录页:meta 标 error_page、inventory 空、收敛、不交互", m.get("error_page") and "status 404" in m["error_page"]["why"] and m["inventory"] == {}
   and m["converged"] and os.path.getsize(jl) == 0 and m["rounds"][-1]["error_page"], m.get("error_page"))
m_ok = eng.run_cell("convert~charge", "E3", "P0", seed=0)
ck("正常页照常爬", not m_ok.get("error_page") and m_ok["inventory"] and m_ok["rounds"][-1]["n_actions"] > 0)
sim.broken = False
m2 = eng.run_cell("convert~charge~", "E3", "P0", seed=1, prev_inventory={})
ck("驱动修好后重爬:撤销 error_page、正常产出", "error_page" not in m2 and m2["inventory"] and m2["rounds"][-1]["n_actions"] > 0, list(m2))
sim2 = DirSim(); sim2.via_fine = True
eng2 = Engine(sim2, prof, out, budget=30, settle_ms=0, error_cfg=EP.cfg(tmp))
m3 = eng2.run_cell("convert~color~", "E7", "P0", seed=0)
ck("backend 没有 page_info → 退回 fine()._title 判", m3.get("error_page") and "title" in m3["error_page"]["why"][0] and m3["inventory"] == {}, m3.get("error_page"))

import derive_cells as DC
rd = os.path.join(tmp, "runs2"); os.makedirs(rd)
def meta(cell, inv, ep=None):
    x = {"cell": cell, "rounds": [{"seed": 0, "inv_norm_keys": sorted(inv)}], "inventory": {k: {} for k in inv}, "converged": True}
    if ep: x["error_page"] = ep
    json.dump(x, open(os.path.join(rd, cell + ".meta.json"), "w")); open(os.path.join(rd, cell + ".jsonl"), "w").close()
meta("convert~number~__E3_P0", ["input|search-box|input"], {"why": ["status 404"], "url": "/convert/number"})
meta("convert~number~__E7_P0", ["input|search-box|input"])
meta("convert~power~__E3_P0", ["input|mw|input", "button|convert|button"])
Dd = DC.load_runs(rd)
ck("derive load_runs:错误页整页跳过", sorted(c.page for c in Dd.cells) == ["convert/power/"] and list(Dd.error_pages) == ["convert/number/"]
   and len(Dd.error_pages["convert/number/"]["cells"]) == 1, ([c.page for c in Dd.cells], Dd.error_pages))
Rr = DC.derive(rd, data=Dd)
ck("推导结果不含错误页的格,cells_doc 记 error_pages", not any(str(c[0]).startswith("convert/number") for c in Rr.cells) and "convert/number/" in DC.cells_doc(Rr)["error_pages"])

import precrawl_scope as PS
cen = {"convert/power/": {"url": "https://x/convert/power/", "title": "Power converter", "units": ["input|mw"]},
       "convert/number": {"url": "https://x/convert/number", "title": "Page Not Found", "units": ["input|search-box"]},
       "web/http-status-codes": {"url": "https://x/web/http-status-codes", "title": "HTTP Status Codes", "units": []}}
ok, err = PS.split_error_pages(cen, tmp)
ck("摸底:404 页剔出、正常页 / 状态码说明页保留", sorted(ok) == ["convert/power/", "web/http-status-codes"] and list(err) == ["convert/number"] and err["convert/number"]["url"])

import explore_gate1 as G1
app = os.path.join(tmp, "app"); os.makedirs(os.path.join(app, "exploration", "runs"))
for f in ("convert~number~__E3_P0.meta.json", "convert~power~__E3_P0.meta.json"): shutil.copy(os.path.join(rd, f), os.path.join(app, "exploration", "runs", f))
json.dump({"in_pages": ["convert~number~", "convert~power~"], "out_pages": [], "error_pages": err}, open(os.path.join(app, "exploration", "precrawl_scope.json"), "w"))
info, warns = {}, []
G1.check_error_pages(app, info, warns)
ck("门1:爬取错误页 1(范围内 1)+ 摸底错误页 1,只告警", info["error_pages"]["crawl"] == 1 and info["error_pages"]["in_scope"] == 1 and info["error_pages"]["census"] == 1
   and len(warns) == 2 and "convert/number/" in warns[0], (info["error_pages"], warns))
info2, warns2 = {}, []
G1.check_error_pages(tempfile.mkdtemp(), info2, warns2)
ck("没有错误页 → 不告警", warns2 == [] and info2["error_pages"]["crawl"] == 0)
src = open(os.path.join(T, "gates", "explore_gate1.py"), encoding="utf-8").read()
ck("门1 主流程接上且不进 fails", "check_error_pages(app, info, warns)" in src and "fails.append(\"错误页" not in src)

shutil.rmtree(tmp, ignore_errors=True)
n = sum(1 for _, ok_, _ in R if ok_)
for name, ok_, inf in R: print(("PASS " if ok_ else "FAIL ") + name + ("" if ok_ else "  " + str(inf)[:400]))
print("%d/%d" % (n, len(R))); sys.exit(0 if n == len(R) else 1)
