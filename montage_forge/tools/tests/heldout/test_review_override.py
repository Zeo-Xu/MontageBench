#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
import test_env  # noqa
T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(T, "showcase"))
import review_override as RO, heldout_gate as HG, gapbook as GB, heldout_llm_review as LR
import sc_common as SC
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

DEC = "standards/POLICY.md"
EV = [{"type": "real_device", "ref": "logs/showcase/override_evidence/S1.json"}]
H = {"id": "TH1", "src": "heldout", "objective": "做点事", "clean_steps": [{"op": "add_reaction", "args": {}}, {"op": "rename", "args": {"text": "x"}}],
     "tests": [{"id": "t1", "logic": [{"path": "cards", "op": "eq", "value": ["x"], "at": 2}]}]}
S = {"id": "S1", "src": "showcase", "objective": "选 Full edit 权限", "target_gaps": ["cell:main::click:button|full edit"], "clean_steps": [{"op": "click", "args": {"label": "full edit"}}],
     "tests": [{"id": "t1", "logic": [{"path": "x", "op": "eq", "value": "y", "at": 1}]}]}
ov = lambda **k: dict({"kind": "override", "reason": "真机证据与审题意见矛盾,复核后 keep", "by": "t", "decision": DEC, "evidence": EV}, **k)

ck("简式条目(只有 reason)合法", RO.validate({"reason": "已由新版取代(superseded)"})[0])
ck("override 没证据 → 不合法", RO.validate(ov(evidence=[]))[0], False)
ck("override 证据类型不在清单 / ref 空 → 不合法", RO.validate(ov(evidence=[{"type": "感觉", "ref": "x"}, {"type": "driver", "ref": ""}]))[0], False)
ck("override 不引 decision / decision 文件不存在 → 不合法", (RO.validate(ov(decision=""))[0], RO.validate(ov(decision="standards/不存在.md"))[0]), (False, False))
ck("override 合法(真机回执 + decision)", RO.validate(ov(), H)[0])
ck("题面在 override 之后改过(task_sha 不同)→ 失效", RO.validate(ov(task_sha="0" * 16), H)[0], False)
ck("task_sha 与当前题面一致 → 合法", RO.validate(ov(task_sha=RO.task_sha(H)), H)[0])
ck("task_sha 与 held-out 审题记录同口径", RO.task_sha(H), HG.task_sha(H))
ck("used_only 顺路格要写 cell", RO.validate(ov(rule="used_only_override"), H)[0], False)
ck("used_only held-out 顺路格(add reaction)合法", RO.validate(ov(rule="used_only_override", cell="main::add_reaction"), H, "heldout")[0])
ck("used_only 展示层:格是本题目标缺口(Full edit)→ 不合法(需要实质断言)", RO.validate(ov(rule="used_only_override", cell="main::click:button|full edit"), S, "showcase")[0], False)
ck("used_only 展示层:控件名命中目标缺口也拦", RO.validate(ov(rule="used_only_override", cell="full edit"), S, "showcase")[0], False)
ck("used_only 展示层:非目标的顺路格合法", RO.validate(ov(rule="used_only_override", cell="main::click:button|watch"), S, "showcase")[0])

