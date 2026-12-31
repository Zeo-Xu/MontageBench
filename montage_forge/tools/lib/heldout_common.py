#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import json, os, statistics

DEFAULTS = {
    "heldout_min_points": 1, "heldout_min_valid": 1, "heldout_min_checks": 1,
    "heldout_chain_ratio": 0.0, "heldout_min_tasks": 30,
    "heldout_step_floor": 0, "heldout_step_floor_cap": 12,
    "state_depth_rule": "cross_page_or_persistent",
    "heldout_noneffective_ops": ["clear", "select_all"],
}

def cfg(tc, k):
    return (tc or {}).get(k, DEFAULTS.get(k))

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)

def nav_set(tc):
    tc = tc or {}; return set(tc.get("nav_ops") or []) | {tc.get("home_op") or "home"}

def reload_op_name(tc):
    r = (tc or {}).get("reload_op")
    return (r.get("op") if isinstance(r, dict) else r) or None

FREE_NAME_KEYS = ("title", "titles", "name", "names", "list", "card", "board", "comment", "description", "desc", "content", "body", "message",
                  "subject", "email", "url", "due", "date", "start", "end", "time", "note", "caption", "value_text", "text", "checklist", "query",
                  "keyword", "search")
FREE_NAME_TOKENS = {"title", "name", "list", "card", "board", "date", "text", "comment", "checklist", "due"}
POSITIONAL_ARG_KEYS = ("nth",)


def positional_args(tc=None):
    return set(POSITIONAL_ARG_KEYS) | set((tc or {}).get("heldout_positional_args") or [])
_DATE_RE = None


def _looks_datetime(v):
    global _DATE_RE
    import re as _re
    if _DATE_RE is None: _DATE_RE = _re.compile(r"^\s*(\d{4}-\d{1,2}-\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?)?|\d{1,2}:\d{2}(\s*[AaPp][Mm])?|\d{1,2}/\d{1,2}/\d{2,4})\s*$")
    return isinstance(v, str) and bool(_DATE_RE.match(v))


def arg_kind(op, k, v, tc=None, fields=None, free_keys=(), obj_keys=()):
    tc = tc or {}
    if k in free_keys or (op in ("set_field", "append_field") and k == "value"): return "free"
    if k in obj_keys: return "object"
    if k in ((tc.get("heldout_free_args") or {}).get(op) or []): return "name"
    if k in (((fields or {}).get("data_args") or {}).get(op) or []): return "name"
    if tc.get("heldout_free_default", True):
        idents = set(getattr(UK, "IDENT_KEYS", ()))
        if k not in idents and (k in FREE_NAME_KEYS or FREE_NAME_TOKENS & set(str(k).lower().split("_")) or _looks_datetime(v)): return "name"
    return "enum"


def free_args_of_catalog(cat):
    out = {}
    for pg in ((cat or {}).get("pages") or {}).values():
        for op, o in (pg.get("ops") or {}).items():
            for k, ak in (o.get("args") or {}).items():
                if isinstance(ak, dict) and ak.get("kind") in ("free", "name") and not k.startswith("value@"): out.setdefault(op, set()).add(k)
    return {op: sorted(v) for op, v in out.items()}


DIM_TYPES = {"③": "multi_entity", "⑥": "state_machine", "⑦": "cross_view"}


def heldout_types_of(c):
    ts = ["T"]
    if c.get("distance") in ("reload", "restart") or c.get("category") in (8, 15, "8", "15"): ts.append("E")
    if str(c.get("category")) == "10": ts.append("F")
    ts += [DIM_TYPES[d] for d in c.get("dims") or [] if d in DIM_TYPES]
    return list(dict.fromkeys(ts))


