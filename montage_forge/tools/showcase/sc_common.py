#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import collections, contextlib, fcntl, hashlib, json, os, re, time

import units as U
import gapbook as GB

BOOK = os.path.join("logs", "showcase", "gaps.json")
SEED_F = os.path.join("exploration", "gaps_F.json")
SEED_D = os.path.join("deps", "gaps_D.json")
LEDGER = os.path.join("tasks", "ledger.json")
SRC = "showcase"
TYPE_PRIO = {"dep": 0, "dep_cat": 1, "dep_dim": 1, "cell": 2}
STRONG = {"eq", "set_eq", "multiset", "set", "num", "num_eq", "json", "json_eq", "exact", "text", "css_color"}
WEAK = {"ne", "contains", "not_null", "is_null", "unchanged", "not_contains", "in", "gt", "lt", "ge", "le", "flip", "changed"}
ALLOWED_OPS = STRONG | WEAK | {"prefix", "re", "len_eq", "len_ge", "len_le", "count_eq", "lines_eq", "startswith", "endswith"}
URL_OPS_DEFAULT = ("navigate", "goto", "open_url", "url", "set_url", "load_url")
DEFAULTS = {"min_steps": 6, "max_steps": 15, "max_steps_same_page": 20, "max_tests_per_task": 10, "min_valid_tests_per_task": 1,
            "min_substantive_per_task": 1, "f_cover_min": 0.95, "dwell_sec": 1.0, "max_weak_ratio": 0.2,
            # D-side single-page writer fallback cross-page guard (default False for existing workspaces;
            # init_app sets True for newly initialized workspaces).
            "writer_alt_cross_page_guard": False}


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def jdump(o, p):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    tmp = "%s.tmp%d" % (p, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, p)


def now(): return time.strftime("%Y-%m-%d %H:%M:%S")
def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def cfg(tc, k):
    sc = (tc or {}).get("showcase") or {}
    if k in sc: return sc[k]
    if k == "max_tests_per_task" and (tc or {}).get("max_tests_per_task"): return tc["max_tests_per_task"]
    return DEFAULTS.get(k)


class Book(GB.Book):
    def __init__(self, app):
        self.app = os.path.abspath(app); self.path = os.path.join(self.app, BOOK)
        self.d = jload(self.path, None) or {"version": 1, "kind": "showcase", "app": self.app, "created": now(), "gaps": {}, "history": [], "dispatch_seq": 0}

    def new_gap(self, gid, info, status="open"):
        g = super().new_gap(gid, info, status)
        g["priority"] = TYPE_PRIO.get(info.get("type"), 9)
        return g

    def claim(self, n, dispatch, types=None, exclude=(), route=None):
        try:
            import sm_coverage as SMC
            H = SMC.load_hints(self.app)
        except Exception:
            H = None
        if not H: return super().claim(n, dispatch, types=types, exclude=exclude, route=route)
        cand = [g for g in self.gaps.values() if g["status"] == "open" and not g.get("suspended") and g["id"] not in set(exclude) and (not types or g["type"] in types) and not g.get("cooldown")
                and not (route == "mech" and g.get("design_route") == "agent")]
        cand.sort(key=lambda g: (g["priority"], g["n_attempts"], SMC.gap_rank(self.app, g, H), g["opened"], g["id"]))
        out = []
        for g in cand[:max(0, int(n))]:
            self.set_status(g, "in_flight", "dispatch %s" % dispatch); g["dispatch"] = dispatch; g["redesigns"] = 0; out.append(g)
        return out


