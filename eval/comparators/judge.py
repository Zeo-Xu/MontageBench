#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic task evaluation helpers for MontageBench."""
import collections, hashlib, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
import sys
if HERE not in sys.path: sys.path.insert(0, HERE)
import comparators as CMPR

ERROR_RATE_MAX = 0.02
QUOTE_OPS_RX = re.compile(r"(?i)quote|typograph|smart|case|upper|lower|capital|title")


def sha8(p):
    try: return hashlib.sha256(open(p, "rb").read()).hexdigest()[:8]
    except Exception: return None


def comparators_meta():
    pm = getattr(CMPR, "__file__", None) or os.path.join(HERE, "comparators.py")
    ph = os.path.join(HERE, "comparators.py")
    out = {"registry": CMPR.REGISTRY_NAME, "version": CMPR.VERSION, "sha256": hashlib.sha256(open(pm, "rb").read()).hexdigest(),
           "path": os.path.realpath(pm), "options": dict(CMPR.OPTIONS), "names": sorted(getattr(CMPR, "COMPARATORS", {}) or {})}
    if os.path.exists(ph) and os.path.realpath(ph) != os.path.realpath(pm):
        out["path_here"] = os.path.realpath(ph); out["sha256_here"] = hashlib.sha256(open(ph, "rb").read()).hexdigest()
        out["mismatch"] = ("Imported comparators module differs from local judge sibling: "
                           "actual=%s; expected=%s" % (out["path"], out["path_here"]))
    return out


