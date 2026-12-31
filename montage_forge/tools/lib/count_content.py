#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, re

VERSION = "count_content/1.0"
WEAK = {"ne", "not_null", "exists", "flip", "is_null", "null"}
SHAPES = {"int_line": r"\d+", "frac_line": r"\d+/\d+"}
DEFAULT_PAIRS = [
    {"field": "rowCount", "content": ["cells", "rows", "outputLines", "output"], "what": "行数"},
    {"field": "columnCount", "content": ["cells", "columns", "outputLines", "output"], "what": "列数"},
    {"field": "itemCount", "content": ["items", "list", "rows"], "what": "条目数"},
    {"field": "wordCount", "content": ["content", "text", "output"], "what": "字数"},
    {"field": "charCount", "content": ["content", "text", "output"], "what": "字符数"},
    {"field": "searchCount", "content": ["searchResults", "searchMatches", "results"], "what": "搜索命中数"},
]
NAV_RE = re.compile(r"^(open_|to_|go_|goto|nav|close|escape|esc$|hover|scroll|focus|select_tab|switch_tab|tab_|home|back$|navigate|open$|show_|view$|toggle_panel)")


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def segs(path): return [s for s in re.split(r"[/.]", str(path or "")) if s and not s.isdigit()]


def root(path): return str(path or "").split("/")[0]


def get_path(state, path):
    cur = state
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur


def fclass(tc, r):
    import fnmatch
    fc = (tc or {}).get("field_class") or {}
    if r in fc: return fc[r]
    for k, v in fc.items():
        if any(ch in k for ch in "*?[") and fnmatch.fnmatchcase(r, k): return v
    return None


def _norm_entry(e, src):
    if not isinstance(e, dict) or not e.get("field") or not e.get("content"): return None
    c = e["content"] if isinstance(e["content"], list) else [e["content"]]
    return {"field": str(e["field"]), "content": [str(x) for x in c], "shape": e.get("shape"), "what": e.get("what") or str(e["field"]),
            "owner": e.get("owner") if isinstance(e.get("owner"), dict) else None, "src": src}


def pairs(tc, app=None, model=None):
    tc = tc or {}; raw, src = None, None
    cf = tc.get("count_fields")
    if isinstance(cf, list): raw, src = cf, "tier_config.count_fields"
    elif isinstance(cf, dict): raw, src = [{"field": k, "content": v} for k, v in cf.items() if not str(k).startswith("_")], "tier_config.count_fields"
    if raw is None:
        M = model if model is not None else (_load(os.path.join(app, "deps", "statemodel.json")) if app else None)
        got = []
        for rid, r in ((M or {}).get("readers") or {}).items():
            co = (r or {}).get("count_of") if isinstance(r, dict) else None
            for e in (co if isinstance(co, list) else [co] if isinstance(co, dict) else []):
                for f in ([e.get("field")] if e.get("field") else list(r.get("fields") or [])):
                    got.append(dict(e, field=f))
        if got: raw, src = got, "deps/statemodel.json readers.count_of"
    if raw is None: raw, src = DEFAULT_PAIRS, "缺省内置口径"
    pres = set(tc.get("nav_fields") or []) | {"_env", tc.get("page_field") or "page"}
    out, dropped = [], []
    for e in raw:
        n = _norm_entry(e, src)
        if not n: continue
        r0 = n["field"].split(".")[0]
        if r0 in pres or fclass(tc, r0) in ("presentation", "aux"): dropped.append(n["field"]); continue
        out.append(n)
    return out, src, sorted(set(dropped))


def field_match(entry, path):
    f = entry["field"].split("."); s = segs(path)
    return s[:len(f)] == f


def shape_ok(entry, value):
    sh = entry.get("shape")
    if not sh: return True
    if not isinstance(value, str) or value.strip() in ("", "$GT") or "$GT" in value: return None
    rx = sh.get("match") if isinstance(sh, dict) else SHAPES.get(sh)
    if not rx: return True
    return any(re.fullmatch(rx, x.strip()) for x in value.split("\n"))


