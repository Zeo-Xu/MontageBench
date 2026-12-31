#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import copy, json, os, shutil, subprocess, sys, tempfile
import test_env  # noqa
import heldout_common as HC, heldout_gate as HG, gapbook as GB
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
def jw(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(v, open(p, "w", encoding="utf-8"), ensure_ascii=False)

A, B = "calc/a", "calc/b"
TYPE = lambda v: {"op": "type_text", "args": {"id": "x", "text": v}}
CALC = {"op": "click", "args": {"id": "calc"}}
OPEN_B = {"op": "open", "args": {"page": B}}
RELOAD = {"op": "reload", "args": {}}


def mk_app(form="tool_hub", scope=True, full=False):
    app = tempfile.mkdtemp(prefix="hscope_", dir=os.environ.get("MONTAGE_TEST_TMP") or None)
    jw(os.path.join(app, "tier_config.json"), {"form": form, "heldout_enabled": True, "heldout_llm_review_required": False, "heldout_stub_calib": False,
                                              "nav_ops": ["open"], "lifecycle_ops": {"reload": "reload"}})
    if scope:
        jw(os.path.join(app, "exploration", "precrawl_scope.json"), {"full": full, "in_pages": [A], "out_pages": [B], "strat": "tool_hub"})
    L = [{"id": "T001", "clean_steps": [{"op": "open", "args": {"page": A}}, TYPE("5"), CALC]},
         {"id": "T002", "clean_steps": [OPEN_B, TYPE("7"), CALC, RELOAD]},
         {"id": "T003", "clean_steps": [{"op": "open", "args": {"page": A}}, TYPE("2"), CALC, OPEN_B, TYPE("3"), CALC]}]
    jw(os.path.join(app, "tasks", "ledger.json"), L)
    def states(t):
        S = [{"page": "home"}]; pg = "home"; x = None; out = None
        for st in t["clean_steps"]:
            if st["op"] == "open": pg = st["args"]["page"]; x = None; out = None
            elif st["op"] == "type_text": x = st["args"]["text"]
            elif st["op"] == "click": out = str(int(x) * (2 if pg == A else 3))
            s = {"page": pg, "heading": pg}
            if x is not None: s["in__x"] = x
            if out is not None: s["out__r"] = out
            S.append(s)
        return S
    for t in L:
        S = states(t)
        jw(os.path.join(app, "oracle_generation_probe", t["id"] + ".json"), {"runs": [{"states": S}, {"states": copy.deepcopy(S)}]})
    return app, L


def cat_of(L):
    cells = lambda pg, ids: {"controls": [HC.ctl_key(st) for st in (TYPE("1"), CALC)], "ops": {"type_text": {"n": 1, "args": {"id": {"kind": "enum", "seen": ["x"]}, "text": {"kind": "free", "seen": ["5"]}}},
                                                                                     "click": {"n": 1, "args": {"id": {"kind": "enum", "seen": ["calc"]}}}},
                             "result_fields": {"click": ["out__r"]}, "main_tasks": ids, "enter": [{"op": "open", "args": {"page": pg}}], "deps": ["dep text " + pg]}
    return {"page_field": "page", "pages": {A: cells(A, ["T001", "T003"]), B: cells(B, ["T002", "T003"])}, "lifecycle": ["reload"], "lifecycle_pages": {"reload": [B]},
            "deps": [{"dep_id": "EC1", "writer_page": A, "reader_page": A, "text": "dep text " + A, "depth": "mid"},
                     {"dep_id": "EC2", "writer_page": B, "reader_page": B, "text": "dep text " + B, "depth": "deep"},
                     {"dep_id": "EC3", "writer_page": A, "reader_page": B, "text": "dep a->b", "depth": "deep"}], "tokens": []}


tmp_apps = []
try:
    app, L = mk_app(); tmp_apps.append(app)
    sc = HC.heldout_scope(app)
    ck("① tool_hub + precrawl_scope → Scope", (sc is not None, sc.page_in(A) if sc else None, sc.page_in(B) if sc else None), (True, True, False))
    ck("① 页名带 @状态 / 两边都没有的页按范围内", (sc.page_in(B + "@x"), sc.page_in("calc/other")), (False, True))
    a2, _ = mk_app(form="saas"); tmp_apps.append(a2)
    ck("① 非 tool_hub(saas)→ None", HC.heldout_scope(a2), None)
    a3, _ = mk_app(scope=False); tmp_apps.append(a3)
    ck("① 没有 precrawl_scope → None", HC.heldout_scope(a3), None)
    a4, _ = mk_app(full=True); tmp_apps.append(a4)
    ck("① precrawl_scope.full → None", HC.heldout_scope(a4), None)
    ck("① heldout_scope_filter=false 关掉", HC.heldout_scope(app, {"form": "tool_hub", "heldout_scope_filter": False}), None)
    ck("① 形态别名 tool-hub 也认", HC.heldout_scope(app, {"form": "tool-hub"}) is not None, True)

    # ---------------------------------------------------------------- ② scope_catalog
    cat = cat_of(L); cat0 = copy.deepcopy(cat)
    c1 = HC.scope_catalog(cat, sc)
    ex = c1["scope_excluded"]
    ck("② 只剩范围内页", sorted(c1["pages"]), [A])
    ck("② 范围外页记原因 + 主干题 + 格", (ex["pages"][B]["why"], ex["pages"][B]["main_tasks"], ex["pages"][B]["cells"]), ("page_out_of_scope", ["T002", "T003"], sorted(cat0["pages"][B]["controls"])))
    ck("② 依赖:写页 / 读页在范围外的移出并记原因", (sorted(d["dep_id"] for d in c1["deps"]), {k: v["why"] for k, v in ex["deps"].items()}),
       (["EC1"], {"EC2": "writer_page_out_of_scope", "EC3": "reader_page_out_of_scope"}))
    ck("② 生命周期:只在范围外演示的移出", (c1["lifecycle"], ex["lifecycle"]["reload"]["why"]), ([], "only_demonstrated_on_out_of_scope_pages"))
    ck("② 只在范围外页的展示题(留冻结包)", ex["tasks_only_out_of_scope"], ["T002"])
    ck("② 计数", {k: ex["counts"][k] for k in ("pages_in", "pages_out", "main_task_refs_in", "main_task_refs_out", "deps_out", "lifecycle_out")},
       {"pages_in": 1, "pages_out": 1, "main_task_refs_in": 2, "main_task_refs_out": 2, "deps_out": 2, "lifecycle_out": 1})
    ck("② 不改入参", cat, cat0)
    c2 = HC.scope_catalog(c1, sc)
    ck("② 幂等(再过滤一遍不变)", json.dumps(c2, sort_keys=True), json.dumps(c1, sort_keys=True))
    ck("② scope=None → 原样", HC.scope_catalog(cat, None) is cat, True)
    c_nolp = dict(cat0); c_nolp.pop("lifecycle_pages")
    ck("② 没有 lifecycle_pages 的旧 catalog:生命周期不动", HC.scope_catalog(c_nolp, sc)["lifecycle"], ["reload"])

    def run_cat(a):
        r = subprocess.run([sys.executable, os.path.join(test_env.HELDOUT, "gen_heldout.py"), "catalog", "--app", a], capture_output=True, text=True, timeout=300)
        p = os.path.join(a, "exploration", "heldout", "catalog.json")
        return (json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None), r.stdout + r.stderr
    cA, outA = run_cat(app)
    if cA is None: R.append(("③ catalog 跑通", False, outA[-600:], "catalog.json"))
    else:
        ck("③ tool_hub:catalog 只剩范围内页", sorted(cA["pages"]), [A])
        ck("③ scope_excluded 记范围外页与原因", sorted((k, v["why"]) for k, v in cA["scope_excluded"]["pages"].items()), [(B, "page_out_of_scope")])
        ck("③ lifecycle_pages 写进 catalog;reload 只在范围外演示 → 移出", (cA.get("lifecycle_pages"), cA["lifecycle"], sorted(cA["scope_excluded"]["lifecycle"])), ({}, [], ["reload"]))
        ck("③ 打印范围过滤摘要", "held-out 范围过滤" in outA, True)
    cS, outS = run_cat(a2)
    if cS is None: R.append(("③ catalog 跑通(saas)", False, outS[-600:], "catalog.json"))
    else:
        ck("③ 非 tool_hub:两页都在、没有 scope_excluded、生命周期照旧", (sorted(cS["pages"]), "scope_excluded" in cS, cS["lifecycle"]), ([A, B], False, ["reload"]))

    tc = json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8"))
    _, G = HG.heldout_gate(app, L, tc, write_ledger=False, cat=copy.deepcopy(cat0), waiver={})
    units = G["tested"]["untested"]
    ck("④ 用到页分母只含范围内", (G["used"]["pages"], G["used"]["pages_missing"]), (1, [A]))
    ck("④ 用到格分母只含范围内页", all(c.startswith(A + "::") for c in G["used"]["cells_missing"]) and G["used"]["cells"] == len(G["used"]["cells_missing"]), True)
    ck("④ 测到单位没有范围外页", (bool(units), any(u.startswith(B + "::") for u in units)), (True, False))
    ck("④ 依赖分母只含范围内", (G["deps"]["total"], G["deps"]["missing"]), (1, ["EC1"]))
    ck("④ 生命周期只在范围外演示 → 不进用到", G["used"]["lifecycle_missing"], [])
    S_ = G["scope"]
    ck("④ 账本 scope 段", (S_["applied"], S_["pages_excluded"], S_["deps_excluded"], S_["lifecycle_excluded"], S_["demo_occ_out_of_scope"] > 0),
       (True, [B], ["EC2", "EC3"], ["reload"], True))
    tcS = dict(tc, form="saas")
    _, GS = HG.heldout_gate(a2, L, tcS, write_ledger=False, cat=copy.deepcopy(cat0), waiver={})
    ck("④ 非 tool_hub:两页、三条依赖、scope 不适用", (GS["used"]["pages"], GS["deps"]["total"], GS["scope"], any(u.startswith(B + "::") for u in GS["tested"]["untested"])),
       (2, 3, {"applied": False}, True))
    _, G2 = HG.heldout_gate(app, L, tc, write_ledger=False, cat=HC.scope_catalog(copy.deepcopy(cat0), sc), waiver={})
    ck("④ 过滤过的 catalog 进门结果相同", (G2["used"], G2["tested"]["units"], G2["deps"]), (G["used"], G["tested"]["units"], G["deps"]))
    ctx = HG.AppCtx(app, tc, cat=copy.deepcopy(cat0), ledger=L)
    ck("④ task_in_scope:只在范围外页的展示题 False,跨页题 True", (ctx.task_in_scope(L[0]), ctx.task_in_scope(L[1]), ctx.task_in_scope(L[2])), (True, False, True))

    jw(os.path.join(app, "exploration", "heldout", "catalog.json"), cat0)
    import heldout_gen as HGEN
    gctx = HGEN.Ctx(app)
    ck("⑤ 出题侧 Ctx 只看范围内页", (sorted(gctx.cat["pages"]), sorted(d["dep_id"] for d in gctx.cat["deps"])), ([A], ["EC1"]))
    gg = gctx.gaps()
    ck("⑤ gaps:页 / 依赖分母只含范围内,带 scope_excluded", (gg["summary"]["pages"], gg["summary"]["deep_deps"], gg["scope_excluded"]["pages"]), (1, 1, [B]))
    gs = HGEN.Ctx(a2) if os.path.exists(os.path.join(a2, "exploration", "heldout", "catalog.json")) else None
    if gs is not None: ck("⑤ 非 tool_hub 出题侧不变", (sorted(gs.cat["pages"]), getattr(gs, "scope", "x")), ([A, B], None))

    # ---------------------------------------------------------------- ⑥ gapbook
    gaps = {"used_page:%s" % A: {"type": "used_page", "target": {"page": A}}, "used_page:%s" % B: {"type": "used_page", "target": {"page": B}},
            "used_cell:%s::click:calc" % B: {"type": "used_cell", "target": {"page": B, "cell": "click:calc"}},
            "tested:%s::live" % B: {"type": "tested", "target": {"unit": "%s::live" % B}},
            "dep:EC2": {"type": "dep", "target": {"dep_id": "EC2"}}, "dep:EC1": {"type": "dep", "target": {"dep_id": "EC1"}},
            "used_life:reload": {"type": "used_life", "target": {"lifecycle": "reload"}},
            "tested:merged::click:calc::out__r": {"type": "tested", "target": {"unit": "merged::click:calc::out__r"}},
            "itype:A": {"type": "itype", "target": {"type": "A"}}}
    out = GB.scope_out_gaps(app, gaps, tc)
    ck("⑥ scope_out_gaps:范围外页 / 格 / 单位 / 依赖 / 生命周期", sorted(out),
       sorted(["used_page:%s" % B, "used_cell:%s::click:calc" % B, "tested:%s::live" % B, "dep:EC2", "used_life:reload"]))
    ck("⑥ 给了门账本:合并单位已不在 merges → 也退役", "tested:merged::click:calc::out__r" in GB.scope_out_gaps(app, gaps, tc, G={"merges": []}), True)
    ck("⑥ 非 tool_hub → {}", GB.scope_out_gaps(a2, gaps, tcS), {})
    jw(os.path.join(app, "logs", "heldout_ledger.json"), {"merges": []})
    Bk = GB.Book(app)
    for gid, info in gaps.items(): Bk.new_gap(gid, dict(info, source="gate"))
    Bk.refresh({"used_page:%s" % A: gaps["used_page:%s" % A], "itype:A": gaps["itype:A"]}, "test")
    st = {gid: g["status"] for gid, g in Bk.gaps.items()}
    ck("⑥ refresh:范围外缺口 retired,原因写明", (st["used_page:%s" % B], st["dep:EC2"], st["used_life:reload"], st["tested:merged::click:calc::out__r"],
                                         "范围外" in Bk.gaps["used_page:%s" % B]["retired"]["reason"], Bk.gaps["used_page:%s" % B]["retired"]["scope"]),
       ("retired", "retired", "retired", "retired", True, True))
    ck("⑥ refresh:范围内且门里没了 → closed;门里还在 → open", (st["dep:EC1"], st["used_page:%s" % A], st["itype:A"]), ("closed", "open", "open"))
    ck("⑥ history 记 scope_retired", Bk.d["history"][-1].get("scope_retired"), 6)
    Bk.refresh({"used_page:%s" % B: gaps["used_page:%s" % B]}, "test2")
    ck("⑥ 回到范围内 → 恢复 open", (Bk.gaps["used_page:%s" % B]["status"], "retired" in Bk.gaps["used_page:%s" % B]), ("open", False))
    cur, _ = GB.current_gaps(app, tc, gate_ledger={"used": {"pages_missing": [A, B]}, "deps": {"missing": ["EC1", "EC2"]}})
    ck("⑥ current_gaps 过滤旧门账本里的范围外缺口", sorted(k for k in cur if not k.startswith("itype")), sorted(["used_page:%s" % A, "dep:EC1"]))
    jw(os.path.join(a2, "logs", "heldout_ledger.json"), {"merges": []})
    Bs = GB.Book(a2)
    for gid, info in gaps.items(): Bs.new_gap(gid, dict(info, source="gate"))
    Bs.refresh({}, "test")
    ck("⑥ 非 tool_hub:门里没了一律 closed(行为不变)", sorted({g["status"] for g in Bs.gaps.values()}), ["closed"])
finally:
    for a in tmp_apps: shutil.rmtree(a, ignore_errors=True)

bad = sum(1 for x in R if not x[1])
for n, ok, g_, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g_, w)))
print("test_heldout_scope: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
