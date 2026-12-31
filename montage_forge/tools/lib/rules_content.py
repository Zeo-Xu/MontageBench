#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, datetime, html as _html, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules as R
import oracle_contract as OC

APPLY_ACTION = {
    "big_struct": "rewrite", "static_line": "rewrite", "longtext_eq": "rewrite", "clip_host": "rewrite",
    "clip_unshown": "drop", "clip_mirror": "drop", "exact_presentation": "downgrade",
    "date_unshiftable": "rewrite", "date_no_rel": "rewrite", "env_bound": "drop",
    "ws_needle": "drop", "ne_absent": "drop",
}
EQ_OPS = {"eq", "set_eq"}
TEXT_OPS = {"eq", "set_eq", "contains", "in"}
NAV_RE = re.compile(r"^(page|path|current|title|url|route|zoom|crumbs?|breadcrumbs|heading|dialogOpen|menus?|panes?|paneCount|isRoot|viewportW)$")
URL_RE = re.compile(r"\b([a-z][a-z0-9+.-]*)://([^/\s\"'<>]+)(\S*)", re.I)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}|\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? +(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* +\d{1,2}"
                     r"|\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.? +\d{1,2}\b"
                     r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b")
HHMM_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_WS = re.compile(r"\s+")

def nline(s): return _WS.sub(" ", OC._ZW.sub("", str(s).replace("\xa0", " "))).strip()

def _cache(ctx):
    c = getattr(ctx, "_pa_cache", None)
    if c is None: c = {}; ctx._pa_cache = c
    return c

def value_lines(v):
    out = []
    if isinstance(v, str): out = v.split("\n")
    elif isinstance(v, list):
        for y in v:
            if isinstance(y, str): out += y.split("\n")
            elif isinstance(y, (int, float)) and not isinstance(y, bool): out.append(str(y))
    return [l for l in (nline(x) for x in out) if l]

def step_literals(t, at=None):
    out = set(); steps = t.get("clean_steps") or []
    for s in steps[:(int(at) if at is not None else len(steps))]:
        for v in (s.get("args") or {}).values():
            vs = v if isinstance(v, list) else [v]
            for y in vs:
                if isinstance(y, str):
                    out.add(nline(y)); out |= {nline(l) for l in y.split("\n") if l.strip()}
                elif isinstance(y, (int, float)) and not isinstance(y, bool): out.add(str(y))
    out.discard(""); return out

def is_nav_field(tc, f):
    r = R.root(f)
    return bool(NAV_RE.match(r)) or r in set((tc or {}).get("shell_paths") or []) or r in set((tc or {}).get("nav_fields") or [])

def clip_fields(tc):
    oc = (tc or {}).get("os_channel_fields") or ["clipboard"]
    return {f for f in oc if "clip" in f.lower()} | {"clipboard"}

_TAG_RE = {t: re.compile(r"<%s\b[^>]*>(.*?)</%s>" % (t, t), re.I | re.S) for t in ("legend", "h1", "h2", "h3", "title")}
_TAB_RE = re.compile(r"<(?:a|li|button|div|span)\b[^>]*(?:role=[\"']tab[\"']|class=[\"'][^\"']*\btab[a-z]*\b[^\"']*[\"'])[^>]*>(.*?)</(?:a|li|button|div|span)>", re.I | re.S)
_STRIP_TAGS = re.compile(r"<[^>]+>")

def _strip(h): return nline(_html.unescape(_STRIP_TAGS.sub(" ", h or "")))

def _page_files(app, page):
    if not page or not isinstance(page, str): return None, None
    base = page.strip("/").replace("/", "_") or "index"
    for d in ("web", "web_full"):
        dd = os.path.join(app, "exploration", d)
        if not os.path.isdir(dd): continue
        for stem in (base + "_html", base, base + "_php", "_" + base):
            txt, htm = os.path.join(dd, stem + ".txt"), os.path.join(dd, stem + ".html")
            if os.path.exists(txt) or os.path.exists(htm): return (txt if os.path.exists(txt) else None), (htm if os.path.exists(htm) else None)
    return None, None

def _entry_lines(ctx, page, min_tasks=1):
    out = collections.Counter(); n = 0
    for t in ctx.shown:
        rs = ctx.runs(t)
        if not rs: continue
        S = rs[0]
        for i, s in enumerate(S):
            if s.get(ctx.page_field) != page: continue
            n += 1
            for f, v in s.items():
                if f.startswith("_") or not isinstance(v, str) or not is_result_field(ctx.tc, f): continue
                for l in set(value_lines(v)): out[l] += 1
            break
    if n < min_tasks: return set()
    return {l for l, c in out.items() if len(l) >= 3 and (n <= 1 or c >= 2)}

RESULT_FIELD_RE = re.compile(r"(?i)(result|output|preview|body|explanation|message|lines$|rows$|results$|^text$|^answer)")

def is_result_field(tc, f):
    r = R.root(f); tc = tc or {}
    if (tc.get("static_line_fields") or None) is not None: return r in set(tc["static_line_fields"])
    if is_nav_field(tc, r) or r in clip_fields(tc) or r in set(tc.get("os_channel_fields") or ["clipboard", "downloadLast"]) or R.field_class(tc, r) == "presentation": return False
    hr = tc.get("heldout_result_fields") or {}
    hr = {y for v in (hr.values() if isinstance(hr, dict) else [hr]) for y in (v if isinstance(v, list) else [v]) if isinstance(y, str)}
    return r in RESULT_PRI or r in hr or bool(RESULT_FIELD_RE.search(r))

def _is_heldout(t): return bool(isinstance(t, dict) and (t.get("src") == "heldout" or t.get("heldout_scope")))


def _page_presence(ctx, page, main_only=False):
    c = _cache(ctx); key = ("presence", page, bool(main_only))
    if key in c: return c[key]
    vals = collections.defaultdict(set)
    for t in ctx.L:
        if main_only and _is_heldout(t): continue
        rs = ctx.runs(t)
        if not rs: continue
        for s in rs[0]:
            if s.get(ctx.page_field) != page: continue
            for f, v in s.items():
                if f.startswith("_") or not is_result_field(ctx.tc, f): continue
                ls = value_lines(v)
                if ls: vals[f].add(R.J(sorted(set(ls))))
    out = {}
    for f, vs in vals.items():
        cnt = collections.Counter()
        for js in vs: cnt.update(json.loads(js))
        out[f] = (cnt, len(vs))
    c[key] = out; return out

def static_lines(app, page, tc=None, ctx=None, main_only=False):
    tc = tc if tc is not None else (ctx.tc if ctx is not None else (R.jload(os.path.join(app, "tier_config.json"), {}) or {}))
    key = ("static_lines", os.path.abspath(app), page) + (("main",) if main_only else ())
    if ctx is not None and key in _cache(ctx): return _cache(ctx)[key]
    mn = int(R.cfg(tc, "static_line_min_chars")); marks = {nline(m) for m in R.cfg(tc, "static_line_markers") or []}
    txt, htm = _page_files(app, page); cand = set(); fixed = set(); page_blob = ""
    if txt:
        raw = open(txt, encoding="utf-8", errors="replace").read()
        page_blob = re.sub(r"\s", "", raw)
        for l in raw.split("\n"):
            l = nline(l)
            if len(l) >= mn and not re.search(r"\d", l): cand.add(l)
    if htm:
        h = open(htm, encoding="utf-8", errors="replace").read()
        for rx in _TAG_RE.values():
            for m in rx.finditer(h):
                s_ = _strip(m.group(1))
                if len(s_) >= 3: cand.add(s_)
        for m in _TAB_RE.finditer(h):
            s_ = _strip(m.group(1))
            if 3 <= len(s_) <= 60: cand.add(s_)
        for m in re.finditer(r"<fieldset\b[^>]*>(.*?)</fieldset>", h, re.I | re.S):
            body = m.group(1); lg = _TAG_RE["legend"].search(body) or _TAG_RE["h2"].search(body) or _TAG_RE["h3"].search(body)
            if lg and _strip(lg.group(1)) in marks:
                for l in re.split(r"<br\s*/?>|</(?:p|div|li|a|tr|td|legend|h\d)>", body, flags=re.I):
                    s_ = _strip(l)
                    if s_: fixed.add(s_)
    if not txt and not htm and ctx is not None: cand |= {l for l in _entry_lines(ctx, page, 2 if main_only else 1) if len(l) >= mn and not re.search(r"\d", l)}
    out = set(fixed)
    if ctx is not None and page is not None:
        pres = _page_presence(ctx, page, main_only)
        for l in cand:
            seen = [(cnt[l], n) for cnt, n in pres.values() if n >= 3 and cnt.get(l)]
            if seen and all(k / n < 0.9 for k, n in seen): continue
            out.add(l)
        if page_blob:
            for cnt, n in pres.values():
                if n >= 3: out |= {l for l, k in cnt.items() if k / n >= 0.9 and len(l) >= 3 and len(re.findall(r"[^\W\d_]", l)) >= 2 and re.sub(r"\s", "", l) in page_blob}
    else: out |= cand
    if ctx is not None: _cache(ctx)[key] = out
    return out

def marker_tail(lines, tc):
    marks = {nline(m) for m in R.cfg(tc, "static_line_markers") or []}
    for i, l in enumerate(lines):
        if l in marks: return lines[i:]
    return []

def static_hits(ctx, t, x):
    v = x.get("value"); lines = value_lines(v)
    if not lines: return []
    page = ctx.page_at(t, x.get("at", 0)) if ctx.runs(t) else None
    st = static_lines(ctx.app, page, ctx.tc, ctx, main_only=not _is_heldout(t)) | set(marker_tail(lines, ctx.tc))
    lit = step_literals(t, x.get("at"))
    hits = [l for l in lines if l in st and l not in lit]
    if hits and x.get("op") == "contains" and page is not None:
        obs = {l for cnt, n in _page_presence(ctx, page, not _is_heldout(t)).values() for l in cnt}
        marks = set(marker_tail(lines, ctx.tc))
        hits = [l for l in hits if l in obs or l in marks]
    return hits

def _obs(ctx, t, x):
    s = ctx.state_at(t, x.get("at", 0))
    return OC.get_path(s, x.get("path")) if s is not None else None

def big_struct(ctx, t, x):
    if x.get("kind") != "value" or x.get("op") not in EQ_OPS: return False
    v = x.get("value")
    if v == "$GT": v = _obs(ctx, t, x)
    n = int(R.cfg(ctx.tc, "big_struct_min_keys"))
    if R.root(x.get("path")) in (R.cfg(ctx.tc, "split_fields") or {}) and "/" not in str(x.get("path")): return isinstance(v, (dict, list))
    return isinstance(v, (dict, list)) and len(v) >= n

RESULT_PRI = {"output", "text", "clipboard", "downloadLast", "searchResults", "tree", "names", "outputLines", "editorLines", "result", "resultStr", "preview", "respBody"}

def is_longtext(ctx, x):
    if x.get("kind") != "value" or x.get("op") != "eq": return False
    r = R.root(x.get("path"))
    if r in set(R.cfg(ctx.tc, "longtext_fields") or []): return True
    v = x.get("value")
    return isinstance(v, str) and len(v) >= int(R.cfg(ctx.tc, "longtext_min_chars"))

def _json_cmp(ctx, f):
    r = R.root(f)
    return (ctx.tc.get("field_cmp") or {}).get(r) == "json" or ((ctx.tc.get("field_decl") or {}).get(r) or {}).get("cmp") == "json"

def longtext_keepers(ctx):
    c = _cache(ctx)
    if "lt_keep" in c: return c["lt_keep"]
    by = collections.defaultdict(list)
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("logic",)):
        if is_longtext(ctx, x) and R.field_class(ctx.tc, x.get("path")) != "presentation" and not _json_cmp(ctx, x.get("path")):
            r = R.root(x.get("path"))
            pri = (0 if R.field_class(ctx.tc, r) == "logic" else 1, 0 if r in RESULT_PRI or r in set(ctx.tc.get("heldout_result_fields") or []) else 1)
            by[(t["id"], int(x.get("at", 0)))].append((pri, len(by[(t["id"], int(x.get("at", 0)))]), (t["id"], tt.get("id"), kind, idx)))
    keep = set()
    mx = int(R.cfg(ctx.tc, "verbatim_per_state_max"))
    for k, lst in by.items(): keep |= {z[2] for z in sorted(lst)[:mx]}
    c["lt_keep"] = keep; return keep

