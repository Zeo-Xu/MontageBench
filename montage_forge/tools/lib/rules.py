#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, datetime, glob, hashlib, json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heldout_common as HC
FE_OFF = True

PROTECTED_RE = re.compile(r"(^|/)(frozen_bundle_[^/]*|_run_[^/]*)(/|$)")     # Protected frozen/eval dirs

DEFAULTS = {
    "field_class": {}, "field_visibility": {}, "frame_fields": [], "assert_fields": None, "entity_attr_fields": [],
    "volatile_name_regex": r"(?i)(faq|banner|accordion|footer|cookie|toast|tooltip|hover|scroll|sticky|expanded|collapsed|promo|related|recommend|advert)",
    "volatile_override": {}, "split_fields": {},
    "static_line_markers": ["Related", "You may also like", "Recommended", "Advertisement", "Sponsored", "推荐", "相关"], "static_line_min_chars": 12,
    "presentation_max_tasks": 5, "presentation_per_task_max": 1, "field_coverage_max": 0.30,
    "big_struct_min_keys": 8, "longtext_min_chars": 200, "longtext_fields": [], "verbatim_per_state_max": 1,
    "exact_ok_fields": {}, "heldout_skeleton_cap": 2, "heldout_t_family_cap_min": 6, "heldout_t_family_cap_ratio": 0.10,
    "heldout_t_canon_cap": 2,
    "heldout_twin_share_max": None, "heldout_object_share_max": 0.5, "rule_points": [], "heldout_rule_min_per_point": 1,
    "quirk_features": ["em_en_dash", "time_colon", "ampersand", "emoji", "fraction_feet"], "logic_point_rules": {},
    "waiver_min_attempts": 3, "realism_rereview": [3], "lifecycle_semantics": {}, "llm_tools_off": True, "heldout_llm_timeout": 600,
    "object_pages": {}, "page_enter": {}, "case_insensitive_ok": {}, "record_screen": [1280, 800], "_signoff": {},
    "evidence_hit_rate_min": 0.8, "browser_chrome_fields": ["title", "docTitle", "url"],
    "waiver_strict": True,
    "waiver_reason_categories": ["原站做不到", "驱动已修复仍做不到", "驱动已修复后仍做不到", "驱动问题已修复后仍做不到"],
    "waiver_not_attempt_regex": r"(?i)^\s*(not_run|not[ _-]?executed|no_run|deprioriti[sz]ed|time[ _-]?cut|cutoff|skipped|skip[:_]|pending|未上真机|没上真机|未跑|没跑|跳过|截止|时间截止|降级不跑)",
    "waiver_not_run_id_files": [],
    "waiver_driver_regex": r"(?i)(control-not-found|ctrl not found|control not found|menu item .{0,60}not found|(modal|settings?|setting) (button|tab|input|select).{0,80}not found|editor suggestion.{0,120}not found|not found: (modal|settings|editor suggestion|navbtn|menu)|timeout waiting|GT missing)",
    "waiver_realism_only_not_attempt": True,
}
# Comparators registry lookup: MONTAGE_COMPARATORS env var -> local tools/lib/comparators.py.
_CMP_CANDIDATES = [os.environ.get("MONTAGE_COMPARATORS"),
                   os.path.join(os.path.dirname(os.path.abspath(__file__)), "comparators.py")]
_CMP_CACHE = {}
def comparators_registry():
    if "v" in _CMP_CACHE: return _CMP_CACHE["v"]
    res = (None, None)
    for c in _CMP_CANDIDATES:
        if not c or not os.path.isfile(c): continue
        try:
            import importlib.util as _ilu
            sp = _ilu.spec_from_file_location("_mf_comparators", c); m = _ilu.module_from_spec(sp); sp.loader.exec_module(m)
            res = (set(m.REGISTRY), os.path.realpath(c)); break
        except Exception:
            continue
    _CMP_CACHE["v"] = res; return res
SIGNOFF_KEYS = ("field_class", "rule_points", "field_visibility")
SCREEN_OPS = {"eq", "set_eq", "contains", "in"}
NONTEXT_OPS = {"flip", "ne", "not_null", "len_eq", "ge", "le", "gt", "lt", "is_null", "exists", "not_contains", "re"}
TRIVIAL_TOKENS = {"on", "off", "true", "false", "yes", "no", "none", "null"}
LABEL = {"label", "name", "target", "menu", "item", "button", "tab", "control", "key", "keys", "option", "ctl", "field", "dialog", "path", "choice"}

def cfg(tc, k):
    tc = tc or {}
    return tc[k] if k in tc else DEFAULTS.get(k)

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
def root(p): return str(p or "").split("/")[0]
def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""): h.update(ch)
    return h.hexdigest()
def steps_sig(steps): return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

def guard_write(app):
    rp = os.path.realpath(app)
    if PROTECTED_RE.search(rp):
        return "拒绝: %s 在受保护目录 / 冻结包 / _run_* 下(rules 的写命令只能在工作区或 /tmp 副本上跑)" % rp
    return None

def field_class(tc, f):
    v = (cfg(tc, "field_class") or {}).get(root(f))
    return v if v in ("logic", "presentation", "aux") else None

def is_volatile(tc, f):
    r = root(f)
    if r in set((tc or {}).get("volatile_fields") or []): return True
    if r in (cfg(tc, "volatile_override") or {}): return False
    rx = cfg(tc, "volatile_name_regex")
    return bool(rx and re.search(rx, r))

def assert_fields(tc):
    v = cfg(tc, "assert_fields")
    return set(v) if v else None

def _side_channel(tc, field):
    import oracle_selftest as _OS
    return _OS.side_channel(tc, field)

def _nv_of(state):
    nv = (state or {}).get("_nv")
    return set(nv) if isinstance(nv, (list, tuple, set)) else set()

def assertable_prior(tc, x, state=None, page=None):
    ok, why = assertable(tc, x.get("path"), page, state, x.get("src"), opk(x))
    if not ok: return False, why
    k, w = visibility_prior(tc, x, state, page)
    return (k in ("declared", "text")), (None if k in ("declared", "text") else "prior_%s" % w)

def assertable(tc, field, page=None, state=None, src=None, op=None):
    r = root(field)
    if not r or r.startswith("_"): return False, "meta"
    if r in set((tc or {}).get("nonvisible_fields") or []): return False, "nonvisible"
    if is_volatile(tc, r): return False, "volatile"
    if src == "frame":
        if field_class(tc, r) == "presentation": return False, "presentation_frame"
        if r not in set(cfg(tc, "frame_fields") or []): return False, "frame_not_whitelisted"
    else:
        af = assert_fields(tc)
        if af is not None and r not in af: return False, "not_assert_field"
    if state is not None:
        if r in _nv_of(state) and not _side_channel(tc, field): return False, "nv"
        if (state.get("_dup") or []) and r in set(cfg(tc, "entity_attr_fields") or []): return False, "dup_attr"
    if _when_bad(fv_entry(tc, r).get("when") or {}, page, state): return False, "when_page"
    return True, None

def fv_entry(tc, f):
    fv = cfg(tc, "field_visibility") or {}; r = root(f)
    if r in fv and isinstance(fv[r], dict): return fv[r]
    for k, v in fv.items():
        if isinstance(k, str) and k.endswith("*") and r.startswith(k[:-1]) and isinstance(v, dict): return v
    return {}

def _page_ok(page, want):
    ws = want if isinstance(want, list) else [want]
    return any(page == w or (isinstance(w, str) and w.endswith("*") and str(page).startswith(w[:-1])) for w in ws)

def _when_bad(when, page, state=None, strict=False):
    if not isinstance(when, dict) or not when: return False
    if set(when) <= {"page"}:
        return (page is not None or strict) and not _page_ok(page, when["page"])
    try:
        import readkit as _MR
    except Exception:
        _MR = None
    if _MR is None or state is None:
        return bool(when.get("page")) and (page is not None or strict) and not _page_ok(page, when["page"])
    snap = dict(state); pf = when.get("page_field", "page")
    if page is not None and snap.get(pf) is None: snap[pf] = page
    w2 = dict(when)
    if "page" in w2 and any(isinstance(x, str) and x.endswith("*") for x in (w2["page"] if isinstance(w2["page"], list) else [w2["page"]])):
        pg = w2.pop("page"); ok_pg = _page_ok(snap.get(pf), pg)
        return (not ok_pg) or not _MR.vis_rule_ok(w2, snap)
    return not _MR.vis_rule_ok(w2, snap)

def skeleton(t, tc=None):
    st = []
    for s in t.get("clean_steps") or []:
        a = s.get("args") or {}
        st.append((s.get("op"), tuple(sorted((k, str(v) if k in LABEL else "*") for k, v in a.items()))))
    if (tc or {}).get("heldout_enabled", True) is not False and t.get("heldout_unit"): return (tuple(t.get("step_pages") or []), tuple(st), str(t.get("heldout_unit")))
    return (tuple(t.get("step_pages") or []), tuple(st))

def skeleton_id(t, tc=None): return hashlib.sha1(J(skeleton(t, tc)).encode()).hexdigest()[:10]

def t_family_key(t, tc, deps_by_id):
    if t.get("heldout_scope") != "T": return None
    life = HC.life_set(tc); ks = set()
    for d in t.get("heldout_dep_ids") or []:
        x = (deps_by_id or {}).get(d)
        if not x: continue
        ks.add((str(x.get("writer_op")), str(x.get("reader_op"))) if x.get("reader_op") in life else (str(x.get("writer_op")), str(x.get("reader_op")), str(x.get("field"))))
    return sorted(ks)[0] if ks else ("?",)