def workspace_deps(app, tc=None, pages=None, depths=None):
    J_ = lambda p: (json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None)
    P = lambda *x: os.path.join(app, *x)
    D = J_(P("deps", "gaps_D.json"))
    if D is None: return None, {"source": "none"}
    M = J_(P("logs", "showcase", "demo_manifest.json")) or {}
    G = (J_(P("deps", "dep_graph.json")) or {}).get("edges") or {}
    tc = tc or {}; depths = set(depths or (tc.get("heldout_dep_depths") or ["deep", "mid"]))
    demo = set(M.get("demonstrated_dep_classes") or [c for c, e in (M.get("dep_classes") or {}).items() if e.get("status") == "closed"])
    info = {"source": "workspace", "manifest": bool(M), "manifest_all_closed": M.get("all_closed"), "skipped": {}, "n_classes": 0}
    if not M: info["note"] = "没有演示清单(展示层 F、D 全关后 montage-forge showcase manifest 导出)→ 依赖分母为空"
    pages = pages if pages is not None else None
    reload_ = reload_op_name(tc) or next(iter(sorted(life_set(tc))), None)
    out = []
    for gid, g in sorted((D.get("gaps") or {}).items()):
        if g.get("type") != "dep": continue
        tg = g.get("target") or {}; cid = tg.get("class_id") or gid.split(":", 1)[-1]
        info["n_classes"] += 1
        if cid not in demo: info["skipped"][cid] = "展示层没演示过(不在演示清单)"; continue
        if tg.get("depth") not in depths: info["skipped"][cid] = "深度 %s 不在 %s" % (tg.get("depth"), sorted(depths)); continue
        wpg, wcell = UK.parse_key(tg.get("writer") or ""); wop = UK.cell_op(wcell)
        rpg = str(tg.get("reader_view") or "").split("@")[0] or None
        rec = J_(P(str(tg.get("receipt") or "-"))) or J_(P("deps", "sign_log", str(tg.get("rep_edge")) + ".json")) or {}
        e = G.get(tg.get("rep_edge")) or {}
        def on_page(pg, op):
            return pages is None or (pg in pages and (op is None or op in ((pages[pg] or {}).get("ops") or {})))
        if wpg == "*" or not on_page(wpg, wop):
            cands = ([rpg] if rpg else []) + sorted(pages or [])
            wpg = next((p for p in cands if on_page(p, wop)), None)
        if rpg is None or (pages is not None and rpg not in pages): rpg = wpg
        if wpg is None: info["skipped"][cid] = "写端 op %s 没在 catalog 的任何页演示过" % wop; continue
        ws = rec.get("write") or []; wa = ((ws[0] if ws else {}) or {}).get("args") or {}
        rs = rec.get("read") or []
        rop = rec.get("reader_op") or (UK.cell_op(UK.parse_key(tg["reader"])[1]) if tg.get("reader") else None) or ((rs[-1] or {}).get("op") if rs else None)
        if not rop and tg.get("distance") in ("reload", "restart"): rop = reload_
        diff = [f for f in rec.get("diff") or [] if not str(f).startswith("_")]
        proj = tg.get("proj_fields") or []
        field = next((f for f in diff if f in proj), None) or (diff[0] if diff else rec.get("field") or (proj[0] if proj else None))
        how = {"reload": "after reloading the page", "restart": "after restarting the app", "other_view": "on view %s" % rpg}.get(tg.get("distance"), "in another part of the same page")
        types = heldout_types_of(tg)
        text = "%s(%s) on %s stays in effect for a later %s %s (state: %s; category %s %s; %s)" % (
            wop, J(wa)[:60], wpg, rop or "look at the result", how, field, tg.get("category"), tg.get("pattern") or "", "/".join(types))
        out.append({"dep_id": cid, "class_id": cid, "writer_page": wpg, "reader_page": rpg, "writer_op": wop, "write_args": wa, "reader_op": rop, "field": field,
                    "synthetic": "reload" if tg.get("distance") == "reload" else False, "text": text, "depth": "deep" if tg.get("depth") == "deep" else "mid",
                    "distance": tg.get("distance"), "category": tg.get("category"), "dims": tg.get("dims") or [], "pattern": tg.get("pattern"),
                    "proj_fields": proj, "members": tg.get("members") or [], "rep_edge": tg.get("rep_edge"), "edge_sources": e.get("sources"),
                    "setup_steps": tg.get("setup") or rec.get("setup") or [], "write_steps": ws, "read_steps": rs, "heldout_types": types,
                    "demo_tasks": ((M.get("dep_classes") or {}).get(cid) or {}).get("tasks") or [], "source": "workspace",
                    "predicted": bool(tg.get("predicted") or e.get("predicted"))})
    return out, info