d = tempfile.mkdtemp(prefix="mf_ovr_")
try:
    os.makedirs(os.path.join(d, "logs", "showcase")); os.makedirs(os.path.join(d, "tasks"))
    H2 = dict(H, id="TH2"); H3 = dict(H, id="TH3")
    json.dump([H, H2, H3, S], open(os.path.join(d, "tasks", "ledger.json"), "w"))
    with open(os.path.join(d, "logs", "heldout_llm_review.jsonl"), "w") as f:
        for tid, v, g in (("TH1", "fix", "ok"), ("TH2", "delete", "ok"), ("TH3", "fix", "ok")):
            f.write(json.dumps({"id": tid, "task_sha": HG.task_sha(H), "verdict": v, "gt_ok": g, "verdict_reason": "要断言表情计数", "fix_plan": "加断言"}) + "\n")
    with open(os.path.join(d, "logs", "showcase", "llm_review.jsonl"), "w") as f:
        f.write(json.dumps({"id": "S1", "verdict": "fix", "gt_ok": "ok", "verdict_reason": "未加载完"}) + "\n")
    json.dump({"TH1": ov(rule="used_only_override", cell="main::add_reaction", task_sha=HG.task_sha(H)), "TH2": ov(evidence=[])},
              open(os.path.join(d, RO.FILES["heldout"]), "w"))
    recs, res, _ = HG.load_reviews(d, {})
    ck("held-out 门:delete + 不合法 override → 仍拦(blocked)", HG.review_status(H2, recs, res)[0], "blocked")
    json.dump({"TH1": ov(rule="used_only_override", cell="main::add_reaction", task_sha=HG.task_sha(H)), "TH2": ov()}, open(os.path.join(d, RO.FILES["heldout"]), "w"))
    recs, res, _ = HG.load_reviews(d, {})
    ck("held-out 门:delete + 合法 override → resolved", HG.review_status(H2, recs, res)[0], "resolved")
    g = GB.gaps_from_review(d, {})
    ck("gapbook:fix + 合法 override 的不再开 review 缺口;没 override 的照开", sorted(g), ["review:TH3"])
    ck("门2 审题项:fix 没 override → 不过", SC.review_status(d, "S1", S)[0], False)
    json.dump({"S1": {"reason": "复核规则: 真机是标准答案(简式条目)", "by": "reviewer"}}, open(os.path.join(d, RO.FILES["heldout"]), "w"))
    ck("门2 审题项:兼容读 held-out 文件里的简式条目", SC.review_status(d, "S1", S), (True, "resolved"))
    RO.add(d, "showcase", "S1", "真机复核宽高不联动,审题未加载完属误判", DEC, EV, "test", task=S)
    ck("montage-forge review override add:写进展示层 resolved,门2 认 override", SC.review_status(d, "S1", S), (True, "override"))
    ck("override 带 task_sha;题面改了 → 门2 不认", SC.review_status(d, "S1", dict(S, objective="改过了"))[0], False)
    ck("展示层 applies(流水线审题段按 keep)", RO.applies(d, S, "showcase")[0])
    try:
        RO.add(d, "showcase", "S1", "顺路操作不断言", DEC, EV, "test", rule="used_only_override", cell="full edit", task=S); ok_ = False
    except SystemExit: ok_ = True
    ck("add:展示层目标缺口按 used_only_override → 拒写", ok_)
    ck("check 子命令:全部合法 → 退出码 0", RO.main(["--app", d, "check"]), 0)
finally:
    shutil.rmtree(d)

tmpl = open(os.path.join(T, "heldout", "heldout_llm_review_prompt.txt"), encoding="utf-8").read()
ph = LR.build_prompt(tmpl, "ctx", {"id": "TH1"}, "heldout"); ps = LR.build_prompt(tmpl, "ctx", {"id": "S1"}, "showcase")
ck("提示词有 {LAYER_RULE} 占位且被替换", "{LAYER_RULE}" in tmpl and "{LAYER_RULE}" not in ph and "{LAYER_RULE}" not in ps)
ck("held-out 提示词:顺路\"用到\"步不要求断言效果", "does NOT need an assertion" in ph and "HELD-OUT" in ph)
ck("展示层提示词:目标缺口不适用豁免", "does NOT apply" in ps and "target_gaps" in ps)
ck("payload:展示题带 layer / target_gaps", (lambda p: (p.get("layer"), p.get("target_gaps")))(LR.payload(tempfile.gettempdir(), {}, S)), ("showcase", S["target_gaps"]))

GE, GN, GD = "cell:main::click:button|full edit", "cell:main::click:button|help", "dep:EC0001"
GAPS = {GE: {"type": "cell", "target": {"unit": "main::click:button|full edit", "conclusion": "effect"}},
        GN: {"type": "cell", "target": {"unit": "main::click:button|help", "conclusion": "no_effect"}},
        GD: {"type": "dep", "target": {"writer": "main::click:button|help"}}}
