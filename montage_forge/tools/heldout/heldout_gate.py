#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""heldout_gate.py — Unified held-out task quality gate, assertion classifier, and coverage ledger."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, difflib, hashlib, json, math, os, re, time

import heldout_common as HC
import units as UK

DEFAULTS = {
    "heldout_enabled": True,
    "heldout_min_points": 1,
    "heldout_min_valid": 1,
    "heldout_full_ops": ["eq", "set_eq", "in"],
    "heldout_d5_strong_types": [
        "result_cleared", "copy_not_result", "copy_no_effect", "input_truncated",
        "truncated_in_assert", "weird_string", "gt_unstable",
    ],
    "heldout_weird_ok_fields": [],
    "heldout_shell_fields": None,
    "heldout_echo_fields": [],
    "heldout_substantive_fields": [],
    "heldout_aux_fields": [],
    "heldout_scope_fields": [],
    "heldout_leave_ops": [],
    "heldout_entry_ops": [],
    "heldout_input_ops": None,
    "heldout_transform_ops": None,
    "heldout_free_args": {},
    "heldout_min_tasks": 30,
    "heldout_tested_min": 0.85,
    "heldout_cell_share_max": 0.4,
    "heldout_merge_min_pages": 3,
    "heldout_merge_tested_pages": 2,
    "heldout_anchor_max": 0.10,
    "heldout_anchor_keys": ["anchor_of", "twin_of"],
    "heldout_untestable_max": 0.15,
    "heldout_untestable_gate": False,
    "heldout_probe_class": "ruling",
    "heldout_page_cap": None,
    "heldout_llm_review": "logs/heldout_llm_review.jsonl",
    "heldout_llm_review_resolved": "logs/heldout_llm_review_resolved.json",
    "heldout_llm_review_required": True,
    "heldout_waiver_rules": True,
    "heldout_ledger": "logs/heldout_ledger.json",
}

GEN_INPUT_OPS = ["type_text", "set_field", "editor_set", "append_text", "paste_text", "type_keys", "modal_input", "setting_text"]
TEXT_KEYS = {"text", "items", "query", "q", "note", "body", "content", "message", "input", "url", "code", "script"}
SWITCH_VALUES = UK.SWITCH_VALUES
NONTRANSFORM_RE = re.compile(
    r"(?i)^(select|check|uncheck|toggle|radio|switch|setting|theme|fav|favorite|download|upload|import|export|print|share|scroll|wait|sleep|hover|focus|move_mouse|zoom"
    r"|clear|reset|delete|remove|new|close|open|cut|undo|redo|tab|sample|load|copy|paste)"
)
WEIRD = [
    (re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]|\ufffd"), "怪串(undefined/NaN/[object Object]/替换符)"),
    (re.compile(r"[a-z0-9.,;:!?)][#]{2,6} "), "标题标记粘在行中(疑似输入错位)"),
]
CATS = ["single", "rule_AD", "lifecycle_E", "dataflow_F", "deep_T", "robust"]
CAT_ZH = {"single": "单功能", "rule_AD": "规则交互 A–D", "lifecycle_E": "生命周期 E", "dataflow_F": "数据流/跨页 F", "deep_T": "深依赖 T", "robust": "鲁棒性/边界"}
SUBST = ("derived", "persist", "offview", "property")

WEAK_TASK_WARN = 0.30
WEAK_SET_MAX = 0.20
H1_SHOWN_MIN = 0.05
RENDER_FAMILIES = ["count_badge", "indent_format", "error_text", "highlight", "status_bar"]
FAMILY_ZH = {
    "count_badge": "计数徽标", "indent_format": "缩进 / 格式", "error_text": "错误面板全文", "highlight": "高亮",
    "status_bar": "状态栏统计", "setting": "设置值", "aux_other": "其他辅助字段", "clipboard": "剪贴板",
    "download": "下载", "style": "颜色 / 样式", "list": "列表", "content": "内容 / 结果",
}
FAMILY_RX = [
    ("status_bar", re.compile(r"(?i)status_?bar|word_?count|char(acter)?_?count|line_?col|ln_?col|cursor|caret|footer|sel(ection)?_?info|reading_?time|^stats?$|^stats[A-Z_]")),
    ("count_badge", re.compile(r"(?i:count|badge|tally|total$|dot$|marks$)|^n[A-Z0-9_]")),
    ("error_text", re.compile(r"(?i:error|warn|invalid|alert|problem|lint|diagnos|toast|notice|failure)|(^|_)err|Err($|[A-Z_])")),
    ("highlight", re.compile(r"(?i)highlight|hilite|^hl[A-Z_]|^hl$|syntax_?(hl|class|color)|marked|search_?hits?|match_?marks?")),
    ("indent_format", re.compile(r"(?i)indent|pretty|beautif|formatted$")),
]
H1_MIN_RATIO = 1.0 / 3
SETTING_RX = re.compile(r"(?i)setting|config|pref|display|plugin|hotkey|option")
STORAGE_RX = re.compile(r"(?i)^(content|contents|notes?|files?|body|document|doc|vault|saved|storage|source|fileText|noteText|editorValue)$")
REOPEN_CLOSE_RX = re.compile(r"(?i)close|dismiss|exit|quit")
REOPEN_OPEN_RX = re.compile(r"(?i)open|reenter|reentry|launch|relaunch")
UNTESTABLE_CATS = ("random", "upload_image", "canvas_chart", "timing", "site_cannot", "driver_cannot", "other")
STUB_FIX = {
    "no_substantive": "没有实质断言 → 补实质断言(落在处理结果 / 持久化 / 跨视图效果上的强断言)",
    "null_passes": "null stub(什么都不做)也能过 → 换输入让处理结果不同于初态，或补一条处理结果断言",
    "echo_passes": "echo stub(原样回显输入)也能过 → 换成会被处理改变的输入",
    "robust_echo_passes": "鲁棒性题 echo stub 也能过 → 换成会被处理改变的输入(鲁棒性题只要求 echo 挂)",
}
STUB_FIX["both_pass"] = STUB_FIX["null_passes"] + "；且 " + STUB_FIX["echo_passes"]
STUB_FIX["mixed"] = "部分实质断言 null 能过、部分 echo 能过，没有一条两边都挂 → " + STUB_FIX["null_passes"] + "；或 " + STUB_FIX["echo_passes"]


def on(tc):
    return (tc or {}).get("heldout_enabled", True) is not False


def _oc():
    import oracle_contract as OC
    return OC


def OC():
    return _oc()


def cfg(tc, k):
    v = (tc or {}).get(k)
    return DEFAULTS.get(k) if v is None else v


