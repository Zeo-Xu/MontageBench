#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE)); SKILL = os.path.dirname(T)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "gates")]; sys.dont_write_bytecode = True
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
d = tempfile.mkdtemp(); ctl = tempfile.mkdtemp(); os.environ["MONTAGE_GATE_APPROVALS"] = ctl
import explore_gate1 as G1
os.makedirs(os.path.join(d, "exploration"))
cells = [["*", "mech|sample", "-"], ["main", "button|sample", "-"], ["main", "input|foo", "-"], ["main", "select|project", "ProjA"],
         ["main", "option|role", "sample"], ["main", "input|amount", "-"]]
f, i = [], {}; G1.check_census(d, {"cells": cells}, f, i)
ph = G1.placeholder_cells(cells)
ck("按钮 / 机制格的 'Sample' 标签不算占位", ["*", "mech|sample", "-"] not in ph and ["main", "button|sample", "-"] not in ph, ph)
ck("数据类标签 / 取值类的占位仍拦(input|foo、select=ProjA、option sample)", ["main", "input|foo", "-"] in ph and ["main", "select|project", "ProjA"] in ph
   and ["main", "option|role", "sample"] in ph and len(ph) == 3, ph)
ck("门报 3 个", f and "3 个" in f[0], f)
json.dump({"controls": {"C1": {"crawl_cell": ["main", "input|foo", "-"], "conclusion": "effect"}}}, open(os.path.join(d, "exploration", "controls.json"), "w"))
f, i = [], {}; G1.check_census(d, {"cells": cells}, f, i)
ck("有签名探针结论的格豁免(input|foo)", f and "2 个" in f[0], f)
dec = "standards/POLICY.md"
json.dump({"gate1_overrides": {"placeholder": {"items": [["main", "select|project", "ProjA"], ["main", "option|role", "sample"]], "decision": dec}}},
          open(os.path.join(ctl, os.path.basename(d) + ".json"), "w"))
f, i = [], {}; G1.check_census(d, {"cells": cells}, f, i)
ck("人工复核单项放行后不拦", not f and i.get("placeholder_overrides", {}).get("n") == 2, (f, i))
json.dump({"gate1_overrides": {"placeholder": {"items": [["main", "select|project", "ProjA"]], "decision": "standards/不存在.md"}}},
          open(os.path.join(ctl, os.path.basename(d) + ".json"), "w"))
f, i = [], {}; G1.check_census(d, {"cells": cells}, f, i)
ck("decision 文件不存在 → 放行无效", f and "2 个" in f[0], f)
os.makedirs(os.path.join(d, "app_ctl"), exist_ok=True)
shutil.rmtree(d); shutil.rmtree(ctl)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_gate1_placeholder: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
