#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, copy, hashlib, json, os, re, sys, time

import units as U

VERSION = "statemodel/1.0"
TOOL_VERSION = "deps_statemodel/1.0 "
FILE = os.path.join("deps", "statemodel.json")
GEN_REPORT = os.path.join("deps", "statemodel_gen.json")
TYPES = ("a", "b", "c", "d", "e")
DIRECT = ("a", "b", "c", "d_cond")
PROBE_GROUPS = 5
PATTERN_MAX = 2
PERSIST_PATTERN = "DP-27"
CONSTRAINT_KINDS = ("required", "unique", "max_len", "min_len", "range", "format", "paid", "quota", "other")
REL_KINDS = ("contains", "m2m", "ref", "mirror", "other")
DISPATCH = ("selection_bulk_command", "ui_menu", "click_ctrl", "ui_button", "ui_toolbar", "type_ctrl", "focus_floating_command", "ui_settings_toggle",
            "click", "menu", "context_menu", "set_option", "set_field", "select_option")
GENERIC = {"task", "tasks", "view", "views", "search", "ui", "schedule", "organize", "note", "notes", "focus", "title", "titles", "current",
           "caption", "value", "values", "text", "set", "choose", "open", "filter", "mode", "the", "s", "card", "cards", "hierarchy"}
HIDE_STATES = ("archived", "collapsed", "none", "trashed", "hidden", "deleted", "removed")
POPUP_ONLY = re.compile(r"(?i)popup only|no value is chosen|entry only|cancel only|read back")
NEW_ST = ("需读步骤", "已签但读不到", "封顶剔除", "无候选(写端未进候选)", "读视图未投影")
POS = ("dep", "precondition")
FORM_DEFAULT = {"native": True, "electron": True, "web_local": True, "single_webapp": False, "toolsite": False, "saas": False, "tool_hub": False}


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try: out.append(json.loads(line))
                    except Exception: pass
    return out


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def sha(v): return hashlib.sha256(J(v).encode()).hexdigest()[:16]


def now(): return time.strftime("%Y-%m-%d %H:%M:%S")


def tier(app): return _load(os.path.join(app, "tier_config.json"), {}) or {}


def load(app):
    m = _load(os.path.join(app, FILE))
    return m if isinstance(m, dict) and m.get("entities") else None


def applicable(app):
    tc = tier(app)
    form = str(tc.get("form") or "").lower()
    try:
        import forms as FM
        P = FM.params(app)
        form = P.get("form") or form
        ok = P.get("statemodel")
    except Exception:
        ok = None
    if ok is None: ok = FORM_DEFAULT.get(form, False)
    sw = ((tc.get("deps_cfg") or {}).get("statemodel"))
    if sw is False: return False, "tier_config.deps_cfg.statemodel = false"
    if sw is True: return True, "tier_config.deps_cfg.statemodel = true(显式打开;形态 %s 缺省%s)" % (form or "?", "适用" if FORM_DEFAULT.get(form) else "不适用")
    if not ok: return False, "形态 %s 缺省不做状态模型(与两段式同口径,见 profiles 两段式适用性:导航为主的 SaaS / 工具站 / 单一 web app / tool_hub);确有中心数据模型时 tier_config.deps_cfg.statemodel = true 显式打开" % (form or "?")
    return True, "形态 %s 有中心数据模型(profiles:适用 / 预计适用)" % form


def active(app):
    m = load(app)
    if m is None: return None, "没有 deps/statemodel.json"
    ok, why = applicable(app)
    if not ok: return None, why
    errs, _w, _s = check_model(m)
    if errs: return None, "statemodel.json 结构有 %d 处错误(montage-forge deps statemodel check):%s" % (len(errs), errs[:3])
    return m, None


def unit_op(unit):
    """'main::ui_menu:Duplicate' → ('ui_menu', 'duplicate');'*::archive_list' → ('archive_list', '')"""
    cell = U.parse_key(unit)[1] if "::" in str(unit) else str(unit)
    op, idv, _vc = U.parse_cell(cell)
    return op, str(idv or "").strip().lower()


def spec_split(spec):
    s = str(spec or "")
    if ":" in s:
        op, lab = s.split(":", 1); return op, lab.strip().lower()
    return s, ""


def spec_match(spec, unit):
    sop, slab = spec_split(spec)
    op, lab = unit_op(unit)
    return op == sop and (not slab or slab == lab)


def step_match(spec, step):
    sop, slab = spec_split(spec)
    if (step or {}).get("op") != sop: return False
    if not slab: return True
    try:
        cell = U.control_cell(step)
        if unit_op("*::" + cell)[1] == slab: return True
    except Exception: pass
    return any(isinstance(v, str) and v.strip().lower() == slab for v in ((step or {}).get("args") or {}).values())


def norm_field(f):
    f = str(f)
    return f[:-3] if f.endswith("Str") else f


def froot(f):
    return norm_field(str(f).split(".")[0].split("/")[0])


def parse_step(x):
    if isinstance(x, dict): return {"op": x.get("op"), "args": dict(x.get("args") or {})}
    m = re.match(r"\s*([A-Za-z_][\w]*)(?::([^()]*))?(?:\((.*)\))?\s*$", str(x))
    args = {}
    if m and m.group(3):
        for kv in m.group(3).split(","):
            k, _, v = kv.partition("=")
            if k.strip(): args[k.strip()] = v.strip()
    if m and m.group(2): args.setdefault("label", m.group(2).strip())
    return {"op": m.group(1) if m else str(x), "args": args}


def step_name(x): return parse_step(x)["op"]


def _is_spec(s):
    return isinstance(s, str) and bool(re.match(r"^[A-Za-z_][\w]*(:.+)?$", s.strip()))


def transitions_of(M):
    out = {}
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in ((e or {}).get("machines") or {}).items():
            for t in (m or {}).get("transitions") or []:
                if isinstance(t, dict) and t.get("id"): out[t["id"]] = (eid, mid, t)
    return out


