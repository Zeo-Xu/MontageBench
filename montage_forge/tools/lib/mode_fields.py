#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, glob, hashlib, json, os

MIN_STEPS = 3
MODE_OPS_DEFAULT = ("select", "radio", "tab", "set_mode", "choose")
_CACHE = {}


def _jl(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def steps_sig(steps): return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _tasks_of(raw):
    if isinstance(raw, dict):
        raw = raw.get("tasks") if isinstance(raw.get("tasks"), list) else ([raw] if raw.get("clean_steps") else [])
    return [t for t in (raw or []) if isinstance(t, dict)] if isinstance(raw, list) else []


def _dcache_path(app):
    return os.path.join(os.environ.get("MODE_FIELDS_CACHE_DIR") or "/tmp/mode_fields_cache", hashlib.sha256(os.path.abspath(app).encode()).hexdigest()[:12] + ".json")


def _dcache_load(app):
    d = _jl(_dcache_path(app), None)
    return d if isinstance(d, dict) and d.get("v") == 1 and d.get("app") == os.path.abspath(app) else {"v": 1, "app": os.path.abspath(app)}


def _dcache_save(app, d):
    try:
        p = _dcache_path(app); os.makedirs(os.path.dirname(p), exist_ok=True); tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f: json.dump(d, f)
        os.replace(tmp, p)
    except Exception: pass


def _fid(st):
    a = st.get("args") or {}
    for k in ("field", "id", "name"):
        v = a.get(k)
        if isinstance(v, str) and v: return v
    return None


class ModeFields(object):
    def __init__(self, app, tc=None):
        self.app = os.path.abspath(app); tc = tc if tc is not None else (_jl(os.path.join(self.app, "tier_config.json"), {}) or {})
        self.tc = tc; self.mode_ops = set(tc.get("heldout_mode_ops") or MODE_OPS_DEFAULT)
        self.input_ops = set(tc.get("heldout_mode_input_ops") or ("set_field", "type", "type_text", "paste", "paste_field", "fill", "input", "select", "check", "radio", "stepper"))
        self.nav_ops = set(tc.get("nav_ops") or []) | {"open", "nav_logo", "nav_menu", "home", "link", "reload"}
        self.ok = collections.defaultdict(collections.Counter); self.seen = collections.defaultdict(set)
        self._learn()
        self.mode_fields = self._detect_modes()
        self.obs = collections.defaultdict(list); self.obs_src = collections.Counter()
        try: self._learn_receipts()
        except Exception: pass

    def _trajs(self):
        raw = _jl(os.path.join(self.app, "tasks", "ledger.json"), []) or []
        L = raw.get("tasks") if isinstance(raw, dict) else raw
        by = {t["id"]: t for t in L if isinstance(t, dict) and t.get("id")}
        for d in ("oracle_generation", "oracle_generation_probe"):
            for f in glob.glob(os.path.join(self.app, d, "*.json")):
                tid = os.path.basename(f)[:-5]; t = by.get(tid)
                if not t or not t.get("step_pages"): continue
                o = _jl(f, {}) or {}
                if any(not r.get("op_errors") for r in o.get("runs") or []): yield t

    def _walk(self, steps, pages):
        cur_pg = None; sel = {}
        for i, st in enumerate(steps):
            pg = pages[i] if i < len(pages) else cur_pg
            if pg != cur_pg or st.get("op") in self.nav_ops: sel = {}; cur_pg = pg
            yield i, pg, dict(sel), st
            if st.get("op") in self.mode_ops and _fid(st) is not None:
                v = (st.get("args") or {}).get("value", (st.get("args") or {}).get("label"))
                sel[_fid(st)] = str(v)

    def _learn(self):
        self.raw = []
        done = set()
        for t in self._trajs():
            if t["id"] in done: continue
            done.add(t["id"])
            for i, pg, sel, st in self._walk(t.get("clean_steps") or [], t.get("step_pages") or []):
                if st.get("op") not in self.input_ops or not pg: continue
                f = _fid(st)
                if f is None: continue
                self.raw.append((pg, sel, f)); self.seen[pg].add(f)

    def _src_files(self):
        A = lambda *x: os.path.join(self.app, *x)
        fs = sorted(glob.glob(A("tasks", "*.json"))) + sorted(glob.glob(A("tasks", "heldout_candidates.json*"))) + sorted(glob.glob(A("tasks", "pipe", "*.json")))
        fs += [A("logs", "heldout_dropped.json"), A("exploration", "heldout", "logic_controls.json")] + sorted(glob.glob(A("logs", "heldout", "*.json")))
        seen = set()
        for f in fs:
            if f not in seen and os.path.isfile(f): seen.add(f); yield f

    def _learn_receipts(self):
        dc = _dcache_load(self.app); rc = dc.setdefault("rc", {}); sc = dc.setdefault("src", {}); dirty = False
        def stat(f):
            try: x = os.stat(f); return [x.st_mtime_ns, x.st_size]
            except OSError: return None
        raw = _jl(os.path.join(self.app, "tasks", "ledger.json"), []) or []
        by = {t["id"]: t for t in _tasks_of(raw) if t.get("id")}
        need = {}; recs = []
        for d in ("oracle_generation_probe", "oracle_generation"):
            for f in glob.glob(os.path.join(self.app, d, "*.json")):
                k = stat(f); c = rc.get(f)
                if k is None: continue
                if not c or c[:2] != k:
                    o = _jl(f, {}) or {}
                    c = k + [any(isinstance(r, dict) and not r.get("op_errors") for r in o.get("runs") or []), o.get("steps_sig")]; rc[f] = c; dirty = True
                if not c[2]: continue
                tid = os.path.basename(f)[:-5]; sg = c[3]; t = by.get(tid)
                if t and t.get("step_pages") and (not sg or steps_sig(t.get("clean_steps") or []) == sg):
                    recs.append((tid, d, t.get("clean_steps") or [], t.get("step_pages") or []))
                elif sg: need[tid] = (sg, d)
        if need:
            want = {sg for sg, _ in need.values()}; found = {}
            for f in self._src_files():
                k = stat(f); c = sc.get(f)
                if k is None: continue
                L = None
                if not c or c[:2] != k:
                    L = _tasks_of(_jl(f, None))
                    c = k + [sorted({steps_sig(t["clean_steps"]) for t in L if isinstance(t.get("clean_steps"), list) and t["clean_steps"] and t.get("step_pages")})]
                    sc[f] = c; dirty = True
                hit = (want - set(found)) & set(c[2])
                if not hit: continue
                for t in (L if L is not None else _tasks_of(_jl(f, None))):
                    st = t.get("clean_steps")
                    if not isinstance(st, list) or not st or not t.get("step_pages"): continue
                    sg = steps_sig(st)
                    if sg in hit and sg not in found and len(t["step_pages"]) >= len(st): found[sg] = (st, t["step_pages"])
            for tid, (sg, d) in need.items():
                if sg in found: recs.append((tid, d + ":by_sig", found[sg][0], found[sg][1]))
        if dirty: _dcache_save(self.app, dc)
        for tid, src, steps, pages in recs:
            self.obs_src[src] += 1
            ever = collections.defaultdict(set)
            checked = set()
            for i, pg, sel, st in self._walk(steps, pages):
                f = _fid(st); op = st.get("op")
                if op in self.input_ops and pg and f is not None and not (pg in checked and op != "check"):
                    eff = dict(sel)
                    for m in ever[pg] - set(sel): eff[m] = "<unknown>"
                    self.obs[(pg, f)].append(eff)
                if op in self.mode_ops and f is not None: ever[pg].add(f)
                if op == "check": checked.add(pg)

    def observed(self, pg, f, m, v):
        return any(str(sel.get(m, "<default>")) == v for sel in self.obs.get((pg, f)) or ())

    def _detect_modes(self):
        exp = self.tc.get("heldout_mode_fields")
        out = collections.defaultdict(set)
        by = collections.defaultdict(lambda: collections.defaultdict(set))
        for pg, sel, f in self.raw:
            for m in self._selects_on(pg):
                if m == f: continue
                by[(pg, m)][sel.get(m, "<default>")].add(f)
        for (pg, m), vals in by.items():
            if len(vals) < 2: continue
            allf = set().union(*vals.values())
            if any(f not in fs for fs in vals.values() for f in allf if sum(1 for x in vals.values() if f in x) < len(vals)): out[pg].add(m)
        if isinstance(exp, dict):
            for pg, ms in exp.items(): out[pg] |= set(ms)
        elif isinstance(exp, list):
            for pg in list(self.seen): out[pg] |= set(exp)
        self.by = by
        cnt = collections.defaultdict(collections.Counter)
        for pg, sel, f in self.raw:
            for m in out.get(pg, ()):
                if m != f: cnt[(pg, m, sel.get(m, "<default>"))][f] += 1
        self.ok = cnt
        fm = {}
        for pg, p in ((_jl(os.path.join(self.app, "exploration", "heldout", "catalog.json"), {}) or {}).get("pages") or {}).items():
            for f, conds in ((p or {}).get("field_modes") or {}).items():
                for m, vs in (conds or {}).items():
                    out[pg].add(m); fm[(pg, f, m)] = set(map(str, vs or []))
        self.decl = fm
        return {pg: sorted(ms) for pg, ms in out.items()}

    def _selects_on(self, pg):
        if not hasattr(self, "_sel_cache"):
            c = collections.defaultdict(set)
            for p, sel, f in self.raw: c[p] |= set(sel)
            self._sel_cache = c
        return self._sel_cache.get(pg, set())

    def fields_for(self, pg, sel):
        res = None
        for m in self.mode_fields.get(pg, []):
            k = (pg, m, str(sel.get(m, "<default>")))
            c = self.ok.get(k) or {}
            if sum(c.values()) < MIN_STEPS: continue
            fs = set(c)
            res = fs if res is None else res & fs
        return res

    def violation(self, pg, sel, f, checked=False):
        if checked or f not in self.seen.get(pg, set()): return None
        for m in self.mode_fields.get(pg, []):
            if m == f: continue
            v = str(sel.get(m, "<default>"))
            dv = self.decl.get((pg, f, m))
            if dv is not None:
                if v != "<default>" and v not in dv and not self.observed(pg, f, m, v): return (m, v, sorted(dv))
                continue
            c = self.ok.get((pg, m, v)) or {}
            if sum(c.values()) < MIN_STEPS or f in c or any(str(x).startswith(f + "_") for x in c): continue
            other = sorted(vv for (p, mm, vv), cc in self.ok.items() if p == pg and mm == m and f in cc)
            if other and not self.observed(pg, f, m, v): return (m, v, other)
        return None

    def violations(self, steps, pages):
        out = []; checked_pg = set()
        for i, pg, sel, st in self._walk(steps, pages):
            op = st.get("op")
            if op == "check": checked_pg.add(pg)
            if op not in self.input_ops or not pg: continue
            f = _fid(st)
            if f is None or (op in self.mode_ops and f in self.mode_fields.get(pg, [])): continue
            v = self.violation(pg, sel, f, checked=pg in checked_pg and op != "check")
            if v: out.append((i, pg, f, v[0], v[1], v[2]))
        return out

    def summary(self):
        return {pg: {m: {v: sorted(c) for (p, mm, v), c in self.ok.items() if p == pg and mm == m} for m in ms} for pg, ms in self.mode_fields.items()}


def load(app, tc=None):
    n = sum(len(glob.glob(os.path.join(app, d, "*.json"))) for d in ("oracle_generation", "oracle_generation_probe"))
    k = (os.path.abspath(app), n)
    if k not in _CACHE: _CACHE.clear(); _CACHE[k] = ModeFields(app, tc)
    return _CACHE[k]


def task_violations(app, t, tc=None):
    if t.get("clean_steps") is not None:
        steps, pages = t.get("clean_steps") or [], list(t.get("step_pages") or [])
    else:
        steps = t.get("steps") or []; pages = [s.get("page") for s in steps]
    if not pages: return []
    return load(app, tc).violations(steps, pages)
