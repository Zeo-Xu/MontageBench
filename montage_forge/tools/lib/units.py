#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, re

IDENT_KEYS = ("id", "field", "label", "mode", "item", "cmd", "col", "type")
SWITCH_VALUES = ("true", "false", "on", "off", "toggle")
OPTION_OPS = ("select",)
SEP = "::"
MECH = "*mech*"
VERSION = "units/1.0"

_ESC = {"=": "%3D", ",": "%2C"}
_UNESC = re.compile(r"%(3D|2C)")


def _str(x):
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x)


def esc(x, chars="=,"):
    return "".join(_ESC[ch] if ch in chars and ch in _ESC else ch for ch in _str(x))


def unesc(s):
    return _UNESC.sub(lambda m: {"3D": "=", "2C": ","}[m.group(1)], s or "")


def is_switch(v):
    return isinstance(v, bool) or (isinstance(v, str) and v.strip().lower() in SWITCH_VALUES)


def _scalar(v):
    return isinstance(v, (str, int, float)) and not isinstance(v, bool)


DATA = "<data>"


def ident_pair(args, keys=IDENT_KEYS, op=None, fields=None):
    a = args or {}
    da = ((fields or {}).get("data_args") or {}).get(op) if op is not None else None
    for k in keys:
        v = a.get(k)
        if _scalar(v) and v != "": return (k, DATA) if da and k in da else (k, v)
    return None, None


def ident(args, keys=IDENT_KEYS, op=None, fields=None):
    return ident_pair(args, keys, op, fields)[1]


def value_class(page, op, idv, value, fields=None):
    vc = (fields or {}).get("value_classes") or {}
    if not vc: return value
    c = cell_str(op, idv)
    for k in ("%s%s%s" % (page, SEP, c), "*%s%s" % (SEP, c)):
        e = vc.get(k)
        if isinstance(e, dict):
            m = e.get("map") or {}
            if str(value) in m: return m[str(value)]
            if e.get("default"): return e["default"]
    return value


def vclass_used(step, page=None, fields=None, option_ops=OPTION_OPS):
    op = step.get("op"); a = step.get("args") or {}
    if op not in option_ops: return None
    v = a.get("value")
    if not _scalar(v) or v == "" or is_switch(v): return None
    return str(value_class(page, op, ident(a), v, fields))


def vclass_measured(step, kinds=None, free_args=None, page=None, fields=None):
    if kinds is None: return vclass_used(step, page, fields)
    op = step.get("op"); a = step.get("args") or {}
    ik, idv = ident_pair(a, op=op, fields=fields)
    free = set((free_args or {}).get(op) or [])
    parts = []
    for k in sorted(a):
        v = a[k]
        if k == ik or k in free or k.startswith("value@") or is_switch(v): continue
        kd = kinds.get((op, k)) or set()
        if "enum" in kd and isinstance(v, (str, int, float)) and not (isinstance(v, str) and len(v) > 60):
            if k == "value" and op in OPTION_OPS: v = value_class(page, op, idv, v, fields)
            parts.append((k, v))
    if not parts: return None
    if len(parts) == 1 and parts[0][0] == "value": return _str(parts[0][1])
    return ",".join("%s=%s" % (esc(k), esc(v)) for k, v in parts)


def cell_str(op, idv=None, vclass=None, vclass_escaped=False):
    s = str(op or "")
    if idv is not None and idv != "": s += ":" + esc(idv, "=")
    if vclass is not None and vclass != "": s += "=" + (vclass if vclass_escaped else _str(vclass))
    return s


def parse_cell(c):
    c = str(c or "")
    m = re.match(r"^([^:=]*)(?::([^=]*))?(?:=(.*))?$", c, re.S)
    if not m: return c, None, None
    op, idv, vc = m.group(1), m.group(2), m.group(3)
    return op, (unesc(idv) if idv is not None else None), vc


def cell_op(c):
    return parse_cell(c)[0]


def key(page, cell):
    return "%s%s%s" % (page, SEP, cell)


def parse_key(k):
    k = str(k or "")
    if SEP in k:
        pg, _, c = k.partition(SEP); return pg, c
    pg, _, c = k.partition("/"); return pg, c


def check_keys(xs, where="cells_missing"):
    bad = [x for x in (xs or []) if not (isinstance(x, str) and SEP in x and all(p.strip() for p in x.split(SEP, 1)))]
    if bad: raise ValueError("%s 必须是「页%s格」单位键,混进了 %d 个非单位键:%s" % (where, SEP, len(bad), bad[:6]))
    return xs or []


def coarse(c):
    op, idv, vc = parse_cell(c)
    return cell_str(op, idv, vc if op in OPTION_OPS else None, vclass_escaped=True)


def control(c):
    op, idv, _ = parse_cell(c)
    return cell_str(op, idv)


def control_cell(step, fields=None):
    return cell_str(step.get("op"), ident(step.get("args") or {}, op=step.get("op"), fields=fields))


def used_cells(step, page=None, fields=None):
    out = [control_cell(step, fields)]
    vc = vclass_used(step, page, fields)
    if vc is not None: out.append(cell_str(step.get("op"), ident(step.get("args") or {}, op=step.get("op"), fields=fields), vc))
    return list(dict.fromkeys(out))


def measured_cell(step, kinds=None, free_args=None, page=None, fields=None):
    return cell_str(step.get("op"), ident(step.get("args") or {}, op=step.get("op"), fields=fields), vclass_measured(step, kinds, free_args, page, fields), vclass_escaped=True)