def check_model(M, app=None):
    E, W = [], []
    if not isinstance(M, dict): return ["不是 JSON 对象"], [], {}
    if not str(M.get("version") or "").startswith("statemodel/"): E.append("version 缺失或不是 statemodel/*")
    R = M.get("readers")
    if not isinstance(R, dict) or not R: E.append("readers 缺失或为空")
    R = R if isinstance(R, dict) else {}
    for rid, r in R.items():
        if not isinstance(r, dict): E.append("readers.%s 不是对象" % rid); continue
        if not r.get("view"): E.append("readers.%s 缺 view(读视图名,可带 +读步骤)" % rid)
        if not isinstance(r.get("fields"), list): E.append("readers.%s.fields 不是列表" % rid)
        elif not r["fields"] and not r.get("needs_field"): W.append("readers.%s 没有读字段(无读字段的读者标 needs_field: true)" % rid)
        if r.get("page_nav") is not None and not isinstance(r.get("page_nav"), list): E.append("readers.%s.page_nav 不是列表" % rid)
    ents = M.get("entities")
    if not isinstance(ents, dict) or not ents: E.append("entities 缺失或为空"); ents = {}
    tids = collections.Counter()
    n = collections.Counter()
    for eid, e in ents.items():
        if not isinstance(e, dict) or not isinstance(e.get("machines"), dict):
            E.append("entities.%s 缺 machines" % eid); continue
        n["entities"] += 1
        for mid, m in e["machines"].items():
            where = "%s.%s" % (eid, mid)
            if not isinstance(m, dict): E.append("%s 不是对象" % where); continue
            n["machines"] += 1
            st = m.get("states")
            if not isinstance(st, dict) or not st: E.append("%s.states 缺失或为空(取值来自快照字段)" % where); st = {}
            n["states"] += len(st)
            if m.get("persist") not in (None, True, False): E.append("%s.persist 只能是 true / false / null" % where)
            rd = m.get("reads") or {}
            if not isinstance(rd, dict): E.append("%s.reads 不是 {读者: 字段列表 | null}" % where); rd = {}
            for rid, fs in rd.items():
                if rid not in R: E.append("%s.reads 引用了不存在的读者 %s" % (where, rid))
                if fs is not None and not isinstance(fs, list): E.append("%s.reads.%s 不是列表 / null" % (where, rid))
            for t in m.get("transitions") or []:
                if not isinstance(t, dict) or not t.get("id"): E.append("%s 有转移缺 id" % where); continue
                tids[t["id"]] += 1; n["transitions"] += 1
                if not t.get("writers") or not all(_is_spec(w) for w in t.get("writers") or []): E.append("转移 %s 的 writers 缺失或不是 op / op:label" % t["id"])
                for k in ("from", "to"):
                    if t.get(k) is None: E.append("转移 %s 缺 %s" % (t["id"], k))
                    elif st and str(t[k]) not in st and not re.search(r"['()+]", str(t[k])):
                        W.append("转移 %s 的 %s=%s 不在 %s.states 里" % (t["id"], k, t[k], where))
                for rid in list((t.get("reads") or {}).keys()) + list(t.get("only_readers") or []):
                    if rid not in R: E.append("转移 %s 引用了不存在的读者 %s" % (t["id"], rid))
                if t.get("setup_steps") is not None and not all(isinstance(s, dict) and s.get("op") for s in t["setup_steps"]):
                    E.append("转移 %s 的 setup_steps 不是 [{op, args}]" % t["id"])
            for g in m.get("gated") or []:
                if not isinstance(g, dict) or not g.get("id"): E.append("%s 有门控缺 id" % where); continue
                n["gated"] += 1
                if not _is_spec(g.get("op")): E.append("门控 %s 的 op 不是 op / op:label" % g["id"])
                if not g.get("writers") or not all(_is_spec(w) for w in g.get("writers") or []): E.append("门控 %s 的 writers(把状态带到 requires 的前置写端)缺失" % g["id"])
                if g.get("reader") and g["reader"] not in R: E.append("门控 %s 引用了不存在的读者 %s" % (g["id"], g["reader"]))
                if g.get("requires") in (None, ""): W.append("门控 %s 没写 requires" % g["id"])
    for t, c in tids.items():
        if c > 1: E.append("转移 id %s 重复 %d 次" % (t, c))
    rels = M.get("relations") or []
    rel_ids = set()
    for r in rels:
        if not isinstance(r, dict) or not r.get("id"): E.append("relations 有条目缺 id"); continue
        rel_ids.add(r["id"]); n["relations"] += 1
        if r.get("kind") not in REL_KINDS: W.append("关系 %s 的 kind=%s 不在 %s" % (r["id"], r.get("kind"), list(REL_KINDS)))
        if not r.get("parent") or not r.get("child"): E.append("关系 %s 缺 parent / child" % r["id"])
    for c in M.get("cascades") or []:
        if not isinstance(c, dict) or not c.get("id"): E.append("cascades 有条目缺 id"); continue
        n["cascades"] += 1
        if c.get("trigger") not in tids: E.append("连带 %s 的 trigger=%s 不是已有转移 id" % (c["id"], c.get("trigger")))
        if c.get("rel") and c["rel"] not in rel_ids: E.append("连带 %s 的 rel=%s 不是已有关系 id" % (c["id"], c.get("rel")))
        for rid in c.get("readers") or []:
            if rid not in R: E.append("连带 %s 引用了不存在的读者 %s" % (c["id"], rid))
        if c.get("child_vc") and "=" not in str(c["child_vc"]): E.append("连带 %s 的 child_vc 要写成 实体.属性=取值类" % c["id"])
    for s in M.get("settings") or []:
        if not isinstance(s, dict) or not s.get("id"): E.append("settings 有条目缺 id"); continue
        n["settings"] += 1
        if not s.get("writers") or not all(_is_spec(w) for w in s.get("writers") or []): E.append("设置 %s 的 writers 缺失" % s["id"])
        for rid in s.get("readers") or []:
            if rid not in R: E.append("设置 %s 引用了不存在的读者 %s" % (s["id"], rid))
        if s.get("kind") not in (None, "cond_write", "toggle"): E.append("设置 %s 的 kind 只能是 cond_write / toggle" % s["id"])
        if s.get("kind") == "cond_write" and not s.get("read_via"): E.append("设置 %s 是 cond_write(条件 × 写)但没有 read_via(之后要做的写)" % s["id"])
    for i, c in enumerate(M.get("constraints") or []):
        if not isinstance(c, dict): E.append("constraints[%d] 不是对象" % i); continue
        n["constraints"] += 1
        if c.get("kind") not in CONSTRAINT_KINDS: E.append("constraints[%d].kind=%s 不在 %s" % (i, c.get("kind"), list(CONSTRAINT_KINDS)))
        if not c.get("entity"): E.append("constraints[%d] 缺 entity" % i)
    rv = M.get("reload_views") or {}
    if not isinstance(rv, dict): E.append("reload_views 不是 {读视图: 刷新读视图}")
    if app:
        V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
        if V:
            for rid, r in R.items():
                bv = str(r.get("view") or "").split("+")[0]
                if bv not in ("-", "") and bv not in V: W.append("读者 %s 的读视图 %s 不在 deps/read_views.json(先在 read_views 补视图,src: agent)" % (rid, bv))
                elif bv in V and not r.get("needs_field"):
                    proj = {froot(f) for f in V[bv].get("proj_fields") or []}
                    miss = sorted({froot(f) for f in r.get("fields") or []} - proj)
                    if miss and len(miss) == len({froot(f) for f in r.get("fields") or []}): W.append("读者 %s 的字段 %s 都没被读视图 %s 投影" % (rid, miss[:4], bv))
            for v, r2 in (rv or {}).items():
                if v in V and r2 not in V: W.append("reload_views.%s → %s 不在 read_views.json" % (v, r2))
        units = known_units(app)
        if units:
            specs = set()
            for _t, (_e, _m, t) in transitions_of(M).items(): specs |= set(t.get("writers") or [])
            for s in M.get("settings") or []: specs |= set(s.get("writers") or [])
            miss = sorted(s for s in specs if not any(spec_match(s, u) for u in units))
            if miss: W.append("%d 个写端规格在候选 / 驱动 op 里找不到单位(写端零候选,会按 '*::op' 新建、标 steps_todo):%s" % (len(miss), miss[:8]))
    stats = dict(n)
    return E, W, stats


