#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, glob, hashlib, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heldout_common as HC

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
def steps_sig(steps): return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
def _h(*x): return hashlib.sha1("\x1f".join(x).encode("utf-8")).hexdigest()

PRE_DEFAULTS = {"heldout_precheck": True, "heldout_precheck_checks": ["ctl", "history", "effect", "contrast", "dup"],
                "heldout_precheck_min_files": 2, "heldout_precheck_feature_min": 3, "heldout_precheck_ground_min": 0.9,
                "heldout_precheck_effect_kinds": ["single", "use"], "heldout_precheck_history_min": 2}
def pcfg(tc, k): return (tc or {}).get(k, PRE_DEFAULTS.get(k))
def enabled(tc): return ((tc or {}).get("heldout_enabled", True) is not False) and (tc or {}).get("heldout_precheck", True) is not False

def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d

def tasks_of(raw):
    if isinstance(raw, dict): raw = raw.get("tasks") or raw.get("dropped") or raw.get("rejected") or []
    return raw if isinstance(raw, list) else []

EMPTY = (None, "", [], {})
def empty(v): return v in EMPTY or (isinstance(v, str) and not v.strip())

BIG = 20000
def shrink(v):
    s = J(v)
    if len(s) <= BIG: return v
    return {"__h": hashlib.sha1(s.encode("utf-8")).hexdigest(), "__n": len(s)}

def getp(state, path):
    cur = state
    for k in str(path).split("/"):
        if isinstance(cur, dict):
            if "__h" in cur and "__n" in cur: return cur
            cur = cur.get(k)
        elif isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        else: return None
    return cur

def flat_strings(v, out=None, depth=0):
    out = [] if out is None else out
    if depth > 6: return out
    if isinstance(v, str): out.append(v)
    elif isinstance(v, dict):
        for k, x in v.items():
            if isinstance(k, str): out.append(k)
            flat_strings(x, out, depth + 1)
    elif isinstance(v, list):
        for x in v: flat_strings(x, out, depth + 1)
    return out

def norm_id(s): return re.sub(r"[^a-z0-9]", "", str(s).lower())
KEY_PREFIX = re.compile(r"^(ctl|ctrl|field|input|el|elem|control)_?", re.I)
ID_ARGS = ("id", "field")
TEXT_ARGS = ("text", "name", "line", "item", "label", "link", "find", "tab", "path", "title", "menu", "option", "choice", "button", "target", "file", "folder", "note")
CTRL_ERR = re.compile(r"(?i)(not found|absent|missing|ambiguous|no such|disabled|not visible|invisible|cannot find|could not find|unable to find|does not exist|no element|did not read back|TypedMismatch|读回)")

DELIMS = {"comma": ",", "tab": "\t", "semicolon": ";", "pipe": "|", "space": " "}
def features(text):
    if not isinstance(text, str) or text == "$CLIP" or "$CLIP" in text: return None
    lines = [l for l in text.split("\n") if l.strip()]
    f = {"lines": len(lines), "chars": len(text)}
    for nm, d in DELIMS.items():
        f["fields_" + nm] = max([len(l.split(d)) for l in lines] or [0])
    return f

def separate(obs, feat_min):
    out = []
    obs = [o for o in obs if o[0] is not None]
    if not obs: return out
    for fk in sorted(obs[0][0]):
        P = {o[0][fk] for o in obs if o[1]}; N = {o[0][fk] for o in obs if not o[1]}
        if len(P) < 1 or len(N) < 1: continue
        if len({o[2] for o in obs if o[1]}) < feat_min or len({o[2] for o in obs if not o[1]}) < feat_min: continue
        if max(N) < min(P): out.append((fk, "ge", min(P), max(N)))
        elif max(P) < min(N): out.append((fk, "le", max(P), min(N)))
    return out

def feature_says_negative(seps, fc):
    if not seps or fc is None: return None
    hits = []
    for fk, d, pos_b, neg_b in seps:
        v = fc.get(fk)
        if v is None: return None
        if d == "ge":
            if v <= neg_b: hits.append("%s=%s ≤ %s(存在 / 有效果时最小 %s)" % (fk, v, neg_b, pos_b))
            else: return None
        else:
            if v >= neg_b: hits.append("%s=%s ≥ %s(存在 / 有效果时最大 %s)" % (fk, v, neg_b, pos_b))
            else: return None
    return hits or None