def t_family_cap(n_heldout, tc=None):
    return max(int(cfg(tc, "heldout_t_family_cap_min")), int(n_heldout * float(cfg(tc, "heldout_t_family_cap_ratio")) + 0.5))

def canon_map(app):
    try:
        import canon as _CN
        return _CN.load(app)
    except Exception:
        return None

def t_canon_key(t, deps_by_id, canon):
    if t.get("heldout_scope") != "T": return None
    import canon as _CN
    ks = sorted({_CN.canon_of(canon, d, deps_by_id) for d in t.get("heldout_dep_ids") or []})
    return ("canon", ks[0]) if ks else ("?",)

def t_cap_key(t, tc, deps_by_id, canon=None):
    return t_canon_key(t, deps_by_id, canon) if canon else t_family_key(t, tc, deps_by_id)

def t_cap(n_heldout, tc=None, canon=None):
    return int(cfg(tc, "heldout_t_canon_cap")) if canon else t_family_cap(n_heldout, tc)

def t_cap_tag(canon=None): return "t_canon_cap" if canon else "t_family_cap"

QUIRK_RE = {
    "em_en_dash": re.compile(r"\s[\u2013\u2014]\s"),
    "time_colon": re.compile(r"\d:\d\d"),
    "ampersand": re.compile(r"&"),
    "emoji": re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]"),
    "fraction_feet": re.compile(r"\d+\s*/\s*\d+\s*(ft|feet|foot|')|\d+\s*'\s*\d+\s*\"|\d+\s+\d+/\d+|^\s*\d+\s*/\s*\d+\s*$"),
}
def quirk_features(text, tc=None):
    if not isinstance(text, str) or not text: return set()
    want = cfg(tc, "quirk_features") or []
    return {k for k in want if k in QUIRK_RE and QUIRK_RE[k].search(text)}

def step_text_args(steps):
    for i, s in enumerate(steps or []):
        for k, v in (s.get("args") or {}).items():
            if isinstance(v, str) and v and v != "$CLIP": yield i, k, v

class Ctx:
    def __init__(self, app, tc=None):
        self.app = os.path.abspath(app)
        P = lambda *x: os.path.join(self.app, *x)
        self.tc = tc if isinstance(tc, dict) else (jload(P("tier_config.json"), {}) or {})
        if hasattr(HC, "norm_tc"): HC.norm_tc(self.tc)
        raw = jload(P("tasks", "ledger.json"), []) or []
        self.L = raw["tasks"] if isinstance(raw, dict) else raw
        self.byid = {t["id"]: t for t in self.L if isinstance(t, dict) and "id" in t}
        self.manifest = jload(P("tasks", "manifest.json"))
        self.man_tests = {x["id"]: set(x.get("tests") or []) for x in (self.manifest or {}).get("tasks") or []} if self.manifest else None
        self.catalog = jload(P("exploration", "heldout", "catalog.json"), {}) or {}
        dd = jload(P("exploration", "dep_denominator.json"), {}) or {}
        self.deps = {d["dep_id"]: d for d in (dd.get("signed") or []) + (self.catalog.get("deps") or []) if isinstance(d, dict) and d.get("dep_id")}
        self.canon = canon_map(self.app)
        self.fe_path = P("exploration", "frame_evidence.json")
        self.fe = jload(self.fe_path)
        self.page_field = self.tc.get("page_field") or "page"
        self._runs = {}; self._probe_runs = {}
        self.heldout = [t for t in self.L if t.get("heldout_scope")]
        self.shown = [t for t in self.L if not t.get("heldout_scope") and not t.get("twin_of")]
        self.mp4 = sorted({os.path.basename(p): p for p in glob.glob(P("demos", "*.mp4")) + glob.glob(P("demos", "final", "*.mp4"))}.values())

    def scoring(self, t, tt):
        if tt.get("rt") != "valid" or t.get("nonscoring"): return False
        if self.man_tests is not None and t["id"] in self.man_tests: return tt.get("id") in self.man_tests[t["id"]]
        return True

    def runs(self, t, dirs=("oracle_generation", "oracle_generation_probe")):
        key = (t["id"], dirs)
        if key in self._runs: return self._runs[key]
        n = len(t.get("clean_steps") or []) + 1; sig = steps_sig(t.get("clean_steps") or []); out = []
        for d in dirs:
            o = jload(os.path.join(self.app, d, t["id"] + ".json"))
            if not o: continue
            if o.get("steps_sig") and o["steps_sig"] != sig: continue
            rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors") and len(r.get("states") or []) == n]
            if rs: out = rs; break
        self._runs[key] = out; return out

    def all_states(self, tid, dirs=("oracle_generation", "oracle_generation_probe")):
        out = []
        for d in dirs:
            o = jload(os.path.join(self.app, d, tid + ".json"))
            for r in (o or {}).get("runs") or []: out.append([s if isinstance(s, dict) else {} for s in r.get("states") or []])
        return out

    def state_at(self, t, at):
        rs = self.runs(t)
        if not rs: return None
        S = rs[0]; return S[max(0, min(int(at), len(S) - 1))]

    def page_at(self, t, at):
        rs = self.runs(t)
        if not rs: return None
        i = max(0, min(int(at), len(rs[0]) - 1))
        pages = {J(r[i].get(self.page_field)) for r in rs if i < len(r)}
        return rs[0][i].get(self.page_field) if len(pages) == 1 else "__inconsistent__"

    def iter_asserts(self, tasks=None, scoring_only=True, kinds=("logic",)):
        for t in (self.L if tasks is None else tasks):
            for tt in t.get("tests") or []:
                if scoring_only and not self.scoring(t, tt): continue
                for kind in kinds:
                    for idx, x in enumerate(tt.get(kind) or []):
                        yield t, tt, kind, idx, x

def load(app, tc=None): return Ctx(app, tc)

def is_heldout(t): return bool(t.get("heldout_scope"))

def _readkit():
    try:
        import readkit as MR
        return MR
    except Exception:
        return None

def clip_literal_tasks(ctx):
    MR = _readkit(); bad = {}; probe_resid = []
    if MR is None or not hasattr(MR, "find_literal_clip"): return None, None
    for t in ctx.L:
        st = [s for r in ctx.all_states(t["id"]) for s in r]
        hits = MR.find_literal_clip(st) if st else []
        exp = any("$CLIP" in J(x.get("value")) for tt in t.get("tests") or [] for k in ("gate", "logic") for x in tt.get(k) or [])
        if hits or exp: bad[t["id"]] = "states 含字面 $CLIP %d 处%s" % (len(hits), ";期望值含 $CLIP" if exp else "")
    pd = os.path.join(ctx.app, "oracle_generation_probe")
    for p in sorted(glob.glob(os.path.join(pd, "*.json"))):
        tid = os.path.basename(p)[:-5]
        o = jload(p) or {}
        st = [s if isinstance(s, dict) else {} for r in o.get("runs") or [] for s in r.get("states") or []]
        if st and MR.find_literal_clip(st): probe_resid.append(tid)
    return bad, probe_resid

def opk(x): return x.get("op") if x.get("kind") == "value" else x.get("kind")

def akey(tid, at, path, x):
    return "%s|%s|%s|%s|%s" % (tid, int(at), path, opk(x), hashlib.sha1(J(x.get("value")).encode()).hexdigest()[:10])

def _get(state, path):
    try:
        import oracle_contract as OC
        return OC.get_path(state or {}, path)
    except Exception:
        return (state or {}).get(root(path))

def evidence_candidate(x, state, tc=None):
    op = opk(x); v = x.get("value")
    cand = v if (op in SCREEN_OPS and v != "$GT") else _get(state, x.get("path"))
    pk = _pkey(cand)
    if tc is not None and pk in ((fv_entry(tc, x.get("path")).get("proxy") or {})): return None, pk
    return _textual(cand), pk

URL_FIELDS = {"hash", "path", "url", "href", "route", "query", "location", "search_params", "fragment"}
ID_RE = re.compile(r"^[a-z][a-z0-9]*([_-][a-z0-9]+)*$")
def _norm_len(s): return len(re.sub(r"\s+", "", str(s)))

def visibility_prior(tc, x, state, page=None):
    r = root(x.get("path")); fv = fv_entry(tc, r)
    if state is not None and r in _nv_of(state): return "blocked", "nv"
    if r in set((tc or {}).get("nonvisible_fields") or []): return "blocked", "nonvisible"
    if _when_bad(fv.get("when") or {}, page, state): return "blocked", "when_page"
    text, pk = evidence_candidate(x, state, tc)
    if text is None:
        return ("declared", "proxy") if (fv.get("proxy") or {}).get(pk) else ("blocked", "nontext_no_proxy")
    vals = text if isinstance(text, list) else [text]
    if fv.get("how") and not fv.get("proxy"): return "declared", "how"
    if r in set(cfg(tc, "browser_chrome_fields") or []): return "blocked", "browser_chrome"
    if r in URL_FIELDS or any(str(v).strip().startswith(("#", "http://", "https://", "/")) and " " not in str(v).strip() for v in vals): return "blocked", "url_like"
    if all(_norm_len(v) <= 2 for v in vals): return "blocked", "short_no_proxy"
    pf = (tc or {}).get("page_field") or "page"
    if r == pf or all(ID_RE.match(str(v).strip()) and not str(v).strip().isdigit() for v in vals): return "unlikely", "id_like"
    if r in set((tc or {}).get("os_channel_fields") or ["clipboard", "downloadLast"]):
        others = [str(w) for k, w in (state or {}).items() if k != r and not str(k).startswith("_") and isinstance(w, str) and w.strip()]
        if not all(any(str(v).strip() and str(v).strip() in o for o in others) for v in vals): return "unlikely", "os_channel"
    return "text", None

