#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic field-type comparators for MontageBench (exact, text, ws, num, json, css_color, prefix, casefold_eq)."""
import collections, json, re
from decimal import Decimal, InvalidOperation

VERSION = "1.0"
REGISTRY_NAME = "comparators.py"
OPTIONS = {"v_edge_blank_lines": "strip", "layout_fold_read_layer": True, "input_box_edge_ws": "strip"}

class _State(object):
    __slots__ = ("name",)
    def __init__(self, name): self.name = name
    def __repr__(self): return self.name
    def __bool__(self): raise TypeError("5-state sentinel %s cannot be coerced to bool" % self.name)

ABSENT = _State("ABSENT")
UNREAD = _State("UNREAD")
PASS, FAIL, ERROR = True, False, "ERROR"


class CmpError(Exception):
    pass


def is_state(v): return v is ABSENT or v is UNREAD


def state_name(v):
    if v is ABSENT: return "ABSENT"
    if v is UNREAD: return "UNREAD"
    if v is None: return "null"
    if isinstance(v, list) and not v: return "[]"
    return "value"


def jsonable(v):
    if is_state(v): return {"__state__": v.name}
    return v


def read5(snap, path):
    if snap is None or snap is UNREAD or not isinstance(snap, dict) or not snap: return UNREAD
    p = str(path if path is not None else "")
    ur = snap.get("_unread")
    if ur is True: return UNREAD
    if isinstance(ur, (list, tuple, set)) and (p in ur or p.split("/")[0] in ur): return UNREAD
    cur = snap
    for k in p.split("/"):
        if isinstance(cur, list):
            try: i = int(k)
            except (TypeError, ValueError): return ABSENT
            if not (-len(cur) <= i < len(cur)): return ABSENT
            cur = cur[i]
        elif isinstance(cur, dict):
            if k not in cur: return ABSENT
            cur = cur[k]
        else:
            return ABSENT
        if isinstance(cur, dict) and "__unread__" in cur and len(cur) <= 2: return UNREAD
    return cur


def _unread_note(snap, path):
    cur = snap
    try:
        for k in str(path or "").split("/"):
            if isinstance(cur, dict) and "__unread__" in cur and len(cur) <= 2:
                return str(cur["__unread__"])[:300]
            if isinstance(cur, list):
                i = int(k)
                if not (-len(cur) <= i < len(cur)): return None
                cur = cur[i]
            elif isinstance(cur, dict):
                if k not in cur: return None
                cur = cur[k]
            else:
                return None
        if isinstance(cur, dict) and "__unread__" in cur and len(cur) <= 2:
            return str(cur["__unread__"])[:300]
    except Exception:
        return None
    return None


_ZW_LEGACY = re.compile("[\u200b\u200c\u200d\ufeff]")


def legacy_norm_str(s, mode):
    if mode == "exact": return s
    s = _ZW_LEGACY.sub("", s.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " "))
    s = "\n".join(l.rstrip() for l in s.split("\n")).strip("\n")
    if mode == "ws": s = re.sub(r"\s+", " ", s).strip()
    if mode == "num":
        t = s.strip().replace(",", "")
        try: return float(t)
        except ValueError: return s
    return s


def legacy_norm_value(v, mode="text"):
    if mode == "exact": return v
    if isinstance(v, str): return legacy_norm_str(v, mode)
    if isinstance(v, list):
        out = [legacy_norm_value(x, mode) for x in v]
        while out and out[-1] in ("", None): out.pop()
        return out
    if isinstance(v, dict): return {k: legacy_norm_value(x, mode) for k, x in v.items()}
    if mode == "num" and isinstance(v, (int, float)) and not isinstance(v, bool): return float(v)
    return v


def _key(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def legacy_rb_value(observed, op, expected, mode):
    o, e = legacy_norm_value(observed, mode), (legacy_norm_value(expected, mode) if op not in ("re", "len_eq", "in") else expected)
    try:
        if op == "eq": return o == e
        if op == "ne": return o != e
        if op == "contains":
            if isinstance(o, list): return e in o
            return o is not None and str(e) in str(o)
        if op == "not_contains":
            if e in ("", None, []): return False
            if isinstance(o, list): return e not in o
            return o is None or str(e) not in str(o)
        if op == "set_eq": return sorted(_key(x) for x in (o or [])) == sorted(_key(x) for x in (e or []))
        if op == "in": return o in [legacy_norm_value(x, mode) for x in (expected or [])]
        if op == "ge": return o >= e
        if op == "le": return o <= e
        if op == "is_null": return observed is None
        if op == "not_null": return observed is not None
        if op == "re":
            rx = re.compile(expected)
            if isinstance(o, list): return bool(o) and all(isinstance(x, str) and rx.fullmatch(x) for x in o)
            return isinstance(o, str) and rx.fullmatch(o) is not None
        if op == "len_eq":
            if isinstance(o, list): return len(o) == int(expected)
            if isinstance(o, str): return len([l for l in o.split("\n") if l.strip()]) == int(expected)
            return False
    except Exception: return False
    return False


DECL_FLAGS = ("input_box", "unit_label", "name_text", "indent_tab_width", "delimited", "empty_select", "paragraphs", "precision_sensitive",
              "zero_width_semantic", "icon_glyphs", "icon_glyphs_inline", "channel", "list_ordered", "keep_trailing_ws", "setting_like",
              "quote_fold", "html_unescape", "strip_prefix", "char_map", "invisible_strip", "newline_as_space", "nfkc_nows", "line_number_col",
              "transparent_white", "dict_common_keys",
              "b1_steps", "icon_glyphs_eat_space", "list_join_ws", "reader_rejoin", "list_join_as_space", "card_layout_split", "upper_fold")

APP_FIELD_PATCHES = [
    (r"^codebeautify", {"output": {"zero_width_semantic": True}, "clipboard": {"zero_width_semantic": True}},
     "codebeautify: preserve semantic ZWJ sequences in output and clipboard"),
    (r"^acetext", {"dlg": {"keep_trailing_ws": True}},
     "acetext: preserve meaningful trailing space in dialog prefix inputs"),
    (r"^calculator_net", {"fields": {"cmp": "num"}},
     "calculator_net: numeric comparison for calculator form inputs"),
    (r"^acetext", {"names": {"list_ordered": True}, "shown": {"list_ordered": True}}, "acetext: ordered snippet lists"),
    (r"^calculator_net", {"result": {"list_ordered": True}}, "calculator_net: ordered result lines"),
    (r"^codebeautify", {"outputLines": {"list_ordered": True}}, "codebeautify: ordered output lines"),
    (r"^obsidian", {"base/header": {"list_ordered": True}, "tagsPane": {"list_ordered": True}}, "obsidian: ordered base header and tags pane"),
]


def app_key(app):
    import os
    return os.path.basename(os.path.abspath(str(app))).lower() if app else ""


APP_FIELD_PATCHES_B1 = []
def _load_b1():
    import os as _os, json as _json
    f = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "comparator_patches.json")
    if _os.path.exists(f):
        for r in _json.load(open(f, encoding="utf-8")): APP_FIELD_PATCHES_B1.append((r["rx"], r["patch"], r["why"]))
_load_b1()


def app_patches(app):
    k = app_key(app)
    return [(why, pat) for rx, pat, why in list(APP_FIELD_PATCHES) + list(APP_FIELD_PATCHES_B1) if k and re.search(rx, k)]
MODE_MAP = {"exact": "exact", "text": "text", "ws": "ws", "num": "num"}

DISABLED = {
    "ws_insensitive": "disabled: stripping all whitespace hides indentation/newline differences",
    "token_contains": "disabled: token substring matching hides structural differences",
    "drop_extra_keys": "disabled: dropping extra observed dict keys is disallowed",
    "list_drop_items": "disabled: dropping list items by blocklist is disallowed",
    "ocr_fragments_ordered": "disabled: OCR substring matching is disallowed",
}
GENERATION_SIDE = {
    "dict_keys_norm": "scoped to modified keys only",
    "dict_drop_keys": "scoped to modified keys only",
}


def map_legacy(name, args=None):
    args = dict(args or {})
    if name in DISABLED: return "disabled", DISABLED[name]
    if name in GENERATION_SIDE: return "generation", GENERATION_SIDE[name]
    if name == "sup_sub_digits": return "flags", {"unit_label": True}
    if name == "json_parsed_eq": return "cmp", {"cmp": "json"}
    if name == "num_currency": return "cmp", {"cmp": "num"}
    if name == "prefix_before_ellipsis": return "cmp", {"cmp": "prefix"}
    if name == "empty_equiv": return "flags", {"empty_select": True}
    if name == "ws_collapse_lines" and OPTIONS["layout_fold_read_layer"]:
        return "flags", {"cmp": "text", "layout_fold": {"join_before": list(args.get("join_before") or []), "glyphs": list(args.get("glyphs") or [])}}
    if name == "trim_ws": return "flags", {"cmp": "text", "input_box": True}
    if name == "ws_collapse_lines": return "cmp", {"cmp": "text"}
    if name == "strip_icon_glyphs": return "flags", {"icon_glyphs": list(args.get("glyphs") or ["×", "⧉"]), "icon_glyphs_inline": bool(args.get("inline"))}
    if name == "hex_color_ci": return "cmp", {"cmp": "css_color"}
    if name in COMPARATORS: return "cmp", {"cmp": name, "args": args}
    raise CmpError("comparator %r is not in the registry or legacy mapping" % (name,))


