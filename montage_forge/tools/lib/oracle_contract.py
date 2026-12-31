#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""oracle_contract.py — Unified deterministic oracle contract and task structural audit."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import datetime, hashlib, json, os, re, sys


def _load_comparators():
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (here, os.environ.get("JUDGING_COMPARATORS_DIR")):
        if d and os.path.isfile(os.path.join(d, "comparators.py")):
            import importlib.util as _ilu
            p = os.path.join(d, "comparators.py")
            name = "comparators" if d == here else "comparators_%s" % hashlib.sha1(p.encode()).hexdigest()[:8]
            if name in sys.modules and os.path.realpath(getattr(sys.modules[name], "__file__", "")) == os.path.realpath(p):
                return sys.modules[name]
            sp = _ilu.spec_from_file_location(name, p)
            m = _ilu.module_from_spec(sp)
            sys.modules[name] = m
            sp.loader.exec_module(m)
            return m
    raise ImportError("oracle_contract: 找不到 comparators.py(唯一比较器注册表，见 standards/JUDGING.md)")


CMPR = _load_comparators()

LOGIC_KINDS = {"value", "flip", "reach", "pin"}
GATE_KINDS = {"exists", "value", "reach", "flip"}
NEG_OPS = {"not_contains", "ne", "is_null"}
QUOTA = {"value_ratio": 0.25, "depth1_ratio": 0.40}

PIN_KIND = "pin"


def is_pin(a):
    return isinstance(a, dict) and a.get("kind") == PIN_KIND


def split_pin(test):
    logic = (test or {}).get("logic") or []
    pins = [a for a in logic if is_pin(a)]
    return (logic if not pins else [a for a in logic if not is_pin(a)]), pins


def pin_gap(a, task=None):
    g = (a or {}).get("gap")
    if g:
        return str(g)
    gs = [str(x) for x in ((task or {}).get("target_gaps") or (task or {}).get("_gaps") or [])]
    return gs[0] if len(gs) == 1 else None


def pin_issues(task, no_effect_gids, layer=None):
    out = []
    ok = {str(x) for x in (no_effect_gids or ())}
    for t in (task or {}).get("tests") or []:
        for i, a in enumerate(t.get("logic") or []):
            if not is_pin(a):
                continue
            tid = t.get("id", "?")
            if layer is not None and layer != "showcase":
                out.append("%s/logic[%d]: kind=pin 只在展示层 no_effect 目标格上成立(本题 layer=%s)" % (tid, i, layer))
                continue
            g = pin_gap(a, task)
            if not g:
                out.append("%s/logic[%d]: kind=pin 必须写明 gap=\"<gid>\"(本题目标缺口不止一个，指不出钉的是哪个格)" % (tid, i))
                continue
            if g not in ok:
                out.append("%s/logic[%d]: kind=pin 指的 %s 不是 conclusion=no_effect 的目标格(pin 只对 no_effect 格生效，不是万能豁免)" % (tid, i, g))
    return out


def rb_reach(before_showing, after_showing, target, source=None):
    appeared = any(target in k for k in (after_showing - before_showing))
    if source is None:
        return appeared
    return appeared and any(source in k for k in before_showing) and not any(source in k for k in after_showing)


def rb_flip(before_v, after_v):
    return before_v != after_v


CMP = {}
CMP_DEFAULT = "text"
DECLS = CMPR.FieldDecls({})
TODAY_FIELD = "todayStr"
PAGE_FIELD = "page"
APP_DIR = None
_ZW = re.compile("[\u200b\u200c\u200d\ufeff]")


def use_app(app):
    global CMP, CMP_DEFAULT, TODAY_FIELD, PAGE_FIELD, DECLS, APP_DIR
    p = os.path.join(app or ".", "tier_config.json")
    tc = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    CMP = dict(tc.get("field_cmp") or {})
    CMP_DEFAULT = tc.get("field_cmp_default") or "text"
    TODAY_FIELD = tc.get("today_field") or "todayStr"
    PAGE_FIELD = tc.get("page_field") or "page"
    DECLS = CMPR.FieldDecls(tc)
    APP_DIR = os.path.abspath(app or ".")
    return CMP


def is_heldout_task(t):
    return isinstance(t, dict) and (
        t.get("src") == "heldout"
        or bool(t.get("heldout_scope"))
        or bool(t.get("heldout_kind"))
        or t.get("twin_kind") == "heldout"
    )


