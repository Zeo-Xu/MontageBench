#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, json, os, re, sys
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]  # tools/{lib,explore,gates}

HERE = os.path.dirname(os.path.abspath(__file__))
import derive_cells as D  # noqa: E402
import units as UK  # noqa: E402

STEP_COV_MIN = 0.85
OP_COV_MIN = 0.60
CANVAS_MAX = 0.15
CANVAS_OP_MAX = 0.20
UIA_UNKNOWN_MAX = 0.30
UIA_UNNAMED_MAX = 0.20
MIN_CELLS = 5
MIN_RAW = 50
HELPER_RE = re.compile(r"(^|_)(seed|assert|fixture|prepare|frame|zoom\d*|probe|capture|read|verify|snapshot|sentinel|wait)(_|\d|$)", re.I)
CANVAS_RE = re.compile(r"(^|_)(canvas|drag\w*|drop|draw\w*|picker|pick_color|eyedrop\w*|stroke|brush|paint|stop|stops|handle|resize|pan|"
                       r"swipe|scrub|knob|wheel|lasso|marquee|freehand|pen|sketch|gesture|slider_drag|dial)(_|$)", re.I)
KNOWN_ROLES = (D.SHELL_ROLES | D.NAV_ROLES | D.STATIC_ROLES | D.DATA_ROLES | D.INPUT_ROLES | D.SELECT_ROLES | D.OPTION_ROLES | D.CHECK_ROLES
               | D.RADIO_ROLES | D.MENU_ROLES | {"button", "submit", "action", "link", "a", "tab", "toolbar", "toolbtn", "menubar", "splitbutton"}
               | set(D.ROLE_ALIAS) | set(D.UIA_ROLE))


def _gates():
    return None


def _load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def is_showcase_task(t):
    if not isinstance(t, dict): return False
    if str(t.get("src") or "").lower() == "showcase": return True
    if t.get("gap_dispatch") or t.get("target_gaps"): return True
    lab = t.get("labels")
    return bool(lab.get("showcase")) if isinstance(lab, dict) else False


def legacy_tasks(ledger):
    return [t for t in ledger or [] if isinstance(t, dict) and not is_showcase_task(t)]


def functional_steps(t):
    steps = (t.get("clean_steps") or t.get("steps") or []) if isinstance(t, dict) else []
    ats = set()
    for te in t.get("tests") or []:
        if not isinstance(te, dict): continue
        for k in ("gate", "logic"):
            for x in te.get(k) or []:
                if isinstance(x, dict) and isinstance(x.get("at"), int): ats.add(x["at"])
        if isinstance(te.get("at"), int): ats.add(te["at"])
    if not ats: return list(enumerate(steps))
    return [(i, st) for i, st in enumerate(steps) if (i + 1) in ats]


CRAWL_KEY_RE = re.compile(r"^(input|select|option|radio|checkbox|button|menu|data|mech|link)\|.+")


def step_keys(ledger, tc=None):
    _gates()
    import heldout_common as H
    import compare_catalog as C
    H.set_rules(tc)
    nav = H.nav_set(tc) | set((tc or {}).get("filler_ops") or [])
    cnt = collections.Counter()
    for t in ledger or []:
        sp = t.get("step_pages") or [] if isinstance(t, dict) else []
        for _i, st in functional_steps(t):
            if not isinstance(st, dict) or st.get("op") in nav:
                continue
            op = str(st.get("op"))
            if C.NONCONTROL.match(op) and not (st.get("args") or {}):
                continue
            if HELPER_RE.search(op) or D.OPMAP_NONCONTROL.match(op):
                continue
            ck = next((v for v in (st.get("args") or {}).values() if isinstance(v, str) and CRAWL_KEY_RE.match(v)), None)
            if ck:
                pg = sp[_i] if 0 <= _i < len(sp) else None
                cnt["@ctrl::%s::%s" % (pg or "*", ck)] += 1
                continue
            for k in UK.used_cells(st):
                cnt[k] += 1
    return cnt


