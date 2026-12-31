# -*- coding: utf-8 -*-
"""Standalone deterministic task scorer for MontageBench."""
import collections
import copy
import csv
import io
import json
import math
import os
import re
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = HERE


def _default_staging_root() -> str:
    p = Path(HERE).resolve()
    for cand in (p.parent.parent, p.parent.parent / "staging"):
        if (cand / "_judging").is_dir() or (cand / "APP_INDEX.tsv").is_file():
            return str(cand)
    return str(p.parent.parent)


_STAGING_ROOT = [_default_staging_root()]
_APP_DIR_CACHE: dict[str, Path] = {}
_CACHE = {}


def configure_staging(staging_root: str | Path) -> None:
    _STAGING_ROOT[0] = str(Path(staging_root).resolve())
    _APP_DIR_CACHE.clear()
    _CACHE.clear()
    _DR_CACHE.clear()
    _UJ_CACHE.clear()


def _resolve_app_dir(app: str) -> Path:
    if app in _APP_DIR_CACHE:
        return _APP_DIR_CACHE[app]
    root = Path(_STAGING_ROOT[0])
    direct = root / app
    if direct.is_dir() and (direct / "gt").is_dir():
        _APP_DIR_CACHE[app] = direct
        return direct
    for p in sorted(root.iterdir()):
        if p.is_dir() and "--" in p.name and p.name.split("--", 1)[1] == app and (p / "gt").is_dir():
            _APP_DIR_CACHE[app] = p
            return p
    raise KeyError(f"App '{app}' not found under staging root {root}")


class _CommonShim:
    @staticmethod
    def app_dir(app: str) -> str:
        return str(_resolve_app_dir(app) / "gt")

    @staticmethod
    def apps_cfg() -> dict:
        out = {}
        root = Path(_STAGING_ROOT[0])
        for p in sorted(root.iterdir()):
            if p.is_dir() and (p / "gt").is_dir():
                short = p.name.split("--", 1)[1] if "--" in p.name else p.name
                out[short] = {
                    "pack": str(p / "gt"),
                    "driver_view": str(p / "heldout" / "driver_view"),
                }
        return out

    @staticmethod
    def jload(p, default=None):
        try:
            with open(p, encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            return default

    @staticmethod
    def read_tsv(p):
        if not os.path.isfile(p):
            return [], []
        hdr, rows = None, []
        txt = open(p, encoding="utf-8-sig").read()
        for rec in csv.reader(io.StringIO(txt), delimiter="\t"):
            if not rec or not any((x or "").strip() for x in rec):
                continue
            first = (rec[0] or "").strip()
            if first.startswith("#"):
                continue
            if len(rec) == 1 and first in ('""', "''"):
                continue
            vals = [(x or "").strip() for x in rec]
            if hdr is None:
                hdr = vals
                continue
            if len(vals) > len(hdr) and hdr:
                vals = vals[: len(hdr) - 1] + ["\t".join(vals[len(hdr) - 1 :])]
            elif len(vals) < len(hdr):
                vals = vals + [""] * (len(hdr) - len(vals))
            rows.append(dict(zip(hdr, vals)))
        return hdr or [], rows


C = _CommonShim()

_UJ_CACHE = {}
_UJ_COLUMNS = ("题", "断言键", "涉及已删id", "类", "页面", "当刻判定", "处置")


class _UnjudgedShim:
    @staticmethod
    def label(test, a):
        return "%s: %s@%s (%s/%s)" % (test, a.get("path"), a.get("at"), a.get("kind"), a.get("op", "eq"))

    @classmethod
    def load(cls, app):
        path = os.path.join(C.app_dir(app), "UNJUDGED.tsv")
        if not os.path.isfile(path):
            return []
        st = os.stat(path)
        ck = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
        if ck in _UJ_CACHE:
            return _UJ_CACHE[ck]
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader((ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")), delimiter="\t")
            rows = list(reader)
        out = []
        for r in rows:
            t = (r.get("题") or "").strip()
            ak = (r.get("断言键") or "").strip()
            if not t or not ak:
                continue
            try:
                key, _ = key_of(app, t)
            except KeyError:
                continue
            pos = []
            for ti, te in enumerate(key["tests"]):
                for kind in ("gate", "logic"):
                    for ai, a in enumerate(te.get(kind) or []):
                        if cls.label(te["id"], a) == ak:
                            pos.append((ti, kind, ai))
            if pos:
                rr = dict(r)
                rr["positions"] = pos
                out.append(rr)
        _UJ_CACHE[ck] = out
        return out

    @classmethod
    def annotate(cls, app, task, key):
        rules = [r for r in cls.load(app) if r["题"] == task]
        if not rules:
            return key, 0
        key = copy.deepcopy(key)
        count = 0
        for r in rules:
            for ti, kind, ai in r["positions"]:
                a = key["tests"][ti][kind][ai]
                a["_unjudged"] = r["处置"]
                a["_unjudged_key"] = r["断言键"]
                count += 1
        return key, count

    @staticmethod
    def row_ids(rows, expected, aid):
        marked = [r for r in rows if r["assert"].get("_unjudged")]
        return {aid(r) for r in marked}


UJ = _UnjudgedShim()

def load_lib():
    if "lib" in _CACHE: return _CACHE["lib"]
    for nm in ("comparators", "judge"):
        m = sys.modules.get(nm)
        if m is not None and os.path.dirname(os.path.abspath(m.__file__)) != LIB: del sys.modules[nm]
    if LIB not in sys.path: sys.path.insert(0, LIB)
    import comparators as CMPR, judge as JV
    for m in (CMPR, JV):
        if os.path.dirname(os.path.abspath(m.__file__)) != LIB: raise RuntimeError("judging lib loaded from %s" % m.__file__)
    _CACHE["lib"] = (CMPR, JV)
    return CMPR, JV


def pack_of(app):
    c = C.apps_cfg().get(app)
    if not c: raise KeyError("app %s not found under staging root" % app)
    return c


def ledger(app):
    k = ("ledger", app)
    if k not in _CACHE:
        c = pack_of(app)
        L = {t["id"]: t for t in C.jload(os.path.join(c["pack"], "tasks", "ledger.json"))}
        M = {t["id"]: t for t in C.jload(os.path.join(c["pack"], "tasks", "manifest.json"))["tasks"]}
        tc = C.jload(os.path.join(c["pack"], "tier_config.json"), {}) or {}
        _CACHE[k] = (L, M, tc)
    return _CACHE[k]


def driver_view(app, task):
    p = os.path.join(pack_of(app)["driver_view"], task + ".json")
    return C.jload(p)


def all_tasks(app, scored_only=True):
    d = pack_of(app)["driver_view"]
    ts = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
    return [t for t in ts if not (scored_only and t.endswith("_inj"))]


def key_of(app, task):
    L, M, _ = ledger(app)
    if task not in L: raise KeyError("task %s not in ledger" % task)
    keep = set((M.get(task) or {}).get("tests") or [])
    tests = [t for t in L[task]["tests"] if t["id"] in keep]
    kind = "heldout" if L[task].get("src") == "heldout_v2" else "demo"
    return {"id": task, "tests": tests, "n_steps": len(L[task].get("clean_steps") or [])}, kind


def _col(r, *names):
    for n in names:
        for k, v in r.items():
            if k and k.strip().lower().split("(")[0].split("（")[0].strip() == n: return (v or "").strip()
    return ""


def _steps(spec):
    out = set()
    for p in re.split(r"[,;，、\s]+", spec.strip()):
        m = re.fullmatch(r"(\d+)(?:[-~–](\d+))?", p)
        if m: out |= set(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
    return out


_DR_CACHE = {}


def _dropped_rows(app):
    import csv
    p = os.path.join(C.app_dir(app), "DROPPED.tsv")
    try: mt = os.path.getmtime(p)
    except OSError: return []
    k = (p, mt)
    if k not in _DR_CACHE:
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader((l for l in f if l.strip() and not l.lstrip().startswith("#")), delimiter="\t")]
        _DR_CACHE.clear(); _DR_CACHE[k] = rows
    return _DR_CACHE[k]


AS_RE = re.compile(r"^\s*(?P<test>.+?)\s*:[ \t](?P<path>.+?)@(?P<at>\d+)\s*\((?P<kind>[a-z_]+)(?:/(?P<op>[a-z_]+))?\)\s*$")


def dropped_rules(app, task):
    R = {"whole": False, "steps": set(), "asserts": set(), "amatch": [], "tests": set(), "paths": set(), "rows": 0, "pending": 0}
    for r in _dropped_rows(app):
        t = _col(r, "题号", "task", "task_id")
        if t not in (task, "*"): continue
        g = _col(r, "断言或步骤", "target", "断言", "步骤", "what")
        if not g: continue
        if _col(r, "确定性", "certainty", "status") == "待核": R["pending"] += 1; continue
        R["rows"] += 1
        m = re.match(r"(?i)^(?:step|steps|步骤|步)\s*[:：=]?\s*([\d,;，、\s\-~–]+?)\s*(?::|$)", g) or re.match(r"(?i)^step(\d+)\s*:", g)
        am = AS_RE.match(g)
        if g in ("*", "整题", "task", "全题"): R["whole"] = True
        elif m:
            R["steps"] |= _steps(m.group(1))
            _why = (_col(r, "理由", "reason") or "") + " " + (_col(r, "裁定条", "ruling") or "")
            if re.search(r"(?<!\d)287(?!\d)", _why) and re.search(r"独立[^;；。]{0,24}(照常计分|保留)", _why):
                R.setdefault("steps287", set()).update(_steps(m.group(1)))
        elif am: R["amatch"].append((am.group("test"), am.group("path").strip(), int(am.group("at")), am.group("kind"), am.group("op")))
        elif re.match(r"(?i)^(path\s*=|字段\s*[:：=]?\s*)", g): R["paths"].add(re.sub(r"(?i)^(path\s*=|字段\s*[:：=]?\s*)", "", g).strip())
        else:
            parts = re.split(r"[:/]", g)
            if len(parts) == 3 and parts[1] in ("gate", "logic") and parts[2].strip().isdigit(): R["asserts"].add((parts[0].strip(), parts[1], int(parts[2])))
            else: R["tests"].add(g)
    return R


def _list_idx_ok(v, rest):
    if not (isinstance(v, list) and rest): return False
    cur = v
    for q in rest.split("/"):
        if isinstance(cur, list) and re.fullmatch(r"\d+", q) and int(q) < len(cur): cur = cur[int(q)]
        elif isinstance(cur, dict) and q in cur: cur = cur[q]
        else: return False
    return True


def _te_paths(te):
    return {b.get("path") for k in ("gate", "logic") for b in te.get(k) or []}


def check_target(app, task, g):
    L, _, _ = ledger(app)
    if task not in L: return False, "task not in ledger", None, None
    t = L[task]; n = len(t.get("clean_steps") or [])
    g = (g or "").strip()
    if g in ("*", "整题", "task", "全题"): return True, "whole task", "whole", None
    m = re.match(r"(?i)^(?:step|steps|步骤|步)\s*[:：=]?\s*([\d,;，、\s\-~–]+?)\s*(?::|$)", g) or re.match(r"(?i)^step(\d+)\s*:", g)
    if m:
        st = _steps(m.group(1)); bad = sorted(x for x in st if x >= n)
        if not st or bad: return False, "step index out of range %s (expected 0..%d)" % (bad, n - 1), "step", st
        op = re.search(r":\s*([A-Za-z_]+)\(", g)
        if op and len(st) == 1 and t["clean_steps"][min(st)]["op"] != op.group(1): return False, "step %d op is %s, not %s" % (min(st), t["clean_steps"][min(st)]["op"], op.group(1)), "step", st
        return True, "step %s" % ",".join(map(str, sorted(st))), "step", st
    hits = []
    am = AS_RE.match(g)
    for te in t.get("tests") or []:
        for kind in ("gate", "logic"):
            for idx, a in enumerate(te.get(kind) or []):
                if am:
                    tp = am.group("path").strip(); ap = a.get("path") or ""
                    if te["id"] == am.group("test") and (ap == tp or (ap and tp.startswith(ap + "/") and (isinstance(a.get("value"), dict) or (_list_idx_ok(a.get("value"), tp[len(ap) + 1:]) and tp not in _te_paths(te))))) and int(a.get("at", -1)) == int(am.group("at")) and a.get("kind") == am.group("kind") \
                            and (am.group("op") is None or a.get("op", "eq") == am.group("op")): hits.append((te["id"], kind, idx, tp, a.get("at")))
                else:
                    parts = re.split(r"[:/]", g)
                    if len(parts) == 3 and parts[0].strip() == te["id"] and parts[1] == kind and parts[2].strip().isdigit() and int(parts[2]) == idx: hits.append((te["id"], kind, idx, a.get("path"), a.get("at")))
                    elif g == te["id"]: hits.append((te["id"], kind, idx, a.get("path"), a.get("at")))
                    elif re.match(r"(?i)^(path\s*=|字段\s*[:：=]?\s*)", g):
                        q = re.sub(r"(?i)^(path\s*=|字段\s*[:：=]?\s*)", "", g).strip(); pth = a.get("path") or ""
                        if pth == q or pth.startswith(q + "/"): hits.append((te["id"], kind, idx, pth, a.get("at")))
    if hits: return True, "%d assertion(s)" % len(hits), "assert", hits
    return False, "target does not match any task assertion or step (expected: task / stepN: op(...) / <test>: <path>@<at> (<kind>/<op>) / <test>:<kind>:<idx> / <test> / path=<field>)", None, None


OPS_WORDS = ("eq", "ne", "not_null", "is_null", "len_eq", "len_ge", "len_le", "contains", "not_contains", "in", "not_in", "gt", "lt", "ge", "le", "set_eq", "subset", "superset", "flip", "match", "startswith", "endswith")


def normalize_target(app, task, g):
    L, _, _ = ledger(app)
    if task not in L: return [], "task not in ledger"
    t = L[task]; txt = (g or "").strip()
    allA = [(te["id"], kind, idx, a) for te in t.get("tests") or [] for kind in ("gate", "logic") for idx, a in enumerate(te.get(kind) or [])]
    paths = {a.get("path") for _, _, _, a in allA if a.get("path")}; tests = {x[0] for x in allA}
    at = None
    m = re.search(r"第\s*(\d+)\s*步后", txt) or re.search(r"@\s*(\d+)", txt) or re.search(r"\bat\s*[=:]?\s*(\d+)", txt)
    if m: at = int(m.group(1))
    ki = re.search(r"\b(gate|logic)\s*\[\s*(\d+)\s*\]", txt)
    kind, idx = (ki.group(1), int(ki.group(2))) if ki else (None, None)
    op = None
    mo = re.search(r"(?:比较|op)\s*[=:]\s*([a-z_]+)", txt)
    toks = [x for x in re.split(r"[;；|,，\s]+|(?<=\S)\s*/\s*(?=(?:gate|logic)\[)", txt) if x]
    if mo: op = mo.group(1)
    else:
        for x in toks:
            x2 = re.sub(r"^(?:\(|value/)", "", x).strip("()")
            if x2 in OPS_WORDS: op = x2
    test = None
    mt = re.search(r"\btest\s*[=:]?\s*([A-Za-z0-9_\-]+)", txt) or re.search(r"([A-Za-z0-9_\-]+)\s*/\s*(?:gate|logic)\s*\[", txt)
    cand = [mt.group(1)] if mt else [x.split("/")[0] for x in toks]
    for c in cand:
        hit = [x for x in tests if x == c or x.endswith("_" + c) or x.endswith(c)]
        if len(hit) == 1: test = hit[0]; break
    path = None
    mp = re.search(r"(?:字段|path)\s*[=:]\s*([^;；|,，\s]+)", txt)
    pc = [mp.group(1)] if mp else [re.sub(r"@\s*\d+.*$", "", x) for x in toks]
    m0 = re.match(r"^\s*(?P<test>[^:\s][^:]*?):\s+(?P<path>.+?)@(?P<at>\d+)\s*\(value/(?P<op>[a-z_]+)\)\s*$", txt)
    if m0:
        pc = [m0.group("path")]; at = int(m0.group("at"))
    leaf = None
    for c in sorted(pc, key=len, reverse=True):
        if c in paths: path = c; break
    if path is None:
        for c in sorted(pc, key=len, reverse=True):
            par = [q for q in paths if c.startswith(q + "/") and any(a.get("path") == q and (at is None or a.get("at") == at) and (isinstance(a.get("value"), dict) or (_list_idx_ok(a.get("value"), c[len(q) + 1:]) and c not in paths)) for _, _, _, a in allA)]
            if par: path = max(par, key=len); leaf = c; break
    if not (path or test):
        mm = re.match(r"^\s*([A-Za-z][\w/]*)\s*@\s*\d+\s*$", txt)
        if mm: return [], "task has no assertion on field %s" % mm.group(1)
        return [], "normalization failed: unrecognized field or test"
    hits = [(te, k, i, a) for te, k, i, a in allA if (test is None or te == test) and (kind is None or k == kind) and (idx is None or i == idx)
            and (path is None or a.get("path") == path) and (at is None or int(a.get("at", -1)) == at)
            and (op is None or (a.get("op", "eq") if a.get("kind") == "value" else a.get("kind")) == op)]
    if not hits: return [], "normalized target unmatched (test=%s %s[%s] path=%s @%s op=%s)" % (test, kind, idx, path, at, op)
    if len(hits) > 1 and (test is not None or kind is not None): return [], "normalized target not unique (%d matches); specify test / logic[i] / @step / op" % len(hits)
    if leaf: return [assert_target(te, dict(a, path=leaf)) for te, k, i, a in hits], "normalized from %r (leaf drop)" % txt
    return [assert_target(te, a) for te, k, i, a in hits], "normalized from %r" % txt


def assert_key(app, task, test, kind, idx):
    L, _, _ = ledger(app)
    for te in L[task].get("tests") or []:
        if te["id"] == test:
            lst = te.get(kind) or []
            if 0 <= int(idx) < len(lst): return assert_target(te["id"], lst[int(idx)])
    return None


def assert_target(te_id, a):
    return "%s: %s@%s (%s%s)" % (te_id, a.get("path"), a.get("at"), a.get("kind"), ("/" + a["op"]) if a.get("kind") == "value" and a.get("op") else "")


def _dep_steps(x, S):
    a_ = x.get("assert") or {}; i = int(x["step"])
    if i - 1 in S: return True
    if a_.get("kind") == "flip" or "from" in a_:
        j = max(0, min(int(a_.get("from", i - 1)), i - 1))
        if j >= 1 and j - 1 in S: return True
    return False


def drops_of(app, task, rows=None, R=None):
    R = R or dropped_rules(app, task)
    out = {}
    for x in rows or []:
        a_ = x["assert"]; p = (a_.get("path") or "")
        am = any(x["test"] == t_ and p == p_ and int(a_.get("read_at", a_.get("at", -1))) == at_ and (a_.get("kind") == k_) and (op_ is None or a_.get("op", "eq") == op_)
                 for t_, p_, at_, k_, op_ in R["amatch"])
        hit = (R["whole"] or am or (x["test"], x["kind"], x["idx"]) in R["asserts"] or x["test"] in R["tests"]
               or any(p == q or p.startswith(q + "/") for q in R["paths"]) or (R["steps"] and _dep_steps(x, R["steps"])))
        if hit: out[(x["tid"], x["test"], x["kind"], x["tpos"], x["idx"])] = "DROPPED.tsv"
    return out


_NESTRICT = "*cmp:ne_strict*"


def _ne_strict(rows, key0, result, CMPR, fields):
    if not isinstance(result, dict): return
    snaps = {p.get("index"): p.get("snap") for p in result.get("per_step") or [] if isinstance(p.get("index"), int)}
    t0 = {te["id"]: te for te in key0.get("tests") or []}
    hexrx = re.compile(r"#?[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?")
    for x in rows:
        a_ = x.get("assert") or {}
        if a_.get("kind") not in (None, "value") or a_.get("op") != "ne" or x.get("v") is not CMPR.FAIL or x.get("note") == "not executed": continue
        if str(a_.get("path") or "").split("/")[0] not in fields: continue
        te = t0.get(x.get("test")); lst = (te or {}).get(x.get("kind")) or []
        idx = x.get("idx")
        if not isinstance(idx, int) or idx >= len(lst): continue
        e = lst[idx].get("value"); sn = snaps.get(int(x.get("step") or 0) - 1)
        if not isinstance(sn, dict): continue
        o = _get_path(sn, [k for k in str(a_.get("path") or "").split("/") if k != ""])
        if not (isinstance(e, str) and isinstance(o, str)): continue
        ee, oo = e.strip(), o.strip()
        if hexrx.fullmatch(ee) and hexrx.fullmatch(oo): ee, oo = ee.lstrip("#").upper(), oo.lstrip("#").upper()
        if ee != oo: x["v"] = CMPR.PASS; x["ok"] = True; x["ne_strict"] = 1


_GTFIX_OK = {"是", "批准", "已批准", "approved", "yes", "y"}


def _gtfix_rows(app):
    p = os.path.join(C.app_dir(app), "GT_FIX.tsv")
    if not os.path.isfile(p): return []
    _, rows = C.read_tsv(p)
    return [r for r in rows if (_col(r, "批准", "状态", "approved", "status") or "").strip().lower() in _GTFIX_OK]


def _gt_fix(app, task, key):
    rows = [r for r in _gtfix_rows(app) if (_col(r, "题", "题号", "task") or "").strip() == task]
    if not rows: return key, 0
    import copy
    def jv(x):
        x = (x or "").strip()
        if len(x) >= 2 and x[0] == x[-1] == '"' and '""' in x:
            try: return json.loads(x[1:-1].replace('""', '"'))
            except Exception: pass
        try: return json.loads(x)
        except Exception: return x
    key = copy.deepcopy(key); n = 0
    for r in rows:
        pre = lambda *ps: next((v for k, v in r.items() if isinstance(k, str) and any(k.strip().startswith(q) for q in ps)), None)
        g = (_col(r, "精确键", "断言", "key") or "").strip(); old, new = jv(pre("旧值", "old")), jv(pre("新值", "new"))
        am = AS_RE.match(g); ci = re.fullmatch(r"\s*([^:\s]+)\s*:\s*(gate|logic)\s*:\s*(\d+)\s*", g)
        for te in key["tests"]:
            for kind in ("gate", "logic"):
                for i, a in enumerate(te.get(kind) or []):
                    if am:
                        hit = te["id"] == am.group("test") and str(a.get("path") or "") == am.group("path").strip() and int(a.get("at", -1)) == int(am.group("at")) \
                              and (a.get("kind") or "value") == am.group("kind") and (am.group("op") is None or a.get("op", "eq") == am.group("op"))
                    elif ci: hit = te["id"] == ci.group(1) and kind == ci.group(2) and i == int(ci.group(3))
                    else: hit = False
                    if hit and "value" in a and a.get("value") == old: a["value"] = copy.deepcopy(new); a["gt_fix"] = True; n += 1
    return key, n


def _readat_rows(app):
    p = os.path.join(C.app_dir(app), "READ_AT.tsv")
    if not os.path.isfile(p): return []
    _, rows = C.read_tsv(p)
    return [r for r in rows if (_col(r, "批准", "状态", "approved", "status") or "").strip().lower() in _GTFIX_OK]


def _at0_snap(key, res):
    if not any(a.get("at") == 0 and "read_at" in a for te in key["tests"] for kind in ("gate", "logic") for a in te.get(kind) or []): return key, res
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("at") == 0 and "read_at" in a: a["at"] = 1; a["path"] = "__at0__/" + str(a.get("path") or "")
    if isinstance(res, dict):
        res = dict(res); s0 = res.get("snap0")
        res["per_step"] = [dict(p, snap=dict(p.get("snap") or {}, __at0__=s0)) if p.get("index") == 0 and isinstance(p.get("snap"), dict) else p for p in res.get("per_step") or []]
    return key, res


def _read_at(app, task, key):
    rows = [r for r in _readat_rows(app) if (_col(r, "题", "题号", "task") or "").strip() == task]
    if not rows: return key, 0
    import copy
    key = copy.deepcopy(key); n = 0
    for r in rows:
        g = (_col(r, "精确键", "断言", "key") or "").strip(); m_ = re.search(r"\d+", _col(r, "读刻", "read_at", "M") or "")
        am = AS_RE.match(g)
        if not (am and m_): continue
        M = int(m_.group(0))
        if not (0 <= M <= key["n_steps"]): continue
        for te in key["tests"]:
            if te["id"] != am.group("test"): continue
            for kind in ("gate", "logic"):
                for a in te.get(kind) or []:
                    if str(a.get("path") or "") == am.group("path").strip() and int(a.get("at", -1)) == int(am.group("at")) and (a.get("kind") or "value") == am.group("kind") \
                       and (am.group("op") is None or a.get("op", "eq") == am.group("op")) and "read_at" not in a:
                        a["read_at"] = a.get("at"); a["at"] = M; n += 1
    return key, n


def _slotmap_rows(app):
    p = os.path.join(C.app_dir(app), "SLOT_MAP.tsv")
    if not os.path.isfile(p): return []
    _, rows = C.read_tsv(p)
    return [r for r in rows if (_col(r, "批准", "状态", "approved", "status") or "").strip().lower() in _GTFIX_OK]


def _slot_map(app, task, key):
    rows = [r for r in _slotmap_rows(app) if (_col(r, "题", "题号", "task") or "").strip() == task]
    if not rows: return key, []
    import copy
    key = copy.deepcopy(key); guards = []
    for r in rows:
        am = AS_RE.match((_col(r, "精确键", "断言", "key") or "").strip()); np_ = (_col(r, "读位", "new_path") or "").strip()
        gd = (_col(r, "守卫", "guard") or "").strip()
        if not (am and np_): continue
        for te in key["tests"]:
            if te["id"] != am.group("test"): continue
            for kind in ("gate", "logic"):
                for a in te.get(kind) or []:
                    if str(a.get("path") or "") == am.group("path").strip() and int(a.get("at", -1)) == int(am.group("at")) and (a.get("kind") or "value") == am.group("kind") \
                       and (am.group("op") is None or a.get("op", "eq") == am.group("op")) and "slot_from" not in a:
                        a["slot_from"] = a["path"]
                        if _SLOTSEL.fullmatch(np_): a["path"] = "__slotsel__/s%d" % len(guards)
                        else: a["path"] = np_
                        fb = gd.startswith("回落原位;")
                        guards.append((int(a.get("at")), np_, gd[len("回落原位;"):] if fb else gd, a if fb else None))
    return key, guards


_SLOTSEL = re.compile(r"(?P<base>[^\[\]]+)\[(?P<col>\d+)=(?P<lab>[^\]]+)\]/(?P<take>\d+)")


def _slot_guard_res(res, guards):
    if not guards or not isinstance(res, dict): return res
    import copy
    res = copy.deepcopy(res)
    for gi, (at, np_, gd, fba) in enumerate(guards):
        sm = _SLOTSEL.fullmatch(np_)
        if sm:
            bp = sm.group("base").split("/"); col, lab, take = int(sm.group("col")), sm.group("lab").strip(), int(sm.group("take"))
            for p in res.get("per_step") or []:
                if p.get("index") != at - 1 or not isinstance(p.get("snap"), dict): continue
                sn = p["snap"]; v = sn; er = sn.get("_readErrors")
                _miss = None
                for _i, k in enumerate(bp):
                    if not isinstance(v, dict):
                        _miss = ("not_dict", "/".join(bp[:_i]) or "(snapshot_root)"); v = None; break
                    if k not in v:
                        _miss = ("missing_key", "/".join(bp[:_i + 1])); v = None; break
                    v = v.get(k)
                _bps = "/".join(bp)
                _hit = lambda k: (k == _bps or k.startswith(_bps + "/") or _bps.startswith(k + "/"))
                bad = not isinstance(v, list) or (isinstance(er, dict) and any(_hit(str(k)) for k in er)) \
                      or (isinstance(er, list) and any(isinstance(x, dict) and _hit(str(x.get("field") or "")) for x in er))
                hit = [] if bad else [r for r in v if isinstance(r, list) and len(r) > col and isinstance(r[col], str) and r[col].strip() == lab]
                if len(hit) == 1 and len(hit[0]) > take:
                    val = hit[0][take]
                else:
                    _sib = ""
                    if _miss and _miss[0] == "missing_key":
                        _par = sn
                        for _k in _miss[1].split("/")[:-1]:
                            _par = _par.get(_k) if isinstance(_par, dict) else None
                        if isinstance(_par, dict):
                            _sib = "; sibling keys: " + ", ".join(sorted(_par)[:8])
                        _why = ("slot base path %s missing in snapshot (slot %s)%s" % (_miss[1], np_, _sib))
                    elif _miss:
                        _why = "slot base path segment %s is not a dict (slot %s)" % (_miss[1], np_)
                    elif bad:
                        _why = "slot base path %s had a read error (slot %s)" % (_bps, np_)
                    elif not isinstance(v, list):
                        _why = "slot base path %s is not a list (slot %s)" % (_bps, np_)
                    elif len(hit) == 0:
                        _why = "slot base path %s has no row with col %d == %r (%d rows, slot %s)" % (_bps, col, lab, len(v), np_)
                    elif len(hit) > 1:
                        _why = "slot base path %s has %d rows with col %d == %r (not unique, slot %s)" % (_bps, len(hit), col, lab, np_)
                    else:
                        _why = "matched row has only %d cols, cannot take col %d (slot %s)" % (len(hit[0]), take, np_)
                    val = {"__unread__": "SLOT_MAP:" + _why}
                sn.setdefault("__slotsel__", {})["s%d" % gi] = val
            continue
        ps = np_.split("/"); fld = ps[0]
        for p in res.get("per_step") or []:
            if p.get("index") != at - 1 or not isinstance(p.get("snap"), dict): continue
            sn = p["snap"]; v = sn.get(fld)
            er = sn.get("_readErrors")
            _np = np_.split("[")[0].rstrip("/")
            _hit2 = lambda k: (k == _np or k.startswith(_np + "/") or _np.startswith(k + "/"))
            bad = (bool(gd) and not isinstance(v, list)) or (isinstance(er, dict) and any(_hit2(str(k)) for k in er)) \
                  or (isinstance(er, list) and any(isinstance(x, dict) and _hit2(str(x.get("field") or "")) for x in er))
            if not bad and gd:
                for cond in gd.split(";"):
                    i, _, rx = cond.partition("=")
                    im = re.fullmatch(r"\s*(\d+)\s*(?:\[\s*(\d+)\s*\])?\s*", i)
                    if not im: bad = True; break
                    i, ci = int(im.group(1)), im.group(2)
                    cell = (v[i] if i < len(v) else None) if ci is None else (v[i][int(ci)] if i < len(v) and isinstance(v[i], list) and int(ci) < len(v[i]) else None)
                    if not (isinstance(cell, str) and re.fullmatch(rx.strip(), cell.strip())): bad = True; break
            if bad and fba is not None:
                fba["path"] = fba["slot_from"]; continue
            if bad and isinstance(v, list) and len(ps) == 2 and ps[1].isdigit() and int(ps[1]) < len(v):
                v = list(v); v[int(ps[1])] = {"__unread__": "SLOT_MAP guard not satisfied"}; sn[fld] = v
            elif bad: sn[fld] = {"__unread__": "SLOT_MAP guard not satisfied"}
    return res


_CCG_GEOM = {"TP412": {("TP412_c3", "picture/latex", 8), ("TP412_c5", "latex", 10)},
             "TP413": {("TP413_c1", "picture/latex", 6), ("TP413_c2", "latex", 7)},
             "TP414": {("TP414_c1", "picture/latex", 4), ("TP414_c3", "latex", 6)},
             "TP490": {("TP490_c4", "picture/latex", 6), ("TP490_c5", "latex", 7)}}
_CCG_PT = {"pt": 1.0, "mm": 72.27 / 25.4, "cm": 72.27 / 2.54, "in": 72.27, "bp": 72.27 / 72, "pc": 12.0}
_CCG_NUM = r"-?\d+(?:\.\d+)?"
_CCG_HDR = re.compile(r"\\begin\{picture\}\((%s)(mm|cm|in|pt|bp|pc)?,(%s)(?:mm|cm|in|pt|bp|pc)?\)" % (_CCG_NUM, _CCG_NUM))
_CCG_UL = re.compile(r"\\setlength\{\\unitlength\}\{(%s)(mm|cm|in|pt|bp|pc)\}" % _CCG_NUM)
_CCG_ALT = re.compile(r"[ \t]*\\alttext\{[^{}]*\}[ \t]*\n?|\s+lang=\"en\"")


def _ccg_unit_pt(tx):
    m = _CCG_UL.search(tx)
    if m: return float(m.group(1)) * _CCG_PT[m.group(2)]
    h = _CCG_HDR.search(tx)
    return _CCG_PT[h.group(2)] if (h and h.group(2)) else 1.0


def _ccg_cands(tx, rx, s):
    import itertools, math
    tol = 1.0 + 1.0 / s
    fd = tx[1]; tx = tx[0]
    slots = []

    def fmt(v, like):
        if "." not in like: return str(int(round(v))) if abs(v - round(v)) < 1e-9 else None
        d = len(like.split(".")[1]); return ("%." + str(d) + "f") % v

    def coord(m, g):
        like = m.group(g); vd = float(like) * fd; out = [like]
        for k in range(-int(math.floor(tol)), int(math.floor(tol)) + 1):
            if k == 0: continue
            c = fmt((round(vd) + k) / fd if fd != 1.0 else vd + k, like)
            if c is not None and c not in out: out.append(c)
        slots.append((m.start(g), m.end(g), out))
    h = re.search(r"\\begin\{picture\}\([^()]*\)\((%s),(%s)\)" % (_CCG_NUM, _CCG_NUM), tx)
    if h: coord(h, 1); coord(h, 2)
    for m in re.finditer(r"\\put\((%s),(%s)\)" % (_CCG_NUM, _CCG_NUM), tx): coord(m, 1); coord(m, 2)
    for m in re.finditer(r"\\line\((-?\d+),(-?\d+)\)\{(%s)\}" % _CCG_NUM, tx):
        a, b, L = int(m.group(1)), int(m.group(2)), float(m.group(3)) * fd
        if a == 0: continue
        dx = round(L) * (1 if a > 0 else -1); dy0 = L * b / abs(a)
        out = ["%d,%d" % (a, b)]
        kk = int(math.floor(2 * tol))
        for k in range(-kk, kk + 1):
            dy = int(round(dy0)) + k; g = math.gcd(abs(dx), abs(dy)) or 1
            c = "%d,%d" % (dx // g, dy // g)
            if c not in out: out.append(c)
        slots.append((m.start(1), m.end(2), out))
    if not slots: return None
    slots.sort()
    for combo in itertools.product(*[x[2] for x in slots]):
        parts, pos = [], 0
        for (st, en, _), c in zip(slots, combo): parts.append(tx[pos:st]); parts.append(c); pos = en
        parts.append(tx[pos:]); cand = "".join(parts)
        if rx.fullmatch(_CCG_ALT.sub("", cand)): return cand
    return None


def _ccg_geom_res(app, task, key, res):
    if app != "codecogs" or task not in _CCG_GEOM or _TIER[0] == "strict" or not isinstance(res, dict): return res
    want = _CCG_GEOM[task]; todo = []
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if (te["id"], str(a.get("path") or ""), a.get("at")) in want and a.get("op") == "re" and isinstance(a.get("value"), str):
                    todo.append((a["at"], a["path"], a["value"]))
    if not todo: return res
    import copy
    res = copy.deepcopy(res); steps = [p for p in res.get("per_step") or [] if isinstance(p.get("snap"), dict)]
    for at, path, rxs in todo:
        try: rx = re.compile(rxs)
        except re.error: continue
        fr = None
        for p in steps:
            if isinstance(p.get("index"), int) and p["index"] < at - 1:
                pic = p["snap"].get("picture")
                if isinstance(pic, dict) and pic.get("drawFrame") is not None: fr = p
        if fr is None: continue
        df = fr["snap"]["picture"]["drawFrame"]
        ne, sw = (df.get("ne"), df.get("sw")) if isinstance(df, dict) else ((df[0], df[1]) if isinstance(df, list) and len(df) == 2 else (None, None))
        if not all(isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b) for b in (ne, sw)): continue
        hdr = None
        for p in steps:
            if p["index"] <= fr["index"]:
                pic = p["snap"].get("picture")
                if isinstance(pic, dict) and isinstance(pic.get("latex"), str) and _CCG_HDR.search(pic["latex"]): hdr = pic["latex"]
        if hdr is None: continue
        h = _CCG_HDR.search(hdr); u0 = _ccg_unit_pt(hdr)
        W = float(h.group(1)) * (_CCG_PT[h.group(2)] / u0 if h.group(2) else 1.0)
        s = ((ne[0] + ne[2]) / 2 - (sw[0] + sw[2]) / 2) / W if W > 0 else 0
        if s <= 0: continue
        for p in steps:
            if p["index"] != at - 1: continue
            ps = path.split("/"); v = _get_path(p["snap"], ps)
            if not isinstance(v, str) or rx.fullmatch(_CCG_ALT.sub("", v)): continue
            c = _ccg_cands((v, _ccg_unit_pt(v) / u0), rx, s)
            if c is not None: p["snap"] = _set_path(p["snap"], ps, lambda _o, c=c: c)
    return res


_ICON_PUA_RX = re.compile("[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")
_ICON_ANY = "▾▴▼▲◂▸►◄⌄⌃❯❮✎✏♜"
_ICON_TOK = "×✕✖"
_ICON_APP = {"everdo": "☕", "igradeplus": "\u2573"}


def icon_strip_fn(app):
    toks = _ICON_TOK + _ICON_APP.get(app, "")
    any_rx = re.compile("[%s][\ufe0e\ufe0f]?" % re.escape(_ICON_ANY))
    tok_rx = re.compile("(?<!\\S)[%s\ufe0e\ufe0f]*[%s][%s\ufe0e\ufe0f]*(?!\\S)" % (re.escape(toks), re.escape(toks), re.escape(toks)))
    def f(v):
        if not isinstance(v, str): return v
        t = _ICON_PUA_RX.sub("\x00", v)
        t = any_rx.sub("\x00", t)
        def rep(m):
            g = m.group(0)
            if set(g) <= set("×✕✖\ufe0e\ufe0f"):
                L = t[:m.start()].split("\n")[-1]; R = t[m.end():].split("\n")[0]
                if L.strip() and R.strip(): return g
            return "\x00"
        t = tok_rx.sub(rep, t)
        if "\x00" not in t: return v
        t = re.sub("\x00(?:[ \t]*\x00)+", "\x00", t)
        def sp(m):
            L, R = m.group(1), m.group(2)
            edge_l = m.start() == 0 or t[m.start() - 1] == "\n"
            edge_r = m.end() == len(t) or t[m.end()] == "\n"
            if L and R: return L
            if L and edge_r: return ""
            if R and edge_l: return ""
            return L + R
        t = re.sub("([ \t]?)\x00([ \t]?)", sp, t)
        return t
    return f


def _icon_walk(v, f):
    if isinstance(v, str): return f(v)
    if isinstance(v, list): return [_icon_walk(x, f) for x in v]
    if isinstance(v, dict): return {k: _icon_walk(x, f) for k, x in v.items()}
    return v


def _icon_key(key, f):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                a["value"] = _icon_walk(a["value"], f)
    return key


def _icon_res(res, f):
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = _icon_walk(res.get("snap0"), f) if isinstance(res.get("snap0"), dict) else res.get("snap0")
    r["per_step"] = [dict(p, snap=_icon_walk(p.get("snap"), f) if isinstance(p.get("snap"), dict) else p.get("snap")) for p in res.get("per_step") or []]
    return r


def _has_unj(o):
    if isinstance(o, dict): return o.get("__state__") == "UNJUDGEABLE" or any(_has_unj(x) for x in o.values())
    if isinstance(o, list): return any(_has_unj(x) for x in o)
    return False


def _has_derive_error(o):
    if isinstance(o, dict): return o.get("__state__") == "DERIVE_ERROR" or any(_has_derive_error(x) for x in o.values())
    if isinstance(o, list): return any(_has_derive_error(x) for x in o)
    return False


_PRE_LIT = re.compile(r"^(?:\(\?s\))?\.\*((?:(?:\\[^A-Za-z0-9]|[^\\.^$*+?{}\[\]|()\n])+\.\*)+)$")


def _partial_re(parts, pat, CMPR):
    if not (isinstance(pat, str) and isinstance(parts, list)): return False
    m = _PRE_LIT.match(pat)
    if not m: return False
    lits = [re.sub(r"\\(.)", r"\1", x) for x in m.group(1).split(".*") if x != ""]
    if not lits or any(l != l.strip() or "\n" in l for l in lits): return False
    segs = [nl_drop_both(y) for y in parts if isinstance(y, str)]
    D = {"cmp": "text", "channel": "V"}
    for view in (lambda t: t, lambda t: CMPR.Text().canon(t, D), lambda t: CMPR.Ws().canon(t, dict(D, cmp="ws"))):
        try: vs = [view(y) for y in segs]
        except Exception: return False
        if not all(isinstance(y, str) for y in vs): return False
        si, pos = 0, 0
        for l in lits:
            while si < len(vs) and vs[si].find(l, pos) < 0: si, pos = si + 1, 0
            if si >= len(vs): return False
            pos = vs[si].find(l, pos) + len(l)
    return True


_CONST_NONNULL = {"enpass": {"page"}, "ticktick": {"page"}}


def _unj_unread(rows, CMPR, app=None):
    for x in rows:
        if x.get("note") == "not executed": continue
        if app == "jsonformatter" and _has_derive_error(x.get("observed")):
            x["v_derive_error"] = x.get("v"); x["v"] = CMPR.FAIL; x["ok"] = False
            x["reason"] = "DERIVE_ERROR -> FAIL"
            if "v_raw" in x: x["v_raw"] = CMPR.FAIL
            continue
        if not _has_unj(x.get("observed")): continue
        _a = x.get("assert") or {}
        if app in _CONST_NONNULL and _a.get("op") == "not_null" and _a.get("path") in _CONST_NONNULL[app] \
                and x.get("observed") == {"__state__": "UNJUDGEABLE"}:
            x["v"] = CMPR.PASS; x["ok"] = True; x["reason"] = "not_null satisfied by constant non-empty field"
            if "v_raw" in x: x["v_raw"] = CMPR.PASS
            continue
        o, op = x.get("observed"), (x.get("assert") or {}).get("op")
        if op == "re" and x.get("kind") == "logic" and not x.get("blocked") and isinstance(o, dict) and isinstance(o.get("partial"), list) \
                and _partial_re(o["partial"], (x.get("assert") or {}).get("value"), CMPR):
            x["v"] = CMPR.PASS; x["ok"] = True; x["reason"] = "literal regex matched in readable block"
            if "v_raw" in x: x["v_raw"] = CMPR.PASS
            continue
        if op in ("len_eq", "len_items", "len_ge", "len_le") and isinstance(o, list) \
                and not any(isinstance(e, dict) and e.get("__state__") == "UNJUDGEABLE" for e in o): continue
        x["v_unj"] = x.get("v"); x["v"] = CMPR.ERROR; x["ok"] = False; x["reason"] = "UNJUDGEABLE -> UNREAD"
        if "v_raw" in x: x["v_raw"] = CMPR.ERROR


def _fl1_null_ok(x, rows, CMPR):
    p = (x["assert"] or {}).get("path")
    for y in rows:
        if y is x or y["test"] != x["test"] or y["step"] != x["step"] or (y["assert"] or {}).get("path") != p: continue
        b_ = y["assert"] or {}
        if b_.get("kind") != "value" or y.get("v") is not CMPR.PASS: continue
        if b_.get("op", "eq") == "is_null" or (b_.get("op", "eq") == "eq" and "value" in b_ and b_.get("value") is None and y.get("expected", None) is None): return True
    return False


def _fl1(rows, CMPR):
    gate_forced = set()
    for x in rows:
        a_ = x["assert"]; op = a_.get("op", "eq") if a_.get("kind") == "value" else a_.get("kind")
        o = x.get("observed"); isnone = o is None or (isinstance(o, dict) and o.get("__state__") == "ABSENT")
        if op == "flip" and x.get("note") != "not executed" and isnone and x["v"] is True and not _fl1_null_ok(x, rows, CMPR):
            x["v"] = CMPR.FAIL; x["ok"] = False; x["fl1_forced"] = 1
            if x["kind"] == "gate": gate_forced.add(x["test"])
            continue
        if x["kind"] == "logic" and x["test"] in gate_forced and x["v"] is not CMPR.FAIL:
            x["v"] = CMPR.FAIL; x["ok"] = False; x["blocked"] = True


def _d1(rows, drop, CMPR, aid):
    if not drop or not any(g["kind"] == "gate" and aid(g) in drop for g in rows): return rows
    for x in rows:
        if x["kind"] == "logic" and x.get("blocked") and "v_raw" in x:
            fg = [g for g in rows if g["kind"] == "gate" and g["test"] == x["test"] and g["tpos"] == x["tpos"] and g["step"] <= x["step"]
                  and g.get("note") != "not executed" and (g.get("v_raw", g.get("v")) is CMPR.FAIL or g.get("v_raw", g.get("v")) == CMPR.ERROR or g.get("fl1_forced"))]
            if fg and all(aid(g) in drop for g in fg):
                x.update(v=x["v_raw"], blocked=False, unblocked_d1=True); x["ok"] = x["v"] is True
    return rows


TIERS = ("current", "strict")
_TIER = [os.environ.get("IDLOC_JUDGE_TIER") or "current"]
_ICON414 = [False]


def tier(): return _TIER[0]


def field_equiv(app):
    _, rows = C.read_tsv(os.path.join(C.app_dir(app), "FIELD_EQUIV.tsv"))
    out = {}
    strict = _TIER[0] == "strict"
    white = strict_white(app) if strict else None
    for r in rows:
        f = _col(r, "字段", "field", "path"); v = _col(r, "可见原文", "visible", "原文"); g = _col(r, "gt 值", "gt值", "gt", "gt_value", "值")
        if strict:
            if white is not None:
                if (f, v, g) not in white: continue
            elif f != "page" or str(v).startswith("*"): continue
        if f and v != "": out.setdefault(f, {})[v] = g
    return out


def strict_white(app):
    p = os.path.join(C.app_dir(app), "STRICT_RULES.tsv")
    if not os.path.isfile(p): return None
    _, rows = C.read_tsv(p)
    return {(r.get("字段") or "", r.get("可见原文 / 规则") or "", r.get("GT值") or "") for r in rows if (r.get("严格档") or "").strip() == "是"}


def _slug(x): return re.sub(r"[\s\-]+", "_", x.strip().lower())


def _equiv_one(v, m):
    if not isinstance(v, str): return v
    t = v.strip()
    for k, g in m.items():
        if not k.startswith("re:") and k != "*norm:slug*" and k == t: return g
    for k, g in m.items():
        if k.startswith("re:"):
            try:
                mm = re.fullmatch(k[3:], t)
                if mm: return mm.expand(re.sub(r"\$(\d+)", r"\\\1", g)) if "$" in g else g
            except (re.error, IndexError): pass
    if "*norm:slug*" in m: return _slug(t)
    return v


def _map_snap(snap, EQ):
    if not isinstance(snap, dict) or not EQ: return snap
    s = dict(snap)
    for path, m in EQ.items():
        urlp = _URLP in m
        m, nr = _plain_rows(m)
        if urlp and m: m = dict({url_path(k): g for k, g in m.items() if not k.startswith("re:") and k != "*norm:slug*"}, **m)
        if not m and nr is None: continue
        parts = path.split("/")
        if any(k == "*" or k.isdigit() for k in parts):
            s = _map_path(s, parts, m, nr); continue
        cur = s; ok = True
        for k in parts[:-1]:
            if isinstance(cur.get(k), dict): cur[k] = dict(cur[k]); cur = cur[k]
            else: ok = False; break
        if not ok: continue
        v = cur.get(parts[-1])
        if isinstance(v, str): cur[parts[-1]] = _equiv_val(v, m, nr)
        elif isinstance(v, list): cur[parts[-1]] = [_equiv_val(x, m, nr) for x in v]
        elif nr is not None or _num(v): cur[parts[-1]] = _equiv_val(v, m, nr)
    return s


IGNORED = "<不判>"
_NEAR_RX = re.compile(r"^\*norm:nearest_color:(\d+(?:\.\d+)?)\*$")
_HEX_RX = re.compile(r"^#([0-9A-Fa-f]{6})$")


_HUE_RX = re.compile(r"^\*norm:hue_palette:(\d+(?:\.\d+)?):(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)\*$")


def _is_new_rule(k): return k == _VISIBLE_LINE_V2 or k in (_CKVLISTNAME, _OBSSIDETABS) or bool(_TFFV_RX.match(k)) or bool(_NULLUNLESS_RX.match(k)) or k.startswith("*b1:") or k == "*ignore*" or bool(_NEAR_RX.match(k)) or bool(_HUE_RX.match(k)) or k == "*keys:gt_subset*" or k == "*norm:ws_fold*" \
    or k == _OBSCARDS or bool(_CSSD_RX.match(k)) or bool(_TOL_RX.match(k)) or k == _URLP or k == "*norm:level_indent*" or k == "*norm:json*" or k == "*norm:mod_star*" or k == "*norm:scalar*" or k == _NONBMP or k == _EOLWS or k == _NLFOLD or k == _INLWS or k == _MDLIST or bool(_SORTED_RX.match(k)) or k == _VSSTRIP or bool(_REMASK_RX.match(k)) or k == _AMPWS \
    or k == _SUPSUB or k == _NUM or k == _SORTROWS or bool(_RELTOL_RX.match(k)) or k.startswith("*derive:") or bool(_VMAP_RX.match(k)) or k == _VISWS or bool(_LEADCOLS_RX.match(k)) or k == _SPLITLINES or k == _JSONWS or k == _HEADCODE or k == _COLONSP or k == _TRIM or k == _RELTIME or k == _SEQENT or k == _SPARSE or bool(_TFR_RX.match(k)) or k == _CELLSJ \
    or k in (_MSGK, _INTL, _PAIRJ, _DROPE, _RADIO, _TODAY, _CHNAV, _CASEF, _LASTNUM, _EMPTYNULL, _STRIPHASH, _BASENAME, _PICKSEL, _SHAREORD, _SIDEP, _STRLEN, _PAIRSD, _LISTLEN, _BOXOR, _IMGCTL, _ONEITEM, _HWSC) or bool(_ROWMK_RX.match(k)) or bool(_BLANKB_RX.match(k)) or bool(_TABPG_RX.match(k)) or bool(_WSPG_RX.match(k)) or bool(_HWSPG_RX.match(k)) or bool(_RESTRIP_RX.match(k)) or bool(_TFU_RX.match(k)) or bool(_LBLORD_RX.match(k)) \
    or bool(_STLEAF.match(k)) or k in (_EVNWID, _DVRTOTAL, _NLDROP2, _NLSOFT2, _KSROWSORT, _TUSETFORM, _DROPEMPTY2, _TUSUBSHOWN, _TTINDENT, _EVNCAL, _BBSTATE, _TCCELL, _TCTRAIL, _BBSCALE, _BBDATES, _GBSUMMARY, _MCROWS, _WFCOL, _WFFMT, _MCDOCTEXT, _EVNLHT, _BBTRAIL, _MCCHECKS, _EVNSET, _WFMARKS, _MLUNSORTED, _QJSTATS, _DYNEDIT, _TFSCORE, _QJSETV, _GBTEXTS, _MCFOLD, _TFCARDS, _TFFORM, _TUMEV, _CCSEL, _DVTEXTS, _ASGNAME, _QJVIEW, _IGPAGE, _OMNIMSGSTR, _BOOLBOX, _BBDLG, _BBKIND, _ASHEAD, _TGFOCUS, _DVS2, _BBSVGT, _NONEUNJ, _TTFSTATE, _TTFIDLE, _TTFMODE, _TTPAGE, _MLLINES, _TUFMT, _TFHOME, _ASNAMES, _MCDOC, _DVSEARCH, _ASGAL, _TUVBODY, _TTACT, _TTACTS, _QJ464, _TCFORMS, _TTGROUPS, _ADSIDE, _IGCELL, _ASSTAB, _ADCOLL, _STGROUPS, _TGELAP, _TGPROJ, _TGTAGS, _TGDLG, _GBCHART, _GBTXND, _OMNISTEPS, _DVBLOCKS, _JOINNL, _DVSPIN, _TFTABLES, _TFTEAMS, _CUORDER, _WFNOTE, _GLYPHB, _DATECNT, _DOCCARDS, _GTPREFIX, _GTLPREFIX, _RSLINES, _RSLEN, _SPLITNL, _GRIDC, _MINUS, _CELLWS, _REVLIST, _MECHLINES, _RSLINES2, _RSFIRST, _LFIRST, _LLAST, _URLHASH, _RK2TEXT, _VLCARDS, _CALCKV, _FKZOOM, _PARENAB, _TABCELLS, _BASEGRP, _BOOLONOFF, _SQGRID, _BGTHEME, _TCDL, _ITEMROOT, _FLATLINES, _ONELIST, _CALCLINES, _CALCSTR, _CTLSTR, _ROWCNT, _L2INDENT, _WHTALLY, _DLATT, _CCMENU, _ELNULL, _CBVT, _DCSCANS, _FRAMESZ, _PAGENUMS, _BXMODAL, _ROWPIPE, _PAIRCOLON, _EDGETRIM, _OBSPROPS, _MCEDIT, _BOXW, _BOXSZ, _OBSTHEME, _OBSVT, _OBSRLL, _OBSLP, _OBSRTL, _OBSIG, _OBSZOOM, _CSSFAM, _NESTRICT, _MARKCNT, _WFOLD, _DROPSF, _DICEHEAD, _CALCHEAD, _B24GRID, _B24PAGE, _B24PRI, _B24CWS, _B24CLMARK, _B24USER, _CKVDATEFMT, _DVNOWPAIRS, _BBFORMS, _BBACCT, _WFCOMPL, _GBFILLMODE, _TTSRCGRP, _MLINPUTS, _MLQUOTA, _GBFORMSCTL, _GBEDITROWS, _IGDLG, _DYNBM, _DYNRES, _DYNFILES, _BXSAVED, _OBSVTMD, _AMROWS, _OBSSET, _RGBAVG) or bool(_MCFROM_RX.match(k)) or bool(_FKTOG_RX.match(k)) or bool(_PHEMPTY_RX.match(k)) or k in (_ENPPAGE, _ENPFAV, _DYNCOL, _DYNCOLOR, _B24CHK, _TRPAGE, _TRVIEW, _TRPANELS) or k == _DYNTREE or k == _DYNDOC or k == _DYNPAGE or k == _MLELEM or k == _MLPAGE or k in (_BXINLIST, _HEXLC) or k in (_TGARIA, _TGRUN, _TGMAIN) or k == _TGPAGE or bool(_PFXONCE_RX.match(k)) or k == _CJKWS or k == _BOXGLYPH or k == _FKREPOTABS or k in (_BBCELL, _CUFIELDS, _DVCARD, _CUDOCST, _BBGANTT, _OMNIPIN, _ENPEDIT, _CKVPAGE, _ENPROWSUB) or k == _DEDUPF or k in (_KVPAIRS, _EVNDTITLE) or k == _ENPDETAIL or k == _ENPFOF or k == _ENPVIEW or k == _ENPTOTP or k == _ACCTRED or k == _ACCTRED_IGP or k == _TCUSER or k == _FKLAYOUT or k == _EVNPAGE or k == _EVNBLOCKS or k == _DRVPAGE or k == _OBSSLIDES or k == _OBSVEXP or k == _IGTITLEDROP or k == _OBSCANVAS or k == _DVGRIDICON or k == _TTSIDETAGS or k == _TRARCH or k == _ATFIELDS or k == _ATROWCELLS or k in (_ATHOME, _ATROWS) or k == _ASPROJ or k == _CKVTREE or k == _CKVTAGIDX or k == _WFTREED or k in (_WFLAYOUT, _WFPAGE) or k == _ERRUNJ or k == _ANYENT or k == _ANYSUG or k == _ANYCRUMB or k == _ANYPAGE or bool(_FLATBY_RX.match(k)) or k in (_OMNIMULTI, _OMNIUNIT) or k == _ATPAGE or k == _DYNBOX or k == _ANYGROUPS or k == _BOOLLC or k == _VALSONOFF or k == _CALCBIG or k == _ASGROUPS or bool(_CBPR_RX.match(k)) or k == _ANYDONE or k in (_ENPLIST, _ENPSIDE) or k == _STSUMSP or k == _CALCERR or k == _OMNIMSG or k == _STROWH or k == _STCALOFF or k == _STFIELDS or k == _FKDIFF or k in (_OBSHEAD, _OBSLINKS, _OBSSML, _OBSPDH) or k == _RK2LINES or k == _PRESSJOIN or k == _BJHIST or bool(_KEYDROP_RX.match(k)) or bool(_KEYDROPT_RX.match(k)) or bool(_FORMVALS_RX.match(k)) or k == _TABROWHEAD or bool(_CBTABLE_RX.match(k)) or k == _MCPAGE or k == _MCRECLOAD or bool(_OBSTREE_RX.match(k)) or bool(_NULLPG_RX.match(k)) or bool(_BGTHR_RX.match(k)) or bool(_JOINNL_RX.match(k)) or bool(_WSTRUNC_RX.match(k)) or bool(_NLTRUNC_RX.match(k)) or bool(_REBOOL_RX.match(k)) or bool(_CBRES_RX.match(k)) or bool(_WSLIST_RX.match(k)) or bool(_FLATN_RX.match(k)) or bool(_MC_RX.match(k)) or bool(_PM_RX.match(k)) or bool(_CNTLS_RX.match(k)) or bool(_REVFOLD_RX.match(k)) or bool(_TABCOLS_RX.match(k)) or bool(_TABS2_RX.match(k)) or bool(_INDTABS_RX.match(k)) or bool(_TABWF_RX.match(k)) or bool(_RNDDEC_RX.match(k)) or bool(_CNTOF_RX.match(k)) or bool(_JOINOF_RX.match(k)) or bool(_CVSEQ_RX.match(k)) or bool(_DLGID_RX.match(k)) or bool(_TBLTXT_RX.match(k)) or bool(_DVPHANTOM_RX.match(k))


_CSSD_RX = re.compile(r"^\*norm:css_decl:([A-Za-z\-]+(?:,[A-Za-z\-]+)*)\*$")
_TOL_RX = re.compile(r"^\*norm:color_tol:(\d+)\*$")
_URLP = "*norm:url_path*"
_NONBMP = "*norm:nonbmp_fffd*"


_EOLWS = "*norm:eol_ws*"
_NLFOLD = "*norm:nl_fold*"


def nl_fold(v):
    if not isinstance(v, str): return v
    v = v.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n{2,}", "\n", v).rstrip("\n")
_VMAP_RX = re.compile(r"^\*norm:map:(.+)\*$")


def value_map(spec):
    d = {}
    for pr in spec.split(","):
        a, sep, b = pr.partition("→")
        if not sep: a, sep, b = pr.partition("=")
        if sep and a.strip(): d[a.strip()] = b.strip()
    def fn(v, d=d):
        if isinstance(v, bool): t = "true" if v else "false"
        elif isinstance(v, str): t = v.strip()
        else: return v
        return d[t] if t in d else v
    return fn
_VISWS = "*norm:vis_ws*"
_VISWS_TAB = re.compile("\u00bb +|\u00bb")


def vis_ws(v):
    if not isinstance(v, str) or ("\u00b7" not in v and "\u00bb" not in v): return v
    return _VISWS_TAB.sub("\t", v).replace("\u00b7", " ")
_LEADCOLS_RX = re.compile(r"^\*norm:lead_cols:(\d+)\*$")


def lead_cols_fn(n):
    def fn(v):
        if not isinstance(v, str) or "\t" not in v: return v
        out = []
        for ln in v.split("\n"):
            i = 0; col = 0
            while i < len(ln) and ln[i] in " \t":
                col = col + 1 if ln[i] == " " else (col // n + 1) * n
                i += 1
            out.append(" " * col + ln[i:] if i else ln)
        return "\n".join(out)
    return fn
_SPLITLINES = "*norm:split_lines*"


def split_lines(v):
    if not isinstance(v, str): return v
    v = v[:-1] if v.endswith("\n") else v
    return v.split("\n") if v != "" else []


_VISIBLE_LINE_V2 = "*norm:visible_line_v2*"
_VISIBLE_LINE_TRIM_V2 = (
    "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
    "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_VISIBLE_LINE_DROP_V2 = "\u200b\u200c\u200d\u2060\ufeff\u00ad"


def _visible_line_text_v2(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    for char in _VISIBLE_LINE_DROP_V2:
        text = text.replace(char, "")
    return re.sub(r"[ \t]+", " ", text).strip(_VISIBLE_LINE_TRIM_V2)


def visible_line_v2(value):
    def row(item):
        if type(item) is str:
            return _visible_line_text_v2(item)
        if type(item) is dict and set(item) == {"segments"}:
            segments = item["segments"]
            if (type(segments) is not list or not segments
                    or any(type(part) is not dict or set(part) != {"text", "checked"}
                           or type(part["text"]) is not str
                           or type(part["checked"]) is not bool for part in segments)):
                return item
            return _visible_line_text_v2(" ".join(
                ("☑" if part["checked"] else "☐") + " " + part["text"]
                for part in segments))
        if (type(item) is dict and set(item) == {"text", "checked"}
                and type(item["text"]) is str and type(item["checked"]) is bool):
            marker = "☑" if item["checked"] else "☐"
            return _visible_line_text_v2(marker + " " + item["text"])
        return item

    return [row(item) for item in value] if type(value) is list else row(value)


def _leaf_walk(v, parts, fn):
    if not parts: return fn(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_leaf_walk(x, rest, fn) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _leaf_walk(v[k], rest, fn); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _leaf_walk(v[int(k)], rest, fn); return c
    return v


def _hc_res(res, pats, fn):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _leaf_walk(sn, pat, fn)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _hc_key(key, pats, fn):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None: a["value"] = _leaf_walk(a["value"], rest, fn)
    return key


def _split_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _leaf_walk(sn, pat, split_lines)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r
_JSONWS = "*norm:json_ws*"


def json_ws(v):
    if not isinstance(v, str): return v
    try: x = json.loads(v)
    except (ValueError, TypeError): return v
    if not isinstance(x, (dict, list)): return v
    out, i, ins = [], 0, False
    while i < len(v):
        ch = v[i]
        if ins:
            out.append(ch)
            if ch == "\\" and i + 1 < len(v): out.append(v[i + 1]); i += 2; continue
            if ch == '"': ins = False
        elif ch == '"': ins = True; out.append(ch)
        elif ch not in " \t\r\n": out.append(ch)
        i += 1
    return "".join(out)
_HEADCODE = "*norm:heading_code*"
_TRIM = "*norm:trim*"
_RELTIME = "*norm:rel_time*"
_RELTIME_RX = re.compile(r"Relative[ \t]*:[ \t]*([^\n]*)", re.I)
_RELSEC_RX = re.compile(r"^(?:in\s+)?(?:\d+|a few)\s+seconds?\b", re.I)


def rel_time(v):
    if not isinstance(v, str): return v
    return _RELTIME_RX.sub(lambda m: m.group(0) if _RELSEC_RX.match(m.group(1)) else "Relative: ⟨rel⟩", v)
_TFR_RX = re.compile(r"^\*norm:text_from_rows:([A-Za-z0-9_]+)\*$")
_CELLSJ = "*norm:cells_join*"


def cells_join(v):
    if not isinstance(v, dict): return v
    try: ks = sorted(v, key=lambda k: tuple(int(x) for x in str(k).split(":")))
    except ValueError: return v
    return "\n".join(v[k] for k in ks if isinstance(v[k], str) and v[k] != "")


_MSGK = "*norm:msg_kind*"
_MSGK_RX = re.compile(r"error|invalid|expect|unexpected|parse", re.I)


def msg_kind(v):
    if not isinstance(v, str) or v in ("info", "error") or not v.strip(): return v
    return "error" if _MSGK_RX.search(v) else "info"
_INTL = "*norm:int_list*"
_INTL_RX = re.compile(r"^\s*\d+(?:\s+\d+)*\s*$")


def int_list(v):
    return [int(x) for x in v.split()] if isinstance(v, str) and _INTL_RX.match(v) else v
_PAIRJ = "*norm:pair_join*"


def pair_join(v):
    if isinstance(v, list) and v and all(isinstance(x, (list, tuple)) and 1 <= len(x) <= 2 and all(isinstance(y, str) and "|" not in y for y in x) for x in v):
        out = ["%s|%s" % (x[0].strip(), x[1].strip() if len(x) > 1 else "") for x in v]
        return [x for x in out if x != "|"][:25]
    if not (isinstance(v, list) and v and len(v) % 2 == 0 and all(isinstance(x, str) and "|" not in x for x in v)): return v
    out = ["%s|%s" % (v[i].strip(), v[i + 1].strip()) for i in range(0, len(v), 2)]
    return [x for x in out if x != "|"][:25]
_DROPE = "*norm:drop_empty*"


def drop_empty(v):
    return [x for x in v if not (isinstance(x, str) and not x.strip())] if isinstance(v, list) else v
_RADIO = "*norm:radio_sel*"


def radio_sel(v):
    if not isinstance(v, list): return v
    out = []
    for r in v:
        if isinstance(r, list) and len(r) == 2 and isinstance(r[1], bool):
            if r[1]: out.append([r[0], "(selected)"])
            continue
        out.append(r)
    return out
_TODAY = "*norm:today*"


def _today_res(res, pats):
    import datetime as _dt
    if not isinstance(res, dict) or not isinstance(res.get("t0"), (int, float)): return res
    tz = _dt.timezone(_dt.timedelta(hours=8)); ds = set()
    for dh in (0, 1, 2, 3):
        d = _dt.datetime.fromtimestamp(res["t0"] + dh * 3600, tz); ds.add(d.strftime("%Y-%m-%d")); ds.add(d.strftime("%m/%d/%Y"))
    rx = re.compile("|".join(re.escape(x) for x in sorted(ds)))
    fn = lambda v: rx.sub("<today>", v) if isinstance(v, str) else v
    return _fn_res(res, [(pat, fn) for pat in pats])
_ROWMK_RX = re.compile(r"^\*norm:row_marks:([A-Za-z0-9_]+):([^*]+)\*$")


def _rowmk_map(spec):
    m = {}
    for kv in spec.split(","):
        if "=" not in kv: continue
        k, v = kv.split("=", 1); v = v.strip()
        if k.strip() and v in ("+", "-", "_"): m[k.strip()] = " " if v == "_" else v
    return m


def _rowmk_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn2 = None
        for field, sib, mp in rules:
            rv, sv = sn.get(field), sn.get(sib)
            if isinstance(rv, list) and isinstance(sv, list) and len(rv) == len(sv) and all(isinstance(x, str) for x in rv):
                sn2 = dict(sn2 or sn); sn2[field] = [("%s %s" % (mp[str(st)], x)) if str(st) in mp else x for x, st in zip(rv, sv)]
        return sn2 if sn2 is not None else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_CHNAV = "*norm:change_nav*"
_CHNUM_RX = re.compile(r"(\d+)\s*$")


def change_nav(v):
    if isinstance(v, list) and v and all(isinstance(x, bool) for x in v):
        return "Change %d of %d" % (v.index(True) + 1, len(v)) if True in v else "on"
    if not (isinstance(v, list) and all(isinstance(x, dict) and "name" in x for x in v)): return v
    if not v: return None
    nums = [int(m.group(1)) for m in (_CHNUM_RX.search(str(x.get("name") or "")) for x in v) if m]
    n = max([len(v)] + nums)
    for i, x in enumerate(v):
        if x.get("focused") is True:
            m = _CHNUM_RX.search(str(x.get("name") or ""))
            return "Change %d of %d" % (int(m.group(1)) if m else i + 1, n)
    return "on"


_CASEF = "*norm:casefold*"


def casefold(v):
    return v.casefold() if isinstance(v, str) else v
_BLANKB_RX = re.compile(r"^\*norm:blank_bool:([^*]*)\*$")


def blank_bool_fn(prefix):
    def f(v):
        if not isinstance(v, str): return v
        t = v.strip()
        return t == "" or (bool(prefix) and t.startswith(prefix))
    return f


_LASTNUM = "*norm:last_num*"


def last_num(v):
    if isinstance(v, list):
        ns = [x.strip() for x in v if isinstance(x, str) and x.strip().isdigit()]
        return int(ns[-1]) if ns else v
    return v
_EMPTYNULL = "*norm:empty_null*"


def empty_null(v):
    return None if isinstance(v, str) and v.strip() == "" else v
_STRIPHASH = "*norm:strip_hash*"


def strip_hash(v):
    return v[1:] if isinstance(v, str) and v.startswith("#") else v


_BASENAME = "*norm:basename*"


def basename(v):
    if not isinstance(v, str) or ("\\" not in v and "/" not in v): return v
    return re.split(r"[\\/]", v)[-1]


_PICKSEL = "*norm:pick_selected*"


def pick_selected(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "text" in x for x in v)): return v
    for x in v:
        if x.get("checked") is True or x.get("selected") is True: return x.get("text")
    return None
_SHAREORD = "*norm:share_order*"
_SHAREORD_RX = re.compile(r"(€\s?[0-9][0-9.,]*)(\s+)((?:Shares|Percent|Amount)\s*:\s*[0-9][0-9.,]*%?)")


def share_order(v):
    return _SHAREORD_RX.sub(lambda m: m.group(3) + m.group(2) + m.group(1), v) if isinstance(v, str) else v


_TABPG_RX = re.compile(r"^\*norm:tab_cols_by_page:(\d+):([^*]+)\*$")


def _tabpg_key(key, result, rules):
    import copy
    if not isinstance(result, dict): return key
    pages = {}
    for p in result.get("per_step") or []:
        if isinstance(p.get("index"), int): pages[p["index"] + 1] = str((p.get("snap") or {}).get("page") or "")
    pages[0] = str((result.get("snap0") or {}).get("page") or "")
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                pg = pages.get(a.get("at"), "")
                for field, n, pl in rules:
                    rest = _ign_rest(a.get("path"), field.split("/"))
                    if rest is not None and any(x and x in pg for x in pl): a["value"] = _fn_walk(a["value"], rest, lead_cols_fn(n))
    return key


_WSPG_RX = re.compile(r"^\*norm:ws_by_page:([^*]+)\*$")
_ZW_WSPG = re.compile("[​‌‍﻿]")
_HWSPG_RX = re.compile(r"^\*norm:hws_by_page:([^*]+)\*$")


def hws_line_fold(v):
    if not isinstance(v, str): return v
    return "\n".join(re.sub(r"[ \t\xa0]+", " ", l).strip() for l in v.replace("\r\n", "\n").split("\n"))


def ws_legacy(v):
    if not isinstance(v, str): return v
    s = _ZW_WSPG.sub("", v.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " "))
    s = "\n".join(l.rstrip() for l in s.split("\n")).strip("\n")
    return re.sub(r"\s+", " ", s).strip()


def _step_pages(result):
    pages = {}
    if not isinstance(result, dict): return pages
    for p in result.get("per_step") or []:
        if isinstance(p.get("index"), int): pages[p["index"] + 1] = str((p.get("snap") or {}).get("page") or "")
    pages[0] = str((result.get("snap0") or {}).get("page") or "")
    return pages


def _wspg_key(key, result, rules):
    import copy
    pages = _step_pages(result)
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                pg = pages.get(a.get("at"), "")
                for rule in rules:
                    field, pl = rule[0], rule[1]; fn = rule[2] if len(rule) > 2 else ws_legacy
                    rest = _ign_rest(a.get("path"), field.split("/"))
                    if rest is not None and any(x and x in pg for x in pl): a["value"] = _fn_walk(a["value"], rest, fn)
    return key


def _wspg_res(res, rules, pages):
    import copy
    if not isinstance(res, dict): return res
    res = copy.deepcopy(res)
    sn = [(0, res.get("snap0"))] + [((p.get("index") + 1) if isinstance(p.get("index"), int) else None, p.get("snap")) for p in res.get("per_step") or []]
    for i, snap in sn:
        if not isinstance(snap, dict) or i is None: continue
        pg = pages.get(i, "")
        for rule in rules:
            field, pl = rule[0], rule[1]; fn = rule[2] if len(rule) > 2 else ws_legacy
            if not any(x and x in pg for x in pl): continue
            ps = [x for x in field.split("/") if x]
            if ps and ps[0] in snap: snap[ps[0]] = _fn_walk(snap[ps[0]], ps[1:], fn)
    return res

_SIDEP = "*norm:side_pairs*"


def side_pairs(v):
    if not (isinstance(v, dict) and isinstance(v.get("left"), list) and isinstance(v.get("right"), list)): return v
    n = lambda x: " ".join(str(x if x is not None else "").split())
    rp = {}
    for r in v["right"]:
        if isinstance(r, list) and len(r) >= 2 and n(r[0]) not in rp: rp[n(r[0])] = n(r[1])
    out = []
    for r in v["left"]:
        if isinstance(r, list) and len(r) >= 2: out.append("%s: %s | %s" % (n(r[0]), n(r[1]), rp.get(n(r[0]), "")))
    return out


_STRLEN = "*norm:str_len*"


def str_len(v):
    return len(v.replace("\r\n", "\n").replace("\r", "\n")) if isinstance(v, str) else v


_PAIRSD = "*norm:pairs_dict*"


def pairs_dict(v):
    if not (isinstance(v, list) and v and all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) for x in v)): return v
    out = {}
    for k, x in v:
        k = " ".join(k.split())
        if k and k not in out: out[k] = x
    return out


_LISTLEN = "*norm:list_len*"


def list_len(v):
    return len(v) if isinstance(v, list) else v
_BOXOR = "*norm:box_orient*"


def box_orient(v):
    if not (isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) for x in v)): return v
    w, h = abs(v[2] - v[0]), abs(v[3] - v[1])
    if not max(w, h): return v
    return "square" if abs(w - h) <= 0.02 * max(w, h) else ("landscape" if w > h else "portrait")
_IMGCTL = "*norm:image_controls*"


def _imgctl_snap(sn, field):
    raw = sn.get(field)
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw): return sn
    if raw and all(re.fullmatch(r"[a-z]+(?:-[a-z]+)*", x) for x in raw): return sn
    t = " ".join(raw); k = set()
    for rx, kind in ((r"Sensitivity", "sensitivity"), (r"In context", "in-context"), (r"Changes only", "changes-only"), (r"Show original", "show-original"),
                     (r"Show changes", "show-changed"), (r"Faster|Slower|Flicker", "flicker-speed")):
        if re.search(rx, t, re.I): k.add(kind)
    if sn.get("imageSliderVisible") is True: k.add("slider-handle")
    if sn.get("imageFadeVisible") is True and "flicker-speed" not in k: k.add("fade-opacity")
    bx = [b for b in (sn.get("imageCanvasBoxes") or []) if isinstance(b, list) and len(b) == 4]
    if len(bx) >= 2 and all(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1] for i, a in enumerate(bx) for b in bx[i + 1:]): k.add("side-by-side")
    return dict(sn, **{field: sorted(k)})


def _imgctl_res(res, fields):
    if not isinstance(res, dict): return res
    f = lambda sn: _imgctl_all(sn, fields)
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _imgctl_all(sn, fields):
    if not isinstance(sn, dict): return sn
    for fl in fields: sn = _imgctl_snap(sn, fl)
    return sn


_RESTRIP_RX = re.compile(r"^\*norm:re_strip:(.+)\*$")


def re_strip_fn(rx):
    return lambda v: rx.sub("", v) if isinstance(v, str) else v


_TFU_RX = re.compile(r"^\*norm:text_from_unified:([A-Za-z0-9_]+):([A-Za-z0-9_]+):([A-Za-z0-9_,\-]+)\*$")


def _tfu_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn2 = None
        for field, rows, states, keep in rules:
            rv, st = sn.get(rows), sn.get(states)
            if sn.get(field) is None and isinstance(rv, list) and rv and all(isinstance(x, str) for x in rv) and isinstance(st, list) and len(st) == len(rv):
                sn2 = dict(sn2 or sn); sn2[field] = "\n".join(x for x, k in zip(rv, st) if k in keep)
        return sn2 if sn2 is not None else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_ONEITEM = "*norm:one_item*"


def one_item(v):
    if isinstance(v, list):
        if len(v) == 1: return v[0]
        if not v: return None
    return v


_HWSC = "*norm:hws_clean*"


def hws_clean(v):
    return re.sub(r"[ \t]+", " ", v.replace("\u00a0", " ")).strip() if isinstance(v, str) else v


_LBLORD_RX = re.compile(r"^\*norm:label_order:([^*]+)\*$")


def label_order_fn(spec):
    mp = dict(x.split("=", 1) for x in spec.split(",") if "=" in x)
    def f(v):
        if isinstance(v, list) and v and all(isinstance(x, str) and x.strip() in mp for x in v): return "-".join(mp[x.strip()] for x in v)
        return v
    return f


_GLYPHB = "*norm:glyph_bool*"
_GLYPH_T, _GLYPH_F = ("☑", "◉"), ("☐", "○")


def glyph_bool(v):
    if not isinstance(v, str): return v
    t = v.strip()
    return True if t in _GLYPH_T else False if t in _GLYPH_F else v


_DLGID_RX = re.compile(r"^\*norm:dialog_ids:([^*]+)\*$")
_DATECNT = "*norm:date_counts*"
_DC_SLASH, _DC_MON, _DC_ISO = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"), re.compile(r"\b[A-Z][a-z]{2} \d{1,2}, \d{4}\b"), re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


_DOCCARDS = "*norm:doc_cards*"
_DCARD_RX = re.compile(r"^(?:(\d+)\s+(Added|Removed|Replaced|Moved|Formatted|Formatting)|(Added|Removed|Replaced|Moved|Formatted|Formatting)\s+(\d+))(?:\s+([\s\S]*))?$")
_DCARD_HEAD2_RX = re.compile(r"^(Added|Removed|Replaced|Moved|Formatted|Formatting)\s+(.*?)\s*(\d+)$")


def doc_cards(v):
    if not (isinstance(v, list) and v and all(isinstance(x, str) for x in v)): return v
    out = []
    for x in v:
        head, _, body = x.replace("\u00a0", " ").partition("\n")
        h = re.sub(r"\s+", " ", head).strip()
        m = _DCARD_RX.match(h)
        if m:
            n, ty, extra = int(m.group(1) or m.group(4)), m.group(2) or m.group(3), m.group(5) or ""
        else:
            m2 = _DCARD_HEAD2_RX.match(h)
            if not m2: return v
            ty, extra, n = m2.group(1), m2.group(2), int(m2.group(3))
        rest = re.sub(r"\s+", " ", (extra + " " + body)).strip()
        rest = re.sub(r"\s*After:\s*", " → ", re.sub(r"^Before:\s*", "", rest), count=1)
        out.append((n, ty + ": " + rest[:80]))
    return [s_ for _, s_ in sorted(out, key=lambda z: z[0])][:12]


_TBLTXT_RX = re.compile(r"^\*norm:table_text:(\d+)\*$")


def _tab_table_rows(t):
    ls = t.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    k = max(x.count("\t") for x in ls) + 1
    rows, cur = [], None
    for ln in ls:
        if cur is not None and cur.count("\t") >= k - 1 and "\t" not in ln: cur += "\n" + ln; continue
        if cur is not None and cur.count("\t") >= k - 1: rows.append(cur); cur = None
        cur = ln if cur is None else cur + "\n" + ln
    if cur is not None: rows.append(cur)
    return [r.split("\t") for r in rows]


_ROWCNT = "*norm:row_count*"


def row_count(v):
    if isinstance(v, list): return len(v)
    if isinstance(v, str) and "\t" in v: return len([r for r in _tab_table_rows(v) if any(c.strip() for c in r)])
    return v


def table_text_fn(n):
    def cl(t):
        t = re.sub(r"\s+", " ", re.sub("[\u200b\ufeff]", "", re.sub("[\u00d7\u29c9]", "", str(t or "")).replace("\u00a0", " "))).strip()
        return re.sub(r"([\[(])\s+", r"\1", re.sub(r"\s+([,:;.!?])", r"\1", t)).strip()
    def f(v):
        if isinstance(v, str) and "\t" in v: v = _tab_table_rows(v)
        if not (isinstance(v, list) and all(isinstance(x, (str, list)) for x in v)): return v
        lines = []
        for row in v:
            cells = row if isinstance(row, list) else row.split("\t")
            cells = [cl(c) for c in cells if isinstance(c, str)]
            cells = [c for c in cells if c]
            if cells: lines.append(" | ".join(cells))
        return "\n".join(lines)[:n]
    return f


_GTPREFIX = "*norm:gt_prefix*"


def _gt_prefix(res, key, pats):
    n = key["n_steps"]; want = collections.defaultdict(set)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("kind") not in (None, "value") or a.get("op", "eq") not in ("eq", "set_eq") or not isinstance(a.get("value"), list): continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                if any(_seg_eq(p, ps) for p in pats):
                    want[(max(1, min(int(a.get("at", 1)), n)), "/".join(ps))].add(len(a["value"]))
    if not want or not isinstance(res, dict): return res
    r = dict(res); per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); i = p.get("index")
        if isinstance(sn, dict) and isinstance(i, int):
            for (st, path), ls in want.items():
                if st == i + 1 and len(ls) == 1:
                    L_ = next(iter(ls)); cur = _get_path(sn, path.split("/"))
                    if isinstance(cur, list) and len(cur) > L_:
                        sn = _set_path(sn, path.split("/"), lambda d, L_=L_: d[:L_])
            p = dict(p, snap=sn)
        per.append(p)
    r["per_step"] = per
    return r


_GTLPREFIX = "*norm:gt_line_prefix*"


def _gt_line_prefix(res, key, pats):
    n = key["n_steps"]; want = collections.defaultdict(set)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("kind") not in (None, "value") or a.get("op", "eq") != "eq" or not isinstance(a.get("value"), str): continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                if any(_seg_eq(p, ps) for p in pats):
                    want[(max(1, min(int(a.get("at", 1)), n)), "/".join(ps))].add(len(a["value"].split("\n")))
    if not want or not isinstance(res, dict): return res
    r = dict(res); per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); i = p.get("index")
        if isinstance(sn, dict) and isinstance(i, int):
            for (st, path), ls in want.items():
                if st == i + 1 and len(ls) == 1:
                    L_ = next(iter(ls)); cur = _get_path(sn, path.split("/"))
                    if isinstance(cur, str) and len(cur.split("\n")) > L_:
                        sn = _set_path(sn, path.split("/"), lambda d, L_=L_: "\n".join(d.split("\n")[:L_]))
            p = dict(p, snap=sn)
        per.append(p)
    r["per_step"] = per
    return r


_RSLINES, _RSLEN = "*norm:rs_line_count*", "*norm:rs_len*"


def _rs_out(v): return v.replace("\r", "").rstrip() if isinstance(v, str) else None


def rs_line_count(v):
    t = _rs_out(v)
    if t is None: return v
    return len(t.split("\n")) if t else 0


def rs_len(v):
    t = _rs_out(v)
    if t is None: return v
    return len(t.encode("utf-16-le", "surrogatepass")) // 2


_CVSEQ_RX = re.compile(r"^\*norm:canvas_seq:(title|participants|entries)\*$")


def _cv_lines(v):
    return [ln for ln in v.split("\n") if ln.strip()] if isinstance(v, str) else None


def _cv_match(kind, L, V):
    if kind == "title":
        return isinstance(V, str) and len(L) > 1 and L[0] == V.strip()
    if kind == "participants":
        return isinstance(V, list) and V and all(isinstance(x, str) for x in V) and " ".join(V) in L[:2]
    if not (isinstance(V, list) and V and all(isinstance(x, str) for x in V)): return False
    n = len(V)
    for i in range(1, len(L) - n + 1):
        if L[i:i + n] == V and (i + n == len(L) or L[i + n] == L[i - 1]): return True
    return False


def _canvas_seq(res, key, rules):
    import copy
    n = key["n_steps"]; want = collections.defaultdict(list)
    orig_at = set()
    if isinstance(res, dict):
        for p in res.get("per_step") or []:
            if isinstance(p.get("index"), int) and isinstance(p.get("snap"), dict) and any(_se_orig(p["snap"].get(pt[0])) for pt, _ in rules if len(pt) == 1): orig_at.add(p["index"] + 1)
    for te in key["tests"]:
        for kind_ in ("gate", "logic"):
            for a in te.get(kind_) or []:
                if a.get("kind") not in (None, "value") or "value" not in a: continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                for pat, kd in rules:
                    if ps == pat:
                        if kd == "entries" and a.get("op") == "contains" and isinstance(a.get("value"), str):
                            t = seq_entries([a["value"]])
                            if len(t) == 1: a["value"] = t[0]
                        want[(max(1, min(int(a.get("at", 1)), n)), "/".join(ps), kd)].append((0 if a.get("op", "eq") == "eq" else 1, a.get("value")))
    if not isinstance(res, dict): return res
    r = dict(res); per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); i = p.get("index")
        if isinstance(sn, dict) and isinstance(i, int):
            sn = dict(sn)
            for pat, kd in rules:
                if len(pat) != 1 or pat[0] not in sn: continue
                L = _cv_lines(sn[pat[0]])
                if L is None: continue
                cands = sorted(want.get((i + 1, pat[0], kd), []), key=lambda z: z[0])
                hit = next((copy.deepcopy(V) for _, V in cands if _cv_match(kd, L, V)), None)
                if hit is not None: sn[pat[0]] = hit
                else: sn[pat[0]] = (L[0] if L else None) if kd == "title" else L
            p = dict(p, snap=sn)
        per.append(p)
    r["per_step"] = per
    return r


_SPLITNL = "*norm:split_nl*"


def split_nl(v): return v.split("\n") if isinstance(v, str) else v


_CNTOF_RX = re.compile(r"^\*norm:count_of:([A-Za-z0-9_]+)\*$")


_JOINOF_RX = re.compile(r"^\*norm:join_of:([A-Za-z0-9_]+)(?:\|([^*]+))?\*$")


def _join_of(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        for rule in rules:
            fd, src = rule[0], rule[1]; sep = rule[2] if len(rule) > 2 and rule[2] else " | "
            v = sn.get(src)
            if fd not in sn and isinstance(v, list) and all(isinstance(x, str) for x in v): sn[fd] = sep.join(v)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_FKDIFF = "*norm:fk_diff*"


def _fk_diff_res(res, fields):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        for fd in fields:
            v = sn.get(fd)
            if not isinstance(v, str): continue
            v = _u16cut(v.replace("\r\n", "\n"), 3000); sn[fd] = v
            if sn.get("diffHunks") is None: sn["diffHunks"] = re.findall(r"^@@ [^@]* @@", v, re.M)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _count_of(res, rules):
    if not isinstance(res, dict): return res
    r = dict(res); per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap")
        if isinstance(sn, dict):
            sn = dict(sn)
            for f, src in rules:
                if isinstance(sn.get(src), list): sn[f] = len(sn[src])
                elif isinstance(sn.get(src), str) and f not in sn: sn[f] = len(sn[src].encode("utf-16-le", "surrogatepass")) // 2
            p = dict(p, snap=sn)
        per.append(p)
    r["per_step"] = per
    return r


_CTLSTR = "*norm:ctl_str*"


def _js_str(v):
    if v is True: return "true"
    if v is False: return "false"
    if v is None: return "null"
    if isinstance(v, float) and v.is_integer(): return str(int(v))
    return str(v)


_DLATT = "*norm:dl_attempt_name*"


def _dl_attempt(res, fields):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        dl = sn.get("downloadLast")
        nm = dl.get("name") if isinstance(dl, dict) else None
        if not isinstance(nm, str) or not nm: return sn
        sn = dict(sn)
        for fd in fields:
            if fd not in sn: sn[fd] = {"name": nm}
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_DCSCANS = "*norm:dc_scans*"


def _dc_scans(res, fields):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        rn = sn.get("scanRemoveNames")
        if not (isinstance(rn, list) and all(isinstance(x, str) for x in rn)): return sn
        sn = dict(sn)
        for fd in fields:
            if sn.get(fd) in (None, []): sn[fd] = [re.sub(r"^Remove ?| ?scan$", "", re.sub(r"\s+", " ", x).strip()) or "scan" for x in rn]
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_CNTLS_RX = re.compile(r"^\*norm:count_lists:([A-Za-z0-9_,]+)\*$")


def _count_lists(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        for fd, srcs in rules:
            if isinstance(sn.get(fd), int) and not isinstance(sn.get(fd), bool): continue
            ls = [sn.get(x) for x in srcs]
            if not any(isinstance(x, list) for x in ls): continue
            sn[fd] = sum(len(x) for x in ls if isinstance(x, list))
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _ctl_str(res, fields):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        ks = sorted(k[4:] for k in sn if k.startswith("ctl_"))
        if not ks: return sn
        sn = dict(sn)
        for fd in fields:
            if fd not in sn: sn[fd] = ";".join(k + "=" + _u16cut(_js_str(sn["ctl_" + k]), 30) for k in ks)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_GRIDC = "*norm:grid_cells*"


def grid_cells(v):
    if not (isinstance(v, dict) and isinstance(v.get("rows"), str) and isinstance(v.get("cols"), list)): return v
    nums = [x for x in v["rows"].split("\n") if x != ""]
    out = {}
    for c in v["cols"]:
        if isinstance(c, dict): lab, txt = c.get("label"), c.get("text")
        elif isinstance(c, (list, tuple)) and len(c) == 2: lab, txt = c
        else: return v
        if not isinstance(lab, str) or not isinstance(txt, str): return v
        ls = txt.split("\n")
        for i, rn in enumerate(nums):
            if i < len(ls) and ls[i] != "": out["%s:%s" % (rn, lab.strip())] = ls[i]
    return out


_MINUS = "*norm:minus_sign*"


def minus_sign(v): return v.replace("\u2212", "-") if isinstance(v, str) else v


_CELLWS = "*norm:cell_ws*"
_EMPTYCELL_RX = re.compile(r"\t\t|^\t|\t$", re.M)


_WFOLD = "*norm:w_fold*"
_DROPSF = "*norm:drop_tail_select_files*"
_WFOLD_RX = re.compile(r"(?<=[A-Za-z.,;:])\n(?:[ \t]*\n)*(?=[A-Za-z]{2})")


def w_fold(v): return _WFOLD_RX.sub(" ", v) if isinstance(v, str) else v


def drop_tail_select_files(v):
    return v[:-1] if isinstance(v, list) and v and v[-1] == "Select files" else v


_DICEHEAD = "*norm:dice_head*"


def dice_head(v):
    if not (isinstance(v, dict) and isinstance(v.get("diceNames"), list) and set(v) <= {"diceNames"}): return v
    d = [re.sub(r"\s+", " ", str(x)).strip() for x in v["diceNames"]]
    d = [x[5:] for x in d if re.fullmatch(r"dice [1-6]", x)]
    return ("Dice: " + ", ".join(d)) if d else {"__state__": "UNJUDGEABLE"}


_CALCHEAD = "*norm:calc_head*"


def calc_head(v):
    if not (isinstance(v, dict) and set(v) == {"big", "lines"} and isinstance(v["big"], list) and isinstance(v["lines"], list)
            and all(isinstance(x, str) for x in v["big"] + v["lines"])): return v
    for x in v["big"]:
        t = re.sub(r"[ \t\n\r\f\v\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+", " ", re.sub("[\u200b\u200c\u200d\ufeff]", "", x.replace("\u00a0", " "))).strip()
        if t and re.search(r"[A-Za-z0-9_]", t) and len(t) < 240: return t
    for ln in _calc_push(v["lines"]):
        if re.search(r"[0-9]", ln): return ln
    return None


_BXSAVED = "*norm:bx_saved*"
_BX_CLOCK = re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4}|(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}, \d{4}),? \d{1,2}:\d{2}(:\d{2})?( ?[AP]M)?")
_BX_INTRO = "Saved Items lets you keep text, files, and images for later. It’s stored locally in your browser."


def bx_saved(v):
    if isinstance(v, str):
        ls = [re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip() for x in re.split(r"\n+", v.replace("\r", ""))]
        ls = [_BX_CLOCK.sub("<time>", x) for x in ls if x]
    elif isinstance(v, list) and all(isinstance(x, str) for x in v): ls = list(v)
    else: return v
    out = []
    for x in ls:
        m = re.fullmatch(r"TEXT(?:[ \t]+(\S.*?))?[ \t]*", x)
        if m: out.append("text"); out += [m.group(1)] if m.group(1) else []; continue
        out.append(re.sub(r"^(Actions|Suggested tools)[ \t]*▾[ \t]*$", r"\1", x))
    if out and out[-1] == "Select files": out = out[:-1]
    if out and re.sub(r"[’‘]", "'", re.sub(r"\s+", " ", out[0])).strip() == re.sub(r"[’‘]", "'", _BX_INTRO): out = out[1:]
    return out


_AMROWS = "*norm:am_rows*"
_AMROW_RX = re.compile(r"^\s*([A-Z][a-z]{2},\s*\d{4})\s+(\S+)\s+(\S+)\s+(\S+)\s*$")


def am_rows(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        m = _AMROW_RX.match(x) if isinstance(x, str) else None
        out.append([re.sub(r"\s+", " ", m.group(1)), m.group(2), m.group(3), m.group(4)] if m else x)
    return out


def cell_ws(v):
    if not isinstance(v, str): return v
    return "\n".join(ln if _EMPTYCELL_RX.search(ln) else inline_ws(ln) for ln in v.split("\n"))


_REVLIST = "*norm:reverse_list*"


def reverse_list(v): return list(reversed(v)) if isinstance(v, list) else v


_MECHLINES = "*norm:mech_lines*"


def mech_lines(v):
    if not isinstance(v, str): return v
    return [ln.strip() for ln in v.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]


_RSLINES2, _RSFIRST, _LFIRST, _LLAST, _URLHASH = "*norm:rs_lines*", "*norm:rs_first*", "*norm:line_first*", "*norm:line_last*", "*norm:url_hash*"
_WSTRUNC_RX = re.compile(r"^\*norm:ws_trunc:(\d+)\*$")
_NLTRUNC_RX = re.compile(r"^\*norm:nl_trunc:(\d+)\*$")
_REBOOL_RX = re.compile(r"^\*norm:re_bool:(.+)\*$")


def rs_lines(v):
    t = _rs_out(v)
    if t is None: return v
    return t.split("\n") if t else []


def rs_first(v):
    ls = rs_lines(v)
    return (ls[0] if ls else "") if isinstance(ls, list) else v


def line_first(v): return v.replace("\r", "").split("\n")[0] if isinstance(v, str) else v


def line_last(v): return v.replace("\r", "").split("\n")[-1] if isinstance(v, str) else v


def url_hash(v):
    if not isinstance(v, str): return v
    i = v.find("#")
    return v[i:] if i >= 0 and v[i:] != "#" else None


def ws_trunc_fn(n): return lambda v: re.sub(r"\s+", " ", v).strip()[:n] if isinstance(v, str) else v


def nl_trunc_fn(n): return lambda v: re.sub(r"\n+", "\n", v.replace("\r", ""))[:n] if isinstance(v, str) else v


def re_bool_fn(rx):
    r = re.compile(rx, re.I)
    return lambda v: bool(r.match(re.sub(r"\s+", " ", v).strip())) if isinstance(v, str) else v


_RK2TEXT = "*norm:rk2_text*"


def rk2_text(v):
    if not isinstance(v, str): return v
    t = re.sub("[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", re.sub("[\u00a0\u202f]", " ", re.sub(r"\r\n?", "\n", v)))
    ls = [re.sub(r"[ \t]+", " ", x).strip() for x in t.split("\n")]
    return "\n".join(x for x in ls if x) or None


_TABCOLS_RX = re.compile(r"^\*norm:tab_cols:(\d+)\*$")


def tab_cols_fn(n): return lambda v: v.expandtabs(n) if isinstance(v, str) else v


_INDTABS_RX = re.compile(r"^\*norm:indent_tabs:(\d+)\*$")
_TABWF_RX = re.compile(r"^\*norm:tabw_from:([A-Za-z0-9_]+):(\d+):(text|indent)\*$")


def _tabw_at(snap, src, dflt):
    v = (snap or {}).get(src) if isinstance(snap, dict) else None
    return int(v) if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip().isdigit() and int(v) > 0 else dflt


def _tabw_fn(mode, n): return tab_cols_fn(n) if mode == "text" else indent_tabs_fn(n)


def _tabw_key(key, result, rules):
    import copy
    key = copy.deepcopy(key); per = {p.get("index"): p.get("snap") for p in ((result or {}).get("per_step") or []) if isinstance(p, dict)}
    eq_at = {}
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "eq" and "value" in a and isinstance(a.get("at"), int) and isinstance(a.get("value"), str) and "\t" in a["value"]:
                    kk = (a.get("path"), a["value"]); eq_at[kk] = min(eq_at.get(kk, a["at"]), a["at"])
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a or not isinstance(a.get("at"), int): continue
                at = eq_at.get((a.get("path"), a["value"]), a["at"]) if a.get("op") == "ne" and isinstance(a.get("value"), str) else a["at"]
                for pat, src, dflt, mode in rules:
                    rest = _key_rest(a.get("path"), pat)
                    if rest is not None: a["value"] = _fn_walk(a["value"], rest, _tabw_fn(mode, _tabw_at(per.get(at - 1), src, dflt)))
    return key


def _tabw_res(res, rules, raw):
    if not isinstance(res, dict): return res
    per_raw = {p.get("index"): p.get("snap") for p in ((raw or {}).get("per_step") or []) if isinstance(p, dict)}
    out = []
    for p in res.get("per_step") or []:
        sn = p.get("snap")
        if isinstance(sn, dict):
            for pat, src, dflt, mode in rules: sn = _fn_walk(sn, pat, _tabw_fn(mode, _tabw_at(per_raw.get(p.get("index")), src, dflt)))
            p = dict(p, snap=sn)
        out.append(p)
    return dict(res, per_step=out)


def indent_tabs_fn(n):
    def f(v):
        if not (isinstance(v, str) and v and re.fullmatch(r"[Ts]+", v)): return v
        col = 0
        for c in v: col = (col // n + 1) * n if c == "T" else col + 1
        return "s" * col
    return f


_VLCARDS = "*norm:value_label_cards*"


def value_label_cards(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    out = {}
    for x in v:
        ls = [l.strip() for l in x.split("\n") if l.strip()]
        if len(ls) != 2: return v
        out[ls[1]] = ls[0]
    return out


def _all_ignored(v):
    if isinstance(v, dict): return bool(v) and all(_all_ignored(x) for x in v.values())
    if isinstance(v, list): return bool(v) and all(_all_ignored(x) for x in v)
    return v == IGNORED


def _leaf_drop(key, res, DR):
    import copy
    lf = []
    for t_, p_, at_, k_, op_ in DR.get("amatch") or []:
        exact = any(te["id"] == t_ and (a.get("path") or "") == p_ and int(a.get("at", -1)) == at_ for te in key["tests"] for kind in ("gate", "logic") for a in te.get(kind) or [])
        if exact: continue
        for ti, te in enumerate(key["tests"]):
            if te["id"] != t_: continue
            for kind in ("gate", "logic"):
                for ai, a in enumerate(te.get(kind) or []):
                    p = a.get("path") or ""
                    if p and p_.startswith(p + "/") and (isinstance(a.get("value"), dict) or (isinstance(a.get("value"), list) and a.get("op", "eq") == "eq" and p_[len(p) + 1:].split("/")[0].isdigit())) and int(a.get("at", -1)) == at_ and a.get("kind") == k_ and (op_ is None or a.get("op", "eq") == op_):
                        lf.append((a, p, p_[len(p) + 1:].split("/"), at_, (ti, kind, ai)))
    if not lf: return key, res
    key = copy.deepcopy(key); res = copy.deepcopy(res) if isinstance(res, dict) else res
    key_orig_vals = {(ti, kind, ai): copy.deepcopy(a.get("value")) for ti, te in enumerate(key["tests"]) for kind in ("gate", "logic") for ai, a in enumerate(te.get(kind) or [])}
    def setp(v, parts):
        if not parts: return IGNORED
        k, rest = parts[0], parts[1:]
        if isinstance(v, dict): c = dict(v); c[k] = setp(v.get(k), rest) if rest else IGNORED; return c
        if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = setp(v[int(k)], rest); return c
        return v
    done = set()
    for a0, p, sub, at_, pos in lf:
        targets = [pos]
        for ti, te in enumerate(key["tests"]):
            for kind in ("gate", "logic"):
                for ai, a in enumerate(te.get(kind) or []):
                    if (ti, kind, ai) != pos and a.get("path") == p and int(a.get("at", -1)) == at_ and "value" in a and a.get("kind") == a0.get("kind") and a.get("op", "eq") == a0.get("op", "eq") and a0.get("value") == (key_orig_vals.get((ti, kind, ai))):
                        targets.append((ti, kind, ai))
        for ti, kind, ai in targets:
            a = key["tests"][ti][kind][ai]
            if "value" in a:
                a["value"] = setp(a["value"], sub)
                if _all_ignored(a["value"]): a["_all_ignored"] = True
        if isinstance(res, dict):
            for st in res.get("per_step") or []:
                if st.get("index") == at_ - 1 and isinstance(st.get("snap"), dict):
                    sn = dict(st["snap"]); ps = p.split("/")
                    cur = _get_path(sn, ps)
                    if isinstance(cur, (dict, list)): st["snap"] = _set_path(sn, ps, lambda d, sub=sub: setp(d, sub))
    return key, res


_JOINNL_RX = re.compile(r"^\*norm:join_nl:(\d+)\*$")
_CALCKV, _PARENAB = "*norm:calc_kv*", "*norm:paren_abbr*"
_CALCLINES, _CALCSTR = "*norm:calc_lines*", "*norm:calc_str*"


def join_nl_fn(n): return lambda v: "\n".join(v)[:n] if isinstance(v, list) and all(isinstance(x, str) for x in v) else v


def _calc_semkey(k):
    return bool(k) and bool(re.search(r"[\w\d\u00c0-\uffef]", k)) and not re.fullmatch(r"[\s=+\-–−×÷√^%()\[\]{}.,:;|<>]+", k) \
        and not re.fullmatch(r"\d+\s+\d+", k) and not re.search(r"\b(?:nPr|nCr)\s*=", k) and not re.search(r"=\s*$", k)


def _calc_push(v):
    out = []
    for x in v:
        for ln in x.split("\n"):
            t = re.sub(r"\s+", " ", re.sub("[\u200b\u200c\u200d\ufeff]", "", ln.replace("\u00a0", " "))).strip()
            if t and len(out) < 150: out.append(t[:200])
    return out


def calc_lines(v): return _calc_push(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else v


def calc_str(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    ls = _calc_push(v)
    return "\n".join(ls)[:4000] if ls else None


def calc_kv(v):
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        v = {"rows": [ln.split("\t") for x in v for ln in x.split("\n") if "\t" in ln], "lines": _calc_push(v)}
    if not (isinstance(v, dict) and isinstance(v.get("rows"), list)): return v
    nm = lambda x: re.sub(r"\s+", " ", str(x).replace("\u00a0", " ")).strip()
    kv = {}
    ls0 = v.get("lines") or []
    if isinstance(ls0, list) and all(isinstance(x, str) for x in ls0) and any(("\n" in x or "\t" in x) for x in ls0):
        v = dict(v, lines=_calc_push(ls0))
    rows2 = []
    for row in v["rows"]:
        if isinstance(row, str):
            rows2.append(row.split("\t"))
            rows2.extend(ln.split("\t") for ln in row.split("\n")[1:-1] if "\t" in ln)
        else: rows2.append(row)
    for row in rows2:
        if not isinstance(row, list): return v
        cells = [nm(c) for c in row]
        k0 = cells[0].replace("/", "\u2215") if cells else ""
        if len(cells) >= 2 and _calc_semkey(k0) and len(k0) < 80 and k0 not in kv and len(kv) < 150: kv[k0] = " | ".join(cells[1:])[:160]
    for x in v.get("lines") or []:
        m = re.match(r"^([^:=]{2,60}?)\s*[:=]\s+(.{1,120})$", nm(x)) if isinstance(x, str) else None
        if m:
            k1 = nm(m.group(1)).replace("/", "\u2215")
            if k1 not in kv and len(kv) < 150: kv[k1] = nm(m.group(2))
    return kv


_FKZOOM = "*norm:fk_zoom*"
_FKZOOM_A, _FKZOOM_B = 32.0, 5


def fk_zoom(v):
    if isinstance(v, dict) and len(v) == 1 and "w" in v: v = v["w"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0: return v
    return int(round(v / _FKZOOM_A * 100 / _FKZOOM_B) * _FKZOOM_B)


def paren_abbr(v):
    if not isinstance(v, str): return v
    t = v.rstrip()
    if not t.endswith(")"): return v
    d = 0
    for i in range(len(t) - 1, -1, -1):
        if t[i] == ")": d += 1
        elif t[i] == "(":
            d -= 1
            if d == 0: return t[i + 1:-1].strip()
    return v


_TABCELLS = "*norm:tab_cells*"


def tab_cells(v): return [re.sub(r"\s+", " ", c).strip() for c in v.split("\t")] if isinstance(v, str) and "\t" in v else v


_TABS2_RX = re.compile(r"^\*norm:tabs2:(\d+)\*$")


_BASEGRP = "*norm:base_group*"
_BASEGRP_RX = re.compile(r"^\s*([-−]?[0-9A-Fa-f]+(?: [0-9A-Fa-f]+)*)(?:\n\s*\d{1,2})?\s*$")


def base_group(v):
    if not isinstance(v, str): return v
    m = _BASEGRP_RX.match(v)
    return m.group(1).replace(" ", "").replace("−", "-") if m else v


_BOOLONOFF = "*norm:bool_onoff*"


def bool_onoff(v): return ("ON" if v else "OFF") if isinstance(v, bool) else v


_BOOLLC = "*norm:bool_on_off_lc*"


def bool_on_off_lc(v): return ("on" if v else "off") if isinstance(v, bool) else v


_VALSONOFF = "*norm:vals_on_off*"


def vals_on_off(v): return {k: bool_on_off_lc(x) for k, x in v.items()} if isinstance(v, dict) else v


_RNDDEC_RX = re.compile(r"^\*norm:round_dec:(\d+)\*$")
_DECNUM_RX = re.compile(r"^\s*[-+−]?\d+\.(\d+)\s*$")


def round_dec_fn(n):
    import decimal
    def f(v):
        if not isinstance(v, str): return v
        m = _DECNUM_RX.match(v)
        if not m or len(m.group(1)) <= n: return v
        d = decimal.Decimal(v.strip().replace("−", "-")).quantize(decimal.Decimal(1).scaleb(-n), rounding=decimal.ROUND_HALF_UP)
        t = format(d, "f")
        if "." in t: t = t.rstrip("0").rstrip(".")
        return t
    return f


_SQGRID = "*norm:square_grid_keys*"


def square_grid_keys(v):
    import math
    if isinstance(v, list) and v and all(isinstance(r, list) and r and all(isinstance(x, str) for x in r) for r in v):
        return {"%d-%d" % (i, j): x for i, r in enumerate(v) for j, x in enumerate(r)}
    if not (isinstance(v, list) and v and all(isinstance(x, str) for x in v)): return v
    k = math.isqrt(len(v))
    if k * k != len(v): return v
    return {"%d-%d" % (i // k, i % k): x for i, x in enumerate(v)}


_CBRES_RX = re.compile(r"^\*norm:cb_result:(items|count|first|str)\*$")


def _u16cut(t, n):
    b = t.encode("utf-16-le", "surrogatepass")
    return t if len(b) <= 2 * n else b[:2 * n].decode("utf-16-le", "surrogatepass")


def cb_result_fn(kind):
    def f(v):
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
        it = [_u16cut(re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip().replace("\r", ""), 120) for x in v]
        it = [x for x in it if x]
        if kind == "items": return it[:40]
        if kind == "count": return len(it)
        if kind == "first": return it[0] if it else None
        return _u16cut(" | ".join(it[:40]), 1500)
    return f


_WSLIST_RX = re.compile(r"^\*norm:ws_(list|join):(\d+)\*$")


def ws_list_fn(kind, n):
    def f(v):
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
        it = [re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip() for x in v][:n]
        return it if kind == "list" else " | ".join(it)
    return f


_BGTHEME = "*norm:bg_theme*"
_BGT_RX = re.compile(r"^\s*rgba?\(\s*[\d.\s,/%]+\)\s*$")


_BGHEX_RX = re.compile(r"^\s*#([0-9A-Fa-f]{6})\s*$")


def bg_theme(v, thr=0.45):
    if isinstance(v, dict) and isinstance(v.get("background_color"), str): v = v["background_color"]
    if isinstance(v, str) and _BGHEX_RX.match(v):
        h = _BGHEX_RX.match(v).group(1); v = "rgb(%d, %d, %d)" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    if not (isinstance(v, str) and _BGT_RX.match(v)): return v
    bg = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    if len(bg) >= 3 and not (len(bg) > 3 and bg[3] == 0):
        return "dark" if (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255 < thr else "light"
    return "light"


_OBSPROPS = "*norm:obs_props*"
_OBS_LISTKEYS = ("tags", "aliases", "cssclasses")


def _obs_fm_parse(t):
    m = re.match(r"^---\r?\n(.*?)\r?\n---\s*\Z", t, re.S) or re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", t, re.S)
    if not m: return None
    out, cur = {}, None
    for ln in m.group(1).split("\n"):
        ln = ln.rstrip("\r")
        if not ln.strip(): continue
        mi = re.match(r"^(\s*)-\s+(.*)$", ln)
        if mi:
            if cur is None or not mi.group(1): return None
            val = mi.group(2).strip()
            if val[:1] in ("\"", "'") and val[-1:] == val[:1] and len(val) >= 2: val = val[1:-1]
            out[cur].append(val); continue
        mk = re.match(r"^([^\s:#][^:]*):\s*(.*)$", ln)
        if not mk: return None
        k, val = mk.group(1).strip(), mk.group(2).strip()
        if val == "": out[k] = []; cur = k; continue
        cur = None
        if val[:1] in ("[", "{", "|", ">", "&", "*"): return None
        if val[:1] in ("\"", "'") and val[-1:] == val[:1] and len(val) >= 2: out[k] = val[1:-1]
        elif val in ("true", "false"): out[k] = (val == "true")
        elif re.fullmatch(r"-?\d+", val): out[k] = int(val)
        else: out[k] = val
    return {k: (v if v != [] else None) if not isinstance(v, list) or v else None for k, v in out.items()} if False else out


def obs_props(v):
    if isinstance(v, str):
        d = _obs_fm_parse(v)
        return d if d is not None else dict(_UNJ)
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and isinstance(x.get("key"), str) for x in v)): return v
    out = {}
    for x in v:
        k = x["key"]
        if isinstance(x.get("list"), list): out[k] = [str(y) for y in x["list"]]
        elif x.get("checked") is not None: out[k] = bool(x["checked"])
        elif k in _OBS_LISTKEYS and isinstance(x.get("text"), str) and x["text"] != "": out[k] = [x["text"]]
        elif x.get("link") is True and isinstance(x.get("text"), str) and x["text"] != "": out[k] = "[[%s]]" % x["text"]
        else: out[k] = x.get("text")
    return out


_MCEDIT = "*norm:mc_edit_keys*"


_MCRECLOAD = "*norm:mc_rec_loaded*"


def _mc_rec_state(steps, k):
    mode, picks = None, set()
    for st in steps[:k]:
        op = st.get("op"); a = st.get("args") or {}
        if op == "ctrl" and a.get("role") == "button" and str(a.get("label") or "").strip() == "+ Add": mode, picks = "new", set()
        elif (op == "ctrl" and a.get("role") in ("row", "tab")) or op in ("goto", "sample_data", "close_windows"): mode, picks = "load", set()
        elif op == "ctrl" and a.get("mode") == "pick" and a.get("role") == "combo box": picks.add(str(a.get("label") or "").strip())
    return {f for f in ("Account", "Payee") if mode == "load" and f not in picks}


def _mc_acc_state(steps, k):
    mode = "load"
    for st in steps[:k]:
        op = st.get("op"); a = st.get("args") or {}
        if op in ("goto", "sample_data", "close_windows", "reload") or (op == "ctrl" and a.get("role") == "tab"): mode = "load"
        elif op == "ctrl" and a.get("role") == "button" and str(a.get("label") or "").strip() == "+ Add": mode = "new"
        elif op == "ctrl" and a.get("role") == "row": mode = "load"
    return {"Currency"} if mode == "load" else set()


def _mc_rec_drop(steps, k, v):
    if not isinstance(v, list): return set()
    s_ = [x for x in v if isinstance(x, str)]
    if any(x.startswith("Frequency=") for x in s_): return _mc_rec_state(steps, k)
    if any(x.startswith("Type=") for x in s_): return _mc_acc_state(steps, k)
    return set()


def _mc_rec_strip(v, drop):
    if not drop or not isinstance(v, list): return v
    return [x for x in v if not (isinstance(x, str) and any(x.startswith(f + "=") for f in drop))]


def _mc_rec_key(key, fields, steps):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if str(a.get("path") or "") in fields and isinstance(a.get("at"), int):
                    a["value"] = _mc_rec_strip(a.get("value"), _mc_rec_drop(steps, a["at"], a.get("value")))
    return key


def _mc_rec_res(res, fields, steps):
    if not isinstance(res, dict): return res
    per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); i = p.get("index")
        if isinstance(sn, dict) and isinstance(i, int) and any(f in sn for f in fields):
            sn = dict(sn)
            for f in fields:
                if f in sn: sn[f] = _mc_rec_strip(sn[f], _mc_rec_drop(steps, i + 1, sn[f]))
            p = dict(p, snap=sn)
        per.append(p)
    return dict(res, per_step=per)


_MCFOLD = "*norm:mc_fold_title*"
_MC_FOLD_KEY = "Enter the transaction details and choose its type"


def _mc_fold_res(result, fields, steps):
    import copy
    if not isinstance(result, dict): return result
    result = copy.deepcopy(result)
    per = result.get("per_step") or []
    top = lambda sn: ((sn or {}).get("dialog") or [None])[-1] if isinstance((sn or {}).get("dialog"), list) and (sn or {}).get("dialog") else None
    tops = {p.get("index"): top(p.get("snap")) for p in per if isinstance(p.get("index"), int)}
    TX = ("New Transaction", "Edit Transaction")
    def folds(st):
        a = st.get("args") or {}
        if st.get("op") == "scroll": return True
        return st.get("op") == "ctrl" and ((a.get("label") == "Note" and a.get("role") == "edit") or (a.get("label") == "Transaction completed" and a.get("role") == "check box"))
    for p in per:
        i = p.get("index"); sn = p.get("snap")
        if not isinstance(i, int) or not isinstance(sn, dict) or tops.get(i) not in TX: continue
        j = i
        while j - 1 in tops and tops.get(j - 1) == tops.get(i): j -= 1
        if not any(folds(steps[k]) for k in range(j + 1, i + 1) if k < len(steps) and isinstance(steps[k], dict)): continue
        for f in fields:
            v = sn.get(f)
            if isinstance(v, dict) and "Title" in v and _MC_FOLD_KEY not in v:
                sn[f] = {(_MC_FOLD_KEY if k == "Title" else k): x for k, x in v.items()}
    return result


def _mc_edit_res(result, fields, steps):
    import copy
    if not isinstance(result, dict): return result
    result = copy.deepcopy(result)
    per = result.get("per_step") or []
    top = lambda sn: ((sn or {}).get("dialog") or [None])[-1] if isinstance((sn or {}).get("dialog"), list) and (sn or {}).get("dialog") else None
    tops = {p.get("index"): top(p.get("snap")) for p in per if isinstance(p.get("index"), int)}
    for p in per:
        i = p.get("index"); sn = p.get("snap")
        if not isinstance(i, int) or not isinstance(sn, dict) or tops.get(i) != "Edit Transaction": continue
        j = i
        while j - 1 in tops and tops.get(j - 1) == "Edit Transaction": j -= 1
        done = set()
        for k in range(j + 1, i + 1):
            st = steps[k] if k < len(steps) else {}
            a = st.get("args") or {}
            if st.get("op") == "ctrl" and a.get("mode") in ("click", "pick") and isinstance(a.get("label"), str): done.add(a["label"])
        for f in fields:
            v = sn.get(f)
            if not (isinstance(v, dict) and isinstance(v.get("combos"), dict)): continue
            c = dict(v["combos"])
            for lab in ("Account", "From account", "To account"):
                if lab in c and lab not in done: c[lab] = []
            if "Payee" in c and "Payee" not in done:
                vals = c["Payee"]
                if isinstance(vals, list) and any(isinstance(x, str) and x.strip() for x in vals): c["Payee"] = []
            sn[f] = dict(v, combos=c)
    return result


_BOXW = "*norm:box_width_px*"

_BOXSZ = "*norm:box_size_round*"


def box_size_round(v):
    if not (isinstance(v, list) and v): return v
    import math
    out = []
    for m in v:
        if not isinstance(m, dict): return v
        b = m.get("box")
        if not (isinstance(b, list) and len(b) == 4
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)): return v
        out.append([int(math.floor(b[2] - b[0] + 0.5)), int(math.floor(b[3] - b[1] + 0.5))])
    return out


def box_width_px(v):
    if isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        import math
        return "%dpx" % math.floor(v[2] - v[0] + 0.5)
    return v


_OBSTHEME = "*norm:obs_theme*"
_OBSVT = "*norm:obs_view_type*"
_OBSRLL = "*norm:obs_readable*"
_OBSLP = "*norm:obs_live_preview*"
_UNJ = {"__state__": "UNJUDGEABLE"}
_MD_MARK = re.compile(r"^\s{0,3}(#{1,6}\s|>\s)|^\s*[-*+]\s\[[ xX]\]\s|\*\*|__|==|~~|`|\[\[|\]\(")


def obs_theme(v):
    if isinstance(v, dict) and isinstance(v.get("background_color"), str): v = v["background_color"]
    if not (isinstance(v, str) and _BGT_RX.match(v)): return dict(_UNJ) if v is not None else v
    bg = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    if len(bg) < 3 or (len(bg) > 3 and bg[3] == 0): return dict(_UNJ)
    return "dark" if (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255 < 0.5 else "light"


def obs_view_type(v):
    if not (isinstance(v, dict) and v and all(isinstance(x, bool) for x in v.values())): return v
    on = [k for k, x in v.items() if x]
    return on[0] if len(on) == 1 else dict(_UNJ)


_OBSRTL = "*norm:obs_rtl*"
_OBSIG = "*norm:obs_indent_guides*"


def obs_rtl(v):
    if isinstance(v, list) and v:
        r = [obs_rtl(x) for x in v]
        return r[0] if all(isinstance(x, bool) for x in r) and len(set(r)) == 1 else dict(_UNJ)
    if isinstance(v, dict) and "own_direction" in v: v = v.get("own_direction")
    if isinstance(v, dict) and "direction" in v: v = v.get("direction")
    if v is None: return None
    if isinstance(v, str) and v.strip().lower() in ("rtl", "ltr"): return v.strip().lower() == "rtl"
    return dict(_UNJ)


def obs_indent_guides(v):
    if not (isinstance(v, dict) and "lines" in v and "guides" in v): return v
    ls = v.get("lines") if isinstance(v.get("lines"), list) else []
    if not any(isinstance(x, str) and re.match(r"^( {2,}|\t)\S", x) for x in ls) or not isinstance(v.get("guides"), bool): return dict(_UNJ)
    return v["guides"]


_OBSZOOM = "*norm:obs_zoom*"


def obs_zoom(v):
    if not (isinstance(v, dict) and "box" in v and "css" in v): return v
    import math
    w = _bw(v.get("box")); c = v.get("css")
    if isinstance(c, dict): c = c.get("width") if c.get("width") is not None else c.get("own_width")
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)px\s*", c) if isinstance(c, str) else None
    if not w or not m or float(m.group(1)) <= 0: return dict(_UNJ)
    lv = math.log(w / float(m.group(1))) / math.log(1.2); q = round(lv * 2) / 2
    if abs(lv - q) > 0.15: return dict(_UNJ)
    return int(q) if q == int(q) else q


_MARKCNT = "*norm:mark_count*"


def mark_count(v):
    if isinstance(v, bool) or isinstance(v, (int, float)): return v
    if isinstance(v, list): return len(v)
    if not isinstance(v, str) or not v.strip(): return dict(_UNJ)
    m = re.search(r"(\d[\d,]*)\s+match(?:es)?\b", v, re.I)
    if m: return int(m.group(1).replace(",", ""))
    if re.search(r"\bno\s+match", v, re.I): return 0
    return dict(_UNJ)


_MCFROM_RX = re.compile(r"^\*norm:mark_count_from:([A-Za-z0-9_]+)\*$")


def _mcfrom_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        for fd, src in rules:
            if sn.get(fd) is None and isinstance(sn.get(src), str): sn[fd] = sn[src]
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_OBSVTMD = "*norm:obs_vt_md*"


def obs_vt_md(v):
    if not (isinstance(v, dict) and v and all(isinstance(x, bool) for x in v.values())): return v
    w = {k: x for k, x in v.items() if k not in ("source", "preview")}
    if "source" in v or "preview" in v: w["markdown"] = bool(v.get("source")) or bool(v.get("preview")) or bool(w.get("markdown"))
    return obs_view_type(w)


_OBSSET = "*norm:obs_settings*"
_OBSSIDETABS = "*norm:obs_side_tabs*"


def obs_side_tabs(v):
    if v is None: return v
    if isinstance(v, list) and all(isinstance(x, str) for x in v): return v
    if not isinstance(v, list): return dict(_UNJ)
    out = []
    for x in v:
        if not (isinstance(x, dict) and isinstance(x.get("text"), str) and isinstance(x.get("selected"), bool)):
            return dict(_UNJ)
        out.append(x["text"] + (" *" if x["selected"] else ""))
    return out


_OBS_SETLBL = {"show line number": "showLineNumber", "readable line length": "readableLineLength", "show inline title": "showInlineTitle",
    "fold heading": "foldHeading", "fold indent": "foldIndent", "spellcheck": "spellcheck", "auto-pair brackets": "autoPairBrackets",
    "auto-pair markdown syntax": "autoPairMarkdown", "strict line breaks": "strictLineBreaks", "show indentation guides": "showIndentGuide",
    "right-to-left (rtl)": "rightToLeft", "smart lists": "smartIndentList", "indent using tabs": "useTab", "tab indent size": "tabSize", "indent visual width": "tabSize",

    "vim key bindings": "vimMode", "show tab title bar": "showViewHeader", "show ribbon": "showRibbon", "always focus new tabs": "focusNewTab",
    "automatically update internal links": "alwaysUpdateLinks", "confirm file deletion": "promptDelete", "detect all file extensions": "showUnsupportedFiles", "show all file types": "showUnsupportedFiles", "confirm before deleting files": "promptDelete",

    "properties in document": "propertiesInDocument", "default view for new tabs": "defaultViewMode", "default editing mode": "livePreview",
    "default location for new notes": "newFileLocation", "new link format": "newLinkFormat", "deleted files": "trashOption",
    "base color scheme": "theme", "default location for new attachments": "attachmentFolderPath", "folder to create new notes in": "newFileFolderPath",
    "excluded files": "userIgnoreFilters",
    "use [[wikilinks]]": "!useMarkdownLinks",
    "open settings in new window": "settingsPopoutWindow",
    "line numbers": "showLineNumber", "inline title": "showInlineTitle", "indentation guides": "showIndentGuide"}
_OBS_SETVAL = {"propertiesInDocument": {"visible": "visible", "hidden": "hidden", "source": "source"},
    "defaultViewMode": {"editing view": "source", "reading view": "preview"}, "livePreview": {"live preview": True, "source mode": False},
    "newFileLocation": {"vault folder": "root", "same folder as current file": "current", "in the folder specified below": "folder"},
    "newLinkFormat": {"shortest path when possible": "shortest", "relative path to file": "relative", "absolute path in vault": "absolute"},
    "trashOption": {"move to system trash": "system", "move to obsidian trash (.trash folder)": "local", "permanently delete": "none"},
    "theme": {"adapt to system": "system", "light": "moonstone", "dark": "obsidian"},
    "attachmentFolderPath": {"vault folder": "/", "same folder as current file": "./"}}


def obs_settings(v):
    if not (isinstance(v, dict) and v): return v
    out = {}
    for lab, x in v.items():
        k = _OBS_SETLBL.get(re.sub(r"\s+", " ", str(lab)).strip().lower())
        if k is None: out[lab] = x; continue
        neg = k.startswith("!"); k = k.lstrip("!")
        if isinstance(x, bool): out[k] = (not x) if neg else x; continue
        if isinstance(x, str) and k in _OBS_SETVAL:
            out[k] = _OBS_SETVAL[k].get(re.sub(r"\s+", " ", x).strip().lower(), x); continue
        if k == "tabSize" and isinstance(x, str) and x.strip().isdigit(): out[k] = int(x.strip()); continue
        out[k] = x
    return out


_RGBAVG = "*norm:rgb_avg_dark*"


def rgb_avg_dark(v):
    if isinstance(v, bool) or v is None: return v
    if isinstance(v, dict) and isinstance(v.get("background_color"), str): v = v["background_color"]
    if not (isinstance(v, str) and _BGT_RX.match(v)): return dict(_UNJ)
    bg = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    if len(bg) < 3 or (len(bg) > 3 and bg[3] == 0): return dict(_UNJ)
    return (bg[0] + bg[1] + bg[2]) / 3 < 100


_FKTOG_RX = re.compile(r"^\*norm:fork_toggles:([^*]+)\*$")


def fork_toggles_fn(spec):
    mp = dict(x.split("=", 1) for x in spec.split(",") if "=" in x)
    def f(v):
        if not (isinstance(v, list) and all(isinstance(x, dict) and "el" in x for x in v)): return v
        out = {}
        for x in v:
            w = re.sub(r"\s+", " ", str(x.get("win") or "main")).strip()
            if w == "Fork": w = "main"
            out["%s/%s" % (w, mp.get(str(x["el"]).strip(), str(x["el"]).strip()))] = 1 if x.get("checked") is True else 0
        return out
    return f


_PHEMPTY_RX = re.compile(r"^\*norm:placeholder_empty:([^*]+)\*$")


def placeholder_empty_fn(text):
    text = text.strip()
    return lambda v: "" if isinstance(v, str) and v.strip() == text else v


_NULLPG_RX = re.compile(r"^\*norm:empty_null_page:([^*]+)\*$")


def _enp_res(result, rules):
    if not isinstance(result, dict): return result
    def f(sn):
        if not isinstance(sn, dict) or not isinstance(sn.get("page"), str): return sn
        for fld, rx in rules:
            if sn.get(fld) == "" and rx.search(sn["page"]): sn = dict(sn); sn[fld] = None
        return sn
    r = dict(result); r["snap0"] = f(result.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in result.get("per_step") or []]
    return r


_OBSTREE_RX = re.compile(r"^\*norm:obs_tree:(explorer|files|folders|activeFile|page|outgoing|backlinks|bookmarks|disp_props)\*$")
_OBS_EXTTAG = {"PDF": "pdf", "CANVAS": "canvas", "BASE": "base"}


def _obs_rows(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "name" in x and "level" in x for x in v)): return None
    stack, out = [], []
    for x in v:
        nm, L = x.get("name"), x.get("level")
        if not isinstance(nm, str) or not isinstance(L, int) or isinstance(L, bool) or L < 1 or L - 1 > len(stack): return False
        nm = re.sub(r"\s+", " ", nm).strip()
        stack = stack[:L - 1]
        if x.get("folder") is True:
            out.append(("/".join(stack + [nm]) + "/", True, x.get("selected"))); stack.append(nm)
        else:
            m = re.match(r"^(.*\S)\s+([A-Z]+)$", nm)
            nm = m.group(1) + "." + _OBS_EXTTAG[m.group(2)] if m and m.group(2) in _OBS_EXTTAG else nm + ".md"
            out.append(("/".join(stack + [nm]), False, x.get("selected")))
    return out


_OBS_VTEXT = {"markdown": ".md", "canvas": ".canvas", "bases": ".base", "pdf": ".pdf"}


def _obs_crumb_path(v):
    if v.get("title") is None: return None, None
    vt = obs_vt_md(v.get("viewType")); cr = v.get("crumbs")
    if not (isinstance(vt, str) and vt in _OBS_VTEXT and isinstance(cr, list) and all(isinstance(x, str) for x in cr) and isinstance(v.get("title"), str)): return dict(_UNJ), dict(_UNJ)
    segs = [re.sub(r"\s+", " ", x).strip() for x in cr] + [re.sub(r"\s+", " ", v["title"]).strip()]
    if any(not x for x in segs): return dict(_UNJ), dict(_UNJ)
    return vt, "/".join(segs) + _OBS_VTEXT[vt]


def obs_tree_fn(kind):
    def active(rows):
        r = _obs_rows(rows)
        if not r: return dict(_UNJ)
        sel = [p for p, f, s in r if s is True and not f]
        return sel[0] if len(sel) == 1 else dict(_UNJ)
    def f(v):
        if kind == "backlinks":
            if not (isinstance(v, list) and all(isinstance(x, dict) and "title" in x for x in v)): return v
            out = {"linked": [], "unlinked": []}
            for g in v:
                t = re.sub(r"\s+", " ", str(g.get("title") or "")).strip()
                k = "linked" if re.match(r"^Linked mentions\b", t) else ("unlinked" if re.match(r"^Unlinked mentions\b", t) else None)
                if k is None: return dict(_UNJ)
                fl = g.get("files")
                if fl is None: continue
                if not (isinstance(fl, list) and all(isinstance(x, str) for x in fl)): return dict(_UNJ)
                out[k] += [re.sub(r"\s+\d+$", "", re.sub(r"\s+", " ", x).strip()) for x in fl]
            return out
        if kind == "bookmarks":
            if v is None or v == []: return v
            if not (isinstance(v, list) and all(isinstance(x, dict) and ("name" in x or "title" in x) and "level" in x and ("type" in x or "file" in x) for x in v)): return v
            out, stack = [], []
            for x in v:
                L, nm = x.get("level"), re.sub(r"\s+", " ", str(x.get("name") if "name" in x else x.get("title") or "")).strip()
                ty = x.get("type") if "type" in x else ("file" if x.get("file") is True else None)
                if not isinstance(L, int) or isinstance(L, bool) or L < 1 or L - 1 > len(stack) or ty not in ("file", "folder", "group", "search", "heading"): return dict(_UNJ)
                stack = stack[:L - 1]
                if ty == "file":
                    pth = x.get("path")
                    if not isinstance(pth, str) or not pth.strip(): return dict(_UNJ)
                    lab = pth.strip()
                else: lab = nm
                out.append("/".join(stack + ["%s:%s" % (ty, lab)]))
                if ty == "group": stack.append(nm)
            return out
        if kind == "disp_props":
            if not (isinstance(v, dict) and "visible" in v and "has" in v): return v
            if v.get("has") is not True: return dict(_UNJ)
            return v.get("visible") if isinstance(v.get("visible"), bool) else dict(_UNJ)
        if kind == "outgoing":
            if not (isinstance(v, list) and all(isinstance(x, dict) and "title" in x for x in v)): return v
            out = {"links": [], "unlinked": []}
            for g in v:
                t = re.sub(r"\s+", " ", str(g.get("title") or "")).strip(); c = g.get("content")
                k = "links" if re.match(r"^Links\b", t) else ("unlinked" if re.match(r"^Unlinked mentions\b", t) else None)
                if k is None: return dict(_UNJ)
                if isinstance(c, list):
                    if not all(isinstance(x, str) for x in c): return dict(_UNJ)
                    items = [x.strip() for x in c if x.strip()]
                else:
                    items = [ln.strip() for ln in c.split("\n") if ln.strip()] if isinstance(c, str) else []
                if k == "unlinked" and items: return dict(_UNJ)
                out[k] += items
            return out
        if (kind == "page" and isinstance(v, dict) and "crumbs" in v and v.get("crumbs") == [] and isinstance(v.get("title"), str)
                and re.sub(r"\s+", " ", v["title"]).strip() == "New tab" and isinstance(v.get("viewType"), dict) and v["viewType"]
                and all(x is False for x in v["viewType"].values())):
            return "empty:"
        if (kind == "page" and isinstance(v, dict) and v.get("crumbs") == [] and obs_vt_md(v.get("viewType")) in ("graph", "localgraph")):
            return obs_vt_md(v["viewType"]) + ":"
        if kind in ("page", "activeFile") and isinstance(v, dict) and "crumbs" in v:
            vt, pth = _obs_crumb_path(v)
            if pth is None: return None
            if not isinstance(pth, str):
                if kind == "page" and isinstance(v.get("title"), str): return v["title"]
                return dict(_UNJ)
            return vt + ":" + pth if kind == "page" else pth
        if kind == "page":
            if not (isinstance(v, dict) and ("tree" in v or "viewType" in v or "title" in v)): return v
            if "title" in v and v.get("title") is None: return None
            vt = obs_vt_md(v.get("viewType")); a = active(v.get("tree")) if "tree" in v else None
            if isinstance(vt, str) and isinstance(a, str): return vt + ":" + a
            return v.get("title") if isinstance(v.get("title"), str) else dict(_UNJ)
        if kind == "activeFile":
            return active(v) if _obs_rows(v) is not None else v
        r = _obs_rows(v)
        if r is None: return v
        if r is False: return dict(_UNJ)
        if kind == "explorer": return [p for p, fo, s in r]
        if kind != "folders" and any(x.get("folder") is True and x.get("expanded") is not True for x in v): return dict(_UNJ)
        if kind == "files": return sorted(p for p, fo, s in r if not fo)
        return sorted(p[:-1] for p, fo, s in r if fo)
    return f


_MCPAGE = "*norm:mc_page*"
_MC_DLGPAGE = [(r"^New Transaction$", "new_tx"), (r"^Edit Transaction$", "edit_tx"), (r"^Settings$", "settings"), (r"^Money Calendar Pro$", "pro"),
               (r"^Feedback$", "feedback"), (r"^Amounts Store", "amounts_store"), (r"^Split", "split"),
               (r"^(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}$", "day_list")]


def mc_page(v):
    if not (isinstance(v, dict) and "navigation" in v): return v
    for w in reversed(v.get("windows") or []):
        t = (w.get("name") or w.get("title") or "") if isinstance(w, dict) else str(w)
        t = re.sub(r"\s+", " ", t).strip()
        for pat, nm in _MC_DLGPAGE:
            if re.search(pat, t): return nm
    nav = v.get("navigation") if isinstance(v.get("navigation"), list) else []
    st = [(x.get("state") if isinstance(x, dict) else None) for x in nav[:3]]
    on = [i for i, x in enumerate(st) if x is True]
    return ("calendar", "transactions", "reports")[on[0]] if len(st) == 3 and len(on) == 1 else dict(_UNJ)


_CBTABLE_RX = re.compile(r"^\*norm:cb_table:(rows|str|first)\*$")


def cb_table_fn(kind):
    def f(v):
        if not (isinstance(v, list) and all(isinstance(r, list) and all(isinstance(c, str) for c in r) for r in v)): return v
        rows = [[re.sub(r"\s+", " ", c.replace("\u00a0", " ")).strip() for c in r] for r in v]
        rows = [r for r in rows if r]
        if kind == "rows": return len(rows)
        if kind == "first": return rows[0] if rows else None
        s_ = " | ".join(":".join(r) for r in rows[:12])
        u = s_.encode("utf-16-le", "surrogatepass")
        return u[:1200].decode("utf-16-le", "ignore") if len(u) > 1200 else s_
    return f


_TABROWHEAD = "*norm:tab_row_head*"


def tab_row_head(v):
    if not (isinstance(v, str) and "\t" in v and "\n" not in v.strip()): return v
    ps = v.strip().split("\t")
    return ps[0].strip() + " " + "".join(x.strip() for x in ps[1:])


_BJHIST = "*norm:bj_history*"


def bj_history(v):
    if not (isinstance(v, dict) and isinstance(v.get("count"), int) and not isinstance(v.get("count"), bool)): return v
    n = v["count"]
    if n >= 1: return {"count": n, "empty": False, "message": None}
    m = v.get("message")
    return {"count": 0, "empty": True, "message": re.sub(r"\s+", " ", m).strip() if isinstance(m, str) and m.strip() else None}


_PRESSJOIN = "*norm:pressed_join*"


def pressed_join(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "selected" in x for x in v)): return v
    if any(not isinstance(x.get("selected"), bool) for x in v): return dict(_UNJ)
    on = [_u16cut(re.sub(r"\s+", " ", str(x.get("text") or "")).strip(), 40) for x in v if x["selected"]]
    return " · ".join(on[:12]) if on else None


_RK2LINES = "*norm:rk2_lines*"


def rk2_lines(v):
    if not isinstance(v, str): return v
    t = re.sub("[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", v.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").replace("\u202f", " "))
    return "\n".join(x for x in (re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")) if x)


def _obs_body_lines(src):
    ls = src.split("\n"); i = 0
    if ls and ls[0].strip() == "---":
        for j in range(1, len(ls)):
            if ls[j].strip() in ("---", "..."): i = j + 1; break
    out = []; fence = None
    for l in ls[i:]:
        m = re.match(r"^\s{0,3}(`{3,}|~{3,})", l)
        if m:
            if fence is None: fence = m.group(1)[0]
            elif m.group(1)[0] == fence: fence = None
            out.append(None); continue
        out.append(None if fence else l)
    return out
def _obs_md_headings(src):
    r = []
    for l in _obs_body_lines(src):
        if l is None: continue
        m = re.match(r"^\s{0,3}(#{1,6})[ \t]+(.*?)[ \t]*$", l)
        if m: r.append("%d %s" % (len(m.group(1)), re.sub(r"[ \t]+#+$", "", m.group(2)).strip()))
    return r
def _obs_md_links(src):
    r = []
    for l in _obs_body_lines(src):
        if l is None: continue
        l = re.sub(r"`[^`]*`", "", l)
        for m in re.finditer(r"(!?)\[\[([^\]\|]+?)(?:\|[^\]]*)?\]\]|(!?)\[[^\]]*\]\(([^)\s]+)\)", l):
            if m.group(1) or m.group(3): continue
            t = m.group(2) if m.group(2) is not None else m.group(4)
            if re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I): continue
            r.append(t.strip())
    return r

_OBSHEAD = "*norm:obs_headings*"
_OBSLINKS = "*norm:obs_links*"


_OBS_HRATIO = ((1, 1.618), (2, 1.462), (3, 1.318), (4, 1.188), (5, 1.076), (6, 1.0))


def _obs_px(x):
    m = re.fullmatch(r"\s*([\d.]+)\s*px\s*", x) if isinstance(x, str) else None
    return float(m.group(1)) if m else (float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None)


def obs_headings(v):
    if isinstance(v, dict) and isinstance(v.get("headings"), list) and "base_font_size" in v:
        b = _obs_px(v["base_font_size"])
        if not b: return dict(_UNJ)
        out = []
        for h in v["headings"]:
            fs = _obs_px(h.get("own_font_size")) if isinstance(h, dict) else None
            if fs is None or not isinstance(h.get("text"), str): out.append(dict(_UNJ)); continue
            lv, r = min(_OBS_HRATIO, key=lambda x: abs(fs / b - x[1]))
            out.append("%d %s" % (lv, re.sub(r"\s+", " ", h["text"]).strip()) if abs(fs / b - r) <= 0.05 else dict(_UNJ))
        return out
    if isinstance(v, str): return _obs_md_headings(v)
    if isinstance(v, list) and v and all(isinstance(x, dict) and "text" in x and "level" in x for x in v):
        if any(not isinstance(x.get("level"), int) or isinstance(x.get("level"), bool) for x in v): return dict(_UNJ)
        return ["%d %s" % (x["level"], re.sub(r"\s+", " ", str(x["text"])).strip()) for x in v]
    return v


def obs_links(v): return _obs_md_links(v) if isinstance(v, str) else v


_OBSSML = "*norm:obs_search_groups*"


def obs_search_groups(v):
    if not (isinstance(v, list) and v and all(isinstance(g, dict) and "title" in g and "lines" in g for g in v)): return v
    out = []
    for g in v:
        t, ls = g.get("title"), g.get("lines")
        if not isinstance(t, str) or not isinstance(ls, list): out.append(dict(_UNJ)); continue
        t = re.sub(r"\s+", " ", t).strip()
        m = re.fullmatch(r"(.*\S)\s+(\d+)", t)
        f, c = (m.group(1), m.group(2)) if m else (t, None)
        cl = g.get("collapsed")
        if not isinstance(cl, bool): cl = False if ls else dict(_UNJ)
        out.append({"file": f, "count": c, "collapsed": cl, "lines": ls})
    return out


_OBSPDH = "*norm:obs_pd_headings*"


def obs_pd_headings(v):
    if isinstance(v, list) and v and all(isinstance(x, dict) and "text" in x and "level" in x for x in v):
        if any(not isinstance(x.get("level"), int) or isinstance(x.get("level"), bool) or not 1 <= x["level"] <= 6 for x in v): return dict(_UNJ)
        return ["h%d %s" % (x["level"], re.sub(r"\s+", " ", str(x["text"])).strip()) for x in v]
    return v


_STROWH = "*norm:st_row_height*"
_ST_RH = {32: "default", 56: "double", 88: "triple", 128: "quadruple"}


_STCALOFF = "*norm:st_caloffset*"
_ST_MN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _st_caloffset_res(res):
    import time as _tm
    if not isinstance(res, dict) or not isinstance(res.get("t0"), (int, float)): return res
    out = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); v = sn.get("calOffset") if isinstance(sn, dict) else None
        if isinstance(v, list) and isinstance(p.get("t"), (int, float)):
            lt = _tm.localtime(res["t0"] + p["t"]); cur = lt.tm_year * 12 + lt.tm_mon - 1
            x = v[0].strip() if v and isinstance(v[0], str) else None; r = None
            if x:
                m = re.fullmatch(r"([A-Za-z]+) (\d{4})", x)
                if m and m.group(1) in _ST_MN: r = {"unit": "month", "offset": int(m.group(2)) * 12 + _ST_MN.index(m.group(1)) - cur}
                elif re.fullmatch(r"\d{4}", x): r = {"unit": "year", "offset": int(x) - lt.tm_year}
                elif re.fullmatch(r"\d{4}-\d{2}", x): y, mo = map(int, x.split("-")); r = {"unit": "month", "offset": y * 12 + mo - 1 - cur, "src": "timeline"}
            p = dict(p, snap=dict(sn, calOffset=r))
        out.append(p)
    return dict(res, per_step=out)


def st_row_height(v):
    if not (isinstance(v, list) and v and isinstance(v[0], list) and len(v[0]) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v[0])): return v
    h = int(round(v[0][3] - v[0][1]))
    return _ST_RH.get(h, "%dpx" % h)


_OMNIMSG = "*norm:omni_messages*"


def _omni_clean(t):
    t = re.sub(r"[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]", "", str(t)).replace("\u00a0", " ")
    return re.sub(r"[ \t\r\n]+", " ", t).strip()


def omni_messages(v):
    if isinstance(v, dict) and ("matrices" in v or "paragraphs" in v):
        parts = [(x, 300) for x in (v.get("matrices") or [])] + [(x, 240) for x in (v.get("paragraphs") or [])]
    elif isinstance(v, list) and all(isinstance(x, str) for x in v): parts = [(x, 300) for x in v]
    else: return v
    out = []
    for x, n in parts:
        if isinstance(x, list) and all(isinstance(y, str) for y in x): x = "\n".join(x)
        if not isinstance(x, str): return dict(_UNJ)
        t = _omni_clean(x)
        if n == 240 and len(t) < 3: continue
        if t and _OMNI_SKIP.search(t): continue
        if t and t not in out: out.append(_u16cut(t, n))
    return out


_OMNI_SKIP = re.compile(r"Prompt your custom tool|Turn any .* calculation into an interactive tool|© Omni Calculator", re.I)


_CALCERR = "*norm:calc_errstr*"


def calc_errstr(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    out = []
    for x in v:
        t = re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip()
        if t and not re.fullmatch(r"[\s$€£¥₹₩₽+−\-()\d.,%]+", t) and t not in out and len(out) < 10: out.append(_u16cut(t, 160))
    return " | ".join(out) if out else None


_STSUMSP = "*norm:st_summary_sp*"
_ST_AGG_RX = re.compile(r"^(Sum|Avg|Max|Min|Mdn)\s*(?=\S)")


def st_summary_sp(v):
    if isinstance(v, dict) and isinstance(v.get("values"), list) and isinstance(v.get("headers"), list) and set(v) <= {"values", "headers"}:
        num = lambda b: isinstance(b, list) and len(b) >= 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b[:3])
        if not all(isinstance(x, dict) and isinstance(x.get("text"), str) and num(x.get("box")) for x in v["values"] + v["headers"]): return dict(_UNJ)
        hs = [(re.sub(r"\s+", " ", h["text"]).strip(), h["box"][0], h["box"][2]) for h in v["headers"]]
        sm = {}
        for x in v["values"]:
            t = re.sub(r"\s+", " ", x["text"]).strip()
            if not t: continue
            hit = [h for h in hs if x["box"][0] <= (h[1] + h[2]) / 2 < x["box"][2]]
            if len(hit) > 1: return dict(_UNJ)
            if hit: sm[hit[0][0]] = (sm[hit[0][0]] + " " if hit[0][0] in sm else "") + t
        v = sm
    if not isinstance(v, dict): return v
    return {k: (_ST_AGG_RX.sub(r"\1 ", x) if isinstance(x, str) else x) for k, x in v.items() if not (isinstance(x, str) and not x.strip())}


_ENPLIST, _ENPSIDE = "*norm:enp_list*", "*norm:enp_sidebar*"


def enp_list(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    return [re.sub(r"\s+", " ", (x.strip().split("\n") or [""])[0]).strip() for x in v]


def enp_sidebar(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    return [re.sub(r"\s+\d+$", "", re.sub(r"\s+", " ", x).strip()) for x in v]


_ANYDONE = "*norm:any_done*"


def any_done(v):
    if not isinstance(v, str): return v
    return True if "Completed" in v else (False if "Mark as complete" in v else None)


_CBPR_RX = re.compile(r"^\*norm:cb_page_result:(short|full|count)\*$")


def cb_page_result_fn(kind):
    def item(x, n_text, n_attr):
        if isinstance(x, str): return _u16cut(re.sub(r"\s+", " ", x).strip(), n_text)
        if isinstance(x, dict) and isinstance(x.get("attr"), str): return _u16cut(x["attr"], n_attr)
        if isinstance(x, dict) and isinstance(x.get("color"), str):
            c = x["color"].strip(); m = re.fullmatch(r"#([0-9a-fA-F]{6})", c)
            if m: r_, g_, b_, a_ = int(m.group(1)[0:2], 16), int(m.group(1)[2:4], 16), int(m.group(1)[4:6], 16), "1"
            else:
                m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)", c)
                if not m: return None
                r_, g_, b_, a_ = int(m.group(1)), int(m.group(2)), int(m.group(3)), (m.group(4) or "1")
                a_ = ("%g" % float(a_))
            return _u16cut("rgba(%d,%d,%d,%s)" % (r_, g_, b_, a_), n_attr)
        return None
    def f(v):
        if isinstance(v, dict) and isinstance(v.get("entries"), list): ents = v["entries"]
        elif isinstance(v, list) and all(isinstance(x, (str, dict)) for x in v): ents = [v]
        else: return v
        if not all(isinstance(e, list) for e in ents) or not ents: return v
        if kind == "count": return sum(len(e) for e in ents)
        lim, nt, na = (8, 120, 60) if kind == "short" else (40, 2000, 2000)
        parts = []
        for e in ents:
            its = [item(x, nt, na) for x in e[:lim]]
            if any(x is None for x in its): return dict(_UNJ)
            parts.append(" | ".join(its))
        out = " || ".join(parts) if len(parts) > 1 else parts[0]
        return _u16cut(out, 4000) if kind == "full" else out
    return f


_ASGROUPS = "*norm:asana_groups*"


def asana_groups(v):
    if isinstance(v, dict) and isinstance(v.get("heads"), list) and isinstance(v.get("columns"), list):
        hs, cs = v["heads"], v["columns"]
        if len(hs) != len(cs) or not all(isinstance(h, str) for h in hs) or not all(isinstance(c, list) for c in cs): return dict(_UNJ)
        v = [{"name": re.sub(r"\s+", " ", h).strip(), "tasks": c} for h, c in zip(hs, cs)]
    if not (isinstance(v, list) and all(isinstance(g, dict) and "tasks" in g for g in v)): return v
    out = []
    for g in v:
        h = {k: x for k, x in g.items() if k not in ("expanded", "tasks")}
        if "expanded" in g:
            if g["expanded"] is False: h["collapsed"] = True
            elif g["expanded"] is not True: return dict(_UNJ)
        ts = []
        for t in g.get("tasks") or []:
            if not isinstance(t, dict): return v
            t = dict(t); d = t.get("due")
            if isinstance(d, list):
                if len(d) > 1 or not all(isinstance(x, str) for x in d): return dict(_UNJ)
                t["due"] = re.sub(r"\s+", " ", d[0]).strip() if d else None
            ts.append(t)
        h["tasks"] = ts; out.append(h)
    return out


_CALCBIG = "*norm:calc_big*"


def calc_big(v):
    if isinstance(v, dict) and ("big" in v or "h2" in v): groups = [(v.get("big") or [], False), (v.get("h2") or [], True)]
    elif isinstance(v, list): groups = [(v, False)]
    else: return v
    out = []
    for lst, h2 in groups:
        if not (isinstance(lst, list) and all(isinstance(x, str) for x in lst)): return v
        for x in lst:
            t = re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip()
            if not t or len(t) >= 240 or (not h2 and not re.search(r"[\w\d]", t)) or t in out or len(out) >= 12: continue
            if h2 and re.fullmatch(r"results?", t, re.I): continue
            out.append(t)
    return out


_ANYGROUPS = "*norm:any_groups*"


def _any_T(x):
    if not isinstance(x, str): return x
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", x)).strip()


def any_groups(v):
    if isinstance(v, list): v = {"groups": v}
    if not (isinstance(v, dict) and isinstance(v.get("groups"), list)): return v
    def rows_of(rs):
        if not isinstance(rs, list): return None
        out = []
        for r in rs:
            if not isinstance(r, dict): return None
            out.append({"t": _any_T(r.get("t")), "done": r.get("done"), "sel": r.get("sel"), "ind": [y for y in (_any_T(x) for x in (r.get("ind") or [])) if y]})
        return out
    groups = []
    for g in v["groups"]:
        if not isinstance(g, dict): return dict(_UNJ)
        hd = g.get("head")
        if isinstance(hd, list) and hd and any(x is None for x in hd) and all(x is None or isinstance(x, str) for x in hd):
            rs = rows_of(g.get("rows") or [])
            if rs is None or ("expanded" in g and g["expanded"] is not True and g["expanded"] is not None): return dict(_UNJ)
            groups.append({"h": dict(_UNJ), "n": dict(_UNJ), "rows": rs}); continue
        if isinstance(hd, str): hl = [x for x in _any_T(hd).split("\n") if x]
        elif isinstance(hd, list) and all(isinstance(x, str) for x in hd): hl = [y for x in hd for y in _any_T(x).split("\n") if y]
        elif hd is None: hl = []
        else: return dict(_UNJ)
        rs = rows_of(g.get("rows") or [])
        if rs is None: return dict(_UNJ)
        if "expanded" in g:
            ex = g["expanded"]
            if ex is False:
                if rs: return dict(_UNJ)
                continue
            if ex is not True and ex is not None: return dict(_UNJ)
            if ex is None and hl and not rs: return dict(_UNJ)
        if not hl and not rs: continue
        groups.append({"h": hl[0] if hl else None, "n": " ".join(hl[1:]) if len(hl) > 1 else None, "rows": rs})
    lo = rows_of(v.get("loose") or [])
    if lo is None: return dict(_UNJ)
    if lo: groups.append({"h": None, "n": None, "rows": lo})
    return groups


_DYNBOX = "*norm:dyn_boxes*"


def dyn_boxes(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if isinstance(x, dict) and "own_text_decoration_line" in x: x = _dyn_struck(x)
        if isinstance(x, dict) and x.get("__state__"): out.append(x); continue
        if isinstance(x, dict):
            if x.get("error"): out.append(dict(_UNJ)); continue
            x = x.get("checked")
        if x is None: out.append("none")
        elif isinstance(x, bool): out.append("checked" if x else "unchecked")
        else: return dict(_UNJ)
    return out


_ATPAGE = "*norm:at_page*"


_ATFIELDS = "*norm:at_fields*"


def at_fields(v):
    if not (isinstance(v, list) and all(isinstance(p, list) and len(p) == 2 and isinstance(p[1], dict) and "text" in p[1] and "checked" in p[1] for p in v)): return v
    out = []
    for lab, c in v:
        ck = c["checked"]
        if isinstance(ck, bool): val = "✓" if ck else ""
        elif ck is None:
            val = c["text"]
            if isinstance(val, str) and "\n" in val: val = re.sub(r"[ \t]*\n\s*", " ", val).strip()
        else: return dict(_UNJ)
        out.append([re.sub(r"\s+", " ", lab).strip() if isinstance(lab, str) else lab, val])
    return out


_ATROWCELLS = "*norm:at_rowcells*"


def at_rowcells(v):
    def cell(c):
        if not (isinstance(c, dict) and "text" in c and "checked" in c): return c
        if isinstance(c["checked"], bool): return "✓" if c["checked"] else ""
        return c["text"] if c["checked"] is None else dict(_UNJ)
    def row(r): return {re.sub(r"\s+", " ", k).strip(): cell(x) for k, x in r.items()} if isinstance(r, dict) else r
    return [row(r) for r in v] if isinstance(v, list) else v


_ATHOME, _ATROWS = "*norm:at_hometext*", "*norm:at_rows*"
_AT_RELTIME = re.compile(r"^(Opened|Edited|Last opened)\b.*(ago|just now|yesterday)$", re.I)


def at_hometext(v):
    if not (isinstance(v, list) and all(isinstance(x, str) or x is None for x in v)): return v
    return [x for x in v if not (isinstance(x, str) and _AT_RELTIME.search(x))]


def at_rows(v):
    def cell(c):
        if not (isinstance(c, dict) and "text" in c and "checked" in c): return c
        if isinstance(c["checked"], bool): return "✓" if c["checked"] else ""
        return c["text"] if c["checked"] is None else dict(_UNJ)
    return [[cell(c) for c in r] if isinstance(r, list) else r for r in v] if isinstance(v, list) else v


def at_page(v):
    ks = ("chooseDateFields", "customizeCards", "customizeRows", "hideFields", "recordCount", "shareForm", "stackedBy")
    if not (isinstance(v, dict) and "home" in v and all(k in v for k in ks)): return v
    if any(not isinstance(v.get(k), bool) for k in ks + ("home",)): return dict(_UNJ)
    if v["home"]: return "home"
    tab = re.sub(r"\s+", " ", v.get("tab") or "").strip() if isinstance(v.get("tab"), str) else None
    if tab in ("Automations", "Interfaces", "Forms"): return "base_other"
    if tab != "Data": return dict(_UNJ)
    on = {k for k in ("chooseDateFields", "customizeCards", "customizeRows", "shareForm", "stackedBy") if v[k]}
    if on == {"stackedBy", "customizeCards"}: return "kanban"
    if on == {"customizeCards"}: return "gallery"
    if on == {"chooseDateFields"}: return "calendar"
    if on == {"shareForm"}: return "form"
    if on == {"customizeRows"}: return "list"
    if not on and (v["hideFields"] or v["recordCount"]): return "main"
    return dict(_UNJ)


_ENPPAGE, _ENPFAV, _DYNCOL, _DYNCOLOR, _B24CHK, _TRPAGE, _TRVIEW, _TRPANELS = ("*norm:enp_page*", "*norm:enp_fav*", "*norm:dyn_col*",
    "*norm:dyn_color*", "*norm:b24_checked*", "*norm:trello_page*", "*norm:trello_view*", "*norm:trello_panels*")
_DYN_CN = {(249, 208, 196): "red", (254, 216, 177): "orange", (254, 242, 192): "yellow", (200, 227, 192): "green", (197, 222, 245): "blue", (212, 197, 249): "purple"}
_TR_PANEL_TXT = {"inbox": "inbox", "planner": "planner", "board": "board", "switch boards": "board-switcher"}


def enp_page(v):
    if not (isinstance(v, dict) and all(k in v for k in ("lock", "settings", "editor", "addItem"))): return v
    for k, nm in (("lock", "Lock"), ("settings", "Settings"), ("generator", "Password Generator"), ("editor", "Editor"), ("addItem", "Add Item")):
        if k not in v: continue
        if v[k] is True: return nm
        if v[k] is not False: return dict(_UNJ)
    et = v.get("emptyText")
    if isinstance(et, str):
        nm = _ENP_EMPTY_VIEW.get(re.sub(r"\s+", " ", et).strip())
        if nm: return nm
    vw = v.get("view")
    if not isinstance(vw, str): return dict(_UNJ)
    return re.sub(r"\s+\d+$", "", re.sub(r"\s+", " ", vw).strip()) or dict(_UNJ)


_ENP_EMPTY_VIEW = {"You are using unique passwords on all your accounts": "Identical"}


_ENPVIEW = "*norm:enp_view*"


def enp_view(v):
    if not (isinstance(v, dict) and all(k in v for k in ("lock", "settings", "editor", "addItem"))): return v
    if v["lock"] is True: return None
    if v["lock"] is not False: return dict(_UNJ)
    et = v.get("emptyText")
    if isinstance(et, str):
        nm = _ENP_EMPTY_VIEW.get(re.sub(r"\s+", " ", et).strip())
        if nm: return nm
    vw = v.get("view")
    if not isinstance(vw, str): return dict(_UNJ)
    return re.sub(r"\s+\d+$", "", re.sub(r"\s+", " ", vw).strip()) or dict(_UNJ)


_ENPDETAIL = "*norm:enp_detail*"


def enp_detail(v): return {k: (re.sub(r"^\.\s", "", x) if isinstance(x, str) else x) for k, x in v.items()} if isinstance(v, dict) else v


_ENPFOF = "*norm:enp_fieldsof*"


def enp_fieldsof(v): return {t: enp_detail(x) for t, x in v.items()} if isinstance(v, dict) else v


_ENPTOTP = "*norm:enp_totp*"


def _enp_totp_code(secret, counter):
    import base64, hmac, hashlib, struct
    sc = re.sub(r"\s", "", secret).upper()
    key = base64.b32decode(sc + "=" * (-len(sc) % 8))
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest(); o = h[-1] & 0x0F
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def _enp_totp_res(res, steps):
    if not isinstance(res, dict) or not isinstance(res.get("t0"), (int, float)): return res
    secrets, cur = {}, None
    for st in steps or []:
        a = st.get("args") or {}
        if st.get("op") in ("edit", "select") and a.get("title"): cur = a["title"]
        if st.get("op") in ("set_field", "add_field") and (a.get("label") or a.get("name")) == "One-time code" \
                and cur and isinstance(a.get("value"), str) and a["value"].strip(): secrets[cur] = a["value"]
    if not secrets: return res
    def canon(v, now):
        if not isinstance(v, str): return v
        x = re.sub(r"^\.\s", "", v)
        if not re.fullmatch(r"\d{3}\s?\d{3}", x): return v
        for title, sec in secrets.items():
            for w in range(-2, 3):
                try:
                    if _enp_totp_code(sec, now // 30 + w) == x.replace(" ", ""): return "totp:" + title
                except Exception: pass
        return v
    out = []
    for p in res.get("per_step") or []:
        sn = p.get("snap")
        if isinstance(sn, dict) and isinstance(p.get("t"), (int, float)):
            now = int(res["t0"] + p["t"]); sn = dict(sn)
            if "clipboard" in sn: sn["clipboard"] = canon(sn["clipboard"], now)
            if isinstance(sn.get("detail"), dict) and "One-time code" in sn["detail"]: sn["detail"] = dict(sn["detail"], **{"One-time code": canon(sn["detail"]["One-time code"], now)})
            p = dict(p, snap=sn)
        out.append(p)
    return dict(res, per_step=out)


_ACCTRED = "*norm:acct_redact*"
_ACCT_RX1 = re.compile(r"[A-Za-z0-9_.+%-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.I)
_ACCT_RX2 = re.compile(r"(?i)\b(?:test\s*user[_ ]?|our_test_)\d+\b")


def _acct_red(v):
    if isinstance(v, str): return _ACCT_RX2.sub("<ACCOUNT>", _ACCT_RX1.sub("<ACCOUNT>", v))
    if isinstance(v, list): return [_acct_red(x) for x in v]
    if isinstance(v, dict): return {k: (x if str(k).startswith("_") else _acct_red(x)) for k, x in v.items()}
    return v


_TCUSER = "*norm:tc_user*"
_TCU_RX1 = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.A)
_TCU_RX2 = re.compile(r"\bour_test_\d{3}\b", re.A)


def _tcu_red(v):
    if isinstance(v, str): return _TCU_RX2.sub("<user>", _TCU_RX1.sub("<user>", v))
    if isinstance(v, list): return [_tcu_red(x) for x in v]
    if isinstance(v, dict): return {k: (x if str(k).startswith("_") else _tcu_red(x)) for k, x in v.items()}
    return v


def _tcu_res(res):
    if not isinstance(res, dict): return res
    f = lambda sn: _tcu_red(sn) if isinstance(sn, dict) else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_ACCTRED_IGP = "*norm:acct_redact:igp*"
_ACCT_RX2_IGP = re.compile(r"(?i)\b(?:test\s*user[_ ]?|our_test_|ourtest)\d+\b")


def _acct_red_igp(v):
    if isinstance(v, str): return _ACCT_RX2_IGP.sub("<ACCOUNT>", _ACCT_RX1.sub("<ACCOUNT>", v))
    if isinstance(v, list): return [_acct_red_igp(x) for x in v]
    if isinstance(v, dict): return {k: (x if str(k).startswith("_") else _acct_red_igp(x)) for k, x in v.items()}
    return v


def _acct_res(res, igp=False):
    if not isinstance(res, dict): return res
    fn = _acct_red_igp if igp else _acct_red
    f = lambda sn: fn(sn) if isinstance(sn, dict) else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_FKLAYOUT = "*norm:fork_layout*"


def fork_layout(v):
    if not (isinstance(v, dict) and "list" in v and "details" in v): return v
    lv, dt = v["list"], v["details"]
    if lv is None or dt is None: return None
    ok = lambda b: isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)
    if not (ok(lv) and ok(dt)): return dict(_UNJ)
    return "horizontal" if dt[1] >= lv[3] - 10 else "vertical"


_OBSSLIDES = "*norm:obs_slides_part*"

_OBSVEXP = "*norm:obs_vexp*"
_IGTITLEDROP = "*norm:ig_title_drop*"
_TTSIDETAGS = "*norm:tt_sidebar_tags*"


def tt_sidebar_tags(v):
    if not (isinstance(v, dict) and isinstance(v.get("rows"), list) and isinstance(v.get("headers"), list)): return v
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    if not all(isinstance(r, dict) and isinstance(r.get("name"), str) and num(r.get("top")) for r in v["rows"]): return dict(_UNJ)
    if not all(isinstance(h, dict) and isinstance(h.get("text"), str) and num(h.get("top")) for h in v["headers"]): return dict(_UNJ)
    if any("collapsed" in h and not isinstance(h["collapsed"], bool) for h in v["headers"]): return dict(_UNJ)
    comp = v.get("sidebar_complete")
    if comp is not None and not isinstance(comp, bool): return dict(_UNJ)
    istags = lambda h: re.sub(r"\s+", " ", h["text"]).strip().lower() == "tags"
    hs = sorted(v["headers"], key=lambda h: h["top"])
    tix = [i for i, h in enumerate(hs) if istags(h)]
    if len(tix) > 1: return dict(_UNJ)
    if not tix: return [] if comp is True else dict(_UNJ)
    th = hs[tix[0]]
    if th.get("collapsed") is True: return dict(_UNJ)
    nxt = hs[tix[0] + 1]["top"] if tix[0] + 1 < len(hs) else None
    if nxt is None and comp is not True: return dict(_UNJ)
    out = [re.sub(r"\s+", " ", r["name"]).strip() for r in sorted(v["rows"], key=lambda r: r["top"])
           if r["top"] > th["top"] and (nxt is None or r["top"] < nxt)]
    if not out and th.get("collapsed") is not False: return dict(_UNJ)
    return out
_TTTIMEEDITS = "*norm:tt_time_edits*"


def tt_time_edits(v):
    if not (isinstance(v, dict) and "edits" in v): return v
    E = v.get("edits")
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    if not (isinstance(E, list) and len(E) == 3): return dict(_UNJ)
    for e in E:
        if not (isinstance(e, dict) and isinstance(e.get("text"), str) and isinstance(e.get("box"), list) and len(e["box"]) == 4 and all(num(x) for x in e["box"])):
            return dict(_UNJ)
        if not (e["box"][2] > e["box"][0] and e["box"][3] > e["box"][1]): return dict(_UNJ)
    for a in E:
        for b in E:
            if a is not b and not (a["box"][1] < b["box"][3] and b["box"][1] < a["box"][3]): return dict(_UNJ)
    if len({e["box"][0] for e in E}) != 3: return dict(_UNJ)
    h, m, ap = sorted(E, key=lambda e: e["box"][0])
    return "%s:%s %s" % (h["text"], m["text"], ap["text"])
_ISOUSDATE = "*norm:iso_us_date*"


def iso_us_date(v):
    if isinstance(v, str):
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
        if m: return "%s/%s/%s" % (m.group(2), m.group(3), m.group(1))
    return v
_DVGRIDICON = "*norm:dv_grid_icons*"


def dv_grid_icons(v):
    def cell(c):
        if not isinstance(c, dict) or ("icon" not in c and "icon_sig" not in c): return c
        t = c.get("text")
        if isinstance(t, str) and t.strip(): return re.sub(r"\s+", " ", t).strip()
        sg = c.get("icon_sig")
        if isinstance(sg, dict):
            if isinstance(sg.get("hash"), str) and re.fullmatch(r"[0-9a-z]+", sg["hash"]) and isinstance(sg.get("color"), str):
                col = re.sub(r"\s+", "", sg["color"])
                return "[icon:%s%s]" % (sg["hash"], (" " + col) if col else "")
            return dict(_UNJ)
        ic = c.get("icon")
        if ic == "check": return "\u2713"
        if ic == "cross": return "\u2717"
        if ic is None: return ""
        return dict(_UNJ)
    if not isinstance(v, list): return v
    out = []
    for g in v:
        if isinstance(g, dict) and isinstance(g.get("table"), list):
            out.append(dict(g, table=[[cell(c) for c in r] if isinstance(r, list) else r for r in g["table"]]))
        else: out.append(g)
    return out
_OBSCANVAS = "*norm:obs_canvas*"


def obs_canvas(v):
    if not (isinstance(v, dict) and isinstance(v.get("cards"), list)): return v
    nodes = []
    for c in v["cards"]:
        if not (isinstance(c, dict) and c.get("kind") in ("text", "group") and isinstance(c.get("text"), str)): return dict(_UNJ)
        nodes.append(c["kind"] + ":" + c["text"].strip())
    out = {"nodes": sorted(nodes)}
    e = v.get("edges")
    if isinstance(e, int) and not isinstance(e, bool): out["edges"] = e
    return out
_IG_DROP_TITLES = {"Class Schedule"}


_IG_TITLE_PAGES = ("/teacher/class/schedule", "classschedule")


def _ig_title_drop_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not (isinstance(sn, dict) and isinstance(sn.get("page"), str) and (sn["page"] == "classschedule" or "/teacher/class/schedule" in sn["page"])): return sn
        g = sn.get("grids")
        return dict(sn, grids=ig_title_drop(g)) if isinstance(g, list) else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def ig_title_drop(v):
    if not isinstance(v, list): return v
    def is_title(tb):
        return (isinstance(tb, list) and len(tb) == 1 and isinstance(tb[0], list)
                and [x for x in tb[0] if x != ""] and len([x for x in tb[0] if x != ""]) == 1
                and isinstance([x for x in tb[0] if x != ""][0], str)
                and re.sub(r"\s+", " ", [x for x in tb[0] if x != ""][0]).strip() in _IG_DROP_TITLES)
    return [tb for tb in v if not is_title(tb)]


def obs_vexp(v):
    from urllib.parse import quote
    if not (isinstance(v, dict) and isinstance(v.get("rows"), list)): return v
    out = {}
    for r in v["rows"]:
        if not isinstance(r, dict): return dict(_UNJ)
        ch, fo, pv = r.get("chain"), r.get("folder"), r.get("parentVisible")
        if not (isinstance(ch, list) and ch and all(isinstance(x, str) and x.strip() for x in ch) and isinstance(fo, bool)): return dict(_UNJ)
        ch = [re.sub(r"\s+", " ", x).strip() for x in ch]
        leaf = ch[-1]
        if not fo:
            m = re.match(r"^(.*\S)\s+([A-Z]+)$", leaf)
            leaf = m.group(1) + "." + _OBS_EXTTAG[m.group(2)] if m and m.group(2) in _OBS_EXTTAG else leaf + ".md"
        path = "/".join(ch[:-1] + [leaf])
        if len(ch) == 1: pp = "/"
        elif isinstance(pv, bool): pp = "/".join(ch[:-1]) if pv else None
        else: return dict(_UNJ)
        out[quote(path, safe="-_.!~*'()")] = {"visible": True, "parentPath": pp}
    return out


def obs_slides_part(v):
    if not (isinstance(v, dict) and "current" in v): return v
    return dict(v, **{k: dict(_UNJ) for k in ("count", "index") if k not in v})


_EVNPAGE = "*norm:evn_page*"
_EVN_BASE = {"": "home", "notes": "notes", "tasks": "tasks", "files": "files", "calendar": "calendar", "templates": "templates", "notebooks": "notebooks",
             "notebook": "notebook", "tag": "tag", "tags": "tag", "shared": "shared", "spaces": "spaces", "space": "space", "trash": "trash",
             "search": "search", "shortcuts": "shortcuts"}


_EVNBLOCKS = "*norm:evn_blocks*"


def evn_blocks(v):
    if not (isinstance(v, list) and all(isinstance(b, dict) and "kind" in b for b in v)): return v
    IT = lambda t: re.sub(r"\s+", " ", t).strip() if isinstance(t, str) else None
    out = []
    for b in v:
        k = b.get("kind")
        if k == "row" and isinstance(b.get("cells"), list): out.append(["tr", " | ".join(IT(c) or "" for c in b["cells"])]); continue
        t = IT(b.get("text"))
        od = b.get("ordered")
        if isinstance(od, str):
            b = dict(b, ordered={"list_item_ordered": True, "list_item_unordered": False}.get(od.strip().lower(), od))
        lv = b.get("level")
        if isinstance(lv, str):
            m = re.fullmatch(r"\s*(?:heading|h)\s*([1-6])\s*", lv, re.I); lv = int(m.group(1)) if m else lv
        if k == "heading" and isinstance(lv, int) and not isinstance(lv, bool) and 1 <= lv <= 6: out.append(["h%d" % lv, t])
        elif k == "listitem" and isinstance(b.get("ordered"), bool): out.append(["ol" if b["ordered"] else "ul", t])
        elif k == "todo": out.append(["todo", t])
        elif k == "paragraph": out.append(["p", t])
        elif k == "toc": out.append(["p", t])
        elif k == "toggle": out.append(["en-toggle", t])
        elif k == "other" and isinstance(b.get("tag"), str) and b["tag"].strip(): out.append([b["tag"].strip().lower(), t])
        else: out.append(dict(_UNJ))
    return out


_DRVPAGE = "*norm:drv_page*"


def drv_page(v):
    if not (isinstance(v, dict) and all(k in v for k in ("url", "modal", "menu"))): return v
    if not isinstance(v["url"], str) or not isinstance(v["modal"], bool) or not isinstance(v["menu"], bool): return dict(_UNJ)
    u = v["url"].strip()
    p = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]*", "", u, flags=re.I) if re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I) else (u if u.startswith("/") else "/" + u.split("/", 1)[1] if "/" in u else "/")
    p = p.split("#")[0].split("?")[0] or "/"
    m = None
    if re.match(r"^/history", p): pg = "history"
    elif re.match(r"^/reports/([A-Za-z]+)", p): pg = "reports/" + re.match(r"^/reports/([A-Za-z]+)", p).group(1)
    elif re.match(r"^/(refueling|expense|income|service|route|reading|checklist|reminders?)/(create|edit)", p):
        m = re.match(r"^/(refueling|expense|income|service|route|reading|checklist|reminders?)/(create|edit)", p); pg = re.sub(r"s$", "", m.group(1)) + "/" + m.group(2)
    elif re.match(r"^/vehicles/?$", p): pg = "vehicles"
    elif re.match(r"^/vehicle/(create|edit)", p): pg = "vehicle/" + re.match(r"^/vehicle/(create|edit)", p).group(1)
    elif re.match(r"^/users", p): pg = "users"
    elif re.match(r"^/settings/([A-Za-z]+)", p): pg = "settings/" + re.match(r"^/settings/([A-Za-z]+)", p).group(1)
    else: pg = "site:" + re.sub(r"/\d+", "/<id>", p)
    return pg + ("@modal" if v["modal"] else ("@menu" if v["menu"] else ""))


def evn_page(v):
    ks = ("url", "tags", "settings", "editor")
    if not (isinstance(v, dict) and all(k in v for k in ks)): return v
    if not isinstance(v["url"], str) or any(not isinstance(v[k], bool) for k in ks[1:]) or ("spaces" in v and not isinstance(v["spaces"], bool)): return dict(_UNJ)
    h = v["url"].split("#", 1)[1] if "#" in v["url"] else ""
    h = re.sub(r"^/", "", h).split("?")[0]
    base = _EVN_BASE.get(h.split("/")[0])
    ov = "settings" if v["settings"] else ("tags" if v["tags"] else ("spaces" if v.get("spaces") else None))
    return (ov or base or "other") + ("@opened" if v["editor"] and not ov else "")


def enp_fav(v):
    if v is None: return None
    return v.strip() == "Remove Favorite" if isinstance(v, str) else v


_DYNTREE = "*norm:dyn_tree*"


def _dyn_T(x): return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", x)).strip() if isinstance(x, str) else x


def _dyn_px(h):
    m = re.fullmatch(r"\s*([\d.]+)\s*px\s*", h.get("own_font_size")) if isinstance(h, dict) and isinstance(h.get("own_font_size"), str) else None
    return float(m.group(1)) if m else None


def _dyn_struck(x):
    if isinstance(x, dict) and "own_text_decoration_line" in x:
        t = x["own_text_decoration_line"]
        return ("line-through" in t) if isinstance(t, str) else dict(_UNJ)
    return x


_DYNBM = "*norm:dyn_bm_lines*"


def dyn_bm_lines(v):
    if not isinstance(v, str): return v
    out = []
    for x in (y.strip() for y in v.split("\n")):
        if x and x not in out: out.append(x)
    return out[:40]


_DYNRES = "*norm:dyn_results*"


def dyn_results(v):
    if not (isinstance(v, list) and all(isinstance(g, dict) and "rows" in g for g in v)): return v
    if not all(isinstance(g["rows"], list) and all(isinstance(r, dict) for r in g["rows"]) for g in v): return dict(_UNJ)
    allr = [r for g in v for r in g["rows"]]
    if not any(isinstance(r.get("h"), dict) or isinstance(r.get("done"), dict) for r in allr): return v
    szs = [_dyn_px(r.get("h")) for r in allr if isinstance(r.get("h"), dict)]
    base = min([x for x in szs if x and x > 0], default=None)
    out = []
    for g in v:
        rows = []
        for r in g["rows"]:
            if not (isinstance(r.get("t"), str) and isinstance(r.get("d"), int) and not isinstance(r.get("d"), bool) and isinstance(r.get("hit"), bool)): return dict(_UNJ)
            h = r.get("h")
            if isinstance(h, dict):
                fs = _dyn_px(h)
                if fs is None or base is None: h = dict(_UNJ)
                else:
                    st = int(__import__("math").floor((fs - base) / 2 + 0.5))
                    h = (4 - st) if 1 <= st <= 3 else None
            rows.append({"t": _dyn_T(r["t"]), "d": r["d"], "cb": _dyn_struck(r.get("cb")), "done": _dyn_struck(r.get("done")), "h": h, "hit": r["hit"]})
        out.append({"doc": _dyn_T(g.get("doc")) if isinstance(g.get("doc"), str) else g.get("doc"), "rows": rows})
    return out


_DYNFILES = "*norm:dyn_files*"


def dyn_files(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "id" in x and "box" in x for x in v)): return v
    if not all(x["id"] in ("DYN-0001", "DYN-0142") and isinstance(x.get("t"), str) and isinstance(x["box"], list) and len(x["box"]) == 4
               and all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in x["box"]) for x in v): return dict(_UNJ)
    ls = sorted(set(float(x["box"][0]) for x in v)); m0 = ls[0]
    steps = [b - a for a, b in zip(ls, ls[1:]) if b - a > 0.5]
    step = min(steps) if steps else None
    out = []
    for x in v:
        dl = float(x["box"][0]) - m0
        if dl < 0.5: d = 0
        else:
            q = dl / step if step else None
            if q is None or abs(q - round(q)) > 0.15: return dict(_UNJ)
            d = int(round(q))
        w = x.get("weight")
        op = (int(w.strip()) >= 600) if isinstance(w, str) and re.fullmatch(r"\s*\d+\s*", w) else dict(_UNJ)
        r = {"t": _dyn_T(x["t"]), "k": "folder" if x["id"] == "DYN-0142" else "doc", "d": d, "open": op}
        if r["k"] == "folder":
            c = x.get("collapsed")
            r["col"] = c if isinstance(c, bool) else dict(_UNJ)
        out.append(r)
    return out


def dyn_tree(v):
    if not (isinstance(v, list) and v and all(isinstance(r, dict) for r in v)): return v
    szs = [_dyn_px(r.get("h")) for r in v if isinstance(r.get("h"), dict)]
    base = min([x for x in szs if x and x > 0], default=None)
    out = []
    for r in v:
        r = dict(r)
        if isinstance(r.get("t"), str): r["t"] = _dyn_T(r["t"])
        for k in ("done", "cb"):
            if k in r: r[k] = _dyn_struck(r[k])
        if isinstance(r.get("note"), str): r["note"] = _dyn_T(r["note"]) or None
        for k in ("tags", "dates"):
            if isinstance(r.get(k), list): r[k] = [_dyn_T(x) for x in r[k]]
        if isinstance(r.get("h"), dict):
            fs = _dyn_px(r["h"])
            if fs is None or base is None: r["h"] = dict(_UNJ)
            else:
                st = int(__import__("math").floor((fs - base) / 2 + 0.5))
                r["h"] = (4 - st) if 1 <= st <= 3 else None
        out.append(r)
    if True:
        for i, r in enumerate(out):
            if "kids" in r:
                if r["kids"] is False: r.pop("col", None)
                continue
            colv = r.get("col")
            if "col" in r and not isinstance(colv, bool): continue
            dd = [x.get("d") for x in (r, out[i + 1] if i + 1 < len(out) else {})]
            if not all(isinstance(x, int) and not isinstance(x, bool) for x in dd[:1]): continue
            r["kids"] = bool(colv) or (isinstance(dd[1], int) and not isinstance(dd[1], bool) and dd[1] > dd[0])
            if not r["kids"]: r.pop("col", None)
    return out


_ASPROJ = "*norm:as_projects*"


def as_projects(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and ("row" in x or "project" in x) for x in v)): return v
    ws = lambda x: re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x
    out = []
    for x in v:
        sec = ws(x.get("section")) or None
        if sec is not None and not isinstance(sec, str): return dict(_UNJ)
        if "project" in x: pn = ws(x["project"])
        else:
            row = ws(x["row"])
            if not isinstance(row, str): return dict(_UNJ)
            if sec is None: pn = row
            elif row.endswith(" " + sec): pn = row[:-len(sec) - 1].strip()
            else: return dict(_UNJ)
        if not pn: continue
        if not isinstance(pn, str): return dict(_UNJ)
        out.append({"project": pn, "section": sec})
    return out


_CKVTREE = "*norm:ckv_tree*"


def _ckv_T(x): return re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x


_CKV_PRI_FG = {"#d02a00": 1, "#0041e3": 2, "#1f58e6": 2, "#009c49": 3}
_CKV_PRI_BG4, _CKV_PRI_BG0, _CKV_PRI_FG0 = "#ffc8ba", ("#ffffff",), "#222222"


def _ckv_hex(c):
    if not isinstance(c, str): return None
    t = re.sub(r"\s+", "", c).lower()
    m = re.fullmatch(r"#([0-9a-f]{6})", t)
    if m: return "#" + m.group(1)
    m = re.fullmatch(r"rgba?\((\d+),(\d+),(\d+)(?:,([\d.]+))?\)", t)
    if m and (m.group(4) is None or float(m.group(4)) > 0): return "#%02x%02x%02x" % tuple(int(m.group(i)) for i in (1, 2, 3))
    return None


_CKV_PRI_ON = True


def _ckv_pri(fg, bg, mk=Ellipsis):
    if not _CKV_PRI_ON: return dict(_UNJ)
    f = _ckv_hex(fg)
    if f is None: return dict(_UNJ)
    if f in _CKV_PRI_FG: return _CKV_PRI_FG[f]
    if f == "#1a56e6":
        return 2 if _ckv_hex(bg) == "#d7efff" else dict(_UNJ)
    if f == "#0f4ce4":
        return 2 if (_ckv_hex(bg) == "#ffffff" and (mk is Ellipsis or mk is None)) else dict(_UNJ)
    if f == "#2e2f30":
        if _ckv_hex(bg) == "#d7efff" and mk is not Ellipsis and mk is not None and _ckv_hex(mk) == _CKV_PRI_BG4: return 4
        return dict(_UNJ)
    if f == _CKV_PRI_FG0:
        b = _ckv_hex(bg)
        if b == _CKV_PRI_BG4: return 4
        if b in _CKV_PRI_BG0: return 0
        if b == "#d7efff" and mk is not Ellipsis:
            if mk is None: return 0
            m = _ckv_hex(mk)
            if m == _CKV_PRI_BG4: return 4
    return dict(_UNJ)


_CKV_PRI = {}


_CKVTAGIDX = "*norm:ckv_tagindex*"


_CKVPAGE = "*norm:ckv_page*"
_CKVURL_RX = re.compile(r"^(?:https?://)?(?:www\.)?checkvist\.com(?::\d+)?(/[^?#]*)?(?:\?[^#]*)?(?:#(.*))?$", re.I)


_CKVLISTNAME = "*norm:ckv_listname*"
_CKV_JS_WS = "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_CKV_NAME_TAG_RX = re.compile("[" + _CKV_JS_WS + "]*#[^" + _CKV_JS_WS + "]+")


def ckv_listname(v):
    if not isinstance(v, str): return v
    return _CKV_NAME_TAG_RX.sub("", v).strip(_CKV_JS_WS)


def ckv_page(v):
    if v is None: return v
    if not isinstance(v, str): return dict(_UNJ)
    m = _CKVURL_RX.match(v.strip())
    if not m: return dict(_UNJ)
    path, h = m.group(1) or "/", m.group(2) or ""
    if re.match(r"^/checklists/?$", path): return {"archive": "archived", "archived": "archived", "due": "due", "tags": "tags"}.get(h or "main", "lists")
    if re.match(r"^/checklists/due", path): return "due"
    if re.match(r"^/checklists/\d+", path): return "list"
    if re.match(r"^/search", path): return "search"
    if re.match(r"^/auth/profile", path): return {"appearance": "settings", "tools": "tools"}.get(h or "status", "profile")
    return "other"


def ckv_tagindex(v):
    if not (isinstance(v, list) and all(isinstance(r, dict) and "tag" in r and "row" in r and "delete" in r for r in v)): return v
    out = []
    for r in v:
        m = re.search(r"x (\d+)\s*$", _ckv_T(r["row"]) or "") if isinstance(r["row"], str) else None
        out.append({"tag": _ckv_T(r["tag"]) if isinstance(r["tag"], str) else r["tag"], "count": int(m.group(1)) if m else None,
                    "unused": r["delete"] if isinstance(r["delete"], bool) else dict(_UNJ)})
    return out


def ckv_tree(v):
    if not (isinstance(v, list) and all(isinstance(r, dict) for r in v)): return v
    out = []
    for r in v:
        r = dict(r)
        if "st" not in r and "checked" in r:
            c, iv = r.get("checked"), r.get("invalid", None)
            if isinstance(iv, str):
                iv = {"invalid": True, "valid": False, "作废": True, "非作废": False}.get(iv.strip().lower(), "?")
            if c is True: r["st"] = "done"
            elif c is False and iv is True: r["st"] = "invalid"
            elif c is False and iv is False: r["st"] = "open"
            else: r["st"] = dict(_UNJ)
        if "d" not in r and isinstance(r.get("treeState"), dict):
            lv = r["treeState"].get("level")
            r["d"] = lv - 1 if isinstance(lv, int) and not isinstance(lv, bool) and lv >= 1 else dict(_UNJ)
        if isinstance(r.get("due"), str): r["due"] = _ckv_T(r["due"]) or None
        if isinstance(r.get("tags"), list): r["tags"] = [_ckv_T(x) for x in r["tags"]]
        if isinstance(r.get("t"), str) and "](" in r["t"]:
            r["t"] = re.sub(r"\[([^\[\]\n]+)\]\((https?://[^()\s]+)\)", r"\1", r["t"])
        hd = r.get("handle")
        if "kids" not in r and isinstance(hd, dict) and "present" in hd:
            if not isinstance(hd["present"], bool): r["kids"] = dict(_UNJ)
            else:
                r["kids"] = hd["present"]
                if hd["present"]: r["col"] = (not hd["expanded"]) if isinstance(hd.get("expanded"), bool) else dict(_UNJ)
        pc = r.get("priColor")
        if "pri" not in r and "priColor" in r:
            r["pri"] = _ckv_pri(pc, r.get("priFill"), r["priMarker"] if "priMarker" in r else Ellipsis)
        nt = r.get("notes")
        if isinstance(nt, dict) and "badge" in nt:
            b = nt.get("badge"); n = 0
            if isinstance(b, str):
                m = re.match(r"\s*([+-]?\d+)", b); n = (int(m.group(1)) if m else 0) or 1
            elif b is not None: n = None
            cm = nt.get("comments")
            if isinstance(cm, int) and not isinstance(cm, bool) and n is not None: n = max(n, cm)
            r["notes"] = n if n is not None else dict(_UNJ)
        out.append(r)
    return out


_OMNIMULTI, _OMNIUNIT = "*norm:omni_multi*", "*norm:omni_unit*"


def _omni_clean(t):
    t = re.sub(r"[\ud800-\udbff](?![\udc00-\udfff])|(^|[^\ud800-\udbff])[\udc00-\udfff]", r"\1", "" if t is None else str(t))
    return re.sub(r"[ \t\r\n]+", " ", t.replace("\u00a0", " ")).strip()


def omni_multi(v):
    if not (isinstance(v, dict) and isinstance(v.get("values"), list)): return v
    vs, us = v["values"], v.get("units") or []
    if not (all(isinstance(x, str) for x in vs) and isinstance(us, list) and all(isinstance(x, str) or x is None for x in us)): return dict(_UNJ)
    if len(vs) <= 1: return _omni_clean(vs[0]) if vs else ""
    if all(x == "" for x in vs): return ""
    return " ".join(_omni_clean(x) + ((" " + _omni_clean(us[i])) if i < len(us) and _omni_clean(us[i]) else "") for i, x in enumerate(vs))


def omni_unit(v):
    if not isinstance(v, list): return v
    if not v or not all(isinstance(x, str) and _omni_clean(x) for x in v): return dict(_UNJ)
    return " / ".join(_omni_clean(x) for x in v)


_WFTREED = "*norm:wf_tree_d*"
_WFNOTE = "*norm:wf_note*"


def _wf_T(s): return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", s)).strip()


def wf_note(v):
    if not (isinstance(v, list) and all(isinstance(r, dict) for r in v)): return v
    return [dict(r, note=(_wf_T(r["note"]) or None)) if isinstance(r.get("note"), str) else r for r in v]


_WFLAYOUT, _WFPAGE = "*norm:wf_layout*", "*norm:wf_page*"


def wf_layout(v):
    if not (isinstance(v, dict) and "kids" in v): return v
    kb = v.get("kids")
    ok = lambda b: isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)
    if not (isinstance(kb, list) and all(ok(b) for b in kb)): return dict(_UNJ)
    if len(kb) >= 2 and abs(kb[0][1] - kb[1][1]) < 6 and abs(kb[0][0] - kb[1][0]) > 60: return "Board"
    if not isinstance(v.get("table"), bool) or not isinstance(v.get("todo"), bool): return dict(_UNJ)
    if v["table"]: return "Table"
    if v["todo"]: return "To-do"
    return None


_WFCOMPL = "*norm:wf_completed*"
_WF_COMPL_TAB = {"#5fc2f3": "on", "#90979a": "off", "#949a9d": "off"}


def wf_completed(v):
    if not (isinstance(v, dict) and "visible" in v and "color" in v): return v
    if not isinstance(v["visible"], bool): return dict(_UNJ)
    if not v["visible"]: return None
    c = v["color"].strip().lower() if isinstance(v["color"], str) else None
    m = re.fullmatch(r"rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*[\d.]+)?\)", c or "")
    if m: c = "#%02x%02x%02x" % tuple(int(m.group(i)) for i in (1, 2, 3))
    return _WF_COMPL_TAB.get(c, dict(_UNJ))


_GBFILLMODE = "*norm:gb_fill_mode*"


def gb_fill_mode(v):
    if not (isinstance(v, dict) and isinstance(v.get("buttons"), list) and set(v) == {"buttons"}): return v
    bs = v["buttons"]
    if not all(isinstance(b, dict) and isinstance(b.get("text"), str) and isinstance(b.get("selected"), bool) for b in bs): return dict(_UNJ)
    on = [re.sub(r"\s+", " ", b["text"].replace(" ", " ")).strip() for b in bs if b["selected"]]
    if not on: return None
    return on[0] if len(on) == 1 else dict(_UNJ)


_MLINPUTS = "*norm:ml_inputs*"


def ml_inputs(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and set(x) >= {"label", "value"} and "name" not in x for x in v)): return v
    if not all(isinstance(x["label"], str) and isinstance(x["value"], str) for x in v): return dict(_UNJ)
    return [{"name": x["label"].strip() or "input", "v": x["value"]} for x in v]


_MLQUOTA = "*norm:ml_quota*"


def ml_quota(v):
    if not isinstance(v, str): return v
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*used", v)
    return {"used": int(m.group(1)), "limit": int(m.group(2))} if m else None


_GBFORMSCTL = "*norm:gb_forms_ctl*"


def gb_forms_ctl(v):
    if not (isinstance(v, dict) and set(v) == {"controls"} and isinstance(v["controls"], list) and v["controls"]): return v
    if not all(isinstance(c, dict) and set(c) == {"value"} and isinstance(c["value"], str) for c in v["controls"]): return dict(_UNJ)
    return [[dict(_UNJ), c["value"]] for c in v["controls"]]


_GBEDITROWS = "*norm:gb_edit_rows*"


def gb_edit_rows(v):
    if not (isinstance(v, list) and v and all(isinstance(r, dict) and "controls" in r for r in v)): return v
    out = []
    for r in v:
        if set(r) - {"controls", "extra"} or not isinstance(r.get("controls"), list) or not isinstance(r.get("extra", []), list): return dict(_UNJ)
        row = []
        for c in r["controls"]:
            if isinstance(c, dict) and set(c) == {"value"} and isinstance(c["value"], str): row.append(c["value"])
            elif isinstance(c, dict) and set(c) == {"checked"} and isinstance(c["checked"], bool): row.append("[x]" if c["checked"] else "[ ]")
            else: return dict(_UNJ)
        ex = r.get("extra", [])
        if not all(isinstance(x, str) for x in ex): return dict(_UNJ)
        out.append(row + list(ex))
    return out


def _wf_page_url(u):
    import urllib.parse as _up
    pr = _up.urlparse(u.strip()); h = ("#" + pr.fragment) if pr.fragment or u.strip().endswith("#") else ""
    if re.search(r"[?&]panes=", h): return "panes"
    if re.search(r"[?&]q=([^&]*)", h): return "search"
    if re.match(r"^#/([0-9a-f]{6,})", h): return "item"
    return "home" if (pr.path in ("", "/") and h in ("", "#", "#/")) else "other"


def wf_page(v):
    if isinstance(v, dict) and "url" in v:
        u = v["url"]
        if not (isinstance(u, str) and re.match(r"^https?://", u.strip())): return dict(_UNJ)
        if "settingsVisible" in v:
            if not isinstance(v["settingsVisible"], bool): return dict(_UNJ)
            if v["settingsVisible"]: return "settings"
        pg = _wf_page_url(u)
        if pg == "item" and ("crumbs" in v or "rootTitle" in v):
            cr, rt = v.get("crumbs") or [], v.get("rootTitle")
            if not (isinstance(cr, list) and all(isinstance(x, str) for x in cr)) or (rt is not None and not isinstance(rt, str)): return dict(_UNJ)
            if (cr and cr[0].strip().endswith("Calendar")) or (isinstance(rt, str) and rt.strip().endswith("Calendar")): return "calendar"
        return pg
    if not (isinstance(v, dict) and "trees" in v and "search" in v and "rootTitle" in v): return v
    if "settingsVisible" in v:
        sv = v["settingsVisible"]
        if not isinstance(sv, bool): return dict(_UNJ)
        if sv: return "settings"
    n = v["trees"]
    if not isinstance(n, int) or isinstance(n, bool): return dict(_UNJ)
    if n >= 2: return "panes"
    if isinstance(v["search"], str) and v["search"] != "": return "search"
    if n == 0: return dict(_UNJ)
    if isinstance(v["rootTitle"], str) and v["rootTitle"].strip():
        if "crumbs" in v:
            cr = v["crumbs"]
            if not (isinstance(cr, list) and all(isinstance(x, str) for x in cr)): return dict(_UNJ)
            if (cr and cr[0].strip().endswith("Calendar")) or v["rootTitle"].strip().endswith("Calendar"): return "calendar"
        return "item"
    return "home"


def _wf_panes_res(res):
    def f(sn):
        if not isinstance(sn, dict): return sn
        pn, tr = sn.get("panes"), sn.get("tree")
        if not (isinstance(pn, int) and not isinstance(pn, bool) and pn >= 2 and isinstance(tr, list) and tr and all(isinstance(r, dict) for r in tr)): return sn
        sn = dict(sn); sn["tree"] = [dict(r, __wf_keep_pane__=True) for r in tr]
        return sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def wf_tree_d(v):
    if not (isinstance(v, list) and all(isinstance(r, dict) for r in v)): return v
    keep = any(r.get("__wf_keep_pane__") for r in v)
    v = [{k: x for k, x in r.items() if k != "__wf_keep_pane__"} for r in v]
    if not keep and all(r.get("pane", 0) == 0 for r in v): v = [{k: x for k, x in r.items() if k != "pane"} for r in v]
    lv = lambda r: r["d"]["level"] if isinstance(r.get("d"), dict) and isinstance(r["d"].get("level"), int) and not isinstance(r["d"].get("level"), bool) else None
    base = {}
    for r in v:
        pn = r.get("pane")
        if pn not in base: base[pn] = lv(r) if isinstance(r.get("d"), dict) else ("raw" if "d" in r else None)
    out = []
    for r in v:
        if isinstance(r.get("d"), dict):
            r = dict(r); b = base.get(r.get("pane")); x = lv(r)
            r["d"] = (x - b) if isinstance(b, int) and x is not None and x >= b else dict(_UNJ)
        out.append(r)
    return out


_FLATBY_RX = re.compile(r"^\*norm:flat_by:([A-Za-z0-9_]+)\*$")


def _flat_cell(x):
    if not isinstance(x, dict): return x
    if "checked" in x: return ("✓" if x["checked"] else "") if isinstance(x["checked"], bool) else dict(_UNJ)
    if isinstance(x.get("pills"), list) and all(isinstance(p, str) for p in x["pills"]): return ", ".join(re.sub(r"\s+", " ", p).strip() for p in x["pills"])
    return dict(_UNJ)


_STFIELDS = "*norm:st_fields*"


def st_fields(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "label" in x and "cell" in x for x in v)): return v
    cl = lambda t: re.sub(r"\s+", " ", t).strip() if isinstance(t, str) else t
    return [[cl(x["label"]), cl(_flat_cell(x["cell"])) if not isinstance(x["cell"], dict) else _flat_cell(x["cell"])] for x in v]


def _flatby_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        for fld, src in rules:
            v = sn.get(fld)
            if isinstance(v, list) and v and all(isinstance(x, dict) and len(x) == 1 and isinstance(list(x.values())[0], list) and re.fullmatch(r"[A-Z]{2,4}-\d{4}", list(x)[0]) for x in v):
                cols = sn.get(src)
                if not (isinstance(cols, list) and cols and all(isinstance(c, str) for c in cols)) or any(len(list(x.values())[0]) != len(cols) for x in v):
                    sn = dict(sn); sn[fld] = dict(_UNJ); continue
                v = [c for x in v for c in list(x.values())[0]]
                if not all(c is None or isinstance(c, (str, dict)) for c in v): sn = dict(sn); sn[fld] = dict(_UNJ); continue
                sn = dict(sn, **{fld: v})
            if not (isinstance(v, list) and v and all(x is None or isinstance(x, (str, dict)) for x in v)) or all(isinstance(x, dict) and "checked" not in x and "pills" not in x for x in v): continue
            v = [_flat_cell(x) for x in v]
            cols = sn.get(src); sn = dict(sn)
            if not (isinstance(cols, list) and cols and all(isinstance(c, str) for c in cols)) or len(v) % len(cols): sn[fld] = dict(_UNJ); continue
            n = len(cols); sn[fld] = [v[i:i + n] for i in range(0, len(v), n)]
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_ANYENT = "*norm:any_entries*"


def _any_L(parts):
    t = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", "\n".join(parts))).strip()
    return [x for x in t.split("\n") if x][:6] if t else []


_ANYSUG = "*norm:any_suggest*"


def any_suggest(v):
    if not (isinstance(v, dict) and "lines" in v and "mini" in v): return v
    ls, mn = v["lines"], v["mini"]
    if isinstance(ls, list) and all(isinstance(x, str) for x in ls): return [x for x in re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", "\n".join(ls))).strip().split("\n") if x][:80]
    if ls is not None: return dict(_UNJ)
    if mn is True: return {"collapsed": True}
    return None if mn is False else dict(_UNJ)


_ANYCRUMB = "*norm:any_crumb*"


def any_crumb(v):
    if not isinstance(v, str): return v
    return [x for x in (re.sub(r"[ \t\u00a0]+", " ", y).strip() for y in re.split(r"\s*\n\s*|\s+>\s+", v)) if x and x != ">"]


_ANYPAGE = "*norm:any_page*"


def any_page(v):
    if not isinstance(v, str) or not v.strip(): return v
    u = v.strip()
    P = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]*", "", u, flags=re.I) if re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I) else ("/" + u.split("/", 1)[1] if "/" in u and not u.startswith("/") else u)
    P = P.split("#")[0].split("?")[0] or "/"
    segs = [x for x in P.split("/") if x]
    if re.match(r"^/tasks/all", P): return "all"
    if re.match(r"^/tasks/(my-?day)", P, re.I): return "myday"
    if re.match(r"^/tasks/(next|next-?7|next-seven)", P, re.I): return "next7"
    if re.match(r"^/calendar", P): return "calendar"
    if re.match(r"^/tasks/lists/", P): return "list"
    if re.match(r"^/(tasks/)?(labels|tags)/", P): return "tag"
    if re.match(r"^/(boards?|spaces?)/", P): return "board"
    if "settings" in P: return "settings"
    return segs[0] if segs else "root"


def any_entries(v):
    if not (isinstance(v, list) and all(isinstance(e, dict) and isinstance(e.get("lines"), list) and all(isinstance(x, str) for x in e["lines"]) for e in v)): return v
    out = []
    for e in v:
        ls = _any_L(e["lines"])
        if ls: out.append(dict(e, lines=ls))
    return out


_ERRUNJ = "*norm:err_unj*"


def _errunj_res(res, flds):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        er = sn.get("_readErrors") if isinstance(sn.get("_readErrors"), dict) else {}
        hit = [x for x in flds if x in sn and sn[x] is None and er.get(x)]
        sub = [k for k in er if isinstance(k, str) and "/" in k and k.split("/")[0] in flds and er.get(k)]
        if not hit and not sub: return sn
        import copy as _cp
        sn = _cp.deepcopy(sn)
        for x in hit: sn[x] = {"__unread__": "read_error:" + str(er.get(x))[:120]}
        for k in sub:
            ps = k.split("/"); cur = sn
            for q in ps[:-1]:
                if isinstance(cur, dict) and q in cur: cur = cur[q]
                elif isinstance(cur, list) and q.isdigit() and int(q) < len(cur): cur = cur[int(q)]
                else: cur = None; break
            last = ps[-1]
            if isinstance(cur, dict) and last in cur and cur[last] is None: cur[last] = {"__unread__": "read_error:" + str(er.get(k))[:120]}
            elif isinstance(cur, list) and last.isdigit() and int(last) < len(cur) and cur[int(last)] is None: cur[int(last)] = {"__unread__": "read_error:" + str(er.get(k))[:120]}
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_DYNDOC = "*norm:dyn_doc*"


_DYNPAGE = "*norm:dyn_page*"


def dyn_page(v):
    if isinstance(v, bool) or (isinstance(v, dict) and set(v) == {"doc"} and isinstance(v["doc"], bool)):
        d = v if isinstance(v, bool) else v["doc"]
        return "doc" if d else d
    ks = ("search", "doc", "container")
    if not (isinstance(v, dict) and all(k in v for k in ks)): return v
    if any(not isinstance(v[k], bool) for k in ks) or ("login" in v and not isinstance(v["login"], bool)): return dict(_UNJ)
    return "login" if v.get("login") else ("search_all" if v["search"] else ("doc" if v["doc"] else ("empty" if v["container"] else "other")))


def dyn_doc(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "t" in x and "bold" in x for x in v)): return v
    if any(not isinstance(x["bold"], bool) for x in v): return dict(_UNJ)
    for x in v:
        if x["bold"]: return _dyn_T(x["t"]) if isinstance(x["t"], str) else dict(_UNJ)
    return None


_MLELEM = "*norm:ml_elements*"
_ML_REL = re.compile(r"\b(\d+|a|an) (second|minute|hour|day|week|month|year)s? ago\b|\bjust now\b", re.I)


def _ml_cc(text, cc):
    if not isinstance(text, str): return dict(_UNJ)
    if cc is None: return text
    if not (isinstance(cc, str) and re.fullmatch(r"\d+", cc.strip())): return dict(_UNJ)
    ls = [x for x in text.replace("\u00a0", " ").split("\n") if x.strip()]
    if not ls or ls[0].strip() != cc.strip(): return dict(_UNJ)
    return "\n".join(ls[1:] + [ls[0]])


def _ml_one(t):
    if not isinstance(t, str): return t
    t = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
    return _ML_REL.sub("<time> ago", re.sub(r"\s*\n\s*", " | ", t))


_MLPAGE = "*norm:ml_page*"


def ml_page(v):
    ks = ("url", "popup", "modal", "editing", "selected")
    if not (isinstance(v, dict) and all(k in v for k in ks)): return v
    crumbs = v.get("crumbs")
    if v["url"] is None and isinstance(crumbs, list) and crumbs and all(isinstance(c, str) for c in crumbs):
        cs = [re.sub(r"\s+", " ", c).strip() for c in crumbs]
        if cs[0] != "Home" or not all(cs): return dict(_UNJ)
        v = dict(v, url=("/home" if len(cs) == 1 else "/board"), _synth_url=True)
    if not isinstance(v["url"], str) or not isinstance(v["editing"], bool) \
            or not (v["popup"] is None or isinstance(v["popup"], str)) or not (v["modal"] is None or isinstance(v["modal"], str)): return dict(_UNJ)
    if "selTools" in v:
        st = v["selTools"]; v = {k: x for k, x in v.items() if k != "selTools"}
        if v["selected"] is not True:
            v = dict(v, selected=(st if isinstance(st, bool) else None))
    if not isinstance(v["selected"], bool) and not (v["popup"] or v["modal"] or v["editing"]): return dict(_UNJ)
    u = v["url"].strip()
    path = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]*", "", u, flags=re.I) if re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I) else ("/" + u.split("/", 1)[1] if "/" in u and not u.startswith("/") else u)
    path = path.split("#")[0].split("?")[0]
    base = "home" if re.search(r"/home/?$", path) else ("settings" if "settings" in path else "board")
    if not v.get("_synth_url") and re.fullmatch(r"/[^/]+/?(home/?)?", path or ""): base = "home"
    if v["popup"]: return base + "@popup:" + re.sub(r"Popup$", "", v["popup"]).lower()
    if v["modal"]: return base + "@modal:" + re.sub(r"Modal$", "", v["modal"]).lower()
    return base + ("@editing" if v["editing"] else ("@selected" if v["selected"] else ""))


def ml_elements(v):
    if not (isinstance(v, list) and all(isinstance(e, dict) for e in v)): return v
    if any(not isinstance(e.get("type"), str) or not e["type"].strip() for e in v): return dict(_UNJ)
    out = []
    for e in v:
        e = dict(e)
        if "commentCount" in e:
            e["text"] = _ml_cc(e.get("text"), e.pop("commentCount"))
            if not isinstance(e["text"], str): return dict(_UNJ)
        for k in ("title", "text", "count"):
            if isinstance(e.get(k), str): e[k] = _ml_one(e[k])
        for k in ("items", "cards"):
            if isinstance(e.get(k), list): e[k] = [dict(x, text=_ml_one(x.get("text"))) if isinstance(x, dict) else x for x in e[k]]
        if "expanded" in e:
            ex = e.pop("expanded")
            e["collapsed"] = (not ex) if isinstance(ex, bool) else dict(_UNJ)
            if e["collapsed"] is False and not e.get("cards") and re.search(r"\b[1-9]\d* cards?\b", e.get("count") or ""): e["collapsed"] = True
        out.append(e)
    key = lambda x: x["type"] + "\u0001" + (x.get("title") or x.get("text") or "|".join(str(i.get("text")) for i in (x.get("items") or []) if isinstance(i, dict)))
    return sorted(out, key=key)


_BXINLIST, _HEXLC = "*norm:bx_inputlist*", "*norm:hex_lc*"


def bx_inputlist(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "label" in x and "value" in x for x in v)): return v
    labs = [x["label"].strip() if isinstance(x["label"], str) else None for x in v]
    if any(not l for l in labs) or len(set(labs)) != len(labs): return dict(_UNJ)
    return {l: x["value"] for l, x in zip(labs, v)}


_PFXONCE_RX = re.compile(r"^\*norm:prefix_once:([^*]+)\*$")


_CJKWS = "*norm:cjk_ws*"


def cjk_ws(v):
    if not isinstance(v, str): return v
    t = re.sub(r"\s+(?=[^\x00-\x7f])|(?<=[^\x00-\x7f])\s+", "", v)
    return re.sub(r"\s+", " ", t).strip()


_BOXGLYPH = "*norm:box_glyph*"


def box_glyph(v): return ("[x]" if v else "[ ]") if isinstance(v, bool) else v


_BBCELL, _CUFIELDS, _DVCARD = "*norm:bb_cell*", "*norm:cu_fields*", "*norm:dv_card*"


_DEDUPF = "*norm:dedup_first*"
_BBSVGT = "*norm:bb_svgtexts*"


def _bb_svgtexts_res(res):
    def cl(t): return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
    def f(sn):
        if not isinstance(sn, dict) or "svgtexts" not in sn: return sn
        sn = dict(sn); sv = sn.pop("svgtexts")
        er = sn.get("_readErrors")
        bad = (isinstance(er, dict) and "svgtexts" in er) or (isinstance(er, list) and any(isinstance(x, dict) and x.get("field") == "svgtexts" for x in er))
        if bad or not (sv is None or (isinstance(sv, list) and all(isinstance(x, dict) and isinstance(x.get("text"), str) for x in sv))):
            sn["texts"] = dict(_UNJ); return sn
        if not sv: return sn
        tx = sn.get("texts")
        if not isinstance(tx, list): return sn
        sn["texts"] = list(tx) + [c for c in (cl(x["text"]) for x in sv) if c]
        return sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


def dedup_first(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if x not in out: out.append(x)
    return out[:80]


_KVPAIRS, _EVNDTITLE = "*norm:kv_pairs*", "*norm:evn_dtitle*"


def kv_pairs(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "label" in x and "value" in x for x in v)): return v
    out = {}
    for x in v:
        if not isinstance(x["label"], str) or not x["label"].strip(): return dict(_UNJ)
        k = re.sub(r"\s+", " ", x["label"]).strip()
        if k in out: return dict(_UNJ)
        out[k] = x["value"]
    return out


def evn_dtitle(v):
    fold = lambda t: re.sub(r"\s+", " ", t).strip()
    if isinstance(v, str): return fold(v)
    if not (isinstance(v, dict) and "text" in v): return v
    t, c = v.get("text"), v.get("count")
    if not isinstance(t, str): return dict(_UNJ)
    t = fold(t)
    if isinstance(c, str) and c.strip() and not t.endswith(fold(c)): t = t + " " + fold(c)
    return t


def bb_cell(v):
    if isinstance(v, dict) and isinstance(v.get("text"), str) and isinstance(v.get("values"), list) and "checked" not in v:
        if not all(isinstance(x, str) for x in v["values"]): return dict(_UNJ)
        cl = lambda t: re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
        vs = " ".join("[" + cl(x) + "]" for x in v["values"])
        return cl(cl(v["text"]) + (" " + vs if vs else ""))
    if isinstance(v, dict) and isinstance(v.get("text"), str) and isinstance(v.get("controls"), list):
        cl = lambda t: re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
        vs = []
        for c in v["controls"]:
            if isinstance(c, dict) and set(c) == {"checked"} and isinstance(c["checked"], bool): vs.append("[x]" if c["checked"] else "[ ]")
            elif isinstance(c, dict) and set(c) == {"value"} and isinstance(c["value"], str): vs.append("[" + cl(c["value"]) + "]")
            else: return dict(_UNJ)
        return cl(cl(v["text"]) + (" " + " ".join(vs) if vs else ""))
    if isinstance(v, dict) and "checked" in v:
        c = v["checked"]
        c = c[0] if isinstance(c, list) and len(c) == 1 else c
        return ("[x]" if c else "[ ]") if isinstance(c, bool) else dict(_UNJ)
    return v


_CUDOCST = "*norm:cu_docstruct*"


def cu_docstruct(v):
    if not isinstance(v, list): return v
    out = []
    for t in v:
        if not isinstance(t, list): return dict(_UNJ)
        for r in t:
            if not isinstance(r, list) or any(not (c is None or isinstance(c, str)) for c in r): return dict(_UNJ)
        out.append("table %dx%d" % (len(t), len(t[0]) if t else 0))
    return out


_BBGANTT = "*norm:bb_gantt_lines*"


def _bbg_clean(t):
    t = str(t).replace("\u00a0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def bb_gantt_lines(v):
    if not (isinstance(v, dict) and "rows" in v and "inserts" in v): return v
    rs, ins = v["rows"], v["inserts"]
    if not (isinstance(rs, list) and isinstance(ins, list)): return dict(_UNJ)
    okb = lambda b: isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b) and b[3] > b[1]
    items = []
    for i, r in enumerate(rs):
        if not (isinstance(r, dict) and okb(r.get("box")) and (r.get("text") is None or isinstance(r.get("text"), str))): return dict(_UNJ)
        items.append((r["box"][1], 0, i, None if r["text"] is None else _bbg_clean(r["text"])))
    for j, x in enumerate(ins):
        if not (isinstance(x, dict) and okb(x.get("box")) and isinstance(x.get("value"), str)): return dict(_UNJ)
        t0, t1 = x["box"][1], x["box"][3]
        for r in rs:
            if min(t1, r["box"][3]) - max(t0, r["box"][1]) > 1: return dict(_UNJ)
        items.append((t0, 1, j, _bbg_clean(x["value"])))
    items.sort(key=lambda z: (z[0], z[1], z[2]))
    return [z[3] for z in items]


_ENPEDIT = "*norm:enp_editor*"
_ENP_MASKED = ("Password", "CVC", "PIN")


def enp_editor(v):
    if not (isinstance(v, dict) and "fields" in v): return v
    fs = v["fields"]
    if isinstance(fs, dict): fs = {k: x for k, x in fs.items() if not (k in _ENP_MASKED and not isinstance(x, str))}
    if not isinstance(fs, dict) or not all(isinstance(x, str) for x in fs.values()): return dict(_UNJ)
    return dict(v, fields={k: x for k, x in fs.items() if x})


_ENPROWSUB = "*norm:enp_rowsub*"


def enp_rowsub(v):
    if not isinstance(v, dict): return v
    out = {}
    for k, x in v.items():
        if x is None: out[k] = None; continue
        if not isinstance(x, str): out[k] = dict(_UNJ); continue
        ls = [y for y in (re.sub(r"\s+", " ", z).strip() for z in x.split("\n")) if y]
        out[k] = ls[1] if (len(ls) == 2 and ls[0] == re.sub(r"\s+", " ", str(k)).strip()) else dict(_UNJ)
    return out


def cu_fields(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "label" in x and "row" in x for x in v)): return v
    out = {}
    for x in v:
        lab, row = x["label"], x["row"]
        if not isinstance(lab, str) or not isinstance(row, str): return dict(_UNJ)
        lt = re.sub(r"\s+", " ", lab).strip(); rv = re.sub(r"\s+", " ", row).strip()
        out[lt] = rv[len(lt):].strip() if rv.startswith(lt) else rv
    return out


def _dv_v3(t):
    ls = t.split("\n")
    while ls and ls[-1].rstrip().endswith((":", "：")): ls.pop()
    return "\n".join(ls)


_DVBLOCKS = "*norm:dv_blocks*"


def dv_blocks(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    t = re.sub(r"[ \t]+", " ", "\n".join(v).replace("\u00a0", " "))
    return re.sub(r"\s*\n\s*", "\n", t).strip() or None


_FKREPOTABS = "*norm:fk_repotabs*"


def fk_repotabs(v):
    if not isinstance(v, list): return v
    if all(isinstance(x, str) for x in v): return v
    out = []
    for x in v:
        if not (isinstance(x, dict) and isinstance(x.get("text"), str)): return dict(_UNJ)
        b = x.get("box")
        if not (isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(q, (int, float)) and not isinstance(q, bool) for q in b)): return dict(_UNJ)
        if b[1] < 100: out.append(x["text"])
    return out


def dv_card(v):
    if isinstance(v, str): return _dv_v3(v)
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    return _dv_v3("\n".join(x.strip() for x in v if x.strip()))


def prefix_once_fn(pfx):
    return lambda v: (v[len(pfx):][1:] if v[len(pfx):].startswith(" ") else v[len(pfx):]) if isinstance(v, str) and v.startswith(pfx) else v


_TGARIA, _TGRUN, _TGMAIN = "*norm:tg_aria_bool*", "*norm:tg_running*", "*norm:tg_main*"


def tg_aria_bool(v): return ("true" if v else "false") if isinstance(v, bool) else v


def tg_running(v):
    if not isinstance(v, str): return v
    t = re.sub(r"\s+", " ", v).strip()
    return True if t == "Stop timer" else (False if t == "Start timer" else dict(_UNJ))


_TGPAGE = "*norm:tg_page*"


def tg_page(v):
    if not (isinstance(v, dict) and "url" in v): return v
    u = v.get("url")
    if not isinstance(u, str): return dict(_UNJ)
    import urllib.parse as _up
    pr = _up.urlparse(u if re.match(r"^[a-z][a-z0-9+.-]*://", u.strip(), re.I) else "http://localhost/" + u.strip().split("/", 1)[-1] if "/" in u else "http://localhost/")
    path, qs = pr.path or "/", _up.parse_qs(pr.query)
    path = re.sub(r"^/\d+/workspaces/\d+", "", path)
    vm = re.search(r"(?:^|&)m=([a-z]+)", _up.unquote((qs.get("v") or [""])[0]))
    vw = v.get("view")
    if re.match(r"^/calendar", path):
        b = vw.strip().lower() if isinstance(vw, str) and re.fullmatch(r"(Calendar|List|Timesheet|Split)", vw.strip()) else None
        return "timer_" + ((vm.group(1) if vm else None) or b or "calendar")
    m = re.match(r"^/projects/\d+/?([a-z-]*)", path)
    if m: return "project_" + (m.group(1) or "overview")
    if re.match(r"^/projects", path): return "projects"
    if re.match(r"^/tasks", path): return "tasks_list"
    if re.match(r"^/board", path): return "tasks_board"
    if re.match(r"^/timeline", path): return "timeline"
    for pfx, name, dflt in (("reports", "reports_", "summary"), ("members", "members_", "people"), ("time-off", "timeoff_", "overview")):
        m = re.match(r"^/%s/?([a-z-]*)" % re.escape(pfx), path)
        if m: return name + (m.group(1) or dflt)
    if re.match(r"^/approvals", path): return "approvals"
    if re.match(r"^/settings", path):
        h = v.get("heading")
        if isinstance(h, str) and h.strip(): return "settings_" + re.sub(r"^_|_$", "", re.sub(r"[^a-z0-9]+", "_", re.sub(r"\s+", " ", h).strip().lower().replace("&", "and")))
        return "settings_overview"
    return "other"


_CUORDER = "*norm:cu_board_order*"
_EVNWID = "*norm:evn_widgets*"


def evn_widgets(v):
    if not (isinstance(v, dict) and {"installed", "available", "catalog"} <= set(v)): return v
    ins, av, cat = v["installed"], v["available"], v["catalog"]
    if not (isinstance(ins, list) and isinstance(cat, list) and isinstance(av, (str, type(None)))): return dict(_UNJ)
    if not all(isinstance(x, str) for x in ins + cat): return dict(_UNJ)
    seq = ins + ([av] if av is not None else []) + cat
    return [t for t in (re.sub(r"\s+", " ", x).strip() for x in seq) if t and t != "Pinned note"]
_TFFORM = "*norm:tf_form*"


def tf_form(v):
    if not (isinstance(v, list) and any(isinstance(x, dict) or x is None for x in v)): return v
    if all(x is None or not isinstance(x, dict) or "box_visible" in x for x in v) and any(isinstance(x, dict) for x in v):
        v = [x for x in v if not (isinstance(x, dict) and x["box_visible"] is False)]
        v = [dict(_UNJ) if isinstance(x, dict) and not isinstance(x["box_visible"], bool) else x for x in v]
    out = []
    drop_next_none = False
    for x in v:
        if drop_next_none:
            drop_next_none = False
            if x is None: continue
        if isinstance(x, str): out.append(x); continue
        if x is None: out.append(dict(_UNJ)); continue
        if isinstance(x, dict) and x.get("__state__"): out.append(x); continue
        if not isinstance(x, dict): return dict(_UNJ)
        if isinstance(x.get("label"), str) and re.sub(r"\s+", " ", x["label"]).strip() == "Sport or Esport": drop_next_none = True
        if isinstance(x.get("label"), str) and re.sub(r"\s+", " ", x["label"]).strip() == "City": drop_next_none = True
        lab = re.sub(r"\s+", " ", x.get("label") or "").strip() if isinstance(x.get("label"), (str, type(None))) else None
        if lab is None: out.append(dict(_UNJ)); continue
        if "checked" in x:
            if not isinstance(x["checked"], bool): out.append(dict(_UNJ)); continue
            val = "on" if x["checked"] else "off"
        else:
            val = x.get("value")
            if val is None: val = ""
            if not isinstance(val, str): out.append(dict(_UNJ)); continue
        if not lab and not val: continue
        if lab == "Sport or Esport": continue
        out.append(lab + "=" + val)
        if lab == "3 Stars" and len(out) >= 3 and isinstance(out[-3], str) and out[-3].startswith("1 Star=") and isinstance(out[-2], str) and out[-2].startswith("2 Stars="):
            stars = [out[-3].split("=", 1)[1], out[-2].split("=", 1)[1], val]
            out.append("level=" + ("on" if all(z == "off" for z in stars) else "off") if all(z in ("on", "off") for z in stars) else dict(_UNJ))
    if any(isinstance(z, str) and z.startswith("level=") for z in out):
        seen_lv = False; out2 = []
        for z in out:
            if isinstance(z, str) and z.startswith("level="):
                if seen_lv: continue
                seen_lv = True
            out2.append(z)
        out = out2
    return out
_TUMEV = "*norm:tu_month_events*"
_TU_MON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _tu_grid_dates(labels):
    import datetime as _dt
    if not (isinstance(labels, list) and labels and all(isinstance(x, str) for x in labels)): return None
    m = re.match(r"^\s*([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})\s*$", labels[0])
    if not m or m.group(1).lower() not in _TU_MON: return None
    cur = _dt.date(int(m.group(3)), _TU_MON[m.group(1).lower()], int(m.group(2))); out = [cur]
    for lab in labels[1:]:
        nxt = cur + _dt.timedelta(days=1); t = lab.strip()
        if re.fullmatch(r"\d{1,2}", t):
            if int(t) != nxt.day: return None
        else:
            mm = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,\s*(\d{4}))?$", t)
            if not mm or mm.group(1).lower() not in _TU_MON or _TU_MON[mm.group(1).lower()] != nxt.month or int(mm.group(2)) != nxt.day: return None
            if mm.group(3) and int(mm.group(3)) != nxt.year: return None
        cur = nxt; out.append(cur)
    return [d.isoformat() for d in out]


def _tu_parse_md(t, year=None):
    m = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,\s*(\d{4}))?$", t.strip())
    if not m or m.group(1).lower() not in _TU_MON: return None
    return (_TU_MON[m.group(1).lower()], int(m.group(2)), int(m.group(3)) if m.group(3) else year)


def _tu_week_dates(rel):
    import datetime as _dt
    if not (isinstance(rel, dict) and isinstance(rel.get("range"), str) and isinstance(rel.get("columnCount"), int)): return None
    a, sep, b = rel["range"].partition(" - ")
    if not sep: return None
    b = b.strip()
    if re.fullmatch(r"\d{1,2},\s*\d{4}", b):
        d2, y2 = [int(x) for x in re.split(r",\s*", b)]; pa = _tu_parse_md(a, y2)
        if not pa: return None
        e = (pa[0], d2, y2)
    else:
        e = _tu_parse_md(b)
        if not e or e[2] is None: return None
        pa = _tu_parse_md(a, e[2])
        if not pa: return None
        if pa[2] is None: return None
    try:
        s0 = _dt.date(pa[2], pa[0], pa[1]); s1 = _dt.date(e[2], e[0], e[1])
    except ValueError: return None
    if s1 < s0 and not re.search(r"\d{4}.*-", rel["range"]): s0 = _dt.date(pa[2] - 1, pa[0], pa[1])
    n = (s1 - s0).days + 1
    if n != rel["columnCount"] or n <= 0: return None
    return [(s0 + _dt.timedelta(days=i)).isoformat() for i in range(n)]


def _tu_rel_dates(sn, n):
    import datetime as _dt
    rel = sn.get("timeDateRelations"); yrel = sn.get("gridRowDateRelations")
    out = [None] * n
    if isinstance(rel, dict):
        ds = _tu_week_dates(rel)
        for x in rel.get("events") or []:
            if not (isinstance(x, dict) and isinstance(x.get("eventIndex"), int) and 0 <= x["eventIndex"] < n): continue
            ci = x.get("columnIndex")
            if ds and isinstance(ci, int) and not isinstance(ci, bool) and 0 <= ci < len(ds) and not x.get("continued"): out[x["eventIndex"]] = ds[ci]
        return out
    if isinstance(yrel, dict):
        m = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{4})\s*-\s*([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$", (yrel.get("range") or "").strip())
        ym = {}
        if m and m.group(1).lower() in _TU_MON and m.group(3).lower() in _TU_MON:
            y, mo = int(m.group(2)), _TU_MON[m.group(1).lower()]; end = (int(m.group(4)), _TU_MON[m.group(3).lower()])
            for _ in range(24):
                ym.setdefault(mo, []).append(y)
                if (y, mo) == end: break
                mo += 1
                if mo > 12: mo, y = 1, y + 1
            else: ym = {}
        for x in yrel.get("events") or []:
            if not (isinstance(x, dict) and isinstance(x.get("eventIndex"), int) and 0 <= x["eventIndex"] < n) or x.get("continued"): continue
            rl, dl = x.get("rowLabel"), x.get("dayLabel")
            if not (isinstance(rl, str) and isinstance(dl, str) and re.fullmatch(r"\s*\d{1,2}\s*", dl)): continue
            mo = _TU_MON.get(rl.strip()[:3].lower())
            if not mo or len(ym.get(mo, [])) != 1: continue
            try: out[x["eventIndex"]] = _dt.date(ym[mo][0], mo, int(dl)).isoformat()
            except ValueError: pass
        return out
    return False


def _tu_ev_cal(sn):
    ev, sc = sn.get("events"), sn.get("subcals")
    if not (isinstance(ev, list) and any(isinstance(e, dict) and "color" in e and "cal" not in e for e in ev)): return sn
    def rgb(c):
        m = re.fullmatch(r"#([0-9a-fA-F]{6})", c.strip()) if isinstance(c, str) else None
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else None
    subs = [(x["name"], rgb(x["color"])) for x in (sc if isinstance(sc, list) else []) if isinstance(x, dict) and isinstance(x.get("name"), str) and rgb(x.get("color"))]
    def nearest(c):
        q = rgb(c)
        if q is None or not subs: return None
        ds = sorted(((sum((a - b) ** 2 for a, b in zip(q, col)) ** 0.5, nm, col) for nm, col in subs), key=lambda t: t[0])
        d0, nm, col = ds[0]
        if max(abs(a - b) for a, b in zip(q, col)) > 8: return None
        if len(ds) > 1 and ds[1][0] < 4 * d0: return None
        return nm
    out = []
    for e in ev:
        if isinstance(e, dict) and "color" in e and "cal" not in e:
            e = dict(e); c = e.pop("color")
            nm = nearest(c)
            e["cal"] = nm if nm is not None else dict(_UNJ)
        out.append(e)
    return dict(sn, events=out)


_TU_TZ = {"Hawaii": "Pacific/Honolulu", "Shanghai": "Asia/Shanghai"}


def _tu_tz_date(day, text, rec, tzname):
    import datetime as _dt
    from zoneinfo import ZoneInfo
    if not isinstance(rec, bool): return None
    if not rec: return day
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?(am|pm)\s", text or "")
    if not m: return None
    h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0); mi = int(m.group(2) or 0)
    if not (0 <= h < 24 and 0 <= mi < 60): return None
    y, mo, d = map(int, day.split("-"))
    t = _dt.datetime(y, mo, d, h, mi, tzinfo=ZoneInfo(tzname)).astimezone(_dt.timezone(_dt.timedelta(hours=8)))
    return t.date().isoformat()


_TU_WD = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_TU_T = r"\d{1,2}(?::\d{2})?\s?(?:am|pm)?"


def _tu_range(t):
    import datetime as _dt
    if not isinstance(t, str): return None
    t = " ".join(t.split())
    t = re.sub(r"^(?:%s)[a-z]*\.?\s+" % "|".join(_TU_WD), "", t, flags=re.I)
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", t)
    if m and m.group(1).lower() in _TU_MON:
        try: d = _dt.date(int(m.group(3)), _TU_MON[m.group(1).lower()], int(m.group(2)))
        except ValueError: return None
        return (d, d)
    a, sep, b = t.partition(" - ")
    if not sep: return None
    b = b.strip()
    if re.fullmatch(r"\d{1,2},\s*\d{4}", b):
        d2, y2 = [int(x) for x in re.split(r",\s*", b)]; pa = _tu_parse_md(a, y2)
        if not pa: return None
        e = (pa[0], d2, y2)
    else:
        e = _tu_parse_md(b)
        if not e or e[2] is None: return None
        pa = _tu_parse_md(a, e[2])
        if not pa or pa[2] is None: return None
    try:
        s0 = _dt.date(pa[2], pa[0], pa[1]); s1 = _dt.date(e[2], e[0], e[1])
    except ValueError: return None
    if s1 < s0 and not re.search(r"\d{4}.*-", t): s0 = _dt.date(pa[2] - 1, pa[0], pa[1])
    if s1 < s0 or (s1 - s0).days > 62: return None
    return (s0, s1)


def _tu_dsrc_date(ds):
    import datetime as _dt
    if not isinstance(ds, dict) or not isinstance(ds.get("dayText"), str): return None
    t = " ".join(ds["dayText"].split())
    wd = None
    m = re.match(r"^((?:%s)[a-z]*)\.?\s+" % "|".join(_TU_WD), t, flags=re.I)
    if m: wd = _TU_WD.index(m.group(1)[:3].lower()); t = t[m.end():]
    rng = _tu_range(ds.get("rangeText"))
    def inrange(pred):
        if not rng: return None
        c = [rng[0] + _dt.timedelta(days=i) for i in range((rng[1] - rng[0]).days + 1)]
        c = [d for d in c if pred(d)]
        return c[0] if len(c) == 1 else None
    d = None
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})", t)
    if m:
        if m.group(1).lower() not in _TU_MON: return None
        try: d = _dt.date(int(m.group(3)), _TU_MON[m.group(1).lower()], int(m.group(2)))
        except ValueError: return None
    elif re.fullmatch(r"\d{1,2}", t):
        dd = int(t); d = inrange(lambda x: x.day == dd)
    else:
        m = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?=\s|$)", t)
        if not m or m.group(1).lower() not in _TU_MON: return None
        mo, dd = _TU_MON[m.group(1).lower()], int(m.group(2))
        g = ds.get("groupText"); gm = re.fullmatch(r"\s*([A-Za-z]{3})[a-z]*\s+(\d{4})\s*", g) if isinstance(g, str) else None
        if gm and _TU_MON.get(gm.group(1).lower()) == mo:
            try: d = _dt.date(int(gm.group(2)), mo, dd)
            except ValueError: return None
        else: d = inrange(lambda x: x.month == mo and x.day == dd)
    if d is None: return None
    if wd is not None and d.weekday() != wd: return None
    return d.isoformat()


def _tu_dsrc_start(sn, ds, e=None):
    if not isinstance(ds, dict) or ds.get("continued") is True: return False
    if sn.get("view") == "List" and isinstance(ds.get("dayText"), str):
        t = " ".join(ds["dayText"].split())
        t = re.sub(r"^(?:(?:%s)[a-z]*\.?\s+)?[A-Za-z]{3}[a-z]*\.?\s+\d{1,2}\s+" % "|".join(_TU_WD), "", t, count=1, flags=re.I)
        if t.startswith("»"): return False
        return bool(re.match(r"(?i)(?:all day|%s(?:\s*-\s*%s)?)(?:\s|$)" % (_TU_T, _TU_T), t)) and "»" not in t.split(" ")[0:3]
    if sn.get("view") == "Scheduler" and isinstance(e, dict) and isinstance(e.get("text"), str):
        t = " ".join(e["text"].split())
        if t.startswith("»"): return False
        return bool(re.match(r"(?i)%s(?:\s*-\s*%s)?\s+\S" % (_TU_T, _TU_T), t)) and bool(re.match(r"(?i)\d{1,2}(?::\d{2})?\s?(?:am|pm)", t))
    if sn.get("view") != "Agenda" or not isinstance(ds.get("timeText"), str): return False
    t = " ".join(ds["timeText"].split())
    if t.startswith("»"): return False
    if t.endswith("»"): t = t[:-1].strip()
    return bool(re.fullmatch(r"(?i)all day|%s(?:\s*-\s*%s)?" % (_TU_T, _TU_T), t))


def _tu_dsrc_snap(sn):
    ev = sn["events"]; out = []
    for e in ev:
        if not isinstance(e, dict) or "dateSrc" not in e: out.append(e); continue
        e = dict(e); ds = e.pop("dateSrc")
        dd = _tu_dsrc_date(ds) if _tu_dsrc_start(sn, ds, e) else None
        e["date"] = dd if dd else dict(_UNJ)
        out.append(e)
    if all(isinstance(e, dict) and isinstance(e.get("date"), str) and isinstance(e.get("text"), str) for e in out):
        out.sort(key=lambda e: e["date"] + e["text"])
    return dict(sn, events=out)


def _tu_mev_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if isinstance(sn, dict): sn = _tu_ev_cal(sn)
        if isinstance(sn, dict) and isinstance(sn.get("events"), list) and any(isinstance(e, dict) and "dateSrc" in e for e in sn["events"]): return _tu_dsrc_snap(sn)
        if isinstance(sn, dict) and isinstance(sn.get("events"), list) and (isinstance(sn.get("timeDateRelations"), dict) or isinstance(sn.get("gridRowDateRelations"), dict)):
            ev = sn["events"]; ds = _tu_rel_dates(sn, len(ev))
            out = [dict(e, date=(ds[i] if ds[i] is not None else dict(_UNJ))) if isinstance(e, dict) else e for i, e in enumerate(ev)]
            if all(isinstance(e, dict) and isinstance(e.get("date"), str) and isinstance(e.get("text"), str) for e in out):
                out.sort(key=lambda e: e["date"] + e["text"])
            return dict(sn, events=out)
        if not isinstance(sn, dict) or not isinstance(sn.get("events"), list) or not isinstance(sn.get("calendarGrid"), dict): return sn
        ev = sn["events"]
        if not any(isinstance(e, dict) and "dateCellIndex" in e for e in ev): return sn
        ds = _tu_grid_dates(sn["calendarGrid"].get("labels"))
        out = []
        tzn = _TU_TZ.get(sn["calTz"].strip()) if isinstance(sn.get("calTz"), str) else None
        for e in ev:
            if not isinstance(e, dict): out.append(e); continue
            e = dict(e); i = e.pop("dateCellIndex", None)
            if ds is None or not (isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(ds)): e["date"] = dict(_UNJ)
            else: e["date"] = ds[i]
            if "calTz" in sn:
                rec = e.pop("recurring", None)
                if isinstance(e["date"], str):
                    dd = _tu_tz_date(e["date"], e.get("text"), rec, tzn) if tzn else None
                    e["date"] = dd if dd else dict(_UNJ)
            out.append(e)
        if all(isinstance(e, dict) and isinstance(e.get("date"), str) and isinstance(e.get("text"), str) for e in out):
            out.sort(key=lambda e: e["date"] + e["text"])
        return dict(sn, events=out)
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r
_CCSEL = "*norm:cc_sel*"


def cc_sel(v):
    if not isinstance(v, list): return v
    return "".join(v) if all(isinstance(x, str) for x in v) else dict(_UNJ)
_DVTEXTS = "*norm:dv_texts*"
_DVS2 = "*norm:dv_search2*"


def _dv_clean(t):
    t = re.sub(r"[ \t]+", " ", str(t).replace("\u00a0", " "))
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def _dv_search2_res(res):
    def f(sn):
        if not isinstance(sn, dict) or "_search2" not in sn: return sn
        sn = dict(sn); sx = sn.pop("_search2")
        er = sn.get("_readErrors")
        bad = (isinstance(er, dict) and "_search2" in er) or (isinstance(er, list) and any(isinstance(x, dict) and x.get("field") == "_search2" for x in er))
        if bad or (sx is not None and not (isinstance(sx, list) and all(isinstance(q, str) for q in sx))): sn["texts"] = dict(_UNJ); return sn
        if sx is None: return sn
        t = sn.get("texts")
        if isinstance(t, dict) and t.get("__state__"): return sn
        if t is not None and not isinstance(t, list): sn["texts"] = dict(_UNJ); return sn
        sn["texts"] = list(t or []) + ["[搜索] " + _dv_clean(q) for q in sx]
        return sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


_DVRTOTAL = "*norm:dv_route_total*"


def _dv_rtotal_res(res):
    def f(sn):
        if not isinstance(sn, dict) or "_routeTotal" not in sn: return sn
        sn = dict(sn); rv = sn.pop("_routeTotal")
        er = sn.get("_readErrors")
        bad = (isinstance(er, dict) and "_routeTotal" in er) or (isinstance(er, list) and any(isinstance(x, dict) and x.get("field") == "_routeTotal" for x in er))
        if bad or (rv is not None and not isinstance(rv, str)): sn["texts"] = dict(_UNJ); return sn
        if rv is None: return sn
        c = _dv_clean(rv)
        if not c: return sn
        t = sn.get("texts")
        if isinstance(t, dict) and t.get("__state__"): return sn
        if not isinstance(t, list) or "值" not in t: sn["texts"] = dict(_UNJ); return sn
        if c in t: return sn
        i = t.index("值")
        sn["texts"] = list(t[:i + 1]) + [c] + list(t[i + 1:])
        return sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


def dv_texts(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if isinstance(x, str) and x and x not in out: out.append(x)
        elif not isinstance(x, str): return dict(_UNJ)
    return out or None
_ASGNAME = "*norm:as_group_name*"


def as_group_name(v):
    if not isinstance(v, list): return v
    out = []
    for g in v:
        if isinstance(g, dict) and ("name_buttons" in g or "name_editors" in g):
            g = dict(g); nb = g.pop("name_buttons", None) or []; ne = g.pop("name_editors", None) or []
            if not (isinstance(nb, list) and isinstance(ne, list)) or len(nb) > 1 or len(ne) > 1: g["name"] = dict(_UNJ)
            elif nb: g["name"] = nb[0] if isinstance(nb[0], str) else dict(_UNJ)
            elif ne:
                e = ne[0] if isinstance(ne[0], dict) else {}
                vv, ph = e.get("value"), e.get("placeholder")
                g["name"] = vv if isinstance(vv, str) and vv.strip() else (ph if isinstance(ph, str) and ph.strip() else
                            ("" if isinstance(vv, str) and (ph is None or isinstance(ph, str)) else dict(_UNJ)))
            else: g["name"] = None
        out.append(g)
    return out
_QJVIEW = "*norm:qj_view*"


def _qj_view_page_v3(els, extra=None):
    def one(role=None, name=None, prefix=None):
        for e in els:
            if role and e.get("role") != role: continue
            n = e.get("name") or ""
            if name is not None and n != name: continue
            if prefix is not None and not n.startswith(prefix): continue
            return True
        return False
    names = [e.get("name") or "" for e in els]
    dlg = (any(re.match(r"^Select (transfer|asset|account)", n, re.I) and not n.startswith("Select Asset Type") for n in names) and one("button", "Add")) \
        or (one("button", "Expense") and one("button", "Save") and one("button", prefix="Amount")) \
        or (one("text", "Details") and one("button", "Refund")) or one("text", "Asset Details") \
        or any(n.startswith("Select Asset Type") for n in names) or any(re.match(r"^(Add Asset-|Edit Asset)", n) for n in names) \
        or (one("group", "Books") and one("button", "New Book")) or one("button", prefix="Display mode\n") \
        or one("button", "Confirm") or (one("button", "Cancel") and one("button", "OK")) \
        or (one("button", "Save") and one("button", prefix="Amount") and one("edit", prefix="Remark"))
    if dlg: return None
    if one("button", "Back") and one(name="Overviews"): return "stats"
    if one("button", "Back") and one("group", "Search"): return "search"
    if one("button", "Back") and one("group", prefix="Balance\n") and one("button", "Edit"): return "asset_detail"
    if "Add a new bill" in names and one("button", "Statistical Reports"): return "bill"
    if one("button", "Add Asset") and one(prefix="Net Assets"): return "assets"
    if one("group", "Settings") and one(prefix="Theme\n"): return "settings"
    if extra is not None and one("button", "Back"):
        if extra.get("Total Budget前缀", 0) >= 1 or extra.get("Cards组", 0) >= 1 or extra.get("Installment键", 0) >= 1 or extra.get("Savings组", 0) >= 1: return None
        if extra.get("Add Refund前缀", 0) >= 1: return "refund"
    return None


_QJ_VIEW_SIGNS = {
    "页标志": {"返回键": ("button", "Back"), "Overviews": ("text", "Overviews"), "Search组": ("group", "Search"),
             "Balance组": ("group", "Balance\n"), "Edit键": ("button", "Edit"), "Add a new bill": ("text", "Add a new bill"),
             "Statistical Reports键": ("button", "Statistical Reports"), "Add Asset键": ("button", "Add Asset"),
             "Net Assets": ("text", "Net Assets"), "Settings组": ("group", "Settings"), "Theme行": ("text", "Theme\n")},
    "弹层信号": {"选账户标题": ("text", "Select account"), "Add键": ("button", "Add"), "Expense键": ("button", "Expense"),
              "Save键": ("button", "Save"), "Amount键": ("button", "Amount"), "Details": ("text", "Details"),
              "Refund键": ("button", "Refund"), "Asset Details": ("text", "Asset Details"),
              "Select Asset Type": ("text", "Select Asset Type"), "资产编辑标题": ("text", "Edit Asset"),
              "Books组": ("group", "Books"), "New Book键": ("button", "New Book"), "Display mode键": ("button", "Display mode\n"),
              "Confirm键": ("button", "Confirm"), "Cancel键": ("button", "Cancel"), "OK键": ("button", "OK"),
              "Remark框": ("edit", "Remark")},
}


_QJ_VIEW_REFUND = ("Add Refund前缀", "Total Budget前缀", "Cards组", "Installment键", "Savings组")


def _qj_view_signs(v):
    els = []
    for sec, tbl in _QJ_VIEW_SIGNS.items():
        d = v.get(sec)
        if not isinstance(d, dict): return None
        for nm, (role, name) in tbl.items():
            c = d.get(nm)
            if isinstance(c, bool) or not isinstance(c, int) or c < 0: return None
            if c >= 1: els.append({"role": role, "name": name})
    pf = v.get("页标志") or {}
    ex = None
    if all(k in pf for k in _QJ_VIEW_REFUND):
        if not all(isinstance(pf[k], int) and not isinstance(pf[k], bool) and pf[k] >= 0 for k in _QJ_VIEW_REFUND): return None
        ex = {k: pf[k] for k in _QJ_VIEW_REFUND}
    return _qj_view_page_v3(els, ex)


def qj_view(v):
    if isinstance(v, dict) and "页标志" in v and "弹层信号" in v:
        p = _qj_view_signs(v)
        return p if p else dict(_UNJ)
    if not (isinstance(v, dict) and "标志原文" in v): return v
    ve = v.get("可见元素")
    if isinstance(ve, list) and ve and all(isinstance(e, dict) and isinstance(e.get("role"), str) and isinstance(e.get("name"), str) for e in ve):
        p = _qj_view_page_v3(ve)
        if p: return p
    fl = v.get("标志原文")
    if not (isinstance(fl, list) and all(isinstance(x, str) for x in fl)): return dict(_UNJ)
    fl = [re.sub(r"\s+", " ", x).strip() for x in fl]
    pick = any(re.match(r"^Select (transfer|asset|account)", x, re.I) and not x.startswith("Select Asset Type") for x in fl)
    if pick and "Add" in fl: return "bill_editor"
    if not pick and v.get("返回键可见") is False and "Add a new bill" in fl and "Search" in fl: return "bill"
    tabs = v.get("新建页签原文")
    if isinstance(tabs, list) and all(isinstance(x, str) for x in tabs) and set(re.sub(r"\s+", " ", x).strip() for x in tabs) >= {"Expense", "Income", "Transfer"}:
        fee = any(re.match(r"^Fee(\s|$)", x) for x in fl)
        et = v.get("编辑标题原文")
        if fee and isinstance(et, list) and all(isinstance(x, str) for x in et):
            et = [re.sub(r"\s+", " ", x).strip() for x in et]
            if not et: return "bill_editor"
            if len(et) == 1 and re.match(r"^(Edit|Copy)\b", et[0]): return "bill_edit"
    return dict(_UNJ)
_IGPAGE = "*norm:ig_page*"


def ig_page(v):
    if not (isinstance(v, str) and re.match(r"^https?://", v.strip())): return v
    import urllib.parse as _up
    path = _up.urlparse(v.strip()).path or "/"
    pg = path[9:].rstrip("/") if path.startswith("/teacher/") else "site:" + path
    if pg == "gradebook": pg = "home"
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", pg.lower())
_OMNIMSGSTR = "*norm:omni_msgstr*"


def _omni_msgstr_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict) or sn.get("messagesStr") is not None: return sn
        m = sn.get("messages")
        if isinstance(m, list) and all(isinstance(x, str) for x in m): return dict(sn, messagesStr=" ".join(m))
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r
_BOOLBOX = "*norm:bool_box*"


def bool_box(v): return ("[x]" if v else "[ ]") if isinstance(v, bool) else v
_TCCELL = "*norm:tc_cell*"
_TCTRAIL = "*norm:tc_trail_empty*"


def tc_trail_empty(v):
    if isinstance(v, list) and v and isinstance(v[-1], list) and v[-1] and all(isinstance(c, str) and c == "" for c in v[-1]): return v[:-1]
    return v


def tc_cell(v):
    if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, dict) and "selected" in x for x in v):
        if not all(isinstance(x.get("selected"), bool) and isinstance(x.get("text"), str) for x in v): return dict(_UNJ)
        return " / ".join(("*" if x["selected"] else "") + re.sub(r"\s+", " ", x["text"]).strip() for x in v)
    if isinstance(v, dict) and "value" in v:
        if not isinstance(v["value"], str) or not isinstance(v.get("text", ""), str): return dict(_UNJ)
        tx = (v.get("text") or "").replace("\n", " ")
        return (tx + " " if tx else "") + "[" + v["value"] + "]"
    return v


_STLEAF = re.compile(r"^\*norm:st_leaf_text(?::(home))?\*$")


def st_leaf_text(v, home=False):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "text" in x for x in v)): return v
    num = lambda b: isinstance(b, list) and len(b) >= 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b[:2])
    rows = []
    for x in v:
        if not (isinstance(x.get("text"), str) and num(x.get("box"))): return dict(_UNJ)
        t = re.sub(r"[ \t\u00a0]+", " ", x["text"]); t = re.sub(r"\s*\n\s*", "\n", t).strip()
        if t: rows.append((int(math.floor(x["box"][1] / 8 + 0.5)), x["box"][0], t))
    rows.sort(key=lambda r: (r[0], r[1]))
    out = [r[2] for r in rows][:400]
    return [t for t in out if not re.search(r"(ago|just now|yesterday)$", t, re.I)] if home else out


_TUSUBSHOWN = "*norm:tu_subcal_shown*"
_TU_SUBCOL = {"Diary": ("#4770d8", "#b4c5ef"), "Rooms": ("#d8135a", "#efa0bc"), "Team Alpha": ("#cf2424", "#eba6a6"), "Team Beta": ("#542382", "#baa6cc")}


def tu_subcal_shown(v):
    _col = lambda x: x.get("fill") if "fill" in x else (x.get("shown") if isinstance(x.get("shown"), str) and x["shown"].strip().startswith("#") else None)
    if not (isinstance(v, list) and any(isinstance(x, dict) and _col(x) is not None for x in v)): return v
    out = []
    for x in v:
        if isinstance(x, dict) and _col(x) is not None and not isinstance(x.get("shown"), bool):
            x = dict(x); nm = x.get("name"); f = _col(x)
            pair = _TU_SUBCOL.get(re.sub(r"\s+", " ", nm).strip()) if isinstance(nm, str) else None
            fc = f.strip().lower() if isinstance(f, str) else None
            x["shown"] = True if pair and fc == pair[0] else (False if pair and fc == pair[1] else dict(_UNJ))
        out.append(x)
    return out


_DROPEMPTY2 = "*norm:drop_empty_both*"


def drop_empty_both(v):
    return [x for x in v if x != ""] if isinstance(v, list) else v


_TUSETFORM = "*norm:tu_set_form*"
_TU_SETKEY = {"Name": "name"}
_TU_SETSKIP = {"Type", "Active"}


def tu_set_form(v):
    if not isinstance(v, list): return v
    if not v: return {}
    out = {}
    for x in v:
        if not (isinstance(x, dict) and isinstance(x.get("label"), str)): return dict(_UNJ)
        if re.sub(r"\s+", " ", x["label"]).strip() in _TU_SETSKIP: continue
        k = _TU_SETKEY.get(re.sub(r"\s+", " ", x["label"]).strip())
        if k is None: return dict(_UNJ)
        if "checked" in x: out[k] = ("true" if x["checked"] else "false") if isinstance(x["checked"], bool) else dict(_UNJ)
        else: out[k] = x.get("value") if isinstance(x.get("value"), str) else dict(_UNJ)
    return out


_KSROWSORT = "*norm:rows_by_name*"


def rows_by_name(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in v)): return v
    return sorted(v, key=lambda x: x["name"])


_NLDROP2 = "*norm:nl_drop_both*"


def nl_drop_both(v):
    return re.sub(r"[ \t]*\n[ \t]*", "", v) if isinstance(v, str) else v


_NLSOFT2 = "*norm:nl_soft_both*"


def nl_soft_both(v):
    if not isinstance(v, str): return v
    v = re.sub(r"(?<=[a-z,;])[ \t]*\n[ \t]*(?=[a-z])", " ", v)
    return re.sub(r"[ \t]*\n[ \t]*", "", v)


_TTINDENT = "*norm:tt_row_indents*"


def tt_row_indents(v):
    if not (isinstance(v, dict) and "list_box" in v and isinstance(v.get("rows"), list)): return v
    lb = v["list_box"]
    num = lambda b: isinstance(b, list) and len(b) >= 1 and isinstance(b[0], (int, float)) and not isinstance(b[0], bool)
    if not num(lb): return dict(_UNJ)
    out = []
    for r in v["rows"]:
        if not (isinstance(r, dict) and isinstance(r.get("title"), str) and num(r.get("title_box"))): return dict(_UNJ)
        d = r["title_box"][0] - lb[0]
        out.append({"title": re.sub(r"\s+", " ", r["title"]).strip(), "indent": int(d) if float(d).is_integer() else d})
    return out


_EVNCAL = "*norm:evn_cal_events*"


def evn_cal_events(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    return sorted([x.strip() or "(No title)" for x in v], key=lambda t: t.encode("utf-16-be"))


_BBSTATE = "*norm:bb_state*"


def bb_state(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    return " ".join(sorted(w for x in v for w in x.split()))


_BBSCALE = "*norm:bb_scale*"


def bb_scale(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "selected" in x for x in v)): return v
    if not all(isinstance(x.get("selected"), bool) and isinstance(x.get("text"), str) for x in v): return dict(_UNJ)
    on = [x["text"].strip() for x in v if x["selected"]]
    return on[0] if len(on) == 1 else dict(_UNJ)


_BBDATES = "*norm:bb_dates*"


def _bb_box(b): return isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)


def _bb_dates_snap(sn):
    if not isinstance(sn, dict) or not isinstance(sn.get("rows"), list): return sn
    g = sn.get("gantt")
    ax = g.get("axis") if isinstance(g, dict) else None
    if ax is None: return sn
    rows = [dict(r) if isinstance(r, dict) else r for r in sn["rows"]]
    def setall(v):
        for r in rows:
            if isinstance(r, dict): r["start"], r["end"] = (dict(v), dict(v)) if isinstance(v, dict) else (v, v)
    ok = (isinstance(ax, dict) and isinstance(ax.get("mode"), bool) and _bb_box(ax.get("viewport"))
          and isinstance(ax.get("month"), list) and isinstance(ax.get("days"), list) and isinstance(ax.get("bars"), list)
          and all(isinstance(m, dict) and isinstance(m.get("text"), (str, type(None))) and _bb_box(m.get("box")) for m in ax["month"])
          and all(isinstance(d, dict) and isinstance(d.get("text"), str) and _bb_box(d.get("box")) for d in ax["days"])
          and all(isinstance(b, dict) and isinstance(b.get("row"), int) and _bb_box(b.get("box")) for b in ax["bars"]))
    if not ok: setall(_UNJ); return dict(sn, rows=rows)
    if not ax["mode"]: setall(None); return dict(sn, rows=rows)
    vl, vr = ax["viewport"][0], ax["viewport"][2]
    def day_of(x):
        for d in ax["days"]:
            if abs(d["box"][0] - x) < 2:
                L = d["box"][0]
                ms = [m for m in ax["month"] if m["box"][0] <= L < m["box"][2]]
                mm = re.match(r"^(\d{4})年(\d{1,2})月$", re.sub(r"\s+", "", ms[0]["text"])) if len(ms) == 1 and isinstance(ms[0]["text"], str) else None
                dd = re.match(r"^\d{1,2}$", d["text"].strip())
                ym = (int(mm.group(1)), int(mm.group(2))) if mm else None
                if ym is None and len(ms) == 1 and ms[0]["text"] is None and dd:
                    import calendar as _cal
                    b0 = ms[0]["box"]
                    for m2 in ax["month"]:
                        if m2 is ms[0] or not isinstance(m2.get("text"), str): continue
                        m3 = re.match(r"^(\d{4})年(\d{1,2})月$", re.sub(r"\s+", "", m2["text"]))
                        if not m3: continue
                        y2, mo2 = int(m3.group(1)), int(m3.group(2))
                        if abs(m2["box"][0] - b0[2]) <= 2: ym = (y2 - 1, 12) if mo2 == 1 else (y2, mo2 - 1); break
                        if abs(m2["box"][2] - b0[0]) <= 2: ym = (y2 + 1, 1) if mo2 == 12 else (y2, mo2 + 1); break
                    if ym and not (1 <= int(d["text"].strip()) <= _cal.monthrange(ym[0], ym[1])[1]): ym = None
                if not (ym and dd): return dict(_UNJ)
                return "%d-%02d-%02d" % (ym[0], ym[1], int(d["text"].strip()))
        return None
    bars = {}
    for b in ax["bars"]: bars.setdefault(b["row"], []).append(b["box"])
    for i, r in enumerate(rows):
        if not isinstance(r, dict): continue
        bx = bars.get(i)
        if not bx: r["start"] = r["end"] = None; continue
        if len(bx) > 1: r["start"], r["end"] = dict(_UNJ), dict(_UNJ); continue
        L, R = bx[0][0], bx[0][2]
        if not (R > max(0, vl) + 1 and L < vr - 1): r["start"] = r["end"] = None; continue
        cut_l, cut_r = L <= vl + 1, R >= vr - 1
        r["start"] = dict(_UNJ) if cut_l else day_of(L)
        r["end"] = dict(_UNJ) if cut_r else day_of(L + int(R - L) - 24)
    return dict(sn, rows=rows)


def _bb_dates_res(res):
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = _bb_dates_snap(res.get("snap0"))
    r["per_step"] = [dict(p, snap=_bb_dates_snap(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_TTFSTATE, _TTFIDLE, _TTFMODE = "*norm:tt_focus_state*", "*norm:tt_focus_idle*", "*norm:tt_focus_mode*"
_TTPAGE = "*norm:tt_page*"


def tt_page(v):
    if not (isinstance(v, dict) and ("pomodoro" in v or "focus_window" in v)): return v
    fw, po = v.get("focus_window"), v.get("pomodoro")
    if fw is True: return "focus_window"
    if fw is not False: return dict(_UNJ)
    if po is True: return "focus"
    if po is False: return "main"
    return dict(_UNJ)


def tt_focus_state(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    return {("Start",): "idle", ("Pause",): "running", ("Continue", "End"): "paused"}.get(tuple(v))


def _tt_idle_val(v):
    if not (isinstance(v, dict) and "digits" in v and "timer_box" in v and "actions" in v): return v, False
    tb, acts, dg = v.get("timer_box"), v.get("actions"), v.get("digits")
    if not (isinstance(acts, list) and all(isinstance(x, str) for x in acts)): return dict(_UNJ), True
    if acts != ["Start"]: return None, True
    ok4 = lambda b: isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b)
    if not (ok4(tb) and isinstance(dg, list) and all(isinstance(d, dict) and isinstance(d.get("text"), str) and ok4(d.get("box")) for d in dg)): return dict(_UNJ), True
    l, t, r, b = tb
    keep = sorted([d for d in dg if re.fullmatch(r"\d{1,3}|:", d["text"]) and l <= d["box"][0] < d["box"][2] <= r and t + 75 <= d["box"][1] < d["box"][3] <= t + 190],
                  key=lambda d: d["box"][0])
    val = "".join(d["text"] for d in keep)
    return (val if len(keep) == 3 and re.fullmatch(r"\d{1,3}:\d{2}", val) else None), True


def tt_focus_idle(v):
    if isinstance(v, dict) and 'floating_digits' in v:
        from tt_floating_projection import tt_floating_idle
        return tt_floating_idle(v)
    x, hit = _tt_idle_val(v)
    return x if hit else v


def tt_focus_mode(v):
    x, hit = _tt_idle_val(v)
    if not hit: return v
    if isinstance(x, dict): return x
    return None if x is None else ("Stopwatch" if x == "00:00" else "Pomo")


_NONEUNJ = "*norm:none_unj*"


def none_unj(v): return [dict(_UNJ) if x is None else x for x in v] if isinstance(v, list) else v


_ASHEAD = "*norm:as_header*"


def as_header(v):
    if isinstance(v, str): return re.sub(r"\s+", " ", v).strip() or None
    if not isinstance(v, list): return v
    if not v: return None
    if not isinstance(v[0], str): return dict(_UNJ)
    return re.sub(r"\s+", " ", v[0]).strip() or None


_BBKIND = "*norm:bb_kind*"


def bb_kind(v):
    if not isinstance(v, list): return v
    out = []
    for r in v:
        if isinstance(r, dict) and "folderIcon" in r and "kind" not in r:
            r = dict(r); fi = r.pop("folderIcon")
            r["kind"] = ("folder" if fi else "task") if isinstance(fi, bool) else dict(_UNJ)
        out.append(r)
    return out


_BBDLG = "*norm:bb_dialog*"


def bb_dialog(v):
    if not isinstance(v, list): return v
    if not v: return None
    cl = lambda t: re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
    out = []
    for x in v:
        if isinstance(x, str): out.append(cl(x))
        elif isinstance(x, dict):
            y = bb_cell(x)
            out.append(y if isinstance(y, str) else None)
        else: out.append(None)
    if any(y is None for y in out): return dict(_UNJ, partial=out)
    return "\n---\n".join(out)
_MLLINES = "*norm:ml_lines*"


def ml_lines(v):
    if not isinstance(v, list): return v
    v = [dict(x, **{k: _ml_cc(x[k].get("text"), x[k]["commentCount"]) for k in ("from", "to") if isinstance(x.get(k), dict) and "commentCount" in x[k]}) if isinstance(x, dict) else x for x in v]
    v = [dict(x, **{k: _ml_one(x[k]) for k in ("from", "to") if isinstance(x.get(k), str)}) if isinstance(x, dict) else x for x in v]
    if not all(isinstance(x, dict) and all(x.get(k) is None or isinstance(x.get(k), str) for k in ("from", "to")) for x in v): return dict(_UNJ)
    key = lambda x: ((x.get("from") or "") + ">" + (x.get("to") or "")).encode("utf-16-be")
    v = sorted(v, key=key)
    for a, b in zip(v, v[1:]):
        if key(a) == key(b) and a != b: return dict(_UNJ)
    return v
_TUFMT = "*norm:tu_format*"


def tu_format(v):
    if not (isinstance(v, dict) and isinstance(v.get("formatEffects"), dict)): return v
    fe = v["formatEffects"]; v = dict(v)
    if v.get("format") is not None: return v
    h, ls, b = fe.get("horizontalLines", 0), fe.get("numberedLists", []), fe.get("boldPressed", False)
    if not (isinstance(h, int) and not isinstance(h, bool) and h >= 0 and isinstance(ls, list) and all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in ls) and isinstance(b, bool)):
        v["format"] = dict(_UNJ); return v
    if v.get("description") == "" and "bulletPressed" in fe:
        bp = fe["bulletPressed"]
        if bp is True: v["format"] = ["ul", "li"]; return v
        if not isinstance(bp, bool): v["format"] = dict(_UNJ); return v
    bs = fe.get("blockStyle")
    if isinstance(bs, str) and v.get("description") == "":
        m = re.fullmatch(r"\s*(?:Header|Heading)\s*([1-6])\s*", bs)
        v["format"] = ["h%s" % m.group(1)] if m else ([] if bs.strip() == "Paragraph" else dict(_UNJ))
        return v
    hd = fe.get("headings", [])
    if not (isinstance(hd, list) and all(isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 6 for x in hd)):
        v["format"] = dict(_UNJ); return v
    kinds = [k for k, on in (("hr", h > 0), ("ol", bool(ls)), ("b", b), ("h", bool(hd))) if on]
    if len(kinds) != 1: v["format"] = dict(_UNJ)
    elif kinds[0] == "h": v["format"] = ["h%d" % x for x in hd]
    elif kinds[0] == "hr": v["format"] = ["hr"] * h
    elif kinds[0] == "ol": v["format"] = [t for n in ls for t in (["ol"] + ["li"] * n)]
    else: v["format"] = ["strong"]
    return v
_TFHOME = "*norm:tf_home*"


def tf_home(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    return [" / ".join(l.strip() for l in x.split("\n") if l.strip()) for x in v]
_ASNAMES = "*norm:as_names_groups*"


def _as_names_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        g = sn.get("groups")
        if not (isinstance(g, list) and g and all(isinstance(x, dict) and isinstance(x.get("tasks"), list) for x in g)): return sn
        nm = []
        for x in g:
            for t in x["tasks"]:
                n = t.get("name") if isinstance(t, dict) else None
                if not isinstance(n, str): return sn
                nm.append(n)
        sn = dict(sn)
        if sn.get("names") is None: sn["names"] = nm
        if sn.get("nameStr") is None: sn["nameStr"] = "\n".join(nm)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r
_MCDOC = "*norm:mc_doc*"
_MC_KINDS = ("math", "frac", "sqrt", "pow", "int", "sum", "lim", "matrix", "cases", "table", "overarrow", "overbrace", "underbrace",
             "overarc", "widehat", "arrow", "delim", "over", "under", "checkbox", "image", "bracket", "text", "link", "box")
_MC_DECO_K = ("int", "sum", "lim", "arrow", "delim", "bracket")
_MC_ROWS_K = ("matrix", "cases", "table")


def _mc_lin(seq):
    if not isinstance(seq, list): return None
    out = ""
    for it in seq:
        if isinstance(it, str): out += it.replace("\u00a0", " ")
        elif isinstance(it, dict):
            if it.get("br") is True:
                if out: out += " \u23ce "
            elif it.get("empty") is True: out += "\u25a2"
            elif "k" in it:
                x = _mc_comp(it)
                if x is None: return None
                out += x
            else: return None
        else: return None
    return out


def _mc_comp(nd):
    if not isinstance(nd, dict): return None
    k = nd.get("k")
    if not (isinstance(k, str) and k in _MC_KINDS): return None
    if "rows" in nd:
        if k not in _MC_ROWS_K or not isinstance(nd["rows"], list): return None
        rs = []
        for r in nd["rows"]:
            if not isinstance(r, list): return None
            cs = []
            for c in r:
                x = _mc_lin(c)
                if x is None: return None
                cs.append(x.strip())
            rs.append(" & ".join(cs))
        op, cl = nd.get("open"), nd.get("close")
        if not all(x is None or isinstance(x, str) for x in (op, cl)): return None
        return "%s(%s%s%s)" % (k, (op or "").strip(), " \\\\ ".join(rs), (cl or "").strip())
    deco = ""
    if "deco" in nd:
        if k not in _MC_DECO_K: return None
        d = _mc_lin(nd["deco"])
        if d is None: return None
        if d.strip(): deco = "<%s>" % d.strip()
    if "slots" in nd:
        if not isinstance(nd["slots"], list): return None
        ps = []
        for sl in nd["slots"]:
            x = _mc_lin(sl)
            if x is None: return None
            ps.append(x.strip())
        return "%s%s(%s)" % (k, deco, "|".join(ps))
    if "lin" in nd:
        x = _mc_lin(nd["lin"])
        if x is None: return None
        return "%s%s(%s)" % (k, deco, x.strip())
    return None


def _mc_w(x):
    m = re.match(r"^[+-]?\d+", str(x or "").strip()); return int(m.group()) if m else 0


def _mc_style(d, r):
    o = []
    if _mc_w(d.get("own_font_weight")) >= 600 and _mc_w(r.get("own_font_weight")) < 600: o.append("b")
    if d.get("own_font_style") == "italic" and r.get("own_font_style") != "italic": o.append("i")
    dec = d.get("own_text_decoration_line") or ""
    if "underline" in dec: o.append("u")
    if "line-through" in dec: o.append("s")
    for k, pf in (("own_font_size", "size="), ("own_color", "color=")):
        if d.get(k) != r.get(k): o.append(pf + str(d.get(k)))
    bg = d.get("own_background_color")
    if bg and bg not in ("rgba(0, 0, 0, 0)", "transparent"): o.append("bg=" + bg)
    if d.get("own_font_family") != r.get("own_font_family"): o.append("font=" + str(d.get("own_font_family") or "").split(",")[0].replace('"', "").replace("'", "").strip())
    if d.get("own_vertical_align") in ("super", "sub"): o.append(d["own_vertical_align"])
    return " ".join(o)


def mc_doc(v):
    if not (isinstance(v, dict) and isinstance(v.get("行"), list) and isinstance(v.get("根样式"), dict)): return v
    root, out = v["根样式"], []
    for ln in v["行"]:
        if not (isinstance(ln, dict) and isinstance(ln.get("段"), list)): out.append(dict(_UNJ)); continue
        pf = ln.get("prefix")
        ln = dict(ln, 段=[({"类型": "数学", "线性": g[1]} if (isinstance(g, list) and len(g) == 2 and g[0] == "$" and isinstance(g[1], str)) else g) for g in ln["段"]])
        if any(not isinstance(g, dict) or (g.get("类型") != "文字" and not (g.get("类型") == "数学" and (isinstance(g.get("构件"), dict) or isinstance(g.get("线性"), str)))) for g in ln["段"]):
            out.append({"align": ln.get("text_align"), "prefix": ((pf.replace("\u00a0", " ").strip() or None) if isinstance(pf, str) else None), "segs": dict(_UNJ)}); continue

        r = {"align": ln.get("text_align"), "prefix": ((pf.replace("\u00a0", " ").strip() or None) if isinstance(pf, str) else None), "segs": []}
        bad = False
        for g in ln["段"]:
            if g.get("类型") == "数学":
                x = g["线性"].strip() if isinstance(g.get("线性"), str) else _mc_comp(g["构件"])
                if x is None: bad = True; break
                r["segs"].append(["$", x]); continue
            t = g.get("原文"); st = g.get("自身样式")
            if not isinstance(t, str) or not isinstance(st, dict): bad = True; break
            t = t.replace("\u00a0", " ")
            if t == "": continue
            k = _mc_style(st, root); last = r["segs"][-1] if r["segs"] else None
            if last and last[0] != "$" and last[1] == k: last[0] += t
            else: r["segs"].append([t, k])
        out.append(dict(_UNJ) if bad else r)
    return out
_DVSEARCH = "*norm:dv_search*"


def dv_search(v):
    if not (isinstance(v, dict) and "filters" in v): return v
    cl = lambda t: re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
    v = dict(v)
    if isinstance(v.get("query"), str): v["query"] = cl(v["query"])
    fs = v.get("filters")
    if isinstance(fs, list):
        out = []
        for x in fs:
            if isinstance(x, str):
                if cl(x): out.append(cl(x))
            elif isinstance(x, dict) and isinstance(x.get("text"), str):
                t = cl(x["text"])
                if not t: continue
                if "selected" in x and not isinstance(x["selected"], bool): return dict(_UNJ)
                out.append(t + (" [x]" if x.get("selected") else ""))
            else: return dict(_UNJ)
        v["filters"] = out
    return v
_TUVBODY = "*norm:tu_viewer_body*"
_TU_VSKIP = re.compile(r"^(Edit|Print|Share|Show Changes|Show|Upload|Created .*)$")


def tu_viewer_body(v):
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        v = "\n".join(v)
    if not isinstance(v, str): return v
    t = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", v)).strip()
    return [l for l in t.split("\n") if not _TU_VSKIP.match(l)][:24]
_TTACT, _TTACTS = "*norm:tt_active*", "*norm:tt_active_str*"
_TT_LIFE = {"Completed", "Won't Do", "Completed & Won't Do", "Completed & Won\u2019t Do"}


def tt_active(v):
    if not (isinstance(v, dict) and isinstance(v.get("headers"), list) and isinstance(v.get("rows"), list)): return v
    ok = lambda b: isinstance(b, list) and len(b) >= 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b[:2])
    if not all(isinstance(r, dict) and isinstance(r.get("title"), str) and ok(r.get("box")) for r in v["rows"]): return dict(_UNJ)
    hs = [h["box"][1] for h in v["headers"] if isinstance(h, dict) and isinstance(h.get("text"), str) and re.sub(r"\s+", " ", h["text"]).strip() in _TT_LIFE and ok(h.get("box"))]
    return [re.sub(r"\s+", " ", r["title"]).strip() for r in v["rows"] if not any(y < r["box"][1] for y in hs)]


def tt_active_str(v):
    a = tt_active(v)
    return "\n".join(a) if isinstance(a, list) and a is not v else a
_QJ464 = "*norm:qj_464*"
_QJ464_LEAF = re.compile(r"^(bill_days/\d+/items/\d+/(kind|category|amount|asset|note)|bill_days/\d+/totals(/\d+)?|asset_rows/\d+/balance|bill_(expense|income|balance)|assets_(net|total|debt)|asset_groups/\d+/total|asset_balance|asset_bills/\d+/(kind|category|amount|asset|note)|search_results/\d+/(kind|category|amount|asset|note|header(/\d+)?)|bill_detail/(amount|category|account|note)|editor/(transfer_from|transfer_to|full_balance)|settings_values/Base currency|stats_(expense|income|balance))$")


def _qj_amt(x):
    if x is None: return None
    x = str(x).strip(); x = re.sub(r"\bminus\s+", "-", x); return re.sub(r"\s*yuan$", "", x)


def _qj_parts(n): return [x.strip() for x in (n or "").split("\uff0c")]


def _qj_lines(n): return [x.strip() for x in (n or "").split("\n")]


def _qj_bill_item(name):
    P = _qj_parts(name); head = P[0]
    m = re.match(r"^(\S+)\s+(?:(.*?)\s+)?(minus\s+)?([\d.,]+)\s*yuan$", head)
    it = {"kind": None, "category": None, "amount": None, "asset": None, "note": None, "extra": []}
    if m: it["kind"] = m.group(1); it["category"] = m.group(2); it["amount"] = ("-" if m.group(3) else "") + m.group(4)
    else: it["kind"] = head.split(" ", 1)[0]; it["extra"].append(head)
    for q in P[1:]:
        if q.startswith("Asset "): it["asset"] = q[6:]
        elif q.startswith("Note "): it["note"] = q[5:]
        else: it["extra"].append(_qj_amt(q))
    if not it["extra"]: del it["extra"]
    return it


def _qj_item_proj(it):
    if not isinstance(it, dict): return it
    it = dict(it)
    for k in ("kind", "category", "amount", "asset", "note"):
        if isinstance(it.get(k), str) and re.match(r"^(Expense|Income|Transfer|Refund|Reimb)\b", it[k]): it[k] = _qj_bill_item(it[k]).get(k)
    return it


def _qj464_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        bd = sn.get("bill_days")
        if isinstance(bd, list):
            nb = []
            for d in bd:
                if isinstance(d, dict):
                    d = dict(d)
                    if isinstance(d.get("totals"), str): d["totals"] = [_qj_amt(x) for x in _qj_parts(d["totals"])[1:]]
                    if isinstance(d.get("items"), list): d["items"] = [_qj_item_proj(i) for i in d["items"]]
                nb.append(d)
            sn["bill_days"] = nb
        if isinstance(sn.get("asset_bills"), list): sn["asset_bills"] = [_qj_item_proj(i) if not (isinstance(i, dict) and "header" in i) else i for i in sn["asset_bills"]]
        if isinstance(sn.get("search_results"), list):
            sn["search_results"] = [({"header": [_qj_amt(q) for q in _qj_parts(i["header"])]} if isinstance(i, dict) and isinstance(i.get("header"), str) else (_qj_item_proj(i) if isinstance(i, dict) and "header" not in i else i)) for i in sn["search_results"]]
        for fld, pre, key in (("asset_groups", "Total ", "total"), ("asset_rows", "Balance ", "balance")):
            if isinstance(sn.get(fld), list):
                out = []
                for r in sn[fld]:
                    if isinstance(r, dict) and isinstance(r.get(key), str):
                        P = _qj_parts(r[key]); r = dict(r)
                        r[key] = _qj_amt(P[1][len(pre):]) if len(P) >= 2 and P[1].startswith(pre) else dict(_UNJ)
                    out.append(r)
                sn[fld] = out
        for k in ("Expense", "Income", "Balance"):
            x = sn.get("bill_" + k.lower())
            if isinstance(x, str) and x.startswith(k + "\n"): sn["bill_" + k.lower()] = _qj_amt(_qj_lines(x)[1]) if len(_qj_lines(x)) > 1 else None
        for fld, pre in (("assets_net", "Net Assets"), ("assets_total", "Total assets"), ("assets_debt", "Total debt")):
            x = sn.get(fld)
            if isinstance(x, str) and x.startswith(pre):
                P = _qj_parts(x); sn[fld] = _qj_amt(P[1]) if len(P) > 1 else None
        for _sk in ("search_expense", "search_income", "search_balance"):
            _sv = sn.get(_sk)
            if isinstance(_sv, str): sn[_sk] = _qj_amt(_sv)
        ab = sn.get("asset_balance")
        if isinstance(ab, str): sn["asset_balance"] = _qj_amt(_qj_lines(ab)[1]) if ab.startswith("Balance\n") and len(_qj_lines(ab)) > 1 else dict(_UNJ)
        dl = sn.get("debt_lent")
        if isinstance(dl, str) and dl.startswith("Total Lent Out\n"): sn["debt_lent"] = _qj_amt(_qj_lines(dl)[1]) if len(_qj_lines(dl)) > 1 else dict(_UNJ)
        bdt = sn.get("bill_detail")
        if isinstance(bdt, dict):
            bdt = dict(bdt)
            if isinstance(bdt.get("amount"), str) and bdt["amount"].startswith("Amount\uff0c"): bdt["amount"] = _qj_amt(bdt["amount"].split("\uff0c", 1)[1])
            if isinstance(bdt.get("category"), str) and bdt["category"].startswith("Category\n"): bdt["category"] = _qj_lines(bdt["category"])[1]
            if isinstance(bdt.get("account"), str) and re.match(r"^(Expense|Income|Transfer.*|Refund.*) Account\n", bdt["account"]): bdt["account"] = _qj_lines(bdt["account"])[1]
            if isinstance(bdt.get("note"), str) and bdt["note"].startswith("Note "): bdt["note"] = bdt["note"][5:]
            sn["bill_detail"] = bdt
        ed = sn.get("editor")
        if isinstance(ed, dict):
            ed = dict(ed)
            for side in ("transfer_from", "transfer_to"):
                n = ed.get(side)
                if isinstance(n, str) and re.match(r"^Transfer (From|To) Account\uff0c", n):
                    val = n.split("\uff0c", 1)[1]; ed[side] = None if val == n.split("\uff0c")[0] else val
            n = ed.get("full_balance")
            if isinstance(n, str) and n.startswith("Use full balance\uff0c"): ed["full_balance"] = _qj_amt(n.split("\uff0c", 1)[1])
            sn["editor"] = ed
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_MCROWS = "*norm:mc_rows*"


def mc_rows(v):
    if not (isinstance(v, list) and v and all(isinstance(r, dict) and "值" in r for r in v)): return v
    out = []
    for r in v:
        lab, vs = r.get("标签原文"), r.get("值")
        if not isinstance(vs, list): return dict(_UNJ)
        vals = []
        for x in vs:
            if not (isinstance(x, dict) and x.get("来源") in ("输入", "文字") and isinstance(x.get("原值"), str)): return dict(_UNJ)
            if x["来源"] == "输入": vals.append(x["原值"])
            else:
                t = x["原值"].replace("\u00a0", " ").strip()
                if t: vals.append(t)
        out.append([lab.replace("\u00a0", " ").strip() if isinstance(lab, str) else dict(_UNJ), vals])
    return out


_WFCOL = "*norm:wf_col*"


def wf_col(v):
    if not (isinstance(v, dict) and "expanded" in v): return v
    return (not v["expanded"]) if isinstance(v["expanded"], bool) else dict(_UNJ)


_WFFMT = "*norm:wf_fmt*"
_WF_MONO = re.compile(r"(?i)\b(monospace|menlo|monaco|consolas|courier|andale mono|[a-z ]*mono)\b")


def _wf_bg_blank(c):
    m = re.fullmatch(r"\s*rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)\s*", c or "")
    if not m: return None
    r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3)); al = float(m.group(4)) if m.group(4) is not None else 1.0
    return al == 0 or (r, g, b) == (255, 255, 255)


def _wf_board(k):
    if not (isinstance(k, list) and len(k) >= 2): return False
    a, b = k[0], k[1]
    ok = lambda x: isinstance(x, (list, tuple)) and len(x) == 4 and all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in x)
    if not (ok(a) and ok(b)): return False
    return abs(a[1] - b[1]) < 6 and abs(a[0] - b[0]) > 60


def wf_fmt(v):
    if v is None: return dict(_UNJ)
    if isinstance(v, dict) and "kids" in v and _wf_board(v.get("kids")): return "board"
    if not (isinstance(v, dict) and isinstance(v.get("style"), dict)): return v if not isinstance(v, dict) else dict(_UNJ)
    st = v["style"]; ff, bg = st.get("font_family"), st.get("background_color")
    if not (isinstance(ff, str) and isinstance(bg, str)): return dict(_UNJ)
    blank = _wf_bg_blank(bg)
    if blank is False and _WF_MONO.search(ff): return "code-block"
    return dict(_UNJ)


_MCDOCTEXT = "*norm:mc_doctext*"


def mc_doctext(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if not (isinstance(x, dict) and set(x) == {"prefix", "text"}): out.append(x); continue
        pf, t = x["prefix"], x["text"]
        if not isinstance(t, str) or not (pf is None or isinstance(pf, str)): out.append(dict(_UNJ)); continue
        pf = None if pf is None else pf.replace("\u00a0", " ")
        if pf is None or pf == "": s2 = t
        elif re.search(r"\s$", pf): s2 = pf + t
        else: out.append(dict(_UNJ)); continue
        out.append(re.sub(r"\s*\n\s*", " ", s2.replace("\u00a0", " ")).strip())
    return out


_EVNLHT = "*norm:evn_lh_title*"


def evn_lh_title(v):
    if not isinstance(v, dict): return v
    if set(v) != {"text", "subCount", "leafCount"}: return dict(_UNJ)
    t, sc, lc = v["text"], v["subCount"], v["leafCount"]
    if not (isinstance(t, str) and (sc is None or isinstance(sc, str)) and (lc is None or isinstance(lc, str))): return dict(_UNJ)
    t = re.sub(r"\s+", " ", t).strip()
    if sc is None and lc is not None:
        lc = re.sub(r"\s+", " ", lc).strip()
        if re.fullmatch(r"\d+", lc) and t.endswith(lc): t = t[:-len(lc)].strip()
    return t


_BBTRAIL = "*norm:bb_trail*"


def bb_trail(v):
    if not isinstance(v, list): return v
    def _empty(c):
        if c == "": return True
        if isinstance(c, dict):
            try: return bb_cell(c) == ""
            except Exception: return False
        return False
    out = []
    for g in v:
        if not isinstance(g, list): out.append(g); continue
        rows = []
        for r in g:
            if isinstance(r, list):
                r = list(r)
                while r and _empty(r[-1]): r.pop()
            rows.append(r)
        out.append(rows)
    return out


_MCCHECKS = "*norm:mc_checks*"


def mc_checks(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if not (isinstance(x, dict) and {"标签原文", "勾选原值", "文字颜色"} <= set(x)): out.append(x); continue
        lb, on, col = x["标签原文"], x["勾选原值"], x["文字颜色"]
        if not (isinstance(lb, str) and isinstance(on, bool)): out.append(dict(_UNJ)); continue
        r = [lb.replace("\u00a0", " ").strip(), on]
        m = re.match(r"rgba?\((\d+), (\d+), (\d+)", col) if isinstance(col, str) else None
        if not m: r.append(dict(_UNJ))
        elif (int(m.group(1)) + int(m.group(2)) + int(m.group(3))) / 3 > 180: r.append("disabled")
        out.append(r)
    return out


_EVNSET = "*norm:evn_settings*"
_EVN_TM = re.compile(r"\b(just now|a few (seconds|minutes) ago|an? (minute|hour) ago|\d+ (seconds|minutes|hours) ago|yesterday|today)\b", re.I)
_EVN_ED = re.compile(r"\bEdited (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}(, \d{4})?\b")


def _evn_tnorm(t):
    t = _EVN_ED.sub("Edited <time>", _EVN_TM.sub("<time>", t))
    return re.sub(r"\bourtest\d{3}\b", "<user>", re.sub(r"\bour_test_\d{3}(@163\.com)?\b", "<user>", t, flags=re.I), flags=re.I)


def evn_settings(v):
    if not (isinstance(v, dict) and "dialogs" in v): return v
    if set(v) != {"dialogs", "tab"}: return dict(_UNJ)
    ds, tab = v["dialogs"], v["tab"]
    if not isinstance(ds, list) or not (tab is None or isinstance(tab, str)): return dict(_UNJ)
    for d in ds:
        if not (isinstance(d, dict) and set(d) == {"title", "text", "inputs"}): return dict(_UNJ)
        ti, tx = d["title"], d["text"]
        if not ((ti is None or isinstance(ti, str)) and (tx is None or isinstance(tx, str))): return dict(_UNJ)
        ti = re.sub(r"\s+", " ", ti).strip() if isinstance(ti, str) else None
        tx = _evn_tnorm(re.sub(r"\s+", " ", tx).strip()) if isinstance(tx, str) else None
        head = (ti or tx or "")[:40]
        if not re.search(r"(^|\s)settings\b", head, re.I): continue
        if not isinstance(d["inputs"], list): return dict(_UNJ)
        vals = {}
        for x in d["inputs"]:
            if not (isinstance(x, dict) and set(x) == {"name", "value"}): return dict(_UNJ)
            nm = x["name"]
            if nm is None or nm == "": continue
            if not isinstance(nm, str): return dict(_UNJ)
            k, n = nm, 2
            while k in vals: k = "%s #%d" % (nm, n); n += 1
            vals[k] = x["value"]
        return {"tab": re.sub(r"\s+", " ", tab).strip() if isinstance(tab, str) else None, "values": vals}
    return None


_WFMARKS = "*norm:wf_marks*"
_WF_MK = {"bold": "b", "italic": "i", "underline": "u", "strike": "s", "code": "code", "link": "link", "b": "b", "i": "i", "u": "u", "s": "s"}


def wf_marks(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v) or "color" in v or any(x not in _WF_MK for x in v): return dict(_UNJ)
    return sorted({_WF_MK[x] for x in v})


_MLUNSORTED = "*norm:ml_unsorted*"


def ml_unsorted(v):
    if not (isinstance(v, dict) and "button" in v and "inbox" in v): return v
    b, ib = v["button"], v["inbox"]
    if b is not None and not isinstance(b, str): return dict(_UNJ)
    if b is not None:
        m = re.match(r"^(\d+)\s+Unsorted$", re.sub(r"\s+", " ", b).strip())
        if m: return int(m.group(1))
    if ib is None: return None
    return len(ib) if isinstance(ib, list) else dict(_UNJ)


_QJSTATS = "*norm:qj_stats*"
_QJ_STATS_PFX = {"stats_expense": "Total Expenses", "stats_income": "Total Income", "stats_balance": "Balance"}


def _qj_amt(x):
    x = re.sub(r"\bminus\s+", "-", str(x).strip())
    return re.sub(r"\s*yuan$", "", x).strip()


def _qj_stats_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict) or not any(isinstance(sn.get(k), str) and "\uff0c" in sn[k] for k in _QJ_STATS_PFX): return sn
        sn = dict(sn)
        for k, pf in _QJ_STATS_PFX.items():
            v = sn.get(k)
            if not (isinstance(v, str) and "\uff0c" in v): continue
            ps = [y.strip() for y in v.split("\uff0c")]
            sn[k] = _qj_amt(ps[1]) if v.startswith(pf + "\uff0c") and len(ps) > 1 else dict(_UNJ)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_QJSETV = "*norm:qj_setval*"


def qj_setval(v):
    if not isinstance(v, dict): return v
    out = {}
    for k, x in v.items():
        if x is None: out[k] = None; continue
        if not isinstance(x, str): out[k] = dict(_UNJ); continue
        L = [y.strip() for y in x.split("\n")]
        out[k] = L[-1] if (L[0] == k and len(L) > 1) else None
    return out


def _qj464_gate(app, task, rows, CMPR):
    p = os.path.join(C.app_dir(app), "R464_GATE.tsv")
    ok = set()
    if os.path.isfile(p):
        for r in C.read_tsv(p)[1]:
            if r.get("题") == task: ok.add((r.get("测试") or "", str(r.get("快照") or ""), r.get("路径") or "", r.get("比较") or ""))
    for x in rows:
        a = x.get("assert") if isinstance(x.get("assert"), dict) else {}
        pth = a.get("path") or ""
        if not _QJ464_LEAF.match(pth) or x.get("note") == "not executed": continue
        if (x.get("test") or "", str(x.get("step")), pth, a.get("op") or "eq") in ok: continue
        x["v_464"] = x.get("v"); x["v"] = CMPR.ERROR; x["ok"] = False; x["reason"] = "field x page state lacks visibility evidence -> unjudged"
        if "v_raw" in x: x["v_raw"] = CMPR.ERROR
_TCFORMS = "*norm:tc_forms_order*"


def tc_forms_order(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) and "kind" in x for x in v)): return v
    if not all(x.get("kind") in ("input", "dropdown") for x in v): return dict(_UNJ)
    return [[x.get("label"), x.get("value")] for k in ("input", "dropdown") for x in v if x["kind"] == k]
_NULLUNLESS_RX = re.compile(r"^\*norm:null_unless:(.+)\*$")


def null_unless_fn(rx): return lambda v: (v if rx.search(v) else None) if isinstance(v, str) else v
_TTGROUPS = "*norm:tt_groups*"


def tt_groups(v):
    if not (isinstance(v, dict) and isinstance(v.get("headers"), list) and isinstance(v.get("rows"), list)): return v
    ok = lambda b: isinstance(b, list) and len(b) >= 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b[:2])
    fold = lambda t: re.sub(r"\s+", " ", t).strip()
    hs, rs = v["headers"], v["rows"]
    if not all(isinstance(h, dict) and isinstance(h.get("text"), str) and ok(h.get("box")) for h in hs): return dict(_UNJ)
    if not all(isinstance(r, dict) and isinstance(r.get("title"), str) and ok(r.get("box")) for r in rs): return dict(_UNJ)
    groups = [{"name": fold(h["text"]), "titles": []} for h in hs]; tops = [h["box"][1] for h in hs]
    for r in sorted(rs, key=lambda r: r["box"][1]):
        above = [i for i, t in enumerate(tops) if t <= r["box"][1]]
        if above: groups[above[-1]]["titles"].append(fold(r["title"]))
        else:
            if not groups or groups[0]["name"] is not None: groups.insert(0, {"name": None, "titles": []}); tops.insert(0, -1)
            groups[0]["titles"].append(fold(r["title"]))
    return groups
_TTSRCGRP = "*norm:tt_src_groups*"


def tt_src_groups(v):
    if not (isinstance(v, dict) and isinstance(v.get("headers"), list) and isinstance(v.get("rows"), list)): return v
    ok = lambda b: isinstance(b, list) and len(b) >= 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b[:2])
    fold = lambda t: re.sub(r"\s+", " ", t).strip()
    if not all(isinstance(h, dict) and isinstance(h.get("text"), str) and ok(h.get("box")) for h in v["headers"]): return dict(_UNJ)
    if not all(isinstance(r, dict) and isinstance(r.get("title"), str) and ok(r.get("box")) for r in v["rows"]): return dict(_UNJ)
    hs = sorted([h for h in v["headers"] if h["text"] and not h["text"].isdigit()], key=lambda h: h["box"][1])
    groups = [{"source": fold(h["text"]), "titles": []} for h in hs]
    for r in sorted(v["rows"], key=lambda r: r["box"][1]):
        prior = [i for i, h in enumerate(hs) if h["box"][1] < r["box"][1]]
        if prior: groups[max(prior)]["titles"].append(fold(r["title"]))
    return groups


_IGCELL = "*norm:ig_cell*"


def _ig_clean(t): return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()


_IG_JSSP = "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_IG_NL = re.compile("[" + _IG_JSSP + "]*\n[" + _IG_JSSP + "]*")


def _ig_jsclean(t):
    t = re.sub(r"[ \t]+", " ", ("" if t is None else t).replace("\u00a0", " "))
    return _IG_NL.sub("\n", t).strip(_IG_JSSP)


def _ig_grids(v):
    U = lambda: dict(_UNJ)
    tabs = []
    for t in v:
        g = t.get("geometry") if isinstance(t, dict) else None
        if not (isinstance(g, dict) and isinstance(g.get("box"), list) and len(g["box"]) == 4 and isinstance(t.get("rows"), list)): return U()
        if g.get("viewport") != [1272.0, 668.0] and g.get("viewport") != [1272, 668]: return U()
        if g.get("coords") not in (None, "viewport_css"): return U()
        tabs.append(t)
    def cell(c):
        if c is None: return None
        x = ig_cell(c)
        return x if isinstance(x, str) else None
    acc, out = set(), []
    for i, t in enumerate(tabs):
        if len(out) >= 16: break
        if t["geometry"]["box"][1] < 124: continue
        w, nest = t.get("within"), False
        seen = set()
        while isinstance(w, int) and not isinstance(w, bool) and 0 <= w < len(tabs) and w not in seen:
            seen.add(w)
            if w in acc: nest = True; break
            w = tabs[w].get("within")
        if w is not None and not (isinstance(w, int) and 0 <= w < len(tabs)) and not nest: return U()
        if nest: continue
        rows, layout, layout_unk, row_unk = [], False, False, False
        for r in t["rows"]:
            if not (isinstance(r, dict) and isinstance(r.get("cells"), list) and isinstance(r.get("box"), list) and len(r["box"]) == 4): return U()
            cs = [cell(c) for c in r["cells"]]
            known_txt = any(isinstance(c, str) and c != "" for c in cs); unk = any(c is None for c in cs)
            if r["box"][3] - r["box"][1] > 120:
                if known_txt: layout = True
                elif unk: layout_unk = True
            if not known_txt and unk: row_unk = True
            rows.append(cs)
        if layout: continue
        if layout_unk: return U()
        kept = []
        for cs in rows:
            if not any(isinstance(c, str) and c != "" for c in cs) and not any(c is None for c in cs): continue
            cs = list(cs)
            while cs and cs[-1] == "": cs.pop()
            kept.append([U() if c is None else c for c in cs])
        if not kept and not row_unk: continue
        if not kept: return U()
        acc.add(i)
        out.append(U() if row_unk else kept[:80])
    return out[:16]


_IGDLG = "*norm:ig_dlg_blocks*"


def ig_dlg_blocks(v):
    if not (isinstance(v, list) and v and all(isinstance(b, dict) and set(b) >= {"text", "inputs"} for b in v)): return v
    out = []
    for b in v:
        if not (isinstance(b["text"], str) and isinstance(b["inputs"], list) and all(isinstance(x, str) for x in b["inputs"])): return dict(_UNJ)
        if b["text"].strip(): out.append(b["text"])
        out.extend(b["inputs"])
    return _ig_jsclean("\n".join(out)) or None


def ig_cell(v):
    if isinstance(v, list) and v and all(isinstance(t, dict) and "geometry" in t and "rows" in t for t in v): return _ig_grids(v)
    if isinstance(v, list):
        out = [ig_cell(x) for x in v]
        if out and all(isinstance(t, list) and all(isinstance(r, list) and all(isinstance(c, str) for c in r) for r in t) for t in out):
            nt = []
            for t in out:
                rows = []
                for r in t:
                    r = list(r)
                    while r and r[-1] == "": r.pop()
                    if any(c != "" for c in r): rows.append(r)
                nt.append(rows)
            return nt
        return out
    if isinstance(v, dict) and ("cell_controls" in v or "table_cell" in v) and set(v) <= {"cell_controls", "table_cell"}:
        cc = v.get("cell_controls")
        if isinstance(cc, dict) and cc.get("controls"): return ig_cell(cc)
        tc = v.get("table_cell")
        if isinstance(tc, str): return _ig_jsclean(tc)
        if tc is None and not (isinstance(cc, dict) and cc.get("controls")): return ""
        return dict(_UNJ)
    if isinstance(v, dict) and "controls" in v and "other" in v:
        cs = v["controls"]
        if not (isinstance(cs, list) and cs and isinstance(v["other"], (str, type(None)))): return dict(_UNJ)
        vals = []
        for c in cs:
            if not isinstance(c, dict): return dict(_UNJ)
            tg, ty = str(c.get("tag") or "").upper(), str(c.get("type") or "").lower()
            if tg == "SELECT": vals.append(_ig_jsclean(c.get("selected_text")))
            elif tg == "INPUT" and ty in ("checkbox", "radio"):
                if not isinstance(c.get("checked"), bool): return dict(_UNJ)
                vals.append("[x]" if c["checked"] else "[ ]")
            else: vals.append(_ig_jsclean(c.get("value")))
        o = _ig_jsclean(v["other"])
        return _ig_jsclean((o + " " if o else "") + " ".join(vals))
    if isinstance(v, dict) and isinstance(v.get("text"), str) and isinstance(v.get("values"), list) and "checked" not in v:
        if not all(isinstance(x, str) for x in v["values"]): return dict(_UNJ)
        o = _ig_clean(v["text"]); g = " ".join(_ig_clean(x) for x in v["values"])
        return _ig_clean((o + " " if o else "") + g)
    if isinstance(v, dict) and isinstance(v.get("text"), str) and isinstance(v.get("checked"), list):
        if not all(isinstance(c, bool) for c in v["checked"]): return dict(_UNJ)
        o = _ig_clean(v["text"]); g = " ".join("[x]" if c else "[ ]" for c in v["checked"])
        return _ig_clean((o + " " if o else "") + g)
    return v
_ASSTAB, _ADCOLL, _STGROUPS, _ADSIDE, _ASGAL = "*norm:as_search_tab*", "*norm:ad_collapsed*", "*norm:st_groups*", "*norm:ad_sidebar*", "*norm:as_gallery_cat*"


def as_search_tab(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "text" in x for x in v)): return v
    for x in v:
        t = (x.get("text") or "").strip() if isinstance(x.get("text"), str) else ""
        if x.get("selected") is True and re.search(r"\(\d+\)\s*$", t): return re.sub(r"\s*\(\d+\)\s*$", "", t)
    return None


def as_gallery_cat(v):
    if not (isinstance(v, list) and all(isinstance(x, dict) and "text" in x for x in v)): return v
    for x in v:
        if x.get("selected") is True and isinstance(x.get("text"), str): return x["text"].strip().split("\n")[0]
    return None


def ad_collapsed(v):
    if not (isinstance(v, dict) and "expanded" in v): return v
    return (not v["expanded"]) if isinstance(v["expanded"], bool) else dict(_UNJ)


def _ad_sidebar_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict) or not (isinstance(sn.get("sidebar_collapsed"), dict) and "expanded" in sn["sidebar_collapsed"]): return sn
        e = sn["sidebar_collapsed"]["expanded"]; sn = dict(sn)
        if not isinstance(e, bool):
            if sn.get("sidebar") is None: sn["sidebar"] = dict(_UNJ)
            return sn
        if not e and sn.get("sidebar") is None: sn["sidebar"] = {"collapsed": True}
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def st_groups(v):
    if not (isinstance(v, list) and v and all(isinstance(g, list) and all(isinstance(x, str) for x in g) for g in v)): return v
    return [" ".join(x for x in (re.sub(r"[ \t]+", " ", y).strip() for y in g) if x) for g in v]
_TGELAP, _TGPROJ, _TGTAGS, _TGDLG = "*norm:tg_elapsed*", "*norm:tg_project*", "*norm:tg_tags*", "*norm:tg_dialog*"
_TG_TIME = re.compile(r"^(\d{1,3}):(\d{2})(?::(\d{2}))?$")


def tg_elapsed(v):
    if not isinstance(v, str): return v
    for t in reversed(v.split()):
        m = _TG_TIME.match(t)
        if m: return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m.group(3) is not None else int(m.group(1)) * 60 + int(m.group(2))
    return None


def tg_project(v):
    if not isinstance(v, str): return v
    return None if re.fullmatch(r"\+?\s*Project or task", v.replace("\n", " ").strip()) else v.replace("\n", " ")


def tg_tags(v): return (None if v.strip() == "#" else v.strip()) if isinstance(v, str) else v


def _tg_U(x):
    if not isinstance(x, str): return x
    x = re.sub(r"our_test_\d{3}@163\.com", "<user>", x, flags=re.I)
    x = re.sub(r"\bour_test_(\d{3})\b", "Our_test_<n>", x, flags=re.I)
    return re.sub(r"\bOur_test_\d{3}\b", "Our_test_<n>", x)


_TGFOCUS = "*norm:tg_focus*"


def _tg_focus_res(res):
    def f(sn):
        if not isinstance(sn, dict) or "focusOverlay" not in sn: return sn
        sn = dict(sn); fo = sn.pop("focusOverlay")
        er = sn.get("_readErrors")
        bad = (isinstance(er, dict) and "focusOverlay" in er) or (isinstance(er, list) and any(isinstance(x, dict) and x.get("field") == "focusOverlay" for x in er))
        if fo is None and not bad: return sn
        if bad or not (isinstance(fo, dict) and isinstance(fo.get("text"), str)): sn["dialog"] = dict(_UNJ); return sn
        d = sn.get("dialog")
        if isinstance(d, dict) and d.get("__state__"): return sn
        d = list(d) if isinstance(d, list) else []
        d.append({"kind": "__focus_v2__", "text": fo["text"]})
        sn["dialog"] = d
        return sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


def _tg_drop_recent(tx):
    if not isinstance(tx, str) or "RECENT ITEMS" not in tx: return tx
    L = tx.split("\n"); out = []; skip = False
    for ln in L:
        if ln.strip() == "RECENT ITEMS": skip = True; continue
        if skip and re.search(r"[A-Za-z]", ln) and ln == ln.upper(): skip = False
        if not skip: out.append("No project" if ln.strip() == "NO PROJECT" else ln)
    return "\n".join(out)


def tg_dialog(v):
    if not isinstance(v, list): return v
    if not v: return None
    out = []
    for d in v:
        if isinstance(d, dict) and d.get("kind") == "__focus_v2__":
            tx = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", d["text"])).strip()
            tx = re.sub(r"^\d+\s*[smh]\b", "<dur>", re.sub(r"\b\d{1,3}:\d{2}(:\d{2})?\b", "<dur>", tx))
            out.append({"kind": "focus", "title": None, "text": _tg_U(tx)[:400], "items": []}); continue
        if not (isinstance(d, dict) and "kind" in d): return v
        k = d.get("kind")
        if not isinstance(k, str) or not k.strip(): return dict(_UNJ)
        k = k.strip().lower(); kind = {"alertdialog": "alert", "menu": "menu", "listbox": "listbox"}.get(k, "dialog")
        tx = d.get("text"); its = d.get("items")
        if isinstance(tx, str):
            tx = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\u00a0]+", " ", tx)).strip()
            tx = _tg_drop_recent(tx)
            tx = _tg_U(re.sub(r"\b\d{1,3}:\d{2}:\d{2}\b", "<dur>", tx))[:400]
        if isinstance(its, list) and all(isinstance(x, str) for x in its):
            seen, li = set(), []
            for x in its:
                x = _tg_U(x.replace("\n", " "))
                if x and x not in seen: seen.add(x); li.append(x)
            its = li[:20]
        out.append({"kind": kind, "title": _tg_U(d.get("title")), "text": tx, "items": its})
    return out
_GBCHART, _GBTXND = "*norm:gb_chart*", "*norm:gb_txn_detail*"


def _gb_tx(x): return re.sub(r"\s+", " ", x.replace("\u200b", "")).strip() if isinstance(x, str) else x


def gb_chart(v):
    if not (isinstance(v, list) and all(isinstance(c, dict) for c in v)): return v
    out = []
    for c in v:
        c = dict(c)
        for k in ("legend", "x_ticks", "y_ticks", "labels"):
            x = c.get(k)
            if isinstance(x, list) and all(isinstance(y, str) for y in x): c[k] = [t for t in (_gb_tx(y) for y in x) if t]
        for k in ("title", "subtitle", "empty"):
            x = c.get(k)
            if isinstance(x, list) and all(isinstance(y, str) for y in x): c[k] = next((t for t in (_gb_tx(y) for y in x) if t), None)
            elif isinstance(x, str): c[k] = _gb_tx(x) or None
        out.append(c)
    return out


def _gb_clean(t): return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()


_GBSUMMARY = "*norm:gb_summary*"


def gb_summary(v):
    if isinstance(v, dict) and isinstance(v.get("blocks"), list) and isinstance(v.get("exclude"), list):
        if not all(isinstance(x, str) for x in v["blocks"] + v["exclude"]): return dict(_UNJ)
        bl = [_gb_clean(x) for x in v["blocks"]]
        for x in v["exclude"]:
            x = _gb_clean(x)
            if x in bl: bl.remove(x)
            else: return dict(_UNJ)
        v = bl
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    t = _gb_clean("\n".join(v))
    return t or None


_GBTEXTS = "*norm:gb_texts*"
_OBSBGRP = "*norm:obs_base_groups*"


def obs_base_groups(v):
    if not (isinstance(v, list) and v and all(isinstance(x, list) for x in v)): return v
    out = []
    for g in v:
        if not all(isinstance(y, str) for y in g): return dict(_UNJ)
        out.append(re.sub(r"\s+", " ", " ".join(y for y in g if y and y.strip())).strip())
    return out


_OBSPDTASKS = "*norm:obs_pd_tasks*"


def obs_pd_tasks(v):
    if not (isinstance(v, list) and v and all(isinstance(x, dict) for x in v)): return v
    out = []
    for x in v:
        if not (isinstance(x.get("text"), str) and isinstance(x.get("checked"), bool)): return dict(_UNJ)
        out.append(("[x] " if x["checked"] else "[ ] ") + re.sub(r"\s+", " ", x["text"]).strip()[:80])
    return out


_MCDRAWTOOL = "*norm:mc_draw_tool*"
_MC_PAL = ["fx", "Text", "Line", "Shape", "Grid", "Arrow", "Axis", "Image", "Pencil"]


def mc_draw_tool(v):
    if not (isinstance(v, dict) and "bg" in v): return v
    bg = v.get("bg")
    if not (isinstance(bg, list) and all(isinstance(x, str) for x in bg)): return dict(_UNJ)
    if len(bg) != 9: return None
    cur = None
    for n, b in enumerate(bg):
        b = b.strip()
        if b and b not in ("rgba(0, 0, 0, 0)", "transparent"): cur = _MC_PAL[n]
    return cur or "select"


_GBTXNNOTE = "*norm:gb_txns_note*"


def gb_txns_note(v):
    if not (isinstance(v, dict) and isinstance(v.get("note"), dict) and "five" in v["note"]): return v
    nt = v["note"]; five, et = nt.get("five"), nt.get("et")
    if not (isinstance(five, list) and all(isinstance(x, str) for x in five)) or not (et is None or isinstance(et, str)) or not isinstance(v.get("rows"), list):
        return dict(v, note=dict(_UNJ))
    note = "\n".join(c for c in (_gb_clean(x) for x in five) if c)
    e2 = re.sub(r"^Date\s*Type\s*Payee\s*Amount\s*Status\s*", "", et) if (et and not v["rows"]) else ""
    return dict(v, note=(_gb_clean("\n".join(x for x in (note, e2) if x)) or None))


def gb_texts(v):
    if not isinstance(v, list): return v
    v2 = []
    for x in v:
        if isinstance(x, list) and x and all(isinstance(y, str) for y in x): v2.append("".join(x))
        else: v2.append(x)
    v = v2
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    out = []
    for x in v:
        x = re.sub(r"[ \t]*\n[ \t]*", "", x)
        t = _gb_clean(x)
        if t and t not in out: out.append(t)
    return out or None


def gb_txn_detail(v):
    if not isinstance(v, list): return v
    out = []
    for r in v:
        if isinstance(r, dict) and isinstance(r.get("status"), dict):
            st = r["status"]
            if "check_color" in st:
                cc = st["check_color"]
                r = dict(r, status="uncleared" if cc is None else "cleared" if isinstance(cc, str) and cc.strip().upper() == "#39AB6E" else dict(_UNJ))
            elif "check_visible" in st:
                r = dict(r, status=dict(_UNJ))
        if isinstance(r, dict) and isinstance(r.get("detail"), str) and isinstance(r.get("payee"), str) and r["payee"]:
            r = dict(r, detail=_gb_clean(r["detail"].replace(_gb_clean(r["payee"]), "", 1)))
        out.append(r)
    return out
_OMNISTEPS = "*norm:omni_steps*"


def omni_steps(v):
    if not isinstance(v, list): return v
    if not all(isinstance(x, str) for x in v): return dict(_UNJ)
    n = sum(1 for x in v if re.match(r"^Step \d+\b", re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip()))
    return n or None
_JOINNL = "*norm:join_nl*"


def join_nl(v):
    if not isinstance(v, list): return v
    return "\n".join(v) if all(isinstance(x, str) for x in v) else dict(_UNJ)
_DVSPIN = "*norm:dv_spin*"


def _dv_spin_val(x):
    if not (isinstance(x, str) and "\n" in x): return x
    x = re.sub(r"[ \t]+", " ", x.replace("\u00a0", " "))
    return re.sub(r"\s*\n\s*", "\n", x).strip().replace("\n", "")


def _dv_cb(r):
    if not (isinstance(r, list) and len(r) >= 2 and isinstance(r[1], bool) and isinstance(r[0], str)): return r
    cl = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", r[0].replace("\u00a0", " "))).strip()
    return [cl, "[x]" if r[1] else "[ ]"] + list(r[2:])


def _dv_btn(r):
    if not (isinstance(r, list) and len(r) >= 2 and isinstance(r[1], dict) and set(r[1]) == {"button"}): return r
    L, bt = r[0], r[1]["button"]
    if not isinstance(bt, str): return [L, dict(_UNJ)] + list(r[2:])
    cl = lambda t: re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t.replace("\u00a0", " "))).strip()
    bt = cl(bt)
    if isinstance(L, str) and L and bt.startswith(L): bt = cl(bt[len(L):])
    return [L, bt] + list(r[2:])


def dv_spin(v):
    if not isinstance(v, list): return v
    v = [_dv_cb(_dv_btn(r)) for r in v]
    return [[r[0], _dv_spin_val(r[1])] + list(r[2:]) if isinstance(r, list) and len(r) >= 2 else r for r in v]


_DVNOWPAIRS = "*norm:dv_now_pairs*"


def _dv_now_pairs_res(res, pats):
    import datetime as _dt
    if not isinstance(res, dict) or not isinstance(res.get("t0"), (int, float)): return res
    tz = _dt.timezone(_dt.timedelta(hours=8)); t0 = res["t0"]
    days = {_dt.datetime.fromtimestamp(t0 + h * 3600, tz).strftime("%Y-%m-%d") for h in (0, 1, 2, 3, 4)}
    def mk(ts):
        base = _dt.datetime.fromtimestamp(ts, tz)
        def fn(v):
            if not isinstance(v, list): return v
            out = []
            for f in v:
                if isinstance(f, list) and len(f) == 2 and isinstance(f[0], str) and isinstance(f[1], str):
                    lab, val = re.sub(r"\s+", " ", f[0]).strip(), _dv_spin_val(f[1])
                    if val in days and ("日期" in lab or lab == "首期"): f = [f[0], "<today>"]
                    elif lab == "小时" and len(val) == 5 and val[2] == ":":
                        try:
                            t = base.replace(hour=int(val[:2]), minute=int(val[3:]), second=0, microsecond=0)
                            if abs((t - base).total_seconds()) <= 600: f = [f[0], "<now>"]
                        except ValueError: pass
                out.append(f)
            return out
        return fn
    r = dict(res)
    if isinstance(res.get("snap0"), dict): r["snap0"] = _leaf_walk(res["snap0"], pats[0], mk(t0)) if pats else res["snap0"]
    ps = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); ts = t0 + (p.get("t") if isinstance(p.get("t"), (int, float)) else 0)
        for pat in pats:
            if isinstance(sn, dict): sn = _leaf_walk(sn, pat, mk(ts))
        ps.append(dict(p, snap=sn))
    r["per_step"] = ps
    return r


_DVPHANTOM_RX = re.compile(r"^\*norm:dv_phantom:([A-Za-z0-9_,\-]+)\*$")


def dv_phantom(v):
    if not isinstance(v, list): return v
    out = []
    for i, r in enumerate(v):
        pv = v[i - 1] if i > 0 else None
        if (isinstance(r, list) and len(r) >= 2 and isinstance(r[0], str) and r[0].strip() == ""
                and isinstance(pv, list) and len(pv) >= 2 and isinstance(pv[0], str) and pv[0].strip() == "这条路线是货运行程"
                and isinstance(r[1], str) and r[1] == pv[1]):
            continue
        out.append(r)
    return out


_DYNEDIT = "*norm:dyn_editing*"
_DYN_EDIT_WHAT = {"DYN-0149": "input"}


def dyn_editing(v):
    if not (isinstance(v, dict) and "id" in v and "has_focus" in v): return v
    if v.get("has_focus") is not True or v.get("id") not in _DYN_EDIT_WHAT or not isinstance(v.get("value"), str): return dict(_UNJ)
    return {"what": _DYN_EDIT_WHAT[v["id"]], "value": v["value"]}


_TFSCORE = "*norm:tf_score*"


def tf_score(v):
    if isinstance(v, list): return [tf_score(x) for x in v]
    if not isinstance(v, str) or "SCORE" not in v: return v
    return " | ".join("Score" if c == "SCORE" else c for c in v.split(" | "))


_TFCARDS = "*norm:tf_cards*"


def tf_cards(v):
    if not (isinstance(v, dict) and isinstance(v.get("cards"), list) and any(isinstance(c, dict) and "fields" in c for c in v["cards"])): return v
    out = []
    for c in v["cards"]:
        if not (isinstance(c, dict) and isinstance(c.get("fields"), dict)): return dict(_UNJ)
        f = c["fields"]
        out.append({"card": f.get("title"), "spots": f.get("spots"), "rounds": f.get("round")})
    return dict(v, cards=out)


_TFTABLES, _TFTEAMS = "*norm:tf_tables*", "*norm:tf_teams*"


def _tf_one(x): return re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x


def _tf_cell(c):
    if isinstance(c, str): return _tf_one(c)
    if isinstance(c, dict) and set(c) == {"checked"} and isinstance(c["checked"], bool): return "[x]" if c["checked"] else "[ ]"
    if isinstance(c, dict) and isinstance(c.get("text"), str) and "checked" in c:
        t = _tf_one(c["text"])
        return t if t else (("[x]" if c["checked"] else "[ ]") if isinstance(c["checked"], bool) else None)
    return None


def tf_tables(v):
    if not (isinstance(v, list) and all(isinstance(t, list) and all(isinstance(r, list) for r in t) for t in v)): return v
    out = []
    for t in v:
        rows = []
        for r in t:
            cs = [_tf_cell(c) for c in r]
            if any(c is None for c in cs): return dict(_UNJ)
            s = re.sub(r"\s+\|\s*$", "", " | ".join(cs), count=1).strip()
            if re.sub(r"[|\s]", "", s): rows.append(s)
        if rows: out.append(rows)
    return out


def _tf_hdr(row):
    if not (isinstance(row, list) and all(isinstance(c, str) or (isinstance(c, dict) and "checked" in c) for c in row)): return -1
    h = [re.sub(r"\s*[↑↓]$", "", _tf_one(c)) if isinstance(c, str) else None for c in row]
    return h.index("Name") if "Name" in h else -1


def _tf_teams_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        tm = sn.get("teams")
        if not (isinstance(tm, list) and tm and all(isinstance(r, list) for r in tm)): return sn
        rows, ni = tm, _tf_hdr(tm[0])
        if ni >= 0: rows = tm[1:]
        else:
            for t in sn.get("refTables") or []:
                if isinstance(t, list) and t and _tf_hdr(t[0]) >= 0: ni = _tf_hdr(t[0]); break
        if ni < 0 or not all(len(r) > ni and isinstance(r[ni], str) for r in rows): return dict(sn, teams=dict(_UNJ))
        return dict(sn, teams=[_tf_one(r[ni]) for r in rows])
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_OMNIPIN = "*norm:omni_pinned*"


def _omni_pinned_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        v = sn.get("pinned")
        if not isinstance(v, list): return sn
        keys = {k.split("_", 1)[1] for k in sn if isinstance(k, str) and re.match(r"^(fld|opt|chk)_", k)}
        out = []
        for x in v:
            if not isinstance(x, str): return dict(sn, pinned=dict(_UNJ))
            ln = [re.sub(r"[ \t]+", " ", y).strip() for y in x.replace("\u00a0", " ").split("\n")]
            ln = [y for y in ln if y]
            if not ln: return dict(sn, pinned=dict(_UNJ))
            k = ln[0].replace("/", "∕")
            if k not in keys or any(re.fullmatch(re.escape(k) + r" #\d+", y) for y in keys): return dict(sn, pinned=dict(_UNJ))
            if k not in out: out.append(k)
        return dict(sn, pinned=sorted(out))
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _cu_order_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        t, st, g = sn.get("tasks"), sn.get("taskStatus"), sn.get("groups")
        if not (isinstance(t, list) and all(isinstance(x, str) for x in t) and isinstance(st, dict) and st and isinstance(g, list) and g): return sn
        if not all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and x[1] is None for x in g): return sn
        names = [x[0] for x in g]
        if not all(st.get(x) in names for x in t): return dict(sn, tasks=dict(_UNJ))
        return dict(sn, tasks=sorted(t, key=lambda x: names.index(st[x])))
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _tg_v1page(pg):
    if isinstance(pg, str): return pg if pg == "timer_calendar" else None
    if not (isinstance(pg, dict) and isinstance(pg.get("url"), str)): return None
    import urllib.parse as _up
    u = pg["url"].strip()
    pr = _up.urlparse(u if re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I) else "http://localhost/" + u.split("/", 1)[-1] if "/" in u else "http://localhost/")
    path = re.sub(r"^/\d+/workspaces/\d+", "", pr.path or "/")
    if not re.match(r"^/calendar", path): return None
    vm = re.search(r"(?:^|&)m=([a-z]+)", _up.unquote((_up.parse_qs(pr.query).get("v") or [""])[0]))
    vw = pg.get("view")
    return "timer_" + ((vm.group(1) if vm else None) or ("list" if isinstance(vw, str) and vw.strip() == "List" else None) or "calendar")


def _tg_v1page_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if not (isinstance(sn, dict) and "main" in sn): return sn
        return dict(sn, __tg_v1page__=_tg_v1page(sn.get("page")))
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


def _tg_main_v2(ln):
    return re.sub(r"^([^,]+?) · [^,]+$", r"\1", ln) if "," not in ln else re.sub(r"^([^,]+), ([^,]+?) · [^,]+(, \d)", r"\1, \2\3", ln)


def _tg_main_res(res):
    if not isinstance(res, dict): return res
    def f(sn):
        if isinstance(sn, dict) and "__tg_v1page__" in sn:
            sn = dict(sn); v1 = sn.pop("__tg_v1page__")
        else: v1 = None
        m = sn.get("main") if isinstance(sn, dict) else None
        if not (isinstance(m, str) or (isinstance(m, list) and all(isinstance(x, str) for x in m))): return sn
        raw = m.split("\n") if isinstance(m, str) else [y for x in m for y in x.split("\n")]
        ls = [re.sub(r"\s+", " ", re.sub(r"[\ue000-\uf8ff]", "", x)).strip() for x in raw]
        ls = [x for x in ls if x]
        tm = sn.get("timer")
        if isinstance(tm, dict) and tm.get("running") is True: ls = [re.sub(r"^\d{1,3}:\d{2}:\d{2}$", "<running>", x) for x in ls]
        if isinstance(v1, str) and v1.startswith("timer_calendar"): ls = [_tg_main_v2(x) for x in ls]
        return dict(sn, main=ls)
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def hex_lc(v): return v.lower() if isinstance(v, str) and re.fullmatch(r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})", v.strip()) else v


def dyn_col(v): return (not v["expanded"]) if isinstance(v, dict) and isinstance(v.get("expanded"), bool) else v


def dyn_color(v):
    if not (isinstance(v, dict) and "fill" in v): return v
    c = v.get("fill")
    if c is None: return None
    if not isinstance(c, str): return dict(_UNJ)
    c = c.strip(); m = re.fullmatch(r"#([0-9a-fA-F]{6})", c)
    if m: rgb = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)); a = 1.0
    else:
        m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)", c)
        if not m: return dict(_UNJ)
        rgb = tuple(int(m.group(i)) for i in (1, 2, 3)); a = float(m.group(4)) if m.group(4) else 1.0
    if a == 0: return None
    return _DYN_CN.get(rgb, "rgb(%d, %d, %d)" % rgb)


_B24PRI = "*norm:b24_priority*"


def b24_priority(v): return ("high" if v else "normal") if isinstance(v, bool) else dict(_UNJ)


_B24PAGE = "*norm:b24_page*"


def b24_page(v):
    if not (isinstance(v, dict) and "url" in v and "view" in v): return v
    from urllib.parse import urlsplit, urljoin
    url, pu, vw = v.get("url"), v.get("panelUrl"), v.get("view")
    if not (isinstance(url, str) and url.strip()) or not (pu is None or isinstance(pu, str)) or not (vw is None or isinstance(vw, str)): return dict(_UNJ)
    u = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u): u = "https://" + u
    panel = isinstance(pu, str) and bool(pu.strip())
    try:
        top = urlsplit(u).path or "/"
        path = (urlsplit(urljoin(u, pu.strip())).path or "/") if panel else top
    except ValueError: return dict(_UNJ)
    t = " ".join(vw.split()).lower() if isinstance(vw, str) and vw.strip() else "list"
    tv = {"list": "list", "deadline": "deadline", "planner": "planner", "calendar": "calendar", "gantt": "gantt"}.get(t, t)
    m = re.search(r"/tasks/task/(view|edit)/(\d+)", path)
    if m: pg = "task/" + ("create" if m.group(1) == "edit" and m.group(2) == "0" else m.group(1))
    elif re.search(r"/company/personal/user/\d+/tasks/?$", path): pg = "tasks/" + tv
    elif re.match(r"^/crm/(deal|contact|company|lead)/details/(\d+)", path):
        m = re.match(r"^/crm/(deal|contact|company|lead)/details/(\d+)", path); pg = "crm/" + m.group(1) + "/" + ("create" if m.group(2) == "0" else "details")
    elif re.match(r"^/crm/deal/(kanban|list|category|activity|calendar)", path):
        m = re.match(r"^/crm/deal/(kanban|list|category|activity|calendar)", path); pg = "crm/deal/" + ("list" if m.group(1) == "category" else m.group(1))
    elif re.match(r"^/crm/deal/?$", path): return dict(_UNJ)
    elif re.match(r"^/crm/(contact|company|lead)/(list|kanban)?", path):
        m = re.match(r"^/crm/(contact|company|lead)/(list|kanban)?", path); pg = "crm/" + m.group(1) + "/" + (m.group(2) or "list")
    elif re.search(r"/calendar/?", path): pg = "calendar"
    elif re.match(r"^/workgroups/group/\d+", path): pg = "project"
    elif re.match(r"^/workgroups/?$", path): pg = "projects"
    else: pg = "site:" + re.sub(r"/\d+(?=/|$)", "/<id>", path)
    if panel and not re.match(r"^(task/|crm/[a-z]+/(details|create))", pg): pg += "@panel"
    if re.match(r"^site:/bitrix/components/bitrix/tasks\.automation/", pg): pg = "task/view@panel"
    elif re.match(r"^site:/crm/type/<id>/categories/", pg): pg = "crm/deal/kanban@panel"
    elif re.match(r"^site:/saleshub/app/", pg) and re.match(r"^/crm/deal/details/", top): pg = "crm/deal/details@panel"
    return pg


_B24GRID = "*norm:b24_grid*"
_B24_STAMP = re.compile(r"^(Active|Created on|Modified on|Created|Last updated on|Changed|Date modified|Date created|Activity|Last activity|Completed on|Status changed)$", re.I)
_B24_MAIL = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_B24CWS, _B24CLMARK, _B24USER = "*norm:b24_clean_ws*", "*norm:b24_cl_mark*", "*norm:b24_user*"
_CKVDATEFMT = "*norm:ckv_datefmt*"


def ckv_datefmt(v):
    if not isinstance(v, str) or v in ("iso", "mdy"): return v
    return "iso" if re.match(r"\d{4}-", v) else "mdy"


def b24_clean_ws(v):
    if not isinstance(v, str): return v
    v = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", v.replace("\u00a0", " "))).strip()
    v = re.sub(r"([A-Za-z)])\[\d{2,}\]", r"\1[<id>]", v)
    if "\nSave as template\n" in "\n" + v + "\n":
        v = "\n".join(l for l in v.split("\n") if l not in ("Ping", "Open task history"))
    return v


def b24_cl_mark(v):
    if not isinstance(v, list): return v
    return [([("x" if x[0] else " ")] + list(x[1:])) if isinstance(x, list) and x and isinstance(x[0], bool) else x for x in v]


def b24_user(v):
    if isinstance(v, str): return re.sub(r"\bour_test_\d{3}\b", "<user>", _B24_MAIL.sub("<user>", v))
    if isinstance(v, list): return [b24_user(x) for x in v]
    if isinstance(v, dict) and "__state__" not in v and "__unread__" not in v: return {k: b24_user(x) for k, x in v.items()}
    return v


def b24_grid(v):
    if not isinstance(v, list): return v
    u = lambda x: re.sub(r"\bour_test_\d{3}\b", "<user>", _B24_MAIL.sub("<user>", x)) if isinstance(x, str) else x
    out = []
    for g in v:
        if not (isinstance(g, dict) and isinstance(g.get("rows"), list)): out.append(g); continue
        hd = g.get("head") if isinstance(g.get("head"), list) and all(isinstance(h, (str, type(None))) for h in g["head"]) else None
        rows = []
        for r in g["rows"]:
            if not isinstance(r, list): rows.append(r); continue
            r = [u(x) for x in r]
            if hd is not None and len(hd) == len(r):
                r = [(dict(_UNJ) if hd[i] is None else "<stamp>" if _B24_STAMP.match(re.sub(r"\s+", " ", hd[i]).strip()) else x) if (isinstance(x, str) and x) else x
                     for i, x in enumerate(r)]
            rows.append(r)
        out.append(dict(g, rows=rows))
    return out


def b24_checked(v):
    if not (isinstance(v, list) and all(isinstance(x, bool) for x in v)): return v
    n = sum(1 for x in v if x)
    return n if n else None


def trello_page(v): return "main" if isinstance(v, dict) and isinstance(v.get("board"), bool) and isinstance(v.get("card"), bool) else v


def trello_view(v):
    if not (isinstance(v, dict) and isinstance(v.get("board"), bool) and isinstance(v.get("card"), bool)): return v
    return "card" if v["card"] else ("board" if v["board"] else dict(_UNJ))


_TRARCH = "*norm:trello_archview*"


def trello_archview(v):
    if not isinstance(v, str): return v
    return {"cards": "lists", "lists": "cards"}.get(v.strip().lower(), dict(_UNJ))


def trello_panels(v):
    if not isinstance(v, dict) or set(v) & {"inbox", "planner", "board-switcher"} == set(v): return v
    out = {"inbox": None, "planner": None, "board": None, "board-switcher": None}
    for t, st in v.items():
        k = _TR_PANEL_TXT.get(re.sub(r"\s+", " ", str(t)).strip().lower())
        if k is None or not (st is None or isinstance(st, bool)): return dict(_UNJ)
        out[k] = st
    return out


def _bw(b): return (b[2] - b[0]) if isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in b) else None


def obs_readable(v):
    if not (isinstance(v, dict) and "content" in v and "editor" in v): return v
    c, e = _bw(v.get("content")), _bw(v.get("editor"))
    if c is None or e is None or e < 800: return dict(_UNJ)
    if c <= 760 and c <= e - 100: return True
    if c >= e - 100: return False
    return dict(_UNJ)


def _md_strip(t):
    t = re.sub(r"^\s{0,3}(#{1,6}\s+|>\s?)", "", t); t = re.sub(r"^\s*[-*+]\s\[[ xX]\]\s", "", t)
    t = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", t); t = re.sub(r"\[\[([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    for m in ("**", "__", "==", "~~", "`"): t = t.replace(m, "")
    return re.sub(r"\s+", " ", t).strip()


def _obs_lp_res(res, fields):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn = dict(sn)
        for fd in fields:
            v = sn.get(fd)
            if v is None or (isinstance(v, dict) and v.get("lines") is None and "lines" in v): sn[fd] = None if fd in sn else v; continue
            if not (isinstance(v, dict) and isinstance(v.get("lines"), list)): continue
            ls = [re.sub(r"\s+", " ", str(x)).strip() for x in v["lines"] if isinstance(x, str) and x.strip()]
            if any(_MD_MARK.search(x) for x in ls): sn[fd] = False; continue
            src = sn.get("content")
            if isinstance(src, str):
                vis = set(ls)
                if any(_MD_MARK.search(s_) and _md_strip(s_) in vis for s_ in src.split("\n") if s_.strip()): sn[fd] = True; continue
            sn[fd] = dict(_UNJ)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_CSSFAM = "*norm:css_first_family*"


def css_first_family(v):
    if not isinstance(v, str): return v
    m = re.match(r'\s*("([^"]*)"|\'([^\']*)\'|([^,]*))', v)
    t = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
    return (t or "").strip()


_BGTHR_RX = re.compile(r"^\*norm:bg_theme:(0?\.\d+)\*$")


_EDGETRIM = "*norm:edge_trim*"


def edge_trim(v):
    if isinstance(v, str): return v.strip()
    if isinstance(v, list):
        a, b = 0, len(v)
        while a < b and isinstance(v[a], str) and v[a].strip() == "": a += 1
        while b > a and isinstance(v[b - 1], str) and v[b - 1].strip() == "": b -= 1
        return v[a:b]
    return v


_TCDL = "*norm:tc_downloads*"
_TC_TEXT_EXT = (".csv", ".json", ".md", ".txt", ".sql", ".tex", ".html", ".htm", ".xml", ".yaml", ".yml", ".php", ".rb", ".toml", ".ini",
                ".asp", ".as", ".adoc", ".jsonl", ".dax", ".proto", ".r", ".py", ".m", ".rdf", ".ttl", ".rst", ".textile", ".wiki", ".bbcode")


def tc_downloads(v):
    import os.path
    if isinstance(v, dict) and isinstance(v.get("list"), list) and isinstance(v.get("texts", []), list):
        tx = v.get("texts") or []
        if not all(isinstance(e, dict) for e in v["list"]): return v
        v = [dict(e, **({"text": tx[i]} if i < len(tx) and isinstance(tx[i], str) else {})) for i, e in enumerate(v["list"])]
    if not (isinstance(v, list) and all(isinstance(e, dict) and isinstance(e.get("name"), str) and "size" in e for e in v)): return v
    out = []
    for e in v:
        n = e["name"]; d = {"name": re.sub(r" \(\d+\)(?=\.[^.]+$)", "", n), "size": e["size"]}
        ok = os.path.splitext(n)[1].lower() in _TC_TEXT_EXT and isinstance(e["size"], int) and e["size"] <= 200000
        if ok and "text" in e: d["text"] = e["text"]
        out.append(d)
    return out


_ITEMROOT = "*norm:item_root*"


def _item_root_res(result, key, pats):
    if not isinstance(result, dict): return result
    import copy
    r = copy.deepcopy(result); per = r.get("per_step") or []
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                if not any(ps == pat for pat in pats): continue
                par, n = ps[:-1], int(ps[-1]); at = int(a.get("at", 0) or 0)
                others = [b for t2 in key["tests"] for k2 in ("gate", "logic") for b in (t2.get(k2) or []) if int(b.get("at", 0) or 0) == at
                          and [x for x in str(b.get("path") or "").split("/") if x != ""][:len(par)] == par and [x for x in str(b.get("path") or "").split("/") if x != ""] != ps]
                if others: continue
                snaps = [r] if at <= 0 else [p for p in per if p.get("index") == at - 1]
                for holder in snaps:
                    sk = "snap0" if at <= 0 else "snap"
                    sn = holder.get(sk)
                    if isinstance(sn, dict) and isinstance(_get_path(sn, par), str):
                        holder[sk] = _set_path(sn, par, lambda v, n=n: [None] * n + [v])
    return r


_FLATLINES = "*norm:flat_lines*"
_FLATN_RX = re.compile(r"^\*norm:flat_lines:(\d+)\*$")


def flat_lines_fn(n=None):
    def f(v):
        if isinstance(v, str): v = [v]
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
        out = []
        for x in v:
            x = re.sub(r"\r\n?", "\n", x).replace("\u00a0", " ").replace("\u202f", " ")
            x = re.sub("[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", x)
            out += [ln for ln in (re.sub(r"[ \t]+", " ", y).strip() for y in x.split("\n")) if ln]
        return out[:n] if n is not None else out
    return f


flat_lines = flat_lines_fn()


_REVFOLD_RX = re.compile(r"^\*norm:rev_fold:(\d+)\*$")


def rev_fold_fn(n):
    def f(v):
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
        seq = v if (len(v) > 1 and v[0].startswith("Connected to ") and not v[-1].startswith("Connected to ")) else list(reversed(v))
        return [_u16cut(re.sub(r"\s+", " ", x.replace("\u00a0", " ").strip()), n) for x in seq]
    return f


_ONELIST = "*norm:one_list*"


def one_list(v): return [v] if isinstance(v, str) else v


_L2INDENT = "*norm:line2_indent*"


def line2_indent(v):
    if isinstance(v, str) and re.fullmatch(r"[Ts]*", v): return v
    if isinstance(v, str): v = v.replace("\r", "").split("\n")
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    m = re.match(r"^[\t ]*", v[1] if len(v) > 1 else "")
    return m.group(0).replace("\t", "T").replace(" ", "s")


_WHTALLY = "*norm:wheel_tally*"


def wheel_tally(v):
    if not isinstance(v, str): return v
    out = []
    for ln in [x.strip() for x in re.split(r"[\n;]+", v) if x.strip()]:
        m = re.fullmatch(r"(Yes|No|Maybe)\s*:?\s*(\d+)", ln, re.I)
        if m:
            lab, n = m.group(1).lower(), m.group(2)
            out += (["maybe_item=Maybe " + n, "maybe=" + n] if lab == "maybe" else [lab + "=" + n])
        elif re.fullmatch(r"Reset", ln, re.I): continue
        else: return v
    return ";".join(out) if out else v


_MC_RX = re.compile(r"^\*norm:mc:(accounts|cal_days|report_cards|tx_filters|tx_rows|dialog_rows|dialog_inputs|dialog_fields)\*$")
_MC_MONEY = re.compile(r"^\(?[-\u2212]?[$€£¥]?[\d,]+\.\d\d\)?$|^\(?[-\u2212]?[\d,]+\.\d\d ?[A-Z$€£¥]*\)?$")


def _mc_nm(x): return re.sub(r"\s+", " ", str(x).replace("\u00a0", " ")).strip()


def _mc_cut(t):
    t = _mc_nm(t); k = t.rfind(" ")
    if k > 0 and _MC_MONEY.match(t[k + 1:]): return t[:k], t[k + 1:]
    k2 = t.rfind(" ", 0, k) if k > 0 else -1
    if k2 > 0 and _MC_MONEY.match(t[k2 + 1:]): return t[:k2], t[k2 + 1:]
    return t, None


def mc_fn(kind):
    def f(v):
        if kind == "accounts":
            if not (isinstance(v, dict) and isinstance(v.get("checked"), list)): return v
            out = []
            for it in v["checked"]:
                if not (isinstance(it, dict) and isinstance(it.get("text"), str)): return v
                nm, bal = _mc_cut(it["text"])
                out.append(("" if it.get("state") is True else "[ ] ") + (nm + "=" + bal if bal is not None else nm))
            return out
        if kind == "cal_days":
            if not (isinstance(v, list) and all(isinstance(x, str) or x is None for x in v)): return v
            if not any(isinstance(x, str) for x in v): return v
            out = []
            for cell in v:
                if cell is None: continue
                if "\n" not in cell and re.match(r"^\d{1,2}\|[^|]*\|", cell): out.append(cell); continue
                ls = [_mc_nm(x) for x in cell.split("\n") if x.strip()]
                m = re.match(r"^(\d{1,2})\b", ls[0]) if ls else None
                if not m: continue
                rest = ls[1:]; bal = next((x for x in rest if _MC_MONEY.match(x)), "")
                rows = list(rest)
                if bal: rows.remove(bal)
                out.append("%s|%s|%s" % (m.group(1), bal, ";".join(rows)))
            ds = [int(x.split("|", 1)[0]) for x in out]
            if ds and ds != list(range(1, len(ds) + 1)) and all(b > a for a, b in zip(ds, ds[1:])) and ds[-1] <= 31:
                pos = dict(zip(ds, out))
                out = [pos.get(d) for d in range(1, ds[-1] + 1)]
            return out
        if kind == "report_cards":
            if not (isinstance(v, dict) and isinstance(v.get("cards"), list)): return v
            out = []
            for c in v["cards"]:
                ls = [_mc_nm(x) for x in str(c).split("\n") if x.strip()]
                if len(ls) != 2: return v
                out.append(ls[0] + "=" + ls[1])
            lg = v.get("legend") or []
            if lg:
                if not (isinstance(lg, list) and len(lg) % 3 == 0 and len(lg) <= 18 and all(isinstance(x, str) for x in lg)): return v
                pal = ("#FF007AFF", "#FF34C759", "#FFFF9500", "#FFAF52DE", "#FFFF2D55", "#FF30B0C7")
                for i in range(0, len(lg), 3):
                    out.append("dist:OverviewLegendEntry { Name = %s, PercentageText = %s, AmountText = %s, Color = %s }" % (_mc_nm(lg[i]), _mc_nm(lg[i + 1]), _mc_nm(lg[i + 2]), pal[i // 3]))
            return out
        if kind == "tx_filters":
            if not isinstance(v, dict) or not isinstance(v.get("checked"), list): return v
            one = lambda k: (v.get(k) or [None])[0] if isinstance(v.get(k), list) else v.get(k)
            out = []
            if one("search") is not None: out.append("search=" + _mc_nm(one("search")))
            _kv = lambda x: (re.fullmatch(r"\[([^,\[\]]*), ([^\[\]]*)\]", x).group(2) if isinstance(x, str) and re.fullmatch(r"\[([^,\[\]]*), ([^\[\]]*)\]", x) else x)
            if one("period") is not None: out.append("Period=" + _mc_nm(_kv(one("period"))))
            if one("type") is not None: out.append("Type=" + _mc_nm(_kv(one("type"))))
            for it in v["checked"]:
                if not (isinstance(it, dict) and isinstance(it.get("text"), str)): return v
                if it.get("state") is not True: out.append("off:" + _mc_cut(it["text"])[0])
            return out
        if kind == "dialog_rows" and isinstance(v, list) and v and all(isinstance(r, dict) and "category" in r for r in v): return ["\u00d7"] * len(v)
        if kind == "dialog_rows":
            if not (isinstance(v, dict) and isinstance(v.get("rows"), list)): return v
            out = [_mc_nm(x) for x in (v.get("tabs") or []) if isinstance(x, str)]
            for r in v["rows"]:
                if not (isinstance(r, dict) and isinstance(r.get("text"), list)): return v
                t = [_mc_nm(x) for x in r["text"] if isinstance(x, str) and x.strip()]
                cb = [c for c in (r.get("checked") or []) if isinstance(c, dict) and not str(c.get("text") or "").strip()]
                if cb: t = ["[%s]" % ("x" if cb[0].get("state") is True else " ")] + t
                if t: out.append(" | ".join(t))
            return [re.sub(r"^(\d{4}-\d\d-\d\d) (\w{3})(?= \||$)", r"\1  \2", x) for x in out]
        if kind == "dialog_inputs" and isinstance(v, list) and v and all(isinstance(r, dict) and "name" in r and "amount" in r for r in v):
            out = {}
            for i, r in enumerate(v):
                lab = "Amount" if i == 0 else "\u00d7"
                for f_ in ("name", "amount"):
                    x = r.get(f_)
                    x = x[0] if isinstance(x, list) and len(x) == 1 else x
                    if not isinstance(x, str): return dict(_UNJ)
                    k = lab; j = 2
                    while k in out: k = "%s#%d" % (lab, j); j += 1
                    out[k] = _mc_nm(x)
            return out
        if kind == "dialog_inputs":
            if not isinstance(v, dict): return v
            return {("\U0001f5d3" if k == "Exchange Rates" and "Add rate" in v else k): x for k, x in v.items()}
        if kind in ("dialog_fields", "dialog_rows") and isinstance(v, list) and v and all(isinstance(r, dict) and "category" in r for r in v):
            if kind == "dialog_rows": return ["\u00d7"] * len(v)
            out = []
            for i, r in enumerate(v):
                c = r.get("category"); c = c[0] if isinstance(c, list) and c else ("" if isinstance(c, list) else c)
                if c is not None and not isinstance(c, str): return v
                out.append("%s=%s" % ("Amount" if i == 0 else "\u00d7", _mc_nm(c) if c else ""))
            return out
        if kind == "dialog_fields" and isinstance(v, dict) and isinstance(v.get("combos"), dict) and isinstance(v.get("radio", []), list):
            out = []
            for it in v.get("radio") or []:
                if not (isinstance(it, dict) and isinstance(it.get("text"), str)): return v
                out.append("(%s) %s" % ("\u2022" if it.get("state") is True else " ", _mc_nm(it["text"])))
            cmb = list(v["combos"].items())
            rad = {_mc_nm(it.get("text")) for it in v.get("radio") or [] if isinstance(it, dict)}
            if (rad & {"Expense", "Income", "Transfer"} or not rad) and {k for k, x in cmb if x} and {k for k, x in cmb if x} <= {"Payee", "Account", "Category"}:
                od = {"Payee": 0, "Account": 1, "Category": 2}; cmb.sort(key=lambda kv: od.get(kv[0], 3))
            for lab, vals in cmb:
                if not isinstance(vals, list): return v
                for x in vals:
                    if isinstance(x, str):
                        _m = re.fullmatch(r"\s*[A-Za-z_]\w*Item \{ (?:\w+ = [^,{}]*, )*Label = ([^{}]*?) \}\s*", x)
                        if _m: x = _m.group(1)
                    out.append("%s=%s" % (lab, _mc_nm(x) if isinstance(x, str) else ""))
            for it in v.get("checked") or []:
                if not (isinstance(it, dict) and isinstance(it.get("text"), str)): return v
                st_ = it.get("state")
                out.append("[%s] %s" % ("x" if st_ is True else (" " if st_ is False else "-"), _mc_nm(it["text"])))
            return out
        if kind == "dialog_fields":
            if not (isinstance(v, dict) and isinstance(v.get("scope_label"), list) and isinstance(v.get("checked"), list)): return v
            sc = v.get("scope") or []
            out = ["%s=AmountsStoreYear { Year = 0, Title = %s }" % (_mc_nm(l), _mc_nm(sc[i]) if i < len(sc) and isinstance(sc[i], str) else "") for i, l in enumerate(v["scope_label"])]
            for it in v["checked"]:
                if not (isinstance(it, dict) and isinstance(it.get("text"), str)): return v
                out.append("[%s] %s" % ("x" if it.get("state") is True else " ", _mc_nm(it["text"])))
            return out
        if kind == "tx_rows":
            if isinstance(v, dict) and v.get("text") == []: return []
            if isinstance(v, dict) and isinstance(v.get("rows"), list) and set(v) <= {"rows"}:
                out, date = [], ""
                for r in v["rows"]:
                    if not (isinstance(r, dict) and isinstance(r.get("text"), list)): return v
                    t = [_mc_nm(x) for x in r["text"] if isinstance(x, str) and x.strip()]
                    if t and re.match(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), ", t[0]): date = t.pop(0)
                    cb = next((c for c in (r.get("checked") or []) if isinstance(c, dict)), None)
                    out.append("|".join([date, "x" if (cb or {}).get("state") is True else "o"] + t))
                return out
            return v
        return v
    return f


_CCMENU = "*norm:cc_menu*"


def cc_menu(v):
    if not isinstance(v, list): return v
    out = []
    for it in v:
        if isinstance(it, str): t, en = it, None
        elif isinstance(it, dict) and isinstance(it.get("text"), str): t, en = it["text"], it.get("enabled")
        else: return v
        t = re.sub(r"\s+(?:Ctrl\+\S+|F\d+)$", "", re.sub(r"\s+", " ", t).strip())
        out.append(t + " (disabled)" if en is False else t)
    return out


_ELNULL = "*norm:empty_list_null*"


def empty_list_null(v): return None if v == [] else v


_BBFORMS = "*norm:bb_forms*"
_BBACCT = "*norm:bb_account*"


def _bb_account_res(res):
    def walk(o, u):
        if isinstance(o, str): return o.replace(u, "<user>")
        if isinstance(o, list): return [walk(x, u) for x in o]
        if isinstance(o, dict): return {k: (v if k == "_readErrors" else walk(v, u)) for k, v in o.items()}
        return o
    def f(sn):
        if not isinstance(sn, dict) or "account" not in sn: return sn
        sn = dict(sn); u = sn.pop("account")
        u = u.strip() if isinstance(u, str) else None
        return walk(sn, u) if u and len(u) > 2 else sn
    if not isinstance(res, dict): return res
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) if isinstance(p, dict) else p for p in res.get("per_step") or []]
    return r


def bb_forms(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if isinstance(x, dict) and "checked" in x:
            c = x["checked"]; y = {k: x[k] for k in x if k != "checked"}
            if c is True: y["value"] = "[x]"
            elif c is False: y["value"] = "[ ]"
            elif c is not None: y["value"] = dict(_UNJ)
            out.append(y)
        else: out.append(x)
    return out


_CBVT = "*norm:cb_view_target*"


def cb_view_target(v):
    if not (isinstance(v, dict) and "address" in v): return v
    import urllib.parse
    a, t = v.get("address"), v.get("text")
    if not isinstance(a, str) or "#" not in a or not isinstance(t, str) or not t.strip(): return None
    frag = urllib.parse.unquote(a.split("#", 1)[1])
    if not frag: return None
    return frag + ": " + _u16cut(re.sub(r"\s+", " ", t.replace("\u00a0", " ")).strip(), 60)


_PM_RX = re.compile(r"^\*norm:pm:(testnames|console|console_list|echo|kvtext|settings)\*$")
_PM_ECHO_KEYS = ("method", "path", "query", "headers", "body")
_PM_HDR_DROP = ("postman-token", "host", "connection", "content-length", "accept-encoding")


def pm_fn(kind):
    nm = lambda x: re.sub(r"\s+", " ", str(x).replace("\u00a0", " ")).strip()
    def f(v):
        if kind == "testnames":
            if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
            return [_u16cut(nm(x), 160).split(" | ")[0] for x in v]
        if kind == "console_list":
            if not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                return dict(_UNJ) if isinstance(v, str) else v
            out = []
            for x in v:
                t = nm(re.sub("[\u25b6\u25bc]", " ", x))
                if not t: continue
                if re.match(r"^[A-Z]+ \S", t): t = re.sub(r"\s+\d+(?:\.\d+)?\s*(?:ms)?$", "", t)
                out.append(_u16cut(t, 200))
            return out
        if kind == "settings":
            if not (isinstance(v, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in v)): return v
            out = {}
            for x in v:
                l = _u16cut(x["name"].strip(), 60); val = x.get("value")
                if isinstance(val, bool): out[l] = "ON" if val else "OFF"
                elif isinstance(val, str):
                    if l in out: l = l + " (2)"
                    out[l] = val
                else: return dict(_UNJ)
            return out
        if kind == "console":
            if isinstance(v, str): v = v.split("\n")
            if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
            out = []
            for x in v:
                t = nm(re.sub("[\u25b6\u25bc]", " ", x))
                if not t: continue
                if re.match(r"^[A-Z]+ \S", t): t = re.sub(r"\s+\d+(?:\.\d+)?\s*(?:ms)?$", "", t)
                out.append(_u16cut(t, 200))
            return "\n".join(out)
        if kind == "echo":
            if isinstance(v, str):
                try: v = json.loads(v)
                except Exception: return v
            if not isinstance(v, dict): return v
            if not all(k in v for k in _PM_ECHO_KEYS): return None
            h = v.get("headers")
            if isinstance(h, dict): v = dict(v, headers={k: x for k, x in h.items() if str(k).lower() not in _PM_HDR_DROP})
            return v
        if kind == "kvtext":
            if not isinstance(v, dict): return v
            out = {}
            for tb, rows in v.items():
                if not isinstance(rows, list): out[tb] = rows; continue
                ls = []
                for r in rows:
                    if isinstance(r, dict): k, val, on = r.get("key"), r.get("value"), r.get("on")
                    elif isinstance(r, list) and len(r) >= 2: k, val, on = r[0], r[1], (r[2] if len(r) > 2 else None)
                    else: return v
                    ls.append("%s: %s" % ("" if k is None else k, "" if val is None else val) + (" (off)" if on is False else ""))
                out[tb] = "\n".join(ls)
            return out
        return v
    return f


_FRAMESZ = "*norm:frame_size*"


def _js_round(x): import math; return int(math.floor(float(x) + 0.5))


def _frame_box(b):
    if isinstance(b, dict):
        w = b.get("w", b.get("width")); h = b.get("h", b.get("height"))
    elif isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b): w, h = b[2] - b[0], b[3] - b[1]
    else: return None
    return "%dx%d" % (_js_round(w), _js_round(h)) if isinstance(w, (int, float)) and isinstance(h, (int, float)) else None


def frame_size(v):
    if isinstance(v, str):
        items = [re.findall(r"(?<!\S)(\d+x\d+)(?!\S)", x) for x in v.split(" | ")]
        return " | ".join(x[0] for x in items if x) if any(items) else v
    one = _frame_box(v)
    if one is not None: return one
    if isinstance(v, list) and v and all(_frame_box(b) is not None for b in v): return " | ".join(_frame_box(b) for b in v)
    return v


_PAGENUMS = "*norm:page_nums*"


def page_nums(v):
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
    out = []
    for x in v:
        m = re.fullmatch(r"\s*Page\s+(\d+)(?:\s+of\s+\d+)?\s*", x, re.I)
        if not m: return v
        n = int(m.group(1))
        if n not in out: out.append(n)
    return sorted(out)


_BXMODAL = "*norm:bx_modal*"
_BX_TIME = re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4}, \d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?$")


def bx_modal(v):
    if not isinstance(v, str): return v
    ls = [re.sub(r"\s+", " ", x).strip() for x in v.replace("\r", "").split("\n")]
    ls = [x for x in ls if x]
    if not ls: return v
    return {"title": ls[0], "lines": ["<time>" if _BX_TIME.match(x) else x for x in ls[1:]]}


_ROWPIPE = "*norm:row_cells_pipe*"


def row_cells_pipe(v):
    if not (isinstance(v, list) and all(isinstance(r, list) and all(isinstance(x, str) for x in r) for r in v)): return v
    return [" | ".join(re.sub(r"\s+", " ", x).strip() for x in r) for r in v]


_OBSCARDS = "*norm:obs_cards_lines*"


def obs_cards_lines(v):
    if not isinstance(v, list) or not any(isinstance(r, list) for r in v): return v
    if not all(isinstance(r, list) for r in v): return dict(_UNJ)
    out = []
    for row in v[:50]:
        if not row or not all(isinstance(x, str) for x in row) or not any(x.strip() for x in row):
            out.append(dict(_UNJ)); continue
        text = " | ".join(re.sub(r"\s+", " ", x).strip() for x in row)
        out.append(text if text else dict(_UNJ))
    return out


_PAIRCOLON = "*norm:pair_colon*"


def pair_colon(v):
    if not (isinstance(v, list) and all(isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) for x in r) for r in v)): return v
    return ["%s: %s" % (re.sub(r"\s+", " ", k).strip(), re.sub(r"\s+", " ", x).strip()) for k, x in v]


def date_counts(v):
    if isinstance(v, list) and all(isinstance(x, str) for x in v): v = "\n".join(v)
    if not isinstance(v, str): return v
    return {"slash": len(_DC_SLASH.findall(v)), "monthName": len(_DC_MON.findall(v)), "iso": len(_DC_ISO.findall(v))}


def dialog_ids_fn(spec):
    mp = dict(x.split("=", 1) for x in spec.split("|") if "=" in x)
    mp = {k.strip(): g.strip() for k, g in mp.items()}
    def f(v):
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)): return v
        out = []
        for x in v:
            ttl = re.sub(r"[ \t]*×[ \t]*$", "", x.split("\n", 1)[0]).strip()
            out.append({"id": mp.get(ttl), "text": x})
        return out
    return f


def _tfr_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        if not isinstance(sn, dict): return sn
        sn2 = None
        for field, rows in rules:
            rv = sn.get(rows)
            if sn.get(field) is None and isinstance(rv, list) and all(isinstance(x, str) for x in rv):
                sn2 = dict(sn2 or sn); sn2[field] = "\n".join(rv)
        return sn2 if sn2 is not None else sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r
_SPARSE = "*norm:sparse_lines*"


def _sp_read(v):
    if isinstance(v, str): return {str(i + 1): l.rstrip() for i, l in enumerate(v.replace("\r\n", "\n").split("\n")) if l.strip() != ""}
    if isinstance(v, dict): return {k: (x.rstrip() if isinstance(x, str) else x) for k, x in v.items() if not (isinstance(x, str) and x.strip() == "")}
    return v


def _sp_key(key, fields):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                for f in fields:
                    if ps == f and isinstance(a["value"], dict): a["value"] = _sp_read(a["value"])
                    elif len(ps) == len(f) + 1 and ps[:len(f)] == f and isinstance(a["value"], str): a["value"] = a["value"].rstrip()
    return key


def trim(v):
    return v.strip() if isinstance(v, str) else v


_SEQENT = "*norm:seq_entries*"
_SE_MSG = re.compile(r"^(?P<a>.+?) (?:→|←|↔) (?P<b>.+?) \((?P<t>[^)]*)\): (?P<m>.*)$", re.S)
_SE_NOTE = re.compile(r"^note\s+(?:over|left of|right of)\s+[^:]+:\s?(?P<m>.*)$", re.S | re.I)
_SE_DIV = re.compile(r"^==(?::\s?(?P<m>.*))?$", re.S)
_SE_DROP = re.compile(r"^(?:participant:\s.*|space)$", re.S | re.I)
_SE_MD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")


def _se_text(x):
    if not isinstance(x, str): return x
    m = _SE_MSG.match(x) or _SE_NOTE.match(x)
    if m: return m.group("m")
    m = _SE_DIV.match(x)
    if m: return m.group("m") or None
    if _SE_DROP.match(x): return None
    return x


def _se_orig(v):
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and (_SE_MSG.match(x) or _SE_NOTE.match(x) or _SE_DIV.match(x) or _SE_DROP.match(x) or re.fullmatch(r"(?i)participant", x)) for x in v)


def seq_entries(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        t = _se_text(x)
        if t is None: continue
        if not isinstance(t, str): out.append(t); continue
        t = _SE_MD.sub(lambda m: m.group(1) or m.group(2) or m.group(3), t)
        out += [ln.strip() for ln in t.split("\n") if ln.strip()]
    return out
_COLONSP = "*norm:colon_space*"
_COLONSP_RX = re.compile(r"[ \t]+:")


def colon_space(v):
    return _COLONSP_RX.sub(":", v) if isinstance(v, str) else v


def heading_code(v):
    def one(x):
        if isinstance(x, dict) and "text" in x and isinstance(x.get("level"), int) and not isinstance(x.get("level"), bool):
            return "h%d:%s" % (x["level"], x["text"])
        return x
    if isinstance(v, list): return [one(x) for x in v]
    return one(v)
_INLWS = "*norm:inline_ws*"


def eol_ws(v):
    if not isinstance(v, str): return v
    return re.sub(r"[ \t]+(\r?)(?=\n|$)", r"\1", v)


def inline_ws(v):
    if not isinstance(v, str): return v
    def one(line):
        m = re.match(r"^([ \t]*)(.*)$", line, re.S)
        return m.group(1) + re.sub(r"[ \t]+", " ", m.group(2))
    return "\n".join(one(l) for l in v.split("\n"))


_MDLIST = "*norm:md_list*"
_MDLIST_RX = re.compile(r"^([ \t]*)(?:[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d{1,3}[.)][ \t]+)")


def md_list(v):
    if not isinstance(v, str): return v
    return "\n".join(_MDLIST_RX.sub(r"\1", l, count=1) for l in v.split("\n"))


_SUPSUB = "*norm:supsub*"
_SUPSUB_MAP = str.maketrans({**{c: d for c, d in zip("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")}, **{c: d for c, d in zip("₀₁₂₃₄₅₆₇₈₉", "0123456789")},
                             "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")", "ⁿ": "n", "ⁱ": "i",
                             "₊": "+", "₋": "-", "₌": "=", "₍": "(", "₎": ")", "ₐ": "a", "ₑ": "e", "ₒ": "o", "ₓ": "x", "ₕ": "h",
                             "ₖ": "k", "ₗ": "l", "ₘ": "m", "ₙ": "n", "ₚ": "p", "ₛ": "s", "ₜ": "t"})
_CARET_RX = re.compile(r"\^(?=[0-9+\-])")


def supsub(v):
    if not isinstance(v, str): return v
    return _CARET_RX.sub("", v.translate(_SUPSUB_MAP))


_NUM = "*norm:num*"
_SORTROWS = "*norm:sort_rows*"
_RELTOL_RX = re.compile(r"^\*tol:rel=([0-9.]+(?:e-?\d+)?)\*$")
_NUM_RX = re.compile(r"^\s*([+-]?)(\d{1,3}(?:[, \u00a0\u202f]\d{3})+|\d+)?(\.\d*)?([eE][+-]?\d+)?\s*$")


def _num_dec(v):
    if isinstance(v, bool): return None
    if isinstance(v, (int, float)):
        import decimal
        try: return decimal.Decimal(str(v))
        except Exception: return None
    if not isinstance(v, str): return None
    m = _NUM_RX.match(v)
    if not m or not (m.group(2) or (m.group(3) or "").strip(".")): return None
    import decimal
    try: return decimal.Decimal(m.group(1) + re.sub(r"[, \u00a0\u202f]", "", m.group(2) or "0") + (m.group(3) or "") + (m.group(4) or ""))
    except Exception: return None


def norm_num(v):
    if not isinstance(v, str): return v
    d = _num_dec(v)
    if d is None: return v
    t = format(d.normalize(), "f")
    if "." in t: t = t.rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t


def sort_rows(v):
    if not isinstance(v, str) or "\n" not in v: return v
    return "\n".join(sorted(v.split("\n")))


def _rel_pair(e, r, tol):
    a, b = _num_dec(e), _num_dec(r)
    if a is not None and b is not None and a != b:
        den = max(abs(a), abs(b))
        if den != 0 and abs(a - b) / den <= tol: return e
        return r
    if isinstance(e, list) and isinstance(r, list) and len(e) == len(r): return [_rel_pair(x, y, tol) for x, y in zip(e, r)]
    return r


def _rel_tol(res, key, rules):
    if not isinstance(res, dict): return res
    import decimal
    r = dict(res); per = [dict(p) for p in res.get("per_step") or []]; s0 = res.get("snap0")
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("kind") not in (None, "value") or a.get("op") == "re" or "value" not in a: continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                hit = [t for pat, t in rules if _ign_rest(a.get("path"), pat) is not None or (len(pat) <= len(ps) and _seg_eq(pat, ps[:len(pat)]))]
                if not hit: continue
                tol = decimal.Decimal(str(max(hit)))
                at = int(a.get("at", 0) or 0)
                if at <= 0:
                    if isinstance(s0, dict) and _get_path(s0, ps) is not None: s0 = _set_path(s0, ps, lambda v, e=a["value"]: _rel_pair(e, v, tol))
                    continue
                for p in per:
                    if p.get("index") == at - 1 and isinstance(p.get("snap"), dict) and _get_path(p["snap"], ps) is not None:
                        p["snap"] = _set_path(p["snap"], ps, lambda v, e=a["value"]: _rel_pair(e, v, tol))
    r["snap0"] = s0; r["per_step"] = per
    return r


def _derive_fn(key):
    import importlib, sys as _sys
    if HERE not in _sys.path: _sys.path.insert(0, HERE)
    D = importlib.import_module("derive")
    f = D.parse_rule(key)
    bx = key.startswith("*derive:box_px")
    def g(v, f=f, D=D):
        if bx and isinstance(v, dict) and "box" not in v: return v
        try: return f(v)
        except D.DeriveError: return {"__state__": "DERIVE_ERROR"}
    return g


def _derive_walk(v, parts, fn):
    if not parts: return fn(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_derive_walk(x, rest, fn) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _derive_walk(v[k], rest, fn); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _derive_walk(v[int(k)], rest, fn); return c
    return v


def _derive_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat, fn in rules:
            if isinstance(sn, dict): sn = _derive_walk(sn, pat, fn)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_AMPWS = "*keys:amp_ws*"


def _amp_ws_key(k):
    return re.sub(r"\s+", " ", str(k).replace("&", "")).strip() if isinstance(k, str) else k


_KEYDROP_RX = re.compile(r"^\*keys:drop:([^*@]+)\*$")
_KEYDROPT_RX = re.compile(r"^\*keys:drop:([^*@]+)@([A-Za-z0-9_,\-]+)\*$")


def key_drop_fn(ks):
    ks = {x.strip() for x in ks.split(",") if x.strip()}
    def f(v):
        if isinstance(v, dict): return {k: x for k, x in v.items() if k not in ks}
        if isinstance(v, list): return [f(x) if isinstance(x, dict) else x for x in v]
        return v
    return f


_FORMVALS_RX = re.compile(r"^\*norm:form_vals:([A-Za-z0-9_,\-]+)\*$")


_TFFV_RX = re.compile(r"^\*norm:tf_form_vals:([A-Za-z0-9_,\-]+)\*$")


def tf_form_vals(v):
    if isinstance(v, str): return v.split("=", 1)[1] if "=" in v else v
    if isinstance(v, dict):
        if isinstance(v.get("value"), str): return v["value"]
        if isinstance(v.get("checked"), bool): return "on" if v["checked"] else "off"
        return v
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if isinstance(x, str): out.append(x.split("=", 1)[1] if "=" in x else x)
        elif isinstance(x, dict) and "value" in x and isinstance(x["value"], str): out.append(x["value"])
        elif isinstance(x, dict) and isinstance(x.get("checked"), bool): out.append("on" if x["checked"] else "off")
        elif isinstance(x, dict) and "__state__" in x: out.append(x)
        else: return v
    return out


def form_vals(v):
    if not isinstance(v, list): return v
    out = []
    for x in v:
        if isinstance(x, list) and len(x) == 2: x = x[1]
        if isinstance(x, bool): out.append("[x]" if x else "[ ]")
        elif isinstance(x, str): out.append(x)
        else: return v
    return out


def _fv_subkey_paths(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                for pat in pats:
                    n = len(pat)
                    if len(ps) == n + 2 and ps[n + 1] == "1" and ps[n].isdigit() and all(q == "*" or q == p_ for p_, q in zip(ps[:n], pat)):
                        a["path"] = "/".join(ps[:n + 1])
    return key


def amp_ws_keys(v):
    if isinstance(v, dict): return {_amp_ws_key(k): x for k, x in v.items()}
    if isinstance(v, list): return [amp_ws_keys(x) if isinstance(x, dict) else x for x in v]
    return v


def _whole_walk(v, parts, fn):
    if not parts: return fn(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_whole_walk(x, rest, fn) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _whole_walk(v[k], rest, fn); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _whole_walk(v[int(k)], rest, fn); return c
    return v


def _whole_key(key, rules):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                for pat, fn in rules:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None: a["value"] = _whole_walk(a["value"], rest, fn)
    return key


def _whole_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat, fn in rules:
            if isinstance(sn, dict): sn = _whole_walk(sn, pat, fn)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_SORTED_RX = re.compile(r"^\*norm:sorted(?::([A-Za-z0-9_,\-]+))?\*$")


def _sorted_walk(v, parts):
    if not parts:
        if isinstance(v, list):
            return sorted(v, key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True, default=str))
        return v
    k, rest = parts[0], parts[1:]
    if k == "*" and isinstance(v, dict): return {kk: _sorted_walk(x, rest) for kk, x in v.items()}
    if k == "*": return [_sorted_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _sorted_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _sorted_walk(v[int(k)], rest); return c
    return v


def _sorted_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None: a["value"] = _sorted_walk(a["value"], rest)
    return key


def _sorted_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _sorted_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_VSSTRIP = "*norm:vs_strip*"


def vs_strip(v):
    if not isinstance(v, str): return v
    return v.replace("\ufe0e", "").replace("\ufe0f", "").replace("\u200d", "")


_REMASK_RX = re.compile(r"^\*re_mask:(.+)\*$")


def re_mask_fn(rx):
    def f(v):
        if not isinstance(v, str): return v
        return rx.sub(lambda m: re.sub(r"\d+", "⟨n⟩", m.group(0)), v)
    return f


def nonbmp_fffd(v):
    if not isinstance(v, str): return v
    return "".join("\ufffd" if (ord(ch) > 0xFFFF or ch == "\ufffd") else ch for ch in v)


def css_extract(text, props=("background", "filter")):
    if not isinstance(text, str): return None
    out, i, n = [], 0, len(text)
    while i < n:
        hit = None
        for p in props:
            j = text.find(p, i)
            while j >= 0:
                k = j + len(p)
                while k < n and text[k] in " \t": k += 1
                if k < n and text[k] == ":" and (j == 0 or not (text[j - 1].isalnum() or text[j - 1] in "-_")): break
                j = text.find(p, j + 1)
            if j >= 0 and (hit is None or j < hit[0]): hit = (j, k)
        if hit is None: break
        j, k = hit
        depth, quote, esc, m = 0, None, False, k + 1
        while m < n:
            ch = text[m]
            if quote:
                if esc: esc = False
                elif ch == "\\": esc = True
                elif ch == quote: quote = None
            elif ch in "'\"": quote = ch
            elif ch in "([{": depth += 1
            elif ch in ")]}": depth -= 1
            elif ch == ";" and depth == 0: break
            m += 1
        if m >= n: break
        out.append(text[j:m + 1])
        i = m + 1
    return "\n".join(out) if out else None


def _css_leaf(v, props):
    r = css_extract(v, props) if isinstance(v, str) else None
    return r if r is not None else v


def url_path(v):
    if not isinstance(v, str): return v
    m = re.match(r"^\s*[A-Za-z][A-Za-z0-9+.\-]*://[^/?#\s]*([^\s]*)\s*$", v)
    if not m: return v
    rest = m.group(1) or ""
    return rest if rest.startswith("/") else "/" + rest


def _fn_walk(v, parts, fn):
    if not parts:
        if isinstance(v, list): return [_fn_walk(x, [], fn) for x in v]
        if isinstance(v, dict): return {k: _fn_walk(x, [], fn) for k, x in v.items()}
        return fn(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_fn_walk(x, rest, fn) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _fn_walk(v[k], rest, fn); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _fn_walk(v[int(k)], rest, fn); return c
    return v


def _key_rest(path, pat):
    rest = _ign_rest(path, pat)
    if rest is not None: return rest
    ps = [x for x in str(path or "").split("/") if x != ""]
    return [] if len(pat) <= len(ps) and _seg_eq(pat, ps[:len(pat)]) else None


def _fn_key(key, rules):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re" or "value" not in a: continue
                for pat, fn in rules:
                    rest = _key_rest(a.get("path"), pat)
                    if rest is not None: a["value"] = _fn_walk(a["value"], rest, fn)
    return key


def _fn_res(res, rules):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat, fn in rules:
            if isinstance(sn, dict): sn = _fn_walk(sn, pat, fn)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_CTOK_RX = re.compile(r"#[0-9A-Fa-f]{6}(?![0-9A-Fa-f])|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}")


def _ctok_vals(tok):
    if tok.startswith("#"): return tuple(int(tok[1 + i:3 + i], 16) for i in (0, 2, 4))
    return tuple(int(x) for x in re.findall(r"\d{1,3}", tok.split("(", 1)[1]))


def _hexcase(t):
    h = t[1:] if t.startswith("#") else t
    lo, up = any(c in "abcdef" for c in h), any(c in "ABCDEF" for c in h)
    return "mixed" if lo and up else ("lower" if lo else ("upper" if up else ""))


def _case_ok(x, y):
    if not (x.startswith("#") and y.startswith("#")): return True
    a, b = _hexcase(x), _hexcase(y)
    return not a or not b or a == b


def _tol_text(e, r, n):
    te, tr = _CTOK_RX.findall(e), _CTOK_RX.findall(r)
    if not te or len(te) != len(tr) or _CTOK_RX.sub("\0", e) != _CTOK_RX.sub("\0", r): return r
    for x, y in zip(te, tr):
        if x.startswith("#") != y.startswith("#"): return r
        if x != y and x.lower() == y.lower(): return r
        if not _case_ok(x, y): return r
        vx, vy = _ctok_vals(x), _ctok_vals(y)
        if len(vx) != len(vy) or any(abs(p - q) > n for p, q in zip(vx, vy)): return r
    return e


def _tol_pair(e, r, n):
    if isinstance(e, str) and isinstance(r, str):
        a, b = _rgb(e), _rgb(r)
        if a and b and e.strip().upper() != r.strip().upper() and _case_ok(e.strip(), r.strip()) and all(abs(x - y) <= n for x, y in zip(a, b)): return e
        if re.fullmatch(r"\s*-?\d+\s*", e) and re.fullmatch(r"\s*-?\d+\s*", r):
            return e if e.strip() != r.strip() and abs(int(e) - int(r)) <= n else r
        if not (a and b) and e != r: return _tol_text(e, r, n)
        return r
    if _num(e) and _num(r) and not isinstance(e, bool) and not isinstance(r, bool):
        try:
            if abs(float(e) - float(r)) <= n and float(e) != float(r): return e
        except (TypeError, ValueError): pass
        return r
    if isinstance(e, list) and isinstance(r, list) and len(e) == len(r): return [_tol_pair(x, y, n) for x, y in zip(e, r)]
    if isinstance(e, dict) and isinstance(r, dict): return {k: (_tol_pair(e[k], x, n) if k in e else x) for k, x in r.items()}
    return r


def _color_tol(res, key, rules):
    if not isinstance(res, dict): return res
    r = dict(res); per = [dict(p) for p in res.get("per_step") or []]; s0 = res.get("snap0")
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("kind") not in (None, "value") or a.get("op") == "re" or "value" not in a: continue
                if str(a.get("op") or "").startswith(("ne", "not")): continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                hit = [n for pat, n in rules if _ign_rest(a.get("path"), pat) is not None or (len(pat) <= len(ps) and _seg_eq(pat, ps[:len(pat)]))]
                if not hit: continue
                at = int(a.get("at", 0) or 0)
                if at <= 0:
                    if isinstance(s0, dict) and _get_path(s0, ps) is not None: s0 = _set_path(s0, ps, lambda v, e=a["value"]: _tol_pair(e, v, max(hit)))
                    continue
                for p in per:
                    if p.get("index") == at - 1 and isinstance(p.get("snap"), dict) and _get_path(p["snap"], ps) is not None:
                        p["snap"] = _set_path(p["snap"], ps, lambda v, e=a["value"]: _tol_pair(e, v, max(hit)))
    r["snap0"] = s0; r["per_step"] = per
    return r


def _plain_rows(m):
    if not any(_is_new_rule(k) for k in m): return m, None
    nr = None
    for k in m:
        mm = _NEAR_RX.match(k)
        if mm: nr = float(mm.group(1))
        mh = _HUE_RX.match(k)
        if mh: nr = ("hue", float(mh.group(1)), float(mh.group(2)), float(mh.group(3)))
    return {k: g for k, g in m.items() if not _is_new_rule(k)}, nr


def _num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)


def _rgb(h):
    mm = _HEX_RX.match(h.strip()) if isinstance(h, str) else None
    return tuple(int(mm.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if mm else None


def _equiv_val(v, m, nr=None):
    if _num(v):
        t = str(v)
        for k, g in m.items():
            if not k.startswith("re:") and k != "*norm:slug*" and k == t: return g
        return v
    r = _equiv_one(v, m)
    if nr is None or r is not v or not isinstance(v, str): return r
    o = _rgb(v)
    if o is None: return v
    if isinstance(nr, tuple): return _hue_map(v, o, m, nr)
    ds = sorted((sum((a - b) ** 2 for a, b in zip(o, c)) ** 0.5, g) for k, g in m.items() for c in [_rgb(k)] if c is not None)
    if not ds or ds[0][0] > nr or (len(ds) > 1 and ds[1][0] == ds[0][0]): return v
    return ds[0][1]


def _hue(c):
    r, g, b = c; mx, mn = max(c), min(c); d = mx - mn
    if d == 0: return None
    if mx == r: h = 60.0 * (((g - b) / d) % 6)
    elif mx == g: h = 60.0 * ((b - r) / d + 2)
    else: h = 60.0 * ((r - g) / d + 4)
    return h % 360.0


def _hue_map(v, o, m, nr):
    _, smax, vmin, gap = nr
    s = max(o) - min(o)
    if o == (255, 255, 255): return v
    pal = [(k, g, c) for k, g in m.items() for c in [_rgb(k)] if c is not None]
    if s <= smax:
        if sum(o) / 3.0 < vmin: return v
        greys = [g for k, g, c in pal if max(c) - min(c) <= smax]
        return greys[0] if len(set(greys)) == 1 else v
    h = _hue(o)
    hs = sorted((min(abs(h - hp), 360.0 - abs(h - hp)), g) for k, g, c in pal if max(c) - min(c) > smax for hp in [_hue(c)])
    if not hs: return v
    if len(hs) > 1 and hs[1][0] - hs[0][0] < gap: return v
    return hs[0][1]


def _map_path(cur, parts, m, nr):
    if not parts: return cur
    k, rest = parts[0], parts[1:]
    if k == "*":
        if not isinstance(cur, list): return cur
        return [(_equiv_val(x, m, nr) if not isinstance(x, (dict, list)) else x) if not rest else _map_path(x, rest, m, nr) for x in cur]
    if isinstance(cur, dict) and k in cur: nxt = cur[k]; c = dict(cur)
    elif isinstance(cur, list) and k.isdigit() and int(k) < len(cur): nxt = cur[int(k)]; c = list(cur); k = int(k)
    else: return cur
    if rest: c[k] = _map_path(nxt, rest, m, nr)
    elif isinstance(nxt, list): c[k] = [_equiv_val(x, m, nr) for x in nxt]
    else: c[k] = _equiv_val(nxt, m, nr)
    return c


def equiv_rules(app):
    out = {"b1": {}, "ignore": []}
    for f, m in field_equiv(app).items():
        for k in m:
            if k == _VISIBLE_LINE_V2:
                out.setdefault("cb_simple", []).append((f.split("/"), visible_line_v2))
            elif k.startswith("*b1:") and k.endswith("*"):
                for nm in k[4:-1].split(","):
                    if nm.strip(): out["b1"].setdefault(f, []).append({nm.strip(): True})
            elif k == "*ignore*": out["ignore"].append(f.split("/"))
            elif k == "*keys:gt_subset*": out.setdefault("subset", []).append(f.split("/"))
            elif k == "*norm:ws_fold*": out.setdefault("ws_fold", []).append(f.split("/"))
            elif k == "*norm:level_indent*": out.setdefault("level_indent", []).append(f.split("/"))
            elif k == "*norm:json*": out.setdefault("json", []).append(f.split("/"))
            elif k == "*norm:mod_star*": out.setdefault("mod_star", []).append(f.split("/"))
            elif k == "*norm:scalar*": out.setdefault("scalar", []).append(f.split("/"))
            elif k == _NONBMP: out.setdefault("nonbmp", []).append(f.split("/"))
            elif k == _EOLWS: out.setdefault("eol_ws", []).append(f.split("/"))
            elif k == _NLFOLD: out.setdefault("nl_fold", []).append(f.split("/"))
            elif k == _VISWS: out.setdefault("vis_ws", []).append(f.split("/"))
            elif k == _SPLITLINES: out.setdefault("split_lines", []).append(f.split("/"))
            elif k == _HEADCODE: out.setdefault("heading_code", []).append(f.split("/"))
            elif k == _COLONSP: out.setdefault("colon_space", []).append(f.split("/"))
            elif k == _TRIM: out.setdefault("trim", []).append(f.split("/"))
            elif k == _RELTIME: out.setdefault("rel_time", []).append(f.split("/"))
            elif k == _SPARSE: out.setdefault("sparse_lines", []).append(f.split("/"))
            elif _TFR_RX.match(k): out.setdefault("text_from_rows", []).append((f, _TFR_RX.match(k).group(1)))
            elif k == _CELLSJ: out.setdefault("cells_join", []).append(f.split("/"))
            elif k == _MSGK: out.setdefault("msg_kind", []).append(f.split("/"))
            elif k == _INTL: out.setdefault("int_list", []).append(f.split("/"))
            elif k == _PAIRJ: out.setdefault("pair_join", []).append(f.split("/"))
            elif k == _DROPE: out.setdefault("drop_empty", []).append(f.split("/"))
            elif k == _RADIO: out.setdefault("radio_sel", []).append(f.split("/"))
            elif k == _TODAY: out.setdefault("today", []).append(f.split("/"))
            elif k == _CHNAV: out.setdefault("change_nav", []).append(f.split("/"))
            elif k == _CASEF: out.setdefault("casefold", []).append(f.split("/"))
            elif k == _LASTNUM: out.setdefault("last_num", []).append(f.split("/"))
            elif k == _EMPTYNULL: out.setdefault("empty_null", []).append(f.split("/"))
            elif k == _STRIPHASH: out.setdefault("strip_hash", []).append(f.split("/"))
            elif k == _BASENAME: out.setdefault("basename", []).append(f.split("/"))
            elif k == _PICKSEL: out.setdefault("pick_selected", []).append(f.split("/"))
            elif k == _SIDEP: out.setdefault("side_pairs", []).append(f.split("/"))
            elif k == _STRLEN: out.setdefault("str_len", []).append(f.split("/"))
            elif k == _PAIRSD: out.setdefault("pairs_dict", []).append(f.split("/"))
            elif _RESTRIP_RX.match(k):
                try: out.setdefault("re_strip", []).append((f.split("/"), re_strip_fn(re.compile(_RESTRIP_RX.match(k).group(1)))))
                except re.error: pass
            elif k == _LISTLEN: out.setdefault("list_len", []).append(f.split("/"))
            elif k == _BOXOR: out.setdefault("box_orient", []).append(f.split("/"))
            elif k == _ONEITEM: out.setdefault("one_item", []).append(f.split("/"))
            elif _LBLORD_RX.match(k): out.setdefault("label_order", []).append((f.split("/"), label_order_fn(_LBLORD_RX.match(k).group(1))))
            elif k == _GLYPHB: out.setdefault("glyph_bool", []).append(f.split("/"))
            elif k == _DATECNT: out.setdefault("date_counts", []).append(f.split("/"))
            elif k == _DOCCARDS: out.setdefault("doc_cards", []).append(f.split("/"))
            elif k == _RSLINES: out.setdefault("rs_line_count", []).append(f.split("/"))
            elif k == _RSLEN: out.setdefault("rs_len", []).append(f.split("/"))
            elif k == _SPLITNL: out.setdefault("split_nl", []).append(f.split("/"))
            elif k == _GRIDC: out.setdefault("grid_cells", []).append(f.split("/"))
            elif k == _MINUS: out.setdefault("minus_sign", []).append(f.split("/"))
            elif k == _CELLWS: out.setdefault("cell_ws", []).append(f.split("/"))
            elif k == _WFOLD: out.setdefault("w_fold", []).append(f.split("/"))
            elif k == _DICEHEAD: out.setdefault("cb_simple", []).append((f.split("/"), dice_head))
            elif k == _CALCHEAD: out.setdefault("cb_simple", []).append((f.split("/"), calc_head))
            elif k == _B24GRID: out.setdefault("cb_simple", []).append((f.split("/"), b24_grid))
            elif k == _B24CWS: out.setdefault("cb_simple", []).append((f.split("/"), b24_clean_ws))
            elif k == _B24CLMARK: out.setdefault("cb_simple", []).append((f.split("/"), b24_cl_mark))
            elif k == _B24USER: out.setdefault("cb_simple", []).append((f.split("/"), b24_user))
            elif k == _CKVDATEFMT: out.setdefault("cb_simple", []).append((f.split("/"), ckv_datefmt))
            elif k == _DVNOWPAIRS: out.setdefault("dv_now_pairs", []).append(f.split("/"))
            elif k == _B24PAGE: out.setdefault("cb_simple", []).append((f.split("/"), b24_page))
            elif k == _B24PRI: out.setdefault("cb_simple", []).append((f.split("/"), b24_priority))
            elif k == _BBFORMS: out.setdefault("cb_simple", []).append((f.split("/"), bb_forms))
            elif k == _WFCOMPL: out.setdefault("cb_simple", []).append((f.split("/"), wf_completed))
            elif k == _GBFILLMODE: out.setdefault("cb_simple", []).append((f.split("/"), gb_fill_mode))
            elif k == _TTSRCGRP: out.setdefault("cb_simple", []).append((f.split("/"), tt_src_groups))
            elif k == _MLINPUTS: out.setdefault("cb_simple", []).append((f.split("/"), ml_inputs))
            elif k == _MLQUOTA: out.setdefault("cb_simple", []).append((f.split("/"), ml_quota))
            elif k == _GBFORMSCTL: out.setdefault("cb_simple", []).append((f.split("/"), gb_forms_ctl))
            elif k == _GBEDITROWS: out.setdefault("cb_simple", []).append((f.split("/"), gb_edit_rows))
            elif k == _BXSAVED: out.setdefault("cb_simple", []).append((f.split("/"), bx_saved))
            elif k == _OBSVTMD: out.setdefault("cb_simple", []).append((f.split("/"), obs_vt_md))
            elif k == _AMROWS: out.setdefault("cb_simple", []).append((f.split("/"), am_rows))
            elif k == _OBSSET: out.setdefault("cb_simple", []).append((f.split("/"), obs_settings))
            elif k == _OBSSIDETABS: out.setdefault("cb_simple", []).append((f.split("/"), obs_side_tabs))
            elif k == _RGBAVG: out.setdefault("cb_simple", []).append((f.split("/"), rgb_avg_dark))
            elif _FKTOG_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), fork_toggles_fn(_FKTOG_RX.match(k).group(1))))
            elif _OBSTREE_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), obs_tree_fn(_OBSTREE_RX.match(k).group(1))))
            elif k == _MCRECLOAD: out.setdefault("mc_rec_loaded", []).append(f)
            elif k == _MCPAGE: out.setdefault("cb_simple", []).append((f.split("/"), mc_page))
            elif _CBTABLE_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), cb_table_fn(_CBTABLE_RX.match(k).group(1))))
            elif k == _TABROWHEAD: out.setdefault("cb_simple", []).append((f.split("/"), tab_row_head))
            elif k == _BJHIST: out.setdefault("cb_simple", []).append((f.split("/"), bj_history))
            elif k == _PRESSJOIN: out.setdefault("cb_simple", []).append((f.split("/"), pressed_join))
            elif k == _RK2LINES: out.setdefault("cb_simple", []).append((f.split("/"), rk2_lines))
            elif k in (_OBSHEAD, _OBSLINKS): out.setdefault("cb_simple", []).append((f.split("/"), obs_headings if k == _OBSHEAD else obs_links))
            elif k in (_OBSSML, _OBSPDH): out.setdefault("cb_simple", []).append((f.split("/"), obs_search_groups if k == _OBSSML else obs_pd_headings))
            elif k == _FKDIFF: out.setdefault("fk_diff", []).append(f)
            elif k == _STFIELDS: out.setdefault("cb_simple", []).append((f.split("/"), st_fields))
            elif k == _STCALOFF: out["st_caloffset"] = True
            elif k == _STROWH: out.setdefault("cb_simple", []).append((f.split("/"), st_row_height))
            elif k == _OMNIMSG: out.setdefault("cb_simple", []).append((f.split("/"), omni_messages))
            elif k == _CALCERR: out.setdefault("cb_simple", []).append((f.split("/"), calc_errstr))
            elif k == _STSUMSP: out.setdefault("cb_simple", []).append((f.split("/"), st_summary_sp))
            elif k in (_ENPLIST, _ENPSIDE): out.setdefault("cb_simple", []).append((f.split("/"), enp_list if k == _ENPLIST else enp_sidebar))
            elif k == _ANYDONE: out.setdefault("cb_simple", []).append((f.split("/"), any_done))
            elif _CBPR_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), cb_page_result_fn(_CBPR_RX.match(k).group(1))))
            elif k == _ASGROUPS: out.setdefault("cb_simple", []).append((f.split("/"), asana_groups))
            elif k == _CALCBIG: out.setdefault("cb_simple", []).append((f.split("/"), calc_big))
            elif k == _VALSONOFF: out.setdefault("cb_simple", []).append((f.split("/"), vals_on_off))
            elif k == _BOOLLC: out.setdefault("cb_simple", []).append((f.split("/"), bool_on_off_lc))
            elif k == _ANYGROUPS: out.setdefault("cb_simple", []).append((f.split("/"), any_groups))
            elif k == _DYNBOX: out.setdefault("cb_simple", []).append((f.split("/"), dyn_boxes))
            elif k == _ATPAGE: out.setdefault("cb_simple", []).append((f.split("/"), at_page))
            elif k in (_OMNIMULTI, _OMNIUNIT): out.setdefault("cb_simple", []).append((f.split("/"), omni_multi if k == _OMNIMULTI else omni_unit))
            elif k == _ERRUNJ: out.setdefault("err_unj", []).append(f)
            elif _FLATBY_RX.match(k): out.setdefault("flat_by", []).append((f, _FLATBY_RX.match(k).group(1)))
            elif k == _ANYPAGE: out.setdefault("cb_simple", []).append((f.split("/"), any_page))
            elif k == _ANYCRUMB: out.setdefault("cb_simple", []).append((f.split("/"), any_crumb))
            elif k == _ANYSUG: out.setdefault("cb_simple", []).append((f.split("/"), any_suggest))
            elif k == _ANYENT: out.setdefault("cb_simple", []).append((f.split("/"), any_entries))
            elif k in (_WFLAYOUT, _WFPAGE): out.setdefault("cb_simple", []).append((f.split("/"), wf_layout if k == _WFLAYOUT else wf_page))
            elif k == _WFTREED:
                out.setdefault("cb_simple", []).append((f.split("/"), wf_tree_d))
                if f == "tree": out["wf_panes"] = True
            elif k == _WFNOTE: out.setdefault("cb_simple", []).append((f.split("/"), wf_note))
            elif k == _CKVTAGIDX: out.setdefault("cb_simple", []).append((f.split("/"), ckv_tagindex))
            elif k == _CKVTREE: out.setdefault("cb_simple", []).append((f.split("/"), ckv_tree))
            elif k == _ASPROJ: out.setdefault("cb_simple", []).append((f.split("/"), as_projects))
            elif k in (_KVPAIRS, _EVNDTITLE): out.setdefault("cb_simple", []).append((f.split("/"), kv_pairs if k == _KVPAIRS else evn_dtitle))
            elif k == _DEDUPF: out.setdefault("cb_simple", []).append((f.split("/"), dedup_first))
            elif k in (_BBCELL, _CUFIELDS, _DVCARD): out.setdefault("cb_simple", []).append((f.split("/"), {_BBCELL: bb_cell, _CUFIELDS: cu_fields, _DVCARD: dv_card}[k]))
            elif k == _FKREPOTABS: out.setdefault("cb_simple", []).append((f.split("/"), fk_repotabs))
            elif k == _CUDOCST: out.setdefault("cb_simple", []).append((f.split("/"), cu_docstruct))
            elif k == _BBGANTT: out.setdefault("cb_simple", []).append((f.split("/"), bb_gantt_lines))
            elif k == _ENPEDIT: out.setdefault("cb_simple", []).append((f.split("/"), enp_editor))
            elif k == _CKVPAGE: out.setdefault("cb_simple", []).append((f.split("/"), ckv_page))
            elif k == _CKVLISTNAME: out.setdefault("cb_simple", []).append((f.split("/"), ckv_listname))
            elif k == _ENPROWSUB: out.setdefault("cb_simple", []).append((f.split("/"), enp_rowsub))
            elif k == _BOXGLYPH: out.setdefault("pfx_once", []).append((f.split("/"), box_glyph))
            elif k == _CJKWS: out.setdefault("pfx_once", []).append((f.split("/"), cjk_ws))
            elif _PFXONCE_RX.match(k): out.setdefault("pfx_once", []).append((f.split("/"), prefix_once_fn(_PFXONCE_RX.match(k).group(1))))
            elif k in (_TGARIA, _TGRUN): out.setdefault("cb_simple", []).append((f.split("/"), tg_aria_bool if k == _TGARIA else tg_running))
            elif k == _TGMAIN: out["tg_main"] = True
            elif k == _CUORDER: out["cu_order"] = True
            elif k == _OMNIPIN: out["omni_pinned"] = True
            elif k == _EVNWID: out.setdefault("cb_simple", []).append((f.split("/"), evn_widgets))
            elif k == _TFFORM: out.setdefault("cb_simple", []).append((f.split("/"), tf_form))
            elif k == _TUMEV: out["tu_mev"] = True
            elif k == _BBACCT: out["bb_account"] = True
            elif k == _CCSEL: out.setdefault("cb_simple", []).append((f.split("/"), cc_sel))
            elif k == _DVTEXTS: out.setdefault("cb_simple", []).append((f.split("/"), dv_texts))
            elif k == _ASGNAME: out.setdefault("cb_simple", []).append((f.split("/"), as_group_name))
            elif k == _QJVIEW: out.setdefault("cb_simple", []).append((f.split("/"), qj_view))
            elif k == _IGPAGE: out.setdefault("cb_simple", []).append((f.split("/"), ig_page))
            elif k == _OMNIMSGSTR: out["omni_msgstr"] = True
            elif k == _BOOLBOX: out.setdefault("cb_simple", []).append((f.split("/"), bool_box))
            elif k == _BBKIND: out.setdefault("cb_simple", []).append((f.split("/"), bb_kind))
            elif k == _ASHEAD: out.setdefault("cb_simple", []).append((f.split("/"), as_header))
            elif k == _NONEUNJ: out.setdefault("cb_simple", []).append((f.split("/"), none_unj))
            elif k == _TTFSTATE: out.setdefault("cb_simple", []).append((f.split("/"), tt_focus_state))
            elif k == _TTFIDLE: out.setdefault("cb_simple", []).append((f.split("/"), tt_focus_idle))
            elif k == _TTFMODE: out.setdefault("cb_simple", []).append((f.split("/"), tt_focus_mode))
            elif k == _TTPAGE: out.setdefault("cb_simple", []).append((f.split("/"), tt_page))
            elif k == _BBDLG: out.setdefault("cb_simple", []).append((f.split("/"), bb_dialog))
            elif k == _MLLINES: out.setdefault("cb_simple", []).append((f.split("/"), ml_lines))
            elif k == _TUFMT: out.setdefault("cb_simple", []).append((f.split("/"), tu_format))
            elif k == _TFHOME: out.setdefault("cb_simple", []).append((f.split("/"), tf_home))
            elif k == _ASNAMES: out["as_names"] = True
            elif k == _MCDOC: out.setdefault("cb_simple", []).append((f.split("/"), mc_doc))
            elif k == _DVSEARCH: out.setdefault("cb_simple", []).append((f.split("/"), dv_search))
            elif k == _TUVBODY: out.setdefault("cb_simple", []).append((f.split("/"), tu_viewer_body))
            elif k == _TTACT: out.setdefault("cb_simple", []).append((f.split("/"), tt_active))
            elif k == _TTACTS: out.setdefault("cb_simple", []).append((f.split("/"), tt_active_str))
            elif k == _QJ464: out["qj_464"] = True
            elif k == _TCFORMS: out.setdefault("cb_simple", []).append((f.split("/"), tc_forms_order))
            elif _NULLUNLESS_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), null_unless_fn(re.compile(_NULLUNLESS_RX.match(k).group(1)))))
            elif k == _TTGROUPS: out.setdefault("cb_simple", []).append((f.split("/"), tt_groups))
            elif k == _ADSIDE: out["ad_sidebar"] = True
            elif k == _ASGAL: out.setdefault("cb_simple", []).append((f.split("/"), as_gallery_cat))
            elif k == _IGCELL: out.setdefault("cb_simple", []).append((f.split("/"), ig_cell))
            elif k == _IGDLG: out.setdefault("cb_simple", []).append((f.split("/"), ig_dlg_blocks))
            elif k == _DYNBM: out.setdefault("cb_simple", []).append((f.split("/"), dyn_bm_lines))
            elif k == _DYNRES: out.setdefault("cb_simple", []).append((f.split("/"), dyn_results))
            elif k == _DYNFILES: out.setdefault("cb_simple", []).append((f.split("/"), dyn_files))
            elif k == _ASSTAB: out.setdefault("cb_simple", []).append((f.split("/"), as_search_tab))
            elif k == _ADCOLL: out.setdefault("cb_simple", []).append((f.split("/"), ad_collapsed))
            elif k == _STGROUPS: out.setdefault("cb_simple", []).append((f.split("/"), st_groups))
            elif k == _TGELAP: out.setdefault("cb_simple", []).append((f.split("/"), tg_elapsed))
            elif k == _TGPROJ: out.setdefault("cb_simple", []).append((f.split("/"), tg_project))
            elif k == _TGTAGS: out.setdefault("cb_simple", []).append((f.split("/"), tg_tags))
            elif k == _TGDLG: out.setdefault("cb_simple", []).append((f.split("/"), tg_dialog))
            elif k == _GBCHART: out.setdefault("cb_simple", []).append((f.split("/"), gb_chart))
            elif k == _GBTXND: out.setdefault("cb_simple", []).append((f.split("/"), gb_txn_detail))
            elif k == _OMNISTEPS: out.setdefault("cb_simple", []).append((f.split("/"), omni_steps))
            elif k == _JOINNL: out.setdefault("cb_simple", []).append((f.split("/"), join_nl))
            elif k == _DVSPIN: out.setdefault("cb_simple", []).append((f.split("/"), dv_spin))
            elif k == _DVBLOCKS: out.setdefault("cb_simple", []).append((f.split("/"), dv_blocks))
            elif k == _TFTABLES: out.setdefault("cb_simple", []).append((f.split("/"), tf_tables))
            elif k == _DYNEDIT: out.setdefault("cb_simple", []).append((f.split("/"), dyn_editing))
            elif k == _TFSCORE: out.setdefault("cb_simple", []).append((f.split("/"), tf_score))
            elif k == _MCROWS: out.setdefault("cb_simple", []).append((f.split("/"), mc_rows))
            elif k == _WFCOL: out.setdefault("cb_simple", []).append((f.split("/"), wf_col))
            elif k == _WFFMT: out.setdefault("cb_simple", []).append((f.split("/"), wf_fmt))
            elif k == _MCDOCTEXT: out.setdefault("cb_simple", []).append((f.split("/"), mc_doctext))
            elif k == _EVNLHT: out.setdefault("cb_simple", []).append((f.split("/"), evn_lh_title))
            elif k == _BBTRAIL: out.setdefault("cb_simple", []).append((f.split("/"), bb_trail))
            elif k == _MCCHECKS: out.setdefault("cb_simple", []).append((f.split("/"), mc_checks))
            elif k == _EVNSET: out.setdefault("cb_simple", []).append((f.split("/"), evn_settings))
            elif k == _WFMARKS: out.setdefault("cb_simple", []).append((f.split("/"), wf_marks))
            elif k == _MLUNSORTED: out.setdefault("cb_simple", []).append((f.split("/"), ml_unsorted))
            elif k == _QJSTATS: out["qj_stats"] = True
            elif k == _QJSETV: out.setdefault("cb_simple", []).append((f.split("/"), qj_setval))
            elif _STLEAF.match(k): out.setdefault("cb_simple", []).append((f.split("/"), (lambda v, h=bool(_STLEAF.match(k).group(1)): st_leaf_text(v, h))))
            elif k == _TUSUBSHOWN: out.setdefault("cb_simple", []).append((f.split("/"), tu_subcal_shown))
            elif k == _DROPEMPTY2: out.setdefault("drop_empty_both", []).append(f.split("/"))
            elif k == _TUSETFORM: out.setdefault("cb_simple", []).append((f.split("/"), tu_set_form))
            elif k == _KSROWSORT: out.setdefault("rows_by_name", []).append(f.split("/"))
            elif k == _NLDROP2: out.setdefault("nl_drop_both", []).append((f.split("/"), nl_drop_both))
            elif k == _NLSOFT2: out.setdefault("nl_drop_both", []).append((f.split("/"), nl_soft_both))
            elif k == _TTINDENT: out.setdefault("cb_simple", []).append((f.split("/"), tt_row_indents))
            elif k == _EVNCAL: out.setdefault("cb_simple", []).append((f.split("/"), evn_cal_events))
            elif k == _BBSTATE: out.setdefault("cb_simple", []).append((f.split("/"), bb_state))
            elif k == _TCCELL: out.setdefault("cb_simple", []).append((f.split("/"), tc_cell))
            elif k == _TCTRAIL: out.setdefault("cb_simple", []).append((f.split("/"), tc_trail_empty))
            elif k == _BBSCALE: out.setdefault("cb_simple", []).append((f.split("/"), bb_scale))
            elif k == _BBDATES: out["bb_dates"] = True
            elif k == _GBSUMMARY: out.setdefault("cb_simple", []).append((f.split("/"), gb_summary))
            elif k == _GBTEXTS: out.setdefault("cb_simple", []).append((f.split("/"), gb_texts))
            elif k == _TFCARDS: out.setdefault("cb_simple", []).append((f.split("/"), tf_cards))
            elif k == _TFTEAMS: out["tf_teams"] = True
            elif k == _TGPAGE: out.setdefault("cb_simple", []).append((f.split("/"), tg_page))
            elif k in (_BXINLIST, _HEXLC): out.setdefault("cb_simple", []).append((f.split("/"), bx_inputlist if k == _BXINLIST else hex_lc))
            elif k == _MLPAGE: out.setdefault("cb_simple", []).append((f.split("/"), ml_page))
            elif k == _MLELEM: out.setdefault("cb_simple", []).append((f.split("/"), ml_elements))
            elif k == _DYNPAGE: out.setdefault("cb_simple", []).append((f.split("/"), dyn_page))
            elif k == _DYNDOC: out.setdefault("cb_simple", []).append((f.split("/"), dyn_doc))
            elif k == _DYNTREE: out.setdefault("cb_simple", []).append((f.split("/"), dyn_tree))
            elif k == _OBSSLIDES: out.setdefault("cb_simple", []).append((f.split("/"), obs_slides_part))
            elif k == _OBSVEXP: out.setdefault("cb_simple", []).append((f.split("/"), obs_vexp))
            elif k == _OBSCANVAS: out.setdefault("cb_simple", []).append((f.split("/"), obs_canvas))
            elif k == _DVGRIDICON: out.setdefault("cb_simple", []).append((f.split("/"), dv_grid_icons))
            elif k == _TTSIDETAGS: out.setdefault("cb_simple", []).append((f.split("/"), tt_sidebar_tags))
            elif k == _TTTIMEEDITS: out.setdefault("cb_simple", []).append((f.split("/"), tt_time_edits))
            elif k == _ISOUSDATE: out.setdefault("cb_simple", []).append((f.split("/"), iso_us_date))
            elif k == _GBTXNNOTE: out.setdefault("cb_simple", []).append((f.split("/"), gb_txns_note))
            elif k == _MCDRAWTOOL: out.setdefault("cb_simple", []).append((f.split("/"), mc_draw_tool))
            elif k == _OBSPDTASKS: out.setdefault("cb_simple", []).append((f.split("/"), obs_pd_tasks))
            elif k == _OBSBGRP: out.setdefault("cb_simple", []).append((f.split("/"), obs_base_groups))
            elif k == _IGTITLEDROP: out["ig_title_drop"] = True
            elif k == _EVNBLOCKS: out.setdefault("cb_simple", []).append((f.split("/"), evn_blocks))
            elif k == _DRVPAGE: out.setdefault("cb_simple", []).append((f.split("/"), drv_page))
            elif k == _EVNPAGE: out.setdefault("cb_simple", []).append((f.split("/"), evn_page))
            elif k == _FKLAYOUT: out.setdefault("cb_simple", []).append((f.split("/"), fork_layout))
            elif k == _ACCTRED: out["acct_redact"] = True
            elif k == _ACCTRED_IGP: out["acct_redact"] = "igp"
            elif k == _TGFOCUS: out["tg_focus"] = True
            elif k == _DVS2: out["dv_search2"] = True
            elif k == _DVRTOTAL: out["dv_rtotal"] = True
            elif k == _BBSVGT: out["bb_svgtexts"] = True
            elif k == _TCUSER: out["tc_user"] = True
            elif k == _ENPTOTP: out["enp_totp"] = True
            elif k == _ENPDETAIL: out.setdefault("cb_simple", []).append((f.split("/"), enp_detail))
            elif k == _ENPFOF: out.setdefault("cb_simple", []).append((f.split("/"), enp_fieldsof))
            elif k == _ENPVIEW: out.setdefault("cb_simple", []).append((f.split("/"), enp_view))
            elif k in (_ATHOME, _ATROWS): out.setdefault("cb_simple", []).append((f.split("/"), at_hometext if k == _ATHOME else at_rows))
            elif k == _ATROWCELLS: out.setdefault("cb_simple", []).append((f.split("/"), at_rowcells))
            elif k == _ATFIELDS: out.setdefault("cb_simple", []).append((f.split("/"), at_fields))
            elif k == _TRARCH: out.setdefault("cb_simple", []).append((f.split("/"), trello_archview))
            elif k in (_ENPPAGE, _ENPFAV, _DYNCOL, _DYNCOLOR, _B24CHK, _TRPAGE, _TRVIEW, _TRPANELS):
                out.setdefault("cb_simple", []).append((f.split("/"), {_ENPPAGE: enp_page, _ENPFAV: enp_fav, _DYNCOL: dyn_col, _DYNCOLOR: dyn_color,
                    _B24CHK: b24_checked, _TRPAGE: trello_page, _TRVIEW: trello_view, _TRPANELS: trello_panels}[k]))
            elif _PHEMPTY_RX.match(k): out.setdefault("ph_empty", []).append((f.split("/"), placeholder_empty_fn(_PHEMPTY_RX.match(k).group(1))))
            elif _NULLPG_RX.match(k): out.setdefault("empty_null_page", []).append((f, re.compile(_NULLPG_RX.match(k).group(1))))
            elif k == _DROPSF: out.setdefault("cb_simple", []).append((f.split("/"), drop_tail_select_files))
            elif k == _REVLIST: out.setdefault("reverse_list", []).append(f.split("/"))
            elif k == _MECHLINES: out.setdefault("mech_lines", []).append(f.split("/"))
            elif k == _RK2TEXT: out.setdefault("cb_simple", []).append((f.split("/"), rk2_text))
            elif k == _VLCARDS: out.setdefault("cb_simple", []).append((f.split("/"), value_label_cards))
            elif k == _CALCLINES: out.setdefault("cb_simple", []).append((f.split("/"), calc_lines))
            elif k == _CALCSTR: out.setdefault("cb_simple", []).append((f.split("/"), calc_str))
            elif k == _CALCKV: out.setdefault("cb_simple", []).append((f.split("/"), calc_kv))
            elif k == _FKZOOM: out.setdefault("cb_simple", []).append((f.split("/"), fk_zoom))
            elif k == _TABCELLS: out.setdefault("cb_simple", []).append((f.split("/"), tab_cells))
            elif k == _SQGRID: out.setdefault("cb_simple", []).append((f.split("/"), square_grid_keys))
            elif k == _BASEGRP: out.setdefault("base_group", []).append(f.split("/"))
            elif k == _BOOLONOFF: out.setdefault("bool_onoff", []).append(f.split("/"))
            elif _JOINNL_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), join_nl_fn(int(_JOINNL_RX.match(k).group(1)))))
            elif k == _PARENAB: out.setdefault("paren_abbr", []).append(f.split("/"))
            elif k in (_RSLINES2, _RSFIRST, _LFIRST, _LLAST, _URLHASH):
                out.setdefault("cb_simple", []).append((f.split("/"), {_RSLINES2: rs_lines, _RSFIRST: rs_first, _LFIRST: line_first, _LLAST: line_last, _URLHASH: url_hash}[k]))
            elif _WSTRUNC_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), ws_trunc_fn(int(_WSTRUNC_RX.match(k).group(1)))))
            elif _NLTRUNC_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), nl_trunc_fn(int(_NLTRUNC_RX.match(k).group(1)))))
            elif k == _BGTHEME: out.setdefault("cb_simple", []).append((f.split("/"), bg_theme))
            elif k == _ONELIST: out.setdefault("cb_simple", []).append((f.split("/"), one_list))
            elif k == _ITEMROOT: out.setdefault("item_root", []).append([x for x in f.split("/") if x != ""])
            elif _REVFOLD_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), rev_fold_fn(int(_REVFOLD_RX.match(k).group(1)))))
            elif _FLATN_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), flat_lines_fn(int(_FLATN_RX.match(k).group(1)))))
            elif k == _FLATLINES: out.setdefault("cb_simple", []).append((f.split("/"), flat_lines))
            elif k == _TCDL: out.setdefault("cb_simple", []).append((f.split("/"), tc_downloads))
            elif _WSLIST_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), ws_list_fn(_WSLIST_RX.match(k).group(1), int(_WSLIST_RX.match(k).group(2)))))
            elif _CBRES_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), cb_result_fn(_CBRES_RX.match(k).group(1))))
            elif _REBOOL_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), re_bool_fn(_REBOOL_RX.match(k).group(1))))
            elif _TABCOLS_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), tab_cols_fn(int(_TABCOLS_RX.match(k).group(1)))))
            elif _TABS2_RX.match(k): out.setdefault("tabs2", []).append((f.split("/"), tab_cols_fn(int(_TABS2_RX.match(k).group(1)))))
            elif _TABWF_RX.match(k):
                m_ = _TABWF_RX.match(k); out.setdefault("tabw_from", []).append((f.split("/"), m_.group(1), int(m_.group(2)), m_.group(3)))
            elif _INDTABS_RX.match(k): out.setdefault("tabs2", []).append((f.split("/"), indent_tabs_fn(int(_INDTABS_RX.match(k).group(1)))))
            elif _RNDDEC_RX.match(k): out.setdefault("tabs2", []).append((f.split("/"), round_dec_fn(int(_RNDDEC_RX.match(k).group(1)))))
            elif k == _WHTALLY: out.setdefault("cb_simple", []).append((f.split("/"), wheel_tally))
            elif k == _L2INDENT: out.setdefault("cb_simple", []).append((f.split("/"), line2_indent))
            elif k == _ROWCNT: out.setdefault("cb_simple", []).append((f.split("/"), row_count))
            elif _MC_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), mc_fn(_MC_RX.match(k).group(1))))
            elif _PM_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), pm_fn(_PM_RX.match(k).group(1))))
            elif k == _CBVT: out.setdefault("cb_simple", []).append((f.split("/"), cb_view_target))
            elif k == _ELNULL: out.setdefault("cb_simple", []).append((f.split("/"), empty_list_null))
            elif k == _CCMENU: out.setdefault("cb_simple", []).append((f.split("/"), cc_menu))
            elif _CNTLS_RX.match(k): out.setdefault("count_lists", []).append((f, _CNTLS_RX.match(k).group(1).split(",")))
            elif k == _PAIRCOLON: out.setdefault("cb_simple", []).append((f.split("/"), pair_colon))
            elif k == _EDGETRIM: out.setdefault("cb_simple", []).append((f.split("/"), edge_trim))
            elif k == _OBSPROPS: out.setdefault("cb_simple", []).append((f.split("/"), obs_props))
            elif k == _MCFOLD: out.setdefault("mc_fold_title", []).append(f)
            elif k == _MCEDIT: out.setdefault("mc_edit_keys", []).append(f)
            elif k == _BOXW: out.setdefault("cb_simple", []).append((f.split("/"), box_width_px))
            elif k == _BOXSZ: out.setdefault("cb_simple", []).append((f.split("/"), box_size_round))
            elif k == _OBSTHEME: out.setdefault("cb_simple", []).append((f.split("/"), obs_theme))
            elif k == _OBSVT: out.setdefault("cb_simple", []).append((f.split("/"), obs_view_type))
            elif k == _OBSRLL: out.setdefault("cb_simple", []).append((f.split("/"), obs_readable))
            elif k == _OBSLP: out.setdefault("obs_lp", []).append(f)
            elif k == _OBSRTL: out.setdefault("cb_simple", []).append((f.split("/"), obs_rtl))
            elif k == _OBSIG: out.setdefault("cb_simple", []).append((f.split("/"), obs_indent_guides))
            elif k == _OBSZOOM: out.setdefault("cb_simple", []).append((f.split("/"), obs_zoom))
            elif k == _CSSFAM: out.setdefault("cb_simple", []).append((f.split("/"), css_first_family))
            elif k == _NESTRICT: out.setdefault("ne_strict", []).append(f.split("/")[0])
            elif k == _MARKCNT: out.setdefault("cb_simple", []).append((f.split("/"), mark_count))
            elif _MCFROM_RX.match(k): out.setdefault("mark_from", []).append((f, _MCFROM_RX.match(k).group(1)))
            elif _BGTHR_RX.match(k): out.setdefault("cb_simple", []).append((f.split("/"), (lambda v, t=float(_BGTHR_RX.match(k).group(1)): bg_theme(v, t))))
            elif k == _ROWPIPE: out.setdefault("cb_simple", []).append((f.split("/"), row_cells_pipe))
            elif k == _OBSCARDS: out.setdefault("cb_simple", []).append((f.split("/"), obs_cards_lines))
            elif k == _BXMODAL: out.setdefault("cb_simple", []).append((f.split("/"), bx_modal))
            elif k == _PAGENUMS: out.setdefault("cb_simple", []).append((f.split("/"), page_nums))
            elif k == _FRAMESZ: out.setdefault("frame_size", []).append(f.split("/"))
            elif k == _DCSCANS: out.setdefault("dc_scans", []).append(f)
            elif k == _DLATT: out.setdefault("dl_attempt", []).append(f)
            elif k == _CTLSTR: out.setdefault("ctl_str", []).append(f)
            elif _CNTOF_RX.match(k): out.setdefault("count_of", []).append((f, _CNTOF_RX.match(k).group(1)))
            elif _JOINOF_RX.match(k): out.setdefault("join_of", []).append((f, _JOINOF_RX.match(k).group(1), _JOINOF_RX.match(k).group(2)))
            elif k == _GTPREFIX: out.setdefault("gt_prefix", []).append(f.split("/"))
            elif k == _GTLPREFIX: out.setdefault("gt_line_prefix", []).append(f.split("/"))
            elif _CVSEQ_RX.match(k): out.setdefault("canvas_seq", []).append((f.split("/"), _CVSEQ_RX.match(k).group(1)))
            elif _TBLTXT_RX.match(k): out.setdefault("table_text", []).append((f.split("/"), table_text_fn(int(_TBLTXT_RX.match(k).group(1)))))
            elif _DLGID_RX.match(k): out.setdefault("dialog_ids", []).append((f.split("/"), dialog_ids_fn(_DLGID_RX.match(k).group(1))))
            elif k == _HWSC: out.setdefault("hws_clean", []).append(f.split("/"))
            elif _TFU_RX.match(k):
                m = _TFU_RX.match(k); out.setdefault("text_from_unified", []).append((f, m.group(1), m.group(2), set(m.group(3).split(","))))
            elif k == _IMGCTL: out.setdefault("image_controls", []).append(f)
            elif _HWSPG_RX.match(k):
                m_ = _HWSPG_RX.match(k); out.setdefault("ws_by_page", []).append((f, [x.strip() for x in m_.group(1).split("|")], hws_line_fold))
            elif _WSPG_RX.match(k):
                m_ = _WSPG_RX.match(k); out.setdefault("ws_by_page", []).append((f, [x.strip() for x in m_.group(1).split("|")]))
            elif _TABPG_RX.match(k):
                m_ = _TABPG_RX.match(k); out.setdefault("tab_cols_by_page", []).append((f, int(m_.group(1)), [x.strip() for x in m_.group(2).split("|")]))
            elif k == _SHAREORD: out.setdefault("share_order", []).append(f.split("/"))
            elif _BLANKB_RX.match(k): out.setdefault("blank_bool", []).append((f.split("/"), blank_bool_fn(_BLANKB_RX.match(k).group(1).strip())))
            elif _ROWMK_RX.match(k): out.setdefault("row_marks", []).append((f, _ROWMK_RX.match(k).group(1), _rowmk_map(_ROWMK_RX.match(k).group(2))))
            elif k == _SEQENT: out.setdefault("seq_entries", []).append(f.split("/"))
            elif k == _JSONWS: out.setdefault("json_ws", []).append(f.split("/"))
            elif _LEADCOLS_RX.match(k): out.setdefault("lead_cols", []).append((f.split("/"), lead_cols_fn(int(_LEADCOLS_RX.match(k).group(1)))))
            elif _VMAP_RX.match(k): out.setdefault("vmap", []).append((f.split("/"), value_map(_VMAP_RX.match(k).group(1))))
            elif k == _INLWS: out.setdefault("inline_ws", []).append(f.split("/"))
            elif k == _MDLIST: out.setdefault("md_list", []).append(f.split("/"))
            elif k == _VSSTRIP: out.setdefault("vs_strip", []).append(f.split("/"))
            elif _REMASK_RX.match(k):
                try: out.setdefault("re_mask", []).append((f.split("/"), re.compile(_REMASK_RX.match(k).group(1))))
                except re.error: pass
            elif k == _SUPSUB: out.setdefault("supsub", []).append(f.split("/"))
            elif k == _AMPWS: out.setdefault("amp_ws", []).append(f.split("/"))
            elif _TFFV_RX.match(k): out.setdefault("tf_form_vals", []).append((f.split("/"), set(x for x in _TFFV_RX.match(k).group(1).split(",") if x)))
            elif _DVPHANTOM_RX.match(k): out.setdefault("dv_phantom", []).append((f.split("/"), set(x for x in _DVPHANTOM_RX.match(k).group(1).split(",") if x)))
            elif _FORMVALS_RX.match(k): out.setdefault("form_vals", []).append((f.split("/"), set(x for x in _FORMVALS_RX.match(k).group(1).split(",") if x)))
            elif _KEYDROPT_RX.match(k):
                m_ = _KEYDROPT_RX.match(k); out.setdefault("key_drop_t", []).append((f.split("/"), key_drop_fn(m_.group(1)), set(x for x in m_.group(2).split(",") if x)))
            elif _KEYDROP_RX.match(k): out.setdefault("key_drop", []).append((f.split("/"), key_drop_fn(_KEYDROP_RX.match(k).group(1))))
            elif k == _NUM: out.setdefault("num", []).append(f.split("/"))
            elif k == _SORTROWS: out.setdefault("sort_rows", []).append(f.split("/"))
            elif _RELTOL_RX.match(k): out.setdefault("rel_tol", []).append((f.split("/"), float(_RELTOL_RX.match(k).group(1))))
            elif k.startswith("*derive:"): out.setdefault("derive", []).append((f.split("/"), _derive_fn(k)))
            elif _SORTED_RX.match(k):
                ts_ = _SORTED_RX.match(k).group(1)
                out.setdefault("sorted", []).append((f.split("/"), set(x for x in ts_.split(",") if x) if ts_ else None))
            elif _CSSD_RX.match(k): out.setdefault("css_decl", []).append((f.split("/"), tuple(_CSSD_RX.match(k).group(1).split(","))))
            elif _TOL_RX.match(k): out.setdefault("color_tol", []).append((f.split("/"), int(_TOL_RX.match(k).group(1))))
            elif k == _URLP: out.setdefault("url_path", []).append(f.split("/"))
    return out


def _lvl_item(x):
    t = lv = None
    if isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[0], str): t, lv = x[0], x[1]
    elif isinstance(x, dict):
        ks = {str(k).lower(): k for k in x}
        tk = next((ks[k] for k in ("title", "name", "text") if k in ks), None); lk = ks.get("level")
        if tk is not None and lk is not None and len(x) == 2 and isinstance(x[tk], str): t, lv = x[tk], x[lk]
    if t is None: return x
    if isinstance(lv, bool): return x
    if isinstance(lv, int): n = lv
    elif isinstance(lv, str) and re.fullmatch(r"\s*\d+\s*", lv): n = int(lv)
    else: return x
    return "  " * (n - 1) + t if n >= 1 else x


def _lvl_walk(v, parts):
    if not parts: return [_lvl_item(x) for x in v] if isinstance(v, list) else v
    k, rest = parts[0], parts[1:]
    if k == "*": return [_lvl_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _lvl_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _lvl_walk(v[int(k)], rest); return c
    return v


def _lvl_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _lvl_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _lvl_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _lvl_walk(a["value"], rest)
    return key


def _scalar(v):
    if v is None: return v
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, (int, float)):
        f = float(v)
        return str(int(f)) if f.is_integer() else repr(f)
    if isinstance(v, str):
        t = v.strip()
        if t.lower() in ("true", "false"): return t.lower()
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*%", t)
        if m: t = m.group(1)
        m = re.fullmatch(r"(-?\d+)\.0+", t)
        if m: t = m.group(1)
        return t
    if isinstance(v, list): return [_scalar(x) for x in v]
    if isinstance(v, dict): return {k: _scalar(x) for k, x in v.items()}
    return v


def _sc_walk(v, parts):
    if not parts: return _scalar(v)
    k, rest = parts[0], parts[1:]
    if k == "*":
        if isinstance(v, list): return [_sc_walk(x, rest) for x in v]
        if isinstance(v, dict): return {kk: _sc_walk(x, rest) for kk, x in v.items()}
        return v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _sc_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _sc_walk(v[int(k)], rest); return c
    return v


def _sc_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _sc_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _sc_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") in ("re", "ge", "le", "len_eq", "len_chars", "len_lines", "len_items"): continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _sc_walk(a["value"], rest)
                    elif len(ps) > len(pat) and all(q == "*" or q == p_ for q, p_ in zip(pat, ps)) and "value" in a: a["value"] = _scalar(a["value"])
    return key


_MODSTAR_RX = re.compile(r"\*(?=/|$)")


def _mod_star(v):
    if isinstance(v, str): return _MODSTAR_RX.sub("", v)
    if isinstance(v, list): return [_mod_star(x) for x in v]
    if isinstance(v, dict): return {k: _mod_star(x) for k, x in v.items()}
    return v


def _ms_walk(v, parts):
    if not parts: return _mod_star(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_ms_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _ms_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _ms_walk(v[int(k)], rest); return c
    return v


def _ms_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _ms_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _ms_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re": continue
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _ms_walk(a["value"], rest)
    return key


def _json_leaf(v):
    if isinstance(v, str):
        try: x = json.loads(v)
        except (ValueError, TypeError): return v
        return x if isinstance(x, (dict, list)) else v
    return v


def _json_walk(v, parts):
    if not parts: return _json_leaf(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_json_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _json_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _json_walk(v[int(k)], rest); return c
    return v


def _json_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _json_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _json_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op", "eq") not in ("eq", "ne", "in", "set_eq"): continue
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _json_walk(a["value"], rest)
    return key


def _ws_fold(v):
    if isinstance(v, str): return re.sub(r"\s+", " ", v).strip()
    if isinstance(v, list): return [_ws_fold(x) for x in v]
    if isinstance(v, dict): return {k: _ws_fold(x) for k, x in v.items()}
    return v


def _fold_walk(v, parts):
    if not parts: return _ws_fold(v)
    k, rest = parts[0], parts[1:]
    if k == "*": return [_fold_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _fold_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _fold_walk(v[int(k)], rest); return c
    return v


def _ws_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("op") == "re": continue
                for pat in pats:
                    rest = _key_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _fold_walk(a["value"], rest)
    return key


def _ws_res(res, pats):
    if not isinstance(res, dict): return res
    def f(sn):
        for pat in pats:
            if isinstance(sn, dict): sn = _fold_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = f(res.get("snap0"))
    r["per_step"] = [dict(p, snap=f(p.get("snap"))) for p in res.get("per_step") or []]
    return r


def _seg_eq(pat, ps): return len(pat) == len(ps) and all(q == "*" or q == p_ for q, p_ in zip(pat, ps))


def _get_path(v, ps):
    for k in ps:
        if isinstance(v, dict) and k in v: v = v[k]
        elif isinstance(v, list) and k.isdigit() and int(k) < len(v): v = v[int(k)]
        else: return None
    return v


def _set_path(v, ps, fn):
    if not ps: return fn(v)
    k, rest = ps[0], ps[1:]
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _set_path(v[k], rest, fn); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _set_path(v[int(k)], rest, fn); return c
    return v


def _gt_subset(res, key, pats):
    n = key["n_steps"]; want = collections.defaultdict(set)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                if a.get("kind") not in (None, "value") or not isinstance(a.get("value"), dict): continue
                ps = [x for x in str(a.get("path") or "").split("/") if x != ""]
                if any(_seg_eq(p, ps) for p in pats):
                    want[(max(1, min(int(a.get("at", 1)), n)), "/".join(ps))] |= set(a["value"].keys())
    if not want or not isinstance(res, dict): return res
    r = dict(res); per = []
    for p in res.get("per_step") or []:
        sn = p.get("snap"); i = p.get("index")
        if isinstance(sn, dict) and isinstance(i, int):
            for (st, path), ks in want.items():
                if st == i + 1 and isinstance(_get_path(sn, path.split("/")), dict):
                    sn = _set_path(sn, path.split("/"), lambda d, ks=ks: {k: v for k, v in d.items() if k in ks})
            p = dict(p, snap=sn)
        per.append(p)
    r["per_step"] = per
    return r


def schema_keys(app):
    k = ("schema_keys", app)
    if k in _CACHE: return _CACHE[k]
    L, _, _ = ledger(app)
    out = set()
    def walk(v):
        if isinstance(v, dict):
            for kk, x in v.items():
                n = norm_atom(kk)
                if n: out.add(n)
                walk(x)
        elif isinstance(v, list):
            for x in v: walk(x)
    for t in L.values():
        for te in t.get("tests") or []:
            for kind in ("gate", "logic"):
                for a in te.get(kind) or []: walk(a.get("value"))
    _CACHE[k] = out
    return out


def _tc_with_b1(tc, b1, CMPR):
    if not b1: return tc
    import copy
    tc2 = copy.deepcopy(tc or {}); fd = tc2.setdefault("field_decl", {})
    for f, steps in b1.items():
        steps = [st for st in steps if all(nm in CMPR.B1_STEPS for nm in st)]
        if steps: fd[f] = dict(fd.get(f) or {}, b1={"steps": steps})
    return tc2


def _ign_walk(v, parts):
    if not parts: return IGNORED
    k, rest = parts[0], parts[1:]
    if k == "*":
        return [_ign_walk(x, rest) for x in v] if isinstance(v, list) else v
    if isinstance(v, dict) and k in v: c = dict(v); c[k] = _ign_walk(v[k], rest); return c
    if isinstance(v, list) and k.isdigit() and int(k) < len(v): c = list(v); c[int(k)] = _ign_walk(v[int(k)], rest); return c
    return v


def _ign_rest(path, pat):
    ps = [x for x in str(path or "").split("/") if x != ""]
    if len(ps) > len(pat) or any(not (q == "*" or q == p_) for p_, q in zip(ps, pat)): return None
    return pat[len(ps):]


def _ignore_key(key, pats):
    import copy
    key = copy.deepcopy(key)
    for te in key["tests"]:
        for kind in ("gate", "logic"):
            for a in te.get(kind) or []:
                for pat in pats:
                    rest = _ign_rest(a.get("path"), pat)
                    if rest is not None and "value" in a: a["value"] = _ign_walk(a["value"], rest)
    return key


def apply_field_equiv(app, res):
    EQ = field_equiv(app)
    if not EQ or not isinstance(res, dict): return res
    pats = [f.split("/") for f, m in EQ.items() if "*ignore*" in m]
    pre = [(f.split("/"), url_path) for f, m in EQ.items() if _URLP in m] + \
          [(f.split("/"), (lambda v, pr=tuple(mm.group(1).split(",")): _css_leaf(v, pr))) for f, m in EQ.items() for k in m for mm in [_CSSD_RX.match(k)] if mm]
    def mp(sn):
        for pat, fn in pre:
            if isinstance(sn, dict): sn = _fn_walk(sn, pat, fn)
        sn = _map_snap(sn, EQ)
        for pat in pats:
            if isinstance(sn, dict): sn = _ign_walk(sn, pat)
        return sn
    r = dict(res); r["snap0"] = mp(res.get("snap0"))
    r["per_step"] = [dict(p, snap=mp(p.get("snap"))) for p in res.get("per_step") or []]
    return r


_JOFF = [frozenset()]


def strict_judge_off(app):
    p = os.path.join(C.app_dir(app), "STRICT_RULES.tsv")
    if not os.path.isfile(p): return frozenset()
    _, rows = C.read_tsv(p)
    return frozenset((r.get("可见原文 / 规则") or "").strip() for r in rows if (r.get("字段") or "").strip() == "*judgelib*" and (r.get("严格档") or "").strip() == "否")


def _score_task_before_strict_pair_v1(app, task, result, tier=None, judge_off=None):
    if tier is not None and tier not in TIERS: raise ValueError("tier must be one of %s" % "/".join(TIERS))
    CMPR, _ = load_lib()
    old, old_ab, old_off = _TIER[0], CMPR.ABLATE, _JOFF[0]
    old_icon = _ICON414[0]
    if tier == "strict_no_icons": tier = "strict"; _ICON414[0] = True
    if tier is not None: _TIER[0] = tier
    off = frozenset(judge_off) if judge_off is not None else (strict_judge_off(app) if _TIER[0] == "strict" else frozenset())
    old_eq = CMPR.CssColor.eq
    try:
        _JOFF[0] = off
        if off: CMPR.ABLATE = set(old_ab) | {x for x in off if not x.startswith("B1:") and x != "CSS_TOL"}
        if "CSS_TOL" in off: CMPR.CssColor.eq = _css_eq_exact
        out = _score_task(app, task, result)
        out["tier"] = "strict_no_icons" if (_TIER[0] == "strict" and _ICON414[0]) else _TIER[0]
        if off: out["judge_off"] = sorted(off)
        return out
    finally:
        _TIER[0], _JOFF[0] = old, old_off; _ICON414[0] = old_icon
        CMPR.ABLATE = old_ab; CMPR.CssColor.eq = old_eq


def score_task(app, task, result, tier=None, judge_off=None):
    return _score_task_before_strict_pair_v1(app, task, result, tier=tier, judge_off=judge_off)


def _css_eq_exact(self, e, o, decl):
    CMPR, _ = load_lib()
    if isinstance(e, list) and isinstance(o, list): return len(e) == len(o) and all(_css_eq_exact(self, x, y, decl) for x, y in zip(e, o))
    if isinstance(e, dict) and isinstance(o, dict): return e.keys() == o.keys() and all(_css_eq_exact(self, e[k], o[k], decl) for k in e)
    ce, co = CMPR.w4_color(e), CMPR.w4_color(o)
    if ce is not None and co is not None: return tuple(ce[:3]) == tuple(co[:3]) and abs(ce[3] - co[3]) < 1e-9
    return CMPR.Text().eq(e, o, decl)


def _try287(res, DR):
    sk = set(DR.get("steps287") or ())
    if not sk or not isinstance(res, dict): return res, set()
    ok, ps = set(), []
    for p in res.get("per_step") or []:
        if isinstance(p, dict) and p.get("index") in sk and isinstance(p.get("snap"), dict) and p["snap"]:
            ok.add(p["index"])
            if not p.get("E"): p = dict(p, E=True)
        ps.append(p)
    return (dict(res, per_step=ps) if ok else res), ok


def _score_task(app, task, result):
    CMPR, JV = load_lib()
    key, kind = key_of(app, task)
    key, n_unjudged = UJ.annotate(app, task, key)
    key, n_gtfix = _gt_fix(app, task, key)
    key, n_readat = _read_at(app, task, key)
    key, slot_guards = _slot_map(app, task, key)
    if slot_guards and result is not None: result = _slot_guard_res(result, slot_guards)
    if result is not None: result = _ccg_geom_res(app, task, key, result)
    ICONF = icon_strip_fn(app) if (_TIER[0] != "strict" or _ICON414[0]) else None
    if ICONF: key = _icon_key(key, ICONF)
    key0 = key
    L, M, tc = ledger(app)
    ER = equiv_rules(app)
    if ER["ignore"]: key = _ignore_key(key, ER["ignore"])
    if ER.get("vis_ws"): key = _fn_key(key, [(pat, vis_ws) for pat in ER["vis_ws"]])
    WSPG_PAGES = _step_pages(result) if ER.get("ws_by_page") else None
    if ER.get("ws_by_page"): key = _wspg_key(key, result, ER["ws_by_page"])
    if ER.get("tab_cols_by_page"): key = _tabpg_key(key, result, ER["tab_cols_by_page"])
    if ER.get("lead_cols"): key = _fn_key(key, ER["lead_cols"])
    if ER.get("json_ws"): key = _fn_key(key, [(pat, json_ws) for pat in ER["json_ws"]])
    if ER.get("ws_fold"): key = _ws_key(key, ER["ws_fold"])
    if ER.get("level_indent"): key = _lvl_key(key, ER["level_indent"])
    if ER.get("json"): key = _json_key(key, ER["json"])
    if ER.get("mod_star"): key = _ms_key(key, ER["mod_star"])
    if ER.get("scalar"): key = _sc_key(key, ER["scalar"])
    if ER.get("nonbmp"): key = _fn_key(key, [(pat, nonbmp_fffd) for pat in ER["nonbmp"]])
    if ER.get("eol_ws"): key = _fn_key(key, [(pat, eol_ws) for pat in ER["eol_ws"]])
    if ER.get("nl_fold"): key = _fn_key(key, [(pat, nl_fold) for pat in ER["nl_fold"]])
    if ER.get("rows_by_name"): key = _hc_key(key, ER["rows_by_name"], rows_by_name)
    if ER.get("nl_drop_both"): key = _fn_key(key, ER["nl_drop_both"])
    if ER.get("drop_empty_both"): key = _hc_key(key, ER["drop_empty_both"], drop_empty_both)
    if ER.get("vmap"): key = _fn_key(key, ER["vmap"])
    if ER.get("ph_empty"): key = _fn_key(key, ER["ph_empty"])
    if ER.get("inline_ws"): key = _fn_key(key, [(pat, inline_ws) for pat in ER["inline_ws"]])
    if ER.get("vs_strip"): key = _fn_key(key, [(pat, vs_strip) for pat in ER["vs_strip"]])
    if ER.get("re_mask"): key = _fn_key(key, [(pat, re_mask_fn(rx)) for pat, rx in ER["re_mask"]])
    if ER.get("md_list"): key = _fn_key(key, [(pat, md_list) for pat in ER["md_list"]])
    if ER.get("supsub"): key = _fn_key(key, [(pat, supsub) for pat in ER["supsub"]])
    if ER.get("amp_ws"): key = _whole_key(key, [(pat, amp_ws_keys) for pat in ER["amp_ws"]])
    if ER.get("key_drop"): key = _whole_key(key, ER["key_drop"])
    if ER.get("pfx_once"): key = _fn_key(key, ER["pfx_once"])
    KDT = [(pat, fn) for pat, fn, ts_ in ER.get("key_drop_t") or [] if task in ts_]
    if KDT: key = _whole_key(key, KDT)
    FVP = [(pat, form_vals) for pat, ts_ in ER.get("form_vals") or [] if task in ts_]
    FVP += [(pat, tf_form_vals) for pat, ts_ in ER.get("tf_form_vals") or [] if task in ts_]
    if FVP: key = _whole_key(key, FVP)
    FV1 = [pat for pat, ts_ in ER.get("form_vals") or [] if task in ts_]
    if FV1: key = _fv_subkey_paths(key, FV1)
    if ER.get("num"): key = _fn_key(key, [(pat, norm_num) for pat in ER["num"]])
    if ER.get("sort_rows"): key = _fn_key(key, [(pat, sort_rows) for pat in ER["sort_rows"]])
    SORTP = [pat for pat, ts_ in ER.get("sorted") or [] if ts_ is None or task in ts_]
    if SORTP: key = _sorted_key(key, SORTP)
    v2fn = [(pat, (lambda v, pr=pr: _css_leaf(v, pr))) for pat, pr in ER.get("css_decl") or []] + [(pat, url_path) for pat in ER.get("url_path") or []]
    if v2fn: key = _fn_key(key, v2fn)
    if ER.get("frame_size"): key = _fn_key(key, [(pat, frame_size) for pat in ER["frame_size"]])
    decls = CMPR.FieldDecls(_tc_with_b1(tc, ER["b1"], CMPR), {}, app=app)
    b1off = {x[3:] for x in _JOFF[0] if x.startswith("B1:")}
    if b1off and getattr(decls, "b1", None):
        nb = []
        for ks, pg, r in decls.b1:
            st = [d for d in (r.get("steps") or []) if not (isinstance(d, dict) and set(d) & b1off)]
            if st: nb.append((ks, pg, dict(r, steps=st)))
        decls.b1 = nb
    quote = any(JV.QUOTE_OPS_RX.search(str(s.get("op") or "")) for s in (L[task].get("clean_steps") or []))
    if ER.get("text_from_unified") and result is not None: result = _tfu_res(result, ER["text_from_unified"])
    if ER.get("text_from_rows") and result is not None: result = _tfr_res(result, ER["text_from_rows"])
    if ER.get("cells_join") and result is not None: result = _hc_res(result, ER["cells_join"], cells_join)
    if result is not None:
        if ER.get("row_marks"): result = _rowmk_res(result, ER["row_marks"])
        if ER.get("image_controls"): result = _imgctl_res(result, ER["image_controls"])
        if ER.get("today"): result = _today_res(result, ER["today"])
        if ER.get("empty_null_page"): result = _enp_res(result, ER["empty_null_page"])
        if ER.get("fk_diff"): result = _fk_diff_res(result, ER["fk_diff"])
        for pat, fn in ER.get("ph_empty") or []: result = _hc_res(result, [pat], fn)
        if ER.get("mark_from"): result = _mcfrom_res(result, ER["mark_from"])
        if ER.get("obs_lp"): result = _obs_lp_res(result, ER["obs_lp"])
        if ER.get("mc_fold_title"): result = _mc_fold_res(result, ER["mc_fold_title"], ledger(app)[0][task].get("clean_steps") or [])
        if ER.get("mc_edit_keys"): result = _mc_edit_res(result, ER["mc_edit_keys"], ledger(app)[0][task].get("clean_steps") or [])
        for nm, fn in (("int_list", int_list), ("pair_join", pair_join), ("drop_empty", drop_empty), ("radio_sel", radio_sel), ("change_nav", change_nav), ("last_num", last_num), ("pick_selected", pick_selected), ("side_pairs", side_pairs), ("str_len", str_len), ("pairs_dict", pairs_dict), ("list_len", list_len), ("box_orient", box_orient), ("one_item", one_item), ("date_counts", date_counts), ("doc_cards", doc_cards), ("rs_line_count", rs_line_count), ("rs_len", rs_len), ("split_nl", split_nl), ("grid_cells", grid_cells), ("reverse_list", reverse_list), ("mech_lines", mech_lines)):
            if ER.get(nm): result = _hc_res(result, ER[nm], fn)
        for pat, fn in ER.get("blank_bool") or []: result = _hc_res(result, [pat], fn)
        for pat, fn in ER.get("label_order") or []: result = _hc_res(result, [pat], fn)
        for pat, fn in ER.get("dialog_ids") or []: result = _hc_res(result, [pat], fn)
        for pat, fn in ER.get("table_text") or []: result = _hc_res(result, [pat], fn)
        if ER.get("tc_user"): result = _tcu_res(result)
        if ER.get("bb_svgtexts"): result = _bb_svgtexts_res(result)
        if ER.get("tg_focus"): result = _tg_focus_res(result)
        if ER.get("acct_redact"): result = _acct_res(result, igp=ER.get("acct_redact") == "igp")
        if ER.get("err_unj"): result = _errunj_res(result, ER["err_unj"])
        if ER.get("flat_by"): result = _flatby_res(result, ER["flat_by"])
        if ER.get("as_names"): result = _as_names_res(result)
        if ER.get("bb_account"): result = _bb_account_res(result)
        if ER.get("bb_dates"): result = _bb_dates_res(result)
        if ER.get("qj_stats"): result = _qj_stats_res(result)
        if ER.get("qj_464"): result = _qj464_res(result)
        if ER.get("dv_now_pairs"): result = _dv_now_pairs_res(result, ER["dv_now_pairs"])
        if ER.get("ad_sidebar"): result = _ad_sidebar_res(result)
        if ER.get("wf_panes"): result = _wf_panes_res(result)
        if ER.get("tf_teams"): result = _tf_teams_res(result)
        if ER.get("tg_main"): result = _tg_v1page_res(result)
        if ER.get("omni_pinned"): result = _omni_pinned_res(result)
        for pat, fn in ER.get("cb_simple") or []: result = _hc_res(result, [pat], fn)
        for pat, ts_ in ER.get("dv_phantom") or []:
            if task in ts_: result = _hc_res(result, [pat], dv_phantom)
        if ER.get("dv_rtotal"): result = _dv_rtotal_res(result)
        if ER.get("dv_search2"): result = _dv_search2_res(result)
        if ER.get("tu_mev"): result = _tu_mev_res(result)
        if ER.get("ig_title_drop"): result = _ig_title_drop_res(result)
        if ER.get("omni_msgstr"): result = _omni_msgstr_res(result)
        if ER.get("enp_totp"): result = _enp_totp_res(result, ledger(app)[0][task].get("clean_steps") or [])
        if ER.get("st_caloffset"): result = _st_caloffset_res(result)
        if ER.get("cu_order"): result = _cu_order_res(result)
        if ER.get("tg_main"): result = _tg_main_res(result)
    if ER.get("item_root") and result is not None: result = _item_root_res(result, key, ER["item_root"])
    if ER.get("frame_size") and result is not None: result = _hc_res(result, ER["frame_size"], frame_size)
    if ER.get("derive") and result is not None: result = _derive_res(result, ER["derive"])
    res = apply_field_equiv(app, result) if result is not None else {"task": task, "per_step": [], "snap0": None}
    if ER.get("split_lines") and result is not None: res = _split_res(res, ER["split_lines"])
    if ER.get("sparse_lines"):
        key = _sp_key(key, ER["sparse_lines"])
        if result is not None: res = _hc_res(res, ER["sparse_lines"], _sp_read)
    if ER.get("heading_code") and result is not None: res = _hc_res(res, ER["heading_code"], heading_code)
    if ER.get("heading_code"): key = _hc_key(key, ER["heading_code"], heading_code)
    if ER.get("rel_time"):
        key = _fn_key(key, [(pat, rel_time) for pat in ER["rel_time"]])
        if result is not None: res = _fn_res(res, [(pat, rel_time) for pat in ER["rel_time"]])
    if ER.get("trim"):
        key = _fn_key(key, [(pat, trim) for pat in ER["trim"]])
        if result is not None: res = _fn_res(res, [(pat, trim) for pat in ER["trim"]])
    for nm, fn in (("basename", basename), ("empty_null", empty_null), ("strip_hash", strip_hash), ("share_order", share_order), ("glyph_bool", glyph_bool), ("minus_sign", minus_sign), ("cell_ws", cell_ws), ("w_fold", w_fold), ("paren_abbr", paren_abbr), ("base_group", base_group), ("bool_onoff", bool_onoff)):
        if ER.get(nm):
            key = _fn_key(key, [(pat, fn) for pat in ER[nm]])
            if result is not None: res = _fn_res(res, [(pat, fn) for pat in ER[nm]])
    if ER.get("hws_clean"):
        key = _fn_key(key, [(f, hws_clean) for f in ER["hws_clean"]])
        if result is not None: res = _fn_res(res, [(f, hws_clean) for f in ER["hws_clean"]])
    if ER.get("tabw_from"):
        key = _tabw_key(key, result, ER["tabw_from"])
        if result is not None: res = _tabw_res(res, ER["tabw_from"], result)
    if ER.get("tabs2"):
        key = _fn_key(key, ER["tabs2"])
        if result is not None: res = _fn_res(res, ER["tabs2"])
    if ER.get("re_strip"):
        key = _fn_key(key, ER["re_strip"])
        if result is not None: res = _fn_res(res, ER["re_strip"])
    if ER.get("casefold"):
        key = _fn_key(key, [(pat, casefold) for pat in ER["casefold"]])
        if result is not None: res = _fn_res(res, [(pat, casefold) for pat in ER["casefold"]])
    if ER.get("msg_kind"):
        key = _fn_key(key, [(pat, msg_kind) for pat in ER["msg_kind"]])
        if result is not None: res = _fn_res(res, [(pat, msg_kind) for pat in ER["msg_kind"]])
    if ER.get("seq_entries"):
        key = _hc_key(key, ER["seq_entries"], seq_entries)
        if result is not None: res = _hc_res(res, ER["seq_entries"], seq_entries)
    if ER.get("colon_space"):
        key = _fn_key(key, [(pat, colon_space) for pat in ER["colon_space"]])
        if result is not None: res = _fn_res(res, [(pat, colon_space) for pat in ER["colon_space"]])
    if ER.get("vis_ws") and result is not None: res = _fn_res(res, [(pat, vis_ws) for pat in ER["vis_ws"]])
    if ER.get("lead_cols") and result is not None: res = _fn_res(res, ER["lead_cols"])
    if ER.get("json_ws") and result is not None: res = _fn_res(res, [(pat, json_ws) for pat in ER["json_ws"]])
    if ER.get("subset") and result is not None: res = _gt_subset(res, key, ER["subset"])
    if ER.get("level_indent") and result is not None: res = _lvl_res(res, ER["level_indent"])
    if ER.get("json") and result is not None: res = _json_res(res, ER["json"])
    if ER.get("mod_star") and result is not None: res = _ms_res(res, ER["mod_star"])
    if ER.get("scalar") and result is not None: res = _sc_res(res, ER["scalar"])
    if ER.get("nonbmp") and result is not None: res = _fn_res(res, [(pat, nonbmp_fffd) for pat in ER["nonbmp"]])
    if ER.get("eol_ws") and result is not None: res = _fn_res(res, [(pat, eol_ws) for pat in ER["eol_ws"]])
    if ER.get("nl_fold") and result is not None: res = _fn_res(res, [(pat, nl_fold) for pat in ER["nl_fold"]])
    if ER.get("rows_by_name") and result is not None: res = _hc_res(res, ER["rows_by_name"], rows_by_name)
    if ER.get("nl_drop_both") and result is not None: res = _fn_res(res, ER["nl_drop_both"])
    if ER.get("drop_empty_both") and result is not None: res = _hc_res(res, ER["drop_empty_both"], drop_empty_both)
    if ER.get("vmap") and result is not None: res = _fn_res(res, ER["vmap"])
    if ER.get("inline_ws") and result is not None: res = _fn_res(res, [(pat, inline_ws) for pat in ER["inline_ws"]])
    if ER.get("vs_strip") and result is not None: res = _fn_res(res, [(pat, vs_strip) for pat in ER["vs_strip"]])
    if ER.get("re_mask") and result is not None: res = _fn_res(res, [(pat, re_mask_fn(rx)) for pat, rx in ER["re_mask"]])
    if ER.get("md_list") and result is not None: res = _fn_res(res, [(pat, md_list) for pat in ER["md_list"]])
    if ER.get("supsub") and result is not None: res = _fn_res(res, [(pat, supsub) for pat in ER["supsub"]])
    if ER.get("amp_ws") and result is not None: res = _whole_res(res, [(pat, amp_ws_keys) for pat in ER["amp_ws"]])
    if ER.get("key_drop") and result is not None: res = _whole_res(res, ER["key_drop"])
    if FVP and result is not None: res = _whole_res(res, FVP)
    if KDT and result is not None: res = _whole_res(res, KDT)
    if ER.get("pfx_once") and result is not None: res = _fn_res(res, ER["pfx_once"])
    if ER.get("num") and result is not None: res = _fn_res(res, [(pat, norm_num) for pat in ER["num"]])
    if ER.get("sort_rows") and result is not None: res = _fn_res(res, [(pat, sort_rows) for pat in ER["sort_rows"]])
    if SORTP and result is not None: res = _sorted_res(res, SORTP)
    if ER.get("ws_fold") and result is not None: res = _ws_res(res, ER["ws_fold"])
    if ER.get("canvas_seq") and result is not None:
        import copy as _cp
        key = _cp.deepcopy(key); res = _canvas_seq(res, key, ER["canvas_seq"])
    if ER.get("gt_prefix") and result is not None: res = _gt_prefix(res, key, ER["gt_prefix"])
    if ER.get("count_lists") and result is not None: res = _count_lists(res, ER["count_lists"])
    if ER.get("dc_scans") and result is not None: res = _dc_scans(res, ER["dc_scans"])
    if ER.get("dl_attempt") and result is not None: res = _dl_attempt(res, ER["dl_attempt"])
    if ER.get("ctl_str") and result is not None: res = _ctl_str(res, ER["ctl_str"])
    if ER.get("join_of") and result is not None: res = _join_of(res, ER["join_of"])
    if ER.get("count_of") and result is not None: res = _count_of(res, ER["count_of"])
    if ER.get("gt_line_prefix") and result is not None: res = _gt_line_prefix(res, key, ER["gt_line_prefix"])
    if ER.get("color_tol") and result is not None: res = _color_tol(res, key, ER["color_tol"])
    if ER.get("rel_tol") and result is not None: res = _rel_tol(res, key, ER["rel_tol"])
    if ER.get("ws_by_page") and result is not None: res = _wspg_res(res, ER["ws_by_page"], WSPG_PAGES)
    if result is not None and ICONF:
        res = _icon_res(res, ICONF)
        if ER.get("drop_empty"): res = _hc_res(res, ER["drop_empty"], drop_empty)
    if ER.get("mc_rec_loaded"):
        _st = ledger(app)[0][task].get("clean_steps") or []
        key = _mc_rec_key(key, ER["mc_rec_loaded"], _st)
        if result is not None: res = _mc_rec_res(res, ER["mc_rec_loaded"], _st)
    key, res = _at0_snap(key, res)
    key, res = _leaf_drop(key, res, dropped_rules(app, task))
    res, s287 = _try287(res, dropped_rules(app, task))
    tr, rows = JV.judge_task5(res, key, None, decls, None, None, quote)
    if ER.get("ne_strict"): _ne_strict(rows, key0, result, CMPR, ER["ne_strict"])
    if ER.get("qj_464"): _qj464_gate(app, task, rows, CMPR)
    _unj_unread(rows, CMPR, app)
    _fl1(rows, CMPR)
    DR = dropped_rules(app, task)
    drop = drops_of(app, task, rows, dict(DR, steps=set(DR["steps"]) - s287) if s287 else DR)
    drop = list(drop) + [JV.aid(r) for r in rows if isinstance(r.get("assert"), dict) and r["assert"].get("_all_ignored")]
    unjudged_ids = UJ.row_ids(rows, n_unjudged, JV.aid)
    drop = list(set(drop) | unjudged_ids)
    skip = frozenset(DR["steps"])
    rows = _d1(rows, set(drop), CMPR, JV.aid)
    if kind == "demo":
        st = JV.task_eval5(rows, tr, set(drop), "literal", shell=skip)[0]
    else:
        by = collections.defaultdict(lambda: {"gate": [], "logic": []})
        for x in rows:
            if JV.aid(x) in drop: continue
            by[x["test"]]["logic" if x["kind"] == "logic" else "gate"].append(x["v"])
        kept = {k: v for k, v in by.items() if v["logic"]}
        allv = [y for v in kept.values() for y in v["gate"] + v["logic"]]
        all_exec = all(s["E"] for s in tr["per_step"] if s["i"] not in skip)
        if not kept: st = None
        elif any(y is False for y in allv): st = 0
        elif any(y == "ERROR" for y in allv): st = "ERROR"
        else: st = 1 if all_exec else 0
    kept_v = [x["v"] for x in rows if JV.aid(x) not in drop]
    nex = [s["i"] for s in tr["per_step"] if not s["E"] and s["i"] not in skip]
    if DR["whole"]: status = "EXCLUDED"
    elif n_unjudged and st is None and drop: status = "EXCLUDED"
    elif result is None: status = "MISSING"
    elif st is None and drop: status = "EXCLUDED"
    else: status = "PASS" if st == 1 else "FAIL"
    det = []
    if st is None: det.append("no_kept_asserts")
    if st == "ERROR": det.append("ERROR(%d)" % sum(1 for v in kept_v if v == "ERROR"))
    if nex: det.append("not_executed_steps=%s" % (",".join(str(i) for i in nex[:10]) + ("...(%d total)" % len(nex) if len(nex) > 10 else "")))
    asserts = []
    for x in rows:
        a_ = x["assert"]
        at0 = str(a_.get("path") or "").startswith("__at0__/")
        asserts.append({"test": x["test"], "kind": x["kind"], "idx": x["idx"], "step": 0 if at0 else x["step"], "akind": a_.get("kind"), "op": a_.get("op", "eq"),
                        "path": a_.get("path")[len("__at0__/"):] if at0 else a_.get("path"), "expected": a_.get("value"), "observed": x.get("observed"),
                        "v": x["v"] if x["v"] in (True, False) else str(x["v"]), "note": x.get("note"), "reason": x.get("reason"),
                        "blocked": bool(x.get("blocked")), "dropped": JV.aid(x) in drop, "gt_fix": bool(a_.get("gt_fix")), "read_at": a_.get("read_at")})
    if n_gtfix: det.append("GT_FIX=%d" % n_gtfix)
    if n_unjudged:
        for a_, x in zip(asserts, rows):
            if JV.aid(x) in unjudged_ids:
                a_.update(unjudged=True, judgement="UNJUDGED", exclusion_reason=x["assert"]["_unjudged"],
                          policy_key=x["assert"]["_unjudged_key"])
        det.append("unjudged=%d (not scored, not passed)" % n_unjudged)
    if n_readat: det.append("READ_AT=%d" % n_readat)
    if drop or skip: det.append("dropped=%d skipped_steps=%s" % (len(drop), ",".join(map(str, sorted(skip))) or "-"))
    out = {"task": task, "kind": kind, "status": status, "raw": st, "asserts": asserts, "detail": ";".join(det), "skipped_steps": sorted(skip),
           "n_pass": sum(1 for v in kept_v if v is True), "n_total": len(kept_v), "not_executed": nex, "n_steps": key["n_steps"]}
    if n_unjudged: out["n_unjudged"] = n_unjudged
    return out


def norm_atom(v):
    if isinstance(v, bool) or v is None: return None
    if isinstance(v, (int, float)): return ("n", float(v))
    if isinstance(v, str):
        s = v.strip().casefold()
        if s.startswith("#"): s = s[1:]
        return ("s", s)
    return None


def atoms(v):
    out = []
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(k, str) and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k): out.append(k)
            out += atoms(x)
    elif isinstance(v, (list, tuple)):
        for x in v: out += atoms(x)
    elif isinstance(v, (str, int, float)) and not isinstance(v, bool):
        out.append(v)
    return out


def expected_atoms(app, task):
    L, _, _ = ledger(app)
    out = []
    for t in L[task].get("tests") or []:
        for kind in ("gate", "logic"):
            for a in t.get(kind) or []:
                for x in atoms(a.get("value")):
                    out.append((x, a.get("path"), a.get("at"), t["id"]))
    return out


def input_atoms(app, task):
    L, _, _ = ledger(app)
    s = set()
    for st in L[task].get("clean_steps") or []:
        for x in [st.get("op")] + [k for k in (st.get("args") or {})]:
            n = norm_atom(x)
            if n: s.add(n)
        for x in atoms(st.get("args") or {}):
            n = norm_atom(x)
            if n: s.add(n)
            if isinstance(x, str):
                for part in re.split(r"[\s,;]+", x):
                    n2 = norm_atom(part)
                    if n2 and n2[1]: s.add(n2)
                try: s.add(("n", float(x.strip())))
                except ValueError: pass
    return s


def vocab(app, min_tasks=3, max_distinct=8):
    k = ("vocab", app)
    if k in _CACHE: return _CACHE[k]
    L, _, _ = ledger(app)
    per_path = collections.defaultdict(lambda: collections.defaultdict(set))
    for tid, t in L.items():
        for te in t.get("tests") or []:
            for kind in ("gate", "logic"):
                for a in te.get(kind) or []:
                    for x in atoms(a.get("value")):
                        n = norm_atom(x)
                        if n: per_path[a.get("path")][n].add(tid)
    out = set()
    common = 5
    for p, vals in per_path.items():
        for n, ts in vals.items():
            if (len(vals) <= max_distinct and len(ts) >= min_tasks) or len(ts) >= common: out.add(n)
    _CACHE[k] = out
    return out


def field_names(app):
    k = ("fields", app)
    if k in _CACHE: return _CACHE[k]
    L, _, tc = ledger(app)
    out = set()
    def add(x):
        n = norm_atom(x)
        if n: out.add(n)
    for t in L.values():
        for te in t.get("tests") or []:
            for kind in ("gate", "logic"):
                for a in te.get(kind) or []:
                    p = a.get("path")
                    if not isinstance(p, str) or not p: continue
                    parts = p.split("/")
                    for i in range(len(parts)):
                        add(parts[i]); add("/".join(parts[:i + 1]))
    fr = C.jload(os.path.join(pack_of(app)["pack"], "FIELD_REGISTRY.json"), {}) or {}
    for x in list((fr.get("field_decl") or {}).keys()) + list((tc.get("field_decl") or {}).keys()): add(x)
    _CACHE[k] = out
    return out


def app_inputs(app):
    k = ("app_inputs", app)
    if k not in _CACHE:
        out = set()
        for t in ledger(app)[0]: out |= input_atoms(app, t)
        _CACHE[k] = out
    return _CACHE[k]


def oracle_reads(app, task, run=0):
    d = C.jload(os.path.join(pack_of(app)["pack"], "oracle_generation", task + ".json"))
    if not d: return None
    st = d["runs"][run]["states"]; dv = driver_view(app, task)["steps"]
    return {"task": task, "snap0": st[0], "per_step": [{"index": i, "op": dv[i]["op"], "E": True, "snap": st[i + 1]} for i in range(min(len(dv), len(st) - 1))]}


if __name__ == "__main__":
    app = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 10 ** 9
    cnt = collections.Counter(); bad = []
    for t in all_tasks(app)[:n]:
        r = oracle_reads(app, t)
        s = score_task(app, t, r)
        cnt[s["status"]] += 1
        if s["status"] != "PASS": bad.append((t, s["detail"], [(a["path"], a["v"]) for a in s["asserts"] if a["v"] is not True][:3]))
    print(app, dict(cnt))
    for b in bad[:15]: print("  ", b)
