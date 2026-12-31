#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, json, os, statistics, sys, time

import units as U

VERSION = "deps_scale/1.0"
DEFAULTS = {
    "family_jaccard": 0.8,
    "attr_ubiquitous": 0.4,
    "shallow_sample": 2,
    "entity_filter": True,
    "reload_dedup": False,
    "reload_spot_every": 10,
    "shallow_match": "writer",
    "max_hours": 2.0,
    "trip_sec": 45.0,
    "runs_per_cand": 2.6,
    "vms": 1,
    "health_attach_min": 0.5,
    "health_ratio_max": 0.8,
    "health_min_classes": 30,
}
NO_MERGE_FORMS = {"saas"}
DONE = ("signed", "no_dep", "waived", "absent", "shallow_sampled")
POS = ("dep", "precondition")
NEG = ("no_dep", "random")


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try: out.append(json.loads(line))
                    except Exception: pass
    return out


def tier(app): return _load(os.path.join(app, "tier_config.json"), {}) or {}


PROTECTED = ("max_hours", "health_attach_min", "health_ratio_max", "health_min_classes", "reload_dedup")


def config(app=None, override=None):
    c = dict(DEFAULTS)
    if app:
        c.update({k: v for k, v in (((tier(app).get("deps_cfg") or {}).get("scale")) or {}).items() if k not in PROTECTED})
        try:
            import gate_approvals as GA
            if GA.decision_ok(GA.load(app).get("reload_dedup"))[0]: c["reload_dedup"] = True
        except Exception: pass
    c.update(override or {})
    return c


def app_form(app):
    tc = tier(app); f = tc.get("form") or tc.get("app_form")
    return str(f).lower() if f else None


def deps_scope(app, form=None):
    try:
        import forms
        return forms.params(app, form).get("deps_scope", "full")
    except Exception:
        return "tool_hub" if (form or app_form(app)) == "tool_hub" else "full"


def jaccard(a, b):
    a, b = set(a or ()), set(b or ())
    return len(a & b) / max(1, len(a | b))


def reader_families(views, thr=0.8, override=None):
    fam_of, meta = {}, {}
    if override is False:
        for vid, v in sorted((views or {}).items()):
            fid = "RF:%s" % vid; fam_of[vid] = fid
            meta[fid] = {"views": [vid], "kind": v.get("kind") or "view", "src": "off", "rule": "reader_families=false", "min_jaccard": 1.0, "shared_fields": []}
        return fam_of, meta
    for name, vids in sorted((override or {}).items()):
        vs = [x for x in vids if x in (views or {})]
        if not vs: continue
        fid = "RF:%s" % name
        for x in vs: fam_of[x] = fid
        meta[fid] = {"views": sorted(vs), "kind": (views[vs[0]].get("kind") or "view"), "src": "agent", "rule": "tier_config.deps_cfg.reader_families",
                     "min_jaccard": round(min([jaccard(views[a].get("proj_fields"), views[b].get("proj_fields")) for a in vs for b in vs] or [1.0]), 3),
                     "shared_fields": sorted(set.intersection(*[set(views[x].get("proj_fields") or []) for x in vs]))[:20]}
    clusters = collections.defaultdict(list)          # kind → [[vid…]]
    for vid in sorted(views or {}):
        if vid in fam_of: continue
        v = views[vid]; kind = v.get("kind") or "view"; pf = v.get("proj_fields") or []
        best, bs = None, -1.0
        for cl in clusters[kind]:
            s = min(jaccard(pf, views[m].get("proj_fields")) for m in cl)
            if s >= thr and s > bs: best, bs = cl, s
        if best is None: clusters[kind].append([vid])
        else: best.append(vid)
    for kind, cls in clusters.items():
        for cl in cls:
            cl = sorted(cl)
            fid = "RF:%s:%s%s" % (kind, cl[0], "+%d" % (len(cl) - 1) if len(cl) > 1 else "")
            for x in cl: fam_of[x] = fid
            mj = min([jaccard(views[a].get("proj_fields"), views[b].get("proj_fields")) for a in cl for b in cl] or [1.0])
            meta[fid] = {"views": cl, "kind": kind, "src": "auto", "rule": "kind 相同 + 投影字段 Jaccard ≥ %.2f(完全连接)" % thr, "min_jaccard": round(mj, 3),
                         "shared_fields": sorted(set.intersection(*[set(views[x].get("proj_fields") or []) for x in cl]))[:20]}
    return fam_of, meta