def _pkey(v):
    if isinstance(v, bool): return "true" if v else "false"
    if v is None: return "null"
    if isinstance(v, (int, float)): return str(v)
    if isinstance(v, str): return v
    return J(v)

def _textual(v):
    if isinstance(v, bool) or v is None: return None
    if isinstance(v, (int, float)): return str(v)
    if isinstance(v, str):
        s = v.strip()
        return None if (not s or s.lower() in TRIVIAL_TOKENS) else v
    if isinstance(v, list):
        out = [t for t in (_textual(y) for y in v) if t]
        if not out: return None
        flat = []
        for t in out: flat += t if isinstance(t, list) else [t]
        return flat
    if isinstance(v, dict):
        out = []
        for y in v.values():
            t = _textual(y)
            if t: out += t if isinstance(t, list) else [t]
        return out or None
    return None

HIT_RES = {"hit"}

def has_video(ctx, t):
    return (os.path.exists(os.path.join(ctx.app, "demos", "final", t["id"] + ".mp4"))
            or os.path.exists(os.path.join(ctx.app, "demos", t["id"] + ".mp4")))

def evidence_issue(ctx, t, x, state, page):
    fe = ctx.fe
    if not fe: return None
    if FE_OFF and (t.get("heldout_scope") or t.get("src") == "heldout" or t.get("twin_of")): return None
    r = root(x.get("path")); at = int(x.get("at", 0))
    text, pk = evidence_candidate(x, state, ctx.tc)
    if t["id"] in set(fe.get("video_tasks") or []):
        e = (fe.get("asserts") or {}).get(akey(t["id"], at, x.get("path"), x))
        if not e: return "no_evidence"
        return None if e.get("res") in HIT_RES else "no_evidence"
    if page in (None, "__inconsistent__"): return "no_evidence"
    st = ((fe.get("proxy") or {}).get("%s\t%s" % (r, pk)) if text is None else (fe.get("by_field_page") or {}).get("%s\t%s" % (r, page))) or {}
    hit = sum(st.get(k, 0) for k in HIT_RES); tot = sum(st.values())
    if hit < 1 or hit / max(1, tot) < float(cfg(ctx.tc, "evidence_hit_rate_min")): return "no_evidence"
    return None

def _content():
    try:
        import rules_content as RC
        return RC
    except Exception:
        return None

def assert_issues(ctx, t, tt, kind, idx, x, runs=None):
    why = []; tc = ctx.tc
    path = x.get("path")
    if not path or x.get("kind") == "reach": return why
    if t["id"] in _clip_bad(ctx): why.append("clip_literal")
    r = root(path); at = int(x.get("at", 0)); op = opk(x)
    state = ctx.state_at(t, at); page = ctx.page_at(t, at)
    if kind == "logic":
        if field_class(tc, r) is None: why.append("unclassified")
        if x.get("src") == "frame" or tt.get("src") == "frame":
            if r not in set(cfg(tc, "frame_fields") or []): why.append("frame_not_whitelisted")
            if field_class(tc, r) == "presentation": why.append("frame_presentation")
        if is_volatile(tc, r): why.append("volatile")
        af = assert_fields(tc)
        if af is not None and r not in af and x.get("src") != "frame" and tt.get("src") != "frame": why.append("not_assert_field")
        if state is not None:
            if r in _nv_of(state) and not _side_channel(tc, path): why.append("nv")
            if (state.get("_dup") or []) and r in set(cfg(tc, "entity_attr_fields") or []): why.append("dup_attr")
        if _when_bad(fv_entry(tc, r).get("when") or {}, page, state, strict=True): why.append("when_page")
        ev = evidence_issue(ctx, t, x, state, page)
        if ev: why.append(ev)
        if not ctx.fe and not ctx.mp4:
            pk_ = visibility_prior(tc, x, state, page)[0]
            if pk_ == "blocked": why.append("unprovable")
            elif pk_ == "unlikely": why.append("unlikely_visible")
    RC = _content()
    if RC is not None and hasattr(RC, "assert_content_issues"):
        try: why += RC.assert_content_issues(ctx, t, tt, kind, idx, x)
        except Exception as e: why.append("content_error")
    return sorted(set(why))

def _clip_bad(ctx):
    if not hasattr(ctx, "_clip"):
        bad, resid = clip_literal_tasks(ctx)
        ctx._clip = bad or {}; ctx._clip_resid = resid; ctx._clip_ok = bad is not None
    return ctx._clip

def all_assert_issues(ctx):
    out = []
    try:
        import review_override as _RO; SCO = _RO.load_selfcheck(ctx.app)
    except Exception:
        _RO = None; SCO = {}
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("gate", "logic")):
        w = assert_issues(ctx, t, tt, kind, idx, x)
        if w and SCO and t.get("id") in SCO:
            try: w = _RO.selfcheck_resolve(ctx.app, t, {"test": tt.get("id"), "kind": kind, "idx": idx, "why": list(w)}, SCO)[0]
            except Exception: pass
        if w: out.append((t, tt, kind, idx, x, w))
    return out

def field_coverage(ctx, tc=None):
    tc = ctx.tc if tc is None else tc
    H = ctx.heldout; n = len(H); per = collections.defaultdict(lambda: collections.Counter())
    for t, tt, kind, idx, x in ctx.iter_asserts(tasks=H, kinds=("logic",)):
        if x.get("path"): per[root(x["path"])][t["id"]] += 1
    return {f: (len(c), n, max(c.values())) for f, c in per.items()}, n

def coverage_issues(ctx, tc=None, suggested=None):
    tc = ctx.tc if tc is None else tc; out = []
    cov, n = field_coverage(ctx, tc)
    mx = float(cfg(tc, "field_coverage_max")); per_max = int(cfg(tc, "presentation_per_task_max"))
    fc = dict(suggested or {}); fc.update(cfg(tc, "field_class") or {})
    for f, (k, n_, m) in sorted(cov.items()):
        if fc.get(f) != "presentation" or not n_: continue
        if k / n_ > mx: out.append("rules: presentation 字段 %s 覆盖 %d/%d = %.3f > %.2f(限量到 ≤%s 题)" % (f, k, n_, k / n_, mx, cfg(tc, "presentation_max_tasks")))
        if m > per_max: out.append("rules: presentation 字段 %s 在同一 held-out 里最多 %d 条 > %d" % (f, m, per_max))
    return out

def pure_logic_issues(ctx, tc=None, suggested=None):
    tc = ctx.tc if tc is None else tc; out = []
    fc = dict(suggested or {}); fc.update(cfg(tc, "field_class") or {})
    for t in ctx.heldout:
        ok = False
        for tt in t.get("tests") or []:
            if not ctx.scoring(t, tt): continue
            lg = [x for x in tt.get("logic") or [] if x.get("path")]
            if lg and all(fc.get(root(x["path"])) == "logic" for x in lg): ok = True; break
        if not ok: out.append(t["id"])
    if not out: return []
    return ["rules: %d 道 held-out 没有纯逻辑 test(logic 断言全部落在 field_class=logic 的字段上的冻结计分 test;否则格式检查是唯一会挂的地方):%s" % (len(out), out[:20])]

def skeleton_clusters(ctx):
    cl = collections.defaultdict(list)
    for t in ctx.heldout: cl[skeleton(t, ctx.tc)].append(t["id"])
    return cl

def skeleton_issues(ctx):
    cap = int(cfg(ctx.tc, "heldout_skeleton_cap")); out = []
    for k, ids in sorted(skeleton_clusters(ctx).items(), key=lambda kv: -len(kv[1])):
        if len(ids) > cap: out.append("rules: held-out 骨架簇 %d 题 > %d(同页序列 + op 序列 + 标签类参数,只换文字):%s" % (len(ids), cap, ids[:12]))
    return out

def t_families(ctx):
    fam = collections.defaultdict(list)
    for t in ctx.heldout:
        k = t_family_key(t, ctx.tc, ctx.deps)
        if k is not None: fam[k].append(t["id"])
    return fam

def t_cap_groups(ctx):
    fam = collections.defaultdict(list)
    for t in ctx.heldout:
        k = t_cap_key(t, ctx.tc, ctx.deps, ctx.canon)
        if k is not None: fam[k].append(t["id"])
    return fam

