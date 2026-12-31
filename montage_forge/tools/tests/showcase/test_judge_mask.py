#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "heldout", "gates", "showcase")]; sys.dont_write_bytecode = True
import judge_mask as JM
import sc_common as SC
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

TITLES = ["c%d" % i for i in range(8)]
def cards(ts, lst="To Do"): return [{"title": t, "list": lst, "due": None} for t in ts]


def mk(created="2025-01-02 10:00:00"):
    d = tempfile.mkdtemp(prefix="mf_jmask_"); [os.makedirs(os.path.join(d, x)) for x in ("tasks", "oracle_generation", "logs/showcase")]
    json.dump({"form": "saas", "page_field": "page", "shell_paths": ["page"],
               "field_class": {"page": "presentation", "cards": "logic", "names": "logic", "out": "logic", "res__n": "logic"}},
              open(os.path.join(d, "tier_config.json"), "w"))
    json.dump({"created": created, "gaps": {}}, open(os.path.join(d, "logs", "showcase", "gaps.json"), "w"))
    s0 = {"page": "board", "cards": cards(TITLES), "names": list(TITLES), "out": "a", "res__n": 1, "_nv": []}
    s1 = dict(s0, cards=cards(TITLES) + [{"title": "new", "list": "To Do", "due": ""}], names=TITLES + ["new"], out="b")
    s2 = dict(s1, cards=[dict(c, list="Done") if c["title"] == "c3" else c for c in s1["cards"]], out="c", _nv=["out"])
    steps = [{"op": "add_card", "args": {"title": "new"}}, {"op": "move_card", "args": {"title": "c3", "to": "Done"}}]
    task = {"id": "S1", "src": "showcase", "objective": "整理看板上的卡片", "clean_steps": steps, "tests": [
        {"id": "t_big", "rt": "valid", "logic": [{"kind": "value", "path": "cards", "op": "eq", "value": s2["cards"], "at": 2}]},
        {"id": "t_pres", "rt": "valid", "logic": [{"kind": "value", "path": "page", "op": "eq", "value": "board", "at": 1},
                                                    {"kind": "value", "path": "res__n", "op": "eq", "value": 1, "at": 1}]},
        {"id": "t_nv", "rt": "valid", "logic": [{"kind": "value", "path": "out", "op": "eq", "value": "c", "at": 2}]},
        {"id": "t_names", "rt": "valid", "logic": [{"kind": "value", "path": "names", "op": "eq", "value": s2["names"], "at": 2}]},
        {"id": "t_ok", "rt": "valid", "logic": [{"kind": "value", "path": "out", "op": "eq", "value": "b", "at": 1}]}]}
    json.dump([task], open(os.path.join(d, "tasks", "ledger.json"), "w"))
    json.dump({"id": "S1", "frozen": [t["id"] for t in task["tests"]], "runs": [{"states": [s0, s1, s2]}, {"states": [s0, s1, s2]}]},
              open(os.path.join(d, "oracle_generation", "S1.json"), "w"))
    return d, task


