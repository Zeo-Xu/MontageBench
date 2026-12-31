#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, copy, hashlib, importlib.util, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_VERSION = "1.0.0"
import forge_paths as _FP
G2_GATES = _FP.LIB
SUBST = ("derived", "persist", "offview", "property")
GT_CLASSES = ("shell", "static", "echo")
STRONG_OPS = ("eq", "set_eq", "multiset", "set")
LENRE_OPS = ("len_eq", "len_chars", "len_lines", "len_items", "re")
TARGET_RATE = 0.05

NULL_VARIANTS = ["null_init", "null_empty", "null_keepctl", "null_rawctl"]
ECHO_VARIANTS = ["echo_nl", "echo_space", "echo_concat", "echo_last", "echo_first", "echo_all_nl", "echo_keepctl", "echo_count", "echo_rawctl"]
CANON = {"null": "null_init", "echo": "echo_nl"}


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def sha8(p):
    try: return hashlib.sha256(open(p, "rb").read()).hexdigest()[:8]
    except Exception: return None


def find_gates(arg=None):
    if arg and os.path.exists(os.path.join(arg, "judge.py")): return os.path.abspath(arg)
    return _FP.LIB


def load_gates(gdir):
    if gdir not in sys.path: sys.path.insert(0, gdir)
    import comparators as CMPR
    import judge as JV
    import heldout_gate as HG
    try:
        import oracle_contract as OCL
    except Exception:
        OCL = None
    return CMPR, JV, HG, OCL


def heldout_keys(pack):
    L = {t["id"]: t for t in (jload(os.path.join(pack, "tasks", "ledger.json"), []) or []) if isinstance(t, dict) and t.get("id")}
    man = jload(os.path.join(pack, "tasks", "manifest.json"), {}) or {}
    dp = os.path.join(pack, "tasks", "DEFERRED.txt")
    deferred = set(l.split()[0] for l in open(dp, encoding="utf-8") if l.strip() and not l.startswith("#")) if os.path.exists(dp) else set()
    import demos as _DM
    demos = _DM.final_ids(pack)
    keys = {}
    rows = man.get("tasks") if isinstance(man, dict) else None
    if rows is None:
        rows = [{"id": t, "tests": [x["id"] for x in L[t].get("tests") or []]} for t in L]
    for m in rows:
        tid = m["id"]
        if tid in deferred or tid not in L: continue
        t = L[tid]; keep = set(m.get("tests") or [])
        tests = [x for x in t.get("tests") or [] if x["id"] in keep and x.get("rt") == "valid"]
        if not tests: continue
        if tid in demos and not t.get("twin_of"): continue
        keys[tid] = {"id": tid, "n_steps": len(t.get("clean_steps") or []), "tests": tests}
    return L, keys, (man.get("manifest_sha") if isinstance(man, dict) else None)


def set_path(snap, path, val, ABSENT):
    ks = [k for k in str(path).split("/")]
    r = ks[0]
    if len(ks) == 1:
        if val is ABSENT: snap.pop(r, None)
        else: snap[r] = copy.deepcopy(val)
        return
    root = copy.deepcopy(snap.get(r)) if isinstance(snap.get(r), (dict, list)) else {}
    cur = root
    for i, k in enumerate(ks[1:-1], 1):
        nxt = None
        if isinstance(cur, dict): nxt = cur.get(k)
        elif isinstance(cur, list):
            try: j = int(k); nxt = cur[j] if -len(cur) <= j < len(cur) else None
            except ValueError: nxt = None
        if not isinstance(nxt, (dict, list)):
            nxt = {}
            if isinstance(cur, dict): cur[k] = nxt
            elif isinstance(cur, list):
                try:
                    j = int(k)
                    if -len(cur) <= j < len(cur): cur[j] = nxt
                    else:
                        while len(cur) <= j: cur.append(None)
                        cur[j] = nxt
                except ValueError: return
        cur = nxt
    last = ks[-1]
    if isinstance(cur, dict):
        if val is ABSENT: cur.pop(last, None)
        else: cur[last] = copy.deepcopy(val)
    elif isinstance(cur, list):
        try: j = int(last)
        except ValueError: return
        if val is ABSENT:
            if -len(cur) <= j < len(cur): cur.pop(j)
        else:
            while len(cur) <= j: cur.append(None)
            cur[j] = copy.deepcopy(val)
    snap[r] = root


def type_empty(ref):
    if isinstance(ref, bool): return False
    if isinstance(ref, (int, float)): return 0
    if isinstance(ref, str): return ""
    if isinstance(ref, list): return []
    if isinstance(ref, dict): return {}
    return None


def ref_kind(ref):
    if isinstance(ref, bool): return "bool"
    if isinstance(ref, (int, float)): return "num"
    if isinstance(ref, str): return "str"
    if isinstance(ref, list): return "strlist" if all(isinstance(x, str) for x in ref) else "list"
    if isinstance(ref, dict): return "dict"
    return "none"


