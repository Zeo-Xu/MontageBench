#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import copy, json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake as F                                   # noqa: F401  (sys.path)
import statemodel as SM, factorize as FZ, scale as SC
sys.path.insert(0, os.path.join(F.T, "gates")); sys.path.insert(0, os.path.join(F.T, "showcase"))
import sm_coverage as SMC, sm_merge as MG, patterns as PT
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
def J(p): return json.load(open(p, encoding="utf-8"))
def W(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False)
def WL(p, rows):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")

VIEWS = {"main": {"page": "main", "kind": "view", "proj_fields": ["task_titles", "tag_rows", "date_labels"], "read_steps": []},
         "main@reload": {"page": "main", "kind": "reload", "proj_fields": ["task_titles", "tag_rows", "date_labels"], "read_steps": [{"op": "reload", "args": {}}]},
         "view:Trash": {"page": "view:Trash", "kind": "view", "proj_fields": ["trash_titles"], "read_steps": [{"op": "task_nav", "args": {"view": "Trash"}}]},
         "view:Done": {"page": "view:Done", "kind": "view", "proj_fields": ["done_titles"], "read_steps": [{"op": "task_nav", "args": {"view": "Done"}}]}}


def model():
    return {"version": "statemodel/1.0", "app": "synth",
            "entities": {
                "task": {"name": "任务", "kind": "record", "machines": {
                    "exist": {"states": {"none": "无", "present": "有"}, "persist": True, "reads": {"R_main": ["task_titles"]},
                              "transitions": [{"id": "task.add", "from": "none", "to": "present", "writers": ["task_add"]}]},
                    "status": {"states": {"active": "进行中", "completed": "完成", "trashed": "回收站"}, "persist": True, "status": True,
                               "reads": {"R_main": ["task_titles"], "R_trash": None, "R_done": None},
                               "transitions": [
                                   {"id": "st.complete", "from": "active", "to": "completed", "writers": ["task_complete"], "only_readers": ["R_main", "R_done"]},
                                   {"id": "st.delete", "from": "active", "to": "trashed", "writers": ["task_delete", "ui_menu:Delete"], "only_readers": ["R_main", "R_trash"]},
                                   {"id": "st.restore", "from": "trashed", "to": "active", "writers": ["task_restore"], "only_readers": ["R_main", "R_trash"],
                                    "setup": "先删一条"}],
                               "gated": [{"id": "G.restore", "op": "task_restore", "requires": "trashed", "writers": ["task_delete"], "reader": "R_trash",
                                          "read_via": "task_restore", "note": "只有回收站里的能恢复"}]},
                    "tags": {"states": {"untagged": "无", "tagged": "有"}, "persist": None, "reads": {"R_tags": None},
                             "transitions": [{"id": "task.tag", "from": "untagged", "to": "tagged", "writers": ["tag_assign"]}]}}},
                "tag": {"name": "标签", "kind": "record", "machines": {
                    "exist": {"states": {"present": "有", "none": "无"}, "persist": True, "reads": {},
                              "transitions": [{"id": "tag.delete", "from": "present", "to": "none", "writers": ["tag_delete"]}]}}}},
            "readers": {"R_main": {"name": "主列表", "view": "main", "fields": ["task_titles"]},
                        "R_tags": {"name": "行标签", "view": "main", "fields": ["tag_rows"], "page_nav": []},
                        "R_trash": {"name": "回收站", "view": "view:Trash", "fields": ["trash_titles"]},
                        "R_done": {"name": "已完成", "view": "view:Done", "fields": ["done_titles"]},
                        "R_dates": {"name": "行日期", "view": "main", "fields": ["date_labels"]}},
            "reload_views": {"main": "main@reload"},
            "relations": [{"id": "R1", "kind": "m2m", "parent": "tag", "child": "task", "via": "tag_rows"}],
            "cascades": [{"id": "C.tag_delete", "trigger": "tag.delete", "rel": "R1", "readers": ["R_tags"], "effect": "删标签 → 任务行标签消失", "pattern": "DP-11",
                          "setup": "任务挂该标签", "setup_steps": [{"op": "tag_assign", "args": {"tag": "t1"}}]}],
            "settings": [{"id": "S.date", "writers": ["setting_checkbox:DateToggle"], "readers": ["R_dates"], "read_via": "task_add", "effect": "日期识别 × 快速添加", "pattern": "DP-09"},
                         {"id": "S.show", "writers": ["view_show_details"], "readers": ["R_main"], "effect": "显示详情开关", "pattern": "DP-06"}],
            "constraints": [{"entity": "task", "field": "title", "kind": "max_len", "value": 255, "note": "held-out 素材"}],
            "ui_ops": ["task_nav"], "nav_read_steps": ["task_nav"]}


