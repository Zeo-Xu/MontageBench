#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, copy, glob, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heldout_common as HC

def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)

_RULES = {"on": True, "tools_off": True, "timeout": None, "tc": {}}

def configure(tc):
    tc = tc if isinstance(tc, dict) else {}
    _RULES.update(on=True, tools_off=bool(tc.get("llm_tools_off", True)), timeout=int(tc.get("heldout_llm_timeout") or 600), tc=tc)
    return _RULES

def _rules():
    import rules
    return rules

def llm(prompt, model=None, timeout=600, retries=3):
    """Invoke configured LLM CLI via MONTAGE_LLM_CMD (stdin -> stdout JSON).
    Retries on timeout or unparsable JSON; returns None on failure so callers treat the item as unreviewed."""
    import shlex
    custom = os.environ.get("MONTAGE_LLM_CMD", "").strip()
    if not custom:
        print("  llm skipped: MONTAGE_LLM_CMD is not set", flush=True)
        return None
    cmd = shlex.split(custom) + (["--model", model] if model and "--model" not in shlex.split(custom) else [])
    if _RULES.get("timeout") and timeout == 600: timeout = _RULES["timeout"]
    for k in range(retries):
        try: r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired: print("  llm timeout (try %d/%d)" % (k + 1, retries), flush=True); continue
        except FileNotFoundError: print("  llm executable not found: %s" % cmd[0], flush=True); return None
        try: txt = json.loads(r.stdout).get("result") or ""
        except Exception: txt = r.stdout
        m = re.search(r"\{[\s\S]*\}", txt or "")
        try:
            if m: return json.loads(m.group(0))
        except Exception: pass
        print("  llm unparsable output (try %d/%d)" % (k + 1, retries), flush=True)
    return None

DEFAULT_TOKEN_RULES = [
    {"keys": ["query", "q"], "re": r"(?:^|\s)(-?)((?:is|has):[\w-]+)", "norm": r"\1\2"},
    {"keys": ["query", "q"], "re": r"(?:^|\s)(-?)((?:in|from|to|status|tag):)", "norm": r"\1\2"},
    {"keys": ["query", "q"], "re": r"(?:^|\s)(-?)#[\w-]+", "norm": r"\1#"},
    {"keys": ["query", "q"], "re": r"(?:^|\s)(-?)@[\w-]+", "norm": r"\1@"},
    {"keys": ["query", "q"], "re": r"(?:^|\s)(OR)(?:\s|$)", "norm": r"\1"},
    {"keys": ["query", "q"], "re": r"(\")[^\"]+\"", "norm": r"\1"},
    {"keys": ["text", "items", "note"], "re": r"^(\[ \]|\[x\]|#{1,3} |> |- |\* |1\. )", "norm": r"start:\1"},
    {"keys": ["text", "items", "note"], "re": r"(?:^|\s)#[A-Za-z][\w-]*", "norm": "#tag"},
    {"keys": ["text", "items", "note"], "re": r"(?:^|\s)@[A-Za-z][\w-]*", "norm": "@mention"},
    {"keys": ["key", "keys"], "re": r"^(.+)$", "norm": r"key:\1"},
    {"keys": ["then"], "re": r"^((?:ctrl|alt|shift|cmd|meta)(?:\+[\w/\-]+)+|enter|escape|tab|backspace|delete|end|home)$", "norm": r"key:\1"},
]

def tokens_of(step, rules, search_ops=None):
    out = set(); a_ = step.get("args") or {}
    for r in rules:
        if r.get("ops") and step.get("op") not in r["ops"]: continue
        for k in r["keys"]:
            v = a_.get(k)
            vals = v if isinstance(v, list) else ([v] if isinstance(v, str) else [])
            for s in vals:
                if not isinstance(s, str): continue
                for line in (s.split("\n") if r["re"].startswith("^") else [s]):
                    for m in re.finditer(r["re"], line):
                        out.add(m.expand(r["norm"]).strip().lower() if not r["norm"].startswith("key:") else "key:" + m.group(1).strip().lower())
    return out

def lifecycle_of(step, lops):
    for name, specs in HC.norm_lifecycle_ops(lops).items():
        for spec in (specs if isinstance(specs, list) else [specs]):
            if step.get("op") == spec.get("op") and all((step.get("args") or {}).get(k) == v for k, v in (spec.get("args") or {}).items()): return name
    return None

def load(app):
    P = lambda *x: os.path.join(app, *x)
    tc = HC.norm_tc(json.load(open(P("tier_config.json"), encoding="utf-8")) if os.path.exists(P("tier_config.json")) else {})
    L = json.load(open(P("tasks/ledger.json"), encoding="utf-8")); L = L["tasks"] if isinstance(L, dict) else L
    return P, tc, L

def D_get(state, path):
    cur = state
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur

def main_tasks(L): return [t for t in L if not t.get("twin_of") and not t.get("nav_task")]

def probe_runs(P, tid):
    for d in ("oracle_generation_probe", "oracle_generation"):
        p = P(d, tid + ".json")
        if os.path.exists(p):
            try:
                o = json.load(open(p, encoding="utf-8"))
                rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
                if rs: return rs
            except Exception: pass
    return []

def probe_states(P, tid):
    for d in ("oracle_generation_probe", "oracle_generation"):
        p = P(d, tid + ".json")
        if os.path.exists(p):
            try:
                o = json.load(open(p, encoding="utf-8"))
                for r in o.get("runs") or []:
                    if not r.get("op_errors"): return [s if isinstance(s, dict) else {} for s in r.get("states") or []]
            except Exception: pass
    return []

