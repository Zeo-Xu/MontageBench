#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""heldout_llm_review.py — LLM task review gate and task-family clustering for held-out tasks."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, collections, concurrent.futures as cf, datetime, fnmatch, hashlib, json, os, re, sys, threading
import oracle_contract as _OC
import nd_readers as _ND

HERE = os.path.dirname(os.path.abspath(__file__))


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def short(v, n=200):
    s = v if isinstance(v, str) else J(v)
    return s if len(s) <= n else s[:n] + "…(%d chars)" % len(s)


def find_gates(arg):
    for d in [arg, HERE]:
        if d and os.path.exists(os.path.join(d, "gen_heldout.py")): return d
    raise SystemExit("找不到门目录(要有 gen_heldout.py):用 --gates 指定")


def task_sha(t):
    core = {"clean_steps": t.get("clean_steps"), "tests": [{k: tt.get(k) for k in ("id", "gate", "logic")} for tt in t.get("tests") or []],
            "objective": t.get("objective")}
    return hashlib.sha256(J(core).encode("utf-8")).hexdigest()[:16]


def gt_runs(app, tid):
    for d in ("oracle_generation_probe", "oracle_generation"):
        o = jload(os.path.join(app, d, tid + ".json"))
        if not o: continue
        rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
        if rs: return rs
    return []


def app_context(app, tc, cat):
    pages = cat.get("pages") or {}
    lines = ["- app: %s; page field: %s; %d pages in the demo catalog" % (os.path.basename(os.path.abspath(app)), tc.get("page_field") or "page", len(pages))]
    for sl, pg in sorted(pages.items())[:25]:
        lines.append("  - page %s: %s" % (sl, short(pg.get("summary") or "", 160)))
    if len(pages) > 25: lines.append("  - … %d more pages" % (len(pages) - 25))
    if tc.get("seed_data_note"): lines.append("- seed data: %s" % short(tc["seed_data_note"], 400))
    if tc.get("lifecycle_semantics"): lines.append("- lifecycle actions here: %s" % short(tc["lifecycle_semantics"], 400))
    fc = tc.get("field_class") or {}
    aux = sorted(set(tc.get("heldout_aux_fields") or []) | {f for f, c in fc.items() if c in ("presentation", "aux")})
    if aux: lines.append("- aux fields (this app): %s" % ", ".join(aux))
    sh = sorted(set(tc["heldout_shell_fields"] if isinstance(tc.get("heldout_shell_fields"), list) else (tc.get("shell_paths") or [])) | {tc.get("page_field") or "page"})
    lines.append("- shell / navigation fields (not substantive): %s" % ", ".join(sh))
    lines.append("- clipboard field: %s ($CLIP in a step = paste the current clipboard)" % (tc.get("clipboard_field") or "clipboard"))
    return "\n".join(lines)


NON_ASSERT_CLASSES = ("presentation", "shell", "aux")


def non_assertable_fields(tc, observed=()):
    tc = tc or {}; fc = tc.get("field_class") or {}
    exact, pats, logic_pats = set(), [], []
    for f, c in fc.items():
        wild = any(ch in f for ch in "*?[")
        if c in NON_ASSERT_CLASSES: (pats.append(f) if wild else exact.add(f))
        elif c == "logic" and wild: logic_pats.append(f)
    exact |= set(tc.get("heldout_aux_fields") or [])
    sh = tc["heldout_shell_fields"] if isinstance(tc.get("heldout_shell_fields"), list) else (tc.get("shell_paths") or [])
    exact |= {x for x in sh if not str(x).endswith("*")} | {tc.get("page_field") or "page"}
    for o in observed or ():
        r = str(o).split("/")[0]
        if not r or r in exact or r in fc: continue
        if any(fnmatch.fnmatchcase(r, p) for p in pats) and not any(fnmatch.fnmatchcase(r, p) for p in logic_pats): exact.add(r)
    return sorted(f for f in exact if fc.get(f) != "logic"), sorted(pats)


