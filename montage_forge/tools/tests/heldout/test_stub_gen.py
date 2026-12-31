#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("heldout", "lib", "eval", "gates")]
import stub_gen as SG

OK = FAIL = 0


def check(name, cond, extra=""):
    global OK, FAIL
    if cond: OK += 1; print("ok   " + name)
    else: FAIL += 1; print("FAIL " + name + ("  " + str(extra) if extra else ""))


def jw(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(o, open(p, "w"), ensure_ascii=False)


tmp = tempfile.mkdtemp(prefix="mf_stubgen_")
try:
    app = os.path.join(tmp, "app")
    jw(os.path.join(app, "tier_config.json"), {"form": "saas", "nav_ops": ["to_board"], "redteam_sanity": "mech/redteam_sanity.json"})
    jw(os.path.join(app, "mech", "ops.json"), {"open": {"args": ["page"]}, "to_board": {"args": []}, "add_card": {"args": ["title"]}, "reload": {"args": []}})
    st0 = {"page": "main", "names": ["A", "B"], "count": 2, "note": "null true", "_nv": []}
    for i in range(3):
        jw(os.path.join(app, "oracle_generation", "S%04d.json" % i), {"runs": [{"states": [dict(st0) if i else dict(st0, page="other"), dict(st0, names=["A", "B", "C"])]}]})
    check("自检:没有表壳 → 2", SG.check(app) == 2)
    rc = SG.main(["gen", "--app", app]); check("gen 写出且自检过", rc == 0 and os.path.exists(os.path.join(app, "mech", "naive_stub.py")), rc)
    src = open(os.path.join(app, "mech", "naive_stub.py")).read()
    check("模板占位都替换了", "__ROOTS__" not in src and "__OPS__" not in src and "__NAV__" not in src)
    import importlib.util
    sp = importlib.util.spec_from_file_location("ns_t", os.path.join(app, "mech", "naive_stub.py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    s = m.NaiveStub(); snap = s.snapshot()
    check("起点 = og 最常见起点,_ 开头字段不进", snap == {"page": "main", "names": ["A", "B"], "count": 2, "note": "null true"}, snap)
    s.do("open", {"page": "settings"}); check("导航 op 记页名", s.snapshot()["page"] == "settings")
    s.do("add_card", {"title": "Z"}); check("其余 op 不改状态", s.snapshot()["names"] == ["A", "B"])
    try: s.do("bogus", {}); check("表外 op 抛 NotImplementedError", False)
    except NotImplementedError: check("表外 op 抛 NotImplementedError", True)
    check("不覆盖已有表壳", SG.main(["gen", "--app", app]) == 2)
    san = json.load(open(os.path.join(app, "mech", "redteam_sanity.json")))
    check("健全性套件 = 起点自洽", san[0]["name"] == "reset-seed" and ["page", "eq", "main"] in san[0]["checks"], san)
    jw(os.path.join(app, "mech", "ops.json"), {"open": {}, "to_board": {}, "add_card": {}, "reload": {}, "new_op": {}})
    check("ops.json 新增 op 表壳未实现 → 2", SG.check(app) == 2)
    sh = open(os.path.join(TOOLS, "heldout", "sign_task.sh")).read()
    check("签收脚本不再 >/dev/null 吞 redteam", "redteam.py\" --app . --ledger \"$F\" --write-back --min-valid 1 --twin-min-valid 1 >/dev/null" not in sh and "[infra:stub]" in sh)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("%d ok / %d FAIL" % (OK, FAIL)); sys.exit(1 if FAIL else 0)
