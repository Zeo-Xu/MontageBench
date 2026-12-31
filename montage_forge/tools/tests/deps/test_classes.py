#!/usr/bin/env python3
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake
import classes as CL
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

def c(cid, w, view, dist="other_view", reader=None, sources=("combo",), ev=None, nsteps=1):
    return {"cid": cid, "writer": w, "reader_view": view, "reader": reader, "distance": dist, "proj_fields": ["x"], "sources": list(sources),
            "evidence": ev or {}, "setup_steps": [{"op": "s"}] * nsteps, "write_steps": [{"op": "w"}], "read_steps": []}

cands = [c("c1", "main::set:a", "list"), c("c2", "main::set:b", "list", sources=("combo", "footprint")),
         c("c3", "main::set:c", "list", ev={"footprint_fields": ["x", "y"]}), c("c4", "main::set:a", "list", dist="reload"),
         c("c5", "main::set:a", "detail"), c("c6", "other::set:a", "list"), c("c7", "main::toggle:dark", "list"),
         c("c8", "main::set:a", "list", reader="list::view:items")]
cl = CL.build(cands, form="toolsite")
cof = CL.class_of(cl)
ck("同写 op + 同读视图 + 同距离 → 一类(op 粒度不看身份)", cof["c1"] == cof["c2"] == cof["c3"], cof)
ck("距离不同 → 不同类", cof["c4"] != cof["c1"])
ck("读视图不同 → 不同类", cof["c5"] != cof["c1"])
ck("写端页不同 → 不同类", cof["c6"] != cof["c1"])
ck("写 op 不同 → 不同类", cof["c7"] != cof["c1"])
ck("读操作不同 → 不同类", cof["c8"] != cof["c1"])
k = cof["c1"]
ck("代表:来源数多者优先", cl[k]["rep"] == "c2", cl[k])
ck("其次证据强者(足迹字段数)", cl[k]["order"] == ["c2", "c3", "c1"], cl[k]["order"])
ck("key = [写操作, 读视图, 距离, 读操作]", cl[k]["key"] == ["main::set", "list", "other_view", None], cl[k]["key"])
ck("类号稳定(重跑同结果)", CL.build(list(reversed(cands)), form="toolsite") == cl)
cu = CL.build(cands, granularity="unit"); ck("unit 粒度:身份不同各自成类", len({CL.class_of(cu)[x] for x in ("c1", "c2", "c3")}) == 3)
cs = CL.build(cands, form="saas"); ck("SaaS 不归并", len(cs) == len(cands) and all(not v["merge"] for v in cs.values()))
# CLI
d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "deps"))
open(os.path.join(d, "deps", "candidates.jsonl"), "w").write("\n".join(json.dumps(x) for x in cands))
json.dump({"form": "SaaS"}, open(os.path.join(d, "tier_config.json"), "w"))
p = subprocess.run([sys.executable, CL.__file__, "--app", d], capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
out = json.load(open(os.path.join(d, "deps", "classes.json")))
ck("CLI 读 tier_config.form=SaaS → 不归并", p.returncode == 0 and out["_meta"]["granularity"] == "none" and out["_meta"]["n_classes"] == len(cands), p.stdout + p.stderr)
bad = [r for r in R if not r[1]]
for n, ok, info in R: print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
print("test_classes: %d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
