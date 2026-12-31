#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps", "explore", "gates")]; sys.dont_write_bytecode = True
import candidates as CA
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

def mk(form="tool_hub", star_pages=None):
    d = tempfile.mkdtemp(); [os.makedirs(os.path.join(d, x)) for x in ("exploration/probe_log", "exploration/runs", "deps")]
    tc = {"form": form, "reload_op": {"op": "reload"}}
    if star_pages: tc["deps_cfg"] = {"star_pages": star_pages}
    json.dump(tc, open(os.path.join(d, "tier_config.json"), "w"))
    inv = {"calcA": ["calcbtn1", "x"], "calcB": ["calcbtn1", "y"], "calcC": ["calcbtn2", "z"], "far": ["calcbtn9", "w"]}
    for pg, names in inv.items():
        iv = {"button|%s|button" % n: {"role": "button", "name": n, "kind": "button"} for n in names}
        iv.update({"input|in_%s|input" % n: {"role": "input", "name": "in_" + n, "kind": "input"} for n in names})
        keys = sorted(iv)
        json.dump({"cell": pg + "__E3_P0", "inventory": iv, "rounds": [{"inv_norm_keys": keys}, {"inv_norm_keys": keys}]}, open(os.path.join(d, "exploration", "runs", pg + "__E3_P0.meta.json"), "w"))
        open(os.path.join(d, "exploration", "runs", pg + "__E3_P0.jsonl"), "w").close()
        s = {"page": pg, "out__r": "", "_nv": []}
        json.dump({"ctrl_id": "P" + pg, "s1": s, "s2": dict(s, out__r="1"), "act": [], "setup": [], "verdict": "effect"}, open(os.path.join(d, "exploration", "probe_log", "P%s.json" % pg), "w"))
    json.dump({"ctrl_id": "C1", "s1": {"page": "calcC", "out__r": ""}, "s2": {"page": "calcC", "out__r": "1"}, "act": [{"op": "click", "args": {"id": "calcbtn2"}}], "setup": []},
              open(os.path.join(d, "exploration", "probe_log", "C1.json"), "w"))
    json.dump({"controls": {
        "C1": {"conclusion": "effect", "units": ["*::click:calcbtn1"], "effect_fields": ["out__r"], "crawl_cell": ["*", "button|calcbtn#", "-"], "receipt": "exploration/probe_log/C1.json"},
        "C9": {"conclusion": "effect", "units": ["*::click:calcbtn9"], "effect_fields": ["out__r"], "crawl_cell": ["*", "button|calcbtn#", "-"], "receipt": "exploration/probe_log/C1.json"},
        "C7": {"conclusion": "effect", "units": ["*::click:calcbtn7"], "effect_fields": ["out__r"], "crawl_cell": ["*", "button|calcbtn#", "-"], "receipt": "exploration/probe_log/C1.json"}}},
        open(os.path.join(d, "exploration", "controls.json"), "w"))
    json.dump({"cells": [], "capped": {"out_pages": ["far"]}}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    V = {pg: {"page": pg, "proj_fields": ["out__r"], "kind": "view", "read_steps": []} for pg in ("calcA", "calcB", "calcC")}
    V.update({pg + "@reload": {"page": pg, "proj_fields": ["out__r"], "kind": "reload", "read_steps": [{"op": "reload"}]} for pg in ("calcA", "calcB", "calcC")})
    json.dump({"views": V}, open(os.path.join(d, "deps", "read_views.json"), "w"))
    return d

d = mk()
kept, removed, st = CA.build(d)
pg1 = {e["reader_view"].split("@")[0] for e in kept if e["writer"] == "*::click:calcbtn1"}
ck("tool_hub:'*' 写格在每个出现它的工具页各生成一组(calcA、calcB)", pg1 == {"calcA", "calcB"}, sorted(pg1))
ck("控件不在该页不生成(calcC 只有 calcbtn2,探针虽跑在 calcC 也不算)", "calcC" not in pg1)
ck("每页一组 = 同页 + 刷新", sorted(e["reader_view"] for e in kept if e["writer"] == "*::click:calcbtn1") == ["calcA", "calcA@reload", "calcB", "calcB@reload"])
ex = {e["writer"]: e["reason"] for e in (json.loads(l) for l in open(os.path.join(d, "deps", "writers_excluded.jsonl")))}
ck("只在范围外页出现的 → out_of_scope;哪都没见过的(动态控件)→ dynamic_reveal:在同模板页生成待 reveal 候选", ex == {"*::click:calcbtn9": "out_of_scope", "*::click:calcbtn7": "dynamic_reveal"}
   and {e["reader_view"].split("@")[0] for e in kept if e["writer"] == "*::click:calcbtn7" and e.get("needs_reveal")} == {"calcA", "calcB", "calcC"}, ex)
shutil.rmtree(d)
d = mk(form="toolsite")
kept, removed, st = CA.build(d)
pg1 = st["star_writer_pages"].get("*::click:calcbtn1")
ck("非 tool_hub:探针页(calcC)核对不过 → 所在页取按身份找到的页(calcA、calcB;组合候选照常配全部读视图)", sorted(pg1 or []) == ["calcA", "calcB"], pg1)
shutil.rmtree(d)
d = mk(star_pages={"*::click:calcbtn7": ["calcC"]})
kept, removed, st = CA.build(d)
ck("agent 在 deps_cfg.star_pages 指定动态控件所在页 → 生成", any(e["writer"] == "*::click:calcbtn7" and e["reader_view"].startswith("calcC") for e in kept))
shutil.rmtree(d)
import explore_gate1 as G1
d = mk()
C = json.load(open(os.path.join(d, "exploration", "cells_a3.json")))
controls = {"C1": {"units": ["*::click:calcbtn1"], "crawl_cell": ["*", "button|calcbtn#", "-"], "conclusion": "effect", "effect_fields": ["out__r"], "receipt": "r"},
            "C9": {"units": ["*::click:calcbtn9"], "crawl_cell": ["*", "button|calcbtn#", "-"], "conclusion": "effect", "effect_fields": ["out__r"], "receipt": "r"}}
info = {}; F = G1.build_F(d, C, controls, info)
ck("门1:范围内页出现过的模板格出 F;只在范围外页出现的不出(excluded=out_of_scope_template)", "cell:*::click:calcbtn1" in F["gaps"] and "cell:*::click:calcbtn9" not in F["gaps"]
   and F["stats"]["excluded"].get("*::click:calcbtn9") == "out_of_scope_template", (sorted(F["gaps"]), F["stats"]["excluded"]))
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_star_pages: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