class Calib(object):
    def __init__(self, app, pack=None, gates=None, overrides=None, tasks=None, log=None):
        self.app = os.path.abspath(app); self.pack = os.path.abspath(pack or app)
        self.say = log or (lambda *_: None)
        self.gdir = find_gates(gates)
        self.CMPR, self.JV, self.HG, self.OCL = load_gates(self.gdir)
        self.L, self.keys, self.manifest_sha = heldout_keys(self.pack)
        if tasks: self.keys = {t: k for t, k in self.keys.items() if t in set(tasks)}
        self.tc = jload(os.path.join(self.pack, "tier_config.json"), {}) or {}
        try:
            import heldout_common as _HCn; _HCn.norm_tc(self.tc)
        except Exception: pass
        self.ctx = self.HG.AppCtx(self.pack, self.tc, ledger=list(self.L.values()))
        self.ctx.runs = self._runs
        self._rcache = {}
        self.overrides = overrides or {}
        self.decls = self.CMPR.FieldDecls(self.tc, self.overrides)
        if self.OCL is not None:
            try: self.OCL.use_app(self.pack)
            except Exception: self.OCL = None
        r = self.tc.get("reload_op")
        self.reload_ops = {r} if isinstance(r, str) else ({r.get("op")} if isinstance(r, dict) and r.get("op") else {"reload"})
        lraw = self.tc.get("lifecycle_ops")
        lo = lraw.get("reload") if isinstance(lraw, dict) else (["reload"] if (lraw == "reload" or (isinstance(lraw, list) and "reload" in lraw)) else None)
        for x in (lo if isinstance(lo, list) else [lo] if lo else []):
            if isinstance(x, dict) and x.get("op"): self.reload_ops.add(x["op"])
            elif isinstance(x, str) and x: self.reload_ops.add(x)
        self.quote_rx = self.JV.QUOTE_OPS_RX
        self._gt = {}; self._cls = {}
        self.setting_ops = set(self.JV.setting_ops_of(self.tc))
        self.kept = None; self.kept_src = None

    def use_adjudicated(self, path):
        J = jload(path, {}) or {}
        conds = list((J.get("conds") or {}).keys())
        if not conds: raise SystemExit("--adjudicated 文件里没有 conds: %s" % path)
        sets = []
        for c in conds:
            kl = J["conds"][c].get("kept_logic") or {}
            sets.append({t: frozenset((x["test"], x["idx"]) for x in v) for t, v in kl.items()})
        tids = set().union(*[set(x) for x in sets])
        self.kept = {t: frozenset.intersection(*[x.get(t, frozenset()) for x in sets]) for t in tids}
        self.kept_src = {"path": os.path.abspath(path), "sha8": sha8(path), "conds": conds, "combine": "intersection",
                         "identical_across_conds": all(x == sets[0] for x in sets[1:]),
                         "tasks_differing": sorted(t for t in tids if len({x.get(t) for x in sets}) > 1)}

    def key_of(self, tid):
        key = self.keys[tid]
        if self.kept is None: return key
        ks = self.kept.get(tid)
        if ks is None: return key
        tests = []
        for tt in key["tests"]:
            lg = [a for i, a in enumerate(tt.get("logic") or []) if (tt["id"], i) in ks]
            if lg: tests.append(dict(tt, logic=lg))
        return dict(key, tests=tests)

    def _runs(self, tid):
        if tid in self._rcache: return self._rcache[tid]
        out = []
        for base in (self.pack, self.app):
            for d in ("oracle_generation_probe", "oracle_generation"):
                o = jload(os.path.join(base, d, tid + ".json"))
                if not o: continue
                rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
                if rs: out = rs; break
            if out: break
        self._rcache[tid] = out
        return out

    def gt_states(self, tid):
        if tid not in self._gt:
            st = None
            for base in (self.pack, self.app):
                o = jload(os.path.join(base, "oracle_generation", tid + ".json"))
                if o and o.get("runs"):
                    st = [s if isinstance(s, dict) else {} for s in (o["runs"][0].get("states") or [])]
                    if st: break
            if not st: st = (self._runs(tid) or [None])[0]
            self._gt[tid] = st
        return self._gt[tid]

    def classify(self, tid, path, step):
        k = (tid, path, step)
        if k not in self._cls:
            S = (self._runs(tid) or [[]])[0]; steps = self.L[tid].get("clean_steps") or []
            c = self.ctx.classify(S, steps, path, step) if S else {"cls": "unknown", "aux": self.ctx.is_aux(path)}
            self._cls[k] = c
        return self._cls[k]

    def literals(self, tid, step):
        steps = self.L[tid].get("clean_steps") or []
        start = 0
        for k in range(1, min(step, len(steps)) + 1):
            if (steps[k - 1] or {}).get("op") in self.reload_ops: start = k
        typed, alls = [], []
        for k in range(start + 1, min(step, len(steps)) + 1):
            st = steps[k - 1] or {}
            strs, _ = self.ctx.own_literals(st)
            strs = [s for s in strs if isinstance(s, str) and s.strip()]
            if self.ctx.is_input(st): typed += strs
            alls += strs
        return typed, alls

    def reload_between(self, tid, w, at):
        steps = self.L[tid].get("clean_steps") or []
        return any((steps[k - 1] or {}).get("op") in self.reload_ops for k in range((w or 0) + 1, at + 1) if 0 < k <= len(steps))

    def field_model(self, tid, path, step):
        k = ("fm", tid, path, step)
        if k in self._cls: return self._cls[k]
        dk = None
        c = self.classify(tid, path, step)
        cls = c.get("cls"); w = c.get("writer")
        steps = self.L[tid].get("clean_steps") or []
        wop = str((steps[w - 1] if w and 0 < w <= len(steps) else {}).get("op") or "")
        reopen = None
        if cls in SUBST and self.JV.is_setting_root(str(path).split("/")[0], self.tc) and (wop in self.setting_ops or "setting" in wop.lower()):
            cls = "setting_readback"
            mode = "stub" if self.reload_between(tid, w, step) else "gt"
            try:
                import heldout_gate as _HG
                reopen = _HG.readback_distance(self.tc, steps, w, step, self.reload_ops) if (w and not _HG.is_open_op(self.tc, wop)) else None
                if not reopen and w:
                    w0 = _HG.reopen_source(self.tc, steps, w, self.setting_ops)
                    if w0 and _HG.readback_distance(self.tc, steps, w0, step, self.reload_ops):
                        G = self.gt_states(tid); R5 = self.CMPR.read5
                        if G and w0 < len(G) and step < len(G) and self.HG.same(R5(G[w0], path), R5(G[step], path)): reopen = "reopen"
            except Exception:
                reopen = None
            if reopen: cls = "persist"; mode = "stub"
            dk = self.display_changed(tid, path, step)
            if dk is not None:
                cls = "persist" if self.reload_between(tid, dk, step) else "derived"
                mode = "stub" if cls == "persist" else "gt"
        else:
            mode = "gt" if cls in GT_CLASSES else "stub"
        keep = bool(cls == "persist" and not self.reload_between(tid, dk if dk is not None else w, step))
        if reopen and dk is None: keep = False
        fm = {"cls": cls, "cls_raw": c.get("cls"), "aux": bool(c.get("aux")), "mode": mode, "persist_keep": keep, "writer": w, "writer_op": wop}
        if reopen and dk is None: fm["readback_after"] = reopen
        self._cls[k] = fm
        return fm

    DISPLAY_RX = re.compile(r"(?i)^(unit|units|label|format|fmt|currency|symbol)_|_(unit|units|label|format|fmt|currency|symbol)$|currencysymbol")

    def display_changed(self, tid, path, step):
        if self.tc.get("stub_calib_display_changed", True) is False: return None
        r = str(path).split("/")[0]
        try:
            import aux_mislabel as _AM
            disp = _AM.is_display_field(r, self.tc, getattr(self.ctx, "aux", ()))
        except Exception:
            disp = bool(self.DISPLAY_RX.search(r) or r in set(self.tc.get("stub_calib_display_fields") or []) or self.ctx.is_aux(r))
        if not disp: return None
        k = ("disp", tid, path, step)
        if k in self._cls: return self._cls[k]
        out = None
        try:
            import aux_mislabel as AM
            ok, c = AM.changed_by_task(self.ctx, self.L[tid], path, step)
            if ok:
                S = (self._runs(tid) or [[]])[0]; G = [self.HG.get_path(x, path) for x in S[:step + 1]]
                fin = G[-1] if G else None
                out = next((j for j in range(1, len(G)) if self.HG.same(G[j], fin) and not self.HG.same(G[j - 1], fin)), c.get("writer"))
        except Exception:
            out = None
        self._cls[k] = out
        return out

    def value(self, variant, tid, path, step, ref):
        R5 = self.CMPR.read5; ABSENT = self.CMPR.ABSENT
        G = self.gt_states(tid)
        gi = max(0, min(step, len(G) - 1))
        gt = R5(G[gi], path) if G[gi] else ABSENT
        if gt is self.CMPR.UNREAD: gt = ABSENT
        if variant == "gt": return gt
        fm = self.field_model(tid, path, step)
        if fm["mode"] == "gt": return gt
        init = R5(G[0], path) if G[0] else ABSENT
        if init is self.CMPR.UNREAD: init = ABSENT
        kind = ref_kind(ref)
        if variant == "echo_rawctl" and not (fm.get("writer") and kind == "str"): variant = "echo_nl"
        if variant == "null_init": return init
        if variant == "null_empty": return type_empty(ref)
        if variant == "null_keepctl": return gt if fm["persist_keep"] else init
        if variant in ("null_rawctl", "echo_rawctl"):
            w = fm.get("writer"); steps = self.L[tid].get("clean_steps") or []
            if w and 0 < w <= len(steps) and self.ctx.is_input(steps[w - 1]) and kind == "str" and not self.reload_between(tid, w, step):
                prev = R5(G[max(0, min(w - 1, len(G) - 1))], path) if G[max(0, min(w - 1, len(G) - 1))] else ABSENT
                prev = prev if isinstance(prev, str) else ""
                lits = [x for x in self.ctx.own_literals(steps[w - 1])[0] if isinstance(x, str)]
                return prev + "".join(lits)
            if variant == "null_rawctl": return init
            variant = "echo_nl"
        typed, alls = self.literals(tid, step)
        if variant == "echo_keepctl" and fm["persist_keep"]: return gt
        if kind == "str":
            if variant == "echo_all_nl": return "\n".join(alls) if alls else init
            if not typed: return init
            return {"echo_nl": "\n".join(typed), "echo_space": " ".join(typed), "echo_concat": "".join(typed), "echo_last": typed[-1],
                    "echo_first": typed[0], "echo_keepctl": "\n".join(typed), "echo_count": "\n".join(typed)}[variant]
        if kind == "strlist":
            if variant == "echo_all_nl": return list(alls) if alls else init
            if not typed: return init
            if variant == "echo_last": return [typed[-1]]
            if variant == "echo_first": return [typed[0]]
            return list(typed)
        if kind == "num":
            if variant == "echo_count": return len(typed)
            if variant == "echo_last" and typed and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", typed[-1]):
                x = typed[-1].strip(); return float(x) if "." in x else int(x)
            return init
        return init

    def needed(self, tid, key):
        n = key["n_steps"]; need = collections.defaultdict(set); ref = {}
        for t in key["tests"]:
            for kind in ("gate", "logic"):
                for a in t.get(kind) or []:
                    p = a.get("path")
                    if not p: continue
                    i = max(1, min(int(a.get("at", 1)), n)); need[i].add(p)
                    if a.get("kind") in ("flip",) or a.get("op") == "unchanged":
                        j = max(0, min(int(a.get("from", i - 1)), i - 1)); need[j].add(p)
                    v = a.get("value")
                    if a.get("kind") == "value" and a.get("op", "eq") in STRONG_OPS + ("ne", "prefix", "contains", "not_contains") and v not in (None, "", [], {}):
                        ref.setdefault(p, v)
        return need, ref

    def reads(self, tid, key, variant):
        G = self.gt_states(tid); n = key["n_steps"]
        need, ref0 = self.needed(tid, key)
        R5 = self.CMPR.read5; ABSENT = self.CMPR.ABSENT
        def snap(i):
            s = dict(G[max(0, min(i, len(G) - 1))] or {})
            if variant == "gt": return s
            for p in sorted(need.get(i) or [], key=lambda x: (x.count("/"), x)):
                r = ref0.get(p)
                if r is None:
                    g = R5(G[max(0, min(i, len(G) - 1))], p) if G[max(0, min(i, len(G) - 1))] else ABSENT
                    r = None if self.CMPR.is_state(g) else g
                    if r is None:
                        g0 = R5(G[0], p) if G[0] else ABSENT
                        r = None if self.CMPR.is_state(g0) else g0
                set_path(s, p, self.value(variant, tid, p, i, r), ABSENT)
            return s
        steps = self.L[tid].get("clean_steps") or []
        return {"task": tid, "snap0": snap(0), "per_step": [{"index": i - 1, "op": (steps[i - 1] if i - 1 < len(steps) else {}).get("op"), "E": True, "snap": snap(i)} for i in range(1, n + 1)]}

    def rel_expected(self, a, after):
        if self.OCL is not None and hasattr(self.OCL, "_rel_expected"):
            try: return self.OCL._rel_expected(a, after)
            except Exception: return a.get("value")
        return a.get("value")

    def judge(self, tid, key, res):
        quote = any(self.quote_rx.search(str(s.get("op") or "")) for s in self.L[tid].get("clean_steps") or [])
        tr, rows = self.JV.judge_task5(res, key, None, self.decls, self.rel_expected, None, quote)
        st = self.JV.task_eval5(rows, tr)[0]
        return tr, rows, st

    def strong(self, a, test):
        if a.get("kind") not in (None, "value") or not a.get("path"): return False
        op = a.get("op", "eq"); v = a.get("value")
        if op in STRONG_OPS: return v not in (None, "", [], {})
        if op == "prefix": return isinstance(v, str) and (len(v) >= 8 or "\n" in v)
        if op == "in": return isinstance(v, list) and bool(v) and all(x not in (None, "", [], {}) for x in v)
        if op in LENRE_OPS:
            same = [x for x in test.get("logic") or [] if x.get("path") == a.get("path") and x.get("op") in LENRE_OPS]
            return len(same) >= 2
        return False

    def substantive(self, tid, key, a, test):
        n = key["n_steps"]; at = max(1, min(int(a.get("at", 1)), n))
        if test.get("heldout_property") and a.get("kind") in (None, "value") and a.get("path") and self.ctx.assertable(a["path"]):
            return True, {"cls": "property", "aux": False}
        if not self.strong(a, test):
            try:
                import aux_mislabel as _AM
                if _AM.empty_eq_ok(a, self.L.get(tid), self.ctx) is not True: return False, None
            except Exception: return False, None
        if a.get("op") in LENRE_OPS and hasattr(self.ctx, "is_random") and not self.ctx.is_random(a["path"], tid, at):
            return False, None
        fm = self.field_model(tid, a["path"], at)
        return (fm["cls"] in SUBST and not fm["aux"]) or (fm["cls"] == "unknown" and not fm["aux"]), fm

    def run_task(self, tid, keep_reads=False):
        key = self.key_of(tid); t = self.L[tid]
        G = self.gt_states(tid)
        if not G: return {"task": tid, "no_gt": True}
        if not key["tests"]:
            return {"task": tid, "robust": bool(self.HG.is_robust(t)), "heldout_type": t.get("heldout_type"), "status": {}, "asserts": [], "n_asserts": 0, "n_subst": 0,
                    "n_kill_both": 0, "n_kill_echo": 0, "n_kill_null": 0, "ok": True, "removed_by_adjudication": True,
                    "killers_struct_only": False, "killers_variant_sensitive": False}
        out = {"task": tid, "robust": bool(self.HG.is_robust(t)), "heldout_type": t.get("heldout_type"), "status": {}, "reads": {} if keep_reads else None}
        rows_by_var = {}
        for var in ["gt"] + NULL_VARIANTS + ECHO_VARIANTS:
            res = self.reads(tid, key, var)
            tr, rows, st = self.judge(tid, key, res)
            out["status"][var] = st if st in (0, 1, None) else str(st)
            rows_by_var[var] = rows
            if keep_reads: out["reads"][var] = res
        base = rows_by_var["gt"]
        tests = {(tpos, tt["id"]): tt for tpos, tt in enumerate(key["tests"])}
        asserts = []; need, ref0 = self.needed(tid, key)
        for i, r in enumerate(base):
            a = r["assert"]; test = tests[(r["tpos"], r["test"])]
            rec = {"test": r["test"], "kind": r["kind"], "idx": r["idx"], "path": a.get("path"), "op": a.get("op", a.get("kind")), "at": r["step"],
                   "gt": r["v_raw"] if "v_raw" in r else r["v"]}
            for var in NULL_VARIANTS + ECHO_VARIANTS:
                x = rows_by_var[var][i]; vv = x.get("v_raw", x["v"])
                rec[var] = vv if vv in (True, False) else "ERROR"
            if r["kind"] == "logic":
                sub, fm = self.substantive(tid, key, a, test)
                rec["subst"] = bool(sub)
                if fm: rec.update(cls=fm.get("cls"), aux=fm.get("aux"), persist_keep=fm.get("persist_keep"), writer_op=fm.get("writer_op"))
                else:
                    fm2 = self.field_model(tid, a["path"], r["step"]) if a.get("path") else {"cls": "reach"}
                    rec.update(cls=fm2.get("cls"), aux=fm2.get("aux"))
                rec["fails_null"] = all(rec[v] is False for v in NULL_VARIANTS)
                rec["fails_echo"] = all(rec[v] is False for v in ECHO_VARIANTS)
                rec["null_pass_by"] = [v for v in NULL_VARIANTS if rec[v] is True]
                rec["echo_pass_by"] = [v for v in ECHO_VARIANTS if rec[v] is True]
                rk = ref_kind(ref0.get(a.get("path")) if a.get("path") in ref0 else a.get("value"))
                rec["ref_kind"] = rk
                rec["struct_dependent"] = bool(rec["subst"] and rk in ("num", "bool", "dict", "list", "none") and rec.get("cls") != "property")
            asserts.append(rec)
        for stub, vars_ in (("null", NULL_VARIANTS), ("echo", ECHO_VARIANTS)):
            syn = []
            for i, r in enumerate(base):
                rr = dict(r); vs = [rows_by_var[v][i]["v"] for v in vars_]
                rr["v"] = True if any(x is True for x in vs) else (False if all(x is False for x in vs) else "ERROR")
                syn.append(rr)
            tr = {"per_step": [{"E": True}] * key["n_steps"]}
            st = self.JV.task_eval5(syn, tr)[0]
            out["status"][stub + "_any"] = st if st in (0, 1, None) else str(st)
        subst = [x for x in asserts if x.get("subst")]
        both = [x for x in subst if x["fails_null"] and x["fails_echo"]]
        echo_k = [x for x in subst if x["fails_echo"]]
        ok = bool(echo_k) if out["robust"] else bool(both)
        out.update(n_asserts=len(asserts), n_subst=len(subst), n_kill_both=len(both), n_kill_echo=len(echo_k),
                   n_kill_null=sum(1 for x in subst if x["fails_null"]), ok=ok,
                   killers_struct_only=bool(both) and all(x["struct_dependent"] for x in both),
                   killers_variant_sensitive=bool(both) and all(x["null_pass_by"] or x["echo_pass_by"] for x in both))
        if not ok:
            if not subst: typ = "no_substantive"
            elif out["robust"]: typ = "robust_echo_passes"
            else:
                cats = set("both_pass" if (not x["fails_null"] and not x["fails_echo"]) else ("null_passes" if not x["fails_null"] else "echo_passes") for x in subst)
                typ = cats.pop() if len(cats) == 1 else "mixed"
            out["reject_type"] = typ
            out["reject_reason"] = "; ".join("%s %s@%s %s(cls=%s; null过:%s; echo过:%s)" % (x["test"], x["path"], x["at"], x["op"], x.get("cls"),
                                             ",".join(x["null_pass_by"]) or "-", ",".join(x["echo_pass_by"]) or "-") for x in subst[:6]) or "没有实质断言"
        out["asserts"] = asserts
        return out

    def run(self, keep_reads=False):
        per = {}; t0 = time.time()
        for k, tid in enumerate(sorted(self.keys)):
            try: per[tid] = self.run_task(tid, keep_reads)
            except Exception as ex:
                import traceback
                per[tid] = {"task": tid, "error": repr(ex), "trace": traceback.format_exc()[-1500:]}
            if (k + 1) % 50 == 0: self.say("  %d/%d 题(%.0fs)" % (k + 1, len(self.keys), time.time() - t0))
        return per


