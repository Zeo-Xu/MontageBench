#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore")) if _p not in _mf_sys.path]
import collections, fnmatch, json, os

import units as U

VERSION = "scope_filter/1.0 "

FAMILY = {"button": "button", "copy": "button", "submit": "button", "reset": "button", "menuitem": "button", "tab": "button", "icon": "button",
          "checkbox": "check", "check": "check", "switch": "check", "toggle": "check",
          "radio": "radio",
          "select": "select", "combobox": "select", "listbox": "select", "option": "select", "dropdown": "select",
          "input": "input", "text": "input", "textarea": "input", "number": "input", "color": "input", "email": "input", "password": "input",
          "search": "input", "date": "input", "time": "input", "range": "input", "tel": "input", "url": "input", "file": "input", "editor": "input",
          "output": "static", "static": "static", "link": "link", "mech": "mech"}
OP_FAMILY = {"click": "button", "press": "button", "check": "check", "uncheck": "check", "toggle": "check", "radio": "radio",
             "select": "select", "type": "input", "type_text": "input", "set_text": "input", "fill": "input"}


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def fam(role):
    r = str(role or "").strip().lower()
    return FAMILY.get(r, r or None)


def _pslug(page):
    return U.slug(str(page).split("@")[0])


class Scope:
    def __init__(self, in_slugs=None, out_slugs=(), src=None):
        self.in_slugs = set(in_slugs) if in_slugs is not None else None
        self.out_slugs = set(out_slugs or ())
        self.src = src

    @property
    def limited(self):
        return bool(self.out_slugs) or self.in_slugs is not None

    def page_in(self, page):
        if page in (None, "", "*"): return True
        s = _pslug(page)
        if s in self.out_slugs: return False
        if self.in_slugs is not None and s in self.in_slugs: return True
        return True

    def slug_in(self, s):
        if s in self.out_slugs: return False
        return True


def load_scope(app):
    sc = _load(os.path.join(app, "exploration", "precrawl_scope.json")) or _load(os.path.join(app, "exploration", "scope.json")) or {}
    cap = (_load(os.path.join(app, "exploration", "cells_a3.json"), {}) or {}).get("capped") or {}
    ins = None; out = set(); src = []
    if isinstance(sc, dict) and sc and not sc.get("full"):
        ins = {_pslug(p) for p in sc.get("in_pages") or []}
        out |= {_pslug(p) for p in sc.get("out_pages") or []}
        src.append("precrawl_scope")
    if cap.get("out_pages"):
        out |= {_pslug(p) for p in cap.get("out_pages") or []}; src.append("cells_a3.capped")
    return Scope(ins, out, "+".join(src) or None)


def presence(app, Dd=None):
    if Dd is None:
        try:
            import derive_cells as D
            Dd = D.load(app)
        except Exception:
            Dd = None
    P = collections.defaultdict(set)
    for c in (getattr(Dd, "cells", None) or []):
        sp = _pslug(c.page)
        for k, v in (c.inv or {}).items():
            parts = str(k).split("|"); f = fam(parts[0]) if parts else None
            if len(parts) > 1 and parts[1].strip(): P[sp].add((f, parts[1].strip()))
            if isinstance(v, dict):
                nm = str(v.get("name") or "").strip()
                if nm: P[sp].add((f, nm))
                at = v.get("attrs") if isinstance(v.get("attrs"), dict) else {}
                for ak in ("id", "name", "key"):
                    x = str(at.get(ak) or "").strip()
                    if x: P[sp].add((f, x))
    cj = _load(os.path.join(app, "exploration", "census.json"), {})
    cen = cj.get("pages") if isinstance(cj, dict) else None
    for pg, e in (cen or {}).items():
        sp = U.slug(str(pg).replace("~", "/"))
        for u in (e or {}).get("units") or []:
            parts = str(u).split("|", 1)
            if len(parts) == 2 and parts[1].strip(): P[sp].add((fam(parts[0]), parts[1].strip()))
            elif parts[0].strip(): P[sp].add((None, parts[0].strip()))
    return P


def unit_families(app):
    out = collections.defaultdict(set)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    for v in C.values():
        cc = v.get("crawl_cell") or []
        if len(cc) >= 2:
            f = fam(str(cc[1]).split("|")[0])
            for uk in v.get("units") or []: out[uk].add(f)
    A = (_load(os.path.join(app, "exploration", "cells_a3.json"), {}) or {}).get("units") or {}
    for ck, uks in A.items():
        try: cc = json.loads(ck)
        except Exception: continue
        if isinstance(cc, list) and len(cc) >= 2:
            f = fam(str(cc[1]).split("|")[0])
            for uk in uks or []: out[uk].add(f)
    return out