def _clip_vals(v): return [nline(y) for y in (v if isinstance(v, list) else [v]) if isinstance(y, str) and nline(y)]

def _clip_changes(ctx, t, S, f):
    steps = t.get("clean_steps") or []; out = []
    for k in range(1, len(S)):
        if R.J(S[k].get(f)) != R.J(S[k - 1].get(f)) and k - 1 < len(steps):
            out.append((k, (S[k - 1].get(ctx.page_field), steps[k - 1].get("op")), S[k].get(f)))
    return out

def _displayed(ctx, v, states, cf):
    vals = _clip_vals(v)
    if not vals: return False
    ys = [z for s in states for g, y in s.items() if g not in cf and not g.startswith("_") for z in _leaf_strs(y)]
    return all(any(vv == z or (len(vv) >= 4 and vv in z) for z in ys) for vv in vals)

def shown_clip_seen(ctx):
    c = _cache(ctx)
    if "clip_seen" in c: return c["clip_seen"]
    cf = clip_fields(ctx.tc); seen = set()
    for t in ctx.shown:
        rs = ctx.runs(t)
        if not rs: continue
        S = rs[0]; steps = t.get("clean_steps") or []
        pasted_at = [i for i, s in enumerate(steps) if "$CLIP" in R.J(s.get("args")) or "paste" in str(s.get("op") or "").lower()]
        for f in cf:
            for k, ch, v in _clip_changes(ctx, t, S, f):
                if any(j >= k for j in pasted_at) or _displayed(ctx, v, [S[k - 1], S[k]], cf): seen.add(ch)
    c["clip_seen"] = seen; return seen

