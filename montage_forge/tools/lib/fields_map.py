#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, re

import units as UK


def words(s):
    return set(UK.norm_words(s))


def fuzzy(x, label):
    if x is None: return False
    wx, wl = words(x), words(label)
    if wx and wx <= wl: return True
    sx, sl = UK.slug(x), UK.slug(label)
    return len(sx) >= 3 and len(sl) >= 3 and (sx in sl or sl in sx)


def suggest_page_alias(step_pages, derived_pages, prev=None, canon=None):
    prev = dict(prev or {}); canon = canon or {}
    dps = sorted({str(p).split("@")[0] for p in derived_pages if p != "*"})
    out = {}
    for sp in step_pages:
        if sp in prev: out[sp] = prev[sp]; continue
        s = UK.slug(sp)
        if s in canon: out[sp] = canon[s]; continue
        same = [d for d in dps if UK.slug(d) == s]
        if same: out[sp] = same[0]; continue
        best, bl = None, 0
        for d in dps:
            sd = UK.slug(d)
            if len(s) >= 3 and (s in sd or sd in s) and min(len(s), len(sd)) > bl: best, bl = d, min(len(s), len(sd))
        if best: out[sp] = canon.get(best, best); continue
        if len(dps) == 1: out[sp] = dps[0]
    return out


def suggest_page_alias_by_content(steps_by_page, cells, ids=None, nav_ops=(), min_hits=2, min_share=0.3):
    ids = ids or {}
    lab = collections.defaultdict(set)
    for c in cells:
        if c[0] == "*": continue
        dp = str(c[0]).split("@")[0]
        lab[dp].add(UK.slug(_label(c)))
        for x in ids.get((c[0], c[1]), ()): lab[dp].add(UK.slug(x))
    out = {}
    for sp, steps in steps_by_page.items():
        toks = set()
        for st in steps:
            if st.get("op") in nav_ops: continue
            idv = UK.ident(st.get("args") or {})
            if idv is not None and len(UK.slug(idv)) >= 3: toks.add(UK.slug(idv))
        if not toks: continue
        best, bn = None, 0
        for dp, ls in lab.items():
            n = sum(1 for t in toks if any(t == l or (len(l) >= 3 and (t in l or l in t)) for l in ls))
            if n > bn: best, bn = dp, n
        if best and bn >= min_hits and bn / len(toks) >= min_share: out[sp] = best
    return out


INPUTY = ("input", "select", "option", "data")
SWITCHY = ("checkbox", "radio", "button", "option", "menu")


def _label(c): return c[1].split("|", 1)[-1]


def _cls(c): return c[1].split("|", 1)[0]


CHOICE_OP = re.compile(r"(^|_)(choose|choice|pick|rank|vote|answer|row|record|clip|card)(_|$)")