def norm_lifecycle_ops(v):
    if not v: return {}
    if isinstance(v, str): v = [v]
    if isinstance(v, list):
        out = {}
        for x in v:
            if isinstance(x, str): out[x] = {"op": x}
            elif isinstance(x, dict) and x.get("op"): out.setdefault(x.get("name") or x["op"], {k: x[k] for k in x if k != "name"})
        return out
    out = {}
    for name, specs in v.items():
        ss = []
        for s in (specs if isinstance(specs, list) else [specs]):
            if isinstance(s, str): ss.append({"op": s})
            elif isinstance(s, dict) and s.get("op"): ss.append(s)
            elif isinstance(s, dict) and not s: ss.append({"op": name})
            elif s is True: ss.append({"op": name})
        out[name] = ss[0] if len(ss) == 1 else ss
    return out


def norm_tc(tc):
    if isinstance(tc, dict) and "lifecycle_ops" in tc: tc["lifecycle_ops"] = norm_lifecycle_ops(tc.get("lifecycle_ops"))
    return tc


def life_set(tc):
    tc = tc or {}; out = {reload_op_name(tc)} if reload_op_name(tc) else set()
    for name, specs in norm_lifecycle_ops(tc.get("lifecycle_ops")).items():
        if name in ("undo", "redo"): continue
        for s in (specs if isinstance(specs, list) else [specs]):
            if isinstance(s, dict) and s.get("op"): out.add(s["op"])
    return out

def dep_depth(d, tc=None):
    if d.get("depth") in ("deep", "shallow"): return d["depth"]
    if (tc or {}).get("state_depth_rule") == "all_deep": return "deep"
    if d.get("synthetic") or (d.get("reader_page") and d.get("writer_page") and d["reader_page"] != d["writer_page"]): return "deep"
    leave = nav_set(tc) | life_set(tc)
    return "deep" if any(x.get("op") in leave for x in (d.get("mid_steps") or []) + (d.get("read_steps") or [])[:-1]) else "shallow"

def _drop(tc): return nav_set(tc) | set((tc or {}).get("filler_ops") or []) | set(cfg(tc, "heldout_noneffective_ops") or [])

def effective_steps(steps, tc=None):
    drop = _drop(tc); return sum(1 for s in steps or [] if s.get("op") not in drop)

def demo_steps(steps, tc=None):
    drop = _drop(tc); return len({ctl_key(s) for s in steps or [] if s.get("op") not in drop})

def page_floor(medians, cap):
    return int(min(cap, statistics.median(medians))) if medians else 0

def step_floor(cat, pages, tc=None):
    v = cfg(tc, "heldout_step_floor")
    if isinstance(v, int): return v
    if v in (None, "none", 0): return 0
    return max([int(((cat or {}).get("pages") or {}).get(p, {}).get("step_floor") or 0) for p in pages] or [0])

def record_paths(tc, record_fields):
    ck = (tc or {}).get("record_content_key") or "head"
    return {f: f + "/" + ck for f in record_fields or []}

import units as UK

CTL_ID_KEYS = UK.IDENT_KEYS
_TC = None
_V2 = False

def set_rules(tc):
    global _TC, _V2
    _TC = tc if isinstance(tc, dict) else None
    _V2 = _TC is not None
    return _V2

