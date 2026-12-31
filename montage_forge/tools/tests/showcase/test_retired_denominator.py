#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import showcase_gate2 as G2

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

DEC = "standards/test_ruling.md"
def gap(gid, status="open", **kw):
    g = {"id": gid, "type": gid.split(":")[0], "status": status, "log": [["2026-01-01 00:00:00", "open", "seed"]]}
    g.update(kw); return g

def old_counts(F, D, gaps, cov, waived):
    fg = list(F["gaps"]); fden = [g for g in fg if g not in waived]; fnum = [g for g in fden if (cov.get(g) or {}).get("closed")]
    dg = D["gaps"]; deps = [g for g, x in dg.items() if x.get("type") == "dep"]; cd = [g for g, x in dg.items() if x.get("type") in ("dep_cat", "dep_dim")]
    return (len(fden), len(fnum), [g for g in deps if g not in waived and not (cov.get(g) or {}).get("closed")],
            [g for g in cd if g not in waived and not (cov.get(g) or {}).get("closed")])

tmp = tempfile.mkdtemp(prefix="mf_rden_")
try:
    os.makedirs(os.path.join(tmp, "standards"))
    open(os.path.join(tmp, "standards", "POLICY.md"), "w", encoding="utf-8").write(
        "| [P1](#p1-x) | 测不了 |\n| [P2](#p2-x) | 账号级偏好 |\n| [P3](#p3-x) | 导航只换页 |\n")
    open(os.path.join(tmp, DEC), "w", encoding="utf-8").write("# 单测决定\n")
    sk = tmp
    ck("ruling_ids 读到 POLICY 编号", G2.ruling_ids(sk), {"P1", "P2", "P3"})
    gaps = {
        "cell:a::c1": gap("cell:a::c1", "closed"),
        "cell:a::c2": gap("cell:a::c2", "open"),
        "cell:a::w1": gap("cell:a::w1", "waived", waive_category="paid", waiver_evidence=["x"]),
        "cell:a::p3": gap("cell:a::p3", "retired", retired={"rule": "P3", "reason": "导航只换页", "by": "维护者"}),
        "cell:a::p1d": gap("cell:a::p1d", "retired", retired={"rule": "P1", "reason": "测不了", "decision": DEC}),
        "cell:a::rlog": gap("cell:a::rlog", "retired", log=[["t", "open", "seed"], ["t", "retired", "人工复核结论 ①:按用到计;%s" % DEC]]),
        "cell:a::rnone": gap("cell:a::rnone", "retired"),
        "cell:a::rbadrule": gap("cell:a::rbadrule", "retired", retired={"rule": "P99", "reason": "编号不存在"}),
        "cell:a::rbaddec": gap("cell:a::rbaddec", "retired", retired={"rule": "P3", "decision": "standards/nonexistent_ruling.md"}),
        "dep:EC1": gap("dep:EC1", "closed"),
        "dep:EC2": gap("dep:EC2", "retired", retired={"rule": "P1", "decision": DEC}),
        "dep:EC3": gap("dep:EC3", "retired"),
        "dep:EC4": gap("dep:EC4", "waived"),
        "dep_cat:k1": gap("dep_cat:k1", "retired", retired={"rule": "P2"}),
        "dep_dim:m1": gap("dep_dim:m1", "retired", retired={"rule": "决定文件退役", "decision": DEC}),
        "dep_cat:k2": gap("dep_cat:k2", "open"),
    }
    F = {"gaps": {k: {"type": "cell"} for k in gaps if k.startswith("cell:")}}
    D = {"gaps": {k: {"type": k.split(":")[0]} for k in gaps if not k.startswith("cell:")}}
    cov = {"cell:a::c1": {"closed": True}, "cell:a::c2": {"closed": False}, "dep:EC1": {"closed": True}, "dep_cat:k2": {"closed": False}}
    waived = {k: g for k, g in gaps.items() if g["status"] == "waived"}
    ok = lambda gid: G2.retire_basis(gaps[gid], sk)[0]
    ck("P3 rule → 有依据", ok("cell:a::p3"), True)
    ck("P1 + 存在的 decision → 有依据", ok("cell:a::p1d"), True)
    ck("退役日志引用存在的 decision → 有依据", (ok("cell:a::rlog"), G2.retire_basis(gaps["cell:a::rlog"], sk)[1]["src"]), (True, "log"))
    ck("没有 rule / decision → 无依据", ok("cell:a::rnone"), False)
    ck("rule 不是 POLICY 编号 → 无依据", ok("cell:a::rbadrule"), False)
    ck("decision 文件不在 → 无依据(即使 rule 合法)", ok("cell:a::rbaddec"), False)
    fi, di, cdopen, ri = G2.fd_counts(F, D, gaps, cov, waived, skill=sk)
    ck("F 分母去掉 waived + 带依据 retired", (fi["den"], fi["num"], fi["waived"], fi["retired_excluded"]), (5, 1, 1, 3))
    ck("F 无依据 retired 仍算未关", sorted(fi["open"]), ["cell:a::c2", "cell:a::rbaddec", "cell:a::rbadrule", "cell:a::rnone"])
    ck("D:带依据 retired 的 dep 不算未关;无依据的仍算", di["open"], ["dep:EC3"])
    ck("D:waived 计数不变", di["waived"], 1)
    ck("D:带依据 retired 的 dep_cat 不算没题", cdopen, ["dep_cat:k2"])
    ck("D:retired_excluded 计 dep + dep_cat / dep_dim", di["retired_excluded"], 3)
    ck("报告清单 retired_excluded", (ri["n"], sorted(x["id"] for x in ri["list"])),
       (6, ["cell:a::p1d", "cell:a::p3", "cell:a::rlog", "dep:EC2", "dep_cat:k1", "dep_dim:m1"]))
    ck("报告清单 unbased(报警)", (ri["unbased_n"], sorted(x["id"] for x in ri["unbased"])),
       (4, ["cell:a::rbaddec", "cell:a::rbadrule", "cell:a::rnone", "dep:EC3"]))
    ck("按依据分组(rule 不是规则编号的按 decision 计)", ri["by_rule"], {"P3": 1, "P1": 2, "decision": 2, "P2": 1})
    ck("清单标种子来源", {x["id"]: x["seed"] for x in ri["list"]}["dep:EC2"], "D")
    g2 = {k: g for k, g in gaps.items() if g["status"] != "retired"}
    F2 = {"gaps": {k: v for k, v in F["gaps"].items() if k in g2}}; D2 = {"gaps": {k: v for k, v in D["gaps"].items() if k in g2}}
    fi2, di2, cd2, ri2 = G2.fd_counts(F2, D2, g2, cov, waived, skill=sk)
    ck("无 retired: 与基准算法一致", (fi2["den"], fi2["num"], di2["open"], cd2), old_counts(F2, D2, g2, cov, waived))
    ck("无 retired:retired_excluded / unbased 为 0", (ri2["n"], ri2["unbased_n"], fi2["retired_excluded"], di2["retired_excluded"]), (0, 0, 0, 0))
    ck("waived 仍出分母、计 waived", (fi2["den"], fi2["waived"]), (2, 1))
    g3 = {k: g for k, g in gaps.items() if k in ("cell:a::c1", "cell:a::rnone", "dep:EC3", "dep:EC1")}
    F3 = {"gaps": {k: {"type": "cell"} for k in g3 if k.startswith("cell:")}}; D3 = {"gaps": {k: {"type": "dep"} for k in g3 if k.startswith("dep:")}}
    fi3, di3, cd3, ri3 = G2.fd_counts(F3, D3, g3, cov, {}, skill=sk)
    ck("只有无依据 retired: 与基准算法一致", (fi3["den"], fi3["num"], di3["open"], cd3), old_counts(F3, D3, g3, cov, {}))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
bad = 0
for n, ok_, g, w in R:
    if not ok_: bad += 1
    print("%-4s %s%s" % ("ok" if ok_ else "FAIL", n, "" if ok_ else "  got=%r want=%r" % (g, w)))
print("test_retired_denominator: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