class Evidence:
    def __init__(self, ctx, cutoff=None, exclude=()):
        self.ctx = ctx; P = ctx.P; self.pf = ctx.page_field; exclude = set(exclude or ())
        self.by_sig = {}; self.by_id = collections.defaultdict(list); self.unit_of = {}
        self.post_fail = {}
        for d in jload(P("logs", "heldout_dropped.json"), []) or []:
            if isinstance(d, dict) and isinstance(d.get("task"), dict) and d.get("by") in ("probe_logic", "mutant_check") and d["task"].get("clean_steps"):
                self.post_fail[steps_sig(d["task"]["clean_steps"])] = d["by"]
        main_ids = {t["id"] for t in ctx.GH.main_tasks(ctx.L)}
        srcs = [P("tasks", "ledger.json"), P("tasks", "tier3_ledger.json"), P("logs", "heldout_dropped.json"), P("exploration", "heldout", "logic_controls.json")]
        srcs += sorted(glob.glob(P("tasks", "heldout_candidates.json*"))) + sorted(glob.glob(P("logs", "heldout", "*.json"))) + sorted(glob.glob(P("logs", "heldout_precheck", "*.json")))
        for sp in srcs:
            for t in self._iter_tasks(jload(sp, None)):
                st = t.get("clean_steps")
                if not isinstance(st, list) or not st: continue
                sg = steps_sig(st); self.by_sig.setdefault(sg, (st, t.get("step_pages")))
                if t.get("id"): self.by_id[t["id"]].append((st, t.get("step_pages")))
                if t.get("heldout_unit"): self.unit_of[sg] = t["heldout_unit"]
        self.files = []; skipped = collections.Counter()
        cands = [(d, f) for d in ("oracle_generation_probe", "oracle_generation") for f in sorted(glob.glob(P(d, "*.json")))]
        cands += [("logic_runs", f) for f in sorted(glob.glob(P("exploration", "heldout", "logic_probe", "runs", "*.json")))]
        seen_ids = set()
        for d, f in cands:
            fid = os.path.basename(f)[:-5]
            if d != "logic_runs":
                if fid in seen_ids: continue
            if fid in exclude: skipped["excluded"] += 1; continue
            o = jload(f, None)
            if not isinstance(o, dict) or not o.get("runs"): skipped["unreadable"] += 1; continue
            ts = o.get("ts") or os.path.getmtime(f)
            is_main = d != "logic_runs" and fid in main_ids
            if cutoff and not is_main and ts >= cutoff: skipped["after_cutoff"] += 1; continue
            sg = o.get("steps_sig"); rec = self.by_sig.get(sg) if sg else None
            if rec is None:
                for st, spg in self.by_id.get(fid, []):
                    if not sg or steps_sig(st) == sg: rec = (st, spg); break
            if rec is None: skipped["no_steps"] += 1; continue
            steps, spg = rec; runs = []
            for r in o["runs"]:
                S = r.get("states") or []
                errs = [e for e in (r.get("op_errors") or []) if isinstance(e, dict) and isinstance(e.get("i"), int)]
                e = min([x["i"] for x in errs]) if errs else None
                if e is None and len(S) != len(steps) + 1: continue
                if e is not None and len(S) <= e: continue
                runs.append({"S": [{k: shrink(v) for k, v in (s or {}).items()} if isinstance(s, dict) else {} for s in S],
                             "e": e, "err": next((str(x.get("err") or "") for x in errs if x["i"] == e), None) if e is not None else None})
            if not runs: skipped["no_usable_run"] += 1; continue
            if d != "logic_runs": seen_ids.add(fid)
            self.files.append({"id": fid, "src": d, "main": is_main, "ts": ts, "steps": steps, "runs": runs, "pages": self._pages(steps, runs, spg),
                               "sig": steps_sig(steps), "unit": self.unit_of.get(steps_sig(steps)), "driver": o.get("driver_sig"),
                               "all_err": runs[0]["e"] if all(R["e"] is not None and R["e"] == runs[0]["e"] for R in runs) else None})
        self.skipped = dict(skipped); self.cur_driver = self._cur_driver(); self._index()
        self._all_receipts = self._receipts(None, ())
        self.receipts = [r for r in self._all_receipts if r["task"] not in exclude and (not cutoff or r["ts"] < cutoff)]

    def subset(self, cutoff=None, exclude=()):
        import copy as _c
        ev = _c.copy(self); exclude = set(exclude or ())
        ev.files = [F for F in self.files if F["id"] not in exclude and (F["main"] or not cutoff or F["ts"] < cutoff)]
        ev.cur_driver = ev._cur_driver()
        ev.receipts = [r for r in self._all_receipts if r["task"] not in exclude and (not cutoff or r["ts"] < cutoff)]
        ev._index()
        return ev

    def _cur_driver(self):
        sigs = {F.get("driver") for F in self.files if F.get("driver")}
        dh = hashlib.sha256()
        for pat in str(self.ctx.tc.get("heldout_precheck_driver_files") or "guest/*.py,mech/*.py").split(","):
            for f in sorted(glob.glob(self.ctx.P(pat.strip()))): dh.update(open(f, "rb").read())
        cur = dh.hexdigest()[:16]
        if cur in sigs: return cur
        probes = [F for F in self.files if F["src"] == "oracle_generation_probe" and F.get("driver")]
        return max(probes, key=lambda F: F["ts"])["driver"] if probes else None

    def err_ok(self, F):
        return not F.get("driver") or self.cur_driver is None or F["driver"] == self.cur_driver

    @staticmethod
    def _iter_tasks(raw):
        if isinstance(raw, dict):
            if isinstance(raw.get("clean_steps"), list): yield raw
            for k in ("tasks", "dropped", "rejected", "candidates"):
                if isinstance(raw.get(k), list):
                    for x in Evidence._iter_tasks(raw[k]): yield x
            if isinstance(raw.get("task"), dict): yield raw["task"]
        elif isinstance(raw, list):
            for x in raw:
                if isinstance(x, dict):
                    if isinstance(x.get("clean_steps"), list): yield x
                    elif isinstance(x.get("task"), dict): yield x["task"]

    def _pages(self, steps, runs, spg):
        R = runs[0]["S"]; out = []; cur = None
        for i in range(len(steps)):
            pg = None
            if i + 1 < len(R) and (runs[0]["e"] is None or i < runs[0]["e"]): pg = R[i + 1].get(self.pf)
            if pg is None and i < len(R): pg = R[i].get(self.pf)
            if pg is None and isinstance(spg, list) and i < len(spg): pg = spg[i]
            cur = pg or cur; out.append(cur or "_app")
        return out

    def _index(self):
        ctx = self.ctx
        self.prefix = collections.defaultdict(list)       # h(steps[:k]) → [(fi, k)]
        self.occ = collections.defaultdict(list)
        self.ctxs = collections.defaultdict(list)
        for fi, F in enumerate(self.files):
            h = ""; steps = F["steps"]; pages = F["pages"]; start = 0
            self.prefix[h].append((fi, 0))
            for j, st in enumerate(steps):
                if j > 0 and pages[j] != pages[j - 1]: start = j
                self.occ[(pages[j], ident(st))].append((fi, j))
                self.ctxs[(pages[j], ctx_sig(ctx, steps, pages, start, j))].append((fi, j))
                h = _h(h, J(st)); self.prefix[h].append((fi, j + 1))

    def _receipts(self, cutoff, exclude):
        out = []
        for f in sorted(glob.glob(self.ctx.P("exploration", "heldout", "logic_probe", "*.json"))):
            o = jload(f, None)
            if not isinstance(o, dict) or not o.get("by_spec"): continue
            tid = o.get("task") or os.path.basename(f)[:-5]
            if tid in exclude: continue
            if cutoff and (o.get("ts") or os.path.getmtime(f)) >= cutoff: continue
            rec = self.by_sig.get(o.get("steps_sig"))
            if rec is None:
                rec = next(((st, spg) for st, spg in self.by_id.get(tid, []) if steps_sig(st) == o.get("steps_sig")), None)
            if rec is None: continue
            out.append({"task": tid, "steps": rec[0], "step_pages": rec[1], "by_spec": o["by_spec"], "ts": o.get("ts") or os.path.getmtime(f)})
        return out

    def valid_pre(self, F, r, j):
        R = F["runs"][r]
        if R["e"] is not None and R["e"] < j: return None
        return R["S"][j] if j < len(R["S"]) else None

    def valid_post(self, F, r, j):
        R = F["runs"][r]
        if R["e"] is not None and R["e"] <= j: return None
        return R["S"][j + 1] if j + 1 < len(R["S"]) else None

def ident(st):
    return HC.ctl_key(st)

def ctx_sig(ctx, steps, pages, start, j):
    return tuple(ident(s) for s in steps[start:j] if ctx.step_class(s) not in ("filler",))

