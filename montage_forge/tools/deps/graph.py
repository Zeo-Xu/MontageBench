#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, json, os, re, sys, time

import units as U

SKILL = os.path.dirname(_mf_T)
PATTERNS_JSON = os.path.join(SKILL, "standards", "dep_patterns.json")
VERSION = "deps_graph/1.0 "
DEPTH_OF = {"other_view": "deep", "reload": "deep", "restart": "deep", "same_page": "mid", "same_component": "shallow"}
POS = ("dep", "precondition")
CAT_P = {
    13: r"\b(commit(s|ted)?|branch(es)?|stash(es)?|rebase|merge[sd]?|cherry[- ]?pick|checkout|staged|unstag\w*|conflict|revert|reflog|upstream|git|blame)\b",
    5: r"\b(renam\w*|cascad\w*|backlinks?|orphan\w*|broken link|unlink\w*|referenc\w*|wikilink|relink)\b",
    7: r"\b(templates?|variables?|placeholders?|environments?|snippets?|macros?|merge fields?|presets?|interpolat\w*|substitut\w*)\b",
    12: r"\b(due|overdue|deadlines?|timers?|reminders?|schedul\w*|countdown|pomodoro|durations?|recurr\w*|stopwatch|elapsed)\b",
    8: r"\b(history|recent\w*|undo|redo|activity|revisions?|last (used|opened|viewed))\b",
    11: r"\b(search\w*|quick ?switch\w*|find|lookup|full[- ]text|query)\b",
    10: r"\b(export\w*|import\w*|backup|restore from)\b",
    6: r"\b(archiv\w*|restor\w*|trash\w*|recycle|complet\w*|done|status\w*|lock(ed)?|unlock\w*|reopen\w*|pin(ned)?|starr?(ed)?|favou?rites?)\b",
    2: r"\b(counts?|counter|total\w*|sum|summar\w*|percent\w*|progress|aggregat\w*|reports?|balances?|statistic\w*|averages?)\b",
    14: r"\b(bulk|batch|multiple|accumulat\w*|cumulative)\b",
    9: r"\b(sort\w*|filter\w*|group(ed|ing)? by|collaps\w*|expand\w*|columns?|hidden|hide|density|view state)\b",
    4: r"\b(mode|tabs?|toggl\w*|enabl\w*|disabl\w*|layout|view (switch|type))\b",
    3: r"\b(settings?|preferences?|prefs?|options?|theme|dark|fonts?|indent\w*|config\w*|time ?zone|date format|currency|locale|language|precision|decimals?|units?|default)\b",
    1: r"\b(appears?|listed|lists?|boards?|calendar|sidebar|explorer|tree|outline|rows?|cards?|inbox|labels?|tags?)\b",
    15: r"\b(reload\w*|refresh\w*|persist\w*|restart\w*|relaunch\w*|localstorage|saved)\b",
}
CAT_PRI = [13, 5, 7, 12, 8, 11, 10, 6, 2, 14, 9, 4, 3, 1, 15]
CAT_RX = {k: re.compile(v, re.I) for k, v in CAT_P.items()}


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def load_jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip(): out.append(json.loads(line))
    return out


def split_words(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))
    return re.sub(r"[_/\-.:|=@<>]+", " ", s).lower()


def load_patterns(path=PATTERNS_JSON):
    d = _load(path, {}) or {}
    pats = []
    for p in d.get("patterns") or []:
        if p.get("deprecated"): continue
        toks = set()
        for k in ("controls", "pages", "doc_keywords", "storage_keys"):
            for t in re.split(r"[、,,;/;()()]+|\s或\s", str((p.get("signals") or {}).get(k) or "")):
                t = split_words(t).strip(" *[]+.'\"")
                if len(t) >= 3 and not re.fullmatch(r"[\W\d_]+", t): toks.add(t)
        pats.append({"id": p["id"], "name": p.get("name"), "category": p.get("category"), "dims": list(p.get("dims") or []),
                     "depth": p.get("depth"), "tokens": sorted(toks), "signals": p.get("signals") or {}})
    return {"version": d.get("version"), "patterns": pats, "categories": {c["id"]: c["name"] for c in d.get("categories") or []}}


def edge_text(e):
    parts = [e.get("writer"), e.get("reader_view"), e.get("reader"), " ".join(e.get("proj_fields") or [])]
    for src, ev in (e.get("evidence") or {}).items():
        if isinstance(ev, dict): parts += [json.dumps(ev, ensure_ascii=False)]
    return " " + split_words(" ".join(str(x) for x in parts if x)) + " "


def match_pattern(e, lib):
    t = edge_text(e); best, bs = None, 0
    for p in lib["patterns"]:
        s = sum(1 for tok in p["tokens"] if (" " + tok + " ") in t or (len(tok) >= 5 and tok in t))
        if s > bs: best, bs = p, s
    return (best, bs) if bs >= 1 else (None, 0)


def classify_text(t):
    for k in CAT_PRI:
        if CAT_RX[k].search(t): return k
    return None


