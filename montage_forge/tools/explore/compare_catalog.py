#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, json, os, re, sys

import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]  # tools/{lib,explore,gates}
_HERE = os.path.dirname(os.path.abspath(__file__))
import heldout_common as H
from units import slug  # noqa: E402

CMP = {"state_pages": True,
       "selector_id": True,
       "user_data": True,
       "a7_sysmenu": True,
       "page_retry": True,
       "decamel": True,
       "any_class": True,
       "fields_map": True}
CHOICE_OP = re.compile(r"(^|_)(choose|choice|pick|rank|vote|answer|radio|option|select)(_|$)")

NONCONTROL = re.compile(r"^(reload|page_reload|scroll|undo|redo|key|keys|keypress|hotkey|shortcut|press|wait|sleep|home|back|forward|"
                        r"goto|go_to|open|open_page|page_open|library_open|nav|nav_\w+|navigate|tab|switch_tab|select_tab|focus|"
                        r"hover|blur|refresh|restart|relaunch|close_app|launch|enter|leave|return|\w+_return\w*|\w+_open|\w+_close|modal_close|"
                        r"code_close|zoom|resize|wait_\w+)$")
INPUT_OP = re.compile(r"set|type|text|input|fill|edit|paste|url|field|write|append|body|script|query|value|name|title|note|rename|"
                      r"entry|enter_|formula|prop_set|kv_|header|param|search|filter|find|replace|editor", re.I)
MECH_WORDS = ["copy", "download", "fav", "sample", "upload", "clear", "reset", "print", "share", "swap", "save", "export", "import",
              "theme", "load", "example"]
SUBMIT_SYNS = ["submit", "convert", "encode", "decode", "calculate", "compute", "run", "go", "generate", "execute", "format", "beautify",
               "minify", "validate", "send", "apply", "ok", "check", "solve", "count"]


def words(s):
    x = str(s or "")
    if CMP.get("decamel", True):
        x = re.sub(r"([a-z])([A-Z])", r"\1 \2", x)
    return set(re.findall(r"[a-z0-9一-鿿]+", x.lower()))


def fuzzy(x, label):
    if x is None:
        return False
    wx, wl = words(x), words(label)
    if wx and wx <= wl:
        return True
    sx, sl = slug(x), slug(label)
    return len(sx) >= 3 and len(sl) >= 3 and (sx in sl or sl in sx)


def fam(v):
    m = re.match(r"^([^\d]*?)[\s\-_]*\d", v)
    return (m.group(1).strip() + "#") if m else v


def map_pages(cat_pages, R):
    canon = getattr(R, "page_canon", {}) or {}
    dpages = sorted({(c[0].split("@")[0] if CMP["state_pages"] else c[0]) for c in R.cells if c[0] != "*"})
    out = {}
    alias = _page_alias(R) if CMP["fields_map"] else {}
    for cp in cat_pages:
        s = slug(cp)
        if cp in alias or s in alias:
            out[cp] = (alias.get(cp) or alias.get(s), "alias"); continue
        if s in canon:
            out[cp] = (canon[s], "exact"); continue
        best, bl = None, 0
        for dp in dpages:
            if len(s) >= 3 and (s in dp or dp in s):
                ov = min(len(s), len(dp))
                if ov > bl:
                    best, bl = dp, ov
        if best:
            out[cp] = (canon.get(best, best), "substr"); continue
        if len(dpages) == 1:
            out[cp] = (dpages[0], "single"); continue
        out[cp] = (None, "fallback")
    return out


def _arg_clean(arg):
    if arg and arg.startswith("[") and arg.endswith("]"):
        xs = re.findall(r"'([^']*)'|\"([^\"]*)\"", arg)
        xs = [a or b for a, b in xs]
        if xs:
            arg = xs[-1]
    return re.sub(r"\[\d+\]$", "", arg) if arg else arg


