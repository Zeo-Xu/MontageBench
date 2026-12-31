#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, "explore"), os.path.join(T, "lib")]; sys.dont_write_bytecode = True
import cell_fallback as F
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

ck("src=showcase / gap_dispatch / target_gaps 判为本 skill 展示题", F.is_showcase_task({"src": "showcase"}) and F.is_showcase_task({"gap_dispatch": "D1"})
   and F.is_showcase_task({"target_gaps": ["x"]}) and not F.is_showcase_task({"id": "T001", "clean_steps": []}))
t = {"clean_steps": [{"op": "click_ctrl", "args": {"label": "button|labels"}}, {"op": "set", "args": {"id": "a"}}, {"op": "calc", "args": {}}],
     "tests": [{"logic": [{"at": 3, "path": "x"}]}]}
ck("有 at 时只取断言落点那一步(铺垫不算)", [i for i, _ in F.functional_steps(t)] == [2], F.functional_steps(t))
ck("没有 at → 全部步", len(F.functional_steps({"clean_steps": [{"op": "a"}, {"op": "b"}], "tests": [{"logic": [{"path": "x"}]}]})) == 2)

d = tempfile.mkdtemp(); rd = os.path.join(d, "exploration", "runs"); os.makedirs(rd); os.makedirs(os.path.join(d, "tasks"))
inv = {"button|Item actions|button": {"role": "button", "name": "Item actions", "kind": "button"}}
inv.update({"button|B%d|button" % i: {"role": "button", "name": "Btn %s" % chr(65 + i), "kind": "button"} for i in range(60)})
for cell, iv in (("main__E5_P5", inv), ("main__E3_P0", {k: v for k, v in inv.items() if "Item" not in k})):
    json.dump({"cell": cell, "P": cell[-2:], "inventory": iv, "rounds": [{"inv_norm_keys": sorted(iv)}, {"inv_norm_keys": sorted(iv)}]}, open(os.path.join(rd, cell + ".meta.json"), "w"))
    open(os.path.join(rd, cell + ".jsonl"), "w").close()
json.dump({"page_alias": {"main": "main"}, "op_controls": {}}, open(os.path.join(d, "fields.json"), "w"))
steps = [{"op": "click_ctrl", "args": {"label": "button|item actions"}}, {"op": "click_ctrl", "args": {"label": "button|nav-only-thing"}}]
sc_task = {"id": "S1", "src": "showcase", "clean_steps": steps, "step_pages": ["main", "main"], "tests": [{"logic": [{"path": "x"}]}]}
json.dump([sc_task], open(os.path.join(d, "tasks", "ledger.json"), "w"))
r = F.check(d)
ck("只有本 skill 展示题 → 不算 F1,用 F1'", r["metrics"].get("step_cov") is None and r["metrics"].get("showcase_excluded") == 1, r["metrics"])
leg = dict(sc_task, id="T001"); leg.pop("src")
json.dump([leg], open(os.path.join(d, "tasks", "ledger.json"), "w"))
r = F.check(d)
ck("legacy 题参与 F1;页限定格 button|item actions(main@opened 或状态页)按页 + 控件键算覆盖", "button|item actions" not in str(r["metrics"].get("step_missing")) and r["metrics"].get("step_keys") == 2,
   r["metrics"])
shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_cell_fallback_f1: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
