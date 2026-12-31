#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE] + [os.path.join(T, d) for d in ("lib", "deps", "gates")]; sys.dont_write_bytecode = True
import ui_diff as UD
import sign as S
import fake as F
import graph as GR
import deps_gate1b as G1B
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

TC = {"form": "saas", "page_field": "page", "shell_paths": ["page", "view", "menus", "modals"],
      "field_class": {"page": "presentation", "view": "presentation", "sidebar": "presentation", "heading": "presentation", "menus": "presentation",
                      "modals": "presentation", "location": "presentation", "viewTabs": "presentation", "viewSettings": "logic", "columns": "presentation",
                      "tasks": "logic", "taskStatus": "logic", "cards": "logic", "dialogOpen": "presentation"}}
cfg = UD.ui_config(tc=TC)
lab = lambda d: UD.ui_judge(d, cfg)[0]
ck("只有临时界面字段 → NP-06(menus;modals;columns = presentation)", lab(["menus"]) == lab(["modals"]) == lab(["columns"]) == "NP-06")
ck("只有页面 / 导航字段 → NP-nav(heading + view;viewTabs)", lab(["heading", "view"]) == "NP-nav" and lab(["menus", "viewTabs"]) == "NP-nav")
ck("只有账号级字段(sidebar,可带界面字段)→ account_state,不改判", lab(["sidebar"]) == lab(["menus", "sidebar"]) == "account_state")
ck("field_class 为准:viewSettings = logic → 照常 dep", lab(["viewSettings"]) is None)
cfgL = UD.ui_config(tc=dict(TC, form="native", field_class=dict(TC["field_class"], organize_sidebar="presentation")))
ck("本地 app(form=native):sidebar / organize_sidebar(即使 field_class=presentation)→ 照常 dep,不标 account_state",
   UD.ui_judge(["sidebar"], cfgL)[0] is None and UD.ui_judge(["organize_sidebar"], cfgL)[0] is None and UD.ui_judge(["menus", "organize_sidebar"], cfgL)[0] is None)
ck("SaaS:名字含 sidebar 的字段同样记 account_state", UD.ui_judge(["organize_sidebar"], UD.ui_config(tc=dict(TC, field_class=dict(TC["field_class"], organize_sidebar="presentation"))))[0] == "account_state")
ck("deps_cfg.ui_diff.account_state 显式开关优先于形态", UD.ui_judge(["sidebar"], UD.ui_config(tc=dict(TC, form="native", deps_cfg={"ui_diff": {"account_state": True}})))[0] == "account_state"
   and UD.ui_judge(["sidebar"], UD.ui_config(tc=dict(TC, deps_cfg={"ui_diff": {"account_state": False}})))[0] is None)
ck("有业务字段但读端位置变了(location)→ NP-nav(导航型假依赖)", lab(["location", "sidebar", "taskStatus", "tasks"]) == "NP-nav")
ck("有业务字段、位置没变 → 照常 dep;view 不算位置(归档卡片顺带关详情)", lab(["tasks", "taskStatus"]) is None and lab(["cards", "dialogOpen", "view"]) is None)
ck("precondition 的占位差异不判", lab(["__reader_requires_writer__"]) is None)
cfg2 = UD.ui_config(tc=dict(TC, deps_cfg={"ui_diff": {"ui_fields": ["viewSettings"], "location_fields": ["location", "view"]}}))
ck("deps_cfg.ui_diff 显式登记优先于 field_class;location_fields 可加 view", UD.ui_judge(["viewSettings"], cfg2)[0] == "NP-06"
   and UD.ui_judge(["groups", "tasks", "view"], cfg2)[0] == "NP-nav")
ck("前置:set_status 只点开状态菜单(写步骤只有 label)、diff 只有 menus → write_incomplete",
   UD.ui_judge(["menus"], cfg, "main::set_status", [{"op": "click_ctrl", "args": {"label": "button|change status"}}], {"menus": []}, {"menus": ["Done"]})[0] == "write_incomplete")
ck("前置:set_status 写步骤没给值、diff 只有 sidebar(状态写端无值场景)→ write_incomplete,不是 account_state",
   UD.ui_judge(["sidebar"], cfg, "main::set_status", [{"op": "click_ctrl", "args": {"label": "button|change status"}}], {}, {})[0] == "write_incomplete")
ck("前置:选值类写端给了值、diff 有业务字段 → 照常 dep", UD.ui_judge(["taskStatus", "menus"], cfg, "main::set_status",
   [{"op": "click_ctrl", "args": {"label": "button|change status"}}, {"op": "click_ctrl", "args": {"label": "menu|Done", "value": "Done"}}], {}, {})[0] is None)
ck("前置:非选值类写端(打开评论菜单)只有 menus → 仍 NP-06", UD.ui_judge(["menus"], cfg, "main::click_ctrl:button|comment", [{"op": "click_ctrl", "args": {"label": "button|comment"}}],
   {"menus": []}, {"menus": ["x"]})[0] == "NP-06")
ck("前置:选值类写端给了值、diff 只有草稿 / 提示类界面字段且没开菜单 → 仍 NP(草稿写端场景)",
   UD.ui_judge(["menus"], cfg, "main::task_draft_set", [{"op": "task_draft_set", "args": {"text": "abc"}}], {"menus": ["a"]}, {"menus": ["b"]})[0] == "NP-06")
ck("enabled=false 关", UD.ui_judge(["menus"], UD.ui_config(tc=dict(TC, deps_cfg={"ui_diff": {"enabled": False}})))[0] is None)