FREE_KEYS = {"text", "items", "query", "q", "note", "delta", "value_text"}
LABEL = {"label", "name", "target", "menu", "item", "button", "tab", "control", "key", "keys", "option", "ctl", "field", "dialog", "path", "choice"}

def _rules():
    try:
        import rules
        return rules
    except Exception: return None

def skeleton(t, tc):
    rv = _rules()
    if rv is not None and hasattr(rv, "skeleton"): return rv.skeleton(t, tc)
    st = []
    for s in t.get("clean_steps") or []:
        a = s.get("args") or {}
        st.append((s.get("op"), tuple(sorted((k, str(v) if k in LABEL else "*") for k, v in a.items()))))
    if (tc or {}).get("heldout_enabled", True) is not False and t.get("heldout_unit"): return (tuple(t.get("step_pages") or []), tuple(st), str(t.get("heldout_unit")))
    return (tuple(t.get("step_pages") or []), tuple(st))

def value_key(t, tc):
    return _h(J(skeleton(t, tc)), J([[s.get("op"), s.get("args") or {}] for s in t.get("clean_steps") or []]))

def _controls_for():
    try:
        import probe_logic as PL
        return PL.controls_for
    except Exception: return None

class Checker:
    def __init__(self, ctx, ev, tc):
        self.ctx, self.ev, self.tc = ctx, ev, tc
        self.min_files = int(pcfg(tc, "heldout_precheck_min_files")); self.feat_min = int(pcfg(tc, "heldout_precheck_feature_min"))
        self.ground_min = float(pcfg(tc, "heldout_precheck_ground_min"))
        self.checks = set(pcfg(tc, "heldout_precheck_checks") or [])
        self.inputs = set(ctx.input_ops) | set(ctx.paste_ops)
        self.free = FREE_KEYS | {k for pg in (ctx.cat.get("pages") or {}).values() for o in (pg.get("ops") or {}).values() for k, ak in (o.get("args") or {}).items() if (ak or {}).get("kind") == "free"}
        self._key = {}; self._ground = {}; self._html = {}; self._pageobs = {}; self._noeff = {}
        self.min_points = int(HC.cfg(tc, "heldout_min_points")) if hasattr(HC, "cfg") else 1
        self.CF = _controls_for()
        self._hist = None

    def cur_input(self, steps, pages, j):
        pg = pages[j]
        for k in range(j - 1, -1, -1):
            if pages[k] != pg: continue
            if steps[k].get("op") in self.inputs:
                for key, v in (steps[k].get("args") or {}).items():
                    if isinstance(v, str) and key in self.free | {"text", "value"}: return None if "$CLIP" in v else v
                return None
        return None

    def present(self, S, key):
        return isinstance(S, dict) and key in S and S.get(key) is not None

    def occ_runs(self, page, st, match_args=True):
        want = J({k: v for k, v in (st.get("args") or {}).items() if k not in self.free}) if match_args else None
        out = []
        for fi, j in self.ev.occ.get((page, ident(st)), []):
            F = self.ev.files[fi]
            if want is not None and J({k: v for k, v in (F["steps"][j].get("args") or {}).items() if k not in self.free}) != want: continue
            for r in range(len(F["runs"])): out.append((F, fi, j, r))
        return out

    def presence_key(self, page, st):
        a = st.get("args") or {}; idv = next((a[k] for k in ID_ARGS if isinstance(a.get(k), str) and a.get(k)), None)
        if not idv: return None
        ck = (page, st.get("op"), idv)
        if ck in self._key: return self._key[ck]
        n = norm_id(idv); cnt = collections.Counter(); tot = 0; files = set()
        for F, fi, j, r in self.occ_runs(page, st, match_args=False):
            pre = self.ev.valid_pre(F, r, j); post = self.ev.valid_post(F, r, j)
            if pre is None or post is None: continue
            tot += 1; files.add(fi)
            for k in pre:
                if not k.startswith("_") and norm_id(KEY_PREFIX.sub("", k)) == n and self.present(pre, k): cnt[k] += 1
        key = None
        if tot and cnt:
            k, c = cnt.most_common(1)[0]
            if c >= 0.9 * tot and (len(files) >= self.min_files or KEY_PREFIX.match(k)): key = k
        self._key[ck] = key
        return key

    def html_single_line(self, page, idv):
        if (page, idv) in self._html: return self._html[(page, idv)]
        res = None; slug = re.sub(r"[^A-Za-z0-9_-]", "_", str(page))
        fs = glob.glob(self.ctx.P("exploration", "web", slug + "_*.html")) + glob.glob(self.ctx.P("exploration", "web", slug + ".html"))
        rx_in = re.compile(r"<input\b[^>]*\bid\s*=\s*[\"']%s[\"'][^>]*>" % re.escape(idv), re.I)
        rx_ta = re.compile(r"<(textarea|div|pre)\b[^>]*\bid\s*=\s*[\"']%s[\"']" % re.escape(idv), re.I)
        for f in fs[:6]:
            try: h = open(f, encoding="utf-8", errors="ignore").read()
            except Exception: continue
            if rx_ta.search(h): res = False; break
            m = rx_in.search(h)
            if m:
                ty = re.search(r"\btype\s*=\s*[\"']?([a-z]+)", m.group(0), re.I)
                if (ty.group(1).lower() if ty else "text") in ("text", "number", "search", "url", "email", "tel", "password"): res = True
        self._html[(page, idv)] = res
        return res

    def ground_roots(self, op, key):
        ck = (op, key)
        if ck in self._ground: return self._ground[ck]
        hit = 0; tot = 0; roots = collections.Counter(); files = set()
        for (pg, idn), lst in self.ev.occ.items():
            if idn.split(":")[0] != op and idn != op: continue
            for fi, j in lst:
                F = self.ev.files[fi]; st = F["steps"][j]
                if st.get("op") != op: continue
                v = (st.get("args") or {}).get(key)
                if not isinstance(v, str) or len(v.strip()) < 2 or "$CLIP" in v: continue
                pre = self.ev.valid_pre(F, 0, j); post = self.ev.valid_post(F, 0, j)
                if pre is None or post is None: continue
                tot += 1; files.add(fi); found = [rt for rt, x in pre.items() if not rt.startswith("_") and any(v in s for s in flat_strings(x))]
                if found: hit += 1; roots.update(found)
        res = None
        if tot >= 3 and len(files) >= 3 and hit >= self.ground_min * tot:
            res = sorted(roots)
        self._ground[ck] = res
        return res

    def prefix_hashes(self, steps):
        hs = [""]
        for st in steps: hs.append(_h(hs[-1], J(st)))
        return hs

    def shape(self, steps, pages, unit):
        return J([[pages[i] if i < len(pages) else None, s.get("op"), {k: ("*" if k in self.free else v) for k, v in (s.get("args") or {}).items()}]
                  for i, s in enumerate(steps)]) + "|" + str(unit or "")

    def shape_hist(self):
        if getattr(self, "_shist", None) is not None: return self._shist
        H = collections.defaultdict(list)
        for F in self.ev.files:
            if F["main"] or F["src"] != "oracle_generation_probe": continue
            if F["all_err"] is not None and not self.ev.err_ok(F): continue
            out = ("op_error", F["all_err"]) if F["all_err"] is not None else (("post_fail", self.ev.post_fail[F["sig"]]) if F["sig"] in self.ev.post_fail else ("not_failed", None))
            H[self.shape(F["steps"], F["pages"], F["unit"])].append((F["id"], out))
        self._shist = H
        return H

    def check_history(self, t, steps, pages):
        prior = [x for x in self.shape_hist().get(self.shape(steps, pages, t.get("heldout_unit")), []) if x[0] != t.get("id")]
        ids = {x[0] for x in prior}
        if len(ids) < int(pcfg(self.tc, "heldout_precheck_history_min")) or any(o[0] == "not_failed" for _, o in prior): return []
        errs = {o[1] for _, o in prior if o[0] == "op_error"}
        if len(errs) == 1 and all(o[0] == "op_error" for _, o in prior):
            e = errs.pop()
            return [("ctl:shape_history_error", e, {"step": steps[e] if e < len(steps) else None, "same_shape_failed": sorted(ids)[:6]})]
        return [("contrast:shape_history_failed", None, {"same_shape_failed": sorted(ids)[:6], "outcomes": dict(collections.Counter("%s:%s" % o for _, o in prior))})]

    def check_ctl(self, t, steps, pages, hs):
        out = []
        for i, st in enumerate(steps):
            pg = pages[i]
            oks = errs = 0; err_ex = None
            for fi, k in self.ev.prefix.get(hs[i + 1], []):
                F = self.ev.files[fi]
                for r, R in enumerate(F["runs"]):
                    if R["e"] == i:
                        if self.ev.err_ok(F): errs += 1; err_ex = err_ex or (F["id"], (R["err"] or "")[:160])
                    elif self.ev.valid_post(F, r, i) is not None: oks += 1
            if oks: continue
            if errs >= 2:
                out.append(("ctl:exact_prefix_error", i, {"step": st, "known": err_ex, "runs_failed": errs})); return out
            S_pred = []
            for fi, k in self.ev.prefix.get(hs[i], []):
                F = self.ev.files[fi]
                for r in range(len(F["runs"])):
                    s = self.ev.valid_pre(F, r, i)
                    if s is not None: S_pred.append((F["id"], s))
            a = st.get("args") or {}
            idv = next((a[k] for k in ID_ARGS if isinstance(a.get(k), str) and a.get(k)), None)
            if st.get("op") in self.inputs and idv:
                lit = next((v for k, v in a.items() if isinstance(v, str) and k not in ID_ARGS and "$CLIP" not in v), None)
                if lit and "\n" in lit.strip() and self.html_single_line(pg, idv):
                    out.append(("ctl:single_line_input", i, {"step": st, "html": "<input id=%s> 单行框" % idv})); return out
            key = self.presence_key(pg, st)
            if key:
                if S_pred:
                    if all(not self.present(s, key) for _, s in S_pred):
                        out.append(("ctl:control_absent_exact_state", i, {"step": st, "key": key, "states_from": sorted({f for f, _ in S_pred})[:5]})); return out
                    continue
                start = i
                while start > 0 and pages[start - 1] == pg: start -= 1
                sig = ctx_sig(self.ctx, steps, pages, start, i)
                by_file = collections.defaultdict(list)
                for fi, j in self.ev.ctxs.get((pg, sig), []):
                    F = self.ev.files[fi]
                    for r in range(len(F["runs"])):
                        s = self.ev.valid_pre(F, r, j)
                        if s is not None: by_file[F["id"]].append(self.present(s, key))
                if len(by_file) >= self.min_files and not any(any(v) for v in by_file.values()):
                    out.append(("ctl:control_absent_same_context", i, {"step": st, "key": key, "context": list(sig), "files": sorted(by_file)[:6]})); return out
                fc = features(self.cur_input(steps, pages, i))
                if fc is not None:
                    seps = separate(self.page_obs(pg, key), self.feat_min)
                    neg = feature_says_negative(seps, fc)
                    if neg: out.append(("ctl:control_absent_feature", i, {"step": st, "key": key, "rule": neg})); return out
            if self.ctx.step_class(st) != "input" and S_pred:
                for k, v in a.items():
                    if k not in TEXT_ARGS or not isinstance(v, str) or len(v.strip()) < 2 or "$CLIP" in v: continue
                    roots = self.ground_roots(st.get("op"), k)
                    if not roots: continue
                    if all(not any(v in s_ for rt in roots for s_ in flat_strings(s.get(rt))) for _, s in S_pred):
                        out.append(("ctl:target_absent_exact_state", i, {"step": st, "arg": k, "value": v, "roots": roots[:6], "states_from": sorted({f for f, _ in S_pred})[:5]})); return out
        return out

    def page_obs(self, page, key):
        ck = (page, key)
        if ck in self._pageobs: return self._pageobs[ck]
        obs = []
        for fi, F in enumerate(self.ev.files):
            steps, pages = F["steps"], F["pages"]
            for j in range(len(steps)):
                if pages[j] != page: continue
                fc = features(self.cur_input(steps, pages, j))
                if fc is None: continue
                for r in range(len(F["runs"])):
                    s = self.ev.valid_pre(F, r, j)
                    if s is not None: obs.append((fc, self.present(s, key), F["id"]))
        self._pageobs[ck] = obs
        return obs

    def checkpoint(self, t, k):
        best = None
        for tt in t.get("tests") or []:
            for x in tt.get("logic") or []:
                if x.get("kind") != "value" or x.get("src") == "logic_probe" or not isinstance(x.get("at"), int): continue
                if x["at"] > k and (best is None or x["at"] < best): best = x["at"]
        if best is None: return None, []
        paths = sorted({str(x.get("path")) for tt in t.get("tests") or [] for x in tt.get("logic") or []
                        if x.get("kind") == "value" and x.get("at") == best and x.get("src") != "logic_probe" and x.get("path")})
        return best, paths

    def is_processing(self, st):
        op = st.get("op")
        return self.ctx.step_class(st) == "func" and op not in self.ctx.setting_ops and op not in self.ctx.passive_ops

    def noeff(self, t, steps, pages, hs, k):
        ck = (t.get("id"), k)
        if ck in self._noeff: return self._noeff[ck]
        res = self._noeff_(t, steps, pages, hs, k); self._noeff[ck] = res
        return res

    def _noeff_(self, t, steps, pages, hs, k):
        st = steps[k]; pg = pages[k]
        if self.ctx.step_class(st) in ("input", "nav", "life", "filler"): return None
        at, A = self.checkpoint(t, k)
        if not at or not A: return None
        fol = [j for j in range(k + 1, min(at, len(steps))) if self.is_processing(steps[j])]
        if fol: return None
        S_pred = [s for fi, _ in self.ev.prefix.get(hs[k], []) for r in range(len(self.ev.files[fi]["runs"])) for s in [self.ev.valid_pre(self.ev.files[fi], r, k)] if s is not None]
        if S_pred: cflag = any(not empty(getp(s, a)) for s in S_pred for a in A)
        else:
            j0 = k
            while j0 > 0 and pages[j0 - 1] == pg: j0 -= 1
            cflag = any(self.is_processing(steps[j]) for j in range(j0, k))
        proc = self.is_processing(st)
        cdirty = self.dirty(steps, pages, k) if proc else None
        obs = []; files_all = set()
        for F, fi, j, r in self.occ_runs(pg, st):
            pre = self.ev.valid_pre(F, r, j); post = self.ev.valid_post(F, r, j)
            if pre is None or post is None: continue
            if proc and self.dirty(F["steps"], F["pages"], j) != cdirty: continue
            flag = any(not empty(getp(pre, a)) for a in A)
            ch = any(J(getp(pre, a)) != J(getp(post, a)) for a in A)
            files_all.add(F["id"])
            if flag == cflag: obs.append((features(self.cur_input(F["steps"], F["pages"], j)), ch, F["id"]))
        files = {o[2] for o in obs}
        if len(files) >= self.min_files and not any(o[1] for o in obs):
            return ("effect:no_effect", {"step": st, "asserted": A, "pre_nonempty": cflag, "known_occurrences": len(obs), "files": sorted(files)[:6]})
        if obs and any(o[1] for o in obs) and not all(o[1] for o in obs):
            neg = feature_says_negative(separate(obs, self.feat_min), features(self.cur_input(steps, pages, k)))
            if neg: return ("effect:no_effect_feature", {"step": st, "asserted": A, "rule": neg, "known_occurrences": len(obs)})
        if st.get("op") in self.ctx.setting_ops and cflag and not files:
            pl = self.page_live(pg)
            if pl is False: return ("effect:page_not_live", {"step": st, "asserted": A, "page": pg, "page_settings": self._pl_ev.get(pg)})
        return None

    def dirty(self, steps, pages, k):
        pg = pages[k]
        for j in range(k - 1, -1, -1):
            if pages[j] != pg: return True
            if self.is_processing(steps[j]): return False
            if steps[j].get("op") in self.ctx.setting_ops or steps[j].get("op") in self.inputs: return True
        return True

    def page_live(self, pg):
        if not hasattr(self, "_pl"): self._pl = {}; self._pl_ev = {}
        if pg in self._pl: return self._pl[pg]
        pc = (self.ctx.cat.get("pages") or {}).get(pg) or {}
        subst = set(self.ctx.pol.subst_cfg) or {f.split("/")[0] for fs in (pc.get("result_fields") or {}).values() for f in fs} | ({pc["out_field"]} if pc.get("out_field") else set())
        n = 0; ids = set(); files = set(); changed = False
        for (p, idn), lst in self.ev.occ.items():
            if p != pg: continue
            for fi, j in lst:
                F = self.ev.files[fi]; st = F["steps"][j]
                if st.get("op") not in self.ctx.setting_ops: continue
                for r in range(len(F["runs"])):
                    pre = self.ev.valid_pre(F, r, j); post = self.ev.valid_post(F, r, j)
                    if pre is None or post is None: continue
                    roots = sorted(subst)
                    if not any(not empty(pre.get(x)) for x in roots): continue
                    n += 1; ids.add(idn); files.add(F["id"])
                    if any(J(pre.get(x)) != J(post.get(x)) for x in roots): changed = True
        res = True if changed else (False if (n >= 5 and len(ids) >= 3 and len(files) >= self.min_files) else None)
        self._pl[pg] = res; self._pl_ev[pg] = {"n": n, "controls": len(ids), "files": len(files)}
        return res

    def tested_steps(self, t, steps):
        idx = set()
        for sp in t.get("logic_spec") or []:
            if not isinstance(sp, dict): continue
            if sp.get("heldout_role") == "single_input": continue
            for key in ("steps", "drop"):
                idx |= {i for i in sp.get(key) or [] if isinstance(i, int)}
            for key in ("step", "target"):
                if isinstance(sp.get(key), int) and not (sp.get("point") == "F" and key == "step"): idx.add(sp[key])
            for b in sp.get("blocks") or []:
                if isinstance(b, (list, tuple)) and len(b) == 2: idx |= set(range(b[0], b[1] + 1))
        unit = t.get("heldout_unit")
        if unit and "/" in str(unit):
            cell = str(unit).split("/", 1)[1]
            idx |= {i for i, s in enumerate(steps) if cell in HC.step_cells(s)}
        return sorted(i for i in idx if 0 <= i < len(steps))

    def check_effect(self, t, steps, pages, hs):
        kinds = pcfg(self.tc, "heldout_precheck_effect_kinds")
        if kinds is not None and t.get("heldout_kind") not in kinds: return []
        for k in self.tested_steps(t, steps):
            r = self.noeff(t, steps, pages, hs, k)
            if r: return [(r[0], k, r[1])]
        return []

    def enter_of(self, t, e):
        pg = (t.get("step_pages") or [None] * len(t["clean_steps"]))[e]
        ent = (((self.ctx.cat.get("pages") or {}).get(pg) or {}).get("enter")) if pg else None
        if ent is not None: return ent
        lead = []
        for s in t["clean_steps"]:
            if s.get("op") in self.ctx.nav: lead.append(s)
            else: break
        return lead

    def ctl_key(self, steps, pages, kind, orig_idx):
        kept = {o for o in orig_idx if o is not None}
        rem = [i for i in range(len(steps)) if i not in kept]
        if not rem or kind.startswith("F_alt"): return None
        last = max(rem)
        fol = any(pages[j] == pages[last] and self.is_processing(steps[j]) for j in range(last + 1, len(steps)) if j in kept)
        return (re.sub(r"_\d+$", "", kind), tuple((pages[i], ident(steps[i])) for i in rem), fol)

    def history(self):
        if self._hist is not None: return self._hist
        H = collections.defaultdict(list)
        if self.CF is None: self._hist = H; return H
        for rc in self.ev.receipts:
            steps = rc["steps"]; t = {"clean_steps": steps, "step_pages": rc["step_pages"] or [None] * len(steps)}
            pages = rc["step_pages"] or [None] * len(steps)
            for si, v in (rc["by_spec"] or {}).items():
                try: si = int(si)
                except Exception: continue
                if not isinstance(v, dict) or "effective" not in v: continue
                spec = self._spec_lookup(rc["task"], steps, si)
                if spec is None: continue
                try: ctls = self.CF(t, spec, self.enter_of)
                except Exception: continue
                if len(ctls) != 1: continue
                kind, lst = ctls[0]; key = self.ctl_key(steps, pages, kind, [o for o, _ in lst])
                if key: H[key].append((rc["task"], bool(v["effective"])))
        self._hist = H
        return H

    def _spec_lookup(self, tid, steps, si):
        sg = steps_sig(steps)
        for st, spg in self.ev.by_id.get(tid, []):
            if steps_sig(st) == sg:
                for t in self._task_versions(tid):
                    if steps_sig(t.get("clean_steps") or []) == sg:
                        sp = t.get("logic_spec") or []
                        if 0 <= si < len(sp): return sp[si]
        return None

    def _task_versions(self, tid):
        if not hasattr(self, "_tv"):
            self._tv = collections.defaultdict(list); P = self.ctx.P
            srcs = [P("tasks", "ledger.json"), P("logs", "heldout_dropped.json")] + sorted(glob.glob(P("tasks", "heldout_candidates.json*"))) + sorted(glob.glob(P("logs", "heldout", "*.json")))
            for sp in srcs:
                for t in Evidence._iter_tasks(jload(sp, None)):
                    if t.get("id") and t.get("logic_spec"): self._tv[t["id"]].append(t)
        return self._tv.get(tid, [])

    def check_contrast(self, t, steps, pages, hs):
        if self.CF is None: return []
        decl = set(t.get("logic_points_declared") or t.get("logic_points") or [])
        specs = [sp for sp in t.get("logic_spec") or [] if isinstance(sp, dict) and sp.get("point") in decl]
        if not specs: return []
        alive = 0; ev_ = []
        for si, sp in enumerate(specs):
            try: ctls = self.CF(t, sp, self.enter_of)
            except Exception: alive += 1; continue
            if not ctls: alive += 1; continue
            same_all = True; why = []
            for kind, lst in ctls:
                csteps = [s for _, s in lst]; oidx = [o for o, _ in lst]
                if J(csteps) == J(steps): why.append("%s:与原趟逐字相同" % kind); continue
                kept = {o for o in oidx if o is not None}; rem = [i for i in range(len(steps)) if i not in kept]
                swapped = [o for o in oidx if o is not None] != sorted(o for o in oidx if o is not None)
                if kind.startswith(("A_", "C_", "F_no")) and rem and not swapped:
                    ne = [self.noeff(t, steps, pages, hs, i) for i in rem]
                    if all(ne):
                        why.append("%s:去掉的步 %s 都确定不改变断言字段(%s)" % (kind, rem, ",".join(sorted({x[0] for x in ne})))); continue
                    key = self.ctl_key(steps, pages, kind, oidx); hist = self.history().get(key) if key else None
                    if hist and len({x[0] for x in hist}) >= self.min_files and not any(x[1] for x in hist):
                        why.append("%s:同形对照历史 %d 条全不成立(%s)" % (kind, len(hist), ",".join(sorted({x[0] for x in hist})[:4]))); continue
                if kind.startswith("B_") and swapped and sp.get("blocks"):
                    blocks = [list(range(b[0], b[1] + 1)) for b in sp["blocks"]]
                    if any(all(self.noeff(t, steps, pages, hs, i) and self.noeff(t, steps, pages, hs, i)[0] in ("effect:no_effect_feature",) for i in b) for b in blocks):
                        why.append("%s:有一段在任何位置都确定无效果" % kind); continue
                same_all = False; break
            if same_all: ev_.append({"spec": si, "point": sp.get("point"), "role": sp.get("heldout_role"), "why": why})
            else: alive += 1
        if alive < max(1, self.min_points):
            return [("contrast:all_controls_same", None, {"alive": alive, "min_points": self.min_points, "specs": ev_})]
        return []

    def check(self, t):
        steps = t.get("clean_steps") or []; pages = list(t.get("step_pages") or [])
        pages += [pages[-1] if pages else "_app"] * (len(steps) - len(pages))
        hs = self.prefix_hashes(steps); res = []
        if "ctl" in self.checks: res += self.check_ctl(t, steps, pages, hs)
        if not res and "history" in self.checks: res += self.check_history(t, steps, pages)
        if not res and "effect" in self.checks: res += self.check_effect(t, steps, pages, hs)
        if not res and "contrast" in self.checks: res += self.check_contrast(t, steps, pages, hs)
        return res

