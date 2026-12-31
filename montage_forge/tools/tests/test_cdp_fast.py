#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys, time
T = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(T), "lib")); sys.dont_write_bytecode = True
import cdp_fast as CF
R = []
def ck(n, got, want): R.append((n, got == want, got, want))


class Fake(CF.FastCDPMixin):
    FAST_OPS = {"type_text": ("type", "#in", "text"), "pick": ("select", "#sel", "value"), "go": ("click", "#btn")}
    VERIFY_JS = {"go": "VERIFY_GO"}; PREROLL_SELECTOR = "#res"
    def __init__(self, typed_ok=True, verify=True):
        self.inputs = []; self.js = []; self.typed_ok = typed_ok; self.verify = verify; self.direct = 0; self.sel_idx = 2
    def _eval_direct(self, js):
        self.direct += 1; self.js.append(js)
        if "fast_locate" in js: return {"x": 10, "y": 20, "value": "", "options": ["a", "b", "c"], "selected": 0}
        if js.startswith("[Math.max"): return [0, 80]
        if ".value" in js and "#in" in js: return "hello" if self.typed_ok else "hel"
        if "selectedIndex" in js: return self.sel_idx
        if js == "VERIFY_GO": return self.verify
        if "async" in js: return True
        if "scrollTo" in js: return 100
        return None
    def _input_cmds(self, cmds): self.inputs.append(cmds)


d = Fake(); ck("① type 快路径成功", d.try_fast("type_text", {"text": "hello"}), True)
ck("① type 一次输入(真光标 + 键入)", (len(d.inputs), d.inputs[0][0][0], d.inputs[0][-1]), (1, "glideto", ["text", "hello"]))
ck("① type 读回不符 → 回落", Fake(typed_ok=False).try_fast("type_text", {"text": "hello"}), False)
ck("① select 键选 down×2", (lambda f: (f.try_fast("pick", {"value": "c"}), sum(1 for c in f.inputs[0] if c == ["key", "down"])))(Fake()), (True, 2))
ck("① select 不在选项 → 回落", Fake().try_fast("pick", {"value": "zz"}), False)
f = Fake(); f.sel_idx = 0; ck("① select 没落上 → 回落", f.try_fast("pick", {"value": "c"}), False)
ck("① click + VERIFY_JS 真", Fake().try_fast("go", {}), True)
ck("① click VERIFY_JS 假 → 回落", Fake(verify=False).try_fast("go", {}), False)
ck("① 未声明 op → 回落", Fake().try_fast("other", {}), False)
ck("① $CLIP → 回落", Fake().try_fast("type_text", {"text": "$CLIP"}), False)
os.environ["MONTAGE_FAST_OPS"] = "0"; ck("① MONTAGE_FAST_OPS=0 → 回落", Fake().try_fast("type_text", {"text": "hello"}), False); os.environ.pop("MONTAGE_FAST_OPS")
f = Fake(); f.wait_ready_inpage("http://x/")
js = [j for j in f.js if "async" in j][0]
ck("② 占位符全部替换", any(k in js for k in ("EXPECTED", "TIMEOUT", "SIG;")), False)
class Boom(Fake):
    def _eval_direct(self, js): raise RuntimeError("x")
ck("② 异常 → False(调用方回落)", Boom().wait_ready_inpage(), False)
f = Fake(); ck("③ preroll", f.preroll(), True); ck("③ preroll 只在声明了选择器时", type("N", (Fake,), {"PREROLL_SELECTOR": None})().preroll(), False)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_cdp_fast: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
