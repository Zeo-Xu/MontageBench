#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "deps", "gates")) if _p not in _mf_sys.path]
import argparse, collections, hashlib, json, os, re, sys, time

import forms, units as U

VERSION = "deps_candidates/1.0"
CONTENT_OPS_DEFAULT = ("type_text", "editor_set", "append_text", "set_text")
CLIP_RE = re.compile(r"clip", re.I)
EXPORT_RE = re.compile(r"(^|_)(export|download|save_as|save_file|print)(_|$)", re.I)
IMPORT_RE = re.compile(r"(^|_)(import|upload|open_file|load_file)(_|$)", re.I)
PASTE_RE = re.compile(r"(^|_)paste(_|$)", re.I)
FILE_FIELD_RE = re.compile(r"(download|file|export)", re.I)
SITE_STATE_CH = ("ck", "ls", "ss", "idb")


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def _tc(app): return _load(os.path.join(app, "tier_config.json"), {}) or {}


def cid_of(writer, view, reader):
    return "K" + hashlib.sha1(json.dumps([writer, view, reader], ensure_ascii=False).encode()).hexdigest()[:10]


def root(f): return str(f).split("/")[0]


RESULT_FIELD_RE = re.compile(r"(^out__|^out_|result|output|preview|demo|answer|^res_|_res$|total|summary)", re.I)


def visible_fields(snap, nonvisible=(), scroll_fields_re=None):
    if not isinstance(snap, dict): return set()
    nv = set(snap.get("_nv") or []); rx = scroll_fields_re or RESULT_FIELD_RE
    return {k for k in snap if not str(k).startswith("_") and k not in nonvisible and (k not in nv or rx.search(str(k)))}


def learn_views(app, page_field=None):
    tc = _tc(app); pf = page_field or tc.get("page_field") or "page"
    has_reload = bool((tc.get("reload_op") or {"op": "reload"}).get("op")) if tc.get("reload_op", True) is not False else False
    pd = os.path.join(app, "exploration", "probe_log"); proj = collections.defaultdict(set)
    nonvis = set(tc.get("nonvisible_fields") or [])
    srx = re.compile("(?:%s)|(?:%s)" % (RESULT_FIELD_RE.pattern, tc["scroll_visible_fields_re"]), re.I) if tc.get("scroll_visible_fields_re") else None
    if os.path.isdir(pd):
        for fn in sorted(os.listdir(pd)):
            r = _load(os.path.join(pd, fn), {}) or {}
            for s in (r.get("s1"), r.get("s2")):
                if isinstance(s, dict) and s.get(pf) is not None: proj[str(s.get(pf))] |= visible_fields(s, nonvis, srx) - {pf}
    old = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
    V = {vid: v for vid, v in old.items() if v.get("src") == "agent"}
    ro = tc.get("reload_op") if isinstance(tc.get("reload_op"), dict) else {"op": "reload"}
    go = tc.get("goto_op")
    for pg, fs in sorted(proj.items()):
        nav = [{"op": go["op"], "args": {go.get("arg", "page"): pg}}] if isinstance(go, dict) and go.get("op") else []
        V.setdefault(pg, {"page": pg, "proj_fields": sorted(fs), "reader": None, "kind": "view", "src": "auto", "read_steps": nav,
                          "read_steps_todo": not nav})
        if has_reload: V.setdefault(pg + "@reload", {"page": pg, "proj_fields": sorted(fs), "reader": None, "kind": "reload", "src": "auto",
                                                     "read_steps": nav + [{"op": ro.get("op", "reload"), "args": ro.get("args") or {}}]})
    return V


DATA_WRITE_RE = re.compile(r"(^|_)(add|create|new|insert|delete|remove|rename|archive|unarchive|restore|set|edit|update|move|duplicate|"
                           r"check|uncheck|done|undone|complete|choose|assign|unassign|tag|untag|label|save|apply|clear|reset|toggle|enable|disable|"
                           r"pin|unpin|star|unstar|favou?rite|sort|filter|group|import|join|leave|attach|detach|link|unlink|convert|merge|split)(_|$)", re.I)
