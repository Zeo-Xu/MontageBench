#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
import test_env  # noqa
T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(T, "showcase"))
import review_override as RO, judge_selfcheck as JS, rules as RL, judge_mask as JM
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

DEC = "standards/POLICY.md"
EV = [{"type": "receipt", "ref": "oracle_generation/S1.json"}]
ATT = ["值不含日期", "日期由题内步骤设定"]
S = {"id": "S1", "src": "showcase", "objective": "把任务设为明天",
     "clean_steps": [{"op": "task_add", "args": {"title": "a"}}, {"op": "schedule_choose_date", "args": {"offset_days": 1}}],
     "tests": [{"id": "t1", "rt": "valid", "logic": [{"kind": "value", "path": "task_due", "op": "eq", "value": "Tomorrow", "at": 2},
                                                   {"kind": "value", "path": "task_titles", "op": "eq", "value": ["a"], "at": 2}]}]}
S_DATE = json.loads(json.dumps(S)); S_DATE["id"] = "S2"; S_DATE["tests"][0]["logic"][0]["value"] = "2025-06-04"
so = lambda **k: dict({"kind": "selfcheck_override", "test": "t1", "part": "logic", "idx": 0, "path": "task_due", "why": ["date_unshiftable"],
                       "reason": "相对词不随评测日变化(题内设为明天)", "decision": DEC, "evidence": EV, "attest": ATT, "src": "showcase",
                       "task_sha": RO.task_sha(S)}, **k)

ck("合法:证据 + decision + task_sha + 定位 + 两条声明", RO.validate_selfcheck(so(), S)[0])
ck("缺证据 → 拒", RO.validate_selfcheck(so(evidence=[]), S)[0], False)
ck("decision 不存在(app 自写的不认)→ 拒", RO.validate_selfcheck(so(decision="standards/app_自写.md"), S)[0], False)
ck("task_sha 缺 → 拒", RO.validate_selfcheck(so(task_sha=None), S)[0], False)
ck("题面改过(task_sha 不同)→ 拒", RO.validate_selfcheck(so(task_sha="0" * 16), S)[0], False)
ck("定位:test 不存在 → 拒", RO.validate_selfcheck(so(test="t9"), S)[0], False)
ck("定位:idx 越界 → 拒", RO.validate_selfcheck(so(idx=5), S)[0], False)
ck("定位:path 与断言不一致 → 拒", RO.validate_selfcheck(so(path="task_titles"), S)[0], False)
ck("why 为空 → 拒", RO.validate_selfcheck(so(why=[]), S)[0], False)
ck("date_unshiftable 缺声明 → 拒", RO.validate_selfcheck(so(attest=["值不含日期"]), S)[0], False)
ck("date_unshiftable:期望值含日期(种子绝对日期)→ 拒", RO.validate_selfcheck(so(task_sha=RO.task_sha(S_DATE)), S_DATE)[0], False)
ck("别的自检码不要求声明", RO.validate_selfcheck(so(why=["nv"], attest=[]), S)[0])

d = tempfile.mkdtemp(prefix="mf_sco_")
try:
    os.makedirs(os.path.join(d, "logs", "showcase")); os.makedirs(os.path.join(d, "tasks"))
    json.dump({}, open(os.path.join(d, "tier_config.json"), "w")); json.dump([S], open(os.path.join(d, "tasks", "ledger.json"), "w"))
    RL.load = lambda app, tc: type("C", (), {})()
    RL.assert_issues = lambda ctx, t, tt, kind, idx, x, runs=None: ["date_unshiftable"] if x.get("path") == "task_due" else []
    r0 = JS.scan(d, [S])
    ck("没有 override:自检拦 1 条", [(i["test"], i["idx"], i["why"]) for i in r0["items"]], [("t1", 0, ["date_unshiftable"])])
    try: RO.add_selfcheck(d, "showcase", "S1", "t1", "logic", 0, ["date_unshiftable"], "相对词不随评测日变化", DEC, EV, ["值不含日期"], "t", S); ok_ = False
    except SystemExit: ok_ = True
    ck("add_selfcheck 缺声明 → 拒写", ok_ and not os.path.exists(os.path.join(d, RO.SELFCHECK_FILES["showcase"])))
    e = RO.add_selfcheck(d, "showcase", "S1", "t1", "logic", 0, ["date_unshiftable"], "相对词不随评测日变化", DEC, EV, ATT, "t", S)
    ck("add_selfcheck 写入,path 自动取自断言,带 task_sha", (e["path"], e["task_sha"]), ("task_due", RO.task_sha(S)))
    r1 = JS.scan(d, [S])
    ck("override 后:不再拦", r1["items"], [])
    ck("override 后:报告里列出(不静默)", [(i["test"], i["idx"], i["overridden_why"], i["override"][0]["decision"]) for i in r1["overridden"]],
       [("t1", 0, ["date_unshiftable"], DEC)])
    RL.assert_issues = lambda ctx, t, tt, kind, idx, x, runs=None: ["date_unshiftable", "nv"] if x.get("path") == "task_due" else []
    r2 = JS.scan(d, [S])
    ck("只去掉被 override 的码,其余码照拦", [(i["why"], i.get("overridden_why")) for i in r2["items"]], [(["nv"], ["date_unshiftable"])])
    RL.assert_issues = lambda ctx, t, tt, kind, idx, x, runs=None: ["date_unshiftable"] if x.get("path") == "task_due" else []
    S3 = json.loads(json.dumps(S)); S3["clean_steps"][1]["args"]["offset_days"] = 2
    ck("题面改过 → override 失效、照拦", [i["why"] for i in JS.scan(d, [S3])["items"]], [["date_unshiftable"]])
    jr = JM.selfcheck(d, [S], {})
    ck("judge_mask.selfcheck(门2 / 签后机检)同认,overridden 计数", (jr["items"], jr["summary"]["overridden"]), ([], 1))
    import sc_common as SC
    ctx_items = JM.issues_text(jr["items"], None)
    ck("issues_text 无失败行", ctx_items, [])
    class Ctx:
        app = d
        def iter_asserts(self, kinds=("gate", "logic")):
            for tt in S["tests"]:
                for i, x in enumerate(tt["logic"]): yield S, tt, "logic", i, x
    ck("rules.all_assert_issues 同认(门2 集合级不再计数)", RL.all_assert_issues(Ctx()), [])
    out = RO.main(["--app", d, "check", "--scope", "selfcheck"])
    ck("CLI check --scope selfcheck 全合法 → 0", out, 0)
    p = os.path.join(d, RO.SELFCHECK_FILES["showcase"]); D = json.load(open(p)); D["S1"].append(dict(D["S1"][0], idx=1, path="task_titles", evidence=[])); json.dump(D, open(p, "w"))
    ck("CLI check:有不合法条目 → 2", RO.main(["--app", d, "check", "--scope", "selfcheck"]), 2)
    ck("审题 override 文件不受影响(scope=review 缺省)", os.path.exists(os.path.join(d, RO.FILES["showcase"])), False)
finally:
    shutil.rmtree(d)

for n, ok, got, want in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  got=%r want=%r" % (got, want)))
bad = [x for x in R if not x[1]]; print("test_selfcheck_override: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