def compare(R, catalog, tc=None):
    pages = (catalog or {}).get("pages") or {}
    pmap = map_pages(pages, R)
    by_page = collections.defaultdict(list)
    for c in R.cells:
        by_page[c[0]].append(c)
        if CMP["state_pages"] and "@" in c[0]:
            by_page[c[0].split("@")[0]].append(c)
    fmap = _fields_map(R) if CMP["fields_map"] else {}
    allc = list(R.cells)
    res = collections.Counter()
    detail = collections.defaultdict(list)
    hit = set()
    for cp, p in pages.items():
        dp, how = pmap[cp]
        res["page_" + how] += 1
        cand = (by_page.get(dp, []) + by_page.get("*", [])) if dp else allc
        ops = p.get("ops") or {}
        for cell in H.page_cells(p, tc):
            op = H.cell_op(cell)
            arg = _arg_clean(cell.split(":", 1)[1]) if ":" in cell else None
            st, matched = _match(op, arg, cell, cand, ops, R.ids if hasattr(R, "ids") else {})
            if CMP["a7_sysmenu"] and (re.match(r"^(system_menu|sysmenu|window_menu|titlebar|window_ctl|win_ctl)$", op) or
                                      (arg and re.fullmatch(r"(minimi[sz]e|maximi[sz]e|restore|close window|move|size)", arg.strip().lower()))):
                st, matched = "noncontrol", []
                res["a7:sysmenu"] += 1
            if st != "recalled" and st != "noncontrol" and CMP["page_retry"] and how == "substr":
                st3, m3 = _match(op, arg, cell, allc, ops, R.ids if hasattr(R, "ids") else {})
                if st3 == "recalled":
                    st, matched = st3, m3; _STRICT[0] = False
                    res["a3:page_retry"] += 1
            if st != "recalled" and st != "noncontrol":
                st2, m2, strict2, how2 = _match_a3(op, arg, cell, cand, R, fmap)
                if st2 == "recalled":
                    st, matched = st2, m2; _STRICT[0] = strict2
                    res["a3:" + how2] += 1
                    if len(detail["a3:" + how2]) < 400:
                        detail["a3:" + how2].append("%s/%s -> %s" % (cp, cell, "|".join(map(str, m2[0])) if m2 else ""))
            res[st] += 1
            if st == "recalled" and _STRICT[0]:
                res["recalled_strict"] += 1
            for m in matched:
                hit.add(m)
            if st != "recalled" and len(detail[st]) < 400:
                detail[st].append("%s/%s" % (cp, cell))
    mapped_pages = {v[0] for v in pmap.values() if v[0]}
    denom = [c for c in R.cells if c[0] in mapped_pages]
    n_hit = sum(1 for c in denom if c in hit)
    rec_den = res["recalled"] + res["not_recalled"]
    total = sum(res[k] for k in ("recalled", "not_recalled", "unmappable", "noncontrol"))
    return {"cat_cells": total, "recalled": res["recalled"], "not_recalled": res["not_recalled"], "unmappable": res["unmappable"],
            "noncontrol": res["noncontrol"], "recall": res["recalled"] / rec_den if rec_den else None,
            "recalled_strict": res["recalled_strict"], "recall_strict": res["recalled_strict"] / rec_den if rec_den else None,
            "unmappable_ratio": res["unmappable"] / total if total else None,
            "derived_on_cat_pages": len(denom), "derived_hit": n_hit, "hit_rate": n_hit / len(denom) if denom else None,
            "page_map": {k: res["page_" + k] for k in ("alias", "exact", "substr", "single", "fallback")},
            "a3_gain": {k[3:]: v for k, v in res.items() if k.startswith("a3:")},
            "a7_sysmenu_noncontrol": res["a7:sysmenu"],
            "detail": dict(detail)}


def _seen(ops, op, keys=("field", "id", "label", "name", "key", "col", "item")):
    a = ((ops.get(op) or {}).get("args") or {})
    out = []
    for k in keys:
        v = a.get(k)
        if isinstance(v, dict):
            out += [str(x) for x in (v.get("seen") or []) if x not in (None, "")]
    return out


_STRICT = [False]


def _match(op, arg, cell, cand, ops, ids=None):
    _STRICT[0] = False
    st, m, strict = _match0(op, arg, cell, cand, ops, ids or {})
    _STRICT[0] = strict and st == "recalled"
    return st, m