@contextlib.contextmanager
def locked(app):
    lp = os.path.join(app, "logs", "showcase", "gaps.lock"); os.makedirs(os.path.dirname(lp), exist_ok=True)
    with open(lp, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(fh, fcntl.LOCK_UN)


class BookMod:
    Book = Book
    locked = staticmethod(locked)
    BOOK = BOOK


def seeds(app):
    F = jload(os.path.join(app, SEED_F), {}) or {}; D = jload(os.path.join(app, SEED_D), {}) or {}
    return F, D


def seed(app, B=None):
    F, D = seeds(app); own = B is None
    if own: B = Book(app)
    n = 0
    tc = jload(os.path.join(app, "tier_config.json"), {}) or {}
    scope = set((((tc.get("showcase") or {}).get("pilot_scope") or {}).get("gaps")) or [])
    for S in (F, D):
        for gid, g in (S.get("gaps") or {}).items():
            if gid in B.gaps or (scope and gid not in scope): continue
            ng = B.new_gap(gid, {"type": g.get("type"), "target": g.get("target"), "why": g.get("why"), "source": g.get("source") or ("gate1:F" if S is F else "gate1b:D")})
            ng["log"] = [[now(), "open", "seed %s" % ("gate1:F" if S is F else "gate1b:D")]]; n += 1
    B.d.setdefault("seed", {})
    B.d["seed"].update({"F": {"writer": F.get("writer"), "created": F.get("created"), "n": len(F.get("gaps") or {}), "legacy": bool(F.get("legacy"))},
                        "D": {"writer": D.get("writer"), "created": D.get("created"), "n": len(D.get("gaps") or {}), "legacy": bool(D.get("legacy")),
                              "tier3_na": D.get("tier3_na")}, "pilot_scope": sorted(scope) or None})
    if own: B.save()
    return n


def ledger(app):
    L = jload(os.path.join(app, LEDGER), []) or []
    return L.get("tasks") if isinstance(L, dict) else L


def showcase_tasks(app):
    return [t for t in ledger(app) if isinstance(t, dict) and t.get("src") == SRC]


def og(app, tid):
    return jload(os.path.join(app, "oracle_generation", tid + ".json"), None)


def run_states(o, k=0):
    rs = [r for r in (o or {}).get("runs") or [] if not r.get("op_errors")] or ((o or {}).get("runs") or [])
    if not rs: return []
    return [s if isinstance(s, dict) else {} for s in rs[min(k, len(rs) - 1)].get("states") or []]


def get_path(snap, path):
    d = snap
    for k in str(path).split("/"):
        if isinstance(d, dict): d = d.get(k)
        elif isinstance(d, list) and k.isdigit() and int(k) < len(d): d = d[int(k)]
        else: return None
    return d


def root(path): return str(path).split("/")[0]


def step_pages(task, states, tc, fields=None):
    pf = (tc or {}).get("page_field") or "page"; sp = task.get("step_pages") or []; out = []
    for i in range(len(task.get("clean_steps") or [])):
        p = (states[i] if i < len(states) else {}).get(pf) if states else None
        out.append(p or (sp[i] if i < len(sp) else None))
    return out


def op_idents(fields=None, extra=None):
    out = {}
    for op, e in (((fields or {}).get("op_controls") or {}).items()):
        if isinstance(e, dict) and e.get("status") not in ("noncontrol", "no_control", "todo"):
            ids = [str(k) for k in (e.get("idents") or {}) if k not in (None, "")]
            if ids: out.setdefault(op, set()).update(ids)
    for op, ids in (extra or {}).items(): out.setdefault(op, set()).update(str(x) for x in ids if x not in (None, ""))
    return out


def ident_suffix_cells(st, idents):
    op = st.get("op"); names = (idents or {}).get(op)
    if not names: return []
    cur = U.ident(st.get("args") or {}, op=op)
    if cur is not None and str(cur) in names: return []
    out = []
    for k, v in sorted((st.get("args") or {}).items()):
        if isinstance(v, bool) or not isinstance(v, (str, int, float)) or v == "": continue
        if str(v) in names: out.append(U.cell_str(op, str(v)))
    return out


def step_units(task, pages, fields=None, idents=None):
    out = []
    ids = op_idents(fields) if idents is None else idents
    for i, st in enumerate(task.get("clean_steps") or []):
        pg = pages[i] if i < len(pages) else None
        if not pg: out.append(set()); continue
        us = {U.key(pg, c) for c in U.used_cells(st, pg, fields)}
        us |= {U.key(pg, c) for c in ident_suffix_cells(st, ids)}
        out.append(us)
    return out


def page_ok(reg_page, exe_page, fields=None):
    return bool(GB.page_rel(reg_page, exe_page, fields, True))


def unit_hit(target_unit, units, fields=None):
    if target_unit in units: return True
    tp, tc_ = U.parse_key(target_unit)
    top, tid_, tvc = U.parse_cell(tc_)
    for u in units:
        pg, c = U.parse_key(u); op, idv, _ = U.parse_cell(c)
        if op != top: continue
        if tp == "*":
            if tid_ is None or idv == tid_: return True
            continue
        if not page_ok(tp, pg, fields): continue
        if c == tc_: return True
        if tid_ is None and tvc is None: return True
    return False


def typed_literals(task, upto):
    out = set()
    for st in (task.get("clean_steps") or [])[:upto]:
        for k, v in (st.get("args") or {}).items():
            if isinstance(v, str) and v and v != "$CLIP" and k not in ("page", "field", "id", "label"): out.add(v.strip())
    return out


def _norm_lit(v):
    x = str(v).strip().lower().rstrip("%").strip()
    try:
        f = float(x)
        return ("%r" % f).rstrip("0").rstrip(".") if "." in "%r" % f else "%r" % f
    except ValueError:
        return x


IMPORT_ARG_RE = re.compile(r"paste|import|csv|tsv|latex|markdown|load|upload|file|from", re.I)
_PUNCT = " \t\r\n.,;:!?、,。;:!?\"'`()[]{}<>|&\\/_*#"


def _core(x):
    return re.sub(r"\s+", " ", str(x).strip().strip(_PUNCT).lower())


def _words(x):
    return [w for w in (_core(y) for y in str(x).split()) if w]


def typed_inputs(task):
    toks = []; cells = {}
    def loc(a):
        if "row" in a and ("column" in a or "col" in a): return ("rc", str(a.get("row")), str(a.get("column", a.get("col"))))
        for k in ("id", "field", "name", "label"):
            if isinstance(a.get(k), str) and a[k]: return (k, a[k])
        return None
    for st in task.get("clean_steps") or []:
        a = st.get("args") or {}; op = str(st.get("op") or "")
        imp = bool(IMPORT_ARG_RE.search(op)) or any(IMPORT_ARG_RE.search(str(k)) for k in a) or IMPORT_ARG_RE.search(str(a.get("field") or ""))
        for k, v in a.items():
            if isinstance(v, bool) or not isinstance(v, (str, int, float)) or v == "$CLIP" or not str(v).strip(): continue
            v = str(v); toks.append(v)
            if re.search(r"[\t\r\n]", v):
                lines = [ln for ln in re.split(r"[\r\n]+", v) if ln.strip()]
                if "row" not in a and "column" not in a and ("\t" in v or imp):
                    for i, ln in enumerate(lines):
                        for j, c in enumerate(ln.split("\t")): cells.setdefault(("rc", str(i + 1), str(j + 1)), c)
                for ln in lines:
                    toks.append(ln); toks += [c for c in ln.split("\t") if c.strip()]
            if imp:
                for ln in re.split(r"[\t\r\n]+", v):
                    toks += [c for c in re.split(r"\s*(?:[,;|]|&|\\\\)\s*", ln) if c.strip()]
        txt = next((a[k] for k in ("text", "value", "content") if isinstance(a.get(k), (str, int, float)) and not isinstance(a.get(k), bool)), None)
        L = loc(a)
        if txt is not None and L is not None:
            if "append" in op.lower() or a.get("append") is True:
                cat = str(cells.get(L, "")) + str(txt); cells[L] = cat; toks.append(cat)
            else:
                cells[L] = str(txt)
    return toks, [_words(t) for t in toks]


def _in_typed(v, words):
    vw = _words(v)
    if not vw: return False
    n = len(vw)
    for tw in words:
        for i in range(0, len(tw) - n + 1):
            if tw[i:i + n] == vw: return True
    return False


def leak_values(task, vals, obj):
    steps = task.get("clean_steps") or []
    typed = set(); keys = []; page_words = set()
    toks, twords = typed_inputs(task)
    typed |= {_norm_lit(t) for t in toks}
    for st in steps:
        a = st.get("args") or {}
        for k, v in a.items():
            if k == "page" and isinstance(v, str): page_words |= {w for w in re.split(r"[^0-9a-z]+", v.lower()) if w}
        ident = a.get("id") if isinstance(a.get("id"), str) else a.get("label") if isinstance(a.get("label"), str) else None
        if st.get("op") in ("click", "press", "key"):
            if ident and len(ident) == 1: keys.append(ident)
        else: keys.append("\n")
    for pg in task.get("step_pages") or []:
        if isinstance(pg, str): page_words |= {w for w in re.split(r"[^0-9a-z]+", pg.lower()) if w}
    keyseq = "".join(keys).lower()
    out = []
    for v in vals:
        n = _norm_lit(v)
        if n in typed or _in_typed(v, twords): continue
        core = re.sub(r"[^0-9a-z]", "", str(v).lower())
        if len(core) >= 2 and core in keyseq: continue
        if str(v).strip().lower() in page_words: continue
        if re.search(r"(?<![0-9a-z.])%s(?![0-9a-z])" % re.escape(str(v).strip().lower()), obj.lower()): out.append(v)
    return out


def aux_fields(tc):
    return set((tc or {}).get("heldout_aux_fields") or []) | set((tc or {}).get("aux_fields") or [])


def shell_fields(tc):
    return set((tc or {}).get("shell_paths") or []) | set((tc or {}).get("nav_fields") or []) | {(tc or {}).get("page_field") or "page"}


def appctx(app, tc, tasks=()):
    import heldout_gate as HG
    L = ledger(app); ids = {t.get("id") for t in L if isinstance(t, dict)}
    return HG.AppCtx(app, tc, {}, ledger=list(L) + [t for t in tasks if t.get("id") not in ids])


def subst_rows(ctx, task, frozen_ids=None):
    import heldout_gate as HG
    an = ctx.analyze(task)
    rows = [r for r in an.get("rows") or [] if r.get("cls") in HG.SUBST and not r.get("aux") and (frozen_ids is None or r.get("test") in frozen_ids)]
    return rows, an


def task_check(app, task, tc, o=None, ctx=None, judge=None, enforce=None):
    import heldout_check as HCK, heldout_gate as HG
    import oracle_contract as _oc; _oc.use_app(app)
    ctx = ctx or appctx(app, tc, [task])
    o = o if o is not None else og(app, task["id"])
    fz = frozen_tests(task, o); fids = {t["id"] for t in fz}
    errs, warn = [], []
    ae, n_all, n_weak = HCK.check_asserts(task)
    errs += ["断言门:" + x for x in ae]
    rows, an = subst_rows(ctx, task, fids)
    signed = len({r["test"] for r in rows})
    need = int(cfg(tc, "min_valid_tests_per_task")); nsub = int(cfg(tc, "min_substantive_per_task"))
    if len(fz) < need: errs.append("有效 test: 冻结 %d < %d" % (len(fz), need))
    if signed < nsub: errs.append("签收点 / 实质断言: 冻结且含实质断言的 test %d < %d(全值断言分类 %s)" % (signed, nsub, an.get("counts")))
    try:
        items, _ = HG.QualityAuditor(ctx).task_issues(task, an)
        for c_, m_, b_ in items:
            (errs if b_ and c_ not in ("H2_shallow_after_void", "setting_only") else warn).append("质量门:[%s] %s" % (c_, m_))
    except Exception as e:
        warn.append("质量门没跑成 %s: %s" % (type(e).__name__, e))
    jl = []
    try:
        import judge_mask as JM
        if enforce is None: enforce = JM.enforced(app, tc)[0]
        jr_ = JM.selfcheck(app, [task], tc) if judge is None else None
        items = judge if judge is not None else jr_["items"]
        jl = JM.issues_text(items, JM.load_mask(app))
        (errs if enforce else warn).extend("判卷自检(held-out 同口径):" + x for x in jl)
        for i in (jr_ or {}).get("overridden") or []:
            warn.append("判卷自检 override 生效:%s/%s %s[%d] %s %s(%s)" % (i["task"], i["test"], i.get("kind", "logic"), int(i["idx"]), i.get("path"),
                        ",".join(i.get("overridden_why") or []), ";".join(str(e.get("decision")) for e in i.get("override") or [])))
    except Exception as e:
        (errs if enforce else warn).append("判卷自检没跑成 %s: %s" % (type(e).__name__, e))
    try:
        import count_content as _CC
        cm = _CC.mode(app, tc)[0]
        if cm != "off":
            cl = [x for ls in _CC.task_lines(_CC.scan([task], tc, None, app)["items"]).values() for x in ls]
            (errs if cm == "enforce" else warn).extend(cl)
    except Exception as e:
        warn.append("count_content 没跑成 %s: %s" % (type(e).__name__, e))
    return {"errors": errs, "warn": warn, "n_all": n_all, "n_weak": n_weak, "signed_points": signed, "frozen": len(fz),
            "subst": [{k: r.get(k) for k in ("test", "path", "at", "cls")} for r in rows], "judge": jl}


def review_status(app, tid, task=None):
    rec = None
    try:
        for l in open(os.path.join(app, "logs", "showcase", "llm_review.jsonl"), encoding="utf-8"):
            try: x = json.loads(l)
            except Exception: continue
            if x.get("id") == tid: rec = x
    except OSError: pass
    import review_override as RO
    res = RO.load(app, "showcase")
    if tid in res:
        if not RO.is_override(res[tid]): return True, "resolved"
        ok_, why_ = RO.validate(res[tid], task, "showcase", app=app)
        if ok_: return True, "override"
        if rec is None or str(rec.get("verdict") or "").lower() != "keep" or rec.get("gt_ok", "ok") != "ok": return False, "override 不合法:%s" % why_
    if rec is None: return False, "没有审题记录"
    if str(rec.get("verdict") or "").lower() == "keep" and rec.get("gt_ok", "ok") == "ok": return True, "keep"
    return False, "审题 %s / gt_ok=%s:%s" % (rec.get("verdict"), rec.get("gt_ok"), (rec.get("verdict_reason") or rec.get("gt_reason") or "")[:120])


def frozen_tests(task, o):
    fz = set((o or {}).get("frozen") or [])
    cand = [t for t in task.get("tests") or [] if t.get("id") in fz]
    if not cand: return []
    try:
        import record_verify as RV
        runs = RV._states_from_json((o or {}).get("runs") or [])
        res = [RV._eval(task, st) for st in runs]
        return [t for t in cand if res and all((r.get(t["id"]) or {}).get("score") == 1 for r in res)]
    except Exception:
        return cand


def task_evidence(app, task, tc, fields, ctx=None, idents=None):
    o = og(app, task["id"]); st = run_states(o)
    pages = step_pages(task, st, tc, fields)
    pf = (tc or {}).get("page_field") or "page"
    fids = {t["id"] for t in frozen_tests(task, o)}
    subs = []
    if fids:
        ctx = ctx or appctx(app, tc, [task])
        rows, _ = subst_rows(ctx, task, fids)
        for r in rows:
            at = int(r.get("at") or 0)
            subs.append((r["test"], {"path": r["path"], "op": r.get("op")}, at, (st[at] if 0 <= at < len(st) else {}).get(pf)))
    return {"units": step_units(task, pages, fields, idents), "pages": pages, "states": st, "subs": subs, "frozen": bool(fids)}


def reload_ops(tc):
    r = set((tc or {}).get("nav_ops") or []) | {(tc or {}).get("home_op") or "home"}
    ro = (tc or {}).get("reload_op")
    r.add(ro.get("op") if isinstance(ro, dict) else (ro or "reload"))
    lraw = (tc or {}).get("lifecycle_ops")
    vals = list(lraw.values()) if isinstance(lraw, dict) else (lraw if isinstance(lraw, list) else ([lraw] if isinstance(lraw, str) and lraw else []))
    for v in vals:
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, dict) and x.get("op"): r.add(x["op"])
            elif isinstance(x, str) and x: r.add(x)
    return r


