#!/usr/bin/env python3
import json, os, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "gates")]; sys.dont_write_bytecode = True
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

ga = tempfile.mkdtemp(prefix="mf_ga_"); os.environ["MONTAGE_GATE_APPROVALS"] = ga
import gate_pass as G


def mkpass(app, n, writer, inputs, writer_sha=None, ts=None):
    rec = {"stage": n, "result": "PASS", "ts": ts or time.time() + 1, "writer": writer,
           "writer_sha256": writer_sha or G.sha(os.path.join(G.GATES_DIR, writer)), "gate_pass_sha256": G.sha(G.__file__), "inputs": {}, "extra": {}}
    for rel in inputs:
        p = os.path.join(app, rel.partition("#")[0])
        rec["inputs"][rel] = {"sha256": G.input_sha(app, rel), "mtime": os.path.getmtime(p)}
    rec["nonce"] = G._nonce(rec["writer_sha256"], {k: v["sha256"] for k, v in rec["inputs"].items()}, rec["ts"])
    json.dump(rec, open(G.pass_path(app, n), "w"))


try:
    app = os.path.join(ga, "work", "subapp"); os.makedirs(os.path.join(app, "tasks")); os.makedirs(os.path.join(app, "exploration")); os.makedirs(os.path.join(app, "deps"))
    os.makedirs(os.path.join(app, "logs", "showcase"))
    S1 = {"id": "S0001", "src": "showcase", "objective": "a", "tests": []}; S2 = {"id": "S0002", "src": "showcase", "objective": "b"}
    L = [S1, {"id": "TH001", "src": "heldout", "objective": "h"}, S2]
    lp = os.path.join(app, "tasks", "ledger.json"); json.dump(L, open(lp, "w"))
    for rel in ("tasks/manifest.json", "exploration/gaps_F.json", "deps/gaps_D.json", "logs/showcase/gaps.json"): json.dump({"x": 1}, open(os.path.join(app, rel), "w"))
    h0, n0 = G.subset_sha(app, "tasks/ledger.json#showcase")
    ck("子集 sha:只算 src = showcase 的题(2 题),与顺序无关", n0 == 2 and (json.dump([S2, L[1], S1], open(lp, "w")) or G.subset_sha(app, "tasks/ledger.json#showcase")[0] == h0))
    ck("门2 / 门3 的输入改成虚拟输入;check_done_deps(held-out 收尾重封)仍绑整个 ledger",
       "tasks/ledger.json#showcase" in G.inputs_for(2, "showcase_gate2.py") and "tasks/ledger.json#showcase" in G.inputs_for(3, "record_verify.py")
       and "tasks/ledger.json" in G.inputs_for(2, "check_done_deps.py"))
    time.sleep(0.05)
    mkpass(app, 3, "record_verify.py", G.inputs_for(3, "record_verify.py")); mkpass(app, 2, "showcase_gate2.py", G.inputs_for(2, "showcase_gate2.py"))
    ck("新 pass 校验通过", G.verify(3, app)[0] and G.verify(2, app)[0], (G.verify(2, app), G.verify(3, app)))
    time.sleep(0.05)
    L2 = json.load(open(lp)); L2.append({"id": "TH002", "src": "heldout", "objective": "新 held-out"}); L2[1]["objective"] = "改了 held-out"
    json.dump(L2, open(lp, "w"))
    ck("held-out 追加 / 改 held-out 题(ledger 文件 mtime 也更新)→ 门2 / 门3 仍有效", G.verify(2, app)[0] and G.verify(3, app)[0], (G.verify(2, app), G.verify(3, app)))
    ck("verify 说明里写明展示题子集绑定", "展示题子集绑定" in G.verify(3, app)[1], G.verify(3, app)[1])
    L3 = json.load(open(lp)); L3[0]["objective"] = "改了展示题"; json.dump(L3, open(lp, "w"))
    ck("展示题改了 → 门2 / 门3 失效", not G.verify(2, app)[0] and not G.verify(3, app)[0])
    json.dump(L2, open(lp, "w"))
    ck("改回 → 又有效(内容哈希)", G.verify(3, app)[0])
    L4 = json.load(open(lp)); L4 = [t for t in L4 if t["id"] != "S0002"]; json.dump(L4, open(lp, "w"))
    ck("移出展示题 → 失效", not G.verify(3, app)[0])
    json.dump(L2, open(lp, "w"))
    os.utime(os.path.join(app, "tasks", "manifest.json"), (time.time() + 100, time.time() + 100))
    ck("非虚拟输入照旧查 mtime(manifest 比 pass 新 → 拒)", not G.verify(3, app)[0] and "mtime" in G.verify(3, app)[1])
    app2 = os.path.join(ga, "work", "badsha"); shutil.copytree(app, app2)
    os.remove(os.path.join(app2, "gate_pass_3.json")); time.sleep(0.05)
    os.utime(os.path.join(app2, "tasks", "manifest.json"))
    mkpass(app2, 3, "record_verify.py", G.inputs_for(3, "record_verify.py"), writer_sha="ef" * 32)
    ck("门脚本 sha 不匹配 → 失效", not G.verify(3, app2)[0])
finally:
    shutil.rmtree(ga)
for n, ok_, info in R: print(("ok   " if ok_ else "FAIL ") + n + ("" if ok_ else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_gate_pass_subset: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