def label_edge(e, lib, wpage_fields, override=None):
    o = override or {}
    p, score = match_pattern(e, lib)
    pid = o.get("pattern", p["id"] if p else None)
    pat = next((x for x in lib["patterns"] if x["id"] == pid), None) if pid else None
    cat = o.get("category") or (pat["category"] if pat else None)
    src_cat = "override" if o.get("category") else ("pattern" if pat else None)
    dist = o.get("distance") or e.get("distance")
    if cat is None and dist == "same_page" and not o.get("depth"):
        cat = 16; src_cat = "same_page_default"
    if cat is None:
        cat = classify_text(edge_text(e)); src_cat = "keyword" if cat else None
    if cat is None and dist in ("reload", "restart"): cat = 15; src_cat = "distance"
    depth = o.get("depth") or ("shallow" if cat == 16 else DEPTH_OF.get(dist))
    dims = {"①"}
    if pid == "DP-21": dims.add("②")
    if cat == 6: dims.add("⑥")
    fp = set(((e.get("evidence") or {}).get("footprint") or {}).get("fields") or [])
    wp = U.parse_key(e["writer"])[0]
    if dist == "other_view" and fp & set(wpage_fields.get(wp) or []): dims.add("⑦")
    if pat: dims |= {d for d in pat["dims"] if d in ("③",)}
    dims |= set(o.get("dims") or [])
    return {"pattern": pid, "pattern_score": score, "new_pattern": pid is None, "category": cat, "category_src": src_cat,
            "dims": sorted(dims), "depth": depth, "distance": dist}


