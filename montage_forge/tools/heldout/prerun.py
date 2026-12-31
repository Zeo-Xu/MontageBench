#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prerun.py — Optional post-hoc replica diagnostic runner for held-out tasks."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, datetime, hashlib, json, os, shlex, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, p)


def jl_read(p):
    out = []
    if p and os.path.exists(p):
        for l in open(p, encoding="utf-8"):
            l = l.strip()
            if l:
                try:
                    out.append(json.loads(l))
                except Exception:
                    pass
    return out


def tsha(t):
    return hashlib.sha1(json.dumps({k: t.get(k) for k in ("clean_steps", "tests")}, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


class App:
    def __init__(self, app, gates, outdir=None):
        self.app = os.path.abspath(app)
        self.gates = gates
        sys.path.insert(0, gates)
        os.environ.setdefault("JUDGING_COMPARATORS_DIR", gates)
        import comparators as CM, oracle_selftest as OS, heldout_gate as HG
        self.CM, self.OS, self.HG = CM, OS, HG
        try:
            import judge as J
        except Exception:
            J = None
        self.J = J
        self.tc = jload(os.path.join(self.app, "tier_config.json"), {}) or {}
        raw = jload(os.path.join(self.app, "tasks", "ledger.json"), []) or []
        self.L = raw.get("tasks") if isinstance(raw, dict) else raw
        self.H = [t for t in self.L if isinstance(t, dict) and t.get("src") == "heldout" and not t.get("inj_of")]
        self.shown = [t for t in self.L if isinstance(t, dict) and t.get("src") != "heldout" and not t.get("inj_of")]
        self.out = os.path.abspath(outdir) if outdir else os.path.join(self.app, "logs", "heldout", "prerun")
        OC = HG._oc()
        if hasattr(OC, "use_app"):
            OC.use_app(self.app)
        self.OC = OC
        self.ctx = HG.AppCtx(self.app, self.tc, ledger=self.L)
        self.decls = CM.FieldDecls(self.tc, app=self.app)
        self.cfg = self.tc.get("prerun") or {}

    def p(self, *a):
        return os.path.join(self.out, *a)


def do_plan(A, a):
    rep = a.replica or A.cfg.get("replica")
    if not rep:
        R = {"status": "skipped", "note": "没有可用的复刻件(tier_config.prerun.replica 未设、--replica 未给)；冻结前预跑跳过，在冻结报告里注明", "ts": now()}
        jdump(R, A.p("PRERUN.json"))
        print(R["note"])
        return 7
    pick, meta = A.OS.select_by_field_coverage(A.H, n=a.n, seed=a.seed)
    byid = {t["id"]: t for t in A.H}
    plan = {
        "replica": rep, "seed": a.seed, "ts": now(), "method": "field_coverage_greedy", **meta, "n": len(pick),
        "tasks": [
            {"task": tid, "sha": tsha(byid[tid]),
             "fields": sorted({x["path"].split("/")[0] for _, _, x in A.OS.valid_asserts(byid[tid])})}
            for tid in pick
        ],
    }
    jdump(plan, A.p("PLAN.json"))
    print("PLAN: 复刻件 %s · %d 题(字段 %d 个，贪心覆盖用 %d 题，目标 %d)· 覆盖不到的字段 %s → %s" % (
        rep, len(pick), meta["fields"], meta["greedy"], meta["n_target"], meta["uncoverable"] or "无", A.p("PLAN.json")))
    return 0


def do_run(A, a):
    plan = jload(A.p("PLAN.json"))
    if not plan:
        print("先跑 plan", file=sys.stderr)
        return 2
    tpl = a.runner or A.cfg.get("runner")
    if not tpl:
        print("没有回放驱动命令: tier_config.prerun.runner 或 --runner(占位符 {app} {plan} {out} {replica})", file=sys.stderr)
        return 2
    od = A.p("replay")
    os.makedirs(od, exist_ok=True)
    cmd = tpl.format(app=shlex.quote(A.app), plan=shlex.quote(A.p("PLAN.json")), out=shlex.quote(od), vms=1, replica=shlex.quote(plan["replica"]))
    print("run: %s" % cmd)
    t0 = time.time()
    r = subprocess.run(cmd, shell=True, cwd=A.app)
    jdump({"cmd": cmd, "rc": r.returncode, "seconds": round(time.time() - t0), "ts": now()}, A.p("replay", "RUN_META.json"))
    if not os.path.exists(os.path.join(od, "reads_trace.json")):
        print("驱动没写出 %s/reads_trace.json" % od, file=sys.stderr)
        return 2
    return 0 if r.returncode == 0 else 2


def do_judge(A, a):
    OS, CM = A.OS, A.CM
    plan = jload(A.p("PLAN.json"))
    if not plan:
        print("先跑 plan", file=sys.stderr)
        return 2
    rp = a.reads or A.p("replay", "reads_trace.json")
    rt = jload(rp)
    if not rt:
        print("没有读值 %s" % rp, file=sys.stderr)
        return 2
    recs = {r["task"]: r for r in rt.get("results") or []}
    byid = {t["id"]: t for t in A.H}
    vis = OS.gt_visibility(A.H, A.shown, A.ctx.runs, A.tc)
    rows, drift, missing = [], [], []
    for x in plan["tasks"]:
        t = byid.get(x["task"])
        if t is None:
            missing.append(x["task"])
            continue
        if tsha(t) != x["sha"]:
            drift.append(x["task"])
        rr = OS.judge_reads(t, recs.get(x["task"]), A.decls, CM, tc=A.tc, gt_runs=A.ctx.runs(x["task"]), J=A.J)
        for r in rr:
            if r["verdict"] != "PASS":
                r["signal"] = OS.diff_signal(r, A.decls, CM)
        rows += rr
    C = OS.cluster_rows(rows, vis_items=[i for i in vis["items"] if i["kind"] not in OS.WARN_KINDS])
    V = {v.get("cluster"): v for v in jl_read(A.p("PRERUN_VERDICTS.jsonl")) if v.get("cluster")}
    pending, open_j, done_j, cap = [], [], [], []
    for c in C:
        v = V.get(c["cluster"])
        if not v or v.get("class") not in ("judging", "capability"):
            pending.append(c["cluster"])
            continue
        c["verdict"] = v
        if v["class"] == "capability":
            cap.append(c["cluster"])
        elif v.get("fix") and v.get("swept") is True:
            done_j.append(c["cluster"])
        else:
            open_j.append(c["cluster"])
    for k, v in V.items():
        if v.get("class") == "judging" and k not in {c["cluster"] for c in C}:
            (done_j if (v.get("fix") and v.get("swept") is True) else open_j).append(k)
    st = "pending" if pending else ("blocked" if open_j else "pass")
    tasks_judged = len({r["task"] for r in rows})
    fail_tasks = {r["task"] for r in rows if r["verdict"] != "PASS"}
    n_by = collections.Counter(r["verdict"] for r in rows)
    sug_j = [c for c in C if c["suggest"] == "judging"]
    R = {
        "status": st, "replica": plan["replica"], "ts": now(), "reads": rp, "n_tasks": tasks_judged,
        "plan_n": plan["n"], "fields": plan["fields"], "asserts": dict(n_by), "fail_tasks": len(fail_tasks),
        "n_clusters": len(C), "suggest_judging": [c["cluster"] for c in sug_j],
        "pending": pending, "open_judging": open_j, "fixed_judging": done_j, "capability": cap,
        "drift_tasks": drift, "missing_tasks": missing,
        "est_judging_fail_tasks": len({t for c in sug_j for t in c["tasks"]}),
        "clusters": C,
    }
    jdump(R, A.p("PRERUN.json"))
    with open(A.p("PRERUN_TODO.jsonl"), "w", encoding="utf-8") as f:
        for c in C:
            if c["cluster"] in pending:
                f.write(json.dumps({
                    "cluster": c["cluster"], "suggest": c["suggest"], "suggest_why": c["suggest_why"],
                    "n_tasks": c["n_tasks"], "rows": c["rows"], "examples": c["examples"],
                    "class": None, "note": None, "fix": None, "swept": None, "sweep_ref": None,
                }, ensure_ascii=False, default=str) + "\n")
    L = [
        "# 冻结前复刻件预跑 PRERUN(%s)" % R["ts"], "",
        "复刻件 **%s** · 题 %d(计划 %d，字段 %d)· 断言 %s · 挂题 %d · 簇 %d" % (plan["replica"], tasks_judged, plan["n"], plan["fields"], dict(n_by), len(fail_tasks), len(C)), "",
        "**状态: %s**(%s)" % (st, {
            "pass": "可以冻结: 判卷问题都已修好并扫过全集",
            "pending": "有 %d 簇未归因 — 按簇填 PRERUN_VERDICTS.jsonl 后重跑 judge" % len(pending),
            "blocked": "判卷问题 %d 簇未修完 / 未扫全集 — 不能冻结" % len(open_j),
        }[st]), "",
        "预填建议: 判卷问题 %d 簇(涉及 %d 题)，其余按模型能力待确认。账本改过的题 %d 道 %s" % (len(sug_j), R["est_judging_fail_tasks"], len(drift), drift[:6] if drift else ""), "",
        "| 簇(字段 / 信号) | 题 | 断言 | 建议 | 依据 | 归因 | 修 / 扫全集 |", "|---|---|---|---|---|---|---|",
    ]
    for c in C:
        v = c.get("verdict") or {}
        L.append("| `%s` | %d | %d | %s | %s | %s | %s |" % (
            c["cluster"].replace("|", " / "), c["n_tasks"], c["rows"], c["suggest"], c["suggest_why"], v.get("class") or "待填",
            ("%s / %s" % ((v.get("fix") or "")[:60], "已扫" if v.get("swept") is True else "未扫")) if v.get("class") == "judging" else "—",
        ))
    L += ["", "## 各簇样例", ""]
    for c in C[:40]:
        L += ["### " + c["cluster"], "```", json.dumps(c["examples"], ensure_ascii=False, indent=1, default=str)[:2500], "```", ""]
    open(A.p("PRERUN.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L[:6]))
    print("写出 %s" % A.p("PRERUN.md"))
    return {"pass": 0, "pending": 6, "blocked": 3}[st]


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def main():
    ap = argparse.ArgumentParser(description="held-out 冻结前复刻件预跑")
    ap.add_argument("cmd", choices=["plan", "run", "judge"])
    ap.add_argument("--app", default=".")
    ap.add_argument("--gates")
    ap.add_argument("--outdir")
    ap.add_argument("--replica")
    ap.add_argument("--n", type=int)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--runner")
    ap.add_argument("--reads")
    a = ap.parse_args()
    gates = __import__("forge_paths").gates_dir(a.gates)
    if not os.path.exists(os.path.join(a.app, "tasks", "ledger.json")):
        print("没有 tasks/ledger.json: %s" % a.app, file=sys.stderr)
        sys.exit(2)
    A = App(a.app, gates, a.outdir)
    sys.exit({"plan": do_plan, "run": do_run, "judge": do_judge}[a.cmd](A, a))


if __name__ == "__main__":
    main()