def clip_unshown(ctx, t, x):
    if not R.is_heldout(t): return False
    rs = ctx.runs(t)
    if not rs: return False
    at = int(x.get("at", 0)); f = R.root(x.get("path"))
    chs = [z for z in _clip_changes(ctx, t, rs[0], f) if z[0] <= at]
    if not chs: return False
    return chs[-1][1] not in shown_clip_seen(ctx)

def clip_mirror_ok(ctx, t, x):
    v = x.get("value")
    if v == "$GT": v = _obs(ctx, t, x)
    vals = _clip_vals(v)
    if not vals: return True
    rs = ctx.runs(t)
    if not rs: return True
    at = int(x.get("at", 0)); r = R.root(x.get("path")); mir = ((ctx.tc.get("dom_mirror") or {}).get(r)) or None; cf = clip_fields(ctx.tc)
    for run in rs:
        for j in range(max(0, at - 3), min(at, len(run) - 1) + 1):
            s = run[j]
            ys = []
            for g, y in s.items():
                if g in cf or g.startswith("_") or (mir and g not in mir): continue
                ys += _leaf_strs(y)
            if all(any(vv == z or re.search(r"(?<![\w])" + re.escape(vv) + r"(?![\w])", z) for z in ys) for vv in vals): return True
    return False