class FieldDecls(object):
    def __init__(self, tc=None, overrides=None, app=None):
        tc = tc or {}
        self.default = MODE_MAP.get(tc.get("field_cmp_default") or "text", "text")
        self.table = {}; self.notes = []
        for k, m in (tc.get("field_cmp") or {}).items():
            self._merge(k, {"cmp": MODE_MAP.get(m, m), "_src": "field_cmp"})
        for k, spec in (tc.get("field_cmp_v2") or {}).items():
            nm, ar = (spec, {}) if isinstance(spec, str) else (spec.get("name"), spec.get("args") or {})
            kind, pay = map_legacy(nm, ar)
            if kind in ("cmp", "flags"): self._merge(k, dict(pay, _src="field_cmp_v2:" + nm))
            else: self.notes.append({"field": k, "legacy": nm, "status": kind, "why": pay})
        self.b1 = []
        for k, d in (tc.get("field_decl") or {}).items():
            if isinstance(d, dict) and "b1" in d: d = dict(d); self._add_b1(k, d.pop("b1"))
            self._merge(k, dict(d, _src="field_decl"))
        for k, d in (overrides or {}).items():
            self._merge(k, dict(d))
        self.app_patches = []
        for why, pat in app_patches(app):
            for k, d in pat.items():
                d = dict(d)
                if "b1" in d:
                    self._add_b1(k, d.pop("b1")); self.app_patches.append({"field": k, "patch": {"b1": True}, "why": why})
                    if not d: continue
                un = d.pop("_unset", None) or []
                self._merge(k, dict(d, _src="app_patch"))
                for x in un: (self.table.get(k) or {}).pop(x, None)
                self.app_patches.append({"field": k, "patch": dict(d, **({"_unset": un} if un else {})), "why": why})

    def _add_b1(self, k, rule):
        p, _, pg = str(k).partition("@")
        self.b1.append((_segs(p), pg if pg else None, dict(rule)))

    def b1_for(self, path, page=None):
        if not self.b1 or "B1" in ABLATE: return []
        ps = _segs(path); out = []
        for ks, pg, r in self.b1:
            if pg is not None and pg != page: continue
            if r.get("path_exact"):
                if len(ks) == len(ps) and _pm(ks, ps): out.append((ks, r))
            elif _pm(ks, ps) or _pm(ps, ks): out.append((ks, r))
        return out

    def _merge(self, k, d):
        cur = dict(self.table.get(k) or {}); cur.update({x: y for x, y in d.items() if y is not None}); self.table[k] = cur

    def lookup(self, path, page=None):
        p = str(path or ""); r = p.split("/")[0]
        keys = (["%s@%s" % (p, page), "%s@%s" % (r, page)] if page is not None else []) + [p, r]
        d = {}
        for k in reversed(keys):
            if k in self.table: d.update(self.table[k])
        d.setdefault("cmp", self.default)
        if not d.get("channel"):
            rl = r.lower()
            d["channel"] = "C" if "clipboard" in rl else ("D" if rl.startswith("download") else "V")
        return d


_ZW = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
_SUPSUB = {ord(c): p for c, p in zip("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉", "01234567890123456789")}
_APOS = {ord("’"): "'", ord("‘"): "'", ord("ʼ"): "'"}


def _expand_indent(line, n):
    m = re.match(r"^[ \t]*", line); lead = m.group(0); col = 0
    for ch in lead: col = (col // n + 1) * n if ch == "\t" else col + 1
    return " " * col + line[len(lead):]


def _glyph_strip(s, glyphs, inline=False, eat_space=False):
    s = "\n".join(l for l in s.split("\n") if l.strip() not in glyphs)
    if inline and eat_space:
        for g in sorted(glyphs, key=len, reverse=True):
            e = re.escape(g); s = re.sub("%s[ \t]|[ \t]%s|%s" % (e, e, e), "", s)
    elif inline:
        for g in glyphs: s = s.replace(g, "")
        s = re.sub(r"[ \t]{2,}", " ", s)
    return s


_FOLD_COLON_A = re.compile(r"[ \t]*[\t\n][ \t]*:[ \t]*")
_FOLD_COLON_B = re.compile(r":\t[ \t]*")


def layout_fold(s, join_before=(), glyphs=()):
    if glyphs: s = _glyph_strip(s, list(glyphs))
    s = _FOLD_COLON_A.sub(": ", s); s = _FOLD_COLON_B.sub(": ", s)
    for rx in join_before or (): s = re.sub(r"[ \t]*\n[ \t]*(?=%s)" % rx, " ", s)
    return s


ABLATE = set()


def wl_text(s, decl):
    if not isinstance(s, str): return s
    A = ABLATE
    if "W1" not in A: s = s.replace("\r\n", "\n").replace("\r", "\n")
    if "W3n" not in A: s = s.replace("\xa0", " ").replace("\u202f", " ")
    if not decl.get("zero_width_semantic") and "W3z" not in A: s = _ZW.sub("", s)
    s = _b1_norm(s, decl)
    if decl.get("icon_glyphs") and "IG" not in A: s = _glyph_strip(s, list(decl["icon_glyphs"]), bool(decl.get("icon_glyphs_inline")), bool(decl.get("icon_glyphs_eat_space")) and "B1" not in A)
    if decl.get("layout_fold") and OPTIONS["layout_fold_read_layer"] and "LF" not in A:
        s = layout_fold(s, decl["layout_fold"].get("join_before"), decl["layout_fold"].get("glyphs"))
    ch = decl.get("channel") or "V"
    if ch in ("C", "D"):
        if s.endswith("\n") and "W2cd" not in A: s = s[:-1]
    else:
        if not decl.get("keep_trailing_ws") and "W2a" not in A: s = "\n".join(l.rstrip(" \t") for l in s.split("\n"))
        if OPTIONS["v_edge_blank_lines"] == "strip" and "W2b" not in A: s = s.strip("\n")
        if decl.get("input_box") and "W2c" not in A: s = s.strip(" \t\n")
    if decl.get("unit_label") and "W5" not in A: s = s.translate(_SUPSUB)
    if decl.get("name_text") and not decl.get("_quote_ops") and "W6" not in A: s = s.translate(_APOS)
    n = decl.get("indent_tab_width")
    if n and ch not in ("C", "D") and not decl.get("delimited") and "W8" not in A:
        s = "\n".join(_expand_indent(l, int(n)) for l in s.split("\n"))
    if decl.get("paragraphs") and "W10" not in ABLATE:
        paras, cur = [], []
        for l in s.split("\n"):
            if l.strip(): cur.append(l)
            elif cur: paras.append("\n".join(cur)); cur = []
        if cur: paras.append("\n".join(cur))
        return ("\x00PARAS",) + tuple(paras)
    return s


_QF = {ord("’"): "'", ord("‘"): "'", ord("ʼ"): "'", ord("“"): '"', ord("”"): '"', ord("„"): '"'}


_B1_KEEP_CHARREF = set("<>&\"'")


def _st_html_unescape(s, arg):
    import html as _h
    n = 8 if (isinstance(arg, dict) and arg.get("fixpoint")) else 1
    for _ in range(n):
        t = _h.unescape(s)
        if t == s: break
        s = t
    return s


def _st_charref(s, arg):
    def f(m):
        try: c = chr(int(m.group(1), 16) if m.group(1) is not None else int(m.group(2)))
        except (ValueError, OverflowError): return m.group(0)
        return m.group(0) if c in _B1_KEEP_CHARREF else c
    return re.sub(r"&#[xX]([0-9a-fA-F]{1,6});|&#(\d{1,7});", f, s)


def _st_strip_prefix(s, arg):
    t = s.lstrip()
    for p in (arg or []):
        if t.startswith(p): return t[len(p):]
    return s


def _st_line_number_col(s, arg):
    rx = arg if isinstance(arg, str) else r"^\s*\d+[ \t]+"
    if "\n" in rx or "\\n" in rx: return re.sub(rx, "", s, flags=re.M)
    r = re.compile(rx)
    return "\n".join(r.sub("", l, count=1) for l in s.split("\n"))


def _st_icon_glyphs(s, arg):
    a = arg if isinstance(arg, dict) else {"glyphs": list(arg or [])}
    return _glyph_strip(s, list(a.get("glyphs") or []), bool(a.get("inline")), bool(a.get("eat_space")))


def _st_ligature(s, arg):
    m = dict(arg or {"remove": "−", "add": "+"})
    for w, g in m.items(): s = re.sub(r"(?<![\w-])%s(?![\w-])" % re.escape(w), g, s)
    if "−" in m.values(): s = re.sub(r"(?<![\w−-])[-−](?![\w−-])", "−", s)
    return s


def _st_date_mdy_iso(s, arg):
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$", s)
    if not m: return s
    mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31): return s
    return "%04d-%02d-%02d" % (y, mo, d)


def _st_num_inline_fold(s, arg):
    s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s)
    return re.sub(r"-\$(?=\d)", "$-", s)


_HEXV = re.compile(r"^[0-9A-Fa-f]{3,8}$")