class Presence:
    def __init__(self, app, Dd=None, scope=None):
        self.app = app
        self.P = presence(app, Dd)
        self.ufam = unit_families(app)
        self.scope = scope or load_scope(app)
        self.by_name = collections.defaultdict(set)
        self.by_lower = collections.defaultdict(set)
        for sp, toks in self.P.items():
            for f, n in toks:
                self.by_name[n].add((sp, f)); self.by_lower[n.lower()].add((sp, f))

    def families(self, unit):
        fs = {f for f in self.ufam.get(unit, ()) if f}
        if fs: return fs
        op = U.cell_op(U.parse_key(unit)[1])
        return {OP_FAMILY[op]} if op in OP_FAMILY else set()

    def pages_of(self, unit):
        _op, idv, _vc = U.parse_cell(U.parse_key(unit)[1])
        idv = str(idv or "").strip()
        if not idv: return None, "no_ident"
        fs = self.families(unit)
        if "mech" in fs: fs = set()
        def pick(hits): return {sp for sp, f in hits if not fs or f is None or f in fs}
        ex = pick(self.by_name.get(idv, ()))
        if ex: return ex, "exact"
        lo = pick(self.by_lower.get(idv.lower(), ()))
        if lo: return lo, "nocase"
        return set(), "unseen"

    def unit_scope(self, unit):
        pg = U.parse_key(unit)[0]
        if pg != "*":
            ok = self.scope.page_in(pg)
            return ok, ("page_in_scope" if ok else "page_out_of_scope"), None
        pages, how = self.pages_of(unit)
        if pages is None or not pages: return True, how, None
        ins = {sp for sp in pages if self.scope.slug_in(sp)}
        if ins: return True, "present_in_scope:%s" % how, ins
        return False, "only_out_of_scope_pages:%s" % how, set()


def _cfg_list(tc, k):
    v = (tc or {}).get(k)
    return list(v) if isinstance(v, list) else []


def nonsubst_spec(tc):
    tc = tc or {}
    sh = tc["heldout_shell_fields"] if isinstance(tc.get("heldout_shell_fields"), list) else (tc.get("shell_paths") or [])
    exact = {tc.get("page_field") or "page"} | {x for x in sh if not str(x).endswith("*")} | set(_cfg_list(tc, "nav_fields"))
    prefix = tuple(str(x)[:-1] for x in sh if str(x).endswith("*") and len(str(x)) > 1)
    exact |= set(_cfg_list(tc, "heldout_aux_fields"))
    pats = []
    for f, c in (tc.get("field_class") or {}).items():
        if c in ("presentation", "aux"):
            if any(ch in f for ch in "*?["): pats.append(f)
            else: exact.add(f)
    logic_pats = [f for f, c in (tc.get("field_class") or {}).items() if c == "logic"]
    return exact, prefix, pats, logic_pats


def is_nonsubst(tc, field, spec=None):
    exact, prefix, pats, logic_pats = spec or nonsubst_spec(tc)
    r = str(field or "").split("/")[0]
    if not r: return True
    fc = (tc or {}).get("field_class") or {}
    if fc.get(r) == "logic": return False
    if fc.get(r) in ("presentation", "aux"): return True
    if r in exact or (prefix and r.startswith(prefix)): return True
    if any(fnmatch.fnmatchcase(r, p) for p in pats) and not any(fnmatch.fnmatchcase(r, p) for p in logic_pats):
        return True
    return False


def no_substantive(tc, effect_fields, spec=None):
    ef = [f for f in effect_fields or [] if f]
    if not ef: return False
    spec = spec or nonsubst_spec(tc)
    return all(is_nonsubst(tc, f, spec) for f in ef)


def receipt_pages(app, receipt, page_field="page"):
    r = _load(os.path.join(app, receipt or "-"), {}) or {}
    s1 = r.get("s1") if isinstance(r.get("s1"), dict) else {}
    s2 = r.get("s2") if isinstance(r.get("s2"), dict) else {}
    return s1.get(page_field), s2.get(page_field)


def evidence_scope(app, scope, receipt, page_field="page"):
    p1, p2 = receipt_pages(app, receipt, page_field)
    if p1 is None and p2 is None: return "unknown"
    if p1 is not None and not scope.page_in(p1): return "out_receipt"
    return "in"
