#!/usr/bin/env python3
import copy, json, os, random, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake as F                                   # noqa: F401  (sys.path)
import factorize as FZ, scale as SC
sys.path.insert(0, os.path.join(F.T, "gates")); sys.path.insert(0, os.path.join(F.T, "explore"))
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

FAM = {"F_main": ["main"], "F_list": ["list", "list2"], "F_reload": ["main@reload"], "F_done": ["completed"]}
DIST = {"main": "same_page", "list": "other_view", "list2": "other_view", "main@reload": "reload", "completed": "other_view"}
TRUTH = {("task.title=renamed", "F_main"): 1, ("task.title=renamed", "F_list"): 1, ("task.title=renamed", "F_reload"): 1, ("task.title=renamed", "F_done"): 0,
         ("ui.popup=open", "F_main"): 1, ("ui.popup=open", "F_list"): 0, ("ui.popup=open", "F_reload"): 0, ("ui.popup=open", "F_done"): 0,
         ("task.status=completed", "F_main"): 1, ("task.status=completed", "F_list"): 1, ("task.status=completed", "F_reload"): 1, ("task.status=completed", "F_done"): 1,
         ("task.status=wont_do", "F_main"): 1, ("task.status=wont_do", "F_list"): 1, ("task.status=wont_do", "F_reload"): 1, ("task.status=wont_do", "F_done"): 0,
         ("setting.pref=toggled", "F_main"): 0, ("setting.pref=toggled", "F_list"): 0, ("setting.pref=toggled", "F_reload"): 0, ("setting.pref=toggled", "F_done"): 0}
VCS = sorted({k[0] for k in TRUTH})


def make(d, n_per_vc=6, unsigned_writers=(), noise=(), on=True, extra_tc=None, faults=(), unsigned=()):
    os.makedirs(os.path.join(d, "deps", "sign_log"), exist_ok=True)
    cands, V, classes, aw = [], {"candidates": {}, "classes": {}}, {}, {}
    fam_of = {v: f for f, vs in FAM.items() for v in vs}
    i = 0
    for vc in VCS:
        for j in range(n_per_vc):
            w = "main::%s_%d" % (vc.replace(".", "_").replace("=", "_"), j)
            aw[w] = {"vc": vc, "side": [], "src": "agent"}
            for view in ["main", "list", "list2", "main@reload", "completed"]:
                i += 1; cid = "K%04d" % i
                c = {"cid": cid, "writer": w, "reader_view": view, "reader": None, "proj_fields": ["x"], "distance": DIST[view],
                     "setup_steps": [{"op": "task_add", "args": {"t": 1}}], "write_steps": [{"op": "w", "args": {"j": j}}], "read_steps": [{"op": "nav", "args": {"v": view}}], "sources": ["combo"]}
                cands.append(c)
                k = "EC%04d" % i
                classes[k] = {"key": [w, view], "members": [cid], "rep": cid, "order": [cid], "mode": "single", "family": fam_of[view], "views": [view]}
                t = TRUTH[(vc, fam_of[view])]
                if (w, view) in noise: t = 1 - t
                if w in unsigned_writers or cid in unsigned: continue
                v = "dep" if t else "no_dep"
                if (w, view) in faults: v = "precondition"
                V["candidates"][cid] = {"verdict": v, "runs": 3, "receipts": ["deps/sign_log/%s.json" % cid], "class_id": k}
                V["classes"][k] = {"verdict": "signed" if v in ("dep", "precondition") else "no_dep", "by": [cid] if v != "no_dep" else [], "tried": [cid]}
    classes["_families"] = {f: {"views": vs, "kind": "view"} for f, vs in FAM.items()}
    classes["_meta"] = {"granularity": "family"}
    with open(os.path.join(d, "deps", "candidates.jsonl"), "w") as f:
        for c in cands: f.write(json.dumps(c) + "\n")
    json.dump(classes, open(os.path.join(d, "deps", "classes.json"), "w"))
    json.dump(V, open(os.path.join(d, "deps", "verdicts.json"), "w"))
    am = {"writers": aw, "sig_fields": {}, "status": {"attrs": ["task.status"], "families": ["F_done"]}, "context": {"placement_ops": None}}
    json.dump(am, open(os.path.join(d, "deps", "attr_map.json"), "w"))
    tc = {"form": "native"}
    if on: tc["deps_mode"] = "factorized"
    tc.update(extra_tc or {})
    json.dump(tc, open(os.path.join(d, "tier_config.json"), "w"))
    return {c["cid"]: c for c in cands}, classes