def t_family_issues(ctx):
    if ctx.canon:
        cap = t_cap(len(ctx.heldout), ctx.tc, ctx.canon); out = []
        for k, ids in sorted(t_cap_groups(ctx).items(), key=lambda kv: -len(kv[1])):
            if len(ids) > cap: out.append("rules: T 题 canon 类 %s 有 %d 题 > 上限 %d(heldout_t_canon_cap):%s…" % ("/".join(k), len(ids), cap, ids[:8]))
        return out
    cap = t_family_cap(len(ctx.heldout), ctx.tc); out = []
    for k, ids in sorted(t_families(ctx).items(), key=lambda kv: -len(kv[1])):
        if len(ids) > cap: out.append("rules: T 题机制家族 %s 有 %d 题 > 上限 %d(max(%s, held-out×%s)):%s…" % ("/".join(k), len(ids), cap, cfg(ctx.tc, "heldout_t_family_cap_min"), cfg(ctx.tc, "heldout_t_family_cap_ratio"), ids[:8]))
    return out

def rule_point_issues(ctx):
    tc = ctx.tc; rp = cfg(tc, "rule_points") or []; na = (tc.get("config_na") or {}).get("rule_points"); out = []
    if not rp:
        if not (isinstance(na, str) and len(na.strip()) >= 8): out.append("rules: rule_points 未填,也没在 config_na.rule_points 写不适用理由(视频里演示过的站点规则清单)")
        return out
    cov = collections.Counter(r for t in ctx.heldout for r in t.get("rule_ids") or [])
    wv = _waivers(ctx); need = int(cfg(tc, "heldout_rule_min_per_point"))
    ids = [p.get("id") for p in rp if isinstance(p, dict)]
    if ids and not any(cov.get(i) for i in ids): out.append("rules: 规则点覆盖 0/%d(held-out 用 rule_ids 声明覆盖)" % len(ids))
    else:
        miss = [i for i in ids if cov.get(i, 0) < need and ("rule:%s" % i) not in wv]
        if miss: out.append("rules: 规则点没有 held-out 覆盖、也没有豁免: %s" % miss)
    bad = [p for p in rp if not (isinstance(p, dict) and p.get("id") and p.get("rule") and p.get("shown_tasks"))]
    if bad: out.append("rules: rule_points 每条要有 {id, page, rule, shown_tasks:[…]}(%d 条缺字段)" % len(bad))
    return out

def _waivers(ctx):
    if not hasattr(ctx, "_wv"): ctx._wv = jload(os.path.join(ctx.app, "logs", "heldout_quota_waiver.json"), {}) or {}
    return ctx._wv

def _mask_reason(k, v):
    s = v.get("reason") if isinstance(v, dict) else str(v)
    parts = sorted({p for p in re.split(r"[:/]", k) if p} | {k}, key=len, reverse=True)
    for p in parts: s = str(s).replace(p, "<K>")
    return re.sub(r"\d+", "<N>", str(s))

WAIVER_STRICT_KINDS = ("cell", "page", "dep", "mech")

def waiver_issues(ctx):
    wv = _waivers(ctx); out = []
    if not wv: return out
    strict = cfg(ctx.tc, "waiver_strict") is not False
    sc = jload(os.path.join(ctx.app, "exploration", "heldout", "scenarios.json"), {}) or {}
    pool = [x for k in ("scenarios", "rejected") for x in (sc.get(k) or []) if isinstance(x, dict)] if isinstance(sc, dict) else [x for x in sc if isinstance(x, dict)]
    dropped = jload(os.path.join(ctx.app, "logs", "heldout_dropped.json"), []) or []
    drecs = [x for x in (dropped if isinstance(dropped, list) else dropped.get("dropped") or []) if isinstance(x, dict)]
    dl = [(x.get("task") if isinstance(x.get("task"), dict) else x) for x in drecs]
    meta = {id(t_): r_ for t_, r_ in zip(dl, drecs)}
    drop_ids = {str(x.get("id")) for x in dl if x.get("id")}
    dep_cnt = collections.Counter()
    for x in list(sc.get("scenarios") or [] if isinstance(sc, dict) else pool) + dl:
        ds = x.get("_dep_ids") or x.get("dep_ids") or x.get("heldout_dep_ids") or []
        for d in ([ds] if isinstance(ds, str) else ds): dep_cnt[d] += 1
    pages = (ctx.catalog.get("pages") or {}); minat = int(cfg(ctx.tc, "waiver_min_attempts"))
    byid_att = collections.defaultdict(list)
    for x in pool + dl:
        if x.get("id") or x.get("_id"): byid_att[str(x.get("id") or x.get("_id"))].append(x)
    if strict:
        nre = re.compile(cfg(ctx.tc, "waiver_not_attempt_regex")); dre = re.compile(cfg(ctx.tc, "waiver_driver_regex"))
        cats = [c for c in (cfg(ctx.tc, "waiver_reason_categories") or []) if c]
        not_run_ids = set()
        for f_ in cfg(ctx.tc, "waiver_not_run_id_files") or []:
            o_ = jload(os.path.join(ctx.app, f_), []) or []
            not_run_ids |= {str(i) for i in (o_ if isinstance(o_, list) else list(o_)) if isinstance(i, (str, int))}
            not_run_ids |= {str(i.get("id")) for i in (o_ if isinstance(o_, list) else []) if isinstance(i, dict) and i.get("id")}
    gb = jload(os.path.join(ctx.app, "logs", "heldout", "gaps.json"), {}) or {}
    gb_by = {}
    for g_ in (gb.get("gaps") or {}).values():
        if isinstance(g_, dict):
            if g_.get("waiver_key"): gb_by[str(g_["waiver_key"])] = g_
            gb_by.setdefault("gap:" + str(g_.get("id")), g_)
    def gb_of(k, v):
        return gb_by.get(k) or (gb_by.get("gap:" + str(v.get("gap"))) if isinstance(v, dict) and v.get("gap") else None)
    def gb_approved(g_):
        return bool(g_) and g_.get("status") == "waived" and bool(g_.get("waived_by")) and len(str(g_.get("waive_reason") or "")) >= 8
    groups = collections.defaultdict(list)
    for k, v in wv.items(): groups[_mask_reason(k, v)].append(k)
    for m, ks in groups.items():
        if len(ks) >= 3 and not all(isinstance(wv[k], dict) and len(wv[k].get("attempts") or []) >= minat for k in ks):
            out.append("rules: 豁免模板句:%d 个键的理由掩掉数字和键名后相同(且没有逐键 attempts):%s…" % (len(ks), ks[:6]))
    obj_bad = []
    for k, v in wv.items():
        if k.startswith("dep:") and dep_cnt.get(k[4:], 0) == 0: out.append("rules: 豁免 %s:scenarios.json(含 rejected)里没有任何场景针对这条依赖 —— 没试过就豁免" % k)
        if k.startswith("page:") and k[5:] in pages and not (pages[k[5:]] or {}).get("enter"):
            out.append("rules: 豁免 %s:该页 catalog enter 为空 = 生成器找不到入口(tier_config.page_enter / object_pages 补上),不许豁免" % k)
        if not isinstance(v, dict): obj_bad.append(k); continue
        if len(str(v.get("reason") or "")) < 20: out.append("rules: 豁免 %s:reason 不足 20 字" % k)
        if not v.get("reviewer") or v.get("reviewer") == v.get("author"): out.append("rules: 豁免 %s:reviewer 为空或与 author 相同" % k)
        kind = k.split(":")[0]; tight = strict and kind in WAIVER_STRICT_KINDS
        ok_att = 0; chain_att = False; why_n = collections.Counter(); drv = []
        for a_ in v.get("attempts") or []:
            ids = [str(i) for i in (a_.get("ids") or [])] if isinstance(a_, dict) else []
            cands = [byid_att.get(i) or [] for i in ids]
            if tight:
                good = []
                for i, c in zip(ids, cands):
                    if not c: why_n["not_found"] += 1; good = None; break
                    if not any(_attempt_targets(ctx, x, k) for x in c): why_n["not_target"] += 1; good = None; break
                    lx = [x for x in c if _attempt_targets(ctx, x, k, logic=True)]
                    if not lx: why_n["passed_through"] += 1; good = None; break
                    rx = [x for x in lx if not _attempt_not_run(x, meta.get(id(x)), a_, nre, not_run_ids, ctx.tc)]
                    if not rx: why_n["not_run"] += 1; good = None; break
                    good.append(rx)
                if ids and good:
                    ok_att += 1
                    ws = [str(w) for g in good for x in g for w in ((meta.get(id(x)) or {}).get("why") or [])] + [str(w) for w in (a_.get("why") or [])]
                    drv.append(bool(ws) and all(dre.search(w) for w in ws))
            elif ids and all(any(_attempt_targets(ctx, x, k) for x in c) for c in cands): ok_att += 1
            xs = [x for c in cands for x in c if _attempt_targets(ctx, x, k)] or [x for c in cands for x in c]
            if isinstance(a_, dict) and (a_.get("source") in ("chains", "cross_page") or any(x and (x.get("chain") or len(set(x.get("step_pages") or [p.get("page") for p in x.get("steps") or [] if isinstance(p, dict)])) > 1) for x in xs)): chain_att = True
        g_ = gb_of(k, v)
        if gb_approved(g_): ok_att = max(ok_att, minat); drv = []
        elif g_: ok_att += sum(1 for a_ in g_.get("attempts") or [] if isinstance(a_, dict) and a_.get("counted"))
        if ok_att < minat:
            if tight: out.append("rules: 豁免 %s:[waiver_real_attempts_lt_min] 逻辑点落在该键上、且真跑过的尝试 %d < %d(不计:%s)" % (k, ok_att, minat, dict(why_n)))
            else: out.append("rules: 豁免 %s: 能在 scenarios.json / heldout_dropped.json / logs/heldout/gaps.json 里找到的尝试 %d < %d" % (k, ok_att, minat))
        if tight:
            fc = str(v.get("failure_category") or ""); rs = str(v.get("reason") or "")
            hit_cat = [c for c in cats if c in rs or c == fc]
            if cats and not hit_cat: out.append("rules: 豁免 %s:[waiver_reason_no_category] 理由没写失败原因类别(%s 之一)" % (k, " / ".join(cats[:2])))
            if drv and all(drv) and not any("驱动" in c for c in hit_cat):
                out.append("rules: 豁免 %s:[waiver_driver_only] 计入的 %d 次真实尝试全是驱动类失败(控件找不到 / 读值缺失 / 模式不可读)—— 先做驱动增量再试,不许豁免" % (k, len(drv)))
        same_page_dep = k.startswith("dep:") and (lambda d: bool(d) and d.get("writer_page") == d.get("reader_page"))(ctx.deps.get(k[4:]) or {})
        if (k.split(":")[0] in ("F", "chains", "dep")) and not chain_att and not same_page_dep:
            out.append("rules: 豁免 %s:F / chains / dep 类至少要有 1 次组合链或跨页模板的尝试" % k)
    if obj_bad: out.append("rules: %d 个豁免不是对象 {reason, catalog_ref, attempts, author, reviewer}:%s…" % (len(obj_bad), obj_bad[:8]))
    return out

