#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, subprocess, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
sys.path[:0] = [os.path.join(TOOLS, d) for d in ("lib", "heldout", "gates", "showcase")]
sys.dont_write_bytecode = True
import count_content as CC
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

TC_BASE = {"field_class": {"cards": "logic", "commentTexts": "logic", "checklists": "logic", "detailDates": "logic", "rowCount": "presentation", "wordCount": "logic", "content": "logic", "page": "presentation"},
           "nav_ops": ["to_board", "open_card", "close_detail"]}
TC = dict(TC_BASE, count_fields=[
    {"field": "cards.badges", "shape": "int_line", "content": ["commentTexts"], "what": "卡面评论数", "owner": {"count": "title", "content": "current"}},
    {"field": "cards.badges", "shape": "frac_line", "content": ["checklists"], "what": "卡面清单进度 n/m", "owner": {"count": "title", "content": "current"}},
    {"field": "cards.dueText", "content": ["detailDates"], "what": "卡面日期徽标", "owner": {"count": "title", "content": "current"}},
])


def A(path, value, at, op="eq"): return {"kind": "value", "path": path, "op": op, "value": value, "at": at}


def task(tid, tests, steps=None, src="heldout"):
    steps = steps or [{"op": "add_card", "args": {}}, {"op": "open_card", "args": {}}, {"op": "add_comment", "args": {}}, {"op": "to_board", "args": {}}]
    return {"id": tid, "src": src, "clean_steps": steps, "tests": [{"id": "%s_c%d" % (tid, i), "rt": "valid", "gate": [], "logic": lg} for i, lg in enumerate(tests, 1)]}


t_cm = task("C1", [[A("cards/3/badges", "1", 4)]])
r = CC.scan([t_cm], TC)
ck("评论数(单独一行整数)没配 commentTexts → 命中", [(x["task"], x["what"], x["need"]) for x in r["items"]], [("C1", ["卡面评论数"], ["commentTexts"])])
t_ok = task("C2", [[A("cards/3/badges", "1", 4), A("commentTexts", ["hi there"], 3)]])
ck("同 test 有 commentTexts 实质断言 → 不命中", CC.scan([t_ok], TC)["n"], 0)
t_weak = task("C3", [[A("cards/3/badges", "1", 4), A("commentTexts", ["x"], 3, op="ne")]])
ck("内容断言是弱断言(ne)→ 仍命中", CC.scan([t_weak], TC)["n"], 1)
t_both = task("C4", [[A("cards/3/badges", "1\n1/2", 4), A("checklists", [{"title": "a"}], 3)]])
ck("'1\\n1/2' 两种形状,只配了清单 → 只缺评论", [x["what"] for x in CC.scan([t_both], TC)["items"]], [["卡面评论数"]])
t_frac = task("C5", [[A("cards/3/badges", "0/2", 4)]])
ck("n/m 形状 → 要 checklists", CC.scan([t_frac], TC)["items"][0]["need"], ["checklists"])
t_lbl = task("C6", [[A("cards/3/badges", "Urgent", 4)]])
ck("徽标里没有计数形状(标签文字)→ 不算计数断言", CC.scan([t_lbl], TC)["n_count"], 0)
t_gt = task("C7", [[A("cards/3/badges", "$GT", 4)]])
g = CC.scan([t_gt], TC)["items"]
ck("$GT 看不出形状 → 配任一形状即可;一条都没配 → 命中且列出两种", (len(g), sorted(g[0]["need"]), g[0]["shape_known"]), (1, ["checklists", "commentTexts"], False))
t_gt2 = task("C8", [[A("cards/3/badges", "$GT", 4), A("checklists", "$GT", 3)]])
ck("$GT + 任一形状内容 → 不命中", CC.scan([t_gt2], TC)["n"], 0)
ck("$GT 但有读值 → 按读值判形状(读值 '2' 只要评论)", CC.scan([t_gt2], TC, lambda tid: [{}, {}, {}, {}, {"cards": [{}, {}, {}, {"badges": "2"}]}])["n"], 1)
t_pres = task("P1", [[A("rowCount", 3, 2)]])
rp_ = CC.scan([t_pres], TC_BASE)
ck("presentation 计数字段不计分 → 不算计数断言、报 dropped", (rp_["n_count"], "rowCount" in rp_["dropped"]), (0, True))
t_other = task("X1", [[A("cards/3/badges", "1", 4)], [A("commentTexts", ["c"], 3)]])
ck("scope=task:别的 test 有内容 → 不命中", CC.scan([t_other], TC, scope="task")["n"], 0)
ck("scope=read:别的 test 在同一读点(3→4 只隔 to_board)→ 不命中", CC.scan([t_other], TC, scope="read")["n"], 0)
ck("scope=strict:at 不同 → 命中", CC.scan([t_other], TC, scope="strict")["n"], 1)
t_far = task("X2", [[A("cards/3/badges", "1", 4)], [A("commentTexts", ["c"], 2)]])
ck("scope=read:中间隔了写步(add_comment)→ 命中", CC.scan([t_far], TC, scope="read")["n"], 1)
ck("void test 里的计数不算", CC.scan([dict(t_cm, tests=[dict(t_cm["tests"][0], rt="void")])], TC)["n_count"], 0)
ck("tier_config.count_content_scope 生效", CC.scan([t_other], dict(TC, count_content_scope="strict"))["scope"], "strict")