def step_coverage(R, ledger, tc=None):
    import compare_catalog as C
    cnt = step_keys(ledger, tc)
    res = collections.Counter(); miss = []
    allc = list(R.cells)
    fields = getattr(R, "fields", None) or {}
    for k, n in cnt.items():
        if k.startswith("@ctrl::"):
            _, pg, ck = k.split("::", 2)
            pages = {UK.slug(x) for x in UK.step_pages_of(pg, fields)} | {UK.slug(pg)} | {UK.slug((fields.get("page_alias") or {}).get(pg, pg))}
            hit = any(c[1] == ck and (pg == "*" or c[0] == "*" or UK.slug(str(c[0]).split("@")[0]) in pages) for c in allc)
            st = "recalled" if hit else "not_recalled"
            res[st] += 1; res[st + "_w"] += n
            if not hit: miss.append(k[7:])
            continue
        op = k.split(":")[0].split("=")[0]
        arg = C._arg_clean(k.split(":", 1)[1]) if ":" in k else None
        st, _m = C._match(op, arg, k, allc, {}, getattr(R, "ids", {}) or {})
        if st != "recalled":
            st2, _m2, _s2, _h2 = C._match_a3(op, arg, k, allc, R, C._fields_map(R))
            if st2 == "recalled":
                st = "recalled"
        res[st] += 1; res[st + "_w"] += n
        if st in ("not_recalled", "unmappable"):
            miss.append(k)
    den = res["recalled"] + res["not_recalled"] + res["unmappable"]
    denw = res["recalled_w"] + res["not_recalled_w"] + res["unmappable_w"]
    return {"n_keys": den, "cov": res["recalled"] / den if den else None, "cov_weighted": res["recalled_w"] / denw if denw else None,
            "noncontrol": res["noncontrol"], "missing": miss[:200]}


