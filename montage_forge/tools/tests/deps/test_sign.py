#!/usr/bin/env python3
import itertools, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake as F
import sign as S, classes as CL, receipts as RC
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

def cand(cid, view="out", setup=None, w="set:a", read=None, fields=("x",)):
    return {"cid": cid, "writer": "main::" + w, "reader_view": view, "reader": None, "proj_fields": list(fields), "distance": "same_page",
            "setup_steps": setup or [{"op": "open", "args": {}}], "write_steps": [{"op": w.split(":")[0], "args": {"field": cid}}],
            "read_steps": read or [{"op": "view", "args": {"v": view}}], "sources": ["combo"]}

cnt = itertools.count()
rnd = lambda: {"x": next(cnt)}
T = {"D1": {"R0": [{"x": 0}], "R1": [{"x": 1}]},
     "N1": {"R0": [{"x": 0}], "R1": [{"x": 0}]},
     "Q1": {"R0": [{"x": 0}], "R1": [{"x": 5}, {"x": 6}]},
     "P1": {"base_err": True, "R1": [{"x": 3}]},
     "E1": {"R0": [{"x": 0}], "err": True},
     "V1": {"R0": [rnd], "R1": [rnd]},
     "T1": {"R0": [{"x": 0}], "R1": [{"x": 0}], "recheck": {"R0": {"x": 0}, "R1": {"x": 9}}}}
C = {k: cand(k) for k in T}
C["P1"] = cand("P1", view="other"); C["E1"] = cand("E1", view="e"); C["V1"] = cand("V1", view="rnd"); C["T1"] = cand("T1", view="t")
run = F.FakeRunner(T, rules={"T1": {"timed": [{"op": "set", "delay_s": 1}], "saved": False, "rules": ["R2"]}})
sg = S.Signer(run)
v = {k: sg.sign_candidate(C[k]) for k in ("D1", "N1", "Q1", "P1", "E1", "V1", "T1")}
ck("真依赖 → dep", v["D1"] == "dep", v)
ck("无依赖 → no_dep", v["N1"] == "no_dep")
ck("写趟两遍不一致 → random", v["Q1"] == "random")
ck("基线读不了 + 写趟稳定 → precondition", v["P1"] == "precondition")
ck("写趟报错 → probe_error", v["E1"] == "probe_error")
ck("随机读视图 → random 且标 random_view", v["V1"] == "random" and sg.receipts["V1"]["random_view"])
ck("R2 复核出差异 → dep(kind=timed)", v["T1"] == "dep" and sg.receipts["T1"]["kind"] == "timed" and "recheck" in sg.receipts["T1"]["modes"])
ck("同基线第 2 条共享(只跑 1 趟)", sg.receipts["N1"]["modes"][0] == "baseline_shared" and sg.receipts["N1"]["runs"] == 1, sg.receipts["N1"])
ck("第 1 条:基线 2 遍 + 做 A + 确认 = 4", sg.receipts["D1"]["runs"] == 4, sg.receipts["D1"]["runs"])
ck("同 bkey 共用 baseline_ref", sg.receipts["D1"]["baseline_ref"] == sg.receipts["N1"]["baseline_ref"])
T["V2"] = {"R0": [rnd], "R1": [rnd]}; C["V2"] = cand("V2", view="rnd")
sg.sign_candidate(C["V2"]); ck("随机视图不共享基线", sg.receipts["V2"]["modes"][0] == "baseline" and sg.receipts["V2"]["runs"] >= 3)

T["W1"] = {"R0": [{"x": 0}], "R1": [{"x": 0}]}; C["W1"] = cand("W1", setup=[{"op": "open", "args": {"other": 1}}])
sg.sign_candidate(C["W1"]); ck("已判过的读视图 + 新铺垫:基线 1 遍", sg.receipts["W1"]["modes"][0] == "baseline" and sg.receipts["W1"]["runs"] == 2, sg.receipts["W1"]["runs"])

T2 = {"A": {"R0": [{"x": 0}], "R1": [{"x": 0}]}, "B": {"R0": [{"x": 0}], "R1": [{"x": 2}]}, "C": {"R0": [{"x": 0}], "R1": [{"x": 3}]},
      "X": {"R0": [{"x": 0}], "R1": [{"x": 0}]}, "Y": {"R0": [{"x": 0}], "R1": [{"x": 0}]}, "Z": {"R0": [{"x": 0}], "R1": [{"x": 7}]},
      "S": {"R0": [{"x": 0}], "R1": [{"x": 1}]}}
C2 = {k: cand(k) for k in T2}
cls = {"EC1": {"order": ["A", "B", "C"], "members": ["A", "B", "C"], "rep": "A"},
       "EC2": {"order": ["X", "Y", "Z"], "members": ["X", "Y", "Z"], "rep": "X"},
       "EC3": {"order": ["S"], "members": ["S"], "rep": "S"}, "_meta": {}}
sg2 = S.Signer(F.FakeRunner(T2)); res = sg2.sign_all(cls, C2)
ck("代表不成立 → 再签 1 个成员成立 → signed by 成员", res["classes"]["EC1"] == {"verdict": "signed", "by": ["B"], "tried": ["A", "B"]}, res["classes"]["EC1"])
ck("代表和第 2 个都不成立 → no_dep(不再签第 3 个)", res["classes"]["EC2"]["verdict"] == "no_dep" and res["classes"]["EC2"]["tried"] == ["X", "Y"])
ck("代表成立 → signed,其余成员 inferred", res["classes"]["EC3"]["verdict"] == "signed" and res["candidates"]["C"]["verdict"] == "inferred:signed")
ck("Z 没签(误推/漏判的代价) → inferred:no_dep", res["candidates"]["Z"]["verdict"] == "inferred:no_dep")
ck("verdicts._meta 趟数", res["_meta"]["runs_total"] == sum(r["runs"] for r in sg2.receipts.values()), res["_meta"])

d = tempfile.mkdtemp(); sp = os.path.join(d, ".gate_secret"); open(sp, "wb").write(os.urandom(32)); key = RC.secret_key(sp, d)
sg3 = S.Signer(F.FakeRunner(T2), key=key, out=d); sg3.sign_all(cls, C2)
rec = json.load(open(os.path.join(d, "sign_log", "B.json"))); ok, why = RC.verify(rec, key)
ck("回执 A5 签名可验", ok, why)
ck("回执带 E6 键", all(k in rec for k in ("modes", "baseline_ref", "setup_template", "random_view", "R1_confirm", "verdict", "components")) and rec["components"].get("probe_dep") == "1.0")
ck("共享基线落盘", os.path.exists(os.path.join(d, rec["baseline_ref"].replace("deps/", ""))))
# ---- dry-run plan
rows, est = S.plan(cls, C2); ck("dry-run 计划每类一行", len(rows) == 3 and est > 0)

bad = [r for r in R if not r[1]]
for n, ok, info in R: print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
print("test_sign: %d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