def _valid_tests(t):
    return [tt for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup")]


def substantive(a):
    if a.get("kind", "value") != "value": return False
    if a.get("op", "eq") in WEAK: return False
    return a.get("value") not in (None, "")


def count_asserts(t, tc, entries, states_of=None):
    out = []; S = None
    for tt in _valid_tests(t):
        for i, a in enumerate(tt.get("logic") or []):
            if a.get("kind", "value") != "value": continue
            es = [e for e in entries if field_match(e, a.get("path"))]
            if not es: continue
            v = a.get("value"); known = True
            if any(e.get("shape") for e in es) and shape_ok({"shape": "int_line"}, v) is None:
                if S is None and states_of: S = states_of(t.get("id")) or []
                at = int(a.get("at") or 0)
                if S and 0 <= at < len(S) and isinstance(S[at], dict): v = get_path(S[at], a.get("path"))
                if shape_ok({"shape": "int_line"}, v) is None: known = False
            hit = [e for e in es if shape_ok(e, v) is not False] if known else list(es)
            if hit: out.append((tt, i, a, hit, known))
    return out


SCOPES = ("task", "read", "strict")


def scope_of(tc):
    s = (tc or {}).get("count_content_scope") or "task"
    return s if s in SCOPES else "task"


def same_read(steps, k, at, nav, tc):
    lo, hi = sorted((int(k), int(at)))
    return all(0 <= j - 1 < len(steps) and passive(steps[j - 1], nav, tc) for j in range(lo + 1, hi + 1))


def scan(tasks, tc, states_of=None, app=None, entries=None, scope=None):
    if entries is None: entries, src, dropped = pairs(tc, app)
    else: src, dropped = "传入", []
    sc = scope or scope_of(tc); nav = nav_ops(tc)
    items = []; n_count = 0; with_count = set(); by_field = {}
    for t in tasks or []:
        if not isinstance(t, dict) or t.get("nonscoring"): continue
        ca = count_asserts(t, tc, entries, states_of)
        if not ca: continue
        with_count.add(t.get("id"))
        V = _valid_tests(t); steps = t.get("clean_steps") or []
        for tt, i, a, hit, known in ca:
            n_count += 1; at = int(a.get("at") or 0)
            pool = [x for x in tt.get("logic") or [] if substantive(x)]
            for t2 in V:
                if t2 is tt: continue
                for x in t2.get("logic") or []:
                    if not substantive(x): continue
                    k = int(x.get("at") or 0)
                    if sc == "task" or k == at or (sc == "read" and same_read(steps, k, at, nav, tc)): pool.append(x)
            have = {root(x.get("path")) for x in pool}
            if known: miss = [e for e in hit if not (set(e["content"]) & have)]
            else: miss = [] if any(set(e["content"]) & have for e in hit) else hit
            if not miss: continue
            need = []
            for e in miss:
                for c in e["content"]:
                    if c not in need: need.append(c)
            it = {"task": t.get("id"), "src": t.get("src"), "scope": sc, "test": tt.get("id"), "idx": i, "at": at, "path": a.get("path"), "op": a.get("op", "eq"),
                  "value": a.get("value"), "what": [e["what"] for e in miss], "need": need, "shape_known": known,
                  "entries": [{k: e.get(k) for k in ("field", "shape", "content", "owner", "what")} for e in miss]}
            items.append(it)
            for e in miss: by_field[e["what"]] = by_field.get(e["what"], 0) + 1
    tids = []
    for x in items:
        if x["task"] not in tids: tids.append(x["task"])
    by_task_field = {}
    for x in items:
        for w in x["what"]: by_task_field.setdefault(w, set()).add(x["task"])
    return {"version": VERSION, "scope": sc, "items": items, "tasks": tids, "n": len(items), "n_tasks": len(tids), "by_field": by_field,
            "by_field_tasks": {k: len(v) for k, v in by_task_field.items()}, "n_count": n_count, "n_tasks_with_count": len(with_count),
            "pairs_src": src, "pairs": [e["field"] + ("[%s]" % (e["shape"] if isinstance(e.get("shape"), str) else "match") if e.get("shape") else "") + "→" + "/".join(e["content"]) for e in entries],
            "dropped": dropped}


def frozen(app): return bool(app) and os.path.exists(os.path.join(app, "FREEZE_NOTE.md"))


def mode(app, tc=None):
    """→ (mode, why); mode ∈ off / report / enforce"""
    tc = tc if tc is not None else (_load(os.path.join(app, "tier_config.json"), {}) or {})
    m = tc.get("count_content_lint", True)
    if m is False or m == "off": return "off", "tier_config.count_content_lint=false"
    if m in ("report", "enforce"): return m, "tier_config.count_content_lint=%s" % m
    if frozen(app): return "report", "冻结包(有 FREEZE_NOTE.md)，只报告"
    return "enforce", "enforce"


WHERE = {"task": "同题没有", "read": "同 test / 同一读点没有", "strict": "同 test / 同读步没有"}


def task_lines(items):
    out = {}
    for x in items:
        out.setdefault(x["task"], []).append("count_content:%s %s@%s(%s)只断言计数,%s它所计对象的内容断言(要配 %s 之一)" % (
            x["test"], x["path"], x["at"], "、".join(x["what"]), WHERE.get(x.get("scope"), WHERE["task"]), " / ".join(x["need"])))
    return out


def nav_ops(tc, model=None):
    tc = tc or {}
    s = set(tc.get("nav_ops") or []) | {tc.get("home_op") or "home"}
    for v in (tc.get("page_enter") or {}).values():
        for x in v if isinstance(v, list) else []:
            if isinstance(x, dict) and x.get("op"): s.add(x["op"])
    return s


def passive(step, nav, tc):
    op = str((step or {}).get("op") or "")
    life = set()
    lraw = (tc or {}).get("lifecycle_ops")
    if isinstance(lraw, dict):
        for k, v in lraw.items():
            for x in (v if isinstance(v, list) else [v]):
                life.add(x.get("op") if isinstance(x, dict) else str(x))
    elif isinstance(lraw, list):
        for x in lraw:
            life.add(x.get("op") if isinstance(x, dict) else str(x))
    elif isinstance(lraw, str) and lraw:
        life.add(lraw)
    if op in life - {"back"} or op in ("reload", "undo", "redo"): return False
    return op in nav or bool(NAV_RE.match(op))


def _invisible(state, field, tc):
    nv = state.get("_nv")
    nvs = set(nv) if isinstance(nv, (list, tuple, set)) else set()
    if isinstance(nv, dict): nvs = {k for k, v in nv.items() if v}
    return field in nvs or root(field) in nvs or field in set((tc or {}).get("nonvisible_fields") or [])


def _empty(v): return v in (None, "", [], {})


def runs_of_dirs(app, dirs=("oracle_generation", "oracle_generation_probe")):
    def f(tid):
        for d in dirs:
            o = _load(os.path.join(app, d, "%s.json" % tid))
            if not o: continue
            rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
            if rs: return d, rs
        return None, []
    return f


def _try_at(it, e, P, k, at, runs, tc, big_min):
    if k < 1 or any(len(r) <= k for r in runs): return None, "%s@%d 没有读值" % (P, k)
    if any(_invisible(r[k], P, tc) for r in runs): return None, "%s@%d 不可见(_nv)" % (P, k)
    vals = [r[k].get(P) for r in runs]
    if any(_empty(v) for v in vals): return None, "%s@%d 为空" % (P, k)
    if len({J(v) for v in vals}) > 1: return None, "%s@%d 两趟不一致" % (P, k)
    ow = e.get("owner")
    if ow:
        cp = str(it["path"]).split("/"); cp[-1] = ow.get("count") or "title"
        co = [get_path(r[at], "/".join(cp)) for r in runs]; ct = [r[k].get(ow.get("content") or "current") for r in runs]
        if _empty(co[0]) or len({J(x) for x in co + ct}) > 1:
            return None, "%s@%d 内容视图的对象(%s)与计数对象(%s)不是同一个" % (P, k, J(ct[0])[:40], J(co[0])[:40])
    v = vals[0]
    if isinstance(v, (list, dict)) and len(v) >= big_min: return None, "%s@%d 是 %d 项的整值(≥%d,要拆成逐项断言)" % (P, k, len(v), big_min)
    return {"kind": "value", "path": P, "op": "eq", "value": v, "at": k, "src": "count_content_fix", "for": it["path"]}, None


def fix_one(t, it, tc, runs, nav, big_min=8, scope="task"):
    steps = t.get("clean_steps") or []; n = len(steps); at = it["at"]
    if not runs: return None, "没有签收读值(oracle_generation / probe 都没有可用的趟)", None
    if len(runs) < 2: return None, "只有 1 趟读值,无法确认两趟一致", None
    m = min(len(r) for r in runs)
    if m <= at: return None, "读值趟数据不全(states 短于 at=%d)" % at, None
    same = [k for k in range(1, m) if same_read(steps, k, at, nav, tc)]
    same.sort(key=lambda x: (abs(x - at), -x))
    other = [] if scope != "task" else sorted([k for k in range(1, m) if k not in same], key=lambda x: (x > at, abs(x - at)))
    reasons = []
    for tag, ks in (("same", same), ("other", other)):
        for e in it["entries"]:
            for P in e["content"]:
                for k in ks:
                    new, why = _try_at(it, e, P, k, at, runs, tc, big_min)
                    if new: return new, None, tag
                    if tag == "same": reasons.append(why)
    rs = []
    for x in reasons:
        if x not in rs: rs.append(x)
    return None, ("同一读点:" + "; ".join(rs[:3]) if rs else "计数读步前后只隔导航步的范围内找不到内容字段") + (";同题其它读点也没有可见、两趟一致且对象相同的内容" if other else ""), None


def fix_plan(tasks, tc, runs_of, app=None, items=None, nav=None, eval_check=None, scope=None):
    sc = scope or scope_of(tc)
    if items is None: items = scan(tasks, tc, (lambda tid: (runs_of(tid)[1] or [None])[0]), app, scope=sc)["items"]
    nav = nav if nav is not None else nav_ops(tc)
    by = {t.get("id"): t for t in tasks if isinstance(t, dict)}
    big_min = int((tc or {}).get("big_struct_min_keys") or 8)
    fixable, manual, covered = [], [], []
    done = {}
    for it in items:
        t = by.get(it["task"])
        key = (it["task"], "*" if sc == "task" else it["test"])
        src, runs = runs_of(it["task"])
        for e in it["entries"]:
            one = dict(it, entries=[e], what=[e["what"]], need=list(e["content"]))
            have = done.get(key, set())
            if set(e["content"]) & have: covered.append(dict(one, covered_by=sorted(have))); continue
            new, why, tag = fix_one(t, one, tc, runs, nav, big_min, sc)
            if new and eval_check:
                ok, w2 = eval_check(t, new, runs, it["test"])
                if not ok: new, why = None, w2
            if new: fixable.append(dict(one, add=new, read=tag, runs_src=src)); done.setdefault(key, set()).add(new["path"])
            else: manual.append(dict(one, reason=why, runs_src=src))
    keep = []
    for m in manual:
        have = done.get((m["task"], "*" if sc == "task" else m["test"]), set())
        if set(m["entries"][0]["content"]) & have: covered.append(dict(m, covered_by=sorted(have)))
        else: keep.append(m)
    return {"fixable": fixable, "manual": keep, "covered": covered, "scope": sc}


def apply_fix(task, fixes):
    n = 0
    for f in fixes:
        for tt in task.get("tests") or []:
            if tt.get("id") == f["test"]:
                tt.setdefault("logic", []).append(dict(f["add"])); n += 1; break
    return n