def known_units(app):
    us = set()
    for fn in ("candidates.jsonl", "cap_skipped.jsonl"):
        us |= {c.get("writer") for c in _jsonl(os.path.join(app, "deps", fn)) if c.get("writer")}
    for c in _jsonl(os.path.join(app, "deps", "np_removed.jsonl")):
        w = (c.get("evidence") or {}).get("writer")
        if w: us.add(w)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    for v in C.values():
        for u in v.get("units") or ([v.get("unit")] if v.get("unit") else []): us.add(u)
    o = _load(os.path.join(app, "mech", "ops.json"), None)
    for op in (list(o) if isinstance(o, (list, dict)) else []): us.add("*::" + str(op))
    return us


def toks(s):
    s = str(s).split(":")[0].split(".")[-1]
    return {t for t in re.split(r"[_\W]+", s.lower()) if t and t not in GENERIC}


def popup_only_ops(app):
    out = set()
    root = os.path.join(app, "mech")
    for dp, _, fs in os.walk(root):
        if "__pycache__" in dp: continue
        for f in fs:
            if not f.endswith(".py"): continue
            try:
                for line in open(os.path.join(dp, f), encoding="utf-8", errors="ignore"):
                    m = re.match(r'\s*"([a-z_]+)"\s*:\s*\{.*', line)
                    if m and POPUP_ONLY.search(line): out.add(m.group(1))
            except Exception: pass
    return out


def owner_split(writers, fields):
    special = [w for w in writers if not w.split(":")[0].startswith(DISPATCH)]
    ops = sorted({w.split(":")[0] for w in special})
    res = {w: list(fields) for w in writers}
    if len(ops) < 2: return res, {}
    owned = {}
    for f in fields:
        ft = toks(f)
        if not ft: continue
        score = {}
        for op in ops:
            ov = len(ft & toks(op))
            if ov >= 2 or f.split(".")[-1] == op: score[op] = 9 if f.split(".")[-1] == op else ov
        if not score: continue
        best = max(score.values()); tops = [o for o, v in score.items() if v == best]
        if len(tops) == 1: owned[f] = tops[0]
    for w in special:
        op = w.split(":")[0]
        res[w] = [f for f in fields if owned.get(f, op) == op]
    return res, owned


