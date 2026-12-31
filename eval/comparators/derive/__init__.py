# -*- coding: utf-8 -*-
import re

__all__ = ["DeriveError", "parse_rule", "REGISTRY", "SAMPLES"]


class DeriveError(ValueError):
    pass


def _args(s):
    out = {}
    for p in [x.strip() for x in (s or "").split(",") if x.strip()]:
        if "=" not in p: raise DeriveError("derive argument must be key=value: %r" % p)
        k, v = p.split("=", 1); out[k.strip()] = v.strip()
    return out


def _flag(a, k, d):
    v = a.get(k, d)
    if str(v) not in ("0", "1"): raise DeriveError("parameter %s only accepts 0 / 1" % k)
    return str(v) == "1"


def _lines(a):
    trim_end, empty, nonblank = _flag(a, "trim_end", "1"), int(a.get("empty", "0")), _flag(a, "nonblank", "0")
    if empty not in (0, 1): raise DeriveError("lines empty only accepts 0 / 1")
    bad = set(a) - {"trim_end", "empty", "nonblank"}
    if bad: raise DeriveError("lines unknown parameter(s): %s" % sorted(bad))
    def f(v):
        if not isinstance(v, str): raise DeriveError("lines source must be a string")
        t = v.replace("\r\n", "\n").replace("\r", "\n")
        if trim_end: t = t.rstrip("\n")
        if t == "": return empty
        ls = t.split("\n")
        return sum(1 for x in ls if x.strip()) if nonblank else len(ls)
    return f


def _len(a):
    unit = a.get("unit", "cp")
    if unit not in ("cp", "utf16"): raise DeriveError("len unit only accepts cp / utf16")
    if set(a) - {"unit"}: raise DeriveError("len unknown parameter(s): %s" % sorted(set(a) - {"unit"}))
    def f(v):
        if not isinstance(v, str): raise DeriveError("len source must be a string")
        return len(v.encode("utf-16-le", "surrogatepass")) // 2 if unit == "utf16" else len(v)
    return f


_WHERE_RX = re.compile(r"^([A-Za-z_][\w]*):(true|false|[^,]*)$")


def _count(a):
    off = int(a.get("offset", "0"))
    where = a.get("where")
    wk = wv = None
    if where is not None:
        m = _WHERE_RX.match(where)
        if not m: raise DeriveError("count where must be formatted as key:value")
        wk, wv = m.group(1), {"true": True, "false": False}.get(m.group(2), m.group(2))
    if set(a) - {"offset", "where"}: raise DeriveError("count unknown parameter(s): %s" % sorted(set(a) - {"offset", "where"}))
    def f(v):
        if not isinstance(v, list): raise DeriveError("count source must be a list")
        xs = v
        if wk is not None:
            if not all(isinstance(x, dict) for x in v): raise DeriveError("count where source must be a list of dicts")
            xs = [x for x in v if x.get(wk) == wv]
        return len(xs) + off
    return f


def _box_px(a):
    dim = a.get("dim", "w")
    if dim not in ("w", "h"): raise DeriveError("box_px dim only accepts w / h")
    if set(a) - {"dim"}: raise DeriveError("box_px unknown parameter(s): %s" % sorted(set(a) - {"dim"}))
    def f(v):
        if v is None: return v
        b = v.get("box") if isinstance(v, dict) else None
        if not (isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)):
            raise DeriveError("box_px source must be a dict containing box:[l,t,r,b]")
        n = (b[2] - b[0]) if dim == "w" else (b[3] - b[1])
        if n != int(n): raise DeriveError("box_px box edge is not an integer pixel value")
        return dict(v, **{("width" if dim == "w" else "height"): "%dpx" % int(n)})
    return f


