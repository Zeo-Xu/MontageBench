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

TC = {"form": "saas", "page_field": "page",
      "field_class": {"page": "presentation", "view": "presentation", "sidebar": "presentation", "heading": "presentation", "menus": "presentation",
                      "location": "presentation", "docTitle": "logic", "docPath": "logic", "docBody": "logic", "docStruct": "logic", "tasks": "logic",
                      "detailDates": "logic", "commentTexts": "logic", "current": "logic", "sandboxLists": "logic"},
      "deps_cfg": {"ui_diff": {"location_fields": ["location", "url", "route", "view"]}}}
cfg = UD.ui_config(tc=TC)
rf = lambda d, a, b, w=None, ws=None: UD.read_fail(d, cfg, a, b, w, ws)[0]
CLICK = lambda lab: [{"op": "click_ctrl", "args": {"label": lab}}]

ck("空白文档场景:业务差异只有 docTitle \"\" → null → 读取失败",
   rf(["docTitle"], {"docTitle": ""}, {"docTitle": None}, "main::click_ctrl:button|blank wiki", CLICK("button|blank wiki")))
ck("page styles:docTitle \"\" → null + menus 打开 → 读取失败(menus 不是业务字段)",
   rf(["docTitle", "menus"], {"docTitle": "", "menus": []}, {"docTitle": None, "menus": ["Font style"]}, "main::click_ctrl:button|page styles", CLICK("button|page styles")))
ck("move:docTitle \"\" → null + 移动面板打开 + docPath 补全 → 弹层挡住读数,整张回执读取失败",
   rf(["docPath", "docTitle", "menus"], {"docPath": ["Doc"], "docTitle": "", "menus": []},
      {"docPath": ["Doc", "S", "L"], "docTitle": None, "menus": ["Move Doc to"]}, "main::click_ctrl:button|doc-icon-move", CLICK("button|doc-icon-move")))
ck("[] ↔ null、{} ↔ null 同样算空值互转", rf(["tasks"], {"tasks": []}, {"tasks": None}) and rf(["docStruct"], {"docStruct": None}, {"docStruct": {}}))
ck("写趟读到 null 而基线有值(读到空值),业务差异全是这一类 → 读取失败", rf(["docBody"], {"docBody": "hello"}, {"docBody": None}, "main::op_x", CLICK("button|x")))
ck("清除 / 删除 / 关闭类写端读到 null 不算(如 clear_dates:日期本来就该清空)",
   not rf(["detailDates"], {"detailDates": "Dec 3"}, {"detailDates": None}, "*::clear_dates", [{"op": "clear_dates", "args": {}}]))
ck("真有内容变化 → 不算(table:docStruct [] → [table 3x3])", not rf(["docStruct"], {"docStruct": []}, {"docStruct": ["table 3x3"]}))
ck("空值互转伴随真实业务变化、但没弹层 → 不算(如 open_card:commentTexts null → [] + current 变了)",
   not rf(["commentTexts", "current"], {"commentTexts": None, "current": None}, {"commentTexts": [], "current": "Card"}, "main::open_card", [{"op": "open_card", "args": {}}]))
ck("弹层打开但空值互转是基线读不到、写趟读到(null → \"\")→ 不按弹层规则判",
   not rf(["commentTexts", "current", "dialogOpen"], {"commentTexts": None, "current": None, "dialogOpen": None},
          {"commentTexts": [], "current": "Card", "dialogOpen": "card"}))
ck("只有界面字段差异(menus)不归读取失败(交 ui_judge)", not rf(["menus"], {"menus": []}, {"menus": None}))
ck("deps_cfg.read_fail.enabled = false 关", not UD.read_fail(["docTitle"], UD.ui_config(tc=dict(TC, deps_cfg={"read_fail": {"enabled": False}})), {"docTitle": ""}, {"docTitle": None})[0])

J = lambda d, w, ws, R0=None, R1=None: UD.ui_judge(d, cfg, w, ws, R0, R1)[0]
ck("close all folders(设置类)→ account_state", J(["sidebar"], "main::click_ctrl:menu|close all folders", CLICK("menu|close all folders")) == "account_state"
   and J(["menus", "sidebar"], "main@view::click_ctrl:button|close all folders", CLICK("button|close all folders")) == "account_state")