def rate(xs):
    xs = [x for x in xs if x in (0, 1)]
    return (round(sum(xs) / len(xs), 4) if xs else None), len(xs)


def summarize(C, per):
    tids = [t for t in sorted(per) if not per[t].get("no_gt") and not per[t].get("error") and not per[t].get("removed_by_adjudication")]
    nonrob = [t for t in tids if not per[t]["robust"]]; rob = [t for t in tids if per[t]["robust"]]
    S = {"n_heldout": len(per), "n_simulated": len(tids), "no_gt": [t for t in per if per[t].get("no_gt")],
         "errors": {t: per[t]["error"] for t in per if per[t].get("error")}, "n_robust": len(rob),
         "removed_by_adjudication": [t for t in sorted(per) if per[t].get("removed_by_adjudication")]}
    S["gt_selfcheck"] = {"pass_rate": rate([per[t]["status"]["gt"] for t in tids])[0],
                         "fail_tasks": [t for t in tids if per[t]["status"]["gt"] == 0],
                         "removed_or_error": [t for t in tids if per[t]["status"]["gt"] not in (0, 1)]}
    pr = {}
    for stub, vars_ in (("null", NULL_VARIANTS), ("echo", ECHO_VARIANTS)):
        pool = tids if stub == "echo" else nonrob
        byv = {v: rate([per[t]["status"][v] for t in pool]) for v in vars_}
        best = max(vars_, key=lambda v: (byv[v][0] or 0))
        pr[stub] = {"canonical_variant": CANON[stub], "canonical": byv[CANON[stub]][0], "n": byv[CANON[stub]][1],
                    "best_variant": best, "best": byv[best][0], "any_variant_upper": rate([per[t]["status"][stub + "_any"] for t in pool])[0],
                    "by_variant": {v: byv[v][0] for v in vars_},
                    "passing_tasks_canonical": [t for t in pool if per[t]["status"][CANON[stub]] == 1],
                    "passing_tasks_any": [t for t in pool if per[t]["status"][stub + "_any"] == 1],
                    "target_le": TARGET_RATE, "meets_target": (byv[best][0] or 0) <= TARGET_RATE}
    if rob:
        pr["null_robust_separate"] = {"canonical": rate([per[t]["status"][CANON["null"]] for t in rob])[0], "any_variant_upper": rate([per[t]["status"]["null_any"] for t in rob])[0], "n": len(rob)}
    S["pass_rate"] = pr
    rej = [t for t in tids if not per[t]["ok"]]
    S["rejected"] = [{"task": t, "type": per[t]["reject_type"], "robust": per[t]["robust"], "heldout_type": per[t]["heldout_type"], "reason": per[t]["reject_reason"]} for t in rej]
    S["n_rejected"] = len(rej); S["reject_rate"] = round(len(rej) / len(tids), 4) if tids else None
    S["reject_types"] = dict(collections.Counter(per[t]["reject_type"] for t in rej))
    S["reject_by_heldout_type"] = dict(collections.Counter(str(per[t]["heldout_type"]) for t in rej))
    fld = collections.Counter(); pat = collections.Counter()
    for t in rej:
        for x in per[t]["asserts"]:
            if not x.get("subst"): continue
            fld[str(x["path"]).split("/")[0]] += 1
            why = ("null:" + "+".join(x["null_pass_by"]) if x["null_pass_by"] else "") + (" echo:" + "+".join(x["echo_pass_by"]) if x["echo_pass_by"] else "")
            pat["%s/%s %s" % (x.get("cls"), x["ref_kind"], why.strip() or "fails_both")] += 1
    S["reject_subst_fields"] = dict(fld.most_common(30)); S["reject_subst_patterns"] = dict(pat.most_common(30))
    S["retained_struct_only"] = [t for t in tids if per[t]["ok"] and per[t]["killers_struct_only"]]
    S["retained_variant_sensitive"] = [t for t in tids if per[t]["ok"] and per[t]["killers_variant_sensitive"]]
    A = [x for t in tids for x in per[t]["asserts"] if x["kind"] == "logic"]
    sub = [x for x in A if x.get("subst")]
    S["asserts"] = {"logic": len(A), "subst": len(sub), "subst_fail_null": sum(1 for x in sub if x["fails_null"]),
                    "subst_fail_echo": sum(1 for x in sub if x["fails_echo"]), "subst_fail_both": sum(1 for x in sub if x["fails_null"] and x["fails_echo"]),
                    "subst_struct_dependent": sum(1 for x in sub if x["struct_dependent"]),
                    "subst_cls": dict(collections.Counter(x.get("cls") for x in sub)),
                    "logic_cls": dict(collections.Counter(x.get("cls") for x in A)),
                    "subst_ref_kind": dict(collections.Counter(x["ref_kind"] for x in sub))}
    return S