def build(app):
    dd = os.path.join(app, "deps")
    cands = {c["cid"]: c for c in load_jsonl(os.path.join(dd, "candidates.jsonl"))}
    classes = {k: v for k, v in (_load(os.path.join(dd, "classes.json"), {}) or {}).items() if not k.startswith("_")}
    V = _load(os.path.join(dd, "verdicts.json"), {}) or {}
    cv, kv = V.get("candidates") or {}, V.get("classes") or {}
    labels = _load(os.path.join(dd, "labels.json"), {}) or {}
    views = (_load(os.path.join(dd, "read_views.json"), {}) or {}).get("views") or {}
    wpage_fields = {v.get("page"): v.get("proj_fields") or [] for v in views.values() if v.get("kind") == "view"}
    lib = load_patterns()
    cls_of = {}
    for k, c in classes.items():
        for m in c.get("members") or []: cls_of[m] = k
    import ui_diff as UD
    n6cfg = UD.config(app); np06 = []
    uicfg = UD.ui_config(app); write_inc = []; read_fail_l = []; read_gap_l = []
    def receipt_of(cid, by):
        for x in [cid] + list(by or []):
            r = _load(os.path.join(dd, "sign_log", "%s.json" % x))
            if r: return r
        return None
    edges = {}
    try:
        import scale as _SC
        fz_on = _SC.factorized_view(app)[0] is not None
    except Exception: fz_on = False
    for cid, c in cands.items():
        v = cv.get(cid) or {}; k = cls_of.get(cid); kvv = kv.get(k) or {}
        own = v.get("verdict")
        inferred = own in (None, "") or str(own).startswith("inferred")
        predicted = False
        if own in POS: pass
        elif own == "inferred:signed": pass
        elif own in (None, "") and kvv.get("verdict") == "signed": pass
        elif own == "inferred:predicted_dep" and fz_on: predicted = True
        elif own in (None, "") and kvv.get("verdict") == "predicted_dep" and fz_on: predicted = True
        else: continue
        by_ = v.get("by") or kvv.get("by") or []
        acct = None
        if not (labels.get(cid) or {}).get("keep"):
            rcp_ = receipt_of(cid if not inferred else None, by_ if inferred else [])
            is6, why6 = UD.judge(c, rcp_, n6cfg)
            if is6:
                np06.append({"cid": cid, "np": "NP-06", "why": why6, "evidence": {k: c.get(k) for k in ("writer", "reader_view", "reader", "distance", "sources")},
                             "class_id": k, "receipt": "deps/sign_log/%s.json" % (cid if not inferred else (by_[0] if by_ else cid))})
                continue
            rr_ = rcp_ or {}
            rf_, rfw_, rfd_ = UD.read_fail(rr_.get("diff"), uicfg, rr_.get("R0"), rr_.get("R1"), rr_.get("writer") or c.get("writer"), rr_.get("write")) if rr_ else (False, "", {})
            if rf_:
                read_fail_l.append({"cid": cid, "class_id": k, "why": rfw_, **rfd_, "receipt": "deps/sign_log/%s.json" % (cid if not inferred else (by_[0] if by_ else cid))})
                continue
            lab6, why6b, det6 = UD.ui_judge(rr_.get("diff"), uicfg, rr_.get("writer") or c.get("writer"), rr_.get("write"), rr_.get("R0"), rr_.get("R1"))
            if lab6 == "write_incomplete":
                write_inc.append({"cid": cid, "class_id": k, "why": why6b, "receipt": "deps/sign_log/%s.json" % (cid if not inferred else (by_[0] if by_ else cid))})
                continue
            if lab6 == "read_gap":
                read_gap_l.append({"cid": cid, "class_id": k, "why": why6b, "receipt": "deps/sign_log/%s.json" % (cid if not inferred else (by_[0] if by_ else cid))})
                continue
            if lab6 in ("NP-06", "NP-nav"):
                np06.append({"cid": cid, "np": lab6, "rule": "ui_diff", "why": why6b, "diff_kinds": det6.get("kinds"),
                             "evidence": {k: c.get(k) for k in ("writer", "reader_view", "reader", "distance", "sources")},
                             "class_id": k, "receipt": "deps/sign_log/%s.json" % (cid if not inferred else (by_[0] if by_ else cid))})
                continue
            if lab6 == "account_state": acct = {"why": why6b, "diff_kinds": det6.get("kinds")}
        lab = label_edge(c, lib, wpage_fields, labels.get(cid))
        rec = (v.get("receipts") or [None])[-1] if not inferred else None
        by = by_
        edges[cid] = {"writer": c["writer"], "reader_view": c["reader_view"], "reader": c.get("reader"), "proj_fields": c.get("proj_fields") or [],
                      "sources": c.get("sources") or [], "class_id": k,
                      "verdict": own if not inferred else ("inferred:predicted_dep" if predicted else "inferred:signed"),
                      "inferred_from": by if inferred else None, "predicted": predicted, "cell": v.get("cell") if predicted else None,
                      "receipt": rec or ("deps/sign_log/%s.json" % by[0] if by else None), "patterns_version": lib["version"], **lab}
        if acct: edges[cid]["account_state"] = acct
    gcls = {}
    for k, c in classes.items():
        kvv = kv.get(k) or {}
        if kvv.get("verdict") not in ("signed", "predicted_dep"): continue
        mem = [m for m in c.get("members") or [] if m in edges]
        if not mem: continue
        by = kvv.get("by") or []
        rep = next((m for m in by if m in edges), next((m for m in mem if not edges[m].get("predicted")), mem[0]))
        order = {"deep": 0, "mid": 1, "shallow": 2, None: 3}
        depth = min((edges[m]["depth"] for m in mem), key=lambda d: order.get(d, 3))
        gcls[k] = {"depth": depth, "category": edges[rep]["category"], "pattern": edges[rep]["pattern"],
                   "dims": sorted({d for m in mem for d in edges[m]["dims"]}), "rep_edge": rep, "members": mem,
                   "writer": edges[rep]["writer"], "reader_view": edges[rep]["reader_view"], "reader": edges[rep]["reader"],
                   "proj_fields": edges[rep]["proj_fields"], "distance": edges[rep]["distance"], "receipt": edges[rep]["receipt"],
                   "setup": cands[rep].get("setup_steps") or [],
                   "predicted": kvv.get("verdict") == "predicted_dep", "verdict": kvv.get("verdict")}
        if all(edges[m].get("account_state") for m in mem):
            gcls[k]["account_state"] = edges[rep].get("account_state") or edges[mem[0]]["account_state"]
    npp = os.path.join(dd, "np_removed.jsonl")
    keep_lines = [r for r in load_jsonl(npp) if r.get("np") != "NP-06" and r.get("rule") != "ui_diff"]
    with open(npp, "w", encoding="utf-8") as f:
        for r in keep_lines + np06: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    G = {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "edges": edges, "classes": gcls, "np06_removed": len(np06),
         "ui_diff_removed": dict(collections.Counter(r["np"] for r in np06 if r.get("rule") == "ui_diff")),
         "account_state_classes": sorted(k for k, x in gcls.items() if x.get("account_state")),
         "write_incomplete": write_inc,
         "write_incomplete_classes": sorted({w["class_id"] for w in write_inc if w.get("class_id")} - set(gcls)),
         "read_fail": read_fail_l,
         "read_fail_classes": sorted({w["class_id"] for w in read_fail_l if w.get("class_id")} - set(gcls)),
         "read_gap": read_gap_l,
         "read_gap_classes": sorted({w["class_id"] for w in read_gap_l if w.get("class_id")} - set(gcls)),
         "_meta": {"patterns_version": lib["version"], "n_edges": len(edges), "n_classes_signed": len(gcls),
                   "unlabeled": sorted(e for e, x in edges.items() if x["category"] is None or not x["depth"]),
                   "new_pattern": sum(1 for x in edges.values() if x["new_pattern"]),
                   "by_category": dict(collections.Counter(str(x["category"]) for x in edges.values())),
                   "by_depth": dict(collections.Counter(str(x["depth"]) for x in edges.values())),
                   "predicted_edges": sum(1 for x in edges.values() if x.get("predicted")),
                   "predicted_classes": sum(1 for x in gcls.values() if x.get("predicted"))}}
    with open(os.path.join(dd, "dep_graph.json"), "w", encoding="utf-8") as f: json.dump(G, f, ensure_ascii=False, indent=1)
    return G


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default=".")
    a = ap.parse_args(argv)
    G = build(a.app)
    print("graph: %s" % json.dumps(G["_meta"], ensure_ascii=False)[:800])
    return 0


if __name__ == "__main__":
    sys.exit(main())