def _match0(op, arg, cell, cand, ops, ids):
    if NONCONTROL.match(op) and not arg:
        return "noncontrol", [], False
    cls = lambda c: c[1].split("|")[0]
    lab0 = lambda c: c[1].split("|", 1)[1] if "|" in c[1] else c[1]
    lab = lambda c: " ".join([lab0(c)] + sorted(ids.get((c[0], c[1]), ()))[:6])
    if op == "select" and arg and "=" in arg:
        sid, val = arg.split("=", 1)
        v = val.strip().lower()
        sels = [c for c in cand if cls(c) in ("select", "option", "radio")]
        good = [c for c in sels if str(c[2]).lower() == v or c[2] == fam(v) or fuzzy(v, str(c[2]).lower()) or (cls(c) != "select" and fuzzy(v, lab0(c)))]
        if good:
            pref = [c for c in good if sid not in ("None", "") and fuzzy(sid, lab(c))]
            return "recalled", (pref or good)[:1], True
        merged = [c for c in sels if c[2] in ("<enum>", "-")]
        if merged:
            pref = [c for c in merged if sid not in ("None", "") and fuzzy(sid, lab(c))]
            return "recalled", (pref or merged)[:1], False
        return "not_recalled", [], False
    if op in ("select", "radio", "check", "toggle", "live", "checkbox", "switch"):
        want = {"select": ("select", "option", "radio"), "radio": ("radio", "option", "select"),
                "check": ("checkbox",), "toggle": ("checkbox", "button"), "live": ("checkbox", "button"),
                "checkbox": ("checkbox",), "switch": ("checkbox", "button")}[op]
        same = [c for c in cand if cls(c) in want]
        key = arg or (op if op == "live" else None)
        pref = [c for c in same if key and (fuzzy(key, lab(c)) or fuzzy(key.replace("_", " "), lab(c)))]
        if pref:
            return "recalled", pref, True
        if same:
            return "recalled", same[:1], not key
        return "not_recalled", [], False
    mw = next((w for w in MECH_WORDS if w in op), None)
    if mw:
        m = [c for c in cand if (cls(c) in ("mech", "button", "menu", "input") and mw in lab(c).lower())]
        if m:
            return "recalled", m[:1], True
        if op in ("upload", "submit_file"):
            m = [c for c in cand if cls(c) == "input" and re.search(r"file|upload|select a file|choose", lab(c))]
            if m:
                return "recalled", m[:1], True
        return "not_recalled", [], False
    if arg:
        a2 = arg.replace("_", " ")
        m = [c for c in cand if fuzzy(a2, lab(c)) or fuzzy(arg, lab(c)) or (c[2] not in ("-", "<enum>") and fuzzy(a2, c[2]))]
        if m:
            return "recalled", m[:1], True
        if INPUT_OP.search(op):
            inp = [c for c in cand if cls(c) == "input"]
            if inp:
                return "recalled", inp[:1], False
        return "not_recalled", [], False
    if INPUT_OP.search(op):
        inp = [c for c in cand if cls(c) in ("input",)] or [c for c in cand if cls(c) in ("select",)]
        if inp:
            seen = _seen(ops, op)
            m = [c for c in inp if any(fuzzy(x, lab(c)) or fuzzy(x.replace("_", " "), lab(c)) for x in seen)]
            return "recalled", (m or inp[:1]), bool(m) or not seen
        return "not_recalled", [], False
    ow = [w for w in re.split(r"[_\W]+", op.lower()) if len(w) >= 2]
    syn = set(ow) | (set(SUBMIT_SYNS) if op in ("submit", "calculate", "convert", "run", "go") else set())
    m = [c for c in cand if cls(c) in ("button", "menu", "mech", "checkbox", "option", "radio") and (words(lab(c)) & syn)]
    if m:
        exact = [c for c in m if words(lab0(c)) & set(ow)]
        return "recalled", (exact or m)[:1], bool(exact)
    if op in ("submit", "calculate", "convert", "send", "run", "generate", "execute", "solve"):
        return "not_recalled", [], False
    anyw = [c for c in cand if words(lab(c)) & set(ow)]
    if anyw:
        return "recalled", anyw[:1], False
    return "unmappable", [], False