def J(p): return json.load(open(p))
OV = {"holdout_min_items": 20, "draws": 50}

with tempfile.TemporaryDirectory() as root:
    d = os.path.join(root, "a1"); W_NEW = "main::task_title_renamed_5"
    C, CL = make(d, unsigned_writers=(W_NEW,))
    av = FZ.run(d, override=OV)
    ck("干净数据:留出吻合 ≥94% → 启用", av["enabled"] and av["holdout"]["accuracy"] >= 0.94, (av["reason"], av["holdout"]))
    st = {k: p["state"] for k, p in av["_plan"].items()}
    ck("新写端的待签类(task.title)全部预测(不用签)", all(v == "predicted" for v in st.values()) and len(st) == 5, st)
    V = J(os.path.join(d, "deps", "verdicts.json"))
    pv = {k: v["verdict"] for k, v in V["classes"].items() if v.get("mode") == "factorized"}
    ck("verdicts:predicted_dep / predicted_no_dep,带 basis", set(pv.values()) <= set(FZ.PRED_V) and all(V["classes"][k].get("basis") for k in pv), pv)
    ck("task.title 在 F_done 预测 no_dep、F_main 预测 dep", any(V["classes"][k]["predicted"] == "no_dep" for k in pv if CL[k]["family"] == "F_done")
       and any(V["classes"][k]["predicted"] == "dep" for k in pv if CL[k]["family"] == "F_main"), pv)
    m = [c for c, v in V["candidates"].items() if str(v["verdict"]).startswith("inferred:predicted")]
    ck("成员候选 inferred:predicted_*,predicted: true,by = 代表", m and all(V["candidates"][c].get("predicted") and V["candidates"][c].get("by") for c in m), m[:3])
    ck("抽检:每 10 个预测类至少 1 条进签收清单", sum(1 for e in av["sign_list"] if "audit" in e["kinds"]) >= 1, av["sign_list"])
    b = SC.budget(d, vms=10, classes=J(os.path.join(d, "deps", "classes.json")), cands=list(C.values()), verdicts=V)
    ck("预算闸按签收清单计(count_unit=sign_list)", b["count_unit"] == "sign_list" and b["est_signs"] == len([e for e in av["sign_list"]]), (b["count_unit"], b["est_signs"], b.get("factorized")))
    ck("预测类不计未结论", b["pending_classes"] == 0, b["pending_classes"])
    import graph as G
    open(os.path.join(d, "deps", "np_removed.jsonl"), "w").close()
    g = G.build(d)
    pe = [e for e in g["edges"].values() if e.get("predicted")]
    ck("graph:预测边带 predicted: true、verdict inferred:predicted_dep", pe and all(e["verdict"] == "inferred:predicted_dep" for e in pe), len(pe))
    ck("graph:预测类 classes[*].predicted", any(c.get("predicted") for c in g["classes"].values()), g["_meta"])
    aud = [c for c, a in av["state"]["audits"].items()]
    V2 = J(os.path.join(d, "deps", "verdicts.json"))
    for c in aud:
        ex = V2["candidates"][c]["verdict"].split("_")[-1]
        V2["candidates"][c] = {"verdict": ex, "runs": 3, "receipts": [], "class_id": V2["candidates"][c]["class_id"]}
    json.dump(V2, open(os.path.join(d, "deps", "verdicts.json"), "w"))
    av2 = FZ.run(d, override=OV)
    ck("抽检签回一致 → agree,不展开", all(a["status"] == "agree" for a in av2["state"]["audits"].values()) and not [x for x in av2["state"]["expanded"].values() if x["reason"] == "audit_disagree"],
       av2["state"]["audits"])
    am = J(os.path.join(d, "deps", "attr_map.json")); am["writers"][W_NEW]["vc"] = "ui.popup=open"
    ok0 = FZ.active(d)[0] is not None
    json.dump(am, open(os.path.join(d, "deps", "attr_map.json"), "w"))
    ck("第 1 段改动 → 预测作废(active 返回原因)", ok0 and FZ.active(d)[0] is None and "attr_map" in FZ.active(d)[1], FZ.active(d))
    b2 = SC.budget(d, vms=10)
    ck("失效后预算闸按类计、预测类按未结论", b2["count_unit"] == "classes" and b2["pending_classes"] == 4, (b2["count_unit"], b2["pending_classes"], b2["factorized_off"]))

    d = os.path.join(root, "a2")
    rng = random.Random(3)
    noise = {("main::%s_%d" % (vc.replace(".", "_").replace("=", "_"), j), v) for vc in VCS for j in range(6) for v in ["main", "list", "list2", "main@reload", "completed"] if rng.random() < 0.2}
    C, CL = make(d, unsigned_writers=("main::task_title_renamed_5",), noise=noise)
    V0 = J(os.path.join(d, "deps", "verdicts.json"))
    av = FZ.run(d, override=OV)
    ck("噪声 20%:留出 <94% → 不启用,原因写明", not av["enabled"] and "留出验证吻合率" in av["reason"], av["reason"])
    ck("不启用:所有待签类按类签", set(p["state"] for p in av["_plan"].values()) == {"class"})
    V1 = J(os.path.join(d, "deps", "verdicts.json"))
    ck("不启用:verdicts 里没有预测", not [v for v in V1["classes"].values() if v.get("verdict") in FZ.PRED_V])
    ck("不启用:active 返回原因", FZ.active(d)[0] is None and "留出" in FZ.active(d)[1])

    d = os.path.join(root, "a3"); C, CL = make(d, unsigned_writers=("main::task_title_renamed_5",), on=False)
    av = FZ.run(d, override=OV)
    ck("deps_mode 缺省:enabled false", not av["enabled"] and "deps_mode" in av["reason"])
    ck("deps_mode 缺省:预算闸不受影响", SC.budget(d, vms=10)["count_unit"] == "classes")

    d = os.path.join(root, "a4")
    unsigned = set()
    allc, _ = make(os.path.join(root, "tmp"), unsigned_writers=())
    for cid, c in allc.items():
        if c["writer"].startswith("main::task_status_wont_do") and c["reader_view"] == "completed": unsigned.add(cid)
    C, CL = make(d, unsigned=unsigned, faults={("main::task_title_renamed_0", "main@reload"), ("main::task_title_renamed_1", "main@reload")})
    av = FZ.run(d, override=OV)
    srep = [e for e in av["sign_list"] if "status_rep" in e["kinds"]]
    ck("状态专用页:wont_do × completed 要签代表(status_rep),不从 task.status 回退", srep and all("task.status=wont_do" in e["cell"] for e in srep), av["sign_list"][:5])
    ck("状态专用页代表数 = k(2 个不同写端)", len({e["writer"] for e in srep}) == 2, srep)
    cell = av["cells"].get("fact:task.title=renamed | F_reload | reload | p:-|n:0")
    ck("读取故障(precondition)不当代表", cell and not set(cell["reps"]) & {c for c, x in C.items() if x["writer"] in ("main::task_title_renamed_0", "main::task_title_renamed_1") and x["reader_view"] == "main@reload"}, cell)

    d = os.path.join(root, "a5")
    C, CL = make(d, noise={("main::ui_popup_open_0", "list"), ("main::ui_popup_open_0", "list2")}, unsigned=set())
    allc = C
    un = {c for c, x in allc.items() if x["writer"] == "main::ui_popup_open_1" and x["reader_view"] == "list2"}
    C, CL = make(d, noise={("main::ui_popup_open_0", "list")}, unsigned=un)
    av = FZ.run(d, override=OV)
    ex = av["state"]["expanded"]
    ck("代表矛盾 → 格子展开(rep_disagree)", any("ui.popup=open@main | F_list" in k for k in ex), list(ex)[:5])
    p = [p for k, p in av["_plan"].items() if set(CL[k]["members"]) & un]
    ck("展开格里本写端有同格直接结论 → 用本写端的(level=writer)", p and p[0]["state"] == "predicted" and any(r.get("level") == "writer" for r in p[0]["members"].values()), p)
    ck("属性 ≥2 格矛盾才禁回退(这里 1 格,不禁)", "ui.popup@main" not in av["no_backoff_attrs"], av["no_backoff_attrs"])

    d = os.path.join(root, "a6"); W6 = "main::setting_pref_toggled_5"
    C, CL = make(d, unsigned_writers=(W6,))
    am = J(os.path.join(d, "deps", "attr_map.json")); am["writers"][W6]["side"] = ["task.title=renamed"]
    json.dump(am, open(os.path.join(d, "deps", "attr_map.json"), "w"))
    av = FZ.run(d, override=OV)
    mp = [p for k, p in av["_plan"].items() if CL[k]["key"][0] == W6 and CL[k]["family"] == "F_main"][0]
    ck("副作用并入预测:setting(no_dep)+ 副作用 task.title(dep)→ dep", mp.get("predicted") == "dep" and any("side" in str(r.get("level")) for r in mp["members"].values()), mp)

    d = os.path.join(root, "a7")
    C, CL = make(d, unsigned_writers=("main::task_title_renamed_5", "main::task_status_completed_5", "main::ui_popup_open_5", "main::setting_pref_toggled_5"))
    av = FZ.run(d, override=OV)
    V = J(os.path.join(d, "deps", "verdicts.json"))
    flip = None
    for c, a in av["state"]["audits"].items():
        wrong = "no_dep" if a["predicted"] == "dep" else "dep"
        V["candidates"][c] = {"verdict": wrong, "runs": 3, "receipts": [], "class_id": V["candidates"][c]["class_id"]}; flip = (c, a)
    json.dump(V, open(os.path.join(d, "deps", "verdicts.json"), "w"))
    av2 = FZ.run(d, override=OV)
    ck("抽检不一致 → 格子展开(audit_disagree)", any(x["reason"] == "audit_disagree" for x in av2["state"]["expanded"].values()), av2["state"]["expanded"])
    fb = av2["fallback_families"]
    ck("抽检 <90% 的读者族退回按类签", fb and all(p["state"] == "class" for k, p in av2["_plan"].items() if CL[k]["family"] in fb), (fb, av2["families"]))

    d = os.path.join(root, "a8"); W8 = "main::task_title_renamed_5"
    C, CL = make(d, unsigned_writers=(W8,))
    rows = [json.loads(l) for l in open(os.path.join(d, "deps", "candidates.jsonl"))]
    for c in rows:
        if c["writer"] == W8: c["setup_steps"] = c["setup_steps"] + c["write_steps"]
    with open(os.path.join(d, "deps", "candidates.jsonl"), "w") as f:
        for c in rows: f.write(json.dumps(c) + "\n")
    av = FZ.run(d, override=OV)
    ck("目标值 = 现值(n:1)的格子没有代表 → 要签,不借 n:0", all(p["state"] == "waiting" for k, p in av["_plan"].items() if CL[k]["key"][0] == W8)
       and any("n:1" in e["cell"] for e in av["sign_list"]), [e["cell"] for e in av["sign_list"]][:4])

    import deps_gate1b as GB
    d = os.path.join(root, "a1")
    am = J(os.path.join(d, "deps", "attr_map.json")); am["writers"]["main::task_title_renamed_5"]["vc"] = "task.title=renamed"
    json.dump(am, open(os.path.join(d, "deps", "attr_map.json"), "w"))
    FZ.run(d, override=OV)
    GB.RC.verify = lambda r, k, require=(): (True, "")
    GB._key = lambda: b"k"
    for c in J(os.path.join(d, "deps", "verdicts.json"))["candidates"]:
        open(os.path.join(d, "deps", "sign_log", c + ".json"), "w").write("{}")
    fz, why = SC.factorized_view(d)
    kv = J(os.path.join(d, "deps", "verdicts.json"))["classes"]
    cls = {k: v for k, v in J(os.path.join(d, "deps", "classes.json")).items() if not k.startswith("_")}
    fails, info = [], {}
    GB.check_factorized(d, os.path.join(d, "deps"), cls, kv, fz, why, fails, info)
    ck("门1b:抽检签完、依据可追溯 → 无 FAIL", not fails and info["factorized"]["enabled"], (fails, info.get("factorized")))
    k0 = next(k for k, v in kv.items() if v.get("verdict") in FZ.PRED_V)
    kv2 = copy.deepcopy(kv); m0 = next(m for m, b in kv2[k0]["basis"].items() if b.get("level") != "direct"); kv2[k0]["basis"][m0]["reps"] = []
    fails = []; GB.check_factorized(d, os.path.join(d, "deps"), cls, kv2, fz, why, fails, {})
    ck("门1b:预测成员没有代表 → FAIL", any("不可追溯" in f for f in fails), fails)
    fz2 = copy.deepcopy(fz); fz2["state"]["audits"] = {}
    fails = []; GB.check_factorized(d, os.path.join(d, "deps"), cls, kv, fz2, why, fails, {})
    ck("门1b:抽检记录不齐 → FAIL", any("抽检记录不齐" in f for f in fails), fails)
    d2 = os.path.join(root, "a2"); fails, info = [], {}
    GB.check_factorized(d2, os.path.join(d2, "deps"), {}, {}, None, FZ.active(d2)[1], fails, info)
    ck("门1b:没生效 → 报告写明原因、不拦", not fails and info["factorized"]["enabled"] is False and "留出" in info["factorized"]["reason"], info)

    import sign as SG
    class TruthRunner:
        def __init__(self, cands): self.c = cands; self.n = 0
        def _r(self, c, write):
            fam = {v: f for f, vs in FAM.items() for v in vs}[c["reader_view"]]
            vc = J_AM[c["writer"]]["vc"]
            return {"x": int(bool(write) and TRUTH[(vc, fam)] == 1)}
        def run(self, c, write, recheck=None): self.n += 1; return {"R": self._r(c, write), "errs": [], "base_errs": []}
        def run_multi(self, c0, reads, write): self.n += 1; return {"Rs": [self._r(c, write) for c in reads], "errs": [], "read_errs": [[] for _ in reads]}
        def recheck_rules(self, c): return None
        def ctx(self, *a): pass
        def take_ws(self): return None
        def driver_cls(self): return F.FakeDriver
    for mode in ("single", "multi_read"):
        d = os.path.join(root, "e2e_" + mode)
        C, CL = make(d, unsigned_writers=("main::task_title_renamed_5", "main::task_status_completed_5", "main::ui_popup_open_5")
                     + tuple("main::setting_pref_toggled_%d" % j for j in range(6)))
        J_AM = J(os.path.join(d, "deps", "attr_map.json"))["writers"]
        av = FZ.run(d, override=OV); av.pop("_plan", None)
        n_sl = len(av["sign_list"])
        S_ = SG.Signer(TruthRunner(C), out=os.path.join(d, "deps"))
        S_.preload(J(os.path.join(d, "deps", "verdicts.json")))
        class A_: rounds = 3
        cls = J(os.path.join(d, "deps", "classes.json"))
        FZ_run0 = FZ.run
        FZ.run = lambda app, **kw: FZ_run0(app, override=OV, **kw)
        try: rc = SG.sign_factorized(d, A_, S_, cls, C, SC.factorized_view(d, cls)[0], mode, os.path.join(d, "deps", "verdicts.json"))
        finally: FZ.run = FZ_run0
        av2 = FZ.run(d, override=OV)
        V = J(os.path.join(d, "deps", "verdicts.json"))
        open_ = [k for k in CL if not k.startswith("_") and (V["classes"].get(k) or {}).get("verdict") not in ("signed", "no_dep") + FZ.PRED_V]
        ck("端到端(%s):签收清单 %d 条签完后全部类有结论(含预测)" % (mode, n_sl), rc == 0 and not open_ and S_.runs_total > 0, (open_[:5], av2["class_states"]))
        aud = av2["state"]["audits"]
        ck("端到端(%s):抽检签完且全部一致" % mode, aud and all(a["status"] == "agree" for a in aud.values()), aud)
        wrong = [k for k, v in V["classes"].items() if v.get("verdict") in FZ.PRED_V
                 and (v["predicted"] == "dep") != (TRUTH[(J_AM[CL[k]["key"][0]]["vc"], CL[k]["family"])] == 1)]
        ck("端到端(%s):预测结论与真值一致" % mode, not wrong, wrong[:5])
        if mode == "multi_read": ck("端到端:一写多读回执带 multi_read", any("multi_read" in r for r in S_.receipts.values()), S_.mr_stats)

    d = os.path.join(root, "a11"); C, CL = make(d, unsigned_writers=("main::task_title_renamed_5", "main::ui_popup_open_5"))
    av = FZ.run(d, override=OV); sl = [e["cid"] for e in av["sign_list"]]
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): FZ.main(["--app", d, "--shards", "2", "--multi-read-groups"])
    shards = [l.split(": ", 1)[1].split(",") for l in buf.getvalue().splitlines() if l.startswith("shard") and ": " in l and l.split(": ", 1)[1]]
    ck("--shards:签收清单切片不重不漏", sorted(sum(shards, [])) == sorted(sl), (shards, sl))
    S_ = SG.Signer(TruthRunner(C), out=os.path.join(d, "deps")); J_AM = J(os.path.join(d, "deps", "attr_map.json"))["writers"]
    S_.preload(J(os.path.join(d, "deps", "verdicts.json")))
    got = S_.sign_cids(shards[0], C, multi_read=True)
    SG.merge_verdicts(os.path.join(d, "deps", "verdicts.json"), {"candidates": {}, "classes": {}}, {c: dict(S_.cand[c]) for c in got})
    V = J(os.path.join(d, "deps", "verdicts.json"))
    ck("--only 分片:只签清单里的候选,结论按候选合并", set(got) == set(shards[0]) and all(V["candidates"][c]["verdict"] in ("dep", "no_dep") for c in got), got)

bad = [r for r in R if not r[1]]
for n, ok, info in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  " + str(info)[:700]))
print("test_factorize: %d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