def _st_query_canon(s, arg):
    t = re.sub(r"^#/?(?=\?)", "", s.strip())
    if not t.startswith("?") or "#" in t[1:]: return s
    ps = []
    for kv in t[1:].split("&"):
        k, eq, v = kv.partition("=")
        ps.append((k, eq, v.upper() if _HEXV.match(v) else v))
    ps.sort(key=lambda x: x[0])
    return "?" + "&".join(k + eq + v for k, eq, v in ps)


def _st_bq_edge(s, arg):
    parts = re.split(r"(\n[ \t]*\n+)", s)
    out = []
    for p in parts:
        q = p.strip()
        if len(q) >= 2 and q.startswith("“") and q.endswith("”"):
            i, j = p.index("“"), p.rindex("”"); p = p[:i] + p[i + 1:j] + p[j + 1:]
        out.append(p)
    return "".join(out)


def _st_trailing_cells(s, arg):
    if "|" not in s: return s
    cells = s.split("|"); n = len(cells)
    while len(cells) > 1 and not cells[-1].strip(): cells.pop()
    return s if len(cells) == n else "|".join(cells).rstrip()


_TIME_CELL = re.compile(r"^\d{1,2}:\d{2}(?:\s?[AaPp][Mm])?$")


def _st_result_row(s, arg):
    if "|" not in s or "\n" in s: return s
    c = [x.strip() for x in s.split("|")]
    if len(c) >= 2 and _TIME_CELL.match(c[0]): c = c[1:]
    if len(c) == 4 and c[0].count(" - ") == 1:
        a, b = [x.strip() for x in c[0].split(" - ")]
        if a and b: c = [c[2], a, c[1], b, c[3]]
    if len(c) != 5 or any(not x for x in (c[0], c[1], c[3])): return s
    return " | ".join(c)


def _st_num_canon(s, arg):
    p = w7_parse(s)
    if p is None or p[1] not in (None, "$"): return s
    return str(p[0].normalize()) if p[0] != 0 else "0"


def _st_white(s, arg):
    t = s.strip().lower()
    if t in ("transparent", "white"): return "#ffffff"
    c = w4_color(s)
    if c is not None and (c[3] <= 0.01 or (all(abs(x - 255) <= 0.5 for x in c[:3]) and c[3] >= 0.99)): return "#ffffff"
    return s


B1_STEPS = {
    "quote_fold": (lambda s, a: s.translate(_QF), True),
    "html_unescape": (_st_html_unescape, True),
    "numeric_charref_decode": (_st_charref, True),
    "invisible_strip": (lambda s, a: _st_invisible(s, a), True),
    "char_map": (lambda s, a: _st_char_map(s, a), True),
    "strip_prefix": (_st_strip_prefix, True),
    "colon_space_fold": (lambda s, a: re.sub(r"[ \t]+:[ \t]*", ": ", s), True),
    "icon_glyphs": (_st_icon_glyphs, True),
    "icon_ligature_words": (_st_ligature, False),
    "line_number_col": (_st_line_number_col, False),
    "newline_as_space": (lambda s, a: re.sub(r"[ \t]*\n+[ \t]*", " ", s).strip(), False),
    "nfkc_nows": (lambda s, a: _st_nfkc_nows(s), False),
    "suffix_date_strip": (lambda s, a: re.sub(a if isinstance(a, str) else r"\s+\d{2}/\d{2}/\d{4}$", "", s), False),
    "num_inline_fold": (_st_num_inline_fold, False),
    "date_mdy_iso": (_st_date_mdy_iso, False),
    "query_canon": (_st_query_canon, False),
    "blockquote_edge_quote_strip": (_st_bq_edge, False),
    "trailing_empty_cells_strip": (_st_trailing_cells, False),
    "result_row_canon": (_st_result_row, False),
    "num_canon": (_st_num_canon, False),
    "transparent_white": (_st_white, False),
    "html_ws_fold": (lambda s, a: _st_html_ws_fold(s), False),
    "colon_ws_strip": (lambda s, a: re.sub(r"[ \t]*:[ \t]*", ":", s), True),
    "num_trailing_zero_fold": (lambda s, a: _st_num_trailing_zero(s, a), False),
    "tfoot_cell_join": (lambda s, a: _st_tfoot_cell_join(s), False),
    "json_template_comma_nl": (lambda s, a: _st_template_comma_nl(s), False),
    "sql_grouped_num_unquote": (lambda s, a: _st_sql_grouped_num_unquote(s), False),
}


_NUM_TZ = re.compile(r"(?:(?<=^)|(?<=[>\"|;\t\n]))(-?(?:\d{1,3}(?:,\d{3})+|\d+))\.0+(?=[<\"|;\t\n]|$)")


def _st_num_trailing_zero(s, arg):
    return _NUM_TZ.sub(r"\1", s)


def _st_tfoot_cell_join(s):
    if "<tfoot" not in s: return s
    return re.sub(r"<tfoot\b.*?(?:</tfoot>|$)", lambda m: re.sub(r"</td>[ \t\r\n]*<td\b", "</td>\n<td", m.group(0)), s, flags=re.S)


def _st_template_comma_nl(s):
    if s.lstrip()[:1] in ("[", "{"): return s
    return s.replace(",\n", "")


_SQL_QG = re.compile(r"(?<=[(,])[ \t]*'(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?)'(?=[ \t]*[,)])")


def _st_sql_grouped_num_unquote(s):
    return _SQL_QG.sub(lambda m: m.group(0).replace("'" + m.group(1) + "'", m.group(1)), s)


def _st_html_ws_fold(s):
    if not re.search(r"<[A-Za-z/!][^<>]*>", s): return s
    s = re.sub(r"\s*(<[^<>]*>)\s*", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _st_invisible(s, a):
    for ch in (a or []): s = re.sub(re.escape(ch) + " ?", "", s)
    return s


def _st_char_map(s, a):
    for x, y in (a or {}).items(): s = s.replace(x, y)
    return s


def _st_nfkc_nows(s):
    import unicodedata as _u
    return re.sub(r"\s+", "", _u.normalize("NFKC", s))


def b1_apply_steps(s, steps, re_side=False):
    if not isinstance(s, str) or not steps or "B1" in ABLATE: return s
    for st in steps:
        for nm, arg in st.items():
            if nm not in B1_STEPS: raise CmpError("normalization step %r is not registered" % nm)
            fn, re_ok = B1_STEPS[nm]
            if re_side and not re_ok: continue
            s = fn(s, arg)
    return s


def _b1_norm(s, decl):
    if not isinstance(s, str) or "B1" in ABLATE: return s
    if decl.get("html_unescape"): s = _st_html_unescape(s, decl["html_unescape"])
    if decl.get("invisible_strip"): s = _st_invisible(s, decl["invisible_strip"])
    if decl.get("quote_fold"): s = s.translate(_QF)
    if decl.get("char_map"): s = _st_char_map(s, decl["char_map"])
    if decl.get("line_number_col"): s = _st_line_number_col(s, decl["line_number_col"])
    if decl.get("strip_prefix"): s = _st_strip_prefix(s, decl["strip_prefix"])
    if decl.get("newline_as_space"): s = B1_STEPS["newline_as_space"][0](s, True)
    if decl.get("nfkc_nows"): s = _st_nfkc_nows(s)
    if decl.get("b1_steps"): s = b1_apply_steps(s, decl["b1_steps"], re_side=bool(decl.get("_re_side")))
    return s


def _segs(p): return [x for x in str(p or "").split("/") if x != ""] if p not in (None, "") else []


def _pm(ks, ls):
    return len(ks) <= len(ls) and all(k == "*" or l == "*" or k == l for k, l in zip(ks, ls))


def _leaf_ok(rule, ls, parent, idx):
    lk = rule.get("leaf_keys")
    if lk:
        named = [x for x in ls if not x.isdigit() and x != "*"]
        if not named or named[-1] not in lk: return False
    pl = rule.get("pair_label")
    if pl is not None:
        if not (isinstance(parent, list) and idx == 1 and len(parent) >= 2 and isinstance(parent[0], str) and parent[0].strip() == pl): return False
    return True


def b1_walk(v, path, rules, re_side=False):
    if not rules or "B1" in ABLATE or is_state(v): return v
    base = _segs(path)
    def go(x, ls, parent, idx):
        if isinstance(x, str):
            for ks, r in rules:
                if r.get("steps") and _pm(ks, ls) and _leaf_ok(r, ls, parent, idx): x = b1_apply_steps(x, r["steps"], re_side)
            return x
        if isinstance(x, list): return [go(y, ls + [str(i)], x, i) for i, y in enumerate(x)]
        if isinstance(x, dict):
            out = {}
            for k, y in x.items():
                kk = k
                if isinstance(k, str):
                    for ks, r in rules:
                        if r.get("keys_too") and r.get("steps") and _pm(ks, ls + [k]): kk = b1_apply_steps(kk, r["steps"], re_side)
                out[kk] = go(y, ls + [k], x, k)
            return out
        return x
    return go(v, base, None, None)


def wl_ws(s, decl):
    if not isinstance(s, str): return s
    s = wl_text(s, dict(decl, paragraphs=False, indent_tab_width=None))
    return re.sub(r"\s+", " ", s).strip()


_CUR_TOK = r"(?:US\$|USD|EUR|GBP|JPY|CNY|RMB|[$€£¥₹₩₽¢])"
_CUR_RX = re.compile(r"^(?P<c1>%s)?\s*(?P<num>.*?)\s*(?P<c2>%s)?$" % (_CUR_TOK, _CUR_TOK))
_NUM_RX = re.compile(r"^(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)$")
_CUR_CANON = {"US$": "$", "USD": "$", "$": "$", "EUR": "€", "€": "€", "GBP": "£", "£": "£", "JPY": "¥", "¥": "¥", "CNY": "¥CN", "RMB": "¥CN",
              "₹": "₹", "₩": "₩", "₽": "₽", "¢": "¢"}


def w7_parse(v):
    if isinstance(v, bool) or v is None or is_state(v): return None
    if isinstance(v, (int, float)): return (Decimal(str(v)), None)
    if not isinstance(v, str): return None
    s = _ZW.sub("", v.replace("\xa0", " ").replace("\u202f", " ")).strip().replace("\u2212", "-")
    if not s: return None
    sign = ""
    if s[0] in "+-": sign, s = s[0], s[1:].strip()
    if not s: return None
    m = _CUR_RX.match(s)
    if not m: return None
    c1, c2, num = m.group("c1"), m.group("c2"), m.group("num")
    if c1 and c2: return None
    if not num: return None
    if num[0] in "+-":
        if sign: return None
        sign, num = num[0], num[1:]
    if not _NUM_RX.match(num): return None
    try: d = Decimal(num.replace(",", ""))
    except InvalidOperation: return None
    if sign == "-": d = -d
    cur = c1 or c2
    return (d, _CUR_CANON.get(cur, cur) if cur else None)


_HEX = re.compile(r"^#?([0-9A-Fa-f]{3}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
_RGB = re.compile(r"^rgba?\(\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)$", re.I)


def _ch(x):
    return float(x[:-1]) * 255.0 / 100.0 if x.endswith("%") else float(x)


def w4_color(v):
    if not isinstance(v, str): return None
    s = v.strip(); m = _HEX.match(s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4): h = "".join(c * 2 for c in h)
        a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
    m = _RGB.match(s)
    if m:
        try:
            a = m.group(4)
            av = 1.0 if a is None else (float(a[:-1]) / 100.0 if a.endswith("%") else float(a))
            return (_ch(m.group(1)), _ch(m.group(2)), _ch(m.group(3)), av)
        except ValueError: return None
    return None


def _rec(v, f):
    if isinstance(v, list): return [_rec(x, f) for x in v]
    if isinstance(v, dict): return {k: _rec(x, f) for k, x in v.items()}
    return f(v)


def _strict_eq(a, b):
    if isinstance(a, bool) or isinstance(b, bool): return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)): return a == b
    if type(a) is not type(b): return False
    if isinstance(a, dict): return a.keys() == b.keys() and all(_strict_eq(a[k], b[k]) for k in a)
    if isinstance(a, list): return len(a) == len(b) and all(_strict_eq(x, y) for x, y in zip(a, b))
    return a == b


