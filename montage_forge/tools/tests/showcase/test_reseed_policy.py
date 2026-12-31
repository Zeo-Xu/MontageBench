#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import gapbook as GB, sc_common as SC
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

def gap(gid, unit, src="gate1:F", typ="cell", **tg):
    return {"id": gid, "type": typ, "status": "open", "source": src, "why": "t",
            "target": dict({"unit": unit, "page": unit.split("::")[0], "cell": unit.split("::")[1], "conclusion": "effect", "effect_fields": ["a"], "receipt": "r1"}, **tg)}

d = tempfile.mkdtemp(prefix="mf_rsd_")
try:
    json.dump({"page_field": "page"}, open(os.path.join(d, "tier_config.json"), "w"))
    for x in ("tasks", "oracle_generation", "exploration", "deps"): os.makedirs(os.path.join(d, x))
    json.dump([], open(os.path.join(d, "tasks", "ledger.json"), "w"))
    F = [gap("cell:p::menu", "p::menu"), gap("cell:p::q", "p::q"), gap("cell:main::start", "main::start"), gap("cell:p::plain", "p::plain"),
         gap("cell:p::w", "p::w"), gap("cell:p::gone", "p::gone")]
    seed = lambda gs, rc="r1": json.dump({"kind": "F", "writer": "t", "gaps": {g["id"]: dict(g, target=dict(g["target"], receipt=rc)) for g in gs}},
                                        open(os.path.join(d, "exploration", "gaps_F.json"), "w"))
    seed(F); json.dump({"kind": "D", "tier3_na": True, "gaps": {}}, open(os.path.join(d, "deps", "gaps_D.json"), "w"))
    B = SC.Book(d); SC.seed(d, B)
    g = B.gaps
    g["cell:p::menu"]["target"].update(conclusion="no_effect", conclusion_orig="effect", ruling="used_only_override"); g["cell:p::menu"]["status"] = "closed"
    g["cell:p::q"]["target"]["effect_fields"] = ["a", "logic_x"]; g["cell:p::q"]["target"]["ruling"] = "实质读数并入"
    g["cell:main::start"]["target"].update(unit="focus::start", page="focus", unit_orig="main::start", ruling="改单位")
    g["cell:p::w"]["target"].update(conclusion="no_effect", effect_fields=["b"], conclusion_history=[{"from": "effect", "effect_fields_from": ["a"], "decision": "d"}], conclusion_note="重探")
    B.waive("cell:p::w", "维护者", "site_cannot", write_waiver=False)
    B.set_status(g["cell:p::gone"], "retired", "EC 按 NP-06 退役(维护者)"); g["cell:p::gone"]["retired"] = {"reason": "维护者", "prev_status": "open"}
    B.save()
    seed(F, rc="r2")
    B = SC.Book(d); r = B.merge_seed({x["id"]: dict(x, target=dict(x["target"], receipt="r2")) for x in F}, "test", source="gate1:F"); B.save()
    g = B.gaps
    ck("只用到改判保留(conclusion / conclusion_orig / ruling)", (g["cell:p::menu"]["target"]["conclusion"], g["cell:p::menu"]["target"].get("conclusion_orig"), g["cell:p::menu"]["target"].get("ruling")),
       ("no_effect", "effect", "used_only_override"))
    ck("改判格其余键用新种子(receipt r2)", g["cell:p::menu"]["target"]["receipt"], "r2")
    ck("并入的实质读数保留(新 ∪ 旧)", g["cell:p::q"]["target"]["effect_fields"], ["a", "logic_x"])
    ck("改单位保留(unit / page / unit_orig)", (g["cell:main::start"]["target"]["unit"], g["cell:main::start"]["target"]["page"]), ("focus::start", "focus"))
    ck("没有改判的照旧换新 target", (g["cell:p::plain"]["target"]["receipt"], g["cell:p::plain"]["target"]["conclusion"]), ("r2", "effect"))
    ck("waived 不动", g["cell:p::w"]["status"], "waived")
    ck("重探改判(conclusion_history)保留 conclusion 与 effect_fields 原样(不并旧种子字段)", (g["cell:p::w"]["target"]["conclusion"], g["cell:p::w"]["target"]["effect_fields"], g["cell:p::w"]["target"]["receipt"]),
       ("no_effect", ["b"], "r2"))
    ck("维护者直接退役的缺口重新出现:不复活", g["cell:p::gone"]["status"], "retired")
    ck("rulings_kept 报告", sorted(r["rulings_kept"]), sorted(["cell:p::menu", "cell:p::q", "cell:main::start", "cell:p::gone", "cell:p::w"]))
    ck("改判格 log 记保留", any("保留人工复核改判" in e[2] for e in g["cell:p::menu"]["log"]))
    B.merge_seed({x["id"]: x for x in F}, "test2", source="gate1:F")
    ck("再合并一次:log 不重复刷同一行", sum("保留人工复核改判" in e[2] for e in B.gaps["cell:p::menu"]["log"]), 1)
    r2 = B.merge_seed({x["id"]: x for x in F if x["id"] != "cell:p::plain"}, "drop plain", source="gate1:F")
    ck("新种子里没有 → 退役,标 by=merge_seed", (B.gaps["cell:p::plain"]["status"], B.gaps["cell:p::plain"]["retired"].get("by")), ("retired", "merge_seed"))
    B.merge_seed({x["id"]: x for x in F}, "back", source="gate1:F")
    ck("merge_seed 退役后重新出现 → 复活", B.gaps["cell:p::plain"]["status"], "open")
    gg = {"retired": {"reason": "x"}, "log": [["t", "retired", "merge_seed:新种子里没有 → 退役(x)"]]}
    ck("旧账本:log 是 merge_seed 退役 → 可复活", GB.Book.retired_by_merge(gg))
    ck("范围外退役(scope)→ 照旧可复活", GB.Book.retired_by_merge({"retired": {"scope": True}, "log": [["t", "retired", "范围外退役:x"]]}))
    ck("keep_rulings:无标记原样返回新 target", GB.Book.keep_rulings({"a": 1}, {"a": 2}), ({"a": 2}, []))
    seed(F, rc="r3"); out = SC.reseed(d, "cli")
    G3 = SC.Book(d).gaps; ck("SC.reseed 整链(写盘)后改判仍在、其余键已换新种子", (G3["cell:p::menu"]["target"]["conclusion"], G3["cell:p::menu"]["target"]["receipt"], G3["cell:main::start"]["target"]["unit"]), ("no_effect", "r3", "focus::start"))
finally:
    shutil.rmtree(d, ignore_errors=True)
bad = 0
for n, ok, g_, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g_, w)))
print("test_reseed_policy: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