def payload(app, tc, t):
    vol = set(tc.get("volatile_fields") or []) | set(tc.get("nonvisible_fields") or [])
    pf = tc.get("page_field") or "page"
    runs = gt_runs(app, t["id"]); S = runs[0] if runs else []
    sp = t.get("step_pages") or []
    steps = [{"i": k, "op": s.get("op"), "args": s.get("args"), "page": sp[k - 1] if k - 1 < len(sp) else None} for k, s in enumerate(t.get("clean_steps") or [], 1)]
    tests = []; n_pin = 0; n_counted = 0
    for tt in t.get("tests") or []:
        if tt.get("rt") in ("setup", "void"): continue
        lg, pins = _OC.split_pin(tt); n_pin += len(pins); n_counted += len(lg)
        tests.append({"id": tt.get("id"), "rt": tt.get("rt"), **({"heldout_property": tt["heldout_property"]} if tt.get("heldout_property") else {}),
                      "gate": [{k: a.get(k) for k in ("kind", "path", "op", "value", "at")} for a in tt.get("gate") or []],
                      "logic": [{k: a.get(k) for k in ("kind", "path", "op", "value", "at")} for a in lg],
                      **({"pin_assertions": [{k: a.get(k) for k in ("kind", "path", "at", "gap")} for a in pins]} if pins else {})})
    voided = redteam_voided(t)
    summ = []
    for k in range(1, len(S)):
        s0, s1 = S[k - 1], S[k]
        ch = {f: short(s1.get(f), 220) for f in sorted(set(s0) | set(s1)) if f not in vol and not f.startswith("_") and J(s0.get(f)) != J(s1.get(f))}
        summ.append({"after_step": k, "page": s1.get(pf), "changed": ch})
    init = {f: short(v, 160) for f, v in (S[0] if S else {}).items() if f not in vol and not f.startswith("_")}
    na, na_pats = non_assertable_fields(tc, set(init) | {f for x in summ for f in x["changed"]})
    return {"id": t["id"], "objective": t.get("objective_full") or t.get("objective"), "heldout_scope": t.get("heldout_scope"), "anchor_shown_task": t.get("twin_of"),
            "heldout_kind": t.get("heldout_kind"), "heldout_type": t.get("heldout_type"), "heldout_unit": t.get("heldout_unit"),
            "chain": t.get("chain"), "deep_dep_ids": t.get("heldout_dep_ids") or [], "logic_points": t.get("logic_points"),
            "logic_spec": [{"point": s.get("point"), "steps_0based": sorted(set((s.get("steps") or []) + [i for b in s.get("blocks") or [] for i in (b if isinstance(b, list) else [b])]
                                                                        + [s[x] for x in ("step", "target") if isinstance(s.get(x), int)])), "signed": s.get("signed")} for s in t.get("logic_spec") or []],
            "steps": steps, "scoring_tests": tests, "gt_initial_state": init, "gt_states_summary": summ, "gt_runs": len(runs),
            "non_assertable_fields": na, **({"non_assertable_patterns": na_pats} if na_pats else {}),
            **({"redteam_voided": voided} if voided else {}),
            **({"assertion_counts": {"counted_in_ratios": n_counted, "pin_not_counted": n_pin, "total": n_counted + n_pin}} if n_pin else {}),
            "note": "states index: after_step=k is the state after the k-th step (1-based); an assertion with at=k reads that state",
            **(showcase_targets(app, t) if t.get("src") == "showcase" else {"layer": "heldout"})}


REDTEAM_VOID_WHY = ("red-team shell (a naive generic implementation of this app's operations: complete / archive / move / rename / copy / "
                    "keyword filter ... with the same readings as the real app) also passes every logic assertion of this test -> zero "
                    "discrimination, excluded from scoring by design (redteam.py rt=void)")


def redteam_voided(t):
    out = []
    for tt in t.get("tests") or []:
        if tt.get("rt") != "void": continue
        out.append({"id": tt.get("id"), "assertions": [{k: a.get(k) for k in ("path", "op", "value", "at")} for a in tt.get("logic") or []],
                    "why": REDTEAM_VOID_WHY})
    return out


def showcase_targets(app, t):
    import sc_common as SC
    need, used = SC.split_target_gaps(t.get("target_gaps") or [], SC.book_gaps(app))
    return {"layer": "showcase", "target_gaps": need, "target_used_only": used}


NON_ASSERT_RULE = ("\nNON-ASSERTABLE FIELDS: non_assertable_fields in the task lists this app's fields whose field_class is presentation / shell / aux\n"
                   "(menus, pickers, popups, window lists, page / tab / panel indicators, hints ...; non_assertable_patterns, if present, are glob\n"
                   "patterns of the same kind). The grader never scores an assertion on them and the design lint rejects such assertions. Never ask\n"
                   "for an assertion on any of these fields: an operation whose effect is asserted only on logic fields, or whose only visible effect is\n"
                   "on these fields, is NOT a missing assertion - do not set op_assert_match=false, do not list it in op_missing, do not return \"fix\"\n"
                   "for that reason, and do not propose adding such an assertion in fix_plan. Judge the task by its assertions on the other fields.")