D2_KEEP = ("A:expected-string", "B:spec-wording", "C:field-name")

def _str_leaves(v, out):
    if isinstance(v, str): out.add(v)
    elif isinstance(v, list):
        for x in v: _str_leaves(x, out)
    elif isinstance(v, dict) and not ("__h" in v and "__n" in v):
        for x in v.values(): _str_leaves(x, out)

def d2_static_strings(ev, page, root, min_files=2, min_share=0.9):
    idx = ev.__dict__.setdefault("_d2_idx", {})
    if (page, root) not in idx:
        c = collections.defaultdict(set); hits = collections.Counter(); nstate = 0
        for F in ev.files:
            pgs = F.get("pages") or []
            for R in F["runs"][:1]:
                for k, S in enumerate(R["S"]):
                    pg = pgs[k - 1] if 0 < k <= len(pgs) else (S.get(ev.pf) if isinstance(S, dict) else None)
                    if pg != page or not isinstance(S, dict): continue
                    v = getp(S, root)
                    if v is None or isinstance(v, dict): continue
                    leaves = {v} if isinstance(v, str) else ({x for x in v if isinstance(x, str)} if isinstance(v, list) else set())
                    if not leaves: continue
                    nstate += 1
                    for x in leaves:
                        if len(x.strip()) >= 6: c[x].add(F["id"]); hits[x] += 1
        idx[(page, root)] = {x for x, fs in c.items() if len(fs) >= min_files and nstate and hits[x] >= min_share * nstate}
    return idx[(page, root)]

