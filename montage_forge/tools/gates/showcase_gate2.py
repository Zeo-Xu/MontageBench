#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, collections, io, json, os, re, sys, time

import gate_pass
import sc_common as SC
import oracle_contract as oc

VERSION = "showcase_gate2/1.2"
HARNESS_RULE = "harness_rule"
WAIVER_CATS = {"paid", "destructive", "external", "site_cannot", HARNESS_RULE}
HR_KEYS = ("site_ok", "rules")


def harness_rule_missing(g):
    srcs = [x for x in (g.get("waiver_evidence") or []) if isinstance(x, dict)]
    srcs += [x for x in (g.get("waiver"), g.get(HARNESS_RULE)) if isinstance(x, dict)]
    site_ok = any(str((x.get("site_ok") or "")).strip() or isinstance(x.get("site_ok"), dict) for x in srcs)
    rules = []
    for x in srcs:
        r = x.get("rules")
        if isinstance(r, str) and r.strip(): rules.append(r.strip())
        elif isinstance(r, (list, tuple)): rules += [str(y).strip() for y in r if str(y).strip()]
    miss = []
    if not site_ok: miss.append("缺 site_ok(站点做得到的实证:真机回执 / 题号#步号 / 截图;自由文本 why 不算)")
    if not rules: miss.append("缺 rules(要指名道姓是哪条 harness 规则,或互斥的哪两条校验规则)")
    elif any("互斥" in str(x.get("why") or "") or "mutual" in str(x.get("why") or "").lower() for x in srcs) and len(set(rules)) < 2:
        miss.append("why 说是两条规则互斥,但 rules 只指了 %d 条(互斥要 ≥2 条)" % len(set(rules)))
    return miss


SKILL = os.path.dirname(_mf_T)
_DEC_RE = re.compile(r"standards/[^\s,;:()（）、,;]+?\.md")


def ruling_ids(skill=SKILL):
    """standards/POLICY.md rule IDs {P1, P2, ...}; if absent -> None (accept any P<n>/R<n>)."""
    p = os.path.join(skill, "standards", "POLICY.md")
    if os.path.isfile(p):
        ids = set(re.findall(r"\[([PR]\d+)\]\(#", open(p, encoding="utf-8").read()))
        if ids:
            return ids
    return None


def decision_exists(dec, skill=SKILL):
    """Check if a relative policy/ruling file exists under skill/canonical root (standards/)."""
    dec = str(dec or "").strip()
    if not dec.startswith("standards/") or ".." in dec: return False
    if os.path.isfile(os.path.join(skill, dec)): return True
    try:
        import forge_paths as NR
        return os.path.isfile(os.path.join(NR.canon_skill(), dec))
    except Exception:
        return False


def retire_basis(g, skill=SKILL, rules=None):
    rules = ruling_ids(skill) if rules is None else rules
    r = g.get("retired") if isinstance(g.get("retired"), dict) else {}
    rule = str(r.get("rule") or "").strip(); dec = str(r.get("decision") or "").strip(); src = "retired" if r else None
    if not dec:
        logs = [x for x in g.get("log") or [] if isinstance(x, (list, tuple)) and len(x) >= 3 and x[1] == "retired"]
        m = _DEC_RE.search(str(logs[-1][2])) if logs else None
        if m: dec = m.group(0); src = src or "log"
    out = {"rule": rule or None, "decision": dec or None, "src": src}
    if dec:
        ok = decision_exists(dec, skill)
        out["why"] = ("decision 存在" if ok else "decision 文件不存在:%s" % dec)
        return ok, out
    ok = bool(re.fullmatch(r"[PR]\d+", rule)) and (rules is None or rule in rules)
    out["why"] = ("规则 %s" % rule) if ok else ("没有 rule / decision" if not rule else "rule %r 不是 POLICY 规则编号" % rule)
    return ok, out


def retired_split(gaps, seed_ids, skill=SKILL):
    rules = ruling_ids(skill); ok_, bad = {}, {}
    for gid in seed_ids:
        g = gaps.get(gid)
        if not g or g.get("status") != "retired": continue
        ok, b = retire_basis(g, skill, rules)
        (ok_ if ok else bad)[gid] = b
    return ok_, bad