ck("pin / collapse / favorite 等设置类 → account_state", all(J(["sidebar"], "main::click_ctrl:menu|" + x, CLICK("menu|" + x)) == "account_state" for x in ("pin", "collapse all", "add to favorites")))
nav = ["ai chats", "workspace list", "dashboards", "export", "space settings", "spaces", "whiteboards", "user online profile", "manage spaces",
       "sprint folder organize your sprints", "chat", "folder settings", "forms", "goals"]
ck("导航按钮 / 入口(只点不给值)→ NP-nav(folder settings 不因 folder 误判成 fold)",
   all(J(["sidebar"], "main::click_ctrl:button|" + x, CLICK("button|" + x)) == "NP-nav" for x in nav), [x for x in nav if J(["sidebar"], "main::click_ctrl:button|" + x, CLICK("button|" + x)) != "NP-nav"])
ck("读端位置变了(manage spaces:location / view / heading 变)→ NP-nav",
   J(["heading", "location", "sidebar", "view", "viewTabs"], "main::click_ctrl:button|manage spaces", CLICK("button|manage spaces"),
     {"location": ["S", "WS"], "view": "view"}, {"location": [], "view": "other"}) == "NP-nav")
ck("导航类 op(open_view)→ NP-nav", J(["sidebar"], "main::open_view", [{"op": "open_view", "args": {"view": "Board"}}]) == "NP-nav")
ck("数据写差异只在侧栏(set_priority 给了值)→ read_gap(补读数重签,不能按账号级偏好豁免)",
   J(["sidebar"], "set_priority", [{"op": "set_priority", "args": {"value": "Urgent"}}]) == "read_gap")
ck("数据写动词控件只点不给值(rename 重签前)→ read_gap,不当导航入口", J(["menus", "sidebar"], "main::click_ctrl:menu|rename", CLICK("menu|rename")) == "read_gap")
ck("不给写端(旧调用)→ 默认归 account_state", UD.ui_judge(["sidebar"], cfg)[0] == "account_state")
ck("account_writer_check = false 关(关闭写端细分)",
   UD.ui_judge(["sidebar"], UD.ui_config(tc=dict(TC, deps_cfg={"ui_diff": {"account_writer_check": False}})), "main::click_ctrl:button|goals", CLICK("button|goals"))[0] == "account_state")
ck("改名后面包屑跟着变(location 新值含写入值)不算换页 → 有业务字段照常 dep(rename 重签版:sandboxLists 变)",
   J(["location", "menus", "sandboxLists", "sidebar"], "main::click_ctrl:menu|rename", [{"op": "click_ctrl", "args": {"label": "menu|rename"}}, {"op": "type_text", "args": {"text": "Launch Plan Q3"}}],
     {"location": ["S", "WS", "Launch Plan"]}, {"location": ["S", "WS", "Launch Plan Q3"]}) is None)
ck("位置变到别处(新值不含写入值)→ 仍 NP-nav", J(["location", "tasks"], "main::open_task", [{"op": "open_task", "args": {"title": "Alpha"}}],
                                             {"location": ["S", "WS", "L"]}, {"location": ["S", "Other"]}) == "NP-nav")

tbl = {"K1": {"R0": [{"docTitle": "", "tasks": ["a"]}], "R1": [{"docTitle": None, "tasks": ["a"]}]},
       "K2": {"R0": [{"sidebar": ["x"], "tasks": ["a"]}], "R1": [{"sidebar": ["x", "y"], "tasks": ["a"]}]},
       "K3": {"R0": [{"sidebar": ["x"], "tasks": ["a"]}], "R1": [{"sidebar": ["x", "y"], "tasks": ["a"]}]},
       "K4": {"R0": [{"docStruct": [], "docTitle": ""}], "R1": [{"docStruct": ["table 3x3"], "docTitle": ""}]}}
WR = {"K1": ("main::click_ctrl:button|blank wiki", CLICK("button|blank wiki")), "K2": ("main::click_ctrl:button|goals", CLICK("button|goals")),
      "K3": ("set_priority", [{"op": "set_priority", "args": {"value": "Urgent"}}]), "K4": ("main::click_ctrl:button|table", CLICK("button|table"))}