def check(app, pack=None, gates=None, tasks=None, overrides=None, log=None, adjudicated=None):
    C = Calib(app, pack, gates, overrides, tasks, log)
    if adjudicated: C.use_adjudicated(adjudicated)
    per = C.run()
    S = summarize(C, per)
    return {"ok": not S["rejected"], "rejected": S["rejected"], "summary": S, "per_task": per, "meta": meta(C)}


def rejected_tasks(app, pack=None, gates=None, tasks=None):
    return [x["task"] for x in check(app, pack, gates, tasks)["rejected"]]


def meta(C):
    return {"tool": "stub_calib.py", "tool_version": TOOL_VERSION, "tool_sha8": sha8(os.path.abspath(__file__)), "app": C.app, "pack": C.pack,
            "manifest_sha": C.manifest_sha, "gates": C.gdir, "comparators": {"version": C.CMPR.VERSION, "sha8": sha8(os.path.join(C.gdir, "comparators.py"))},
            "judge_sha8": sha8(os.path.join(C.gdir, "judge.py")), "heldout_sha8": sha8(_FP.find("heldout_gate.py")),
            "field_overrides": sorted(C.overrides), "variants": {"null": NULL_VARIANTS, "echo": ECHO_VARIANTS, "canonical": CANON},
            "reload_ops": sorted(C.reload_ops), "adjudicated": C.kept_src, "time": time.strftime("%Y-%m-%d %H:%M:%S")}


