#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import sign_record as SR, record_verify as RV
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

STEPS = [{"op": "set", "args": {"text": "abc"}}, {"op": "go", "args": {}}]
def mk():
    d = tempfile.mkdtemp(prefix="rejudge_")
    for x in ("oracle_generation", "demos", "mech", "tasks/pipe"): os.makedirs(os.path.join(d, x))
    open(os.path.join(d, "mech", "drv.py"), "w").write("# driver v1\n")
    json.dump({}, open(os.path.join(d, "tier_config.json"), "w"))
    open(os.path.join(d, "demos", "OLD.mp4"), "wb").write(b"ftyp....moov")
    st = lambda r: [{"inp": "", "out": "", "n": 0, "_nv": []}, {"inp": "abc", "out": "", "n": 0, "_nv": []}, {"inp": "abc", "out": "ABC", "n": r, "_nv": []}]
    og = {"id": "OLD", "runs": [{"states": st(1), "op_errors": []}, {"states": st(2), "op_errors": [], "src": "prior:probe"}], "frozen": ["t1"],
          "steps_sig": RV._steps_sig({"clean_steps": STEPS}), "driver_sig": SR.driver_sig(d), "video": "demos/OLD.mp4", "frames_check": {"ok": True}}
    json.dump(og, open(os.path.join(d, "oracle_generation", "OLD.json"), "w"))
    return d
def task(tid, tests, steps=STEPS):
    return {"id": tid, "objective": "o", "clean_steps": steps, "tests": tests}
T_OK = [{"id": "a", "rt": "valid", "gate": [], "logic": [{"kind": "value", "path": "out", "op": "eq", "value": "$GT", "at": 2}]}]
d = mk()
try:
    r = SR.rejudge_offline(d, task("NEW1", T_OK))
    ck("① 字段齐 + 驱动一致 → 离线冻结成功", (r["ok"], r["frozen"], r["offline"]["from"]), (True, 1, "OLD"))
    og = json.load(open(os.path.join(d, "oracle_generation", "NEW1.json")))
    ck("① 期望值来自探针趟快照", og["frozen"] == ["a"] and bool(og.get("video")) and os.path.exists(os.path.join(d, og["video"])), True)
    import demos as _DM
    ck("① 录像进 attempts,合入提升到 final", (_DM.is_attempt(d, os.path.join(d, og["video"])), _DM.promote_from_og(d, "NEW1") == _DM.final_path(d, "NEW1")), (True, True))
    ck("① 记录离线重判来源", og["offline_rejudge"]["from"], "OLD")
    r = SR.rejudge_offline(d, task("NEW2", [{"id": "a", "rt": "valid", "gate": [], "logic": [{"kind": "value", "path": "missing_field", "op": "eq", "value": "$GT", "at": 2}]}]))
    ck("② 新断言字段不在快照 → 不适用(重签)", r["ok"], None)
    r = SR.rejudge_offline(d, task("NEW4", T_OK, steps=STEPS + [{"op": "go", "args": {}}]))
    ck("④ 步骤改过 → 无源记录", r, None)
    r = SR.rejudge_offline(d, task("NEW5", [{"id": "a", "rt": "valid", "gate": [], "logic": [{"kind": "value", "path": "n", "op": "eq", "value": "$GT", "at": 2}]}]))
    ck("⑤ 两趟不一致 → 冻结不足(ok=False)", (r["ok"], r["frozen"]), (False, 0))
    open(os.path.join(d, "mech", "drv.py"), "w").write("# driver v2\n")
    r = SR.rejudge_offline(d, task("NEW3", T_OK))
    ck("③ 驱动签名变了 → 不适用(重签)", (r["ok"], "驱动签名" in r["why"][0]), (None, True))
finally:
    shutil.rmtree(d, ignore_errors=True)

if "--real" in sys.argv:
    app = sys.argv[sys.argv.index("--real") + 1]; tmp = tempfile.mkdtemp(prefix="rejudge_real_")
    try:
        for x in ("mech", "guest", "oracle_generation", "demos", "tier_config.json", "tasks"):
            s = os.path.join(app, x)
            if os.path.isdir(s): shutil.copytree(s, os.path.join(tmp, x), ignore=shutil.ignore_patterns("__pycache__", "_rejected", "frames"))
            elif os.path.exists(s): shutil.copy2(s, tmp)
        L = json.load(open(os.path.join(tmp, "tasks", "ledger.json"))); src = L[0]
        new = dict(src, id="RJ0001", tests=[dict(t, logic=[dict(a, value="$GT") for a in t["logic"]]) for t in src["tests"][:2]])
        r = SR.rejudge_offline(tmp, new)
        print("real:", src["id"], "→", {k: r.get(k) for k in ("ok", "frozen", "tests", "video", "why")} if r else None)
        ck("real:真实签收记录离线重判成功", bool(r and r.get("ok")), True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_offline_rejudge: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