tc_l = dict(TC_BASE, count_fields=[{"field": "groups.count", "content": ["tasks"], "what": "分组计数"}])
tg = task("G1", [[A("groups/0/count", 3, 2)]])
t_def = task("D1", [[A("wordCount", 5, 2)]])
ck("缺省通用口径 wordCount 命中", CC.scan([t_def], TC_BASE)["items"][0]["need"], ["content", "text", "output"])
ck("tier_config.count_fields(列表)", (CC.scan([tg], tc_l)["items"][0]["need"], CC.scan([tg], tc_l)["pairs_src"]), (["tasks"], "tier_config.count_fields"))
ck("显式 count_fields 后缺省口径不再生效", CC.scan([t_def], tc_l)["n"], 0)
ck("count_fields 简写 {字段: [内容]}", CC.scan([tg], dict(TC_BASE, count_fields={"groups.count": ["tasks"]}))["n"], 1)
ck("count_fields = [] → 本 app 没有计数字段", CC.scan([t_def], dict(TC_BASE, count_fields=[]))["n_count"], 0)
M = {"readers": {"L_groups": {"fields": ["groups"], "count_of": {"content": ["tasks"], "what": "状态分组计数"}}}}
ents, src, _ = CC.pairs(TC_BASE, model=M)
ck("状态模型 readers.count_of(field 缺省取读者 fields)", ([e["field"] for e in ents], src), (["groups"], "deps/statemodel.json readers.count_of"))

# ---- mode
d = tempfile.mkdtemp(prefix="cc_mode_")
def mk(name, gaps=None, freeze=False, tc=None):
    p = os.path.join(d, name); os.makedirs(os.path.join(p, "logs", "showcase"), exist_ok=True)
    if gaps: json.dump({"created": gaps}, open(os.path.join(p, "logs", "showcase", "gaps.json"), "w"))
    if freeze: open(os.path.join(p, "FREEZE_NOTE.md"), "w").write("x")
    json.dump(tc or {}, open(os.path.join(p, "tier_config.json"), "w")); return p
ck("缺省 → enforce", CC.mode(mk("new", "2025-01-02 08:00:00"))[0], "enforce")
ck("冻结包 → report", CC.mode(mk("frz", "2025-01-02 08:00:00", True))[0], "report")
ck("count_content_lint=false → off", CC.mode(mk("off", tc={"count_content_lint": False}))[0], "off")
ck("count_content_lint=report → report", CC.mode(mk("rep", tc={"count_content_lint": "report"}))[0], "report")
ck("count_content_lint=enforce 显式 → enforce", CC.mode(mk("exp", freeze=True, tc={"count_content_lint": "enforce"}))[0], "enforce")

import sc_common as SC
st = task("S1", [[A("cards/3/badges", "1", 4)]], src="showcase"); st["objective"] = "我要给卡片加一条评论并确认卡面显示"
E1 = [e for e in SC.lint(st, dict(TC, _count_content_mode="enforce")) if e.startswith("count_content")]
E2 = [e for e in SC.lint(st, dict(TC, _count_content_mode="report")) if e.startswith("count_content")]
ck("离线机检:enforce 拦、report 不拦", (len(E1), len(E2)), (1, 0))
ck("离线机检:没注入 mode 且没给 app → 按开关 enforce;关掉 → 不拦",
   (len([e for e in SC.lint(st, TC) if e.startswith("count_content")]), len([e for e in SC.lint(st, dict(TC, count_content_lint=False)) if e.startswith("count_content")])), (1, 0))

cur = "Card A"
def st_(k, view="card", cm=None, nv=None, badges="1"):
    s = {"page": "main", "view": view, "current": cur if view == "card" else None, "commentTexts": cm if view == "card" else None,
         "cards": [{"title": "x"}, {"title": "y"}, {"title": "z"}, {"title": cur, "badges": badges}], "_nv": nv or ([] if view == "card" else ["commentTexts"])}
    return s