def _leaf_strs(y):
    out = []
    if isinstance(y, str):
        out.append(nline(y)); out += [nline(l) for l in y.split("\n") if l.strip()]
    elif isinstance(y, (int, float)) and not isinstance(y, bool): out.append(str(y))
    elif isinstance(y, list):
        for z in y: out += _leaf_strs(z)
    elif isinstance(y, dict):
        for z in y.values(): out += _leaf_strs(z)
    return out

def _has_date(v): return bool(DATE_RE.search(R.J(v)))

def date_status(ctx, t, x):
    if x.get("kind") != "value" or x.get("op") not in ("eq", "set_eq", "contains", "in", "ne", "not_contains"): return None
    if R.root(x.get("path")) not in set(ctx.tc.get("relative_date_fields") or []): return None
    v = x.get("value")
    if v in (None, "", [], {}, "$GT") or not isinstance(v, (str, list, dict)): return None
    if R.J(OC.shift_dates(v, 1)) == R.J(v): return "unshiftable"
    if not x.get("rel_date") and x.get("date_kind") not in ("absolute", "typed"): return "no_rel"
    return "ok"

def recording_hosts(ctx):
    c = _cache(ctx)
    if "hosts" in c: return c["hosts"]
    hs = set(ctx.tc.get("recording_hosts") or [])
    if not hs:
        pj = R.jload(os.path.join(ctx.app, "profile.json"), {}) or {}
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if isinstance(v, str) and "url" in k.lower():
                        m = URL_RE.search(v)
                        if m: hs.add(m.group(2).lower())
                    else: walk(v)
            elif isinstance(o, list): [walk(y) for y in o]
        walk(pj)
        for t in ctx.shown[:20]:
            s = ctx.state_at(t, 0) or {}
            for f, v in s.items():
                if isinstance(v, str) and ("url" in f.lower() or "href" in f.lower()):
                    m = URL_RE.search(v)
                    if m: hs.add(m.group(2).lower())
    hs = {h for h in hs if h not in ("127.0.0.1", "localhost")}
    c["hosts"] = hs; return hs