def cand(cid, w, view, src=("combo",), setup=None, ws=None, rs=None):
    v = VIEWS[view]
    return {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": list(v["proj_fields"]),
            "distance": "same_page" if view == "main" else ("reload" if "@reload" in view else "other_view"), "sources": list(src), "evidence": {},
            "setup_steps": setup if setup is not None else [{"op": "task_add", "args": {"title": "a"}}], "write_steps": ws or [{"op": w.split("::")[1].split(":")[0], "args": {"ref": "t1"}}],
            "read_steps": rs if rs is not None else list(v["read_steps"]) if view != "main" else [], "steps_todo": False}


def make_app(d, form="native", with_model=True, pattern_probes=0, reload_receipt=False):
    W(os.path.join(d, "tier_config.json"), {"form": form})
    W(os.path.join(d, "deps", "read_views.json"), {"views": VIEWS})
    W(os.path.join(d, "mech", "ops.json"), ["task_add", "task_complete", "task_delete", "task_restore", "tag_assign", "tag_delete", "task_nav", "reload",
                                             "setting_checkbox", "view_show_details", "ui_menu"])
    kept = [cand("K1", "*::task_delete", "main"), cand("K2", "*::task_restore", "main"), cand("K3", "*::task_restore", "main@reload"),
            cand("K4", "*::task_complete", "main"), cand("K5", "*::tag_delete", "main")]
    for i in range(pattern_probes):
        kept.append(cand("P%d" % i, "*::task_complete", "main@reload", src=("pattern:DP-27",)))
    capped = [dict(cand("C1", "*::task_delete", "view:Trash"), cap="combo_view_cap=3")]
    WL(os.path.join(d, "deps", "candidates.jsonl"), kept); WL(os.path.join(d, "deps", "cap_skipped.jsonl"), capped)
    V = {"candidates": {"K3": {"verdict": "no_dep", "runs": 2}}, "classes": {}}
    W(os.path.join(d, "deps", "verdicts.json"), V)
    os.makedirs(os.path.join(d, "deps", "sign_log"), exist_ok=True)
    W(os.path.join(d, "deps", "sign_log", "K3.json"), {"cid": "K3", "writer": "*::task_restore", "reader_view": "main@reload", "verdict": "no_dep", "diff": [],
                                                       "R0": {"task_titles": ["a"]}, "R1": {"task_titles": ["a"]}})
    if reload_receipt:
        W(os.path.join(d, "deps", "sign_log", "KR.json"), {"cid": "KR", "writer": "*::task_complete", "reader_view": "main@reload", "verdict": "dep", "diff": ["task_titles"],
                                                           "R0": {"task_titles": ["a"]}, "R1": {"task_titles": []}})
    if with_model: W(os.path.join(d, "deps", "statemodel.json"), model())
    return kept, capped


def run_aug(d):
    V = J(os.path.join(d, "deps", "read_views.json"))["views"]
    kept = [json.loads(l) for l in open(os.path.join(d, "deps", "candidates.jsonl"))]
    cap = [json.loads(l) for l in open(os.path.join(d, "deps", "cap_skipped.jsonl"))]
    return SM.augment(d, copy.deepcopy(kept), copy.deepcopy(cap), V, {}), kept, cap


