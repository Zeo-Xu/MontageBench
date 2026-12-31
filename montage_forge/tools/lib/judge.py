#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge.py — Deterministic 5-state task & assertion evaluator built on comparators.py."""
import collections, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import comparators as CMPR  # noqa: E402

ERROR_RATE_MAX = 0.02
QUOTE_OPS_RX = re.compile(r"(?i)quote|typograph|smart|case|upper|lower|capital|title")
SETTING_ROOT_RX = re.compile(r"(?i)setting|config|pref|display|plugin|hotkey|option")
LABEL_ARGS = ("name", "label", "key", "setting", "option", "field", "target", "toggle", "item", "title")


def sha8(p):
    try:
        return hashlib.sha256(open(p, "rb").read()).hexdigest()[:8]
    except Exception:
        return None


def comparators_meta():
    pm = getattr(CMPR, "__file__", None) or os.path.join(HERE, "comparators.py")
    ph = os.path.join(HERE, "comparators.py")
    out = {
        "registry": CMPR.REGISTRY_NAME,
        "version": CMPR.VERSION,
        "sha256": hashlib.sha256(open(pm, "rb").read()).hexdigest(),
        "path": os.path.realpath(pm),
        "options": dict(CMPR.OPTIONS),
        "names": sorted(getattr(CMPR, "COMPARATORS", {}) or {}),
    }
    if os.path.exists(ph) and os.path.realpath(ph) != os.path.realpath(pm):
        out["path_here"] = os.path.realpath(ph)
        out["sha256_here"] = hashlib.sha256(open(ph, "rb").read()).hexdigest()
        out["mismatch"] = (
            "imported comparators does not match sibling comparators.py (sys.path / sys.modules mismatch): "
            "got %s, expected %s" % (out["path"], out["path_here"])
        )
    return out


def aid(r):
    return (r["tid"], r["test"], r["kind"], r["tpos"], r["idx"])


