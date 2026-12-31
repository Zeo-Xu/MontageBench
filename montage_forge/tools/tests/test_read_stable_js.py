#!/usr/bin/env python3
import os, sys, json, time, threading, http.server, socketserver
GATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
sys.path.insert(0, GATES)
import readkit_js as RKJ
from playwright.sync_api import sync_playwright
PAGE = b"""<!doctype html><html><body><div id=res>idle</div><div id=sp class=spinner style="display:none;width:20px;height:20px">.</div>
<span id=st></span><div id=deco class="spinner keep" style="width:10px;height:10px"></div></body></html>"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/slow"):
            time.sleep(float(self.path.split("=")[1].split("&")[0]))
        self.send_response(200); self.send_header("Content-Type", "text/html" if self.path == "/" else "application/json"); self.end_headers()
        self.wfile.write(PAGE if self.path == "/" else b"{}")
class S(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
srv = S(("127.0.0.1", 0), H); port = srv.server_address[1]; threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = fail = 0
def check(n, c, i=""):
    global ok, fail
    if c: ok += 1
    else: fail += 1; print("FAIL", n, i)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto("http://127.0.0.1:%d/" % port); time.sleep(0.8)
    P = lambda o=None: pg.evaluate(RKJ.rkw_probe_js(dict({"busy_ignore_sel": ".keep"}, **(o or {}))))
    r = P(); check("fresh_install_not_idle", r["net_idle_ms"] < 500, r)
    time.sleep(0.7); r = P(); check("idle", r["busy"] is None and r["inflight"] == 0 and r["net_idle_ms"] >= 500, r)
    r0 = P({"busy_ignore_sel": ""}); check("deco_spinner_seen_without_ignore", (r0["busy"] or "").startswith("sel:"), r0)
    pg.evaluate("(function(){fetch('/slow?t=1.5');return 1})()"); time.sleep(0.2); r = P(); check("inflight_fetch", r["inflight"] == 1 and r["net_idle_ms"] < 500, r)
    time.sleep(1.6); r = P(); check("fetch_done_recent", r["inflight"] == 0 and r["net_idle_ms"] < 500, r)
    time.sleep(0.6); r = P(); check("fetch_done_idle", r["net_idle_ms"] >= 500, r)
    pg.evaluate("(function(){var x=new XMLHttpRequest();x.open('GET','/slow?t=1');x.send();})()"); time.sleep(0.2); r = P(); check("inflight_xhr", r["inflight"] == 1, r)
    time.sleep(1.2)
    pg.evaluate("(function(){fetch('/slow?t=7');return 1})()"); time.sleep(5.5); r = P(); check("longpoll_exempt", r["inflight"] == 0, r)
    time.sleep(2)
    pg.evaluate("(function(){fetch('/slow?t=1&collect=1');return 1})()"); time.sleep(0.1)
    r = P({"net_ignore_re": "zzz"}); check("not_ignored_yet", r["inflight"] == 1, r)
    pg.evaluate("(function(){fetch('/slow?t=1&beacon=1');return 1})()"); time.sleep(0.1); r = P(); check("ignore_builtin", r["inflight"] == 1, r)
    time.sleep(2.5)
    pg.evaluate("document.getElementById('sp').style.display='block'"); r = P(); check("busy_sel", (r["busy"] or "").startswith("sel:div#sp"), r)
    pg.evaluate("document.getElementById('sp').style.display='none';document.getElementById('res').textContent='Processing...'"); r = P(); check("busy_text", r["busy"] == "text:Processing...", r)
    pg.evaluate("document.getElementById('res').textContent='Substitution'; document.getElementById('st').textContent='Saving…'"); r = P(); check("saving", r["saving"] and r["saved"] is False and r["busy"] == "text:Saving…", r)
    pg.evaluate("document.getElementById('st').textContent='All changes saved'"); r = P(); check("saved", r["saved"] is True and not r["saving"] and r["busy"] is None, r)
    pg.evaluate("document.getElementById('st').textContent=''"); r = P(); check("no_label", r["saved"] is None, r)
    pg.evaluate("document.getElementById('res').innerHTML='<span aria-hidden=true>Loading...</span>'"); r = P(); check("hidden_text_not_busy", r["busy"] is None, r)
    pg.evaluate("document.getElementById('res').innerHTML='Loading results for your query now'"); r = P(); check("long_text_not_busy", r["busy"] is None, r)
    r = P({"busy": False}); check("busy_off", r["busy"] is None)
    pg.evaluate(RKJ.RKW_JS); pg.evaluate(RKJ.RKW_JS); f = pg.evaluate("String(window.fetch.__rkw)"); check("idempotent", f == "1", f)
    pg.reload(); time.sleep(0.3); r = P(); check("after_reload", "net_idle_ms" in r and r["net_idle_ms"] < 500, r)
    S = lambda o=None: pg.evaluate(RKJ.rkw_settle_js(dict({"busy_ignore_sel": ".keep"}, **(o or {}))))
    time.sleep(1); r = S(); check("settle_idle", r["stable"] and 900 <= r["waited_ms"] <= 1700 and r["changed"] == 0, r)
    pg.evaluate("(function(){setTimeout(function(){document.getElementById('res').textContent='done 42'},600);return 1})()"); r = S(); check("settle_change", r["stable"] and r["changed"] >= 1 and r["waited_ms"] >= 1500 and r["quiet0_ms"] > 0, r)
    pg.evaluate("(function(){fetch('/slow?t=1.5');return 1})()"); r = S(); check("settle_net", r["stable"] and r["waited_ms"] >= 1900 and r["blocks_n"] >= 1, r)
    pg.evaluate("(function(){var i=0;window.__tk=setInterval(function(){document.getElementById('res').textContent='tick '+(i++)},300);return 1})()"); r = S({"cap_ms": 3000}); check("settle_ticking", (not r["stable"]) and r.get("ticking") and r["waited_ms"] < 2500, r)
    r = S({"cap_ms": 3000, "tick_exit": False}); check("settle_cap", (not r["stable"]) and r["waited_ms"] >= 3000, r)
    r = S({"cap_ms": 3000, "fp_ignore_sel": "#res"}); check("settle_fp_ignore", r["stable"], r); pg.evaluate("clearInterval(window.__tk)")
    pg.evaluate("document.getElementById('res').innerHTML='<div class=wheel-spinner style=\"width:30px;height:30px\">w</div><div role=progressbar aria-valuenow=40 style=\"width:30px;height:5px\"></div>'"); time.sleep(0.6); r = P(); check("no_false_busy", r["busy"] is None, r)
    pg.evaluate("(function(){var e=document.getElementById('res');e.style.transition='opacity 1.5s';e.style.opacity='0.2';return 1})()"); time.sleep(0.1); r = P(); check("anim_busy", (r["busy"] or "").startswith("anim:"), r)
    time.sleep(1.6); r = P(); check("anim_done", r["busy"] is None, r)
    pg.evaluate("(function(){var d=document.createElement('div');d.id='inf';d.style.cssText='width:10px;height:10px';document.body.appendChild(d);d.animate([{opacity:0},{opacity:1}],{duration:500,iterations:Infinity});return 1})()"); r = P(); check("anim_infinite_ignored", r["busy"] is None, r)
    pg.evaluate("(function(){var e=document.getElementById('res');e.id='res';var d=document.createElement('div');d.id='ring';d.style.cssText='width:10px;height:10px';document.body.appendChild(d);d.animate([{transform:'rotate(0deg)'},{transform:'rotate(360deg)'}],{duration:5000});return 1})()"); r = P(); check("anim_sig", r["busy"] == "anim:div#ring", r)
    r = P({"decor": ["anim:div#ring"]}); check("anim_decor", r["busy"] is None, r)
    import read_stable as RS, tempfile
    class M:
        def __init__(s): s.endpoint = None
        def _eval(s, js): return pg.evaluate(js)
        def reset(s): pg.evaluate("document.getElementById('res').textContent='idle'")
        def do(s, op, args): pg.evaluate("(function(){setTimeout(function(){document.getElementById('res').textContent='result '+%d},800);return 1})()" % args.get("n", 1))
        def snapshot(s): time.sleep(0.2); return {"res": pg.evaluate("document.getElementById('res').textContent")}
    d = tempfile.mkdtemp(); json.dump({"wait_stable": {"probe": {"busy_ignore_sel": ".keep"}}}, open(os.path.join(d, "tier_config.json"), "w"))
    m = RS.wrap(M(), d, tool="t"); m.reset(); m.do("go", {"n": 7}); v = m.snapshot(); o, n, tl = m._ws.last_pair
    check("integ_late", o["res"] == "idle" and n["res"] == "result 7" and tl["mode"] == "settle" and not tl["first_ok"], tl)
    time.sleep(1.2); v = m.snapshot(); o, n, tl = m._ws.last_pair
    check("integ_idle_reuse", tl["first_ok"] and tl["reads"] == 1 and o is n, tl)
    pg.evaluate("(function(){var c=document.createElement('div');c.id='clk';c.style.cssText='width:80px;height:20px';document.body.appendChild(c);var i=0;window.__clk=setInterval(function(){c.textContent='t'+(i++)},300);return 1})()")
    class M2(M):
        def snapshot(s): time.sleep(0.2); return {"res": pg.evaluate("document.getElementById('res').textContent"), "clock": pg.evaluate("document.getElementById('clk').textContent"), "a": 1, "b": 2, "c": 3, "d": 4}
    m = RS.wrap(M2(), d, tool="t"); m.reset(); m.do("go", {"n": 9}); t0 = time.time(); v = m.snapshot(); o, n, tl = m._ws.last_pair
    check("integ_clock", n["res"] == "result 9" and m._ws.page_ticks and "clock" in m._ws.tickers and tl["stable"] and time.time() - t0 < 6, (tl, time.time() - t0))
    pg.evaluate("clearInterval(window.__clk)")
    b.close()
print("test_read_stable_js: %d/%d" % (ok, ok + fail)); sys.exit(1 if fail else 0)