run = [st_(0, "board"), st_(1, "board"), st_(2, cm=[]), st_(3, cm=["hello world"]), st_(4, "board")]
ofix = lambda runs: (lambda tid: ("oracle_generation", runs))
fp = CC.fix_plan([t_cm], TC, ofix([run, run]))
ck("同一读点(3→4 只隔 to_board)可补 commentTexts@3", [(x["add"]["path"], x["add"]["at"], x["add"]["value"], x["read"]) for x in fp["fixable"]], [("commentTexts", 3, ["hello world"], "same")])
run2 = [dict(s) for s in run]; run2[3] = st_(3, cm=["other"])
ck("两趟不一致 → 人工", (len(CC.fix_plan([t_cm], TC, ofix([run, run2]))["fixable"]), "两趟不一致" in CC.fix_plan([t_cm], TC, ofix([run, run2]))["manual"][0]["reason"]), (0, True))
ck("只有 1 趟 → 人工", "只有 1 趟" in CC.fix_plan([t_cm], TC, ofix([run]))["manual"][0]["reason"], True)
runv = [dict(s) for s in run]; runv[3] = st_(3, cm=["hello world"], nv=["commentTexts"])
fpv = CC.fix_plan([t_cm], TC, ofix([runv, runv]))
ck("内容字段在该步 _nv → 不补、原因写不可见", (len(fpv["fixable"]), "不可见" in fpv["manual"][0]["reason"]), (0, True))
runo = [dict(s) for s in run]; runo[3] = dict(st_(3, cm=["hello world"]), current="Another card")
ck("内容视图对象 ≠ 计数对象(owner)→ 不补", "不是同一个" in CC.fix_plan([t_cm], TC, ofix([runo, runo]))["manual"][0]["reason"], True)
runb = [dict(s) for s in run]; runb[3] = st_(3, cm=["c%d" % i for i in range(9)])
ck("内容 ≥ big_struct_min_keys 项 → 不补", "整值" in CC.fix_plan([t_cm], TC, ofix([runb, runb]))["manual"][0]["reason"], True)
t_two = task("C9", [[A("cards/3/badges", "1", 4)], [A("cards/3/badges", "1", 4)]])
fp2 = CC.fix_plan([t_two], TC, ofix([run, run]))
ck("scope=task:同题同字段只补一条,另一条记 covered", (len(fp2["fixable"]), len(fp2["covered"])), (1, 1))
ck("eval_check 不过 → 转人工(原因照抄)", CC.fix_plan([t_cm], TC, ofix([run, run]), eval_check=lambda t, n, r, tid: (False, "判卷自检不过(env_bound)"))["manual"][0]["reason"], "判卷自检不过(env_bound)")
import copy
tt = copy.deepcopy(t_cm); n = CC.apply_fix(tt, fp["fixable"])
ck("apply_fix 加在计数断言所在 test 末尾、不加步骤", (n, len(tt["tests"][0]["logic"]), tt["tests"][0]["logic"][-1]["src"], len(tt["clean_steps"])), (1, 2, "count_content_fix", 4))
ck("补完再扫 → 0", CC.scan([tt], TC)["n"], 0)

app = mk("cli", "2025-01-02 08:00:00", tc=TC)
os.makedirs(os.path.join(app, "tasks"), exist_ok=True); os.makedirs(os.path.join(app, "oracle_generation"), exist_ok=True)
json.dump([t_cm, t_ok], open(os.path.join(app, "tasks", "ledger.json"), "w"), ensure_ascii=False, indent=1)
json.dump({"id": "C1", "runs": [{"states": run}, {"states": run}]}, open(os.path.join(app, "oracle_generation", "C1.json"), "w"))
FIX = os.path.join(TOOLS, "heldout", "count_content_fix.py")
before = open(os.path.join(app, "tasks", "ledger.json")).read()
p = subprocess.run([sys.executable, FIX, "check", "--app", app], capture_output=True, text=True)
ck("check:新 app 有命中 → 退出码 3", p.returncode, 3)
p = subprocess.run([sys.executable, FIX, "fix", "--app", app, "--out", os.path.join(d, "rep.json")], capture_output=True, text=True)
ck("fix dry-run:退出码 0、账本不变", (p.returncode, open(os.path.join(app, "tasks", "ledger.json")).read() == before), (0, True))
ck("fix dry-run 报告:fixable 1", len(json.load(open(os.path.join(d, "rep.json")))["fixable"]), 1)
p = subprocess.run([sys.executable, FIX, "fix", "--app", app, "--apply"], capture_output=True, text=True)
L2 = json.load(open(os.path.join(app, "tasks", "ledger.json")))
bk = [x for x in os.listdir(os.path.join(app, "logs", "count_content")) if x.startswith("backup_")]
ck("fix --apply:写回 + 备份 + 子集账本 + 提示重新审题", (p.returncode, len(L2[0]["tests"][0]["logic"]), len(bk), any(x.startswith("review_subset_") for x in os.listdir(os.path.join(app, "logs", "count_content"))), "重新审题" in p.stdout),
   (0, 2, 1, True, True))
ck("fix --apply 后 check → 0", subprocess.run([sys.executable, FIX, "check", "--app", app], capture_output=True, text=True).returncode, 0)
open(os.path.join(app, "FREEZE_NOTE.md"), "w").write("x")
ck("冻结包 --apply 没有 --allow-frozen → 退出码 2", subprocess.run([sys.executable, FIX, "fix", "--app", app, "--apply"], capture_output=True, text=True).returncode, 2)
shutil.rmtree(d, ignore_errors=True)

bad = 0
for n, ok, g, w in R:
    print(("ok  " if ok else "FAIL"), n, "" if ok else "  got=%r want=%r" % (g, w))
    bad += not ok
print("%d/%d" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