tbl = {"K1": {"R0": [{"menus": [], "tasks": ["a"]}], "R1": [{"menus": ["Open"], "tasks": ["a"]}]},
       "K2": {"R0": [{"sidebar": ["x"], "tasks": ["a"]}], "R1": [{"sidebar": ["x", "y"], "tasks": ["a"]}]},
       "K3": {"R0": [{"tasks": ["a"]}], "R1": [{"tasks": ["a", "b"]}]}}
WR = {"K2": ("main::click_ctrl:menu|close all folders", [{"op": "click_ctrl", "args": {"label": "menu|close all folders"}}])}
def cand(cid): return {"cid": cid, "writer": WR.get(cid, ("main::op_" + cid,))[0], "reader_view": "main", "proj_fields": [],
                       "write_steps": WR[cid][1] if cid in WR else [{"op": "w"}], "setup_steps": [], "read_steps": []}
sg = S.Signer(F.FakeRunner(tbl), ui_cfg=cfg)
v1, v2, v3 = sg.sign_candidate(cand("K1")), sg.sign_candidate(cand("K2")), sg.sign_candidate(cand("K3"))
r1, r2 = sg.receipts["K1"], sg.receipts["K2"]
ck("签收:diff 只有 menus → no_dep,记 np=NP-06、verdict_raw=dep", v1 == "no_dep" and r1.get("np") == "NP-06" and r1.get("verdict_raw") == "dep", (v1, r1.get("np")))
ck("签收:diff 只有 sidebar → 仍 dep,记 account_state", v2 == "dep" and (r2.get("account_state") or {}).get("why"), (v2, r2.get("account_state")))
ck("签收:业务字段 → dep 不变", v3 == "dep" and not sg.receipts["K3"].get("np"))
sg0 = S.Signer(F.FakeRunner(tbl))
ck("不传 ui_cfg(离线回放 / 旧测试)→ 行为不变", sg0.sign_candidate(cand("K1")) == "dep")
tbl2 = {"K5": {"R0": [{"menus": [], "tasks": ["a"]}], "R1": [{"menus": ["To Do", "Done"], "tasks": ["a"]}]}}
sg2 = S.Signer(F.FakeRunner(tbl2), ui_cfg=cfg)
c5 = dict(cand("K5"), writer="main::set_status", write_steps=[{"op": "click_ctrl", "args": {"label": "button|change status"}}])
v5 = sg2.sign_candidate(c5)
ck("签收:选值类写端只开了菜单 → probe_error(errs 提示修写步骤),不归 NP", v5 == "probe_error" and sg2.receipts["K5"].get("write_incomplete")
   and any("write_incomplete" in e.get("err", "") for e in sg2.receipts["K5"].get("errs") or []), (v5, sg2.receipts["K5"].get("errs")))

d = tempfile.mkdtemp(prefix="mf_uidiff_")
try:
    os.makedirs(os.path.join(d, "deps", "sign_log"))
    json.dump(TC, open(os.path.join(d, "tier_config.json"), "w"))
    diffs = {"K1": ["menus"], "K2": ["sidebar"], "K3": ["tasks"], "K4": ["location", "tasks"]}
    with open(os.path.join(d, "deps", "candidates.jsonl"), "w") as f:
        for k in diffs: f.write(json.dumps({"cid": k, "writer": WR.get(k, ("main::op_" + k,))[0], "reader_view": "main@reload", "proj_fields": ["tasks"], "distance": "reload", "sources": ["combo"]}) + "\n")
    json.dump({"EC%s" % k[1]: {"members": [k], "order": [k], "writer": "main::op_" + k} for k in diffs}, open(os.path.join(d, "deps", "classes.json"), "w"))
    json.dump({"candidates": {k: {"verdict": "dep", "receipts": ["deps/sign_log/%s.json" % k]} for k in diffs},
               "classes": {"EC%s" % k[1]: {"verdict": "signed", "by": [k]} for k in diffs}}, open(os.path.join(d, "deps", "verdicts.json"), "w"))
    for k, df in diffs.items(): json.dump({"cid": k, "diff": df, "R0": {}, "R1": {}, "setup": [], **({"write": WR[k][1]} if k in WR else {})}, open(os.path.join(d, "deps", "sign_log", k + ".json"), "w"))
    G = GR.build(d)
    npr = [json.loads(l) for l in open(os.path.join(d, "deps", "np_removed.jsonl")) if l.strip()]
    ck("建图:旧回执 diff 只有界面字段 → 剔边(NP-06),位置变了 → NP-nav;证据进 np_removed(rule=ui_diff)",
       sorted((r["cid"], r["np"]) for r in npr if r.get("rule") == "ui_diff") == [("K1", "NP-06"), ("K4", "NP-nav")], npr)
    ck("建图:业务字段边保留;账号级类标 account_state", "EC3" in G["classes"] and G["classes"].get("EC2", {}).get("account_state") and G["account_state_classes"] == ["EC2"]
       and "EC1" not in G["classes"] and "EC4" not in G["classes"], sorted(G["classes"]))
    fails = []; G1B.check(d, None, fails, {})
    ck("门1b:account_state 类没登记 waived_classes → FAIL(交人工复核按策略处理)", any("account_state" in f and "EC2" in f for f in fails), [f for f in fails if "account" in f])
    info = {}; D = G1B.build_D(d, G, info)
    ck("门1b D:account_state 类不进 D(stats.account_state 单列)", "dep:EC2" not in D["gaps"] and "EC2" in D["stats"]["account_state"] and "dep:EC3" in D["gaps"], sorted(D["gaps"]))
finally:
    shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_ui_diff: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