def ctl_key(st):
    return UK.control_cell(st)

def ctl_id(args, tc=None):
    return UK.ident(args)

def page_cells(p, tc=None):
    return UK.catalog_cells(p, drop=_drop(tc))

def field_alias(st, tc=None):
    return None

def step_cells(st):
    return UK.used_cells(st)

def select_none_match(tc=None):
    return False

ENTRY_OPS_DEFAULT = ["open_file", "new_note", "new_folder", "sidebar_tab", "sidebar", "set_mode", "settings", "ribbon",
                     "nav_link", "body_link", "side_link", "footer_link", "search_pick", "home", "tab", "nav", "navbtn", "nav_logo", "nav_menu", "open_page", "goto"]
MECH_OPS_DEFAULT = ["copy", "fav", "download", "sample", "reload", "load_saved", "theme_toggle", "clear", "clear_output"]
MECH = UK.MECH

def cell_op(c): return UK.cell_op(c)

def entry_ops(tc=None):
    v = (tc or {}).get("heldout_entry_ops")
    return set(ENTRY_OPS_DEFAULT if v is None else v)

def mech_ops(tc=None):
    v = (tc or {}).get("heldout_mechanism_ops")
    return set(MECH_OPS_DEFAULT if v is None else v)

def tested_units(cells, waiver, tc=None):
    tc = tc or {}; eo = entry_ops(tc); mo = mech_ops(tc); waiver = waiver or {}
    try: kmin = int(tc.get("heldout_mechanism_min_pages", 2))
    except Exception: kmin = 2
    unit_of = {}; entry = set(); mech_pages = {}
    for pc in cells:
        op = cell_op(pc[1])
        if op in eo: entry.add(pc); continue
        if op in mo: unit_of[pc] = (MECH, pc[1]); mech_pages.setdefault(pc[1], set()).add(pc[0])
        else: unit_of[pc] = pc
    mech_k = {m: max(1, min(kmin, len(ps))) for m, ps in mech_pages.items()}
    live = set()
    for pc, u in unit_of.items():
        if u[0] == MECH:
            m = u[1]
            if ("mech:" + m) in waiver or ("mech:" + cell_op(m)) in waiver: continue
            if all(("cell:" + UK.key(p, m)) in waiver for p in mech_pages[m]): continue
            live.add(u)
        elif ("cell:" + UK.key(*pc)) not in waiver: live.add(u)
    return {"unit_of": unit_of, "live": live, "entry": entry, "mech_pages": mech_pages, "mech_k": mech_k}

def unit_name(u): return ("mech:%s" % u[1]) if u and u[0] == MECH else UK.key(*u)

def segments(t, tc=None):
    nav = nav_set(tc); pages = t.get("step_pages") or []; out = []
    for i, st in enumerate(t.get("clean_steps") or []):
        if st.get("op") in nav: continue
        pg = pages[i] if i < len(pages) else None
        if out and out[-1][2] == pg: out[-1][1] = i
        else: out.append([i, i, pg])
    return [tuple(x) for x in out]

def spec_anchor(spec):
    if spec.get("point") == "D" and isinstance(spec.get("target"), int): return spec["target"]
    idx = list(spec.get("steps") or []) + [i for b in (spec.get("blocks") or []) for i in b] + [spec[k] for k in ("step",) if isinstance(spec.get(k), int)] + list(spec.get("drop") or [])
    return max(idx) if idx else None

def seg_index(segs, i):
    if i is None: return None
    for k, (a, b, _) in enumerate(segs):
        if a <= i <= b: return k
    return next((k for k, (a, b, _) in enumerate(segs) if i < a), len(segs) - 1 if segs else None)

def n_signed(t):
    sp = t.get("logic_spec") or []
    return sum(1 for s in sp if s.get("signed")) if any("signed" in s for s in sp) else len(sp)