def check(app_dir, R=None, ledger_path=None):
    R = R or D.derive(app_dir)
    tc = _load(os.path.join(app_dir, "tier_config.json"))
    tc = tc if isinstance(tc, dict) else None
    m = {"n_cells": len(R.cells), "raw_keys": R.raw_keys}
    reasons = []
    # F1 / F1'
    ledger_all = _load(ledger_path or os.path.join(app_dir, "tasks", "ledger.json"))
    ledger = legacy_tasks(ledger_all) if isinstance(ledger_all, list) else ledger_all
    if isinstance(ledger_all, list):
        m["ledger_tasks"] = len(ledger_all); m["legacy_shown"] = len(ledger or []); m["showcase_excluded"] = len(ledger_all) - len(ledger or [])
    if not getattr(R, "fields", None):
        R.fields = _load(os.path.join(app_dir, "fields.json")) or {}
    if isinstance(ledger, list) and ledger:
        sc = step_coverage(R, ledger, tc)
        m["step_cov"] = sc["cov"]; m["step_cov_weighted"] = sc["cov_weighted"]; m["step_keys"] = sc["n_keys"]; m["step_missing"] = sc["missing"][:50]
        if sc["cov"] is not None and sc["cov"] < STEP_COV_MIN:
            reasons.append("F1 step_cov %.3f < %.2f" % (sc["cov"], STEP_COV_MIN))
    prev = {}
    fp = getattr(R, "fields_path", None)
    if fp and os.path.exists(fp):
        prev = (_load(fp) or {}).get("op_controls") or {}
    om = D.build_op_map(R, prev)
    m["op_todo"] = sorted(o for o, e in om.items() if e.get("status") == "todo")[:80]
    ctl = [o for o, e in om.items() if e["status"] != "noncontrol"]
    m["op_cov"] = (sum(1 for o in ctl if om[o]["status"] in ("auto", "confirmed", "agent")) / len(ctl)) if ctl else None
    if "step_cov" not in m and m["op_cov"] is not None and m["op_cov"] < OP_COV_MIN:
        reasons.append("F1' op_cov %.3f < %.2f" % (m["op_cov"], OP_COV_MIN))
    # F2
    ops = [o for o in ctl]
    stepops = []
    if isinstance(ledger, list):
        for t in ledger:
            for st in (t.get("clean_steps") or []) if isinstance(t, dict) else []:
                if isinstance(st, dict):
                    stepops.append(str(st.get("op")) + " " + " ".join(str(v) for v in (st.get("args") or {}).values() if isinstance(v, str))[:80])
    m["canvas_ops"] = sorted(o for o in ops if CANVAS_RE.search(o))
    m["canvas_op_share"] = len(m["canvas_ops"]) / len(ops) if ops else 0.0
    m["canvas_step_share"] = (sum(1 for x in stepops if CANVAS_RE.search(x.split(" ")[0])) / len(stepops)) if stepops else 0.0
    nraw = 0; ncan = 0; nuia = 0; nunk = 0; nunn = 0
    for c in R.data.cells:
        for k, v in c.inv.items():
            v = v if isinstance(v, dict) else {}
            role, name, kind = (v.get("role"), v.get("name"), v.get("kind")) if v.get("role") is not None else D.split_key(k)
            nraw += 1
            rl, kl = str(role or "").lower(), str(kind or "").lower()
            if rl in ("canvas",) or kl in ("canvas",) or (kl == "svg" and rl not in ("icon", "img", "image")):
                ncan += 1
            if kl in ("uia", "uia-native"):
                nuia += 1
                r = D.norm_role(rl)
                if r not in KNOWN_ROLES:
                    nunk += 1
                if not str(name or "").strip() or str(name).strip().lower() in D.GENERIC_NAMES:
                    nunn += 1
    m["canvas_raw_share"] = ncan / nraw if nraw else 0.0
    if m["canvas_op_share"] > CANVAS_OP_MAX or max(m["canvas_step_share"], m["canvas_raw_share"]) > CANVAS_MAX:
        reasons.append("F2 canvas share op %.2f / step %.2f / raw %.2f > %.2f" % (m["canvas_op_share"], m["canvas_step_share"], m["canvas_raw_share"], CANVAS_MAX))
    # F3
    m["uia_share"] = nuia / nraw if nraw else 0.0
    if nuia >= 0.3 * max(nraw, 1):
        m["uia_unknown_role_share"] = nunk / nuia
        m["uia_unnamed_share"] = nunn / nuia
        if m["uia_unknown_role_share"] > UIA_UNKNOWN_MAX or m["uia_unnamed_share"] > UIA_UNNAMED_MAX:
            reasons.append("F3 uia unknown %.2f / unnamed %.2f" % (m["uia_unknown_role_share"], m["uia_unnamed_share"]))
    # F4
    if len(R.cells) < MIN_CELLS or R.raw_keys < MIN_RAW:
        reasons.append("F4 too few (cells %d, raw %d)" % (len(R.cells), R.raw_keys))
    dec = "fallback" if reasons else "derive"
    return {"decision": dec, "reasons": reasons, "metrics": m,
            "thresholds": {"STEP_COV_MIN": STEP_COV_MIN, "OP_COV_MIN": OP_COV_MIN, "CANVAS_MAX": CANVAS_MAX, "CANVAS_OP_MAX": CANVAS_OP_MAX, "MIN_RAW": MIN_RAW,
                           "UIA_UNKNOWN_MAX": UIA_UNKNOWN_MAX, "UIA_UNNAMED_MAX": UIA_UNNAMED_MAX, "MIN_CELLS": MIN_CELLS}}


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("app_dir"); ap.add_argument("--json"); ap.add_argument("--ledger")
    a = ap.parse_args(argv)
    r = check(a.app_dir, ledger_path=a.ledger)
    print(json.dumps({k: v for k, v in r.items()}, ensure_ascii=False, indent=1)[:6000])
    if a.json:
        json.dump(r, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0 if r["decision"] == "derive" else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


def lint_catalog(app_dir, catalog=None, ledger=None):
    _gates()
    import heldout_common as H
    catalog = catalog or _load(os.path.join(app_dir, "exploration", "heldout", "catalog.json")) or {}
    ledger = ledger if ledger is not None else (_load(os.path.join(app_dir, "tasks", "ledger.json")) or [])
    tc = _load(os.path.join(app_dir, "tier_config.json"))
    tc = tc if isinstance(tc, dict) else None
    H.set_rules(tc)
    made = set()
    for t in ledger if isinstance(ledger, list) else []:
        for st in (t.get("clean_steps") or []) if isinstance(t, dict) else []:
            if isinstance(st, dict):
                made |= set(H.step_cells(st))
    cat = set()
    for p, v in (catalog.get("pages") or {}).items():
        cat |= set(H.page_cells(v, tc))
    orphan = sorted(cat - made)
    unlisted = sorted(made - cat - H.nav_set(tc))
    return {"n_catalog_cells": len(cat), "n_step_cells": len(made), "orphan": orphan[:200], "n_orphan": len(orphan),
            "orphan_share": len(orphan) / len(cat) if cat else 0.0, "n_unlisted": len(unlisted), "unlisted": unlisted[:100],
            "ok": len(orphan) == 0}