d, task = mk()
try:
    sc = JM.selfcheck(d, [task])
    rs = {(i["test"], i["idx"]): i["reason"] for i in sc["items"]}
    ck("自检:≥8 项整值 eq → big_struct;presentation 字段 → presentation;_nv → nv;res__n 和正常断言不报",
       rs.get(("t_big", 0)) == "big_struct" and rs.get(("t_pres", 0)) == "presentation" and rs.get(("t_nv", 0)) == "nv" and rs.get(("t_names", 0)) == "big_struct"
       and ("t_ok", 0) not in rs and ("t_pres", 1) not in rs, sc["items"])
    M = JM.build_mask(d)
    me = {(e["test"], e["idx"]): e for e in M["mask"]}
    big = me[("t_big", 0)]
    paths = sorted((s["path"], s["op"]) for s in big.get("split") or [])
    ck("掩码:cards 整值 eq → split(新卡全部子键 + 钉身份;被移动的卡只比 list;条数变过 len_eq;期望 null 的子项不断言)",
       big["action"] == "split" and ("cards/8/title", "eq") in paths and ("cards/3/list", "eq") in paths and ("cards/3/title", "eq") in paths
       and ("cards", "len_eq") in paths and ("cards/8/due", "eq") in paths and not any(p.startswith("cards/0/") for p, _ in paths), (big["action"], paths, big.get("note")))
    nm = me[("t_names", 0)]
    ck("掩码:names 整值 eq → contains 新项 + len_eq", nm["action"] == "split" and sorted((s["path"], s["op"], s["value"]) for s in nm["split"]) == [("names", "contains", "new"), ("names", "len_eq", 9)], nm.get("split"))
    ck("掩码:presentation / nv → skip", me[("t_pres", 0)]["action"] == "skip" and me[("t_nv", 0)]["action"] == "skip")
    ck("掩码格式与规范一致(schema judge_mask/v1、summary 键)", M["schema"] == "judge_mask/v1" and {"entries", "by_reason", "by_action", "split_assertions_total",
       "category_counts_with_overlap", "tasks_without_scoring_after_mask", "tests_without_scoring_after_mask"} <= set(M["summary"]), M["summary"])
    ck("掩码后:t_pres 只剩 res__n、t_nv 无计分断言(tests_without_scoring_after_mask)", M["tests_without_scoring_after_mask"].get("S1") == ["t_nv"], M["tests_without_scoring_after_mask"])
    t2, stale = JM.apply_mask(task, M)
    lg = {tt["id"]: tt["logic"] for tt in t2["tests"]}
    ck("apply_mask:skip 去掉、split 换成拆出的断言,原题不动", not stale and lg["t_nv"] == [] and [x["path"] for x in lg["t_pres"]] == ["res__n"]
       and len(lg["t_big"]) == len(big["split"]) and task["tests"][0]["logic"][0]["path"] == "cards", (stale, lg["t_pres"]))
    t3 = json.loads(json.dumps(task)); t3["tests"][2]["logic"][0]["at"] = 1
    ck("apply_mask:path / op / at 对不上 → stale,照原样判", JM.apply_mask(t3, M)[1] == [("t_nv", 0)])
    cmp_ = JM.compare(M, M)
    ck("compare:自己比自己无差异", cmp_["n_only_new"] == cmp_["n_only_old"] == cmp_["n_action_or_reason_diff"] == cmp_["n_split_body_diff"] == 0)
    tc = json.load(open(os.path.join(d, "tier_config.json")))
    ck("enforced:建账本的 app 拦", JM.enforced(d, tc)[0] is True)
    r = SC.task_check(d, task, tc)
    ck("task_check:未覆盖的判卷自检问题进 errors(4 条)", sum(1 for e in r["errors"] if e.startswith("判卷自检")) == 4, [e for e in r["errors"] if e.startswith("判卷")])
    os.makedirs(os.path.join(d, "logs", "showcase"), exist_ok=True); json.dump(M, open(os.path.join(d, JM.MASK_REL), "w"))
    r = SC.task_check(d, task, tc)
    ck("task_check: judge_mask.json 覆盖的不再报", not any(e.startswith("判卷自检") for e in r["errors"]), [e for e in r["errors"] if e.startswith("判卷")])
    os.remove(os.path.join(d, JM.MASK_REL))
    tc_rep = dict(tc, showcase={"judge_selfcheck": "report"})
    r = SC.task_check(d, task, tc_rep)
    ck("tier_config.showcase.judge_selfcheck=report → 只进 warn", JM.enforced(d, tc_rep)[0] is False and not any(e.startswith("判卷自检") for e in r["errors"])
       and sum(1 for e in r["warn"] if e.startswith("判卷自检")) == 4)
    ck("tier_config.showcase.judge_selfcheck=enforce 可显式打开", JM.enforced(d, dict(tc, showcase={"judge_selfcheck": "enforce"}))[0] is True)
    E = SC.lint(task, tc, judge_static=True)
    ck("lint judge_static:设计阶段拦 presentation 字段断言与字面量 ≥8 项整值 eq", sum(1 for e in E if e.startswith("judge:")) == 3 and not any(e.startswith("judge:") for e in SC.lint(task, tc)), E)
    import subprocess
    p = subprocess.run([sys.executable, os.path.join(T, "heldout", "judge_selfcheck.py"), "--app", d], capture_output=True, text=True)
    out = json.load(open(os.path.join(d, "logs", "judge_selfcheck.json")))
    ck("judge_selfcheck main:与 scan 同结果、exit 2", p.returncode == 2 and len(out["items"]) == len([i for i in sc["items"] if "presentation_field" not in i["why"] or len(i["why"]) > 1]), (p.returncode, len(out["items"])))
finally:
    shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_judge_mask: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
