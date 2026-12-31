#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, "deps"), os.path.join(T, "lib")]; sys.dont_write_bytecode = True
import ui_diff as UD, graph as GR
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
cfg = UD.config()
e = {"writer": "main::menu_open", "reader_view": "main", "distance": "same_page"}
r = {"diff": ["menu_items", "ui_popup"], "R0": {"menu_items": None, "ui_popup": None}, "R1": {"menu_items": ["Copy", "Paste"], "ui_popup": True}, "setup": []}
ck("打开菜单、差异只在菜单本身 → NP-06", UD.judge(e, r, cfg)[0])
ck("刷新后读(reload)→ 保留(视图状态保持)", not UD.judge(dict(e, distance="reload"), r, cfg)[0])
ck("另一视图读 → 保留", not UD.judge(dict(e, distance="other_view"), r, cfg)[0])
r2 = dict(r, diff=["menu_items", "total"], R0={"total": 3}, R1={"menu_items": ["x"], "total": 4})
ck("有业务字段取值变化 → 保留", not UD.judge(e, r2, cfg)[0])
r3 = {"diff": ["note_title"], "R0": {"note_title": None}, "R1": {"note_title": "P_Probe alpha"}, "setup": [{"op": "add", "args": {"title": "{PREFIX}Probe alpha"}}]}
ck("例外:弹层显示铺垫写入的值 → 保留", not UD.judge(dict(e, writer="main::note_open"), r3, cfg)[0])
ck("写操作不是界面开合类 → 保留", not UD.judge(dict(e, writer="main::save"), r, cfg)[0])
r4 = {"diff": ["selection_titles", "highlighted_row"], "R0": {"selection_titles": []}, "R1": {"selection_titles": ["a"], "highlighted_row": 2}, "setup": []}
ck("选中高亮变化(选择器)→ NP-06", UD.judge(dict(e, writer="main::row_picker"), r4, cfg)[0])
ck("配置可追加(ui_button 族)", UD.judge(dict(e, writer="main::ui_button:New"), r, UD.config(None, {"ops_re": "^ui_button$"}))[0] and not UD.judge(dict(e, writer="main::ui_button:New"), r, cfg)[0])
ck("配置可关", not UD.judge(e, r, UD.config(None, {"enabled": False}))[0])

d = tempfile.mkdtemp(); dd = os.path.join(d, "deps"); os.makedirs(os.path.join(dd, "sign_log"))
cands = [{"cid": "K1", "writer": "main::menu_open", "reader_view": "main", "reader": None, "proj_fields": ["menu_items"], "distance": "same_page", "sources": ["combo"]},
         {"cid": "K2", "writer": "settings::select:theme", "reader_view": "main", "reader": None, "proj_fields": ["banner"], "distance": "other_view", "sources": ["footprint"]}]
open(os.path.join(dd, "candidates.jsonl"), "w").write("".join(json.dumps(c) + "\n" for c in cands))
open(os.path.join(dd, "np_removed.jsonl"), "w").write(json.dumps({"cid": "K9", "np": "NP-01", "why": "clip"}) + "\n")
json.dump({"EC1": {"members": ["K1"], "rep": "K1"}, "EC2": {"members": ["K2"], "rep": "K2"}}, open(os.path.join(dd, "classes.json"), "w"))
json.dump({"candidates": {"K1": {"verdict": "dep"}, "K2": {"verdict": "dep"}}, "classes": {"EC1": {"verdict": "signed", "by": ["K1"]}, "EC2": {"verdict": "signed", "by": ["K2"]}}},
          open(os.path.join(dd, "verdicts.json"), "w"))
json.dump(r, open(os.path.join(dd, "sign_log", "K1.json"), "w"))
json.dump({"diff": ["banner"], "R0": {"banner": "light"}, "R1": {"banner": "dark"}, "setup": []}, open(os.path.join(dd, "sign_log", "K2.json"), "w"))
G = GR.build(d)
nr = [json.loads(l) for l in open(os.path.join(dd, "np_removed.jsonl"))]
ck("建图:NP-06 边移出依赖图,正常边保留", "K1" not in G["edges"] and "K2" in G["edges"] and G["np06_removed"] == 1, list(G["edges"]))
ck("证据进 np_removed.jsonl,其他 NP 行保留", any(x["np"] == "NP-06" and x["cid"] == "K1" for x in nr) and any(x["np"] == "NP-01" for x in nr), nr)
GR.build(d); nr2 = [json.loads(l) for l in open(os.path.join(dd, "np_removed.jsonl"))]
ck("重跑不重复写", sum(1 for x in nr2 if x["np"] == "NP-06") == 1)
json.dump({"K1": {"keep": True, "category": 9, "depth": "mid"}}, open(os.path.join(dd, "labels.json"), "w"))
ck("labels.json keep 可否决 NP-06", "K1" in GR.build(d)["edges"])
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_ui_toggle_filter: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
