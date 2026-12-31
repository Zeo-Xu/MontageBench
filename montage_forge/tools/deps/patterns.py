#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps", "explore")) if _p not in _mf_sys.path]
import argparse, collections, json, os, re, sys, time

import units as U
import graph as GR
import candidates as CA

VERSION = "deps_patterns/1.0 "
MAX_PROBES = 2


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def vocab(app):
    C = _load(os.path.join(app, "exploration", "cells_a3.json"), {}) or {}
    labels = " ".join(str(c[1]).split("|", 1)[-1] for c in C.get("cells") or [])
    pages = " ".join(sorted({str(c[0]) for c in C.get("cells") or []}))
    V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
    pages += " " + " ".join(V)
    fields = " ".join(sorted({f for v in V.values() for f in v.get("proj_fields") or []}))
    rw = _load(os.path.join(app, "exploration", "rw_log.json"), {}) or {}
    keys = " ".join(sorted({str(k[1]) for c in rw.get("ctrls") or [] for k in (c.get("W") or []) + (c.get("R") or [])}))
    docs = ""
    dp = os.path.join(app, "exploration", "docs.txt")
    if os.path.exists(dp):
        with open(dp, encoding="utf-8", errors="ignore") as f: docs = f.read()[:2_000_000]
    w = lambda s: " " + GR.split_words(s) + " "
    return {"controls": w(labels), "pages": w(pages), "storage_keys": w(fields + " " + keys), "doc_keywords": w(docs) if docs else ""}


def signal_hits(p, voc):
    hits = []
    for k in ("controls", "pages", "storage_keys", "doc_keywords"):
        if not voc.get(k): continue
        for t in re.split(r"[、,,;/;()()]+|\s或\s", str((p["signals"] or {}).get(k) or "")):
            t = GR.split_words(t).strip(" *[]+.'\"")
            if len(t) >= 3 and not re.fullmatch(r"[\W\d_]+", t) and (" " + t + " ") in voc[k]: hits.append("%s:%s" % (k, t))
    return sorted(set(hits))


def _tokens(p, key):
    return [GR.split_words(t).strip(" *[]+.'\"") for t in re.split(r"[、,,;/;()()]+", str((p["signals"] or {}).get(key) or "")) if len(t.strip()) >= 3]


def sm_probe_pattern(c):
    if c.get("statemodel_tier") != "probe": return None
    return ((c.get("evidence") or {}).get("statemodel") or {}).get("pattern") or None


def plan(app):
    lib = GR.load_patterns(); voc = vocab(app); dd = os.path.join(app, "deps")
    cands = GR.load_jsonl(os.path.join(dd, "candidates.jsonl"))
    G = _load(os.path.join(dd, "dep_graph.json"), {}) or {}
    found = {e.get("pattern") for e in (G.get("edges") or {}).values()}
    cv = (_load(os.path.join(dd, "verdicts.json"), {}) or {}).get("candidates") or {}
    V = (_load(os.path.join(dd, "read_views.json"), {}) or {}).get("views") or {}
    W = CA.writers(app)
    added = []; planned = {}
    for p in lib["patterns"]:
        if p["id"] in found or not signal_hits(p, voc): continue
        mine = [c for c in cands if any(s == "pattern:" + p["id"] for s in c.get("sources") or []) or sm_probe_pattern(c) == p["id"]]
        if len(mine) >= MAX_PROBES: planned[p["id"]] = [c["cid"] for c in mine]; continue
        hit = [c for c in cands if c not in mine and GR.match_pattern(c, {"patterns": [p]})[0] is not None and (cv.get(c["cid"]) or {}).get("verdict") not in GR.POS]
        pick = mine + hit[:MAX_PROBES - len(mine)]
        if len(pick) < MAX_PROBES:
            ct = _tokens(p, "controls"); pt = _tokens(p, "pages")
            ws = [w for w in W if any(t and t in GR.split_words(w) for t in ct)][:MAX_PROBES]
            for w in ws:
                if len(pick) >= MAX_PROBES: break
                wp = W[w]["page"]
                vs = [vid for vid in V if any(t and t in GR.split_words(vid) for t in pt)] or [vid for vid in V if vid == wp + "@reload"]
                for vid in vs[:1]:
                    v = V[vid]; cid = CA.cid_of(w, vid, v.get("reader"))
                    if any(c["cid"] == cid for c in cands + added): continue
                    e = {"cid": cid, "writer": w, "reader_view": vid, "reader": v.get("reader"), "proj_fields": list(v.get("proj_fields") or []),
                         "distance": CA.distance(wp, v), "sources": ["pattern:" + p["id"]], "evidence": {"pattern": p["id"]},
                         "setup_steps": W[w].get("setup") or [], "write_steps": W[w].get("act") or [],
                         "read_steps": [] if (v.get("page") == wp and v.get("kind") == "view") else list(v.get("read_steps") or [])}
                    added.append(e); pick.append(e)
        planned[p["id"]] = [c["cid"] for c in pick]
    if added:
        with open(os.path.join(dd, "candidates.jsonl"), "a", encoding="utf-8") as f:
            for e in added: f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(dd, "patterns_plan.json"), "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "planned": planned, "added": [e["cid"] for e in added]}, f, ensure_ascii=False, indent=1)
    return planned, added