# ------------------------------------------------------------------ H1 catalog
def cmd_catalog(app, a):
    P, tc, L = load(app)
    page_field = tc.get("page_field") or "page"; home_op = tc.get("home_op") or "home"; nav_ops = set(tc.get("nav_ops") or []) | {home_op}
    free_keys = set(tc.get("heldout_free_keys") or ["text", "items", "query", "q", "note", "delta"])
    obj_keys = set(tc.get("heldout_object_keys") or ["find", "parent", "target", "into", "a", "b"])
    rules = tc.get("heldout_token_rules") or DEFAULT_TOKEN_RULES; lops = tc.get("lifecycle_ops") or {"undo": {"op": "undo"}, "redo": {"op": "redo"}, "reload": {"op": "reload"}}
    fields_j = json.load(open(P("fields.json"), encoding="utf-8")) if os.path.exists(P("fields.json")) else {}
    reader_ops = tc.get("reader_ops") or {}; doms = tc.get("control_domains") or {}
    exact_ = set(tc.get("exact_fields") or [])
    excl = set(tc.get("ubiq_fields") or []) | set(tc.get("volatile_fields") or []) | set(tc.get("probe_ignore_fields") or []) | set(tc.get("heldout_exclude_fields") or [])
    nonvis = set(tc.get("nonvisible_fields") or [])
    ck_ = tc.get("record_content_key") or "head"; recs = set(tc.get("record_fields") or [])
    eff_by_page = collections.defaultdict(list); task_pages = {}
    try: RL = _rules()
    except Exception as e: print("gen_heldout catalog: FAIL — rules 不可用(%s);结果字段要经 rules.assertable 过滤" % e); sys.exit(2)
    life_ops = HC.life_set(tc); big_min = int(RL.cfg(tc, "big_struct_min_keys")); hrf_all = tc.get("heldout_result_fields") or {}
    enter_cands = collections.defaultdict(collections.Counter); start_pages = set(); quirks = collections.defaultdict(set)
    forced_rf = collections.defaultdict(lambda: collections.defaultdict(set)); config_errors = []; n_unassertable = collections.Counter()
    sel = collections.defaultdict(dict)
    for hf in glob.glob(P("exploration", "web", "*.html")):
        h = open(hf, encoding="utf-8", errors="ignore").read(); pg = os.path.basename(hf)[:-5]
        for m in re.finditer(r'<select[^>]*\bid="([^"]+)"[^>]*>(.*?)</select>', h, re.S):
            sel[pg][m.group(1)] = [v.strip() for v in re.findall(r"<option[^>]*>([^<]*)</option>", m.group(2)) if v.strip()]
    def out_field(slug, shape):
        io = dict(tc.get("rule_io") or {}, **((tc.get("rule_io_by_shape") or {}).get(shape) or {}), **((tc.get("rule_io_by_slug") or {}).get(slug) or {}))
        return io.get("out_field")
    inv = {}
    ip = P("exploration/dependency_inventory.jsonl")
    if os.path.exists(ip): inv = {json.loads(l)["id"]: json.loads(l) for l in open(ip, encoding="utf-8") if l.strip()}
    pages = {}; tokens = collections.Counter(); life = collections.Counter(); life_pages = collections.defaultdict(set); rf = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    def pg_(slug):
        return pages.setdefault(slug, {"enter": None, "main_tasks": [], "ops": {}, "result_fields": {}, "summary": "", "shape": None, "examples": []})
    deferred = HC.deferred_ids(app) if tc.get("heldout_deferred_exclude", True) is not False else set()
    pruned = HC.pruned_ids(app)
    for t in main_tasks(L):
        if t.get("tier") == "cross_feature": continue
        if t.get("id") in deferred or t.get("id") in pruned: continue
        steps = t.get("clean_steps") or []; RS = probe_runs(P, t["id"]); S = RS[0] if RS else []
        has_pf = bool(S) and any(page_field in s for s in S)
        pages_of = [(S[i + 1].get(page_field) if has_pf and i + 1 < len(S) else None) or "_app" for i in range(len(steps))]
        task_pages[t["id"]] = pages_of
        if S and has_pf and S[0].get(page_field): start_pages.add(S[0].get(page_field))
        for i_, st_ in enumerate(steps):
            for v_ in (st_.get("args") or {}).values():
                if isinstance(v_, str): quirks[pages_of[i_]] |= RL.quirk_features(v_, tc)
            if st_.get("op") in nav_ops and (i_ == 0 or pages_of[i_] != pages_of[i_ - 1]):
                prev_pg = pages_of[i_ - 1] if i_ > 0 else ((S[0].get(page_field) if (S and has_pf) else None) or "_app")
                enter_cands[pages_of[i_]][J([prev_pg, st_])] += 1
        for slug_ in set(pages_of):
            n_ = HC.demo_steps([st for st, pg in zip(steps, pages_of) if pg == slug_], tc)
            if n_: eff_by_page[slug_].append(n_)
        e = inv.get(t.get("rep_edge")) or {}; shape = ((e.get("template") or {}).get("shape")) or e.get("shape")
        last_home = 0
        for i, st in enumerate(steps):
            op = st.get("op"); slug = pages_of[i]; p = pg_(slug)
            if op == home_op: last_home = i
            if t["id"] not in p["main_tasks"]: p["main_tasks"].append(t["id"])
            if not p["summary"]: p["summary"] = (e.get("invariant") or t.get("objective") or "")[:140]
            if shape and not p["shape"]: p["shape"] = shape
            if op in nav_ops:
                ent = steps[last_home:i + 1]
                if all(x.get("op") in nav_ops for x in ent) and (i == 0 or pages_of[i] != pages_of[i - 1]):
                    if p["enter"] is None or len(ent) < len(p["enter"]): p["enter"] = [dict(x) for x in ent]
                continue
            tokens.update(tokens_of(st, rules)); lc = lifecycle_of(st, lops)
            if lc: life[lc] += 1; life_pages[lc].add(slug)
            o = p["ops"].setdefault(op, {"n": 0, "args": {}}); o["n"] += 1
            ctl_ = HC.ctl_key(st)
            if ctl_ not in p.setdefault("controls", []): p["controls"].append(ctl_)
            for k, v in (st.get("args") or {}).items():
                kind = HC.arg_kind(op, k, v, tc, fields_j, free_keys, obj_keys)
                ak = o["args"].setdefault(k, {"kind": kind, "seen": [], "domain": None})
                if v not in ak["seen"] and (ak["kind"] != "free" or len(ak["seen"]) < 12): ak["seen"].append(v)
            if op == "select":
                cid = HC.ctl_id(st.get("args") or {}, tc); vk = o["args"].setdefault("value@" + str(cid), {"kind": "enum", "seen": [], "domain": None})
                vk["domain"] = sel.get(slug, {}).get(cid) or doms.get(str(cid)) or vk["domain"]
                if (st.get("args") or {}).get("value") not in vk["seen"]: vk["seen"].append((st.get("args") or {}).get("value"))
            if op == "check":
                o["args"].setdefault("on", {"kind": "enum", "seen": [], "domain": None})["domain"] = [True, False]
            if len(S) > i + 1:
                ch = {k for k in S[i + 1] if not k.startswith("_") and k not in nonvis and J(S[i + 1].get(k)) != J(S[i].get(k)) and S[i + 1].get(k) not in (None, "", [], {})}
                recs |= {k for k in ch if isinstance(S[i + 1].get(k), dict) and ck_ in S[i + 1][k]}
                ch = {k for k in ch if all(len(R) > i + 1 and J(R[i + 1].get(k)) == J(S[i + 1].get(k)) for R in RS)}
                if op in life_ops:
                    ch |= {k for k in S[i + 1] if not k.startswith("_") and k not in nonvis and S[i + 1].get(k) not in (None, "", [], {}) and J(S[i + 1].get(k)) == J(S[i].get(k))
                           and any(J(S[j_ + 1].get(k)) != J(S[j_].get(k)) for j_ in range(0, i)) and all(len(R) > i + 1 and J(R[i + 1].get(k)) == J(S[i + 1].get(k)) for R in RS)}
                if exact_: ch &= exact_
                ok_ch = set()
                for k in ch:
                    okk, why_ = RL.assertable(tc, k, slug, S[i + 1])
                    if okk: ok_ch.add(k)
                    else: n_unassertable[why_] += 1
                ch = ok_ch
                for k in [k for k in ch if isinstance(S[i + 1].get(k), dict) and len(S[i + 1][k]) >= big_min]:
                    ch.discard(k); cur_, prev_ = S[i + 1][k], (S[i].get(k) if isinstance(S[i].get(k), dict) else {})
                    for sub in sorted(cur_):
                        if J(cur_.get(sub)) != J(prev_.get(sub)) and all(len(R) > i + 1 and isinstance(R[i + 1].get(k), dict) and J(R[i + 1][k].get(sub)) == J(cur_.get(sub)) for R in RS):
                            ch.add("%s/%s" % (k, sub))
                for f_ in hrf_all.get(op) or []:
                    v_ = D_get(S[i + 1], f_)
                    if "/" not in f_ and isinstance(v_, (dict, list)) and len(v_) >= big_min:
                        msg = "heldout_result_fields.%s 含整结构字段 %s(≥ %d 项): 应写成 字段/子键" % (op, f_, big_min)
                        if msg not in config_errors: config_errors.append(msg)
                        continue
                    if J(v_) != J(D_get(S[i], f_)) and v_ not in (None, "", [], {}) and RL.assertable(tc, f_, slug, S[i + 1])[0]: forced_rf[slug][op].add(f_)
                pri = ch & (set(reader_ops.get(op) or []) | {out_field(slug, shape)} | set((tc.get("heldout_result_fields") or {}).get(op) or []))
                gen = ch - excl if not pri else set()
                for k in pri: rf[slug][op][k] += 10
                for k in gen: rf[slug][op][k] += 1
        if steps:
            ex = pg_(pages_of[-1])["examples"]
            if len(ex) < 3: ex.append((t.get("objective") or "")[:100])
    for slug, p in pages.items():
        for op, o in p["ops"].items():
            for k, ak in o["args"].items():
                if ak["kind"] == "enum" and not ak["domain"]: ak["domain"] = doms.get("%s.%s" % (op, k)) or None
        of = out_field(slug, p["shape"])
        for op, c in rf[slug].items():
            for k in list(c):
                if k.endswith("Str") and k[:-3] in c: del c[k]
        p["result_fields"] = {op: ([of] if of in c else []) + [k for k, _ in c.most_common(3) if k != of][: 2 - (of in c)] for op, c in rf[slug].items()}
        for op, fs in forced_rf[slug].items():
            p["result_fields"][op] = list(dict.fromkeys((p["result_fields"].get(op) or []) + sorted(fs)))
        p["quirks_shown"] = sorted(quirks.get(slug) or [])
        if of: p["out_field"] = of
        pe = (tc.get("page_enter") or {}).get(slug)
        if pe: p["enter"] = [dict(x) for x in pe]; p["enter_from"] = "page_enter"
        if p["enter"] is None: p["enter"] = []
        op_ = (tc.get("object_pages") or {}).get(slug)
        if op_: p["object_page"] = {"create_page": op_.get("create_page"), "create_op": op_.get("create_op"), "prefix_ops": op_.get("prefix_ops") or []}
        p["step_floor"] = HC.page_floor(eff_by_page.get(slug), HC.cfg(tc, "heldout_step_floor_cap"))
    ops_json = set(json.load(open(P("mech", "ops.json"), encoding="utf-8"))) if os.path.exists(P("mech", "ops.json")) else None
    for slug, p in pages.items():
        if p["enter"] or not enter_cands.get(slug): continue
        for key_, _n in enter_cands[slug].most_common():
            prev_pg, st_ = json.loads(key_)
            if prev_pg in start_pages or prev_pg == "_app": p["enter"] = [st_]; p["enter_from"] = "first_nav"; break
            pv = pages.get(prev_pg) or {}
            if pv.get("enter") and pv.get("enter_from") != "first_nav": p["enter"] = [dict(x) for x in pv["enter"]] + [st_]; p["enter_from"] = "first_nav_via:%s" % prev_pg; break
    for slug, p in pages.items():
        if not p["enter"] and slug in start_pages and (ops_json is None or home_op in ops_json): p["enter"] = [{"op": home_op, "args": {}}]; p["enter_from"] = "home_op"
        if not p["enter"] and slug not in start_pages and slug != "_app": p["enter_unknown"] = True
    ex_shapes = set(tc["heldout_exclude_shapes"] if "heldout_exclude_shapes" in tc else ["info"])
    pages = {k: v for k, v in pages.items() if v["ops"] and v.get("shape") not in ex_shapes and any(fs for op, fs in v.get("result_fields", {}).items() if op not in life_ops)}
    for slug, p in pages.items():
        rp = P("exploration", "rule_inputs", slug + ".json")
        if os.path.exists(rp):
            try: ri = json.load(open(rp, encoding="utf-8")); p["rules"] = [r["rule"][:110] for r in ri.get("rules") or [] if len(r.get("rule") or "") > 25][:6]
            except Exception: pass
    deps = []; n_shallow = 0
    dp = P("exploration", "dep_denominator.json")
    ws_deps, ws_info = HC.workspace_deps(app, tc, pages)
    if ws_deps is not None:
        deps = ws_deps; n_shallow = sum(1 for v in ws_info["skipped"].values() if v.startswith("深度"))
        for d in deps:
            for sl in dict.fromkeys([d["writer_page"], d["reader_page"]]):
                if d["text"] not in pages[sl].setdefault("deps", []) and len(pages[sl]["deps"]) < 4: pages[sl]["deps"].append(d["text"])
    elif os.path.exists(dp):
        for d in json.load(open(dp, encoding="utf-8")).get("signed") or []:
            if HC.dep_depth(d, tc) != "deep": n_shallow += 1; continue
            tp = task_pages.get(d.get("src_task")) or []; si = (d.get("src_steps") or [None])[0]
            wp = d.get("writer_page") or (tp[si] if isinstance(si, int) and 0 <= si < len(tp) else None)
            if wp not in pages:
                wp = next((sl for sl, p in pages.items() if d.get("src_task") in p["main_tasks"] and d.get("writer_op") in p["ops"]), None)
            rp = d.get("reader_page") or wp
            if wp not in pages or rp not in pages: continue
            wa = (d.get("write_steps") or [{}])[0].get("args") or {}
            how = "after reloading the page" if d.get("synthetic") == "reload" else ("on page %s" % rp if rp != wp else "after leaving and coming back")
            line = "%s(%s) on %s stays in effect for a later %s %s (state: %s)" % (d["writer_op"], J(wa)[:60], wp, d.get("reader_op"), how, d.get("field"))
            deps.append({"dep_id": d["dep_id"], "writer_page": wp, "reader_page": rp, "writer_op": d["writer_op"], "write_args": wa, "reader_op": d.get("reader_op"),
                         "field": d.get("field"), "synthetic": d.get("synthetic") or False, "text": line})
            for sl in dict.fromkeys([wp, rp]):
                if line not in pages[sl].setdefault("deps", []) and len(pages[sl]["deps"]) < 4: pages[sl]["deps"].append(line)
    cat = {"pages": pages, "tokens": sorted(tokens), "lifecycle": sorted(life), "lifecycle_pages": {k: sorted(v) for k, v in sorted(life_pages.items())},
           "page_field": page_field, "ts": time.time(), "deps": deps, "shallow_deps_skipped": n_shallow,
           "deps_source": ws_info if ws_deps is not None else {"source": "dep_denominator" if os.path.exists(dp) else "none"},
           "record_fields": sorted(recs), "config_errors": config_errors, "unassertable_skipped": dict(n_unassertable),
           "note": "只收 shown 主干里被操作过的 (页面, op, 控件) / 语法符号 / 生命周期动作;enum 取值域 domain 为全部合法取值(未知则为 null,取值自由)"}
    if deferred:
        only = HC.deferred_only_cells(app, L, tc, page_field, deferred)
        cat["deferred_only"] = sorted("%s::%s" % pc for pc in only); cat["deferred_tasks"] = sorted(deferred)
        HC.write_deferred_catalog(app, only, deferred)
    sc_ = HC.heldout_scope(app, tc)
    if sc_ is not None:
        cat = HC.scope_catalog(cat, sc_, tc); pages = cat["pages"]; deps = cat["deps"]
    os.makedirs(P("exploration", "heldout"), exist_ok=True)
    json.dump(cat, open(P("exploration", "heldout", "catalog.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout catalog: pages=%d ops=%d tokens=%d lifecycle=%s deep_deps=%d (shallow skipped %d) record_fields=%s step_floor(median)=%s" % (
        len(pages), sum(len(p["ops"]) for p in pages.values()), len(tokens), sorted(life), len(deps), n_shallow, sorted(recs),
        HC.page_floor([p["step_floor"] for p in pages.values()], 99)))
    if n_unassertable: print("  结果字段经 rules.assertable 去掉:", dict(n_unassertable))
    if sc_ is not None:
        c_ = cat["scope_excluded"]["counts"]
        print("  held-out 范围过滤(%s):范围内 %d 页(主干引用 %d)/ 移出范围外 %d 页(主干引用 %d、格 %d)、依赖 %d、生命周期 %d;只在范围外页的展示题 %d 道(留冻结包,不作出题来源)→ catalog.scope_excluded" % (
            cat["scope_excluded"]["scope_src"], c_["pages_in"], c_["main_task_refs_in"], c_["pages_out"], c_["main_task_refs_out"], c_["cells_out"], c_["deps_out"], c_["lifecycle_out"], c_["tasks_only_out_of_scope"]))
    eu = sorted(sl for sl, p in pages.items() if p.get("enter_unknown"))
    if eu: print("  进页步未知(enter_unknown,build 会拒收用到它们的场景;在 tier_config.page_enter 里写):", eu[:20])
    for m_ in config_errors: print("  拒收配置:", m_)

# ------------------------------------------------------------------ H2 scenarios
POINT_DEF = {
    "A": "option combination: >=2 settings/controls simultaneously at non-default values acting on the same input (logic_spec: {\"point\":\"A\",\"steps\":[indices of the setting steps]})",
    "B": "order: the order of two groups of operations is part of the task meaning and changes the result (logic_spec: {\"point\":\"B\",\"blocks\":[[i,j],[k,l]]} two contiguous step ranges, j<k)",
    "C": "repetition/accumulation/reversal: the same operation done several times, toggled back and forth, or reversed (logic_spec: {\"point\":\"C\",\"steps\":[indices of the repeated/reversing steps, first occurrence first]})",
    "D": "context: an operation applied on a non-clean existing state (existing content, nested items, typing first and changing a setting afterwards, inside a zoomed/filtered view) where the result differs from doing the same operation on a clean state (logic_spec: {\"point\":\"D\",\"steps\":[indices of the steps that build the context],\"target\":index of the operation that acts on that context})",
    "E": "lifecycle: the result after a lifecycle action (undo several times, redo, reload, leave and come back) (logic_spec: {\"point\":\"E\",\"step\":index of the lifecycle step})",
    "F": "data flow: the output of one feature is the input of another: copy the result, then use \"$CLIP\" as the text argument of the next input step (= paste) (logic_spec: {\"point\":\"F\",\"step\":index of the upstream input step,\"alt\":{the same args with a different realistic input}})",
}

def demonstrated(ak):
    if ak.get("domain") and set(map(str, ak["domain"])) <= {"True", "False"}: return ak["domain"]
    return ak.get("seen") or []

def catalog_text(cat):
    lines = []
    for slug, p in sorted(cat["pages"].items()):
        lines.append("PAGE %s — %s" % (slug, p.get("summary") or ""))
        for op, o in sorted(p["ops"].items()):
            parts = []
            for k, ak in o["args"].items():
                if k.startswith("value@"): continue
                if ak["kind"] == "free": parts.append("%s: <free %s>" % (k, "number" if k == "delta" else "text"))
                elif ak["kind"] == "object": parts.append("%s: <name of an item created earlier in this task>" % k)
                elif ak["kind"] == "name": parts.append("%s: <any realistic name / text / date: a new one, or an item that exists at that point, e.g. %s>" % (k, json.dumps(ak.get("seen", [])[:3], ensure_ascii=False)[:120]))
                else: parts.append("%s ∈ %s" % (k, json.dumps(demonstrated(ak), ensure_ascii=False)[:160]))
            if op == "select":
                for k, ak in o["args"].items():
                    if k.startswith("value@"): parts.append("value for id=%s ∈ %s" % (k[6:], json.dumps(demonstrated(ak), ensure_ascii=False)[:200]))
            lines.append("   - %s(%s)" % (op, "; ".join(parts)))
        if p.get("examples"): lines.append("   (already shown in the demo video, do NOT just repeat: %s)" % " | ".join(p["examples"][:2]))
        if p.get("rules"): lines.append("   site help text (behaviour notes; use them to pick meaningful real inputs, never quote them): %s" % " | ".join(p["rules"][:4]))
        if p.get("deps"): lines.append("   state that persists (real-app verified): %s" % " | ".join(p["deps"][:3]))
        if "quirks_shown" in p:
            QN = {"em_en_dash": "en/em dashes (– —)", "time_colon": "clock times like 10:30", "ampersand": "the & sign", "emoji": "emoji", "fraction_feet": "feet/inch fractions like 5' 3\" or 1/2 ft"}
            shown_q = [QN.get(q, q) for q in p["quirks_shown"]]
            lines.append("   input special characters: %s; do NOT use these other kinds on this page: %s" % (
                ("allowed (demonstrated): " + ", ".join(shown_q)) if shown_q else "none of the special kinds below was demonstrated here",
                ", ".join(v for k, v in QN.items() if k not in p["quirks_shown"]) or "(none)"))
    lines.append("SYNTAX / OPERATORS / SHORTCUTS available (use ONLY these inside text/query/key args): %s" % (", ".join(cat["tokens"]) or "(none)"))
    lines.append("LIFECYCLE actions available: %s" % (", ".join(cat["lifecycle"]) or "(none)"))
    return "\n".join(lines)

def cmd_scenarios(app, a):
    P, tc, L = load(app); cat = HC.load_catalog(app, tc)
    plan = dict((x.split(":")[0], int(x.split(":")[1])) for x in (a.plan or "").split(",") if ":" in x) or {k: v for k, v in (tc.get("heldout_quota") or {"A": 8, "B": 6, "C": 8, "D": 8, "E": 5, "F": 5}).items()}
    if not cat["lifecycle"]: plan.pop("E", None)
    multi_page = len([s for s in cat["pages"] if s != "_app"]) >= 2
    if not multi_page: plan.pop("F", None) if not any("copy" in p["ops"] for p in cat["pages"].values()) else None
    ctext = catalog_text(cat); out = []; bad = []; clip_ops = tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"]
    sp = P("exploration", "heldout", "scenarios.json")
    prev = json.load(open(sp, encoding="utf-8")) if (os.path.exists(sp) and a.append) else {"scenarios": [], "rejected": []}
    for point, n in plan.items():
        left = n
        while left > 0:
            k = min(a.per_call, left); left -= k
            prompt = ("You design held-out test tasks for an app that was reconstructed from demo videos. Each task must be something a REAL user would do with this app,\n"
                      "built ONLY from the pages, operations, argument values and syntax listed below (they all appeared in the videos; any legal value of a listed control is allowed, inputs are free).\n"
                      "Write %d tasks that each REQUIRE this logic point:\n  %s: %s\n"
                      "Scope: use %s.\nRules:\n"
                      "- goal: one sentence of user intent (no expected outputs, no internal field names). input content must be realistic (real names, real code, real amounts), never 'abc'/'hello world'.\n"
                      "- steps: list of {\"page\":<PAGE slug>,\"op\":<op>,\"args\":{...},\"check\":true|false}. Do NOT add navigation steps (they are inserted automatically). "
                      "Mark check=true on every step whose visible result the user looks at (>=1, the last one usually). No pointless test-style actions (repeated copy/undo/clear) unless the scenario needs them.\n"
                      "- object args (find/parent/target…) must name items created earlier in the same task.\n"
                      "- NEVER type a value the app is supposed to compute. To carry a result into the next feature: copy it, then give \"$CLIP\" as the text of the next input step (allowed ops for $CLIP: %s) or use a paste op if listed.\n"
                      "- the logic point must be essential: without it the goal cannot be reached. Do not just replay one of the demo examples.\n"
                      "- REALISM (a strict reviewer rejects anything below 4/5): an everyday work/personal task with real content (emails, invoices, code, reports, lists). "
                      "NO puzzles, escape rooms, riddles, secret messages, double encryption for fun, 'test both options' framing, or arbitrary starting values (real data with apostrophes/accents/acronyms/multi-line/numbers is welcome). Option/dropdown values: only the listed (demonstrated) ones. "
                      "NO staged mistakes (typing a wrong value just to undo it); undo/redo only when the user genuinely changes their mind about an edit they meant. "
                      "Do not chain tools a user would not chain; do not take a roundabout route when one tool does the job directly.\n"
                      "- when an input step must replace existing content, clear it first if the app needs that; never let content be duplicated by accident.\n"
                      "- logic_spec: list of objects as defined above (indices are 0-based into your steps). why_logic: one sentence.\n"
                      "Output JSON only: {\"scenarios\":[{\"goal\":…,\"scope\":\"S|M\",\"logic_points\":[\"%s\",…],\"why_logic\":…,\"steps\":[…],\"logic_spec\":[…]}]}\n\n%s") % (
                      k, point, POINT_DEF[point], "a single page (S) or 2-3 pages chained (M)" if multi_page else "the single app view (S)", ", ".join(clip_ops), point, ctext)
            j = llm(prompt, a.model) or {}
            for sc in j.get("scenarios") or []:
                why = validate_scenario(sc, cat, tc)
                sc["_plan_point"] = point
                if why: bad.append({"goal": sc.get("goal"), "why": why, "point": point}); continue
                out.append(sc)
            print("  [%s] got %d ok so far, %d rejected" % (point, len(out), len(bad)), flush=True)
    allsc = prev["scenarios"] + out
    json.dump({"scenarios": allsc, "rejected": prev.get("rejected", []) + bad, "plan": plan, "model": a.model, "ts": time.time()}, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout scenarios: ok=%d (+%d) rejected=%d → %s" % (len(allsc), len(out), len(bad), os.path.relpath(sp, app)))

def page_text(cat, slug):
    sub = dict(cat, pages={slug: cat["pages"][slug]}); return catalog_text(sub).rsplit("\nSYNTAX", 1)[0]

def ctl_of(st):
    return HC.ctl_key(st)          # = units.control_cell

def difficulty_text(tc, floor):
    return ("- DIFFICULTY FLOOR (machine-checked; tasks below it are discarded): every task needs >=%d logic_spec entries (they may repeat a letter on different parts of the task), "
            ">=%d steps marked check=true (intermediate results the user really looks at, not only the final one), and >=%d effective steps (navigation, clearing and closing dialogs do not count). "
            "Reach it by doing MORE OF THE REAL JOB (another setting that matters for this content, a second input, revising an earlier choice, carrying a result on), never by padding with pointless actions — "
            "a reviewer drops every step that does not serve the goal.\n"
            "- EDGE INPUTS: across these tasks at least one input per page sits at a boundary of the page's behaviour (use the site help text): an empty or very long line, mixed scripts, "
            "leading/trailing spaces, punctuation-only words, numbers inside words, already-converted text — still something a real user would paste.\n") % (
            HC.cfg(tc, "heldout_min_points"), HC.cfg(tc, "heldout_min_checks"), floor)

def load_scenarios(P, fresh=False):
    sp = P("exploration", "heldout", "scenarios.json")
    return sp, (json.load(open(sp, encoding="utf-8")) if (os.path.exists(sp) and not fresh) else {"scenarios": [], "rejected": []})

def used_cells(scs):
    used = collections.defaultdict(set)
    for sc in scs:
        cur = None
        for st in sc.get("steps") or []:
            cur = st.get("page") or cur or sc.get("_plan_page")
            used[cur].update(HC.step_cells(st))
    return used

def cmd_cover(app, a):
    import math, concurrent.futures as cf
    P, tc, L = load(app); cat = HC.load_catalog(app, tc)
    clip_ops = tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"]
    others = "\n".join("- %s: %s | ops: %s" % (sl, (p.get("summary") or "")[:90], ", ".join(sorted(p["ops"]))[:120]) for sl, p in sorted(cat["pages"].items()))
    defs = "\n".join("  %s: %s" % (k, v) for k, v in POINT_DEF.items() if k != "E" or cat["lifecycle"])
    def ask(slug, k, must):
        prompt = ("You design held-out test tasks for an app reconstructed from demo videos. Write %d tasks, each a REAL everyday user task CENTERED ON the page below "
                  "and going DEEPER than the demo: the user needs several of the page's controls together on their own content. A task may continue on other pages "
                  "(passing data via copy then \"$CLIP\") when the job naturally needs it.\n"
                  "Across the %d tasks, use EVERY one of these items of the main page at least once (\"select:<id>=<value>\" means choosing that option in that dropdown): %s.\n"
                  "Use only pages/ops/args/syntax listed. Option/dropdown/mode values: ONLY the values listed (they are the ones demonstrated in the videos). Text inputs are free. Logic points:\n%s\n"
                  "Rules:\n- goal: one sentence of user intent (no expected outputs, no field names); realistic content (real names, real code, real amounts), never 'abc'/'hello world'.\n"
                  "- INPUT CONTENT like real users' data, deliberately varied: names with apostrophes/accents (O'Brien, José Álvarez), acronyms and brand casing (NASA, iPhone, McDonald's), "
                  "multi-line text, punctuation, numbers/dates/amounts, emoji or non-Latin script where natural.\n%s"
                  "- scope: S (one page) or M (several pages chained via $CLIP).\n"
                  "- steps: list of {\"page\":<slug>,\"op\":<op>,\"args\":{...},\"check\":true|false}; no navigation steps (inserted automatically); check=true on every step whose visible result the user looks at.\n"
                  "- REALISM (strict reviewer rejects < 4/5): no puzzles, riddles, escape rooms, secret messages, staged mistakes, 'test both options' framing, arbitrary starting values; no roundabout tool chains.\n"
                  "- keep the in-page order of operations the video uses (e.g. pick a mode/tab first, then type) unless changing that order IS the logic point (then declare D and why).\n"
                  "- NEVER type a value the app is supposed to compute; to reuse a result copy it and give \"$CLIP\" as the text of the next input step (ops allowed for $CLIP: %s).\n"
                  "- when an input step must replace existing content, clear it first.\n"
                  "- logic_spec as defined above (0-based indices into your steps); why_logic: one sentence.\n"
                  "Output JSON only: {\"scenarios\":[{\"goal\":…,\"scope\":\"S|M\",\"logic_points\":[…],\"why_logic\":…,\"steps\":[…],\"logic_spec\":[…]}]}\n\n"
                  "MAIN PAGE:\n%s\n\nOTHER PAGES:\n%s\n\nSYNTAX/OPERATORS available: %s\nLIFECYCLE actions available: %s") % (
                  k, k, ", ".join(must), defs, difficulty_text(tc, HC.step_floor(cat, {slug}, tc)), ", ".join(clip_ops), page_text(cat, slug), others,
                  ", ".join(cat["tokens"]) or "(none)", ", ".join(cat["lifecycle"]) or "(none)")
        j = llm(prompt, a.model) or {}; ok, bad = [], []
        for sc in j.get("scenarios") or []:
            why = validate_scenario(sc, cat, tc); sc["_plan_page"] = slug; sc["_plan_point"] = "cover"
            (bad if why else ok).append(sc if not why else {"goal": sc.get("goal"), "why": why, "page": slug})
        return slug, ok, bad
    sp, prev = load_scenarios(P, a.fresh)
    pages = [sl for sl in sorted(cat["pages"]) if not a.only or sl in a.only.split(",")]
    out, bad = [], []
    def gaps():
        used = used_cells(prev["scenarios"] + out); js = []
        for sl in pages:
            miss = [c for c in HC.page_cells(cat["pages"][sl], tc) if c not in used[sl]]
            if miss: js.append((sl, max(1, min(a.max_per_page, math.ceil(len(miss) / 4.0))), miss))
        return js
    def run(jobs_):
        with cf.ThreadPoolExecutor(a.workers) as ex:
            for slug, ok, b in ex.map(lambda j: ask(*j), jobs_):
                out.extend(ok); bad.extend(b); print("  [%s] ok=%d rejected=%d %s" % (slug, len(ok), len(b), [x["why"] for x in b][:3]), flush=True)
    jobs = gaps(); print("cover: %d pages with uncovered cells (%d cells) after chains/tstate" % (len(jobs), sum(len(j[2]) for j in jobs)), flush=True)
    for rnd in range(a.cover_rounds):
        if not jobs: break
        run(jobs); jobs = gaps()
        if jobs: print("cover round %d: %d pages still have uncovered cells" % (rnd + 1, len(jobs)), flush=True)
    prev["scenarios"] = prev["scenarios"] + out; prev["rejected"] = prev.get("rejected", []) + bad
    json.dump(prev, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    left = {sl: miss for sl, _, miss in jobs}
    json.dump(left, open(P("exploration", "heldout", "cover_gaps.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout cover: +%d scenarios (%d rejected); uncovered cells left: %d on %d pages → exploration/heldout/cover_gaps.json" % (len(out), len(bad), sum(map(len, left.values())), len(left)))

def cmd_chains(app, a):
    import math
    P, tc, L = load(app); cat = HC.load_catalog(app, tc)
    if not a.chains: a.chains = math.ceil(HC.cfg(tc, "heldout_min_tasks") * HC.cfg(tc, "heldout_chain_ratio"))
    clip_ops = tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"]
    want = {4: round(a.chains * 0.2), 2: round(a.chains * 0.1)}; want[3] = a.chains - want[4] - want[2]
    pairs = collections.Counter(); ok_all = []; bad_all = []; tries = 0
    pairs.update(_seed_pairs(P, L))
    fz = chains_feasibility(cat, pairs, a.pair_cap, want)
    os.makedirs(P("logs"), exist_ok=True); json.dump(fz, open(P("logs", "chains_feasibility.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if fz["capped"]: print("  chains 可行上限:%s(计划 %s)→ 降到 %s;见 logs/chains_feasibility.json" % (fz["feasible"], fz["planned"], fz["want"]), flush=True)
    want = {int(k): v for k, v in fz["want"].items()}
    def seg_pages(sc):
        out = []
        for st in sc.get("steps") or []:
            pg = st.get("page") or (out[-1] if out else None)
            if not out or out[-1] != pg: out.append(pg)
        return out
    while sum(want.values()) > 0 and tries < a.chain_rounds:
        tries += 1; n_pages = max((k for k in want if want[k] > 0), key=lambda k: want[k]); k = min(4, want[n_pages])
        used = ", ".join("%s→%s(%d)" % (x, y, c) for (x, y), c in pairs.most_common()) or "(none yet)"
        defs = "\n".join("  %s: %s" % (k_, v_) for k_, v_ in POINT_DEF.items() if k_ != "E" or cat["lifecycle"])
        prompt = ("You design multi-feature WORKFLOW tasks for an app reconstructed from demo videos. Write %d tasks; each chains EXACTLY %d different pages: the user transforms real content on page 1, "
                  "copies the result, pastes it into page 2 with \"$CLIP\" as the text of its input step (ops allowed for $CLIP: %s), transforms it there, and so on. "
                  "Each page segment must contain its OWN logic point (A: >=2 settings together at non-default values on the same input; D: an operation on a non-clean state, e.g. paste first then change the mode; "
                  "C: a repeated / toggled / reversed operation; B: an order that matters) — a single setting change alone is NOT a logic point. Use only listed, demonstrated values. "
                  "and must end with a step whose visible result the user looks at (check=true). Only the clipboard carries data between pages; never type a computed value.\n"
                  "Realism: an everyday workflow a real person would do (preparing a document, code, a product listing, a message), with real varied content (names with accents/apostrophes, acronyms, numbers, multi-line). "
                  "No puzzles, no 'encode then decode for fun', no roundabout chains where one tool would do. Keep each page's in-page order as in the video (mode/tab first, then input).\n%s"
                  "Avoid page pairs already used twice: %s. Prefer pages not used yet.\n"
                  "EVERY segment's logic point is verified on the real app (doing it the wrong way — one setting only, clean state first, only once, swapped order — must change what the user sees). "
                  "So pick non-default values AND an input on which they visibly matter (a separator option needs text with spaces, a case option needs mixed-case text, a sort direction needs unsorted items); a segment whose setting "
                  "has no visible effect on its input turns the chain into an ordinary task.\n"
                  "logic_points: the list of point letters used (e.g. [\"A\",\"F\"]). logic_spec: one entry per segment (A for >=2 settings, D for context, C for repetition) plus one F entry for the first transfer "
                  "({\"point\":\"F\",\"step\":index of page-1 input step,\"alt\":{other realistic text}}). Indices 0-based into your steps; no navigation steps (inserted automatically).\n"
                  "Logic point definitions (logic_spec format in parentheses):\n%s\n"
                  "Output JSON only: {\"scenarios\":[{\"goal\":…,\"scope\":\"M\",\"logic_points\":[…],\"why_logic\":…,\"steps\":[{\"page\":…,\"op\":…,\"args\":{…},\"check\":bool}],\"logic_spec\":[…]}]}\n\n%s") % (
                  k, n_pages, ", ".join(clip_ops), difficulty_text(tc, max([int(p.get("step_floor") or 0) for p in cat["pages"].values()] or [0])), used, defs, catalog_text(cat))
        try:
            import sm_coverage as SMC; prompt += SMC.prompt_hint(app)
        except Exception: pass
        j = llm(prompt, a.model) or {}
        for sc in j.get("scenarios") or []:
            why = validate_scenario(sc, cat, tc); sp_ = seg_pages(sc)
            if not why and len(sp_) != n_pages: why = "pages=%d≠%d" % (len(sp_), n_pages)
            if not why and len(set(sp_)) != len(sp_): why = "page_repeated"
            if not why and sum(1 for st in sc["steps"] if "$CLIP" in J(st.get("args"))) < n_pages - 1: why = "transfers<%d" % (n_pages - 1)
            if not why and not (a.min_steps <= len(sc["steps"]) + 2 * n_pages <= a.max_chain_steps): why = "steps_out_of_range"
            if not why and any(pairs[(x, y)] >= a.pair_cap for x, y in zip(sp_, sp_[1:])): why = "pair_cap"
            if not why:
                segs = collections.defaultdict(list); cur = None
                for st in sc["steps"]:
                    cur = st.get("page") or cur; segs[cur].append(st)
                if any(not any(st["op"] not in set(clip_ops) | {"copy", "clear", "paste", "download"} for st in ss) for ss in segs.values()): why = "segment_without_setting"
            if not why:
                pg_of = []; cur = None
                for st in sc["steps"]: cur = st.get("page") or cur; pg_of.append(cur)
                seg_pts = {pg_of[HC.spec_anchor(ls)] for ls in sc["logic_spec"] if ls.get("point") != "F" and HC.spec_anchor(ls) is not None and HC.spec_anchor(ls) < len(pg_of)
                           and not (ls.get("point") == "A" and len(ls.get("steps") or []) < 2) and not (ls.get("point") == "C" and len(ls.get("steps") or []) < 2)}
                if set(sp_) - seg_pts: why = "segment_without_logic_point:%s" % ",".join(sorted(set(sp_) - seg_pts))
                elif not any(ls.get("point") == "F" for ls in sc["logic_spec"]): why = "chain_without_F"
            if why: bad_all.append({"goal": sc.get("goal"), "why": why, "pages": n_pages}); continue
            sc["_chain"] = True; sc["_plan_point"] = "chain"; sc["_plan_page"] = sp_[0]; sc["scope"] = "M"
            for x, y in zip(sp_, sp_[1:]): pairs[(x, y)] += 1
            ok_all.append(sc); want[n_pages] -= 1
            if want[n_pages] <= 0: break
        print("  chains round %d: ok=%d rejected=%d left=%s %s" % (tries, len(ok_all), len(bad_all), dict(want), [x["why"] for x in bad_all[-k:]]), flush=True)
    sp = P("exploration", "heldout", "scenarios.json"); prev = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {"scenarios": [], "rejected": []}
    prev["scenarios"] = prev["scenarios"] + ok_all; prev["rejected"] = prev.get("rejected", []) + bad_all
    json.dump(prev, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout chains: +%d chains (%d rejected) pages-dist=%s pair_max=%d → %s" % (len(ok_all), len(bad_all), dict(collections.Counter(len(seg_pages(x)) for x in ok_all)), max(pairs.values() or [0]), os.path.relpath(sp, app)))

def _seed_pairs(P, L=None):
    seed = collections.Counter()
    if L is None:
        try: L = load(os.path.dirname(P("x")))[2]
        except Exception: L = []
    for t in L or []:
        if t.get("src") == "heldout" and t.get("chain") and not t.get("inj_of"):
            sp = []
            for p in t.get("step_pages") or []:
                if not sp or sp[-1] != p: sp.append(p)
            for x, y in zip(sp, sp[1:]): seed[(x, y)] += 1
    spp = P("exploration", "heldout", "scenarios.json")
    if os.path.exists(spp):
        for sc in (json.load(open(spp, encoding="utf-8")).get("scenarios") or []):
            if not (sc.get("_chain") or sc.get("chain") or sc.get("scope") == "M"): continue
            sp = []
            for st in sc.get("steps") or []:
                pg = st.get("page") or (sp[-1] if sp else None)
                if pg and (not sp or sp[-1] != pg): sp.append(pg)
            for x, y in zip(sp, sp[1:]): seed[(x, y)] += 1
    return seed

def chains_feasibility(cat, seeded, pair_cap, want):
    pages = [sl for sl in (cat.get("pages") or {}) if sl != "_app"]; n = len(pages); op = n * (n - 1)
    room = sum(max(0, pair_cap - seeded.get((x, y), 0)) for x in pages for y in pages if x != y)
    out_want = {}; feas = {}; capped = False
    for k, v in sorted(want.items(), key=lambda kv: (-kv[1], kv[0])):
        f_ = (pair_cap * op) // (k - 1) if k > 1 and n >= k else 0
        f_left = room // (k - 1) if k > 1 and n >= k else 0
        feas[k] = {"total": f_, "left_after_seed": f_left}
        out_want[k] = min(v, f_left)
        if out_want[k] < v: capped = True
        room -= out_want[k] * (k - 1)
    return {"pages": n, "ordered_pairs": op, "pair_cap": pair_cap, "seeded_pairs": {"%s→%s" % xy: c for xy, c in seeded.items()},
            "planned": {k: v for k, v in sorted(want.items())}, "feasible": feas, "want": out_want, "capped": capped, "ts": time.time()}

TDIRS = {"persist": "set it, then leave (another page and back, or reload) and rely on it still being in effect",
         "accumulate": "build on it: change or add to it a second time, so the later result depends on both changes",
         "context": "rely on it for a different, realistic input than the one used when it was set",
         "transfer": "the state set on one page changes what another page produces",
         "reverse": "change your mind later (toggle / set it back after leaving) and rely on the restored behaviour"}

def validate_tstate(sc, dep, tc=None):
    tc = tc or {}; leave = HC.life_set(tc); steps = sc.get("steps") or []; cur = None; pg = []
    for st in steps: cur = st.get("page") or cur; pg.append(cur)
    reader_nav = dep.get("reader_op") in HC.nav_set(tc)
    mid = dep.get("depth") == "mid"
    any_read = not dep.get("reader_op")
    for i, st in enumerate(steps):
        if st.get("op") != dep["writer_op"] or pg[i] != dep["writer_page"]: continue
        for j in range(i + 1, len(steps)):
            if pg[j] != dep["reader_page"]: continue
            if reader_nav:
                if pg[j] == pg[i] and not any(pg[k] != pg[i] or steps[k].get("op") in leave for k in range(i + 1, j)): continue
            elif not any_read and steps[j].get("op") != dep["reader_op"]: continue
            left = mid or pg[j] != pg[i] or any(pg[k] != pg[i] or steps[k].get("op") in leave for k in range(i + 1, j + 1))
            if left and any(steps[k].get("check") for k in range(j, len(steps))): return None
    return "dep_not_exercised:%s" % dep["dep_id"]

def cmd_tstate(app, a):
    import concurrent.futures as cf
    P, tc, L = load(app); cat = HC.load_catalog(app, tc)
    deps = [d for d in cat.get("deps") or [] if not a.only or d["dep_id"] in a.only.split(",")]
    try:
        import sm_coverage as SMC; deps = SMC.rank_deps(app, deps)
    except Exception: pass
    if not deps: print("gen_heldout tstate: catalog 无深依赖(shallow skipped %s)→ T 范围为空;如确属本 app 无跨页/持久状态,写 logs/tier3_deep_waiver.json 说明" % cat.get("shallow_deps_skipped")); return
    clip_ops = tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"]
    defs = "\n".join("  %s: %s" % (k, v) for k, v in POINT_DEF.items() if k != "E" or cat["lifecycle"])
    reload_op = HC.reload_op_name(tc)
    import heldout_receipt as HR
    use_rc = tc.get("heldout_tstate_receipt", True) is not False
    KR = HR.Kinds(cat, tc)
    def ask(d):
        dirs = [k for k in TDIRS if (k != "transfer" or d["reader_page"] != d["writer_page"]) and (k != "persist" or d["reader_page"] == d["writer_page"] or reload_op)]
        sub = dict(cat, pages={sl: cat["pages"][sl] for sl in dict.fromkeys([d["writer_page"], d["reader_page"]])})
        prompt = ("You design held-out test tasks for an app reconstructed from demo videos. Verified on the real app: %s\n"
                  "Write %d REAL everyday user tasks that each depend on this state: the user sets it with %s on page %s, does other real work or leaves "
                  "(another page%s), and later the result of %s on page %s depends on that state still being in effect. Use a DIFFERENT direction per task, from: %s.\n"
                  "The task must not re-set the state right before the read (that would remove the dependency). Logic points:\n%s\n%s"
                  "Rules: goal = one sentence of user intent (no expected outputs, no field names); realistic varied content; only listed pages/ops/values; "
                  "steps = [{\"page\":…,\"op\":…,\"args\":{…},\"check\":bool}] without navigation steps (inserted automatically when the page changes; to leave and come back, put a real step on another page in between%s); "
                  "never type a computed value (copy, then \"$CLIP\" into %s). REALISM: no puzzles, staged mistakes or test-style framing.\n"
                  "Output JSON only: {\"scenarios\":[{\"goal\":…,\"scope\":\"T\",\"direction\":<one of the directions>,\"logic_points\":[…],\"why_logic\":…,\"steps\":[…],\"logic_spec\":[…]}]}\n\n%s\nOTHER PAGES (to leave to): %s\nLIFECYCLE actions available: %s") % (
                  d["text"] + ("\nVary the object and the input versus the verified example (another object of the same kind and a different input value; held-out types %s)" % "/".join(d["heldout_types"]) if d.get("heldout_types") else "")
                  + (HR.receipt_prompt(d, KR) if use_rc else ""),
                  a.per_dep, d["writer_op"], d["writer_page"], (" or reload with op %s" % reload_op) if reload_op else "", d.get("reader_op") or "what the page shows", d["reader_page"],
                  ", ".join("%s (%s)" % (k, TDIRS[k]) for k in dirs), defs, difficulty_text(tc, HC.step_floor(cat, {d["writer_page"], d["reader_page"]}, tc)),
                  (", or use op %s" % reload_op) if reload_op else "", ", ".join(clip_ops), catalog_text(sub).rsplit("\nSYNTAX", 1)[0],
                  ", ".join(sorted(sl for sl in cat["pages"] if sl not in (d["writer_page"], d["reader_page"]))[:30]), ", ".join(cat["lifecycle"]) or "(none)")
        j = llm(prompt, a.model) or {}; ok, bad = [], []; seen_dir = set()
        for sc in j.get("scenarios") or []:
            if use_rc and HR.receipt_of(d):
                sc2, notes = HR.conform(sc, d, cat, tc, KR)
                if sc2 is None: bad.append({"goal": sc.get("goal"), "why": "receipt:%s" % notes, "dep": d["dep_id"]}); continue
                sc = sc2
            why = validate_scenario(sc, cat, tc) or validate_tstate(sc, d, tc)
            if not why and sc.get("direction") in seen_dir: why = "direction_repeated"
            if why: bad.append({"goal": sc.get("goal"), "why": why, "dep": d["dep_id"]}); continue
            seen_dir.add(sc.get("direction")); sc.update(_dep_ids=[d["dep_id"]], _direction=sc.get("direction"), _plan_point="tstate", _plan_page=d["writer_page"], scope="T"); ok.append(sc)
        return d["dep_id"], ok, bad
    sp, prev = load_scenarios(P); out, bad = [], []
    try: RL = _rules()
    except Exception as e: print("gen_heldout tstate: FAIL — rules 不可用(%s)" % e); sys.exit(2)
    dby = {d["dep_id"]: d for d in cat.get("deps") or []}
    canon = RL.canon_map(app)
    fam_of = lambda ids: RL.t_cap_key({"heldout_scope": "T", "heldout_dep_ids": ids}, tc, dby, canon)
    n_h = max(sum(1 for t in L if t.get("heldout_scope")), int(HC.cfg(tc, "heldout_min_tasks")))
    fcap = RL.t_cap(n_h, tc, canon); ctag = RL.t_cap_tag(canon)
    fam_n = collections.Counter(fam_of(t.get("heldout_dep_ids") or []) for t in L if t.get("heldout_scope") == "T")
    fam_n.update(fam_of(sc.get("_dep_ids") or []) for sc in prev["scenarios"] if sc.get("_dep_ids"))
    full = [d["dep_id"] for d in deps if fam_n[fam_of([d["dep_id"]])] >= fcap]
    if full: print("  T %s已满(上限 %d):跳过 %d 条依赖 %s" % ("canon 类" if canon else "家族", fcap, len(full), full[:6]), flush=True)
    deps = [d for d in deps if d["dep_id"] not in set(full)]
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for did, ok, b in ex.map(ask, deps):
            out.extend(ok); bad.extend(b); print("  [%s] ok=%d rejected=%d %s" % (did, len(ok), len(b), [x["why"] for x in b][:3]), flush=True)
    kept = []
    for sc in out:
        f_ = fam_of(sc.get("_dep_ids") or [])
        if fam_n[f_] >= fcap: bad.append({"goal": sc.get("goal"), "why": "%s:%s" % (ctag, "/".join(f_)), "dep": (sc.get("_dep_ids") or [None])[0]}); continue
        fam_n[f_] += 1; kept.append(sc)
    out = kept
    prev["scenarios"] = prev["scenarios"] + out; prev["rejected"] = prev.get("rejected", []) + bad
    json.dump(prev, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    miss = sorted({d["dep_id"] for d in deps} - {i for sc in out for i in sc["_dep_ids"]})
    print("gen_heldout tstate: +%d T scenarios over %d deep deps (%d rejected); deps without a T scenario: %s" % (len(out), len(deps), len(bad), miss[:10] or "none"))

def enum_violation(st, page):
    o = (page.get("ops") or {}).get(st.get("op")) or {}; a_ = st.get("args") or {}
    pos = HC.positional_args(_RULES.get("tc"))
    for k, v in a_.items():
        if k in pos: continue
        ak = (o.get("args") or {}).get(k)
        if not ak or ak.get("kind") != "enum": continue
        if st.get("op") == "select" and k == "value": ak = (o["args"].get("value@" + str(HC.ctl_id(a_, _RULES.get("tc")))) or ak)   
        dem = demonstrated(ak)
        if dem and v not in dem and str(v) not in map(str, dem): return "%s.%s=%r" % (st.get("op"), k, v)
    return None

def is_copy_step(st, tc=None):
    co = (tc or {}).get("copy_ops")
    if co: ok = st.get("op") in set(co)
    else: ok = "copy" in str(st.get("op") or "").lower()
    return ok or str((st.get("args") or {}).get("label", "")).strip().lower() == "copy"

def _str_vals(o):
    if isinstance(o, str): yield o
    elif isinstance(o, list):
        for x in o: yield from _str_vals(x)
    elif isinstance(o, dict):
        for x in o.values(): yield from _str_vals(x)

def validate_scenario_rules(sc, cat, tc=None):
    tc = tc or {}; steps = sc.get("steps") or []; seen_copy = False; cur = None; visited = set(); done_ops = set()
    try: RL = _rules()
    except Exception as e: return "rules_unavailable:%s" % str(e)[:60]
    for i, st in enumerate(steps):
        pg = st.get("page") or cur; p = (cat.get("pages") or {}).get(pg) or {}
        for v in _str_vals(st.get("args") or {}):
            if "$CLIP" in v and v != "$CLIP": return "clip_embedded@%d" % i
        if "$CLIP" in J(st.get("args")) and not seen_copy: return "clip_without_copy@%d" % i
        seen_copy = seen_copy or is_copy_step(st, tc)
        if "quirks_shown" in p:
            for v in _str_vals(st.get("args") or {}):
                q = RL.quirk_features(v, tc) - set(p["quirks_shown"])
                if q: return "quirk_undemonstrated:%s@%d" % (",".join(sorted(q)), i)
        if pg != cur and p.get("enter_unknown"): return "no_enter:%s@%d" % (pg, i)
        ob = p.get("object_page") or (tc.get("object_pages") or {}).get(pg)
        if ob and st.get("op") == ob.get("create_op"): done_ops.add(st.get("op"))
        if ob and not ob.get("prefix_ops") and not _created(ob, visited, done_ops): return "object_page_without_create:%s@%d" % (pg, i)
        visited.add(pg); done_ops.add(st.get("op")); cur = pg
    return None

def _created(ob, visited, done_ops):
    if ob.get("create_op"): return ob["create_op"] in done_ops
    return not ob.get("create_page") or ob["create_page"] in visited

def apply_logic_point_rules(specs, steps, pages, tc=None):
    r = (tc or {}).get("logic_point_rules") or {}
    groups = [set(g) for g in r.get("A_exclude_pairs") or [] if isinstance(g, (list, tuple))]; stateless = set(r.get("C_stateless_pages") or [])
    if not groups and not stateless: return specs, []
    keep, drop = [], []; cur = None; pg = []
    for x in pages: cur = x or cur; pg.append(cur)
    for ls in specs:
        idx = [i for i in ls.get("steps") or [] if isinstance(i, int) and 0 <= i < len(steps)]
        if ls.get("point") == "A" and idx and groups:
            ctl = [{steps[i].get("op"), HC.ctl_key(steps[i])} for i in idx]
            if any(all(c & g for c in ctl) for g in groups): drop.append("A_excluded_pair"); continue
        if ls.get("point") == "C" and idx and stateless:
            if all((pg[i] if i < len(pg) else None) in stateless for i in idx): drop.append("C_stateless_page"); continue
        keep.append(ls)
    return keep, drop

def validate_scenario(sc, cat, tc=None, floors=True):
    tc = tc or {}; reload_op = HC.reload_op_name(tc); clip_ops = set(tc.get("clip_ops") or ["type_text", "editor_set", "append_text", "paste_text"]); paste_ops = set(tc.get("paste_ops") or ["paste", "paste_text"])
    if tc.get("heldout_enabled", True) is not False: floors = False
    steps = sc.get("steps") or []
    if not steps: return "no_steps"
    if not sc.get("goal"): return "no_goal"
    lp = [str(x).strip()[:1].upper() for x in (sc.get("logic_points") or []) if str(x).strip()[:1].upper() in "ABCDEF" and str(x).strip()]
    if not lp: lp = sorted({str(x.get("point", "")).strip()[:1].upper() for x in sc.get("logic_spec") or [] if isinstance(x, dict) and str(x.get("point", "")).strip()[:1].upper() in "ABCDEF" and str(x.get("point", "")).strip()})
    if not lp: return "no_logic_point"
    sc["logic_points"] = sorted(set(lp))
    cur = None
    for i, st in enumerate(steps):
        pg = st.get("page") or cur
        if pg not in cat["pages"]: return "unknown_page:%s@%d" % (pg, i)
        if reload_op and st.get("op") == reload_op: cur = pg; continue
        if st.get("op") not in cat["pages"][pg]["ops"]: return "op_not_on_page:%s/%s@%d" % (pg, st.get("op"), i)
        ev = enum_violation(st, cat["pages"][pg])
        if ev: return "undemonstrated_value:%s@%d" % (ev, i)
        cur = pg
    why_rules = validate_scenario_rules(sc, cat, tc)
    if why_rules: return why_rules
    n = len(steps); good = []; bad_spec = []
    for ls in sc.get("logic_spec") or []:
        if not isinstance(ls, dict): bad_spec.append("not_dict"); continue
        ls["point"] = str(ls.get("point", "")).strip()[:1].upper()
        idx = list(ls.get("steps") or []) + [i for b in (ls.get("blocks") or []) for i in b] + ([ls["step"]] if isinstance(ls.get("step"), int) else []) + list(ls.get("drop") or [])
        idx += [ls["target"]] if isinstance(ls.get("target"), int) else []
        if ls["point"] not in "ABCDEF" or not ls["point"]: bad_spec.append("bad_point"); continue
        if not idx or any(not isinstance(i, int) or not (0 <= i < n) for i in idx): bad_spec.append("bad_index:%s" % ls["point"]); continue
        if ls["point"] == "D" and not isinstance(ls.get("target"), int): bad_spec.append("D_without_target"); continue
        if ls["point"] == "F" and not ((tc.get("heldout_enabled", True) is not False) and ls.get("heldout_role")):
            up = ls.get("step") if isinstance(ls.get("step"), int) else min(ls.get("drop") or [0])
            if not any((st.get("op") in clip_ops and "$CLIP" in J(st.get("args"))) or (st.get("op") in paste_ops and "$CLIP" not in J(st.get("args"))) for st in steps[up + 1:]):
                bad_spec.append("F_without_clipboard_flow"); continue
            if not (ls.get("alt") or ls.get("drop")): bad_spec.append("F_without_alt"); continue
        good.append(ls)
    good, lpr_dropped = apply_logic_point_rules(good, steps, [s_.get("page") for s_ in steps], tc)
    if lpr_dropped: bad_spec += lpr_dropped
    sc["logic_spec"] = good
    if bad_spec: sc["_spec_dropped"] = bad_spec
    sc["logic_points"] = sorted({ls["point"] for ls in good})
    if not good: return "no_valid_logic_spec:%s" % ",".join(bad_spec[:3])
    if not any(s.get("check") for s in steps): steps[-1]["check"] = True
    if floors:
        mp = HC.cfg(tc, "heldout_min_points"); mc = HC.cfg(tc, "heldout_min_checks")
        if len(good) < mp: return "logic_points<%d" % mp
        nchk = sum(1 for s in steps if s.get("check"))
        if nchk < mc: return "checks<%d" % mc
        used, cur = [], None
        for st in steps:
            cur = st.get("page") or cur; used.append(cur)
        fl = HC.step_floor(cat, set(used), tc); ne = HC.effective_steps(steps, tc)
        if ne < fl: return "steps<floor:%d<%d" % (ne, fl)
    return None

# ------------------------------------------------------------------ H3 build
def cmd_build(app, a):
    P, tc, L = load(app); cat = HC.load_catalog(app, tc)
    scs = json.load(open(P("exploration", "heldout", "scenarios.json"), encoding="utf-8"))["scenarios"]
    home_op = tc.get("home_op") or "home"; gate_path = tc.get("fallback_gate_path") or (tc.get("shell_paths") or ["page"])[0]
    nav_set = set(tc.get("nav_ops") or []) | {home_op}
    ordered = set(tc.get("ordered_fields") or []); byid = {t["id"]: t for t in L}
    recp = HC.record_paths(tc, set(cat.get("record_fields") or []) | set(tc.get("record_fields") or []))
    out = []; skipped = []
    used_n = [int(m_.group(1)) for x in [t["id"] for t in L] + [os.path.basename(f)[:-5] for d in ("oracle_generation_probe", "oracle_generation") for f in glob.glob(P(d, "*.json"))]
              for m_ in [re.match(re.escape(a.id_prefix) + r"(\d+)", x)] if m_]
    id_next = [a.id_start or (max(used_n) + 1 if used_n else 1)]
    for si, sc in enumerate(scs):
        why = validate_scenario(sc, cat, tc)
        if why: skipped.append({"i": si, "why": why}); continue
        steps = []; spages = []; m = {}; cur = None; checks = []; visited = set()
        heldout_chk = {}
        for k, st in enumerate(sc["steps"]):
            pg = st.get("page") or cur
            ob = (cat["pages"][pg].get("object_page") or (tc.get("object_pages") or {}).get(pg)) if pg != cur else None
            if ob and ob.get("prefix_ops") and ob.get("create_page") and not _created(ob, visited, {x.get("op") for x in steps}):
                cp_ = ob["create_page"]; ent0 = [dict(x) for x in ((cat["pages"].get(cp_) or {}).get("enter") or [])]
                if cur is not None and ent0 and ent0[0].get("op") != home_op: ent0 = [{"op": home_op, "args": {}}] + ent0
                for x in ent0 + [dict(x) for x in ob["prefix_ops"]]: steps.append(x); spages.append(cp_)
                visited.add(cp_); cur = cp_
            visited.add(pg)
            if pg != cur:
                ent = [dict(x) for x in (cat["pages"][pg].get("enter") or [])]
                if cur is not None and ent and ent[0].get("op") != home_op: ent = [{"op": home_op, "args": {}}] + ent
                for x in ent: steps.append(x); spages.append(pg)
                cur = pg
            m[k] = len(steps); steps.append({"op": st["op"], "args": dict(st.get("args") or {})}); spages.append(pg)
            if st.get("check"): checks.append((len(steps), pg, st["op"]))
            if st.get("check") and (st.get("assert") or st.get("props")) and tc.get("heldout_enabled", True) is not False: heldout_chk[len(steps)] = st
        if len(steps) > a.max_steps: skipped.append({"i": si, "why": "max_steps", "n": len(steps)}); continue
        cur_pg = None; last_chk = None
        for k, st in enumerate(sc["steps"]):
            pg_ = st.get("page") or cur_pg
            if cur_pg is not None and pg_ != cur_pg:
                if last_chk is not None and not any(c[0] == last_chk[0] for c in checks): checks.append(last_chk)
                last_chk = None
            p_ = cat["pages"][pg_]
            if (p_.get("result_fields") or {}).get(st["op"]): last_chk = (m[k] + 1, pg_, st["op"])
            cur_pg = pg_
        checks.sort()
        tid = "%s%03d" % (a.id_prefix, id_next[0]); id_next[0] += 1; tests = []
        for ci, (at, pg, op) in enumerate(checks):
            p = cat["pages"][pg]; fields = (p.get("result_fields") or {}).get(op) or ([p["out_field"]] if p.get("out_field") else [])
            if at in heldout_chk and heldout_chk[at].get("assert"): fields = list(heldout_chk[at]["assert"])
            if at in heldout_chk and heldout_chk[at].get("props"):
                for pi_, pr in enumerate(heldout_chk[at]["props"]):
                    x = {"kind": "value", "path": pr["path"], "op": pr["op"], "value": pr.get("value"), "at": at}
                    if pr.get("from_prev"): x["from"] = at - 1
                    if "from_before_step" in pr: x["from"] = m.get(pr["from_before_step"], at - 1)
                    if pr.get("behavior"): x["behavior"] = pr["behavior"]
                    tests.append({"id": "%s_c%d%s" % (tid, ci + 1, chr(97 + pi_)), "jump_kind": "value", "depth": 1, "expect": "鲁棒性性质:%s" % pr["name"],
                                  "gate": [{"kind": "value", "path": gate_path, "op": "not_null", "value": None, "at": at}], "logic": [x], "src": "heldout", "heldout_property": pr["name"]})
                continue
            if not fields: continue
            logic = [{"kind": "value", "path": recp.get(f, f), "op": "eq", "value": "$GT", "at": at} for f in fields]
            for x in logic:
                if x["path"] in (tc.get("set_fields") or []) and x["path"] not in ordered: x["op"] = "set_eq"
            tests.append({"id": "%s_c%d" % (tid, ci + 1), "jump_kind": "value", "depth": 1, "expect": "第 %d 个用户可见结果(%s · %s)= 真机值" % (ci + 1, pg, op),
                          "gate": [{"kind": "value", "path": gate_path, "op": "not_null", "value": None, "at": at}], "logic": logic, "src": "heldout"})
        if not tests: skipped.append({"i": si, "why": "no_result_field"}); continue
        last = tests[-1]["logic"][0]; ref = tests[-2]["logic"][0]["at"] if len(tests) > 1 else 0
        if not tests[-1].get("heldout_property"): tests[-1]["logic"].append({"kind": "value", "path": last["path"], "op": "ne", "value": "$GT", "at": last["at"], "from": ref})
        spec = []
        for ls in sc.get("logic_spec") or []:
            ls2 = dict(ls)
            for key in ("steps", "drop"):
                if key in ls2: ls2[key] = [m[i] for i in ls2[key] if i in m]
            if "blocks" in ls2:
                bl = []
                for b in ls2["blocks"]:
                    if b[0] not in m or b[-1] not in m: continue
                    s0 = m[b[0]]
                    while s0 > 0 and steps[s0 - 1].get("op") in nav_set: s0 -= 1
                    bl.append([s0, m[b[-1]]])
                ls2["blocks"] = bl
            for key in ("step", "target"):
                if key in ls2: ls2[key] = m.get(ls2[key])
            spec.append(ls2)
        used = [s for s in dict.fromkeys(spages) if s in cat["pages"]]
        if "_TA" not in locals():
            import twin_anchor as _TAm; _TA = _TAm.Anchor(app, L, tc)
        first_main = _TA.nearest({"id": tid, "clean_steps": steps, "step_pages": spages})
        dep = sorted({e for s in used for tid_ in cat["pages"][s]["main_tasks"][:1] for e in (byid.get(tid_) or {}).get("dep_edges") or []})
        lps = sorted({x for x in sc.get("logic_points") or [] if x in "ABCDEF"})
        out.append({"id": tid, "twin_of": first_main, "twin_kind": "heldout", "src": "heldout", "tier": "deep", "dep_edges": dep,
                    "objective": sc["goal"], "objective_full": sc["goal"] + " | why_logic: " + (sc.get("why_logic") or ""),
                    "heldout_scope": "T" if (sc.get("scope") == "T" or sc.get("_dep_ids")) else ("M" if len(used) > 1 else "S"), "chain": bool(sc.get("_chain")),
                    "heldout_dep_ids": sc.get("_dep_ids") or [], "heldout_direction": sc.get("_direction"), "logic_points_declared": lps, "logic_points": lps, "score_group": "main",
                    "logic_spec": spec, "step_pages": spages, "scenario": {"goal": sc["goal"], "why_logic": sc.get("why_logic"), "plan_point": sc.get("_plan_point"), "plan_page": sc.get("_plan_page") or (used[0] if used else None)},
                    "clean_steps": steps, "tests": tests, "core_steps": len(steps)})
        if sc.get("_meta"):
            hm = sc["_meta"]; out[-1].update(heldout_kind=hm.get("kind"), heldout_type=hm.get("type"), heldout_unit=hm.get("unit"), opp_meta=hm.get("opp"),
                                           heldout_input=[{k: x.get(k) for k in ("key", "format", "strategy", "trigger", "trigger_ok")} for x in hm.get("new_inputs") or []])
    os.makedirs(P("tasks"), exist_ok=True); os.makedirs(P("logs"), exist_ok=True)
    json.dump(out, open(P("tasks", "heldout_candidates.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    st = {"scenarios": len(scs), "built": len(out), "skipped": skipped, "scope": dict(collections.Counter(t["heldout_scope"] for t in out)),
          "points": dict(collections.Counter(p for t in out for p in t["logic_points"])), "chains": sum(1 for t in out if t["chain"]),
          "eff_steps_mean": round(sum(HC.effective_steps(t["clean_steps"], tc) for t in out) / max(1, len(out)), 1), "steps_mean": round(sum(len(t["clean_steps"]) for t in out) / max(1, len(out)), 1),
          "tests_mean": round(sum(len(t["tests"]) for t in out) / max(1, len(out)), 1)}
    json.dump(st, open(P("logs", "gen_heldout_stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gen_heldout build:", J({k: v for k, v in st.items() if k != "skipped"}), "skipped=%d" % len(skipped))
    print("下一步: heldout_check(离线)→ probe_states --ledger tasks/heldout_candidates.json --runs 2 → fill_gt --ledger … --apply → probe_logic plan/run/check → mutant_check → redteam --ledger … --write-back --twin-min-valid 3 → gen_heldout merge")

def cmd_inj(app, a):
    P, tc, L = load(app); cp = P(a.ledger_from); raw = json.load(open(cp, encoding="utf-8")); C = raw["tasks"] if isinstance(raw, dict) else raw
    have = {t["id"] for t in C}; new = []; skipped = collections.Counter()
    for t in C:
        if "F" not in (t.get("logic_points") or []) or t.get("inj_of") or (t["id"] + "_inj") in have: continue
        S = probe_states(P, t["id"])
        if len(S) != len(t["clean_steps"]) + 1: skipped["no_probe"] += 1; continue
        clip_at = [i for i, st in enumerate(t["clean_steps"]) if "$CLIP" in J(st.get("args"))]
        if not clip_at: skipped["no_clip_step"] += 1; continue
        for bi, i in enumerate(clip_at):
            vid = t["id"] + ("_inj" if len(clip_at) == 1 else "_inj%d" % (bi + 1))
            if vid in have: continue
            v = S[i].get(tc.get("clipboard_field") or "clipboard")
            if not isinstance(v, str) or not v: skipped["no_clip_value"] += 1; continue
            steps = copy.deepcopy(t["clean_steps"]); steps[i]["args"] = json.loads(J(steps[i]["args"]).replace('"$CLIP"', json.dumps(v, ensure_ascii=False)))
            nxt = clip_at[bi + 1] if bi + 1 < len(clip_at) else len(steps)
            tests = []
            for tt in copy.deepcopy(t["tests"]):
                lo = min(int(x["at"]) for x in tt.get("logic") or [{"at": 0}]) - 1
                if lo < i or (len(clip_at) > 1 and lo >= nxt): continue
                for x in tt.get("logic") or []:
                    if x.get("src") == "logic_probe": continue
                    if x.get("kind") == "value" and x.get("op") in ("eq", "set_eq", "in"): x["value"] = "$GT"; x["op"] = "eq" if x["op"] == "in" else x["op"]
                tt["logic"] = [x for x in tt["logic"] if x.get("src") != "logic_probe"]; tt["id"] = tt["id"].replace(t["id"], vid, 1); tt.pop("rt", None); tests.append(tt)
            if not tests: skipped["no_downstream_test"] += 1; continue
            new.append(dict({k: v_ for k, v_ in t.items() if k not in ("logic_probe", "mutant_summary", "rt_summary", "heldout_check")}, id=vid, inj_of=t["id"], inj_segment=bi + 1, score_group="inj",
                            logic_points=[], logic_points_declared=[], logic_spec=[], clean_steps=steps, tests=tests, objective=t["objective"]))
    print("gen_heldout inj: +%d variants %s" % (len(new), dict(skipped)))
    if a.apply and new:
        C2 = C + new; json.dump(dict(raw, tasks=C2) if isinstance(raw, dict) else C2, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("applied → %s;下一步: probe_states --ids %s … → fill_gt → redteam" % (a.ledger_from, ",".join(x["id"] for x in new[:6])))

# ------------------------------------------------------------------ merge
def cat_deps(P):
    cp_ = P("exploration", "heldout", "catalog.json")
    cat = json.load(open(cp_, encoding="utf-8")) if os.path.exists(cp_) else {}
    out = {d["dep_id"]: d for d in cat.get("deps") or [] if d.get("dep_id")}
    dp = P("exploration", "dep_denominator.json")
    if os.path.exists(dp) and (cat.get("deps_source") or {}).get("source") != "workspace":
        for d in json.load(open(dp, encoding="utf-8")).get("signed") or []:
            if d.get("dep_id") and d["dep_id"] not in out: out[d["dep_id"]] = d
    return out

def _cap_rank(t):
    return (-HC.n_signed(t), -sum(1 for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup")), -len(set(t.get("step_pages") or [])), t["id"])

def apply_caps(L, keep, tc, deps_by_id, canon=None):
    RL = _rules()
    cand = [t for t in keep if not t.get("inj_of")]
    repl = {t["id"] for t in cand}
    exist = [t for t in L if t.get("heldout_scope") and not t.get("inj_of") and t.get("id") not in repl]
    cap_s = int(RL.cfg(tc, "heldout_skeleton_cap")); out = []
    sk_n = collections.Counter(RL.skeleton_id(t, tc) for t in exist); kept1 = []
    for t in sorted(cand, key=_cap_rank):
        k = RL.skeleton_id(t, tc)
        if sk_n[k] >= cap_s: out.append((t, "skeleton_cap:%s" % k)); continue
        sk_n[k] += 1; kept1.append(t)
    n_exist_all = sum(1 for t in L if t.get("heldout_scope") and t.get("id") not in repl)
    n_inj = {t["inj_of"]: 0 for t in keep if t.get("inj_of")}
    for t in keep:
        if t.get("inj_of"): n_inj[t["inj_of"]] += 1
    T_all = [t for t in kept1 if t.get("heldout_scope") == "T"]; nonT = [t for t in kept1 if t.get("heldout_scope") != "T"]
    def _fam_pass(fcap):
        fam_n = collections.Counter(RL.t_cap_key(t, tc, deps_by_id, canon) for t in exist if t.get("heldout_scope") == "T")
        used_sk = collections.Counter(RL.skeleton_id(t, tc) for t in exist)
        okT, drop = set(), []
        for t in sorted(T_all, key=lambda t: (used_sk[RL.skeleton_id(t, tc)],) + _cap_rank(t)):
            f_ = RL.t_cap_key(t, tc, deps_by_id, canon)
            if fam_n[f_] >= fcap: drop.append((t, "%s:%s" % (RL.t_cap_tag(canon), "/".join(f_)))); continue
            fam_n[f_] += 1; used_sk[RL.skeleton_id(t, tc)] += 1; okT.add(t["id"])
        return okT, drop
    n_total = n_exist_all + sum(1 + n_inj.get(t["id"], 0) for t in kept1)
    for _ in range(20):
        fcap = RL.t_cap(n_total, tc, canon); okT, drop = _fam_pass(fcap)
        n2 = n_exist_all + sum(1 + n_inj.get(t["id"], 0) for t in nonT + [t for t in T_all if t["id"] in okT])
        if RL.t_cap(n2, tc, canon) == fcap: break
        n_total = n2
    out += drop
    kept2 = [t for t in kept1 if t.get("heldout_scope") != "T" or t["id"] in okT]
    ids = {t["id"] for t in kept2}
    res = [t for t in keep if (t["id"] in ids) or (t.get("inj_of") in ids)]
    return res, out, "skeleton_cap=%d %s=%d(held-out 总数 %d)" % (cap_s, RL.t_cap_tag(canon), fcap, n_total)

def offline_caps(L, tasks, tc, deps_by_id, n_inflight=0, canon=None):
    RL = _rules(); out = {}
    cand = [t for t in tasks if isinstance(t, dict) and t.get("id") and not t.get("inj_of")]
    if not cand: return out
    repl = {t["id"] for t in cand}
    exist = [t for t in L if isinstance(t, dict) and t.get("heldout_scope") and not t.get("inj_of") and t.get("id") not in repl]
    cap_s = int(RL.cfg(tc, "heldout_skeleton_cap"))
    sk_n = collections.Counter(RL.skeleton_id(t, tc) for t in exist)
    n_upper = sum(1 for t in L if isinstance(t, dict) and t.get("heldout_scope") and t.get("id") not in repl) + 2 * (int(n_inflight) + len(cand))
    fcap = RL.t_cap(n_upper, tc, canon)
    fam_n = collections.Counter(RL.t_cap_key(t, tc, deps_by_id, canon) for t in exist if t.get("heldout_scope") == "T")
    for t in cand:
        k = RL.skeleton_id(t, tc)
        if sk_n[k] >= cap_s: out[t["id"]] = "skeleton_cap:%s(ledger 里同骨架已有 %d 道 ≥ 上限 %d)" % (k, sk_n[k], cap_s); continue
        if t.get("heldout_scope") == "T":
            f_ = RL.t_cap_key(t, tc, deps_by_id, canon)
            if fam_n[f_] >= fcap: out[t["id"]] = "%s:%s(ledger 里同%s已有 %d 道 ≥ 上限 %d,按 held-out 总数上界 %d 算)" % (RL.t_cap_tag(canon), "/".join(f_), "canon 类" if canon else "家族", fam_n[f_], fcap, n_upper)
    return out

def cmd_merge(app, a):
    P, tc, L = load(app); cp = P(a.ledger_from)
    if a.twin_min_valid is None: a.twin_min_valid = int(tc.get("heldout_min_valid", HC.cfg(tc, "heldout_min_valid")))
    C = json.load(open(cp, encoding="utf-8")); C = C["tasks"] if isinstance(C, dict) else C
    keep = []; rej = []
    for t in C:
        rs = t.get("rt_summary") or {}
        valid = rs.get("valid") if rs else sum(1 for tt in t["tests"] if tt.get("rt") == "valid")
        pend = any(x.get("value") == "$GT" for tt in t["tests"] for x in tt.get("logic") or [])
        if pend: rej.append((t["id"], "unfilled_$GT")); continue
        if t.get("heldout_kind") == "robust" and not t.get("robust_resolved"): rej.append((t["id"], "robust_unresolved")); continue
        if (valid or 0) < a.twin_min_valid: rej.append((t["id"], "valid<%d" % a.twin_min_valid)); continue
        if t.get("inj_of"):
            if t["inj_of"] not in {x["id"] for x in C if x.get("logic_points") and x.get("logic_probe")}: rej.append((t["id"], "inj_parent_rejected")); continue
            keep.append(t); continue
        if not t.get("logic_points"): rej.append((t["id"], "no_effective_logic_point")); continue
        if not t.get("logic_probe"): rej.append((t["id"], "no_logic_probe_receipt")); continue
        keep.append(t)
    if a.page_cap:
        byp = collections.defaultdict(list)
        for t in keep:
            if not t.get("inj_of") and not t.get("chain") and t.get("heldout_scope") != "T": byp[(t.get("scenario") or {}).get("plan_page") or "?"].append(t)
        chosen = {t["id"] for t in keep if not t.get("inj_of") and (t.get("chain") or t.get("heldout_scope") == "T")}
        for pg, ts in byp.items():
            ts.sort(key=lambda t: -len(t["tests"])); seen_pts = set(); pick = []
            for t in ts:
                if len(pick) < a.page_cap and not set(t.get("logic_points") or []) <= seen_pts: pick.append(t); seen_pts |= set(t.get("logic_points") or [])
            for t in ts:
                if len(pick) < a.page_cap and t not in pick: pick.append(t)
            chosen |= {t["id"] for t in pick}
        capped = [t["id"] for t in keep if not t.get("inj_of") and t["id"] not in chosen]
        keep = [t for t in keep if t["id"] in chosen or (t.get("inj_of") in chosen)]
        rej += [(i, "page_cap") for i in capped]
    import oracle_contract as OC
    OC.use_app(app)
    aud = {t["id"]: OC.audit_task(t) for t in keep}
    rej += [(i, "audit:" + f[0][:40]) for i, f in aud.items() if f]; keep = [t for t in keep if not aud[t["id"]] and (not t.get("inj_of") or not aud.get(t["inj_of"]))]
    if tc.get("heldout_stub_calib", True):
        import heldout_gate as _HG
        base = [t for t in keep if not t.get("inj_of")]
        r_ = _HG.stub_calib(app, [t["id"] for t in base], extra_tasks=base)
        if r_.get("ok") is None:
            print("gen_heldout merge: FAIL — 空壳校准没做成(%s)；新题不并入" % r_.get("error")); sys.exit(2)
        bad = {x["task"]: x for x in r_["rejected"]}
        rej += [(i, "stub_calib:%s:%s" % (x.get("type"), x.get("fix"))) for i, x in bad.items()]
        keep = [t for t in keep if t["id"] not in bad and t.get("inj_of") not in bad]
        if bad: print("gen_heldout merge: 空壳校准拒收 %d 条 %s" % (len(bad), dict(collections.Counter(x.get("type") for x in bad.values()))))
    for t in keep: t["signed_meta"] = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "comparators": OC.CMPR.VERSION}
    if a.replace_heldout:
        rm = {t["id"] for t in L if t.get("src") == "heldout"}
        n_new = sum(1 for t in keep if not t.get("inj_of"))
        if n_new < max(1, -(-len(rm) * a.replace_min_ratio // 1)) and not a.force:
            print("gen_heldout merge: ABORT — 新候选只留下 %d 条，不到被替换旧批 %d 条的 %.0f%%；不删旧的(查 rejected 分布；确需替换加 --force)" % (n_new, len(rm), a.replace_min_ratio * 100))
            print("  rejected:", dict(collections.Counter(r.split(":")[0] for _, r in rej))); sys.exit(2)
        L = [t for t in L if t["id"] not in rm]; print("gen_heldout merge: replaced %d existing held-out tasks" % len(rm))
    capped_out = []
    try: keep, capped_out, cap_info = apply_caps(L, keep, tc, cat_deps(P), canon=_rules().canon_map(app))
    except Exception as e: print("gen_heldout merge: FAIL — 封顶检查出错(%s)" % e); sys.exit(2)
    rej += [(t["id"], why) for t, why in capped_out]
    if capped_out: print("gen_heldout merge: 封顶去掉 %d 条 %s(%s)" % (len(capped_out), dict(collections.Counter(w.split(":")[0] for _, w in capped_out)), cap_info))
    ids = {t["id"] for t in keep}
    L2 = [t for t in L if t["id"] not in ids] + keep
    print("gen_heldout merge: candidates=%d keep=%d rejected=%d %s; ledger %d → %d" % (len(C), len(keep), len(rej), dict(collections.Counter(r for _, r in rej)), len(L), len(L2)))
    if a.apply:
        ts = time.strftime("%Y%m%d%H%M%S"); os.makedirs(P("logs", "backup", "heldout_" + ts), exist_ok=True)
        json.dump(L, open(P("logs", "backup", "heldout_" + ts, "ledger_before_merge.json"), "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(L2, open(P("tasks", "ledger.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"rejected": rej}, open(P("logs", "heldout_merge.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if capped_out:
            dp = P("logs", "heldout_dropped.json"); dropped = json.load(open(dp, encoding="utf-8")) if os.path.exists(dp) else []
            dropped += [{"task": t, "why": [why], "by": why.split(":")[0]} for t, why in capped_out]
            json.dump(dropped, open(dp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("applied → tasks/ledger.json(备份 logs/backup/heldout_%s/)；下一步: montage-forge gates gate2-heldout" % ts)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["catalog", "scenarios", "cover", "chains", "tstate", "build", "inj", "merge", "gaps", "single", "opportunities", "robust", "precheck", "split-struct"]); ap.add_argument("--app", default=".")
    ap.add_argument("--plan", default=None, help="逻辑点配额，如 A:8,B:6,C:8,D:8,E:5,F:5(缺省 tier_config.heldout_quota)"); ap.add_argument("--per-call", type=int, default=6); ap.add_argument("--model", default=None); ap.add_argument("--append", action="store_true", help="scenarios: 追加到已有 scenarios.json")
    ap.add_argument("--min-per-page", type=int, default=2); ap.add_argument("--max-per-page", type=int, default=4); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--only", default=None, help="cover: 只做这些页(逗号分隔 slug)；tstate: 只做这些 dep_id")
    ap.add_argument("--fresh", action="store_true", help="cover: 不读已有 scenarios.json(缺省读，只补组合链 / T 场景没覆盖到的格)"); ap.add_argument("--cover-rounds", type=int, default=2)
    ap.add_argument("--per-dep", type=int, default=2, help="tstate: 每条深依赖几条 T 场景(变化方向互不相同)")
    ap.add_argument("--max-steps", type=int, default=40); ap.add_argument("--ledger-from", default="tasks/heldout_candidates.json"); ap.add_argument("--twin-min-valid", type=int, default=None, help="held-out 有效 test 下限(缺省 tier_config.heldout_min_valid = 1)")
    ap.add_argument("--id-prefix", default="TH"); ap.add_argument("--id-start", type=int, default=0, help="build: 编号起点(0 = 自动接在已有同前缀最大编号之后)")
    ap.add_argument("--chains", type=int, default=0, help="chains: 组合链条数(0 = ceil(heldout_min_tasks × heldout_chain_ratio))"); ap.add_argument("--pair-cap", type=int, default=2); ap.add_argument("--min-steps", type=int, default=12); ap.add_argument("--max-chain-steps", type=int, default=24); ap.add_argument("--chain-rounds", type=int, default=12)
    ap.add_argument("--replace-min-ratio", type=float, default=0.5, help="merge --replace-heldout: 新候选留下的条数 < 旧批 × 该比例 → 中止不删旧"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--page-cap", type=int, default=0, help="merge: 每个主页面最多几条 S/M held-out(均匀分布；0=不限)"); ap.add_argument("--replace-heldout", action="store_true", help="merge: 先移出 ledger 里已有的 held-out 批次")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--per-unit", type=int, default=0, help="single: 每个没测到的功能出几条(0 = tier_config.heldout_per_unit，缺省 2)"); ap.add_argument("--max-units", type=int, default=0)
    ap.add_argument("--types", default=None, help="opportunities: 只做这些题型(A,B,C,D,E,F,T)"); ap.add_argument("--per-opp", type=int, default=0); ap.add_argument("--max-per-type", type=int, default=0)
    ap.add_argument("--via-llm", action="store_true", help="opportunities: 交给现有 cover / chains / tstate(LLM)出题，缺省机械出题"); ap.add_argument("--resolve", action="store_true", help="robust: probe_states 之后按真机 states 只留成立的性质断言")
    ap.add_argument("--mode", dest="precheck_mode", choices=["drop", "mark"], default="drop", help="precheck: drop = 从候选文件删掉被拒的；mark = 只标 heldout_precheck 字段")
    ap.add_argument("--dry", action="store_true", help="precheck: 只打印，不写任何文件"); ap.add_argument("--evidence-cutoff", type=float, default=None, help="precheck: 只用该 unix 时刻之前的真机证据(回测用)")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    try: _tc = json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8"))
    except Exception: _tc = {}
    configure(_tc); HC.set_rules(_tc)
    if a.cmd == "precheck":
        import heldout_precheck as PRE
        return PRE.cmd_precheck(app, a)
    if a.cmd in ("gaps", "single", "opportunities", "robust", "split-struct"):
        import heldout_gen as HG_GEN
        fn = "cmd_split_struct" if a.cmd == "split-struct" else ("cmd_" + a.cmd)
        return getattr(HG_GEN, fn)(app, a)
    {"catalog": cmd_catalog, "scenarios": cmd_scenarios, "cover": cmd_cover, "chains": cmd_chains, "tstate": cmd_tstate, "build": cmd_build, "inj": cmd_inj, "merge": cmd_merge}[a.cmd](app, a)
if __name__ == "__main__": main()
