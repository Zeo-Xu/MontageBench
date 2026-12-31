#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review_override.py — Audited override registry for LLM review and judge self-check."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, datetime, hashlib, json, os, re, sys

SKILL = os.path.dirname(_mf_T)
FILES = {"showcase": os.path.join("logs", "showcase", "llm_review_resolved.json"), "heldout": os.path.join("logs", "heldout_llm_review_resolved.json")}
EVIDENCE_TYPES = ("real_device", "receipt", "driver", "frames", "oracle", "decision_ref")
RULES = ("evidence_override", "used_only_override")
VERSION = "review_override/1.0"
SELFCHECK_FILES = {"showcase": os.path.join("logs", "showcase", "selfcheck_override.json"), "heldout": os.path.join("logs", "heldout_selfcheck_override.json")}
SELFCHECK_ATTEST = {"date_unshiftable": ("值不含日期", "日期由题内步骤设定")}


def _jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def task_sha(t):
    core = {"clean_steps": t.get("clean_steps"), "tests": [{k: tt.get(k) for k in ("id", "gate", "logic")} for tt in t.get("tests") or []],
            "objective": t.get("objective")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def load(app, src="heldout"):
    out = {}
    order = ("heldout", "showcase") if src == "showcase" else ("heldout",)
    for s in order:
        d = _jload(os.path.join(app, FILES[s]), {}) or {}
        if isinstance(d, dict): out.update({k: v for k, v in d.items() if not str(k).startswith("_")})
    return out


def is_override(e): return isinstance(e, dict) and e.get("kind") == "override"


def target_cells(task, gaps=None):
    import sc_common as SC
    out = set()
    for g in SC.split_target_gaps(task.get("target_gaps") or task.get("_gaps") or [], gaps)[0]:
        g = str(g)
        if ":" in g: g = g.split(":", 1)[1]
        out.add(g.lower())
        cell = g.split("::", 1)[-1]
        out.add(cell.lower())
        if "|" in cell: out.add(cell.split("|", 1)[1].lower())
    return out


def _canon_decision(dec):
    """Check canonical skill root for a relative decision file path."""
    try:
        import forge_paths as FP
        return os.path.exists(os.path.join(FP.canon_skill(), dec))
    except Exception:
        return False


def validate(e, task=None, src="heldout", skill=SKILL, app=None):
    if isinstance(e, str): e = {"reason": e}
    if not isinstance(e, dict): return False, "条目不是 dict"
    if len(str(e.get("reason") or "")) < 8: return False, "reason 少于 8 字"
    if not is_override(e): return True, "simple"
    dec = str(e.get("decision") or "").strip()
    if dec.startswith("standards/"):
        if not (os.path.exists(os.path.join(skill, dec)) or _canon_decision(dec)):
            return False, "decision 必须指向存在的文件(%r)" % dec
    elif not re.match(r"^[PR]\d+\b", dec):
        return False, "decision 必须引用策略条款(如 'standards/POLICY.md')或指向存在的策略文件(%r)" % dec
    ev = [x for x in e.get("evidence") or [] if isinstance(x, dict) and x.get("type") in EVIDENCE_TYPES and str(x.get("ref") or "").strip()]
    if not ev: return False, "没有合格证据(evidence 至少 1 条，type ∈ %s，ref 非空)" % (EVIDENCE_TYPES,)
    if task is not None and e.get("task_sha") and e["task_sha"] != task_sha(task):
        return False, "题面在 override 之后改过(task_sha %s ≠ %s)，要重审" % (e["task_sha"], task_sha(task))
    if e.get("rule") == "used_only_override":
        c = str(e.get("cell") or "").strip().lower()
        if not c: return False, "used_only_override 要写 cell(顺路操作的格)"
        if src == "showcase" and task is not None:
            import sc_common as SC
            tcs = target_cells(task, SC.book_gaps(app) if app else None)
            if c in tcs or c.split("::", 1)[-1] in tcs:
                return False, "used_only_override 不适用: %s 是本展示题要关的 effect 类目标缺口，展示层关缺口需要实质断言(standards/POLICY.md)" % c
    return True, "override"


def applies(app, task, src="heldout", entries=None):
    E = entries if entries is not None else load(app, src)
    e = E.get(task.get("id"))
    if not is_override(e): return False, e, "无 override"
    ok, why = validate(e, task, src, app=app)
    return ok, e, why


def add(app, src, tid, reason, decision, evidence, by=None, rule=None, cell=None, task=None):
    p = os.path.join(app, FILES[src]); d = _jload(p, {}) or {}
    e = {"kind": "override", "reason": reason, "by": by or "reviewer", "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
         "decision": decision, "evidence": evidence, "src": src, "rule": rule or "evidence_override", "version": VERSION}
    if cell: e["cell"] = cell
    if task is not None: e["task_sha"] = task_sha(task)
    ok, why = validate(e, task, src, app=app)
    if not ok: raise SystemExit("override 不合法:%s" % why)
    d[tid] = e
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"; json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, p)
    return e


def load_selfcheck(app, src=None):
    out = {}
    for s in ([src] if src else ("heldout", "showcase")):
        d = _jload(os.path.join(app, SELFCHECK_FILES[s]), {}) or {}
        if not isinstance(d, dict): continue
        for k, v in d.items():
            if str(k).startswith("_"): continue
            out.setdefault(k, []).extend(x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict))
    return out