LAYER_RULES = {
    "heldout": ("This is a HELD-OUT task. Held-out coverage counts a control as \"used\" when a step operates it. A step that operates a control only in\n"
                "passing — it fits the task story, and the assertions that follow check the task's data — does NOT need an assertion on that control's\n"
                "own effect, especially when the snapshot has no readable field for it (reaction counts, watch/follow icons, template flags, shortcut\n"
                "toggles). For such a step do not set op_assert_match=false, do not list it in op_missing, and do not return \"fix\" for that reason\n"
                "alone (keep). Still return \"fix\" if the step looks inserted only to tick coverage and does not fit the task story."),
    "showcase": ("This is a SHOWCASE task; target_gaps lists the controls / dependencies it is meant to demonstrate. The incidental-step exemption\n"
                 "does NOT apply to them: every control or dependency in target_gaps must have a substantive assertion on its effect (if missing,\n"
                 "op_assert_match=false and verdict \"fix\"). A step on any OTHER control that is only operated in passing (fits the story, the\n"
                 "following assertions check task data, the snapshot has no readable field for it) does not need its own assertion.\n"
                 "target_used_only lists target controls whose probe found NO observable / testable effect in the original app (nothing to\n"
                 "assert). For these, only require that a step operates the control in a way that fits the task story; do NOT require an\n"
                 "assertion on their own effect, do not set op_assert_match=false or list them in op_missing for that reason, and do not return\n"
                 "\"fix\" for that alone. The task as a whole must still have substantive assertions on task data elsewhere.\n"
                 "For target_gaps the required effect assertion is one on a field NOT in non_assertable_fields; an effect that shows only in\n"
                 "non_assertable_fields is not a missing assertion (see below)." + NON_ASSERT_RULE),
}
LAYER_RULES["heldout"] += NON_ASSERT_RULE
REDTEAM_VOID_RULE = ("\nRED-TEAM VOIDED ASSERTIONS: redteam_voided in the task (if present) lists tests that were removed from scoring because a naive\n"
                     "generic shell implementation of the app also passes them (its readings of completion / list / archive / move / rename results equal\n"
                     "the real app's), with the reason. They are excluded BY DESIGN. Never ask to add back, restore or duplicate such an assertion (same\n"
                     "field and same kind of check): an operation whose effect is checked only by a voided assertion is NOT a missing assertion - do not\n"
                     "set op_assert_match=false, do not list it in op_missing, do not return \"fix\" for that reason, and do not propose it in fix_plan.\n"
                     "Judge the task by its remaining scoring_tests. (If the effect also shows in a DERIVED field the shell cannot compute - badges, due\n"
                     "reminders, date displays, filtered views - you may mention that in verdict_reason, but it alone is not a reason for \"fix\".)")
for _k in LAYER_RULES: LAYER_RULES[_k] += REDTEAM_VOID_RULE

PIN_RULE = ("\nPINNED ASSERTIONS (kind=pin): pin_assertions in a test (if present) lists assertions whose ONLY purpose is to leave a readable value\n"
            "on that step so the step is not treated as empty and pruned. They are NOT scored (weight 0) and are NOT counted in any\n"
            "static / same-view-readback ratio: assertion_counts gives counted_in_ratios / pin_not_counted / total, so compute every ratio from\n"
            "counted_in_ratios only. They are allowed solely on target controls whose probe found no observable effect (target_used_only).\n"
            "Never ask to delete, replace or strengthen a pin assertion, never call it a static test, and never return \"fix\" because of one.")


def build_prompt(tmpl, ctx_text, p, layer="heldout"):
    rule = LAYER_RULES.get(layer, LAYER_RULES["heldout"])
    if (p or {}).get("assertion_counts", {}).get("pin_not_counted"): rule += PIN_RULE
    return (tmpl.replace("{APP_CONTEXT}", ctx_text).replace("{LAYER_RULE}", rule)
            .replace("{TASK_JSON}", json.dumps(p, ensure_ascii=False, indent=1, default=str)))


def pin_check(app, t, layer):
    if not any(_OC.is_pin(a) for tt in (t.get("tests") or []) for a in (tt.get("logic") or [])): return []
    ok = []
    if layer == "showcase":
        import sc_common as SC
        _need, used = SC.split_target_gaps(t.get("target_gaps") or [], SC.book_gaps(app))
        ok = used
    return _OC.pin_issues(t, ok, layer)


ENUMS = {"gt_ok": ("ok", "suspicious", "wrong"), "verdict": ("keep", "fix", "delete"), "tests_function": ("yes", "partial", "no")}