def _segs(path):
    return ["*" if (x.isdigit() or x == "*") else x for x in str(path or "").strip("/").split("/") if x != ""]


def path_overlap(a, b):
    sa, sb = _segs(a), _segs(b)
    n = min(len(sa), len(sb))
    if n == 0: return False
    return all(x == y or x == "*" or y == "*" for x, y in zip(sa[:n], sb[:n]))


def path_in(path, fields, alias=None):
    cands = [path]
    r = root(path)
    if alias and r in alias: cands.append(str(alias[r]) + str(path)[len(r):])
    return any(path_overlap(c, f) for c in cands for f in fields)


def cell_effect_required(target):
    return (target or {}).get("conclusion") == "effect"


def split_target_gaps(gids, gaps):
    need, used = [], []
    for gid in gids or []:
        g = (gaps or {}).get(gid)
        (used if isinstance(g, dict) and g.get("type") == "cell" and not cell_effect_required(g.get("target")) else need).append(gid)
    return need, used


_BOOK_GAPS = {}


def book_gaps(app):
    p = os.path.join(os.path.abspath(app), BOOK)
    try: mt = os.path.getmtime(p)
    except OSError: return {}
    c = _BOOK_GAPS.get(p)
    if c and c[0] == mt: return c[1]
    gs = (jload(p, {}) or {}).get("gaps") or {}
    _BOOK_GAPS[p] = (mt, gs)
    return gs