def unit_of_step(step, page, kinds=None, free_args=None, fields=None):
    return key(page, measured_cell(step, kinds, free_args, page, fields))


def catalog_kinds(cat):
    kinds = {}
    for pg in ((cat or {}).get("pages") or {}).values():
        for op, o in (pg.get("ops") or {}).items():
            for k, v in (o.get("args") or {}).items():
                if isinstance(v, dict) and not k.startswith("value@"): kinds.setdefault((op, k), set()).add(v.get("kind"))
    return kinds


def catalog_cells(p, drop=(), fields=None, page=None):
    drop = set(drop or ())
    out = [c for c in p.get("controls") or [] if cell_op(c) not in drop]
    for op in OPTION_OPS:
        if op in drop: continue
        for k, ak in ((((p.get("ops") or {}).get(op) or {}).get("args")) or {}).items():
            if not k.startswith("value@"): continue
            idv = k[6:]; idv = None if idv in ("None", "") else idv
            for v in (ak or {}).get("seen") or []:
                if not _scalar(v) or v == "" or is_switch(v): continue
                out.append(cell_str(op, idv, str(value_class(page, op, idv, v, fields))))
    return list(dict.fromkeys(out))


def steps_used(steps, pages, fields=None):
    out = []
    for i, st in enumerate(steps or []):
        pg = pages[i] if i < len(pages or []) else None
        out += [(pg, c) for c in used_cells(st, pg, fields)]
    return out


def norm_words(s):
    x = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))
    return [w for w in re.findall(r"[a-z0-9]+", x.lower()) if w]


def slug(s):
    return re.sub(r"[^0-9a-z一-鿿]+", "", str(s or "").lower())


def page_alias(fields):
    fwd = {k: v for k, v in ((fields or {}).get("page_alias") or {}).items() if isinstance(v, str) and v}
    rev = {}
    for k, v in fwd.items(): rev.setdefault(v, []).append(k)
    return fwd, rev


def step_pages_of(derived_page, fields=None, step_pages=()):
    _, rev = page_alias(fields)
    base = str(derived_page).split("@")[0]
    hit = [x for x in rev.get(derived_page) or [] if not (x == derived_page and base != derived_page)]
    if hit: return hit
    if base in rev: return list(rev[base])
    hit = [sp for sp in step_pages or () if slug(sp) in (slug(derived_page), slug(base))]
    return hit or [derived_page]


def step_page_of(derived_page, fields=None, step_pages=()):
    return step_pages_of(derived_page, fields, step_pages)[0]


def ctrl_units(page, ctrl_key, vclass="-", fields=None, step_pages=()):
    out = []
    oc = (fields or {}).get("op_controls") or {}
    sps = ["*"] if page == "*" else step_pages_of(page, fields, step_pages)

    def hit(lst):
        for x in lst or []:
            if not isinstance(x, (list, tuple)) or len(x) < 2: continue
            if x[1] == ctrl_key and (x[0] in ("*", page) or x[0] == str(page).split("@")[0]) and (len(x) < 3 or x[2] in ("-", None, vclass)):
                return True
        return False

    for op, e in oc.items():
        if not isinstance(e, dict) or e.get("status") in ("noncontrol", "no_control", "todo"): continue
        ids = e.get("idents") or {}
        for idv, lst in ids.items():
            if hit(lst):
                vc = None if vclass in ("-", "<enum>", "<data>", None) or op not in OPTION_OPS else vclass
                out += [key(sp, cell_str(op, idv, vc)) for sp in sps]
                if vc is not None: out += [key(sp, cell_str(op, idv)) for sp in sps]
        if hit(e.get("cells")):
            vc = None if vclass in ("-", "<enum>", "<data>", None) or op not in OPTION_OPS else vclass
            out += [key(sp, cell_str(op, None, vc)) for sp in sps]
    return list(dict.fromkeys(out))


CELL_NAME_RE = re.compile(r"^(?P<surf>.*)__(?P<E>E\d+)_(?P<P>P\d+)$", re.S)


def page_to_surface(page):
    s = str(page).replace("%", "%25")
    s = re.sub(r"(?<=_)_", "%5F", s)
    return s.replace("/", "~")


def surface_to_page(surf):
    s = str(surf).replace("__", "/").replace("~", "/")
    return s.replace("%5F", "_").replace("%7E", "~").replace("%25", "%")


def cell_name(page, e, p):
    return "%s__%s_%s" % (page_to_surface(page), e, p)


def parse_cell_name(name):
    n = os.path.basename(str(name))
    for suf in (".meta.json", ".jsonl", ".json"):
        if n.endswith(suf): n = n[: -len(suf)]; break
    m = CELL_NAME_RE.match(n)
    if m: return surface_to_page(m.group("surf")), m.group("E"), m.group("P")
    return (n.split("__", 1)[0] if "__" in n else n), None, None


def cell_page(name):
    return parse_cell_name(name)[0]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="MontageForge unified unit-key helper.")
    ap.add_argument("--parse", metavar="KEY", help="Parse a unit key (<page>::<cell>) into components")
    ap.add_argument("--parse-cell", metavar="CELL", help="Parse a crawl cell name (<surface>__<E>_<P>)")
    a = ap.parse_args()
    if a.parse:
        print(json.dumps({"key": a.parse, "parts": list(parse_key(a.parse))}, ensure_ascii=False))
    elif a.parse_cell:
        print(json.dumps({"cell": a.parse_cell, "parts": list(parse_cell_name(a.parse_cell))}, ensure_ascii=False))
    else:
        print(json.dumps({"version": VERSION, "sep": SEP}, ensure_ascii=False))