def chain_verdict(t, tc=None):
    segs = segments(t, tc); why = []
    if len(segs) < 2: return False, ["segments<2"]
    good = set()
    for s in t.get("logic_spec") or []:
        if s.get("point") == "F":
            if not s.get("signed"): why.append("F(step %s) 真机不成立" % s.get("step"))
            continue
        if s.get("signed"): good.add(seg_index(segs, spec_anchor(s)))
    why += ["第 %d 段(%s)没有真机成立的逻辑点" % (k + 1, pg) for k, (_, _, pg) in enumerate(segs) if k not in good]
    return not why, why


def deferred_ids(app):
    p = os.path.join(app, "tasks", "DEFERRED.txt")
    if not os.path.exists(p): return set()
    with open(p, encoding="utf-8") as f:
        return {l.split()[0] for l in f if l.strip() and not l.lstrip().startswith("#")}


def pruned_ids(app):
    p = os.path.join(app, "logs", "showcase", "prune", "FREEZE_CANDIDATES.json")
    try:
        with open(p, encoding="utf-8") as f: o = json.load(f)
        return set(o.get("pruned") or []) if isinstance(o, dict) else set()
    except Exception: return set()


def _first_clean_states(app, tid):
    for d in ("oracle_generation_probe", "oracle_generation"):
        p = os.path.join(app, d, tid + ".json")
        if not os.path.exists(p): continue
        try:
            with open(p, encoding="utf-8") as f: o = json.load(f)
        except Exception: continue
        for r in o.get("runs") or []:
            if not r.get("op_errors"): return [s if isinstance(s, dict) else {} for s in r.get("states") or []]
    return []


def task_page_cells(app, t, tc=None, page_field="page"):
    drop = _drop(tc); S = _first_clean_states(app, t["id"]); out = set()
    has = bool(S) and any(page_field in s for s in S)
    for i, st in enumerate(t.get("clean_steps") or []):
        if not isinstance(st, dict) or st.get("op") in drop: continue
        pg = (S[i + 1].get(page_field) if has and i + 1 < len(S) else None) or "_app"
        out |= {(pg, c) for c in step_cells(st)}
    return out


def deferred_only_cells(app, L, tc=None, page_field="page", ids=None):
    ids = deferred_ids(app) if ids is None else set(ids)
    if not ids: return set()
    main = [t for t in L or [] if isinstance(t, dict) and t.get("id") and not t.get("twin_of") and not t.get("nav_task") and t.get("src") != "heldout"]
    dcells, live = set(), set()
    for t in main:
        (dcells if t["id"] in ids else live).update(task_page_cells(app, t, tc, page_field))
    return dcells - live


def write_deferred_catalog(app, only, ids):
    d = os.path.join(app, "logs", "heldout"); os.makedirs(d, exist_ok=True)
    L = ["# DEFERRED 展示题独有控件(不进 held-out 用到分母)", "",
         "DEFERRED 展示题 %d 道: %s" % (len(ids), ", ".join(sorted(ids)) or "无"), "移出 (页, 格) %d 个(搁置 ≠ 通过):" % len(only), ""]
    L += ["- `%s`" % UK.key(p, c) for p, c in sorted(only)]
    with open(os.path.join(d, "DEFERRED_CATALOG.md"), "w", encoding="utf-8") as f: f.write("\n".join(L) + "\n")


SCOPE_RULE = "held-out 只考 tool_hub 爬前限定范围内的页(见 standards/POLICY.md):范围外页的展示题留在冻结包,不作出题来源、不进 held-out 分母"


