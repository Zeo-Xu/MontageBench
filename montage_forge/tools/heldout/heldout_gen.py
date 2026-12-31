#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, copy, glob, hashlib, json, math, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heldout_common as HC
import units as UK

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)

GEN_DEFAULTS = {
    "heldout_tested_min": 0.85, "heldout_used_min": 1.0, "heldout_min_tasks": 30, "heldout_untestable_max": 0.15,
    "heldout_merge_min_pages": 3, "heldout_merge_sample": 3, "heldout_per_unit": 2, "heldout_max_attempts": 3,
    "heldout_max_rounds": 4, "heldout_min_valid": 1, "heldout_robust": False, "heldout_per_opp": 1, "heldout_max_per_type": 40,
    "heldout_input_ops": ["type_text", "set_field", "editor_set", "append_text", "paste_text", "type_keys", "modal_input", "setting_text"],
    "heldout_setting_ops": ["select", "check", "radio", "toggle", "set_mode", "setting_toggle", "setting_select", "option", "switch", "base_combo", "checkbox"],
    "heldout_toggle_ops": ["check", "toggle", "setting_toggle", "fav", "theme_toggle", "switch", "checkbox", "toggle_task", "fold"],
    "heldout_passive_ops": ["copy", "download", "fav", "clear", "select_all", "clear_output", "theme_toggle", "load_saved", "scroll", "hover", "wait", "sleep", "cursor"],
    "heldout_nonsubst_classes": ["presentation", "aux", "shell", "volatile", "nonvisible"],
    "heldout_reset_ops": ["sample", "clear", "load_saved", "new", "clear_output"],
    "heldout_robust_kinds": ["invalid", "empty", "overlong", "special"],
    "heldout_shell_fields": None, "heldout_echo_fields": [], "heldout_substantive_fields": [], "heldout_error_fields": None,
}
GEN_CMDS = ("gaps", "single", "opportunities", "robust", "split-struct")

def cfg3(tc, k): return (tc or {}).get(k, GEN_DEFAULTS.get(k))
def enabled(tc): return (tc or {}).get("heldout_enabled", True) is not False

def _gh():
    import gen_heldout as GH
    return GH

def _rules():
    try:
        import rules
        return rules
    except Exception: return None

def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d

def tasks_of(raw): return (raw.get("tasks") if isinstance(raw, dict) else raw) or []

class Policy:
    def __init__(self, tc):
        self.tc = tc or {}
        sf = cfg3(tc, "heldout_shell_fields")
        self.shell = set(sf if sf is not None else (tc.get("shell_paths") or ["page"]))
        self.shell.add(tc.get("page_field") or "page")
        self.volatile = set(tc.get("volatile_fields") or []) | set(tc.get("probe_ignore_fields") or []) | set(tc.get("heldout_exclude_fields") or [])
        self.nonvis = set(tc.get("nonvisible_fields") or [])
        self.fc = tc.get("field_class") or {}
        self.nonsubst = set(cfg3(tc, "heldout_nonsubst_classes") or [])
        self.echo_cfg = set(cfg3(tc, "heldout_echo_fields") or []); self.subst_cfg = set(cfg3(tc, "heldout_substantive_fields") or [])
        self.rules = _rules()
    def cls(self, root, path, slug=None, state=None):
        if root.startswith("_"): return "meta"
        if path in self.subst_cfg or root in self.subst_cfg: return "ok"
        if root in self.shell: return "shell"
        if root in self.volatile: return "volatile"
        if root in self.nonvis: return "nonvisible"
        if root in self.echo_cfg or path in self.echo_cfg: return "echo"
        c = self.fc.get(path) or self.fc.get(root)
        if c in self.nonsubst: return "aux" if c in ("presentation", "aux") else c
        if self.rules is not None:
            try:
                ok, why = self.rules.assertable(self.tc, root, slug, state)
                if not ok: return "unassertable:%s" % why
            except Exception: pass
        return "ok"
    def is_logic(self, root, path=None): return (self.fc.get(path) if path else None) == "logic" or self.fc.get(root) == "logic" or root in self.subst_cfg

def _getp(state, keys):
    cur = state
    for k in keys:
        if isinstance(cur, dict): cur = cur.get(k)
        elif isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        else: return None
    return cur

def changed_fields(S0, S1, big_min=8):
    out = []
    for k in sorted(set(S0) | set(S1)):
        a, b = S0.get(k), S1.get(k)
        if J(a) == J(b): continue
        if isinstance(b, dict) and len(b) >= big_min:
            a_ = a if isinstance(a, dict) else {}
            for sub in sorted(set(b) | set(a_)):
                if J(a_.get(sub)) != J(b.get(sub)): out.append(("%s/%s" % (k, sub), (k, sub), a_.get(sub), b.get(sub)))
        else: out.append((k, (k,), a, b))
    return out

def _norm(s): return re.sub(r"\s+", " ", str(s)).strip().lower()

def _flat(v):
    if isinstance(v, str): return v
    if isinstance(v, list) and all(isinstance(x, (str, int, float)) or x is None for x in v): return "\n".join("" if x is None else str(x) for x in v)
    return None

def is_echo(after, literals):
    fv = _flat(after)
    if fv is None or not fv.strip(): return False
    nf = _norm(fv); rest = nf
    for lit in sorted([l for l in literals if isinstance(l, str) and len(l.strip()) >= 2], key=len, reverse=True):
        rest = rest.replace(_norm(lit), " ")
    if rest != nf and len(re.sub(r"[\W_]+", "", rest)) <= 4: return True
    for lit in literals:
        if not isinstance(lit, str) or len(lit.strip()) < 2: continue
        nl = _norm(lit)
        if nf == nl: return True
        if nl and nl in nf and len(nf) <= len(nl) + 4: return True
        if nf in [_norm(x) for x in lit.split("\n") if x.strip()]: return True
    return False

def _num(v):
    if isinstance(v, bool) or v is None: return None
    if isinstance(v, (int, float)): return float(v)
    if not isinstance(v, str): return None
    t = re.sub(r"[,\s$€£¥%]", "", v.strip())
    if not re.fullmatch(r"[-+]?\d+(\.\d+)?", t or ""): return None
    try: return float(t)
    except ValueError: return None

def is_meta(after, literals):
    if not isinstance(after, (int, float)) or isinstance(after, bool): return False
    for lit in literals:
        if not isinstance(lit, str): continue
        if after in (len(lit), lit.count("\n") + 1, len(lit.split()), len(lit.encode("utf-8"))): return True
    return False

def ctl_ident(st, tc=None):
    return HC.ctl_key(st)

def own_ctl_field(root, st):
    r = re.sub(r"[^a-z0-9]", "", root.lower()); r2 = re.sub(r"^(ctl|ctrl|field|input)", "", r)
    for k, v in (st.get("args") or {}).items():
        if k in ("text", "value", "items", "query", "q", "note"): continue
        for tok in re.split(r"[|/>:]", str(v)):
            t = re.sub(r"[^a-z0-9]", "", tok.lower())
            if len(t) >= 4 and (t in r or (len(r2) >= 6 and r2 in t)): return True
    return False

def str_args(st):
    for k, v in (st.get("args") or {}).items():
        if isinstance(v, str) and v and v != "$CLIP": yield k, v
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str) and x: yield k, x