def naive_crosscheck(C, per, stub_path):
    spec = importlib.util.spec_from_file_location("naive_stub_x", stub_path); m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.abspath(stub_path))); spec.loader.exec_module(m)
    S = m.NaiveStub(); show = getattr(m.NaiveStub, "showing_from_snapshot", None)
    out = {"stub": stub_path, "sha8": sha8(stub_path), "tasks": {}, "op_errors": collections.Counter()}
    agree = collections.Counter(); ex = collections.defaultdict(list)
    for tid in sorted(C.keys):
        if tid not in per or per[tid].get("no_gt") or per[tid].get("error") or per[tid].get("removed_by_adjudication"): continue
        key = C.key_of(tid); steps = C.L[tid].get("clean_steps") or []
        S.reset(); s0 = S.snapshot(); ps = []
        for i, st in enumerate(steps):
            E = True
            try: S.do(st.get("op"), copy.deepcopy(st.get("args") or {}))
            except Exception as e: out["op_errors"][str(st.get("op"))] += 1
            sn = S.snapshot()
            if show: sn["_show"] = sorted(show(sn))
            ps.append({"index": i, "op": st.get("op"), "E": E, "snap": sn})
        res = {"task": tid, "snap0": s0, "per_step": ps}
        tr, rows, stt = C.judge(tid, key, res)
        out["tasks"][tid] = stt if stt in (0, 1, None) else str(stt)
        pa = per[tid]["asserts"]; kill3 = False
        for r, x in zip(rows, pa):
            if r["kind"] != "logic" or not x.get("subst"): continue
            nv = r.get("v_raw", r["v"])
            offl = "fails_both" if (x["fails_null"] and x["fails_echo"]) else "passes_some"
            nvs = "naive_fail" if nv is False else ("naive_pass" if nv is True else "naive_error")
            agree[(offl, nvs)] += 1
            if offl == "fails_both" and nvs == "naive_fail": kill3 = True
            if offl == "fails_both" and nvs == "naive_pass" and len(ex[(offl, nvs)]) < 40: ex[(offl, nvs)].append("%s %s %s@%s" % (tid, x["test"], x["path"], x["at"]))
        if per[tid].get("ok") and not kill3: out.setdefault("rejected_if_naive_counted", []).append(tid)
    out["op_errors"] = dict(out["op_errors"])
    out["pass_rate"] = rate(list(out["tasks"].values()))[0]
    out["subst_agreement"] = {"%s|%s" % k: v for k, v in agree.items()}
    out["examples_offline_both_fail_but_naive_pass"] = {"%s|%s" % k: v for k, v in ex.items()}
    out.setdefault("rejected_if_naive_counted", [])
    return out


