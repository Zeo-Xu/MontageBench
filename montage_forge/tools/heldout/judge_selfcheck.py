#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, datetime, hashlib, json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_contract as OC

NEG = {"ne", "not_contains"}; POS = {"eq", "set_eq", "in", "contains"}

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
def steps_sig(steps): return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

def load_runs(app, sdirs, t):
    n = len(t.get("clean_steps") or []) + 1; sig = steps_sig(t.get("clean_steps") or [])
    for d in sdirs:
        p = os.path.join(app, d, t["id"] + ".json")
        if not os.path.exists(p): continue
        try: o = json.load(open(p, encoding="utf-8"))
        except Exception: continue
        if o.get("steps_sig") and o["steps_sig"] != sig: continue
        runs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors") and len(r.get("states") or []) == n]
        if runs: return runs, d
    return [], None

def day_forms(d):
    return {d.isoformat(), d.strftime("%a, %b ") + str(d.day) + d.strftime(", %Y"), d.strftime("%b ") + str(d.day) + d.strftime(", %Y")}

def scan(app, L, sdirs=("oracle_generation", "oracle_generation_probe"), only=None, tc=None):
    app = os.path.abspath(app); OC.use_app(app)
    if tc is None:
        tcp = os.path.join(app, "tier_config.json"); tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    nonvis = set(tc.get("nonvisible_fields") or []); ex_flag = tc.get("example_flag_field", "outputIsExample")
    ph_in = list(tc.get("placeholder_input_fields") or ["text"]); ph_out = set(tc.get("placeholder_output_fields") or []); ph_f = tc.get("placeholder_field", "placeholder")
    today_f = tc.get("today_field") or "todayStr"
    ck = tc.get("record_content_key") or "head"; recs = set(tc.get("record_fields") or [])
    rec_ok = {ck} | set(tc.get("record_ok_subkeys", ["name"]))
    try:
        import rules as RL; RCTX = RL.load(app, tc); RCTX.L = L; RCTX.byid = {t["id"]: t for t in L}
        RL_ACT = getattr(RL._content(), "APPLY_ACTION", {}) if RL._content() else {}
        RL_DROP = set(RL.DROP_PRE) | {w for w, v in RL_ACT.items() if v == "drop"}
    except Exception as e:
        RL = None; RL_ERR = "%s: %s" % (type(e).__name__, e); RL_DROP = set()
    items = []; stats = collections.Counter(); no_states = []; overridden = []
    try:
        import review_override as _RO; SCO = _RO.load_selfcheck(app)
    except Exception:
        _RO = None; SCO = {}
    for t in L:
        if only and t["id"] not in only: continue
        OC.set_task(t)
        if t.get("nonscoring"): continue
        runs, src = load_runs(app, sdirs, t)
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("void", "setup"): continue
            lg = tt.get("logic") or []
            pos_val = {(x.get("path"), int(x.get("at", 0))): OC.norm_value(x.get("value"), OC.cmp_mode(x.get("path"))) for x in lg if x.get("kind") == "value" and x.get("op") == "eq"}
            for kind in ("gate", "logic"):
                for xi, x in enumerate(tt.get(kind) or []):
                    stats["assertions"] += 1; why = []
                    path = x.get("path"); root = str(path or "").split("/")[0]; at = int(x.get("at", 0)); op = x.get("op")
                    if x.get("kind") in ("value", "flip") and path:
                        parts = str(path).split("/"); obs = OC.get_path(runs[0][min(at, len(runs[0]) - 1)], root) if runs else None
                        if (root in recs or (isinstance(x.get("value"), dict) and ck in x["value"]) or (isinstance(obs, dict) and ck in obs)) and (len(parts) == 1 or parts[1] not in rec_ok):
                            why.append("record_whole")
                    if x.get("value") == "$GT":
                        if why:
                            stats["record_whole"] += 1
                            items.append({"task": t["id"], "test": tt["id"], "kind": kind, "idx": xi, "path": path, "op": op, "at": at, "why": why, "value": "$GT", "observed": None, "states": src})
                        continue
                    if x.get("kind") == "value" and op in NEG:
                        nv = OC.norm_value(x.get("value"), OC.cmp_mode(path))
                        if nv in ("", None, [], {}) and (op == "not_contains" or x.get("value") not in ("", None, [], {})): why.append("empty_negative")
                        if op == "ne" and (path, at) in pos_val and J(nv) == J(pos_val[(path, at)]): why.append("contradiction")
                    if kind == "logic" and root in nonvis: why.append("nonvisible_field")
                    if runs and kind == "logic" and x.get("kind") == "value" and op in POS and 0 < at < len(runs[0]):
                        S = runs[0][at]
                        if ex_flag and S.get(ex_flag) is True and root.startswith("output"): why.append("placeholder")
                        elif ph_in and (root in ph_out if ph_out else root.startswith("output")) and all(S.get(f) in (None, "", [], {}) for f in ph_in) and S.get(ph_f) not in (None, "", [], {}): why.append("placeholder")
                        if not x.get("rel_date"):
                            d = OC.parse_day(S.get(today_f))
                            if d and any(f in J(x.get("value")) for k in (-1, 0, 1) for f in day_forms(d + datetime.timedelta(days=k))): why.append("date_literal")
                    if runs:
                        bad = 0
                        for r in runs:
                            Sx = [{"snap": s, "show": set(s.get("_show") or [])} for s in r]
                            if x.get("kind") == "reach": continue
                            i = max(1, min(at, len(Sx) - 1)); j = int(x["from"]) if x.get("from") is not None else i - 1; j = max(0, min(j, i - 1))
                            if not OC.eval_assert(x, Sx[j], Sx[i]): bad += 1
                        if bad: why.append("self_fail")
                    if RL is not None:
                        try: why += [w for w in RL.assert_issues(RCTX, t, tt, kind, xi, x) if w not in RL.WARN_WHYS]
                        except Exception as e: why.append("rule_internal_error")
                    else: why.append("rule_internal_error")
                    if why:
                        rec = {"task": t["id"], "test": tt["id"], "kind": kind, "idx": xi, "path": path, "op": op, "at": at, "why": sorted(set(why)),
                               "value": J(x.get("value"))[:80], "observed": J(OC.get_path(runs[0][min(at, len(runs[0]) - 1)], path))[:80] if runs and path else None, "states": src}
                        left, used = _sc_resolve(app, t, rec, SCO)
                        if used:
                            ov = dict(rec, overridden_why=sorted(set(rec["why"]) - set(left)), override=[{k: e.get(k) for k in ("decision", "reason", "by", "ts", "evidence", "attest")} for e in used])
                            if not left: overridden.append(ov); stats["overridden"] += 1; continue
                            rec = dict(ov, why=sorted(set(left)))
                        for w in set(rec["why"]): stats[w] += 1
                        items.append(rec)
            stats["tests"] += 1
        if not runs: no_states.append(t["id"])
    return {"items": items, "stats": stats, "no_states": no_states, "rule_drop": RL_DROP, "tc": tc, "overridden": overridden}