with tempfile.TemporaryDirectory(dir="/tmp") as root:
    e, w, s = SM.check_model(model())
    ck("check:合成模型无结构错误", not e, e)
    ck("check:规模统计(2 实体 / 4 状态机 / 6 转移 / 1 门控 / 1 连带 / 2 设置 / 1 约束)",
       (s.get("entities"), s.get("machines"), s.get("transitions"), s.get("gated"), s.get("cascades"), s.get("settings"), s.get("constraints")) == (2, 4, 6, 1, 1, 2, 1), s)
    bad = model(); bad["cascades"][0]["trigger"] = "nope"; bad["entities"]["task"]["machines"]["exist"]["reads"]["R_x"] = None
    bad["settings"][0]["kind"] = "cond_write"; del bad["settings"][0]["read_via"]; bad["constraints"][0]["kind"] = "weird"
    e, w, s = SM.check_model(bad)
    ck("check:错 trigger / 不存在的读者 / cond_write 缺 read_via / constraints.kind 非法都报错",
       any("trigger" in x for x in e) and any("R_x" in x for x in e) and any("read_via" in x for x in e) and any("constraints" in x for x in e), e)

    d0 = os.path.join(root, "a0"); make_app(d0, with_model=False)
    (k2, c2, st), kept, cap = run_aug(d0)
    ck("无 statemodel.json:augment 原样返回、不写报告", not st["enabled"] and json.dumps(k2, sort_keys=True) == json.dumps(kept, sort_keys=True) and len(c2) == len(cap)
       and not os.path.exists(os.path.join(d0, SM.GEN_REPORT)), st)
    ck("无 statemodel.json:覆盖提示不生效、排序键为 0", not SMC.compute(d0)["enabled"] and SMC.gap_rank(d0, {"target": {"writer": "*::task_delete"}}) == 0)

    ds = os.path.join(root, "as"); make_app(ds, form="saas")
    (k2, c2, st), kept, cap = run_aug(ds)
    ck("SaaS:statemodel.json 在也不生效(与两段式同口径)", not st["enabled"] and len(k2) == len(kept) and "SaaS" in str(st.get("why")) or "saas" in str(st.get("why")), st)

    dw = os.path.join(root, "aw"); make_app(dw, form="single_webapp")
    ck("单一 web app:缺省不读(profiles 两段式不适用)", not SM.applicable(dw)[0])
    W(os.path.join(dw, "tier_config.json"), {"form": "single_webapp", "deps_cfg": {"statemodel": True}})
    ck("单一 web app:tier_config.deps_cfg.statemodel = true 显式打开", SM.applicable(dw)[0] and SM.active(dw)[0] is not None)
    W(os.path.join(dw, "tier_config.json"), {"form": "native", "deps_cfg": {"statemodel": False}})
    ck("原生桌面:deps_cfg.statemodel = false 关", not SM.applicable(dw)[0])

    d1 = os.path.join(root, "a1"); make_app(d1)
    (k2, c2, st), kept, cap = run_aug(d1)
    km = {c["cid"]: c for c in k2}
    ck("augment 生效并写 deps/statemodel_gen.json", st["enabled"] and os.path.exists(os.path.join(d1, SM.GEN_REPORT)), st.get("why"))
    trash = [c for c in k2 if c["writer"] == "*::task_delete" and c["reader_view"] == "view:Trash"]
    ck("封顶剔掉的同边(task_delete → 回收站)放回,带 statemodel 来源", trash and trash[0]["cid"] == "C1" and any(s.startswith("statemodel:") for s in trash[0]["sources"])
       and not any(c["cid"] == "C1" for c in c2), [c["cid"] for c in trash])
    ck("已有同边(task_delete → main)只追加 sources,不加新行", "statemodel:a" in km["K1"]["sources"] and sum(1 for c in k2 if c["writer"] == "*::task_delete" and c["reader_view"] == "main") == 1,
       km["K1"]["sources"])
    new = [c for c in k2 if c["cid"].startswith("S")]
    ck("新建候选:sources = statemodel:<类型>、sm_group、目标字段", new and all(c.get("sm_group") and c["sources"][0].startswith("statemodel:") and c.get("target_fields") for c in new),
       [(c["cid"], c["sources"]) for c in new])
    tdone = [c for c in k2 if c["writer"] == "*::task_complete" and c["reader_view"] == "view:Done"]
    ck("a 类:完成 → 已完成页(没有候选的写端 × 状态页)新建", tdone and tdone[0]["read_steps"] == [{"op": "task_nav", "args": {"view": "Done"}}], tdone)
    ck("c 类:删标签 → 行标签,铺垫带模型给的 setup_steps", any(c["writer"] == "*::tag_delete" and "statemodel:c" in c["sources"] and {"op": "tag_assign", "args": {"tag": "t1"}} in c["setup_steps"]
                                                       for c in k2), [c for c in k2 if c["writer"] == "*::tag_delete"])
    ck("d 条件 × 写进直接档:读步骤带 task_add", any("statemodel:d" in c["sources"] and c["statemodel_tier"] == "direct" and any(s["op"] == "task_add" for s in c["read_steps"]) for c in new),
       [(c["cid"], c["read_steps"]) for c in new if "statemodel:d" in c["sources"]])
    ck("ui_menu:Delete 写端零候选 → 按 '*::ui_menu:Delete' 新建并标 steps_todo", any(c["writer"] == "*::ui_menu:Delete" and c["steps_todo"] for c in new), [c["writer"] for c in new])
    ck("门控:未签的 task_restore 候选铺垫补上前置 task_delete;已签的不动",
       any(s["op"] == "task_delete" for s in km["K2"]["setup_steps"]) and not any(s["op"] == "task_delete" for s in km["K3"]["setup_steps"]) and "setup_patch" in km["K2"]["evidence"],
       (km["K2"]["setup_steps"], km["K3"]["setup_steps"]))
    pr = st["probe"]
    ck("查漏档 ≤5 组,选中的是 e(持久声明无回执)或纯开关 d", len(pr["picked"]) <= 5 and all(("@reload" in g) or g.startswith("S:S.show") for g in pr["picked"]), pr["picked"])
    gen_e = [h for h in SM.gen(SM.load(d1), SM.Ctx(d1))[0] if h["types"][0] == "e"]
    ck("e 规则:persist=true 没有同写端刷新回执 → probe,persist=null → default_no(不出候选)",
       any(h["tier"] == "probe" and h["persist_basis"] == "default_false" for h in gen_e) and all(h["tier"] != "known" for h in gen_e)
       and not any(h["writer"] == "tag_assign" and h["tier"] == "probe" for h in gen_e), [(h["writer"], h["tier"]) for h in gen_e])
    d2 = os.path.join(root, "a2"); make_app(d2, reload_receipt=True)
    gen_e2 = [h for h in SM.gen(SM.load(d2), SM.Ctx(d2))[0] if h["types"][0] == "e" and h["writer"] == "task_complete" and h["view"].startswith("main@reload")]
    ck("e 规则:同写端刷新回执作证 → known(persist_basis = receipt:KR)", gen_e2 and gen_e2[0]["tier"] == "known" and gen_e2[0]["persist_basis"] == "receipt:KR", gen_e2)
    d3 = os.path.join(root, "a3"); make_app(d3, pattern_probes=2)
    (k3, c3, st3), _, _ = run_aug(d3)
    ck("与模式库查漏共用每模式 ≤2:DP-27 已有 2 条定向探针 → e 查漏不选", not any("@reload" in g for g in st3["probe"]["picked"]), st3["probe"]["picked"])
    WL(os.path.join(d1, "deps", "candidates.jsonl"), k2)
    ck("patterns.plan 把状态模型查漏候选计入该模式的定向探针数", any(PT.sm_probe_pattern(c) for c in k2) and all(PT.sm_probe_pattern(c) in (None, "DP-27", "DP-06") for c in k2))

    c_sm = [c for c in k2 if c.get("sm_group")][0]
    c_cb = dict(c_sm); c_cb.pop("sm_group")
    ck("scale.family_key:sm_group 单独成类(不并进 combo 类)", SC.family_key(c_sm, {}, {}) != SC.family_key(c_cb, {}, {}) and SC.family_key(c_cb, {}, {})[:4] == SC.family_key(c_sm, {}, {})[:4])
    ck("scale.shallow_predict:状态模型候选不当浅依赖抽样", SC.shallow_predict(dict(c_sm, distance="same_page")) is False)

    M = SM.load(d1)
    ae = SM.attr_entries(M, ["*::task_delete", "*::task_restore", "*::tag_delete", "*::setting_checkbox:DateToggle", "*::ui_menu:Delete", "*::nothing"])
    ck("attr_entries:转移 → 实体.状态机=去向,src=statemodel、sm_gen", ae["*::task_delete"]["vc"] == "task.status=trashed" and ae["*::task_delete"]["src"] == "statemodel" and ae["*::task_delete"]["sm_gen"], ae.get("*::task_delete"))
    ck("attr_entries:门控 → prereq(恢复要先删)", ae["*::task_restore"].get("prereq") == ["G.restore"], ae.get("*::task_restore"))
    ck("attr_entries:连带 → 触发写端 side 落到子实体属性", ae["*::tag_delete"]["side"] and ae["*::tag_delete"]["side"][0].startswith("task.tags="), ae.get("*::tag_delete"))
    ck("attr_entries:设置写端 vc = setting.<id>=cond;statemodel 里没有的写端不登记",
       ae["*::setting_checkbox:DateToggle"]["vc"] == "setting.S_date=cond" and "*::nothing" not in ae and ae["*::ui_menu:Delete"]["vc"] == "task.status=trashed", ae)
    WL(os.path.join(d1, "deps", "candidates.jsonl"), k2)
    W(os.path.join(d1, "deps", "classes.json"), {"_families": {}, "_meta": {}})
    I = FZ.load_inputs(d1)
    prev = {"writers": {"*::task_complete": {"vc": "task.status=done_by_agent", "side": [], "src": "agent"},
                        "*::task_delete": {"vc": "task.status=stale", "side": [], "src": "statemodel", "sm_gen": True}}}
    am = FZ.build_attr_map(d1, I, prev)
    ck("build_attr_map:agent 手写条目保留、sm_gen 条目按 statemodel 重算、其余写端用 statemodel",
       am["writers"]["*::task_complete"]["vc"] == "task.status=done_by_agent" and am["writers"]["*::task_delete"]["vc"] == "task.status=trashed"
       and am["writers"]["*::tag_delete"]["src"] == "statemodel" and am.get("statemodel", {}).get("sha"), {w: e.get("vc") for w, e in am["writers"].items()})
    its = {x["cid"]: x for x in FZ.items_of(I, am)}
    smi = [x for cid, x in its.items() if (I["cmap"][cid]).get("sm_group")]
    ck("factorize.items_of:状态模型新建 / 变体候选的格子键带 sm:<组>(不和 combo 同格)", smi and all("|sm:" in x["ctx"] for x in smi)
       and all("|sm:" not in x["ctx"] for cid, x in its.items() if not I["cmap"][cid].get("sm_group")), [x["ctx"] for x in smi][:3])
    ck("build_attr_map:attr_map 没写 status 时用 statemodel status: true 的状态机", "task.status" in (am.get("status") or {}).get("attrs", []), am.get("status"))
    d0b = os.path.join(root, "a0b"); make_app(d0b, with_model=False); W(os.path.join(d0b, "deps", "classes.json"), {"_families": {}, "_meta": {}})
    am0 = FZ.build_attr_map(d0b, FZ.load_inputs(d0b), {})
    ck("无 statemodel:build_attr_map 全部 auto、没有 statemodel 段", all(e["src"] == "auto" for e in am0["writers"].values()) and am0.get("statemodel") is None, am0.get("statemodel"))

    WL(os.path.join(d1, "deps", "candidates.jsonl"), k2)
    vv = J(os.path.join(d1, "deps", "verdicts.json"))
    vv["candidates"].update({"C1": {"verdict": "dep"}, "K4": {"verdict": "dep"}, "K1": {"verdict": "inferred:predicted_dep"}})
    W(os.path.join(d1, "deps", "verdicts.json"), vv)
    W(os.path.join(d1, "tasks", "ledger.json"), [{"id": "S001", "src": "showcase", "clean_steps": [{"op": "task_add", "args": {}}, {"op": "task_complete", "args": {"ref": "t1"}}],
                                                  "tests": [{"id": "t", "logic": [{"kind": "value", "path": "task_titles", "op": "eq", "value": "$GT", "at": 2}]}]}])
    h = SMC.compute(d1)
    it = {x["id"]: x for x in h["items"]}
    ck("覆盖提示:task_delete → 回收站已签、没有展示题考过 → 提示目标", it["st.delete"]["signed"] and it["st.delete"]["hint"], it["st.delete"])
    ck("覆盖提示:task_complete 已签且展示题 S001 考过(写步之后断言目标字段)→ 不提示", it["st.complete"]["tested_by"] == ["S001"] and not it["st.complete"]["hint"], it["st.complete"])
    ck("覆盖提示:inferred 预测不算已签", "K1" in it["st.delete"]["predicted_cids"] and "K1" not in it["st.delete"]["signed_cids"], it["st.delete"])
    ck("覆盖提示写 logs/showcase/coverage_hints.json", os.path.exists(os.path.join(d1, SMC.OUT)) and h["stats"]["hint_targets"] >= 1, h["stats"])
    ck("gap_rank:写端是未考转移的缺口 0、其他 1", SMC.gap_rank(d1, {"target": {"writer": "*::task_delete"}}) == 0 and SMC.gap_rank(d1, {"target": {"writer": "*::task_complete"}}) == 1)
    deps = [{"dep_id": "x", "writer_op": "task_complete", "writer_page": "main"}, {"dep_id": "y", "writer_op": "task_delete", "writer_page": "main"}]
    ck("rank_deps:held-out 深依赖按未考转移排前(稳定)", [d["dep_id"] for d in SMC.rank_deps(d1, deps)] == ["y", "x"])
    bh = SMC.brief_hints(d1, ["*::task_delete"])
    ck("brief_hints:给出未考转移 + 软规则", bh and bh["untested_transitions"][0]["id"] == "st.delete" and "优先" in bh["rule"], bh)
    g2 = SMC.gate2_section(d1, write=False)
    ck("门2 一节:只给统计和告警", g2 and g2["stats"]["hint_targets"] >= 1 and g2["warn"], g2)
    ck("prompt_hint:英文一句", "Prefer" in SMC.prompt_hint(d1))
    import sc_common as SCm
    W(os.path.join(d1, "logs", "showcase", "gaps.json"), {"version": 1, "kind": "showcase", "gaps": {
        "dep:A": {"id": "dep:A", "type": "dep", "status": "open", "priority": 2, "n_attempts": 0, "opened": "2025-06-02 00:00:00", "target": {"writer": "*::task_complete"}, "log": [], "attempts": [], "tasks": []},
        "dep:B": {"id": "dep:B", "type": "dep", "status": "open", "priority": 2, "n_attempts": 0, "opened": "2025-06-02 00:00:01", "target": {"writer": "*::task_delete"}, "log": [], "attempts": [], "tasks": []}},
        "history": [], "dispatch_seq": 0})
    B = SCm.Book(d1); got = B.claim(1, "D1", types=["dep"])
    ck("展示层账本领缺口:同优先级内未考转移的缺口先领", [g["id"] for g in got] == ["dep:B"], [g["id"] for g in got])
    B0 = SCm.Book(d0); W(os.path.join(d0, "logs", "showcase", "gaps.json"), J(os.path.join(d1, "logs", "showcase", "gaps.json"))); B0 = SCm.Book(d0)
    ck("没有提示文件:领缺口顺序与改前一致(按 opened)", [g["id"] for g in B0.claim(1, "D1", types=["dep"])] == ["dep:A"])

    src = os.path.join(root, "trial"); dm = os.path.join(root, "am"); make_app(dm)
    rows = [{"cid": "SM_1", "app": "am", "hid": "V1", "types": ["a"], "writer": "*::task_delete", "reader_view": "view:Trash", "reader": "R_trash", "proj_fields": ["trash_titles"],
             "target_fields": ["trash_titles"], "distance": "other_view", "sources": ["statemodel:a"], "setup_steps": [], "write_steps": [{"op": "task_delete", "args": {}}], "read_steps": []},
            {"cid": "SM_2", "app": "am", "hid": "V2", "types": ["e"], "writer": "*::task_complete", "reader_view": "main@reload", "target_fields": ["done_titles"], "proj_fields": ["task_titles"]},
            {"cid": "SM_3", "app": "am", "hid": "V3", "types": ["b"], "writer": "*::task_restore", "reader_view": "main", "target_fields": ["task_titles"]},
            {"cid": "SM_4", "app": "am", "hid": "V4", "types": ["a"], "writer": "*::task_add", "reader_view": "main", "target_fields": ["trash_titles"]},
            {"cid": "XX_9", "app": "other", "hid": "V9", "types": ["a"], "writer": "*::x", "reader_view": "main", "target_fields": ["x"]}]
    WL(os.path.join(src, "candidates_trial.jsonl"), rows)
    for cid, v, diff in (("SM_1", "dep", ["task_trash_titles", "trash_titles"]), ("SM_2", "no_dep", []), ("SM_3", "probe_error", []), ("SM_4", "dep", ["task_titles"])):
        W(os.path.join(src, "am", "sign_log", cid + ".json"), {"cid": cid, "verdict": v, "diff": diff, "runs": 4, "baseline_ref": "deps/baselines/B1.json"})
    W(os.path.join(src, "am", "baselines", "B1.json"), {"R": {}})
    P = MG.plan(dm, src, app_name="am", prefix="SM_", verify=False)
    act = {x["cid"]: x["act"] for x in P["rows"]}
    ck("sm_merge 计划:dep 且目标字段变了 → 并;no_dep → 并;probe_error / 目标字段没变 → 不并;别的 app 不读",
       act == {"SM_1": "merge", "SM_2": "merge", "SM_3": "skip", "SM_4": "skip"}, act)
    ck("sm_merge dry-run 不动工作区", not any(c["cid"].startswith("SM_") for c in (json.loads(l) for l in open(os.path.join(dm, "deps", "candidates.jsonl")))))
    r = MG.apply(P)
    Vm = J(os.path.join(dm, "deps", "verdicts.json"))
    cm = [json.loads(l) for l in open(os.path.join(dm, "deps", "candidates.jsonl"))]
    ck("sm_merge --apply:候选追加(sm_group = trial:…)、回执原样复制、结论进 verdicts、基线复制、留备份",
       r["applied"] == 2 and Vm["candidates"]["SM_1"]["verdict"] == "dep" and Vm["candidates"]["SM_2"]["verdict"] == "no_dep"
       and os.path.exists(os.path.join(dm, "deps", "sign_log", "SM_1.json")) and os.path.exists(os.path.join(dm, "deps", "baselines", "B1.json"))
       and any(c["cid"] == "SM_1" and c["sm_group"] == "trial:V1" for c in cm) and any(f.startswith("verdicts.pre_smmerge_") for f in os.listdir(os.path.join(dm, "deps"))), r)
    P2 = MG.plan(dm, src, app_name="am", prefix="SM_", verify=False)
    ck("sm_merge 重跑:已并入的记 exists,不重复", {x["cid"]: x["act"] for x in P2["rows"]}.get("SM_1") == "exists")

    di = os.path.join(root, "ai"); make_app(di, with_model=False)
    sk = SM.init_skeleton(di)
    e, w, s = SM.check_model(sk, di)
    ck("init:骨架通过结构校验,实体 / 读者 / 转移都有", not e and s.get("entities", 0) >= 2 and s.get("transitions", 0) >= 3 and len(sk["readers"]) == 3, (e[:5], s))
    st_ = {t["id"]: t for _t, (_e, _m, t) in SM.transitions_of(sk).items()}
    ck("init:op 动词推转移(delete → exist:present→none,complete → status:active→completed)",
       any(t["writers"] == ["task_delete"] and t["to"] == "none" for t in st_.values()) and any(t["writers"] == ["task_complete"] and t["to"] == "completed" for t in st_.values()),
       list(st_)[:12])
    sk2 = copy.deepcopy(sk); sk2["entities"]["task"]["src"] = "agent"; sk2["entities"]["task"]["machines"] = {"x": {"states": {"a": "a"}, "src": "agent"}}
    mg = SM.merge_keep_agent(SM.init_skeleton(di), sk2)
    ck("init 重跑:src ≠ auto 的 agent 条目保留", mg["entities"]["task"]["machines"] == {"x": {"states": {"a": "a"}, "src": "agent"}})

bad = [r for r in R if not r[1]]
for n, ok, info in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  " + str(info)[:700]))
print("test_statemodel: %d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