class Ctx:
    def __init__(self, app, views=None):
        self.app = app
        self.views = views if views is not None else ((_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {})
        self.popup = popup_only_ops(app)
        self.logs = {}
        sd = os.path.join(app, "deps", "sign_log")
        if os.path.isdir(sd):
            for fn in sorted(os.listdir(sd)):
                if fn.endswith(".json") and fn.count(".") == 1:
                    r = _load(os.path.join(sd, fn))
                    if isinstance(r, dict): self.logs[fn[:-5]] = r
        self.seen = collections.defaultdict(set)
        for cid, r in self.logs.items():
            for k in ("R0", "R1", "R1_confirm"):
                s = r.get(k)
                if isinstance(s, dict):
                    self.seen[r.get("reader_view")] |= {froot(f) for f, x in s.items() if not str(f).startswith("_") and x not in (None, "", [], {})}

    def reload_receipt(self, spec, fields):
        roots = {froot(f) for f in fields}
        for cid, r in sorted(self.logs.items()):
            if r.get("verdict") != "dep" or not spec_match(spec, r.get("writer") or ""): continue
            v = self.views.get(r.get("reader_view")) or {}
            if v.get("kind") != "reload" and "@reload" not in str(r.get("reader_view")): continue
            if roots & {froot(f) for f in r.get("diff") or []}: return cid
        return None


def gen(M, ctx):
    R = M.get("readers") or {}; H = []
    dropped = collections.Counter(); detail = collections.defaultdict(list); owned_log = []
    reload_views = M.get("reload_views") or {}
    nav_steps = set(M.get("nav_read_steps") or [])
    def ok_writer(w):
        if w.split(":")[0] in ctx.popup:
            dropped["R-D 缺选值 op"] += 1; detail["R-D 缺选值 op"].append(w); return False
        return True
    def add(typ, w, rid, fields, ref, grp, setup="", note="", read_via=None, pattern=None, setup_steps=None, persist=None, tier_=None, src_id=None):
        r = R.get(rid)
        if not r: return
        view = r["view"]
        if read_via: view = (view + "+" + read_via) if view != "-" else view
        fs = [norm_field(f) for f in (fields if fields is not None else r.get("fields") or [])]
        if not fs and not r.get("needs_field"): return
        H.append({"type": typ, "writer": w, "reader": rid, "reader_name": r.get("name"), "view": view, "fields": fs, "model_ref": ref, "group": grp,
                  "setup": setup or "", "setup_steps": list(setup_steps or []), "note": note or "", "pattern": pattern, "needs_field": bool(r.get("needs_field")),
                  "persist": persist, "tier": tier_, "src_id": src_id})
    T = transitions_of(M)
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in (e.get("machines") or {}).items():
            for t in m.get("transitions") or []:
                reads = dict(m.get("reads") or {}); reads.update(t.get("reads") or {})
                rids = list(t.get("only_readers") or list(reads))
                rids = list(dict.fromkeys(rids + [x for x in (t.get("reads") or {}) if x not in rids]))
                ws = [w for w in t.get("writers") or [] if ok_writer(w)]
                for rid in rids:
                    if rid not in R: continue
                    fs = reads.get(rid)
                    fs_all = fs if fs is not None else R[rid].get("fields") or []
                    per, owned = owner_split(ws, fs_all)                                          # R-A ②
                    if owned: owned_log.append({"transition": t["id"], "reader": rid, "owned": owned})
                    for w in ws:
                        if per[w] != list(fs_all) and not per[w]:
                            dropped["R-A 字段全归别的写端"] += 1; detail["R-A 字段全归别的写端"].append("%s→%s" % (w, rid)); continue
                        add("a", w, rid, per[w], "%s.%s:%s→%s" % (eid, mid, t.get("from"), t.get("to")), "T:%s|%s" % (t["id"], rid),
                            setup=(t.get("setup_for") or {}).get(rid) or t.get("setup", ""), setup_steps=t.get("setup_steps"), persist=m.get("persist"),
                            tier_="direct", src_id=t["id"])
            for g in m.get("gated") or []:
                for w in g.get("writers") or []:
                    if ok_writer(w):
                        add("b", w, g.get("reader"), g.get("fields"), "%s(需 %s.%s=%s)" % (g.get("op"), eid, mid, g.get("requires")), "G:%s|%s" % (g["id"], g.get("reader")),
                            setup=g.get("setup", ""), note=g.get("note", ""), read_via=g.get("read_via"), setup_steps=g.get("setup_steps"), persist=m.get("persist"),
                            tier_="direct", src_id=g["id"])
    rel_child = {r.get("id"): str(r.get("child") or "").split("(")[0] for r in M.get("relations") or [] if isinstance(r, dict)}
    for c in M.get("cascades") or []:
        if c.get("trigger") not in T: continue
        eid, mid, t = T[c["trigger"]]
        readers = list(c.get("readers") or [])
        ch = rel_child.get(c.get("rel"))
        ents = M.get("entities") or {}
        if c.get("target") != "as_is" and ch in ents and ch != eid and str(t.get("to")) in HIDE_STATES:
            cm = ents[ch].get("machines") or {}
            ex = list(((cm.get("exist") or {}).get("reads")) or {})
            new = []
            for rid in readers:
                attr = any(rid in (mm.get("reads") or {}) for k, mm in cm.items() if k != "exist")
                if attr and rid not in ex:
                    alt = [x for x in ex if (R.get(x) or {}).get("view") == (R.get(rid) or {}).get("view") and not (R.get(x) or {}).get("needs_field")]
                    if alt: detail["R-C 换成子实体存在性"].append("%s: %s→%s" % (c["id"], rid, alt)); new += alt; continue
                new.append(rid)
            readers = list(dict.fromkeys(new))
        for rid in readers:
            for w in t.get("writers") or []:
                if ok_writer(w):
                    add("c", w, rid, None, "%s ⇒ %s" % (c["trigger"], c["id"]), "C:%s|%s" % (c["id"], rid), setup=c.get("setup", "") or t.get("setup", ""),
                        note=c.get("effect", ""), pattern=c.get("pattern"), setup_steps=c.get("setup_steps") or t.get("setup_steps"),
                        persist=((ents.get(eid) or {}).get("machines") or {}).get(mid, {}).get("persist"), tier_="direct", src_id=c["id"])
    for s in M.get("settings") or []:
        kind = s.get("kind") or ("cond_write" if s.get("read_via") else "toggle")
        ws = [w for w in s.get("writers") or [] if ok_writer(w)]
        for rid in s.get("readers") or []:
            if rid not in R: continue
            per, _ = owner_split(ws, R[rid].get("fields") or [])
            for w in ws:
                if not per[w] and R[rid].get("fields"):
                    dropped["R-A 字段全归别的写端"] += 1; continue
                add("d", w, rid, per[w] if per[w] != (R[rid].get("fields") or []) else None, s["id"], "S:%s|%s" % (s["id"], rid), setup=s.get("setup", ""),
                    note=s.get("effect", ""), read_via=s.get("read_via"), pattern=s.get("pattern"), setup_steps=s.get("setup_steps"),
                    persist=s.get("persist"), tier_="direct" if kind == "cond_write" else "probe", src_id=s["id"])
    extra = []
    for h in H:
        if h["type"] not in ("a", "c", "d") or h["needs_field"]: continue
        bv, _, steps = h["view"].partition("+")
        if bv not in reload_views: continue
        rv = reload_views[bv]; r = R[h["reader"]]
        nav = list(r.get("page_nav") or [])
        navonly = bool(steps) and all(step_name(x) in nav_steps for x in steps.split("+"))
        if not nav and not navonly and not ({froot(f) for f in h["fields"]} & ctx.seen.get(rv, set())):
            dropped["R-B 刷新后不可达"] += 1; detail["R-B 刷新后不可达"].append("%s→%s %s" % (h["writer"], rv, h["fields"][:3])); continue
        tail = "+".join(nav + ([steps] if steps else []))
        claim = h.get("persist") is True
        basis = ctx.reload_receipt(h["writer"], h["fields"])
        tier_ = "known" if basis else ("probe" if claim else "default_no")
        e = dict(h, type="e", view=rv + ("+" + tail if tail else ""), model_ref=h["model_ref"] + " @reload", group=h["group"] + "@reload",
                 note=("刷新后保持;" + h["note"]).rstrip(";"), pattern=PERSIST_PATTERN, tier=tier_, persist_claim=claim,
                 persist_basis=("receipt:%s" % basis) if basis else "default_false")
        extra.append(e)
    H += extra
    out = collections.OrderedDict()
    for h in H:
        k = (h["writer"], h["view"], tuple(sorted(h["fields"])))
        if k in out:
            o = out[k]
            if h["type"] not in o["types"]: o["types"].append(h["type"])
            if h["model_ref"] not in o["model_refs"]: o["model_refs"].append(h["model_ref"])
            if o["tier"] != "direct" and h["tier"] == "direct": o["tier"] = "direct"; o["group"] = h["group"]
        else:
            h = dict(h); h["types"] = [h["type"]]; h["model_refs"] = [h["model_ref"]]
            out[k] = h
    res = []
    for i, h in enumerate(out.values()):
        h["hid"] = "H%03d" % (i + 1)
        res.append(h)
    meta = {"dropped": dict(dropped), "detail": {k: v[:40] for k, v in detail.items()}, "owned": owned_log[:40], "popup_only_ops": sorted(ctx.popup),
            "by_type": dict(collections.Counter(h["types"][0] for h in res)), "by_tier": dict(collections.Counter(h["tier"] for h in res)),
            "e_persist": dict(collections.Counter(str(h.get("persist_basis")).split(":")[0] for h in res if h["types"][0] == "e")),
            "e_claim_unproven": sum(1 for h in res if h["types"][0] == "e" and h.get("persist_claim") and h["tier"] == "probe")}
    return res, meta


def _distance(wpage, view):
    try:
        import candidates as CA
        return CA.distance(wpage, view)
    except Exception:
        if (view or {}).get("kind") in ("reload", "restart"): return view["kind"]
        return "same_page" if (view or {}).get("page") == wpage else "other_view"


def _pick_unit(spec, units, view_page):
    ms = sorted(u for u in units if spec_match(spec, u))
    if not ms: return None
    same = [u for u in ms if U.parse_key(u)[0] == view_page]
    star = [u for u in ms if U.parse_key(u)[0] == "*"]
    return (same or star or ms)[0]


class Examples:
    def __init__(self, W, cands):
        self.W = W or {}
        self.by = collections.defaultdict(list)
        for c in cands:
            if c.get("write_steps"): self.by[c.get("writer")].append(c)

    def write(self, unit):
        we = self.W.get(unit) or {}
        if we.get("act") and not we.get("act_todo"): return copy.deepcopy(we["act"]), list(we.get("setup") or [])
        cs = sorted(self.by.get(unit) or [], key=lambda c: (bool(c.get("steps_todo")), not any((s or {}).get("args") for s in c["write_steps"]), c.get("cid")))
        if cs: return copy.deepcopy(cs[0]["write_steps"]), copy.deepcopy(cs[0].get("setup_steps") or [])
        return None, []


def _subst(steps, wpage):
    todo = False; out = []
    for s in steps:
        s = copy.deepcopy(s)
        for k, v in list((s.get("args") or {}).items()):
            if isinstance(v, str) and "$WRITE_PAGE" in v:
                if wpage and wpage != "*": s["args"][k] = v.replace("$WRITE_PAGE", wpage)
                else: todo = True
        out.append(s)
    return out, todo


def to_candidate(h, unit, V, ex, W):
    bv, _, extra = h["view"].partition("+")
    v = V.get(bv) or {}
    wpage = U.parse_key(unit)[0]
    we = W.get(unit) or {}
    ws, wsetup = ex.write(unit)
    todo = ws is None
    if ws is None:
        op, lab = spec_split(h["writer"])
        orig = h["writer"].split(":", 1)[1] if ":" in h["writer"] else ""
        ws = [{"op": op, "args": ({"label": orig} if lab else {})}]
    setup = list(wsetup or []) + copy.deepcopy(h.get("setup_steps") or [])
    if h.get("setup") and not h.get("setup_steps"): todo = True
    ext = [parse_step(x) for x in extra.split("+") if x]
    for x in ext:
        if not x["args"]:
            u2 = _pick_unit(x["op"] + (":" + x["args"].get("label") if x["args"].get("label") else ""), set(W) | set(ex.by), v.get("page"))
            if u2:
                s2, _ = ex.write(u2)
                if s2: x["args"] = dict((s2[0] or {}).get("args") or {})
    same_page = v.get("page") == (we.get("page") or wpage) and v.get("kind") == "view"
    base = [] if (same_page and not ext) else list(v.get("read_steps") or [])
    rs, todo2 = _subst(base + ext, wpage)
    proj = list(v.get("proj_fields") or [])
    pn = {froot(f): f for f in proj}
    tgt = [pn[froot(f)] for f in h["fields"] if froot(f) in pn]
    cid = "S" + hashlib.sha1(J(["sm1", unit, bv, rs, setup, sorted(h["fields"])]).encode()).hexdigest()[:10]
    return {"cid": cid, "writer": unit, "reader_view": bv, "reader": "statemodel:%s" % h["reader"], "proj_fields": sorted(set(tgt)) or proj,
            "distance": _distance(we.get("page") or wpage, v), "sources": ["statemodel:%s" % t for t in h["types"]],
            "evidence": {"statemodel": {"hid": h["hid"], "model_refs": h["model_refs"], "tier": h["tier"], "target_fields": h["fields"], "setup_note": h.get("setup") or None,
                                        "note": h.get("note") or None, "pattern": h.get("pattern"), "persist_basis": h.get("persist_basis"), "group": h["group"]}},
            "setup_steps": setup, "write_steps": ws, "read_steps": rs, "steps_todo": bool(todo or todo2 or (bv not in V)),
            "statemodel_tier": h["tier"], "sm_group": h["group"], "target_fields": h["fields"]}


def _skey(c):
    return (c.get("writer"), c.get("reader_view"), J(c.get("read_steps") or []), J(c.get("setup_steps") or []))


def _ekey(c):
    return (c.get("writer"), c.get("reader_view"), J(c.get("read_steps") or []))


def _merge_into(e, c, h):
    for s in c["sources"]:
        if s not in e.setdefault("sources", []): e["sources"].append(s)
    ev = e.setdefault("evidence", {}).setdefault("statemodel", {"hids": [], "target_fields": [], "groups": []})
    if "hids" not in ev: ev = e["evidence"]["statemodel"] = {"hids": [ev.get("hid")] if ev.get("hid") else [], "target_fields": list(ev.get("target_fields") or []), "groups": [ev.get("group")] if ev.get("group") else []}
    if h["hid"] not in ev["hids"]: ev["hids"].append(h["hid"])
    ev["target_fields"] = sorted(set(ev["target_fields"]) | set(h["fields"]))
    if h["group"] not in ev["groups"]: ev["groups"].append(h["group"])
    e["target_fields"] = sorted(set(e.get("target_fields") or []) | set(h["fields"]))
    if h["tier"] == "direct" or not e.get("statemodel_tier"): e["statemodel_tier"] = h["tier"]
    if str(e.get("sm_group") or "").startswith("trial:"):
        e.setdefault("sm_group_trial", e["sm_group"]); e["sm_group"] = h["group"]


def augment(app, kept, cap_skipped, V, W=None, prior=None, write_report=True):
    M, why = active(app)
    if M is None:
        st = {"enabled": False, "why": why, "file": os.path.exists(os.path.join(app, FILE))}
        if write_report and st["file"]: _dump(os.path.join(app, GEN_REPORT), dict(st, version=TOOL_VERSION, ts=now()))
        return kept, cap_skipped, st
    W = W or {}
    if prior is None:
        try:
            import scale as SC
            prior = SC.direct_verdicts(_load(os.path.join(app, "deps", "verdicts.json"), {}) or {})
        except Exception: prior = {}
    ctx = Ctx(app, V)
    H, gmeta = gen(M, ctx)
    units = set(W) | {c.get("writer") for c in kept + cap_skipped if c.get("writer")} | known_units(app)
    ex = Examples(W, kept + cap_skipped)
    byk = {}; bye = {}; bysm = collections.defaultdict(list)
    for c in kept:
        byk.setdefault(_skey(c), c); bye.setdefault(_ekey(c), c)
        if any(str(s).startswith("statemodel:") for s in c.get("sources") or []): bysm[(c.get("writer"), c.get("reader_view"))].append(c)
    capk = {}
    for c in cap_skipped: capk.setdefault(_skey(c), c); capk.setdefault(("E",) + _ekey(c), c)
    restored, new, merged, skipped = [], [], [], collections.Counter()
    pat_used = collections.Counter()
    for c in kept:
        for s in c.get("sources") or []:
            if str(s).startswith("pattern:"): pat_used[str(s).split(":", 1)[1]] += 1
    probe_groups = collections.OrderedDict()
    for h in sorted([h for h in H if h["tier"] == "probe"], key=lambda h: (0 if h["types"][0] == "e" else 1, h["group"], h["hid"])):
        probe_groups.setdefault(h["group"], h)
    picked = set(); probe_log = []
    for g, h in probe_groups.items():
        pat = h.get("pattern") or ("DP-06" if h["types"][0] == "d" else PERSIST_PATTERN)
        if len(picked) >= PROBE_GROUPS: probe_log.append({"group": g, "hid": h["hid"], "picked": False, "why": "超出每 app %d 组" % PROBE_GROUPS}); continue
        if pat_used[pat] >= PATTERN_MAX: probe_log.append({"group": g, "hid": h["hid"], "picked": False, "why": "模式 %s 定向探针已满 %d 次(模式库 + 状态模型合计)" % (pat, PATTERN_MAX)}); continue
        picked.add(g); pat_used[pat] += 1; probe_log.append({"group": g, "hid": h["hid"], "picked": True, "pattern": pat})
    rows = []
    for h in H:
        if h["needs_field"]: skipped["缺读字段"] += 1; continue
        if h["tier"] in ("known", "default_no"): skipped["e:" + h["tier"]] += 1; continue
        if h["tier"] == "probe" and (h["group"] not in picked or probe_groups.get(h["group"]) is not h): skipped["查漏档未选"] += 1; continue
        bv = h["view"].split("+")[0]
        if bv not in V: skipped["读视图不存在"] += 1; continue
        unit = _pick_unit(h["writer"], units, (V.get(bv) or {}).get("page")) or ("*::" + h["writer"])
        c = to_candidate(h, unit, V, ex, W)
        hit = byk.get(_skey(c)) or (bye.get(_ekey(c)) if not h.get("setup") and not h.get("setup_steps") else None)
        if hit is None:
            hit = next((x for x in bysm.get((c["writer"], c["reader_view"])) or [] if {froot(f) for f in x.get("target_fields") or []} & {froot(f) for f in h["fields"]}), None)
        if hit is not None:
            _merge_into(hit, c, h); merged.append(hit["cid"]); rows.append({"hid": h["hid"], "cid": hit["cid"], "act": "merged"}); continue
        cp = capk.get(_skey(c)) or (capk.get(("E",) + _ekey(c)) if not h.get("setup") and not h.get("setup_steps") else None)
        if cp is not None:
            e = {k: v for k, v in cp.items() if k != "cap"}
            _merge_into(e, c, h); e["cap_restored"] = "statemodel"
            kept.append(e); byk[_skey(e)] = e; bye.setdefault(_ekey(e), e); restored.append(e["cid"])
            cap_skipped = [x for x in cap_skipped if x.get("cid") != e["cid"]]
            rows.append({"hid": h["hid"], "cid": e["cid"], "act": "cap_restored"}); continue
        if c["cid"] in {x.get("cid") for x in kept}:
            _merge_into(next(x for x in kept if x.get("cid") == c["cid"]), c, h); merged.append(c["cid"]); continue
        kept.append(c); byk[_skey(c)] = c; bye.setdefault(_ekey(c), c); new.append(c["cid"])
        rows.append({"hid": h["hid"], "cid": c["cid"], "act": "new", "steps_todo": c["steps_todo"]})
    patched = []
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in (e.get("machines") or {}).items():
            for g in m.get("gated") or []:
                pre = []
                for w in g.get("writers") or []:
                    u = _pick_unit(w, units, None)
                    s, _ = ex.write(u) if u else (None, [])
                    if s: pre = s; break
                pre = copy.deepcopy(g.get("setup_steps") or []) + pre
                if not pre: continue
                for c in kept:
                    if c.get("cid") in prior or not spec_match(g.get("op"), c.get("writer") or ""): continue
                    ss = c.get("setup_steps") or []
                    if any(any(step_match(w, s) for s in ss) for w in g.get("writers") or []): continue
                    c["setup_steps"] = list(ss) + copy.deepcopy(pre)
                    c.setdefault("evidence", {})["setup_patch"] = "statemodel:%s(%s 需 %s)" % (g["id"], g.get("op"), g.get("requires"))
                    patched.append(c["cid"])
    st = {"enabled": True, "version": TOOL_VERSION, "ts": now(), "model_sha": sha(M), "hypotheses": len(H), "gen": gmeta,
          "new": len(new), "merged": len(set(merged)), "cap_restored": len(restored), "setup_patched": len(patched),
          "new_by_type": dict(collections.Counter(s.split(":")[1] for c in kept if c.get("cid") in set(new) for s in c["sources"] if s.startswith("statemodel:"))),
          "new_by_tier": dict(collections.Counter(c.get("statemodel_tier") for c in kept if c.get("cid") in set(new) | set(restored))),
          "new_steps_todo": sum(1 for c in kept if c.get("cid") in set(new) and c.get("steps_todo")),
          "probe": {"groups_total": len(probe_groups), "picked": sorted(picked), "limit": PROBE_GROUPS, "pattern_max": PATTERN_MAX, "log": probe_log},
          "skipped": dict(skipped), "groups_direct": len({h["group"] for h in H if h["tier"] == "direct"}),
          "rows": rows, "patched": patched[:200]}
    if write_report: _dump(os.path.join(app, GEN_REPORT), st)
    return kept, cap_skipped, st


def _dump(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def _vc_tok(s):
    s = re.sub(r"[^\w]+", "_", str(s)).strip("_")
    return s or "x"


def transition_vc(eid, mid, t):
    return "%s.%s=%s" % (eid, mid, _vc_tok(t.get("to")))


def cascade_side(M, c):
    if c.get("child_vc"): return str(c["child_vc"])
    T = transitions_of(M)
    if c.get("trigger") not in T: return None
    eid, mid, t = T[c["trigger"]]
    rel = {r.get("id"): r for r in M.get("relations") or [] if isinstance(r, dict)}.get(c.get("rel")) or {}
    ch = str(rel.get("child") or "").split("(")[0].strip() or eid
    ents = M.get("entities") or {}
    cm = (ents.get(ch) or {}).get("machines") or {}
    to = str(t.get("to"))
    rd = set(c.get("readers") or [])
    hit = [k for k, m in cm.items() if rd & set((m.get("reads") or {}).keys())]
    for k in hit:
        if to in ((cm[k].get("states")) or {}): return "%s.%s=%s" % (ch, k, _vc_tok(to))
    if hit: return "%s.%s=%s" % (ch, hit[0], _vc_tok(c["id"]))
    if to in HIDE_STATES and "exist" in cm: return "%s.exist=%s" % (ch, _vc_tok(to))
    for k, m in cm.items():
        if to in (m.get("states") or {}): return "%s.%s=%s" % (ch, k, _vc_tok(to))
    return "%s.%s=%s" % (ch, "linked", _vc_tok(c["id"]))


def attr_entries(M, writers):
    T = transitions_of(M)
    side_of = collections.defaultdict(list)
    for c in M.get("cascades") or []:
        sv = cascade_side(M, c)
        if sv and c.get("trigger") in T: side_of[c["trigger"]].append((sv, c["id"]))
    gates = []
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in (e.get("machines") or {}).items():
            for g in m.get("gated") or []: gates.append(g)
    out = {}
    for w in writers:
        hits = [(tid, eid, mid, t) for tid, (eid, mid, t) in T.items() if any(spec_match(s, w) for s in t.get("writers") or [])]
        hits.sort(key=lambda x: (-max(len(spec_split(s)[1]) for s in x[3].get("writers") or [] if spec_match(s, w)), x[0]))
        sets = [s for s in M.get("settings") or [] if any(spec_match(x, w) for x in s.get("writers") or [])]
        if not hits and not sets: continue
        if hits:
            tid, eid, mid, t = hits[0]
            vc = transition_vc(eid, mid, t)
            side = []
            for x in hits[1:]:
                v2 = transition_vc(x[1], x[2], x[3])
                if v2 != vc and v2 not in side: side.append(v2)
            for x in hits:
                for sv, _cid in side_of.get(x[0], []):
                    if sv != vc and sv not in side: side.append(sv)
            e = {"vc": vc, "side": side, "src": "statemodel", "sm_gen": True, "sm_ref": "transition:" + tid,
                 "why": "deps/statemodel.json 转移 %s(%s:%s→%s)" % (tid, "%s.%s" % (eid, mid), t.get("from"), t.get("to"))}
        else:
            s = sets[0]
            e = {"vc": "setting.%s=%s" % (_vc_tok(s["id"]), "cond" if (s.get("kind") or ("cond_write" if s.get("read_via") else "toggle")) == "cond_write" else "toggle"),
                 "side": [], "src": "statemodel", "sm_gen": True, "sm_ref": "setting:" + s["id"], "why": "deps/statemodel.json 设置 %s" % s["id"]}
        pre = [g["id"] for g in gates if spec_match(g.get("op"), w)]
        if pre: e["prereq"] = pre
        out[w] = e
    return out


def status_defaults(M):
    attrs, only = [], collections.defaultdict(set)
    R = M.get("readers") or {}
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in (e.get("machines") or {}).items():
            for rid in (m.get("reads") or {}): only[rid].add("%s.%s" % (eid, mid))
            if m.get("status"): attrs.append("%s.%s" % (eid, mid))
    views = sorted({str((R.get(rid) or {}).get("view") or "").split("+")[0] for rid, ms in only.items() if ms and ms <= set(attrs)} - {"", "-", "main"})
    return {"attrs": attrs, "views": views, "families": [], "_why": "deps/statemodel.json 状态机 status: true(statemodel 缺省)"} if attrs else {}


def sig_defaults(M):
    R = M.get("readers") or {}; out = {}
    for eid, e in (M.get("entities") or {}).items():
        for mid, m in (e.get("machines") or {}).items():
            fs = set()
            for rid, f in (m.get("reads") or {}).items():
                fs |= {froot(x) for x in (f if f is not None else (R.get(rid) or {}).get("fields") or [])}
            for t in m.get("transitions") or []:
                for rid, f in (t.get("reads") or {}).items():
                    fs |= {froot(x) for x in (f if f is not None else (R.get(rid) or {}).get("fields") or [])}
            if fs: out["%s.%s" % (eid, mid)] = sorted(fs)
    return out


VERB_STATE = [
    (r"(^|_)(add|create|new|insert|duplicate)(_|$)", "exist", "none", "present"),
    (r"(^|_)(delete|remove|trash)(_|$)", "exist", "present", "none"),
    (r"(^|_)(rename|set_title|retitle)(_|$)", "title", "titled", "titled2"),
    (r"(^|_)(complete|done|check)(_|$)", "status", "active", "completed"),
    (r"(^|_)(undone|reopen|uncheck|undo_complete)(_|$)", "status", "completed", "active"),
    (r"(^|_)(archive)(_|$)", "status", "active", "archived"),
    (r"(^|_)(unarchive|restore)(_|$)", "status", "archived", "active"),
    (r"(^|_)(move)(_|$)", "parent", "in", "in2"),
    (r"(^|_)(pin|star)(_|$)", "pin", "normal", "pinned"),
]
GATE_RE = re.compile(r"(?i)\b(only|requires?|required|must|unless|when (?:it )?is)\b[^\"']{0,80}")
ENUM_RE = re.compile(r"\b([a-z_]+)\s*[=:]\s*([A-Za-z]+(?:\s*/\s*[A-Za-z]+){1,6})")


def _rid(view):
    return "R_" + re.sub(r"[^\w]+", "_", str(view)).strip("_")


def driver_hints(app):
    gates, enums = {}, {}
    for dp, _, fs in os.walk(os.path.join(app, "mech")):
        if "__pycache__" in dp: continue
        for f in fs:
            if not f.endswith(".py"): continue
            try: lines = open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read().splitlines()
            except Exception: continue
            for line in lines:
                m = re.match(r'\s*"([a-z_]+)"\s*:\s*\{(.*)', line)
                if m:
                    g = GATE_RE.search(m.group(2))
                    if g: gates.setdefault(m.group(1), g.group(0).strip()[:100])
                for e in ENUM_RE.finditer(line):
                    vals = [v.strip() for v in e.group(2).split("/")]
                    if len(vals) >= 2 and len(enums) < 200: enums.setdefault(e.group(1), vals)
    return gates, enums


def init_skeleton(app):
    import datamodel as DM
    V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
    ops = DM.app_ops(app)
    ents = DM.seed_entities(app, ops, V)
    units = sorted(u for u in known_units(app) if u)
    R, reload_views = {}, {}
    for vid, v in sorted(V.items()):
        if v.get("kind") == "reload": continue
        R[_rid(vid)] = {"name": vid, "view": vid, "fields": sorted(v.get("proj_fields") or []), "src": "auto"}
        if vid + "@reload" in V: reload_views[vid] = vid + "@reload"
    specs = collections.defaultdict(set)
    for u in units:
        e = DM.attach_writer(u, ents)
        if not e: continue
        op, lab = unit_op(u)
        orig = U.parse_cell(U.parse_key(u)[1])[1]
        specs[e].add(op + (":" + orig if orig else ""))
    E = {}
    for eid, e in ents.items():
        machines = collections.OrderedDict()
        reads = {rid: None for rid, r in R.items() if any(eid in DM.words(f) or eid in str(f).lower() for f in r["fields"])}
        for spec in sorted(specs.get(eid) or []):
            op = spec.split(":")[0]
            for rx, mid, a, b in VERB_STATE:
                if re.search(rx, op) or (":" in spec and re.search(rx, spec.split(":", 1)[1].lower().replace(" ", "_"))):
                    m = machines.setdefault(mid, {"states": {}, "persist": None, "reads": dict(reads), "transitions": [], "gated": [], "src": "auto", "todo": "核对状态取值(来自快照字段)、读者与字段"})
                    m["states"].setdefault(a, a); m["states"].setdefault(b, b)
                    tid = "%s.%s.%s" % (eid, mid, re.sub(r"[^\w]+", "_", spec).strip("_"))
                    if not any(t["id"] == tid for t in m["transitions"]):
                        m["transitions"].append({"id": tid, "from": a, "to": b, "writers": [spec], "src": "auto"})
                    break
            else:
                mid = "attr"
                m = machines.setdefault(mid, {"states": {"v": "取值", "v2": "新取值"}, "persist": None, "reads": dict(reads), "transitions": [], "gated": [], "src": "auto",
                                              "todo": "按属性拆状态机(一个写端改哪个属性);未归类的写端先堆在这里"})
                m["transitions"].append({"id": "%s.attr.%s" % (eid, re.sub(r"[^\w]+", "_", spec).strip("_")), "from": "v", "to": "v2", "writers": [spec], "src": "auto"})
        if not machines:
            machines["exist"] = {"states": {"none": "不存在", "present": "存在"}, "persist": None, "reads": dict(reads), "transitions": [], "gated": [], "src": "auto",
                                 "todo": "没有挂上写端:补转移或删掉这个实体"}
        E[eid] = {"name": e.get("name") or eid, "kind": e.get("kind") or "record", "parent": e.get("parent"), "evidence": e.get("evidence") or [], "src": "auto",
                  "machines": dict(machines)}
    gates, enums = driver_hints(app)
    tc = tier(app)
    return {"version": VERSION, "app": os.path.basename(os.path.abspath(app)), "created": now(), "src": "init",
            "entities": E, "readers": R, "reload_views": reload_views, "relations": [], "cascades": [], "settings": [], "constraints": [],
            "ui_ops": [], "nav_read_steps": [],
            "_hints": {"gated_ops": gates, "enum_values": enums, "page_field": tc.get("page_field") or "page",
                       "todo": ["实体拆 / 合;每台状态机的 states 取值来自快照字段(FIELD_META / 驱动读法)",
                                "转移的 from / to 与写端(只用改数据的 op / 控件,界面开合放 ui_ops)",
                                "门控:_hints.gated_ops 里的措辞 → 状态机 gated(op、requires、把状态带到 requires 的前置 writers、reader)",
                                "关系与连带(cascades.trigger = 转移 id;child_vc 可显式写子实体属性取值类)",
                                "设置:read_via = 之后要做的写(条件 × 写,直接档);纯开关 kind=toggle(查漏档)",
                                "persist:只有确知刷新后保持才写 true(e 规则:没有同写端刷新回执仍按不持久)",
                                "constraints(可选):必填 / 唯一 / 长度上限 / 付费限制,只作 held-out 素材"]},
            "_meta": {"n_entities": len(E), "n_readers": len(R), "n_units": len(units), "tool": TOOL_VERSION}}


def merge_keep_agent(new, old):
    out = copy.deepcopy(new)
    for eid, e in (old.get("entities") or {}).items():
        if e.get("src") not in (None, "auto") or eid not in out["entities"]: out["entities"][eid] = e; continue
        for mid, m in (e.get("machines") or {}).items():
            if m.get("src") not in (None, "auto"): out["entities"][eid]["machines"][mid] = m
    for rid, r in (old.get("readers") or {}).items():
        if r.get("src") not in (None, "auto") or rid not in out["readers"]: out["readers"][rid] = r
    for k in ("relations", "cascades", "settings", "constraints", "ui_ops", "nav_read_steps"):
        if old.get(k): out[k] = old[k]
    out["reload_views"].update(old.get("reload_views") or {})
    return out


# ============================================================================ CLI
def _writers(app):
    try:
        import candidates as CA
        return CA.writers(app)
    except Exception: return {}


def report(app, write=False):
    V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
    kept = copy.deepcopy(_jsonl(os.path.join(app, "deps", "candidates.jsonl")))
    cap = copy.deepcopy(_jsonl(os.path.join(app, "deps", "cap_skipped.jsonl")))
    n0 = len(kept)
    k2, c2, st = augment(app, kept, cap, V, _writers(app), write_report=write)
    st["candidates_before"] = n0; st["candidates_after"] = len(k2)
    return st


def main(argv=None):
    ap = argparse.ArgumentParser(description="状态模型(deps/statemodel.json):init 骨架 / check 结构校验 / gen 只算不写的候选计划")
    ap.add_argument("cmd", choices=("init", "check", "gen"))
    ap.add_argument("--app", default=".")
    ap.add_argument("--force", action="store_true", help="init:覆盖已有文件(缺省保留 src ≠ auto 的 agent 条目)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    app = os.path.abspath(a.app); p = os.path.join(app, FILE)
    if a.cmd == "init":
        ok, why = applicable(app)
        if not ok: print("statemodel init:本 app 不做状态模型(%s);没有 statemodel.json 时依赖阶段一切照旧" % why); return 0
        sk = init_skeleton(app)
        old = _load(p)
        if old and not a.force: sk = merge_keep_agent(sk, old)
        _dump(p, sk)
        e, w, s = check_model(sk, app)
        print("statemodel init:%s(%s);骨架 %s;结构错误 %d、告警 %d。agent 按 _hints.todo 补全后跑 montage-forge deps statemodel check" % (
            os.path.relpath(p, app), "合并旧文件 agent 条目" if old and not a.force else "新建", json.dumps(s, ensure_ascii=False), len(e), len(w)))
        return 0
    M = _load(p)
    if a.cmd == "check":
        if M is None: print("statemodel check:没有 %s(没有时依赖阶段一切照旧)" % FILE); return 0
        e, w, s = check_model(M, app)
        ok, why = applicable(app)
        out = {"file": FILE, "applicable": ok, "why": why, "errors": e, "warnings": w, "stats": s}
        if a.json: print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            print("statemodel check:%s;%s;规模 %s" % ("通过" if not e else "%d 处错误" % len(e), why, json.dumps(s, ensure_ascii=False)))
            for x in e[:40]: print("  [错误] " + x)
            for x in w[:40]: print("  [告警] " + x)
        return 1 if e else 0
    st = report(app)
    if a.json: print(json.dumps(st, ensure_ascii=False, indent=1, default=str))
    else:
        if not st.get("enabled"): print("statemodel gen:不生效(%s)" % st.get("why")); return 0
        print("statemodel gen(只算不写):假设 %d(%s,按档 %s);新候选 %d(%s,steps_todo %d)、并入已有候选 %d、封顶放回 %d、门控补铺垫 %d;查漏档 %d/%d 组;跳过 %s" % (
            st["hypotheses"], json.dumps(st["gen"]["by_type"], ensure_ascii=False), json.dumps(st["gen"]["by_tier"], ensure_ascii=False), st["new"],
            json.dumps(st["new_by_type"], ensure_ascii=False), st["new_steps_todo"], st["merged"], st["cap_restored"], st["setup_patched"],
            len(st["probe"]["picked"]), st["probe"]["groups_total"], json.dumps(st["skipped"], ensure_ascii=False)))
        print("  生成规则挡掉:%s;e 持久取证:%s(模型标持久但无同写端刷新回执 %d 条)" % (json.dumps(st["gen"]["dropped"], ensure_ascii=False),
              json.dumps(st["gen"]["e_persist"], ensure_ascii=False), st["gen"]["e_claim_unproven"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
