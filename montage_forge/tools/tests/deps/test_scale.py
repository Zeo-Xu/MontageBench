#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE)); SKILL = os.path.dirname(T)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps", "explore", "gates")]; sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import fake as F
import scale as SC, sign as S, classes as CL, candidates as CA, graph as GR
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

TMP = []
def mkapp(form="single_webapp", views=None, controls=None, n_cells=10, deps_cfg=None):
    d = tempfile.mkdtemp(prefix="mf_scale_"); TMP.append(d)
    for x in ("exploration/probe_log", "deps", "logs"): os.makedirs(os.path.join(d, x))
    tc = {"form": form, "reload_op": {"op": "reload"}}
    if deps_cfg: tc["deps_cfg"] = deps_cfg
    json.dump(tc, open(os.path.join(d, "tier_config.json"), "w"))
    json.dump({"n_cells": n_cells}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    json.dump({"views": views or {}}, open(os.path.join(d, "deps", "read_views.json"), "w"))
    json.dump({"controls": controls or {}}, open(os.path.join(d, "exploration", "controls.json"), "w"))
    return d

TBL = ["cells", "cellText", "cellStyles", "options", "output"]
def V(page, kind="view", extra=()):
    return {"page": page, "proj_fields": sorted(set(TBL) | set(extra)), "kind": kind, "src": "auto", "read_steps": [{"op": "navigate", "args": {"format": page}}]}

views = {"CSV": V("CSV"), "HTML": V("HTML", extra=["editorValue"]), "LaTeX": V("LaTeX"), "CSV@reload": V("CSV", "reload"), "HTML@reload": V("HTML", "reload"),
         "Prev": {"page": "HTML", "proj_fields": ["previewCells", "previewHeaders"], "kind": "view", "src": "agent", "read_steps": []}}
fam, meta = SC.reader_families(views, 0.8)
ck("同 kind、投影字段相近的读视图归一族(同一张表的多种格式输出)", fam["CSV"] == fam["HTML"] == fam["LaTeX"], fam)
ck("刷新视图与普通视图不同族;刷新视图之间归一族", fam["CSV@reload"] == fam["HTML@reload"] != fam["CSV"])
ck("字段不同的预览视图自成一族", fam["Prev"] not in (fam["CSV"], fam["CSV@reload"]))
ck("族推断可审计(views / rule / min_jaccard / shared_fields)", all(k in meta[fam["CSV"]] for k in ("views", "rule", "min_jaccard", "shared_fields", "src")), meta[fam["CSV"]])
v3 = {"a": {"proj_fields": ["x", "y", "z", "w"], "kind": "view"}, "b": {"proj_fields": ["x", "y", "z", "q"], "kind": "view"}, "c": {"proj_fields": ["x", "y", "z", "w", "q"], "kind": "view"}}
f3, _ = SC.reader_families(v3, 0.8)
ck("完全连接:a~c、b~c 达标但 a~b 不达标 → 不能三个并成一族", len(set(f3.values())) >= 2, f3)
fo, mo = SC.reader_families(views, 0.8, {"tbl": ["CSV", "Prev"]})
ck("tier_config.deps_cfg.reader_families 手工族优先(src=agent)", fo["CSV"] == fo["Prev"] and mo[fo["CSV"]]["src"] == "agent")
ff, _ = SC.reader_families(views, 0.8, False)
ck("reader_families=false → 每个读视图自成一族", len(set(ff.values())) == len(views))

ck("属性 = 属于该实体的效果字段(cellStyles 属于 cell;options 不属于)", SC.entity_attrs("cell", {"cellStyles", "options"}) == ["cellStyles"])
ck("挂不上实体:属性取全部效果字段", SC.entity_attrs(None, {"a", "b"}) == ["a", "b"])
ck("显示字段(超过 40% 写端都改)不进属性", SC.ubiquitous_roots({"w%d" % i: {"output", "f%d" % i} for i in range(10)}, ["w%d" % i for i in range(10)], 0.4) == {"output"})
ck("写端组键 = 实体|属性;挂不上用 op", SC.writer_group("*::click:Bold", None, []) == "op:click|-" and SC.writer_group("*::x", "cell", ["cellStyles"]) == "cell|cellStyles")


def cand(cid, w, view, dist, ent="cell", attr=("cellStyles",), src=("combo",)):
    return {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": ["cells"], "distance": dist, "sources": list(src), "evidence": {},
            "setup_steps": [], "write_steps": [{"op": "w", "args": {}}], "read_steps": [], "writer_entity": ent, "writer_attr": list(attr)}

app = mkapp(views=views)
C = [cand("A1", "*::click:Bold", "CSV", "other_view"), cand("A2", "*::click:Italic", "HTML", "other_view"), cand("A3", "*::click:Bold", "LaTeX", "other_view"),
     cand("B1", "*::click:Bold", "CSV@reload", "reload"), cand("B2", "*::click:Italic", "HTML@reload", "reload"),
     cand("S1", "*::click:Underline", "CSV", "same_page", ent="u1", src=("combo", "footprint")), cand("S2", "*::click:Strike", "CSV", "same_page", ent="u2", src=("combo", "footprint")),
     cand("S3", "*::click:Upper", "CSV", "same_page", ent="u3", src=("combo", "footprint")), cand("S4", "*::click:Lower", "HTML", "same_page", ent="u4", src=("combo", "footprint")),
     cand("P1", "*::menu:Column > Sort rows ascending", "CSV", "same_page", ent="col")]
cl, sm = SC.build_family_classes(app, C)
cof = CL.class_of(cl)
ck("写端组 × 读者族:Bold / Italic 写到 3 种格式 → 一类", cof["A1"] == cof["A2"] == cof["A3"], cof)
ck("刷新视图另成一类(读者族不同、距离不同)", cof["B1"] == cof["B2"] != cof["A1"])
k = cof["A1"]
ck("多成员类 mode = rep_review,复核成员读视图 / 写端都与代表不同", cl[k]["mode"] == "rep_review" and cl[k]["review"] and
   C[[c["cid"] for c in C].index(cl[k]["review"])]["reader_view"] != C[[c["cid"] for c in C].index(cl[k]["rep"])]["reader_view"], cl[k])
ck("展开用的子类 subs = E3 粒度(写 op + 实体 × 单个读视图)", len(cl[k]["subs"]) == 3, cl[k]["subs"])
sh = [x for x in cl.values() if x.get("shallow")]
ck("同页、写端模式库对不上的类 = 浅依赖预判(Sort rows 对得上 DP-18,不算)", cl[cof["P1"]].get("shallow") is False and len(sh) == 4, [(x["key"][0], x.get("shallow")) for x in cl.values()])
samp = [x for x in sh if x.get("shallow_role") == "sample"]; out = [x for x in sh if x.get("status") == "shallow_sampled"]
ck("每个读者族只抽 2 类签,其余 shallow_sampled(不进待签)", len(samp) == 2 and len(out) == 2 and all(set(x["shallow_samples"]) == {kk for kk, vv in cl.items() if vv.get("shallow_role") == "sample"} for x in out),
   [(x["key"][0], x.get("shallow_role")) for x in sh])
pri = {"S3": {"verdict": "no_dep"}}
cl2, _ = SC.build_family_classes(app, C, prior=pri)
ck("已有直接结论的浅依赖类优先当样本", cl2[CL.class_of(cl2)["S3"]].get("shallow_role") == "sample")


def sc(cid, view, w="*::click:Bold"):
    return {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": ["x"], "distance": "other_view",
            "setup_steps": [{"op": "s", "args": {}}], "write_steps": [{"op": "w", "args": {"c": cid}}], "read_steps": [{"op": "v", "args": {"v": view}}], "sources": ["combo"]}
dep = {"R0": [{"x": 0}], "R1": [{"x": 1}]}; nod = {"R0": [{"x": 0}], "R1": [{"x": 0}]}
def signer(tbl): return S.Signer(F.FakeRunner(tbl))
cc = {"r": sc("r", "CSV"), "v": sc("v", "HTML"), "m": sc("m", "LaTeX")}
cls = {"order": ["r", "v", "m"], "members": ["m", "r", "v"], "mode": "rep_review", "review": "v", "subs": {"s1": ["r"], "s2": ["v"], "s3": ["m"]}}
sg = signer({"r": dep, "v": dep, "m": nod}); res = sg.sign_class(cls["order"], cc, cls)
ck("代表 + 复核都成立 → signed(by 两个),第三个成员不签", res["verdict"] == "signed" and res["by"] == ["r", "v"] and "m" not in sg.cand, res)
sg = signer({"r": nod, "v": nod, "m": dep}); res = sg.sign_class(cls["order"], cc, cls)
ck("代表 + 复核都不成立 → no_dep", res["verdict"] == "no_dep" and res["tried"] == ["r", "v"], res)
sg = signer({"r": dep, "v": nod, "m": dep}); res = sg.sign_class(cls["order"], cc, cls)
ck("复核与代表不一致 → 这一族展开,子类逐个按 E3 签", res["verdict"] == "signed" and res.get("reason") == "review_disagree" and set(res["expanded"]) == {"s1", "s2", "s3"}
   and res["expanded"]["s2"]["verdict"] == "no_dep" and res["expanded"]["s3"]["verdict"] == "signed", res)
out_all = sg.sign_all({"EC0001": dict(cls, members=["m", "r", "v"])}, cc)
ck("展开后成员候选级结论按子类(不成立的子类成员不推成 signed)", out_all["candidates"]["v"]["verdict"] == "no_dep" and out_all["candidates"]["m"]["verdict"] == "dep", out_all["candidates"])
sg = signer({"r": {"R0": [{"x": 0}], "err": True}, "v": dep, "m": dep}); res = sg.sign_class(cls["order"], cc, cls)
ck("代表签收报错 → pending(修通道重跑)", res["verdict"] == "pending" and res["reason"] == "probe_error", res)
sg = signer({"r": dep, "v": dep, "m": dep})
o = sg.sign_all({"EC0001": dict(cls), "EC0002": {"order": ["m"], "members": ["m"], "status": "shallow_sampled", "shallow_samples": ["EC0001"]}}, cc)
ck("shallow_sampled 类不签,类结论记 shallow_sampled", o["classes"]["EC0002"]["verdict"] == "shallow_sampled" and "m" not in sg.cand, o["classes"]["EC0002"])
sg = signer({"r": dep, "v": dep, "m": dep}); n = sg.preload({"candidates": {"r": {"verdict": "dep", "runs": 3}, "v": {"verdict": "inferred:signed"}, "m": {"verdict": "probe_error"}}})
ck("预载旧直接结论(不含 inferred / probe_error),预载的不重签", n == 1 and sg.sign_class(cls["order"], cc, cls)["verdict"] == "signed" and sg.r.calls and all(x[0] != "r" for x in sg.r.calls), sg.r.calls)
ck("单成员 / 旧 classes.json(无 mode)按 E3 判", signer({"r": nod, "v": dep, "m": dep}).sign_class(["r", "v"], cc, {"order": ["r", "v"]})["verdict"] == "signed")


cm = {x: {"cid": x, "writer": "*::w:" + x, "reader_view": "CSV", "reader": None, "distance": "other_view"} for x in ("a1", "a2", "b1", "b2", "c1", "c2", "z1")}
old_cls = {"EC0001": {"members": ["a1", "a2"]}, "EC0002": {"members": ["b1", "b2"]}, "EC0003": {"members": ["c1"]}, "EC0004": {"members": ["z1"]}}
old_v = {"classes": {"EC0001": {"verdict": "signed", "by": ["a1"]}, "EC0002": {"verdict": "no_dep", "by": [], "tried": ["b1", "b2"]},
                     "EC0003": {"verdict": "signed", "by": ["c1"]}, "EC0004": {"verdict": "waived", "by": []}},
         "candidates": {"a1": {"verdict": "dep", "class_id": "EC0001"}, "a2": {"verdict": "inferred:signed", "class_id": "EC0001"},
                        "b1": {"verdict": "no_dep", "class_id": "EC0002"}, "b2": {"verdict": "no_dep", "class_id": "EC0002"},
                        "c1": {"verdict": "dep", "class_id": "EC0003"}, "z1": {"verdict": "inferred:waived", "class_id": "EC0004"},
                        "gone": {"verdict": "dep", "class_id": "EC0009"}}}
new = {"EC0001": {"order": ["a1", "b1", "a2", "b2"], "members": ["a1", "a2", "b1", "b2"], "mode": "rep_review", "review": "b1", "subs": {}},
       "EC0002": {"order": ["c1", "c2"], "members": ["c1", "c2"], "mode": "rep_review", "review": "c2", "subs": {}},
       "EC0003": {"order": ["z1"], "members": ["z1"], "mode": "single", "subs": {}}}
new = SC.keep_ids(new, old_cls)
ck("成员集合不变的类沿用旧类号(豁免挂在类号上)", "EC0004" in new and new["EC0004"]["members"] == ["z1"] and set(new) == {"EC0004", "EC0005", "EC0006"}, sorted(new))
nv, rep = SC.carry(new, old_v, list(cm.values()), old_cls)
kN1 = next(k for k, v in new.items() if "a1" in v["members"]); kN2 = next(k for k, v in new.items() if "c1" in v["members"])
ck("旧结论有正有负 → 按旧等价类展开(subs = 旧类)", new[kN1]["mode"] == "expanded" and set(new[kN1]["subs"]) == {"old:EC0001", "old:EC0002"}, new[kN1])
ck("展开后旧 signed 类成员仍 signed、旧 no_dep 类成员仍 no_dep", nv["candidates"]["a2"]["verdict"] == "inferred:signed" and nv["candidates"]["b2"]["verdict"] == "no_dep"
   and nv["classes"][kN1]["verdict"] == "signed", (nv["candidates"], nv["classes"].get(kN1)))
ck("只差复核的类 pending,代表位是已签成员,旧推断结论留着", kN2 not in nv["classes"] and new[kN2]["order"][0] == "c1", nv["classes"].get(kN2))
ck("成员不变的豁免类结论原样搬", nv["classes"]["EC0004"]["verdict"] == "waived" and rep["waived_lost"] == [], (nv["classes"].get("EC0004"), rep))
ck("继承报告:旧已结论 3 类全部 preserved、changed = 0;新类 1 个待复核", rep["old_concluded"] == 3 and not rep["changed"] and rep["preserved"] == 3 and rep["new_pending"] == 1, rep)
ck("离线判定与签收同一判法:两条直接结论一致 → 结案", SC.decide({"order": ["b1", "b2"], "mode": "rep_review", "review": "b2"}, SC.direct_verdicts(old_v), cm)["verdict"] == "no_dep")
ck("离线判定判不出 → None(要签)", SC.decide({"order": ["c2"], "mode": "single"}, {}, cm) is None)

GA = tempfile.mkdtemp(prefix="mf_scale_ga_"); TMP.append(GA); os.environ["MONTAGE_GATE_APPROVALS"] = GA
def mkcls(n, mode="single"):
    return {"EC%04d" % i: {"order": ["c%d" % i], "members": ["c%d" % i], "mode": mode, "writer_group": "g%d" % (i % 3), "family": "RF:x", "rep": "c%d" % i}
            for i in range(1, n + 1)}
appb = mkapp(n_cells=10)
cands_b = [{"cid": "c%d" % i, "writer": "*::w%d" % i, "writer_entity": "cell", "sources": ["combo"]} for i in range(1, 41)]
b = SC.budget(appb, 10, "sign", classes=mkcls(12), cands=cands_b, verdicts={})
ck("待签类 12 > 功能格 10 → 拦,带诊断(写端 / 读者 / 来源 top)", b["blocked"] and not b["approved"] and any("功能格数" in r for r in b["reasons"]) and b["diagnostics"]["top_writers"], b)
b = SC.budget(appb, 10, "sign", classes=mkcls(8), cands=cands_b, verdicts={})
ck("待签类 8 ≤ 功能格 10、估时很短 → 不拦", not b["blocked"], b["reasons"])
tc = json.load(open(os.path.join(appb, "tier_config.json"))); tc["deps_cfg"] = {"scale": {"trip_sec": 3600}}; json.dump(tc, open(os.path.join(appb, "tier_config.json"), "w"))
b = SC.budget(appb, 2, "sign", classes=mkcls(8), cands=cands_b, verdicts={})
ck("估时 > 2 h → 拦(8 条 × 2.6 趟 × 3600 s ÷ 2 workers)", b["blocked"] and any("估时" in r for r in b["reasons"]), b)
b = SC.budget(appb, 10, "sign", classes=mkcls(12), cands=cands_b, verdicts={"classes": {"EC0001": {"verdict": "signed"}, "EC0002": {"verdict": "no_dep"}, "EC0003": {"verdict": "signed"}}})
ck("签收入口只数未结论的类(12 − 3 = 9 ≤ 10)", not any("功能格数" in r for r in b["reasons"]) and b["pending_classes"] == 9, b["reasons"])
b = SC.budget(appb, 10, "gate", classes=mkcls(12), cands=cands_b, verdicts={"classes": {"EC0001": {"verdict": "signed"}, "EC0002": {"verdict": "no_dep"}, "EC0003": {"verdict": "signed"}}})
ck("门1b 同一口径:只数未结论的类(12 − 3 = 9 ≤ 10,签完的不算)", not any("功能格数" in r for r in b["reasons"]) and b["pending_classes"] == 9, b["reasons"])
allv = {"classes": {"EC%04d" % i: {"verdict": ("signed", "no_dep", "waived", "absent")[i % 4]} for i in range(1, 31)}}
for m_ in ("sign", "gate"):
    b = SC.budget(appb, 10, m_, classes=mkcls(30), cands=cands_b, verdicts=allv)
    ck("%s:30 类全部有结论(signed / no_dep / waived / absent)> 功能格 10 → 不拦、估时 0" % m_,
       not b["blocked"] and b["pending_classes"] == 0 and b["est_signs"] == 0 and b["to_sign_classes"] == 30, b)
carried = {"classes": dict({"EC%04d" % i: {"verdict": "signed", "carried": "same_members", "from_class": "EC9%03d" % i} for i in range(1, 8)},
                           EC0008={"verdict": "no_dep", "carried": True})}
b = SC.budget(appb, 10, "gate", classes=mkcls(18), cands=cands_b, verdicts=carried)
ck("继承来的结论(carry)也不算:18 − 8 = 10 ≤ 10 → 类数条件不拦", not any("功能格数" in r for r in b["reasons"]) and b["pending_classes"] == 10, b)
b = SC.budget(appb, 10, "gate", classes=mkcls(30), cands=cands_b, verdicts={"classes": {"EC%04d" % i: {"verdict": "signed"} for i in range(1, 20)}})
ck("还有 11 类未结论 > 功能格 10 → 门1b 照拦(数的是未结论)", b["blocked"] and any("未结论待签等价类 11" in r for r in b["reasons"]), b["reasons"])
b = SC.budget(appb, 10, "gate", classes=mkcls(30), cands=cands_b, verdicts={"classes": {"EC%04d" % i: {"verdict": "pending"} for i in range(1, 31)}})
ck("verdict = pending 不算结论", b["pending_classes"] == 30 and b["blocked"], b)
mh0 = SC.budget(appb, 10, "gate", classes=dict(mkcls(30), _meta={"granularity": "family"}), cands=cands_b, verdicts=allv)["merge_health"]
ck("归并健康度口径不变:仍按整个待签集合(30 类)算", mh0["to_sign_classes"] == 30, mh0)
tc["deps_cfg"]["scale"]["max_hours"] = 100; json.dump(tc, open(os.path.join(appb, "tier_config.json"), "w"))
ck("闸门阈值(max_hours 等)写在 app 的 tier_config 里不生效", SC.config(appb)["max_hours"] == 2.0 and SC.config(appb)["trip_sec"] == 3600)
json.dump({"sign_budget": {"decision": "standards/POLICY.md", "by": "test"}}, open(os.path.join(appb, "deps", "gate_approvals.json"), "w"))
ck("app 目录里自己写的批准不认", not SC.budget(appb, 10, "sign", classes=mkcls(12), cands=cands_b, verdicts={})["approved"])
json.dump({"sign_budget": {"decision": "standards/POLICY.md", "by": "ctl", "max_classes": 15}}, open(os.path.join(GA, os.path.basename(appb) + ".json"), "w"))
ck("人工复核批准(指向 standards/ 存在的文件)→ approved", SC.budget(appb, 10, "sign", classes=mkcls(12), cands=cands_b, verdicts={})["approved"])
ck("批准带 max_classes,规模超了就失效", not SC.budget(appb, 10, "sign", classes=mkcls(16), cands=cands_b, verdicts={})["approved"])
json.dump({"sign_budget": {"decision": "standards/不存在.md", "by": "ctl"}}, open(os.path.join(GA, os.path.basename(appb) + ".json"), "w"))
ck("批准指向不存在的 standards 文件 → 不认", not SC.budget(appb, 10, "sign", classes=mkcls(12), cands=cands_b, verdicts={})["approved"])
cl_h = dict(mkcls(40), _meta={"granularity": "family"})
mh = SC.merge_health(appb, cl_h, cands_b)
ck("待签类 / 写端 = 40 / 40 > 0.8 → 只告警,不判 merge_degraded(规则要求)", not mh["degraded"] and mh["warn"] and mh["classes_per_writer"] == 1.0, mh)
cands_ne = [dict(c, writer_entity=None) for c in cands_b]
mh = SC.merge_health(appb, dict(mkcls(10), _meta={"granularity": "family"}), cands_ne)
ck("写端挂到实体 < 50% → merge_degraded", mh["degraded"] and any("实体" in w for w in mh["why"]), mh)
mh = SC.merge_health(appb, dict(mkcls(10), _meta={"granularity": "family"}), cands_b[:4])
ck("待签类 < 30 不看比值(玩具 app)", not mh["degraded"], mh)
appth = mkapp(form="tool_hub", n_cells=300)
mh = SC.merge_health(appth, dict(mkcls(10), _meta={"granularity": "op"}), cands_ne)
ck("tool_hub 不看挂实体比例(一个工具就是一个实体)", not mh["degraded"], mh)
appsa = mkapp(form="saas", n_cells=300)
ck("SaaS 不归并 → 不适用", SC.merge_health(appsa, {"_meta": {"granularity": "none"}}, cands_b)["applicable"] is False)


appc = mkapp(form="single_webapp")
for i, pg in enumerate(("CSV", "HTML", "LaTeX")):
    s1 = {"page": pg, "cells": "a", "cellStyles": "", "output": "x"}; s2 = dict(s1, cellStyles="bold", output="y")
    json.dump({"ctrl_id": "P%d" % i, "s1": s1, "s2": s2, "act": [{"op": "click", "args": {"id": "k%d" % i}}], "setup": []}, open(os.path.join(appc, "exploration", "probe_log", "P%d.json" % i), "w"))
json.dump({"controls": {"K%d" % i: {"conclusion": "effect", "units": ["CSV::click:k%d" % i], "effect_fields": ["cellStyles"], "receipt": "exploration/probe_log/P%d.json" % i}
                        for i in range(4) if os.path.exists(os.path.join(appc, "exploration", "probe_log", "P%d.json" % min(i, 2)))}},
          open(os.path.join(appc, "exploration", "controls.json"), "w"))
Vc = CA.learn_views(appc); json.dump({"views": Vc}, open(os.path.join(appc, "deps", "read_views.json"), "w"))
pin = CA.cid_of("CSV::click:k0", "LaTeX@reload", None)
json.dump({"candidates": {pin: {"verdict": "no_dep", "runs": 3}}, "classes": {}}, open(os.path.join(appc, "deps", "verdicts.json"), "w"))
kept, removed, stc = CA.build(appc)
rl = [e for e in kept if e["distance"] == "reload"]
ck("单一 web app 缺省封顶(forms.json combo_view_cap=3),被封的记 cap_skipped", stc["combo_view_cap"] == 3 and stc["cap_skipped"] > 0, stc)
ck("刷新视图按读者族留:3 个格式刷新视图同族,3 个写端 × 3 = 9 条 → 远少于 9", len(rl) < 9 and len(rl) >= 3, len(rl))
ck("每个读视图至少留 1 个候选", {e["reader_view"] for e in kept} == set(Vc), sorted({e["reader_view"] for e in kept}))
ck("已签候选不被封顶剔除", pin in {e["cid"] for e in kept} and stc["cap_pinned_signed"] == 1)
ck("候选带 writer_entity / writer_attr(实体挂接前移)", all("writer_entity" in e and "writer_attr" in e for e in kept))
cl_c = CL.main(["--app", appc])
clj = json.load(open(os.path.join(appc, "deps", "classes.json")))
ck("classes.py 缺省粒度 family,_families 可审计,继承报告落盘", clj["_meta"]["granularity"] == "family" and clj.get("_families") and os.path.exists(os.path.join(appc, "deps", "carry_report.json")), clj["_meta"])

appg = mkapp(views={"CSV": V("CSV"), "HTML": V("HTML")})
gc = [dict(sc("r", "CSV"), distance="other_view"), dict(sc("v", "HTML"), distance="other_view"), dict(sc("w", "HTML"), distance="other_view")]
with open(os.path.join(appg, "deps", "candidates.jsonl"), "w") as f:
    for c in gc: f.write(json.dumps(c) + "\n")
json.dump({"EC0001": {"members": ["r", "v", "w"], "order": ["r", "v", "w"], "rep": "r"}}, open(os.path.join(appg, "deps", "classes.json"), "w"))
json.dump({"candidates": {"r": {"verdict": "dep", "receipts": []}, "v": {"verdict": "no_dep"}, "w": {"verdict": "inferred:no_dep", "by": []}},
           "classes": {"EC0001": {"verdict": "signed", "by": ["r"], "expanded": {}}}}, open(os.path.join(appg, "deps", "verdicts.json"), "w"))
G = GR.build(appg)
ck("类 signed、但成员候选级是 inferred:no_dep(展开后的不成立子类)→ 不成边", set(G["edges"]) == {"r"}, sorted(G["edges"]))

vC = {"Tasks": {"page": "Tasks", "proj_fields": ["task_titles", "task_page"], "kind": "view"},
      "Settings": {"page": "Settings", "proj_fields": ["ui_settings_checks", "setting_tab"], "kind": "view"}}
appC = mkapp(form="native", views=vC)
def cc_(cid, w, view, src=("combo",)):
    return {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": vC[view]["proj_fields"], "distance": "other_view", "sources": list(src),
            "evidence": {}, "setup_steps": [], "write_steps": [{"op": "w", "args": {}}], "read_steps": [], "writer_entity": "task", "writer_attr": ["task_titles"]}
CC = [cc_("t1", "main::task_add", "Tasks"), cc_("s1", "main::task_add", "Settings"), cc_("s2", "main::task_rename", "Settings"),
      cc_("s3", "main::task_delete", "Settings"), cc_("f1", "main::task_move", "Settings", ("combo", "footprint")),
      cc_("d1", "main::task_pin", "Settings", ("combo", "driver_op")), dict(cc_("n1", "main::ui_x", "Settings"), writer_entity=None)]
clC, smC = SC.build_family_classes(appC, CC)
st = smC["entity_irrelevant_stats"]; dropped = {r["cid"] for r in smC["entity_irrelevant"]}
inC = {m for v in clC.values() for m in v["members"]}
ck("C:只来自 combo、读者族不投影写端实体(task)字段 → 判不相关;每个写端组抽 1 条照签,其余剔", st["classified"] == 3 and len(dropped) == 2 and len(st["spot_checks"]) == 1, st)
ck("C:读者族投影了实体字段的、有 footprint / driver_op 证据的、写端挂不上实体的都不剔", {"t1", "f1", "d1", "n1"} <= inC, sorted(inC))
spot = list(st["spot_checks"].values())[0]["cid"]
ck("C:抽检候选进类且类带 spot_check;剔掉的记 entity_irrelevant 记录", spot in inC and any(v.get("spot_check") for v in clC.values() if spot in v["members"])
   and all(r["spot_check"] == spot for r in smC["entity_irrelevant"]))
other = sorted(dropped)[0]
clP, smP = SC.build_family_classes(appC, CC, pinned={other})
ck("C:已有结论的候选不剔", other in {m for v in clP.values() for m in v["members"]})
clN, smN = SC.build_family_classes(appC, CC, prior={spot: {"verdict": "no_dep"}})
ck("C:抽检签出 no_dep → 照旧剔其余(抽检就是这条)", list(smN["entity_irrelevant_stats"]["spot_checks"].values())[0]["src"] == "already_signed" and len(smN["entity_irrelevant"]) == 2)
clD, smD = SC.build_family_classes(appC, CC, prior={spot: {"verdict": "dep"}})
ck("C:抽检签出 dep → 整组展开(不剔)", not smD["entity_irrelevant"] and smD["entity_irrelevant_stats"]["groups_expanded"], smD["entity_irrelevant_stats"])
ck("C:统计误剔率口径(判不相关里已签 / dep 数)", smD["entity_irrelevant_stats"]["classified_signed"] == 1 and smD["entity_irrelevant_stats"]["classified_dep"] == 1)
tcC = json.load(open(os.path.join(appC, "tier_config.json"))); tcC["deps_cfg"] = {"scale": {"entity_filter": False}}; json.dump(tcC, open(os.path.join(appC, "tier_config.json"), "w"))
ck("C:deps_cfg.scale.entity_filter=false 可关", not SC.build_family_classes(appC, CC)[1]["entity_irrelevant"])

vR = {"Tasks@reload": {"page": "Tasks", "proj_fields": ["task_titles", "task_page"], "kind": "reload"},
      "Focus@reload": {"page": "Focus", "proj_fields": ["focus_state", "focus_mode"], "kind": "reload"},
      "Set@reload": {"page": "Set", "proj_fields": ["setting_tab", "ui_settings_checks"], "kind": "reload"}}
def rc(cid, w, view, ent="task"):
    return {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": vR[view]["proj_fields"], "distance": "reload",
            "sources": ["combo", "footprint"], "evidence": {}, "setup_steps": [], "write_steps": [{"op": "w", "args": {}}], "read_steps": [],
            "writer_entity": ent, "writer_attr": ["task_titles"]}
RCs = []
for i in range(12):
    RCs += [rc("a%dT" % i, "main::task_op%d" % i, "Tasks@reload", ent="task%d" % i if i else "task"), rc("a%dF" % i, "main::task_op%d" % i, "Focus@reload", ent="task%d" % i if i else "task"),
            rc("a%dS" % i, "main::task_op%d" % i, "Set@reload", ent="task%d" % i if i else "task")]
appR = mkapp(form="native", views=vR)
ck("刷新去重缺省关;tier_config 里打开不生效(要人工复核批准)", not SC.config(appR)["reload_dedup"] and not SC.build_family_classes(appR, RCs)[1]["reload_dedup"])
json.dump({"reload_dedup": {"decision": "standards/POLICY.md", "by": "ctl"}}, open(os.path.join(GA, os.path.basename(appR) + ".json"), "w"))
ck("人工复核 gate_approvals 批准 reload_dedup → 打开", SC.config(appR)["reload_dedup"])
clR, smR = SC.build_family_classes(appR, RCs)
rs = smR["reload_dedup_stats"]; dr = {r["cid"] for r in smR["reload_dedup"]}
inR = {m for v in clR.values() for m in v["members"]}
ck("刷新去重:每个写端组只留 1 个刷新族(投影写端实体字段的 Tasks@reload)", "a0T" in inR and "a0F" in dr and "a0S" in dr, sorted(inR)[:6])
ck("刷新去重:每 10 个被剔的写端组抽 1 条照签(12 组 → 2 条抽检)", len(rs["spot_checks"]) == 2 and all(v["cid"] in inR for v in rs["spot_checks"].values()), rs["spot_checks"])
ck("刷新去重:剔掉的记 reload_dedup(带留下的族、留下的候选、抽检)", all(r["kept_family"] and r["kept"] for r in smR["reload_dedup"]))
clR2, smR2 = SC.build_family_classes(appR, RCs, prior={"a0T": {"verdict": "no_dep"}, "a0F": {"verdict": "dep"}})
ck("刷新去重:已签刷新候选跨族结论不一致 → 整组展开,并计入风险统计", "a0S" in {m for v in clR2.values() for m in v["members"]}
   and smR2["reload_dedup_stats"]["signed_inconsistent_groups"], smR2["reload_dedup_stats"])
clR3, smR3 = SC.build_family_classes(appR, RCs, pinned={"a1S"})
ck("刷新去重:已有结论的候选不剔", "a1S" in {m for v in clR3.values() for m in v["members"]})
clR4, smR4 = SC.build_family_classes(appR, RCs, prior={"a2F": {"verdict": "no_dep"}})
ck("刷新去重:都不投影实体时,优先留已有结论的族", any(r["kept_family"] == SC.families_of_app(appR)[0]["Focus@reload"] for r in smR4["reload_dedup"] if r["group"].startswith("task2")),
   [(r["group"], r["kept_family"]) for r in smR4["reload_dedup"] if r["group"].startswith("task2")])

for d in TMP: shutil.rmtree(d, ignore_errors=True)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_scale: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