def suggest_idents(op_controls, cells, step_idents, alias, ids=None, max_per=3, data_ops=None):
    ids = ids or {}
    data_ops = data_ops if data_ops is not None else set()
    by_page = collections.defaultdict(list)
    for c in cells:
        by_page[str(c[0]).split("@")[0]].append(c); by_page["*"].append(c) if c[0] == "*" else None
    out = {k: dict(v) for k, v in (op_controls or {}).items()}
    for (sp, op), idents in step_idents.items():
        e = out.setdefault(op, {"status": "todo", "cells": [], "rule": None, "how": None, "note": ""})
        if e.get("status") in ("confirmed", "agent", "no_control", "noncontrol"): continue
        dp = alias.get(sp)
        pool = by_page.get(dp, []) + [c for c in cells if c[0] == "*"]
        sug = [tuple(x) for x in e.get("cells") or [] if isinstance(x, (list, tuple)) and len(x) >= 2]
        rule = e.get("rule") or ""
        idm = dict(e.get("idents") or {})
        n_data = 0; n_id = 0
        for idv in sorted(idents, key=str):
            if idv is None: continue
            key_ = str(idv); n_id += 1
            def ok(c):
                labs = [_label(c)] + [str(x) for x in ids.get((c[0], c[1]), ())]
                return any(fuzzy(key_, l) for l in labs)
            m = [c for c in sug if c[0] in (dp, "*") and ok(c)] or [c for c in pool if ok(c)]
            if "cls=input" in rule: m = [c for c in m if _cls(c) in INPUTY] or m
            if len(m) > 1:
                wi = words(key_)
                def extra(c):
                    labs = [_label(c)] + [str(x) for x in ids.get((c[0], c[1]), ())]
                    return min(len(words(l) - wi - words(dp or "")) for l in labs)
                best = min(extra(c) for c in m); m = [c for c in m if extra(c) == best]
            if m:
                have = idm.setdefault(key_, [])
                for c in m[:max_per]:
                    if list(c[:3]) not in have: have.append(list(c[:3]))
            elif any(c[2] == UK.DATA or c[1].endswith("|" + UK.DATA) for c in pool):
                n_data += 1
            else:
                opc = [tuple(x[:3]) for x in e.get("cells") or [] if isinstance(x, (list, tuple)) and len(x) >= 2 and x[0] in (dp, "*")]
                if 0 < len(opc) <= max_per:
                    idm.setdefault(key_, [list(c) for c in opc]); e["op_fallback"] = sorted(set(e.get("op_fallback") or []) | {key_})
        if n_id and n_data * 2 >= n_id and CHOICE_OP.search(op or ""):
            dcs = [list(c[:3]) for c in pool if c[2] == UK.DATA or c[1].endswith("|" + UK.DATA)]
            have = idm.setdefault(UK.DATA, [])
            for c in dcs[:max_per]:
                if c not in have: have.append(c)
            data_ops.add(op)
        if idm:
            e["idents"] = idm
            if e.get("status") == "todo": e["status"] = "auto"
            if "ident_words" not in str(e.get("how") or ""): e["how"] = ((e.get("how") + "+") if e.get("how") else "") + "ident_words"
        if None in idents and dp:
            have = {(x[0], x[1]) for x in e.get("cells") or [] if isinstance(x, (list, tuple)) and len(x) >= 2}
            if not any(h[0] in (dp, "*") for h in have):
                keys = {h[1] for h in have}
                ows = {w for w in re.split(r"[_\-\s]+", (op or "").lower()) if len(w) >= 2 and not re.fullmatch(r"v\d+|s\d+|p\d+|\d+|click|do|run|set|btn|button", w)}
                add = [c for c in by_page.get(dp, []) if c[1] in keys]
                if not add and ows: add = [c for c in by_page.get(dp, []) if ows <= words(_label(c))]
                if not add and rule.startswith("cls="):
                    want = rule.split("=", 1)[1]; add = [c for c in by_page.get(dp, []) if _cls(c) == want]
                if add:
                    e["cells"] = list(e.get("cells") or []) + [list(c[:3]) for c in add[:max_per]]
                    if e.get("status") == "todo": e["status"] = "auto"
    return out


def enrich_fields(fields, cells, steps_by_page, ids=None, nav_ops=(), canon=None):
    f = dict(fields or {})
    alias = suggest_page_alias(list(steps_by_page), {c[0] for c in cells}, f.get("page_alias"), canon)
    alias.update(suggest_page_alias_by_content({sp: st for sp, st in steps_by_page.items() if sp not in alias}, cells, ids, nav_ops))
    si = collections.defaultdict(set)
    for sp, steps in steps_by_page.items():
        for st in steps:
            if st.get("op") in nav_ops: continue
            si[(sp, st.get("op"))].add(UK.ident(st.get("args") or {}))
    f["page_alias"] = dict(f.get("page_alias") or {}, **alias)
    dops = set()
    f["op_controls"] = suggest_idents(f.get("op_controls") or {}, cells, si, f["page_alias"], ids, data_ops=dops)
    if dops:
        da = dict(f.get("data_args") or {})
        for op in dops:
            if op in da: continue
            ks = collections.Counter(UK.ident_pair(st.get("args") or {})[0] for steps in steps_by_page.values() for st in steps if st.get("op") == op)
            k = next((k for k, _ in ks.most_common() if k), None)
            if k: da[op] = [k]
        f["data_args"] = da
    return f