_EMPTY = ("", None)


def read_fail_fields(app, tg):
    p = (tg or {}).get("receipt")
    if not app or not p: return set()
    r = jload(os.path.join(app, p), {}) or {}
    s1, s2 = r.get("s1"), r.get("s2")
    if not isinstance(s1, dict) or not isinstance(s2, dict): return set()
    return {f for f in tg.get("effect_fields") or [] if get_path(s1, f) in _EMPTY and get_path(s2, f) in _EMPTY}


def cell_closed(g, task, ev, tc=None, cx=None):
    tg = g.get("target") or {}; uk = tg.get("unit")
    eff = set(tg.get("effect_fields") or [])
    if cx is not None and eff and eff <= read_fail_fields(cx.app, tg): eff = set()
    al = ((tc or {}).get("showcase") or {}).get("field_alias") or {}
    uks = [uk]
    if cx is not None:
        alt = cx.unit_alt(tg)
        if alt: uks.append(alt)
    fl = cx.fields if cx is not None else None
    for i, us in enumerate(ev["units"]):
        if not any(unit_hit(u, us, fl) for u in uks): continue
        if not cell_effect_required(tg): return True, "用到(步 %d)" % (i + 1)
        for tid, a, at, pg in ev["subs"]:
            if at >= i + 1 and (not eff or path_in(a.get("path"), eff, al)):
                return True, "用到(步 %d)+ 实质断言 %s:%s@%d" % (i + 1, tid, a.get("path"), at)
    return False, None


def _step_match(st, nav):
    if not isinstance(st, dict) or not isinstance(nav, dict) or st.get("op") != nav.get("op"): return False
    a = st.get("args") or {}
    return all(a.get(k) == v for k, v in (nav.get("args") or {}).items())