class Cmp(object):
    name = "?"
    def canon(self, v, decl): return v
    def eq(self, e, o, decl): return self.canon(e, decl) == self.canon(o, decl)
    def text(self, v, decl):
        c = self.canon(v, decl)
        if isinstance(c, tuple) and c[:1] == ("\x00PARAS",): return "\n\n".join(c[1:])
        return c


class Exact(Cmp):
    name = "exact"
    def eq(self, e, o, decl): return e == o


class Text(Cmp):
    name = "text"
    def canon(self, v, decl): return _rec(v, lambda x: wl_text(x, decl))


class Ws(Cmp):
    name = "ws"
    def canon(self, v, decl): return _rec(v, lambda x: wl_ws(x, decl))


class Num(Cmp):
    name = "num"
    def _one(self, e, o, decl):
        if decl.get("precision_sensitive"): return e == o
        pe, po = w7_parse(e), w7_parse(o)
        if pe is not None and po is not None:
            return pe[0] == po[0] and (pe[1] is None or po[1] is None or pe[1] == po[1])
        return wl_text(e, decl) == wl_text(o, decl) if isinstance(e, str) and isinstance(o, str) else e == o
    def eq(self, e, o, decl):
        if isinstance(e, list) and isinstance(o, list): return len(e) == len(o) and all(self.eq(x, y, decl) for x, y in zip(e, o))
        if isinstance(e, dict) and isinstance(o, dict): return e.keys() == o.keys() and all(self.eq(e[k], o[k], decl) for k in e)
        return self._one(e, o, decl)
    def canon(self, v, decl):
        p = w7_parse(v)
        return (str(p[0].normalize()) if p[0] != 0 else "0") if p is not None and not decl.get("precision_sensitive") else _rec(v, lambda x: wl_text(x, decl))


class Json(Cmp):
    name = "json"
    @staticmethod
    def _p(v):
        if isinstance(v, str):
            try: return True, json.loads(v)
            except ValueError: return False, v
        return True, v
    def eq(self, e, o, decl):
        ok1, pe = self._p(e); ok2, po = self._p(o)
        if ok1 and ok2: return _strict_eq(pe, po)
        return Text().eq(e, o, decl)


_ELL = re.compile(r"(?:…|\.\.\.)\s*$")


class Prefix(Cmp):
    name = "prefix"
    def eq(self, e, o, decl):
        if isinstance(e, str) and isinstance(o, str):
            p = _ELL.sub("", wl_text(e, dict(decl, paragraphs=False))).rstrip()
            return wl_text(o, dict(decl, paragraphs=False)).startswith(p)
        if isinstance(e, list) and isinstance(o, list): return len(e) == len(o) and all(self.eq(x, y, decl) for x, y in zip(e, o))
        return Text().eq(e, o, decl)


class CssColor(Cmp):
    name = "css_color"
    def eq(self, e, o, decl):
        if isinstance(e, list) and isinstance(o, list): return len(e) == len(o) and all(self.eq(x, y, decl) for x, y in zip(e, o))
        if isinstance(e, dict) and isinstance(o, dict): return e.keys() == o.keys() and all(self.eq(e[k], o[k], decl) for k in e)
        ce, co = w4_color(e), w4_color(o)
        if decl.get("transparent_white") and "B1" not in ABLATE:
            W = (255, 255, 255, 1.0)
            if ce is None and isinstance(e, str) and e.strip().lower() == "transparent": ce = W
            if co is None and isinstance(o, str) and o.strip().lower() == "transparent": co = W
            ce = W if (ce is not None and ce[3] <= 0.01) else ce
            co = W if (co is not None and co[3] <= 0.01) else co
        if ce is not None and co is not None:
            return all(abs(a - b) <= 2 for a, b in zip(ce[:3], co[:3])) and abs(ce[3] - co[3]) <= 0.01
        return Text().eq(e, o, decl)


class CasefoldEq(Cmp):
    name = "casefold_eq"
    def canon(self, v, decl): return _rec(v, lambda x: x.casefold() if isinstance(x, str) else x)
    def eq(self, e, o, decl): return _strict_eq(self.canon(e, decl), self.canon(o, decl))


class InlineReorder(Cmp):
    name = "inline_reorder"
    MARK = "\x00ILR"

    @classmethod
    def _one(cls, s):
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        return (cls.MARK,) + tuple(" ".join(sorted(l.split())) for l in s.split("\n"))

    def canon(self, v, decl): return _rec(v, lambda x: self._one(x) if isinstance(x, str) else x)
    def eq(self, e, o, decl): return _strict_eq(self.canon(e, decl), self.canon(o, decl))
    def text(self, v, decl):
        c = self.canon(v, decl)
        return "\n".join(c[1:]) if isinstance(c, tuple) and c[:1] == (self.MARK,) else c


class SeparatorWsInsensitive(Cmp):
    name = "separator_ws_insensitive"

    @staticmethod
    def _seps(decl):
        raw = decl.get("separators")
        if not isinstance(raw, (list, tuple)) or not raw:
            raise CmpError("separator_ws_insensitive requires a non-empty separators list")
        out = []
        for x in raw:
            if not isinstance(x, str) or len(x) != 1:
                raise CmpError("each separator must be a single character, got %r" % (x,))
            if x.isspace():
                raise CmpError("separators must not include whitespace (%r)" % (x,))
            if x.isalnum():
                raise CmpError("separators must not include alphanumeric characters (%r)" % (x,))
            out.append(x)
        return out

    @staticmethod
    def _one(s, seps, decl):
        s = wl_text(s, decl)
        if not isinstance(s, str):
            return s
        for ch in seps:
            s = re.sub(r"[ \t]*" + re.escape(ch) + r"[ \t]*", ch, s)
        return s

    def canon(self, v, decl):
        seps = self._seps(decl)
        return _rec(v, lambda x: self._one(x, seps, decl) if isinstance(x, str) else x)

    def eq(self, e, o, decl): return _strict_eq(self.canon(e, decl), self.canon(o, decl))


COMPARATORS = {c.name: c for c in (Exact(), Text(), Ws(), Num(), Json(), Prefix(), CssColor(), CasefoldEq(), InlineReorder(), SeparatorWsInsensitive())}
OPS = ("eq", "ne", "contains", "not_contains", "in", "set_eq", "multiset", "set", "ge", "le", "is_null", "not_null", "re",
       "len_eq", "len_chars", "len_lines", "len_items", "unchanged", "prefix")