def real_reads_crosscheck(C, per, cond, path):
    R = jload(path, {}) or {}
    res_by = {r["task"]: r for r in (R.get("results") or [])}
    agree = collections.Counter(); ex = collections.defaultdict(list); n_tasks = 0
    for tid in sorted(C.keys):
        if tid not in res_by or tid not in per or per[tid].get("no_gt") or per[tid].get("error") or per[tid].get("removed_by_adjudication"): continue
        key = C.key_of(tid); n_tasks += 1
        tr, rows, stt = C.judge(tid, key, res_by[tid])
        for r, x in zip(rows, per[tid]["asserts"]):
            if r["kind"] != "logic": continue
            if r.get("note") == "not executed": agree[("not_executed", "-")] += 1; continue
            rv = r.get("v_raw", r["v"])
            offl = "null_fails" if x["fails_null"] else "null_passes"
            rs = "real_fail" if rv is False else ("real_pass" if rv is True else "real_error")
            k = (("subst:" if x.get("subst") else "other:") + offl, rs); agree[k] += 1
            if len(ex[k]) < 25 and ((offl == "null_fails" and rs == "real_pass") or (offl == "null_passes" and rs == "real_fail")):
                ex[k].append("%s %s %s@%s %s" % (tid, x["test"], x["path"], x["at"], x.get("cls")))
    return {"cond": cond, "reads": path, "tasks": n_tasks, "agreement": {"%s|%s" % k: v for k, v in agree.items()},
            "disagree_examples": {"%s|%s" % k: v for k, v in ex.items()}}