def d2_offline(app, ev, t, tc):
    import argparse as _ap, contextlib as _cl, copy as _cp, io as _io
    import audit_contract_leak as ACL
    sh = _cp.deepcopy(t); pages = list(t.get("step_pages") or []); extra = []
    for tt in t.get("tests") or []:
        for x in (tt.get("gate") or []) + (tt.get("logic") or []):
            root = str(x.get("path", "")); top = root.split("/")[0]
            if not root or top == ev.pf: continue
            at = x.get("at"); pg = pages[at - 1] if isinstance(at, int) and 0 < at <= len(pages) else (pages[-1] if pages else None)
            for y in sorted(d2_static_strings(ev, pg, root)): extra.append({"kind": "value", "path": root, "op": "eq", "value": y, "at": at})
    keep_paths = [{"kind": "value", "path": x.get("path"), "op": "not_null", "value": "$GT", "at": x.get("at")} for tt in t.get("tests") or [] for x in (tt.get("logic") or [])]
    sh["tests"] = [{"id": "%s__d2probe" % t.get("id"), "gate": [], "logic": keep_paths + extra}]
    ns = _ap.Namespace(vocab=(tc or {}).get("heldout_d2_vocab") or "", extra_text=None, include_full=False); buf = _io.StringIO()
    with _cl.redirect_stdout(buf):
        try: ACL.audit_objectives(app, ns, [sh])
        except SystemExit: pass
    out = []
    for line in buf.getvalue().splitlines():
        m = re.search(r"\('([A-C]:[\w-]+)', '([^']+)', '[^']+', ('[^']*'|\"[^\"]*\")", line)
        if m and m.group(1) in D2_KEEP: out.append((m.group(1), m.group(3).strip("'\"")))
    return out