def _sc_resolve(app, t, rec, entries):
    if not entries or t.get("id") not in entries: return rec["why"], []
    try:
        import review_override as RO
        return RO.selfcheck_resolve(app, t, rec, entries)
    except Exception:
        return rec["why"], []

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/ledger.json")
    ap.add_argument("--states-dir", default="oracle_generation,oracle_generation_probe"); ap.add_argument("--only", default=None); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); app = os.path.abspath(a.app); OC.use_app(app)
    lp = os.path.join(app, a.ledger); raw = json.load(open(lp, encoding="utf-8")); L = raw["tasks"] if isinstance(raw, dict) else raw
    only = set(a.only.split(",")) if a.only else None; sdirs = [x.strip() for x in a.states_dir.split(",") if x.strip()]
    r_ = scan(app, L, sdirs, only)
    items, stats, no_states, RL_DROP, tc = r_["items"], r_["stats"], r_["no_states"], r_["rule_drop"], r_["tc"]
    ck = tc.get("record_content_key") or "head"
    bad_tests = sorted({(i["task"], i["test"]) for i in items})
    summ = dict(stats, tests_with_issue=len(bad_tests), tasks_without_states=len(no_states))
    summ["overridden"] = len(r_.get("overridden") or [])
    out = {"summary": summ, "by_reason": dict(collections.Counter(w for i in items for w in i["why"])), "items": items, "no_states": no_states, "ledger": a.ledger, "ts": time.time(),
           "overridden": r_.get("overridden") or []}
    os.makedirs(os.path.join(app, "logs"), exist_ok=True); json.dump(out, open(os.path.join(app, "logs", "judge_selfcheck.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("judge_selfcheck:", J(summ), "| by_reason:", J(out["by_reason"]))
    for i in out["overridden"][:25]: print("  = override", i["task"], i["test"], i["kind"], i["idx"], i["path"], i["overridden_why"], (i["override"][0].get("decision") if i["override"] else ""))
    for i in items[:25]: print("  -", i["task"], i["test"], i["kind"], i["path"], i["op"], i["why"], "exp=" + i["value"][:40], "got=" + str(i["observed"])[:40])
    if not items: return
    if not a.apply: sys.exit(2)
    CORE_WHYS = {"record_whole", "empty_negative", "contradiction", "nonvisible_field", "placeholder", "date_literal", "self_fail"}
    rm = collections.defaultdict(set); fix = collections.defaultdict(set); left = []
    for i in items:
        cw = [w for w in i["why"] if w in CORE_WHYS]; rw = [w for w in i["why"] if w not in CORE_WHYS]
        if cw == ["record_whole"] and not rw: fix[(i["task"], i["test"], i["kind"])].add(i["idx"])
        elif cw or any(w in RL_DROP for w in rw): rm[(i["task"], i["test"], i["kind"])].add(i["idx"])
        else: left.append(i)
    n_fix = 0
    for t in L:
        for tt in t.get("tests") or []:
            for kind in ("gate", "logic"):
                for k in fix.get((t["id"], tt["id"], kind)) or ():
                    x = tt[kind][k]; x["path"] = str(x["path"]).split("/")[0] + "/" + ck; n_fix += 1
                    if isinstance(x.get("value"), dict): x["value"] = x["value"].get(ck)
    dropped_tests = []
    for t in L:
        keep = []
        for tt in t.get("tests") or []:
            for kind in ("gate", "logic"):
                idx = rm.get((t["id"], tt["id"], kind))
                if idx: tt[kind] = [x for k, x in enumerate(tt.get(kind) or []) if k not in idx]
            if rm.get((t["id"], tt["id"], "logic")) and not tt.get("logic"): dropped_tests.append(tt["id"]); continue
            keep.append(tt)
        t["tests"] = keep
    bak = lp + ".bak_selfcheck_" + time.strftime("%Y%m%d%H%M%S"); shutil.copy(lp, bak)
    json.dump(raw, open(lp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("applied: removed %d assertions, rewrote %d record assertions → <field>/%s, dropped %d tests (logic 删空) → %s(备份 %s)；下一步: redteam --write-back(负例配额/有效 test 重算)" % (
        sum(len(v) for v in rm.values()), n_fix, ck, len(dropped_tests), a.ledger, os.path.basename(bak)))
    if left:
        c = collections.Counter(w for i in left for w in i["why"])
        print("  未处理(留给对应工具) %d 条: %s — unclassified → 补 field_class；clip_literal → rules.py apply；正式门控由 rules.py 拦截" % (len(left), dict(c)))

if __name__ == "__main__": main()