def heldout_scope(app, tc=None):
    if tc is None:
        try:
            with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: tc = json.load(f)
        except Exception: tc = {}
    tc = tc or {}
    if tc.get("heldout_scope_filter") is False: return None
    form = tc.get("form") or tc.get("app_form")
    if not form: return None
    try:
        import forms as _F
        form = _F.canon(form)
    except Exception:
        form = str(form).strip().lower()
    if form != "tool_hub": return None
    sp = os.path.join(app, "exploration", "precrawl_scope.json")
    try:
        with open(sp, encoding="utf-8") as f: sc = json.load(f)
    except Exception: return None
    if not isinstance(sc, dict) or not sc or sc.get("full"): return None
    import scope_filter as _SF
    s = _SF.load_scope(app)
    return s if s.limited else None


def scope_catalog(cat, scope, tc=None):
    if scope is None or not isinstance(cat, dict): return cat
    out = dict(cat); pages = cat.get("pages") or {}
    ex0 = cat.get("scope_excluded") if isinstance(cat.get("scope_excluded"), dict) else {}
    exp = dict(ex0.get("pages") or {}); exd = dict(ex0.get("deps") or {}); exl = dict(ex0.get("lifecycle") or {})
    keep = {}
    for sl, p in pages.items():
        if scope.page_in(sl): keep[sl] = p; continue
        exp[sl] = {"why": "page_out_of_scope", "detail": "页在 tool_hub 爬前限定范围外(precrawl_scope.out_pages / cells_a3.capped.out_pages)",
                   "main_tasks": list((p or {}).get("main_tasks") or []), "cells": sorted(page_cells(p or {}, tc))}
    deps = []; drop_txt = set()
    for d in cat.get("deps") or []:
        wi, ri = scope.page_in(d.get("writer_page")), scope.page_in(d.get("reader_page"))
        if wi and ri: deps.append(d); continue
        exd[d.get("dep_id")] = {"why": "writer_page_out_of_scope" if not wi else "reader_page_out_of_scope",
                                "writer_page": d.get("writer_page"), "reader_page": d.get("reader_page"), "field": d.get("field")}
        if d.get("text"): drop_txt.add(d["text"])
    if drop_txt:
        for sl in list(keep):
            if any(x in drop_txt for x in (keep[sl] or {}).get("deps") or []):
                keep[sl] = dict(keep[sl], deps=[x for x in keep[sl].get("deps") or [] if x not in drop_txt])
    lp = cat.get("lifecycle_pages")
    if isinstance(lp, dict):
        life = []
        for lc in cat.get("lifecycle") or []:
            pgs = lp.get(lc)
            if pgs is None or any(scope.page_in(p) for p in pgs): life.append(lc)
            else: exl[lc] = {"why": "only_demonstrated_on_out_of_scope_pages", "pages": sorted(pgs)}
        out["lifecycle"] = life
        out["lifecycle_pages"] = {lc: v for lc, v in lp.items() if lc not in exl}
    in_tasks = {x for p in keep.values() for x in (p or {}).get("main_tasks") or []}
    out_refs = sum(len(v.get("main_tasks") or []) for v in exp.values())
    out_only = sorted({x for v in exp.values() for x in v.get("main_tasks") or []} - in_tasks)
    out["pages"] = keep; out["deps"] = deps
    out["scope_excluded"] = {"rule": SCOPE_RULE, "scope_src": scope.src, "pages": exp, "deps": exd, "lifecycle": exl,
                             "tasks_only_out_of_scope": out_only,
                             "counts": {"pages_in": len(keep), "pages_out": len(exp),
                                        "main_task_refs_in": sum(len((p or {}).get("main_tasks") or []) for p in keep.values()), "main_task_refs_out": out_refs,
                                        "cells_out": sum(len(v.get("cells") or []) for v in exp.values()), "deps_out": len(exd), "lifecycle_out": len(exl),
                                        "tasks_only_out_of_scope": len(out_only)}}
    return out


def load_catalog(app, tc=None, path=None):
    p = path or os.path.join(app, "exploration", "heldout", "catalog.json")
    with open(p, encoding="utf-8") as f: cat = json.load(f)
    return scope_catalog(cat, heldout_scope(app, tc), tc)