def _attempt_not_run(x, rec, att, nre, not_run_ids, tc=None):
    if str(x.get("id") or x.get("_id")) in not_run_ids: return True
    ws = [str(w) for w in ((rec or {}).get("why") or [])] + [str((rec or {}).get(f) or "") for f in ("by", "status")]
    ws += [str(w) for w in ((att or {}).get("why") or [])] + [str((att or {}).get(f) or "") for f in ("stage", "status", "by")] + [str(x.get("status") or "")]
    if any(w and nre.search(w) for w in ws): return True
    if cfg(tc, "waiver_realism_only_not_attempt"):
        rw = [str(w) for w in ((rec or {}).get("why") or [])]
        if rw and all(w.startswith("真实度门") for w in rw): return True
    return False

def _logic_steps(x):
    decl = set(x.get("logic_points_declared") or x.get("logic_points") or [])
    out = set()
    for sp in x.get("logic_spec") or []:
        if not isinstance(sp, dict) or (decl and sp.get("point") not in decl): continue
        idx = list(sp.get("steps") or []) + [i for b in (sp.get("blocks") or []) for i in (b if isinstance(b, (list, tuple)) else [b])] + [sp[k_] for k_ in ("step", "target") if isinstance(sp.get(k_), int)]
        out |= {i for i in idx if isinstance(i, int)}
    return out

def _attempt_targets(ctx, x, key, logic=False):
    kind, _, rest = key.partition(":")
    steps = x.get("clean_steps") or x.get("steps") or []
    pages = list(x.get("step_pages") or [s.get("page") for s in steps if isinstance(s, dict)])
    L = _logic_steps(x) if logic else None
    def on(i): return L is None or i in L
    if kind == "dep":
        if rest not in set(x.get("heldout_dep_ids") or x.get("_dep_ids") or x.get("dep_ids") or ([x["dep"]] if isinstance(x.get("dep"), str) else x.get("dep") or [])): return False
        if L is None: return True
        d = ctx.deps.get(rest) or {}; dp = {d.get("writer_page"), d.get("reader_page")} - {None}
        return bool(L) and (not dp or any((pages[i] if i < len(pages) else None) in dp for i in L))
    if kind == "page": return any(pg == rest and on(i) for i, pg in enumerate(pages))
    if kind == "cell":
        pg, cell = __import__("units").parse_key(rest)
        return any(on(i) and (pages[i] if i < len(pages) else None) == pg and (cell in HC.step_cells(st) or cell.split(":")[0] == st.get("op")) for i, st in enumerate(steps) if isinstance(st, dict))
    if kind == "mech":
        return any(on(i) and (rest in HC.step_cells(st) or rest.split(":")[0] == st.get("op")) for i, st in enumerate(steps) if isinstance(st, dict))
    if kind == "life":
        lops = (HC.norm_lifecycle_ops(ctx.tc.get("lifecycle_ops")) if hasattr(HC, "norm_lifecycle_ops") else (ctx.tc.get("lifecycle_ops") or {})).get(rest) or {"op": rest}
        ops = {s.get("op") for s in (lops if isinstance(lops, list) else [lops]) if isinstance(s, dict)}
        return any(isinstance(st, dict) and st.get("op") in ops for st in steps)
    if kind in ("A", "B", "C", "D", "E", "F") and not rest: return kind in set(x.get("logic_points") or x.get("logic_points_declared") or [])
    if key == "chains": return bool(x.get("chain")) or len(set(pages)) > 1
    return True

def config_issues(ctx, used_roots):
    tc = ctx.tc; out = []; na = tc.get("config_na") or {}
    fc = cfg(tc, "field_class") or {}
    miss = sorted(r for r in used_roots if r not in fc)
    if miss: out.append("rules: field_class 缺 %d 个被断言的根字段: %s(rules suggest 给建议,人确认后填 logic|presentation)" % (len(miss), miss[:20]))
    badv = sorted(k for k, v in fc.items() if v not in ("logic", "presentation", "aux"))
    if badv: out.append("rules: field_class 取值只能是 logic|presentation|aux: %s" % badv[:10])
    if not cfg(tc, "frame_fields"):
        if any((x.get("src") == "frame" or tt.get("src") == "frame") for t, tt, k, i, x in ctx.iter_asserts(kinds=("logic",))):
            out.append("rules: frame_fields 为空,但有 src=frame 的断言(只放有证据的 logic 字段;rules suggest 给候选)")
    elif not isinstance(tc.get("frame_fields"), list) or not all(isinstance(x, str) for x in tc["frame_fields"]): out.append("rules: frame_fields 必须是字符串列表")
    else:
        pf = [f for f in tc["frame_fields"] if fc.get(f) == "presentation"]
        if pf: out.append("rules: frame_fields 里不能放 presentation 字段: %s" % pf)
    uo = tc.get("unreadable_ok_fields")
    if uo and not (isinstance(uo, dict) and all(isinstance(v, str) and len(v.strip()) >= 8 for v in uo.values())):
        out.append("rules: unreadable_ok_fields 需写成 {字段: 理由(≥8 字)}")
    for k, v in (cfg(tc, "field_visibility") or {}).items():
        if not isinstance(v, dict) or len(str(v.get("how") or "")) < 8: out.append("rules: field_visibility.%s 缺 how(≥8 字说明界面上怎么看到)" % k)
    so = cfg(tc, "_signoff") or {}
    for k in SIGNOFF_KEYS:
        has = bool(tc.get(k)) or (k == "rule_points" and na.get("rule_points"))
        if not has: continue
        s = so.get(k) or {}
        if not (isinstance(s, dict) and s.get("by") and s.get("author") and s["by"] != s["author"]): out.append("rules: _signoff.%s 缺失或 by == author(field_class / rule_points / field_visibility 要由非作者签)" % k)
    for k in ("volatile_override", "exact_ok_fields", "case_insensitive_ok"):
        bad = [f for f, why in (cfg(tc, k) or {}).items() if not (isinstance(why, str) and len(why.strip()) >= 8)]
        if bad: out.append("rules: %s 每项要写理由(≥8 字): %s" % (k, bad[:8]))
    return out

def nonscoring_issues(ctx):
    bad = [t["id"] for t in ctx.L if t.get("nonscoring") and not (isinstance(t["nonscoring"], dict) and len(str(t["nonscoring"].get("reason") or "")) >= 8)]
    return ["rules: %d 个 nonscoring 任务没有写理由(nonscoring = {reason, by, ts}):%s" % (len(bad), bad[:8])] if bad else []

def evidence_file_issues(ctx):
    if FE_OFF or not ctx.mp4: return []
    if not ctx.fe: return ["rules: 已录像(demos/*.mp4 %d 支)但帧证据文件不存在" % len(ctx.mp4)]
    out = []; fm = os.path.getmtime(ctx.fe_path)
    newer = [os.path.basename(p) for p in ctx.mp4 if os.path.getmtime(p) > fm]
    if newer: out.append("rules: frame_evidence.json 早于 %d 支 mp4(%s…)" % (len(newer), newer[:4]))
    for k, v in (ctx.fe.get("video_checks") or {}).items():
        if not (isinstance(v, dict) and v.get("ok")): out.append("rules: video_checks.%s 未通过: %s" % (k, (v or {}).get("fails", [])[:5] if isinstance(v, dict) else v))
    return out