def _value_has_date(v):
    try:
        import rules_content as RC
        return bool(RC.DATE_RE.search(json.dumps(v, ensure_ascii=False, default=str)))
    except Exception:
        return False


def validate_selfcheck(e, task=None, skill=SKILL):
    if not isinstance(e, dict) or e.get("kind") != "selfcheck_override": return False, "不是 selfcheck_override 条目"
    ok, why = validate(dict(e, kind="override", rule="evidence_override"), task, e.get("src") or "heldout", skill)
    if not ok: return False, why
    if not e.get("task_sha"): return False, "task_sha 必填(判卷自检 override 绑定题面)"
    W = [str(w) for w in e.get("why") or [] if str(w).strip()]
    if not W: return False, "why 为空(要写被 override 的自检码，如 date_unshiftable)"
    part = e.get("part")
    if part not in ("gate", "logic"): return False, "part 必须是 gate / logic(%r)" % part
    try: idx = int(e.get("idx"))
    except Exception: return False, "idx 不是整数(%r)" % e.get("idx")
    x = None
    if task is not None:
        tt = next((y for y in task.get("tests") or [] if y.get("id") == e.get("test")), None)
        if tt is None: return False, "题里找不到 test %r" % e.get("test")
        L = tt.get(part) or []
        if not 0 <= idx < len(L): return False, "%s/%s[%d] 越界(共 %d 条)" % (e.get("test"), part, idx, len(L))
        x = L[idx]
        if str(x.get("path")) != str(e.get("path")): return False, "定位不一致: %s/%s[%d] 的 path 是 %r，override 写的是 %r" % (e.get("test"), part, idx, x.get("path"), e.get("path"))
    att = {str(a).strip() for a in e.get("attest") or []}
    for w in W:
        need = [a for a in SELFCHECK_ATTEST.get(w, ()) if a not in att]
        if need: return False, "%s 的 override 要在 attest 里写明 %s(standards/POLICY.md)" % (w, " + ".join("“%s”" % a for a in need))
        if w == "date_unshiftable" and x is not None and _value_has_date(x.get("value")):
            return False, "date_unshiftable 只适用于不含日期的相对词；该断言期望值含日期 %r，不适用" % (str(x.get("value"))[:60],)
    return True, "selfcheck_override"


def selfcheck_resolve(app, task, item, entries=None):
    E = entries if entries is not None else load_selfcheck(app)
    why = list(item.get("why") or []); used = []
    for e in E.get(task.get("id")) or []:
        if e.get("test") != item.get("test") or e.get("part", "logic") != item.get("kind", "logic"): continue
        try:
            if int(e.get("idx")) != int(item.get("idx")): continue
        except Exception: continue
        if not validate_selfcheck(e, task)[0]: continue
        cov = set(e.get("why") or [])
        if cov & set(why): why = [w for w in why if w not in cov]; used.append(e)
    return why, used


def add_selfcheck(app, src, tid, test, part, idx, why, reason, decision, evidence, attest=None, by=None, task=None):
    if task is None: raise SystemExit("判卷自检 override 必须给出当前题面(题号 %s 不在 tasks/ledger.json;用 --candidates 指定)" % tid)
    tt = next((y for y in task.get("tests") or [] if y.get("id") == test), None) or {}
    L = tt.get(part) or []
    path = L[int(idx)].get("path") if 0 <= int(idx) < len(L) else None
    e = {"kind": "selfcheck_override", "test": test, "part": part, "idx": int(idx), "path": path, "why": list(why or []), "reason": reason,
         "by": by or "reviewer", "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "decision": decision, "evidence": evidence,
         "attest": list(attest or []), "src": src, "rule": "evidence_override", "version": VERSION, "task_sha": task_sha(task)}
    ok, w = validate_selfcheck(e, task)
    if not ok: raise SystemExit("判卷自检 override 不合法:%s" % w)
    p = os.path.join(app, SELFCHECK_FILES[src]); d = _jload(p, {}) or {}
    cur = [x for x in d.get(tid) or [] if not (x.get("test") == test and x.get("part") == part and int(x.get("idx", -1)) == int(idx))]
    d[tid] = cur + [e]
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"; json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, p)
    return e