def aid(r): return (r["tid"], r["test"], r["kind"], r["tpos"], r["idx"])
def ash(a): return hashlib.sha1(json.dumps(a, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
def path_root(a): return (a.get("path") or "<reach>").split("/")[0]


def rules_to_overrides(rules, hits_by_rule, rows_by_aid, base=None, tc=None, app=None):
    ov, rep, owner = {}, [], {}
    for r in rules:
        if r.get("class") != "normalize": continue
        hits = hits_by_rule.get(r["id"]) or set()
        fields = sorted({path_root(rows_by_aid[x]["assert"]) for x in hits if x in rows_by_aid})
        item = {"rule": r["id"], "comparator": r.get("comparator"), "args": r.get("args"), "n_asserts": len(hits), "fields": fields}
        if r.get("decision"): item["decision"] = r["decision"]
        try: kind, pay = CMPR.map_legacy(r.get("comparator"), r.get("args"))
        except CMPR.CmpError as ex: kind, pay = "unknown", str(ex)
        item["status"] = kind
        if kind in ("disabled", "generation", "unknown"):
            item["why"] = pay
            if kind == "unknown":
                item["fatal"] = ("normalize rule %s references unknown comparator %r (%s); %d assertions affected"
                                 % (r["id"], r.get("comparator"), pay, len(hits)))
        else:
            d0 = dict(pay); d0["_src"] = "normalize:%s" % r["id"]
            for f in fields:
                d = dict(d0)
                if base is not None and d.get("cmp") in ("text", "exact"):
                    b = (base.table.get(f) or {}).get("cmp")
                    if b and b != d["cmp"]:
                        d.pop("cmp"); item.setdefault("kept_field_cmp", {})[f] = b
                if f in owner and "cmp" in d and "cmp" in ov[f] and ov[f].get("cmp") != d.get("cmp"):
                    item.setdefault("conflicts", []).append("%s already registered by %s as %s" % (f, owner[f], ov[f].get("cmp")))
                    continue
                cur = dict(ov.get(f) or {}); cur.update(d); ov[f] = cur; owner.setdefault(f, r["id"])
            item["registered"] = {f: {k: v for k, v in (ov.get(f) or {}).items() if not k.startswith("_")} for f in fields}
        rep.append(item)
    return ov, rep


def _state(snap, show_fn):
    if not isinstance(snap, dict) or not snap: return {"snap": snap if isinstance(snap, dict) else None, "show": set(), "unread": True}
    return {"snap": snap, "show": set(snap.get("_show") or []) or (show_fn(snap) if show_fn else set()), "unread": False}


def judge_task5(res, key, reach_ops, decls, rel_expected=None, show_fn=None, quote_ops=False, page_field="page", evaluator=None):
    n = key["n_steps"]; missing = res is None
    res = res or {"task": key["id"], "per_step": [], "snap0": None}
    per_in = {p["index"]: p for p in res.get("per_step") or []}
    states = [None] * (n + 1)
    states[0] = _state(res.get("snap0"), show_fn) if not missing else {"snap": None, "show": set(), "unread": True}
    steps = []
    for i in range(1, n + 1):
        p = per_in.get(i - 1)
        if missing: E, st = True, {"snap": None, "show": set(), "unread": True}
        elif p is None: E, st = False, None
        else:
            E = bool(p.get("E", False)); st = _state(p.get("snap"), show_fn) if E else (None if p.get("snap") is None else _state(p.get("snap"), show_fn))
        states[i] = st
        steps.append({"i": i - 1, "op": (p or {}).get("op"), "E": E, "unread": bool(E and (st is None or st["unread"]))})
    rows = []; gate_failed = set()
    checks = collections.defaultdict(list)
    n_pin = 0
    for tpos, t in enumerate(key["tests"]):
        for kind in ("gate", "logic"):
            for idx, a in enumerate(t.get(kind) or []):
                if a.get("kind") == "pin": n_pin += 1; continue
                checks[max(1, min(int(a["at"]), n))].append((kind, tpos, idx, t, a))
    for i in range(1, n + 1):
        E = steps[i - 1]["E"]; after = states[i]
        for kind, tpos, idx, t, a in checks[i]:
            row = {"tid": key["id"], "test": t["id"], "tpos": tpos, "kind": kind, "idx": idx, "assert": a, "step": i, "conv": bool(t.get("convention")),
                   "sha": ash(a), "note": None, "blocked": False, "reason": None, "observed": None}
            if not E:
                row.update(v=CMPR.FAIL, note="not executed")
            else:
                j = max(0, min(int(a.get("from", i - 1)), i - 1)); before = states[j] or {"snap": {}, "show": set()}
                after_ = after or {"snap": None, "show": set()}
                vi = a.get("vis_index") if evaluator is None else None
                if vi:
                    before = dict(before, snap=_vis_view(before.get("snap"), vi)); after_ = dict(after_, snap=_vis_view(after_.get("snap"), vi))
                exp = rel_expected(a, after_) if (rel_expected and isinstance(after_.get("snap"), dict) and after_.get("snap")) else None
                page = after_["snap"].get(page_field) if isinstance(after_.get("snap"), dict) else None
                if evaluator is not None:
                    if after is None or after.get("unread"): v, o, why = CMPR.FAIL, None, "legacy: missing snapshot treated as not executed"
                    else: v, o, why = (CMPR.PASS if evaluator(a, before, after_) else CMPR.FAIL), None, None
                else:
                    v, o, why = CMPR.eval_assert5(a, before, after_, decls, page, expected=exp, quote_ops=quote_ops)
                row.update(v=v, v_raw=v, observed=CMPR.jsonable(o), reason=why)
                if kind == "gate" and v is CMPR.FAIL: gate_failed.add(t["id"])
                if kind == "logic" and t["id"] in gate_failed and v is not CMPR.FAIL:
                    row["blocked"] = True; row["v"] = CMPR.FAIL
            row["ok"] = row["v"] is True
            rows.append(row)
    tr = {"task": key["id"], "per_step": steps, "missing_reads": missing}
    if n_pin: tr["pin_assertions"] = n_pin
    return tr, rows


def _keys_report(kd):
    if not kd: return None
    p = os.path.join(os.path.dirname(str(kd).rstrip("/")), os.path.basename(str(kd).rstrip("/")) + ".judge_keys.json")
    try: r = _jload(p)
    except Exception: return None
    return {"report": p, "mask_file": r.get("mask_file"), "mask_sha": r.get("mask_sha"), "visible_index": (r.get("opts") or {}).get("visible_index"), "summary": r.get("summary")}


def og_path(a):
    return ((a or {}).get("vis_index") or {}).get("path_orig") or (a or {}).get("path")


def _vis_view(snap, vi):
    root, hidden = vi.get("root"), vi.get("hidden") or {}
    if not isinstance(snap, dict) or not isinstance(snap.get(root), list) or not hidden: return snap
    s = dict(snap); s[root] = [c for c in snap[root] if not (isinstance(c, dict) and all(c.get(k) == v for k, v in hidden.items()))]
    return s


def task_eval5(rows, trace, drop=frozenset(), policy="literal", shell=frozenset()):
    oks = {}
    for r in rows:
        if aid(r) in drop: continue
        oks.setdefault((r["tpos"], r["test"]), {"gate": [], "logic": []})[r["kind"]].append(r["v"])
    bytest = collections.defaultdict(lambda: {"gate": [], "logic": []})
    for (tpos, tid), v in oks.items():
        bytest[tid]["gate"] += v["gate"]; bytest[tid]["logic"] += v["logic"]
    kept = {t: v for t, v in bytest.items() if v["logic"]}
    if not kept: return None, 0, 0, 0
    nerr = sum(1 for v in kept.values() for x in v["gate"] + v["logic"] if x == CMPR.ERROR)
    tp, anyfail = 0, False
    for v in kept.values():
        allv = v["gate"] + v["logic"]
        if any(x is CMPR.FAIL for x in allv): anyfail = True
        elif all(x is CMPR.PASS for x in allv): tp += 1
    allE = all(s["E"] for s in trace["per_step"] if s.get("i") not in shell)
    if nerr and (policy == "literal" or not (anyfail or not allE)): return CMPR.ERROR, len(kept), tp, nerr
    return int(allE and tp == len(kept)), len(kept), tp, nerr


def resolve_errors(cond, rows_by_task, traces, ctx):
    out = {"resolved": [], "judge_defects": [], "pending_rerun": [], "residual": []}
    reruns = (ctx.get("reruns") or {}).get(cond) or []
    ext = (ctx.get("ext") or {}).get(cond) or {}
    for tid, rows in rows_by_task.items():
        errs = [r for r in rows if r["v"] == CMPR.ERROR]
        if not errs: continue
        rr_rows = []
        for k, R in enumerate(reruns[:2]):
            res = R.get(tid)
            if res is not None:
                _, rws = ctx["judge_one"](res, ctx["keys"][tid]); rr_rows.append({aid(x): x for x in rws})
        for r in errs:
            rec = {"cond": cond, "task": tid, "test": r["test"], "kind": r["kind"], "idx": r["idx"], "step": r["step"], "path": r["assert"].get("path"),
                   "reason": r["reason"]}
            got = None
            for k, m in enumerate(rr_rows):
                x = m.get(aid(r))
                if x is not None and x["v"] != CMPR.ERROR: got = (k, x); break
            if got:
                r.update(v=got[1]["v"], observed=got[1]["observed"], reason="rerun#%d" % (got[0] + 1)); r["ok"] = r["v"] is True
                out["resolved"].append(dict(rec, how="rerun#%d" % (got[0] + 1), v=r["v"])); continue
            e = ((ext.get(tid) or {}).get(str(r["step"])) or {})
            n_rerun = max(len(reruns[:2]), int(e.get("reruns") or 0))
            cmp_err = str(r["reason"] or "").startswith("CMP_")
            if n_rerun < 2 and not cmp_err:
                out["pending_rerun"].append(dict(rec, reruns=n_rerun)); out["residual"].append(rec); continue
            sc = e.get("selfcheck")
            if sc is None: sc = selfcheck(cond, tid, r, ctx)
            if sc == "pass":
                v = CMPR.compare5(CMPR.ABSENT, r["assert"].get("op", "eq"), r["assert"].get("value"), {"cmp": "text"}) if r["assert"].get("kind") == "value" else CMPR.FAIL
                r.update(v=v, observed={"__state__": "ABSENT"}, reason="selfcheck→ABSENT"); r["ok"] = r["v"] is True
                out["resolved"].append(dict(rec, how="selfcheck→ABSENT", v=v))
            else:
                out["judge_defects"].append(dict(rec, selfcheck=sc)); out["residual"].append(rec)
    return out


def selfcheck(cond, tid, r, ctx):
    a = r["assert"]; st = r["step"]
    vi = a.get("vis_index"); vv = (lambda sn: _vis_view(sn, vi)) if vi else (lambda sn: sn)
    gt = vv(ctx["gt_state"](tid, st))
    if gt is None: return "fail:no_gt_state"
    gtb = vv(ctx["gt_state"](tid, max(0, int(a.get("from", st - 1)))))
    v_gt = CMPR.eval_assert5(a, {"snap": gtb or {}, "show": set()}, {"snap": gt, "show": set(gt.get("_show") or [])}, ctx["decls"])[0]
    if v_gt == CMPR.ERROR: return "fail:gt_unreadable"
    for sn, snb in ctx["other_snaps"](cond, tid, st, int(a.get("from", st - 1))):
        sn, snb = vv(sn), vv(snb)
        v = CMPR.eval_assert5(a, {"snap": snb or {}, "show": set()}, {"snap": sn, "show": set(sn.get("_show") or [])}, ctx["decls"])[0]
        if v != CMPR.ERROR: return "pass"
    return "fail:no_other_replica_readable"


def score_group(rows_by_task, traces, tasks, drop, policy="literal", shell_map=None):
    st = {t: task_eval5(rows_by_task[t], traces[t], drop, policy, (shell_map or {}).get(t) or frozenset()) for t in tasks}
    valid = [t for t in tasks if st[t][0] in (0, 1)]
    err = [t for t in tasks if st[t][0] == CMPR.ERROR]
    removed = [t for t in tasks if st[t][0] is None]
    p = sum(st[t][0] for t in valid)
    n_assert = sum(1 for t in tasks for r in rows_by_task[t] if aid(r) not in drop)
    n_err_assert = sum(1 for t in tasks for r in rows_by_task[t] if aid(r) not in drop and r["v"] == CMPR.ERROR)
    return {"B1": (p / len(valid)) if valid else None, "pass": p, "n": len(valid), "removed": len(removed), "error_tasks": len(err),
            "error_task_ids": err, "error_rate_tasks": (len(err) / len(tasks)) if tasks else 0.0,
            "error_asserts": n_err_assert, "error_rate_asserts": (n_err_assert / n_assert) if n_assert else 0.0,
            "tests_pass": sum(st[t][2] for t in valid), "tests": sum(st[t][1] for t in valid)}, {t: st[t][0] for t in tasks}


def shell_report(rows_by_task, traces, tasks, drop, policy, shell_map, st_main):
    base, st_base = score_group(rows_by_task, traces, tasks, drop, policy, None)
    n_steps = n_exec = n_tasks = n_all = 0; per = {}
    for t in tasks:
        sh = (shell_map or {}).get(t) or ()
        if not sh or st_main.get(t) not in (0, 1): continue
        ps = {s.get("i"): s for s in traces[t]["per_step"]}
        ex = [i for i in sh if (ps.get(i) or {}).get("E")]
        n_tasks += 1; n_steps += len(sh); n_exec += len(ex); n_all += int(len(ex) == len(sh))
        per[t] = {"shell": sorted(sh), "executed": sorted(ex)}
    flips = sorted(t for t in tasks if st_base.get(t) != st_main.get(t))
    return {"B1_without_shell_role": base["B1"], "pass_without_shell_role": base["pass"], "n_without_shell_role": base["n"],
            "per_task_without_shell_role": st_base, "flips": flips,
            "coverage": {"tasks_with_shell": n_tasks, "shell_steps": n_steps, "shell_steps_executed": n_exec,
                         "step_rate": (n_exec / n_steps) if n_steps else None, "tasks_all_shell_executed": n_all,
                         "task_rate": (n_all / n_tasks) if n_tasks else None},
            "per_task": per}


def flip_reason(r_old_ok, r_new, legacy_rule, decl, legacy_mode):
    a = r_new["assert"]; o = r_new["observed"]; e = a.get("value"); op = a.get("op", "eq")
    if r_new["v"] == CMPR.ERROR: return "ERROR(%s)" % (r_new.get("reason") or "")
    if r_new.get("h3_targets"):
        if isinstance(a.get("value"), list): return "list_touched: comparing modified list elements %s" % r_new["h3_targets"]
        return "dict_touched: comparing modified dict keys %s" % r_new["h3_targets"]
    if legacy_rule: return legacy_rule
    if isinstance(o, dict) and o.get("__state__") == "ABSENT": return "5-state: missing path is ABSENT (%s)" % op
    if decl.get("input_box") and json.dumps(CMPR._rec(o, lambda v: v.strip() if isinstance(v, str) else v), sort_keys=True) != json.dumps(o, sort_keys=True):
        return "W2: input-box edge whitespace ignored on %s (%s)" % (path_root(a), decl.get("_src"))
    if decl.get("_src", "").startswith("normalize:") and decl.get("layout_fold"):
        return "field-scoped whitespace collapse (ws_collapse_lines) on %s (%s)" % (path_root(a), decl["_src"])
    if decl.get("_src", "").startswith("normalize:") and (decl.get("cmp") != legacy_mode or any(k in decl for k in ("unit_label", "empty_select", "icon_glyphs"))):
        return "field-scoped comparator %s -> %s (%s)" % (path_root(a), decl.get("cmp"), decl["_src"])
    if a.get("kind") == "flip": return "flip evaluated using field comparator (%s)" % decl.get("cmp")
    def lstr(v): return CMPR.legacy_norm_value(v, legacy_mode)
    if isinstance(o, list) and isinstance(e, list) and o and e:
        if (o[-1] in ("", None)) != (e[-1] in ("", None)) or len(o) != len(e): return "list length mismatch (trailing empty item preserved)"
    if op in ("set_eq",) and (o is None or e is None): return "null and [] are distinct under set_eq"
    if isinstance(o, str) and isinstance(e, str):
        if lstr(o) == lstr(e):
            if decl.get("channel") in ("C", "D") and legacy_mode != "num":
                return "W2: channel %s strips only a single trailing newline" % decl.get("channel")
            if o.strip("\n") != o or e.strip("\n") != e: return "text preserves leading/trailing blank lines"
            if legacy_mode == "num": return "W7: numeric/currency format difference"
            return "W2/W3: scoped whitespace difference"
        if legacy_mode == "ws" and decl.get("cmp") == "ws": return "whitespace normalization difference"
    if legacy_mode == "num" or decl.get("cmp") == "num": return "W7: numeric comparison difference"
    return "other (see observed / expected)"


def _jload(p):
    with open(p, encoding="utf-8") as f: return json.load(f)


SETTING_ROOT_RX = re.compile(r"(?i)setting|config|pref|display|plugin|hotkey|option")
LABEL_ARGS = ("name", "label", "key", "setting", "option", "field", "target", "toggle", "item", "title")


def is_setting_root(root, tc):
    return root in set((tc or {}).get("heldout_v3_setting_fields") or []) or bool(SETTING_ROOT_RX.search(root or ""))


def is_setting_field(path, tc, kind="dict", decls=None):
    p = str(path or ""); r = p.split("/")[0]
    reg = set((tc or {}).get("r64_dict_paths" if kind == "dict" else "r64_list_paths") or [])
    if is_setting_root(r, tc) or p in reg or r in reg: return True
    return bool(decls is not None and decls.lookup(p).get("setting_like"))


def setting_ops_of(tc):
    return set((tc or {}).get("setting_ops") or []) | set((tc or {}).get("heldout_v3_setting_ops") or [])


def _nk(s): return re.sub(r"\s+", " ", str(s)).strip().lower()


def key_match(a, b):
    na, nb = _nk(a), _nk(b)
    if na == nb: return True
    return min(len(na), len(nb)) >= 4 and (na.startswith(nb) or nb.startswith(na))


def _gp(st, path):
    cur = st
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur


def h3_targets(task, test, a, gt_runs, tc):
    e = a.get("value") or {}; at = int(a.get("at", 1)); path = a.get("path"); src = collections.defaultdict(set)
    for st in gt_runs or []:
        if at >= len(st): continue
        cur = _gp(st[at], path)
        if not isinstance(cur, dict): continue
        prior = [b for b in (_gp(st[k], path) for k in range(0, at)) if isinstance(b, dict)]
        for k in e:
            if k not in cur: continue
            base = next((b[k] for b in prior if k in b), None)
            if base is not None and json.dumps(base, sort_keys=True) != json.dumps(cur[k], sort_keys=True): src[k].add("gt_changed")
    sops = setting_ops_of(tc)
    for s in (task.get("clean_steps") or [])[:at]:
        op = str(s.get("op") or "")
        if op not in sops and "setting" not in op.lower(): continue
        for ak, v in (s.get("args") or {}).items():
            if ak in LABEL_ARGS and isinstance(v, str) and v.strip():
                for k in e:
                    if key_match(k, v): src[k].add("step:%s" % op)
    for b in (test.get("logic") or []) + (test.get("gate") or []):
        if b is a or b.get("path") != path or b.get("op") != "ne" or not isinstance(b.get("value"), dict): continue
        for k in set(e) & set(b["value"]):
            if json.dumps(e[k], sort_keys=True) != json.dumps(b["value"][k], sort_keys=True): src[k].add("ne_control")
    return sorted(src), {k: sorted(v) for k, v in src.items()}


def eval_h3(a, targets, after, decls, page=None):
    o = CMPR.read5((after or {}).get("snap"), a.get("path"))
    if o is CMPR.UNREAD: return CMPR.ERROR, o, "UNREAD"
    if not isinstance(o, dict): return CMPR.FAIL, o, "dict_touched: observed value is not a dict"
    e = a.get("value") or {}; sub = {}
    for k in targets:
        ok_key = k if k in o else next((x for x in o if key_match(k, x)), None)
        sub[k] = o[ok_key] if ok_key is not None else CMPR.ABSENT
        d = decls.lookup("%s/%s" % (a.get("path"), k), page) if decls is not None else {"cmp": "text", "channel": "V"}
        try: v = CMPR.compare5(sub[k], "eq", e[k], d)
        except CMPR.CmpError as ex: return CMPR.ERROR, None, "CMP_ERROR: %s" % ex
        if v is not CMPR.PASS: return v, {kk: CMPR.jsonable(vv) for kk, vv in sub.items()}, "dict_touched: key %r mismatch" % k
    return CMPR.PASS, {kk: CMPR.jsonable(vv) for kk, vv in sub.items()}, None


def red_v11(rows5, traces5, tasks, drops, conds, classify_fn=None, boot=1000, seed=42, cover_min=0.30, policy="literal", shell_map=None):
    import random
    rng = random.Random(seed); out = []; reds = []
    c0 = conds[0]
    fields = collections.defaultdict(set); ftasks = collections.defaultdict(set)
    for nm in conds:
        for t in tasks:
            for r in rows5[nm][t]:
                if r["kind"] == "logic" and aid(r) not in drops[nm]:
                    f = path_root(r["assert"]); fields[(nm, f)].add(aid(r)); ftasks[f].add(t)
    n = len(tasks)
    for f in sorted(ftasks, key=lambda x: -len(ftasks[x])):
        cover = len(ftasks[f]) / max(1, n)
        if cover <= cover_min: continue
        st_b, st_a = {}, {}
        for nm in conds:
            st_b[nm] = {t: task_eval5(rows5[nm][t], traces5[nm][t], drops[nm], policy, (shell_map or {}).get(t) or frozenset())[0] for t in tasks}
            st_a[nm] = {t: task_eval5(rows5[nm][t], traces5[nm][t], drops[nm] | fields[(nm, f)], policy, (shell_map or {}).get(t) or frozenset())[0] for t in tasks}
        common = [t for t in tasks if all(st_b[nm][t] in (0, 1) and st_a[nm][t] in (0, 1) for nm in conds)]
        if not common: continue
        B = {nm: sum(st_b[nm][t] for t in common) / len(common) for nm in conds}
        A = {nm: sum(st_a[nm][t] for t in common) / len(common) for nm in conds}
        pairs = []
        for a_ in conds:
            for b_ in conds:
                if a_ == b_ or not (B[a_] > B[b_] + 1e-9 and A[a_] < A[b_] - 1e-9): continue
                diffs = []
                for _ in range(boot):
                    smp = [rng.choice(common) for _ in common]
                    diffs.append(sum(st_a[b_][t] - st_a[a_][t] for t in smp) / len(smp))
                diffs.sort(); lo = diffs[int(0.025 * boot)]; hi = diffs[max(0, int(0.975 * boot) - 1)]
                pairs.append({"before_higher": a_, "after_higher": b_, "after_diff": round(A[b_] - A[a_], 4), "ci95": [round(lo, 4), round(hi, 4)], "beyond_noise": lo > 0})
        echo_share = None
        if classify_fn is not None:
            cls = collections.Counter()
            for x in fields[(c0, f)]:
                t = x[0]; r = next((rr for rr in rows5[c0][t] if aid(rr) == x), None)
                if r is None or r["assert"].get("kind") not in (None, "value") or r["assert"].get("op", "eq") not in ("eq", "set_eq", "in"): continue
                cls[(classify_fn(t, og_path(r["assert"]), r["assert"].get("at")) or {}).get("cls", "unknown")] += 1
            tot = sum(cls.values())
            echo_share = round((cls["echo"] + cls["static"]) / tot, 3) if tot else None
        row = {"field": f, "cover": round(cover, 3), "n_common": len(common), "n_tasks": n, "before": {k: round(v, 4) for k, v in B.items()},
               "after": {k: round(v, 4) for k, v in A.items()}, "reversals": pairs, "echo_or_static_share_R61": echo_share}
        row["red_rank_reversal"] = any(p["beyond_noise"] for p in pairs)
        row["red_echo_dominates"] = bool(echo_share is not None and echo_share > 0.5)
        if row["red_rank_reversal"]: reds.append("diag: field-dominates %s (cover %.0f%%, n=%d, rank reversal beyond bootstrap CI)" % (f, 100 * cover, len(common)))
        if row["red_echo_dominates"]: reds.append("diag: field-dominates-echo %s (cover %.0f%%, echo/static share %.0f%%)" % (f, 100 * cover, 100 * echo_share))
        out.append(row)
    return {"fields": out, "red": reds, "rule": "diagnostic: fields with coverage >%.0f%% on common denominator, bootstrap 95%% CI > 0" % (100 * cover_min)}


def aux_fields_of(tc):
    fc = (tc or {}).get("field_class") or {}
    return set((tc or {}).get("heldout_v3_aux_fields") or []) | {f for f, c in fc.items() if c in ("presentation", "aux")}


def aux_diag(L, tasks, reads, decls, tc, show_fn=None, classify_fn=None):
    aux = aux_fields_of(tc)
    if not aux: return {"aux_fields": [], "n_asserts": 0}
    per_field = collections.defaultdict(lambda: [0, 0]); tp = tn = 0; na = npass = 0; nerr = 0; n_rs = 0
    for t in tasks:
        task = L.get(t)
        if not task: continue
        tests = []
        for tt in task.get("tests") or []:
            lg = [a for a in tt.get("logic") or [] if a.get("kind") in (None, "value") and path_root(a) in aux]
            if classify_fn is not None and lg:
                keep = []
                for a in lg:
                    try: c = classify_fn(t, og_path(a), a.get("at")) or {}
                    except Exception: c = {}
                    if c.get("render_subst"): n_rs += 1
                    else: keep.append(a)
                lg = keep
            if lg: tests.append({"id": tt["id"], "gate": [], "logic": lg})
        if not tests: continue
        key = {"id": t, "n_steps": len(task.get("clean_steps") or []), "tests": tests}
        tr, rows = judge_task5(reads.get(t), key, None, decls, None, show_fn)
        ok_all = True
        for r in rows:
            f = path_root(r["assert"]); per_field[f][1] += 1; na += 1
            if r["v"] is True: per_field[f][0] += 1; npass += 1
            else: ok_all = False
            if r["v"] == CMPR.ERROR: nerr += 1
        tn += 1; tp += int(ok_all)
    return {"aux_fields": sorted(aux), "n_asserts": na, "assert_pass_rate": round(npass / na, 4) if na else None, "n_tasks": tn,
            "task_pass_rate": round(tp / tn, 4) if tn else None, "error_asserts": nerr,
            "per_field": {f: {"pass": v[0], "n": v[1], "rate": round(v[0] / v[1], 4)} for f, v in sorted(per_field.items())}, "render_subst_excluded": n_rs,
            "note": "aux-field diagnostic pass rate (excluded from primary score)"}


def _ik(v): return json.dumps(v, sort_keys=True, ensure_ascii=False) if not isinstance(v, str) else v.strip()
def _slug(s): return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def list_touched(task, a, gt_runs, tc):
    at = int(a.get("at", 1)); path = a.get("path"); src = collections.defaultdict(set); universe = {}
    for st in gt_runs or []:
        if at >= len(st): continue
        cur = _gp(st[at], path)
        if not isinstance(cur, list): continue
        base = next((b for b in (_gp(st[k], path) for k in range(0, at)) if isinstance(b, list)), None)
        for x in cur: universe[_ik(x)] = x
        if base is None: continue
        for x in base: universe[_ik(x)] = x
        kc, kb = {_ik(x) for x in cur}, {_ik(x) for x in base}
        for k in kc ^ kb: src[k].add("gt_changed")
    for x in a.get("value") or []: universe.setdefault(_ik(x), x)
    sops = setting_ops_of(tc)
    for s in (task.get("clean_steps") or [])[:at]:
        op = str(s.get("op") or "")
        if op not in sops and "setting" not in op.lower() and "plugin" not in op.lower(): continue
        for ak, v in (s.get("args") or {}).items():
            if ak in LABEL_ARGS and isinstance(v, str) and v.strip():
                for k in universe:
                    if key_match(k, v) or _slug(k) == _slug(v): src[k].add("step:%s" % op)
    return sorted(src), {k: sorted(v) for k, v in src.items()}


def eval_list_touched(a, targets, after):
    o = CMPR.read5((after or {}).get("snap"), a.get("path"))
    if o is CMPR.UNREAD: return CMPR.ERROR, o, "UNREAD"
    if not isinstance(o, list): return CMPR.FAIL, CMPR.jsonable(o), "list_touched: observed value is not a list"
    ke = {_ik(x) for x in a.get("value") or []}; ko = {_ik(x) for x in o}
    bad = [k for k in targets if (k in ke) != (k in ko)]
    obs = {k: (k in ko) for k in targets}
    if bad: return CMPR.FAIL, obs, "list_touched: %s mismatch" % bad
    return CMPR.PASS, obs, None