NOT_WRITE_RE = re.compile(r"(^|_)(open|close|hover|show|read|get|probe|snapshot|dump|wait|sleep|nav|goto|back|forward|scroll|zoom|focus_window|"
                          r"select_row|highlight|preview|peek|copy|paste|panel|menu|dialog|modal|popover|popup|drawer|sidebar|tooltip|toast)(_|$)|"
                          r"^(reload|refresh|key|keys|hotkey|press|click|click_ctrl|type_ctrl|click_raw|type)$", re.I)


def driver_ops(app):
    out = {}
    o = _load(os.path.join(app, "mech", "ops.json"))
    if isinstance(o, dict):
        for k, v in o.items(): out[k] = list((v or {}).get("args") or []) if isinstance(v, dict) else []
    elif isinstance(o, list):
        for k in o: out.setdefault(str(k), [])
    for k in ((_load(os.path.join(app, "fields.json"), {}) or {}).get("op_controls") or {}):
        out.setdefault(k, [])
    return out


def example_steps(app, op):
    L = _load(os.path.join(app, "tasks", "ledger.json"), []) or []
    for t in L if isinstance(L, list) else []:
        for st in (t.get("clean_steps") or t.get("steps") or []) if isinstance(t, dict) else []:
            if isinstance(st, dict) and st.get("op") == op: return [st]
    pp = os.path.join(app, "exploration", "probe_plan.jsonl")
    if os.path.exists(pp):
        with open(pp, encoding="utf-8") as f:
            for line in f:
                try: r = json.loads(line)
                except Exception: continue
                for st in (r.get("act") or []):
                    if isinstance(st, dict) and st.get("op") == op: return [st]
    return None


def driver_writers(app, W, content=()):
    have = {e["op"] for e in W.values()}
    oc = (_load(os.path.join(app, "fields.json"), {}) or {}).get("op_controls") or {}
    out = {}
    for op, args in sorted(driver_ops(app).items()):
        if op in have or op in content or not DATA_WRITE_RE.search(op) or NOT_WRITE_RE.search(op): continue
        e_oc = oc.get(op) or {}
        if e_oc.get("status") in ("noncontrol",): continue
        if e_oc.get("cells") or any(e_oc.get("idents") or {}): continue
        pg = "*"
        ex = example_steps(app, op)
        out["%s::%s" % (pg, op)] = {"page": pg, "op": op, "effect_roots": set(), "ctrls": [], "setup": [], "src": "driver_op",
                                    "act": ex or [{"op": op, "args": {a: "<填>" for a in args}}], "act_todo": ex is None}
    return out


def writers(app, include_driver_ops=True):
    tc = _tc(app); content = set(tc.get("content_input_ops") or CONTENT_OPS_DEFAULT)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    W = {}
    for cid, v in C.items():
        if v.get("conclusion") != "effect": continue
        for uk in v.get("units") or []:
            pg, cell = U.parse_key(uk); op = U.cell_op(cell)
            if op in content: continue
            e = W.setdefault(uk, {"page": pg, "op": op, "effect_roots": set(), "ctrls": [], "setup": None, "act": None})
            e["effect_roots"] |= {root(f) for f in v.get("effect_fields") or []}; e["ctrls"].append(cid)
            if e["act"] is None and v.get("receipt"):
                r = _load(os.path.join(app, v["receipt"]), {}) or {}
                if r.get("act"): e["setup"], e["act"] = list(r.get("setup") or []), list(r.get("act") or [])
    if include_driver_ops:
        for k, v in driver_writers(app, W, content).items(): W.setdefault(k, v)
    return W