def ash(a):
    return hashlib.sha1(json.dumps(a, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def path_root(a):
    return (a.get("path") or "<reach>").split("/")[0]


def og_path(a):
    return ((a or {}).get("vis_index") or {}).get("path_orig") or (a or {}).get("path")


def _vis_view(snap, vi):
    root, hidden = vi.get("root"), vi.get("hidden") or {}
    if not isinstance(snap, dict) or not isinstance(snap.get(root), list) or not hidden:
        return snap
    s = dict(snap)
    s[root] = [c for c in snap[root] if not (isinstance(c, dict) and all(c.get(k) == v for k, v in hidden.items()))]
    return s


def _state(snap, show_fn):
    if not isinstance(snap, dict) or not snap:
        return {"snap": snap if isinstance(snap, dict) else None, "show": set(), "unread": True}
    return {"snap": snap, "show": set(snap.get("_show") or []) or (show_fn(snap) if show_fn else set()), "unread": False}


def judge_task5(res, key, reach_ops, decls, rel_expected=None, show_fn=None, quote_ops=False, page_field="page", evaluator=None):
    n = key["n_steps"]
    missing = res is None
    res = res or {"task": key["id"], "per_step": [], "snap0": None}
    per_in = {p["index"]: p for p in res.get("per_step") or []}
    states = [None] * (n + 1)
    states[0] = _state(res.get("snap0"), show_fn) if not missing else {"snap": None, "show": set(), "unread": True}
    steps = []
    for i in range(1, n + 1):
        p = per_in.get(i - 1)
        if missing:
            E, st = True, {"snap": None, "show": set(), "unread": True}
        elif p is None:
            E, st = False, None
        else:
            E = bool(p.get("E", False))
            st = _state(p.get("snap"), show_fn) if E else (None if p.get("snap") is None else _state(p.get("snap"), show_fn))
        states[i] = st
        steps.append({"i": i - 1, "op": (p or {}).get("op"), "E": E, "unread": bool(E and (st is None or st["unread"]))})

    rows = []
    gate_failed = set()
    checks = collections.defaultdict(list)
    n_pin = 0
    for tpos, t in enumerate(key["tests"]):
        for kind in ("gate", "logic"):
            for idx, a in enumerate(t.get(kind) or []):
                if a.get("kind") == "pin":
                    n_pin += 1
                    continue
                checks[max(1, min(int(a["at"]), n))].append((kind, tpos, idx, t, a))

    for i in range(1, n + 1):
        E = steps[i - 1]["E"]
        after = states[i]
        for kind, tpos, idx, t, a in checks[i]:
            row = {
                "tid": key["id"], "test": t["id"], "tpos": tpos, "kind": kind, "idx": idx,
                "assert": a, "step": i, "conv": bool(t.get("convention")),
                "sha": ash(a), "note": None, "blocked": False, "reason": None, "observed": None,
            }
            if not E:
                row.update(v=CMPR.FAIL, note="not executed")
            else:
                j = max(0, min(int(a.get("from", i - 1)), i - 1))
                before = states[j] or {"snap": {}, "show": set()}
                after_ = after or {"snap": None, "show": set()}
                vi = a.get("vis_index") if evaluator is None else None
                if vi:
                    before = dict(before, snap=_vis_view(before.get("snap"), vi))
                    after_ = dict(after_, snap=_vis_view(after_.get("snap"), vi))
                exp = rel_expected(a, after_) if (rel_expected and isinstance(after_.get("snap"), dict) and after_.get("snap")) else None
                page = after_["snap"].get(page_field) if isinstance(after_.get("snap"), dict) else None
                if evaluator is not None:
                    if after is None or after.get("unread"):
                        v, o, why = CMPR.FAIL, None, "legacy: missing snapshot treated as unexecuted"
                    else:
                        v, o, why = (CMPR.PASS if evaluator(a, before, after_) else CMPR.FAIL), None, None
                else:
                    v, o, why = CMPR.eval_assert5(a, before, after_, decls, page, expected=exp, quote_ops=quote_ops)
                row.update(v=v, v_raw=v, observed=CMPR.jsonable(o), reason=why)
                if kind == "gate" and v is CMPR.FAIL:
                    gate_failed.add(t["id"])
                if kind == "logic" and t["id"] in gate_failed and v is not CMPR.FAIL:
                    row["blocked"] = True
                    row["v"] = CMPR.FAIL
            row["ok"] = row["v"] is True
            rows.append(row)

    tr = {"task": key["id"], "per_step": steps, "missing_reads": missing}
    if n_pin:
        tr["pin_assertions"] = n_pin
    return tr, rows


def task_eval5(rows, trace, drop=frozenset(), policy="literal", shell=frozenset()):
    oks = {}
    for r in rows:
        if aid(r) in drop:
            continue
        oks.setdefault((r["tpos"], r["test"]), {"gate": [], "logic": []})[r["kind"]].append(r["v"])
    bytest = collections.defaultdict(lambda: {"gate": [], "logic": []})
    for (_tpos, tid), v in oks.items():
        bytest[tid]["gate"] += v["gate"]
        bytest[tid]["logic"] += v["logic"]
    kept = {t: v for t, v in bytest.items() if v["logic"]}
    if not kept:
        return None, 0, 0, 0
    nerr = sum(1 for v in kept.values() for x in v["gate"] + v["logic"] if x == CMPR.ERROR)
    tp, anyfail = 0, False
    for v in kept.values():
        allv = v["gate"] + v["logic"]
        if any(x is CMPR.FAIL for x in allv):
            anyfail = True
        elif all(x is CMPR.PASS for x in allv):
            tp += 1
    allE = all(s["E"] for s in trace["per_step"] if s.get("i") not in shell)
    if nerr and (policy == "literal" or not (anyfail or not allE)):
        return CMPR.ERROR, len(kept), tp, nerr
    return int(allE and tp == len(kept)), len(kept), tp, nerr


def score_group(rows_by_task, traces, tasks, drop, policy="literal", shell_map=None):
    st = {t: task_eval5(rows_by_task[t], traces[t], drop, policy, (shell_map or {}).get(t) or frozenset()) for t in tasks}
    valid = [t for t in tasks if st[t][0] in (0, 1)]
    err = [t for t in tasks if st[t][0] == CMPR.ERROR]
    removed = [t for t in tasks if st[t][0] is None]
    p = sum(st[t][0] for t in valid)
    n_assert = sum(1 for t in tasks for r in rows_by_task[t] if aid(r) not in drop)
    n_err_assert = sum(1 for t in tasks for r in rows_by_task[t] if aid(r) not in drop and r["v"] == CMPR.ERROR)
    return {
        "B1": (p / len(valid)) if valid else None,
        "pass": p,
        "n": len(valid),
        "removed": len(removed),
        "error_tasks": len(err),
        "error_task_ids": err,
        "error_rate_tasks": (len(err) / len(tasks)) if tasks else 0.0,
        "error_asserts": n_err_assert,
        "error_rate_asserts": (n_err_assert / n_assert) if n_assert else 0.0,
        "tests_pass": sum(st[t][2] for t in valid),
        "tests": sum(st[t][1] for t in valid),
    }, {t: st[t][0] for t in tasks}


def is_setting_root(root, tc):
    return root in set((tc or {}).get("heldout_setting_fields") or []) or bool(SETTING_ROOT_RX.search(root or ""))


def is_setting_field(path, tc, kind="dict", decls=None):
    p = str(path or "")
    r = p.split("/")[0]
    reg = set((tc or {}).get("struct_split_dict_paths" if kind == "dict" else "struct_split_list_paths") or [])
    if is_setting_root(r, tc) or p in reg or r in reg:
        return True
    return bool(decls is not None and decls.lookup(p).get("setting_like"))


def setting_ops_of(tc):
    return set((tc or {}).get("setting_ops") or []) | set((tc or {}).get("heldout_setting_ops") or [])


def _nk(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def key_match(a, b):
    na, nb = _nk(a), _nk(b)
    if na == nb:
        return True
    return min(len(na), len(nb)) >= 4 and (na.startswith(nb) or nb.startswith(na))


def _gp(st, path):
    cur = st
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try:
                cur = cur[int(k)]
            except Exception:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return None
    return cur


def h3_targets(task, test, a, gt_runs, tc):
    e = a.get("value") or {}
    at = int(a.get("at", 1))
    path = a.get("path")
    src = collections.defaultdict(set)
    for st in gt_runs or []:
        if at >= len(st):
            continue
        cur = _gp(st[at], path)
        if not isinstance(cur, dict):
            continue
        prior = [b for b in (_gp(st[k], path) for k in range(0, at)) if isinstance(b, dict)]
        for k in e:
            if k not in cur:
                continue
            base = next((b[k] for b in prior if k in b), None)
            if base is not None and json.dumps(base, sort_keys=True) != json.dumps(cur[k], sort_keys=True):
                src[k].add("gt_changed")
    sops = setting_ops_of(tc)
    for s in (task.get("clean_steps") or [])[:at]:
        op = str(s.get("op") or "")
        if op not in sops and "setting" not in op.lower():
            continue
        for ak, v in (s.get("args") or {}).items():
            if ak in LABEL_ARGS and isinstance(v, str) and v.strip():
                for k in e:
                    if key_match(k, v):
                        src[k].add("step:%s" % op)
    for b in (test.get("logic") or []) + (test.get("gate") or []):
        if b is a or b.get("path") != path or b.get("op") != "ne" or not isinstance(b.get("value"), dict):
            continue
        for k in set(e) & set(b["value"]):
            if json.dumps(e[k], sort_keys=True) != json.dumps(b["value"][k], sort_keys=True):
                src[k].add("ne_control")
    return sorted(src), {k: sorted(v) for k, v in src.items()}


def eval_h3(a, targets, after, decls, page=None):
    o = CMPR.read5((after or {}).get("snap"), a.get("path"))
    if o is CMPR.UNREAD:
        return CMPR.ERROR, o, "UNREAD"
    if not isinstance(o, dict):
        return CMPR.FAIL, o, "H3: 复刻件读值不是 dict"
    e = a.get("value") or {}
    sub = {}
    for k in targets:
        ok_key = k if k in o else next((x for x in o if key_match(k, x)), None)
        sub[k] = o[ok_key] if ok_key is not None else CMPR.ABSENT
        d = decls.lookup("%s/%s" % (a.get("path"), k), page) if decls is not None else {"cmp": "text", "channel": "V"}
        try:
            v = CMPR.compare5(sub[k], "eq", e[k], d)
        except CMPR.CmpError as ex:
            return CMPR.ERROR, None, "CMP_ERROR: %s" % ex
        if v is not CMPR.PASS:
            return v, {kk: CMPR.jsonable(vv) for kk, vv in sub.items()}, "H3: 键 %r 不符" % k
    return CMPR.PASS, {kk: CMPR.jsonable(vv) for kk, vv in sub.items()}, None


def aux_fields_of(tc):
    fc = (tc or {}).get("field_class") or {}
    return set((tc or {}).get("heldout_aux_fields") or []) | {f for f, c in fc.items() if c in ("presentation", "aux")}


def _ik(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False) if not isinstance(v, str) else v.strip()


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def list_touched(task, a, gt_runs, tc):
    at = int(a.get("at", 1))
    path = a.get("path")
    src = collections.defaultdict(set)
    universe = {}
    for st in gt_runs or []:
        if at >= len(st):
            continue
        cur = _gp(st[at], path)
        if not isinstance(cur, list):
            continue
        base = next((b for b in (_gp(st[k], path) for k in range(0, at)) if isinstance(b, list)), None)
        for x in cur:
            universe[_ik(x)] = x
        if base is None:
            continue
        for x in base:
            universe[_ik(x)] = x
        kc, kb = {_ik(x) for x in cur}, {_ik(x) for x in base}
        for k in kc ^ kb:
            src[k].add("gt_changed")
    for x in a.get("value") or []:
        universe.setdefault(_ik(x), x)
    sops = setting_ops_of(tc)
    for s in (task.get("clean_steps") or [])[:at]:
        op = str(s.get("op") or "")
        if op not in sops and "setting" not in op.lower() and "plugin" not in op.lower():
            continue
        for ak, v in (s.get("args") or {}).items():
            if ak in LABEL_ARGS and isinstance(v, str) and v.strip():
                for k in universe:
                    if key_match(k, v) or _slug(k) == _slug(v):
                        src[k].add("step:%s" % op)
    return sorted(src), {k: sorted(v) for k, v in src.items()}


def eval_list_touched(a, targets, after):
    o = CMPR.read5((after or {}).get("snap"), a.get("path"))
    if o is CMPR.UNREAD:
        return CMPR.ERROR, o, "UNREAD"
    if not isinstance(o, list):
        return CMPR.FAIL, CMPR.jsonable(o), "list_touched: 复刻件读值不是列表"
    ke = {_ik(x) for x in a.get("value") or []}
    ko = {_ik(x) for x in o}
    bad = [k for k in targets if (k in ke) != (k in ko)]
    obs = {k: (k in ko) for k in targets}
    if bad:
        return CMPR.FAIL, obs, "list_touched: %s 与期望不符" % bad
    return CMPR.PASS, obs, None