S2 = dict(S, id="S2", target_gaps=[GE, GN, GD, "cell:main::gone"])
ck("split:effect 格 + 依赖 + 账本里没有的 → 要断言;no_effect 格 → 只用到", SC.split_target_gaps(S2["target_gaps"], GAPS), ([GE, GD, "cell:main::gone"], [GN]))
ck("split:untestable / exhausted 也只要求用到(与 cell_closed 同口径)",
   SC.split_target_gaps(["a", "b"], {"a": {"type": "cell", "target": {"conclusion": "untestable"}}, "b": {"type": "cell", "target": {"conclusion": "exhausted"}}}), ([], ["a", "b"]))
ck("split:没给账本 → 全部按要断言(保守)", SC.split_target_gaps([GE, GN], None), ([GE, GN], []))
ck("cell_effect_required 与 cell_closed 同一判定:no_effect 格用到即关",
   SC.cell_closed(GAPS[GN], {}, {"units": [{"main::click:button|help"}], "subs": []})[0] and not SC.cell_effect_required(GAPS[GN]["target"]))
ck("cell_closed:effect 格只用到不关", SC.cell_closed(GAPS[GE], {}, {"units": [{"main::click:button|full edit"}], "subs": []})[0], False)
d = tempfile.mkdtemp(prefix="mf_ovr2_")
try:
    os.makedirs(os.path.join(d, "logs", "showcase"))
    ck("payload:没有账本 → 目标全进 target_gaps,target_used_only 空",
       (lambda p: (p["target_gaps"], p["target_used_only"]))(LR.payload(d, {}, S2)), (S2["target_gaps"], []))
    json.dump({"gaps": GAPS}, open(os.path.join(d, "logs", "showcase", "gaps.json"), "w"))
    p2 = LR.payload(d, {}, S2)
    ck("payload:展示题 target_gaps = effect 格 + 依赖(+ 账本外),target_used_only = no_effect 格",
       (p2["layer"], p2["target_gaps"], p2["target_used_only"]), ("showcase", [GE, GD, "cell:main::gone"], [GN]))
    ck("payload:held-out 题不带 target_*", "target_used_only" in LR.payload(d, {}, H), False)
    ck("used_only 展示层(带账本):no_effect 目标格 → 合法(只要求用到)", RO.validate(ov(rule="used_only_override", cell="main::click:button|help"), S2, "showcase", app=d)[0])
    ck("used_only 展示层(带账本):控件名命中 no_effect 目标格 → 合法", RO.validate(ov(rule="used_only_override", cell="help"), S2, "showcase", app=d)[0])
    ck("used_only 展示层(带账本):effect 目标格仍拒", RO.validate(ov(rule="used_only_override", cell="full edit"), S2, "showcase", app=d)[0], False)
    ck("used_only 展示层(带账本):依赖目标仍拒", RO.validate(ov(rule="used_only_override", cell="EC0001"), S2, "showcase", app=d)[0], False)
    ck("used_only 展示层(不给 app):no_effect 目标格按保守口径拒", RO.validate(ov(rule="used_only_override", cell="help"), S2, "showcase")[0], False)
    os.makedirs(os.path.join(d, "tasks")); json.dump([S2], open(os.path.join(d, "tasks", "ledger.json"), "w"))
    e_ = RO.add(d, "showcase", "S2", "顺路操作 help 原站无可观测变化", DEC, EV, "test", rule="used_only_override", cell="help", task=S2)
    ck("add:no_effect 目标格按 used_only_override → 写入;applies / 门2 认", (RO.applies(d, S2, "showcase")[0], SC.review_status(d, "S2", S2)), (True, (True, "override")))
    try:
        RO.add(d, "showcase", "S2", "顺路操作不断言", DEC, EV, "test", rule="used_only_override", cell="full edit", task=S2); ok_ = False
    except SystemExit: ok_ = True
    ck("add:effect 目标格按 used_only_override → 仍拒写", ok_)
finally:
    shutil.rmtree(d)
ck("展示层提示词:说明 target_used_only 只要求用到", "target_used_only" in ps and "do NOT require an\nassertion" in ps)

for n, ok, got, want in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  got=%r want=%r" % (got, want)))
bad = [x for x in R if not x[1]]; print("test_review_override: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