def ident_presence(app, Dd=None):
    if Dd is None:
        import derive_cells as D
        Dd = D.load(app)
    present = collections.defaultdict(set)
    for c in Dd.cells:
        sp = U.slug(str(c.page).split("@")[0])
        for k, v in (c.inv or {}).items():
            parts = str(k).split("|"); present[sp] |= {x.strip().lower() for x in parts[1:2] if x.strip()}
            if isinstance(v, dict):
                present[sp].add(str(v.get("name") or "").strip().lower())
                at = v.get("attrs") if isinstance(v.get("attrs"), dict) else {}
                for ak in ("id", "name", "key"): present[sp].add(str(at.get(ak) or "").strip().lower())
    cj = _load(os.path.join(app, "exploration", "census.json"), {})
    cen = cj.get("pages") if isinstance(cj, dict) else None
    for pg, e in (cen or {}).items():
        sp = U.slug(str(pg).replace("~", "/"))
        for u in (e or {}).get("units") or []: present[sp].add(str(u).split("|", 1)[-1].strip().lower())
    for v in present.values(): v.discard("")
    return present


def _star_writer_pages(app, W, PR=None):
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    want = collections.defaultdict(set)
    for w, we in W.items():
        if we.get("page") != "*": continue
        for cid in we.get("ctrls") or []:
            cc = (C.get(cid) or {}).get("crawl_cell") or []
            if len(cc) >= 2: want[str(cc[1])].add(w)
    if not want: return {}
    import derive_cells as D
    Dd = D.load(app)
    R = D.derive(app, data=Dd)
    present = ident_presence(app, Dd)
    def ident_of(w):
        op, idv, _ = U.parse_cell(U.parse_key(w)[1]); return (idv or "").strip().lower()
    import scope_filter as SF
    if PR is None: PR = SF.Presence(app, Dd, SF.load_scope(app))
    scope = PR.scope
    pcache = {}
    def pages_of(w):
        if w not in pcache: pcache[w] = PR.pages_of(w)[0]
        return pcache[w]
    def has(w, sp):
        pg_ = pages_of(w)
        if pg_ is None: return True
        if pg_: return sp in pg_
        idv = ident_of(w); return not idv or idv in present.get(sp, ())
    def seen(w):
        pg_ = pages_of(w)
        if pg_: return True
        idv = ident_of(w); return bool(idv) and any(idv in toks for toks in present.values())
    cap = (_load(os.path.join(app, "exploration", "cells_a3.json"), {}) or {}).get("capped") or {}
    out_pages = {U.slug(p) for p in cap.get("out_pages") or []} | set(scope.out_slugs)
    out = collections.defaultdict(set); tmpl = collections.defaultdict(set)
    for (pg, raw), u in (getattr(R, "unit_of", {}) or {}).items():
        if not u: continue
        cls, n = u.split("|", 1)
        keys = {u} | {ck for _fp, ck in ((getattr(R, "final_of", {}) or {}).get((pg, cls, n)) or ())}
        sp = U.slug(str(R.page_canon.get(pg, pg)).split("@")[0])
        if sp in out_pages: continue
        sp0 = U.slug(str(pg).split("@")[0])
        for k in keys:
            for w in want.get(k, ()):
                idv = ident_of(w)
                tmpl[w].add(sp)
                for spx in {sp, sp0}:
                    if spx not in out_pages and has(w, spx): out[w].add(spx)
    for w in {x for ws in want.values() for x in ws}:
        idv = ident_of(w)
        if idv and not out.get(w):
            pg_ = pages_of(w)
            out[w] |= {sp for sp in (pg_ if pg_ else {sp for sp, toks in present.items() if idv in toks}) if sp not in out_pages}
    out["__present__"] = present; out["__ident__"] = ident_of; out["__template__"] = tmpl; out["__has__"] = has; out["__seen__"] = seen
    return out


def distance(wpage, view):
    if view.get("kind") in ("reload", "restart"): return view["kind"]
    return "same_page" if (view.get("page") == wpage or wpage == "*") else "other_view"


