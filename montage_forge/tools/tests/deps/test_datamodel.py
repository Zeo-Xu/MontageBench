#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "deps", "gates")]; sys.dont_write_bytecode = True
import ctl_probe as CP, candidates as CA, classes as CL, datamodel as DM
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

# ①
s1 = {"page": "board", "description": "old", "in__desc": ""}; s2 = {"page": "board", "description": "Probe description", "in__desc": "Probe description"}
v, ch, ind = CP.classify(s1, s2, [{"op": "set_description", "args": {"text": "Probe description"}}])
ck("① 值出现在别的组件(description)→ effect;输入框回显(in__desc)剔", v == "effect" and ind == ["description"], (v, ind))
v2, _, ind2 = CP.classify({"in__q": ""}, {"in__q": "abc"}, [{"op": "type", "args": {"value": "abc"}}])
ck("① 只有输入框本身回显 → no_effect", v2 == "no_effect", ind2)
v3, _, _ = CP.classify({"a": ""}, {"a": "hi"}, [{"op": "set", "args": {"id": "a", "value": "hi"}}])
ck("① act 显式指向的控件身份字段回显 → no_effect", v3 == "no_effect")

d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "deps")); os.makedirs(os.path.join(d, "exploration")); os.makedirs(os.path.join(d, "mech")); os.makedirs(os.path.join(d, "tasks"))
json.dump({"form": "native", "deps_cfg": {"combo_view_cap": 1}, "reload_op": {"op": "reload"}}, open(os.path.join(d, "tier_config.json"), "w"))
json.dump({"add_card": {"args": ["title"]}, "archive_list": {"args": ["list"]}, "rename_list": {"args": ["list", "name"]}, "open_panel": {"args": []},
           "get_cards": {"args": []}, "toggle_panel": {"args": []}}, open(os.path.join(d, "mech", "ops.json"), "w"))
json.dump({"op_controls": {"add_card": {"status": "confirmed", "cells": [["board", "button|add card", "-"]]}, "archive_list": {"status": "confirmed", "cells": []}}},
          open(os.path.join(d, "fields.json"), "w"))
json.dump([{"id": "S1", "clean_steps": [{"op": "archive_list", "args": {"list": "Doing"}}]}], open(os.path.join(d, "tasks", "ledger.json"), "w"))
json.dump({"controls": {"C1": {"conclusion": "effect", "units": ["board::add_card"], "effect_fields": ["cards"]}}}, open(os.path.join(d, "exploration", "controls.json"), "w"))
V = {"board": {"page": "board", "proj_fields": ["cards", "lists"], "kind": "view", "read_steps": []},
     "archive": {"page": "archive", "proj_fields": ["archived_lists"], "kind": "view", "read_steps": [{"op": "goto"}]},
     "trash": {"page": "trash", "proj_fields": ["trash_cards"], "kind": "view", "read_steps": [{"op": "goto"}]}}
json.dump({"views": V}, open(os.path.join(d, "deps", "read_views.json"), "w"))
W = CA.writers(d)
drv = {k for k, v in W.items() if v.get("src") == "driver_op"}
ck("② 驱动语义 op(没有爬取格)进写端;有爬取格 / 界面开合 / 读 op 不进", drv == {"*::archive_list", "*::rename_list"}, sorted(drv))
ck("② 写步骤取已有题里的真实调用;没有就留占位 + act_todo", W["*::archive_list"]["act"] == [{"op": "archive_list", "args": {"list": "Doing"}}] and W["*::rename_list"]["act_todo"])
kept, removed, st = CA.build(d)
views_kept = {e["reader_view"] for e in kept}
ck("④ 封顶(cap=1)后每个读视图至少留 1 个候选", views_kept == set(V), (sorted(views_kept), st.get("cap_readers_rescued")))
ck("④ 被封的记 cap_skipped.jsonl", st["cap_skipped"] > 0 and os.path.exists(os.path.join(d, "deps", "cap_skipped.jsonl")))
cands = [{"cid": "K1", "writer": "main::ui_menu:Duplicate task", "reader_view": "main", "distance": "same_page", "sources": ["combo"]},
         {"cid": "K2", "writer": "main::ui_menu:Copy tag", "reader_view": "main", "distance": "same_page", "sources": ["combo"]},
         {"cid": "K3", "writer": "main::ui_menu:Delete task", "reader_view": "main", "distance": "same_page", "sources": ["combo"]}]
ents = {"task": {}, "tag": {}}
eo = {c["writer"]: DM.attach_writer(c["writer"], ents) for c in cands}
ck("③ 写端按词表挂实体", eo == {"main::ui_menu:Duplicate task": "task", "main::ui_menu:Copy tag": "tag", "main::ui_menu:Delete task": "task"}, eo)
old = CL.build(cands, "native", "op"); new = CL.build(cands, "native", "op", eo)
ck("③ 旧 op 粒度三条一类;op + 实体拆成两类(task / tag)", len(old) == 1 and len(new) == 2, (len(old), len(new)))
cl = CL.build(kept, "native", "op")
json.dump(cl, open(os.path.join(d, "deps", "classes.json"), "w"))
json.dump({"candidates": {}, "classes": {}}, open(os.path.join(d, "deps", "verdicts.json"), "w"))
open(os.path.join(d, "deps", "cap_skipped.jsonl"), "a").write(json.dumps({"cid": "Kx", "writer": "board::add_card", "reader_view": "ghost"}) + "\n")
dm = DM.build(d)
sc = dm["soft_checks"]
ck("⑤ datamodel.json 写出,四条软检查齐", os.path.exists(os.path.join(d, "deps", "datamodel.json")) and set(sc) == {"entity_no_candidate_writer", "reader_not_projected", "cap_removed_all_of_reader", "class_mixed_entity"})
ck("⑤ 封顶剔光的读者被报出(ghost)", sc["cap_removed_all_of_reader"] == ["ghost"], sc["cap_removed_all_of_reader"])
ck("⑤ 格子状态与预算字段", dm["_meta"]["by_status"] and dm["_meta"]["probe_budget"]["limit"] == 0.10, dm["_meta"])
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_datamodel: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
