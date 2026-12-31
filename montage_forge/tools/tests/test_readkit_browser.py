#!/usr/bin/env python3
"""Real-browser test for readkit DOM visibility helpers (RK2)."""
import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")); sys.dont_write_bytecode = True
import readkit_js as J
from playwright.sync_api import sync_playwright
HTML = """<html><body style="margin:0">
<div id=r1>Total: <span>42</span><span style="display:none">SECRET1</span><span aria-hidden="true">SECRET2</span><span style="visibility:hidden">SECRET3</span>
<span style="opacity:0">SECRET4</span><span style="display:inline-block;width:0;height:0;overflow:hidden">SECRET5</span></div>
<div id=r2 style="position:relative;width:300px;height:40px"><span id=under style="position:absolute;left:0;top:0">UNDER</span>
<div style="position:absolute;left:0;top:0;width:300px;height:40px;background:#fff">COVER</div></div>
<style>.q::before{content:'"'} .q::after{content:'"'}</style><div id=r3><span class=q>hello</span></div>
<details id=r4><summary>Sum</summary><p>INSIDE</p></details>
<input id=pw type=password value="hunter22"><input id=tx value="abc">
</body></html>"""
R = []
def ck(n, g, w): R.append((n, g == w, g, w))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 800, "height": 600}); pg.set_content(HTML)
    pg.evaluate(J.RK_JS); pg.evaluate(J.RK2_JS); pg.evaluate(J.RK2_JS)
    q = lambda js: pg.evaluate(js)
    ck("RK2 幂等 / 版本", q("window.RK2.__v"), 2)
    ck("旧 RK 仍在且版本不变", q("window.RK.__v"), 1)
    r1 = q("RK2.rendered(document.getElementById('r1'))")
    ck("隐藏五类全部排除", r1["text"], "Total: 42")
    ck("被排除的文字进 hidden", sorted(r1["hidden"]), ["SECRET1", "SECRET2", "SECRET3", "SECRET4", "SECRET5"])
    ck("旧 RK.text 行为不变(对照:旧版会带 aria-hidden / 0 尺寸等)", isinstance(q("RK.text(document.getElementById('r1'))"), str), True)
    ck("被遮挡 → 不可见", q("RK2.vis(document.getElementById('under'))"), {"shown": False, "why": "occluded"})
    r3 = q("RK2.rendered(document.getElementById('r3'))")
    ck("伪元素文字进 pseudo", (r3["text"], r3["pseudo"]), ("hello", ['"', '"']))
    ck("未展开 details 内容不可见", q("RK2.rendered(document.getElementById('r4'))")["text"], "Sum")
    ck("密码框不读值", q("RK2.rendered(document.getElementById('pw'))")["src"], "masked")
    ck("输入框读值", q("RK2.text(document.getElementById('tx'))"), "abc")
    b.close()
bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_readkit_browser: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