def J(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def root(p):
    return str(p or "").split("/")[0]


def get_path(st, path):
    cur = st
    for k in str(path or "").split("/"):
        if k == "":
            continue
        if isinstance(cur, dict):
            cur = cur.get(k)
        elif isinstance(cur, list) and re.fullmatch(r"-?\d+", k):
            i = int(k)
            cur = cur[i] if -len(cur) <= i < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def norm(v):
    if isinstance(v, str):
        return re.sub(r"[ \t]+\n", "\n", v.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if isinstance(v, list):
        return [norm(x) for x in v]
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    return v


def same(a, b):
    return J(norm(a)) == J(norm(b))


def is_empty(v):
    return v in ("", None) or v == [] or v == {}


def ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def short(v, n=120):
    s = v if isinstance(v, str) else J(v)
    return s if len(s) <= n else s[:n] + "…(%d)" % len(s)


def leaves(v, out=None):
    out = [] if out is None else out
    if isinstance(v, dict):
        for x in v.values():
            leaves(x, out)
    elif isinstance(v, list):
        for x in v:
            leaves(x, out)
    elif isinstance(v, bool) or v is None:
        pass
    elif isinstance(v, (int, float)):
        out.append(str(v))
    elif isinstance(v, str) and v.strip():
        out.append(v)
    return out


def task_sha(t):
    core = {
        "clean_steps": t.get("clean_steps"),
        "tests": [{k: tt.get(k) for k in ("id", "gate", "logic")} for tt in t.get("tests") or []],
        "objective": t.get("objective"),
    }
    return hashlib.sha256(J(core).encode("utf-8")).hexdigest()[:16]


# ---- Render families & H1 shortfall ----

def _pats(pats):
    out = []
    for p in (pats if isinstance(pats, list) else [pats]):
        if isinstance(p, str) and p:
            out.append((re.compile(p[3:]) if p.startswith("re:") else None, p))
    return out


def family_overrides(tc):
    out = []
    for key in ("h1_extra_families", "heldout_field_families"):
        fam = (tc or {}).get(key)
        if isinstance(fam, dict):
            for f, pats in fam.items():
                for rx, p in _pats(pats):
                    out.append((f, rx, p))
    return out


def render_families(tc):
    base = list((tc or {}).get("heldout_render_families") or RENDER_FAMILIES)
    ex = (tc or {}).get("h1_extra_families")
    for f in (list(ex) if isinstance(ex, (dict, list)) else []):
        if f not in base:
            base.append(f)
    return base


def family_of_path(path, value, tc, aux=(), fam_over=None):
    p = str(path or "")
    r = p.split("/")[0]
    for f, rx, pat in (family_overrides(tc) if fam_over is None else fam_over):
        if (rx is not None and (rx.search(r) or rx.search(p))) or (rx is None and pat in (r, p)):
            return f
    for f, rx in FAMILY_RX:
        if rx.search(r):
            return f
    v = value
    if r in aux and isinstance(v, (int, float)) and not isinstance(v, bool):
        return "count_badge"
    if "clipboard" in r.lower():
        return "clipboard"
    if r.lower().startswith("download"):
        return "download"
    if r in set((tc or {}).get("heldout_setting_fields") or []) or SETTING_RX.search(r or ""):
        return "setting"
    if re.search(r"(?i)colou?r|css|style|theme|font", r):
        return "style"
    if isinstance(v, str) and "\n" in v:
        ls = [l for l in v.split("\n") if l.strip()]
        if len(ls) >= 2 and any(l[:1] in (" ", "\t") for l in ls) and not all(l[:1] in (" ", "\t") for l in ls):
            return "indent_format"
    if r in aux:
        return "aux_other"
    if isinstance(v, list):
        return "list"
    return "content"


def h1_shortfall(shown_share, held_count, held_n, ratio=H1_MIN_RATIO):
    tgt = shown_share * ratio
    if held_n and held_count / held_n >= tgt:
        return 0
    if tgt >= 1:
        return None
    return max(0, int(math.ceil((tgt * held_n - held_count) / (1 - tgt))))


# ---- Setting readback & reopen helpers ----

def reload_ops_of(tc):
    tc = tc or {}
    r = tc.get("reload_op")
    ops = {r} if isinstance(r, str) else ({r.get("op")} if isinstance(r, dict) and r.get("op") else {"reload"})
    lops = HC.norm_lifecycle_ops(tc.get("lifecycle_ops")) if hasattr(HC, "norm_lifecycle_ops") else (tc.get("lifecycle_ops") if isinstance(tc.get("lifecycle_ops"), dict) else {})
    lo = lops.get("reload")
    for x in (lo if isinstance(lo, list) else [lo]):
        if isinstance(x, dict) and x.get("op"):
            ops.add(x["op"])
        elif isinstance(x, str) and x:
            ops.add(x)
    return ops


def reopen_cfg(tc):
    tc = tc or {}
    c = tc.get("setting_readback_reopen")
    if c is False:
        return None
    c = c if isinstance(c, dict) else {}
    ree = set(c.get("reentry") or [])
    lops = HC.norm_lifecycle_ops(tc.get("lifecycle_ops")) if hasattr(HC, "norm_lifecycle_ops") else (tc.get("lifecycle_ops") if isinstance(tc.get("lifecycle_ops"), dict) else {})
    for k, v in lops.items():
        if re.search(r"(?i)reentry|reenter", str(k)):
            for x in (v if isinstance(v, list) else [v]):
                if isinstance(x, dict) and x.get("op"):
                    ree.add(x["op"])
                elif isinstance(x, str) and x:
                    ree.add(x)
    return {"close": set(c.get("close") or ()), "open": set(c.get("open") or ()), "reentry": ree}


def is_open_op(tc, op):
    c = reopen_cfg(tc)
    o = str(op or "")
    if c is None:
        return False
    return o in c["reentry"] or ((o in c["open"]) if c["open"] else bool(REOPEN_OPEN_RX.search(o)))


def reopen_source(tc, steps, w, setting_ops=()):
    steps = steps or []
    c = reopen_cfg(tc)
    if c is None or not w or not 0 < w <= len(steps):
        return None
    def op(k):
        return str((steps[k - 1] or {}).get("op") or "")
    is_open = lambda o: (o in c["open"]) if c["open"] else bool(REOPEN_OPEN_RX.search(o))
    is_close = lambda o: (o in c["close"]) if c["close"] else bool(REOPEN_CLOSE_RX.search(o))
    if not (is_open(op(w)) or op(w) in c["reentry"]):
        return None
    closed = False
    for k in range(w - 1, 0, -1):
        o = op(k)
        if is_close(o):
            closed = True
            continue
        if is_open(o) or o in c["reentry"]:
            continue
        if closed and (o in set(setting_ops or ()) or "setting" in o.lower()):
            return k
        return None
    return None


def readback_distance(tc, steps, w, at, reload_ops=None):
    steps = steps or []
    ro = reload_ops if reload_ops is not None else reload_ops_of(tc)
    lo, hi = (w or 0) + 1, min(int(at or 0), len(steps))
    ops = [str((steps[k - 1] or {}).get("op") or "") for k in range(lo, hi + 1) if 0 < k <= len(steps)]
    if any(o in ro for o in ops):
        return "reload"
    c = reopen_cfg(tc)
    if c is None:
        return None
    closed = False
    for o in ops:
        if o in c["reentry"]:
            return "reopen"
        if (o in c["close"]) if c["close"] else bool(REOPEN_CLOSE_RX.search(o)):
            closed = True
            continue
        if closed and ((o in c["open"]) if c["open"] else bool(REOPEN_OPEN_RX.search(o))):
            return "reopen"
    return None


def waiver_evidence(w, app):
    if not isinstance(w, dict):
        return False, "豁免不是对象(要 {reason, attempts:[…]})"
    at = w.get("attempts") or w.get("real_vm_attempts") or []
    if not isinstance(at, list) or not at:
        return False, "没有 attempts(真实尝试的证据)"
    good = 0
    for x in at:
        if not isinstance(x, dict):
            continue
        ids = x.get("id") or x.get("ids") or x.get("task") or x.get("candidate") or x.get("tid")
        evs = [x.get(k) for k in ("evidence", "probe", "log", "receipt", "source", "why", "result", "reason") if x.get(k)]
        if not ids or not evs:
            continue
        paths = [
            e for e in evs
            if isinstance(e, str) and (
                ("/" in e and e.split("/")[0] in ("logs", "oracle_generation_probe", "oracle_generation", "exploration", "tasks"))
                or os.path.isabs(e)
            )
        ]
        if any(not os.path.exists(e if os.path.isabs(e) else os.path.join(app, e)) for e in paths):
            continue
        good += 1
    if not good:
        return False, "attempts 里没有可核对的证据(每项要 题号 + 证据: evidence / probe / log / source / why …；写成路径的要存在)"
    if len(str(w.get("reason") or w.get("category") or "")) < 8:
        return False, "reason 不足 8 字"
    return True, ""


def stub_fix(typ):
    return STUB_FIX.get(typ) or ("空壳校准不合格(%s) → 补一条在 echo / null 两个 stub 上都会挂的实质断言" % typ)


def _load_sc():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("STUB_CALIB_PY"), os.path.join(here, "stub_calib.py"), os.path.join(os.path.dirname(here), "stub_calib.py")):
        if p and os.path.isfile(p):
            import importlib.util as ilu
            sp = ilu.spec_from_file_location("stub_calib", p)
            m = ilu.module_from_spec(sp)
            sp.loader.exec_module(m)
            return m, p
    return None, None


def stub_calib(app, ids, extra_tasks=None, gates_dir=None):
    SC, p = _load_sc()
    if SC is None:
        return {"ok": None, "error": "stub_calib.py 不可用(tools/heldout/stub_calib.py)"}
    gd = gates_dir or os.path.dirname(os.path.abspath(__file__))
    try:
        C = SC.Calib(app, None, gd)
        for t in extra_tasks or []:
            C.L[t["id"]] = t
            if t["id"] not in C.ctx.byid:
                C.ctx.L.append(t)
                C.ctx.byid[t["id"]] = t
        want = [i for i in ids if i in C.L]
        for tid in want:
            if tid in C.keys:
                continue
            t = C.L[tid]
            tests = [x for x in t.get("tests") or [] if x.get("rt") == "valid"]
            if tests:
                C.keys[tid] = {"id": tid, "n_steps": len(t.get("clean_steps") or []), "tests": tests}
        C.keys = {k: v for k, v in C.keys.items() if k in set(want)}
        per = C.run()
        S = SC.summarize(C, per)
    except Exception as e:
        import traceback
        return {"ok": None, "error": "stub_calib 运行出错 %s: %s" % (type(e).__name__, e), "trace": traceback.format_exc()[-800:]}
    rej = [dict(x, fix=stub_fix(x.get("type"))) for x in S.get("rejected") or []]
    return {
        "ok": not rej,
        "rejected": rej,
        "tool": p,
        "summary": {k: S.get(k) for k in ("n_heldout", "n_simulated", "n_rejected", "reject_types", "pass_rate", "gt_selfcheck", "errors", "no_gt")},
    }


def stub_issues(auditor, H):
    ids = [t["id"] for t in H]
    r = stub_calib(auditor.app, ids)
    f = []
    rep = {"tool": r.get("tool"), "summary": r.get("summary"), "error": r.get("error"), "blocked": []}
    if r.get("ok") is None:
        if H:
            f.append("[stub_calib] 空壳校准未完成(%s)，%d 道 held-out 题无法放行" % (r.get("error"), len(H)))
        return f, rep
    for x in r["rejected"]:
        row = {"task": x["task"], "type": x.get("type"), "fix": x.get("fix"), "reason": short(x.get("reason") or "", 160)}
        rep["blocked"].append(row)
        f.append("%s: [stub_calib] 空壳校准不合格(%s): %s" % (x["task"], x.get("type"), x.get("fix")))
    return f, rep


# ---- Application context & assertion classifier ----

class AppCtx:
    def __init__(self, app, tc=None, cat=None, ledger=None):
        self.app = os.path.abspath(app)
        P = lambda *x: os.path.join(self.app, *x)
        self.tc = HC.norm_tc(tc if isinstance(tc, dict) else (jload(P("tier_config.json"), {}) or {}))
        self.cat = cat if isinstance(cat, dict) else (jload(P("exploration", "heldout", "catalog.json"), {}) or {})
        self.cat_raw = self.cat
        if ledger is None:
            raw = jload(P("tasks", "ledger.json"), []) or []
            ledger = raw["tasks"] if isinstance(raw, dict) else raw
        self.L = ledger
        self.byid = {t["id"]: t for t in ledger if isinstance(t, dict) and t.get("id")}
        tc = self.tc
        self.scope = HC.heldout_scope(self.app, tc)
        if self.scope is not None:
            self.cat = HC.scope_catalog(self.cat, self.scope, tc)
        self.occ_out = collections.Counter()
        self.page_field = tc.get("page_field") or self.cat.get("page_field") or "page"
        sh = set(tc["heldout_shell_fields"] if isinstance(tc.get("heldout_shell_fields"), list) else (tc.get("shell_paths") or []))
        self.shell = {self.page_field} | {x for x in sh if not x.endswith("*")}
        self.shell_prefix = tuple(x[:-1] for x in sh if x.endswith("*") and len(x) > 1)
        self.volatile = set(tc.get("volatile_fields") or []) | set(tc.get("nonvisible_fields") or [])
        fc = tc.get("field_class") or {}
        self.aux = set(cfg(tc, "heldout_aux_fields") or []) | {f for f, c in fc.items() if c in ("presentation", "aux")}
        self.scope_fields = list(cfg(tc, "heldout_scope_fields") or [])
        self.nav = HC.nav_set(tc)
        self.life = HC.life_set(tc)
        lops = tc.get("lifecycle_ops") or {"undo": {"op": "undo"}, "redo": {"op": "redo"}, "reload": {"op": "reload"}}
        self.lops = lops
        self.filler = set(tc.get("filler_ops") or [])
        self.entry = set(HC.entry_ops(tc)) | set(cfg(tc, "heldout_entry_ops") or []) | self.nav
        self.leave = self.nav | self.life | set(HC.entry_ops(tc)) | set(cfg(tc, "heldout_entry_ops") or []) | set(cfg(tc, "heldout_leave_ops") or [])
        self.copy_ops = set(tc.get("heldout_copy_ops") or tc.get("copy_ops") or ["copy"])
        self.paste_ops = set(tc.get("heldout_paste_ops") or tc.get("paste_ops") or ["paste", "paste_text"])
        self.clip_field = tc.get("clipboard_field") or "clipboard"
        self.setting_ops = set(tc.get("setting_ops") or []) | {"select", "check"}
        self.input_extra = set(tc["heldout_input_ops"] if isinstance(tc.get("heldout_input_ops"), list) else GEN_INPUT_OPS) | set(tc.get("clip_ops") or [])
        self.echo_fields = set(cfg(tc, "heldout_echo_fields") or [])
        self.subst_fields = set(cfg(tc, "heldout_substantive_fields") or [])
        tf = cfg(tc, "heldout_transform_ops")
        self.transform_ops = set(tf) if isinstance(tf, list) else None
        fa = {op: set(v) for op, v in (cfg(tc, "heldout_free_args") or {}).items()}
        for op, v in HC.free_args_of_catalog(self.cat_raw).items():
            fa.setdefault(op, set()).update(v)
        self.free_args = {op: sorted(v) for op, v in fa.items()}
        self.dep_depth = {d["dep_id"]: d.get("depth") for d in (self.cat or {}).get("deps") or [] if d.get("dep_id")}
        self.weird_ok = set(cfg(tc, "heldout_weird_ok_fields") or [])
        self.full_ops = set(cfg(tc, "heldout_full_ops") or ["eq", "set_eq", "in"])
        self._fam_over = family_overrides(tc)
        self._render_set = set(render_families(tc))
        self.kinds = collections.defaultdict(set)
        for pg in (self.cat_raw.get("pages") or {}).values():
            for op, o in (pg.get("ops") or {}).items():
                for k, v in (o.get("args") or {}).items():
                    if isinstance(v, dict) and not k.startswith("value@"):
                        self.kinds[(op, k)].add(v.get("kind"))
        self._runs = {}
        self._base = None

    def assertable(self, f):
        f = root(f)
        return bool(f) and not f.startswith("_") and f not in self.volatile and f not in self.shell and not (self.shell_prefix and f.startswith(self.shell_prefix))

    def is_aux(self, f):
        return root(f) in self.aux

    def delta(self, s0, s1):
        if s0 is None or s1 is None:
            return set()
        return {f for f in set(s0) | set(s1) if self.assertable(f) and not same(s0.get(f), s1.get(f))}

    def shell_changed(self, s0, s1):
        if s0 is None or s1 is None:
            return False
        fs = self.shell | set(self.scope_fields) | ({f for f in set(s0) | set(s1) if f.startswith(self.shell_prefix)} if self.shell_prefix else set())
        return any(not same(s0.get(f), s1.get(f)) for f in fs)

    def free_keys(self, st):
        a = st.get("args") or {}
        op = st.get("op")
        out = []
        for k, v in a.items():
            kd = self.kinds.get((op, k))
            if kd:
                free = "free" in kd
            else:
                free = isinstance(v, str) and k in TEXT_KEYS
            if free:
                out.append(k)
        return out

    def is_input(self, st):
        if not st:
            return False
        op = st.get("op")
        if op in self.input_extra or op in self.paste_ops:
            return True
        if "$CLIP" in J(st.get("args")):
            return True
        return bool(self.free_keys(st))

    def is_copy(self, st):
        return bool(st) and st.get("op") in self.copy_ops

    def is_paste(self, st):
        return bool(st) and (st.get("op") in self.paste_ops or "$CLIP" in J(st.get("args")))

    def is_leave(self, st):
        return bool(st) and st.get("op") in self.leave

    def is_lifecycle(self, st):
        if not st:
            return False
        specs = [x for v in self.lops.values() for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
        r = self.tc.get("reload_op")
        specs += [r] if isinstance(r, dict) else ([{"op": r}] if isinstance(r, str) else [])
        a = st.get("args") or {}
        return any(st.get("op") == x.get("op") and all(a.get(k) == v for k, v in (x.get("args") or {}).items()) for x in specs)

    def is_transform(self, st):
        if not st:
            return False
        op = st.get("op")
        if self.transform_ops is not None:
            return op in self.transform_ops
        if self.is_input(st) or self.is_copy(st) or self.is_paste(st) or self.is_leave(st) or self.is_lifecycle(st):
            return False
        if op in self.entry or op in self.filler or op in self.setting_ops or NONTRANSFORM_RE.match(op or ""):
            return False
        return True

    def cell(self, st):
        return UK.measured_cell(st, self.kinds, self.free_args)

    def own_literals(self, st, s_before=None):
        if not st:
            return [], []
        strs, scal = [], []
        for v in (st.get("args") or {}).values():
            if isinstance(v, bool):
                scal.append(v)
                continue
            if isinstance(v, (int, float)):
                scal.append(v)
                strs.append(str(v))
                continue
            if isinstance(v, str):
                for part in v.split("$CLIP"):
                    if part.strip():
                        strs.append(part)
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and x.strip() and "$CLIP" not in x:
                        strs.append(x)
        return strs, scal

    def runs(self, tid):
        if tid in self._runs:
            return self._runs[tid]
        out = []
        for d in ("oracle_generation_probe", "oracle_generation"):
            o = jload(os.path.join(self.app, d, tid + ".json"))
            if not o:
                continue
            rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
            if rs:
                out = rs
                break
        self._runs[tid] = out
        return out

    def page_of(self, S, k):
        s = S[k] if 0 <= k < len(S) else None
        return (s or {}).get(self.page_field)

    def task_in_scope(self, t):
        if self.scope is None:
            return True
        n = len(t.get("clean_steps") or [])
        S = None if t.get("step_pages") else ((self.runs(t["id"]) or [[]])[0] if t.get("id") else [])
        pgs = [self.step_page(t, i, S) for i in range(n)]
        pgs = [p for p in pgs if p]
        return not pgs or any(self.scope.page_in(p) for p in pgs)

    def step_page(self, t, i, S=None):
        sp = t.get("step_pages") or []
        if i < len(sp) and sp[i] is not None:
            return sp[i]
        return self.page_of(S or [], i + 1) if S else None

    def baseline(self):
        if self._base is not None:
            return self._base
        base = collections.defaultdict(set)
        for t in self.L:
            if not isinstance(t, dict) or not t.get("id"):
                continue
            S = (self.runs(t["id"]) or [[]])[0]
            steps = t.get("clean_steps") or []
            for k, st in enumerate(S):
                if k >= 1:
                    s_ = steps[k - 1] if k - 1 < len(steps) else {}
                    if not (self.is_leave(s_) or s_.get("op") in self.entry or s_.get("op") in self.filler):
                        break
                pg = (st or {}).get(self.page_field)
                for f, v in (st or {}).items():
                    if v is None or f.startswith("_"):
                        continue
                    base[(f, J(pg))].add(J(norm(v)))
        self._base = base
        return base

    def _lit_only(self, s, strs):
        r = ws(s)
        hit = False
        for L in sorted({ws(x) for x in strs if ws(x)}, key=len, reverse=True):
            if L in r:
                r = r.replace(L, " ")
                hit = True
        return hit and len(re.sub(r"\s", "", r)) <= 2

    def is_echo(self, st, prev, val):
        strs, scal = self.own_literals(st)
        if isinstance(val, bool):
            return any(isinstance(x, bool) and x == val for x in scal)
        if not strs and not scal:
            return False
        if isinstance(val, (int, float)):
            return str(val) in {str(x) for x in scal} or any(ws(x) == str(val) for x in strs)
        if isinstance(val, str):
            if isinstance(prev, str) and prev:
                sm = difflib.SequenceMatcher(None, prev, val, autojunk=False)
                ins = [val[j1:j2] for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag in ("insert", "replace")]
                if not ins:
                    return False
                return self._lit_only("\n".join(ins), strs)
            return self._lit_only(val, strs)
        if isinstance(val, list):
            pv = prev if isinstance(prev, list) else []
            pc = collections.Counter(J(norm(x)) for x in pv)
            added = []
            for i, x in enumerate(val):
                k = J(norm(x))
                if pc.get(k):
                    pc[k] -= 1
                else:
                    added.append(i)
            if not added:
                return False
            if any(i < len(val) - len(added) for i in added):
                return False
            return all(lv and all(self._lit_only(s, strs) for s in lv) for lv in (leaves(val[i]) for i in added))
        if isinstance(val, dict):
            ad = list((collections.Counter(leaves(val)) - collections.Counter(leaves(prev) if prev is not None else [])).elements())
            return bool(ad) and all(self._lit_only(s, strs) for s in ad)
        return False

    def leaves_between(self, S, steps, w, at):
        ev = []
        for k in range(w + 1, at + 1):
            st = steps[k - 1] if 0 <= k - 1 < len(steps) else None
            if self.is_leave(st):
                ev.append("step%d:%s" % (k, st.get("op")))
        pa = self.page_of(S, at)
        if any(self.page_of(S, k) != pa for k in range(w, at + 1)):
            ev.append("page_changed")
        for f in self.scope_fields:
            va = (S[at] or {}).get(f)
            if any(not same((S[k] or {}).get(f), va) for k in range(w, at + 1)):
                ev.append("scope:%s" % f)
                break
        return ev

    def render_family(self, path, value=None):
        f = family_of_path(path, value, self.tc, self.aux, self._fam_over)
        return f if f in self._render_set else None

    def classify(self, S, steps, path, at):
        c = self._classify(S, steps, path, at)
        if c.get("aux") and c.get("cls") in ("derived", "persist", "offview") and S:
            k = max(0, min(int(at if at is not None else 1), len(S) - 1))
            fam = self.render_family(path, get_path(S[k], path))
            if fam:
                c = dict(c, aux=False, render_subst=fam)
        return c

    def _classify(self, S, steps, path, at):
        r = root(path)
        if not self.assertable(r):
            return {"cls": "shell", "why": "壳子 / 易变 / 不可见字段"}
        aux = self.is_aux(r)
        if not S:
            return {"cls": "unknown", "aux": aux, "why": "没有真机状态"}
        at = max(0, min(int(at if at is not None else 1), len(S) - 1))
        ser = [get_path(S[k], path) for k in range(at + 1)]
        vat = ser[at]
        chg = [k for k in range(1, at + 1) if not same(ser[k - 1], ser[k])]
        if not chg:
            return {"cls": "static", "aux": aux, "why": "从初态起没变过"}
        if r in self.echo_fields:
            return {"cls": "echo", "aux": aux, "writer": chg[-1], "cross": False, "why": "heldout_echo_fields"}
        if r in self.subst_fields:
            return {"cls": "derived", "aux": aux, "writer": chg[-1], "cross": False, "why": "heldout_substantive_fields"}
        w = chg[-1]
        cross = False
        wst = steps[w - 1] if 0 <= w - 1 < len(steps) else {}
        if (self.is_leave(wst) or wst.get("op") in self.entry or wst.get("op") in self.filler) and not self.is_input(wst):
            back = next((k for k in reversed(chg[:-1]) if same(ser[k], vat)), None)
            if back is not None:
                w = back
                cross = True
                wst = steps[w - 1] if 0 <= w - 1 < len(steps) else {}
            else:
                base = self.baseline().get((r, J(self.page_of(S, at))))
                if base and J(norm((S[at] or {}).get(r))) in base:
                    return {"cls": "static", "aux": aux, "why": "进页后读出的值等于基线"}
                return {"cls": "offview", "aux": aux, "writer": None, "cross": True, "why": "进页 / 离开后第一次读出，不同于基线"}
        lv = self.leaves_between(S, steps, w, at)
        if lv:
            cross = True
        echo = self.is_echo(wst, ser[w - 1], ser[w])
        if cross:
            cls = "persist" if echo else "derived"
        else:
            cls = "echo" if echo else "derived"
        return {
            "cls": cls, "aux": aux, "writer": w, "writer_op": wst.get("op"), "cross": cross, "leave": lv[:3],
            "why": ("回显输入后离开再读回" if echo else "处理结果，离开后读") if cross else ("同视图紧接着读回本步字面量" if echo else "处理结果"),
        }

    STRUCT_OPS = ("re", "len_eq", "len_chars", "len_lines", "len_items")

    def is_random(self, path, tid=None, at=None):
        r = root(path)
        if r in set(self.tc.get("random_fields") or []) | set(self.tc.get("heldout_random_fields") or []):
            return True
        if tid is None or at is None:
            return False
        R = self.runs(tid) or []
        if len(R) < 2:
            return False
        k = int(at)
        vs = [J(get_path(S[k], path)) for S in R if 0 <= k < len(S) and isinstance(S[k], dict)]
        return len(vs) >= 2 and len(set(vs)) > 1

    def is_full(self, x, tt=None, signed=None, tid=None):
        op = x.get("op") or "eq"
        if op in self.STRUCT_OPS and x.get("path") and _oc().assert_strength(x, tt, signed) == "strong" and self.is_random(x["path"], tid, x.get("at")):
            return True
        if op not in (self.full_ops | {"multiset", "set", "prefix"}):
            return False
        if _oc().assert_strength(x, tt, signed) == "strong":
            return True
        try:
            import aux_mislabel as _AM
            return _AM.empty_eq_ok(x, self.byid.get(tid) if tid else None, self) is True
        except Exception:
            return False

    def analyze(self, t):
        runs = self.runs(t["id"])
        S = runs[0] if runs else []
        steps = t.get("clean_steps") or []
        rows = []
        signed = any(sp.get("signed") for sp in t.get("logic_spec") or []) if t.get("logic_spec") else None
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"):
                continue
            if tt.get("heldout_property"):
                for x in tt.get("logic") or []:
                    if _oc().assert_strength(x, tt, signed) != "strong":
                        continue
                    if x.get("kind") in (None, "value") and x.get("path") and self.assertable(x["path"]):
                        rows.append({
                            "cls": "property", "aux": False, "writer": None, "cross": False,
                            "why": "性质断言 %s" % tt["heldout_property"],
                            "test": tt.get("id"), "path": x["path"], "at": x.get("at"), "op": x.get("op") or "eq",
                        })
                continue
            for x in tt.get("logic") or []:
                if x.get("kind") not in (None, "value") or not x.get("path"):
                    continue
                if not self.is_full(x, tt, signed, t["id"]):
                    continue
                c = self.classify(S, steps, x["path"], x.get("at", 1)) if S else {"cls": "unknown"}
                rows.append(dict(c, test=tt.get("id"), path=x["path"], at=x.get("at"), op=x.get("op") or "eq"))
        subst = [r for r in rows if r["cls"] in SUBST and not r.get("aux")]
        cnt = collections.Counter("aux" if (r.get("aux") and r["cls"] in SUBST) else r["cls"] for r in rows)
        lw = None
        wrote = False
        for k, st in enumerate(steps, 1):
            op = st.get("op")
            if self.is_leave(st) or op in self.entry or op in self.filler:
                if wrote:
                    lw = k
                    break
            else:
                wrote = True
        for r in subst:
            if not r.get("cross") and lw is not None and isinstance(r.get("at"), int) and r["at"] >= lw:
                r["cross_after_leave"] = lw
        n_pin = sum(
            1 for tt in (t.get("tests") or []) if tt.get("rt") not in ("setup", "void")
            for x in (tt.get("logic") or []) if isinstance(x, dict) and x.get("kind") == "pin"
        )
        return {
            "no_gt": not S, "rows": rows, "n_full": len(rows), "counts": dict(cnt),
            **({"n_pin": n_pin} if n_pin else {}),
            "has_subst": (bool(subst) if S else None),
            "cross_subst": any(r.get("cross") or r.get("cross_after_leave") for r in subst),
            "writers": sorted({r["writer"] for r in subst if r.get("writer")}),
            "subst_example": [(r["test"], r["path"], r["at"], r["cls"]) for r in subst[:3]],
        }

    def d5(self, t, an=None):
        an = an or self.analyze(t)
        runs = self.runs(t["id"])
        S = runs[0] if runs else []
        if not S:
            return {"n": 0, "n_strong": 0, "candidates": [], "strong_types": []}
        steps = t.get("clean_steps") or []
        n = len(steps)
        c = []
        robust = is_robust(t)
        full = [r for r in an["rows"] if r["cls"] not in ("shell", "unknown")]
        def st_(k):
            return S[k] if 0 <= k < len(S) else None
        def tied_at(k, fields=None):
            return any(int(r.get("at") or 0) >= k and (fields is None or root(r["path"]) in fields) for r in full)
        def page_visit_start(k):
            pg = self.page_of(S, k)
            k0 = k
            while k0 > 0 and self.page_of(S, k0 - 1) == pg:
                k0 -= 1
            return k0
        lits_all = " || ".join(ws(x) for s_ in steps for x in self.own_literals(s_)[0])
        for k in range(1, n + 1):
            st = steps[k - 1]
            a = st.get("args") or {}
            s0, s1 = st_(k - 1), st_(k)
            if s1 is None:
                break
            dk = self.delta(s0, s1)
            hay = [ws(x) for f in dk for x in leaves((s1 or {}).get(f)) if isinstance(x, str)]
            hay_all = [ws(x) for f, v in (s1 or {}).items() if not f.startswith("_") and f not in self.volatile for x in leaves(v) if isinstance(x, str)]
            for key in self.free_keys(st):
                v = a.get(key)
                if not isinstance(v, str):
                    continue
                cb0 = (s0 or {}).get(self.clip_field)
                L = ws(v.replace("$CLIP", cb0 if isinstance(cb0, str) else ""))
                if len(L) < 16 or any(L in h for h in hay_all):
                    continue
                pre = L[:max(12, len(L) // 2)]
                if any(pre in h for h in hay):
                    c.append({
                        "type": "input_truncated", "step": k, "op": st.get("op"),
                        "strength": "strong" if tied_at(k, dk or None) else "weak",
                        "evidence": {"input": short(L, 100), "gt_snippet": short(next((h for h in hay if pre in h), ""), 160)},
                    })
            if self.is_copy(st) and s1 is not None and self.clip_field in s1:
                cb0, cb1 = (s0 or {}).get(self.clip_field), s1.get(self.clip_field)
                later_paste = any(self.is_paste(steps[j - 1]) for j in range(k + 1, n + 1))
                others = [ws(x) for f, v in s1.items() if f != self.clip_field and not f.startswith("_") and f not in self.volatile for x in leaves(v) if isinstance(x, str)]
                if same(cb0, cb1) and isinstance(cb1, str) and not any(ws(cb1) and ws(cb1) in o for o in others):
                    c.append({
                        "type": "copy_no_effect", "step": k, "op": st.get("op"),
                        "strength": "strong" if later_paste and tied_at(k) else "weak",
                        "evidence": {"clipboard_before_after": short(cb1, 120), "later_paste": later_paste},
                    })
                k0 = page_visit_start(k)
                outs = set()
                for j in range(k0 + 1, k):
                    if self.is_transform(steps[j - 1]):
                        outs |= {f for f in self.delta(st_(j - 1), st_(j)) if f != self.clip_field and not self.is_aux(f) and isinstance(s1.get(f), str) and ws(s1.get(f))}
                if outs and same(cb0, cb1) and not any(same(s1.get(f), cb1) or ws(cb1 or "") in ws(s1.get(f)) for f in outs):
                    c.append({
                        "type": "copy_not_result", "step": k, "op": st.get("op"),
                        "strength": "strong" if later_paste else "weak",
                        "evidence": {"clipboard": short(cb1, 80), "page_results": {f: short(s1.get(f), 80) for f in sorted(outs)[:3]}, "later_paste": later_paste},
                    })
            if self.is_transform(st) and not re.search(r"(?i)clear|delete|remove|reset|cut|empty|清空|清除|删除|重置", J(st)) and self.page_of(S, k - 1) == self.page_of(S, k) and all(same((s0 or {}).get(f), s1.get(f)) for f in self.scope_fields):
                k0 = page_visit_start(k - 1)
                ent = st_(k0)
                ck = self.cell(st)
                if ent is not None and k0 < k - 1 and any(self.cell(steps[j - 1]) == ck for j in range(k0 + 1, k)):
                    for f in dk:
                        if f == self.clip_field or f not in ent:
                            continue
                        b, a1 = (s0 or {}).get(f), s1.get(f)
                        looks_empty = is_empty(a1) or (isinstance(a1, str) and isinstance(b, str) and len(ws(b)) > len(ws(a1)) and ws(b).startswith(ws(a1)))
                        if looks_empty and same(a1, ent.get(f)) and not same(b, ent.get(f)) and tied_at(k, {f}):
                            c.append({
                                "type": "result_cleared", "step": k, "op": st.get("op"), "strength": "strong",
                                "evidence": {"field": f, "before": short(b, 120), "after_eq_page_entry": short(a1, 120), "args": short(a, 60)},
                            })
        for r in full:
            if r["cls"] in ("derived", "offview") and not robust and r.get("writer"):
                w = steps[r["writer"] - 1] if 0 < r["writer"] <= n else {}
                if self.is_transform(w) and not re.search(r"(?i)clear|delete|remove|reset|cut|empty", J(w)) and is_empty(get_path(st_(int(r["at"])), r["path"])):
                    c.append({
                        "type": "empty_output", "step": r["writer"], "op": w.get("op"), "strength": "strong",
                        "evidence": {"test": r["test"], "path": r["path"], "at": r["at"]},
                    })
        for r in full:
            if root(r["path"]) in self.weird_ok or robust:
                continue
            gv = get_path(st_(int(r.get("at") or 0)), r["path"])
            for s_ in [x for x in leaves(gv) if isinstance(x, str) and "\x00" not in x and not re.match(r"^\W{0,2}(PNG|GIF8|JFIF|%PDF)", x)]:
                for rx, why in WEIRD:
                    m = rx.search(s_)
                    if m and m.group(0).strip() not in lits_all:
                        c.append({
                            "type": "weird_string", "step": r["at"], "op": None, "strength": "strong",
                            "evidence": {"test": r["test"], "path": r["path"], "why": why, "snippet": short(s_[max(0, m.start() - 40): m.end() + 40], 120)},
                        })
            if r["cls"] in ("echo", "persist", "static") and r.get("writer"):
                pool = self.own_literals(steps[r["writer"] - 1] if 0 < r["writer"] <= n else {})[0]
                for s_ in [x for x in leaves(gv) if isinstance(x, str)]:
                    hit = False
                    for L in pool:
                        Lw = ws(L)
                        pre = Lw[:max(12, (2 * len(Lw)) // 3)]
                        sib = any(ws(L2) != Lw and ws(L2) in ws(s_) and ws(L2)[:12] == Lw[:12] for L2 in pool)
                        if len(Lw) >= 18 and Lw not in ws(s_) and pre in ws(s_) and not sib:
                            c.append({
                                "type": "truncated_in_assert", "step": r["at"], "op": None, "strength": "strong",
                                "evidence": {"test": r["test"], "path": r["path"], "input": short(L, 80), "gt": short(s_, 160)},
                            })
                            hit = True
                            break
                    if hit:
                        break
        if len(runs) >= 2:
            R2 = runs[1]
            for r in full:
                k = int(r.get("at") or 0)
                if r.get("op") in self.STRUCT_OPS:
                    continue
                if k < len(R2):
                    v1, v2 = get_path(st_(k), r["path"]), get_path(R2[k], r["path"])
                    if r.get("op") == "set_eq" and isinstance(v1, list) and isinstance(v2, list):
                        v1, v2 = sorted(map(J, norm(v1))), sorted(map(J, norm(v2)))
                    if not same(v1, v2):
                        c.append({
                            "type": "gt_unstable", "step": k, "op": None, "strength": "strong",
                            "evidence": {"test": r["test"], "path": r["path"], "run1": short(v1, 80), "run2": short(v2, 80)},
                        })
        want = set(cfg(self.tc, "heldout_d5_strong_types") or [])
        for x in c:
            if x["strength"] == "strong" and x["type"] not in want:
                x["strength"] = "weak"
        seen = set()
        out = []
        for x in c:
            key = (x["type"], x["step"], J(x["evidence"])[:200])
            if key not in seen:
                seen.add(key)
                out.append(x)
        strong = [x for x in out if x["strength"] == "strong"]
        return {"n": len(out), "n_strong": len(strong), "strong_types": sorted({x["type"] for x in strong}), "candidates": out[:12]}

    def demo_occ(self):
        if getattr(self, "_occ", None) is not None:
            return self._occ
        ids = sorted({x for pg in (self.cat.get("pages") or {}).values() for x in pg.get("main_tasks") or []})
        occ = collections.defaultdict(list)
        for tid in ids:
            t = self.byid.get(tid)
            runs = self.runs(tid) if t else []
            if not runs:
                continue
            S = runs[0]
            R2 = runs[1] if len(runs) >= 2 else None
            steps = t.get("clean_steps") or []
            for k in range(1, min(len(steps), len(S) - 1) + 1):
                st = steps[k - 1]
                s0, s1 = S[k - 1], S[k]
                pg = (s1 or {}).get(self.page_field) or "_app"
                if self.scope is not None and not self.scope.page_in(pg):
                    self.occ_out[(pg, self.cell(st))] += 1
                    continue
                d = self.delta(s0, s1)
                if R2 is not None and k < len(R2):
                    d &= self.delta(R2[k - 1], R2[k])
                d_eff = {f for f in d if not self.is_aux(f)}
                echo_f = {f for f in d_eff if self.is_echo(st, (s0 or {}).get(f), (s1 or {}).get(f))}
                occ[(pg, self.cell(st))].append({
                    "eff": tuple(sorted(d_eff - echo_f)),
                    "echo": tuple(sorted(echo_f)),
                    "aux_only": bool(d) and not d_eff,
                    "shell": self.shell_changed(s0, s1),
                    "nav": not same((s0 or {}).get(self.page_field), (s1 or {}).get(self.page_field)),
                    "task": tid, "step": k, "st": st, "hc": HC.ctl_key(st),
                })
        self._occ = occ
        return occ

    PROBE_CLASSES = ("effect", "untestable", "entry", "lifecycle", "input", "setting")

    def probe_class(self):
        if getattr(self, "_pclass", None) is not None:
            return self._pclass
        out, invalid = {}, []
        try:
            import gate_approvals as GA
            for k, v in ((GA.load(self.app) or {}).get("heldout_cell_class") or {}).items():
                ok, dec = GA.decision_ok(v)
                cls = (v or {}).get("class") if isinstance(v, dict) else None
                if ok and cls in self.PROBE_CLASSES:
                    out[str(k)] = {"class": cls, "src": "approval", "decision": dec, "reason": (v or {}).get("reason")}
                else:
                    invalid.append({"key": k, "why": "decision 缺 / 不存在" if not ok else "class 不认识: %r" % (cls,)})
        except Exception as e:
            invalid.append({"key": None, "why": "读 gate_approvals 出错 %r" % (e,)})
        if str(cfg(self.tc, "heldout_probe_class") or "ruling") == "ruling":
            G = jload(os.path.join(self.app, "logs", "showcase", "gaps.json"), {}) or {}
            G = G.get("gaps", G) if isinstance(G, dict) else {}
            try:
                import gate_approvals as GA
                dex = GA.decision_exists
            except Exception:
                dex = lambda d: False
            for gid, g in (G.items() if isinstance(G, dict) else []):
                if not isinstance(g, dict) or g.get("type") != "cell":
                    continue
                tg = g.get("target") or {}
                u = tg.get("unit")
                hist = tg.get("conclusion_history")
                if not u or not hist or not isinstance(hist, list) or tg.get("conclusion") in (None, "effect"):
                    continue
                last = hist[-1] if isinstance(hist[-1], dict) else {}
                m = re.search(r"standards/[^\s()（）,，;；]+?\.md", str(last.get("decision") or ""))
                if not (m and dex(m.group(0))):
                    continue
                if str(u) in out:
                    continue
                out[str(u)] = {"class": "untestable", "src": "ruling", "decision": m.group(0), "conclusion": tg.get("conclusion"), "gap": gid}
        self._pclass = out
        self._pclass_invalid = invalid
        return out

    def probe_class_of(self, pg, cl):
        P = self.probe_class()
        if not P:
            return None
        base = str(pg).split("@")[0]
        for c in dict.fromkeys((cl, UK.coarse(cl), UK.control(cl))):
            for k in (UK.key(pg, c), UK.key(base, c), UK.key("*", c), c):
                if k in P:
                    return dict(P[k], key=k)
        return None

    def units(self):
        if getattr(self, "_units", None) is not None:
            return self._units
        occ = self.demo_occ()
        cells = {}
        for (pg, cl), L in occ.items():
            st0 = L[0]["st"]
            op = st0.get("op")
            sigs = collections.Counter(x["eff"] for x in L if x["eff"])
            if op in self.entry or op in self.filler:
                cls = "entry"
            elif self.is_lifecycle(st0):
                cls = "lifecycle"
            elif any(self.is_input(x["st"]) for x in L):
                cls = "input"
            elif all(x["nav"] for x in L):
                cls = "entry"
            elif sigs:
                cls = "effect"
            elif any(x["echo"] for x in L):
                cls = "setting"
            elif any(x["shell"] for x in L):
                cls = "entry"
            else:
                cls = "untestable"
            pcl = self.probe_class_of(pg, cl)
            demo_cls = cls
            if pcl and (pcl["src"] == "approval" or cls == "effect"):
                cls = pcl["class"]
            hcs = sorted({x["hc"] for x in L})
            cells[(pg, cl)] = {
                "page": pg, "cell": cl, "class": cls, "n_demo": len(L),
                "sig": list(sigs.most_common(1)[0][0]) if sigs else [],
                "hc": hcs, "aux_only": any(x["aux_only"] for x in L),
                "demo_example": "%s#%d" % (L[0]["task"], L[0]["step"]),
            }
            if pcl and cls != demo_cls:
                cells[(pg, cl)]["probe_class"] = {
                    "from": demo_cls, "to": cls, "src": pcl["src"],
                    "decision": pcl.get("decision"), "key": pcl.get("key"),
                    "conclusion": pcl.get("conclusion"),
                }
        mmin = int(cfg(self.tc, "heldout_merge_min_pages"))
        by = collections.defaultdict(list)
        for (pg, cl), c in cells.items():
            if c["class"] == "effect":
                by[(cl, tuple(c["sig"]))].append(pg)
        units, cell_unit, merges = {}, {}, []
        for (pg, cl), c in cells.items():
            if c["class"] == "effect":
                pages = sorted(set(by[(cl, tuple(c["sig"]))]))
                if len(pages) >= mmin:
                    uid = "merged::%s::%s" % (cl, "+".join(c["sig"]))
                    if uid not in units:
                        units[uid] = {"kind": "merged", "cell": cl, "sig": c["sig"], "pages": pages, "hc": c["hc"]}
                        merges.append(uid)
                else:
                    uid = "%s::%s" % (pg, cl)
                    units[uid] = {"kind": "cell", "cell": cl, "sig": c["sig"], "pages": [pg], "hc": c["hc"]}
                cell_unit[(pg, cl)] = uid
        live_pages = set()
        for (pg, cl), c in cells.items():
            if c["class"] == "input" and c["sig"]:
                uid = "%s::live" % pg
                live_pages.add(pg)
                units.setdefault(uid, {"kind": "live", "cell": "live", "sig": c["sig"], "pages": [pg], "hc": []})
                cell_unit[(pg, cl)] = uid
        for c in cells.values():
            if c["class"] == "untestable":
                pc_ = c.get("probe_class")
                c["untestable_kind"] = (
                    ("probe_ruling" if pc_["src"] == "ruling" else "approved_class") if pc_ else
                    "redundant_on_live_page" if c["page"] in live_pages else
                    ("aux_only_change" if c["aux_only"] else "no_observable_change")
                )
        self._units = {"cells": cells, "units": units, "cell_unit": cell_unit, "merges": merges, "live_pages": live_pages}
        return self._units

    def unit_of_step(self, t, i, S=None):
        U = self.units()
        st = (t.get("clean_steps") or [])[i]
        pg = self.step_page(t, i, S) or "_app"
        uid = U["cell_unit"].get((pg, self.cell(st)))
        if uid is None and self.is_input(st) and ("%s::live" % pg) in U["units"]:
            uid = "%s::live" % pg
        return pg, uid

    def tested_steps(self, t, an):
        out = {}
        if an is None or an.get("has_subst") is not False:
            for sp in t.get("logic_spec") or []:
                if not sp.get("signed", True):
                    continue
                for i in spec_steps(sp):
                    out.setdefault(i, "signed")
        for w in (an or {}).get("writers") or []:
            out[w - 1] = (out.get(w - 1, "") + "+lastwriter").lstrip("+")
        n = len(t.get("clean_steps") or [])
        return {i: v for i, v in out.items() if 0 <= i < n}


# ---- Quality auditor (strength, H1 render families, H2 shallow-after-void, H4 side-effects, struct-split, stub_calib) ----

class QualityAuditor:
    def __init__(self, ctx):
        self.ctx = ctx
        self.tc = ctx.tc
        self.app = ctx.app
        self.setting_ops = set(self.tc.get("setting_ops") or []) | set(self.tc.get("heldout_setting_ops") or []) | {"select", "check"}
        self.setting_fields = set(self.tc.get("heldout_setting_fields") or [])
        self.storage_decl = self.tc.get("heldout_storage_fields")
        self.fam_over = family_overrides(self.tc)
        self.render = render_families(self.tc)
        self.h1_ratio = float(self.tc.get("heldout_h1_min_ratio") or H1_MIN_RATIO)

    def signed(self, t):
        return any(sp.get("signed") for sp in t.get("logic_spec") or []) if t.get("logic_spec") else None

    def is_setting_root(self, r):
        return r in self.setting_fields or bool(SETTING_RX.search(r or ""))

    def setting_readback(self, t, row):
        r = root(row.get("path"))
        if not self.is_setting_root(r):
            return False
        w = row.get("writer")
        steps = t.get("clean_steps") or []
        wop = str((steps[w - 1] if w and 0 < w <= len(steps) else {}).get("op") or "")
        if not (wop in self.setting_ops or "setting" in wop.lower() or w is None):
            return False
        if w and not is_open_op(self.tc, wop) and readback_distance(self.tc, steps, w, row.get("at")):
            return False
        w0 = reopen_source(self.tc, steps, w, self.setting_ops)
        if w0 and readback_distance(self.tc, steps, w0, row.get("at")):
            return False
        try:
            import aux_mislabel as _AM
            if _AM.display_changed(self.ctx, t, row.get("path"), row.get("at")):
                return False
        except Exception:
            pass
        return True

    def scoring_asserts(self, t):
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"):
                continue
            for i, x in enumerate(tt.get("logic") or []):
                yield tt, i, x

    def strength(self, t):
        sg = self.signed(t)
        c = collections.Counter()
        lint = []
        alone = []
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"):
                continue
            lg = tt.get("logic") or []
            for x in lg:
                c[OC().assert_strength(x, tt, sg)] += 1
                for m in OC().assert_lint(x):
                    lint.append("%s: %s(%s %s)" % (tt.get("id"), m, x.get("path"), x.get("op")))
            if any(x.get("op") == "unchanged" for x in lg) and not any(OC().assert_strength(x, tt, sg) == "strong" for x in lg):
                alone.append(tt.get("id"))
        n = c["strong"] + c["weak"]
        return {
            "strong": c["strong"], "weak": c["weak"], "uncounted": c["uncounted"],
            "weak_ratio": (c["weak"] / n) if n else 0.0, "lint": lint, "unchanged_alone": alone,
        }

    def h2(self, t, an):
        if an.get("no_gt"):
            return None
        subst = [r for r in an["rows"] if r["cls"] in SUBST and not r.get("aux")]
        eff = [r for r in subst if r["cls"] == "property" or not self.setting_readback(t, r)]
        if eff:
            return None
        void = [tt["id"] for tt in t.get("tests") or [] if tt.get("rt") == "void"]
        kinds = dict(collections.Counter("setting_readback" if (r in subst) else ("aux" if r.get("aux") else r["cls"]) for r in an["rows"]))
        if void:
            return (
                "H2_shallow_after_void",
                "H2: %d 条 test 被 void(%s)后，剩下的计分断言只有设置读回 / 回显 / 静态 / 弱断言(%s) — 补实质断言或移出"
                % (len(void), void[:4], kinds),
            )
        if subst:
            return (
                "setting_only",
                "实质断言全是设置读回(%d 条)，没有效果断言 — 在受影响的地方补效果断言" % len(subst),
            )
        return None

    def storage_fields(self):
        if isinstance(self.storage_decl, list):
            return set(self.storage_decl), True
        return None, False

    def is_storage(self, f):
        decl, ok = self.storage_fields()
        return (f in decl) if ok else bool(STORAGE_RX.search(f or ""))

    def h4(self, t):
        ctx = self.ctx
        runs = ctx.runs(t["id"])
        if not runs:
            return {"uncovered": [], "storage": None, "no_gt": True}
        S = runs[0]
        R2 = runs[1] if len(runs) >= 2 else None
        steps = t.get("clean_steps") or []
        cov = collections.defaultdict(list)
        for tt, i, x in self.scoring_asserts(t):
            if x.get("path"):
                cov[root(x["path"])].append(int(x.get("at") or 0))
        unc = []
        changed_storage = set()
        for k in range(1, min(len(steps), len(S) - 1) + 1):
            st = steps[k - 1]
            if ctx.is_input(st) or ctx.is_leave(st) or st.get("op") in ctx.entry or st.get("op") in ctx.filler or ctx.is_lifecycle(st):
                continue
            d = ctx.delta(S[k - 1], S[k])
            if R2 is not None and k < len(R2):
                d &= ctx.delta(R2[k - 1], R2[k])
            d = {f for f in d if not ctx.is_aux(f) and f not in set(ctx.scope_fields) and not ctx.is_echo(st, (S[k - 1] or {}).get(f), (S[k] or {}).get(f))}
            if not d:
                continue
            changed_storage |= {f for f in d if self.is_storage(f)}
            if not any(a >= k for f in d for a in cov.get(f, [])):
                unc.append({"step": k, "op": st.get("op"), "fields": sorted(d)[:6]})
        sto = None
        if changed_storage and not any(self.is_storage(f) for f in cov) and cov:
            decl, ok = self.storage_fields()
            sto = {"fields": sorted(changed_storage), "declared": ok, "asserted": sorted(cov)[:6]}
        return {"uncovered": unc, "storage": sto}

    def struct_split_pending(self, t):
        try:
            import split_struct as SS
        except Exception as e:
            return [{"error": "split_struct 不可用: %s" % e}]
        runs = self.ctx.runs(t["id"])
        if not runs:
            return []
        if self.tc.get("struct_split") is False:
            return []
        lp = [x for x in (self.tc.get("struct_split_list_paths") or [])]
        out = []
        dfil = SS.dict_filter_of(self.tc)
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"):
                continue
            for i, x in enumerate(tt.get("logic") or []):
                if x.get("_split_from"):
                    continue
                n, st = SS.split_assert(x, runs, lp, dfil)
                if n:
                    out.append({"test": tt.get("id"), "idx": i, "path": x.get("path"), "status": st})
        return out

    def family_of(self, x):
        return family_of_path(x.get("path"), x.get("value"), self.tc, self.ctx.aux, self.fam_over)

    def family_dist(self, tasks):
        c = collections.Counter()
        ex = collections.defaultdict(list)
        for t in tasks:
            for tt, i, x in self.scoring_asserts(t):
                if x.get("kind") not in (None, "value") or not x.get("path") or not self.ctx.assertable(x["path"]):
                    continue
                if OC().assert_strength(x, tt) == "uncounted":
                    continue
                f = self.family_of(x)
                c[f] += 1
                if len(ex[f]) < 3 and x.get("path") not in ex[f]:
                    ex[f].append(x.get("path"))
        n = sum(c.values())
        return {"n": n, "count": dict(c), "share": {f: round(k / n, 4) for f, k in c.items()} if n else {}, "examples": dict(ex)}

    def task_issues(self, t, an=None):
        out = []
        an = an or self.ctx.analyze(t)
        stv = self.strength(t)
        for m in stv["lint"]:
            out.append(("lint_error", "assertion lint: " + m, True))
        for tid in stv["unchanged_alone"]:
            out.append(("unchanged_alone", "%s: unchanged 是弱断言，同 test 必须另有强断言" % tid, True))
        if stv["weak"] + stv["strong"] and stv["weak_ratio"] > WEAK_TASK_WARN:
            out.append(("weak_task", "单题弱断言 %d/%d = %.0f%% > 30%%(只告警)" % (stv["weak"], stv["weak"] + stv["strong"], 100 * stv["weak_ratio"]), False))
        h2 = self.h2(t, an)
        if h2:
            out.append((h2[0], h2[1], True))
        h4 = self.h4(t)
        if h4["uncovered"]:
            out.append((
                "H4_side_effect",
                "H4: %d 步有可观察副作用但整题没有断言覆盖(例 第 %d 步 %s → %s)"
                % (len(h4["uncovered"]), h4["uncovered"][0]["step"], h4["uncovered"][0]["op"], h4["uncovered"][0]["fields"]),
                False,
            ))
        if h4.get("storage"):
            s_ = h4["storage"]
            out.append((
                "H4_storage",
                "H4: 题改了存储侧字段 %s，只断言了 %s，没有存储侧断言%s"
                % (s_["fields"], s_["asserted"], "" if s_["declared"] else "(存储字段按名字推断)"),
                False,
            ))
        sp = self.struct_split_pending(t)
        if sp:
            out.append((
                "struct_split_pending",
                "%d 条整结构断言有未改动的键 / 项，冻结前请运行 split-struct (montage-forge heldout gen split-struct --apply)(例 %s %s)"
                % (len(sp), sp[0].get("path"), sp[0].get("status")),
                True,
            ))
        return out, {"strength": {k: stv[k] for k in ("strong", "weak", "uncounted")}, "h4": h4, "struct_split": sp}

    def set_issues(self, H, H_all=None):
        f = []
        rep = {}
        def ratio(ts):
            s = w = 0
            for t in ts:
                x = self.strength(t)
                s += x["strong"]
                w += x["weak"]
            return {"strong": s, "weak": w, "ratio": round(w / (s + w), 4) if s + w else 0.0}
        rep["weak_all"] = ratio(H)
        if H and rep["weak_all"]["strong"] + rep["weak_all"]["weak"] and rep["weak_all"]["ratio"] > WEAK_SET_MAX:
            f.append("[weak_ratio] 弱断言占计分断言 %d/%d = %.1f%% > 20%%" % (
                rep["weak_all"]["weak"], rep["weak_all"]["strong"] + rep["weak_all"]["weak"], 100 * rep["weak_all"]["ratio"]))
        shown = [t for t in self.ctx.L if isinstance(t, dict) and t.get("id") and not OC().is_heldout_task(t) and not t.get("nonscoring") and not t.get("inj_of")]
        if getattr(self.ctx, "scope", None) is not None:
            shown = [t for t in shown if self.ctx.task_in_scope(t)]
        ds, dh = self.family_dist(shown), self.family_dist(H)
        wv = jload(os.path.join(self.app, "logs", "heldout_quota_waiver.json"), {}) or {}
        miss = []
        waived = []
        short_map = {}
        for fam in self.render:
            sh = ds["share"].get(fam, 0.0)
            if sh < H1_SHOWN_MIN:
                continue
            k = h1_shortfall(sh, dh["count"].get(fam, 0), dh["n"], self.h1_ratio)
            short_map[fam] = {
                "shown_share": sh, "heldout_share": dh["share"].get(fam, 0.0),
                "min_share": round(sh * self.h1_ratio, 4),
                "heldout_count": dh["count"].get(fam, 0), "need_more": k,
            }
            if k:
                w = wv.get("h1:" + fam)
                if isinstance(w, dict) and len(str(w.get("reason") or "")) >= 20 and (w.get("evidence") or w.get("attempts")):
                    waived.append(fam)
                else:
                    miss.append(fam)
        rep["H1"] = {
            "shown": ds, "heldout": dh, "render_families": self.render, "missing": miss, "waived": waived,
            "shortfall": short_map, "min_ratio": self.h1_ratio,
            "gap": {fam: round(ds["share"].get(fam, 0.0) - dh["share"].get(fam, 0.0), 4) for fam in sorted(set(ds["share"]) | set(dh["share"]))},
        }
        if miss:
            f.append(
                "[H1_family] 展示题里占比 ≥5%% 的渲染类字段族，held-out 占比低于展示占比的 %.0f%%: %s — 补这类字段的断言(本题操作引起变化的才算实质；豁免键 h1:<族>)"
                % (100 * self.h1_ratio, [
                    "%s(%s: 展示 %.1f%% / held-out %.1f%%，还差 %s 条)"
                    % (m, FAMILY_ZH.get(m, m), 100 * short_map[m]["shown_share"], 100 * short_map[m]["heldout_share"], short_map[m]["need_more"])
                    for m in miss
                ])
            )
        if self.tc.get("heldout_stub_calib", True):
            fs, rep["stub_calib"] = stub_issues(self, H)
            f += fs
        return f, rep


# ---- Helpers, task issues & main held-out gate ----

def is_robust(t):
    return t.get("heldout_category") == "robust" or t.get("robust") is True or t.get("heldout_type") == "robust" or t.get("heldout_kind") == "robust"


def spec_steps(sp):
    idx = list(sp.get("steps") or []) + list(sp.get("drop") or [])
    for b in sp.get("blocks") or []:
        if isinstance(b, (list, tuple)) and len(b) == 2 and all(isinstance(x, int) for x in b):
            idx += list(range(b[0], b[1] + 1))
        elif isinstance(b, (list, tuple)):
            idx += [x for x in b if isinstance(x, int)]
    for k in ("step", "target"):
        if isinstance(sp.get(k), int):
            idx.append(sp[k])
    return sorted(set(i for i in idx if isinstance(i, int)))


def anchor_of(t, tc=None):
    for k in cfg(tc, "heldout_anchor_keys") or ["twin_of"]:
        if t.get(k):
            return t[k]
    return None


def load_reviews(app, tc):
    p = os.path.join(app, cfg(tc, "heldout_llm_review"))
    recs = {}
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if not isinstance(r, dict) or not r.get("id"):
                continue
            if "verdict" in r or r["id"] not in recs:
                recs[r["id"]] = r
            else:
                recs[r["id"]] = dict(recs[r["id"]], **{k: v for k, v in r.items() if k != "id"})
    rs = jload(os.path.join(app, cfg(tc, "heldout_llm_review_resolved")), {}) or {}
    return recs, (rs if isinstance(rs, dict) else {}), os.path.exists(p)


def review_status(t, recs, resolved):
    r = recs.get(t["id"])
    if not r or "verdict" not in r:
        return "missing", "没有审题记录"
    if r.get("task_sha") and r["task_sha"] != task_sha(t):
        return "stale", "审题后任务改过(task_sha %s ≠ %s)，要重审" % (r["task_sha"], task_sha(t))
    bad = []
    if str(r.get("verdict")).lower() == "delete":
        bad.append("verdict=delete(%s)" % short(r.get("verdict_reason") or "", 60))
    if str(r.get("gt_ok")).lower() != "ok":
        bad.append("gt_ok=%s(%s)" % (r.get("gt_ok"), short(r.get("gt_reason") or "", 60)))
    if not bad:
        return "ok", ""
    res = resolved.get(t["id"]) if isinstance(resolved.get(t["id"]), dict) else ({"reason": resolved[t["id"]]} if isinstance(resolved.get(t["id"]), str) else None)
    if res and res.get("kind") == "override":
        import review_override as RO
        ok_, why_ = RO.validate(res, t, "heldout")
        return ("resolved", "; ".join(bad) + " [override]") if ok_ else ("blocked", "; ".join(bad) + " [override 不合法: %s]" % why_)
    if r.get("resolved") and len(str(r.get("resolution") or r.get("resolved_reason") or "")) >= 8:
        return "resolved", "; ".join(bad)
    if res and len(str(res.get("reason") or "")) >= 8:
        return "resolved", "; ".join(bad)
    return "blocked", "; ".join(bad)


def opportunities(ctx):
    U = ctx.units()
    cells = U["cells"]
    out = {}
    bypg = collections.defaultdict(list)
    for (pg, cl), c in cells.items():
        bypg[pg].append(c)
    for pg, L in sorted(bypg.items()):
        st = [c["cell"] for c in L if c["class"] not in ("entry", "lifecycle") and (c["cell"].split(":")[0] in ctx.setting_ops)]
        if len(set(st)) >= 2 and "A" not in out:
            out["A"] = "页 %s: %s" % (pg, sorted(set(st))[:3])
        eff = [c for c in L if c["class"] == "effect"]
        for i in range(len(eff)):
            for j in range(i + 1, len(eff)):
                if set(eff[i]["sig"]) & set(eff[j]["sig"]) and "B" not in out:
                    out["B"] = "页 %s: %s / %s 都改 %s" % (pg, eff[i]["cell"], eff[j]["cell"], sorted(set(eff[i]["sig"]) & set(eff[j]["sig"]))[:2])
    lifes = set(ctx.cat.get("lifecycle") or [])
    if lifes & {"undo", "redo"}:
        out["C"] = "演示过 %s" % sorted(lifes & {"undo", "redo"})
    else:
        cnt = collections.Counter()
        for (pg, cl), L in ctx.demo_occ().items():
            for tid, n in collections.Counter(x["task"] for x in L if x["eff"]).items():
                if n >= 2 and cells.get((pg, cl), {}).get("class") == "effect":
                    cnt[(pg, cl, tid)] = n
        if cnt:
            k = cnt.most_common(1)[0][0]
            out["C"] = "演示 %s 里页 %s 的 %s 做了 %d 次" % (k[2], k[0], k[1], cnt[k])
    if any(u["kind"] in ("cell", "merged", "live") for u in U["units"].values()):
        out["D"] = "%d 个有效果的功能" % len(U["units"])
    if lifes:
        out["E"] = "演示过 %s" % sorted(lifes)
    ids = sorted({x for pg in (ctx.cat.get("pages") or {}).values() for x in pg.get("main_tasks") or []})
    has_copy = has_paste = None
    for tid in ids:
        S_ = ((ctx.runs(tid) or [[]])[0]) if ctx.scope is not None else None
        for k_, s_ in enumerate((ctx.byid.get(tid) or {}).get("clean_steps") or []):
            if S_ is not None and not ctx.scope.page_in(ctx.page_of(S_, k_ + 1) or "_app"):
                continue
            if has_copy is None and ctx.is_copy(s_):
                has_copy = tid
            if has_paste is None and ctx.is_paste(s_):
                has_paste = tid
    if has_copy and has_paste:
        out["F"] = "演示 %s 有复制、%s 有粘贴" % (has_copy, has_paste)
    return out


def _waiver_issues(app, tc, keys=None):
    try:
        import rules as RL
        ctx = RL.load(app, tc)
        if keys is not None:
            wv = jload(os.path.join(app, "logs", "heldout_quota_waiver.json"), {}) or {}
            ctx._wv = {k: v for k, v in wv.items() if k in set(keys)}
        return RL.waiver_issues(ctx)
    except Exception as e:
        return ["rules.waiver_issues 内部错误 %s: %s" % (type(e).__name__, e)]


def _canon_map(app):
    try:
        import canon as CN
        return CN.load(app)
    except Exception:
        return None


def task_issues(ctx, t, an=None, d5=None):
    f = []
    an = an or ctx.analyze(t)
    d5 = d5 or ctx.d5(t, an)
    if an.get("has_subst") is False:
        f.append("%s: [no_substantive] 没有实质断言(全部 %d 条全值断言是 回显 / 静态 / 壳子 / aux: %s)" % (t["id"], an["n_full"], an["counts"]))
    if d5["n_strong"]:
        ev = [x for x in d5["candidates"] if x["strength"] == "strong"][:1]
        f.append("%s: [gt_anomaly] D5 强 GT 异常 %s(例: %s)" % (t["id"], d5["strong_types"], short(J(ev[0]["evidence"]), 140) if ev else ""))
    mid_only = bool(t.get("heldout_dep_ids")) and all(ctx.dep_depth.get(d) == "mid" for d in t["heldout_dep_ids"])
    if t.get("heldout_scope") == "T" and an.get("has_subst") and not an.get("cross_subst") and not mid_only:
        f.append("%s: [T_no_crossview] T 题没有跨视图实质断言(写 → 离开 / 刷新 → 读端)" % t["id"])
    return f, an, d5


def heldout_gate(app, tasks, tc, std=None, waiver_issues_fn=None, write_ledger=True, cat=None, waiver=None):
    f = []
    H = [t for t in tasks if t.get("src") == "heldout" and not t.get("inj_of")]
    if hasattr(HC, "set_rules"):
        HC.set_rules(tc)
    ctx = AppCtx(app, tc, cat=cat, ledger=tasks)
    if waiver is None:
        wp = os.path.join(app, "logs", "heldout_quota_waiver.json")
        waiver = jload(wp, {}) or {}
    consumed = set()
    def W(k):
        if k in waiver:
            consumed.add(k)
            return True
        return False
    mp = int(cfg(tc, "heldout_min_points"))
    mv = int(cfg(tc, "heldout_min_valid"))
    per = {}
    an_of = {}
    QA = QualityAuditor(ctx)
    for t in H:
        fi = []
        if not t.get("logic_points"):
            fi.append("%s: held-out 无有效逻辑点(每题 ≥1 个签收点)" % t["id"])
        else:
            ns = sum(1 for s in t.get("logic_spec") or [] if s.get("signed"))
            if ns < mp:
                fi.append("%s: 真机成立的逻辑点条目 %d < %d(签收点)" % (t["id"], ns, mp))
        if t.get("chain") is True and not t.get("chain_verified"):
            fi.append("%s: 组合链没有逐段签收(probe_logic check --apply)" % t["id"])
        if (t.get("rt_summary") or {}).get("valid", 0) < mv:
            fi.append("%s: held-out 有效 test %d < %d" % (t["id"], (t.get("rt_summary") or {}).get("valid", 0), mv))
        for p, rp in (t.get("logic_probe") or {}).items():
            if not os.path.exists(os.path.join(app, rp)):
                fi.append("%s: 逻辑点 %s 回执 %s 不存在" % (t["id"], p, rp))
        if set(t.get("logic_points") or []) - set(t.get("logic_probe") or {}):
            fi.append("%s: 逻辑点 %s 没有 probe_logic 回执" % (t["id"], sorted(set(t.get("logic_points") or []) - set(t.get("logic_probe") or {}))))
        ms = t.get("mutant_summary") or {}
        if ms.get("logic_kill", 1 if ms.get("killing") else 0) < 1:
            fi.append("%s: 没有任何 test 杀死本任务逻辑点的对照趟(mutant_check)" % t["id"])
        hc = t.get("heldout_check") or {}
        if hc and hc.get("ok") is False:
            fi.append("%s: heldout_check 未通过" % t["id"])
        if t.get("realism_score") is None and tc.get("heldout_realism_gate"):
            fi.append("%s: 没有 LLM 真实度评审(heldout_check --llm)" % t["id"])
        ti, an, d5 = task_issues(ctx, t)
        fi += ti
        an_of[t["id"]] = an
        per[t["id"]] = {
            "issues": fi, "has_subst": an.get("has_subst"), "cross_subst": an.get("cross_subst"),
            "d5_strong": d5["strong_types"], "no_gt": an.get("no_gt"),
        }
        items, info = QA.task_issues(t, an)
        fi += ["%s: [%s] %s" % (t["id"], c, m) for c, m, b in items if b]
        rep_items = [(c, m) for c, m, b in items if not b]
        per[t["id"]]["quality"] = {
            "strength": info["strength"],
            "report": ["[%s] %s" % x for x in rep_items],
            "h4_uncovered": len(info["h4"].get("uncovered") or []),
            "struct_split": len(info["struct_split"]),
        }
        f += fi
    recs, resolved, have_file = load_reviews(app, tc)
    st_cnt = collections.Counter()
    blocked = []
    missing = []
    for t in H:
        s_, why = review_status(t, recs, resolved)
        st_cnt[s_] += 1
        per[t["id"]]["llm_review"] = s_
        if s_ == "blocked":
            blocked.append("%s(%s)" % (t["id"], why))
        elif s_ in ("missing", "stale"):
            missing.append("%s(%s)" % (t["id"], s_))
    if blocked:
        f.append("[llm_review] LLM 审题门: %d 题 verdict=delete 或 gt_ok≠ok 且未处理(人工复核后写 %s 或修题重审): %s" % (
            len(blocked), cfg(tc, "heldout_llm_review_resolved"), blocked[:8]))
    if missing and cfg(tc, "heldout_llm_review_required"):
        f.append("[llm_review] LLM 审题门: %d 题没有有效审题记录(%s；heldout_llm_review.py 只审未审过的题): %s" % (
            len(missing), "文件不存在" if not have_file else "缺 / 过期", missing[:8]))
    cat = ctx.cat
    U = ctx.units()
    kmerge = int(cfg(tc, "heldout_merge_tested_pages"))
    pages = set(cat.get("pages") or {})
    used_pages = collections.Counter(p for t in H for p in set(t.get("step_pages") or []))
    pmiss = sorted(p for p in pages if not used_pages.get(p) and not W("page:" + p))
    if pmiss:
        f.append("覆盖·用到(页): %d/%d 页没有 held-out 用到: %s" % (len(pmiss), len(pages), pmiss[:10]))
    used = collections.defaultdict(set)
    life_used = set()
    for t in H:
        sp = t.get("step_pages") or []
        for i, st in enumerate(t.get("clean_steps") or []):
            used[sp[i] if i < len(sp) else None].update(HC.step_cells(st))
            for name, specs in ctx.lops.items():
                if any(st.get("op") == x.get("op") and all((st.get("args") or {}).get(k) == v for k, v in (x.get("args") or {}).items())
                       for x in (specs if isinstance(specs, list) else [specs]) if isinstance(x, dict)):
                    life_used.add(name)
    cells = {(p, c) for p, pg in (cat.get("pages") or {}).items() for c in HC.page_cells(pg, tc)}
    d_only = (
        HC.deferred_only_cells(app, tasks, tc, ctx.page_field)
        if tc.get("heldout_deferred_exclude", True) is not False and HC.deferred_ids(app) else set()
    )
    d_only &= cells
    cells -= d_only
    groups = {}
    owner = collections.defaultdict(set)
    for (pg, cl), c in U["cells"].items():
        for hc in c["hc"]:
            owner[(pg, hc)].add(U["cell_unit"].get((pg, cl)) or "")
    for uid, u in U["units"].items():
        if u["kind"] != "merged":
            continue
        groups[uid] = {(p, hc) for p in u["pages"] for hc in u["hc"] if (p, hc) in cells and owner.get((p, hc)) == {uid}}
    relaxed = set().union(*groups.values()) if groups else set()
    cmiss = sorted(UK.key(*pc) for pc in cells if pc not in relaxed and pc[1] not in used[pc[0]] and not W("cell:" + UK.key(*pc)))
    gmiss = []
    for uid, g in groups.items():
        if not g:
            continue
        nu = len({p for p, hc in g if hc in used[p]})
        need = min(kmerge, len({p for p, _ in g}))
        if nu < need and not W("mech:" + U["units"][uid]["cell"]) and not W("mech:" + U["units"][uid]["cell"].split(":")[0]):
            gmiss.append("%s(%d/%d 页)" % (uid, nu, need))
    if cmiss:
        f.append("覆盖·用到(功能格): %d/%d 格没有 held-out 用到: %s" % (len(cmiss), len(cells), cmiss[:12]))
    if gmiss:
        f.append("覆盖·用到(跨页合并): %d 个合并功能用到的页数不够: %s" % (len(gmiss), gmiss[:8]))
    lmiss = sorted(x for x in cat.get("lifecycle") or [] if x not in life_used and not W("life:" + x))
    if lmiss:
        f.append("覆盖·用到(生命周期): %s 没有 held-out 用到" % lmiss)
    tested = collections.defaultdict(set)
    tested_pages = collections.defaultdict(set)
    used_units = set()
    tested_signed = collections.defaultdict(set)
    for t in H:
        an = an_of[t["id"]]
        S = (ctx.runs(t["id"]) or [[]])[0]
        ts = ctx.tested_steps(t, an)
        ev_steps = {i for sp_ in t.get("logic_spec") or [] if sp_.get("signed", True)
                    for i in (sp_.get("steps") or ([sp_["step"]] if "step" in sp_ else [])) if isinstance(i, int)}
        for i in range(len(t.get("clean_steps") or [])):
            pg, uid = ctx.unit_of_step(t, i, S)
            if not uid:
                continue
            used_units.add(uid)
            if i in ts:
                tested[uid].add(t["id"])
                tested_pages[uid].add(pg)
            if i in ev_steps:
                tested_signed[uid].add(t["id"])

    def is_hit(uid):
        u = U["units"][uid]
        if u["kind"] == "merged":
            return len(tested_pages.get(uid) or ()) >= min(kmerge, len(u["pages"]))
        return bool(tested.get(uid))

    tmin = float(cfg(tc, "heldout_tested_min"))
    allu = set(U["units"])
    hit_all = {u for u in allu if is_hit(u)}
    ex_ok = {}
    ex_bad = {}
    for uid in sorted(allu - hit_all):
        u = U["units"][uid]
        ks = (
            ["mech:" + u["cell"], "mech:" + u["cell"].split(":")[0]] if u["kind"] == "merged"
            else ["cell:" + UK.key(u["pages"][0], u["cell"])] + ["cell:" + UK.key(u["pages"][0], hc) for hc in u["hc"]]
        ) + ["untestable:" + uid]
        ks = [k for k in ks if k in waiver]
        if not ks:
            continue
        consumed.update(ks)
        ok_, why_ = waiver_evidence(waiver[ks[0]], app)
        (ex_ok if ok_ else ex_bad)[uid] = {
            "key": ks[0], "why": why_,
            "category": (waiver[ks[0]] or {}).get("category") if isinstance(waiver[ks[0]], dict) else None,
        }
    live = allu - set(ex_ok)
    hit = hit_all & live
    raw_rate = (len(hit_all) / len(allu)) if allu else None
    blanket = W("tested_coverage") and waiver_evidence(waiver.get("tested_coverage"), app)[0]
    if live and len(hit) / len(live) < tmin and not blanket:
        f.append(
            "覆盖·测到: %d/%d = %.0f%% < %.0f%%(分母已扣凭证据豁免的测不了 %d 项；原始测到率 %d/%d = %.0f%%；没测到的有效果功能: %s%s)"
            % (
                len(hit), len(live), 100.0 * len(hit) / len(live), tmin * 100, len(ex_ok),
                len(hit_all), len(allu), 100.0 * (raw_rate or 0), sorted(live - hit)[:12],
                ("；豁免缺证据不扣分母: %s" % sorted(ex_bad)[:6]) if ex_bad else "",
            )
        )
    tested_detail = {
        "raw_rate": round(raw_rate, 3) if raw_rate is not None else None,
        "raw": "%d/%d" % (len(hit_all), len(allu)),
        "exempt_with_evidence": ex_ok,
        "exempt_without_evidence": ex_bad,
        "deducted_rate": round(len(hit) / len(live), 3) if live else None,
        "deducted": "%d/%d" % (len(hit), len(live)),
    }
    pages_eff = {u["pages"][0] for uid, u in U["units"].items() if u["kind"] in ("cell", "live") and uid in live}
    pages_hit = {p for uid in hit for p in tested_pages.get(uid) or ()}
    pg_untested = sorted(p for p in pages_eff - pages_hit if not W("page:" + p))
    if pg_untested:
        f.append("覆盖·每页测到: %d/%d 个有效果的页面没有任何功能被测到: %s" % (len(pg_untested), len(pages_eff), pg_untested[:10]))
    cap = max(float(cfg(tc, "heldout_cell_share_max")), 2.0 / max(1, len(live)))
    hot = {
        u: "%d题=%.0f%%" % (len(tested_signed[u]), 100.0 * len(tested_signed[u]) / len(H))
        for u in live if H and U["units"][u]["kind"] != "live" and len(tested_signed.get(u) or ()) / len(H) > cap
    }
    if hot and not W("evenness"):
        f.append("均匀门: 单个功能被测题数占比超过 %.0f%%: %s" % (cap * 100, dict(list(hot.items())[:8])))
    unt = [c for c in U["cells"].values() if c["class"] == "untestable"]
    cand = len(U["units"]) + len(unt)
    ushare = (len(unt) / cand) if cand else 0.0
    if ushare > float(cfg(tc, "heldout_untestable_max")) and cfg(tc, "heldout_untestable_gate") and not W("untestable_share"):
        f.append("测不了占比 %.0f%% > %.0f%%(先查驱动和字段分类)" % (ushare * 100, float(cfg(tc, "heldout_untestable_max")) * 100))
    sup = {"%s::%s" % (c["page"], c["cell"]) for c in U["cells"].values() if c.get("probe_class") and c["class"] != "effect"}
    uw = untestable_waived(waiver, len(U["units"]), superseded=sup)
    deps = cat.get("deps") or []
    dcov = set()
    dcov_strict = set()
    dcov_cross = set()
    for t in H:
        if t.get("heldout_scope") != "T":
            continue
        for d in t.get("heldout_dep_ids") or []:
            dcov.add(d)
            if an_of[t["id"]].get("cross_subst") or an_of[t["id"]].get("no_gt"):
                dcov_cross.add(d)
            if an_of[t["id"]].get("cross_subst") or an_of[t["id"]].get("no_gt") or (ctx.dep_depth.get(d) == "mid" and an_of[t["id"]].get("has_subst")):
                dcov_strict.add(d)
    dmiss = sorted(d["dep_id"] for d in deps if d["dep_id"] not in dcov_strict and not W("dep:" + d["dep_id"]))
    dled = {"total": len(deps), "covered_T": len(dcov), "covered_strict": len(dcov_strict), "missing": dmiss}
    CM = _canon_map(app) if deps else None
    if CM:
        import canon as CN
        cv = CN.cover(
            CM, [(d["dep_id"], d.get("class_id") or d["dep_id"], d.get("depth")) for d in deps],
            dcov_strict, dcov_cross, waived=lambda x: W("dep:" + x), canon_waived=lambda c: W("canon:" + c),
        )
        canon_miss = sorted(cv["missing"])
        reps = sorted(cv["rep"][c] for c in canon_miss)
        dled = {
            "mode": "canon", "total": len(cv["groups"]),
            "covered_T": sum(1 for c, ids in cv["groups"].items() if any(x in dcov for x in ids)),
            "covered_strict": len(cv["covered"]), "waived_canon": sorted(cv["waived"]), "missing": reps,
            "missing_canon": {cv["rep"][c]: c for c in canon_miss},
            "canon_members": {c: cv["groups"][c] for c in canon_miss},
            "rep_ok": {c: cv["rep_ok"][c] for c in canon_miss},
            "canon_of": {x: c for c, ids in cv["groups"].items() if len(ids) > 1 for x in ids},
            "mixed_depth": sorted(cv["mixed"]),
            "raw": {"total": len(deps), "covered_T": len(dcov), "covered_strict": len(dcov_strict), "missing_n": len(dmiss)},
            "canon_map": {"version": CM.get("version"), "ts": CM.get("ts"), "stale": CN.stale(app, CM)},
        }
        if canon_miss:
            f.append("深依赖(canon 类): %d/%d 个 canon 类没有带跨视图实质断言的 T 题(原始 %d/%d 条): %s" % (
                len(canon_miss), len(cv["groups"]), len(dmiss), len(deps), ["%s(%s)" % (c, cv["rep"][c]) for c in canon_miss[:10]]))
    elif dmiss:
        f.append("深依赖: %d/%d 条没有带跨视图实质断言的 T 题: %s" % (len(dmiss), len(deps), dmiss[:10]))
    opp = opportunities(ctx)
    signed_pts = collections.Counter(p for t in H for p in {s.get("point") for s in t.get("logic_spec") or [] if s.get("signed") and not s.get("heldout_role")})
    imiss = sorted(k for k in opp if not signed_pts.get(k) and not W(k))
    if imiss:
        f.append("交互类型: app 具备但没有签下题的类型 %s(机会: %s；豁免键 = 字母)" % (imiss, {k: opp[k] for k in imiss}))
    n = len(H)
    anc = collections.Counter(anchor_of(t, tc) for t in H)
    amax = float(cfg(tc, "heldout_anchor_max"))
    aover = {a: "%d题=%.0f%%" % (k, 100.0 * k / n) for a, k in anc.most_common() if a and n and k / n > amax}
    if aover:
        f.append("同锚占比: 同一 shown 锚题衍生的题 > %.0f%%: %s" % (amax * 100, dict(list(aover.items())[:6])))
    mt = int(cfg(tc, "heldout_min_tasks"))
    if n < mt:
        f.append("held-out %d < heldout_min_tasks %d" % (n, mt))
    pcap = cfg(tc, "heldout_page_cap")
    if isinstance(pcap, int):
        byp = collections.Counter(((t.get("scenario") or {}).get("plan_page")) for t in H if not t.get("chain") and t.get("heldout_scope") != "T")
        over = {p: k for p, k in byp.items() if p and k > pcap}
        if over:
            f.append("页上限: 深单页题超过每页 %d: %s" % (pcap, over))
    if consumed and cfg(tc, "heldout_waiver_rules"):
        fn = waiver_issues_fn if waiver_issues_fn is not None else (_waiver_issues if os.path.exists(os.path.join(app, "logs", "heldout_quota_waiver.json")) else None)
        if fn is not None:
            f += fn(app, tc, keys=sorted(consumed))
    H_all = [t for t in tasks if t.get("src") == "heldout"]
    fq, qrep = QA.set_issues(H, H_all)
    f += fq
    qrep["tested"] = tested_detail
    qrep["per_task_report"] = {tid: p["quality"]["report"] for tid, p in per.items() if p.get("quality", {}).get("report")}
    qrep["blocking_codes"] = dict(collections.Counter(re.search(r"\[([A-Za-z0-9_]+)\]", x).group(1) for x in f if re.search(r"\[([A-Za-z0-9_]+)\]", x)))
    qrep["report_codes"] = dict(collections.Counter(re.search(r"\[([A-Za-z0-9_]+)\]", x).group(1) for xs in qrep["per_task_report"].values() for x in xs if re.search(r"\[([A-Za-z0-9_]+)\]", x)))
    ledger = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "n_heldout": n, "fails": len(f),
        "used": {
            "pages": len(pages), "pages_missing": pmiss, "cells": len(cells),
            "cells_missing": UK.check_keys(cmiss, "used.cells_missing"),
            "merged_groups_missing": gmiss, "cells_relaxed_by_merge": len(relaxed),
            "lifecycle_missing": lmiss, "deferred_only": sorted(UK.key(*pc) for pc in d_only),
        },
        "tested": {
            "units": len(U["units"]), "units_live": len(live), "units_tested": len(hit),
            "rate": round(len(hit) / len(live), 3) if live else None,
            "min": tmin, "untested": sorted(live - hit), "units_unused": sorted(u for u in live if u not in used_units),
            "by_kind": dict(collections.Counter(U["units"][u]["kind"] for u in live)),
            "pages_with_effect": len(pages_eff), "pages_untested": pg_untested,
            "evenness_cap": round(cap, 3), "evenness_hot": hot,
        },
        "cell_classes": dict(collections.Counter(c["class"] for c in U["cells"].values())),
        "merges": [
            {"unit": uid, "cell": U["units"][uid]["cell"], "sig": U["units"][uid]["sig"], "pages": U["units"][uid]["pages"],
             "tested_pages": sorted(tested_pages.get(uid) or ())}
            for uid in U["merges"]
        ],
        "untestable": {
            "n": len(unt), "share": round(ushare, 3), "max": float(cfg(tc, "heldout_untestable_max")),
            "over": ushare > float(cfg(tc, "heldout_untestable_max")),
            "list": [
                {
                    "page": c["page"], "cell": c["cell"], "kind": c.get("untestable_kind"), "n_demo": c["n_demo"],
                    "evidence": "演示 %d 次，%s(例 %s)" % (
                        c["n_demo"],
                        "只有 aux 字段变化" if c.get("untestable_kind") == "aux_only_change" else (
                            ("探针结论 %s(%s，%s)" % (
                                (c.get("probe_class") or {}).get("conclusion") or (c.get("probe_class") or {}).get("to"),
                                "重探改判" if c.get("untestable_kind") == "probe_ruling" else "人工复核逐格分类",
                                (c.get("probe_class") or {}).get("decision"),
                            ))
                            if c.get("probe_class") else "两趟均无可断言字段的稳定变化"
                        ),
                        c["demo_example"],
                    ),
                }
                for c in sorted(unt, key=lambda c: (c["page"], c["cell"]))
            ],
        },
        "untestable_waived": uw,
        "probe_class": {
            "mode": str(cfg(tc, "heldout_probe_class") or "ruling"),
            "n_registered": len(ctx.probe_class()),
            "changed": [dict(page=c["page"], cell=c["cell"], **c["probe_class"]) for c in sorted(U["cells"].values(), key=lambda c: (c["page"], c["cell"])) if c.get("probe_class")],
            "invalid": list(getattr(ctx, "_pclass_invalid", []) or []),
        },
        "no_change_share": {"share": round(ushare, 3), "n": len(unt), "note": "自动分类(redundant_on_live_page / no_observable_change)，只报告"},
        "deps": dled,
        "scope": scope_report(ctx, H),
        "interaction": {"opportunities": opp, "signed": dict(signed_pts), "missing": imiss, "note": "机会枚举摘要(heldout_gate.opportunities)"},
        "anchors": {"top": [[a, k, round(k / n, 3)] for a, k in anc.most_common(6)] if n else [], "over": aover, "max": amax},
        "llm_review": {"status": dict(st_cnt), "blocked": blocked, "missing": missing[:50], "file_exists": have_file},
        "waivers": {"in_file": len(waiver), "consumed": sorted(consumed), "unused": len(set(waiver) - consumed)},
        "per_task_issue_counts": dict(collections.Counter(
            re.sub(r"^[^:]+: ", "", x).split("]")[0] + "]" if "[" in x else re.sub(r"^[^:]+: ", "", x)[:16]
            for p in per.values() for x in p["issues"]
        )),
        "per_task": per,
        "quality": qrep,
    }
    if write_ledger:
        lp = os.path.join(app, cfg(tc, "heldout_ledger"))
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        with open(lp, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh, ensure_ascii=False, indent=1, default=str)
    return f, ledger


def untestable_waived(waiver, n_units, cap=0.15, superseded=()):
    allk = [k for k in (waiver or {}) if str(k).startswith("untestable:")]
    sup = set(superseded or ())
    ks = [k for k in allk if str(k)[len("untestable:"):] not in sup]
    def is_ui_transient(v):
        if not isinstance(v, dict):
            return False
        if v.get("rule"):
            return str(v.get("rule")).strip().lower() in ("ui_transient", "transient_ui")
        txt = str(v.get("reason") or v.get("why") or "").lower()
        return "ui_transient" in txt or "transient" in txt or "临时界面" in txt
    n = len(ks)
    den = int(n_units or 0) + n
    share = (n / float(den)) if den else 0.0
    return {
        "n": n, "n_ui_transient": sum(1 for k in ks if is_ui_transient(waiver[k])),
        "n_superseded": len(allk) - len(ks), "units": int(n_units or 0),
        "share": round(share, 3), "max": cap, "over": share > cap,
        "note": "凭证据测不了(见 standards/POLICY.md)，受 15% 约束；只报告，门判定不变",
    }


def scope_report(ctx, H):
    if ctx.scope is None:
        return {"applied": False}
    ex = (ctx.cat or {}).get("scope_excluded") or {}
    H_out = sorted(t["id"] for t in H if any(p and not ctx.scope.page_in(p) for p in t.get("step_pages") or []))
    return {
        "applied": True, "rule": HC.SCOPE_RULE, "scope_src": ctx.scope.src, "counts": ex.get("counts") or {},
        "pages_excluded": sorted(ex.get("pages") or {}), "deps_excluded": sorted(ex.get("deps") or {}),
        "lifecycle_excluded": sorted(ex.get("lifecycle") or {}),
        "demo_cells_out_of_scope": len(ctx.occ_out), "demo_occ_out_of_scope": sum(ctx.occ_out.values()),
        "heldout_touching_out_of_scope": H_out,
    }


def ledger_line(L):
    q = L.get("quality") or {}
    return {
        "n": L["n_heldout"], "used_cells_missing": len(L["used"]["cells_missing"]),
        "pages_missing": len(L["used"]["pages_missing"]),
        "tested": "%s/%s" % (L["tested"]["units_tested"], L["tested"]["units_live"]),
        "tested_rate": L["tested"]["rate"],
        "pages_untested": len(L["tested"]["pages_untested"]),
        "untestable_share": L["untestable"]["share"],
        "untestable_waived_share": (L.get("untestable_waived") or {}).get("share"),
        "no_change_share": (L.get("no_change_share") or {}).get("share", L["untestable"]["share"]),
        "deps_missing": len(L["deps"]["missing"]),
        "itype_missing": L["interaction"]["missing"],
        "anchor_over": len(L["anchors"]["over"]),
        "llm_review": L["llm_review"]["status"],
        **({
            "quality_block": q.get("blocking_codes"),
            "quality_report": q.get("report_codes"),
            "tested_raw": (q.get("tested") or {}).get("raw_rate"),
        } if q else {}),
    }


TYPE_CAT = {
    "single": "single", "use": "single", "robust": "robust",
    "A": "rule_AD", "B": "rule_AD", "C": "rule_AD", "D": "rule_AD",
    "E": "lifecycle_E", "F": "dataflow_F", "T": "deep_T",
}


def type_of(t):
    v = t.get("heldout_type") or (t.get("heldout_kind") if t.get("heldout_kind") in ("single", "robust") else None)
    if v in TYPE_CAT:
        return TYPE_CAT[v]
    if t.get("heldout_category") in CATS:
        return t["heldout_category"]
    return None