def _first_line(a):
    n = a.get("n", "200"); unit = a.get("unit", "utf16")
    if not str(n).isdigit() or int(n) < 1: raise DeriveError("first_line n must be a positive integer")
    if unit not in ("cp", "utf16"): raise DeriveError("first_line unit only accepts cp / utf16")
    if set(a) - {"n", "unit"}: raise DeriveError("first_line unknown parameter(s): %s" % sorted(set(a) - {"n", "unit"}))
    n = int(n)
    def f(v):
        if v is None: return v
        if not isinstance(v, str): raise DeriveError("first_line source must be a string")
        t = v.split("\n", 1)[0]
        if unit == "cp": return t[:n]
        b = t.encode("utf-16-le", "surrogatepass")[:2 * n]
        return b.decode("utf-16-le", "ignore")
    return f


def _only_item(a):
    if a: raise DeriveError("only_item takes no arguments")
    def f(v):
        if isinstance(v, list):
            if len(v) != 1: raise DeriveError("only_item source must have exactly 1 item (got %d)" % len(v))
            return v[0]
        return v
    return f


def _join_list(a):
    sep = a.get("sep", "space")
    if sep not in ("space", "nl", "none"): raise DeriveError("join_list sep only accepts space / nl / none")
    if set(a) - {"sep"}: raise DeriveError("join_list unknown parameter(s): %s" % sorted(set(a) - {"sep"}))
    j = {"space": " ", "nl": "\n", "none": ""}[sep]
    def f(v):
        if v is None or isinstance(v, str): return v
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v): raise DeriveError("join_list source must be a list of strings")
        return j.join(x.strip() for x in v if x.strip() != "")
    return f


REGISTRY = {"lines": _lines, "len": _len, "count": _count, "box_px": _box_px, "first_line": _first_line, "only_item": _only_item, "join_list": _join_list}

SAMPLES = [
    ("lines()", "a\nb\nc\n", 3), ("lines()", "", 0), ("lines(trim_end=0)", "a\nb\n", 3), ("lines(empty=1)", "", 1),
    ("lines(nonblank=1)", "a\n\n  \nb", 2), ("lines()", "one line", 1),
    ("len()", "héllo", 5), ("len(unit=utf16)", "a😀", 3), ("len()", "", 0),
    ("count()", [1, 2, 3], 3), ("count(offset=-1)", ["h", "a", "b"], 2),
    ("count(where=checked:false)", [{"checked": True}, {"checked": False}, {"checked": False}], 2), ("count()", [], 0),
    ("box_px(dim=w)", {"box": [731, 463, 844, 499], "width": None}, {"box": [731, 463, 844, 499], "width": "113px"}),
    ("box_px(dim=h)", {"box": [731, 463, 844, 499]}, {"box": [731, 463, 844, 499], "height": "36px"}),
    ("box_px()", {"box": [748, 463, 827, 489], "alt": "x"}, {"box": [748, 463, 827, 489], "alt": "x", "width": "79px"}),
    ("first_line(n=5)", "abcdefg\nxyz", "abcde"), ("first_line()", "short\nline2", "short"), ("first_line(n=3)", "a😀bc", "a😀"),
    ("first_line(n=3,unit=cp)", "a😀bc", "a😀b"),
    ("only_item()", ["Text"], "Text"), ("only_item()", "Text", "Text"), ("only_item()", [None], None),
    ("join_list()", ["object {1}", " html {3} "], "object {1} html {3}"), ("join_list(sep=nl)", ["a", "", "b"], "a\nb"), ("join_list()", "x y", "x y"),
]

_RULE_RX = re.compile(r"^\*derive:([a-z_]+)(?:\((.*)\))?\*$")


def parse_rule(key):
    m = _RULE_RX.match(key or "")
    if not m: return None
    name, args = m.group(1), m.group(2)
    if name not in REGISTRY: raise DeriveError("unregistered derive rule %r (allowed: %s)" % (name, ", ".join(sorted(REGISTRY))))
    return REGISTRY[name](_args(args))


def selftest():
    bad = []
    for rule, src, want in SAMPLES:
        got = parse_rule("*derive:%s*" % rule)(src)
        if got != want: bad.append((rule, src, want, got))
    per = {}
    for rule, _, _ in SAMPLES: per[rule.split("(")[0]] = per.get(rule.split("(")[0], 0) + 1
    short = [k for k in REGISTRY if per.get(k, 0) < 3]
    return bad, short