def _fields_map(R):
    fp = getattr(R, "fields_path", None)
    if not fp or not os.path.exists(fp):
        return {}
    try:
        f = json.load(open(fp, encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for op, e in ((f.get("op_controls") or {}).items()):
        cells = [tuple(x[:2]) for x in (e.get("cells") or []) if isinstance(x, (list, tuple)) and len(x) >= 2]
        if e.get("status") in ("confirmed", "agent") and cells:
            out[op] = cells
    return out


_SEL_ID = re.compile(r"#([A-Za-z][\w\-]{1,60})")


def _match_a3(op, arg, cell, cand, R, fmap):
    cls = lambda c: c[1].split("|")[0]
    ids = getattr(R, "ids", {}) or {}
    if fmap and op in fmap:
        keys = set(fmap[op])
        m = [c for c in cand if (c[0], c[1]) in keys or ("*", c[1]) in keys]
        if m:
            return "recalled", m[:1], True, "fields_map"
    if CMP["any_class"] and arg and op in ("select", "radio", "check", "toggle", "checkbox", "switch", "live") and "=" not in arg:
        a2 = arg.replace("_", " ")
        m = [c for c in cand if cls(c) not in ("mech",) and (fuzzy(a2, c[1].split("|", 1)[-1]) or fuzzy(arg, c[1].split("|", 1)[-1]))]
        if m:
            return "recalled", m[:1], True, "any_class"
    if CMP["selector_id"] and arg and "#" in arg:
        want = [x.lower() for x in _SEL_ID.findall(arg)]
        if want:
            last = want[-1]
            simple = bool(re.fullmatch(r"\s*#[\w\-]+\s*", arg))
            for c in cand:
                pool = {x.lower() for x in ids.get((c[0], c[1]), ())} | {c[1].split("|", 1)[-1].replace("id:", "").lower()}
                if last in pool or any(last == re.sub(r"^#|^id:", "", x) for x in pool):
                    return "recalled", [c], simple, "selector_id"
    if CMP["selector_id"] and arg and re.search(r"[#\[]", arg):
        last_seg = re.split(r"\s*[> ]\s*(?![^\[]*\])", arg.strip())[-1]
        toks = _SEL_ID.findall(last_seg) + re.findall(r"=\s*\"?([^\]\"]+)\"?\]", last_seg)
        if toks:
            ws = set()
            for t in toks:
                ws |= {w.lower() for w in re.findall(r"[A-Z]?[a-z]+", re.sub(r"[_\-]", " ", t))}
            ws = {w for w in ws if len(w) >= 4 and w not in ("button", "toggle", "input", "output", "panel", "select", "container", "modal", "dismiss", "dropdown", "main", "tools", "tool", "textarea", "component", "action")}
            if ws:
                for c in cand:
                    lw = set(re.findall(r"[a-z0-9]+", c[1].split("|", 1)[-1].lower()))
                    if ws & lw:
                        return "recalled", [c], False, "selector_words"
    if CMP["user_data"] and arg and CHOICE_OP.search(op):
        vocab = getattr(R, "data_vocab", set()) or set()
        a0 = arg.strip().lower()
        m = [c for c in cand if cls(c) in ("radio", "option", "select", "button", "data", "menu", "checkbox")
             and (c[2] == "<data>" or c[1].endswith("|<data>"))]
        if m and (a0 in vocab or re.search(r"(^|_)(choose|rank|vote|answer)(_|$)", op)):
            return "recalled", m[:1], a0 in vocab, "user_data"
    return "not", [], False, ""


def _page_alias(R):
    fp = getattr(R, "fields_path", None)
    if not fp or not os.path.exists(fp):
        return {}
    try:
        return {k: v for k, v in (json.load(open(fp, encoding="utf-8")).get("page_alias") or {}).items() if isinstance(v, str) and v}
    except Exception:
        return {}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Reconcile catalog against derived Stage-1 feature cells.")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--cells", default="exploration/cells_a3.json", help="Derived cells JSON path")
    a = ap.parse_args()
    cp = a.cells if os.path.isabs(a.cells) else os.path.join(a.app, a.cells)
    if not os.path.isfile(cp):
        print("compare_catalog: cells file not found: %s" % cp, file=sys.stderr)
        sys.exit(2)
    data = json.load(open(cp, encoding="utf-8"))
    cells = data.get("cells") if isinstance(data, dict) else data
    print(json.dumps({"cells_file": cp, "n_cells": len(cells or [])}, ensure_ascii=False))