VAL_KEYS = ("value", "text", "items", "option", "unit", "query", "checked", "on")
ID_KEYS = ("field", "id", "name")

def _numv(v):
    if isinstance(v, bool) or v is None: return None
    if isinstance(v, (int, float)): return float(v)
    if not isinstance(v, str): return None
    t = re.sub(r"[,\s$€£¥%]", "", v.strip())
    if not re.fullmatch(r"[-+]?\d+(\.\d+)?", t or ""): return None
    try: return float(t)
    except ValueError: return None

def _own_ctl(name, st):
    r = re.sub(r"[^a-z0-9]", "", str(name).lower()); r2 = re.sub(r"^(ctl|ctrl|field|input|fld|opt|val)", "", r)
    for k in ID_KEYS:
        t = re.sub(r"[^a-z0-9]", "", str((st.get("args") or {}).get(k) or "").lower())
        if len(t) >= 3 and (t == r or t == r2 or (len(t) >= 4 and t in r and len(r) - len(t) <= 4)): return True
    return False

def _inputs_before(steps, pages, at, pg):
    return [st for j, st in enumerate(steps[:max(0, at)]) if (pages[j] if j < len(pages) else None) == pg and any(k in (st.get("args") or {}) for k in VAL_KEYS)]

def _lits(st):
    out = []
    for k in VAL_KEYS:
        v = (st.get("args") or {}).get(k)
        if isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip(): out.append(v)
    return out