def normalize(r):
    if not isinstance(r, dict): return None, "不是 JSON 对象"
    out = {}
    for k, opts in ENUMS.items():
        v = str(r.get(k) or "").strip().lower()
        if v not in opts: return None, "%s=%r 不在 %s" % (k, r.get(k), opts)
        out[k] = v
    ac = r.get("assertions_counts") or {}
    out["assertions_counts"] = {k: int(ac.get(k) or 0) if str(ac.get(k) or 0).isdigit() else 0 for k in ("echo", "persist", "derived", "static", "aux")}
    out["has_substantive"] = bool(r.get("has_substantive")); out["op_assert_match"] = bool(r.get("op_assert_match"))
    r.setdefault("tests_reason", r.get("tests_function_reason"))
    for k in ("op_missing", "gt_reason", "tests_reason", "verdict_reason", "fix_plan", "family"):
        out[k] = str(r.get(k) or "")
    if r.get("family_note"): out["family_note"] = str(r["family_note"])
    out["family"] = re.sub(r"\s+", "-", out["family"].strip().lower())
    return out, None


def load_done(path):
    done = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try: r = json.loads(line)
            except Exception: continue
            if isinstance(r, dict) and r.get("id") and "verdict" in r: done[r["id"]] = r
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", required=True); ap.add_argument("--ledger", default="tasks/ledger.json"); ap.add_argument("--src", default="heldout")
    ap.add_argument("--out", default="logs/heldout_llm_review.jsonl"); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--model", default=None)
    ap.add_argument("--only", default=""); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", type=int, default=0, help="只打印前 N 题的提示词,不调 LLM、不写文件"); ap.add_argument("--prompt", default=os.path.join(HERE, "heldout_llm_review_prompt.txt"))
    ap.add_argument("--gates", default=None); ap.add_argument("--families", action="store_true"); ap.add_argument("--fam-out", default="logs/heldout_llm_families.json")
    ap.add_argument("--fam-prompt", default=os.path.join(HERE, "heldout_llm_families_prompt.txt"))
    ap.add_argument("--apply", action="store_true", help="审完把摘要写回 --ledger 里对应任务的 llm_review 字段(不删题;删不删由人工复核)")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    P = lambda *x: os.path.join(app, *x)
    tc = jload(P("tier_config.json"), {}) or {}; cat = jload(P("exploration", "heldout", "catalog.json"), {}) or {}
    raw = jload(P(a.ledger), []) or []; L = raw["tasks"] if isinstance(raw, dict) else raw
    H = [t for t in L if (not a.src or t.get("src") == a.src) and not t.get("inj_of")]
    if a.only: keep = set(a.only.split(",")); H = [t for t in H if t["id"] in keep]
    outp = a.out if os.path.isabs(a.out) else P(a.out)
    gates = find_gates(a.gates); sys.path.insert(0, gates)
    import gen_heldout as GH
    if hasattr(GH, "configure"): GH.configure(tc)
    if a.families: return families(a, app, H, outp, GH)
    done = {} if a.force else load_done(outp)
    todo = [t for t in H if not (t["id"] in done and done[t["id"]].get("task_sha", task_sha(t)) == task_sha(t))]
    if a.limit: todo = todo[:a.limit]
    tmpl = open(a.prompt, encoding="utf-8").read(); ctx_text = app_context(app, tc, cat)
    layer = "showcase" if a.src == "showcase" else "heldout"
    pin_bad = [(t["id"], m) for t in H for m in pin_check(app, t, layer)]
    n_pin_all = sum(1 for t in H for tt in (t.get("tests") or []) for x in (tt.get("logic") or []) if _OC.is_pin(x))
    if n_pin_all: print("heldout_llm_review: kind=pin 断言 %d 条(不计分、不计入静态测试比例;%d 题)" % (
        n_pin_all, sum(1 for t in H if any(_OC.is_pin(x) for tt in (t.get("tests") or []) for x in (tt.get("logic") or [])))), flush=True)
    if pin_bad:
        for tid, m in pin_bad[:20]: print("  pin 门 FAIL %s: %s" % (tid, m), flush=True)
        sys.exit(2)
    nd_entries, nd_errs = _ND.load(app, tc)
    if nd_errs:
        for m in nd_errs[:20]: print("  非确定读端登记 FAIL: %s" % m, flush=True)
        print("  (没有落盘证据路径的登记项无效;修好 tier_config.nondeterministic_readers 再跑)", flush=True)
        sys.exit(2)
    if nd_entries:
        print("heldout_llm_review: %s" % _ND.summary(nd_entries), flush=True)
        nd_bad = [(t["id"], m) for t in H for m in _ND.reader_issues(t, nd_entries)]
        if nd_bad:
            for tid, m in nd_bad[:20]: print("  非确定读端门 FAIL %s: %s" % (tid, m), flush=True)
            print("  共 %d 条(口径: standards/POLICY.md — 只豁免读端、不豁免写端)" % len(nd_bad), flush=True)
            sys.exit(2)
    n_pending = sum(1 for t in H if not (t["id"] in done and done[t["id"]].get("task_sha", task_sha(t)) == task_sha(t)))
    print("heldout_llm_review: held-out %d 题,已审(task_sha 相同)%d,本次待审 %d(gates=%s,model=%s,workers=%d)" % (len(H), len(H) - n_pending, len(todo), gates, a.model or "default", a.workers), flush=True)
    if a.dry_run:
        for t in todo[:a.dry_run]:
            pr = build_prompt(tmpl, ctx_text, payload(app, tc, t), "showcase" if a.src == "showcase" else "heldout")
            print("=" * 30, t["id"], "prompt %d chars" % len(pr), "=" * 30); print(pr)
        return
    os.makedirs(os.path.dirname(outp), exist_ok=True); lock = threading.Lock(); stat = collections.Counter()
    def one(t):
        pr_payload = payload(app, tc, t)
        pr = build_prompt(tmpl, ctx_text, pr_payload, layer)
        for k in range(2):
            r = GH.llm(pr, a.model)
            rec, why = normalize(r)
            if rec: break
        if not rec: return t["id"], None, why or "LLM 无结果"
        rec = dict({"id": t["id"], "task_sha": task_sha(t), "model": a.model or "default", "reviewer": "heldout_llm_review.py",
                    "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "prompt_sha": hashlib.sha256(tmpl.encode()).hexdigest()[:8]}, **rec)
        ac = (pr_payload or {}).get("assertion_counts")
        if ac: rec["pin_assertions"] = ac["pin_not_counted"]; rec["assertions_counted"] = ac["counted_in_ratios"]; rec["assertions_total"] = ac["total"]
        with lock:
            with open(outp, "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return t["id"], rec, None
    with cf.ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        for tid, rec, why in ex.map(one, todo):
            if rec: stat[rec["verdict"]] += 1; stat["gt_" + rec["gt_ok"]] += 1; print("  %s verdict=%s gt_ok=%s subst=%s" % (tid, rec["verdict"], rec["gt_ok"], rec["has_substantive"]), flush=True)
            else: stat["error"] += 1; print("  %s ERROR %s(下次续跑会重审)" % (tid, why), flush=True)
    print("heldout_llm_review: 完成 %s → %s" % (dict(stat), outp))
    if a.apply: apply_back(P(a.ledger), raw, L, load_done(outp))
    sys.exit(1 if stat.get("error") else 0)


def apply_back(lp, raw, L, done):
    n = 0
    for t in L:
        r = done.get(t.get("id"))
        if not r: continue
        t["llm_review"] = {k: r.get(k) for k in ("verdict", "gt_ok", "has_substantive", "op_assert_match", "task_sha", "ts")}
        t["llm_review"]["stale"] = bool(r.get("task_sha")) and r.get("task_sha") != task_sha(t); n += 1
    tmp = lp + ".tmp_llm_review"
    json.dump(dict(raw, tasks=L) if isinstance(raw, dict) else L, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, lp)
    print("heldout_llm_review --apply: %d 题写回 llm_review → %s" % (n, lp))


def families(a, app, H, outp, GH):
    done = load_done(outp); items = [(t["id"], t.get("twin_of") or "", (done.get(t["id"]) or {}).get("family") or "") for t in H]
    miss = [i for i, _, f in items if not f]
    if miss: print("families: %d 题还没有逐题 family 标签(先跑逐题审):%s" % (len(miss), miss[:10]))
    items = [x for x in items if x[2]]
    tmpl = open(a.fam_prompt, encoding="utf-8").read()
    pr = tmpl.replace("{ITEMS}", "\n".join("%s\t%s\t%s" % x for x in items))
    if a.dry_run: print(pr[:6000]); return
    r = GH.llm(pr, a.model) or {}
    fam = {k: v for k, v in (r.get("families") or {}).items() if k in {x[0] for x in items}}
    lost = [x[0] for x in items if x[0] not in fam]
    for i, tid in enumerate(lost): fam[tid] = "FX%03d" % i
    fp = a.fam_out if os.path.isabs(a.fam_out) else os.path.join(app, a.fam_out)
    json.dump({"families": fam, "names": r.get("names") or {}, "n": len(fam), "lost": lost, "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
              open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("families: %d 题 → %d 族(LLM 漏 %d 题,各自成族)→ %s" % (len(fam), len(set(fam.values())), len(lost), fp))


if __name__ == "__main__":
    main()
