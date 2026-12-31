#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import copy, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("lib", "explore", "deps", "gates")]
sys.dont_write_bytecode = True
os.environ["RK_WAIT_STABLE"] = "0"
import mech_base as MB
import saturation as SAT, precrawl_scope as PS, ctl_probe as CP, forms
import candidates as CA, graph as GR, patterns as PT
import explore_gate1 as G1, deps_gate1b as G1B, gate_pass
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


class Fake(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {}; TIMED_WRITERS = []
    FIELD_READERS = {"page": [{"v": 1, "reader": "rd"}], "a": [{"v": 1, "reader": "rd"}], "result": [{"v": 1, "reader": "rd"}],
                     "theme": [{"v": 1, "reader": "rd"}], "banner": [{"v": 1, "reader": "rd"}], "clipboard": [{"v": 1, "reader": "rd"}]}
    persisted = {"theme": "light"}
    def rd(self): return None
    def reset(self): self.s = {"page": "main", "a": "", "result": "", "clip": ""}
    def do(self, op, args):
        if op == "goto": self.s["page"] = args["page"]
        elif op == "set_a": self.s["a"] = args["value"]
        elif op == "calculate": self.s["result"] = str(len(self.s["a"]) * 2)
        elif op == "select": Fake.persisted["theme"] = args["value"]
        elif op == "copy": self.s["clip"] = self.s["result"]
        elif op == "help": pass
        elif op == "reload": self.s["result"] = ""
    def read_raw(self):
        s = self.s
        if s["page"] == "main": return {"page": "main", "a": s["a"], "result": s["result"], "banner": "Theme: " + Fake.persisted["theme"], "clipboard": s["clip"]}
        return {"page": "settings", "theme": Fake.persisted["theme"]}


def mk_app():
    d = tempfile.mkdtemp(prefix="mf_s12_"); os.makedirs(os.path.join(d, "exploration"))
    tc = {"form": "toolsite", "reload_op": {"op": "reload"}, "goto_op": {"op": "goto", "arg": "page"},
          "wait_stable": {"enabled": False, "timed_writers": []}}
    json.dump(tc, open(os.path.join(d, "tier_config.json"), "w"))
    cells = [["main", "input|a", "-"], ["main", "button|calculate", "-"], ["settings", "select|theme", "-"], ["*", "mech|copy", "-"],
             ["main", "button|help", "-"], ["main", "button|share", "-"]]
    fields = {"op_controls": {
        "set_a": {"status": "confirmed", "idents": {"a": [["main", "input|a", "-"]]}},
        "calculate": {"status": "confirmed", "cells": [["main", "button|calculate", "-"]]},
        "select": {"status": "confirmed", "idents": {"theme": [["settings", "select|theme", "-"]]}},
        "copy": {"status": "confirmed", "cells": [["*", "mech|copy", "-"]]},
        "help": {"status": "confirmed", "cells": [["main", "button|help", "-"]]},
        "share": {"status": "no_control", "note": "外部分享", "cells": []}}}
    json.dump(fields, open(os.path.join(d, "fields.json"), "w"))
    json.dump({"app": d, "cells": cells, "units": {}, "capped": None}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    return d, cells


def main():
    P = forms.params(form="toolsite")
    rows = SAT.rows_from_sets([{1, 2, 3, 4, 5} | set(range(100, 200)), set(range(100, 201))])
    j = SAT.judge(rows, P); ck("工具站第 2 轮 <2% 停", j["verdict"] == "saturated" and j["stop_round"] == 2, j)
    rows = SAT.rows_from_sets([set(range(100)), set(range(100))])
    j = SAT.judge(rows, forms.params(form="saas")); ck("SaaS 第 2 轮 0% 仍要至少 3 轮 → continue", j["verdict"] == "continue", j["verdict"])
    rows = SAT.rows_from_sets([set(range(100)), set(range(110)), set(range(120))])
    j = SAT.judge(rows, P); ck("工具站封顶 3 轮仍 ≥2% → unsaturated", j["verdict"] == "unsaturated", j["verdict"])
    sets = [{("main", i) for i in range(50)}, {("main", i) for i in range(50)} | {("board", i) for i in range(8)},
            {("main", i) for i in range(50)} | {("board", i) for i in range(8)}, {("main", i) for i in range(50)} | {("board", i) for i in range(8)}]
    rows = SAT.rows_from_sets(sets, pages_of=lambda u: u[0])
    j = SAT.judge(rows, forms.params(form="saas")); ck("SaaS 新增集中在新视图 → 登记新页面", j["new_views"] == ["board"] and j["stop_round"] == 3, (j["new_views"], j["stop_round"]))
    census = {"p%d_%d" % (t, j): {"url": "/t%d/x%d" % (t, j), "units": ["button|b%d_%d" % (t, k) for k in range(5)] + ["input|v%d_%d" % (j, t)]}
              for t in range(30) for j in range(20)}
    G, inst = PS.cluster(census); tr = PS.trial_pages(G)
    tc_ = {p: 4 for v in tr.values() for p in v}; tc_["*"] = 5
    pe, star, tot = PS.estimate(G, census, tr, tc_, inst)
    pl = PS.plan(G, inst, pe, star, must=["p7_5"], trial=tr, census=census)
    ck("估计 ≥400 → 硬上限选页,范围内估计 ≤270、报页面类型覆盖率、范围外原因 cap", (not pl["full"]) and pl["est_in"] <= 270
       and 0 < pl["type_coverage"] <= 1 and set(pl["out_reason"].values()) == {"cap"}, (tot, pl["est_in"], pl.get("type_coverage")))
    ck("新 app(非 legacy)shown 页不强制必选", not pl["must_honored"])
    pl_l = PS.plan(G, inst, pe, star, must=["p7_5"], trial=tr, census=census, legacy=True)
    ck("迁移已有工作区(legacy)shown 页必选", "p7_5" in pl_l["in_pages"] and pl_l["must_honored"])
    pe2 = {p: 0.5 for p in pe}; pl2 = PS.plan(G, inst, pe2, 5, trial=tr)
    ck("估计 <400 → 全量", pl2["full"] and not pl2["out_pages"], (sum(pe2.values()), pl2["full"]))
    pe3 = {p: 40.0 for p in pe}; pl3 = PS.plan(G, inst, pe3, 5, must=sorted(pe3)[:30], trial=tr, census=census)
    ck("加满 270 就停(不再有'必选超上限也接受')", (not pl3["full"]) and pl3["est_in"] <= 270, pl3["est_in"])
    grp = {}
    for p in pl["order"]: grp[census[p]["url"].split("/")[1]] = grp.get(census[p]["url"].split("/")[1], 0) + pe[p]
    ck("组间均匀分配(按站点 URL 分组,组间格数极差 ≤ 单页最大格数)", max(grp.values()) - min(grp.values()) <= max(pe.values()) + 1e-6, grp)
    ck("爬前限定范围参数已定(sig / k=1 / 400 / 270)", PS.PARAMS["method"] == "sig" and PS.PARAMS["k"] == 1 and PS.PARAMS["full_below"] == 400 and PS.PARAMS["target"] == 270 and "待定" not in PS.PARAMS["status"])

    app, cells = mk_app()
    try:
        m = Fake(); Fake.persisted = {"theme": "light"}
        cid = {tuple(c): CP.ctrl_id(c) for c in cells}
        acts = {("main", "input|a", "-"): [{"op": "set_a", "args": {"id": "a", "value": "hello"}}],
                ("main", "button|calculate", "-"): [{"op": "calculate", "args": {}}],
                ("settings", "select|theme", "-"): [{"op": "select", "args": {"id": "theme", "value": "dark"}}],
                ("*", "mech|copy", "-"): [{"op": "copy", "args": {}}],
                ("main", "button|help", "-"): [{"op": "help", "args": {}}]}
        setups = {("main", "button|calculate", "-"): [{"op": "set_a", "args": {"value": "abc"}}],
                  ("*", "mech|copy", "-"): [{"op": "set_a", "args": {"value": "abc"}}, {"op": "calculate", "args": {}}],
                  ("main", "button|help", "-"): [{"op": "goto", "args": {"page": "settings"}}]}
        for c, act in acts.items():
            Fake.persisted = {"theme": "light"}
            rec = CP.run_probe(app, cid[c], m, setups.get(c, []), act, list(c)); CP.write_receipt(app, rec)
        rec = CP.run_untestable(app, cid[("main", "button|share", "-")], "crawl_frozen", [], None, ["main", "button|share", "-"]); CP.write_receipt(app, rec)
        out, st = CP.conclude(app)
        ck("四类结论:calculate / theme / copy 有效果,help 无效果,share 测不了", st["effect"] == 3 and st["no_effect"] == 2 and st["untestable"] == 1 and st["pending"] == 0,
           {k: st[k] for k in ("effect", "no_effect", "untestable", "pending")})
        ck("set_a 只改它直接写入的字段 → no_effect(直接写入不算效果)", out[cid[("main", "input|a", "-")]]["conclusion"] == "no_effect")
        ck("回执带 A5 签名字段", all(k in json.load(open(CP.receipt_path(app, cid[("main", "button|calculate", "-")]))) for k in ("driver_sig", "step_sig", "steps", "field_reads", "components", "sig")))
        p = CP.receipt_path(app, cid[("main", "button|help", "-")]); bak = open(p).read()
        t = json.loads(bak); t["verdict"] = "effect"; json.dump(t, open(p, "w"))
        r_, why = CP.load_receipt(app, cid[("main", "button|help", "-")]); ck("篡改回执 → 签名不符", r_ is None and "签名" in why, why)
        open(p, "w").write(bak)
        json.dump(SAT.judge(SAT.rows_from_sets([set(range(50)), set(range(50))]), P) | {"unit": "key"}, open(os.path.join(app, "exploration", "saturation.json"), "w"))
        SAT.units_by_round = lambda app_, unit="key", derive_kw=None: ([set(range(50)), set(range(50))], (lambda x: None), {})
        G1.run_fallback = lambda app_, fb: (0, "synthetic")
        rc = G1.main(["--app", app])
        ck("门1 PASS 并写 gate_pass_1", rc == 0 and gate_pass.verify(1, app)[0], gate_pass.verify(1, app)[1])
        F = json.load(open(os.path.join(app, "exploration", "gaps_F.json")))
        ck("功能缺口 F:每个有结论(效果 / 无效果)的单位一个,测不了的不出缺口", set(F["gaps"]) == {"cell:main::set_a:a", "cell:main::calculate", "cell:settings::select:theme", "cell:*::copy", "cell:main::help"}, sorted(F["gaps"]))
        ck("F 缺口带 effect_fields(有效果)", F["gaps"]["cell:main::calculate"]["target"]["effect_fields"] == ["result"], F["gaps"]["cell:main::calculate"]["target"])
        app2 = app + "_unm"; shutil.copytree(app, app2)
        fj = json.load(open(os.path.join(app2, "fields.json"))); fj["op_controls"]["help"]["cells"] = []; json.dump(fj, open(os.path.join(app2, "fields.json"), "w"))
        CP.conclude(app2)
        rc2 = G1.main(["--app", app2]); ck("有结论但没映射单位键的控件 → 门1 FAIL", rc2 == 2)
        shutil.rmtree(app2, ignore_errors=True)
        os.remove(CP.receipt_path(app, cid[("main", "button|help", "-")]))
        _, st2 = CP.conclude(app, write=False); ck("缺回执且区域未满 2h → pending", st2["pending"] == 1, st2)
        _, st3 = CP.conclude(app, write=False, now=os.path.getmtime(os.path.join(app, "exploration", "saturation.json")) + 7300)
        ck("区域饱和满 2h → 自动探针用尽(签名回执)", st3["exhausted"] == 1 and st3["pending"] == 0, st3)
        open(p, "w").write(bak); CP.conclude(app)
        G1.main(["--app", app])

        V = CA.learn_views(app)
        ck("读视图:main / settings + 刷新视图", set(V) == {"main", "main@reload", "settings", "settings@reload"}, sorted(V))
        os.makedirs(os.path.join(app, "deps"), exist_ok=True)
        json.dump({"ctrls": [{"page": "main", "ctrl": "button|calculate|button", "W": [["ls", "last"]], "R": [], "n": 1}]}, open(os.path.join(app, "exploration", "rw_log.json"), "w"))
        json.dump({"views": V}, open(os.path.join(app, "deps", "read_views.json"), "w"))
        kept, removed, stc = CA.build(app)
        ck("候选来源 combo + footprint", stc["by_source"].get("combo") and stc["by_source"].get("footprint"), stc["by_source"])
        ck("copy → 剪贴板 足迹类候选按 NP-01 移出", any(r["np"] == "NP-01" and r["evidence"]["writer"] == "*::copy" for r in removed), [(r["np"], r["evidence"].get("writer"), r["evidence"].get("reader_view")) for r in removed])
        theme_main = [e for e in kept if e["writer"] == "settings::select:theme" and e["reader_view"] == "main"]
        ck("theme → main 横幅 候选:距离 other_view、足迹命中 banner、签收步骤齐", theme_main and theme_main[0]["distance"] == "other_view"
           and "footprint" in theme_main[0]["sources"] and theme_main[0]["read_steps"] == [{"op": "goto", "args": {"page": "main"}}], theme_main[:1])
        dd = os.path.join(app, "deps")
        try:
            import classes as CL, sign as SG
            CL.main(["--app", app]) if hasattr(CL, "main") else None
            have_cls = os.path.exists(os.path.join(dd, "classes.json"))
        except Exception as e:
            have_cls = False; ck("classes.py 可用(分支 B)", False, repr(e)[:200])
        signed_live = False
        if have_cls and hasattr(SG, "Signer"):
            try:
                class FakeReset(Fake):
                    def reset(self): Fake.persisted = {"theme": "light"}; self.s = {"page": "main", "a": "", "result": "", "clip": ""}
                import probe as _lp
                cands_ = {c["cid"]: c for c in CL.load_jsonl(os.path.join(dd, "candidates.jsonl"))}
                classes_ = json.load(open(os.path.join(dd, "classes.json")))
                S = SG.Signer(SG.MechRunner(FakeReset(), app, "toolsite"), key=_lp._secret(), out=dd)
                res = S.sign_all(classes_, cands_)
                json.dump(res, open(os.path.join(dd, "verdicts.json"), "w"), ensure_ascii=False, indent=1, default=str)
                signed_live = True
            except Exception as e:
                import traceback; ck("sign.Signer 跑通(假驱动)", False, traceback.format_exc()[-600:])
        if not signed_live:
            cls = {}; cv = {}; kv = {}
            for i, e in enumerate(kept):
                k = "EC%04d" % (i + 1); cls[k] = {"key": [e["writer"], e["reader_view"], e["distance"]], "members": [e["cid"]], "rep": e["cid"], "merge": True}
                pos = e["writer"] == "settings::select:theme" and e["reader_view"].startswith("main")
                cv[e["cid"]] = {"verdict": "dep" if pos else "no_dep", "receipts": []}; kv[k] = {"verdict": "signed" if pos else "no_dep", "by": [e["cid"]] if pos else []}
            json.dump(cls, open(os.path.join(dd, "classes.json"), "w")); json.dump({"candidates": cv, "classes": kv}, open(os.path.join(dd, "verdicts.json"), "w"))
        Gr = GR.build(app)
        es = [x for x in Gr["edges"].values() if x["writer"] == "settings::select:theme"]
        ck("theme 设置 → main 边:类别 3(设置 → 其他地方)、深度 deep、带 ① 距离", es and all(x["category"] == 3 and x["depth"] == "deep" and "①" in x["dims"] for x in es),
           [(x["reader_view"], x["category"], x["pattern"], x["depth"], x["dims"]) for x in es])
        ck("刷新视图边带 ⑦(写端页也可见同字段)或 ① ", all(x["dims"] for x in es))
        PT.plan(app); pc = PT.check(app)
        ck("查漏:有识别信号的模式都有状态,定向探针 ≤2", all(v["status"] in ("not_applicable", "confirmed", "checked_none", "pending") and len(v["probes"]) <= 2 for k, v in pc.items() if not k.startswith("_")), pc["_meta"])
        V2 = json.load(open(os.path.join(dd, "verdicts.json")))
        for pid, v in pc.items():
            if not pid.startswith("_"):
                for c_ in v["probes"]: V2["candidates"].setdefault(c_, {"verdict": "no_dep"})
        json.dump(V2, open(os.path.join(dd, "verdicts.json"), "w")); pc = PT.check(app)
        cls = {k: v for k, v in json.load(open(os.path.join(dd, "classes.json"))).items() if not k.startswith("_")}
        for k in cls: V2["classes"].setdefault(k, {"verdict": "no_dep", "by": []})
        json.dump(V2, open(os.path.join(dd, "verdicts.json"), "w")); GR.build(app); pc = PT.check(app)
        if signed_live is False:
            for x in ("sign_log",): os.makedirs(os.path.join(dd, x), exist_ok=True)
        os.environ["MONTAGE_TEST"] = "1"
        SCm = __import__("scale")
        ga_dir = tempfile.mkdtemp(prefix="mf_s12_ga_"); os.environ["MONTAGE_GATE_APPROVALS"] = ga_dir
        b0 = SCm.budget(app, None, "gate", verdicts={})
        ck("规模预算闸:签收前未结论待签类 > 功能格数 → 拦(未批准)", b0["blocked"] and not b0["approved"], b0["reasons"])
        b1 = SCm.budget(app, None, "gate")
        ck("规模预算闸:等价类全部有结论 → 不拦(不靠批准)", not b1["blocked"] and b1["pending_classes"] == 0, b1["reasons"])
        json.dump({"sign_budget": {"decision": "standards/POLICY.md", "by": "test", "ts": "-", "max_classes": 20}},
                  open(os.path.join(ga_dir, os.path.basename(app.rstrip("/")) + ".json"), "w"))
        b2 = SCm.budget(app, None, "gate", verdicts={})
        ck("规模预算闸:人工复核批准(max_classes 20)→ 签收前也放行", b2["blocked"] and b2["approved"], b2)
        rc = G1B.main(["--app", app, "--skip-gate1"]) if not signed_live else G1B.main(["--app", app])
        D = json.load(open(os.path.join(dd, "gaps_D.json"))) if os.path.exists(os.path.join(dd, "gaps_D.json")) else {}
        if not signed_live:
            ck("合成 verdicts(无签名回执)→ 门1b 拦签收回执", rc == 2)
        else:
            ck("门1b PASS(假驱动真签)", rc == 0, rc)
            ck("依赖缺口 D:theme 类 dep + dep_cat:3 + dep_dim:①", any(g["type"] == "dep" for g in D.get("gaps", {}).values()) and "dep_cat:3" in D.get("gaps", {}) and "dep_dim:①" in D.get("gaps", {}), sorted(D.get("gaps", {})))
    finally:
        shutil.rmtree(app, ignore_errors=True)
    bad = [r for r in R if not r[1]]
    for n, ok, info in R: print("%s %s%s" % ("ok  " if ok else "FAIL", n, "" if ok else "  " + str(info)[:400]))
    print("%d/%d" % (len(R) - len(bad), len(R)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