def families_of_app(app, views=None, cfg=None):
    cfg = cfg or config(app)
    views = views if views is not None else ((_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {})
    ov = (tier(app).get("deps_cfg") or {}).get("reader_families")
    return reader_families(views, float(cfg["family_jaccard"]), ov if (ov is False or isinstance(ov, dict)) else None)


def writer_roots(app):
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    out = collections.defaultdict(set)
    for v in C.values():
        if v.get("conclusion") != "effect": continue
        for uk in v.get("units") or []: out[uk] |= {str(f).split("/")[0].split(".")[0] for f in v.get("effect_fields") or []}
    return out


def ubiquitous_roots(roots_by_writer, writers, share=0.4):
    ws = [w for w in writers if roots_by_writer.get(w)]
    if len(ws) < 5: return set()
    n = collections.Counter(r for w in ws for r in roots_by_writer[w])
    return {r for r, k in n.items() if k > share * len(ws)}


def entity_attrs(ent, roots):
    if not ent: return sorted(roots or ())
    import datamodel as DM
    parts = ent.split("_")
    return sorted(r for r in roots or () if all(p in DM.words(r) for p in parts))


def writer_group(w, ent, attr):
    pg, cell = U.parse_key(w)
    e = ent or ("op:" + (U.cell_op(cell) or "?"))
    return "%s|%s" % (e, ",".join(sorted(attr or ())) or "-")


def annotate_writers(app, cands, ents=None, roots=None, cfg=None):
    cfg = cfg or config(app)
    W = sorted({c.get("writer") for c in cands if c.get("writer")})
    if ents is None:
        try:
            import datamodel as DM
            ents = DM.entity_of_writer(app, cands, roots=roots if roots is not None else writer_roots(app))
        except Exception:
            ents = {}
    roots = roots if roots is not None else writer_roots(app)
    ub = ubiquitous_roots(roots, W, float(cfg["attr_ubiquitous"]))
    pre = {}
    for c in cands:
        if c.get("writer") in pre: continue
        if "writer_entity" in c or "writer_attr" in c: pre[c["writer"]] = (c.get("writer_entity"), c.get("writer_attr"))
    out = {}
    for w in W:
        e, a = pre.get(w, (None, None))
        if e is None: e = ents.get(w)
        if a is None: a = entity_attrs(e, set(roots.get(w) or ()) - ub)
        out[w] = {"entity": e, "attr": list(a or []), "group": writer_group(w, e, a)}
    return out, sorted(ub)


_LIB = None


def _patterns():
    global _LIB
    if _LIB is None:
        import graph as G
        _LIB = G.load_patterns()
    return _LIB


def shallow_predict(c, labels=None, mode="relation"):
    if c.get("distance") != "same_page": return False
    if c.get("sm_group"): return False
    o = (labels or {}).get(c.get("cid")) or {}
    if o.get("category") or o.get("depth") or o.get("pattern"): return False
    import graph as G
    if mode == "full": e = dict(c)
    elif mode == "relation": e = dict(c, proj_fields=[])
    else: e = {"writer": c.get("writer"), "reader": c.get("reader"), "reader_view": "", "proj_fields": [], "evidence": {}}
    p, _ = G.match_pattern(e, _patterns())
    return p is None


def e3_key(c, entity_of=None):
    import classes as CL
    return CL.class_key(c, "op", entity_of)


def family_key(c, wann, fam_of):
    w = c.get("writer"); g = (wann.get(w) or {}).get("group") or writer_group(w, None, None)
    rop = U.cell_op(U.parse_key(c["reader"])[1]) if c.get("reader") else None
    k = [g, fam_of.get(c.get("reader_view"), "RF:?:" + str(c.get("reader_view"))), c.get("distance"), rop]
    if c.get("sm_group"): k.append("sm:" + str(c["sm_group"]))
    return k


def pick_review(order, cands):
    if len(order) < 2: return None
    r = cands.get(order[0]) or {}
    def score(x):
        c = cands.get(x) or {}
        return (0 if c.get("reader_view") != r.get("reader_view") and c.get("writer") != r.get("writer") else
                1 if c.get("reader_view") != r.get("reader_view") else 2 if c.get("writer") != r.get("writer") else 3)
    return sorted(order[1:], key=lambda x: (score(x), order.index(x)))[0]


EVIDENCE_SOURCES = ("footprint", "trace", "driver_op", "refresh", "page_of_shared")


def combo_only(c):
    ss = [str(x) for x in c.get("sources") or []]
    return bool(ss) and all(x == "combo" for x in ss)


def family_reads_entity(app, fam_meta, views):
    dm = (_load(os.path.join(app, "deps", "datamodel.json"), {}) or {}).get("readers") or {}
    import datamodel as DM
    out = {}
    for fid, m in fam_meta.items():
        ws = set()
        for vid in m.get("views") or []:
            for f in (views.get(vid) or {}).get("proj_fields") or []: ws.add(tuple(DM.words(f)))
        reads = set()
        for vid in m.get("views") or []: reads |= set((dm.get(vid) or {}).get("reads") or [])
        out[fid] = (ws, reads)
    return out


def projects_entity(fam_words, ent):
    ws, reads = fam_words
    if ent in reads: return True
    parts = ent.split("_")
    return any(all(p in fw for p in parts) for fw in ws)


def entity_irrelevant(app, cands, wann, fam_of, fam_meta, views, prior, pinned):
    fw = family_reads_entity(app, fam_meta, views)
    cls_ = {}
    for c in cands:
        w = c.get("writer"); e = (wann.get(w) or {}).get("entity")
        if not e or not combo_only(c): continue
        f = fam_of.get(c.get("reader_view"))
        if f is None or projects_entity(fw.get(f, (set(), set())), e): continue
        cls_[c["cid"]] = (wann[w]["group"], f, e)
    def dv(x): return str((prior.get(x) or {}).get("verdict") or "")
    by_g = collections.defaultdict(list)
    for x, (g, f, e) in cls_.items(): by_g[g].append(x)
    expanded = sorted(g for g, xs in by_g.items() if any(dv(x) in POS for x in xs))
    import classes as CL
    cmap = {c["cid"]: c for c in cands}
    drop, spot = {}, {}
    for g, xs in by_g.items():
        if g in expanded: continue
        signed = [x for x in xs if dv(x) in NEG]
        if signed: spot[g] = {"cid": sorted(signed)[0], "src": "already_signed"}
        else:
            free = sorted((x for x in xs if x not in pinned), key=lambda x: CL.strength(cmap[x]))
            if free: spot[g] = {"cid": free[0], "src": "sample"}
        for x in xs:
            if x in pinned or x == (spot.get(g) or {}).get("cid"): continue
            drop[x] = g
    kept = [c for c in cands if c["cid"] not in drop]
    recs = [{"cid": x, "writer": cmap[x]["writer"], "reader_view": cmap[x]["reader_view"], "group": g, "family": cls_[x][1], "entity": cls_[x][2],
             "spot_check": (spot.get(g) or {}).get("cid"), "why": "只来自 combo,读者族不投影实体 %s 的字段" % cls_[x][2]} for x, g in sorted(drop.items())]
    st = {"classified": len(cls_), "classified_signed": sum(1 for x in cls_ if dv(x) in POS + NEG + ("absent",)),
          "classified_dep": sum(1 for x in cls_ if dv(x) in POS), "dropped": len(drop),
          "kept_pinned": sum(1 for x in cls_ if x in pinned), "spot_checks": spot, "groups": len(by_g), "groups_expanded": expanded}
    return kept, recs, st


REFRESH = ("reload", "restart")

RELOAD_DEDUP_FILE = os.path.join("deps", "reload_dedup.jsonl")
RELOAD_DEDUP_SCHEMA = [
    ("cid", True, "被剔掉的候选 id"),
    ("group", True, "写端组键(scale.writer_group:\"实体|属性\",挂不上实体用 op:<op>)"),
    ("kept", True, "该写端组**保留下来**的候选 id 列表(可为空列表)"),
    ("spot_check", True, "该组抽检照签的候选 id;没抽到就写 null(键必须在)"),
    ("writer", False, "写端单位键 <页>::<格>"),
    ("reader_view", False, "被剔候选的读端视图"),
    ("family", False, "被剔候选所属刷新族"),
    ("kept_family", False, "保留下来的刷新族"),
    ("why", False, "一句话原因"),
]
RELOAD_DEDUP_REQUIRED = tuple(k for k, req, _ in RELOAD_DEDUP_SCHEMA if req)


def reload_dedup_schema_text():
    return "deps/reload_dedup.jsonl 每行一个 JSON,字段:" + ";".join(
        "%s%s = %s" % (k, "(必需)" if req else "(可选)", d) for k, req, d in RELOAD_DEDUP_SCHEMA)


def jsonl_require(rows, cols, where):
    out = []
    for i, r in enumerate(rows or []):
        if not isinstance(r, dict): out.append("%s 第 %d 行不是 JSON 对象" % (where, i + 1)); continue
        miss = [c for c in cols if r.get(c) in (None, "")]
        if miss: out.append("%s 第 %d 行缺 %s(cid=%s)" % (where, i + 1, "/".join(miss), r.get("cid")))
    return out


def reload_dedup_normalize(rows):
    out, probs = [], []
    for i, r in enumerate(rows or []):
        if not isinstance(r, dict): probs.append("第 %d 行不是 JSON 对象" % (i + 1)); continue
        x = dict(r)
        if x.get("group") in (None, ""):
            if x.get("writer"): x["group"] = str(x["writer"]); x.setdefault("_inferred", []).append("group←writer")
            else: probs.append("第 %d 行缺 group,且没有 writer 可推(cid=%s)" % (i + 1, x.get("cid")))
        k = x.get("kept", x.get("kept_cids", x.get("kept_cid")))
        if k is None: k = []
        x["kept"] = [k] if isinstance(k, str) else list(k)
        if "spot_check" not in x: x["spot_check"] = None; x.setdefault("_inferred", []).append("spot_check←null")
        if x.get("cid") in (None, ""): probs.append("第 %d 行缺 cid" % (i + 1))
        out.append(x)
    return out, probs


def reload_dedup_load(app):
    p = os.path.join(app, RELOAD_DEDUP_FILE)
    rows = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if not line.strip(): continue
                try: rows.append(json.loads(line))
                except Exception as e: return [], ["第 %d 行不是合法 JSON:%r" % (i + 1, e)]
    return reload_dedup_normalize(rows)


def reload_dedup_write(app, recs):
    recs, _ = reload_dedup_normalize(recs)
    cols = [k for k, _r, _d in RELOAD_DEDUP_SCHEMA]
    p = os.path.join(app, RELOAD_DEDUP_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps({k: r.get(k) for k in cols if k in r or k in RELOAD_DEDUP_REQUIRED}, ensure_ascii=False) + "\n")
    return len(recs)


def reload_dedup(app, cands, wann, fam_of, fam_meta, views, prior, pinned, every=10):
    import classes as CL
    fw = family_reads_entity(app, fam_meta, views)
    def dv(x): return str((prior.get(x) or {}).get("verdict") or "")
    by_g = collections.defaultdict(lambda: collections.defaultdict(list))
    for c in cands:
        if c.get("distance") not in REFRESH: continue
        a = wann.get(c.get("writer")) or {}
        by_g[a.get("group") or writer_group(c.get("writer"), None, None)][fam_of.get(c.get("reader_view"), "RF:?:" + str(c.get("reader_view")))].append(c)
    cmap = {c["cid"]: c for c in cands}
    drop, recs, expanded, incons, kept_fam = {}, [], [], [], {}
    for g in sorted(by_g):
        fams = by_g[g]
        signed = {f: {("pos" if dv(c["cid"]) in POS else "neg") for c in cs if dv(c["cid"]) in POS + NEG} for f, cs in fams.items()}
        pol = set().union(*signed.values()) if signed else set()
        if len([f for f, v in signed.items() if v]) >= 2 and len(pol) > 1:
            incons.append(g)
        if len(fams) <= 1: continue
        if g in incons: expanded.append(g); continue
        ent = None; attr = set()
        for cs in fams.values():
            a = wann.get(cs[0].get("writer")) or {}; ent = ent or a.get("entity"); attr |= set(a.get("attr") or [])
        def score(f):
            proj = projects_entity(fw.get(f, (set(), set())), ent) if ent else False
            known = any(dv(c["cid"]) in POS + NEG for c in fams[f])
            pf = set().union(*[set(c.get("proj_fields") or []) for c in fams[f]])
            return (0 if proj else 1, 0 if known else 1, -len(pf & attr), f)
        keep = sorted(fams, key=score)[0]; kept_fam[g] = keep
        for f, cs in fams.items():
            if f == keep: continue
            for c in cs:
                if c["cid"] in pinned: continue
                drop[c["cid"]] = (g, f)
    groups_dropped = sorted({g for g, f in drop.values()})
    spot = {}
    for i, g in enumerate(groups_dropped):
        if i % every: continue
        xs = sorted((x for x, (gg, f) in drop.items() if gg == g), key=lambda x: CL.strength(cmap[x]))
        if xs: spot[g] = {"cid": xs[0], "kept_family": kept_fam.get(g)}; drop.pop(xs[0])
    kept_cids = {g: sorted(c["cid"] for c in by_g[g][kept_fam[g]]) for g in kept_fam}
    for x, (g, f) in sorted(drop.items()):
        recs.append({"cid": x, "writer": cmap[x]["writer"], "reader_view": cmap[x]["reader_view"], "group": g, "family": f, "kept_family": kept_fam.get(g),
                     "kept": kept_cids.get(g, [])[:20], "spot_check": (spot.get(g) or {}).get("cid"),
                     "why": "同写端组只留 1 个刷新族(持久化是写端性质);留 %s" % kept_fam.get(g)})
    n_ref = sum(len(cs) for fams in by_g.values() for cs in fams.values())
    st = {"refresh_candidates": n_ref, "groups": len(by_g), "groups_multi_family": sum(1 for f in by_g.values() if len(f) > 1),
          "dropped": len(drop), "groups_dropped": len(groups_dropped), "spot_checks": spot, "every": every,
          "signed_inconsistent_groups": incons, "groups_expanded": expanded,
          "signed_refresh": sum(1 for fams in by_g.values() for cs in fams.values() for c in cs if dv(c["cid"]) in POS + NEG)}
    return [c for c in cands if c["cid"] not in drop], recs, st


def build_family_classes(app, cands, form=None, cfg=None, views=None, labels=None, prior=None, pinned=None):
    import classes as CL
    cfg = cfg or config(app)
    form = form or app_form(app)
    views = views if views is not None else ((_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {})
    labels = labels if labels is not None else (_load(os.path.join(app, "deps", "labels.json"), {}) or {})
    prior = prior or {}
    fam_of, fam_meta = families_of_app(app, views, cfg)
    wann, ub = annotate_writers(app, cands, cfg=cfg)
    ent_of = {w: a["entity"] for w, a in wann.items() if a.get("entity")}
    irr, irr_st = [], {"enabled": False}
    if cfg.get("entity_filter"):
        cands, irr, irr_st = entity_irrelevant(app, cands, wann, fam_of, fam_meta, views, prior, set(pinned or ()) | set(prior))
        irr_st["enabled"] = True
    rd, rd_st = [], {"enabled": False}
    if cfg.get("reload_dedup"):
        cands, rd, rd_st = reload_dedup(app, cands, wann, fam_of, fam_meta, views, prior, set(pinned or ()) | set(prior), int(cfg.get("reload_spot_every") or 10))
        rd_st["enabled"] = True
    spot_of = {v["cid"]: g for g, v in (irr_st.get("spot_checks") or {}).items()}
    spot_of.update({v["cid"]: "reload:" + g for g, v in (rd_st.get("spot_checks") or {}).items()})
    seen, groups, keys = set(), {}, {}
    for c in cands:
        cid = c.get("cid")
        if not cid or cid in seen: continue
        seen.add(cid)
        k = family_key(c, wann, fam_of); kk = json.dumps(k, ensure_ascii=False)
        groups.setdefault(kk, []).append(c); keys[kk] = k
    cmap = {c["cid"]: c for c in cands if c.get("cid")}
    def known(x): return str((prior.get(x) or {}).get("verdict") or "") in POS + NEG
    out = {}
    for i, kk in enumerate(sorted(groups, key=lambda x: json.dumps(keys[x], ensure_ascii=False, default=str)), 1):
        mem = sorted(groups[kk], key=CL.strength)
        order = [m["cid"] for m in mem]
        order = sorted(order, key=lambda x: (0 if known(x) else 1, order.index(x)))
        rv = pick_review(order, cmap)
        if rv: order = [order[0], rv] + [x for x in order[1:] if x != rv]
        subs = collections.defaultdict(list)
        for x in order: subs[json.dumps(e3_key(cmap[x], ent_of), ensure_ascii=False)].append(x)
        shallow = all(shallow_predict(cmap[x], labels, cfg["shallow_match"]) for x in order)
        out["EC%04d" % i] = {"key": keys[kk], "members": sorted(order), "rep": order[0], "order": order, "merge": True, "granularity": "family",
                             "mode": "rep_review" if len(order) > 1 else "single", "review": rv,
                             "family": keys[kk][1], "writer_group": keys[kk][0],
                             "writers": sorted({cmap[x]["writer"] for x in order}), "views": sorted({cmap[x]["reader_view"] for x in order}),
                             "subs": {s: v for s, v in sorted(subs.items())} if len(subs) > 1 else {},
                             "shallow": shallow}
        sp = sorted({spot_of[x] for x in order if x in spot_of})
        if sp: out["EC%04d" % i]["spot_check"] = sp
    n_s = max(1, int(cfg["shallow_sample"]))
    by_fam = collections.defaultdict(list)
    for k, v in out.items():
        if v["shallow"] and not v.get("spot_check"): by_fam[v["family"]].append(k)
    for fam, ks in by_fam.items():
        def pri(k):
            v = out[k]; has = sum(1 for x in v["order"] if known(x))
            return (-has, CL.strength(cmap[v["rep"]]), k)
        ks = sorted(ks, key=pri)
        picked, groups_seen = [], set()
        for k in ks:
            v = out[k]
            if any(known(x) for x in v["order"]): picked.append(k); groups_seen.add(v["writer_group"]); continue
            if len([p for p in picked]) >= n_s: continue
            if v["writer_group"] in groups_seen and len(ks) > n_s: continue
            picked.append(k); groups_seen.add(v["writer_group"])
        if len(picked) < min(n_s, len(ks)):
            for k in ks:
                if k not in picked and len(picked) < n_s: picked.append(k)
        for k in ks:
            v = out[k]
            if k in picked: v["shallow_role"] = "sample"; v["mode"] = "single"; v["review"] = None
            else: v["status"] = "shallow_sampled"; v["shallow_role"] = "sampled_out"
            v["shallow_samples"] = sorted(picked)
    meta = {"families": fam_meta, "family_of": fam_of, "writer_groups": {w: a for w, a in wann.items()}, "ubiquitous_roots": ub,
            "entity_irrelevant": irr, "entity_irrelevant_stats": irr_st, "reload_dedup": rd, "reload_dedup_stats": rd_st,
            "cfg": {k: cfg[k] for k in ("family_jaccard", "attr_ubiquitous", "shallow_sample", "shallow_match")}}
    return out, meta


def direct_verdicts(verdicts):
    out = {}
    for cid, v in ((verdicts or {}).get("candidates") or {}).items():
        x = str(v.get("verdict") or "")
        if x and not x.startswith("inferred") and x not in ("unsigned", "probe_error", "shallow_sampled"): out[cid] = v
    return out


def pinned_cids(verdicts):
    out = set(direct_verdicts(verdicts))
    for cid, v in ((verdicts or {}).get("candidates") or {}).items():
        if str(v.get("verdict") or "") in ("inferred:signed", "inferred:no_dep", "inferred:waived", "inferred:absent"): out.add(cid)
    return out


def decide(cls, prior, cands=None):
    import sign as SG
    S = SG.Signer(_NoRun(), key=None, out=None)
    S.cand = {k: dict(v) for k, v in prior.items()}
    S.offline = True
    try:
        return S.sign_class(list(cls.get("order") or []), cands or {}, cls)
    except _NeedSign:
        return None


class _NeedSign(Exception):
    pass


class _NoRun:
    def run(self, *a, **k): raise _NeedSign()
    def recheck_rules(self, c): return None
    def ctx(self, *a): pass
    def take_ws(self): return None
    def driver_cls(self): return type(self)
    def reveal(self, c): raise _NeedSign()


def carry(classes, verdicts, cands, old_classes=None):
    import classes as CL
    prior = direct_verdicts(verdicts)
    cmap = {c["cid"]: c for c in cands if c.get("cid")}
    old_kv = (verdicts or {}).get("classes") or {}
    old_c = (verdicts or {}).get("candidates") or {}
    old_of = {}
    for ok_, ov in (old_classes or {}).items():
        for m in ov.get("members") or []: old_of[m] = ok_
    for m, x in old_c.items():
        if m not in old_of and x.get("class_id"): old_of[m] = x["class_id"]
    concl = {k for k, v in old_kv.items() if v.get("verdict") in ("signed", "no_dep")}
    def pol(m):
        x = str((prior.get(m) or {}).get("verdict") or "")
        if x in POS: return 1
        if x in NEG: return 0
        ok_ = old_of.get(m)
        if ok_ in concl: return 1 if old_kv[ok_]["verdict"] == "signed" else 0
        return None
    ent_of = {}
    for c in cands:
        if c.get("writer_entity"): ent_of[c["writer"]] = c["writer_entity"]
    n_exp = 0
    for k, v in classes.items():
        if k.startswith("_"): continue
        order = list(v.get("order") or [])
        if any(old_of.get(m) in concl for m in order):
            part = collections.OrderedDict()
            for m in order:
                ok_ = old_of.get(m)
                sk = ("old:" + ok_) if ok_ in concl else json.dumps(CL.class_key(cmap[m], "op", ent_of), ensure_ascii=False)
                part.setdefault(sk, []).append(m)
            if len(part) > 1: v["subs"] = dict(part); v["subs_src"] = "carry:old_classes"
        ps = {pol(m) for m in order} - {None}
        if len(ps) > 1 and v.get("status") != "shallow_sampled" and len(v.get("subs") or {}) > 1:
            v["mode"] = "expanded"; v["expand_reason"] = "carry_conflict"; n_exp += 1
    cls_out, cand_out = {}, {}
    same = {}
    for ok_, ov in (old_classes or {}).items():
        if (old_kv.get(ok_) or {}).get("verdict") is not None: same[frozenset(ov.get("members") or [])] = ok_
    renamed = []
    for k, v in classes.items():
        if k.startswith("_"): continue
        ok_ = same.get(frozenset(v.get("members") or []))
        if ok_ and v.get("status") != "shallow_sampled":
            cls_out[k] = dict(old_kv[ok_], carried="same_members", from_class=ok_)
            if ok_ != k: renamed.append((ok_, k, old_kv[ok_].get("verdict")))
        elif v.get("status") == "shallow_sampled":
            cls_out[k] = {"verdict": "shallow_sampled", "by": [], "tried": [], "samples": v.get("shallow_samples") or []}
        else:
            r = decide(v, prior, cmap)
            if r is not None and r.get("verdict") not in ("pending",): cls_out[k] = dict(r, carried=True)
        res = cls_out.get(k)
        for m in v.get("members") or []:
            if m in prior: cand_out[m] = dict(prior[m], class_id=k); continue
            if res is None or res.get("verdict") == "shallow_sampled":
                ox = old_c.get(m) or {}
                if old_of.get(m) in concl and str(ox.get("verdict") or "").startswith("inferred"):
                    cand_out[m] = dict(ox, class_id=k, carried_from=old_of.get(m))
                continue
            vv = sub_verdict_of(res, m) or res.get("verdict")
            cand_out[m] = {"verdict": "inferred:" + vv, "runs": 0, "receipts": [], "class_id": k, "by": sub_by_of(res, m) or res.get("by") or []}
    rep = {"old_concluded": 0, "preserved": 0, "changed": [], "pending": 0, "new_classes": len([k for k in classes if not k.startswith("_")]),
           "new_concluded": sum(1 for x in cls_out.values() if x.get("verdict") != "pending"), "new_pending": 0, "expanded_at_carry": n_exp}
    def ispos(x): return str(x or "").split(":")[-1] in ("signed", "dep", "precondition")
    for ok_ in sorted(concl):
        ov = old_kv[ok_]
        rep["old_concluded"] += 1
        mem = [m for m in cmap if old_of.get(m) == ok_]
        want = ov["verdict"] == "signed"
        bad, pend = [], 0
        for m in mem:
            nv = cand_out.get(m) or {}
            if not nv or nv.get("carried_from"): pend += 1; continue
            if ispos(nv.get("verdict")) != want and m not in prior: bad.append((m, nv.get("verdict")))
        by_ok = all(ispos((cand_out.get(b) or {}).get("verdict")) for b in ov.get("by") or [] if b in cmap) if want else True
        if bad or not by_ok: rep["changed"].append({"old_class": ok_, "old": ov["verdict"], "members_changed": bad[:5], "by_ok": by_ok})
        elif pend: rep["pending"] += 1
        else: rep["preserved"] += 1
        if not mem: rep.setdefault("old_class_no_candidates", []).append(ok_)
    rep["new_pending"] = rep["new_classes"] - rep["new_concluded"]
    rep["same_members"] = sum(1 for v in cls_out.values() if v.get("carried") == "same_members")
    rep["renamed_waived"] = [x for x in renamed if x[2] == "waived"]
    old_w = {k for k, v in old_kv.items() if v.get("verdict") == "waived"}
    rep["waived_lost"] = sorted(old_w - {x[0] for x in renamed} - {v.get("from_class") for v in cls_out.values() if v.get("carried") == "same_members"})
    return {"candidates": cand_out, "classes": cls_out, "_meta": {"carried_by": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                                                "runs_total": ((verdicts or {}).get("_meta") or {}).get("runs_total", 0)}}, rep


def keep_ids(new, old):
    old_ids = {frozenset(v.get("members") or []): k for k, v in (old or {}).items() if not k.startswith("_")}
    if not old_ids: return new
    out, rest = {}, []
    for k in sorted(x for x in new if not x.startswith("_")):
        ok_ = old_ids.get(frozenset(new[k].get("members") or []))
        if ok_ and ok_ not in out: out[ok_] = new[k]
        else: rest.append(k)
    nxt = max([int(k[2:]) for k in list(old_ids.values()) + list(out) if k[2:].isdigit()] or [0]) + 1
    for k in rest:
        while "EC%04d" % nxt in out: nxt += 1
        out["EC%04d" % nxt] = new[k]; nxt += 1
    ren = {}
    for nk, v in out.items():
        for ok2 in [k for k in new if not k.startswith("_") and new[k] is v]: ren[ok2] = nk
    for v in out.values():
        if v.get("shallow_samples"): v["shallow_samples"] = sorted(ren.get(x, x) for x in v["shallow_samples"])
    out.update({k: v for k, v in new.items() if k.startswith("_")})
    return out


def sub_verdict_of(res, cid):
    for s in (res.get("expanded") or {}).values():
        if cid in (s.get("members") or []): return s.get("verdict")
    return None


def sub_by_of(res, cid):
    for s in (res.get("expanded") or {}).values():
        if cid in (s.get("members") or []): return s.get("by")
    return None


def n_cells(app):
    gp = _load(os.path.join(app, "gate_pass_1.json"), {}) or {}
    n = (gp.get("extra") or {}).get("n_cells")
    if n is None: n = (_load(os.path.join(app, "exploration", "cells_a3.json"), {}) or {}).get("n_cells")
    return int(n) if isinstance(n, (int, float)) else None


def n_vms(app, cfg, vms=None):
    if vms: return int(vms), "--vms"
    if ((tier(app).get("deps_cfg") or {}).get("scale") or {}).get("vms"): return int(cfg["vms"]), "deps_cfg.scale.vms"
    return int(cfg["vms"]), "缺省"


def measured(app, cfg):
    d = os.path.join(app, "deps", "sign_log")
    runs, by_s = [], collections.defaultdict(list)
    if os.path.isdir(d):
        for fn in os.listdir(d):
            r = _load(os.path.join(d, fn), {}) or {}
            if not isinstance(r.get("runs"), (int, float)) or r.get("runs", 0) <= 0: continue
            runs.append(r["runs"])
            ts = r.get("ts")
            if isinstance(ts, (int, float)): by_s[r.get("session")].append((ts, r["runs"]))
    per = []
    for s, xs in by_s.items():
        xs.sort()
        for (t0, _), (t1, n1) in zip(xs, xs[1:]):
            dt = (t1 - t0) / max(1, n1)
            if 1 < dt < 900: per.append(dt)
    rpc = (sum(runs) / len(runs), "实测 %d 张回执" % len(runs)) if len(runs) >= 20 else (float(cfg["runs_per_cand"]), "缺省")
    trip = (statistics.median(per), "实测 %d 个间隔中位数" % len(per)) if len(per) >= 20 else (float(cfg["trip_sec"]), "缺省")
    return rpc, trip


def class_verdicts(app):
    return ((_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("classes")) or {}


def est_signs(cls, prior, done=False):
    if done: return 0
    if cls.get("mode") == "expanded":
        n = 0
        for so in (cls.get("subs") or {}).values():
            if not any(str((prior.get(x) or {}).get("verdict") or "") in POS + NEG for x in so): n += 1
        return n
    need = 2 if cls.get("mode") == "rep_review" else 1
    have = sum(1 for x in (cls.get("order") or [])[:need] if str((prior.get(x) or {}).get("verdict") or "") in POS + NEG)
    return max(0, need - have) if have < need else (len(cls.get("subs") or {}) or 1)


def merge_health(app, classes, cands, form=None, to_sign=None):
    form = form or app_form(app)
    meta = classes.get("_meta") or {}
    if (form or "") in NO_MERGE_FORMS or meta.get("granularity") == "none":
        return {"applicable": False, "why": "SaaS 不归并(E3)", "degraded": False}
    cfg = config(app)
    W = sorted({c.get("writer") for c in cands if c.get("writer")})
    wg = (meta.get("scale") or {}).get("writer_groups")
    if not wg: wg, _ = annotate_writers(app, cands, cfg=cfg)
    att = sum(1 for w in W if (wg.get(w) or {}).get("entity"))
    ks = [k for k in classes if not k.startswith("_")]
    n_ts = to_sign if to_sign is not None else sum(1 for k in ks if classes[k].get("status") != "shallow_sampled")
    th = deps_scope(app, form) == "tool_hub"
    ar = att / max(1, len(W)); rr = n_ts / max(1, len(W))
    why = []
    if not th and ar < float(cfg["health_attach_min"]): why.append("写端挂到实体 %.0f%% < %.0f%%" % (100 * ar, 100 * float(cfg["health_attach_min"])))
    warn = []
    ie = meta.get("entity_irrelevant") or {}
    if rr > float(cfg["health_ratio_max"]) and n_ts >= int(cfg["health_min_classes"]):
        warn.append("待签类数 / 写端数 = %d / %d = %.2f > %.2f(C 规则后;entity_irrelevant 剔 %s 条候选、抽检 %s 组)" % (
            n_ts, len(W), rr, float(cfg["health_ratio_max"]), ie.get("dropped", "?"), len(ie.get("spot_checks") or {}) if ie else "?"))
    return {"applicable": True, "writers": len(W), "attached": att, "attach_rate": round(ar, 3), "attach_rule": "不看(tool_hub:一个工具就是一个实体)" if th else "≥ %.2f" % float(cfg["health_attach_min"]),
            "to_sign_classes": n_ts, "classes_per_writer": round(rr, 3), "granularity": meta.get("granularity"), "degraded": bool(why), "why": why, "warn": warn,
            "entity_irrelevant": {k: ie.get(k) for k in ("classified", "classified_signed", "classified_dep", "dropped", "kept_pinned", "groups_expanded")} if ie else None}


def diagnostics(classes, cands, ks):
    cmap = {c["cid"]: c for c in cands if c.get("cid")}
    by_w, by_r, by_s = collections.Counter(), collections.Counter(), collections.Counter()
    for k in ks:
        v = classes[k]
        by_w[v.get("writer_group") or (v.get("key") or ["?"])[0]] += 1
        by_r[v.get("family") or (v.get("key") or [None, "?"])[1]] += 1
        rep = cmap.get(v.get("rep")) or {}
        by_s["+".join(sorted(rep.get("sources") or ["?"]))] += 1
    return {"top_writers": by_w.most_common(10), "top_readers": by_r.most_common(10), "top_sources": by_s.most_common(8)}


FZ_DONE = ("predicted_dep", "predicted_no_dep")


def factorized_view(app, classes=None):
    try:
        import factorize as FZ
    except Exception as e:
        return None, "factorize 不可用:%r" % (e,)
    if not FZ.mode_on(app): return None, None
    return FZ.active(app, classes)


def budget(app, vms=None, mode="sign", classes=None, cands=None, verdicts=None):
    import gate_approvals as GA
    cfg = config(app)
    classes = classes if classes is not None else (_load(os.path.join(app, "deps", "classes.json"), {}) or {})
    cands = cands if cands is not None else _jsonl(os.path.join(app, "deps", "candidates.jsonl"))
    V = verdicts if verdicts is not None else (_load(os.path.join(app, "deps", "verdicts.json"), {}) or {})
    kv = V.get("classes") or {}; prior = direct_verdicts(V)
    ks = [k for k in classes if not k.startswith("_") and classes[k].get("status") != "shallow_sampled"]
    fz, fz_why = factorized_view(app, classes)
    done = DONE + (FZ_DONE if fz else ())
    pend = [k for k in ks if (kv.get(k) or {}).get("verdict") not in done]
    count = pend
    signs = sum(est_signs(classes[k], prior) for k in pend)
    fz_info = None
    if fz:
        sl_left = [e for e in fz.get("sign_list") or [] if e.get("cid") not in prior]
        cls_mode = [k for k in pend if ((fz.get("classes") or {}).get(k) or {}).get("state") == "class"]
        rest = [c for c in ((fz.get("status_reps") or {}).get("restore") or []) if c not in prior]
        count = [e["cid"] for e in sl_left] + rest + cls_mode
        signs = len(sl_left) + len(rest) + sum(est_signs(classes[k], prior) for k in cls_mode)
        fz_info = {"sign_list_left": len(sl_left), "status_restore": len(rest), "class_mode_classes": len(cls_mode), "waiting_classes": sum(1 for k in pend if ((fz.get("classes") or {}).get(k) or {}).get("state") == "waiting"),
                   "predicted_classes": sum(1 for k in ks if (kv.get(k) or {}).get("verdict") in FZ_DONE), "holdout_accuracy": (fz.get("holdout") or {}).get("accuracy")}
    (rpc, rpc_src), (trip, trip_src) = measured(app, cfg)
    nv, nv_src = n_vms(app, cfg, vms)
    hours = signs * rpc * trip / max(1, nv) / 3600.0
    nc = n_cells(app)
    reasons = []
    if nc is not None and len(count) > nc: reasons.append(("两段式签收清单 + 按类签 %d > 功能格数 %d" if fz else "未结论待签等价类 %d > 功能格数 %d") % (len(count), nc))
    if hours > float(cfg["max_hours"]): reasons.append("估时 %.1f h > %.1f h" % (hours, float(cfg["max_hours"])))
    ap = GA.load(app).get("sign_budget") or {}
    ok_dec, dec = GA.decision_ok(ap)
    approved = bool(ok_dec) and (ap.get("max_classes") is None or len(count) <= int(ap["max_classes"])) and (ap.get("max_hours") is None or hours <= float(ap["max_hours"]))
    n_sh = sum(1 for k in classes if not k.startswith("_") and classes[k].get("status") == "shallow_sampled")
    res = {"version": VERSION, "mode": mode, "n_cells": nc, "to_sign_classes": len(ks), "pending_classes": len(pend), "shallow_sampled": n_sh,
           "est_signs": signs, "runs_per_cand": round(rpc, 2), "runs_per_cand_src": rpc_src, "trip_sec": round(trip, 1), "trip_src": trip_src,
           "vms": nv, "vms_src": nv_src, "est_hours": round(hours, 2), "reasons": reasons, "blocked": bool(reasons),
           "approved": approved if reasons else None, "approval": ({"decision": dec, **{k: ap.get(k) for k in ("by", "ts", "max_classes", "max_hours")}} if ap else None),
           "merge_health": merge_health(app, classes, cands, to_sign=len(ks)),
           "factorized": fz_info, "factorized_off": None if fz else fz_why, "count_unit": "sign_list" if fz else "classes", "n_count": len(count),
           "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    if reasons: res["diagnostics"] = diagnostics(classes, cands, pend)
    return res


def render(b):
    L = ["规模预算(%s):功能格 %s;待签类 %d(其中未结论 %d;浅依赖抽样剔出 %d);估签 %d 条 × %.2f 趟 × %.0f s ÷ %d = %.2f h" % (
        b["mode"], b["n_cells"], b["to_sign_classes"], b["pending_classes"], b["shallow_sampled"], b["est_signs"], b["runs_per_cand"], b["trip_sec"], b["vms"], b["est_hours"])]
    L.append("  趟数来源 %s;单趟来源 %s;并行度来源 %s" % (b["runs_per_cand_src"], b["trip_src"], b["vms_src"]))
    if b.get("factorized"):
        f = b["factorized"]
        L.append("  两段式签收生效:签收清单剩 %d 条 + 状态页待放回 %d 条 + 按类签 %d 类(预测已结论 %d 类、等代表 %d 类;留出吻合 %s)—— 预算按签收清单计" % (
            f["sign_list_left"], f["status_restore"], f["class_mode_classes"], f["predicted_classes"], f["waiting_classes"], f["holdout_accuracy"]))
    elif b.get("factorized_off"): L.append("  两段式签收未生效,按类签:%s" % b["factorized_off"])
    mh = b.get("merge_health") or {}
    if mh.get("applicable"):
        L.append("  归并健康度:写端 %d,挂到实体 %d(%.0f%%,规则 %s);待签类 / 写端 = %.2f;粒度 %s%s" % (
            mh["writers"], mh["attached"], 100 * mh["attach_rate"], mh["attach_rule"], mh["classes_per_writer"], mh.get("granularity"),
            ";merge_degraded:" + ";".join(mh["why"]) if mh.get("degraded") else ""))
        for w_ in mh.get("warn") or []: L.append("  [告警] " + w_)
    else: L.append("  归并健康度:不适用(%s)" % mh.get("why"))
    if b["blocked"]:
        L.append("  [%s] %s" % ("已由人工复核批准" if b["approved"] else "拦", ";".join(b["reasons"])))
        d = b.get("diagnostics") or {}
        for t, n in (("写端组", "top_writers"), ("读者(族)", "top_readers"), ("来源", "top_sources")):
            L.append("  按%s top:%s" % (t, ",".join("%s×%d" % (k, v) for k, v in d.get(n) or [])))
        if not b["approved"]:
            L.append("  放行:先补数据模型(montage-forge deps datamodel 改实体挂接 / tier_config.deps_cfg.reader_families)后重跑 montage-forge deps candidates / classes;"
                     "确需全签由人工在 gate_approvals/<app>.json 登记 sign_budget {decision: standards/POLICY.md, max_classes, max_hours}(app 目录里写的不认)")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="依赖规模防线:预算闸 / 归并健康度 / 刷新去重清单")
    ap.add_argument("cmd", choices=("budget", "reload-dedup")); ap.add_argument("--app", default="."); ap.add_argument("--vms", type=int)
    ap.add_argument("--mode", choices=("sign", "gate"), default="sign"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--fix", action="store_true", help="reload-dedup:把现有(含 app 自写)的 deps/reload_dedup.jsonl 按 schema 规整后回写")
    a = ap.parse_args(argv)
    app = os.path.abspath(a.app)
    if a.cmd == "reload-dedup":
        rows, probs = reload_dedup_load(app)
        if a.fix and rows: reload_dedup_write(app, rows)
        out = {"file": RELOAD_DEDUP_FILE, "rows": len(rows), "groups": len({r.get("group") for r in rows if r.get("group")}),
               "inferred": sum(1 for r in rows if r.get("_inferred")), "problems": probs, "schema": reload_dedup_schema_text(), "fixed": bool(a.fix and rows)}
        print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else
              "%s:%d 行、%d 组%s%s\n%s" % (RELOAD_DEDUP_FILE, out["rows"], out["groups"],
                                           (";推断补齐 %d 行" % out["inferred"]) if out["inferred"] else "",
                                           (";已按 schema 回写" if out["fixed"] else ""), reload_dedup_schema_text()))
        for x in probs[:10]: print("  问题:" + x)
        return 4 if probs else 0
    b = budget(app, a.vms, a.mode)
    print(json.dumps(b, ensure_ascii=False, indent=1) if a.json else render(b))
    return 4 if (b["blocked"] and not b["approved"]) or (b.get("merge_health") or {}).get("degraded") else 0


if __name__ == "__main__":
    sys.exit(main())