class CovCtx:

    def __init__(self, app, tc, fields, evs):
        self.app = app; self.tc = tc or {}; self.fields = fields or {}
        self.pf = self.tc.get("page_field") or "page"
        self.views = (jload(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {} if app else {}
        alias = ((self.tc.get("showcase") or {}).get("reader_page_alias")) or {}
        self.alias = {str(k): ([v] if isinstance(v, str) else [str(x) for x in v or []]) for k, v in alias.items()}
        ro = self.tc.get("reload_op"); self.reload = (ro.get("op") if isinstance(ro, dict) else (ro or "reload")) if ro is not False else None
        self.d_cross_page_guard = bool(cfg(self.tc, "writer_alt_cross_page_guard"))
        self.known = set()
        self.op_pages = {}
        self.navs = {}
        cnt = collections.Counter()
        for v in self.views.values():
            cnt.update({J(x) for x in (v or {}).get("read_steps") or [] if isinstance(x, dict)})
        common = {k for k, n in cnt.items() if n * 2 > len(self.views)}
        for vid, v in self.views.items():
            rs = [x for x in (v or {}).get("read_steps") or [] if isinstance(x, dict) and x.get("op") != self.reload and J(x) not in common]
            if not rs: continue
            lst = self.navs.setdefault(str(vid).split("@")[0], [])
            if not any(J(rs[-1]) == J(y) for y in lst): lst.append(rs[-1])
        self.learned = {}
        for _tid, (t, ev) in (evs or {}).items():
            steps = t.get("clean_steps") or []; st = ev.get("states") or []
            for i, p in enumerate(ev.get("pages") or []):
                if p: self.known.add(p)
                if i < len(steps) and p:
                    s_ = steps[i]
                    self.op_pages.setdefault((s_.get("op"), None), set()).add(p)
                    idv = U.ident(s_.get("args") or {}, op=s_.get("op"))
                    for c in [U.control_cell(s_)] + ident_suffix_cells(s_, op_idents(self.fields)):
                        op_, id_, _ = U.parse_cell(c)
                        if id_ is not None: self.op_pages.setdefault((op_, id_), set()).add(p)
            for s in st:
                if isinstance(s, dict) and s.get(self.pf): self.known.add(s.get(self.pf))
            for j, s_ in enumerate(steps):
                for vb in self.views_of(s_):
                    if j + 1 < len(st) and isinstance(st[j + 1], dict) and st[j + 1].get(self.pf):
                        self.learned.setdefault(vb, set()).add(st[j + 1].get(self.pf))
        self._rcpt = {}

    def views_of(self, st):
        return {vb for vb, navs in self.navs.items() if any(_step_match(st, n) for n in navs)}

    def _own(self, rv_full):
        base = str(rv_full or "").split("@")[0]
        acc = {base}
        for k in (rv_full, base, "%s@reload" % base):
            v = self.views.get(k)
            if isinstance(v, dict) and v.get("page"): acc |= {str(v["page"]), str(v["page"]).split("@")[0]}
        return base, acc

    def _extra(self, rv_full):
        import fnmatch
        base = str(rv_full or "").split("@")[0]; extra = set()
        for pat, vals in self.alias.items():
            if fnmatch.fnmatchcase(base, pat) or fnmatch.fnmatchcase(str(rv_full), pat): extra |= set(vals)
        return extra | (self.learned.get(base) or set())

    def reader_pages(self, rv_full):
        base, acc = self._own(rv_full)
        if self._known_hit(acc): return acc, False
        extra = self._extra(rv_full)
        if not extra: return acc, True
        shared = False
        for vb in self.navs:
            if vb == base: continue
            _, oacc = self._own(vb)
            if self._known_hit(oacc): continue
            if self._extra(vb) & extra: shared = True; break
        return acc | extra, shared

    def current_view(self, steps, upto):
        nav_ops = {n.get("op") for navs in self.navs.values() for n in navs}
        for j in range(min(upto, len(steps)) - 1, -1, -1):
            if (steps[j] or {}).get("op") not in nav_ops: continue
            return self.views_of(steps[j])
        return None

    def receipt_has_page(self, tg):
        p = tg.get("receipt")
        if not p: return False
        if p not in self._rcpt:
            r = jload(os.path.join(self.app, p), {}) or {}
            self._rcpt[p] = bool(r.get("writer_page") or r.get("page") or any(isinstance(x, dict) and x.get("page") for x in r.get("steps") or []))
        return self._rcpt[p]

    def _seen_here(self, reg_page, seen):
        return any(page_ok(reg_page, s, self.fields) for s in (seen or ()))

    def _known_hit(self, pages):
        return any(page_ok(p, k, self.fields) for p in (pages or ()) for k in self.known)

    def _face_reg(self, uk):
        return bool(GB.page_faces(U.parse_key(uk)[0])[1])

    def writer_alt(self, tg):
        w = tg.get("writer")
        if not w: return None
        pg, c = U.parse_key(w); op, idv, _ = U.parse_cell(c)
        if pg in ("*", None, "") or self._face_reg(w): return None
        seen = self.op_pages.get((op, idv)) or set()
        if len(seen) != 1 or self._seen_here(pg, seen) or self.receipt_has_page(tg): return None
        alt = next(iter(seen))
        if self.d_cross_page_guard and not page_ok(pg, alt, self.fields): return None
        return U.key(alt, c)

    def unit_alt(self, tg):
        uk = tg.get("unit")
        if not uk: return None
        pg, c = U.parse_key(uk); op, idv, _ = U.parse_cell(c)
        if pg in ("*", None, "") or not op or self._face_reg(uk): return None
        seen = self.op_pages.get((op, idv)) or set()
        if len(seen) != 1 or self._seen_here(pg, seen) or self.receipt_has_page(tg): return None
        alt = next(iter(seen))
        if not page_ok(pg, alt, self.fields): return None
        return U.key(alt, c)


SM_READER_PREFIX = "statemodel:"


def unit_reader(tg):
    r = (tg or {}).get("reader")
    if not r: return None
    r = str(r)
    if r.startswith(SM_READER_PREFIX) or U.SEP not in r: return None
    return r


def dep_closed(g, task, ev, tc, cx=None):
    tg = g.get("target") or {}
    rv_full = str(tg.get("reader_view") or ""); rv = rv_full.split("@")[0]; proj = set(tg.get("proj_fields") or [])
    rel = reload_ops(tc); steps = task.get("clean_steps") or []
    rps, relaxed = (cx.reader_pages(rv_full) if (cx and rv) else ({rv}, False))
    writers = [tg.get("writer")]
    fl = cx.fields if cx is not None else None
    if cx:
        alt = cx.writer_alt(tg)
        if alt: writers.append(alt)
    for i, us in enumerate(ev["units"]):
        if not any(unit_hit(w, us, fl) for w in writers): continue
        for tid, a, at, pg in ev["subs"]:
            if at <= i + 1: continue
            if rv and pg and not any(page_ok(r, pg, fl) for r in rps): continue
            if relaxed:
                cv = cx.current_view(steps, at)
                if cv is None or rv not in cv: continue
            if proj and not path_in(a.get("path"), proj, ((tc or {}).get("showcase") or {}).get("field_alias")): continue
            mid = range(i + 1, min(at, len(steps)))
            if tg.get("distance") == "reload" and not any((steps[j].get("op") in rel) for j in mid): continue
            rd = unit_reader(tg)
            if rd and not any(unit_hit(rd, ev["units"][j], fl) for j in mid if j < len(ev["units"])): continue
            return True, "写步 %d → 读端 %s:%s@%d" % (i + 1, tid, a.get("path"), at)
    return False, None


def coverage(app, B=None, tc=None, fields=None, tasks=None):
    B = B or Book(app)
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    fields = fields if fields is not None else (jload(os.path.join(app, "fields.json"), {}) or {})
    tasks = tasks if tasks is not None else showcase_tasks(app)
    try:
        import oracle_contract as _oc; _oc.use_app(app)
    except Exception: pass
    ctx = appctx(app, tc, tasks) if tasks else None
    extra = {}
    for g in B.gaps.values():
        tg = g.get("target") or {}
        for uk in (tg.get("writer"), tg.get("unit"), unit_reader(tg)):
            if not uk: continue
            op, idv, _ = U.parse_cell(U.parse_key(uk)[1])
            if idv is not None: extra.setdefault(op, set()).add(idv)
    ids = op_idents(fields, extra)
    evs = {t["id"]: (t, task_evidence(app, t, tc, fields, ctx, ids)) for t in tasks}
    cx = CovCtx(app, tc, fields, evs)
    out = {}
    for gid, g in B.gaps.items():
        if g.get("type") not in ("cell", "dep") or g["status"] == "retired": continue
        by = []; why = None
        for tid, (t, ev) in evs.items():
            ok, w = (cell_closed(g, t, ev, tc, cx) if g["type"] == "cell" else dep_closed(g, t, ev, tc, cx))
            if ok: by.append(tid); why = why or "%s:%s" % (tid, w)
        out[gid] = {"closed": bool(by), "by": by, "why": why}
    for gid, g in B.gaps.items():
        if g.get("type") not in ("dep_cat", "dep_dim") or g["status"] == "retired": continue
        cl = ["dep:" + c for c in (g.get("target") or {}).get("classes") or []]
        by = sorted({x for c in cl for x in (out.get(c) or {}).get("by") or []})
        hit = [c for c in cl if (out.get(c) or {}).get("closed") or (B.gaps.get(c) or {}).get("status") == "waived"]
        out[gid] = {"closed": bool(hit), "by": by, "why": ("经 %s" % hit[0]) if hit else None}
    return out


def reseed(app, reason="seed re-derived", B=None):
    own = B is None
    if own: B = Book(app)
    F, D = seeds(app); out = {}
    for name, S, src in (("F", F, "gate1:F"), ("D", D, "gate1b:D")):
        if not S: out[name] = {"skipped": "种子文件不存在"}; continue
        r = B.merge_seed({gid: dict(g, source=g.get("source") or src) for gid, g in (S.get("gaps") or {}).items()}, reason, source=src)
        out[name] = {k: len(v) for k, v in r.items()}; out[name]["retired_ids"] = r["retired"][:20]
    B.d.setdefault("reseeds", []).append({"ts": now(), "reason": reason, "F": out.get("F"), "D": out.get("D"),
                                          "F_writer": F.get("writer"), "F_created": F.get("created"), "D_writer": D.get("writer"), "D_created": D.get("created")})
    cn, on, cov = refresh_book(app, "reseed refresh", B=B)
    out["closed_now"] = cn
    if own: B.save()
    return out


def refresh_book(app, label="gate", B=None, cov=None):
    own = B is None
    if own: B = Book(app)
    seed(app, B)
    cov = cov or coverage(app, B)
    cur = {gid: {"type": g["type"], "target": g.get("target"), "why": g.get("why")} for gid, g in B.gaps.items()
           if not (cov.get(gid) or {}).get("closed") and g["status"] not in ("waived", "retired")}
    cn, on = B.refresh(cur, label)
    for gid, c in cov.items():
        if c.get("closed") and gid in B.gaps: B.gaps[gid]["closed_by"] = c.get("by"); B.gaps[gid]["closed_why"] = c.get("why")
    if own: B.save()
    return cn, on, cov


def steps_sig(task):
    return hashlib.sha256(json.dumps(task.get("clean_steps"), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def known_fields(app, tc):
    ks = set()
    for d in ("oracle_generation", "oracle_generation_probe"):
        for f in sorted(os.listdir(os.path.join(app, d)))[:20] if os.path.isdir(os.path.join(app, d)) else []:
            o = jload(os.path.join(app, d, f), {}) or {}
            for r in (o.get("runs") or [])[:1]:
                for s in (r.get("states") or [])[:3]:
                    if isinstance(s, dict): ks |= {k for k in s if not str(k).startswith("_")}
    sc = (tc or {}).get("showcase") or {}
    ks |= set((sc.get("field_alias") or {}).keys()) | set(sc.get("extra_fields") or [])
    ks |= set(((jload(os.path.join(app, "fields.json"), {}) or {}).get("fields") or {}).keys())
    return ks


def same_page_single(task, pages, tc):
    nav = reload_ops(tc)
    body = [(i, st) for i, st in enumerate(task.get("clean_steps") or []) if st.get("op") not in nav]
    pgs = {pages[i] for i, _ in body if i < len(pages)}
    if len(pgs) != 1: return False
    ctl = [U.control_cell(st) for _, st in body]
    return len(ctl) == len(set(ctl))


def lint(task, tc, existing_sigs=(), known=None, ops=None, judge_static=False, pack=None):
    E = []
    steps = task.get("clean_steps") or []; n = len(steps); obj = str(task.get("objective") or "").strip()
    if len(obj) < 6: E.append("objective:缺用户目的句")
    home = (tc or {}).get("home_op") or "home"; hp = (tc or {}).get("home_page")
    sp = task.get("step_pages") or []
    if not steps: E.append("start:没有步骤")
    elif steps[0].get("op") != home and hp and sp and sp[0] not in (hp, None): E.append("start:第 1 步不在首页(%s)上" % hp)
    url_ops = set((tc or {}).get("showcase_url_ops") or URL_OPS_DEFAULT)
    bad = [i + 1 for i, st in enumerate(steps) if st.get("op") in url_ops or any(isinstance(v, str) and re.match(r"^https?://", v) for k, v in (st.get("args") or {}).items() if k in ("url", "href"))]
    if bad: E.append("nav:URL 跳转步 %s(只点可见链接)" % bad)
    lo, hi, hi2 = int(cfg(tc, "min_steps")), int(cfg(tc, "max_steps")), int(cfg(tc, "max_steps_same_page"))
    if n < lo: E.append("steps:%d 步 < %d" % (n, lo))
    elif n > hi:
        pages = task.get("step_pages") or []
        if not (n <= hi2 and same_page_single(task, pages, tc)): E.append("steps:%d 步 > %d(同页单步格才可到 %d)" % (n, hi, hi2))
    if ops:
        unk = sorted({st.get("op") for st in steps if st.get("op") not in set(ops)})
        if unk: E.append("op:驱动没有的 op %s" % unk)
    tests = [t for t in task.get("tests") or [] if t.get("rt", "valid") == "valid"]
    if not tests: E.append("tests:没有有效 test")
    mxt = int(pack["max_tests"]) if pack and pack.get("max_tests") else int(cfg(tc, "max_tests_per_task"))
    if len(tests) > mxt: E.append("tests:%d 条 > max_tests_per_task %d" % (len(tests), mxt))
    vals = set()
    for t in task.get("tests") or []:
        lg = t.get("logic") or []
        if not lg: E.append("tests:%s 没有 logic 断言" % t.get("id"))
        for a in (t.get("gate") or []) + lg:
            at = a.get("at"); fr = a.get("from")
            if not isinstance(at, int) or not 1 <= at <= n: E.append("assert:%s at=%r 越界(1..%d)" % (t.get("id"), at, n))
            if fr is not None and (not isinstance(fr, int) or not 0 <= fr < (at or 0)): E.append("assert:%s from=%r 非法" % (t.get("id"), fr))
            if a.get("kind", "value") == "value" and a.get("op") not in ALLOWED_OPS: E.append("assert:%s 比较器 %r 不在注册表" % (t.get("id"), a.get("op")))
            if a.get("op") in ("eq", "contains") and a.get("value") == "": E.append("assert:%s %s \"\" 非法" % (t.get("id"), a.get("op")))
            if a.get("op") == "in" and all(x in ("", None) for x in a.get("value") or [None]): E.append("assert:%s in 只含空值" % t.get("id"))
            if known and root(a.get("path")) not in known and not str(a.get("path", "")).startswith("_"): E.append("assert:%s 路径 %s 不是快照字段" % (t.get("id"), a.get("path")))
            v = a.get("value")
            if judge_static and any(a is x for x in lg):
                import judge_mask as _JM
                if _JM.fclass(tc, root(a.get("path"))) in ("presentation", "aux"): E.append("judge:%s 断言落在 presentation / aux 字段 %s(不计分,改断言处理结果字段)" % (t.get("id"), a.get("path")))
                nmin = int((tc or {}).get("big_struct_min_keys") or 8)
                if a.get("op") in ("eq", "set_eq") and isinstance(v, (list, dict)) and len(v) >= nmin:
                    E.append("judge:%s %s 是 %d 项的整值 %s(≥%d,held-out 会拆:只断言本题动过的项 / 子键)" % (t.get("id"), a.get("path"), len(v), a.get("op"), nmin))
            if isinstance(v, str) and len(v.strip()) >= 3 and v != "$GT": vals.add(v.strip())
            elif isinstance(v, (int, float)) and len(str(v)) >= 3: vals.add(str(v))
    low = obj.lower()
    leak = leak_values(task, vals, obj)
    leak += [k for k in (known or ()) if len(k) >= 5 and re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(k.lower()), low) and re.search(r"[a-z][A-Z]|_", k)]
    leak += sorted({st.get("op") for st in steps if st.get("op") and "_" in st.get("op") and st["op"].lower() in low})
    if leak: E.append("leak:目的句含期望值 / 字段键 / op 名 %s" % sorted(set(leak))[:5])
    sg = steps_sig(task)
    if sg in (existing_sigs or {}) and existing_sigs[sg] != task.get("id") and not task.get("fix_of"): E.append("dup:existing 与 %s 步骤相同" % existing_sigs[sg])
    E += count_content_errors(task, tc)
    return E


def count_content_errors(task, tc, app=None):
    try:
        import count_content as _CC
        m = (tc or {}).get("_count_content_mode") or _CC.mode(app, tc)[0]
        if m != "enforce": return []
        r = _CC.scan([task], tc, None, app)
        return [x for ls in _CC.task_lines(r["items"]).values() for x in ls]
    except Exception as e:
        return ["count_content:检查没跑成 %s: %s" % (type(e).__name__, e)]


ITYPES = ("单功能", "规则", "生命周期", "数据流", "深依赖", "多实体", "状态机", "跨视图一致性", "鲁棒性")
DIM_ITYPE = {"③": "多实体", "⑥": "状态机", "⑦": "跨视图一致性"}


def labels(task, B):
    gs = [B.gaps.get(g) or {} for g in task.get("target_gaps") or []]
    it = []; cd = []
    for g in gs:
        tg = g.get("target") or {}
        if g.get("type") == "cell": it.append("单功能")
        elif g.get("type") == "dep":
            it.append("深依赖" if tg.get("depth") == "deep" else "数据流")
            if tg.get("distance") == "reload": it.append("生命周期")
            it += [DIM_ITYPE[d] for d in tg.get("dims") or [] if d in DIM_ITYPE]
            cd += ["%s×%s" % (tg.get("category"), d) for d in (tg.get("dims") or ["-"])]
    return {"itype": sorted(set(it), key=ITYPES.index) or ["单功能"], "cat_dim": sorted(set(cd)), "family": task.get("labels", {}).get("family")}


def blocks(B):
    par = {}
    def f(x):
        par.setdefault(x, x)
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    def u(a, b): par[f(a)] = f(b)
    for g in B.gaps.values():
        if g["status"] == "retired": continue
        tg = g.get("target") or {}
        if g["type"] == "cell": f("cell:" + str(tg.get("unit")))
        elif g["type"] == "dep":
            d = "dep:" + str(tg.get("class_id")); f(d)
            for k in ("writer", "reader"):
                if tg.get(k): u("cell:" + tg[k], d)
    grp = collections.defaultdict(list)
    for x in list(par): grp[f(x)].append(x)
    return [sorted(v) for v in grp.values()]


def demo_manifest(app, mode="all", B=None, cov=None):
    B = B or Book(app); cov = cov or coverage(app, B)
    import demos as _DM
    vid = lambda tid: _DM.rel(app, _DM.find(app, tid))
    try:
        import sc_prune as _SP; pruned = _SP.pruned_ids(app)
    except Exception: pruned = set()
    done = lambda g: g["status"] in ("closed", "waived", "retired")
    cells = {}; deps = {}
    for gid, g in B.gaps.items():
        if g["status"] == "retired": continue
        tg = g.get("target") or {}; by = [x for x in (cov.get(gid) or {}).get("by") or [] if x not in pruned]
        e = {"status": g["status"], "tasks": by, "videos": [v for v in map(vid, by) if v], "waived": g["status"] == "waived"}
        if g["type"] == "cell": cells[tg.get("unit")] = dict(e, conclusion=tg.get("conclusion"))
        elif g["type"] == "dep": deps[tg.get("class_id")] = dict(e, writer=tg.get("writer"), reader_view=tg.get("reader_view"), category=tg.get("category"), dims=tg.get("dims"))
    all_done = all(done(g) for g in B.gaps.values())
    bl = []
    for i, items in enumerate(blocks(B), 1):
        gs = [B.gaps.get(x) for x in items if B.gaps.get(x)]
        ready = all(done(g) for g in gs) if mode == "blocks" else all_done
        bl.append({"block": "B%03d" % i, "items": items, "ready": ready, "open": [g["id"] for g in gs if not done(g)]})
    M = {"version": 1, "app": os.path.abspath(app), "ts": now(), "mode": mode, "all_closed": all_done,
         "note": "held-out 开始时机(默认策略):F、D 全部关闭或豁免后(mode=all,缺省);mode=blocks 仅作可选开关",
         "cells": cells, "dep_classes": deps, "blocks": bl, "ready_blocks": [b["block"] for b in bl if b["ready"]],
         "demonstrated_cells": sorted(u for u, e in cells.items() if e["status"] == "closed"),
         "demonstrated_dep_classes": sorted(c for c, e in deps.items() if e["status"] == "closed"),
         "waived": sorted([u for u, e in cells.items() if e["waived"]] + [c for c, e in deps.items() if e["waived"]])}
    jdump(M, os.path.join(app, "logs", "showcase", "demo_manifest.json"))
    return M


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="展示层账本工具:manifest(演示清单)/ cover(覆盖重算)/ seed(并入种子)")
    ap.add_argument("cmd", choices=["manifest", "cover", "seed", "suspend", "unsuspend"]); ap.add_argument("--app", default=".")
    ap.add_argument("--gap"); ap.add_argument("--reason", default=""); ap.add_argument("--by", default="reviewer")
    ap.add_argument("--mode", default="all", choices=["all", "blocks"], help="all(缺省,默认策略):F、D 全关后才 ready;blocks 只是开关")
    ap.add_argument("--force", action="store_true", help="manifest:没全关也写(标 all_closed=false,held-out 不应据此开工)")
    a = ap.parse_args(argv); app = os.path.abspath(a.app)
    if a.cmd in ("suspend", "unsuspend"):
        with locked(app):
            B = Book(app); g = B.suspend(a.gap, a.reason, a.by) if a.cmd == "suspend" else B.unsuspend(a.gap, a.by, a.reason); B.save(); print(g["status"])
        return 0
    if a.cmd == "seed":
        B = Book(app); n = seed(app, B); B.save(); print(json.dumps({"added": n, "counts": B.counts()}, ensure_ascii=False)); return 0
    if a.cmd == "cover":
        print(json.dumps(coverage(app), ensure_ascii=False, indent=1)); return 0
    B = Book(app)
    if a.mode == "all" and not a.force and not all(g["status"] in ("closed", "waived", "retired") for g in B.gaps.values()):
        c = B.counts(); print("manifest:F、D 还没全部关闭或豁免(%s);held-out 应在全部关闭后开始。--force 可强写草稿" % json.dumps(c, ensure_ascii=False)); return 3
    M = demo_manifest(app, a.mode, B)
    print(json.dumps({k: M[k] for k in ("all_closed", "ready_blocks")} | {"cells": len(M["demonstrated_cells"]), "dep_classes": len(M["demonstrated_dep_classes"])}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    import sys as _s
    _s.exit(main())