def check(app, write=True):
    lib = GR.load_patterns(); voc = vocab(app); dd = os.path.join(app, "deps")
    G = _load(os.path.join(dd, "dep_graph.json"), {}) or {}
    edges = G.get("edges") or {}
    found = collections.defaultdict(list)
    for eid, e in edges.items():
        if e.get("pattern"): found[e["pattern"]].append(eid)
    cv = (_load(os.path.join(dd, "verdicts.json"), {}) or {}).get("candidates") or {}
    planned = ((_load(os.path.join(dd, "patterns_plan.json"), {}) or {}).get("planned")) or {}
    out = {}; n_probes = 0
    for p in lib["patterns"]:
        hits = signal_hits(p, voc)
        probes = planned.get(p["id"]) or []
        n_probes += len(probes)
        if not hits: st = "not_applicable"
        elif found.get(p["id"]): st = "confirmed"
        elif probes and all((cv.get(c) or {}).get("verdict") in ("no_dep", "random") for c in probes): st = "checked_none"
        elif p["id"] in planned and not probes: st = "checked_none"
        else: st = "pending"
        out[p["id"]] = {"name": p["name"], "signal": bool(hits), "signal_hits": hits[:8], "found": len(found.get(p["id"]) or []),
                        "status": st, "probes": probes[:MAX_PROBES], "over_budget": len(probes) > MAX_PROBES,
                        "note": "no_probe_possible" if (st == "checked_none" and not probes) else None}
    only = [eid for eid, e in edges.items() if e.get("sources") and all(str(s).startswith("pattern:") for s in e["sources"])]
    ncand = len(GR.load_jsonl(os.path.join(dd, "candidates.jsonl")))
    meta = {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "patterns_version": lib["version"], "probes": n_probes,
            "only_by_patterns": len(only), "only_by_patterns_rate": round(len(only) / len(edges), 4) if edges else 0.0,
            "probe_share": round(n_probes / ncand, 4) if ncand else 0.0,
            "by_status": dict(collections.Counter(v["status"] for v in out.values()))}
    res = dict(out); res["_meta"] = meta
    if write:
        with open(os.path.join(dd, "patterns_check.json"), "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=("plan", "check")); ap.add_argument("--app", default=".")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        planned, added = plan(a.app)
        print("patterns plan: %d 个模式待查漏,新建定向探针候选 %d 条(重跑 montage-forge deps classes → sign → graph → patterns check)" % (len(planned), len(added))); return 0
    r = check(a.app)
    print("patterns check: %s" % json.dumps(r["_meta"], ensure_ascii=False))
    return 3 if r["_meta"]["by_status"].get("pending") else 0


if __name__ == "__main__":
    sys.exit(main())