OBJ_KEYS_DEFAULT = ["find", "parent", "target", "into", "a", "b", "title", "name", "match"]
def report_metrics(ctx):
    H = ctx.heldout; n = len(H); m = {"heldout": n}
    tw = collections.Counter(t.get("twin_of") for t in H)
    m["twin_share_max"] = (tw.most_common(1)[0][0], round(tw.most_common(1)[0][1] / n, 3)) if n else None
    keys = set(ctx.tc.get("heldout_object_keys") or OBJ_KEYS_DEFAULT); oc = collections.Counter()
    for t in H:
        vals = {(k, v) for s in t.get("clean_steps") or [] for k, v in (s.get("args") or {}).items() if k in keys and isinstance(v, str) and v and v != "$CLIP"}
        for kv in vals: oc[kv] += 1
    if oc and n:
        (k, v), c = oc.most_common(1)[0]
        m["object_share_max"] = {"key": k, "value": v, "tasks": c, "share": round(c / n, 3), "prompt": c / n > float(cfg(ctx.tc, "heldout_object_share_max"))}
    cov, _ = field_coverage(ctx)
    fc = cfg(ctx.tc, "field_class") or {}
    m["logic_coverage"] = {f: round(k / n, 3) for f, (k, n_, mx) in sorted(cov.items(), key=lambda kv: -kv[1][0]) if fc.get(f, "logic") == "logic" and n}
    keep = set()
    for k, ids in skeleton_clusters(ctx).items(): keep |= set(ids[:int(cfg(ctx.tc, "heldout_skeleton_cap"))])
    cap = t_cap(n, ctx.tc, ctx.canon)
    for k, ids in t_cap_groups(ctx).items():
        for x in [i for i in ids if i in keep][cap:]: keep.discard(x)
    if ctx.canon:
        m["t_cap_mode"] = "canon"
        m["t_family_dist"] = {"/".join(k): len(v) for k, v in sorted(t_families(ctx).items(), key=lambda kv: -len(kv[1]))}
        m["t_canon_dist"] = {"/".join(k): len(v) for k, v in sorted(t_cap_groups(ctx).items(), key=lambda kv: -len(kv[1])) if len(v) > 1}
    mt = int(HC.cfg(ctx.tc, "heldout_min_tasks")); std = [t for t in ctx.L if not t.get("twin_of") and not t.get("nav_task")]
    floor = max(mt, -(-len(std) * 50 // 100))
    m["nonscoring"] = {"n": sum(1 for t in ctx.L if t.get("nonscoring")), "of_shown": len(ctx.shown), "ids": [t["id"] for t in ctx.L if t.get("nonscoring")][:20]}
    pred = collections.Counter()
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("logic",)):
        if x.get("path"): pred[visibility_prior(ctx.tc, x, ctx.state_at(t, int(x.get("at", 0))), ctx.page_at(t, int(x.get("at", 0))))[0]] += 1
    m["visibility_prior"] = dict(pred)
    m["margin"] = {"after_dedup_and_t_cap": len(keep), "floor": floor, "need_topup": len(keep) < floor * 1.2}
    return m

def suggest(ctx):
    tc = ctx.tc; disp = set(tc.get("display_only_fields") or []); out = {"field_class": {}, "field_cmp": {}, "frame_fields": [], "volatile": [], "notes": []}
    vals = collections.defaultdict(list)
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("logic",)):
        if x.get("path"): vals[root(x["path"])].append(x.get("value") if x.get("value") != "$GT" else _get(ctx.state_at(t, int(x.get("at", 0))), x["path"]))
    for f, vs in sorted(vals.items()):
        strs = [v for v in vs if isinstance(v, str)]; avg = sum(len(s) for s in strs) / len(strs) if strs else 0
        pres = f in disp or re.search(r"(Count|Len|Length|Size|Ratio|Str)$", f) or (strs and sum(1 for s in strs if re.fullmatch(r"\s*\d[\d,.]*\s+\w+(\s\w+)?\s*", s)) / len(strs) > 0.5) or avg >= 200 \
               or any(isinstance(s, str) and re.search(r"\n {2,}\S", s) for s in strs[:50])
        out["field_class"][f] = "presentation" if pres else "logic"
        if pres: out["field_cmp"][f] = "num" if strs and all(re.fullmatch(r"[\d,.\s]+", s or "x") for s in strs) else "ws"
        if strs and sum(1 for s in strs if s.strip()[:1] in "{[" and _is_json(s)) / len(strs) > 0.5: out["field_cmp"][f] = "json"
        elif strs and sum(1 for s in strs if re.fullmatch(r"\s*[$€£¥]\s?[\d,]+(\.\d+)?\s*|\s*[\d,]+(\.\d+)?\s?(USD|EUR|GBP|CNY)\s*", s)) / len(strs) > 0.5: out["field_cmp"][f] = "num"
        if is_volatile(tc, f): out["volatile"].append(f)
        if any(v in (None, "", [], {}) for v in vs): out["notes"].append("%s: 期望值里有空值;可能为空的字段用 not_null 或 len_eq 0,不要 eq null" % f)
    out["field_visibility_proxy"] = suggest_proxies(ctx)
    fe = ctx.fe or {}
    pri = collections.defaultdict(collections.Counter)
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("logic",)):
        if x.get("path"): at = int(x.get("at", 0)); pri[root(x["path"])][visibility_prior(tc, x, ctx.state_at(t, at), ctx.page_at(t, at))[0]] += 1
    for f, c in sorted(out["field_class"].items()):
        if c != "logic" or is_volatile(tc, f) or f in set(tc.get("nonvisible_fields") or []): continue
        pc = pri.get(f) or {}
        if pc and (pc.get("text", 0) + pc.get("declared", 0)) * 2 < sum(pc.values()): continue
        if fe:
            st = collections.Counter()
            for k, v in (fe.get("by_field_page") or {}).items():
                if k.split("\t")[0] == f: st.update(v)
            if not st or sum(st[k] for k in HIT_RES) / max(1, sum(st.values())) < float(cfg(tc, "evidence_hit_rate_min")): continue
        out["frame_fields"].append(f)
    return out

def suggest_proxies(ctx, max_values=30):
    states = [s for t in ctx.shown for r in ctx.runs(t)[:1] for s in r]
    if not states: return {}
    pf = ctx.tc.get("page_field") or "page"; out = {}
    roots = {k for s in states for k in s if not str(k).startswith("_")}
    for f in sorted(roots):
        vals = collections.Counter(s.get(f) for s in states if isinstance(s.get(f), str) and s.get(f))
        if not vals or len(vals) > max_values: continue
        if f != pf and not all(ID_RE.match(v) for v in vals): continue
        prop = {}
        for v in vals:
            inside = [s for s in states if s.get(f) == v]; outside = [s for s in states if s.get(f) != v]
            cands = []
            for g in sorted(roots - {f}):
                if re.match(r"(?i)^(doc|window|tab)?title$|url|hash|path", g): continue
                gv = {J(s.get(g)) for s in inside}
                if len(gv) != 1: continue
                w = inside[0].get(g)
                if not (isinstance(w, str) and w.strip() and " " in w.strip() and not ID_RE.match(w)): continue
                if any(s.get(g) == w for s in outside): continue
                in_show = all(any(str(x).split("|", 1)[-1] == w for x in s.get("_show") or []) for s in inside)
                cands.append((0 if in_show else (1 if re.search(r"(?i)head|h1|caption|label", g) else 2), g, w))
            if cands: prop[v] = sorted(cands)[0][2]
        if prop: out[f] = prop
    return out

def _is_json(s):
    try: json.loads(s); return True
    except Exception: return False

def gate2_issues(app, tc=None):
    try: ctx = load(app, tc)
    except Exception as e: return ["rules: 内部错误 %s: %s" % (type(e).__name__, e)]
    return gate2_issues_ctx(ctx)

def gate2_issues_ctx(ctx):
    out = []
    try:
        if hasattr(HC, "set_rules"):
            try: HC.set_rules(ctx.tc)
            except Exception: pass
        used = {root(x["path"]) for t, tt, k, i, x in ctx.iter_asserts(kinds=("logic",)) if x.get("path")}
        out += config_issues(ctx, used)
        _clip_bad(ctx)
        if not ctx._clip_ok: out.append("rules: readkit.find_literal_clip 不可用(tools/lib/readkit.py),字面 $CLIP 检查没做 —— 不签")
        elif ctx._clip: out.append("rules: 字面 $CLIP:%d 题的 states / 期望值里有没替换的 $CLIP,整题不许冻结(先修 Mechanic 的 $CLIP 替换再重 probe):%s" % (len(ctx._clip), sorted(ctx._clip)[:12]))
        bad = all_assert_issues(ctx); byw = collections.defaultdict(collections.Counter)
        for t, tt, kind, idx, x, ws in bad:
            for w in ws: byw[w][root(x.get("path"))] += 1
        for w, c in sorted(byw.items()):
            if w == "clip_literal" or w in WARN_WHYS: continue
            out.append("rules: 逐断言 %s %d 条(%s) — judge_selfcheck --apply / rules apply" % (w, sum(c.values()), ", ".join("%s:%d" % kv for kv in c.most_common(6))))
        out += coverage_issues(ctx) + pure_logic_issues(ctx) + skeleton_issues(ctx) + t_family_issues(ctx) + rule_point_issues(ctx) + waiver_issues(ctx) + evidence_file_issues(ctx) + nonscoring_issues(ctx)
        RC = _content()
        if RC is None: out.append("rules: rules_content.py 不可用，内容类检查没做 — 不签")
        elif hasattr(RC, "content_set_issues"): out += RC.content_set_issues(ctx)
    except Exception as e:
        out.append("rules: 内部错误 %s: %s" % (type(e).__name__, e))
    return [x if x.startswith("rules: ") else "rules: " + x for x in out]

WARN_WHYS = {"unlikely_visible", "unprovable", "no_evidence"}
FRAME_ADVISORY = {"unprovable", "no_evidence"}
DROP_PRE = {"unlikely_visible", "volatile", "frame_not_whitelisted", "frame_presentation", "nv", "dup_attr", "when_page", "not_assert_field"}

