#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, json, os, re, sys, time

import units as U

VERSION = "datamodel/0.1"
VERBS = {"add", "create", "new", "insert", "delete", "remove", "rename", "archive", "unarchive", "restore", "set", "edit", "update", "move", "duplicate",
         "check", "uncheck", "done", "undone", "complete", "reopen", "choose", "assign", "unassign", "save", "apply", "clear", "reset", "toggle", "enable",
         "disable", "pin", "unpin", "star", "unstar", "sort", "filter", "group", "import", "export", "join", "leave", "attach", "detach", "link", "unlink",
         "convert", "merge", "split", "open", "close", "show", "hide", "start", "stop", "pause", "resume", "end", "select", "drag", "drop", "copy", "paste",
         "type", "click", "ctrl", "ui", "button", "menu", "the", "a", "to", "of", "on", "in", "from", "all", "names", "name", "value", "values", "mode",
         "organize", "view", "item", "items"}
NAV_RE = re.compile(r"(^|_)(open|close|hover|show|hide|nav|goto|back|forward|scroll|zoom|focus_window|read|get|probe|snapshot|wait|reload|refresh)(_|$)", re.I)
STOP_FIELD = {"str", "page", "titles", "title", "text", "rows", "row", "labels", "label", "list", "value", "values", "current", "count", "ids"}


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip(): out.append(json.loads(line))
    return out


def sing(w):
    if w.endswith("ies") and len(w) > 4: return w[:-3] + "y"
    if w.endswith("s") and not w.endswith(("ss", "us", "is", "ics")) and len(w) > 3: return w[:-1]
    return w


def words(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))
    return [sing(w) for w in re.findall(r"[a-z][a-z0-9]+", s.lower())]


def op_nouns(op):
    ws = [w for w in words(op) if w not in VERBS]
    return ws


def seed_entities(app, ops, views):
    """→ {eid: {name, kind, evidence, conf, src}}"""
    ent = collections.OrderedDict()
    def add(eid, ev):
        e = ent.setdefault(eid, {"name": eid, "kind": "record", "parent": None, "evidence": [], "conf": "中", "src": "auto"})
        if ev not in e["evidence"] and len(e["evidence"]) < 6: e["evidence"].append(ev)
    for op in ops:
        ns = op_nouns(op)
        if not ns or NAV_RE.search(op): continue
        if len(ns) >= 2 and "_".join(ns[-2:]) in {"check_item", "time_entry"}: add("_".join(ns[-2:]), "op " + op)
        else: add(ns[-1], "op " + op)
    fam = collections.Counter()
    for v in (views or {}).values():
        for f in v.get("proj_fields") or []:
            ws = [w for w in words(f) if w not in STOP_FIELD]
            if ws: fam[ws[0]] += 1
    for w, n in fam.items():
        if n >= 2 and w not in VERBS: add(w, "字段族 %s_*(%d)" % (w, n))
    for e in ent.values(): e["conf"] = "高" if len(e["evidence"]) >= 2 else "中"
    return dict(ent)


def attach_writer(writer, ents):
    pg, cell = U.parse_key(writer); op, idv, _ = U.parse_cell(cell)
    if NAV_RE.search(op or ""): return None
    ws = op_nouns(op) + [w for w in words(idv or "") if w not in VERBS]
    joined = "_".join(ws)
    best = None
    for eid in sorted(ents, key=lambda e: -len(e)):
        parts = eid.split("_")
        if eid in joined or all(p in ws for p in parts):
            best = eid; break
    return best


def app_ops(app):
    o = _load(os.path.join(app, "mech", "ops.json"), {})
    ops = set(o.keys()) if isinstance(o, dict) else set(o or [])
    return sorted(ops | set(((_load(os.path.join(app, "fields.json"), {}) or {}).get("op_controls") or {}).keys()))


def attach_by_roots(roots, ents, skip=()):
    cnt = collections.Counter()
    for r in sorted(set(roots or ()) - set(skip or ())):
        ws = [w for w in words(r) if w not in STOP_FIELD]
        for eid in ents:
            if all(p in ws for p in eid.split("_")): cnt[eid] += 1
    return sorted(cnt.items(), key=lambda x: (-x[1], -len(x[0]), x[0]))[0][0] if cnt else None


def writer_roots(app):
    try:
        import scale as SC
        return SC.writer_roots(app)
    except Exception:
        return {}