REGISTRY = sorted(list(COMPARATORS) + ["multiset", "set", "re", "len_chars", "len_lines", "len_items", "unchanged"])


_ABL_SWAP = {"NUM": "num", "CSS": "css_color", "JSON": "json", "WS": "ws"}


def get_cmp(decl):
    nm = decl.get("cmp") or "text"
    if ABLATE and any(_ABL_SWAP.get(x) == nm for x in ABLATE): nm = "text"
    if nm in DISABLED: raise CmpError("field declares disabled comparator %s (%s)" % (nm, DISABLED[nm]))
    if nm in GENERATION_SIDE: raise CmpError("field declares generation-side comparator %s" % nm)
    if nm not in COMPARATORS: raise CmpError("comparator %r is not registered" % nm)
    return COMPARATORS[nm]


def _empty(v): return v is None or v == "" or (isinstance(v, list) and not v)


def _view(cmp, v, decl):
    if cmp.name == "exact": return v
    if cmp.name == "ws": return Ws().canon(v, decl)
    t = Text().canon(v, decl)
    if isinstance(t, tuple) and t[:1] == ("\x00PARAS",): return "\n\n".join(t[1:])
    if isinstance(t, list): return [("\n\n".join(x[1:]) if isinstance(x, tuple) and x[:1] == ("\x00PARAS",) else x) for x in t]
    return t


def _ikey(cmp, x, decl):
    c = cmp.canon(x, decl) if cmp.name not in ("prefix", "css_color", "json") else (Json._p(x)[1] if cmp.name == "json" else x)
    return json.dumps(c, sort_keys=True, ensure_ascii=False, default=str)


def _w9a(v, decl):
    return "" if (decl.get("empty_select") and v is None and "W9a" not in ABLATE) else v


def absent_is_leaf(snap, path):
    if not isinstance(snap, dict): return False
    parts = str(path if path is not None else "").split("/"); cur = snap
    for i, k in enumerate(parts):
        last = i == len(parts) - 1
        if isinstance(cur, dict):
            if k not in cur: return last
            cur = cur[k]
        elif isinstance(cur, list):
            try: j = int(k)
            except (TypeError, ValueError): return False
            if not (-len(cur) <= j < len(cur)): return last
            cur = cur[j]
        else:
            return cur in (None, "", [], {})
        if not last and cur in (None, "", [], {}): return True
    return True


def compare5(observed, op, expected, decl, before=None, absent_leaf=True):
    op = op or "eq"
    if op not in OPS: raise CmpError("unknown op %r" % op)
    if observed is UNREAD or before is UNREAD: return ERROR
    cmp = get_cmp(decl)
    if observed is ABSENT:
        if not absent_leaf or "W9b" in ABLATE: return FAIL
        if op == "is_null": return PASS
        if op in ("eq", "set_eq", "multiset", "set") and _empty(expected): return PASS
        if op == "in" and any(_empty(x) for x in (expected or [])): return PASS
        return FAIL
    o = _w9a(observed, decl)
    if op == "is_null": return PASS if (observed is None or (decl.get("empty_select") and observed == "")) else FAIL
    if op == "not_null": return PASS if not (observed is None or (decl.get("empty_select") and observed == "")) else FAIL
    if op == "unchanged":
        if before is ABSENT: return PASS if observed is ABSENT else FAIL
        return PASS if cmp.eq(_w9a(before, decl), o, decl) else FAIL
    if op == "re":
        try: rx = re.compile(expected)
        except (re.error, TypeError) as ex: raise CmpError("invalid regex in re expected value: %r (%s)" % (expected, ex))
        v = _view(cmp, o, decl)
        if isinstance(v, list): return PASS if (v and all(isinstance(x, str) and rx.fullmatch(x) for x in v)) else FAIL
        return PASS if (isinstance(v, str) and rx.fullmatch(v) is not None) else FAIL
    if op in ("len_eq", "len_chars", "len_lines", "len_items"):
        try: n = int(expected)
        except (TypeError, ValueError): raise CmpError("%s expected value is not an integer: %r" % (op, expected))
        v = _view(cmp, o, decl)
        if op == "len_items" or (op == "len_eq" and isinstance(v, list)): return PASS if (isinstance(v, list) and len(v) == n) else FAIL
        if not isinstance(v, str): return FAIL
        if op == "len_chars": return PASS if len(v) == n else FAIL
        return PASS if len([l for l in v.split("\n") if l.strip()]) == n else FAIL
    e = _w9a(expected, decl)
    if op == "prefix": return PASS if Prefix().eq(e, o, decl) else FAIL
    if op == "eq":
        if cmp.eq(e, o, decl): return PASS
        if "B1" not in ABLATE: return PASS if _b1_eq_struct(cmp, e, o, decl) else FAIL
        return FAIL
    if op == "ne": return PASS if not cmp.eq(e, o, decl) else FAIL
    if op == "in": return PASS if any(cmp.eq(_w9a(x, decl), o, decl) for x in (expected or [])) else FAIL
    if op in ("set_eq", "multiset", "set"):
        if not isinstance(o, list) or not isinstance(e, list): return FAIL
        if (decl.get("list_ordered") and "ORDER" not in ABLATE) or "SET_ORDER" in ABLATE: return PASS if cmp.eq(e, o, decl) else FAIL
        ko = [_ikey(cmp, x, decl) for x in o]; ke = [_ikey(cmp, x, decl) for x in e]
        if op == "set": return PASS if set(ko) == set(ke) else FAIL
        return PASS if collections.Counter(ko) == collections.Counter(ke) else FAIL
    if op in ("contains", "not_contains"):
        if op == "not_contains" and _empty(expected): return FAIL
        if isinstance(o, list): hit = any(cmp.eq(e, x, decl) for x in o)
        elif o is None: hit = False
        else:
            ve, vo = _view(cmp, e, decl), _view(cmp, o, decl)
            hit = str(ve) in str(vo)
        return PASS if (hit if op == "contains" else not hit) else FAIL
    if op in ("ge", "le"):
        pe, po = w7_parse(e), w7_parse(o)
        if pe is not None and po is not None:
            if pe[1] and po[1] and pe[1] != po[1]: return FAIL
            return PASS if ((po[0] >= pe[0]) if op == "ge" else (po[0] <= pe[0])) else FAIL
        if isinstance(e, str) and isinstance(o, str):
            ve, vo = _view(cmp, e, decl), _view(cmp, o, decl)
            return PASS if ((vo >= ve) if op == "ge" else (vo <= ve)) else FAIL
        return FAIL
    raise CmpError("op %r not implemented" % op)


def _strs(v): return isinstance(v, list) and bool(v) and all(isinstance(x, str) for x in v)


def b1_split_items(L, rxs):
    out = []
    for x in L:
        todo = [x]
        for _ in range(3):
            nxt, ch = [], False
            for y in todo:
                for rx in rxs:
                    m = re.fullmatch(rx, y)
                    if m and all(g is not None and g.strip() for g in m.groups()):
                        nxt += [g.strip() for g in m.groups()]; ch = True; break
                else: nxt.append(y)
            todo = nxt
            if not ch: break
        out += todo
    return out


def b1_rejoin_items(L, join_next=(), join_glyph=(), join_after=(), drop_empty=False, post=None):
    out, joined = [], set()
    for x in L:
        if drop_empty and isinstance(x, str) and not x.strip(): continue
        if out and isinstance(x, str) and isinstance(out[-1], str) and x.strip() and (any(re.match(r, x) for r in join_next) or out[-1].strip() in join_glyph
                                                                                      or any(out[-1].rstrip().endswith(z) for z in join_after)):
            out[-1] = out[-1].rstrip() + " " + x.lstrip(); joined.add(len(out) - 1)
        else: out.append(x)
    if post:
        for j in joined: out[j] = post(out[j])
    return out


def _b1_list_canon(L, d, post=None):
    if not (isinstance(L, list) and all(isinstance(x, str) for x in L)): return L
    if d.get("card_layout_split"):
        return b1_split_items(L, (d["card_layout_split"].get("split") if isinstance(d["card_layout_split"], dict) else None) or [])
    rr = d.get("reader_rejoin")
    if isinstance(rr, dict) and (rr.get("join_next") or rr.get("join_glyph") or rr.get("join_after") or rr.get("drop_empty")):
        return b1_rejoin_items(L, rr.get("join_next") or (), rr.get("join_glyph") or (), rr.get("join_after") or (), bool(rr.get("drop_empty")), post)
    return L


def _b1_upper_eq(cmp, e, o, decl):
    if isinstance(e, list) and isinstance(o, list):
        return len(e) == len(o) and all(cmp.eq(x, y, decl) or _b1_upper_eq(cmp, x, y, decl) for x, y in zip(e, o))
    if not (isinstance(e, str) and isinstance(o, str)): return False
    up = lambda x: x == x.upper() and x != x.lower()
    return (up(e) or up(o)) and cmp.eq(e.upper(), o.upper(), decl)


