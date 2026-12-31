#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "gates")]; sys.dont_write_bytecode = True
import units as U
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

for page in ("calc/math/x", "a__b", "a___b/c", "x~y", "p%2/q", "main", "pane_Home", "trailing_", "_lead/x"):
    name = U.cell_name(page, "E3", "P0")
    pg, e, p = U.parse_cell_name(name + ".meta.json")
    exp = page.replace("~", "/")
    ck("往返 %r → %s" % (page, name), pg == exp and e == "E3" and p == "P0" and "__" not in name[: -len("__E3_P0")], (pg, name))
ck("波浪线分隔符 ~", U.cell_page("calc~sub~page-a__E3_P0.jsonl") == "calc/sub/page-a")
ck("双下划线旧写法 __", U.cell_page("tools__sample-cipher__E3_P0.meta.json") == "tools/sample-cipher")
ck("页名含 __ 不切错(旧 split 会得 calc)", U.cell_page("calc__math__x__E7_P0.jsonl") == "calc/math/x")
ck("没有 E/P 后缀的旧格名退回第一个 __", U.cell_page("main__row3") == "main")
ck("slug:/ 与 ~ 写法相同", U.slug(U.cell_page("calc~a__E1_P0")) == U.slug("calc~a") == U.slug("calc/a"))

import crawl_cell as CC
ck("crawl_cell 保留 surface 原样", CC.parse_cell("calc~baby~x__E3_P1") == ("calc~baby~x", "E3", "P1") and CC.parse_cell("a__b__E1_P0")[0] == "a__b")
from engine import matrix as M
ck("cell_id 原样(已有 runs 文件名不变)", M.cell_id("calc~baby~x", "E3", "P1") == "calc~baby~x__E3_P1")
from tracer import tracer as TR
d = tempfile.mkdtemp(); rd = os.path.join(d, "exploration", "runs"); os.makedirs(rd)
for fn in ("calc~math~x__E3_P0.jsonl", "calc__math__y__E3_P0.jsonl"):
    open(os.path.join(rd, fn), "w").write(json.dumps({"ctrl": "button|go|button", "rw": {"W": [["ls", "k"]], "R": []}}) + "\n")
log = TR.rw_log(d, write=False)
ck("tracer.rw_log 页名不切错", {k[0] for k in log} == {"calc/math/x", "calc/math/y"}, sorted(log))
import explore_gate1 as G1
for fn in ("calc~math~x__E3_P0.meta.json", "calc__math__y__E3_P0.meta.json"): open(os.path.join(rd, fn), "w").write("{}")
json.dump({"full": False, "in_pages": ["calc~math~x", "calc/math/y", "calc/math/z"], "out_pages": [], "instances": {}}, open(os.path.join(d, "exploration", "precrawl_scope.json"), "w"))
fails, info = [], {}
G1.check_census(d, {"cells": []}, fails, info)
ck("门1 普查:~ / / / __ 写法都认,只报没爬的 z", len(fails) == 1 and "calc/math/z" in fails[0] and "calc~math~x" not in fails[0], fails)
import derive_cells as D
open(os.path.join(rd, "calc~math~x__E3_P0.meta.json"), "w").write(json.dumps({"cell": "calc~math~x__E3_P0", "inventory": {"button|Go|button": {"role": "button", "name": "Go", "kind": "button"}}, "rounds": [{"inv_norm_keys": ["button|Go|button"]}]}))
dd = D.load_runs(rd)
ck("derive_cells.load_runs 页名", sorted({c.page for c in dd.cells}) == ["calc/math/x", "calc/math/y"], sorted({c.page for c in dd.cells}))
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [r for r in R if not r[1]]; print("test_cell_names: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