def _ledger(app):
    L = _jload(os.path.join(app, "tasks", "ledger.json"), []) or []
    return {t.get("id"): t for t in (L.get("tasks") if isinstance(L, dict) else L) if isinstance(t, dict)}


def _parse_ev(xs):
    out = []
    for x in xs or []:
        t, _, ref = x.partition(":")
        out.append({"type": t.strip(), "ref": ref.strip()})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--app", default=".")
    sp = ap.add_subparsers(dest="cmd", required=True)
    pa = argparse.ArgumentParser(add_help=False); pa.add_argument("--app", dest="app2", default=None)
    a1 = sp.add_parser("add", parents=[pa]); a1.add_argument("--src", choices=list(FILES), required=True); a1.add_argument("--id", required=True)
    a1.add_argument("--reason", required=True); a1.add_argument("--decision", required=True); a1.add_argument("--evidence", action="append", default=[])
    a1.add_argument("--by"); a1.add_argument("--rule", choices=RULES); a1.add_argument("--cell"); a1.add_argument("--candidates", default=None, help="题不在 tasks/ledger.json 时从这份候选文件取题面")
    a1.add_argument("--scope", choices=("review", "selfcheck"), default="review", help="review = 审题门(缺省);selfcheck = 判卷自检逐断言")
    a1.add_argument("--test"); a1.add_argument("--part", choices=("gate", "logic"), default="logic"); a1.add_argument("--idx", type=int)
    a1.add_argument("--why", action="append", default=[], help="selfcheck:被 override 的自检码(可多次)"); a1.add_argument("--attest", action="append", default=[], help="selfcheck:前提声明(可多次)")
    a2 = sp.add_parser("check", parents=[pa]); a2.add_argument("--src", choices=list(FILES), default=None)
    a2.add_argument("--scope", choices=("review", "selfcheck"), default="review")
    a = ap.parse_args(argv); app = os.path.abspath(a.app2 or a.app)
    T = _ledger(app)
    if a.cmd == "add":
        task = T.get(a.id)
        if task is None and a.candidates:
            C = _jload(os.path.join(app, a.candidates), []) or []
            task = next((t for t in (C.get("tasks") if isinstance(C, dict) else C) if isinstance(t, dict) and t.get("id") == a.id), None)
        if a.scope == "selfcheck":
            if not a.test or a.idx is None or not a.why: raise SystemExit("--scope selfcheck 要给 --test / --idx / --why")
            e = add_selfcheck(app, a.src, a.id, a.test, a.part, a.idx, a.why, a.reason, a.decision, _parse_ev(a.evidence), a.attest, a.by, task)
            print("判卷自检 override 已记:%s %s/%s[%d] %s → %s(task_sha=%s)" % (a.id, a.test, a.part, a.idx, ",".join(a.why), SELFCHECK_FILES[a.src], e.get("task_sha")))
            return 0
        e = add(app, a.src, a.id, a.reason, a.decision, _parse_ev(a.evidence), a.by, a.rule, a.cell, task)
        print("override 已记:%s → %s(task_sha=%s)" % (a.id, FILES[a.src], e.get("task_sha")))
        return 0
    bad = 0
    if a.scope == "selfcheck":
        for s in ([a.src] if a.src else list(SELFCHECK_FILES)):
            for tid, es in sorted(load_selfcheck(app, s).items()):
                for e in es:
                    ok, why = validate_selfcheck(e, T.get(tid))
                    bad += not ok
                    print("%-9s %-14s %s/%s[%s] %-24s %-8s %s" % (s, tid, e.get("test"), e.get("part"), e.get("idx"), ",".join(e.get("why") or []), "OK" if ok else "INVALID", why))
        return 2 if bad else 0
    for s in ([a.src] if a.src else list(FILES)):
        E = _jload(os.path.join(app, FILES[s]), {}) or {}
        for tid, e in sorted(E.items()):
            ok, why = validate(e, T.get(tid), s, app=app)
            bad += not ok
            print("%-9s %-14s %-8s %s" % (s, tid, "OK" if ok else "INVALID", why))
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