def static_value(ev, page, path, min_groups=2, min_files=3):
    idx = ev.__dict__.setdefault("_static_idx", {})
    if (page, path) in idx: return idx[(page, path)]
    vals = collections.defaultdict(set); files = set()
    for F in ev.files:
        pgs = F.get("pages") or []; R = F["runs"][0]["S"]; steps = F["steps"]
        for k in range(1, len(R)):
            if (pgs[k - 1] if k - 1 < len(pgs) else None) != page or not isinstance(R[k], dict): continue
            v = getp(R[k], path)
            if v is None or (isinstance(v, dict) and "__h" in v): continue
            key = J([_lits(st) for st in _inputs_before(steps, pgs, k, page)])
            if key == "[]": continue
            vals[key].add(J(v)); files.add(F["id"])
    allv = set().union(*vals.values()) if vals else set()
    out = next(iter(allv)) if len(vals) >= min_groups and len(files) >= min_files and len(allv) == 1 else None
    idx[(page, path)] = out
    return out

def demo_field_kind(ev, page, path):
    idx = ev.__dict__.setdefault("_demo_kind", None)
    if idx is None:
        idx = {}; ctx = ev.ctx
        try: D = ctx.demo()
        except Exception: D = {"occ": {}}
        for pg, recs in (D.get("occ") or {}).items():
            for r in recs:
                for f in r.get("subst") or []: idx[(pg, f)] = "subst"
                for f, why in (r.get("excl") or {}).items():
                    if why in ("echo", "direct_set", "meta") and idx.get((pg, f)) != "subst": idx[(pg, f)] = "echo"
        ev._demo_kind = idx
    return idx.get((page, path))

def weak_asserts(ev, t, tc):
    steps = t.get("clean_steps") or []; pages = list(t.get("step_pages") or [])
    pf = ev.pf; shell = set((tc or {}).get("shell_paths") or []) | {pf, "page"}
    subst = set((tc or {}).get("heldout_substantive_fields") or []); fc = (tc or {}).get("field_class") or {}
    out = []; n = 0
    for tt in t.get("tests") or []:
        for x in tt.get("logic") or []:
            path = str(x.get("path") or ""); root = path.split("/")[0]; leaf = path.split("/")[-1]
            if not path or root in shell or root.startswith("_"): continue
            n += 1
            if path in subst or root in subst or fc.get(path) == "logic" or fc.get(root) == "logic": return []
            try:
                import aux_mislabel as _AM
                if _AM.empty_eq_ok(x, t, None) is True: return []
            except Exception: pass
            at = x.get("at"); at = at if isinstance(at, int) else len(steps)
            pg = pages[at - 1] if 0 < at <= len(pages) else (pages[-1] if pages else None)
            ins = _inputs_before(steps, pages, at, pg)
            dk = demo_field_kind(ev, pg, path)
            if dk == "subst": return []
            if any(_own_ctl(leaf, st) or _own_ctl(root, st) for st in ins): out.append((path, "echo:own_control")); continue
            v = x.get("value"); nv = _numv(v)
            if v not in (None, "", "$GT") and any((nv is not None and _numv(l) == nv) or (isinstance(v, str) and isinstance(l, str) and v.strip() == l.strip()) for st in ins for l in _lits(st)):
                out.append((path, "echo:input_literal")); continue
            sv = static_value(ev, pg, path)
            if sv is not None: out.append((path, "static:%s" % sv[:40])); continue
            return []
    return out if n and len(out) == n else []