def entity_of_writer(app, cands=None, roots=None, rules=None):
    dm = _load(os.path.join(app, "deps", "datamodel.json"), {}) or {}
    ents = dm.get("entities") or seed_entities(app, app_ops(app), (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {})
    out = {}
    for w, e in (dm.get("writers") or {}).items():
        if e.get("src") == "agent" and e.get("final"):
            out[w] = e["final"][0]
            if rules is not None: rules[w] = "agent"
    cs = cands if cands is not None else _jsonl(os.path.join(app, "deps", "candidates.jsonl"))
    W = sorted({c.get("writer") for c in cs if c.get("writer")})
    roots = {} if roots is False else (roots if roots is not None else writer_roots(app))
    try:
        import scale as SC
        ub = SC.ubiquitous_roots(roots, W, SC.config(app)["attr_ubiquitous"])
    except Exception:
        ub = set()
    for w in W:
        if w in out: continue
        eid = attach_writer(w, ents); rule = "lex"
        if not eid:
            pg, cell = U.parse_key(w); op = U.cell_op(cell)
            if not NAV_RE.search(op or ""): eid = attach_by_roots(roots.get(w), ents, ub); rule = "roots"
        if eid:
            out[w] = eid
            if rules is not None: rules[w] = rule
    return out


def build(app, write=True):
    dd = os.path.join(app, "deps")
    prev = _load(os.path.join(dd, "datamodel.json"), {}) or {}
    cands = {c["cid"]: c for c in _jsonl(os.path.join(dd, "candidates.jsonl"))}
    capped = _jsonl(os.path.join(dd, "cap_skipped.jsonl"))
    V = _load(os.path.join(dd, "verdicts.json"), {}) or {}
    vc, kv = V.get("candidates") or {}, V.get("classes") or {}
    classes = {k: v for k, v in (_load(os.path.join(dd, "classes.json"), {}) or {}).items() if not k.startswith("_")}
    views = (_load(os.path.join(dd, "read_views.json"), {}) or {}).get("views") or {}
    ops = app_ops(app)
    ents = seed_entities(app, ops, views)
    for k, e in (prev.get("entities") or {}).items():
        if e.get("src") == "agent": ents[k] = e
    import candidates as CA
    data_ops = [op for op in ops if CA.DATA_WRITE_RE.search(op) and not CA.NOT_WRITE_RE.search(op)]
    cand_writers = sorted({c["writer"] for c in cands.values()})
    writers = {}
    rts = writer_roots(app)
    try:
        import scale as SC
        ub = SC.ubiquitous_roots(rts, cand_writers, SC.config(app)["attr_ubiquitous"])
    except Exception:
        ub = set()
    for w in cand_writers:
        eid = attach_writer(w, ents); rule = "lex"
        if not eid and not NAV_RE.search(U.cell_op(U.parse_key(w)[1]) or ""): eid = attach_by_roots(rts.get(w), ents, ub); rule = "roots"
        writers[w] = {"auto": [eid] if eid else [], "auto_rules": [rule] if eid else [], "final": [eid] if eid else [], "src": "auto", "in_candidates": True}
    cand_ops = {U.cell_op(U.parse_key(w)[1]) for w in cand_writers}
    for op in data_ops:
        if op in cand_ops: continue
        eid = attach_writer("*::" + op, ents)
        writers["op:" + op] = {"auto": [eid] if eid else [], "auto_rules": ["lex"] if eid else [], "final": [eid] if eid else [], "src": "auto", "in_candidates": False}
    for w, e in (prev.get("writers") or {}).items():
        if e.get("src") == "agent": writers[w] = e
    readers = {}
    for vid, v in sorted(views.items()):
        fs = list(v.get("proj_fields") or [])
        fw = {w for f in fs for w in words(f)}
        reads = sorted(e for e in ents if all(p in fw for p in e.split("_")))
        readers[vid] = {"name": vid, "fields": fs, "roots": fs, "pat": None, "reads": reads, "reads_src": {e: "auto" for e in reads}, "evidence": v.get("src")}
    for r, e in (prev.get("readers") or {}).items():
        if r in readers and e.get("reads_src") and any(x == "agent" for x in e["reads_src"].values()):
            readers[r]["reads"] = e["reads"]; readers[r]["reads_src"] = e["reads_src"]
    ent_of = {w: (e.get("final") or [None])[0] for w, e in writers.items()}
    cells = collections.defaultdict(lambda: {"st": None, "edges_S": [], "edges_N": [], "edges_P": [], "missing_writers": []})
    ent_has_cand = collections.Counter()
    for c in cands.values():
        eid = ent_of.get(c["writer"])
        if not eid: continue
        ent_has_cand[eid] += 1
        v = (vc.get(c["cid"]) or {}).get("verdict") or "unsigned"
        key = "%s|%s" % (eid, c["reader_view"])
        if v in ("dep", "precondition", "inferred:signed"): cells[key]["edges_S"].append(c["cid"])
        elif v in ("no_dep", "random", "inferred:no_dep"): cells[key]["edges_N"].append(c["cid"])
        else: cells[key]["edges_P"].append(c["cid"])
    for w, e in writers.items():
        if not e.get("in_candidates") and (e.get("final") or [None])[0]:
            for rid, r in readers.items():
                if e["final"][0] in r["reads"]: cells["%s|%s" % (e["final"][0], rid)]["missing_writers"].append(w)
    matrix = {}
    for eid in ents:
        for rid, r in readers.items():
            key = "%s|%s" % (eid, rid); c = cells.get(key)
            if eid not in r["reads"] and not (c and (c["edges_S"] or c["edges_N"] or c["edges_P"])): continue
            if c and c["edges_S"]: st = "S"
            elif c and c["edges_P"]: st = "P"
            elif c and c["edges_N"]: st = "N"
            elif ent_has_cand[eid]: st = "X"
            else: st = "W"
            if c and c["missing_writers"] and st != "W": st += "*"
            matrix[key] = {"st": st, **({k: v for k, v in (c or {}).items() if k != "st" and v} if c else {})}
    ent_data_ops = collections.defaultdict(list)
    for w, e in writers.items():
        if w.startswith("op:") and (e.get("final") or [None])[0]: ent_data_ops[e["final"][0]].append(w)
    no_cand = sorted(e for e in ent_data_ops if not ent_has_cand[e])
    seen_fields = set()
    pd = os.path.join(app, "exploration", "probe_log")
    if os.path.isdir(pd):
        for fn in sorted(os.listdir(pd))[:3000]:
            r = _load(os.path.join(pd, fn), {}) or {}
            for s in (r.get("s1"), r.get("s2")):
                if isinstance(s, dict): seen_fields |= {k for k in s if not str(k).startswith("_")}
    projected = {f for v in views.values() for f in v.get("proj_fields") or []}
    not_proj = sorted(seen_fields - projected)
    kept_views = {c["reader_view"] for c in cands.values()}
    cap_all = sorted({c.get("reader_view") for c in capped} - kept_views)
    cls_of = {m: k for k, v in classes.items() for m in v.get("members") or []}
    mixed = []
    for k, v in classes.items():
        es = {ent_of.get((cands.get(m) or {}).get("writer")) for m in v.get("members") or []} - {None}
        if len(es) > 1: mixed.append(k)
    inferred_cross = 0
    for cid, v in vc.items():
        if str(v.get("verdict") or "").startswith("inferred"):
            k = cls_of.get(cid); by = (kv.get(k) or {}).get("by") or []
            e1 = ent_of.get((cands.get(cid) or {}).get("writer")); e2 = {ent_of.get((cands.get(b) or {}).get("writer")) for b in by} - {None}
            if e1 and e2 and e1 not in e2: inferred_cross += 1
    gaps = []
    prev_g = {(g.get("entity"), g.get("reader")): g for g in prev.get("gaps") or []}
    for key, m in sorted(matrix.items()):
        if m["st"].rstrip("*") in ("W", "X") or m["st"].endswith("*"):
            eid, rid = key.split("|", 1)
            g = prev_g.get((eid, rid)) or {"verdict": "待判", "why": "", "pattern": None, "probe": None}
            gaps.append({"entity": eid, "reader": rid, "status": m["st"], "verdict": g.get("verdict", "待判"), "why": g.get("why", ""),
                         "pattern": g.get("pattern"), "probe": g.get("probe"), "missing_writers": m.get("missing_writers", [])[:10]})
    pc = _load(os.path.join(dd, "patterns_check.json"), {}) or {}
    n_probe_dm = sum(1 for g in gaps if g.get("probe"))
    ncand = max(1, len(cands))
    res = {"version": VERSION, "app": os.path.abspath(app), "entities": ents, "readers": readers, "writers": writers, "matrix": matrix, "gaps": gaps,
           "soft_checks": {"entity_no_candidate_writer": no_cand, "reader_not_projected": not_proj[:200], "cap_removed_all_of_reader": cap_all,
                           "class_mixed_entity": sorted(mixed)},
           "_meta": {"cells_total": len(matrix), "by_status": dict(collections.Counter(m["st"] for m in matrix.values())),
                     "gaps_by_status_verdict": dict(collections.Counter("%s:%s" % (g["status"], g["verdict"]) for g in gaps)),
                     "inferred_cross_entity": inferred_cross, "n_entities": len(ents), "n_writers": len(writers),
                     "n_data_ops_not_in_candidates": sum(1 for w in writers if w.startswith("op:")),
                     "probe_budget": {"pattern_probes": (pc.get("_meta") or {}).get("probes", 0), "datamodel_probes": n_probe_dm,
                                      "share_of_candidates": round(((pc.get("_meta") or {}).get("probes", 0) + n_probe_dm) / ncand, 4), "limit": 0.10},
                     "patterns_version": "1.0", "ts": time.strftime("%Y-%m-%d %H:%M:%S")}}
    if write:
        os.makedirs(dd, exist_ok=True)
        with open(os.path.join(dd, "datamodel.json"), "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="数据模型图(软检查)"); ap.add_argument("--app", default=".")
    a = ap.parse_args(argv)
    r = build(a.app)
    sc = r["soft_checks"]
    print("datamodel: 实体 %d、写端 %d(驱动数据写 op 未进候选 %d)、格子 %s;软检查:实体无候选写端 %d、字段未投影 %d、封顶剔光读者 %d、等价类跨实体 %d(推断签收跨实体 %d)" % (
        r["_meta"]["n_entities"], r["_meta"]["n_writers"], r["_meta"]["n_data_ops_not_in_candidates"], r["_meta"]["by_status"],
        len(sc["entity_no_candidate_writer"]), len(sc["reader_not_projected"]), len(sc["cap_removed_all_of_reader"]), len(sc["class_mixed_entity"]),
        r["_meta"]["inferred_cross_entity"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