def trace_candidates(app, tool_hub=False):
    try:
        from tracer import tracer as T
    except Exception:
        return []
    log = T.load_rw_log(app)
    if not log: return []
    pairs = T.trace_pairs(log, rhub=1.01, channels=T.DEFAULT_CH + ("ck",)) if tool_hub else T.trace_pairs(log)
    if not pairs: return []
    import derive_cells as D
    R = D.derive(app); fj = _load(os.path.join(app, "fields.json"), {}) or {}
    def to_units(page, ctrl):
        uo = getattr(R, "unit_of", {}) or {}
        u = uo.get((page, ctrl)) or uo.get((U.slug(page), ctrl))
        if not u: return []
        cls, n = u.split("|", 1)
        fin = (getattr(R, "final_of", {}) or {}).get((page, cls, n)) or {(page, u)}
        out = []
        for fp, ck in sorted(fin): out += U.ctrl_units(fp, ck, "-", fj)
        return out
    res = []
    for p in pairs:
        for wu in to_units(*p["writer"]):
            for ru in to_units(*p["reader"]):
                if wu != ru: res.append((wu, ru, p["keys"]))
    return res


def build(app, form=None):
    P = forms.params(app, form)
    V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or learn_views(app)
    W = writers(app)
    cand = {}
    tc0 = _tc(app); clip_mgr0 = bool(tc0.get("clipboard_manager"))
    import scope_filter as SF
    scope = SF.load_scope(app)
    PRs = SF.Presence(app, scope=scope) if scope.limited else None
    spec0 = SF.nonsubst_spec(tc0)
    views_oos = sorted(vid for vid, v in V.items() if not scope.page_in(v.get("page")))
    if views_oos:
        _vo = set(views_oos); V = {vid: v for vid, v in V.items() if vid not in _vo}
    scope_excl = []
    for w, we in list(W.items()):
        if PRs is not None:
            ok_, why_, _ins = PRs.unit_scope(w)
            if not ok_:
                scope_excl.append({"writer": w, "ident": None, "reason": "out_of_scope", "why": "写端只出现在范围外的页(%s;模板合并 / '*' 带进来的)" % why_}); del W[w]; continue
        if we.get("src") != "driver_op" and SF.no_substantive(tc0, we.get("effect_roots") or set(), spec0):
            scope_excl.append({"writer": w, "ident": None, "reason": "no_substantive_effect",
                               "why": "写端唯一效果是壳子 / 外观字段 %s(held-out shell ∪ aux 口径),用到它的依赖不进 D" % sorted(we.get("effect_roots") or [])}); del W[w]
    np01_writers = []
    for w, we in list(W.items()):
        er = we.get("effect_roots") or set()
        if er and all(CLIP_RE.search(f) for f in er) and not clip_mgr0:
            np01_writers.append({"cid": "NP01:" + w, "np": "NP-01", "why": "写操作只改剪贴板字段 %s(纯复制,不算依赖;复制格作单功能考剪贴板内容)" % sorted(er),
                                 "evidence": {"writer": w, "effect_fields": sorted(er), "ctrls": we.get("ctrls")}})
            del W[w]
    pfield = tc0.get("page_field") or "page"
    for w, we in W.items():
        if we.get("page") != "*": continue
        pages = set()
        for cid in we.get("ctrls") or []:
            ctl = ((_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}).get(cid) or {}
            r = _load(os.path.join(app, ctl.get("receipt") or "-"), {}) or {}
            for sn in (r.get("s1"), r.get("s2")):
                if isinstance(sn, dict) and sn.get(pfield): pages.add(str(sn[pfield]))
        we["pages"] = sorted(pages)
    star_no_page = []
    if any(we.get("page") == "*" for we in W.values()):
        star_pages = _star_writer_pages(app, W, PRs)
        present = star_pages.pop("__present__", {}); ident_of = star_pages.pop("__ident__", lambda w: ""); tmpl_pages = star_pages.pop("__template__", {})
        has = star_pages.pop("__has__", lambda w, sp: True); seen = star_pages.pop("__seen__", lambda w: True)
        vpages = {U.slug(str(v.get("page")).split("@")[0]): v.get("page") for v in V.values()}
        th = P.get("deps_scope") == "tool_hub"
        for w, we in W.items():
            if we.get("page") != "*": continue
            idv = ident_of(w)
            ok = [p_ for p_ in (we.get("pages") or []) if scope.page_in(p_) and has(w, U.slug(str(p_).split("@")[0]))]
            if th or not ok:
                ok = sorted(set(ok) | {vpages[sp] for sp in star_pages.get(w, ()) if sp in vpages})
            ov = ((tc0.get("deps_cfg") or {}).get("star_pages") or {}).get(w)
            if ov: ok = sorted(set(ok) | set(ov)); we["pages_src"] = "agent"
            we["pages"] = ok; we["pages_checked"] = True
            if not ok and idv and not seen(w):
                rp = sorted({vpages[sp] for sp in tmpl_pages.get(w, ()) if sp in vpages})
                if rp: we["pages"] = rp; we["needs_reveal"] = idv; we["pages_checked"] = True
            if we.get("needs_reveal"):
                star_no_page.append({"writer": w, "ident": idv, "reason": "dynamic_reveal", "pages": we["pages"],
                                     "why": "爬取 / 普查里没见过,按同模板页生成候选,签收前 reveal 找铺垫(找不到判 absent;驱动没实现钩子 → 告警,退回 star_pages / 测不了)"})
            if not ok and not we.get("needs_reveal"):
                anywhere = bool(idv) and seen(w)
                star_no_page.append({"writer": w, "ident": idv,
                                     "reason": "out_of_scope" if anywhere else "dynamic_unlocated",
                                     "why": ("控件只出现在范围外的页(模板合并带进 F 的格)" if anywhere else
                                             "爬取 inventory / 普查里都没见过(加行 / 加计数器后才出现的动态控件):在 tier_config.deps_cfg.star_pages 指定所在页并给铺垫,"
                                             "或 montage-forge explore probe run --reveal 找铺垫,或探针判 untestable")})

    def add(w, vid, reader, src, ev):
        v = V[vid]; c = cid_of(w, vid, reader)
        we = W.get(w) or {}
        e = cand.setdefault(c, {"cid": c, "writer": w, "reader_view": vid, "reader": reader, "proj_fields": list(v.get("proj_fields") or []),
                                "distance": distance(we.get("page") or U.parse_key(w)[0], v), "sources": [], "evidence": {},
                                "setup_steps": we.get("setup") or [], "write_steps": we.get("act") or [],
                                "read_steps": [] if (v.get("page") == we.get("page") and v.get("kind") == "view") else list(v.get("read_steps") or []),
                                "steps_todo": (not we.get("act")) or bool(we.get("act_todo")) or (we.get("page") not in ("*", v.get("page")) and not v.get("read_steps"))})
        if we.get("src") == "driver_op" and "driver_op" not in e["sources"]: e["sources"].append("driver_op")
        if src not in e["sources"]: e["sources"].append(src)
        if ev: e["evidence"][src] = ev

    vids = sorted(V)
    combo_pairs = 0
    for w, we in W.items():
        if P.get("combo") or we.get("src") == "driver_op":
            for vid in vids: add(w, vid, V[vid].get("reader"), "combo", None); combo_pairs += 1
        elif we.get("page") == "*" and we.get("pages"):
            for vid in vids:
                if V[vid].get("page") in we["pages"]:
                    add(w, vid, V[vid].get("reader"), "page_of_shared", {"pages": we["pages"]}); combo_pairs += 1
                    if we.get("needs_reveal"): cand[cid_of(w, vid, V[vid].get("reader"))]["needs_reveal"] = {"ident": we["needs_reveal"]}
    if P.get("footprint", True):
        for w, we in W.items():
            for vid in vids:
                hit = sorted(we["effect_roots"] & set(V[vid].get("proj_fields") or []))
                if hit: add(w, vid, V[vid].get("reader"), "footprint", {"fields": hit})
    if P.get("form") == "saas":
        for w, we in W.items():
            for vid in vids:
                v = V[vid]
                if v.get("kind") == "reload" and (v.get("page") == we["page"] or we["effect_roots"] & set(v.get("proj_fields") or [])):
                    add(w, vid, v.get("reader"), "refresh", {"note": "写 → 等保存 → 刷新 → 读"})
    if P.get("trace"):
        by_page = collections.defaultdict(list)
        for vid in vids: by_page[V[vid].get("page")].append(vid)
        for wu, ru, keys in trace_candidates(app, P.get("deps_scope") == "tool_hub"):
            rp = U.parse_key(ru)[0]
            for vid in by_page.get(rp) or []:
                if V[vid].get("kind") == "view": add(wu, vid, ru, "trace", {"keys": keys[:8]})
    cap = P.get("combo_view_cap"); cap_skipped = []; rescued = []; pinned = set()
    if cap:
        import scale as SC
        fam_of, _fm = SC.families_of_app(app, V)
        pinned = SC.pinned_cids(_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}) & set(cand)
        def ov(e): return len(((W.get(e["writer"]) or {}).get("effect_roots") or set()) & set(e.get("proj_fields") or []))
        byw = collections.defaultdict(list)
        for c, e in cand.items(): byw[e["writer"]].append(c)
        keep = set(pinned)
        for w, cs in byw.items():
            fixed = sorted((c for c in cs if cand[c]["distance"] in ("reload", "restart")), key=lambda c: (-ov(cand[c]), cand[c]["reader_view"], c))
            fixed_keep = {}
            for c in fixed: fixed_keep.setdefault((fam_of.get(cand[c]["reader_view"], cand[c]["reader_view"]), cand[c]["distance"]), c)
            rest = sorted((c for c in cs if c not in fixed), key=lambda c: (-ov(cand[c]), cand[c]["distance"] != "same_page", cand[c]["reader_view"], c))
            keep |= set(fixed_keep.values()) | set(rest[:int(cap)])
        byv = collections.defaultdict(list)
        for c, e in cand.items(): byv[e["reader_view"]].append(c)
        for vid, cs in sorted(byv.items()):
            if not any(c in keep for c in cs):
                best = sorted(cs, key=lambda c: (-ov(cand[c]), -len(cand[c]["sources"]), c))[0]
                keep.add(best); rescued.append({"reader_view": vid, "cid": best})
        cap_skipped = [dict(cand[c], cap="combo_view_cap=%s" % cap) for c in sorted(cand) if c not in keep]
        cand = {c: e for c, e in cand.items() if c in keep}
    th_dropped = 0
    if P.get("deps_scope") == "tool_hub":
        keep = {}
        for c, e in cand.items():
            we_ = W.get(e["writer"]) or {}
            wp = we_.get("page") or U.parse_key(e["writer"])[0]
            vp = (V.get(e["reader_view"]) or {}).get("page")
            same = vp == wp or (wp == "*" and (vp in (we_.get("pages") or []) or (not we_.get("pages") and not we_.get("pages_checked"))))
            site_state = any(str(k[0]) in SITE_STATE_CH for k in ((e.get("evidence") or {}).get("trace") or {}).get("keys") or [])
            if same: keep[c] = e
            elif site_state:
                e["sources"] = [x for x in e["sources"] if x == "trace"] or ["trace"]; e["evidence"] = {"trace": e["evidence"].get("trace")}
                e["site_state"] = True; keep[c] = e
            else: th_dropped += 1
        cand = keep
    sm_st = {"enabled": False}
    try:
        import statemodel as SMD
        _sv = {k for k, v in (((_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates") or {}).items())
               if str((v or {}).get("verdict") or "") and not str(v.get("verdict")).startswith("inferred")}
        if os.path.exists(os.path.join(app, "deps", "candidates.jsonl")):
            with open(os.path.join(app, "deps", "candidates.jsonl"), encoding="utf-8") as f:
                for line in f:
                    try: e = json.loads(line)
                    except Exception: continue
                    if e.get("cid") in _sv and e["cid"] not in cand and e.get("sources") and all(str(x).startswith("statemodel:") for x in e["sources"]): cand[e["cid"]] = e
        _kept0 = list(cand.values())
        _kept1, cap_skipped, sm_st = SMD.augment(app, _kept0, cap_skipped, V, W)
        cand = {e["cid"]: e for e in _kept1}
    except Exception as ex:
        sm_st = {"enabled": False, "error": repr(ex)}
        print("candidates: 状态模型候选失败(按没有 statemodel.json 处理):%r" % ex)
    wann = {}
    try:
        import scale as SC
        wann, _ub = SC.annotate_writers(app, list(cand.values()))
    except Exception as ex:
        print("candidates: 实体挂接失败(归并会退化,门1b 报 merge_degraded):%r" % ex)
    for c, e in cand.items():
        a = wann.get(e["writer"]) or {}
        e["writer_entity"] = a.get("entity"); e["writer_attr"] = a.get("attr") or []
    # NP
    labels = _load(os.path.join(app, "deps", "np_labels.json"), {}) or {}
    tc = _tc(app); clip_mgr = bool(tc.get("clipboard_manager"))
    kept, removed = [], list(np01_writers)
    for c, e in sorted(cand.items()):
        np_, why = np_rules(e, W, clip_mgr)
        if c in labels: np_, why = labels[c].get("np"), labels[c].get("why") or "agent 登记"
        if np_: removed.append({"cid": c, "np": np_, "why": why, "evidence": e})
        else: kept.append(e)
    os.makedirs(os.path.join(app, "deps"), exist_ok=True)
    cp = os.path.join(app, "deps", "candidates.jsonl")
    if os.path.exists(cp):
        have = {e["cid"] for e in kept}
        _sm_signed = {k for k, v in (((_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates") or {}).items())
                      if str((v or {}).get("verdict") or "") and not str(v.get("verdict")).startswith("inferred")}
        with open(cp, encoding="utf-8") as f:
            for line in f:
                try: e = json.loads(line)
                except Exception: continue
                if e.get("cid") not in have and e.get("sources") and all(str(x).startswith("pattern:") for x in e["sources"]): kept.append(e)
                elif e.get("cid") not in have and e.get("sources") and all(str(x).startswith("statemodel:") for x in e["sources"]) and e["cid"] in _sm_signed:
                    kept.append(e); have.add(e["cid"])
    with open(cp, "w", encoding="utf-8") as f:
        for e in kept: f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(app, "deps", "writers_excluded.jsonl"), "w", encoding="utf-8") as f:
        for e in scope_excl + star_no_page: f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(app, "deps", "cap_skipped.jsonl"), "w", encoding="utf-8") as f:
        for e in cap_skipped: f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(app, "deps", "np_removed.jsonl"), "w", encoding="utf-8") as f:
        for e in removed: f.write(json.dumps(e, ensure_ascii=False) + "\n")
    st = {"writers": len(W), "views": len(V), "combo_pairs": combo_pairs, "deps_scope": P.get("deps_scope", "full"), "tool_hub_dropped_cross_tool": th_dropped,
          "cap_skipped": len(cap_skipped), "cap_pinned_signed": len(pinned), "star_writers_no_page": star_no_page,
          "scope_src": scope.src, "views_out_of_scope": views_oos, "writers_out_of_scope": sorted(e["writer"] for e in scope_excl if e["reason"] == "out_of_scope"),
          "writers_no_substantive": sorted(e["writer"] for e in scope_excl if e["reason"] == "no_substantive_effect"),
          "writers_entity_attached": sum(1 for a in wann.values() if a.get("entity")), "writers_annotated": len(wann),
          "writer_groups_base": _base_groups(app, {e["writer"] for e in kept}),
          "star_writer_pages": {w: we.get("pages") for w, we in W.items() if we.get("page") == "*"}, "cap_readers_rescued": rescued, "driver_op_writers": sorted(k for k, v in W.items() if v.get("src") == "driver_op"), "combo_view_cap": P.get("combo_view_cap"), "candidates": len(kept), "np_removed": len(removed), "steps_todo": sum(1 for e in kept if e.get("steps_todo")),
          "by_source": dict(collections.Counter(s for e in kept for s in e["sources"])), "by_np": dict(collections.Counter(r["np"] for r in removed)),
          "writers_without_candidate": sorted(set(W) - {e["writer"] for e in kept} - {r["evidence"]["writer"] for r in removed}),
          "statemodel": {k: v for k, v in sm_st.items() if k not in ("rows", "patched", "gen")} if sm_st.get("enabled") else {"enabled": False, "why": sm_st.get("why") or sm_st.get("error")}}
    with open(os.path.join(app, "deps", "candidates_stats.json"), "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "form": P["form"], **st}, f, ensure_ascii=False, indent=1)
    return kept, removed, st


def _base_groups(app, writers_):
    try:
        import classes as CL
        d = CL.derived_cfg(app)
        return len({CL.base_writer(w, d["states"]) for w in writers_}) if d["enabled"] else len(writers_)
    except Exception:
        return None


def np_rules(e, W, clip_mgr=False):
    w = e["writer"]; wop = U.cell_op(U.parse_key(w)[1]); rop = U.cell_op(U.parse_key(e["reader"])[1]) if e.get("reader") else ""
    fp = set(((e.get("evidence") or {}).get("footprint") or {}).get("fields") or [])
    if fp and all(CLIP_RE.search(f) for f in fp) and not clip_mgr and (not rop or PASTE_RE.search(rop)):
        return "NP-01", "足迹只落在剪贴板字段 %s,读端为粘贴 / 无读操作" % sorted(fp)
    if EXPORT_RE.search(wop or ""):
        if rop and IMPORT_RE.search(rop) and e.get("distance") == "other_view":
            return "NP-04", "导出 %s → 另一工具导入 %s(不恢复 A 的状态)" % (wop, rop)
        if not rop and fp and all(FILE_FIELD_RE.search(f) for f in fp):
            return "NP-05", "单向导出 %s → 文件字段 %s" % (wop, sorted(fp))
    return None, None


def views_check(app, V=None, stage="views"):
    import deps_gate1b as G1B
    fails, info = G1B.read_views_precheck(app, V)
    wv = info.get("reload_views_waived") or {}
    note = (";人工复核豁免 @reload %d 页(%s)" % (len(wv.get("waived") or []), wv.get("decision"))) if wv.get("ok") and wv.get("waived") else ""
    if not fails: return True, "读视图完整性(门1b 第 5 项):通过,读视图 %d 个%s" % (info.get("views") or 0, note)
    msg = ["读视图完整性(门1b 第 5 项,%s 前移检查)不通过%s:" % (stage, note)] + ["  - " + f for f in fails]
    msg.append("  → 在 deps/read_views.json 补 <页>@reload(kind: reload,src: agent,读步骤 = 导航到该页 → reload_op → 原读步骤),重跑 montage-forge deps views;"
               "确实不需要刷新视图的页由人工复核在 gate_approvals/<app>.json 登记 gate1b_waive.reload_views_missing {pages, decision}。"
               "补齐之前 montage-forge deps candidates 不生成候选(门1b 会按同一检查拦;事后补会多出一批候选重新签收)")
    return False, "\n".join(msg)


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=("views", "build")); ap.add_argument("--app", default="."); ap.add_argument("--form")
    ap.add_argument("--skip-views-check", action="store_true", help="build 不做读视图完整性前移检查(只在离线测试 / 人工复核批准时用;门1b 照查)")
    a = ap.parse_args(argv)
    if a.cmd == "views":
        V = learn_views(a.app); os.makedirs(os.path.join(a.app, "deps"), exist_ok=True)
        with open(os.path.join(a.app, "deps", "read_views.json"), "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "views": V}, f, ensure_ascii=False, indent=1)
        print("candidates views: %d 个读视图(含刷新视图 %d)" % (len(V), sum(1 for v in V.values() if v.get("kind") == "reload")))
        ok, msg = views_check(a.app, V, "montage-forge deps views")
        print(msg); return 0 if ok else 4
    if not a.skip_views_check:
        V0 = (_load(os.path.join(a.app, "deps", "read_views.json"), {}) or {}).get("views")
        if V0:
            ok, msg = views_check(a.app, V0, "montage-forge deps candidates")
            if not ok: print(msg); print("candidates build: 不生成候选(先补读视图)"); return 4
    kept, removed, st = build(a.app, a.form)
    print("candidates build: %s" % json.dumps(st, ensure_ascii=False)[:800]); return 0


if __name__ == "__main__":
    sys.exit(main())