class Ctx:
    def __init__(self, app):
        GH = _gh(); self.GH = GH
        self.app = os.path.abspath(app); self.P = lambda *x: os.path.join(self.app, *x)
        self.P_, self.tc, self.L = GH.load(self.app)
        if hasattr(HC, "set_rules"): HC.set_rules(self.tc)
        self.cat = jload(self.P("exploration", "heldout", "catalog.json"), None)
        if not self.cat: print("heldout_gen: 缺 exploration/heldout/catalog.json,先跑 gen_heldout catalog"); sys.exit(2)
        self.scope = HC.heldout_scope(self.app, self.tc)
        if self.scope is not None: self.cat = HC.scope_catalog(self.cat, self.scope, self.tc)
        self.pol = Policy(self.tc); tc = self.tc
        self.page_field = tc.get("page_field") or "page"
        self.nav = HC.nav_set(tc) | set(tc.get("nav_ops") or [])
        self.entry = HC.entry_ops(tc) if hasattr(HC, "entry_ops") else set()
        self.life = HC.life_set(tc) | {"undo", "redo"}
        self.lops = HC.norm_lifecycle_ops(tc.get("lifecycle_ops")) or {"undo": {"op": "undo"}, "redo": {"op": "redo"}, "reload": {"op": "reload"}}
        self.input_ops = set(cfg3(tc, "heldout_input_ops") or []) | set(tc.get("clip_ops") or [])
        self.paste_ops = set(tc.get("paste_ops") or ["paste", "paste_text"])
        self.setting_ops = set(cfg3(tc, "heldout_setting_ops") or [])
        self.toggle_ops = set(cfg3(tc, "heldout_toggle_ops") or [])
        self.passive_ops = set(cfg3(tc, "heldout_passive_ops") or [])
        self.reset_ops = set(cfg3(tc, "heldout_reset_ops") or [])
        self.filler = set(tc.get("filler_ops") or []) | set(HC.cfg(tc, "heldout_noneffective_ops") or [])
        self.copy_ops = set(tc.get("copy_ops") or ["copy"])
        self.clip_ops = set(tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"])
        rv = _rules(); self.big_min = int(rv.cfg(tc, "big_struct_min_keys")) if rv is not None else 8

    def step_class(self, st):
        op = st.get("op")
        if op in self.nav or op in self.entry: return "nav"
        if self.GH.lifecycle_of(st, self.lops) or op in self.life: return "life"
        if op in self.input_ops or op in self.paste_ops: return "input"
        if op in self.filler: return "filler"
        return "func"

    def free_keys(self, slug, op):
        o = ((self.cat["pages"].get(slug) or {}).get("ops") or {}).get(op) or {}
        return [k for k, ak in (o.get("args") or {}).items() if ak.get("kind") == "free"]

    def demo(self):
        if getattr(self, "_demo", None) is not None: return self._demo
        GH = self.GH; occ = collections.defaultdict(list); seq = collections.defaultdict(list); n_tasks = 0; no_probe = []; raw = {}
        for t in GH.main_tasks(self.L):
            steps = t.get("clean_steps") or []
            RS = [R for R in GH.probe_runs(self.P_, t["id"]) if len(R) == len(steps) + 1]
            if not steps: continue
            if not RS: no_probe.append(t["id"]); continue
            n_tasks += 1; S = RS[0]
            pages_of = [(S[i + 1].get(self.page_field) or "_app") for i in range(len(steps))]
            raw[t["id"]] = (steps, pages_of)
            lits_by_page = collections.defaultdict(list)
            for i, st in enumerate(steps):
                pg = pages_of[i]; cls = self.step_class(st)
                lits = [v for _, v in str_args(st)]
                if cls == "input": lits_by_page[pg] += lits
                if pg not in self.cat["pages"] or cls in ("nav", "filler"): continue
                rec = {"task": t["id"], "i": i, "page": pg, "op": st.get("op"), "args": st.get("args") or {}, "cls": cls,
                       "cells": HC.step_cells(st), "subst": [], "aux": [], "excl": {}, "src": {}, "pre_nonempty": False, "vals": {}}
                for name, keys, before, after in changed_fields(S[i], S[i + 1], self.big_min):
                    root = keys[0]
                    if not all(J(_getp(R[i + 1], keys)) == J(after) for R in RS): rec["excl"][name] = "unstable"; continue
                    c = self.pol.cls(root, name, pg, S[i + 1])
                    if c != "ok": rec["excl"][name] = c; continue
                    if after in (None, "", [], {}) and before in (None, "", [], {}): continue
                    if (st.get("op") in self.setting_ops and any(_norm(after) == _norm(v) for v in (st.get("args") or {}).values() if isinstance(v, (str, bool, int, float)))) or own_ctl_field(root, st):
                        rec["excl"][name] = "direct_set"; continue
                    if not self.pol.is_logic(root, name):
                        if is_echo(after, lits + lits_by_page[pg]): rec["excl"][name] = "echo"; continue
                        if cls == "input" and is_meta(after, lits): rec["excl"][name] = "meta"; continue
                    rec["subst"].append(name); rec["vals"][name] = after
                    if isinstance(after, dict):
                        b_ = before if isinstance(before, dict) else {}
                        rec.setdefault("dict_delta", {})[name] = sorted(str(k3) for k3 in set(after) | set(b_) if J(after.get(k3)) != J(b_.get(k3)))
                    src = "derived"
                    if (isinstance(after, str) and len(after) >= 4) or (isinstance(after, (list, dict)) and len(J(after)) >= 8):
                        for k2, v2 in S[i].items():
                            if k2 != root and not k2.startswith("_") and v2 not in (None, "", [], {}) and J(v2) == J(after): src = "copy:%s" % k2; break
                    rec["src"][name] = src
                    if before not in (None, "", [], {}): rec["pre_nonempty"] = True
                occ[pg].append(rec); seq[t["id"]].append(rec)
        self._demo = {"occ": occ, "seq": seq, "raw": raw, "n_tasks": n_tasks, "no_probe": no_probe}
        return self._demo

    def units(self):
        if getattr(self, "_units", None) is not None: return self._units
        d = self.demo(); occ = d["occ"]; tc = self.tc
        cells = {(p, c) for p, pg in self.cat["pages"].items() for c in HC.page_cells(pg, tc)}
        by_cell = collections.defaultdict(list)
        live = collections.defaultdict(list)
        for pg, recs in occ.items():
            for r in recs:
                for c in r["cells"]:
                    if (pg, c) in cells: by_cell[(pg, c)].append(r)
                if r["cls"] == "input" and r["subst"]: live[(pg, "live:%s" % r["op"])].append(r)
        info = {}
        for pc in sorted(cells):
            op = HC.cell_op(pc[1]); rs = by_cell.get(pc) or []
            if op in self.nav or op in self.entry: kind = "entry"
            elif op in self.input_ops or op in self.paste_ops: kind = "input"
            elif any(r["cls"] == "life" for r in rs) or op in self.life: kind = "lifecycle"
            elif not rs: kind = "no_evidence"
            elif any(r["subst"] for r in rs): kind = "effect"
            elif op in self.setting_ops and any(self.via_func(r) for r in rs): kind = "effect"
            elif all(set(r["excl"].values()) <= {"shell"} for r in rs): kind = "shell_only"
            else: kind = "untestable"
            info[pc] = {"kind": kind, "occ": rs}
            if kind == "effect" and not any(r["subst"] for r in rs):
                info[pc]["via"] = sorted({c for r in rs for c in ((self.via_func(r) or {}).get("cells") or [])})[:4]
            if kind == "untestable": info[pc]["why"] = self.untestable_why(rs)
        for pc, rs in live.items(): info[pc] = {"kind": "effect", "occ": rs, "live": True}
        def sig(rs):
            c = collections.Counter(J(sorted(r["src"].items())) for r in rs if r["subst"])
            return c.most_common(1)[0][0] if c else None
        groups = collections.defaultdict(list)
        for pc, v in info.items():
            if v["kind"] == "effect" and not v.get("live"): groups[(pc[1], sig(v["occ"]))].append(pc[0])
        merges = []; dropped = set(); mmin = int(cfg3(tc, "heldout_merge_min_pages")); ms = int(cfg3(tc, "heldout_merge_sample"))
        for (cell, sg), pgs in sorted(groups.items(), key=lambda kv: J(kv[0])):
            if len(pgs) < mmin: continue
            order = sorted(pgs, key=lambda p: hashlib.sha1(("%s|%s" % (cell, p)).encode("utf-8")).hexdigest())
            sample = order[:ms]
            und = self.undemonstrated_pages(cell, set(pgs))
            merges.append({"cell": cell, "signature": json.loads(sg) if sg else None, "pages": sorted(pgs), "sample": sample,
                           "undemonstrated_candidates": und[:5], "note": "未演示页只列候选(html 有同名控件),要放宽功能门 + 真机逐页核实后才可抽"})
            for p in pgs:
                if p not in sample: dropped.add((p, cell))
        for pc in dropped: info[pc]["merged_out"] = True
        self._units = {"cells": cells, "info": info, "merges": merges}
        return self._units

    def undemonstrated_pages(self, cell, demo_pages):
        op = HC.cell_op(cell); lab = cell.split(":", 1)[1] if ":" in cell and "=" not in cell else op.replace("_", " ")
        if not lab or len(lab) < 3: return []
        rx = re.compile(r">\s*%s\s*<" % re.escape(lab), re.I); out = []
        for pg in sorted(self.cat["pages"]):
            if pg in demo_pages: continue
            hp = self.P("exploration", "web", pg + ".html")
            if not os.path.exists(hp): continue
            try:
                if rx.search(open(hp, encoding="utf-8", errors="ignore").read()): out.append(pg)
            except Exception: pass
            if len(out) >= 8: break
        return out

    def via_func(self, r):
        seq = self.demo()["seq"].get(r["task"]) or []
        for x in seq:
            if x["i"] <= r["i"]: continue
            if x["page"] != r["page"]: return None
            if set(x["cells"]) & set(r["cells"]): return None
            if x["cls"] == "func" and x["subst"] and x["op"] not in self.setting_ops: return x
        return None

    def untestable_why(self, rs):
        ev = []
        for r in rs[:3]:
            seq = self.demo()["seq"].get(r["task"]) or []
            prev = [x for x in seq if x["i"] < r["i"] and x["page"] == r["page"]]
            tag = "noop_after_live" if prev and prev[-1]["cls"] == "input" and prev[-1]["subst"] else ("no_change" if not r["excl"] or set(r["excl"].values()) <= {"unstable", "meta"} and set(r["excl"]) <= {"_t", "_api_fallback"} else "excluded_fields")
            ev.append({"task": r["task"], "step": r["i"], "tag": tag, "excluded": {k: v for k, v in r["excl"].items() if not k.startswith("_")}})
        return ev

    def heldout(self):
        return [t for t in self.L if t.get("heldout_scope") and not t.get("inj_of")]

    def norm_task(self, t):
        steps = t.get("clean_steps") if "clean_steps" in t else t.get("steps") or []
        if "step_pages" in t: pages = list(t.get("step_pages") or [])
        else:
            pages = []; cur = None
            for st in steps: cur = st.get("page") or cur; pages.append(cur)
        pages += [None] * (len(steps) - len(pages))
        meta = t.get("_meta") or {dst: t[src] for src, dst in (("heldout_kind", "kind"), ("heldout_type", "type"), ("heldout_unit", "unit"), ("opp_meta", "opp")) if src in t}
        return steps, pages, [s for s in t.get("logic_spec") or [] if isinstance(s, dict)], meta

    @staticmethod
    def spec_idx(sp):
        idx = list(sp.get("steps") or []) + list(sp.get("drop") or []) + [sp[k] for k in ("step", "target") if isinstance(sp.get(k), int)]
        for b in sp.get("blocks") or []:
            if isinstance(b, (list, tuple)) and len(b) == 2 and all(isinstance(x, int) for x in b): idx += list(range(b[0], b[1] + 1))
        return [i for i in idx if isinstance(i, int)]

    def units_of_step(self, steps, pages, i):
        st = steps[i]; pg = pages[i]; info = self.units()["info"]; cls = self.step_class(st)
        if cls == "input":
            lu = (pg, "live:%s" % st.get("op"))
            if lu in info: return [lu]
            for j in range(i + 1, len(steps)):
                if pages[j] != pg or self.step_class(steps[j]) == "input": break
                if self.step_class(steps[j]) == "func": return [(pg, c) for c in HC.step_cells(steps[j])]
            return []
        return [(pg, c) for c in HC.step_cells(st)]

    def strict_ok(self, t, anchor):
        lits = [v for st in t.get("clean_steps") or [] for _, v in str_args(st)]
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("void", "setup"): continue
            for x in tt.get("logic") or []:
                if x.get("kind") != "value" or x.get("op") not in ("eq", "set_eq") or x.get("src") == "logic_probe": continue
                if int(x.get("at") or 0) <= anchor: continue
                path = str(x.get("path") or ""); root = path.split("/")[0]
                if self.pol.cls(root, path) != "ok": continue
                if x.get("value") in (None, "", [], {}, "$GT"): continue
                if not self.pol.is_logic(root, path) and is_echo(x.get("value"), lits): continue
                return True
        return False

    def tested(self):
        info = self.units()["info"]; hit = collections.defaultdict(set); loose = collections.defaultdict(set); used = collections.defaultdict(set)
        signed_types = collections.Counter(); life_used = set()
        for t in self.heldout():
            steps, pages, specs, meta = self.norm_task(t)
            for i, st in enumerate(steps):
                used[pages[i]].update(HC.step_cells(st))
            letters = set()
            for sp in specs:
                if not sp.get("signed", True): continue
                idx = [i for i in self.spec_idx(sp) if 0 <= i < len(steps)]
                if not idx: continue
                if not sp.get("heldout_role"): letters.add(sp.get("point"))
                anchor = max(idx); ok = self.strict_ok(t, anchor)
                for i in idx:
                    for u in self.units_of_step(steps, pages, i):
                        if u in info: (hit if ok else loose)[u].add(t["id"])
            signed_types.update(letters)
            if t.get("heldout_scope") == "T": signed_types["T"] += 1
            htype = meta.get("type") or meta.get("kind")
            if htype in ("single", "robust"): signed_types[htype] += 1
        return {"hit": hit, "loose": loose, "used": used, "signed_types": signed_types}

    def attempts(self):
        out = []
        out += [("ledger", t) for t in self.heldout()]
        out += [("candidates", t) for t in tasks_of(jload(self.P("tasks", "heldout_candidates.json"), []))]
        out += [("scenarios", s) for s in (jload(self.P("exploration", "heldout", "scenarios.json"), {}) or {}).get("scenarios") or []]
        for f in sorted(glob.glob(self.P("logs", "scenarios_prev_*.json"))):
            out += [("scenarios_prev", s) for s in (jload(f, {}) or {}).get("scenarios") or []]
        out += [("dropped", d.get("task")) for d in jload(self.P("logs", "heldout_dropped.json"), []) or [] if isinstance(d, dict) and isinstance(d.get("task"), dict)]
        return out

    def attempt_log(self):
        c = collections.Counter(); p = self.P("logs", "heldout_attempts.jsonl")
        if os.path.exists(p):
            for l in open(p, encoding="utf-8"):
                try: r = json.loads(l)
                except Exception: continue
                c[r.get("key")] += 1
        return c

    def log_attempts(self, rows):
        os.makedirs(self.P("logs"), exist_ok=True)
        with open(self.P("logs", "heldout_attempts.jsonl"), "a", encoding="utf-8") as f:
            for r in rows: f.write(json.dumps(dict(r, ts=time.time()), ensure_ascii=False) + "\n")

    def opportunities(self):
        if getattr(self, "_opps", None) is not None: return self._opps
        U = self.units(); info = U["info"]; occ = self.demo()["occ"]; opps = []
        eff = lambda pg, c: (info.get((pg, c)) or {}).get("kind") == "effect" and not (info.get((pg, c)) or {}).get("merged_out")
        life_names = set(self.cat.get("lifecycle") or [])
        clip_pages = sorted(pg for pg, p in self.cat["pages"].items() if any(op in self.clip_ops and self.free_keys(pg, op) for op in p.get("ops") or {}))
        for pg in sorted(self.cat["pages"]):
            recs = occ.get(pg) or []
            infl = collections.defaultdict(set); ctl_of = {}
            for (p_, c), v in info.items():
                if p_ != pg or not eff(pg, c) or HC.cell_op(c) not in self.setting_ops: continue
                for r in v["occ"]:
                    f = set(r["subst"]) | set((self.via_func(r) or {}).get("subst") or [])
                    infl[c] |= f; ctl_of[c] = ctl_ident({"op": r["op"], "args": r["args"]}, self.tc)
            by_ctl = {}
            for c, fs in infl.items():
                if fs: by_ctl.setdefault(ctl_of[c], (c, fs))
            if len(by_ctl) >= 2:
                items = sorted(by_ctl.values()); fields = collections.Counter(f for _, fs in items for f in fs)
                common = [f for f, n in fields.items() if n >= 2]
                if common: opps.append({"type": "A", "page": pg, "cells": [c for c, fs in items if set(fs) & set(common)], "field": sorted(common)[:3]})
            wr = collections.defaultdict(set)
            for r in recs:
                if r["op"] in self.passive_ops or r["op"] in self.setting_ops or not r["subst"]: continue
                c = ("live:%s" % r["op"]) if r["cls"] == "input" else HC.ctl_key({"op": r["op"], "args": r["args"]})
                if r["cls"] != "input" and not eff(pg, c): continue
                for f in r["subst"]: wr[f].add(c)
            seenB = set()
            for f, cs in sorted(wr.items()):
                if len(cs) >= 2 and J(sorted(cs)) not in seenB:
                    seenB.add(J(sorted(cs))); opps.append({"type": "B", "page": pg, "cells": sorted(cs)[:3], "field": [f]})
            for (p_, c), v in info.items():
                if p_ == pg and eff(pg, c) and HC.cell_op(c) in self.toggle_ops: opps.append({"type": "C", "page": pg, "cells": [c], "kind": "toggle"})
            seq_by_task = collections.defaultdict(list)
            for r in recs: seq_by_task[r["task"]].append(r)
            rep = set()
            for tid, rs in seq_by_task.items():
                for a_, b_ in zip(rs, rs[1:]):
                    if a_["cls"] == "func" and b_["cls"] == "func" and a_["cells"] == b_["cells"] and a_["subst"] and b_["subst"] and a_["op"] not in self.passive_ops:
                        rep.add(HC.ctl_key({"op": a_["op"], "args": a_["args"]}))
            for c in sorted(rep): opps.append({"type": "C", "page": pg, "cells": [c], "kind": "repeat"})
            if any(r["op"] in ("undo", "redo") or (self.GH.lifecycle_of({"op": r["op"], "args": r["args"]}, self.lops) in ("undo", "redo")) for r in recs) and any(r["subst"] for r in recs):
                opps.append({"type": "C", "page": pg, "cells": ["undo"], "kind": "undo"})
            for (p_, c), v in sorted(info.items()):
                if p_ != pg or not eff(pg, c) or HC.cell_op(c) in self.setting_ops | self.passive_ops | self.reset_ops or c.startswith("live:"): continue
                if any(r["pre_nonempty"] for r in v["occ"]): opps.append({"type": "D", "page": pg, "cells": [c]})
            lif = sorted({self.GH.lifecycle_of({"op": r["op"], "args": r["args"]}, self.lops) or r["op"] for r in recs if r["cls"] == "life"})
            if lif and any(r["subst"] for r in recs):
                for ln in lif:
                    if ln in ("undo", "redo") or (life_names and ln not in life_names and ln not in self.life): continue
                    opps.append({"type": "E", "page": pg, "cells": [ln]})
            cps = [c for (p_, c), v in info.items() if p_ == pg and HC.cell_op(c) in self.copy_ops and v["kind"] == "effect"]
            if cps and clip_pages:
                tg = [x for x in clip_pages if x != pg]
                if tg: opps.append({"type": "F", "page": pg, "cells": cps[:1], "targets": self.f_targets(pg, tg)})
        for o in opps: o["key"] = "%s|%s|%s" % (o["type"], o["page"], "+".join(o["cells"]))
        self._opps = opps
        return opps

    def f_targets(self, src, cands, k=3):
        def kind(v):
            v = (v or "").strip()
            if v[:1] in "{[": return "json"
            if v[:1] == "<": return "xml"
            if re.fullmatch(r"[\d\s,.\-+eE]+", v or "x"): return "num"
            if "\n" in v and ("," in v or "\t" in v): return "table"
            return "text"
        outk = collections.Counter(kind(_flat(r["vals"].get(f)) or "") for r in self.demo()["occ"].get(src) or [] for f in r["subst"] if isinstance(r["vals"].get(f), (str, list)))
        sk = outk.most_common(1)[0][0] if outk else "text"
        def score(pg):
            seen = [v for op, o in (self.cat["pages"][pg].get("ops") or {}).items() if op in self.clip_ops for k, ak in (o.get("args") or {}).items() if ak.get("kind") == "free" for v in ak.get("seen") or [] if isinstance(v, str)]
            ks = collections.Counter(kind(v) for v in seen)
            return (-(ks.get(sk, 0) > 0), hashlib.sha1((src + pg).encode()).hexdigest())
        return sorted(cands, key=score)[:k]

    def opp_match(self, o, steps, pages, specs, meta, signed_only=False):
        if meta.get("opp") == o["key"]:
            return (not signed_only) or any(sp.get("signed") for sp in specs)
        for sp in specs:
            if sp.get("point") != o["type"] or sp.get("heldout_role"): continue
            if signed_only and not sp.get("signed", False): continue
            idx = [i for i in self.spec_idx(sp) if 0 <= i < len(steps)]
            if o["type"] == "D" and isinstance(sp.get("target"), int) and 0 <= sp["target"] < len(steps): idx = [sp["target"]]
            cells = {c for i in idx if pages[i] == o["page"] for c in HC.step_cells(steps[i]) + [u[1] for u in self.units_of_step(steps, pages, i)] + [steps[i].get("op")]}
            if o["type"] == "F":
                if any(pages[i] == o["page"] for i in idx): return True
                continue
            if o["type"] == "E":
                if any(pages[i] == o["page"] or pages[i] is None for i in idx) and any((self.GH.lifecycle_of(steps[i], self.lops) or steps[i].get("op")) in o["cells"] for i in idx): return True
                continue
            need = 2 if o["type"] in ("A", "B") and len(o["cells"]) >= 2 else 1
            if len(cells & set(o["cells"])) >= need: return True
        return False

    def gaps(self):
        tc = self.tc; U = self.units(); info = U["info"]; T = self.tested(); att_log = self.attempt_log()
        live_cells = {pc for pc in U["cells"] if not (info.get(pc) or {}).get("merged_out")}
        used_cells = {pc for pc in live_cells if pc[1] in T["used"].get(pc[0], set())}
        pages = sorted(self.cat["pages"]); used_pages = {p for p in T["used"] if p in self.cat["pages"]}
        eff_units = sorted(pc for pc, v in info.items() if v["kind"] == "effect" and not v.get("merged_out"))
        hit = {u for u in eff_units if T["hit"].get(u)}; loose = {u for u in eff_units if T["loose"].get(u) and u not in hit}
        untest = sorted(pc for pc, v in info.items() if v["kind"] == "untestable" and not v.get("merged_out"))
        noev = sorted(pc for pc, v in info.items() if v["kind"] == "no_evidence")
        deps = self.cat.get("deps") or []
        dcov = {d for t in self.heldout() if t.get("heldout_scope") == "T" for d in t.get("heldout_dep_ids") or []}
        dmiss = [d["dep_id"] for d in deps if d["dep_id"] not in dcov]
        try:
            import canon as CN
            CM = CN.load(self.app)
            if CM and deps:
                cv = CN.cover(CM, [(d["dep_id"], d.get("class_id") or d["dep_id"], d.get("depth")) for d in deps], dcov, dcov)
                dmiss = sorted(cv["rep"][c] for c in cv["missing"])
        except Exception: pass
        opps = self.opportunities(); A = self.attempts(); norm_att = [self.norm_task(t) for _, t in A if isinstance(t, dict)]
        norm_led = [self.norm_task(t) for t in self.heldout()]
        types = collections.OrderedDict((k, {"opps": 0, "attempted": 0, "signed_opps": 0}) for k in "ABCDEF")
        unatt = []
        for o in opps:
            ty = types[o["type"]]; ty["opps"] += 1
            o["attempted"] = any(self.opp_match(o, *n) for n in norm_att) or att_log.get("opp:" + o["key"], 0) > 0
            o["signed"] = any(self.opp_match(o, *n, signed_only=True) for n in norm_led)
            o["attempts_logged"] = att_log.get("opp:" + o["key"], 0)
            ty["attempted"] += o["attempted"]; ty["signed_opps"] += o["signed"]
            if not o["attempted"]: unatt.append(o)
        for k, ty in types.items(): ty["signed_tasks"] = T["signed_types"].get(k, 0)
        unsigned = [k for k, ty in types.items() if ty["opps"] and not ty["signed_tasks"]]
        maxa = int(cfg3(tc, "heldout_max_attempts"))
        untested = []
        for u in eff_units:
            if u in hit: continue
            v = info[u]; n_att = att_log.get("unit:" + UK.key(*u), 0)
            untested.append({"unit": UK.key(*u), "page": u[0], "cell": u[1], "live": bool(v.get("live")), "via": v.get("via"),
                             "loose_only": u in loose, "attempts_logged": n_att, "exhausted": n_att >= maxa,
                             "demo": [(r["task"], r["i"]) for r in v["occ"][:3]]})
        n_eff = len(eff_units); n_unt = len(untest)
        tested_rate = len(hit) / n_eff if n_eff else 1.0; used_rate = len(used_cells) / len(live_cells) if live_cells else 1.0
        H = self.heldout(); reasons = []
        if used_rate < float(cfg3(tc, "heldout_used_min")): reasons.append("用到 %.0f%% < %.0f%%" % (used_rate * 100, float(cfg3(tc, "heldout_used_min")) * 100))
        if len(used_pages) < len(pages): reasons.append("没用到的页 %d" % (len(pages) - len(used_pages)))
        if tested_rate < float(cfg3(tc, "heldout_tested_min")): reasons.append("测到 %.0f%% < %.0f%%" % (tested_rate * 100, float(cfg3(tc, "heldout_tested_min")) * 100))
        if dmiss: reasons.append("深依赖缺 %d" % len(dmiss))
        if unsigned: reasons.append("交互类型未签下 %s" % unsigned)
        if len(H) < int(cfg3(tc, "heldout_min_tasks")): reasons.append("题数 %d < %d" % (len(H), int(cfg3(tc, "heldout_min_tasks"))))
        actionable = sum(1 for x in untested if not x["exhausted"]) + len(unatt) + len(dmiss) + (len(live_cells) - len(used_cells))
        unt_ratio = n_unt / (n_eff + n_unt) if (n_eff + n_unt) else 0.0
        summ = {"pages": len(pages), "pages_used": len(used_pages), "cells": len(live_cells), "cells_used": len(used_cells), "used_rate": round(used_rate, 3),
                "cells_merged_out": sum(1 for v in info.values() if v.get("merged_out")), "merged_functions": len(U["merges"]),
                "effect_units": n_eff, "effect_live_units": sum(1 for u in eff_units if info[u].get("live")), "effect_via_units": sum(1 for u in eff_units if info[u].get("via")),
                "tested": len(hit), "tested_loose_only": len(loose), "tested_rate": round(tested_rate, 3),
                "untestable": n_unt, "untestable_ratio": round(unt_ratio, 3), "untestable_over_limit": unt_ratio > float(cfg3(tc, "heldout_untestable_max")),
                "no_evidence": len(noev), "deep_deps": len(deps), "deep_deps_missing": len(dmiss), "types": types, "types_unsigned": unsigned,
                "opps": len(opps), "opps_unattempted": len(unatt), "heldout_tasks": len(H),
                "kinds": dict(collections.Counter(v["kind"] for pc, v in info.items() if not v.get("merged_out"))),
                "done": not reasons, "not_done_because": reasons, "actionable": actionable}
        out = {"summary": summ,
               "unused_pages": sorted(set(pages) - used_pages),
               "unused_cells": [{"page": pc[0], "cell": pc[1], "kind": (info.get(pc) or {}).get("kind")} for pc in sorted(live_cells - used_cells)],
               "untested": untested,
               "untestable": [{"unit": UK.key(*pc), "page": pc[0], "cell": pc[1], "evidence": info[pc].get("why")} for pc in untest],
               "no_evidence": [{"page": pc[0], "cell": pc[1]} for pc in noev],
               "merges": U["merges"], "deps_missing": dmiss,
               "opportunities": opps, "types_unsigned": unsigned,
               "excluded_field_stats": self.excl_stats(), "ts": time.time(), "tool": "heldout_gen gaps"}
        if self.scope is not None:
            ex = self.cat.get("scope_excluded") or {}
            out["scope_excluded"] = {"rule": ex.get("rule"), "scope_src": ex.get("scope_src"), "counts": ex.get("counts"),
                                     "pages": sorted(ex.get("pages") or {}), "deps": sorted(ex.get("deps") or {}), "lifecycle": sorted(ex.get("lifecycle") or {})}
        return out

    def excl_stats(self):
        c = collections.Counter()
        for recs in self.demo()["occ"].values():
            for r in recs:
                for k, v in r["excl"].items():
                    if not k.startswith("_"): c["%s:%s" % (v, k.split("/")[0])] += 1
        return dict(c.most_common(40))

def _need_enabled(ctx, cmd):
    if not enabled(ctx.tc):
        print("gen_heldout %s: tier_config.heldout_enabled 未开(true 才启用 held-out 出题端);未写任何文件" % cmd); sys.exit(2)

def cmd_gaps(app, a):
    ctx = Ctx(app); _need_enabled(ctx, "gaps"); g = ctx.gaps(); s = g["summary"]
    os.makedirs(ctx.P("logs"), exist_ok=True)
    json.dump(g, open(ctx.P("exploration", "heldout", "heldout_gaps.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(ctx.P("logs", "target_gaps_history.jsonl"), "a", encoding="utf-8") as f: f.write(json.dumps(dict(s, ts=time.time()), ensure_ascii=False) + "\n")
    print("gen_heldout gaps: 用到 %d/%d 格(%.0f%%)页 %d/%d | 测到 %d/%d 有效果功能(%.0f%%,另 %d 个只有松口径签收)| 测不了 %d(%.0f%%%s)无证据 %d | 合并功能 %d(移出 %d 格)" % (
        s["cells_used"], s["cells"], s["used_rate"] * 100, s["pages_used"], s["pages"], s["tested"], s["effect_units"], s["tested_rate"] * 100, s["tested_loose_only"],
        s["untestable"], s["untestable_ratio"] * 100, ",超 15% 要先查驱动和字段分类" if s["untestable_over_limit"] else "", s["no_evidence"], s["merged_functions"], s["cells_merged_out"]))
    print("  深依赖 %d 条缺 %d | 交互机会 %d 个,未尝试 %d | 各类型(机会/已尝试/签下题数):%s | 未签下类型 %s | held-out %d 题" % (
        s["deep_deps"], s["deep_deps_missing"], s["opps"], s["opps_unattempted"],
        " ".join("%s=%d/%d/%d" % (k, v["opps"], v["attempted"], v["signed_tasks"]) for k, v in s["types"].items()), s["types_unsigned"] or "无", s["heldout_tasks"]))
    print("  %s → exploration/heldout/heldout_gaps.json" % ("无缺口(done)" if s["done"] else "未达标:" + ";".join(s["not_done_because"])))

import base64 as _b64, urllib.parse as _up, xml.etree.ElementTree as _ET

FMT_RX = {
    "url": re.compile(r"^https?://\S+$", re.I),
    "binary": re.compile(r"^(?:[01]{8}[\s,]*)+$"),
    "bindigits": re.compile(r"^[01]{2,}$"),
    "hexbytes": re.compile(r"^(?:[0-9a-fA-F]{2}[\s,:-]?){2,}$"),
    "numlist": re.compile(r"^-?\d+(?:[\s,;]+-?\d+)+$"),
    "number": re.compile(r"^-?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?$"),
    "base64": re.compile(r"^(?=.{8,}$)(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$"),
    "urlenc": re.compile(r"%[0-9A-Fa-f]{2}"),
}
CASE_KW = ("case", "upper", "lower", "title-", "capital", "camel", "snake", "kebab", "sentence-case", "toggle-case")
CODE_KW = {"sql": ("sql", "mysql"), "css": ("css", "scss", "less"), "js": ("javascript", "js", "typescript", "jquery"), "yaml": ("yaml", "yml"),
           "php": ("php",), "py": ("python",), "java": ("java", "csharp"), "md": ("markdown", "md")}
TYPE_TRIGGER = {
    "json": "嵌套对象 / 数组 + 负小数 + 空容器 + 非 ASCII + 转义引号:考格式化 / 转换对各类 JSON 值的处理",
    "xml": "属性 + 实体 + 空元素 + 重复兄弟节点 + 非 ASCII:考 XML 解析与映射规则",
    "html": "嵌套标签 + 属性 + 自闭合 + 实体 + 非 ASCII:考 HTML 处理规则",
    "url": "大小写主机名 + 端口 + 已编码路径 + 查询串 + 片段:考 URL 拆分 / 编码规则",
    "numlist": "同一分隔格式下换成边界码值(空格 / 标点 / 大小写字母混合):考逐项映射",
    "number": "负数 / 小数 / 0 / 大数:考计算类的符号、精度与边界",
    "numtemplate": "同一格式下把数换成边界值(0 / 上界 / 小数):考逐项换算规则",
    "hexcolor": "大小写混写 / 不同长度的颜色值:考颜色解析与换算",
    "token": "同形态新值(大小写互换、数字变化、保留标点):考对没见过取值的处理",
    "table": "引号内逗号 + 空字段 + 负小数 + 非 ASCII:考分隔与转义规则",
    "case": "混合大小写 + 撇号 / 标点 + 数字 + 非英文字母:考大小写规则对每类字符的处理",
    "encode": "非 ASCII + 保留字符 + 多行:考编码 / 转义规则",
    "decode": "按演示格式编码的多字节 / 多行内容:考解码规则",
    "code": "大小写混写的标识符 + 字符串里的特殊字符 + 注释 + 负小数 + 多行:考代码格式化 / 转换规则",
    "markdown": "只用视频演示过的语法符号,换成多行 + 非英文 + 数字的新内容:考渲染 / 统计规则",
    "text": "多行 + 混合大小写 + 标点 + 数字 + 非英文:考文本处理规则",
}

def _detect(seen, page, label):
    s = [v for v in seen if isinstance(v, str) and v.strip()]
    txt = ("%s %s" % (page, label)).lower()
    def is_json(v):
        try: return v.strip()[:1] in "{[" and isinstance(json.loads(v), (dict, list))
        except Exception: return False
    if s and any(is_json(v) for v in s): return "json"
    if s and any(v.strip().startswith("<") for v in s): return "html" if "html" in txt and "xml" not in txt else "xml"
    most = lambda f: bool(s) and sum(1 for v in s if f(v)) >= max(1, 0.6 * len(s))
    for k in ("url", "binary", "bindigits", "numlist", "hexbytes", "number"):
        if most(lambda v: FMT_RX[k].match(v.strip())): return k
    b64 = re.compile(r"^[A-Za-z0-9+/]{6,}={0,2}$")
    if most(lambda v: b64.match(v.strip())) and ("base64" in txt or "decode" in txt or most(lambda v: FMT_RX["base64"].match(v.strip()))): return "decode_base64"
    if most(_digit_heavy): return "numtemplate"
    if s and any(FMT_RX["urlenc"].search(v) for v in s) and ("decode" in txt or "unescape" in txt): return "decode_url"
    if s and all(re.fullmatch(r"#?[0-9A-Fa-f]{3,8}", v.strip()) for v in s) and any(v.strip().startswith("#") or "color" in txt or "hex" in txt for v in s): return "hexcolor"
    if "csv" in txt or "tsv" in txt: return "table"
    src = page.lower().split("-to-")[0] if "-to-" in page.lower() else page.lower()
    words = set(re.split(r"[-_:./ ]+", src)) | set(re.split(r"[-_:./ ]+", str(label).lower()))
    for lang, kws in CODE_KW.items():
        if words & set(kws): return "code:" + lang
    if s and any(_is_table(v) for v in s): return "table"
    if any(k in txt for k in CASE_KW): return "case"
    if any(k in txt for k in ("base64", "encode", "escape", "url-", "hash", "md5", "sha", "hmac", "rot13", "morse", "ascii", "binary", "hex")): return "encode"
    if s and all(len(v) <= 40 and "\n" not in v and len(v.split()) <= 3 for v in s): return "token"
    return "text"

def _is_table(v):
    ls = [l for l in (v or "").split("\n") if l.strip()]
    if len(ls) < 2 or re.search(r"[{};<>]", v): return False
    for sep in (",", "\t", ";", "|"):
        n = [l.count(sep) for l in ls]
        if n[0] >= 1 and all(x == n[0] for x in n): return True
    return False

def _shape_variants(seen):
    base = next((v for v in seen if isinstance(v, str) and v.strip()), "Sample-1")
    hexy = bool(re.fullmatch(r"#?[0-9A-Fa-f]+", base.strip()))
    def mut(k):
        out = []
        for n, ch in enumerate(base):
            if ch.isdigit(): out.append(str((int(ch) + 3 + k) % 10))
            elif ch.isalpha() and hexy: out.append("abcdefABCDEF"[(ord(ch) + n + k) % 12])
            elif ch.isalpha(): c = chr((ord(ch.lower()) - 97 + 5 + k) % 26 + 97) if ch.isascii() else ch; out.append(c.upper() if (n + k) % 2 else c)
            else: out.append(ch)
        return "".join(out)
    return [mut(0), mut(1), (mut(2) + (" 2" if not hexy else ""))]

def _digit_heavy(v):
    v = re.sub(r"\s", "", v or ""); return len(v) >= 3 and len(re.findall(r"\d", v)) >= 0.3 * len(v) and len(re.findall(r"\d+(?:\.\d+)?", v)) >= 2

def _numtemplate_variants(seen):
    base = next((v for v in seen if isinstance(v, str) and _digit_heavy(v)), None)
    if not base: return []
    nums = re.findall(r"\d+(?:\.\d+)?", base); hi = max(float(x) for x in nums) if nums else 100
    pools = [["0", str(int(hi) if hi == int(hi) else hi), "37.25", "1"], ["100", "0.5", "0", "12"]]
    out = []
    for pool in pools:
        it = iter(pool * 10); out.append(re.sub(r"\d+(?:\.\d+)?", lambda m: next(it), base))
    return out

def _number_variants(seen, page):
    vals = []
    for v in seen:
        try: vals.append(float(str(v).replace(",", ".")))
        except Exception: pass
    ints = vals and all(x == int(x) for x in vals); neg = any(x < 0 for x in vals); hi = max(vals) if vals else 10
    if ints: return ["%d.5" % (int(hi) + 2), "-%d" % (int(hi) + 3), "0", str(int(hi) * 7 + 3)]
    return ["%.4f" % (hi * 3.3 + 0.0625), "-%.2f" % (hi + 1.25), "0", "0.5"]

def _seen_format_note(seen):
    s = [v for v in seen if isinstance(v, str)]
    sep = "\t" if any("\t" in v for v in s) else ("," if any("," in v for v in s) else " ")
    return {"sep": sep, "multiline": any("\n" in v for v in s), "upper": any(re.search(r"[A-F]", v) for v in s)}

TEXTS = ["Zoë O'Brien-Smith ordered 3 iPhone PRO cases (2nd batch)\nDelivery: Säo Paulo, -12.50 credit",
         "mcDONALD's Q3 report: 7 NEW stores in Zürich\nnext STEP - review naïve budget 0.75",
         "Hello WORLD. this IS a Test-case; Élève 3rd place\nline TWO ends here!"]

def _json_variants(seen):
    base = None
    for v in seen:
        try:
            o = json.loads(v)
            if isinstance(o, (dict, list)): base = o; break
        except Exception: pass
    base = base if base is not None else {"name": "Order"}
    a = copy.deepcopy(base) if isinstance(base, dict) else {"items": copy.deepcopy(base)}
    a.update({"customerName": "Zoë O'Brien", "lineItems": [{"sku": "A-1", "qty": 2, "price": -12.5}, {"sku": "B-2", "qty": 0, "price": 1e3}], "notes": "He said \"rush\"\nthen left", "tags": [], "meta": {}, "active": True, "coupon": None})
    b = {"Report": {"Q3": {"Revenue": 1234567.891, "Δ": -0.07, "Regions": ["Zürich", "São Paulo", "東京"]}, "emptyList": [], "flags": {"isDraft": False}}, "version": "2.0"}
    return [json.dumps(a, ensure_ascii=False, separators=(",", ":")), json.dumps(b, ensure_ascii=False, separators=(",", ":"))]

def _xml_variants(seen, html=False):
    if html:
        return ['<div class="Card" id="Order-42"><h2>Zoë\'s Order</h2><p>Total: <b>-12.50</b> &lt;refund&gt;<br/>Ships to São Paulo</p><ul><li>iPhone PRO</li><li>Case</li></ul><img src="a.png" alt=""/></div>',
                '<table border="1"><tr><th>Name</th><th>Qty</th></tr><tr><td>Crème Brûlée</td><td>-2</td></tr><tr><td></td><td>0.5</td></tr></table>']
    root = None
    for v in seen:
        try: root = _ET.fromstring(v.strip()); break
        except Exception: pass
    if root is None: root = _ET.fromstring("<orders><order><id>1</id><name>Alpha</name></order></orders>")
    r1 = copy.deepcopy(root); r1.set("lang", "fr"); kids = list(r1)
    proto = copy.deepcopy(kids[0]) if kids else _ET.Element("item")
    for el in proto.iter():
        if el.text and el.text.strip():
            el.text = "Crème Brûlée <special>" if not re.fullmatch(r"-?[\d.]+", el.text.strip()) else "-12.50"
    proto.set("status", "Pending"); r1.append(proto); _ET.SubElement(r1, kids[0].tag if kids else "item")
    r2 = _ET.Element(root.tag); r2.set("version", "2")
    for k, (nm, q) in enumerate([("Zoë O'Brien", "0"), ("ÉCOLE Supplies", "-3"), ("iPad PRO", "1.75")]):
        e = _ET.SubElement(r2, kids[0].tag if kids else "item"); e.set("id", str(k + 1))
        for c in (list(kids[0]) if kids else [])[:3] or [_ET.Element("name")]:
            sub = _ET.SubElement(e, c.tag); sub.text = q if (c.text or "").strip().replace(".", "").replace("-", "").isdigit() else nm
    return [_ET.tostring(r1, encoding="unicode"), _ET.tostring(r2, encoding="unicode")]

def _table_variants(seen, page):
    tsv = "tsv" in page or any("\t" in (v or "") for v in seen if isinstance(v, str))
    sep = "\t" if tsv else ","
    head = None
    for v in seen:
        if isinstance(v, str) and "\n" in v: head = v.split("\n")[0]; break
    cols = [c.strip().strip('"') for c in head.split(sep)] if head else ["name", "city", "amount"]
    cols = (cols + ["note"])[:max(3, min(5, len(cols)))]
    def row(vals): return sep.join(('"%s"' % x.replace('"', '""')) if (sep in x or '"' in x) else x for x in vals)
    pool = [["Smith, Jr.", "São Paulo", "-12.50", 'said "hi"', "x"], ["Zoë", "", "0", "", "y"], ["O'Brien", "Zürich", "1234.5", "line", "z"]]
    a = "\n".join([sep.join(cols)] + [row(p[:len(cols)]) for p in pool])
    b = "\n".join([sep.join(c.upper() if i % 2 else c for i, c in enumerate(cols))] + [row(list(reversed(p[:len(cols)]))) for p in pool[:2]])
    return [a, b]

def _code_variants(lang, seen):
    base = next((v for v in seen if isinstance(v, str) and v.strip()), "")
    add = {"css": [".Btn-Primary:HOVER{color:#FFAA00;margin:-0.5em 0 0;content:\"naïve →\"} /* Zoë */", "@media (max-width:600px){.Card>P{font-size:0.875REM;padding:0}}"],
           "js": ["const naïveTotal = items.reduce((a, b) => a + b * -1.5, 0); // ÜBER total", "function getUserName(u){ return u?.Name ?? \"O'Brien\"; }"],
           "sql": ["select Name, COUNT(*) as Total from Orders where City = 'São Paulo' and Amount < -10.5 group by Name", "UPDATE users SET LastName='O''Brien' WHERE id IN (1,2,3);"],
           "yaml": ["customer: \"Zoë O'Brien\"\nitems:\n  - -2.5\n  - true\n  - ~\nnested:\n  key: Ünïcode", "Report:\n  Q3: [1234567.891, -0.07]\n  emptyMap: {}"],
           "php": ["<?php $naïve = ['Zoë' => -1.5]; echo strtoupper(\"o'brien\"); ?>", "<?php function Total($a){ return array_sum($a) * -1; } ?>"],
           "py": ["def total(items):\n    return sum(i * -1.5 for i in items)  # Zoë", "names = ['O\\'Brien', 'ÉCOLE']\nprint(names[0].upper())"],
           "java": ["public class Order { private double Price = -12.5; String name = \"Zoë\"; }", "int[] Qty = {0, -3, 1000};"],
           "md": ["## Q3 Review\n- Zoë's iPad PRO\n- refund -12.50\n\n1. first STEP", "# Budget\n> naïve estimate: 0.75\n- [ ] follow up",
                  "### Action items\n- Call O'Brien re: ÉCOLE invoice\n- Ship 3 iPhone PRO cases", "Notes from Zürich trip\n1. Hotel -12.50 refund\n2. Train ticket 7.5"]}
    xs = add.get(lang) or add["js"]
    return [(base + "\n" + xs[0]).strip() if base and lang not in ("yaml",) else xs[0]] + xs[1:]

def _encode_like(fmt, text, note):
    b = text.encode("utf-8")
    if fmt == "decode_base64": return _b64.b64encode(b).decode()
    if fmt == "decode_url": return _up.quote(text)
    if fmt == "binary": return (note["sep"] if note["sep"] != "," else " ").join(format(x, "08b") for x in b)
    if fmt == "hexbytes":
        h = [format(x, "02X" if note["upper"] else "02x") for x in b]; return (note["sep"] if note["sep"] in ", " else " ").join(h)
    if fmt == "numlist":
        sep = ", " if note["sep"] == "," else " "
        return sep.join(str(ord(ch)) for ch in text if ord(ch) < 127)
    return text

_KIND_RX = [("year", re.compile(r"(?i)(^|[^a-z])(year|yyyy|yr)s?([^a-z]|$)|_year|year_|Year")),
            ("date", re.compile(r"(?i)(^|[^a-z])(date|dob|birthday|birth)([^a-z]|$)|_date|date_")),
            ("int", re.compile(r"(?i)(^|[^a-z])(qty|quantity|count|age|days?|months?|hours?|minutes?|seconds?|people|persons?|number ?of|num|n|digits?|places|decimals?|precision|length|width|height|size|pages?|items?|copies|rows?|cols?|columns?)([^a-z]|$)")),
            ("number", re.compile(r"(?i)(^|[^a-z])(amount|price|cost|rate|percent|pct|weight|mass|value|total|salary|income|loan|principal|interest|tax|tip|bill|score|temp|temperature|distance|speed|volume|area|radius|degrees?)([^a-z]|$)"))]
_DATE_SHAPES = [(re.compile(r"^\d{4}-\d{2}-\d{2}$"), "%Y-%m-%d"), (re.compile(r"^\d{2}/\d{2}/\d{4}$"), "%m/%d/%Y"), (re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"), "%m/%d/%Y"),
                (re.compile(r"^\d{2}\.\d{2}\.\d{4}$"), "%d.%m.%Y"), (re.compile(r"^\d{4}/\d{2}/\d{2}$"), "%Y/%m/%d")]


def field_kind(ident, label, seen, hint=None):
    if hint in ("year", "date", "int", "number", "text"): return None if hint == "text" else hint
    s = [str(v).strip() for v in seen or [] if isinstance(v, str) and str(v).strip()]
    txt = "%s %s" % (ident or "", label or "")
    if re.search(r"(?i)type=[\"']?(number|range)", txt): return "number"
    if re.search(r"(?i)type=[\"']?date", txt): return "date"
    for k, rx in _KIND_RX:
        if rx.search(str(ident or "")) or rx.search(str(label or "")):
            if k in ("int", "number") and s and not all(FMT_RX["number"].match(v) for v in s): continue
            if k == "year" and s and not any(re.fullmatch(r"-?\d{1,5}", v) for v in s): continue
            return k
    if s and all(re.fullmatch(r"-?\d+", v) for v in s): return "int"
    if s and all(FMT_RX["number"].match(v) for v in s): return "number"
    if s and all(any(rx.match(v) for rx, _ in _DATE_SHAPES) for v in s): return "date"
    return None


def kind_ok(kind, v):
    v = str(v).strip()
    if kind == "year": return bool(re.fullmatch(r"\d{1,4}", v)) and 1 <= int(v) <= 9999
    if kind == "int": return bool(re.fullmatch(r"-?\d+", v))
    if kind == "number": return bool(FMT_RX["number"].match(v))
    if kind == "date": return any(rx.match(v) for rx, _ in _DATE_SHAPES)
    return True


def kind_variants(kind, seen):
    s = [str(v).strip() for v in seen or [] if isinstance(v, str)]
    if kind == "year":
        ys = [int(v) for v in s if re.fullmatch(r"\d{1,4}", v)] or [2000]
        hi, lo = max(ys), min(ys)
        return [str(x) for x in dict.fromkeys([3999 if hi < 3999 else 1, 1999, 2024 if 2024 not in ys else 2025, 1888, max(1, lo - 1), 1000]) if str(x) not in s]
    if kind == "int":
        ns = [int(v) for v in s if re.fullmatch(r"-?\d+", v)] or [10]
        hi = max(ns)
        return [str(x) for x in dict.fromkeys([hi * 7 + 3, 0, 1, hi + 1, max(ns) * 10]) if str(x) not in s]
    if kind == "number": return [v for v in _number_variants(s, "") if v not in s]
    if kind == "date":
        import datetime as _dt
        fmt = next((f for v in s for rx, f in _DATE_SHAPES if rx.match(v)), "%Y-%m-%d")
        return [d.strftime(fmt) for d in (_dt.date(2024, 2, 29), _dt.date(1999, 12, 31), _dt.date(2000, 1, 1), _dt.date(2031, 7, 4)) if d.strftime(fmt) not in s]
    return []


def make_inputs(seen, page, label, rule_inputs, all_seen, tokens_ok=None, kind=None):
    if kind:
        vs = kind_variants(kind, seen); out = []
        for ri in rule_inputs or []:
            for v in ri.get("inputs") or []:
                if isinstance(v, str) and v.strip() and v not in all_seen and kind_ok(kind, v): out.append((v, "rule_input", "站点规则输入:%s" % (ri.get("rule") or "")[:90]))
        out = [(v, "type:%s" % kind, TYPE_TRIGGER.get("number") or TYPE_TRIGGER["text"]) for v in vs if v not in all_seen and kind_ok(kind, v)] + out
        if tokens_ok is not None: out = [x for x in out if tokens_ok(x[0])]
        return ("number" if kind in ("year", "int", "number") else kind), out
    fmt = _detect(seen, page, label); note = _seen_format_note(seen); out = []; rin = []
    for ri in rule_inputs or []:
        for v in ri.get("inputs") or []:
            if isinstance(v, str) and v.strip() and v not in all_seen and (not seen or _detect([v], page, label) == fmt):
                rin.append((v, "rule_input", "站点规则输入:%s" % (ri.get("rule") or "")[:90]))
    if fmt == "json": vs = _json_variants(seen)
    elif fmt in ("xml", "html"): vs = _xml_variants(seen, html=(fmt == "html"))
    elif fmt == "url": vs = ["https://Shop.Example.co.uk:8443/Caf%C3%A9/Menu/?item=cr%C3%A8me+br%C3%BBl%C3%A9e&qty=-2#Top", "http://intranet.ACME.local/Reports/Q3%202025/index.php?Region=S%C3%A3o+Paulo&page=0"]
    elif fmt == "number": vs = _number_variants(seen, page)
    elif fmt == "bindigits": vs = ["11111111", "0", "100000000000"]
    elif fmt == "numtemplate": vs = _numtemplate_variants(seen)
    elif fmt in ("hexcolor", "token"): vs = _shape_variants(seen)
    elif fmt in ("numlist", "binary", "hexbytes", "decode_base64", "decode_url"): vs = [_encode_like(fmt, t if fmt != "numlist" else re.sub(r"[^\x20-\x7e]", "", t), note) for t in ["O'Neil-42! Ok?", "Zoë: 3rd LINE\nnext", "MiXeD 0 ~"]]
    elif fmt == "table": vs = _table_variants(seen, page)
    elif fmt.startswith("code:"): vs = _code_variants(fmt[5:], seen)
    elif fmt in ("case", "encode", "text"): vs = list(TEXTS)
    else: vs = list(TEXTS)
    trig = TYPE_TRIGGER.get({"code:md": "markdown", "decode_base64": "decode", "decode_url": "decode", "binary": "numlist", "hexbytes": "numlist", "bindigits": "number", "numtemplate": "numtemplate"}.get(fmt, fmt.split(":")[0])) or TYPE_TRIGGER["text"]
    typ = [(v, "type:%s" % fmt, trig) for v in vs if v not in all_seen]
    for k in range(max(len(typ), len(rin))):
        out += typ[k:k + 1] + rin[k:k + 1]
    if tokens_ok is not None: out = [x for x in out if tokens_ok(x[0])]
    return fmt, out

FEAT = [("多行", lambda s: "\n" in s.strip()), ("大写", lambda s: bool(re.search(r"[A-Z]", s))), ("词内大小写混写", lambda s: bool(re.search(r"[a-z][A-Z]|[A-Z]{2,}[a-z]", s))),
        ("负数", lambda s: bool(re.search(r"(^|[^\w])-\d", s))), ("小数", lambda s: bool(re.search(r"\d[.,]\d", s))), ("零", lambda s: bool(re.search(r"(^|\D)0(\D|$)", s))),
        ("非ASCII", lambda s: bool(re.search(r"[^\x00-\x7f]", s))), ("撇号/引号", lambda s: "'" in s or '"' in s), ("括号", lambda s: bool(re.search(r"[(){}\[\]]", s))),
        ("空容器", lambda s: "[]" in s or "{}" in s), ("属性", lambda s: bool(re.search(r"<\w+\s+[\w-]+=", s))), ("实体", lambda s: bool(re.search(r"&\w+;", s))),
        ("百分号编码", lambda s: bool(re.search(r"%[0-9A-Fa-f]{2}", s))), ("端口/片段", lambda s: bool(re.search(r":\d{2,5}/|#\w", s))), ("首尾空白", lambda s: s != s.strip())]

def _decoded(fmt, v):
    try:
        if fmt == "decode_base64": return _b64.b64decode(v + "=" * (-len(v) % 4)).decode("utf-8", "replace")
        if fmt == "decode_url": return _up.unquote(v)
        if fmt == "numlist": return "".join(chr(int(x)) for x in re.findall(r"-?\d+", v) if 0 < int(x) < 0x110000)
        if fmt == "binary": return bytes(int(x, 2) for x in re.findall(r"[01]{8}", v)).decode("utf-8", "replace")
        if fmt == "hexbytes": return bytes(int(x, 16) for x in re.findall(r"[0-9A-Fa-f]{2}", v)).decode("utf-8", "replace")
    except Exception: pass
    return v

def new_features(v, seen, fmt=None):
    if not isinstance(v, str): return []
    if fmt: v = _decoded(fmt, v); seen = [_decoded(fmt, x) for x in seen if isinstance(x, str)]
    return [n for n, f in FEAT if f(v) and not any(f(x) for x in seen if isinstance(x, str))]

def trigger_check(fmt, v, seen, strategy=""):
    why = []; s = v if isinstance(v, str) else J(v)
    if s in seen: return False, ["与视频取值相同"]
    if strategy == "rule_input": return True, ["站点规则输入(按规则句生成,视频没出现过)"]
    if fmt in ("bindigits", "numtemplate", "hexcolor", "token"): return True, ["保持演示格式 / 形态,换成新值"]
    if fmt == "json":
        try: o = json.loads(s)
        except Exception: return False, ["不是合法 JSON"]
        txt = J(o); why += [x for x, ok in (("嵌套", txt.count("{") + txt.count("[") >= 3), ("负数/小数", bool(re.search(r"-\d|\d\.\d", s))), ("空容器", "[]" in s or "{}" in s), ("非ASCII", bool(re.search(r"[^\x00-\x7f]", s)))) if ok]
        return len(why) >= 2, why
    if fmt in ("xml", "html"):
        try: _ET.fromstring(s) if fmt == "xml" else None
        except Exception: return False, ["不是合法 XML"]
        why += [x for x, ok in (("属性", bool(re.search(r"<\w+\s+\w+=", s))), ("实体/特殊字符", "&" in s or "<special>" in s), ("空元素", bool(re.search(r"<\w+\s*/>|<(\w+)[^>]*></\1>", s))), ("非ASCII", bool(re.search(r"[^\x00-\x7f]", s)))) if ok]
        return len(why) >= 2, why
    if fmt == "number": return bool(re.fullmatch(r"-?\d+(?:[.,]\d+)?", s.strip())), ["负数 / 小数 / 0 / 1 / 演示范围外的值(按演示取值构造)"]
    if fmt in ("numlist", "binary", "hexbytes", "decode_base64", "decode_url"):
        return FMT_RX.get({"decode_base64": "base64", "decode_url": "urlenc"}.get(fmt, fmt), re.compile(".")).search(s) is not None, ["保持演示格式:%s" % fmt]
    why += [x for x, ok in (("混合大小写", bool(re.search(r"[a-z]", s) and re.search(r"[A-Z]", s))), ("标点", bool(re.search(r"[^\w\s]", s))), ("数字", bool(re.search(r"\d", s))),
                            ("非英文", bool(re.search(r"[^\x00-\x7f]", s))), ("多行", "\n" in s)) if ok]
    return len(why) >= 3, why

class Gen:
    def __init__(self, ctx):
        self.ctx = ctx; self.cat = ctx.cat; self.tc = ctx.tc; GH = ctx.GH
        self.rules = self.tc.get("heldout_token_rules") or GH.DEFAULT_TOKEN_RULES; self.tokens = set(self.cat.get("tokens") or [])
        self.all_seen = set()
        for p in self.cat["pages"].values():
            for o in (p.get("ops") or {}).values():
                for ak in (o.get("args") or {}).values():
                    self.all_seen |= {v for v in ak.get("seen") or [] if isinstance(v, str)}
        for steps, _ in ctx.demo()["raw"].values():
            for st in steps: self.all_seen |= {v for _, v in str_args(st)}
        self._ri = {}

    def fields_on(self, pg, op):
        return {ctl_ident(x, self.tc) for steps, pages in self.ctx.demo()["raw"].values() for x, p_ in zip(steps, pages) if p_ == pg and x.get("op") == op}

    def rule_inputs(self, pg):
        if pg not in self._ri:
            self._ri[pg] = (jload(self.ctx.P("exploration", "rule_inputs", pg + ".json"), {}) or {}).get("rules") or []
        return self._ri[pg]

    def tokens_ok(self, op, key):
        def f(v): return self.ctx.GH.tokens_of({"op": op, "args": {key: v}}, self.rules) <= self.tokens
        return f

    def quirk_ok(self, pg):
        rv = _rules(); qs = (self.cat["pages"].get(pg) or {}).get("quirks_shown")
        if rv is None or qs is None: return lambda v: True
        return lambda v: not (rv.quirk_features(v, self.tc) - set(qs))

    def seen_for(self, pg, op, key, st=None):
        if st is not None:
            cid = ctl_ident(st, self.tc); out = []
            for steps, pages in self.ctx.demo()["raw"].values():
                for x, p_ in zip(steps, pages):
                    if p_ == pg and x.get("op") == op and ctl_ident(x, self.tc) == cid and isinstance((x.get("args") or {}).get(key), str) and x["args"][key] not in out: out.append(x["args"][key])
            if out: return out
        o = ((self.cat["pages"].get(pg) or {}).get("ops") or {}).get(op) or {}
        return [v for v in ((o.get("args") or {}).get(key) or {}).get("seen") or [] if isinstance(v, str)]

    def new_values(self, pg, st, label):
        out = {}
        for k in self.ctx.free_keys(pg, st.get("op")):
            if not isinstance((st.get("args") or {}).get(k), str): continue
            seen = self.seen_for(pg, st["op"], k, st) or [st["args"][k]]
            tok = self.tokens_ok(st["op"], k); qk = self.quirk_ok(pg)
            cid = ctl_ident(st, self.tc); kinds = self.tc.get("heldout_field_kinds") or {}
            ctl = " ".join(str(x) for x in ((self.cat["pages"].get(pg) or {}).get("control_info") or {}).get(str(cid), []) if x) if isinstance((self.cat["pages"].get(pg) or {}).get("control_info"), dict) else ""
            kind = field_kind(cid, "%s %s" % (label, ctl), seen, kinds.get("%s/%s" % (pg, cid)) or kinds.get(str(cid)))
            fmt, vals = make_inputs(seen, pg, label, self.rule_inputs(pg) if self.ctx.free_keys(pg, st["op"]) and len(self.fields_on(pg, st["op"])) <= 1 else [], self.all_seen, tokens_ok=lambda v: tok(v) and qk(v), kind=kind)
            if kind:
                out[k] = (fmt, vals); continue
            if len(vals) < 3 and fmt in ("text", "case", "encode") or fmt.startswith("code:md") or not vals:
                vals = vals + [(v, "type:text_plain", TYPE_TRIGGER["text"]) for v in [re.sub(r"[#@\[\]>*_`]", " ", t) for t in TEXTS] if tok(v) and qk(v) and v not in self.all_seen]
            out[k] = (fmt, vals)
        return out

    def segment(self, tid, i):
        steps, pages = self.ctx.demo()["raw"][tid]; pg = pages[i]; j = i
        while j > 0 and pages[j - 1] == pg: j -= 1
        return steps, pages, j

    def prereq(self, steps, pages, j0, i, keep_input_for=None):
        fid = ctl_ident(steps[i], self.tc)
        """必要前置:同页、j0..i-1、去掉导航 / 垫步 / 生命周期 / 被动操作;同一控件(含输入框身份)只留最后一次;有输入步时去掉 sample"""
        ctx = self.ctx; last = {}
        for j in range(j0, i):
            st = steps[j]; cls = ctx.step_class(st)
            if cls in ("nav", "filler", "life") or st.get("op") in ctx.passive_ops: continue
            if st.get("op") in ctx.copy_ops or ctl_ident(st, self.tc) == fid: continue
            last[ctl_ident(st, self.tc)] = j
        keep = sorted(last.values())
        if any(ctx.step_class(steps[j]) == "input" for j in keep): keep = [j for j in keep if steps[j].get("op") != "sample"]
        return keep

    def page_title(self, pg):
        s = ((self.cat["pages"].get(pg) or {}).get("summary") or "").split(":")[0].strip()
        sw = set(re.findall(r"[a-z0-9]+", pg.lower())); tw = set(re.findall(r"[a-z0-9]+", s.lower()))
        if s and len(s) <= 60 and sw and len(sw & tw) >= max(1, len(sw) // 2): return "the %s page" % s
        if ":" in pg and pg.split(":", 1)[1]: return "'%s' (%s view)" % (pg.split(":", 1)[1], pg.split(":", 1)[0])
        return "the %s page" % re.sub(r"[-_:]+", " ", pg).strip().title()

    def assert_fields(self, recs):
        c = collections.Counter(); pri = set()
        for r in recs:
            p = self.cat["pages"].get(r.get("page")) or {}
            pri |= {p.get("out_field")} | set((p.get("result_fields") or {}).get(r.get("op")) or [])
            for f in r.get("subst") or []:
                if "/" in f and len(f.split("/")) > 2: continue
                c[f] += 1
        fs = [f for f, _ in c.most_common()]
        if cfg3(self.tc, "heldout_mech_assert_filter") is not False:
            fs = [f for f in fs if not self.weak_assert_field(f, recs)]
        fs.sort(key=lambda f: (f not in pri and f.split("/")[0] not in pri, not self.ctx.pol.is_logic(f.split("/")[0], f)))
        return fs[:3]

    def weak_assert_field(self, f, recs):
        ctx = self.ctx; root = f.split("/")[0]; leaf = f.split("/")[-1]
        if ctx.pol.is_logic(root, f): return False
        D = ctx.demo()
        def ins_of(task, i, pg):
            raw = D["raw"].get(task)
            if not raw: return None
            steps, pages_of = raw
            return [steps[j] for j in range(0, i + 1) if j < len(pages_of) and pages_of[j] == pg and ctx.step_class(steps[j]) == "input"]
        for r in recs:
            ins = ins_of(r.get("task"), r["i"], r["page"])
            if not ins: continue
            if "/" in f and any(own_ctl_field(leaf, st) for st in ins): return True
            nv = _num((r.get("vals") or {}).get(f))
            if nv is not None and any(_num(x) == nv for st in ins for _, x in str_args(st)): return True
        same = collections.defaultdict(set)
        for r in recs:
            for o in D["occ"].get(r["page"]) or []:
                if o["op"] != r["op"] or o["cells"] != r["cells"] or f not in (o.get("vals") or {}): continue
                ins = ins_of(o["task"], o["i"], o["page"])
                if ins is None: continue
                same[J([sorted(str_args(st)) for st in ins])].add(J(o["vals"][f]))
        if len(same) >= 2 and len(set().union(*same.values())) == 1: return True
        deltas = []
        for r in recs:
            if r.get("cls") != "input": continue
            for o in D["occ"].get(r["page"]) or []:
                if o["op"] != r["op"] or o["cells"] != r["cells"] or f not in (o.get("dict_delta") or {}): continue
                ins = ins_of(o["task"], o["i"], o["page"]) or []
                deltas.append(all(any(own_ctl_field(k3, st) for st in ins) for k3 in o["dict_delta"][f]) and bool(o["dict_delta"][f]))
        if deltas and all(deltas): return True
        return False

    def alt_enum(self, pg, st, args):
        if st.get("op") != "select": return args
        o = ((self.cat["pages"].get(pg) or {}).get("ops") or {}).get("select") or {}; cid = HC.ctl_id(args, self.tc) if hasattr(HC, "ctl_id") else args.get("id")
        ak = (o.get("args") or {}).get("value@%s" % cid) or (o.get("args") or {}).get("value@None") or (o.get("args") or {}).get("value") or {}
        dem = [x for x in self.ctx.GH.demonstrated(ak) if x not in (None, "") and str(x) != str(args.get("value"))]
        return dict(args, value=dem[0]) if dem else args

    def action_text(self, st, live=False):
        a_ = st.get("args") or {}; op = st.get("op")
        if live: return "type it in and let the page work"
        if a_.get("label"): return "use '%s'" % a_["label"]
        if op == "select": return "choose '%s'%s" % (a_.get("value"), (" for %s" % (a_.get("field") or a_.get("id") or a_.get("label"))) if (a_.get("field") or a_.get("id")) else "")
        if op in ("copy", "download", "sample", "fav", "load_saved"): return {"copy": "copy what you get", "download": "download what you get", "sample": "load the sample", "fav": "add the tool to favourites", "load_saved": "reload the saved input"}[op]
        return "use %s%s" % (op.replace("_", " "), (" (%s)" % ", ".join("%s=%s" % (k, v) for k, v in a_.items() if isinstance(v, (str, int, float)) and len(str(v)) < 30)[:60]) if a_ else "")

    def single(self, u, per):
        ctx = self.ctx; info = ctx.units()["info"]; pc = (u["page"], u["cell"]); v = info.get(pc); GH = ctx.GH
        if not v: return [], ["no_unit"]
        score = lambda r: len(r["subst"]) or len((ctx.via_func(r) or {}).get("subst") or [])
        occs = sorted(v["occ"], key=lambda r: (-score(r), r["task"], r["i"])); res = []; whys = []; seen_sig = set()
        for r in occs[:4]:
            if len(res) >= per: break
            if r["task"] not in ctx.demo()["raw"]: whys.append("no_raw"); continue
            steps, pages, j0 = self.segment(r["task"], r["i"]); i = r["i"]; pg = r["page"]
            via = ctx.via_func(r) if v.get("via") else None
            if v.get("via") and not via: whys.append("no_via"); continue
            check_rec = via or r; af = self.assert_fields([check_rec])
            if not af: whys.append("no_assert_field"); continue
            pre = self.prereq(steps, pages, j0, i); seq_idx = pre + [i] + ([via["i"]] if via else [])
            label = str((steps[i].get("args") or {}).get("label") or steps[i].get("op"))
            nv = {j: self.new_values(pg, steps[j], label) for j in seq_idx if ctx.step_class(steps[j]) == "input"}
            if v.get("live") and not any(vals for d in nv.values() for _, vals in d.values()): whys.append("no_free_input"); continue
            for k in range(per * 2):
                if len(res) >= per: break
                sc_steps = []; new_inputs = []; idx_map = {}
                for j in seq_idx:
                    st = copy.deepcopy(steps[j]); args = dict(st.get("args") or {})
                    for kk, (key, (fmt, vals)) in enumerate(sorted((nv.get(j) or {}).items())):
                        if not vals: continue
                        val, strat, tr = vals[(k + kk + len(new_inputs)) % len(vals)]; ok, feats = trigger_check(fmt, val, self.all_seen, strat)
                        new_inputs.append({"step": len(sc_steps), "key": key, "value": val, "format": fmt, "strategy": strat, "trigger": tr, "trigger_ok": ok, "trigger_features": feats, "demo_value": (st.get("args") or {}).get(key),
                                           "new_features": new_features(val, self.seen_for(pg, st["op"], key, st), fmt)})
                        args[key] = val
                    if k % 2 == 1 and j != i and st.get("op") in ctx.setting_ops: args = self.alt_enum(pg, st, args)
                    idx_map[j] = len(sc_steps); sc_steps.append({"page": pg, "op": st["op"], "args": args, "check": False})
                fi = idx_map[check_rec["i"]]; sc_steps[fi]["check"] = True; sc_steps[fi]["assert"] = af
                specs = []
                for x in new_inputs:
                    if not (isinstance(x["demo_value"], str) and x["demo_value"].strip()):
                        alts = [v_ for v_ in self.seen_for(pg, sc_steps[x["step"]]["op"], x["key"]) if v_.strip() and v_ != x["value"]]
                        x["demo_value"] = alts[0] if alts else x["demo_value"]
                ins = [x for x in new_inputs if x["step"] <= fi and isinstance(x["demo_value"], str) and x["demo_value"].strip() and x["demo_value"] != x["value"]]
                if ins: specs.append({"point": "F", "step": ins[-1]["step"], "alt": {ins[-1]["key"]: ins[-1]["demo_value"]}, "heldout_role": "single_input"})
                if not v.get("live"): specs.append({"point": "F", "drop": [idx_map[i]], "heldout_role": "single_drop"})
                if not specs: whys.append("no_sign_point"); continue
                sig = J([(s["op"], s["args"]) for s in sc_steps])
                if sig in seen_sig: continue
                seen_sig.add(sig)
                prev_txt = next((x["value"] for x in new_inputs), None)
                what = ("your own %s input (%s…)" % (new_inputs[0]["format"].split(":")[-1].replace("_", " "), re.sub(r"\s+", " ", prev_txt)[:40])) if prev_txt else "your own choices"
                goal = "On %s, work with %s: %s, then see what you get." % (self.page_title(pg), what, self.action_text(steps[i], live=bool(v.get("live"))))
                sc = {"goal": goal, "scope": "S", "logic_points": ["F"], "logic_spec": specs, "steps": sc_steps,
                      "why_logic": "single-function new-input check: putting the demo input back or leaving out '%s' must change the processed result" % u["cell"],
                      "_plan_point": "single", "_plan_page": pg,
                      "_meta": {"kind": "single", "type": "single", "unit": u["unit"], "demo": [r["task"], r["i"]], "via": (via or {}).get("cells"), "assert_fields": af,
                              "new_inputs": new_inputs, "new_input": bool(new_inputs), "trigger_ok": bool(new_inputs) and all(x["trigger_ok"] for x in new_inputs)}}
                why = _validate_sc(GH, sc, self.cat, self.tc, self.ctx.app)
                if why: whys.append(why); continue
                res.append(sc)
        return res, whys

def use_only(gen, page, cell):
    ctx = gen.ctx; v = ctx.units()["info"].get((page, cell)) or {}
    for r in sorted(v.get("occ") or [], key=lambda r: (r["task"], r["i"])):
        if r["task"] not in ctx.demo()["raw"]: continue
        steps, pages, j0 = gen.segment(r["task"], r["i"]); i = r["i"]
        nxt = None
        for x in ctx.demo()["seq"].get(r["task"]) or []:
            if x["i"] > i and x["page"] == page and x["subst"] and x["op"] not in ctx.passive_ops | ctx.reset_ops: nxt = x; break
            if x["i"] > i and x["page"] != page: break
        prev = [x for x in ctx.demo()["seq"].get(r["task"]) or [] if j0 <= x["i"] < i and x["page"] == page and x["subst"]]
        chk = nxt or (r if r["subst"] else (prev[-1] if prev else None))
        if chk is None: continue
        pre = gen.prereq(steps, pages, j0, i); seq = pre + [i] + ([nxt["i"]] if nxt else [])
        if chk is not nxt and chk is not r and chk["i"] not in seq: seq = sorted(set(seq) | {chk["i"]})
        out = []; ni = []
        for j in seq:
            st = copy.deepcopy(steps[j]); args = dict(st.get("args") or {})
            if ctx.step_class(st) == "input":
                for kk, (key, (fmt, vals)) in enumerate(sorted(gen.new_values(page, st, str(args.get("label") or st["op"])).items())):
                    if not vals: continue
                    val, strat, tr = vals[(kk + len(ni)) % len(vals)]; ok, feats = trigger_check(fmt, val, gen.all_seen, strat)
                    ni.append({"step": len(out), "key": key, "value": val, "format": fmt, "strategy": strat, "trigger": tr, "trigger_ok": ok, "trigger_features": feats, "demo_value": args.get(key)}); args[key] = val
            out.append({"page": page, "op": st["op"], "args": args, "check": False})
        ci = len(out) - 1; af = gen.assert_fields([chk])
        ins = [x for x in ni if x["step"] <= ci and isinstance(x["demo_value"], str) and x["demo_value"].strip() and x["demo_value"] != x["value"]]
        if not af or not ins: continue
        out[ci]["check"] = True; out[ci]["assert"] = af
        sc = {"goal": "On %s, work with your own input (%s…): %s, then see what you get." % (gen.page_title(page), re.sub(r"\s+", " ", ins[-1]["value"])[:40], gen.action_text(steps[i], live=False)),
              "scope": "S", "logic_points": ["F"], "logic_spec": [{"point": "F", "step": ins[-1]["step"], "alt": {ins[-1]["key"]: ins[-1]["demo_value"]}, "heldout_role": "single_input"}], "steps": out,
              "why_logic": "use-only coverage of '%s' on real new input" % cell, "_plan_point": "single_use", "_plan_page": page,
              "_meta": {"kind": "use", "type": "single", "unit": UK.key(page, cell), "demo": [r["task"], i], "assert_fields": af, "new_inputs": ni, "new_input": True, "trigger_ok": all(x["trigger_ok"] for x in ni)}}
        if _validate_sc(ctx.GH, sc, gen.cat, gen.tc, ctx.app) is None: return sc
    return None

def _write_scenarios(ctx, new, bad):
    sp, prev = ctx.GH.load_scenarios(ctx.P_)
    prev["scenarios"] = (prev.get("scenarios") or []) + new; prev["rejected"] = (prev.get("rejected") or []) + bad
    json.dump(prev, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return sp

def _only_list(v):
    v = str(v or "")
    if v.startswith("@"):
        try: return [str(x) for x in json.load(open(v[1:], encoding="utf-8"))]
        except Exception: return []
    return [x for x in v.split(",") if x]


def _validate_sc(GH, sc, cat, tc, app=None):
    if app and (tc or {}).get("heldout_mode_check", True) is not False:
        try:
            import mode_fields as _MF
            mv = _MF.task_violations(app, sc, tc)
            if mv: return "input_absent_in_mode:%s(%s=%s)" % (mv[0][2], mv[0][3], mv[0][4])
        except Exception: pass
    return GH.validate_scenario(copy.deepcopy(sc), cat, tc)


def filter_units_only(units, only):
    import gapbook as _GB
    only = set(only); names = [u["unit"] for u in units]; pages = {u["page"] for u in units}
    hit = {u["unit"] for u in units if u["unit"] in only or u["page"] in only}
    for o in only - set(names) - pages: hit |= set(_GB.gate_to_gen(o, names))
    return [u for u in units if u["unit"] in hit]


def cmd_single(app, a):
    ctx = Ctx(app); _need_enabled(ctx, "single"); g = ctx.gaps(); gen = Gen(ctx)
    per = int(getattr(a, "per_unit", 0) or cfg3(ctx.tc, "heldout_per_unit"))
    units = [u for u in g["untested"] if not u["exhausted"]]
    if getattr(a, "only", None):
        units = filter_units_only(units, _only_list(a.only))
    if getattr(a, "max_units", 0): units = units[:a.max_units]
    out, bad, logs = [], [], []
    for u in units:
        scs, whys = gen.single(u, per)
        out += scs; logs.append({"key": "unit:" + u["unit"], "cmd": "single", "n": len(scs)})
        if len(scs) < per: bad.append({"unit": u["unit"], "why": "single:%d<%d:%s" % (len(scs), per, ",".join(sorted(set(map(str, whys))))[:200]), "point": "single"})
    n_single = len(out); used_now = collections.defaultdict(set)
    for sc in out:
        for st in sc["steps"]: used_now[st["page"]].update(HC.step_cells(st))
    n_use = 0
    for uc in g["unused_cells"]:
        if uc["kind"] == "effect" or uc["cell"] in used_now.get(uc["page"], set()): continue
        if getattr(a, "only", None) and uc["page"] not in {UK.parse_key(x)[0] for x in _only_list(a.only)}: continue
        key = "use:" + UK.key(uc["page"], uc["cell"])
        if ctx.attempt_log().get(key, 0) >= int(cfg3(ctx.tc, "heldout_max_attempts")): continue
        sc = use_only(gen, uc["page"], uc["cell"]); logs.append({"key": key, "cmd": "single_use", "n": int(bool(sc))})
        if sc:
            out.append(sc); n_use += 1
            for st in sc["steps"]: used_now[st["page"]].update(HC.step_cells(st))
    sp = _write_scenarios(ctx, out, bad); ctx.log_attempts(logs)
    ni = [x for sc in out for x in sc["_meta"]["new_inputs"]]
    rep = {"units": len(units), "scenarios": len(out), "single": n_single, "use_only": n_use, "unused_noneffect_cells": sum(1 for uc in g["unused_cells"] if uc["kind"] != "effect"), "units_with_0": sum(1 for l in logs if not l["n"]), "units_short": len(bad),
           "formats": dict(collections.Counter(x["format"] for x in ni)), "strategies": dict(collections.Counter(x["strategy"].split(":")[0] for x in ni)),
           "trigger_ok": sum(1 for sc in out if sc["_meta"]["trigger_ok"]), "with_new_features": sum(1 for sc in out if any(x.get("new_features") for x in sc["_meta"]["new_inputs"])),
           "new_feature_hist": dict(collections.Counter(f for sc in out for x in sc["_meta"]["new_inputs"] for f in x.get("new_features") or []).most_common(12)), "no_new_input": sum(1 for sc in out if not sc["_meta"]["new_input"]),
           "reject_reasons": dict(collections.Counter(r["why"].split(":", 2)[-1].split(",")[0] for r in bad)), "ts": time.time()}
    json.dump(dict(rep, rejected=bad), open(ctx.P("logs", "heldout_single_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout single: %d 个没测到的功能 → +%d 条单功能新输入候选;另为没用到的非效果格补 %d 条「用到」候选(共 %d 格);格式 %s;触发特征齐全 %d 条,无新输入(功能不吃输入)%d 条;不足 %d 条的功能 %d 个 → %s" % (
        len(units), n_single, n_use, rep["unused_noneffect_cells"], rep["formats"], rep["trigger_ok"], rep["no_new_input"], per, len(bad), os.path.relpath(sp, ctx.app)))

LIFE_TEXT = {"reload": "reload the page", "new": "start a new document", "undo": "undo it", "redo": "redo it"}

class OppGen(Gen):
    def best_rec(self, pg, cell):
        info = self.ctx.units()["info"]; v = info.get((pg, cell)) or {}
        rs = [r for r in v.get("occ") or [] if r["task"] in self.ctx.demo()["raw"]]
        if not rs and cell.startswith("live:"):
            rs = [r for r in self.ctx.demo()["occ"].get(pg) or [] if r["cls"] == "input" and r["op"] == cell[5:] and r["subst"]]
        if not rs:
            rs = [r for r in self.ctx.demo()["occ"].get(pg) or [] if cell in (HC.ctl_key({"op": r["op"], "args": r["args"]}), ctl_ident({"op": r["op"], "args": r["args"]}, self.tc)) or cell in r["cells"]]
        rs = [r for r in rs if r["task"] in self.ctx.demo()["raw"]]
        return sorted(rs, key=lambda r: (-(len(r["subst"]) or len((self.ctx.via_func(r) or {}).get("subst") or [])), r["task"], r["i"]))[0] if rs else None

    def compose(self, pg, parts, check_rec, k=0, extra_after=()):
        ctx = self.ctx; steps, pages, j0 = self.segment(check_rec["task"], check_rec["i"])
        part_ids = {ctl_ident({"op": r["op"], "args": r["args"]}, self.tc) for r in parts}
        pre = [j for j in self.prereq(steps, pages, j0, check_rec["i"]) if ctl_ident(steps[j], self.tc) not in part_ids]
        seq = [copy.deepcopy(steps[j]) for j in pre]; pidx = []
        for r in parts:
            pidx.append(len(seq)); seq.append(copy.deepcopy({"op": r["op"], "args": r["args"]}))
        if check_rec not in parts and not any(r is check_rec for r in parts): seq.append(copy.deepcopy(steps[check_rec["i"]])); ci = len(seq) - 1
        else: ci = pidx[[r is check_rec for r in parts].index(True)] if any(r is check_rec for r in parts) else len(seq) - 1
        for x in extra_after: seq.append(copy.deepcopy(x)); ci = len(seq) - 1
        out = []; new_inputs = []
        for n, st in enumerate(seq):
            args = dict(st.get("args") or {})
            if ctx.step_class(st) == "input":
                label = str(args.get("label") or st.get("op"))
                for kk, (key, (fmt, vals)) in enumerate(sorted(self.new_values(pg, st, label).items())):
                    if not vals: continue
                    val, strat, tr = vals[(k + kk + len(new_inputs)) % len(vals)]; ok, feats = trigger_check(fmt, val, self.all_seen, strat)
                    new_inputs.append({"step": n, "key": key, "value": val, "format": fmt, "strategy": strat, "trigger": tr, "trigger_ok": ok, "trigger_features": feats, "demo_value": args.get(key),
                                       "alt": next((v2 for v2, _, _ in vals if v2 != val), None)})
                    args[key] = val
            out.append({"page": pg, "op": st["op"], "args": args, "check": False})
        return out, pidx, ci, new_inputs

    def lifecycle_step(self, ln):
        spec = (self.ctx.lops or {}).get(ln)
        spec = spec[0] if isinstance(spec, list) and spec else spec
        return {"op": spec.get("op"), "args": dict(spec.get("args") or {})} if isinstance(spec, dict) and spec.get("op") else None

    def make(self, o, k=0):
        ctx = self.ctx; pg = o["page"]; ty = o["type"]; T = self.page_title(pg)
        def lab(c): return c.split(":", 1)[1] if ":" in c else c.replace("_", " ")
        if ty == "A":
            rs = [self.best_rec(pg, c) for c in o["cells"][:2]]
            if not all(rs): return None, "no_demo_rec"
            via = next((ctx.via_func(r) for r in rs[::-1] if ctx.via_func(r)), None)
            chk = via or rs[-1]; steps, pidx, ci, ni = self.compose(pg, rs, chk, k)
            spec = [{"point": "A", "steps": pidx}]; goal = "On %s, set both '%s' and '%s' for your own data, then see what you get." % (T, lab(o["cells"][0]), lab(o["cells"][1]))
            af = self.assert_fields([chk])
        elif ty == "B":
            rs = [self.best_rec(pg, c) for c in o["cells"][:2]]
            if not all(rs): return None, "no_demo_rec"
            steps, pidx, ci, ni = self.compose(pg, rs, rs[-1], k)
            spec = [{"point": "B", "blocks": [[pidx[0], pidx[0]], [pidx[1], pidx[1]]]}]
            goal = "On %s, first %s and then %s on the same data, then see what you get." % (T, self.action_text({"op": rs[0]["op"], "args": rs[0]["args"]}, live=o["cells"][0].startswith("live:")), self.action_text({"op": rs[1]["op"], "args": rs[1]["args"]}, live=o["cells"][1].startswith("live:")))
            af = [f for f in o.get("field") or [] if "/" not in f or f.count("/") == 1][:1] + [f for f in self.assert_fields([rs[-1]]) if f not in (o.get("field") or [])][:2]
        elif ty == "C":
            if o.get("kind") == "undo":
                fr = next((r for r in sorted(ctx.demo()["occ"].get(pg) or [], key=lambda r: -len(r["subst"])) if r["cls"] == "func" and r["subst"] and r["op"] not in ctx.passive_ops | ctx.reset_ops and r["task"] in ctx.demo()["raw"]), None)
                us = self.lifecycle_step("undo")
                if not fr or not us: return None, "no_undo_material"
                steps, pidx, ci, ni = self.compose(pg, [fr], fr, k, extra_after=[us])
                spec = [{"point": "C", "steps": [pidx[0], ci]}]; af = self.assert_fields([fr])
                goal = "On %s, %s on your own data, change your mind and undo it, then see what you get." % (T, self.action_text({"op": fr["op"], "args": fr["args"]}))
            else:
                r = self.best_rec(pg, o["cells"][0])
                if not r: return None, "no_demo_rec"
                via = ctx.via_func(r) if not r["subst"] else None
                steps, pidx, ci, ni = self.compose(pg, [r, r] if o.get("kind") == "repeat" else [r, dict(r)], via or r, k)
                if via is None: ci = pidx[1]
                spec = [{"point": "C", "steps": pidx[:2]}]; af = self.assert_fields([via or r])
                goal = ("On %s, %s twice in a row on your own data, then see what you get." if o.get("kind") == "repeat" else "On %s, %s, then switch it back, then see what you get.") % (T, self.action_text({"op": r["op"], "args": r["args"]}))
        elif ty == "D":
            r = self.best_rec(pg, o["cells"][0])
            if not r: return None, "no_demo_rec"
            steps, pidx, ci, ni = self.compose(pg, [r], r, k)
            ctxs = [x["step"] for x in ni if x["step"] < pidx[0]] or [n for n in range(pidx[0]) if ctx.step_class(steps[n]) in ("input", "func")]
            if not ctxs: return None, "no_context_step"
            spec = [{"point": "D", "steps": ctxs, "target": pidx[0]}]; af = self.assert_fields([r])
            goal = "On %s, first put in your own data, then %s on it, and see what you get." % (T, self.action_text({"op": r["op"], "args": r["args"]}))
        elif ty == "E":
            ls = self.lifecycle_step(o["cells"][0])
            fr = next((r for r in sorted(ctx.demo()["occ"].get(pg) or [], key=lambda r: -len(r["subst"])) if r["subst"] and r["cls"] in ("func", "input") and r["op"] not in ctx.passive_ops | ctx.reset_ops and r["task"] in ctx.demo()["raw"]), None)
            if not ls or not fr: return None, "no_lifecycle_material"
            steps, pidx, ci, ni = self.compose(pg, [fr], fr, k, extra_after=[ls])
            steps[pidx[0]]["check"] = True; steps[pidx[0]]["assert"] = self.assert_fields([fr])
            spec = [{"point": "E", "step": ci}]; af = self.assert_fields([fr])
            goal = "On %s, %s on your own data, %s, then check what is still there." % (T, self.action_text({"op": fr["op"], "args": fr["args"]}, live=fr["cls"] == "input"), LIFE_TEXT.get(o["cells"][0], o["cells"][0]))
        elif ty == "F":
            cp = self.best_rec(pg, o["cells"][0])
            if not cp: return None, "no_demo_rec"
            src, sidx, sci, sni = self.compose(pg, [cp], cp, k)
            for tg in o.get("targets") or []:
                rin = next((r for r in sorted(ctx.demo()["occ"].get(tg) or [], key=lambda r: -len(r["subst"])) if r["cls"] == "input" and r["op"] in ctx.clip_ops and r["task"] in ctx.demo()["raw"]
                            and (r["subst"] or self.next_func(r))), None)
                if not rin: continue
                key = next((kk for kk in ctx.free_keys(tg, rin["op"]) if isinstance(rin["args"].get(kk), str)), None)
                if not key: continue
                fn = None if rin["subst"] else self.next_func(rin)
                tail = [{"page": tg, "op": rin["op"], "args": dict(rin["args"], **{key: "$CLIP"}), "check": False}]
                if fn: tail.append({"page": tg, "op": fn["op"], "args": dict(fn["args"]), "check": False})
                steps = src + tail; ci = len(steps) - 1; af = self.assert_fields([fn or rin]); ni = sni
                up = next((x for x in sni), None)
                if up and up.get("alt"): spec = [{"point": "F", "step": up["step"], "alt": {up["key"]: up["alt"]}}]
                else:
                    spec = [{"point": "F", "drop": [sidx[0]]}]
                goal = "Work on your own data on %s, copy what you get, paste it into %s%s, then see what you get." % (T, self.page_title(tg), (" and %s" % self.action_text(fn)) if fn else "")
                break
            else: return None, "no_target_page"
        else: return None, "type_not_mechanical"
        if not af: return None, "no_assert_field"
        if ty == "C" and any(len({int(i) for i in (sp_.get("steps") or []) if isinstance(i, int)}) < 2 for sp_ in spec if sp_.get("point") == "C"):
            return None, "label_C_needs_ge2_steps"
        steps[ci]["check"] = True; steps[ci]["assert"] = af
        sc = {"goal": goal, "scope": "M" if len({s_["page"] for s_ in steps}) > 1 else "S", "logic_points": [ty], "logic_spec": spec, "steps": steps,
              "why_logic": "interaction opportunity %s (%s)" % (ty, o["key"]), "_plan_point": "opp_%s" % ty, "_plan_page": pg,
              "_meta": {"kind": "opportunity", "type": ty, "opp": o["key"], "assert_fields": af, "new_inputs": ni, "new_input": bool(ni), "trigger_ok": bool(ni) and all(x["trigger_ok"] for x in ni)}}
        why = _validate_sc(ctx.GH, sc, self.cat, self.tc, ctx.app)
        return (None, why) if why else (sc, None)

    def next_func(self, r):
        for x in self.ctx.demo()["seq"].get(r["task"]) or []:
            if x["i"] <= r["i"]: continue
            if x["page"] != r["page"]: return None
            if x["cls"] == "func" and x["subst"] and x["op"] not in self.ctx.passive_ops: return x
        return None

def cmd_opportunities(app, a):
    ctx = Ctx(app); _need_enabled(ctx, "opportunities"); g = ctx.gaps(); tc = ctx.tc
    types = set((getattr(a, "types", None) or "A,B,C,D,E,F,T").split(","))
    per = int(getattr(a, "per_opp", 0) or cfg3(tc, "heldout_per_opp")); cap = int(getattr(a, "max_per_type", 0) or cfg3(tc, "heldout_max_per_type"))
    unsigned = set(g["summary"]["types_unsigned"]); maxa = int(cfg3(tc, "heldout_max_attempts"))
    todo = [o for o in g["opportunities"] if o["type"] in types and not o["signed"] and o.get("attempts_logged", 0) < maxa and (not o["attempted"] or o["type"] in unsigned)]
    todo.sort(key=lambda o: (o["type"] not in unsigned, o["attempted"], o["type"], o["key"]))
    if getattr(a, "via_llm", False):
        GH = ctx.GH; pages = sorted({o["page"] for o in todo if o["type"] in "ABCDE"})
        if pages and types & set("ABCDE"):
            a2 = copy.copy(a); a2.only = ",".join(pages); a2.fresh = False; GH.cmd_cover(app, a2)
        if "F" in types and any(o["type"] == "F" for o in todo):
            a2 = copy.copy(a); a2.chains = max(2, min(cap, sum(1 for o in todo if o["type"] == "F"))); GH.cmd_chains(app, a2)
        if "T" in types and g["deps_missing"]:
            a2 = copy.copy(a); a2.only = ",".join(g["deps_missing"]); GH.cmd_tstate(app, a2)
        ctx.log_attempts([{"key": "opp:" + o["key"], "cmd": "opportunities_llm"} for o in todo])
        print("gen_heldout opportunities --via-llm: 交给 cover(%d 页)/ chains / tstate(%d 条深依赖)" % (len(pages), len(g["deps_missing"]) if "T" in types else 0)); return
    gen = OppGen(ctx); out, bad, logs = [], [], []; n_by = collections.Counter()
    for o in todo:
        if n_by[o["type"]] >= cap: continue
        got = 0; whys = []
        for k in range(per * 3):
            if got >= per: break
            sc, why = gen.make(o, k)
            if sc is None: whys.append(why); continue
            if any(J(x["steps"]) == J(sc["steps"]) for x in out): continue
            out.append(sc); got += 1
        n_by[o["type"]] += got; logs.append({"key": "opp:" + o["key"], "cmd": "opportunities", "n": got})
        if not got: bad.append({"opp": o["key"], "why": "opp:%s" % ",".join(sorted(set(map(str, whys))))[:200], "point": o["type"]})
    sp = _write_scenarios(ctx, out, bad); ctx.log_attempts(logs)
    rep = {"opps_todo": len(todo), "scenarios": len(out), "by_type": dict(collections.Counter(sc["_meta"]["type"] for sc in out)), "failed": len(bad),
           "fail_reasons": dict(collections.Counter(b["why"].split(":", 1)[1].split(",")[0][:40] for b in bad)),
           "deps_missing_need_llm": len(g["deps_missing"]) if "T" in types else 0, "ts": time.time()}
    json.dump(dict(rep, rejected=bad), open(ctx.P("logs", "heldout_opportunities_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout opportunities: 待出题机会 %d(未签下类型优先 %s)→ +%d 条候选 %s;出不了 %d 个 %s;深依赖缺口 %d 条要 --via-llm(tstate)→ %s" % (
        len(todo), sorted(unsigned) or "无", len(out), rep["by_type"], len(bad), rep["fail_reasons"], rep["deps_missing_need_llm"], os.path.relpath(sp, ctx.app)))

ERR_RX = re.compile(r"(error|err$|warn|invalid|alert|message|notice|toast|status|valid)", re.I)
INVALID = {"json": '{"name": "Zoë", "items": [1, 2,, 3], "open": ',  "xml": '<orders><order id="1"><name>Zoë</order>', "html": '<div><p>unclosed <b>bold</div>',
           "number": "12..5e", "numlist": "72 1o1 -5 300", "url": "ht!tp:/ /bad url", "decode_base64": "@@@###!!!", "table": 'a,b\n"unterminated,1\n2',
           "code": "function broken( {\n  return [1, 2;\n", "hexcolor": "#GGZZ11", "bindigits": "10201", "hexbytes": "GZ 4", "numtemplate": "C:abc M:-5 Y: K:"}
SPECIAL = "Tab\there <>\"'\\ % $ { } [ ] ~ ` ^ |  nbsp ​zw ñ"

class RobustGen(Gen):
    def error_fields(self, pg):
        cf = cfg3(self.tc, "heldout_error_fields")
        if cf is not None: return list(cf)
        keys = collections.Counter()
        for r in self.ctx.demo()["occ"].get(pg) or []:
            for f in list(r["subst"]) + list(r["excl"]):
                root = f.split("/")[0]
                if ERR_RX.search(root) and root not in self.ctx.pol.nonvis and not root.startswith("_"): keys[root] += 1
        return [k for k, _ in keys.most_common(2)]

    def targets(self):
        out = []
        for pg, recs in sorted(self.ctx.demo()["occ"].items()):
            for r in recs:
                if r["cls"] != "input" or not self.ctx.free_keys(pg, r["op"]) or r["task"] not in self.ctx.demo()["raw"]: continue
                fn = r if r["subst"] else OppGen.next_func(self, r)
                if fn: out.append((pg, r, fn)); break
        return out

    def make(self, pg, rin, fn, kind):
        ctx = self.ctx; steps, pages, j0 = self.segment(fn["task"], fn["i"]); i_in = rin["i"] if rin["task"] == fn["task"] else None
        key = next((k for k in ctx.free_keys(pg, rin["op"]) if isinstance(rin["args"].get(k), str)), None)
        if not key: return None, "no_free_key"
        seen = self.seen_for(pg, rin["op"], key, {"op": rin["op"], "args": rin["args"]}) or [rin["args"][key]]
        fmt = _detect(seen, pg, str(rin["args"].get("label") or "")); fbase = fmt.split(":")[0]
        if kind == "invalid":
            val = None if fmt in ("text", "case", "encode", "token", "code:md") else (INVALID.get(fmt) or INVALID.get(fbase))
            if val is None: return None, "no_invalid_notion:%s" % fmt
        elif kind == "empty": val = ""
        elif kind == "overlong": val = ((seen[0] if seen else "x") + "\n") * max(1, 2000 // max(1, len(seen[0]) + 1 if seen else 2))
        else: val = SPECIAL
        qk = self.quirk_ok(pg)
        if kind == "special" and not qk(val): val = re.sub(r"[&—–]", " ", val)
        pre = [j for j in self.prereq(steps, pages, j0, fn["i"]) if j != i_in and not (ctx.step_class(steps[j]) == "input" and ctl_ident(steps[j], self.tc) == ctl_ident(rin, self.tc))]
        seq = [copy.deepcopy(steps[j]) for j in pre]; ri = len(seq); seq.append({"op": rin["op"], "args": dict(rin["args"], **{key: val})})
        if fn is not rin: seq.append(copy.deepcopy(steps[fn["i"]]))
        ci = len(seq) - 1; out_f = self.assert_fields([fn])
        if not out_f: return None, "no_out_field"
        f0 = out_f[0]
        if enabled(self.tc):
            props = [{"name": "output_empty", "path": f0, "op": "in", "value": ["", None, []], "behavior": "output_empty"},
                     {"name": "output_unchanged", "path": f0, "op": "unchanged", "value": None, "from_before_step": ri},
                     {"name": "not_echo", "path": f0, "op": "ne", "value": val}]
            props += [{"name": "error_shown:%s" % e, "path": e, "op": "re", "value": r"(?s).*\S.*", "behavior": "error_shown"} for e in self.error_fields(pg)]
        else:
            props = [{"name": "output_empty", "path": f0, "op": "in", "value": ["", None, []]},
                     {"name": "output_unchanged", "path": f0, "op": "eq", "value": "$PROP_UNCHANGED", "from_before_step": ri},
                     {"name": "not_echo", "path": f0, "op": "ne", "value": val}]
            props += [{"name": "error_shown:%s" % e, "path": e, "op": "re", "value": r"(?s).*\S.*"} for e in self.error_fields(pg)]
        demo_v = rin["args"].get(key) if isinstance(rin["args"].get(key), str) and rin["args"].get(key).strip() else (seen[0] if seen else None)
        if not demo_v or demo_v == val: return None, "no_valid_alt"
        sc_steps = [{"page": pg, "op": st["op"], "args": dict(st.get("args") or {}), "check": False} for st in seq]
        sc_steps[ci]["check"] = True; sc_steps[ci]["props"] = props
        sc = {"goal": "On %s, try %s and check how the page handles it." % (self.page_title(pg), {"invalid": "a malformed %s input" % fbase, "empty": "running it on an empty input",
                                                                                                    "overlong": "a very long input (about 2000 characters)", "special": "an input full of special characters"}[kind]),
              "scope": "S", "logic_points": ["F"], "logic_spec": [{"point": "F", "step": ri, "alt": {key: demo_v}, "heldout_role": "robust_input"}], "steps": sc_steps,
              "why_logic": "robustness/boundary (%s): the page must handle it reasonably; judged by property assertions, not wording" % kind,
              "_plan_point": "robust", "_plan_page": pg,
              "_meta": {"kind": "robust", "type": "robust", "unit": UK.key(pg, "live:%s" % rin["op"] if fn is rin else HC.ctl_key({"op": fn["op"], "args": fn["args"]})),
                      "robust_kind": kind, "format": fmt, "props": [p_["name"] for p_ in props], "new_inputs": [{"step": ri, "key": key, "value": val[:80], "format": fmt, "strategy": "robust:%s" % kind, "trigger": "鲁棒性:%s" % kind, "trigger_ok": True}], "new_input": True, "trigger_ok": True}}
        why = _validate_sc(ctx.GH, sc, self.cat, self.tc, ctx.app)
        return (None, why) if why else (sc, None)

def cmd_robust(app, a):
    ctx = Ctx(app); _need_enabled(ctx, "robust")
    if getattr(a, "resolve", False): return robust_resolve(ctx, a)
    if not cfg3(ctx.tc, "heldout_robust") and not getattr(a, "force", False):
        print("gen_heldout robust: tier_config.heldout_robust 未开(可选类别;开了或加 --force 才出题)"); return
    gen = RobustGen(ctx); out, bad, logs = [], [], []
    tg = gen.targets()
    if getattr(a, "only", None): tg = [x for x in tg if x[0] in set(a.only.split(","))]
    for pg, rin, fn in tg:
        for kind in cfg3(ctx.tc, "heldout_robust_kinds"):
            key = "robust:%s:%s" % (pg, kind)
            if ctx.attempt_log().get(key, 0) >= int(cfg3(ctx.tc, "heldout_max_attempts")): continue
            sc, why = gen.make(pg, rin, fn, kind); logs.append({"key": key, "cmd": "robust", "n": int(bool(sc))})
            if sc: out.append(sc)
            else: bad.append({"page": pg, "why": "robust:%s:%s" % (kind, why), "point": "robust"})
    sp = _write_scenarios(ctx, out, bad); ctx.log_attempts(logs)
    print("gen_heldout robust: %d 个输入类功能 → +%d 条鲁棒性候选 %s;出不了 %d(%s)→ %s;probe_states 之后跑 robust --resolve" % (
        len(tg), len(out), dict(collections.Counter(sc["_meta"]["robust_kind"] for sc in out)), len(bad), dict(collections.Counter(b["why"].split(":")[2] for b in bad)), os.path.relpath(sp, ctx.app)))

def robust_resolve(ctx, a):
    import oracle_contract as OC
    OC.use_app(ctx.app); OC.heldout_process()
    cp = ctx.P(getattr(a, "ledger_from", None) or "tasks/heldout_candidates.json"); raw = jload(cp, []); C = tasks_of(raw); n_ok = n_bad = n_wait = 0
    for t in C:
        if t.get("heldout_kind") != "robust" or t.get("inj_of"): continue
        RS = [R for R in ctx.GH.probe_runs(ctx.P_, t["id"]) if len(R) == len(t["clean_steps"]) + 1]
        if len(RS) < 2: n_wait += 1; continue
        keep = []; names = []
        for tt in t["tests"]:
            if not tt.get("heldout_property"): keep.append(tt); continue
            x = tt["logic"][0]
            if x.get("value") == "$PROP_UNCHANGED":
                vs = {J(OC.get_path(R[int(x["from"])], x["path"])) for R in RS} | {J(OC.get_path(R[int(x["at"])], x["path"])) for R in RS}
                if len(vs) != 1 or OC.get_path(RS[0][int(x["at"])], x["path"]) in (None, "", [], {}): continue
                x["value"] = OC.get_path(RS[0][int(x["at"])], x["path"])
            if x.get("op") == "unchanged":
                if any(OC.get_path(R[int(x["at"])], x["path"]) in (None, "", [], {}) for R in RS): continue
            ok = all(OC.eval_assert(g, {"snap": R[int(g.get("from", int(g["at"]) - 1))], "show": set()}, {"snap": R[int(g["at"])], "show": set()}) for R in RS for g in tt["gate"] + tt["logic"])
            if ok: keep.append(tt); names.append(tt["heldout_property"])
        t["tests"] = keep; t["robust_props"] = names
        if enabled(ctx.tc):
            t["robust_resolved"] = any(any(y.get("behavior") for y in tt.get("logic") or []) for tt in keep if tt.get("heldout_property"))
        else:
            t["robust_resolved"] = any(n != "not_echo" for n in names) and any(tt.get("heldout_property") == "not_echo" or any(y.get("op") == "ne" for y in tt["logic"]) for tt in keep)
        n_ok += t["robust_resolved"]; n_bad += not t["robust_resolved"]
    if not getattr(a, "dry_run", False):
        os.makedirs(ctx.P("logs"), exist_ok=True)
        json.dump(raw, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout robust --resolve: 解出性质 %d 条,解不出(原站没有合理的可断言处理)%d 条,缺两趟真机 %d 条" % (n_ok, n_bad, n_wait))


def cmd_split_struct(app, a):
    ctx = Ctx(app); _need_enabled(ctx, "split-struct")
    if ctx.tc.get("struct_split") is False: print("gen_heldout split-struct: tier_config.struct_split = false → skip"); return 0
    import split_struct as SS
    lf = getattr(a, "ledger_from", None) or "tasks/heldout_candidates.json"
    out = os.path.join(app, "logs", "heldout", "split_struct_%s.json" % time.strftime("%Y%m%d%H%M%S"))
    res = SS.run(app, ledger=lf, out=out, in_place=bool(getattr(a, "apply", False)))
    print("gen_heldout split-struct: %s → %s" % (json.dumps(res["summary"], ensure_ascii=False), os.path.relpath(out, app)))
    return 0