LIMITS = [
    "字段分类沿用出题侧 heldout_gate.AppCtx.classify(真机第 1 趟):shell / static / echo 两个 stub 都读到真机值。分类把处理结果误判成 echo / static 时,"
    "stub 在这条断言上被算成通过 —— 方向是保守的(只会多报不合格题、多报通过率),不会漏报。",
    "非字符串字段(数 / 布尔 / dict / 非字符串列表)在 echo stub 上的读值由 stub 结构决定(计数从几开始、开关默认值、表格怎么摆),离线取初态;"
    "echo_count 变体把数值字段读成键入次数。这类断言单独标 struct_dependent;只靠它们收下的题列在 retained_struct_only。",
    "persist(写后离开再读回)无法离线区分「同一个控件读回」和「另一个组件显示」:keepctl 变体按「控件保留、没 reload 就读到真机值」处理,"
    "所以这类断言很少能算作两 stub 都挂;reload 之后一律按 stub 无持久化处理。",
    "输入控件的原始键入:rawctl 变体把「最后改写者是输入步」的字符串字段读成「改写前真机值 + 本步字面量原样追加」(stub 保留控件、不做处理);"
    "插入位置一律按追加处理,真实控件若在光标处插入,读值可能不同(方向:多数仍与处理后的 GT 不等)。",
    "设置读回(设置类字段、最后改写者是设置类 op;与 H2 同口径)按控件状态处理:跟真机走、不算实质断言;中间有 reload 时按无持久化处理。",
    "初态 = 真机 states[0](含应用预置示例数据)。框架按 catalog 生成的真机 stub 若不加载预置数据,null 读值会是空而不是初态 —— null_empty 变体覆盖这种情况。",
    "gate 断言同样按读值模型判;壳子 / 导航字段跟真机走,所以 stub 不会因为「找不到页面」被 gate 挡住(对 stub 有利)。",
    "ABSENT:stub 保留控件,读值缺失只发生在初态本来就没有该路径时(例如结果列表的第 k 项)。真机 stub 若缺少结果容器,驱动会报 ABSENT,与离线一致(都判失败)。",
    "reach 断言(界面可达)沿用真机 _show 集合 —— 按 stub 能导航处理。",
    "rel_date 期望按 oracle_contract._rel_expected 平移,stub 读值不含日期计算,不受影响。",
    "离线近似不模拟时序 / 等待、剪贴板哨兵、下载文件:这些通道上 stub 的读值按初态 / 空值或拼接串给;真机 stub 若根本不产生下载 / 剪贴板写入,结果同样是失败。",
]