def _rec_moments(ctx, t, at):
    s = ctx.state_at(t, at) or {}
    td = OC.parse_day(s.get(ctx.tc.get("today_field") or "todayStr"))
    ts = s.get("_t")
    return td, ts

def _day_forms(d):
    return {d.isoformat(), d.strftime("%a, %b ") + str(d.day) + d.strftime(", %Y"), d.strftime("%b ") + str(d.day) + d.strftime(", %Y"),
            d.strftime("%B ") + str(d.day), d.strftime("%b ") + str(d.day) + ",", "%d/%d/%d" % (d.month, d.day, d.year)}

def env_bound_kinds(ctx, t, x):
    if x.get("kind") != "value" or x.get("op") in ("not_null", "is_null", "len_eq", "re", "flip"): return set()
    if is_nav_field(ctx.tc, x.get("path")): return set()
    sv = R.J(x.get("value")); out = set()
    host_ok = R.root(x.get("path")) in clip_fields(ctx.tc) or (isinstance(x.get("value"), str) and re.fullmatch(r"\s*[a-z][a-z0-9+.-]*://\S+\s*", x["value"], re.I))
    for h in (recording_hosts(ctx) if host_ok else ()):
        if re.search(r"://(www\.)?" + re.escape(h.replace("www.", "", 1)) + r"(?![A-Za-z0-9.-])", sv, re.I): out.add("host")
    at = int(x.get("at", 0)); td, ts = _rec_moments(ctx, t, at)
    if td and not x.get("rel_date") and x.get("date_kind") not in ("absolute", "typed"):
        lit = R.J(t.get("clean_steps"))
        for k in (-1, 0, 1):
            for f in _day_forms(td + datetime.timedelta(days=k)):
                if f in sv and f not in lit: out.add("date")
    if isinstance(ts, (int, float)) and not _time_stable_across_runs(ctx, t, x, at):
        lit = R.J(t.get("clean_steps"))
        for tz in (None, datetime.timezone.utc):
            d0 = datetime.datetime.fromtimestamp(ts, tz)
            for m in HHMM_RE.finditer(sv):
                if m.group(0) in lit: continue
                h, mer = int(m.group(1)), _meridiem(sv, m)
                for dm in range(-3, 4):
                    d1 = d0 + datetime.timedelta(minutes=dm)
                    if mer: hit = h <= 12 and (h % 12) + (12 if mer == "pm" else 0) == d1.hour
                    else: hit = h in (d1.hour, d1.hour % 12 or 12)
                    if hit and int(m.group(2)) == d1.minute: out.add("time")
    return out

_MER_RE = re.compile(r"\s*([AaPp])\.?\s?[Mm]\b\.?")
def _meridiem(sv, m):
    mm = _MER_RE.match(sv, m.end())
    return (mm.group(1).lower() + "m") if mm else None