def _b1_eq_struct(cmp, e, o, decl):
    if decl.get("upper_fold") and _b1_upper_eq(cmp, e, o, decl): return True
    if decl.get("dict_common_keys") and isinstance(e, dict) and isinstance(o, dict):
        ks = [k for k in e if k in o]
        return bool(ks) and cmp.eq({k: e[k] for k in ks}, {k: o[k] for k in ks}, decl)
    if (decl.get("list_join_ws") or decl.get("reader_rejoin")) and _strs(e) and _strs(o):
        return Ws().eq(" ".join(e), " ".join(o), decl)
    lj = decl.get("list_join_as_space")
    if lj and _strs(e) and _strs(o):
        pre = (lj.get("item_prefix") if isinstance(lj, dict) else None) or ""
        if pre and not all(x.lstrip().startswith(pre) for x in e + o): return False
        f = lambda L: " ".join(re.sub(r"[ \t]*\n+[ \t]*", " ", (_st_strip_prefix(x, [pre]) if pre else x)).strip() for x in L)
        return cmp.eq(f(e), f(o), decl)
    cs = decl.get("card_layout_split")
    if cs and isinstance(e, list) and isinstance(o, list) and all(isinstance(x, str) for x in e + o):
        rx = (cs.get("split") if isinstance(cs, dict) else None) or []
        e2, o2 = b1_split_items(e, rx), b1_split_items(o, rx)
        return (e2 != e or o2 != o) and cmp.eq(e2, o2, decl)
    return False


def _b1_decl(decl, rules, path):
    ps = _segs(path); d = None
    for ks, r in rules:
        if r.get("decl") and _pm(ks, ps):
            d = dict(decl) if d is None else d; d.update(r["decl"])
    return decl if d is None else d


def _b1_index(snap, path, rules, exp, decl, walk):
    ps = _segs(path)
    if len(ps) < 2 or not ps[-1].isdigit(): return None
    i = int(ps[-1]); par = "/".join(ps[:-1])
    for ks, r in rules:
        d = r.get("decl") or {}
        if not (d.get("card_layout_split") or d.get("reader_rejoin")) or not (len(ks) == len(ps) - 1 and _pm(ks, ps[:-1])): continue
        L = read5(snap, par)
        if not (isinstance(L, list) and all(isinstance(x, str) for x in L)): continue
        Lw = walk(L, False, par)
        L2 = _b1_list_canon(Lw, d, post=lambda x: walk(x, False, path))
        if L2 == Lw or not (0 <= i < len(L2)): continue
        cm = get_cmp(decl)
        if cm.eq(exp, L2[i], decl) or (decl.get("upper_fold") and _b1_upper_eq(cm, exp, L2[i], decl)): return PASS
    return None


def rb_reach(before_showing, after_showing, target, source=None):
    appeared = any(target in k for k in (after_showing - before_showing))
    if source is None: return appeared
    return appeared and any(source in k for k in before_showing) and not any(source in k for k in after_showing)


def eval_assert5(a, before, after, decls, page=None, expected=None, quote_ops=False):
    k = a.get("kind")
    snap_a = (after or {}).get("snap"); snap_b = (before or {}).get("snap")
    try:
        if k == "reach":
            if not isinstance(snap_a, dict) or not snap_a: return ERROR, UNREAD, "UNREAD: missing snapshot"
            return (PASS if rb_reach((before or {}).get("show") or set(), (after or {}).get("show") or set(), a["target"], a.get("source")) else FAIL), None, None
        path = a.get("path")
        decl = decls.lookup(path, page) if decls is not None else {"cmp": "text", "channel": "V"}
        if quote_ops: decl = dict(decl, _quote_ops=True)
        o = read5(snap_a, path)
        if o is UNREAD:
            return ERROR, o, "UNREAD: " + (_unread_note(snap_a, path) or "read failed (missing snapshot or explicit unread marker)")
        b1 = decls.b1_for(path, page) if (decls is not None and getattr(decls, "b1", None) and "B1" not in ABLATE) else []
        if b1: decl = _b1_decl(decl, b1, path)
        W = (lambda v, re_side=False, p=path: b1_walk(v, p, b1, re_side)) if b1 else (lambda v, re_side=False, p=None: v)
        if k == "exists":
            return (PASS if (o is not ABSENT and o not in (None, "", [], {})) else FAIL), o, None
        if k == "flip":
            b = read5(snap_b, path)
            if b is UNREAD: return ERROR, o, "UNREAD: before-snapshot read failed"
            if b is ABSENT or o is ABSENT: return (PASS if (b is ABSENT) != (o is ABSENT) else FAIL), o, None
            return (PASS if not get_cmp(decl).eq(W(b), W(o), decl) else FAIL), o, None
        if k == "value":
            op = a.get("op", "eq"); exp = a.get("value") if expected is None else expected
            b = None
            if op == "unchanged":
                b = read5(snap_b, path)
            oc, ec, bc = o, exp, b
            if b1:
                rs = op == "re"; oc = W(o, rs); bc = W(b) if b is not None else b
                if op == "in": ec = [W(x) for x in exp] if isinstance(exp, list) else exp
                elif op in ("contains", "not_contains") and isinstance(o, list): ec = W(exp, False, (path or "") + "/*")
                elif op in ("len_eq", "len_chars", "len_lines", "len_items"): ec = exp
                else: ec = W(exp, rs)
            al = absent_is_leaf(snap_a, path) if o is ABSENT else True
            v = compare5(oc, op, ec, decl, before=bc, absent_leaf=al)
            if b1 and o is not ABSENT:
                ps_ = _segs(path)
                for ks, r in b1:
                    d_ = r.get("decl") or {}
                    if not ((d_.get("reader_rejoin") or d_.get("card_layout_split")) and len(ks) == len(ps_) and _pm(ks, ps_)): continue
                    if v is PASS and op not in ("ne", "not_contains"): break
                    post = lambda x: W(x, False, (path or "") + "/*")
                    oc2 = _b1_list_canon(oc, d_, post)
                    ec2 = _b1_list_canon(ec, d_, post) if op not in ("in", "contains", "not_contains", "len_eq", "len_chars", "len_lines", "len_items", "re") else ec
                    bc2 = _b1_list_canon(bc, d_, post) if bc is not None else bc
                    if oc2 == oc and ec2 == ec and bc2 == bc: continue
                    v2 = compare5(oc2, op, ec2, decl, before=bc2, absent_leaf=al)
                    if op in ("ne", "not_contains") or v2 is PASS: v = v2
                    break
            if b1 and v is FAIL and op == "eq" and isinstance(snap_a, dict):
                v = _b1_index(snap_a, path, b1, ec, decl, W) or v
            return v, o, ("UNREAD: before-snapshot read failed" if v == ERROR else None)
        return FAIL, o, "unknown assertion kind %r" % k
    except CmpError as ex:
        return ERROR, None, "CMP_ERROR: %s" % ex
    except Exception as ex:
        return ERROR, None, "CMP_EXCEPTION: %r" % (ex,)


def verdict_bool(v):
    return v is True


