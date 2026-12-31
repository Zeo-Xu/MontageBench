#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "deps", "gates")]; sys.dont_write_bytecode = True
import forms, precrawl_scope as PS, derive_cells as D
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

P = forms.params(form="tool-hub")
ck("forms:tool_hub 硬上限 300、目标 270、不生成跨工具组合、依赖收缩", P["hard_cap"] == 300 and P["scope_target"] == 270 and P["combo"] is False and P["deps_scope"] == "tool_hub")
ck("其他形态同为 300(统一)", all(forms.params(form=f)["hard_cap"] == 300 for f in ("toolsite", "saas", "native", "electron")))

census = {}
kinds = [("calc", "Loan calculator"), ("convert", "Meters to feet converter"), ("gen", "Password generator"), ("text", "Word counter text"), ("misc", "Color picker")]
for t in range(40):
    k, title = kinds[t % 5]
    for j in range(3):
        p = "%s/tool%02d-%d" % (k, t, j)
        units = ["button|go%d" % t, "input|a%d" % t, "input|b%d" % t, "select|s%d" % t] + (["checkbox|remember settings"] if t == 7 else [])
        census[p] = {"url": "https://example.com/%s.html" % p, "title": "%s %d" % (title, t), "units": units + ["button|x%d_%d" % (t, j)]}
raw = [{"page": "home", "url": "https://example.com/", "links": ["https://example.com/%s.html" % p for p in sorted(census, key=lambda x: (-int(x.split("tool")[1][:2]), x))]}]
G, inst = PS.cluster(census)
det = PS.detect_tool_hub(census, G, inst, raw)
ck("爬前识别:类型多、首页并列入口多 → 建议 tool_hub", det["suggest"] == "tool_hub", det)
det2 = PS.detect_tool_hub({k: v for k, v in list(census.items())[:15]}, *PS.cluster({k: v for k, v in list(census.items())[:15]}))
ck("小站不建议", det2["suggest"] is None, det2)
pe = {p: 12.0 for p in census}
Pp = dict(PS.PARAMS, target=270, hard_cap=300, strat="tool_hub")
pl = PS.plan(G, inst, pe, 5.0, Pp, census=census, census_raw=raw)
order = pl["order"]
ck("同一模板只留一个", len({p.split("-")[0] for p in order}) == len(order), order[:6])
ck("加满 270 就停", pl["est_in"] <= 270 and len(order) >= 20, (pl["est_in"], len(order)))
ck("每个逻辑类型都有(含有状态)", not pl["logic_types_missing"] and pl["logic_types"].get("stateful", 0) >= 1, pl["logic_types"])
ck("站点信号优先:首页排名靠前的工具(tool39 最先)在选中里", any(p.startswith("misc/tool39") or "tool39" in p for p in order), order[:8])
ck("有状态工具(tool07 带 remember settings)被选中", any("tool07" in p for p in order))
ck("选中 / 剔除理由逐页写进结果(同模板 / cap)", all(pl["in_reason"].get(p) for p in order) and any(v.startswith("same_template_as:") for v in pl["out_reason"].values())
   and any(v == "cap" for v in pl["out_reason"].values()), list(pl["out_reason"].items())[:3])

d = tempfile.mkdtemp(); json.dump({"form": "tool_hub"}, open(os.path.join(d, "tier_config.json"), "w"))
ck("derive_cells.hard_cap_of:tool_hub → 300", D.hard_cap_of(d) == 300)
class FakeR:
    def __init__(self, n, per):
        self.cells = [("p%02d" % i, "button|b%d_%d" % (i, j), "-") for i in range(n) for j in range(per)]
        self.page_keys = {"p%02d" % i: {"button|b%d_%d" % (i, j) for j in range(per)} for i in range(n)}; self.capped = None
r = FakeR(20, 20); D.apply_cap(r, None); D.apply_hard_cap(r, D.hard_cap_of(d))
ck("推导后 400 格 → 剔到 ≤300", len(r.cells) <= 300, len(r.cells))
import explore_gate1 as G1
os.makedirs(os.path.join(d, "exploration"))
json.dump({"cells": [["p%d" % (i // 10), "button|b%d" % i, "-"] for i in range(320)], "capped": None}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
json.dump({"op_controls": {"x": {"status": "confirmed"}}}, open(os.path.join(d, "fields.json"), "w"))
G1.run_fallback = lambda app_, fb: (0, "")
f, i = [], {}; G1.check_cells(d, f, i)
ck("门1:tool_hub 范围内 320 格 → FAIL(硬上限 300)", any("> 300" in x for x in f), f)

import candidates as CA
os.makedirs(os.path.join(d, "deps"))
ctl = {"C1": {"conclusion": "effect", "units": ["calc/a::set:x"], "effect_fields": ["out"]}, "C2": {"conclusion": "effect", "units": ["calc/b::set:y"], "effect_fields": ["out", "theme"]}}
json.dump({"controls": ctl}, open(os.path.join(d, "exploration", "controls.json"), "w"))
V = {"calc/a": {"page": "calc/a", "proj_fields": ["out", "theme"], "kind": "view", "read_steps": []}, "calc/b": {"page": "calc/b", "proj_fields": ["out", "theme"], "kind": "view", "read_steps": []},
     "calc/a@reload": {"page": "calc/a", "proj_fields": ["out", "theme"], "kind": "reload", "read_steps": [{"op": "reload"}]}}
json.dump({"views": V}, open(os.path.join(d, "deps", "read_views.json"), "w"))
json.dump({"form": "tool_hub", "reload_op": {"op": "reload"}}, open(os.path.join(d, "tier_config.json"), "w"))
kept, removed, st = CA.build(d)
pairs = {(e["writer"].split("::")[0], e["reader_view"]) for e in kept}
ck("依赖收缩:只留同页(含刷新),跨工具组合 / 足迹候选不生成", pairs and all(w == v.split("@")[0] for w, v in pairs) and st["tool_hub_dropped_cross_tool"] > 0, (sorted(pairs), st.get("tool_hub_dropped_cross_tool")))
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_tool_hub: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