def _save_ledger(ctx, tag):
    lp = os.path.join(ctx.app, "tasks", "ledger.json"); d = os.path.join(ctx.app, "logs", "rules"); os.makedirs(d, exist_ok=True)
    bak = os.path.join(d, "ledger_before_%s_%s.json" % (tag, time.strftime("%Y%m%d%H%M%S"))); shutil.copy2(lp, bak)
    tmp = lp + ".tmp_rules"; json.dump(ctx.L, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, lp)
    return bak

def apply(app, stage, dry=False):
    g = guard_write(app)
    if g and not dry: return 2, g
    ctx = load(app); RC = _content(); act = getattr(RC, "APPLY_ACTION", {}) if RC else {}
    drops = collections.defaultdict(set); moves = {}; rep = collections.Counter(); clip = _clip_bad(ctx); unverified = []
    for t, tt, kind, idx, x, ws in all_assert_issues(ctx):
        ws = set(ws)
        if "clip_literal" in ws: continue
        key = (t["id"], id(tt), kind)
        if stage == "pre-video":
            hit = (ws & DROP_PRE) | {w for w in ws if act.get(w) == "drop"}
            if hit: drops[key].add(idx); rep.update(hit)
        elif stage == "post-video" and "no_evidence" in ws and kind == "logic":
            k2 = _move_target(ctx, t, x) if t["id"] in set((ctx.fe or {}).get("video_tasks") or []) else None
            if k2 is not None: moves[(t["id"], id(tt), kind, idx)] = k2; rep["moved"] += 1
            else: rep["unverified_no_evidence"] += 1
        if ws & FRAME_ADVISORY and (t["id"], id(tt), kind, idx) not in moves:
            unverified.append({"task": t["id"], "test": tt.get("id"), "kind": kind, "idx": idx, "path": x.get("path"), "at": x.get("at"), "why": sorted(ws & FRAME_ADVISORY)})
    topup = []; dropped_tasks = []
    if stage == "pre-video":
        for tid, by in cap_drops(ctx): dropped_tasks.append({"id": tid, "by": by}); rep[by.split(":")[0]] += 1
    for t in list(ctx.L):
        if t["id"] in clip and is_heldout(t) and t["id"] not in {d["id"] for d in dropped_tasks}:
            dropped_tasks.append({"id": t["id"], "by": "clip_literal", "why": clip[t["id"]]}); continue
        keep = []
        for tt in t.get("tests") or []:
            for kind in ("gate", "logic"):
                lst = tt.get(kind) or []
                for i, x in enumerate(lst):
                    k2 = moves.get((t["id"], id(tt), kind, i))
                    if k2 is not None: x.setdefault("moved_from", int(x.get("at", 0))); x["at"] = k2
                idx = drops.get((t["id"], id(tt), kind))
                if idx: tt[kind] = [x for i, x in enumerate(lst) if i not in idx]
            if drops.get((t["id"], id(tt), "logic")) and not tt.get("logic"): rep["tests_removed"] += 1; continue
            if drops.get((t["id"], id(tt), "logic")) and tt.get("jump_kind") == "value" and not any(x.get("kind") == "value" for x in tt.get("logic") or []):
                rep["tests_removed_structure"] += 1; continue
            if drops.get((t["id"], id(tt), "logic")) and tt.get("jump_kind") == "transition" and not any(x.get("kind") == "value" for x in tt.get("logic") or []):
                rep["transition_without_value"] += 1
            keep.append(tt)
        t["tests"] = keep
        if not keep: topup.append(t["id"])
    if dropped_tasks:
        gone = {d["id"] for d in dropped_tasks}
        gone |= {t["id"] for t in ctx.L if t.get("inj_of") in gone}
        dropped_tasks += [{"id": t["id"], "by": "inj_of_dropped"} for t in ctx.L if t["id"] in gone and t["id"] not in {d["id"] for d in dropped_tasks}]
        ctx.L[:] = [t for t in ctx.L if t["id"] not in gone]
    rep["tasks_dropped_clip"] = sum(1 for d in dropped_tasks if d["by"] == "clip_literal")
    NEG = {"ne", "not_contains", "is_null"}
    no_neg = [t["id"] for t in ctx.L if t.get("tests") and not any((x.get("kind") == "value" and x.get("op") in NEG) or "不" in str(tt.get("expect") or "")
                                                                   for tt in t["tests"] if tt.get("rt") not in ("void", "setup") for x in (tt.get("logic") or [{}]))]
    if no_neg: rep["tasks_without_negative"] = len(no_neg)
    affected = sorted({k[0] for k in drops} | {k[0] for k in moves})
    msg = "rules apply --stage %s: %s;待补题(test 全删)%d: %s" % (stage, dict(rep), len(topup), topup[:12]) + (";没有负例了 %d: %s" % (len(no_neg), no_neg[:12]) if no_neg else "")
    if not dry:
        os.makedirs(os.path.join(ctx.app, "logs"), exist_ok=True)
        json.dump({"stage": stage, "n": len(unverified), "by_why": dict(collections.Counter(w for u in unverified for w in u["why"])), "items": unverified, "ts": time.time()},
                  open(os.path.join(ctx.app, "logs", "frame_evidence_unverified.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    msg += ";帧证据未取到 %d 条(只记录不删,logs/frame_evidence_unverified.json)" % len(unverified)
    if dry or not (drops or moves or dropped_tasks): return 0, msg + ("(dry-run,未写)" if dry else "(无改动)")
    bak = _save_ledger(ctx, stage)
    d = os.path.join(ctx.app, "logs", "rules"); json.dump({"stage": stage, "report": dict(rep), "need_topup": topup, "dropped_tasks": dropped_tasks, "affected_tasks": affected, "no_negative": no_neg, "ts": time.time()}, open(os.path.join(d, "apply_%s.json" % stage), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if dropped_tasks:
        hp = os.path.join(ctx.app, "logs", "heldout_dropped.json"); old = jload(hp, []) or []
        ent = [{"task": ctx.byid.get(d["id"]), "why": [d.get("why") or d["by"]], "by": "rules:" + d["by"]} for d in dropped_tasks if ctx.byid.get(d["id"])]
        if isinstance(old, list): json.dump(old + ent, open(hp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0, msg + " → 已写 ledger(备份 %s);补齐可见字段断言后重跑 check_done_deps(重签 gate2)" % (os.path.basename(bak),)

def _cap_rank(t):
    return (-HC.n_signed(t), -int((t.get("rt_summary") or {}).get("valid", 0)), -len(set(t.get("step_pages") or [])), t["id"])

def cap_drops(ctx):
    H = [t for t in ctx.heldout if not t.get("inj_of")]; inj = collections.Counter(t["inj_of"] for t in ctx.heldout if t.get("inj_of"))
    cap_s = int(cfg(ctx.tc, "heldout_skeleton_cap")); cl = collections.defaultdict(list); out = []
    for t in H: cl[skeleton(t, ctx.tc)].append(t)
    keep = []
    for k, ts in cl.items():
        ts = sorted(ts, key=_cap_rank); keep += ts[:cap_s]; out += [(t["id"], "skeleton_cap") for t in ts[cap_s:]]
    n = sum(1 + inj[t["id"]] for t in keep)
    for _ in range(20):
        fcap = t_cap(n, ctx.tc, ctx.canon); fam = collections.defaultdict(list)
        for t in keep:
            k = t_cap_key(t, ctx.tc, ctx.deps, ctx.canon)
            if k is not None: fam[k].append(t)
        drop = [t for k, ts in fam.items() for t in sorted(ts, key=_cap_rank)[fcap:]]
        n2 = sum(1 + inj[t["id"]] for t in keep if t not in drop)
        if t_cap(n2, ctx.tc, ctx.canon) == fcap: break
        n = n2
    return out + [(t["id"], t_cap_tag(ctx.canon)) for t in drop]

def _move_target(ctx, t, x):
    fe = ctx.fe or {}; A = fe.get("asserts") or {}; rs = ctx.runs(t)
    if not rs: return None
    at = int(x.get("at", 0)); S = rs[0]; v0 = J(_get(S[min(at, len(S) - 1)], x.get("path")))
    for k in range(at + 1, len(S)):
        if J(_get(S[k], x.get("path"))) != v0: continue
        e = A.get(akey(t["id"], k, x.get("path"), x))
        if e and e.get("res") in HIT_RES: return k
    return None

def demos_digest(app):
    by_name = {os.path.basename(p): p for p in glob.glob(os.path.join(app, "demos", "*.mp4"))}
    for p in glob.glob(os.path.join(app, "demos", "final", "*.mp4")):
        by_name[os.path.basename(p)] = p
    items = sorted((bn, os.path.getsize(p), int(os.path.getmtime(p))) for bn, p in by_name.items())
    return {"n": len(items), "sha": hashlib.sha256(J(items).encode()).hexdigest()}

def module_shas():
    here = os.path.dirname(os.path.abspath(__file__)); out = {}
    for f in ("rules.py", "rules_content.py", "readkit.py"):
        p = os.path.join(here, f)
        if os.path.exists(p): out[f] = sha_file(p)
    return out

def seal_path(app, ledger_sha): return os.path.join(app, "logs", "rules", "gate2_%s.json" % ledger_sha[:16])

def seal(app, issues=None):
    app = os.path.abspath(app); g = guard_write(app)
    if g: return 2, g
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        import forge_paths as _FP
        here = _FP.canonical_dir(os.path.realpath(here))
    except ImportError:
        pass
    gates_dir = os.path.join(os.path.dirname(here), "gates")
    if not (os.path.exists(os.path.join(here, ".gate_secret")) or os.path.exists(os.path.join(gates_dir, ".gate_secret"))):
        return 2, "rules seal: .gate_secret 不存在(gate1/gate2 还没签过?)，不签"
    lp = os.path.join(app, "tasks", "ledger.json"); lsha = sha_file(lp)
    gp = jload(os.path.join(app, "gate_pass_2.json"), {}) or {}
    if gp.get("result") != "PASS" or ((gp.get("inputs") or {}).get("tasks/ledger.json") or {}).get("sha256") != lsha:
        return 2, "rules seal: gate_pass_2 不是 PASS 或记录的 ledger sha 与当前不符 — 先跑 check_done_deps"
    issues = gate2_issues(app) if issues is None else issues
    if issues: return 2, "rules seal: 还有 %d 条 rules 问题，不签: %s" % (len(issues), issues[:3])
    ctx = load(app)
    fe_sha = sha_file(ctx.fe_path) if os.path.exists(ctx.fe_path) else None
    rec = {"kind": "rules_gate2_report", "app": os.path.basename(app), "ledger_sha": lsha, "gate_pass_2_nonce": gp.get("nonce"),
           "rules_sha": sha_file(os.path.abspath(__file__)), "modules": module_shas(), "demos": demos_digest(app), "frame_evidence_sha": fe_sha,
           "post_video": bool(ctx.mp4), "heldout": len(ctx.heldout), "checks": {"gate2_issues": 0}, "ts": time.time()}
    import probe as P
    rec["sig"] = P.sign(rec)
    p = seal_path(app, lsha); os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(rec, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0, "rules seal: wrote %s(ledger %s, post_video=%s)" % (os.path.relpath(p, app), lsha[:16], rec["post_video"])

def verify_seal(app, ledger_sha):
    p = seal_path(app, ledger_sha); rec = jload(p)
    if not rec: return False, "logs/rules/gate2_%s.json 不存在(gate2 之后要 rules seal)" % ledger_sha[:16], None
    if rec.get("kind") != "rules_gate2_report": return False, "seal kind 不符", rec
    import probe as P
    if P.sign(rec) != rec.get("sig"): return False, "seal 签名不符(手写 / 篡改 / 别处复制)", rec
    if rec.get("ledger_sha") != ledger_sha: return False, "seal 的 ledger_sha 与当前不符", rec
    return True, "ok", rec

def report(app, out_dir):
    app = os.path.abspath(app); od = os.path.realpath(out_dir); ra = os.path.realpath(app)
    if od == ra or od.startswith(ra + os.sep) or PROTECTED_RE.search(od):
        return 2, "rules report: --out %s 落在 app 目录 / 冻结包 / _run_* 里，拒绝" % od
    ctx0 = load(app); sug = suggest(ctx0); tc2 = dict(ctx0.tc); labels = []
    fc = dict(sug["field_class"]); fc.update(ctx0.tc.get("field_class") or {}); tc2["field_class"] = fc
    if not ctx0.tc.get("field_class"): labels.append("field_class(建议值)")
    if not ctx0.tc.get("frame_fields"): tc2["frame_fields"] = sug["frame_fields"]; labels.append("frame_fields(建议值)")
    ctx = load(app, tc2)
    issues = gate2_issues_ctx(ctx)
    byw = collections.defaultdict(list)
    for t, tt, kind, idx, x, ws in all_assert_issues(ctx):
        for w in ws: byw[w].append("%s/%s/%s#%d:%s@%s" % (t["id"], tt.get("id"), kind, idx, x.get("path"), x.get("at")))
    rep = {"app": os.path.basename(app), "labels": labels, "has_frame_evidence": bool(ctx.fe),
           "issues": issues, "assert_issue_counts": {w: len(v) for w, v in sorted(byw.items())}, "assert_issue_samples": {w: v[:20] for w, v in sorted(byw.items())},
           "metrics": report_metrics(ctx), "suggest": sug, "ts": time.time()}
    os.makedirs(od, exist_ok=True); base = os.path.join(od, os.path.basename(app))
    json.dump(rep, open(base + ".rules_report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(base + ".rules_report.md", "w", encoding="utf-8") as f:
        f.write("# rules report — %s\n\n" % rep["app"])
        if labels: f.write("口径: %s\n\n" % ";".join(labels))
        f.write("## 门问题(%d)\n" % len(issues)); [f.write("- %s\n" % x) for x in issues]
        f.write("\n## 逐断言 why 计数\n"); [f.write("- %s: %d\n" % kv) for kv in rep["assert_issue_counts"].items()]
        f.write("\n## 只报告的指标\n```\n%s\n```\n" % json.dumps(rep["metrics"], ensure_ascii=False, indent=1))
    return 0, "rules report: %d 条门问题，%s → %s.rules_report.{json,md}" % (len(issues), rep["assert_issue_counts"], base)

def spec_table(app):
    ctx = load(app); tc = ctx.tc; ops = collections.defaultdict(lambda: collections.defaultdict(set)); fields = collections.defaultdict(list)
    nops = collections.Counter()
    for t in ctx.L:
        for s in t.get("clean_steps") or []:
            nops[s.get("op")] += 1; ops[s.get("op")]
            for k, v in (s.get("args") or {}).items(): ops[s.get("op")][k].add(J(v)[:40])
    for t, tt, kind, idx, x in ctx.iter_asserts(kinds=("logic",)):
        if x.get("path"): fields[root(x["path"])].append((t, int(x.get("at", 0)), x))
    L = ["### op 表(rules spec-table 生成；op 名与参数取自 ledger clean_steps)", "", "| op | 参数 | 取值样例 | 步数 | 界面上做什么 |", "|---|---|---|---|---|"]
    for op, args in sorted(ops.items(), key=lambda kv: str(kv[0])): L.append("| `%s` | %s | %s | %d | |" % (op, ", ".join(sorted(args)) or "—", "; ".join("%s=%s" % (k, sorted(v)[:2]) for k, v in sorted(args.items()))[:160], nops[op]))
    L += ["", "### 字段表", "", "| 字段 | 类型 | 缺省值(首个任务 states[0]) | 取值样例 | 类别 | 可见性证据 | field_cmp | 读取容器 / 终止边界 | read | source | 界面上怎么看到 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    fe = ctx.fe or {}
    for f, xs in sorted(fields.items()):
        t0 = xs[0][0]; S0 = ctx.state_at(t0, 0) or {}; v0 = S0.get(f)
        samples = list(dict.fromkeys(J(_get(ctx.state_at(t, at), x.get("path")))[:80] for t, at, x in xs[:20]))[:3]
        st = collections.Counter()
        for k, v in (fe.get("by_field_page") or {}).items():
            if k.split("\t")[0] == f: st.update(v)
        ev = ("%d/%d 命中" % (sum(st[k] for k in HIT_RES), sum(st.values()))) if st else ("未评估" if not fe else "无")
        fv = fv_entry(tc, f)
        L.append("| `%s` | %s | `%s` | %s | %s | %s | %s | %s | %s | %s | |" % (f, type(v0).__name__, J(v0)[:40], " / ".join("`%s`" % s for s in samples), field_class(tc, f) or "未分类", ev,
                 (tc.get("field_cmp") or {}).get(f, "text"),
                 fv.get("container", "—"), fv.get("read", "—"), fv.get("source", "—")))
    sha = hashlib.sha256(J(sorted(fields)).encode()).hexdigest()[:16]
    L += ["", "<!-- rules spec-table fields_sha=%s -->" % sha]
    return "\n".join(L)

# ---- CLI
def main():
    ap = argparse.ArgumentParser(description="rules: 造题规则校验")
    ap.add_argument("--app", default="."); sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("check"); a_ = sp.add_parser("apply"); a_.add_argument("--stage", choices=["pre-video", "post-video"], required=True); a_.add_argument("--dry-run", action="store_true")
    s_ = sp.add_parser("suggest"); s_.add_argument("--write-suggest", default=None)
    sp.add_parser("seal"); r_ = sp.add_parser("report"); r_.add_argument("--out", required=True)
    sp.add_parser("spec-table")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    if a.cmd in (None, "check"):
        g = gate2_issues(app)
        if not g: print("rules check: OK"); return
        print("rules check: %d 项" % len(g)); [print("  -", x) for x in g[:200]]; sys.exit(2)
    if a.cmd == "apply":
        rc, msg = apply(app, a.stage, dry=a.dry_run); print(msg); sys.exit(rc)
    if a.cmd == "suggest":
        s = suggest(load(app)); txt = json.dumps(s, ensure_ascii=False, indent=1)
        if a.write_suggest: open(a.write_suggest, "w", encoding="utf-8").write(txt); print("rules suggest → %s" % a.write_suggest)
        else: print(txt)
        return
    if a.cmd == "seal":
        rc, msg = seal(app); print(msg); sys.exit(rc)
    if a.cmd == "report":
        rc, msg = report(app, a.out); print(msg); sys.exit(rc)
    if a.cmd == "spec-table": print(spec_table(app)); return

if __name__ == "__main__": main()