def write_report(out_dir, M, S, per, extra):
    pr = S["pass_rate"]
    L = ["# 空壳校准%s" % os.path.basename(M["pack"].rstrip("/")), "",
         "- 工具 stub_calib.py %s(sha8 %s)；比较器 %s(sha8 %s)；judge sha8 %s；heldout_gate sha8 %s；manifest_sha %s" % (
             M["tool_version"], M["tool_sha8"], M["comparators"]["version"], M["comparators"]["sha8"], M["judge_sha8"], M["heldout_sha8"], (M["manifest_sha"] or "")[:12]),
         "- held-out %d 题，离线模拟 %d 题(无真机趟 %d，异常 %d，过滤后无计分断言 %d)；鲁棒性类 %d 题" % (S["n_heldout"], S["n_simulated"], len(S["no_gt"]), len(S["errors"]), len(S["removed_by_adjudication"]), S["n_robust"]),
         "- 口径: %s" % ("复核过滤后(只看 %s 中各条件 kept_logic 的交集；条件间不同的题 %d)" % (M["adjudicated"]["path"], len(M["adjudicated"]["tasks_differing"])) if M.get("adjudicated") else "冻结答案键(manifest 中 rt=valid 的全部断言)"),
         "- 自检(GT 变体:真机 states 原样当读值走同一判卷):通过率 %s;不过的题 %s" % (S["gt_selfcheck"]["pass_rate"], S["gt_selfcheck"]["fail_tasks"][:20] or "无"), "",
         "## 1. 题集在两个 stub 上的通过率(目标 ≤5%)", "",
         "| stub | 主变体 | 主变体通过率 | 最强变体 | 最强变体通过率 | 任意变体上界 | 达标(最强 ≤5%) |", "|---|---|---|---|---|---|---|"]
    for stub in ("echo", "null"):
        p = pr[stub]
        L.append("| %s | %s | %s(%d 题) | %s | %s | %s | %s |" % (stub, p["canonical_variant"], p["canonical"], p["n"], p["best_variant"], p["best"], p["any_variant_upper"], "是" if p["meets_target"] else "否"))
    if pr.get("null_robust_separate"):
        q = pr["null_robust_separate"]; L.append(""); L.append("鲁棒性类在 null stub 上的通过率(单独报):主变体 %s,任意变体上界 %s(%d 题)" % (q["canonical"], q["any_variant_upper"], q["n"]))
    L += ["", "各变体通过率:", "- echo:" + ",".join("%s %s" % (k, v) for k, v in pr["echo"]["by_variant"].items()),
          "- null:" + ",".join("%s %s" % (k, v) for k, v in pr["null"]["by_variant"].items()),
          "- echo 主变体上通过的题:%s" % (pr["echo"]["passing_tasks_canonical"] or "无"), "- null 主变体上通过的题:%s" % (pr["null"]["passing_tasks_canonical"] or "无"), "",
          "## 2. 不合格题(没有一条实质断言在两个 stub 上都失败;鲁棒性类只看 echo)", "",
          "- 不合格 %d 题 / %d(%.1f%%)" % (S["n_rejected"], S["n_simulated"], 100 * (S["reject_rate"] or 0)),
          "- 类型:%s" % json.dumps(S["reject_types"], ensure_ascii=False), "- 按 heldout_type:%s" % json.dumps(S["reject_by_heldout_type"], ensure_ascii=False),
          "- 不合格题里实质断言的字段:%s" % json.dumps(S["reject_subst_fields"], ensure_ascii=False),
          "- 不合格题里实质断言的模式(分类/参照类型 + 哪些变体让它通过):%s" % json.dumps(S["reject_subst_patterns"], ensure_ascii=False), "",
          "| 题 | 类型 | heldout_type | 实质断言(前 6 条)|", "|---|---|---|---|"]
    for x in S["rejected"]:
        L.append("| %s | %s | %s | %s |" % (x["task"], x["type"], x["heldout_type"], x["reason"].replace("|", "\\|")[:400]))
    a = S["asserts"]
    L += ["", "## 3. 断言层", "",
          "- logic 断言 %d,其中实质 %d;实质断言在 null 上全挂 %d、在 echo 上全挂 %d、两者都挂 %d;结构相关(struct_dependent)%d" % (
              a["logic"], a["subst"], a["subst_fail_null"], a["subst_fail_echo"], a["subst_fail_both"], a["subst_struct_dependent"]),
          "- 实质断言分类:%s;参照类型:%s" % (json.dumps(a["subst_cls"], ensure_ascii=False), json.dumps(a["subst_ref_kind"], ensure_ascii=False)),
          "- 只靠结构相关断言收下的题(%d):%s" % (len(S["retained_struct_only"]), S["retained_struct_only"][:40]),
          "- 收下但杀手断言全部对变体敏感的题(%d):%s" % (len(S["retained_variant_sensitive"]), S["retained_variant_sensitive"][:40])]
    for k, v in (extra or {}).items():
        L += ["", "## 交叉对照:%s" % k, "", "```", json.dumps(v, ensure_ascii=False, indent=1)[:6000], "```"]
    L += ["", "## 离线近似的假设与局限", ""] + ["- " + x for x in LIMITS]
    open(os.path.join(out_dir, "stub_calib.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    return L


def main():
    ap = argparse.ArgumentParser(description="Held-out naive-stub calibration (offline)")
    ap.add_argument("--app", required=True); ap.add_argument("--pack"); ap.add_argument("--out"); ap.add_argument("--gates")
    ap.add_argument("--field-overrides", help="judging_report.json(取其中 overrides:判卷侧 normalize 规则转成的字段级登记)")
    ap.add_argument("--tasks", help="逗号分隔题号(缺省全部 held-out)"); ap.add_argument("--emit-reads", action="store_true")
    ap.add_argument("--naive-stub", help="mech/naive_stub.py(缺省:冻结包 mech/naive_stub.py 存在就用;'none' 关闭)")
    ap.add_argument("--real-reads", action="append", default=[], help="COND=reads.json")
    ap.add_argument("--adjudicated", help="judging_report.json:复核过滤口径(只看 artifact 剔除后仍计分的 logic 断言)")
    a = ap.parse_args()
    app = os.path.abspath(a.app); pack = os.path.abspath(a.pack or a.app)
    if not os.path.isfile(os.path.join(pack, "tasks", "ledger.json")): print("--pack / --app 下没有 tasks/ledger.json", file=sys.stderr); sys.exit(2)
    out = os.path.abspath(a.out or os.path.join(os.getcwd(), "stub_calib_" + os.path.basename(pack.rstrip("/"))))
    for p in (app, pack):
        if os.path.realpath(out) == os.path.realpath(p) or os.path.realpath(out).startswith(os.path.realpath(p) + os.sep):
            print("输出不能写进 app 目录 / 冻结包", file=sys.stderr); sys.exit(2)
    ov = {}
    if a.field_overrides:
        J = jload(a.field_overrides, {}) or {}
        ov = J.get("overrides") or (J.get("judging") or {}).get("field_overrides") or {}
    say = lambda *x: print(*x, file=sys.stderr)
    C = Calib(app, pack, a.gates, ov, [x for x in (a.tasks or "").split(",") if x] or None, say)
    if a.adjudicated: C.use_adjudicated(a.adjudicated)
    say("stub_calib: %s held-out %d 题;门目录 %s;比较器 %s" % (os.path.basename(pack), len(C.keys), C.gdir, C.CMPR.VERSION))
    per = C.run(keep_reads=a.emit_reads)
    S = summarize(C, per); M = meta(C)
    os.makedirs(out, exist_ok=True)
    extra = {}
    ns = a.naive_stub or (os.path.join(pack, "mech", "naive_stub.py") if os.path.exists(os.path.join(pack, "mech", "naive_stub.py")) else None)
    if ns and ns != "none":
        try: extra["naive_stub(app 手写表壳)"] = naive_crosscheck(C, per, ns)
        except Exception as ex:
            import traceback; extra["naive_stub(app 手写表壳)"] = {"error": repr(ex), "trace": traceback.format_exc()[-1200:]}
    for spec in a.real_reads:
        cond, _, p = spec.partition("=")
        extra["real_reads:" + cond] = real_reads_crosscheck(C, per, cond, p)
    if a.emit_reads:
        os.makedirs(os.path.join(out, "reads"), exist_ok=True)
        for var in ["gt"] + NULL_VARIANTS + ECHO_VARIANTS:
            res = [per[t]["reads"][var] for t in sorted(per) if per[t].get("reads")]
            json.dump({"app": os.path.basename(pack), "driver_platform": "stub-offline", "source": "stub_calib %s" % var, "results": res},
                      open(os.path.join(out, "reads", var + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        for t in per: per[t].pop("reads", None)
    for t in per: per[t].pop("reads", None)
    J = {"meta": M, "summary": S, "crosscheck": extra, "limitations": LIMITS, "per_task": per,
         "gate": {"ok": not S["rejected"], "rejected": [x["task"] for x in S["rejected"]]}}
    json.dump(J, open(os.path.join(out, "stub_calib.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    L = write_report(out, M, S, per, extra)
    print("\n".join(L[:20]))
    print("→ %s" % out)
    sys.exit(3 if S["rejected"] else 0)


if __name__ == "__main__":
    main()