def fd_counts(F, D, gaps, cov, waived, skill=SKILL, canon=None):
    fg = list(F.get("gaps") or {}); dg = D.get("gaps") or {}
    rex, rbad = retired_split(gaps, fg + list(dg), skill)
    fden = [g for g in fg if g not in waived and g not in rex]; fnum = [g for g in fden if (cov.get(g) or {}).get("closed")]
    rate = len(fnum) / len(fden) if fden else 1.0
    finfo = {"den": len(fden), "num": len(fnum), "rate": round(rate, 4), "waived": len([g for g in fg if g in waived]),
             "retired_excluded": len([g for g in fg if g in rex]), "excluded": (F.get("stats") or {}).get("excluded"), "open": sorted(set(fden) - set(fnum))}
    deps = [g for g, x in dg.items() if x.get("type") == "dep"]; cd = [g for g, x in dg.items() if x.get("type") in ("dep_cat", "dep_dim")]
    dopen = [g for g in deps if g not in waived and g not in rex and not (cov.get(g) or {}).get("closed")]
    cdopen = [g for g in cd if g not in waived and g not in rex and not (cov.get(g) or {}).get("closed")]
    dinfo = {"tier3_na": bool(D.get("tier3_na")), "deps": len(deps), "closed": len([g for g in deps if (cov.get(g) or {}).get("closed")]),
             "waived": len([g for g in deps if g in waived]), "retired_excluded": len([g for g in deps + cd if g in rex]),
             "open": dopen, "cat_dim": len(cd), "cat_dim_open": cdopen}
    if canon and deps:
        import canon as CN
        closed = {g for g in deps if (cov.get(g) or {}).get("closed")}
        tg = {g: (dg[g].get("target") or {}) for g in deps}
        cv = CN.cover(canon, [(g, tg[g].get("class_id") or g.split(":", 1)[-1], tg[g].get("depth")) for g in deps], closed,
                      {g for g in closed if tg[g].get("depth") != "mid"}, waived=lambda g: g in waived or g in rex)
        dinfo.update(mode="canon", raw_open=len(dopen), canon=len(cv["groups"]), canon_closed=len(cv["covered"]), canon_excluded=len(cv["waived"]),
                     canon_open=[{"canon_id": c, "rep": cv["rep"][c], "members": cv["groups"][c]} for c in sorted(cv["missing"])],
                     mixed_depth=sorted(cv["mixed"]), open=[cv["rep"][c] for c in sorted(cv["missing"])])
    def _row(gid, b): return {"id": gid, "seed": "F" if gid in (F.get("gaps") or {}) else "D", "rule": b.get("rule"), "decision": b.get("decision"), "src": b.get("src"), "why": b.get("why")}
    _k = lambda b: b["rule"] if re.fullmatch(r"[PR]\d+", b.get("rule") or "") else ("decision" if b.get("decision") else "?")
    rinfo = {"n": len(rex), "by_rule": dict(collections.Counter(_k(b) for b in rex.values())),
             "list": [_row(g, b) for g, b in sorted(rex.items())],
             "unbased_n": len(rbad), "unbased": [_row(g, b) for g, b in sorted(rbad.items())]}
    return finfo, dinfo, cdopen, rinfo


def _canon_map(app):
    try:
        import canon as CN
        return CN.load(app)
    except Exception:
        return None


def selfcheck(app, task, o):
    import record_verify as RV
    bad = []
    fz = set((o or {}).get("frozen") or [])
    runs = RV._states_from_json((o or {}).get("runs") or [])
    oc.set_task(task) if hasattr(oc, "set_task") else None
    have = {t.get("id") for t in task.get("tests") or []}
    for tid in sorted(fz - have): bad.append("%s/%s 签收冻结的 test 已不在题面(签收后改过题,要重签)" % (task["id"], tid))
    for k, st in enumerate(runs):
        res = RV._eval(task, st)
        for tid in sorted(fz & have):
            if (res.get(tid) or {}).get("score") != 1: bad.append("%s/%s 第 %d 趟自判不过" % (task["id"], tid, k + 1))
    for t in task.get("tests") or []:
        if t.get("id") not in fz: continue
        for a in (t.get("gate") or []) + (t.get("logic") or []):
            if a.get("value") == "$GT": bad.append("%s/%s 期望未回填 $GT" % (task["id"], t["id"]))
            if a.get("op") in ("eq", "contains") and a.get("value") == "": bad.append("%s/%s %s \"\"" % (task["id"], t["id"], a.get("op")))
    return bad