def _time_stable_across_runs(ctx, t, x, at, min_gap_s=420):
    try: rs = ctx.runs(t)
    except Exception: return False
    if not rs or len(rs) < 2: return False
    vals, tss = [], []
    for S in rs:
        if not S: return False
        st = S[max(0, min(int(at), len(S) - 1))]
        if not isinstance(st, dict): return False
        vals.append(R.J(OC.get_path(st, x.get("path")))); tss.append(st.get("_t"))
    if len(set(vals)) != 1 or not all(isinstance(v, (int, float)) for v in tss): return False
    return max(tss) - min(tss) >= min_gap_s

# ---------------- Assertion hygiene helpers ----------------
def ws_needle(x):
    if x.get("kind") != "value" or x.get("op") not in ("contains", "not_contains"): return False
    v = x.get("value")
    if not isinstance(v, str): return False
    nv = OC.norm_value(v, OC.cmp_mode(x.get("path")))
    return (nv.strip() if isinstance(nv, str) else nv) in ("", None)

def ne_absent(ctx, t, x):
    if x.get("kind") != "value" or x.get("op") != "ne": return False
    rs = ctx.runs(t)
    if not rs: return False
    at = int(x.get("at", 0))
    return all(OC.get_path(r[min(at, len(r) - 1)], x.get("path")) is None for r in rs)

def changed_by_this_task(ctx, t, path, at):
    if (ctx.tc or {}).get("presentation_changed_keep", True) is False: return False
    try:
        import aux_mislabel as AM, heldout_gate as HG
        h = getattr(ctx, "_hg_ctx", None)
        if h is None: h = ctx._hg_ctx = HG.AppCtx(ctx.app, ctx.tc, ledger=ctx.L)
        key = (t.get("id"), path, at); cache = ctx.__dict__.setdefault("_pres_changed", {})
        if key not in cache: cache[key] = AM.changed_by_task(h, t, path, at)[0]
        return cache[key]
    except Exception:
        return False

def _fe_hit(ctx, f):
    fe = getattr(ctx, "fe", None) or {}
    for k, v in (fe.get("by_field_page") or {}).items():
        if re.split(r"[\t|]", str(k), 1)[0] == R.root(f) and isinstance(v, dict) and v.get("hit", 0) > 0: return True
    return False

def assert_content_issues(ctx, t, tt, kind, idx, x):
    why = []
    if not isinstance(x, dict) or x.get("kind") != "value" or not x.get("path"): return why
    tc = ctx.tc; path = x.get("path"); r = R.root(path); op = x.get("op"); fc = R.field_class(tc, r)
    if ws_needle(x): why.append("ws_needle")
    if ne_absent(ctx, t, x): why.append("ne_absent")
    if kind != "logic": return why
    if big_struct(ctx, t, x): why.append("big_struct")
    if is_longtext(ctx, x) and not _json_cmp(ctx, path):
        if fc == "presentation" or (t["id"], tt.get("id"), kind, idx) not in longtext_keepers(ctx): why.append("longtext_eq")
    if op in TEXT_OPS and is_result_field(tc, r) and static_hits(ctx, t, x): why.append("static_line")
    if r in clip_fields(tc) and op in TEXT_OPS | {"ne", "not_contains"}:
        if URL_RE.search(R.J(x.get("value"))) and any(h for h in recording_hosts(ctx)) and "host" in env_bound_kinds(ctx, t, x) or \
           (not recording_hosts(ctx) and URL_RE.search(R.J(x.get("value")))): why.append("clip_host")
        if op in TEXT_OPS:
            if clip_unshown(ctx, t, x): why.append("clip_unshown")
            if op in EQ_OPS | {"in"} and not clip_mirror_ok(ctx, t, x): why.append("clip_mirror")
    if R.is_heldout(t) and fc == "presentation" and op not in ("flip", "ne", "not_null") and x.get("kind") == "value":
        if not (r in (R.cfg(tc, "exact_ok_fields") or {}) and _fe_hit(ctx, r)) and not changed_by_this_task(ctx, t, path, x.get("at")): why.append("exact_presentation")
    ds = date_status(ctx, t, x)
    if ds == "unshiftable": why.append("date_unshiftable")
    elif ds == "no_rel": why.append("date_no_rel")
    if env_bound_kinds(ctx, t, x): why.append("env_bound")
    return why

