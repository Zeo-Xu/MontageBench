#!/usr/bin/env python3
"""derive_cells / saturation 跨进程一致性(跨进程确定性):同一份 runs,不同 PYTHONHASHSEED 起 3 个进程,
逐轮单位数、功能格、final_of、模板聚类完全相同。数据:合成 runs(含同名下拉 + 「名 = 值」选项、多页模板)+ 可选真 app(argv)。
另测:只读 / role=output 的文本框不算输入格。python3 test_determinism.py [app 目录 …]"""
import hashlib, json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

CODE = r'''
import sys, json, hashlib
sys.path[:0] = [%r, %r]
import saturation as S, derive_cells as D
sets, _, info = S.units_by_round(%r)
R = D.derive(%r)
h = lambda o: hashlib.md5(json.dumps(o, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
print(json.dumps({"rounds": [len(x) for x in sets], "sets": h([sorted(map(list, x)) for x in sets]), "cells": h(sorted(map(list, R.cells))),
                  "final_of": h({"|".join(k): sorted(map(list, v)) for k, v in R.final_of.items()}),
                  "templates": h(D.templates(R.page_keys, 0.5)), "fallback": info.get("n_fallback")}))
'''


def run(app, seed):
    code = CODE % (os.path.join(T, "explore"), os.path.join(T, "lib"), app, app)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=str(seed)), timeout=1800)
    return json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {"err": out.stderr[-400:]}


def synth():
    d = tempfile.mkdtemp(prefix="mf_det_"); rd = os.path.join(d, "exploration", "runs"); os.makedirs(rd)
    for pg in range(12):
        inv = {}
        for j in range(30):
            inv["option|sel%d = v%d|option" % (j % 3, j)] = {"role": "select_option", "name": "sel%d = v%d" % (j % 3, j), "kind": "option"}
        inv["select|sel0|select"] = {"role": "select", "name": "sel0", "kind": "select", "attrs": {"options": ["a", "b", "c"]}}
        for j in range(8): inv["button|b%d_%d|button" % (pg % 4, j)] = {"role": "button", "name": "Do %d %d" % (pg % 4, j), "kind": "button"}
        inv["output|y|textarea"] = {"role": "output", "name": "y", "kind": "textarea"}
        inv["text|res|textarea"] = {"role": "text", "name": "res", "kind": "textarea", "attrs": {"readonly": ""}}
        keys = sorted(inv)
        m = {"cell": "p%d__E3_P0" % pg, "inventory": inv, "rounds": [{"inv_norm_keys": keys[: len(keys) // 2]}, {"inv_norm_keys": keys}]}
        json.dump(m, open(os.path.join(rd, "p%d__E3_P0.meta.json" % pg), "w"))
    return d


apps = sys.argv[1:]
sd = synth()
try:
    for a in [sd] + apps:
        rs = [run(a, s) for s in (1, 7, 12345)]
        name = "合成" if a == sd else os.path.basename(a.rstrip("/"))
        ck("%s:3 个 PYTHONHASHSEED 结果相同" % name, all("err" not in r for r in rs) and rs[0] == rs[1] == rs[2], rs)
        ck("%s:逐轮单位全部映射到最终格(fallback=0)" % name, rs[0].get("fallback") == 0, rs[0].get("fallback"))
    sys.path[:0] = [os.path.join(T, "explore"), os.path.join(T, "lib")]
    import derive_cells as D
    Rr = D.derive(sd)
    ck("只读 / output 文本框不算输入格", not any(c[1].startswith("input|") for c in Rr.cells) and Rr.dropped.get("static:output", 0) >= 2,
       ([c for c in Rr.cells if c[1].startswith("input|")], dict(Rr.dropped)))
    ck("readonly=false / aria-readonly=false 仍是输入", D.ctrl_class("textarea", "textarea", "t", {"aria-readonly": "false"})[0] == "input"
       and D.ctrl_class("input", "input", "x", {})[0] == "input")
finally:
    shutil.rmtree(sd, ignore_errors=True)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_determinism: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