def run(app, dry=False, no_stub=False, no_review=False):
    app = os.path.abspath(app); fails = []; info = collections.OrderedDict()
    tc = SC.jload(os.path.join(app, "tier_config.json"), {}) or {}
    oc.use_app(app)
    F, D = SC.seeds(app)
    if not F: fails.append("缺 exploration/gaps_F.json(门1 种子)")
    if not D: fails.append("缺 deps/gaps_D.json(门1b 种子)")
    pre = {}
    for n in (1, "1b"):
        ok, msg = gate_pass.verify(n, app); pre[str(n)] = msg
        if not ok: fails.append("前置通行证:%s" % msg)
    info["prereq"] = pre
    B = SC.Book(app); SC.seed(app, B)
    tasks = SC.showcase_tasks(app)
    cov = SC.coverage(app, B, tc, tasks=tasks)
    waived = {gid: g for gid, g in B.gaps.items() if g["status"] == "waived"}
    wcat = lambda g: str(g.get("waive_category") or (g.get("waiver") or {}).get("category") or "site_cannot")
    bad_w = [gid for gid, g in waived.items() if wcat(g) not in WAIVER_CATS
             or not (g.get("waiver_evidence") or [a for a in g.get("attempts") or [] if a.get("counted")])]
    if bad_w: fails.append("豁免类别 / 证据不合规:%s" % bad_w[:8])
    hr = {gid: harness_rule_missing(g) for gid, g in waived.items() if wcat(g) == HARNESS_RULE and gid not in bad_w}
    hr_bad = {gid: m for gid, m in hr.items() if m}
    info["harness_rule"] = {"n": len(hr), "bad": hr_bad, "ok": sorted(g for g, m in hr.items() if not m)}
    if hr_bad:
        fails.append("harness_rule 豁免证据不合规(站点做得到 + 指名互斥规则 两项必须结构化给出):%s"
                     % [("%s: %s" % (g, "；".join(m))) for g, m in list(hr_bad.items())[:4]])
    CM = _canon_map(app)
    info["F"], info["D"], cdopen, rinfo = fd_counts(F, D, B.gaps, cov, waived, canon=CM)
    info["retired_excluded"] = rinfo
    rwarn = ["账本 retired 没有依据,照旧算未关:%s(%s)" % (x["id"], x["why"]) for x in rinfo["unbased"]]
    fmin = float(SC.cfg(tc, "f_cover_min")); rate = info["F"]["rate"]; dopen = info["D"]["open"]
    if info["F"]["den"] and info["F"]["num"] / info["F"]["den"] < fmin:
        fails.append("功能格演示覆盖 %d/%d = %.1f%% < %.0f%%(没关:%s)" % (info["F"]["num"], info["F"]["den"], rate * 100, fmin * 100, info["F"]["open"][:6]))
    if not D.get("tier3_na"):
        if dopen and info["D"].get("mode") == "canon":
            fails.append("深依赖演示未到 100%%(canon 类):%d/%d 个 canon 类没关(代表 %s;原始 %d 个等价类未关)" % (len(dopen), info["D"]["canon"], dopen[:6], info["D"]["raw_open"]))
        elif dopen: fails.append("深依赖演示未到 100%%:%d 个等价类没关 %s" % (len(dopen), dopen[:6]))
        if cdopen: fails.append("依赖图中存在的类别 / 维度没题:%s" % cdopen[:8])
    drift = [gid for gid, c in cov.items() if gid in B.gaps and bool(c.get("closed")) != (B.gaps[gid]["status"] == "closed") and B.gaps[gid]["status"] != "waived"]
    info["ledger_drift"] = drift[:20]
    sigs = collections.defaultdict(list)
    for t in tasks: sigs[SC.steps_sig(t)].append(t["id"])
    clones = [v for v in sigs.values() if len(v) > 1]
    if clones: fails.append("克隆门:步骤完全相同的题 %s" % clones[:5])
    need = int(SC.cfg(tc, "min_valid_tests_per_task")); nsub = int(SC.cfg(tc, "min_substantive_per_task")); mxt = int(SC.cfg(tc, "max_tests_per_task"))
    known = SC.known_fields(app, tc); per = {}; n_all = n_weak = 0
    ctx = SC.appctx(app, tc, tasks) if tasks else None
    jitems = {}; jen = True
    try:
        import judge_mask as JM
        jen, jwhy = JM.enforced(app, tc)
        jr = JM.selfcheck(app, tasks, tc) if tasks else {"items": [], "by_task": {}, "summary": {}}
        jitems = jr["by_task"]; jmask = JM.load_mask(app)
        jleft = JM.issues_text(jr["items"], jmask)
        info["judge_selfcheck"] = {"enforce": jen, "why": jwhy, "summary": jr["summary"], "mask": bool(jmask),
                                   "masked": len(jr["items"]) - len(jleft), "unhandled": len(jleft)}
    except Exception as e:
        fails.append("判卷自检没跑成 %s: %s" % (type(e).__name__, e)); jr = None
    stub = {}
    if tasks and not no_stub:
        try:
            import heldout_gate as HG
            x = HG.stub_calib(app, [t["id"] for t in tasks], extra_tasks=tasks)
            if x.get("ok") is None: fails.append("空壳校准没做成:%s" % (x.get("error") or "")[:200])
            for y in x.get("rejected") or []: stub.setdefault(y.get("task"), []).append("%s:%s" % (y.get("type"), y.get("fix")))
        except Exception as e: fails.append("空壳校准出错 %s: %s" % (type(e).__name__, e))
    for t in tasks:
        o = SC.og(app, t["id"])
        r = SC.task_check(app, t, tc, o, ctx, judge=jitems.get(t["id"], []), enforce=jen) if o else {"errors": ["没有 oracle_generation(未签收)"], "warn": [], "n_all": 0, "n_weak": 0, "signed_points": 0, "frozen": 0, "subst": []}
        n_all += r["n_all"]; n_weak += r["n_weak"]
        scoring = [x for x in t.get("tests") or [] if x.get("rt", "valid") == "valid"]
        sc = selfcheck(app, t, o) if o else []
        leak = [e for e in SC.lint(t, tc, {}, known) if e.startswith("leak:")]
        rv_ok, rv_why = SC.review_status(app, t["id"], t) if not no_review else (True, "skip")
        per[t["id"]] = {"frozen": r["frozen"], "signed_points": r["signed_points"], "scoring": len(scoring), "errors": r["errors"], "warn": r["warn"],
                        "selfcheck": sc, "leak": leak, "stub": stub.get(t["id"]), "review": rv_why, "labels": t.get("labels")}
        for x in r["errors"]: fails.append("%s:%s" % (t["id"], x))
        if len(scoring) > mxt: fails.append("%s:计分 test %d > max_tests_per_task %d" % (t["id"], len(scoring), mxt))
        for x in sc: fails.append("判卷自洽:" + x)
        for x in leak: fails.append("%s: 泄题 %s" % (t["id"], x))
        for x in stub.get(t["id"]) or []: fails.append("%s:空壳校准不合格 %s" % (t["id"], x))
        if not rv_ok: fails.append("%s:审题门 %s" % (t["id"], rv_why))
    wr = (n_weak / n_all) if n_all else 0.0
    info["weak_ratio"] = round(wr, 4)
    if wr > float(SC.cfg(tc, "max_weak_ratio") or 0.2): fails.append("题集弱断言占比 %.1f%% > %.0f%%" % (wr * 100, float(SC.cfg(tc, "max_weak_ratio") or 0.2) * 100))
    info["tasks"] = len(tasks); info["per_task"] = per
    info["itype"] = dict(collections.Counter(i for t in tasks for i in (t.get("labels") or {}).get("itype") or []))
    info["params"] = {"f_cover_min": fmin, "min_valid_tests_per_task": need, "min_substantive_per_task": nsub, "max_tests_per_task": mxt,
                      "max_weak_ratio": float(SC.cfg(tc, "max_weak_ratio") or 0.2),
                      "note": "单题标准与 held-out 完全相同(统一标准);下限可在 tier_config.showcase 配(缺省 1)"}
    smc = None
    try:
        import sm_coverage as SMC
        smc = SMC.gate2_section(app, write=not dry)
    except Exception as ex:
        smc = {"error": repr(ex)[:200], "warn": []}
    if smc: info["statemodel_coverage"] = smc
    res = "PASS" if not fails else "FAIL"
    rep = {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "result": res, "fails": fails, "info": info}
    SC.jdump(rep, os.path.join(app, "logs", "showcase", "GATE2.json"))
    L = ["# 门2 覆盖 / 自洽(%s)%s" % (rep["ts"], res), "", "- 功能格演示:%d/%d = %.1f%%(豁免 %d、带依据退役 %d)" % (info["F"]["num"], info["F"]["den"], info["F"]["rate"] * 100, info["F"]["waived"], info["F"]["retired_excluded"]),
         "- 深依赖:%d/%d 关、豁免 %d、带依据退役 %d;类别 / 维度没题 %d%s%s" % (info["D"]["closed"], info["D"]["deps"], info["D"]["waived"], info["D"]["retired_excluded"], len(cdopen), "(tier3 不适用)" if info["D"]["tier3_na"] else "",
                                                     (";canon 口径 %d/%d 个 canon 类关、出分母 %d" % (info["D"]["canon_closed"], info["D"]["canon"], info["D"]["canon_excluded"])) if info["D"].get("mode") == "canon" else ""),
         "- 合入题 %d;题型分布 %s" % (len(tasks), json.dumps(info["itype"], ensure_ascii=False)), "", "## 失败项", ""] + ["- " + f for f in fails]
    L += ["", "## 退役出分母", "", "- retired_excluded %d(按依据 %s);没依据的 retired %d(照旧算未关)" % (rinfo["n"], json.dumps(rinfo["by_rule"], ensure_ascii=False), rinfo["unbased_n"])] + \
         ["- %s [%s] %s%s" % (x["id"], x["seed"], x["rule"] or "", (" " + x["decision"]) if x["decision"] else "") for x in rinfo["list"]] + ["- [告警] " + w for w in rwarn]
    if smc and smc.get("stats"):
        st_ = smc["stats"]
        L += ["", "## 状态转移覆盖(只告警)", "",
              "- 转移 %d、连带 %d;已签 %d,其中有展示题考过 %d(%s);已签未考 %d" % (st_["transitions"], st_["cascades"], st_["signed"], st_["signed_tested"],
                                                                     st_["signed_tested_share"], st_["hint_targets"])] + ["- [告警] " + w for w in smc.get("warn") or []]
    open(os.path.join(app, "logs", "showcase", "GATE2.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("showcase_gate2: %s (%d)" % (res, len(fails)))
    for f in fails: print("  - " + f)
    if rinfo["n"]: print("  [退役出分母] %d 个(%s)" % (rinfo["n"], json.dumps(rinfo["by_rule"], ensure_ascii=False)))
    for w in rwarn: print("  [告警·退役] " + w)
    for w in (smc or {}).get("warn") or []: print("  [告警] " + w)
    extra = {"F": {k: info["F"][k] for k in ("den", "num", "rate", "waived", "retired_excluded")}, "D": {k: info["D"][k] for k in ("tier3_na", "deps", "closed", "waived", "retired_excluded", "mode", "canon", "canon_closed", "canon_excluded") if k in info["D"]},
             "retired_excluded": {"n": rinfo["n"], "by_rule": rinfo["by_rule"], "ids": [x["id"] for x in rinfo["list"]], "unbased": [x["id"] for x in rinfo["unbased"]]},
             "cat_dim_open": len(cdopen), "tasks": len(tasks), "params": info["params"], "version": VERSION}
    if smc and smc.get("stats"): extra["statemodel_coverage"] = smc["stats"]
    if not dry:
        print("result= %s" % res)
        gate_pass.write_pass(2, app, res, extra)
    return res, fails, info


def main(argv=None):
    ap = argparse.ArgumentParser(description="门2 覆盖 / 自洽门(展示层 F / D 账本分母)")
    ap.add_argument("--app", default="."); ap.add_argument("--dry", action="store_true")
    ap.add_argument("--no-stub", action="store_true", help="离线回放用:不跑空壳校准(只出报告时)"); ap.add_argument("--no-review", action="store_true", help="离线回放用:不查审题记录")
    a = ap.parse_args(argv)
    if (a.no_stub or a.no_review) and not a.dry: print("showcase_gate2: --no-stub / --no-review 只能和 --dry 一起用(不写通行证)"); return 2
    buf = io.StringIO(); real = sys.stdout

    class Tee:
        def write(self, s): real.write(s); buf.write(s)
        def flush(self): real.flush()
    sys.stdout = Tee()
    try: res, fails, info = run(a.app, a.dry, a.no_stub, a.no_review)
    finally:
        sys.stdout = real
        try:
            os.makedirs(os.path.join(os.path.abspath(a.app), "logs", "showcase"), exist_ok=True)
            open(os.path.join(os.path.abspath(a.app), "logs", "showcase", "gate2.log"), "w", encoding="utf-8").write(buf.getvalue())
        except Exception: pass
    return 0 if res == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