def shift_receipts(ctx):
    na = ctx.tc.get("config_na") or {}; win_na = isinstance(na.get("env_shift.window"), str) and len(na["env_shift.window"].strip()) >= 8
    out = {"files": 0, "no_shift": [], "no_layout": [], "no_probe": [], "no_second_run": []}
    for t in ctx.L:
        if not any(ctx.scoring(t, tt) for tt in t.get("tests") or []): continue
        o = R.jload(os.path.join(ctx.app, "oracle_generation_probe", t["id"] + ".json"))
        if not o: out["no_probe"].append(t["id"]); continue
        out["files"] += 1; rs = o.get("runs") or []
        if len(rs) < 2: out["no_second_run"].append(t["id"]); continue
        r2 = rs[1]
        if not (isinstance(r2.get("clock_shift_days"), (int, float)) and r2["clock_shift_days"] >= 1) or r2.get("clock_shift_failed"): out["no_shift"].append(t["id"])
        if not r2.get("layout_perturbed") and not win_na: out["no_layout"].append(t["id"])
    import glob as _g
    fa = sorted(_g.glob(os.path.join(ctx.app, "oracle_generation_probe", "*.json"))); ns = nl = 0
    for p in fa:
        rs = (R.jload(p) or {}).get("runs") or []; r2 = rs[1] if len(rs) > 1 else {}
        if not (isinstance(r2.get("clock_shift_days"), (int, float)) and r2["clock_shift_days"] >= 1) or r2.get("clock_shift_failed"): ns += 1
        if not r2.get("layout_perturbed"): nl += 1
    out["all_files"] = len(fa); out["all_no_shift"] = ns; out["all_no_layout"] = nl
    return out

def all_issues(ctx):
    c = _cache(ctx)
    if "all" in c: return c["all"]
    out = []
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("gate", "logic")):
        w = assert_content_issues(ctx, t, tt, kind, idx, x)
        if w: out.append((t, tt, kind, idx, x, w))
    c["all"] = out; return out

def content_set_issues(ctx, with_counts=False):
    tc = ctx.tc; na = tc.get("config_na") or {}; f = []
    if not tc.get("today_field") and not (isinstance(na.get("today_field"), str) and len(na["today_field"].strip()) >= 8):
        f.append("rules: today_field 未填，也没在 config_na.today_field 写理由(日期平移 / 录制日扫描要用它)")
    sr = shift_receipts(ctx)
    if sr["no_shift"]: f.append("rules: 环境平移回执: %d/%d 个 probe 文件第 2 趟没有 clock_shift_days≥1(或 clock_shift_failed): %s" % (len(sr["no_shift"]), sr["files"], sr["no_shift"][:8]))
    if sr["no_layout"]: f.append("rules: 环境平移回执: %d/%d 个 probe 文件第 2 趟没有 layout_perturbed(不适用写 config_na[\"env_shift.window\"]): %s" % (len(sr["no_layout"]), sr["files"], sr["no_layout"][:8]))
    if sr["no_second_run"]: f.append("rules: 环境平移回执: %d 个 probe 文件只有 1 趟: %s" % (len(sr["no_second_run"]), sr["no_second_run"][:8]))
    if not with_counts: return f
    cnt = collections.defaultdict(collections.Counter)
    for t, tt, kind, idx, x, w in all_issues(ctx):
        for y in w: cnt[y][R.root(x.get("path"))] += 1
    for y in sorted(cnt):
        n = sum(cnt[y].values())
        f.append("rules: %s %d 条(%s) — 建议处理方式 %s" % (y, n, ", ".join("%s %d" % kv for kv in cnt[y].most_common(5)), APPLY_ACTION.get(y)))
    return f

def summary(ctx):
    cnt = collections.defaultdict(collections.Counter); tests = collections.defaultdict(set)
    for t, tt, kind, idx, x, w in all_issues(ctx):
        for y in w: cnt[y][R.root(x.get("path"))] += 1; tests[y].add(tt.get("id"))
    return {"by_why": {y: dict(c) for y, c in cnt.items()}, "tests_by_why": {y: len(s) for y, s in tests.items()}, "shift": {k: (v if isinstance(v, int) else len(v)) for k, v in shift_receipts(ctx).items()}}
