#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone MontageBench Display-Equivalence & Deduplicated Function-Point Scorer.

Evaluates the closed, audited 112-rule field-scoped display-equivalence suite
(`display_equiv_rules.json`) on top of exact field-type comparators, computing both
end-to-end `TaskPass` and deduplicated `FuncPass` from `per_task.jsonl` (and
optional raw `runs/<task>/reads.json` files for typed raw-read projection rules).
"""
import collections
import colorsys
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, ROUND_HALF_UP
import glob
import html
import json
import os
from pathlib import Path
import re
import unicodedata
import urllib.parse


def _strip_gutter(s):
    if not isinstance(s, str):
        return s
    m = re.match(r'^\s*(?:1\s*\n\s*2\s*\n(?:\s*\d+\s*\n)*)', s)
    if m:
        return s[m.end():]
    m2 = re.match(r'^\s*1234\d*\s*\n\s*', s)
    if m2:
        return s[m2.end():]
    lines = s.splitlines()
    if len(lines) >= 2 and lines[0].strip() == "1":
        out = []
        expect_num = 1
        matched_nums = 0
        i = 0
        while i < len(lines):
            if lines[i].strip() == str(expect_num):
                expect_num += 1
                matched_nums += 1
                i += 1
                if i < len(lines):
                    out.append(lines[i])
                    i += 1
            else:
                out.append(lines[i])
                i += 1
        if matched_nums >= 2:
            return "\n".join(out)
    return s


def _parse_ratio(s):
    if not isinstance(s, str):
        return None
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*:\s*1\s*', s)
    return float(m.group(1)) if m else None


def _parse_currency(s):
    if not isinstance(s, str):
        return None
    st = s.strip()
    paren = st.startswith("(") and st.endswith(")")
    if paren:
        st = st[1:-1].strip()
    m = re.fullmatch(r'([+-]?)\s*([$€£¥]?)\s*([+-]?)\s*([\d,]+(?:\.\d+)?)', st)
    if not m:
        return None
    s1, sym, s2, num = m.group(1), m.group(2), m.group(3), m.group(4)
    if not sym or (s1 and s2):
        return None
    neg = paren or s1 == "-" or s2 == "-"
    val = float(num.replace(",", ""))
    return sym, (-val if neg else val)


def _parse_pure_num_or_pct(s):
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return "", float(s)
    if not isinstance(s, str):
        return None
    m = re.fullmatch(r'\s*([+-]?)\s*([\d,]+(?:\.\d+)?)\s*(%?)\s*', s)
    if not m:
        return None
    sign = -1.0 if m.group(1) == "-" else 1.0
    try:
        return m.group(3), sign * float(m.group(2).replace(",", ""))
    except Exception:
        return None


def _parse_calendar_date(s):
    if not isinstance(s, str):
        return None
    st = s.strip()
    m_iso = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', st)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return (y, mo, d)
    m_mdy = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})', st)
    if m_mdy:
        mo, d, y = int(m_mdy.group(1)), int(m_mdy.group(2)), int(m_mdy.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return (y, mo, d)
    return None


def _norm_ym(s):
    if not isinstance(s, str):
        return s

    def _rep(m):
        y, mo = int(m.group(1)), int(m.group(2))
        return f"{y * 12 + mo} payments"

    s2 = re.sub(r'\b(\d+)\s*y(?:ears?)?\s+(\d+)\s*m(?:onths?)?\b', _rep, s, flags=re.I)
    s2 = re.sub(r'\b(\d+)\s*months?\b', r'\1 payments', s2, flags=re.I)
    return re.sub(r'\s+', ' ', s2).strip()


def _tokens(s):
    return set(re.findall(r'[a-z0-9\u4e00-\u9fff]+', str(s).lower()))


def _strip_invis(s):
    return "".join(ch for ch in unicodedata.normalize("NFKC", s) if unicodedata.category(ch) != "Cf")


_CKVURL_LOCAL_RX = re.compile(
    r"^(?:https?://)?(?:(?:www\.)?checkvist\.com|127\.0\.0\.1|localhost)(?::\d+)?(/[^?#]*)?(?:\?[^#]*)?(?:#(.*))?$",
    re.I,
)
_EVN_BASE = {
    "": "home", "notes": "notes", "tasks": "tasks", "files": "files",
    "notebooks": "notebooks", "tags": "tag", "trash": "trash",
    "shortcuts": "shortcuts", "shared": "shared", "calendar": "calendar",
    "search": "search", "templates": "templates",
}


def _ckv_page_local(v):
    if not isinstance(v, str):
        return None
    m = _CKVURL_LOCAL_RX.match(v.strip())
    if not m:
        return None
    path, h = m.group(1) or "/", m.group(2) or ""
    if re.match(r"^/checklists/?$", path):
        return {"archive": "archived", "archived": "archived", "due": "due", "tags": "tags"}.get(h or "main", "lists")
    if re.match(r"^/checklists/due", path):
        return "due"
    if re.match(r"^/checklists/\d+", path):
        return "list"
    if re.match(r"^/search", path):
        return "search"
    if re.match(r"^/auth/profile", path):
        return {"appearance": "settings", "tools": "tools"}.get(h or "status", "profile")
    return "other"


def _evn_page_proj(v):
    ks = ("url", "tags", "settings", "editor")
    if not (isinstance(v, dict) and all(k in v for k in ks)):
        return None
    if not isinstance(v["url"], str) or any(not isinstance(v[k], bool) for k in ks[1:]):
        return None
    if "spaces" in v and not isinstance(v["spaces"], bool):
        return None
    h = v["url"].split("#", 1)[1] if "#" in v["url"] else ""
    h = re.sub(r"^/", "", h).split("?")[0]
    base = _EVN_BASE.get(h.split("/")[0])
    ov = "settings" if v["settings"] else ("tags" if v["tags"] else ("spaces" if v.get("spaces") else None))
    return (ov or base or "other") + ("@opened" if v["editor"] and not ov else "")


def _evn_dtitle_proj(v):
    fold = lambda t: re.sub(r"\s+", " ", t).strip()
    if isinstance(v, str):
        return fold(v)
    if not (isinstance(v, dict) and "text" in v):
        return None
    t, c = v.get("text"), v.get("count")
    if not isinstance(t, str):
        return None
    t = fold(t)
    if isinstance(c, str) and c.strip() and not t.endswith(fold(c)):
        t = t + " " + fold(c)
    return t


def _evn_block_proj_one(b):
    if not isinstance(b, dict) or "kind" not in b:
        return None
    IT = lambda x: re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x
    k = b.get("kind")
    if k == "row" and isinstance(b.get("cells"), list):
        return ["tr", " | ".join(IT(c) or "" for c in b["cells"])]
    t = IT(b.get("text"))
    od = b.get("ordered")
    if isinstance(od, str):
        od = {"list_item_ordered": True, "list_item_unordered": False}.get(od.strip().lower(), od)
    lv = b.get("level")
    if isinstance(lv, str):
        m = re.fullmatch(r"\s*(?:heading|h)\s*([1-6])\s*", lv, re.I)
        lv = int(m.group(1)) if m else lv
    if k == "heading" and isinstance(lv, int) and not isinstance(lv, bool) and 1 <= lv <= 6:
        return ["h%d" % lv, t]
    if k == "listitem" and isinstance(od, bool):
        return ["ol" if od else "ul", t]
    if k == "todo":
        return ["todo", t]
    if k in ("paragraph", "toc"):
        return ["p", t]
    if k == "toggle":
        return ["en-toggle", t]
    if k == "other" and isinstance(b.get("tag"), str) and b["tag"].strip():
        return [b["tag"].strip().lower(), t]
    return None


def _obs_px(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*px\s*", v, re.I)
        if m:
            return float(m.group(1))
    return None


def _obs_headings_proj(raw):
    if not (isinstance(raw, dict) and isinstance(raw.get("headings"), list) and "base_font_size" in raw):
        return None
    b = _obs_px(raw.get("base_font_size"))
    if not b or b <= 0:
        return None
    ratios = []
    for h in raw["headings"]:
        fs = _obs_px(h.get("own_font_size")) if isinstance(h, dict) else None
        ratios.append((fs / b) if fs is not None else None)
    valid_r = [r for r in ratios if r is not None]
    max_r = max(valid_r) if valid_r else 0.0
    out = []
    for h, r in zip(raw["headings"], ratios):
        if r is None or not isinstance(h, dict) or not isinstance(h.get("text"), str):
            out.append(None)
            continue
        txt = re.sub(r"\s+", " ", h["text"]).strip()
        if r >= 1.65:
            lv = 1
        elif 1.50 <= r < 1.65:
            lv = 2 if max_r >= r * 1.08 else 1
        elif 1.22 <= r < 1.50:
            has_larger_h2 = any(x >= r * 1.08 and x < 1.50 for x in valid_r)
            lv = 3 if (r <= 1.28 and has_larger_h2) else 2
        elif 1.08 <= r < 1.22:
            lv = 3 if not any(1.22 <= x < 1.50 for x in valid_r) else 4
        elif 0.95 <= r < 1.08:
            lv = 5
        else:
            out.append(None)
            continue
        out.append(f"{lv} {txt}")
    return out


def _cb_view_target_proj(v):
    if not (isinstance(v, dict) and "address" in v):
        return None
    a, t = v.get("address"), v.get("text")
    if not isinstance(a, str) or "#" not in a or not isinstance(t, str) or not t.strip():
        return None
    frag = urllib.parse.unquote(a.split("#", 1)[1])
    if not frag:
        return None
    return frag + ": " + re.sub(r"\s+", " ", t.replace("\u00a0", " ")).strip()[:60]


def _load_raw_step_value(runs_dir, rid, task, step_idx, field_key, cache):
    if not runs_dir:
        return None
    runs_dir_s = str(runs_dir)
    ckey = (runs_dir_s, rid or task)
    if ckey not in cache:
        data = None
        cand_dirs = []
        if rid:
            p = os.path.join(runs_dir_s, str(rid))
            if os.path.isdir(p):
                cand_dirs.append(p)
        if not cand_dirs and task:
            p_exact = os.path.join(runs_dir_s, str(task))
            if os.path.isdir(p_exact):
                cand_dirs.append(p_exact)
            cand_dirs.extend(sorted(glob.glob(os.path.join(runs_dir_s, f"{task}_*"))))
        for d in reversed(cand_dirs):
            rp = os.path.join(d, "reads.json")
            if os.path.isfile(rp):
                try:
                    with open(rp, encoding="utf-8-sig") as fh:
                        j = json.load(fh)
                    r0 = (j.get("results") or [{}])[0]
                    smap = {}
                    for st in (r0.get("per_step") or r0.get("steps") or []):
                        idx = st.get("index") if st.get("index") is not None else st.get("step")
                        vals = st.get("snap") if isinstance(st.get("snap"), dict) else (st.get("values") or {})
                        if idx is not None:
                            step_no = (idx + 1) if st.get("index") is not None else idx
                            smap[step_no] = vals
                    if isinstance(r0.get("snap0"), dict):
                        smap.setdefault(0, r0["snap0"])
                    data = smap
                    break
                except Exception:
                    pass
        cache[ckey] = data
    smap = cache[ckey]
    if not smap or step_idx not in smap:
        return None
    return smap[step_idx].get(field_key)


def _strip_monaco_gutter(s):
    """Strip ONLY an exact contiguous Monaco/CodeMirror line-number gutter prefix ('123...N' or '1\\n2\\n...\\nN\\n')."""
    if not isinstance(s, str) or not s:
        return None
    s2 = s.replace("\u00a0", " ")
    m = re.match(r"^(1\d*)(?:\s*)(.*)$", s2, re.S)
    if m:
        digs, rest = m.group(1), m.group(2)
        acc, n = "", 1
        while len(acc) < len(digs):
            acc += str(n)
            n += 1
        if acc == digs and rest:
            return rest
    lines = s2.strip().splitlines()
    k = 0
    while k < len(lines) and lines[k].strip() == str(k + 1):
        k += 1
    if k >= 1 and k < len(lines):
        return "\n".join(lines[k:])
    return None


def _color_to_hsv(c):
    if not isinstance(c, str):
        return None
    t = re.sub(r"\s+", "", c).lower()
    m = re.fullmatch(r"#([0-9a-f]{6})", t)
    if m:
        hx = m.group(1)
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    else:
        m = re.fullmatch(r"rgba?\((\d+),(\d+),(\d+)(?:,([\d.]+))?\)", t)
        if not m or (m.group(4) is not None and float(m.group(4)) <= 0):
            return None
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return (h * 360.0, s, v)


_PURE_NUM_SCI_RX = re.compile(
    r"^\s*([+-]?)\s*(C\$|A\$|[$€£¥₹])?\s*([+-]?)\s*(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE]([+-]?\d+))?\s*(%?)\s*$"
)


def _parse_decimal_unit(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        s = repr(v)
    elif isinstance(v, str):
        s = v
    else:
        return None
    m = _PURE_NUM_SCI_RX.match(s)
    if not m:
        return None
    sgn1, cur, sgn2, mant, exp_s, pct = m.groups()
    if sgn1 and sgn2:
        return None
    sgn = sgn1 or sgn2
    raw = f"{sgn}{mant.replace(',', '')}" + (f"e{exp_s}" if exp_s else "")
    try:
        d = Decimal(raw)
    except InvalidOperation:
        return None
    dec_places = None if exp_s else (len(mant.split(".", 1)[1]) if "." in mant else 0)
    return (cur or "", pct or "", d, dec_places, bool(exp_s))


def _norm_inline_usd(s):
    def repl(m):
        try:
            d = Decimal(m.group(1).replace(",", ""))
            sd = format(d.normalize(), "f")
            if "." in sd:
                sd = sd.rstrip("0").rstrip(".")
            return "$" + sd
        except Exception:
            return m.group(0)
    return re.sub(r"\$([0-9][0-9,]*(?:\.[0-9]+)?)", repl, s)


def _walk_json_path(obj, parts):
    cur = obj
    for p in parts:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        elif isinstance(cur, list) and p.isdigit() and 0 <= int(p) < len(cur):
            cur = cur[int(p)]
        else:
            return (False, None)
    return (True, cur)


def _match_rule_base(rule, exp, obs):
    if obs is None or (isinstance(obs, dict) and obs.get("__state__") == "ABSENT") or obs == "" or obs == []:
        return False
    kind = rule["kind"]

    if kind == "strip_editor_line_numbers":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        o2 = _strip_gutter(obs)
        if o2 == obs:
            return False
        e_lines = [ln.strip() for ln in exp.strip().splitlines()]
        o_lines = [ln.strip() for ln in o2.strip().splitlines()]
        return e_lines == o_lines and len(e_lines) > 0

    if kind == "ratio_tol":
        v1, v2 = _parse_ratio(exp), _parse_ratio(obs)
        return v1 is not None and v2 is not None and abs(v1 - v2) <= float(rule["tol"])

    if kind == "currency_canon_tol":
        c1, c2 = _parse_currency(exp), _parse_currency(obs)
        return c1 is not None and c2 is not None and c1[0] == c2[0] and abs(c1[1] - c2[1]) <= float(rule["tol"])

    if kind == "pure_number_or_percent_tol":
        p1, p2 = _parse_pure_num_or_pct(exp), _parse_pure_num_or_pct(obs)
        if p1 is None or p2 is None or p1[0] != p2[0]:
            return False
        tol = max(float(rule.get("tol_abs", 0.0051)), abs(p1[1]) * float(rule.get("tol_rel", 0.0001)))
        return abs(p1[1] - p2[1]) <= tol

    if kind == "hex_casefold":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e, o = exp.strip(), obs.strip()
        return bool(re.fullmatch(r'[0-9a-fA-F]{8,}', e)) and e.lower() == o.lower()

    if kind == "toast_token_match":
        thr = float(rule.get("min_jaccard", 0.70))

        def _elem_match(a, b):
            if a is None or b is None:
                return False
            e, o = str(a).strip(), str(b).strip()
            if not e or not o:
                return False
            t1, t2 = _tokens(e), _tokens(o)
            if not t1 or not t2:
                return False
            return t1 == t2 or (len(t1 & t2) / len(t1 | t2)) >= thr

        if isinstance(exp, list) or isinstance(obs, list):
            if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0):
                return False
            return all(_elem_match(a, b) for a, b in zip(exp, obs))
        return _elem_match(exp, obs)

    if kind == "list_strip_tooltip_q":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False

        def _clean(x):
            if isinstance(x, list):
                return [_clean(i) for i in x]
            if isinstance(x, str):
                return re.sub(r'\s*\?$', '', x.strip())
            return x

        return _clean(exp) == _clean(obs)

    if kind == "ws_collapse_exact":
        return isinstance(exp, str) and isinstance(obs, str) and re.sub(r'\s+', '', exp) == re.sub(r'\s+', '', obs)

    if kind == "list_ws_collapse_exact":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False
        return all(
            isinstance(a, str) and isinstance(b, str) and re.sub(r'\s+', '', a) == re.sub(r'\s+', '', b)
            for a, b in zip(exp, obs)
        )

    if kind == "strip_trailing_star_and_ws":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        return re.sub(r'\s*\*$', '', exp.strip()) == re.sub(r'\s*\*$', '', obs.strip())

    if kind == "html_entity_unescape":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if ("<!--" in exp) != ("<!--" in obs):
            return False
        e = html.unescape(exp).replace("\r\n", "\n").strip()
        o = html.unescape(obs).replace("\r\n", "\n").strip()
        return e == o

    if kind == "numeric_charref_only":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if ("<!--" in exp) != ("<!--" in obs):
            return False

        def _dec_num(s):
            return re.sub(r'&#(?:x([0-9a-fA-F]+)|(\d+));', lambda m: chr(int(m.group(1), 16) if m.group(1) else int(m.group(2))), s)

        return _dec_num(exp).replace("\r\n", "\n").strip() == _dec_num(obs).replace("\r\n", "\n").strip()

    if kind == "intertag_ws_only":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if ("<!--" in exp) != ("<!--" in obs):
            return False
        if "<" in exp and "<" in obs:
            e = re.sub(r'>\s+<', '><', exp.strip())
            o = re.sub(r'>\s+<', '><', obs.strip())
            if e == o:
                return True
        if exp.strip()[:1] in ("{", "[") and obs.strip()[:1] in ("{", "["):
            try:
                if json.loads(exp) == json.loads(obs):
                    return True
            except Exception:
                pass
        return False

    if kind == "multiline_html_indent_only":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if not ("<" in exp and "<" in obs and "\n" in exp and "\n" in obs):
            return False
        if ("<!--" in exp) != ("<!--" in obs):
            return False
        e = re.sub(r'>\s+<', '><', re.sub(r'\s+', ' ', exp.strip()))
        o = re.sub(r'>\s+<', '><', re.sub(r'\s+', ' ', obs.strip()))
        return e == o

    if kind == "json_or_trailing_zero_equiv":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if exp.strip()[:1] in ("{", "[") and obs.strip()[:1] in ("{", "["):
            try:
                if json.loads(exp) == json.loads(obs):
                    return True
            except Exception:
                pass
        e = re.sub(r'(\d)\.0+\b', r'\1', exp.strip())
        o = re.sub(r'(\d)\.0+\b', r'\1', obs.strip())
        return e == o

    if kind == "edge_ws_trim":
        return isinstance(exp, str) and isinstance(obs, str) and exp.strip() == obs.strip()

    if kind == "strip_brackets":
        return isinstance(exp, str) and isinstance(obs, str) and exp.strip().strip("[]") == obs.strip().strip("[]")

    if kind == "list_order_insensitive":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False
        try:
            return sorted(json.dumps(x, sort_keys=True) for x in exp) == sorted(json.dumps(x, sort_keys=True) for x in obs)
        except Exception:
            return False

    if kind == "years_months_to_payments":
        return isinstance(exp, str) and isinstance(obs, str) and _norm_ym(exp) == _norm_ym(obs)

    if kind == "leading_int_unit":
        if isinstance(exp, int) or (isinstance(exp, str) and exp.strip().isdigit()):
            want = int(exp) if isinstance(exp, int) else int(exp.strip())
            if isinstance(obs, str):
                m = re.match(r'^\s*(\d+)\s*(?:additions?|removals?|added|removed|chunks?|lines?)?\s*$', obs, flags=re.I)
                return bool(m and int(m.group(1)) == want)
        return False

    if kind == "colon_space_fold":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False

        def _cf(s):
            ls = [re.sub(r'\s*:\s*', ': ', ln.strip()).rstrip(':') for ln in s.replace("\r\n", "\n").splitlines() if ln.strip()]
            return "\n".join(ls)

        return _cf(exp) == _cf(obs)

    if kind == "char_map":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        mp = rule.get("mapping") or {}
        e, o = exp, obs
        for k, v in mp.items():
            e = e.replace(k, v)
            o = o.replace(k, v)
        return e.strip() == o.strip()

    if kind == "hex_hash_optional":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e = exp.strip().lstrip("#").lower()
        o = obs.strip().lstrip("#").lower()
        return bool(re.fullmatch(r'[0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8}', e)) and e == o

    if kind == "nfkc_nows_invisible_strip":
        if isinstance(exp, str) and isinstance(obs, str):
            return re.sub(r'\s+', '', _strip_invis(exp)) == re.sub(r'\s+', '', _strip_invis(obs))
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs):
            return all(
                isinstance(a, str) and isinstance(b, str)
                and re.sub(r'\s+', '', _strip_invis(a)) == re.sub(r'\s+', '', _strip_invis(b))
                for a, b in zip(exp, obs)
            )
        return False

    if kind == "date_mdy_iso_equiv":
        d1, d2 = _parse_calendar_date(exp), _parse_calendar_date(obs)
        return d1 is not None and d2 is not None and d1 == d2

    if kind == "strip_leading_bullet":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e = re.sub(r'^[●•▪◦◆◇\s]+', '', exp.strip())
        o = re.sub(r'^[●•▪◦◆◇\s]+', '', obs.strip())
        return e == o and bool(e)

    if kind == "list_json_elem_equiv":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False
        for a, b in zip(exp, obs):
            if a == b:
                continue
            if isinstance(a, str) and isinstance(b, str) and a.strip()[:1] in "{[" and b.strip()[:1] in "{[":
                try:
                    if json.loads(a) == json.loads(b):
                        continue
                except Exception:
                    return False
            return False
        return True

    if kind == "bool_bracket_equiv":
        if isinstance(exp, str) and isinstance(obs, bool):
            return (exp.strip() == "[x]" and obs is True) or (exp.strip() == "[ ]" and obs is False)
        if isinstance(obs, str) and isinstance(exp, bool):
            return (obs.strip() == "[x]" and exp is True) or (obs.strip() == "[ ]" and exp is False)
        return False

    if kind == "json_equiv_preserve_multiline":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        es, os_ = exp.strip(), obs.strip()
        if not (es[:1] in "{[" and os_[:1] in "{["):
            return False
        if ("\n" in es) != ("\n" in os_):
            return False
        try:
            return json.loads(es) == json.loads(os_)
        except Exception:
            return False

    if kind == "html_entity_and_multiline_indent":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if ("<!--" in exp) != ("<!--" in obs):
            return False
        e = html.unescape(exp).replace("\r\n", "\n").strip()
        o = html.unescape(obs).replace("\r\n", "\n").strip()
        if e == o:
            return True
        if "<" in e and "<" in o and "\n" in e and "\n" in o:
            e2 = re.sub(r'>\s+<', '><', re.sub(r'\s+', ' ', e))
            o2 = re.sub(r'>\s+<', '><', re.sub(r'\s+', ' ', o))
            return e2 == o2
        return False

    if kind == "list_order_ws_insensitive":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False
        if not all(isinstance(x, str) for x in exp + obs):
            return False
        return sorted(re.sub(r'\s+', '', x) for x in exp) == sorted(re.sub(r'\s+', '', x) for x in obs)

    if kind == "nested_list_ws_collapse_exact":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs)):
            return False

        def _norm(x):
            if isinstance(x, str):
                return re.sub(r'\s+', '', x)
            if isinstance(x, list):
                return [_norm(i) for i in x]
            return x

        return _norm(exp) == _norm(obs)

    if kind == "strip_greeting_hi":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e, o = exp.strip(), obs.strip()
        return bool(e and o) and (o == f"Hi {e}" or e == f"Hi {o}")

    if kind == "account_placeholder_nonempty":
        if exp == "<ACCOUNT>" and isinstance(obs, str):
            o = obs.strip()
            return bool(o) and o.lower() not in ("none", "null", "unassigned", "unknown", "n/a", "-")
        return False

    if kind == "stat_prefix_num_tol":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        o2 = re.sub(r'^\s*(?:s2|s²|s|σ2|σ²|σ|x̄|μ|r|n|x)\s*=\s*', '', obs.strip(), flags=re.I)
        if o2 == obs.strip():
            return False
        if o2 == exp.strip():
            return True
        p1, p2 = _parse_pure_num_or_pct(exp), _parse_pure_num_or_pct(o2)
        if p1 is None or p2 is None or p1[0] != p2[0]:
            return False
        tol = max(float(rule.get("tol_abs", 0.0051)), abs(p1[1]) * float(rule.get("tol_rel", 0.0001)))
        return abs(p1[1] - p2[1]) <= tol

    if kind == "dict_ratio_tol":
        if not (isinstance(exp, dict) and isinstance(obs, dict) and set(exp.keys()) == set(obs.keys())):
            return False
        if "ratio" not in exp:
            return False
        for k in exp:
            if k == "ratio":
                continue
            if exp[k] != obs[k]:
                return False
        try:
            v1 = float(str(exp["ratio"]).strip().rstrip(":1"))
            v2 = float(str(obs["ratio"]).strip().rstrip(":1"))
            return abs(v1 - v2) <= float(rule.get("tol", 0.021))
        except Exception:
            return False

    if kind == "crlf_exact":
        return isinstance(exp, str) and isinstance(obs, str) and exp.replace("\r\n", "\n") == obs.replace("\r\n", "\n")

    if kind == "table_indent_ws_fold":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False

        def _tf(s):
            return "\n".join(re.sub(r'[ \t]+', ' ', ln.strip()) for ln in s.replace("\r\n", "\n").strip().splitlines())

        return _tf(exp) == _tf(obs)

    if kind == "ws_space_fold":
        return isinstance(exp, str) and isinstance(obs, str) and re.sub(r'\s+', ' ', exp.strip()) == re.sub(r'\s+', ' ', obs.strip())

    if kind == "dict_edge_ws_trim":
        if not (isinstance(exp, dict) and isinstance(obs, dict) and set(exp.keys()) == set(obs.keys())):
            return False
        for k in exp:
            a, b = exp[k], obs[k]
            if isinstance(a, str) and isinstance(b, str):
                if a.strip() != b.strip():
                    return False
            elif a != b:
                return False
        return True

    if kind == "strip_local_host_prefix":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        o2 = re.sub(r'^(?:https?://)?(?:127\.0\.0\.1|localhost)(?::\d+)?/', '', obs.strip())
        return o2 != obs.strip() and o2 == exp.strip().lstrip("/")

    if kind == "ws_collapse_or_list":
        if isinstance(exp, str) and isinstance(obs, str):
            return re.sub(r'\s+', '', exp) == re.sub(r'\s+', '', obs)
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs):
            return all(isinstance(a, str) and isinstance(b, str) and re.sub(r'\s+', '', a) == re.sub(r'\s+', '', b) for a, b in zip(exp, obs))
        return False

    if kind == "dcode_ellipsis_or_b64pad":
        def _item_ok(e, o):
            if not (isinstance(e, str) and isinstance(o, str)):
                return e == o
            es, os_ = e.strip(), o.strip()
            if es == os_:
                return True
            if "…" in es:
                parts = es.split("…")
                if len(parts) == 2 and len(parts[0]) >= 4 and len(parts[1]) >= 2:
                    if os_.startswith(parts[0]) and os_.endswith(parts[1]) and len(os_) >= len(parts[0]) + len(parts[1]):
                        return True
            if re.fullmatch(r'[A-Za-z0-9+/_-]+={0,2}', es) and re.fullmatch(r'[A-Za-z0-9+/_-]+={0,2}', os_):
                if es.rstrip("=") == os_.rstrip("=") and len(es.rstrip("=")) >= 8:
                    return True
            return False

        if isinstance(exp, str) and isinstance(obs, str):
            return _item_ok(exp, obs)
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs):
            return all(_item_ok(a, b) for a, b in zip(exp, obs))
        return False

    if kind == "calcnet_save_and_month_norm":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        _MONTHS = {
            "january": "jan", "february": "feb", "march": "mar", "april": "apr",
            "may": "may", "june": "jun", "july": "jul", "august": "aug",
            "september": "sep", "october": "oct", "november": "nov", "december": "dec",
        }

        def _cn(s):
            s = s.replace("💾", "")
            s = re.sub(r'(?i)(?:^|\s)save(?=\s|$)', ' ', s)
            s = re.sub(r',\s*', ', ', s)
            for full, abbr in _MONTHS.items():
                s = re.sub(rf'\b{full}\b', abbr, s, flags=re.I)
            return re.sub(r'\s+', ' ', s).strip()

        return _cn(exp) == _cn(obs)

    if kind == "strip_check_glyphs":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False

        def _cg(s):
            s = re.sub(r'[☑☐✓✔✅□■]', ' ', s)
            return re.sub(r'\s+', ' ', s).strip()

        return _cg(exp) == _cg(obs)

    if kind == "xml_indent_or_backslash_amp":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if exp.replace("\\&", "&").strip() == obs.replace("\\&", "&").strip():
            return True
        if exp.lstrip().startswith("<") and obs.lstrip().startswith("<") and ("<!--" in exp) == ("<!--" in obs):
            e2 = re.sub(r'>\s+<', '><', exp.strip())
            o2 = re.sub(r'>\s+<', '><', obs.strip())
            if e2 == o2:
                return True
        return False

    if kind == "qianji_card_label_prefix":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e_num = _parse_pure_num_or_pct(exp)
        if e_num is None or e_num[0] != "":
            return False
        m = re.fullmatch(r'\s*(?:Expense|Income|Balance|支出|收入|结余)\s*[:：]?\s*([+-]?\s*[\d,]+(?:\.\d+)?)\s*', obs, flags=re.I)
        if not m:
            return False
        o_num = _parse_pure_num_or_pct(m.group(1))
        return o_num is not None and o_num[0] == "" and abs(e_num[1] - o_num[1]) <= 1e-6

    if kind == "diffchecker_row_marker_strip":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0):
            return False
        if not all(isinstance(x, str) for x in exp) or not all(isinstance(x, str) for x in obs):
            return False

        def _dm(s):
            return re.sub(r'^(?:[+-]\s+|\s{1,2})', '', s).strip()

        return all(_dm(e) == _dm(o) for e, o in zip(exp, obs))

    if kind == "css_hex_case_only":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        _hex_re = re.compile(r'#[0-9a-fA-F]{3,8}\b')
        if not _hex_re.search(exp) or not _hex_re.search(obs):
            return False
        e2 = _hex_re.sub(lambda m: m.group(0).lower(), exp.strip())
        o2 = _hex_re.sub(lambda m: m.group(0).lower(), obs.strip())
        return e2 == o2

    return False


def match_rule(rule, exp, obs, ctx=None):
    kind = rule["kind"]

    if kind == "postman_monaco_gutter":
        if not ctx:
            return False
        path = str(ctx.get("path") or "")
        if path.startswith("echo/"):
            if not (isinstance(obs, dict) and obs.get("__state__") == "ABSENT"):
                return False
            raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "echo", ctx["reads_cache"])
            if raw is None:
                raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "respBody", ctx["reads_cache"])
            stripped = _strip_monaco_gutter(raw) if isinstance(raw, str) else None
            if not stripped:
                return False
            try:
                dec = json.JSONDecoder()
                j, end_idx = dec.raw_decode(stripped.lstrip())
                rem = stripped.lstrip()[end_idx:].strip()
                if rem:
                    j2 = json.loads(rem)
                    if j2 != j:
                        return False
            except Exception:
                return False
            if not isinstance(j, dict):
                return False
            ok, val = _walk_json_path(j, path.split("/")[1:])
            return bool(ok and val == exp)
        if path == "snippet":
            if not (isinstance(exp, str) and isinstance(obs, str)):
                return False
            stripped = _strip_monaco_gutter(obs)
            return bool(stripped and stripped.strip() == exp.strip())
        return False

    if kind == "checkvist_localhost_page":
        if not (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "page", ctx["reads_cache"])
        proj = _ckv_page_local(raw)
        if ctx.get("op") == "not_null":
            return proj is not None
        return isinstance(exp, str) and proj is not None and proj == exp

    if kind == "teamup_subcal_shown_color":
        if not (isinstance(exp, bool) and isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        m_sc = re.match(r"^subcals/(\d+)/shown$", str(ctx.get("path") or ""))
        if not m_sc:
            return False
        idx = int(m_sc.group(1))
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "subcals", ctx["reads_cache"])
        if not (isinstance(raw, list) and 0 <= idx < len(raw) and isinstance(raw[idx], dict)):
            return False
        item = raw[idx]
        nm = re.sub(r"\s+", " ", str(item.get("name") or "")).strip()
        pairs = {
            "Diary": ("#4770d8", "#b4c5ef"),
            "Rooms": ("#d8135a", "#efa0bc"),
            "Team Alpha": ("#cf2424", "#eba6a6"),
            "Team Beta": ("#542382", "#baa6cc"),
        }
        pair = pairs.get(nm)
        if not pair:
            return False
        col = item.get("fill") if "fill" in item else item.get("shown")
        if not isinstance(col, str):
            return False

        def _rgb(h):
            m = re.fullmatch(r"#([0-9a-fA-F]{6})", h.strip())
            return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else None

        q, c_on, c_off = _rgb(col), _rgb(pair[0]), _rgb(pair[1])
        if not (q and c_on and c_off):
            return False
        d_on = sum((a - b) ** 2 for a, b in zip(q, c_on)) ** 0.5
        d_off = sum((a - b) ** 2 for a, b in zip(q, c_off)) ** 0.5
        if d_on <= 45.0 and d_on * 2.5 <= d_off:
            proj = True
        elif d_off <= 45.0 and d_off * 2.5 <= d_on:
            proj = False
        else:
            return False
        return proj == exp

    if kind == "calcnet_dice_head_raw":
        if not (isinstance(exp, str) and isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "resultHead", ctx["reads_cache"])
        if not (isinstance(raw, dict) and isinstance(raw.get("diceNames"), list)):
            return False
        ds = []
        for x in raw["diceNames"]:
            m_d = re.fullmatch(r"(?:dice\s*)?([1-6])", re.sub(r"\s+", " ", str(x)).strip(), re.I)
            if m_d:
                ds.append(m_d.group(1))
        if not ds:
            return False
        proj = "Dice: " + ", ".join(ds)
        if ctx.get("op") in ("regex", "re"):
            try:
                return bool(re.fullmatch(exp, proj))
            except Exception:
                return False
        return proj == exp

    if kind == "workflowy_completed_hue":
        if not (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        if exp not in ("on", "off", None):
            return False
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "completed", ctx["reads_cache"])
        if not isinstance(raw, dict) or "visible" not in raw:
            return False
        if raw.get("visible") is False:
            return exp is None
        if raw.get("visible") is not True:
            return False
        hsv = _color_to_hsv(raw.get("color"))
        if hsv is None:
            return False
        h, s, _v = hsv
        if s <= 0.20:
            proj = "off"
        elif 180.0 <= h <= 230.0 and s >= 0.35:
            proj = "on"
        else:
            return False
        return proj == exp

    if kind == "goodbudget_status_hue":
        if not (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        if exp not in ("cleared", "uncleared"):
            return False
        m_idx = re.match(r"^txns/rows/(\d+)/status$", str(ctx.get("path") or ""))
        if not m_idx:
            return False
        idx = int(m_idx.group(1))
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "txns", ctx["reads_cache"])
        rows = raw.get("rows") if isinstance(raw, dict) else None
        if not (isinstance(rows, list) and 0 <= idx < len(rows) and isinstance(rows[idx], dict)):
            return False
        st = rows[idx].get("status")
        if not isinstance(st, dict) or "check_color" not in st:
            return False
        cc = st.get("check_color")
        if cc is None:
            proj = "uncleared"
        else:
            hsv = _color_to_hsv(cc)
            if hsv is None:
                return False
            h, s, _v = hsv
            if s <= 0.15:
                proj = "uncleared"
            elif 85.0 <= h <= 165.0 and s >= 0.25:
                proj = "cleared"
            else:
                return False
        return proj == exp

    if kind == "checkvist_pri_hue":
        if not (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        if not (isinstance(exp, int) and not isinstance(exp, bool) and exp in (0, 1, 2, 3, 4)):
            return False
        m_idx = re.match(r"^tree/(\d+)/pri$", str(ctx.get("path") or ""))
        if not m_idx:
            return False
        idx = int(m_idx.group(1))
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "tree", ctx["reads_cache"])
        if not (isinstance(raw, list) and 0 <= idx < len(raw) and isinstance(raw[idx], dict)):
            return False
        item = raw[idx]
        if item.get("checked") is True:
            return False
        fg = _color_to_hsv(item.get("priColor"))
        if fg is None:
            return False
        fh, fs, fv = fg
        if fs <= 0.10 and 0.45 < fv < 0.70:
            return False
        proj = None
        if (fh <= 22.0 or fh >= 342.0) and fs >= 0.35:
            proj = 1
        elif 200.0 <= fh <= 255.0 and fs >= 0.45:
            proj = 2
        elif 100.0 <= fh <= 170.0 and fs >= 0.40:
            proj = 3
        elif fs <= 0.15 and fv <= 0.45:
            bg = _color_to_hsv(item.get("priFill"))
            mk_raw = item.get("priMarker")
            mk = _color_to_hsv(mk_raw) if mk_raw is not None else None
            is_salmon = lambda c: c is not None and c[0] <= 25.0 and 0.15 <= c[1] <= 0.45 and c[2] >= 0.85
            if is_salmon(bg) or is_salmon(mk):
                proj = 4
            elif bg is not None and (
                (bg[1] <= 0.08 and bg[2] >= 0.90)
                or (190.0 <= bg[0] <= 230.0 and bg[2] >= 0.85 and "priMarker" in item and mk_raw is None)
            ):
                proj = 0
        return proj is not None and proj == exp

    if kind == "evernote_raw_page_proj":
        if not (isinstance(exp, str) and isinstance(obs, dict) and "url" in obs):
            return False
        proj = _evn_page_proj(obs)
        return proj is not None and proj == exp

    if kind == "evernote_raw_dtitle_proj":
        if not (isinstance(exp, str) and isinstance(obs, dict) and "text" in obs):
            return False
        proj = _evn_dtitle_proj(obs)
        return proj is not None and proj == exp

    if kind == "evernote_raw_block_proj":
        if isinstance(obs, dict) and "kind" in obs:
            proj = _evn_block_proj_one(obs)
            return proj is not None and proj == exp
        if isinstance(obs, list) and isinstance(exp, list) and len(obs) == len(exp) and len(obs) > 0:
            proj = [_evn_block_proj_one(x) if isinstance(x, dict) and "kind" in x else x for x in obs]
            return all(x is not None for x in proj) and proj == exp
        return False

    if kind == "asana_current_projects_subtitle":
        if not (isinstance(exp, list) and isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "currentProjects", ctx["reads_cache"])
        if not (isinstance(raw, list) and all(isinstance(x, dict) and ("row" in x or "project" in x) for x in raw)):
            return False
        ws = lambda x: re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x
        out = []
        for x in raw:
            sec = ws(x.get("section")) or None
            if sec is not None and not isinstance(sec, str):
                return False
            if "project" in x:
                pn = ws(x["project"])
            else:
                r0 = x["row"]
                if not isinstance(r0, str):
                    return False
                first_line = ws(r0.splitlines()[0]) if r0.splitlines() else ""
                if sec is None:
                    pn = first_line
                elif first_line.endswith(" " + sec):
                    pn = first_line[:-len(sec) - 1].strip()
                else:
                    return False
            if not pn:
                continue
            out.append({"project": pn, "section": sec})
        return out == exp

    if kind == "qianji_asset_row_raw":
        if not (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE" and ctx):
            return False
        p_exp = _parse_decimal_unit(exp)
        if p_exp is None or p_exp[0] != "" or p_exp[1] != "":
            return False
        path = str(ctx.get("path") or "")
        m_ar = re.match(r"^(asset_rows|asset_groups)/(\d+)/(balance|total)$", path)
        if not m_ar:
            return False
        fkey, idx, sub = m_ar.group(1), int(m_ar.group(2)), m_ar.group(3)
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], fkey, ctx["reads_cache"])
        if not (isinstance(raw, list) and 0 <= idx < len(raw) and isinstance(raw[idx], dict)):
            return False
        txt = raw[idx].get(sub)
        if not isinstance(txt, str):
            return False
        m_num = re.search(r"([+-]?\d[\d,]*(?:\.\d+)?)\s*$", txt.strip())
        if not m_num:
            return False
        p_obs = _parse_decimal_unit(m_num.group(1))
        return p_obs is not None and p_obs[2] == p_exp[2]

    if kind == "obsidian_headings_font_ratio":
        if not ctx:
            return False
        path = str(ctx.get("path") or "")
        has_unj = (
            (isinstance(obs, dict) and obs.get("__state__") == "UNJUDGEABLE")
            or (isinstance(obs, list) and any(isinstance(x, dict) and x.get("__state__") == "UNJUDGEABLE" for x in obs))
        )
        if not has_unj:
            return False
        raw = _load_raw_step_value(ctx["runs_dir"], ctx["rid"], ctx["task"], ctx["step"], "headings", ctx["reads_cache"])
        proj = _obs_headings_proj(raw)
        if proj is None:
            return False
        if path == "headings":
            return isinstance(exp, list) and all(x is not None for x in proj) and proj == exp
        m_hi = re.match(r"^headings/(\d+)$", path)
        if m_hi:
            idx = int(m_hi.group(1))
            return 0 <= idx < len(proj) and proj[idx] is not None and proj[idx] == exp
        return False

    if kind == "codebeautify_raw_viewtarget_proj":
        if not (isinstance(exp, str) and isinstance(obs, dict) and "address" in obs):
            return False
        proj = _cb_view_target_proj(obs)
        if proj is None:
            return False
        if proj == exp:
            return True
        try:
            return bool(re.fullmatch(exp, proj))
        except Exception:
            return False

    if obs is None or (isinstance(obs, dict) and obs.get("__state__") == "ABSENT") or obs == "" or obs == []:
        return False

    if kind == "qianji_web_row_field":
        if not (isinstance(obs, str) and ctx):
            return False
        path = str(ctx.get("path") or "")
        field = path.rsplit("/", 1)[-1]
        s = re.sub(r"\s+", " ", obs).strip()
        m_amt = re.search(r"(?:^|\s)([+-]?\d[\d,]*(?:\.\d+)?)(?=\s|$)", s)
        if field == "category":
            if not isinstance(exp, str) or not exp.strip():
                return False
            e = exp.strip()
            return s == e or s.startswith(e + " ")
        if field == "asset":
            if not isinstance(exp, str) or not exp.strip():
                return False
            e = exp.strip()
            if s.endswith(" " + e) or s == e:
                return True
            if m_amt and e in s[m_amt.end():].strip().split():
                return True
            return False
        if field == "amount":
            p_exp = _parse_pure_num_or_pct(exp)
            if p_exp is None or p_exp[0] != "" or not m_amt:
                return False
            try:
                got = abs(float(m_amt.group(1).replace(",", "")))
                return abs(got - abs(p_exp[1])) <= 1e-6
            except Exception:
                return False
        if field == "kind":
            if not isinstance(exp, str) or not m_amt:
                return False
            tok = m_amt.group(1)
            el = exp.strip().lower()
            if el in ("expense", "支出"):
                return tok.startswith("-")
            if el in ("income", "收入"):
                return tok.startswith("+") or (not tok.startswith("-"))
            return False
        if field == "note":
            if not isinstance(exp, str) or not exp.strip():
                return False
            e = exp.strip()
            mid = s[:m_amt.start()].strip() if m_amt else s
            mid = re.sub(r"\[Not Synchronized\]|\[未同步\]", " ", mid)
            parts = mid.split(None, 1)
            rest = parts[1].strip() if len(parts) > 1 else ""
            return rest == e or e in rest
        return False

    if kind == "qianji_detail_label_prefix":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        o2 = re.sub(
            r"^\s*(?:Expense Account|Income Account|Transfer Out|Transfer In|Category|Account|Asset|Note|Remark|Book|Ledger|Time|Date|Type|Kind|分类|类别|支出账户|收入账户|账户|资产|备注|账本|时间|类型)\s*[:：]?\s*",
            "",
            obs.strip(),
            flags=re.I,
        ).strip()
        return o2 != obs.strip() and o2 == exp.strip()

    if kind == "qianji_asset_label_prefix":
        if not isinstance(obs, str):
            return False
        e_num = _parse_pure_num_or_pct(exp)
        if e_num is None or e_num[0] != "":
            return False
        m = re.fullmatch(
            r"\s*(?:Total assets|Net assets|Total debt|Assets|Debt|Balance|Total|净资产|总资产|总负债|负债|余额|合计)\s*[:：]?\s*([+-]?\s*[¥￥$]?\s*[\d,]+(?:\.\d+)?)\s*",
            obs,
            flags=re.I,
        )
        if not m:
            return False
        num_s = re.sub(r"[¥￥$\s]", "", m.group(1))
        o_num = _parse_pure_num_or_pct(num_s)
        return o_num is not None and o_num[0] == "" and abs(e_num[1] - o_num[1]) <= 1e-6

    if kind == "downloads_crlf_size_equiv":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0):
            return False
        for a, b in zip(exp, obs):
            if not (isinstance(a, dict) and isinstance(b, dict)):
                return False
            if set(a.keys()) != set(b.keys()) or "text" not in a or "size" not in a:
                return False
            if a.get("name") != b.get("name"):
                return False
            ta, tb = a.get("text"), b.get("text")
            if not (isinstance(ta, str) and isinstance(tb, str)):
                return False
            if ta.replace("\r\n", "\n") != tb.replace("\r\n", "\n"):
                return False
            try:
                if int(a["size"]) - int(b["size"]) != ta.count("\r\n") - tb.count("\r\n"):
                    return False
            except Exception:
                return False
        return True

    if kind == "crlf_and_line_rtrim":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        el = [ln.rstrip(" \t") for ln in exp.replace("\r\n", "\n").split("\n")]
        ol = [ln.rstrip(" \t") for ln in obs.replace("\r\n", "\n").split("\n")]
        return el == ol

    if kind == "calcsoup_r_num_or_pi":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        p1, p2 = _parse_pure_num_or_pct(exp), _parse_pure_num_or_pct(obs)
        if p1 is not None and p2 is not None and p1[0] == p2[0]:
            tol = max(float(rule.get("tol_abs", 0.0051)), abs(p1[1]) * float(rule.get("tol_rel", 0.0001)))
            if abs(p1[1] - p2[1]) <= tol:
                return True
        if "π" in exp and "π" in obs:
            e2 = re.sub(r"\s*π\s*", "π", exp.strip())
            o2 = re.sub(r"\s*π\s*", "π", obs.strip())
            if e2 == o2:
                return True
        return False

    if kind == "pdfxchange_page_badge":
        if isinstance(exp, int) or (isinstance(exp, str) and exp.strip().isdigit()):
            want = int(exp) if isinstance(exp, int) else int(exp.strip())
            if isinstance(obs, str):
                m = re.fullmatch(r"\s*(\d+)\s*/\s*\d+\s*", obs)
                return bool(m and int(m.group(1)) == want)
            return False
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0:
            for a, b in zip(exp, obs):
                if not (isinstance(a, dict) and isinstance(b, dict) and set(a.keys()) == set(b.keys())):
                    return False
                if a.get("text") != b.get("text"):
                    return False
                pa, pb = str(a.get("page") or "").strip(), str(b.get("page") or "").strip()
                pb2 = re.sub(r"^(Page\s+\d+)\s+\d+$", r"\1", pb)
                if pa != pb2:
                    return False
            return True
        return False

    if kind == "theme_hex_luminance":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        el = exp.strip().lower()
        if el not in ("dark", "light"):
            return False
        m = re.fullmatch(r"#([0-9a-fA-F]{6})", obs.strip())
        if not m:
            return False
        hx = m.group(1)
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
        lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        return (el == "dark" and lum < 0.25) or (el == "light" and lum > 0.75)

    if kind == "strip_radio_glyph_lines":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        _gly = {"◉", "○", "●", "◯", "◎", "⛶", "☰", "🗑"}
        el = [ln.strip() for ln in exp.replace("\r\n", "\n").splitlines() if ln.strip() and ln.strip() not in _gly]
        ol = [ln.strip() for ln in obs.replace("\r\n", "\n").splitlines() if ln.strip() and ln.strip() not in _gly]
        return len(el) > 0 and el == ol

    if kind == "single_leading_nl_only":
        return isinstance(exp, str) and isinstance(obs, str) and obs == ("\n" + exp)

    if kind == "unicode_minus_eq":
        return (
            isinstance(exp, str)
            and isinstance(obs, str)
            and exp != obs
            and exp.replace("\u2212", "-") == obs.replace("\u2212", "-")
        )

    if kind == "pure_num_precision_sci":
        p1 = _parse_decimal_unit(exp)
        p2 = _parse_decimal_unit(obs)
        if p1 is None or p2 is None:
            return False
        cur1, pct1, d1, dec1, _sci1 = p1
        cur2, pct2, d2, dec2, _sci2 = p2
        if cur1 != cur2 or pct1 != pct2:
            return False
        if d1 == d2:
            return True
        if dec1 is not None and dec2 is not None:
            if dec2 > dec1 >= 2:
                q = Decimal(10) ** -dec1
                return d2.quantize(q, rounding=ROUND_HALF_UP) == d1 or d2.quantize(q, rounding=ROUND_HALF_EVEN) == d1
            if dec1 > dec2 >= 4:
                q = Decimal(10) ** -dec2
                return d1.quantize(q, rounding=ROUND_HALF_UP) == d2 or d1.quantize(q, rounding=ROUND_HALF_EVEN) == d2
        return False

    if kind == "ws_space_fold_unicode":
        return (
            isinstance(exp, str)
            and isinstance(obs, str)
            and exp != obs
            and re.sub(r"\s+", " ", exp.strip()) == re.sub(r"\s+", " ", obs.strip())
        )

    if kind == "codebeautify_favon_added":
        return exp is True and isinstance(obs, str) and obs.strip() == "Added"

    if kind == "dcode_arrow_glyph":
        _amap = lambda s: s.replace("\U0001f81c", "\u2190").replace("\U0001f81e", "\u2192")
        if isinstance(exp, str) and isinstance(obs, str):
            return exp != obs and _amap(exp) == _amap(obs)
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and exp != obs:
            return all(isinstance(a, str) and isinstance(b, str) and _amap(a) == _amap(b) for a, b in zip(exp, obs))
        return False

    if kind == "seatable_row_height_band":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*px\s*", obs, re.I)
        if not m:
            return False
        px = float(m.group(1))
        bands = {"default": (24.0, 44.0), "double": (48.0, 70.0), "triple": (74.0, 102.0), "quadruple": (106.0, 150.0)}
        rng = bands.get(exp.strip().lower())
        return bool(rng and rng[0] <= px <= rng[1])

    if kind == "epoch_result3_span_ws":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        _fn = lambda s: re.sub(r"\s*·\s*", " · ", re.sub(r"Interpreted as\s*", "Interpreted as ", s)).strip()
        return _fn(exp) == _fn(obs)

    if kind == "calcnet_inline_usd_exact":
        def _cn_usd(s):
            s2 = re.sub(r"[💾▣]", " ", s)
            s2 = re.sub(r"(?i)(?:^|\s)save(?=\s|$)", " ", s2)
            s2 = _norm_inline_usd(s2)
            return re.sub(r"\s+", " ", s2).strip()

        if isinstance(exp, str) and isinstance(obs, str):
            return exp != obs and (_norm_inline_usd(exp) == _norm_inline_usd(obs) or _cn_usd(exp) == _cn_usd(obs))
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and exp != obs:
            return all(isinstance(a, str) and isinstance(b, str) and (_norm_inline_usd(a) == _norm_inline_usd(b) or _cn_usd(a) == _cn_usd(b)) for a, b in zip(exp, obs))
        return False

    if kind == "story_verdict_case":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        e2 = exp.strip().rstrip("!").strip().lower()
        o2 = obs.strip().rstrip("!").strip().lower()
        return e2 in ("correct", "incorrect") and o2 == e2

    if kind == "non_html_leading_nl_rtrim":
        if not (isinstance(exp, str) and isinstance(obs, str)):
            return False
        if "<" in exp or "<" in obs:
            return False
        if not (obs.startswith("\n") and not exp.startswith("\n")):
            return False
        el = [ln.rstrip(" \t") for ln in exp.replace("\r\n", "\n").split("\n")]
        ol = [ln.rstrip(" \t") for ln in obs[1:].replace("\r\n", "\n").split("\n")]
        return len(el) > 0 and el == ol

    if kind == "calcsoup_date_equiv":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp.strip() != obs.strip()):
            return False

        def _parse_cs_date(s):
            st = s.strip()
            m1 = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", st)
            if m1:
                y, mo, d = int(m1.group(1)), int(m1.group(2)), int(m1.group(3))
                if 1 <= mo <= 12 and 1 <= d <= 31:
                    return (y, mo, d)
            m2 = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", st)
            if m2:
                mo, d, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
                if 1 <= mo <= 12 and 1 <= d <= 31:
                    return (y, mo, d)
            return None

        d1, d2 = _parse_cs_date(exp), _parse_cs_date(obs)
        return d1 is not None and d2 is not None and d1 == d2

    if kind == "select_option_casefold":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp.strip() != obs.strip()):
            return False
        return exp.strip().rstrip(":").strip().lower() == obs.strip().rstrip(":").strip().lower()

    if kind == "dynalist_bookmark_glyphs":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp.strip() != obs.strip()):
            return False

        def _strip_bm(s):
            s = re.sub(r"^[🔖☆★♧♣⇤⤒↤⇥↦\s]+", "", s.strip())
            s = re.sub(r"[🔖☆★♧♣⇤⤒↤⇥↦\s]+$", "", s)
            return s.strip()

        e2, o2 = _strip_bm(exp), _strip_bm(obs)
        return bool(e2) and e2 == o2

    if kind == "nonempty_lines_exact":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        el = [ln for ln in exp.replace("\r\n", "\n").split("\n") if ln.strip()]
        ol = [ln for ln in obs.replace("\r\n", "\n").split("\n") if ln.strip()]
        return len(el) > 0 and el == ol

    if kind == "moneycalendar_calday_icon_ws":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        pe, po = exp.split("|"), obs.split("|")
        if len(pe) != 3 or len(po) != 3 or pe[0] != po[0] or pe[1] != po[1]:
            return False
        ie, io = pe[2].split(";"), po[2].split(";")
        if len(ie) != len(io):
            return False

        def _mc_item(s):
            s2 = re.sub(r"^[✓✔☑⊙◷●○•\s]+", "", s.strip())
            s2 = re.sub(r"(\S)\$", r"\1 $", s2)
            return re.sub(r"\s+", " ", s2).strip()

        return all(_mc_item(a) == _mc_item(b) for a, b in zip(ie, io))

    if kind == "html_tag_path_case":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp.strip() != obs.strip()):
            return False
        pe = [x.strip().lower() for x in exp.split("»")]
        po = [x.strip().lower() for x in obs.split("»")]
        return len(pe) >= 1 and pe == po and all(re.fullmatch(r"[a-z][a-z0-9-]*", x) for x in pe)

    if kind == "pdfxchange_window_title_chrome":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp.strip() != obs.strip()):
            return False
        es = exp.strip()
        if "- PDF-XChange Editor" not in es:
            return False
        os_ = re.sub(r"\s+", " ", obs).strip()
        return bool(re.search(r"(?:^|[\s▱▣])" + re.escape(es) + r"(?=$|\s)", os_))

    if kind == "moneycalendar_dialog_rows_icons":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0 and exp != obs):
            return False

        def _mc_row(s):
            if not isinstance(s, str):
                return None
            s2 = re.sub(r"\s*\|\s*🔒\s*$", "", s.strip())
            s2 = re.sub(r"^[▣□♧♢♙⇄▤→⇥⇤⚙◉◇⚬⚯\s]+", "", s2)
            s2 = re.sub(r"[🔒♙\s]+$", "", s2)
            return re.sub(r"\s+", " ", s2).strip()

        pe = [_mc_row(x) for x in exp]
        po = [_mc_row(x) for x in obs]
        return all(isinstance(a, str) and a and a == b for a, b in zip(pe, po))

    if kind == "mathcha_checks_leading_tick":
        if not (isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and len(exp) > 0 and exp != obs):
            return False
        for a, b in zip(exp, obs):
            if not (isinstance(a, list) and isinstance(b, list) and len(a) == 2 and len(b) == 2):
                return False
            if a[1] != b[1] or not (isinstance(a[0], str) and isinstance(b[0], str)):
                return False
            ta = re.sub(r"^[✓✔☑\s]+", "", a[0].strip())
            tb = re.sub(r"^[✓✔☑\s]+", "", b[0].strip())
            if not ta or ta != tb:
                return False
        return True

    if kind == "dynalist_date_icon_strip":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        if not any(g in obs for g in ("▦", "📅", "🗓")):
            return False
        o2 = re.sub(r"[▦📅🗓]", " ", obs)
        return re.sub(r"\s+", " ", exp.strip()) == re.sub(r"\s+", " ", o2.strip())

    if kind == "dcode_warning_glyph":
        def _w_ok(e, o):
            if not (isinstance(e, str) and isinstance(o, str) and "not found" in e.lower()):
                return False
            return re.sub(r"^[⚠\s]+", "", o.strip()) == e.strip()

        if isinstance(exp, str) and isinstance(obs, str):
            return _w_ok(exp, obs)
        if isinstance(exp, list) and isinstance(obs, list) and len(exp) == len(obs) and exp != obs:
            return all((a == b) or _w_ok(a, b) for a, b in zip(exp, obs))
        return False

    if kind == "bejson_cn_error_colon":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        if not (exp.strip().startswith("转换错误") and obs.strip().startswith("转换错误")):
            return False
        _nc = lambda s: re.sub(r"[:：]\s*", ": ", s.strip())
        return _nc(exp) == _nc(obs)

    if kind == "tablesgen_delim_col_pad":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        if not (("&" in exp and "&" in obs) or ("|" in exp and "|" in obs)):
            return False
        return re.sub(r"[ \t]+", " ", exp.strip()) == re.sub(r"[ \t]+", " ", obs.strip())

    if kind == "teamup_icon_ws":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        _tn = lambda s: re.sub(r"\s+", "", re.sub(r"[↻👁]", "", s))
        return _tn(exp) == _tn(obs)

    if kind == "obsidian_preview_bullet":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        el = [ln for ln in exp.replace("\r\n", "\n").split("\n") if ln.strip() != "•"]
        ol = [ln for ln in obs.replace("\r\n", "\n").split("\n") if ln.strip() != "•"]
        return len(el) > 0 and el == ol

    if kind == "char_count_comma":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        me = re.fullmatch(r"\s*([\d,]+)\s+chars\s*", exp)
        mo = re.fullmatch(r"\s*([\d,]+)\s+chars\s*", obs)
        return bool(me and mo and int(me.group(1).replace(",", "")) == int(mo.group(1).replace(",", "")))

    if kind == "milanote_link_prefix":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        o2 = re.sub(r"^⟋\s*\|\s*", "", obs.strip())
        return o2 != obs.strip() and o2 == exp.strip()

    if kind == "pdfxchange_tool_icon":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        o2 = re.sub(r"^[✋🖱✎🔍📌\s]+", "", obs.strip())
        return o2 != obs.strip() and o2 == exp.strip()

    if kind == "en_dash_hyphen_eq":
        return isinstance(exp, str) and isinstance(obs, str) and exp != obs and exp.replace("\u2013", "-") == obs.replace("\u2013", "-")

    if kind == "dcode_sigma_glyph":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        return exp.replace("\u2211", "\u03a3") == obs.replace("\u2211", "\u03a3")

    if kind == "url_pct_hex_case":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        _lp = lambda s: re.sub(r"%[0-9a-fA-F]{2}", lambda m: m.group(0).lower(), s)
        return _lp(exp) == _lp(obs)

    if kind == "mathcha_leading_warn":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        return obs.startswith("⚠\n") and obs[2:] == exp

    if kind == "anydo_ind_pipe_split":
        if isinstance(exp, list) and isinstance(obs, list) and len(obs) == 1 and isinstance(obs[0], str) and " | " in obs[0]:
            return [p.strip() for p in obs[0].split(" | ")] == exp
        return False

    if kind == "epoch_results_header_case":
        if not (isinstance(exp, str) and isinstance(obs, str) and exp != obs):
            return False
        return exp.replace("(Local time)", "(local time)") == obs.replace("(Local time)", "(local time)")

    return _match_rule_base(rule, exp, obs)


DEFAULT_RULES = Path(__file__).resolve().parent / "display_equiv_rules.json"
_NAV_OPS = {"open", "open_page", "goto", "nav", "open_link", "switch_tab", "select_tool", "navigate"}


def _norm_fp_path(p):
    return re.sub(r'(^|/)\d+(?=/|$)', r'\1*', str(p or ""))


def _load_step_ctx(dv_dir: Path):
    """Load task -> {step_index: (page_ctx, op)} from heldout/driver_view/*.json (optional)."""
    tmap = {}
    if not dv_dir or not dv_dir.is_dir():
        return tmap
    for fp in dv_dir.glob("*.json"):
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        tid = d.get("id") or fp.stem
        cur_pg = ""
        smap = {}
        for st in (d.get("steps") or []):
            idx = st.get("index")
            op = st.get("op") or ""
            args = st.get("args") or {}
            if isinstance(args, dict) and op in _NAV_OPS:
                for k in ("path", "page", "to", "label", "tab", "view", "url", "name"):
                    v = args.get(k)
                    if isinstance(v, str) and v.strip():
                        cur_pg = v.strip()
                        break
            smap[idx] = (cur_pg, op)
        tmap[tid] = smap
    return tmap


def _dedup_stats(dmap):
    n = len(dmap)
    if not n:
        return {"n_unique": 0, "mean": 0.0, "strict": 0.0, "cov": 0.0}
    return {
        "n_unique": n,
        "mean": round(sum(sum(v) / len(v) for v in dmap.values()) / n, 4),
        "strict": round(sum(1 for v in dmap.values() if all(v)) / n, 4),
        "cov": round(sum(1 for v in dmap.values() if any(v)) / n, 4),
    }


def score_cell(
    app: str,
    per_task_path: Path,
    rules_cfg: dict,
    driver_view_dir: Path = None,
    runs_dir: Path = None,
    model: str = "",
):
    """Score a single cell (`per_task.jsonl`) under exact comparators, 112 display-equivalence rules, and FuncPass."""
    per_task_path = Path(per_task_path)
    if runs_dir is None:
        cand_runs = per_task_path.parent / "runs"
        if cand_runs.is_dir():
            runs_dir = cand_runs
    runs_dir_str = str(runs_dir) if runs_dir else ""

    rules = []
    for rule in rules_cfg["rules"]:
        if app in rule["apps"]:
            rules.append((rule, re.compile(rule["path_regex"])))

    step_ctx = _load_step_ctx(driver_view_dir) if driver_view_dir else {}
    final_rows = {}
    with open(per_task_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("final", True):
                final_rows[r["task"]] = r

    kept = 0
    cur_pass = b1_pass = 0
    cur_fp = cur_ft = b1_fp = b1_ft = 0
    cur_task_ratios = []
    b1_task_ratios = []
    cur_dedup = collections.defaultdict(list)
    b1_dedup = collections.defaultdict(list)
    flipped_tasks = []
    reads_cache = {}

    for r in final_rows.values():
        if r.get("status") == "EXCLUDED":
            continue
        kept += 1
        np0 = r.get("n_pass") or 0
        nt0 = r.get("n_total") or 0
        cur_fp += np0
        cur_ft += nt0
        cur_task_ratios.append((np0 / nt0) if nt0 > 0 else (1.0 if r.get("status") == "PASS" else 0.0))

        smap = step_ctx.get(r["task"], {})
        asserts = [a for a in (r.get("asserts") or []) if not a.get("dropped") and not a.get("blocked")]

        if r.get("status") == "PASS":
            cur_pass += 1
            b1_pass += 1
            b1_fp += np0
            b1_ft += nt0
            b1_task_ratios.append(1.0)
            for a in asserts:
                if a.get("kind") == "gate":
                    continue
                pg, op = smap.get(a.get("step"), ("", "?"))
                fkey = (pg, op, _norm_fp_path(a.get("path")))
                cur_dedup[fkey].append(True)
                b1_dedup[fkey].append(True)
            continue

        if not rules or r.get("env_fail") or not asserts:
            b1_fp += np0
            b1_ft += nt0
            b1_task_ratios.append((np0 / nt0) if nt0 > 0 else 0.0)
            for a in asserts:
                if a.get("kind") == "gate":
                    continue
                pg, op = smap.get(a.get("step"), ("", "?"))
                fkey = (pg, op, _norm_fp_path(a.get("path")))
                ok0 = (a.get("v") is True)
                cur_dedup[fkey].append(ok0)
                b1_dedup[fkey].append(ok0)
            continue

        new_ok = 0
        task_rules_used = set()
        for a in asserts:
            is_gate = (a.get("kind") == "gate")
            fkey = None
            if not is_gate:
                pg, op = smap.get(a.get("step"), ("", "?"))
                fkey = (pg, op, _norm_fp_path(a.get("path")))
            if a.get("v") is True:
                new_ok += 1
                if fkey is not None:
                    cur_dedup[fkey].append(True)
                    b1_dedup[fkey].append(True)
                continue
            if fkey is not None:
                cur_dedup[fkey].append(False)
            matched_id = None
            op_a = a.get("op")
            if op_a in ("eq", "regex", "re", "not_null") and a.get("note") != "not executed":
                path = str(a.get("path") or "")
                ctx = {
                    "runs_dir": runs_dir_str,
                    "rid": r.get("rid"),
                    "task": r["task"],
                    "step": a.get("step"),
                    "path": path,
                    "op": op_a,
                    "reads_cache": reads_cache,
                }
                for rule, rx in rules:
                    if op_a in ("regex", "re") and rule["kind"] not in ("codebeautify_raw_viewtarget_proj", "calcnet_dice_head_raw"):
                        continue
                    if op_a == "not_null" and rule["kind"] != "checkvist_localhost_page":
                        continue
                    if rx.match(path) and match_rule(rule, a.get("expected"), a.get("observed"), ctx=ctx):
                        matched_id = rule["id"]
                        break
            if matched_id:
                new_ok += 1
                task_rules_used.add(matched_id)
                if fkey is not None:
                    b1_dedup[fkey].append(True)
            elif fkey is not None:
                b1_dedup[fkey].append(False)

        b1_fp += new_ok
        b1_ft += len(asserts)
        b1_task_ratios.append(new_ok / len(asserts))
        if new_ok == len(asserts) and len(asserts) > 0 and "not_executed_steps=" not in str(r.get("detail") or ""):
            b1_pass += 1
            flipped_tasks.append({"task": r["task"], "rules": sorted(task_rules_used)})

    return {
        "app": app,
        "model": model,
        "display_equiv_schema": rules_cfg.get("schema"),
        "base_main": {"pass": cur_pass, "kept": kept, "rate": round(cur_pass / kept, 4) if kept else None},
        "task_pass": {"pass": b1_pass, "kept": kept, "rate": round(b1_pass / kept, 4) if kept else None},
        "base_func": {"pass": cur_fp, "total": cur_ft, "rate": round(cur_fp / cur_ft, 4) if cur_ft else None},
        "assertion_pass": {"pass": b1_fp, "total": b1_ft, "rate": round(b1_fp / b1_ft, 4) if b1_ft else None},
        "base_task_avg_func": round(sum(cur_task_ratios) / len(cur_task_ratios), 4) if cur_task_ratios else None,
        "task_avg_assertion": round(sum(b1_task_ratios) / len(b1_task_ratios), 4) if b1_task_ratios else None,
        "base_dedup_func": _dedup_stats(cur_dedup),
        "func_pass": _dedup_stats(b1_dedup),
        "delta_pass": b1_pass - cur_pass,
        "resolved_tasks": flipped_tasks,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Standalone MontageBench Display-Equivalence & FuncPass Scorer")
    ap.add_argument("--app", required=True, help="Application name (e.g. trello)")
    ap.add_argument("--per-task", required=True, help="Path to per_task.jsonl produced by replay")
    ap.add_argument("--model", default="", help="Optional model/agent label")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="Path to display_equiv_rules.json")
    ap.add_argument("--driver-view-dir", default="", help="Optional heldout/driver_view/ directory for page_ctx+op grouping")
    ap.add_argument("--runs-dir", default="", help="Optional runs/ directory containing per-task reads.json")
    ap.add_argument("--out", default="", help="Optional output JSON path (default: print to stdout)")
    args = ap.parse_args()

    cfg = json.loads(Path(args.rules).read_text(encoding="utf-8"))
    dv = Path(args.driver_view_dir) if args.driver_view_dir else None
    rd = Path(args.runs_dir) if args.runs_dir else None
    res = score_cell(args.app, Path(args.per_task), cfg, driver_view_dir=dv, runs_dir=rd, model=args.model)
    txt = json.dumps(res, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_text(txt, encoding="utf-8")
    else:
        print(txt, end="")


if __name__ == "__main__":
    main()