def run_precheck(ctx, C, ev, ledger=None, log=print):
    tc = ctx.tc; chk = Checker(ctx, ev, tc); L = ctx.L if ledger is None else ledger
    rv = _rules(); cap = int(rv.cfg(tc, "heldout_skeleton_cap")) if rv is not None and hasattr(rv, "cfg") else None
    exist = [t for t in L if t.get("heldout_scope") and not t.get("inj_of")]
    ex_val = {value_key(t, tc): t["id"] for t in exist}
    sk_id = (lambda t: rv.skeleton_id(t, tc)) if rv is not None and hasattr(rv, "skeleton_id") else (lambda t: _h(J(skeleton(t, tc)))[:10])
    ex_sk = collections.Counter(sk_id(t) for t in exist)
    out = []; batch_val = {}
    for t in C:
        if t.get("inj_of") or not t.get("clean_steps"): out.append((t, "pass", [], [{"skip": "inj_or_empty"}])); continue
        try: res = chk.check(t)
        except Exception as e:
            res = []; log("  precheck %s: 异常 %r(放行)" % (t.get("id"), e))
        if not res and tc.get("heldout_mode_check", True) is not False:
            try:
                import mode_fields as _MF
                mv = _MF.task_violations(getattr(ctx, "app", None) or ".", t, tc)
                if mv: res = [("ctl:input_absent_in_mode", x[0], {"page": x[1], "field": x[2], "mode_field": x[3], "mode": x[4], "field_seen_in": x[5][:4]}) for x in mv[:3]]
            except Exception as e:
                log("  precheck %s: mode_fields 异常 %r(放行)" % (t.get("id"), e))
        if not res and tc.get("heldout_precheck_weak_assert", True) is not False:
            try:
                wa = weak_asserts(ev, t, tc)
                if wa: res = [("ctl:assert_weak_only", None, {"asserts": ["%s(%s)" % x for x in wa[:6]]})]
            except Exception as e:
                log("  precheck %s: 弱断言检查异常 %r(放行)" % (t.get("id"), e))
        if not res and tc.get("heldout_precheck_d2", True) is not False:
            try:
                dv = d2_offline(getattr(ctx, "app", None) or ".", ev, t, tc)
                if dv: res = [("d2:leak_offline", None, {"kind": k, "hit": w}) for k, w in dv[:3]]
            except Exception as e:
                log("  precheck %s: 泄题预检异常 %r(放行)" % (t.get("id"), e))
        if not res and "dup" in chk.checks:
            vk = value_key(t, tc)
            if vk in ex_val and ex_val[vk] != t.get("id") and ex_val[vk] != t.get("fix_of"): res = [("dup:existing", None, {"same_as": ex_val[vk]})]
            elif vk in batch_val: res = [("dup:batch", None, {"same_as": batch_val[vk]})]
            elif cap is not None and ex_sk[sk_id(t)] - (1 if t.get("id") in {x["id"] for x in exist if sk_id(x) == sk_id(t)} else 0) >= cap:
                res = [("dup:skeleton_full", None, {"skeleton": sk_id(t), "existing": ex_sk[sk_id(t)], "cap": cap})]
            else: batch_val[vk] = t["id"]
        out.append((t, "reject" if res else "pass", [r[0] for r in res], [dict(r[2], step_index=r[1]) for r in res]))
    return out

def cmd_precheck(app, a):
    import heldout_gen as HGEN
    P = lambda *x: os.path.join(app, *x)
    tc = jload(P("tier_config.json"), {}) or {}
    if tc.get("heldout_enabled", True) is False:
        print("gen_heldout precheck: tier_config.heldout_enabled=false; precheck 子命令跳过(不写任何文件)"); sys.exit(2)
    if tc.get("heldout_precheck", True) is False:
        print("gen_heldout precheck: tier_config.heldout_precheck=false → skip(候选原样保留,不写任何文件)"); return 0
    ctx = HGEN.Ctx(app)
    lf = getattr(a, "ledger_from", None) or "tasks/heldout_candidates.json"
    raw = jload(P(lf), None)
    if raw is None: print("gen_heldout precheck: 读不到 %s" % lf); sys.exit(2)
    C = tasks_of(raw); t0 = time.time()
    cutoff = getattr(a, "evidence_cutoff", None) or None
    ev = Evidence(ctx, cutoff=cutoff, exclude={t.get("id") for t in C})
    res = run_precheck(ctx, C, ev)
    ts = time.strftime("%Y%m%d%H%M%S"); run_id = "precheck_" + ts; mode = getattr(a, "precheck_mode", None) or "drop"
    rej = [(t, rs, ev_) for t, v, rs, ev_ in res if v == "reject"]
    summ = collections.Counter(r.split(":")[0] for _, rs, _ in rej for r in rs[:1]); summ2 = collections.Counter(rs[0] for _, rs, _ in rej)
    print("gen_heldout precheck: candidates=%d pass=%d reject=%d %s(证据文件 %d,跳过 %s;%.0fs)" % (len(C), len(C) - len(rej), len(rej), dict(summ2), len(ev.files), ev.skipped, time.time() - t0))
    if getattr(a, "dry", False): print("  --dry:不写文件"); return 0
    os.makedirs(P("logs", "heldout_precheck"), exist_ok=True)
    with open(P("logs", "heldout_precheck.jsonl"), "a", encoding="utf-8") as f:
        for t, v, rs, ev_ in res:
            f.write(json.dumps({"ts": ts, "run": run_id, "id": t.get("id"), "verdict": v, "reasons": rs, "evidence": ev_, "kind": t.get("heldout_kind"),
                                "unit": t.get("heldout_unit"), "mode": mode, "evidence_files": len(ev.files), "cutoff": cutoff}, ensure_ascii=False, default=str) + "\n")
    if not rej: print("  无拒收;候选文件不变"); return 0
    json.dump(raw, open(P("logs", "heldout_precheck", "candidates_before_%s.json" % ts), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump([{"task": t, "reasons": rs, "evidence": ev_, "by": "heldout_precheck", "status": "not_run:offline_precheck"} for t, rs, ev_ in rej],
              open(P("logs", "heldout_precheck", "rejected_%s.json" % ts), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    rid = {id(t) for t, _, _ in rej}
    if mode == "mark":
        for t, v, rs, ev_ in res: t["heldout_precheck"] = {"verdict": v, "reasons": rs, "run": run_id}
        keep = C
    else: keep = [t for t in C if id(t) not in rid]
    out = dict(raw, tasks=keep) if isinstance(raw, dict) else keep
    json.dump(out, open(P(lf), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("  applied(mode=%s)→ %s:%d → %d;拒收明细 logs/heldout_precheck/rejected_%s.json,原件 logs/heldout_precheck/candidates_before_%s.json" % (mode, lf, len(C), len(keep), ts, ts))
    return 0