def _selftest():
    T = []
    def ck(name, got, want): T.append((name, got == want, got, want))
    D = lambda **k: dict({"cmp": "text", "channel": "V"}, **k)
    c5 = compare5
    ck("text+ CRLF==LF (W1)", c5("a\r\nb", "eq", "a\nb", D()), PASS)
    ck("text+ trailing spaces V (W2)", c5("a  \nb\t", "eq", "a\nb", D()), PASS)
    ck("text+ NBSP / zero-width (W3)", c5("a\xa0b\u200b", "eq", "a b", D()), PASS)
    ck("text- indentation preserved", c5("  a", "eq", "a", D()), FAIL)
    ck("text+ V channel edge blank lines stripped (W2)", c5("\na\n\n", "eq", "a", D()), PASS)
    ck("text- inner blank lines preserved", c5("a\n\nb", "eq", "a\nb", D()), FAIL)
    ck("input_box+ V edge spaces stripped (W2)", c5(" 1350 ", "eq", "1350", D(input_box=True)), PASS)
    ck("input_box- inner spaces preserved", c5("13 50", "eq", "1350", D(input_box=True)), FAIL)
    ck("input_box- non-input preserves leading space", c5(" 1350", "eq", "1350", D()), FAIL)
    ck("input_box- not applied to C channel", c5(" 1350 ", "eq", "1350", D(input_box=True, channel="C")), FAIL)
    ck("map trim_ws -> input_box", map_legacy("trim_ws"), ("flags", {"cmp": "text", "input_box": True}))
    ck("layout_fold+ read-layer fold", c5("UTC\t:\tSat", "eq", "UTC: Sat", D(layout_fold={"join_before": [], "glyphs": []})), PASS)
    ck("layout_fold- undeclared not folded", c5("UTC\t:\tSat", "eq", "UTC: Sat", D()), FAIL)
    ck("layout_fold- value mismatch", c5("UTC\t:\tSun", "eq", "UTC: Sat", D(layout_fold={"join_before": [], "glyphs": []})), FAIL)
    ck("text- C channel preserves edge blank lines", c5("a\n\n", "eq", "a", D(channel="C")), FAIL)
    ck("text- case sensitive", c5("Abc", "eq", "abc", D()), FAIL)
    ck("text- inline spaces not collapsed", c5("a  b", "eq", "a b", D()), FAIL)
    ck("text+ C channel strips single trailing newline (W2)", c5("abc\n", "eq", "abc", D(channel="C")), PASS)
    ck("text- C channel preserves trailing spaces", c5("abc ", "eq", "abc", D(channel="C")), FAIL)
    ck("text- semantic zero-width preserved (W3)", c5("a\u200db", "eq", "ab", D(zero_width_semantic=True)), FAIL)
    ck("text- list length preserved", c5(["a", ""], "eq", ["a"], D()), FAIL)
    ck("ws+ whitespace collapsed", c5(" a \n b ", "eq", "a b", D(cmp="ws")), PASS)
    ck("ws- character mismatch", c5("a b", "eq", "a c", D(cmp="ws")), FAIL)
    ck("num+ thousands / trailing zero", c5("1,234.50", "eq", "1234.5", D(cmp="num")), PASS)
    ck("num+ U+2212 / leading +", c5("−5", "eq", "-5", D(cmp="num")), PASS) ; ck("num+ +5", c5("+5", "eq", "5", D(cmp="num")), PASS)
    ck("num+ optional currency symbol", c5("$1,000", "eq", "1000", D(cmp="num")), PASS)
    ck("num- currency mismatch", c5("€5", "eq", "$5", D(cmp="num")), FAIL)
    ck("num- numeric mismatch", c5("120.01", "eq", "120", D(cmp="num")), FAIL)
    ck("num- precision_sensitive -> exact", c5("120.00", "eq", "120", D(cmp="num", precision_sensitive=True)), FAIL)
    ck("num- invalid grouping rejected", c5("12,34", "eq", "1234", D(cmp="num")), FAIL)
    ck("json+ key order / indentation", c5('{"b":1,"a":[1,2]}', "eq", '{\n  "a": [1, 2],\n  "b": 1\n}', D(cmp="json")), PASS)
    ck("json- strict types \"1\" vs 1", c5('"1"', "eq", "1", D(cmp="json")), FAIL)
    ck("json- list order significant", c5("[1,2]", "eq", "[2,1]", D(cmp="json")), FAIL)
    ck("prefix+ expected prefix", c5("Hello world, long", "eq", "Hello wor…", D(cmp="prefix")), PASS)
    ck("prefix- replica truncation rejected", c5("Hello wor…", "eq", "Hello world", D(cmp="prefix")), FAIL)
    ck("prefix- prefix mismatch", c5("Help world", "eq", "Hello…", D(cmp="prefix")), FAIL)
    ck("css+ hex case / #rgb", c5("#AABBCC", "eq", "#abc", D(cmp="css_color")), PASS)
    ck("css+ rgb() == hex within +-2", c5("rgb(171, 187, 205)", "eq", "#aabbcc", D(cmp="css_color")), PASS)
    ck("css- exceeds tolerance", c5("#aabbd0", "eq", "#aabbcc", D(cmp="css_color")), FAIL)
    ck("css- alpha mismatch", c5("#aabbcc80", "eq", "#aabbcc", D(cmp="css_color")), FAIL)
    ck("css- non-color case sensitive", c5("Red", "eq", "red", D(cmp="css_color")), FAIL)
    ck("W5+ unit_label m2", c5("m²", "eq", "m2", D(unit_label=True)), PASS)
    ck("W5- undeclared not relaxed", c5("m²", "eq", "m2", D()), FAIL)
    ck("W6+ name_text curly apostrophe", c5("Bob’s", "eq", "Bob's", D(name_text=True)), PASS)
    ck("W6- quote_ops disables apostrophe fold", c5("Bob’s", "eq", "Bob's", D(name_text=True, _quote_ops=True)), FAIL)
    ck("W8+ leading TAB == 4 spaces", c5("\ta\n\t\tb", "eq", "    a\n        b", D(indent_tab_width=4)), PASS)
    ck("W8- inline TAB not relaxed", c5("a\tb", "eq", "a    b", D(indent_tab_width=4)), FAIL)
    ck("W8- delimited disables TAB fold", c5("\ta", "eq", "    a", D(indent_tab_width=4, delimited=True)), FAIL)
    ck("W9+ empty_select null==''", c5(None, "eq", "", D(empty_select=True)), PASS)
    ck("W9- undeclared null!=''", c5(None, "eq", "", D()), FAIL)
    ck("W10+ paragraph list", c5("a\nb\n\n\n\nc", "eq", "a\nb\n\nc", D(paragraphs=True)), PASS)
    ck("W10- inner newline mismatch", c5("a b\n\nc", "eq", "a\nb\n\nc", D(paragraphs=True)), FAIL)
    ck("icon_glyphs+ strip glyph line", c5("Mon\n×\nTue", "eq", "Mon\nTue", D(icon_glyphs=["×"])), PASS)
    ck("UNREAD -> ERROR (eq)", c5(UNREAD, "eq", "x", D()), ERROR)
    ck("UNREAD -> ERROR (ne)", c5(UNREAD, "ne", "x", D()), ERROR)
    ck("UNREAD -> ERROR (is_null)", c5(UNREAD, "is_null", None, D()), ERROR)
    ck("ABSENT eq non-empty -> FAIL", c5(ABSENT, "eq", "x", D()), FAIL)
    ck("ABSENT ne non-empty -> FAIL", c5(ABSENT, "ne", "x", D()), FAIL)
    ck("ABSENT not_contains -> FAIL", c5(ABSENT, "not_contains", "x", D()), FAIL)
    ck("ABSENT is_null -> PASS (W9)", c5(ABSENT, "is_null", None, D()), PASS)
    ck("ABSENT in [,null] -> PASS (W9)", c5(ABSENT, "in", ["", None], D()), PASS)
    ck("null ne 'x' -> PASS", c5(None, "ne", "x", D()), PASS)
    ck("[] eq null -> FAIL", c5([], "eq", None, D()), FAIL)
    ck("read5 ABSENT", read5({"a": {"b": 1}}, "a/c"), ABSENT)
    ck("read5 null", read5({"a": None}, "a"), None)
    ck("read5 {} -> UNREAD", read5({}, "a"), UNREAD)
    ck("read5 None -> UNREAD", read5(None, "a"), UNREAD)
    ck("read5 _unread", read5({"a": 1, "_unread": ["a"]}, "a"), UNREAD)
    ck("read5 index out -> ABSENT", read5({"a": [1]}, "a/3"), ABSENT)
    ck("multiset+", c5(["a", "b", "a"], "multiset", ["a", "a", "b"], D()), PASS)
    ck("multiset- multiplicity mismatch", c5(["a", "b"], "multiset", ["a", "a", "b"], D()), FAIL)
    ck("set+ deduplicated", c5(["a", "b"], "set", ["a", "a", "b"], D()), PASS)
    ck("set_eq = multiset", c5(["a", "b"], "set_eq", ["a", "a", "b"], D()), FAIL)
    ck("re+", c5("ab12", "re", r"[a-z]+\d+", D()), PASS)
    ck("re- fullmatch", c5("ab12x", "re", r"[a-z]+\d+", D()), FAIL)
    ck("len_chars+", c5("abc", "len_chars", 3, D()), PASS)
    ck("len_lines+ non-empty lines", c5("a\n\nb", "len_lines", 2, D()), PASS)
    ck("len_items-", c5(["a"], "len_items", 2, D()), FAIL)
    ck("contains+ text", c5("hello world", "contains", "lo wo", D()), PASS)
    ck("contains+ list member uses field comparator", c5(["$1,000"], "contains", "1000", D(cmp="num")), PASS)
    ck("not_contains empty expected -> FAIL", c5("x", "not_contains", "", D()), FAIL)
    ck("ge+ numeric", c5("10", "ge", "9.5", D()), PASS)
    ck("le- numeric", c5("10", "le", "9.5", D()), FAIL)
    ck("unchanged+", c5("a ", "unchanged", None, D(), before="a"), PASS)
    ck("unchanged-", c5("b", "unchanged", None, D(), before="a"), FAIL)
    try: c5("x", "re", "(", D()); bad = "no raise"
    except CmpError: bad = "raise"
    ck("bad regex -> CmpError", bad, "raise")
    v, _, why = eval_assert5({"kind": "value", "path": "x", "op": "re", "value": "("}, {"snap": {"x": 1}}, {"snap": {"x": "a"}}, None)
    ck("eval_assert5 comparator error -> ERROR", v, ERROR)
    ck("eval_assert5 empty snap -> ERROR", eval_assert5({"kind": "value", "path": "x", "op": "ne", "value": "a"}, {"snap": {}}, {"snap": {}}, None)[0], ERROR)
    ck("eval_assert5 flip ABSENT->value", eval_assert5({"kind": "flip", "path": "x"}, {"snap": {"y": 1}}, {"snap": {"x": 1}}, None)[0], PASS)
    for nm in DISABLED: ck("disabled %s" % nm, map_legacy(nm)[0], "disabled")
    for nm in GENERATION_SIDE: ck("generation %s" % nm, map_legacy(nm)[0], "generation")
    ck("map num_currency -> num", map_legacy("num_currency"), ("cmp", {"cmp": "num"}))
    ck("map empty_equiv -> W9", map_legacy("empty_equiv"), ("flags", {"empty_select": True}))
    try: get_cmp({"cmp": "token_contains"}); bad = "no raise"
    except CmpError: bad = "raise"
    ck("disabled comparator -> CmpError", bad, "raise")
    ck("legacy text strips edge blank lines", legacy_rb_value("a\n\n", "eq", "a", "text"), True)
    ck("legacy list strips trailing empty item", legacy_rb_value(["a", ""], "eq", ["a"], "text"), True)
    ck("legacy ne None", legacy_rb_value(None, "ne", "x", "text"), True)
    ck("num '' eq '' -> PASS", c5("", "eq", "", D(cmp="num")), PASS)
    ck("num empty replica value with expected -> FAIL", c5("", "eq", "1,062.49", D(cmp="num")), FAIL)
    ck("num ne empty expected -> PASS", c5("22.65", "ne", "", D(cmp="num")), PASS)
    ck("num dict with empty string", c5({"pctoff": "15", "finalprice": ""}, "eq", {"pctoff": "15", "finalprice": ""}, D(cmp="num")), PASS)
    ck("num blank vs 5 -> FAIL", c5(" ", "eq", "5", D(cmp="num")), FAIL)
    ck("num + empty_select null==''", c5(None, "eq", "", D(cmp="num", empty_select=True)), PASS)
    ck("num '$' eq '$' -> PASS", c5("$", "eq", "$", D(cmp="num")), PASS)
    ck("num '$' eq '5' -> FAIL", c5("$", "eq", "5", D(cmp="num")), FAIL)
    ck("num '-' eq '-' -> PASS", c5("-", "eq", "-", D(cmp="num")), PASS)
    ck("w7_parse('')/('  ')/('$')/('+')/('-')/('$-') = None", [w7_parse(x) for x in ("", "  ", "$", "+", "-", "$-")], [None] * 6)
    ck("num ge empty -> FAIL", c5("", "ge", "5", D(cmp="num")), FAIL)
    ck("W4 rgb(100%,0%,0%) == #ff0000", c5("rgb(100%, 0%, 0%)", "eq", "#ff0000", D(cmp="css_color")), PASS)
    ck("W4 rgb(100%,0%,0%) != #640000", c5("rgb(100%, 0%, 0%)", "eq", "#640000", D(cmp="css_color")), FAIL)
    ck("W4 rgba(50%,50%,50%,0.5) == #80808080", c5("rgba(50%, 50%, 50%, 0.5)", "eq", "#80808080", D(cmp="css_color")), PASS)
    ck("W4 malformed rgb not a color", w4_color("rgb(., 0, 0)"), None)
    ck("W9 parent present, leaf missing -> is_null PASS", eval_assert5({"kind": "value", "path": "echo/h/x", "op": "is_null"}, {"snap": {"a": 1}}, {"snap": {"echo": {"h": {}}}}, None)[0], PASS)
    ck("W9 parent missing -> is_null FAIL", eval_assert5({"kind": "value", "path": "echo/h/x", "op": "is_null"}, {"snap": {"a": 1}}, {"snap": {"x": 1}}, None)[0], FAIL)
    ck("W9 parent missing -> in ['',null] FAIL", eval_assert5({"kind": "value", "path": "dl/head", "op": "in", "value": ["", None]}, {"snap": {"a": 1}}, {"snap": {"x": 1}}, None)[0], FAIL)
    ck("W9 ancestor null -> is_null PASS", eval_assert5({"kind": "value", "path": "echo/headers/authorization", "op": "is_null"}, {"snap": {"a": 1}}, {"snap": {"echo": None}}, None)[0], PASS)
    ck("W9 intermediate container missing -> is_null FAIL", eval_assert5({"kind": "value", "path": "echo/headers/authorization", "op": "is_null"}, {"snap": {"a": 1}}, {"snap": {"echo": {"m": 1}}}, None)[0], FAIL)
    ck("W9 single-segment missing -> eq '' PASS", eval_assert5({"kind": "value", "path": "err", "op": "eq", "value": ""}, {"snap": {"a": 1}}, {"snap": {"x": 1}}, None)[0], PASS)
    ck("list_ordered set_eq different order -> FAIL", c5(["b", "a"], "set_eq", ["a", "b"], D(list_ordered=True)), FAIL)
    ck("list_ordered set_eq same order -> PASS", c5(["a", "b "], "set_eq", ["a", "b"], D(list_ordered=True)), PASS)
    ck("undeclared set_eq different order -> PASS", c5(["b", "a"], "set_eq", ["a", "b"], D()), PASS)
    ck("keep_trailing_ws '> ' != '>'", c5({"edit#1": ">"}, "eq", {"edit#1": "> "}, D(keep_trailing_ws=True)), FAIL)
    ck("undeclared '> ' == '>' (W2)", c5({"edit#1": ">"}, "eq", {"edit#1": "> "}, D()), PASS)
    ck("patch codebeautify output zero_width_semantic", FieldDecls({}, app="codebeautify").lookup("output").get("zero_width_semantic"), True)
    ck("patch obsidian base/header ordered, base/rows unaffected", (FieldDecls({}, app="obsidian").lookup("base/header").get("list_ordered"),
                                                           FieldDecls({}, app="obsidian").lookup("base/rows").get("list_ordered")), (True, None))
    ck("patch non-matching app unaffected", FieldDecls({}, app="convertcase").lookup("output").get("cmp"), "text")
    ck("casefold_eq EXPENSE == Expense", c5("EXPENSE", "eq", "Expense", D(cmp="casefold_eq")), PASS)
    ck("casefold_eq symmetric", c5("Expense", "eq", "EXPENSE", D(cmp="casefold_eq")), PASS)
    ck("casefold_eq no trim", c5("EXPENSE ", "eq", "Expense", D(cmp="casefold_eq")), FAIL)
    ck("casefold_eq preserves glyphs", c5("EXPENSE", "eq", "Expense▾", D(cmp="casefold_eq")), FAIL)
    ck("casefold_eq rejects extra words", c5("Expense total", "eq", "Expense", D(cmp="casefold_eq")), FAIL)
    ck("casefold_eq None vs '' -> FAIL", c5(None, "eq", "", D(cmp="casefold_eq")), FAIL)
    ck("casefold_eq list elementwise + length", (c5(["A", "b"], "eq", ["a", "B"], D(cmp="casefold_eq")), c5(["A"], "eq", ["a", "B"], D(cmp="casefold_eq"))), (PASS, FAIL))
    ck("casefold_eq dict values folded, keys exact", (c5({"k": "A"}, "eq", {"k": "a"}, D(cmp="casefold_eq")), c5({"K": "a"}, "eq", {"k": "a"}, D(cmp="casefold_eq"))), (PASS, FAIL))
    ck("casefold_eq bool != int", (c5(True, "eq", 1, D(cmp="casefold_eq")), c5(1, "eq", "1", D(cmp="casefold_eq"))), (FAIL, FAIL))
    ck("casefold_eq default text stays case sensitive", c5("EXPENSE", "eq", "Expense", D()), FAIL)
    LONG = "x" * 4000 + "\n" + "1,234.50 " * 400 + "\t\u200b$"
    EDGE = ["", "  ", "$", None, LONG, "+", "-", ".", "%", "rgb(", "#", "\n", "\u200b", [], ["", None], {}, {"k": ""}, 0, False, "€-", "1,2,3", "∞"]
    bad = []; nrun = 0
    for cname in sorted(COMPARATORS):
        extra = {"separators": [","]} if cname == "separator_ws_insensitive" else {}
        for decl in (D(cmp=cname, **extra), D(cmp=cname, empty_select=True, input_box=True, unit_label=True, indent_tab_width=4, paragraphs=True, list_ordered=True, **extra),
                     D(cmp=cname, channel="C", **extra)):
            for op in OPS:
                for o in EDGE + [ABSENT]:
                    for e in EDGE:
                        nrun += 1
                        try:
                            v = c5(o, op, e, decl, before=(o if op == "unchanged" else None))
                            if v not in (PASS, FAIL, ERROR): bad.append((cname, op, repr(o)[:20], repr(e)[:20], "ret %r" % (v,)))
                        except CmpError:
                            if op not in ("re", "len_eq", "len_chars", "len_lines", "len_items"): bad.append((cname, op, repr(o)[:20], repr(e)[:20], "CmpError"))
                        except Exception as ex:
                            bad.append((cname, op, repr(o)[:20], repr(e)[:20], repr(ex)[:80]))
    HUGE = ("1,234.50 \n" * 200000) + "$"; hb = []
    for cname in sorted(COMPARATORS):
        extra = {"separators": [","]} if cname == "separator_ws_insensitive" else {}
        for op in ("eq", "ne", "contains", "not_contains", "in", "set_eq", "re", "len_lines", "prefix", "ge"):
            try: c5(HUGE, op, (r".*" if op == "re" else (3 if op == "len_lines" else ([HUGE] if op in ("in", "set_eq") else HUGE))), D(cmp=cname, **extra))
            except Exception as ex: hb.append((cname, op, repr(ex)[:60]))
    ck("large string (2MB) x every comparator x 10 ops no raise%s" % ((":" + repr(hb[:3])) if hb else ""), len(hb), 0)
    ck("boundary sweep %d cases no comparator defect%s" % (nrun, (":" + repr(bad[:3])) if bad else ""), len(bad), 0)
    n_bad = 0
    for name, ok, got, want in T:
        if not ok: n_bad += 1
        print("%-4s %s%s" % ("ok" if ok else "FAIL", name, "" if ok else "  got=%r want=%r" % (got, want)))
    print("comparators %s selftest: %d/%d ok" % (VERSION, len(T) - n_bad, len(T)))
    return 1 if n_bad else 0


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["selftest"]: sys.exit(_selftest())
    print(__doc__)