def set_task(t):
    """Retained hook for per-task judging context; single unified judging engine is always active."""
    return "default"


def heldout_process(on=True):
    """Retained hook for held-out process context; single unified judging engine is always active."""
    return None


def task_sha(t):
    core = {
        "clean_steps": t.get("clean_steps"),
        "tests": [{k: tt.get(k) for k in ("id", "gate", "logic")} for tt in t.get("tests") or []],
        "objective": t.get("objective"),
    }
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def assert_sha(a):
    return hashlib.sha1(json.dumps(a, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


WEAK_OPS = {"ne", "not_contains", "not_null", "is_null", "ge", "le", "gt", "lt", "contains", "unchanged"}
STRONG_OPS = {"eq", "set_eq", "multiset", "set", "prefix", "in"}
STRUCT_OPS = {"re", "len_eq", "len_chars", "len_lines", "len_items"}
BEHAVIOR = {"output_empty", "error_shown", "input_rejected"}


def _emp(v):
    return v is None or v == "" or v == [] or v == {}


def assert_lint(a):
    if a.get("kind") not in (None, "value"):
        return []
    op = a.get("op", "eq")
    v = a.get("value")
    out = []
    if op == "contains" and v == "":
        out.append('contains ""')
    if op == "not_contains" and _emp(v):
        out.append("期望为空的 not_contains")
    if op == "in" and isinstance(v, list) and v and all(_emp(x) for x in v) and not a.get("behavior"):
        out.append("只含空值的 in")
    if op == "in" and isinstance(v, list) and not v:
        out.append("in 的候选为空")
    if op == "unchanged" and a.get("from") is None:
        out.append("unchanged 缺 from(须指定 unchanged(path, from=k))")
    return out


def assert_strength(a, test=None, signed=None):
    k = a.get("kind")
    if k in ("flip", "reach"):
        return "weak"
    if k not in (None, "value"):
        return "uncounted"
    op = a.get("op", "eq")
    v = a.get("value")
    lg = (test or {}).get("logic") or []
    if a.get("behavior") in BEHAVIOR:
        return "strong" if signed is not False else "weak"
    if op in ("ne", "not_contains") and any(
        y is not a and y.get("kind") in (None, "value") and y.get("op", "eq") in ("eq", "set_eq", "multiset", "set")
        and y.get("path") == a.get("path") and y.get("at") == a.get("at") and not _emp(y.get("value"))
        for y in lg
    ):
        return "uncounted"
    if op in STRUCT_OPS:
        same = [y for y in lg if y.get("path") == a.get("path") and y.get("op") in STRUCT_OPS]
        return "strong" if len(same) >= 2 else "weak"
    if op == "prefix":
        s = v if isinstance(v, str) else ""
        return "strong" if (len(s.rstrip("…").rstrip(".")) >= 8 or "\n" in s) else "weak"
    if op == "in":
        return "weak" if (not isinstance(v, list) or any(_emp(x) for x in v)) else "strong"
    if op in STRONG_OPS:
        return "weak" if _emp(v) else "strong"
    return "weak"


def cmp_mode(path, page=None):
    p = str(path or "")
    r = p.split("/")[0]
    if page is not None:
        return CMP.get("%s@%s" % (p, page)) or CMP.get("%s@%s" % (r, page)) or CMP.get(p) or CMP.get(r) or CMP_DEFAULT
    return CMP.get(p) or CMP.get(r) or CMP_DEFAULT


def norm_value(v, mode="text"):
    if mode == "exact":
        return v
    decl = {"cmp": mode if mode in ("text", "ws", "num", "json", "css_color", "casefold_eq", "inline_reorder") else "text", "channel": "V"}
    try:
        return CMPR.get_cmp(decl).canon(v, decl)
    except CMPR.CmpError:
        return CMPR.Text().canon(v, {"cmp": "text", "channel": "V"})


_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def parse_day(s):
    for fmt in ("%a, %b %d, %Y", "%Y-%m-%d", "%b %d, %Y", "%A, %B %d, %Y", "%B %d, %Y"):
        try:
            return datetime.datetime.strptime(str(s).strip(), fmt).date()
        except Exception:
            pass
    return None


def shift_dates(v, days):
    if not days:
        return v
    if isinstance(v, list):
        return [shift_dates(x, days) for x in v]
    if isinstance(v, dict):
        return {k: shift_dates(x, days) for k, x in v.items()}
    if not isinstance(v, str):
        return v
    def iso(m):
        try:
            return (datetime.date.fromisoformat(m.group(0)) + datetime.timedelta(days=days)).isoformat()
        except Exception:
            return m.group(0)
    v = re.sub(r"\d{4}-\d{2}-\d{2}", iso, v)
    def human(m):
        d = parse_day(m.group(0))
        if not d:
            return m.group(0)
        d2 = d + datetime.timedelta(days=days)
        return d2.strftime("%a, %b ") + str(d2.day) + d2.strftime(", %Y")
    return re.sub(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), (?:%s) \d{1,2}, \d{4}" % "|".join(_MONTHS), human, v)


def rb_value(observed, op, expected, path=None, page=None):
    try:
        return CMPR.verdict_bool(CMPR.compare5(observed, op, expected, DECLS.lookup(path, page)))
    except CMPR.CmpError:
        return False


def get_path(state, path):
    cur = state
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


def _rel_expected(a, after):
    exp = a.get("value")
    if a.get("rel_date") and a.get("op") in ("eq", "ne", "contains", "not_contains", "set_eq", "in"):
        d0 = parse_day((a["rel_date"] or {}).get("today"))
        d1 = (
            parse_day((after["snap"] or {}).get(TODAY_FIELD))
            or parse_day(os.environ.get("JUDGE_TODAY") or "")
            or datetime.date.today()
        )
        if d0 and d1:
            exp = shift_dates(exp, (d1 - d0).days)
    return exp


def eval_assert5(a, before, after, decls=None):
    exp = _rel_expected(a, after) if (after or {}).get("snap") else a.get("value")
    page = ((after or {}).get("snap") or {}).get(PAGE_FIELD) if isinstance((after or {}).get("snap"), dict) else None
    return CMPR.eval_assert5(a, before, after, decls if decls is not None else DECLS, page, expected=exp)


def eval_assert(a, before, after):
    return CMPR.verdict_bool(eval_assert5(a, before, after)[0])


def audit_task(task, require_gate=False):
    fails = []
    tests = task.get("tests") or []
    n_steps = len(task.get("clean_steps") or [])
    if not tests:
        return ["无 tests[](oracle 必须是 test=gate+logic 结构，不是平铺 checkpoint)"]
    held = is_heldout_task(task)
    signed = any(sp.get("signed") for sp in task.get("logic_spec") or []) if task.get("logic_spec") else None
    n_value = n_depth1 = n_neg = 0
    for t in tests:
        tid = t.get("id", "?")
        jk = t.get("jump_kind")
        logic_all = t.get("logic") or []
        gate = t.get("gate") or []
        logic, pins = split_pin(t)
        if jk not in ("reach", "transition", "value"):
            fails.append("%s: jump_kind=%r 非法(liveness/none 禁止)" % (tid, jk))
        if not (t.get("expect") or "").strip():
            fails.append("%s: expect 为空" % tid)
        if not logic:
            fails.append("%s: logic 为空(gate-only = 纯存在性，禁止)" % tid)
        if require_gate:
            if not gate:
                fails.append("%s: gate 为空(require_gate)" % tid)
            elif logic:
                amin = min(int(x.get("at", 1)) for x in logic)
                for g in gate:
                    if int(g.get("at", 0)) >= amin and not (amin == 1 and int(g.get("at", 0)) == 1):
                        fails.append("%s: gate.at=%s 不在 logic 最小 at=%d 之前" % (tid, g.get("at"), amin))
        for a in gate + logic_all:
            at = a.get("at")
            if at is None or not (1 <= int(at) <= n_steps):
                fails.append("%s: 断言 at=%r 越界(必须 1..%d，禁止靠 clamp 兜底)" % (tid, at, n_steps))
            fr = a.get("from")
            if fr is not None and not (0 <= int(fr) < int(at or 1)):
                fails.append("%s: 断言 from=%r 必须 < at" % (tid, fr))
        for a in gate:
            if a.get("kind") not in GATE_KINDS:
                fails.append("%s: gate 断言 kind=%r 非法" % (tid, a.get("kind")))
        kinds = [a.get("kind") for a in logic]
        for a in logic_all:
            if a.get("kind") not in LOGIC_KINDS:
                fails.append("%s: logic 断言 kind=%r 非法(exists 只许进 gate)" % (tid, a.get("kind")))
            if held:
                if a.get("kind") == "value" and a.get("op", "eq") not in ("is_null", "not_null", "ne", "unchanged", "eq", "set_eq", "multiset", "set", "in") and a.get("value") in (None, "", [], {}):
                    fails.append("%s: value 断言期望值为空(要判空用 op=is_null)" % tid)
                elif a.get("kind") == "value" and a.get("op", "eq") in ("eq", "set_eq", "multiset", "set") and a.get("value") is None:
                    fails.append("%s: value 断言期望值为 null(判空用 op=is_null)" % tid)
                for m in (assert_lint(a) if not is_pin(a) else []):
                    fails.append("%s: [lint_error] %s(%s %s)" % (tid, m, a.get("path"), a.get("op")))
            elif a.get("kind") == "value" and a.get("op") not in ("is_null", "not_null", "ne") and a.get("value") in (None, "", [], {}):
                fails.append("%s: value 断言期望值为空(要判空用 op=is_null)" % tid)
        if held and any(a.get("op") == "unchanged" for a in logic) and not any(assert_strength(a, t, signed) == "strong" for a in logic):
            fails.append("%s: [unchanged_alone] unchanged 是弱断言，同一条 test 里必须另有强断言" % tid)
        if jk == "value" and "value" not in kinds:
            fails.append("%s: 声明 value 但 logic 无 value 断言" % tid)
        if jk == "reach" and ("reach" not in kinds or int(t.get("depth", 0)) < 1):
            fails.append("%s: 声明 reach 但 logic 无 reach 或 depth<1" % tid)
        if jk == "transition" and ("flip" not in kinds or "value" not in kinds):
            fails.append("%s: 声明 transition 必须 flip + 一个后果 value" % tid)
        if "value" in kinds:
            n_value += 1
        if int(t.get("depth", 0)) >= 1:
            n_depth1 += 1
        if any(a.get("kind") == "value" and a.get("op") in NEG_OPS for a in logic):
            n_neg += 1
    n = len(tests)
    if n_value / n < QUOTA["value_ratio"]:
        fails.append("配额: value tests %d/%d < %.0f%%" % (n_value, n, QUOTA["value_ratio"] * 100))
    if n_depth1 / n < QUOTA["depth1_ratio"]:
        fails.append("配额: depth>=1 tests %d/%d < %.0f%%" % (n_depth1, n, QUOTA["depth1_ratio"] * 100))
    if n_neg < 1 and not held:
        fails.append("配额: 无负例(not_contains/ne) — 防硬编码单答案")
    return fails


def run_task(mech, task, log=None):
    mech.reset()
    states = [{"snap": mech.snapshot() or {}, "show": set(mech.showing() or [])}]
    for s in task.get("clean_steps", []):
        try:
            mech.do(s.get("op"), s.get("args") or {})
        except Exception as e:
            if log is not None:
                log.append("op %s exc %r" % (s.get("op"), e))
        states.append({"snap": mech.snapshot() or {}, "show": set(mech.showing() or [])})
    res = {}
    for t in task.get("tests") or []:
        def ev(a):
            i = int(a.get("at", len(states) - 1))
            i = max(1, min(i, len(states) - 1))
            j = int(a.get("from", i - 1))
            j = max(0, min(j, i - 1))
            return eval_assert(a, states[j], states[i])
        lg, _pins = split_pin(t)
        g = [ev(a) for a in (t.get("gate") or [])]
        l = [ev(a) for a in lg]
        gate_ok = all(g)
        logic_ok = all(l) and bool(l)
        res[t["id"]] = {
            "gate": gate_ok,
            "logic": logic_ok,
            "score": 1 if (gate_ok and logic_ok) else 0,
            "detail": {"gate": g, "logic": l},
        }
    return res


def score(results, manifest_ids):
    per = {}
    for tid in manifest_ids:
        r = results.get(tid)
        per[tid] = "not_run" if r is None else ("passed" if r["score"] else ("gate_fail" if not r["gate"] else "logic_fail"))
    passed = sum(1 for v in per.values() if v == "passed")
    return {"prog": passed / len(manifest_ids) if manifest_ids else 0.0, "per_test": per, "total": len(manifest_ids)}


def manifest_sha(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


if os.path.exists("tier_config.json"):
    try:
        use_app(".")
    except Exception:
        pass
