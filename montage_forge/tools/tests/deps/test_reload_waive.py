#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE] + [os.path.join(T, d) for d in ("lib", "deps", "gates", "explore")]; sys.dont_write_bytecode = True
CTL = tempfile.mkdtemp(prefix="mf_rw_ctl_"); os.environ["MONTAGE_GATE_APPROVALS"] = CTL
import deps_gate1b as G1B
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

DEC = "standards/POLICY.md"
ROOT = tempfile.mkdtemp(prefix="mf_rw_app_"); APP = os.path.join(ROOT, "demoapp"); os.makedirs(APP)
V = {}
for p in ("view:Inbox", "view:Summary", "view:Search", "view:WontDo", "main"):
    V[p] = {"page": p, "kind": "view"}
V["view:Inbox@reload"] = {"page": "view:Inbox", "kind": "reload"}
V["main@reload"] = {"page": "main", "kind": "reload"}
W = {"view:Inbox::click_ctrl:button|add", "main::click_ctrl:button|x"}
TC = {"reload_op": {"op": "reload", "args": {}}}

def put(obj):
    with open(os.path.join(CTL, "demoapp.json"), "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False)

def run():
    fails, info = [], {}
    G1B.check_read_views(APP, V, W, TC, fails, info)
    return fails, info

f, i = run()
ck("无豁免:缺 @reload 的 3 页全拦", len(f) == 1 and all(x in f[0] for x in ("view:Summary", "view:Search", "view:WontDo")), f)

put({"gate1b_waive": {"reload_views_missing": {"pages": ["Summary", "Search", "WontDo"], "decision": DEC, "by": "t"}}})
f, i = run()
ck("人工复核豁免(页名不带 view: 前缀)→ PASS", f == [] and i["reload_views_waived"]["waived"] == ["view:Search", "view:Summary", "view:WontDo"], (f, i))

put({"gate1b_waive": {"reload_views_missing": {"pages": ["view:Summary", "Search"], "decision": DEC}}})
f, i = run()
ck("豁免只覆盖列出的页(带 view: 前缀也认),其余照查", len(f) == 1 and "view:WontDo" in f[0] and "view:Summary" not in f[0], f)

put({"gate1b_waive": {"reload_views_missing": {"pages": ["Summary", "Search", "WontDo", "Next7"], "decision": DEC}}})
f, i = run()
ck("豁免里列了但不缺的页记 unused,不影响通过", f == [] and i["reload_views_waived"]["unused"] == ["Next7"], i)

put({"gate1b_waive": {"reload_views_missing": {"pages": ["Summary", "Search", "WontDo"], "decision": "standards/nonexistent_policy.md"}}})
f, i = run()
ck("decision 文件不存在 → 不认", len(f) == 1 and "view:Summary" in f[0] and i["reload_views_waived"]["ok"] is False, (f, i))

put({"gate1b_waive": {"reload_views_missing": {"pages": ["Summary", "Search", "WontDo"]}}})
f, i = run()
ck("没有 decision → 不认", len(f) == 1, f)

put({})
for fn in ("gate_approvals.json", "demoapp.json"):
    with open(os.path.join(APP, fn), "w", encoding="utf-8") as fh:
        json.dump({"gate1b_waive": {"reload_views_missing": {"pages": ["Summary", "Search", "WontDo"], "decision": DEC}}}, fh)
tc2 = dict(TC, gate1b_waive={"reload_views_missing": {"pages": ["Summary", "Search", "WontDo"], "decision": DEC}})
fails, info = [], {}
G1B.check_read_views(APP, V, W, tc2, fails, info)
ck("app 目录 / tier_config 里自写的豁免不认", len(fails) == 1 and "view:Summary" in fails[0], fails)

fails, info = [], {}
G1B.check_read_views(APP, V, W, {"reload_op": False}, fails, info)
ck("reload_op=false 不查 @reload(保持不变)", fails == [], fails)

fails, info = [], {}
G1B.check_read_views(APP, {"main": {"page": "main", "kind": "view"}, "main@reload": {"page": "main", "kind": "reload"}}, W, TC, fails, info)
ck("写页没有读视图仍拦(豁免只管 @reload)", len(fails) == 1 and "view:Inbox" in fails[0], fails)

shutil.rmtree(CTL, ignore_errors=True); shutil.rmtree(ROOT, ignore_errors=True)
bad = [r for r in R if not r[1]]
for n, ok, inf in R: print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  %s" % (inf,)))
print("%d/%d" % (len(R) - len(bad), len(R)))
sys.exit(1 if bad else 0)
