#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_cdp_probe.py — spec:mech_base.CDPMechanic.cdp_probe(端口 → 页面级 evaluate('1') 带超时 → UIA 关 beforeunload 对话框再试)。
覆盖典型 CDP 挂起场景(渲染进程卡死,/json/version 正常但 evaluate 无限等;beforeunload 原生对话框挂起页面 JS)。
假驱动(_eval 可卡住 / 抛错 / 正常)+ 假 HTTP Forge VM 传输端点(/run 收 PowerShell,按场景回 UIA 结果)。全离线。另核 web_cdp 模板带 health → cdp_probe。"""
import http.server, json, os, sys, threading, time
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(T); SKILL = os.path.dirname(TOOLS)
sys.path.insert(0, os.path.join(TOOLS, "lib"))
sys.dont_write_bytecode = True
import mech_base as MB  # noqa: E402

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

S = {"dialog": False, "cmds": []}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); cmd = self.rfile.read(n).decode("utf-8"); S["cmds"].append(cmd)
        if "Chrome_WidgetWin_1" in cmd:
            dismiss = "if($true" in cmd
            if S["dialog"]:
                out = json.dumps({"found": ["Leave site?", "Changes you made may not be saved."], "clicked": "Leave" if dismiss else None})
                if dismiss: S["dialog"] = False
            else: out = json.dumps({"found": [], "clicked": None})
        else: out = ""
        b = json.dumps({"rc": 0, "out": out}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
EP = "http://127.0.0.1:%d" % srv.server_address[1]

class D(MB.CDPMechanic):
    mode = "ok"; port = None
    def _cdp_port_ok(self): return self.port
    def _eval(self, js):
        if self.mode == "hang" or (self.mode == "dialog" and S["dialog"]): time.sleep(30); return None
        if self.mode == "error": raise RuntimeError("WebSocketTimeoutException")
        return 1

d = D(EP); d.CDP_PROBE_TIMEOUT_S = 0.5
r = d.cdp_probe()
ck("正常页面:ok,eval=ok,不查对话框", (r["ok"], r["eval"], "dialog" in r), (True, "ok", False))
d.port = False; r = d.cdp_probe()
ck("端口不通 → 不 evaluate 直接 False", (r["ok"], r["eval"], r["why"]), (False, None, "CDP 端口不通"))
d.port = True; d.mode = "hang"; t0 = time.time(); r = d.cdp_probe()
ck("渲染进程卡死:端口通、evaluate 超时 → False(超时内返回)", (r["ok"], r["port"], r["eval"], time.time() - t0 < 10), (False, True, "timeout", True))
ck("卡死且没有对话框:查过 UIA,found=False", (r["dialog"]["found"], r["dialog"]["clicked"]), (False, None))
d.mode = "error"; r = d.cdp_probe(dismiss_beforeunload=False)
ck("evaluate 抛错 → error,dismiss 关时不查 UIA", (r["ok"], r["eval"], "dialog" in r), (False, "error", False))
d.mode = "dialog"; S["dialog"] = True; r = d.cdp_probe()
ck("beforeunload 对话框挂起:UIA 点 Leave 后再求值通 → ok", (r["ok"], r["eval"], r["dialog"]["clicked"], r.get("eval_after_dialog")), (True, "timeout", "Leave", "ok"))
S["dialog"] = True; r = D(EP).beforeunload_dialog(dismiss=False)
ck("只查不关:found=True、clicked=None,对话框还在", (r["found"], r["clicked"], S["dialog"]), (True, None, True))
ck("UIA 脚本只在 Chrome_WidgetWin_1 顶层窗里找、按钮限 Button 类型", all(x in S["cmds"][-1] for x in ("Chrome_WidgetWin_1", "ControlType]::Button", "InvokePattern")), True)
ck("非 HTTP guest 端点:查不了 → found=None", D("vm:1").beforeunload_dialog(), {"found": None, "clicked": None, "texts": []})
r = D("vm:1"); r.mode = "hang"; r.CDP_PROBE_TIMEOUT_S = 0.3; r = r.cdp_probe()
ck("非 HTTP guest + 卡死:False,dialog.found=None", (r["ok"], r["dialog"]["found"]), (False, None))
ck("Mechanic 基类 health 不变(仍 True)", MB.Mechanic().health(), True)
src = open(os.path.join(SKILL, "templates", "driver", "web_cdp_driver.py"), encoding="utf-8").read()
ck("web_cdp 模板:health → cdp_probe、_cdp_ok → health", ("r = self.cdp_probe()" in src, "def _cdp_ok(self)" in src, "def _cdp_port_ok(self)" in src), (True, True, True))
srv.shutdown()

bad = 0
for n, ok, got, want in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