def cand(cid): return {"cid": cid, "writer": WR[cid][0], "reader_view": "main_" + cid, "proj_fields": [], "write_steps": WR[cid][1], "setup_steps": [], "read_steps": []}
sg = S.Signer(F.FakeRunner(tbl), ui_cfg=cfg)
v = {k: sg.sign_candidate(cand(k)) for k in tbl}
ck("签收:\"\" → null → probe_error(errs read_fail,verdict_raw=dep)", v["K1"] == "probe_error" and sg.receipts["K1"].get("read_fail") and sg.receipts["K1"].get("verdict_raw") == "dep"
   and any("read_fail" in e.get("err", "") for e in sg.receipts["K1"]["errs"]), (v["K1"], sg.receipts["K1"].get("errs")))
ck("签收:导航入口只改侧栏 → no_dep(np=NP-nav)", v["K2"] == "no_dep" and sg.receipts["K2"].get("np") == "NP-nav", (v["K2"], sg.receipts["K2"].get("np")))
ck("签收:数据写只改侧栏 → probe_error(read_gap)", v["K3"] == "probe_error" and sg.receipts["K3"].get("read_gap"), v["K3"])
ck("签收:真依赖照常 dep", v["K4"] == "dep")
ck("不传 ui_cfg → 行为不变", S.Signer(F.FakeRunner(tbl)).sign_candidate(cand("K1")) == "dep")

d = tempfile.mkdtemp(prefix="mf_rfacct_")
try:
    os.makedirs(os.path.join(d, "deps", "sign_log"))
    json.dump(TC, open(os.path.join(d, "tier_config.json"), "w"))
    recs = {"K1": {"diff": ["docTitle"], "R0": {"docTitle": ""}, "R1": {"docTitle": None}},
            "K2": {"diff": ["sidebar"], "R0": {}, "R1": {}},
            "K3": {"diff": ["sidebar"], "R0": {}, "R1": {}},
            "K4": {"diff": ["docStruct"], "R0": {"docStruct": []}, "R1": {"docStruct": ["t"]}},
            "K5": {"diff": ["sidebar"], "R0": {}, "R1": {}}}
    WR["K5"] = ("main::click_ctrl:menu|close all folders", CLICK("menu|close all folders"))
    with open(os.path.join(d, "deps", "candidates.jsonl"), "w") as f:
        for k in recs: f.write(json.dumps({"cid": k, "writer": WR[k][0], "reader_view": "main@reload", "proj_fields": ["tasks"], "distance": "reload", "sources": ["combo"]}) + "\n")
    json.dump({"EC%s" % k[1]: {"members": [k], "order": [k], "writer": WR[k][0]} for k in recs}, open(os.path.join(d, "deps", "classes.json"), "w"))
    json.dump({"candidates": {k: {"verdict": "dep", "receipts": ["deps/sign_log/%s.json" % k]} for k in recs},
               "classes": {"EC%s" % k[1]: {"verdict": "signed", "by": [k]} for k in recs}}, open(os.path.join(d, "deps", "verdicts.json"), "w"))
    for k, r in recs.items(): json.dump(dict(r, cid=k, setup=[], write=WR[k][1], writer=WR[k][0]), open(os.path.join(d, "deps", "sign_log", k + ".json"), "w"))
    G = GR.build(d)
    ck("建图:读取失败 / read_gap 不成边,单列 read_fail_classes / read_gap_classes", G["read_fail_classes"] == ["EC1"] and G["read_gap_classes"] == ["EC3"]
       and "EC1" not in G["classes"] and "EC3" not in G["classes"], (G["read_fail_classes"], G["read_gap_classes"], sorted(G["classes"])))
    ck("建图:导航入口 → NP-nav 剔边;设置类 → account_state;真依赖保留", "EC2" not in G["classes"] and G["account_state_classes"] == ["EC5"] and "EC4" in G["classes"],
       (G["account_state_classes"], sorted(G["classes"])))
    fails = []; G1B.check(d, None, fails, {})
    ck("门1b:read_fail / read_gap 类 → FAIL(补读重签)", any("read_fail" in f and "EC1" in f for f in fails) and any("read_gap" in f and "EC3" in f for f in fails),
       [f for f in fails if "read_" in f])
finally:
    shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_read_fail_acct: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
