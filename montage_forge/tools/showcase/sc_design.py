#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import collections, copy, json, os

import units as U
import sc_common as SC

RULES = [
    "每道题以一句用户目的开头(主管 / 用户口吻,写'要办成什么事');不点名控件 id、字段键、op 名,不写期望值(离线机检泄题门会拦)",
    "从首页出发(第 1 步 = tier_config.home_op),全程点可见链接导航(驱动的导航 op 是真光标点链接),不跳 URL",
    "一般 6–15 步;同一页面上每格只需 1 步的(下拉、开关、单选、复制等)可放宽到 20 步;每步结果停留 ≥1s(驱动已统一等待)",
    "不依赖隐藏状态,不长时间等待;先设选项再执行操作;取值用常规、有代表性的值(held-out 才换新值 / 边界值)",
    "断言落在处理结果上(强断言 eq / set_eq,期望写 \"$GT\" 由签收趟真机回填);有效果的功能格要在它那一步之后断言效果字段(target.effect_fields);"
    "依赖缺口:先写(命中 target.writer)后读(在 target.reader_view 上,distance=reload 时中间要有刷新 / 重进),读端断言 target.proj_fields",
    "复制类:断言剪贴板(C 通道，不受 _nv 约束),期望不能是本题键入的原文;每题计分 test ≤ max_tests_per_task(缺省 10)",
    "一道题可以同时关多个缺口(主干题天然走过依赖并断言读端,对应 D 直接关);每题最多 3 写 3 读、覆盖等价类 ≤3 只是提示,不硬拦",
    "输出 {\"tasks\": [{\"objective\", \"clean_steps\": [{op, args}], \"step_pages\": [每步所在页], \"tests\": [{id, gate: [], logic: [{kind: value, path, op, value, at}], rt: valid}], \"_gaps\": [缺口 id]}]};"
    "at = 断言读的快照下标(第 k 步之后 = k);设计不出的缺口写 {\"error\": 原因}",
]


PACK_RULES = {
    2: "步数:打包题 6 步起;同页多目标的一题 ≤ {max_steps} 步(S_h={s_h} 只收紧同页放宽,不低于 15),跨页的照旧 ≤15;每步结果停留 ≥1s(驱动已统一等待)",
    5: "断言预算:每个目标缺口 1–2 条标了它的 test(\"_gap\": 缺口 id,同一条覆盖几个缺口可写列表),落在它的 target.effect_fields / proj_fields 上;"
       "另可加 ≤2 条不标 _gap 的整体结果 test;每题 test ≤ {max_tests};复制类断言剪贴板(C 通道),期望不能是本题键入的原文",
    6: "按页打包:本片缺口按 pack.groups 分页,同页缺口合进一题 —— 每页出 ⌈n / {K}⌉ 道题,每题目标 3–{K} 个缺口(上限 {K})、共享一段铺垫;"
       "\"*\" 组的格可填进任意页的题;D 先全部写完(W1..Wk)、共用一次刷新 / 换视图,再逐个读(同组 D 断言的字段互不重叠);"
       "会互相覆盖效果的缺口(同一控件改两个值、后一个改动抹掉前一个的效果)放在不同对象 / 列上,做不到就拆成两题;"
       "目的句按操作顺序列出几个子目标(不点名控件 id / 字段键 / op 名，不泄题);打包题的离线预检会逐个目标核对有没有标了它的实质断言",
}


def pack_rules(P):
    r = list(RULES)
    for i, txt in PACK_RULES.items(): r[i] = txt.format(**{k: P.get(k) for k in ("K", "max_steps", "max_tests", "s_h")})
    return r


COVERAGE_RULE = ("覆盖提示(软):coverage_hints.untested_transitions 是已签、但还没有展示题考过的状态转移 / 连带效果;在能关同样缺口的设计里,"
                 "优先选顺带走过并断言这些转移的组合(不为它加题、不加步数上限外的步)")


def ops_of(app):
    o = SC.jload(os.path.join(app, "mech", "ops.json"), None)
    return list(o) if isinstance(o, (list, dict)) else None


def page_enter(tc, page):
    if not page or page == (tc.get("home_page") or ""): return []
    return copy.deepcopy((tc.get("page_enter") or {}).get(page) or [])


def home_step(tc):
    return {"op": tc.get("home_op") or "home", "args": {}}


def head_steps(tc, page):
    if (tc.get("showcase") or {}).get("explicit_home_step"): return [home_step(tc)] + page_enter(tc, page)
    return page_enter(tc, page)


def purpose(tc, page, kind="cell"):
    P = ((tc.get("showcase") or {}).get("purposes") or {})
    return P.get("%s:%s" % (kind, page)) or P.get(page) or P.get("*") or ("我在%s页上按工作需要依次调整几项设置,确认每次调整后的计算结果" % page)


class Examples:
    def __init__(self, app, tc, fields, B):
        self.by = collections.defaultdict(list); self.page_steps = collections.defaultdict(list)
        for uk, steps in (((tc.get("showcase") or {}).get("examples")) or {}).items():
            for st in steps: self.by[uk].append((st, ["*"]))

    def best(self, uk, want=(), page=None):
        cands = list(self.by.get(uk) or [])
        if not cands and U.parse_key(uk)[0] == "*":
            op, idv, _ = U.parse_cell(U.parse_key(uk)[1])
            for k, v in self.by.items():
                pg, c = U.parse_key(k); o2, i2, _ = U.parse_cell(c)
                if o2 == op and (idv is None or i2 == idv) and (page is None or pg == page): cands += [(s, ch) for s, ch in v]
        if not cands:
            pg0, c0 = U.parse_key(uk); op, idv, vc = U.parse_cell(c0)
            if idv is None: return None, []
            for k, v in self.by.items():
                o2, i2, _ = U.parse_cell(U.parse_key(k)[1])
                if o2 != op or i2 is None or not v: continue
                st = copy.deepcopy(v[0][0]); ka = [kk for kk, vv in (st.get("args") or {}).items() if vv == i2]
                if ka: st["args"][ka[0]] = idv; return st, []
            return None, []
        cands.sort(key=lambda x: (-len(set(x[1]) & set(want)), -len(x[1])))
        return copy.deepcopy(cands[0][0]), list(cands[0][1])

    def pages_of(self, uk):
        op, idv, _ = U.parse_cell(U.parse_key(uk)[1]); out = []
        for k in self.by:
            pg, c = U.parse_key(k); o2, i2, _ = U.parse_cell(c)
            if o2 == op and (idv is None or i2 == idv) and pg not in out: out.append(pg)
        return out


OP_ORDER = {"copy": 2, "paste": 3}


def design_cells(app, tc, fields, B, gaps, ex, pack=None):
    lo, hi = int(SC.cfg(tc, "min_steps")), int(SC.cfg(tc, "max_steps")); mx_t = int(SC.cfg(tc, "max_tests_per_task"))
    K = None; fill_cap = None
    if pack:
        hi = int(pack.get("max_steps") or hi); mx_t = int(pack.get("max_tests") or mx_t); K = int(pack.get("K") or 5); fill_cap = int(pack.get("shared_tests") or 2)
    clip_f = (tc.get("showcase") or {}).get("clip_assert_field") or tc.get("clipboard_field") or "clipboard"
    shell = SC.shell_fields(tc)
    by_page = collections.OrderedDict()
    for g in gaps:
        tg = g.get("target") or {}; pg = tg.get("page")
        if pg == "*":
            ps = ex.pages_of(tg.get("unit")); pg = ps[0] if ps else (tc.get("home_page") or pg)
        by_page.setdefault(pg, []).append(g)
    tasks = []
    for pg, gs in by_page.items():
        head = head_steps(tc, pg)
        while gs:
            plan = []; mine = []; rest = []; seen = {}
            def n_steps(): return len(head) + sum(len(x["steps"]) for x in plan)
            for g in gs:
                if K is not None and len(mine) >= K: rest.append(g); continue
                tg = g["target"]; uk = tg["unit"]; op = U.cell_op(U.parse_key(uk)[1]); idv = U.parse_cell(U.parse_key(uk)[1])[1]
                if op == "paste":
                    cp, _ = ex.best(U.key(pg, "copy"), page=pg) if ex.by.get(U.key(pg, "copy")) else ex.best("*::copy", page=pg)
                    st, ch = ex.best(uk, page=pg)
                    if cp is None: rest.append(g); continue
                    st = st or {"op": "paste", "args": {"text": "$CLIP"}}
                    item = {"gaps": [g], "steps": [cp, st], "eff": [list(tg.get("effect_fields") or ch or [])[:2]] and [[], list(tg.get("effect_fields") or ch or [])[:2]], "ord": OP_ORDER["paste"]}
                else:
                    st, ch = ex.best(uk, want=tg.get("effect_fields") or [], page=pg)
                    if st is None: rest.append(g); continue
                    k = json.dumps(st, sort_keys=True)
                    if k in seen:
                        seen[k]["gaps"].append(g); mine.append(g); continue
                    if K is not None and _overwrites(st, tg, plan, fields): rest.append(g); continue
                    if op == "copy": eff = [clip_f]
                    else: eff = [f for f in (tg.get("effect_fields") or []) if f in set(ch)] or list(tg.get("effect_fields") or []) or list(ch)
                    eff = [f for f in eff if f not in shell and f != idv][:3] if tg.get("conclusion") == "effect" else []
                    item = {"gaps": [g], "steps": [st], "eff": [eff], "ord": OP_ORDER.get(op, 1), "eff_all": list(tg.get("effect_fields") or ch or [])}
                    seen[k] = item
                if n_steps() + len(item["steps"]) > hi or len(plan) >= mx_t: rest.append(g); seen.pop(json.dumps(item["steps"][-1], sort_keys=True), None); continue
                plan.append(item); mine.append(g)
            if not mine: break
            gs = rest
            plan.sort(key=lambda x: x["ord"])
            steps = list(head); pages = [tc.get("home_page") or pg] * len(head); tests = []; used = {json.dumps(s, sort_keys=True) for s in steps}
            fill = []
            for st, ch in ex.page_steps.get(pg, []):
                if n_steps() + len(fill) >= lo: break
                k = json.dumps(st, sort_keys=True)
                if k in used or k in seen or st.get("op") in OP_ORDER: continue
                fill.append((st, ch)); used.add(k)
            seq = [x for x in plan if x["ord"] <= 1] + [{"fill": f} for f in fill] + [x for x in plan if x["ord"] > 1]
            n_fill_t = 0
            for x in seq:
                if "fill" in x:
                    st, ch = x["fill"]; steps.append(copy.deepcopy(st)); pages.append(pg)
                    eff = [f for f in ch if f not in shell and not str(f).startswith("clipboard")][:3]
                    if eff and len(tests) < mx_t and (fill_cap is None or n_fill_t < fill_cap):
                        n_fill_t += 1
                        tests.append({"id": "p%02d_%s" % (len(tests) + 1, st.get("op")), "gate": [], "rt": "valid", "_step_effect": True,
                                      "logic": [{"kind": "value", "path": f, "op": "eq", "value": "$GT", "at": len(steps)} for f in eff]})
                    continue
                for st, eff in zip(x["steps"], x["eff"]):
                    steps.append(copy.deepcopy(st)); pages.append(pg)
                    if eff and len(tests) < mx_t:
                        gl = [y["id"] for y in x["gaps"]] if (K is not None and len(x["gaps"]) > 1) else x["gaps"][0]["id"]
                        tests.append({"id": "c%02d_%s" % (len(tests) + 1, st.get("op")), "gate": [], "rt": "valid", "_gap": gl, "_step_effect": True,
                                      "logic": [{"kind": "value", "path": f, "op": "eq", "value": "$GT", "at": len(steps)} for f in eff]})
            tasks.append({"objective": purpose(tc, pg), "clean_steps": steps, "step_pages": pages, "tests": tests,
                          "_gaps": [g["id"] for g in mine], "design": dict({"route": "mech", "kind": "cell", "page": pg}, **({"pack": True} if K is not None else {}))})
    return tasks


def _overwrites(st, tg, plan, fields=None):
    ctl = U.control_cell(st, fields); args = json.dumps(st.get("args") or {}, sort_keys=True)
    mine = set(tg.get("effect_fields") or [])
    for x in plan:
        for s2 in x["steps"]:
            if U.control_cell(s2, fields) != ctl or json.dumps(s2.get("args") or {}, sort_keys=True) == args: continue
            other = set(x.get("eff_all") or [])
            if not mine or not other or any(SC.path_overlap(a, b) for a in mine for b in other): return True
    return False


def crop_setup(setup, tc, budget, write_ops=()):
    nav = SC.reload_ops(tc)
    s = [copy.deepcopy(x) for x in setup or []]
    last_nav = max([i for i, x in enumerate(s) if x.get("op") in nav] + [-1])
    s = s[last_nav + 1:]
    keep = []
    for i, x in enumerate(s):
        if "$CLIP" in json.dumps(x.get("args") or {}) and not any(y.get("op") in set(tc.get("copy_ops") or ["copy"]) for y in keep): continue
        keep.append(x)
    if len(keep) > budget:
        w = [x for x in keep if x.get("op") in set(write_ops)][-1:]
        tail = [x for x in keep if x not in w][-(max(0, budget - len(w))):] if budget - len(w) > 0 else []
        keep = [x for x in keep if x in w or x in tail][-budget:] if budget > 0 else []
    return keep


def _hints(app):
    try:
        import sm_coverage as SMC
        return SMC, SMC.load_hints(app)
    except Exception:
        return None, None


def _dep_triples(app, tg):
    raw = tg.get("legacy_triples")
    if raw:
        return list(raw)
    cands = []
    rec_rel = tg.get("receipt")
    if rec_rel:
        cands.append(os.path.join(app, rec_rel) if not os.path.isabs(rec_rel) else rec_rel)
    if tg.get("rep_edge"):
        cands.append(os.path.join(app, "deps", "sign_log", str(tg["rep_edge"]) + ".json"))
    for p in cands:
        rec = SC.jload(p, None)
        if isinstance(rec, dict) and (rec.get("write") or rec.get("write_steps")):
            tri = dict(rec)
            tri.setdefault("write_steps", rec.get("write") or [])
            tri.setdefault("read_steps", rec.get("read") or [])
            tri.setdefault("setup_steps", rec.get("setup") or [])
            return [tri]
    return [None]


def design_deps(app, tc, fields, B, gaps):
    hi = int(SC.cfg(tc, "max_steps")); tasks = []
    SMC, H = _hints(app)
    if H:
        gaps = sorted(gaps, key=lambda g: SMC.gap_rank(app, g, H))
    for g in gaps:
        tg = g.get("target") or {}
        tris = _dep_triples(app, tg)
        if H and len(tris) > 1:
            tris.sort(key=lambda t: 0 if any(SMC.targets_for_writer(H, "*::" + U.control_cell(s)) for s in ((t or {}).get("write_steps") or [])) else 1)
        tri = tris[0]
        w_steps = (tri or {}).get("write_steps"); r_steps = (tri or {}).get("read_steps")
        setup = tg.get("setup") or (tri or {}).get("setup_steps") or []
        if not w_steps or not r_steps: continue
        wpage = U.parse_key(tg.get("writer") or "")[0]
        head = head_steps(tc, wpage)
        budget = hi - len(head) - len(w_steps) - len(r_steps)
        body = crop_setup(setup, tc, budget, [w.get("op") for w in w_steps])
        steps = head + body + copy.deepcopy(w_steps) + copy.deepcopy(r_steps)
        if tg.get("distance") == "reload" and not any(s.get("op") in SC.reload_ops(tc) for s in r_steps):
            ro = tc.get("reload_op") or {"op": "reload", "args": {}}
            steps = head + body + copy.deepcopy(w_steps) + [dict(ro) if isinstance(ro, dict) else {"op": ro, "args": {}}] + copy.deepcopy(r_steps)
        lo = int(SC.cfg(tc, "min_steps"))
        while len(steps) < lo and body != setup[-len(body) - 1:] and len(setup) > len(body):
            body = crop_setup(setup, tc, len(body) + 1, [w.get("op") for w in w_steps]); steps = head + body + copy.deepcopy(w_steps) + copy.deepcopy(r_steps)
            if len(body) >= len(setup): break
        at = len(steps)
        R0, R1 = (tri or {}).get("R0") or {}, (tri or {}).get("R1") or {}
        proj = [f for f in (tg.get("proj_fields") or []) if f in R1 and R1.get(f) not in (None, "", [], {}) and SC.J(R1.get(f)) != SC.J(R0.get(f))]
        proj = proj or [f for f in (tri or {}).get("diff") or [] if f in R1 and R1.get(f) not in (None, "", [], {})]
        if not proj: continue
        tests = [{"id": "x_%s" % f, "gate": [], "rt": "valid", "_gap": g["id"], "src": "auto_cross",
                  "logic": [{"kind": "value", "path": f, "op": "set_eq" if isinstance(R1.get(f), list) else "eq", "value": "$GT", "at": at}]} for f in proj[:3]]
        wp = wpage or (tc.get("home_page") or "")
        rv = str(tg.get("reader_view") or "").split("@")[0] or wp
        pages = [tc.get("home_page") or wp] * len(head) + [wp] * (len(steps) - len(head))
        obj = purpose(tc, wp, "dep") if ((tc.get("showcase") or {}).get("purposes") or {}).get("dep:%s" % wp) else \
            "我先在%s页改一项设置,%s后再到%s页继续执行目标操作,确认之前的设置仍在起作用" % (wp, "刷新页面" if tg.get("distance") == "reload" else "离开", rv)
        tasks.append({"objective": obj, "clean_steps": steps, "step_pages": pages, "tests": tests, "_gaps": [g["id"]],
                      "design": {"route": "mech", "kind": "dep", "class_id": tg.get("class_id"), "triple": (tri or {}).get("dep_id")}})
    return tasks


def _dep_prep(app, tc, g, SMC=None, H=None):
    tg = g.get("target") or {}
    tris = _dep_triples(app, tg)
    if H and len(tris) > 1:
        tris.sort(key=lambda t: 0 if any(SMC.targets_for_writer(H, "*::" + U.control_cell(s)) for s in ((t or {}).get("write_steps") or [])) else 1)
    tri = tris[0]
    w_steps = (tri or {}).get("write_steps"); r_steps = (tri or {}).get("read_steps")
    setup = tg.get("setup") or (tri or {}).get("setup_steps") or []
    if not w_steps or not r_steps: return None
    R0, R1 = (tri or {}).get("R0") or {}, (tri or {}).get("R1") or {}
    proj = [f for f in (tg.get("proj_fields") or []) if f in R1 and R1.get(f) not in (None, "", [], {}) and SC.J(R1.get(f)) != SC.J(R0.get(f))]
    proj = proj or [f for f in (tri or {}).get("diff") or [] if f in R1 and R1.get(f) not in (None, "", [], {})]
    if not proj: return None
    wpage = U.parse_key(tg.get("writer") or "")[0]
    return {"g": g, "wpage": wpage, "rv": str(tg.get("reader_view") or "").split("@")[0] or wpage, "dist": tg.get("distance"), "setup": setup,
            "w": copy.deepcopy(w_steps), "r": copy.deepcopy(r_steps), "proj": proj[:2], "R1": R1, "tri": (tri or {}).get("dep_id")}


def design_dep_chains(app, tc, fields, B, gaps, pack):
    hi = int(SC.cfg(tc, "max_steps")); hi2 = int(SC.cfg(tc, "max_steps_same_page")); lo = int(SC.cfg(tc, "min_steps"))
    s_h = int(pack.get("s_h") or hi2); K = int(pack.get("K") or 5); wmax = min(3, K)
    SMC, H = _hints(app)
    if H: gaps = sorted(gaps, key=lambda g: SMC.gap_rank(app, g, H))
    nav = SC.reload_ops(tc)
    ro = tc.get("reload_op") or {"op": "reload", "args": {}}
    ro = dict(ro) if isinstance(ro, dict) else {"op": ro, "args": {}}
    groups = collections.OrderedDict()
    for g in gaps:
        x = _dep_prep(app, tc, g, SMC, H)
        if x: groups.setdefault((x["wpage"], x["rv"], x["dist"]), []).append(x)
    key = lambda st: json.dumps(st, sort_keys=True)

    def build(ch):
        wp, rv, dist = ch[0]["wpage"], ch[0]["rv"], ch[0]["dist"]
        head = head_steps(tc, wp)
        setup = max((c["setup"] for c in ch), key=len)
        body = crop_setup(setup, tc, max(0, hi2 - len(head) - sum(len(c["w"]) for c in ch) - len(ch[0]["r"])), [w.get("op") for c in ch for w in c["w"]])
        steps = head + body; seen_w = set()
        for c in ch:
            for w in c["w"]:
                if key(w) in seen_w and len(c["w"]) == 1: continue
                steps.append(copy.deepcopy(w)); seen_w.add(key(w))
        reloaded = False
        if dist == "reload":
            steps.append(copy.deepcopy(ro)); reloaded = True
        tests = []; last_r = None; ats = {}
        for i, c in enumerate(ch):
            r = [st for st in c["r"] if not (reloaded and st.get("op") == ro.get("op"))]
            if key(r) != last_r: steps += copy.deepcopy(r); last_r = key(r)
            at = len(steps); ats[c["g"]["id"]] = at
            tests += [{"id": "x%02d_%s" % (i + 1, f), "gate": [], "rt": "valid", "_gap": c["g"]["id"], "src": "auto_cross",
                       "logic": [{"kind": "value", "path": f, "op": "set_eq" if isinstance(c["R1"].get(f), list) else "eq", "value": "$GT", "at": at}]} for f in c["proj"]]
        pages = [tc.get("home_page") or wp] * len(head) + [wp] * (len(steps) - len(head))
        return steps, pages, tests

    def cap(steps, pages, n):
        nonnav = {pages[i] for i, st in enumerate(steps) if st.get("op") not in nav}
        return min(hi2, max(hi, s_h)) if (len(nonnav) <= 1 and n > 1) else hi

    def compatible(ch, c):
        if len(ch) >= wmax: return False
        a = {key(x) for x in c["setup"]}
        for o in ch:
            b = {key(x) for x in o["setup"]}
            if not (a <= b or b <= a): return False
            if any(SC.path_overlap(f1, f2) for f1 in c["proj"] for f2 in o["proj"]): return False
        steps, pages, _ = build(ch + [c])
        return len(steps) <= cap(steps, pages, len(ch) + 1)

    tasks = []
    for (wp, rv, dist), xs in groups.items():
        chains = []
        for c in xs:
            for ch in chains:
                if compatible(ch, c): ch.append(c); break
            else: chains.append([c])
        for ch in chains:
            steps, pages, tests = build(ch)
            if len(steps) < lo and len(ch) == 1:
                t1 = design_deps(app, tc, fields, B, [ch[0]["g"]])
                for t_ in t1: t_["design"]["pack"] = True
                tasks += trim_pack(t1, pack)
                continue
            if len(steps) > cap(steps, pages, len(ch)): continue
            again = "刷新页面" if dist == "reload" else "离开"
            if ((tc.get("showcase") or {}).get("purposes") or {}).get("dep:%s" % wp): obj = purpose(tc, wp, "dep")
            elif len(ch) == 1: obj = "我先在%s页改一项设置,%s后再到%s页继续执行目标操作,确认之前的设置仍在起作用" % (wp, again, rv)
            else: obj = "我在%s页依次改几项设置,%s后到%s页查看,确认这几项改动都还在起作用" % (wp, again, rv)
            tasks.append({"objective": obj, "clean_steps": steps, "step_pages": pages, "tests": tests, "_gaps": [c["g"]["id"] for c in ch],
                          "design": {"route": "mech", "kind": "dep_chain" if len(ch) > 1 else "dep", "pack": True,
                                     "class_ids": [(c["g"].get("target") or {}).get("class_id") for c in ch], "triples": [c["tri"] for c in ch]}})
    return tasks


def trim_pack(tasks, pack):
    k = int((pack or {}).get("per_gap_tests") or 2)
    for t in tasks:
        n = collections.Counter(); keep = []
        for x in t.get("tests") or []:
            gid = x.get("_gap") if isinstance(x.get("_gap"), str) else None
            if gid:
                n[gid] += 1
                if n[gid] > k: continue
            keep.append(x)
        t["tests"] = keep
    return tasks


def design(app, gids, B=None, tc=None, fields=None, pack=None):
    B = B or SC.Book(app); tc = tc if tc is not None else (SC.jload(os.path.join(app, "tier_config.json"), {}) or {})
    fields = fields if fields is not None else (SC.jload(os.path.join(app, "fields.json"), {}) or {})
    G = [B.gaps[g] for g in gids if g in B.gaps]
    ex = Examples(app, tc, fields, B)
    if pack:
        tasks = design_dep_chains(app, tc, fields, B, [g for g in G if g["type"] == "dep"], pack)
        tasks += design_cells(app, tc, fields, B, [g for g in G if g["type"] == "cell"], ex, pack)
    else:
        tasks = design_deps(app, tc, fields, B, [g for g in G if g["type"] == "dep"])
        tasks += design_cells(app, tc, fields, B, [g for g in G if g["type"] == "cell"], ex)
    have = {x for t in tasks for x in t["_gaps"]}
    for g in [g for g in G if g["type"] in ("dep_cat", "dep_dim")]:
        cl = ["dep:" + c for c in (g.get("target") or {}).get("classes") or []]
        hit = [t for t in tasks if set(t["_gaps"]) & set(cl)]
        if hit: hit[0]["_gaps"].append(g["id"]); continue
        dg = [B.gaps[c] for c in cl if c in B.gaps and B.gaps[c]["status"] not in ("closed", "waived", "retired")]
        for t in design_deps(app, tc, fields, B, dg[:1]): t["_gaps"].append(g["id"]); tasks.append(t)
    if pack: trim_pack(tasks, pack)
    return {"tasks": tasks}


def brief(app, d, gids, B, tc, fields, redo=None, pack=None):
    ex = Examples(app, tc, fields, B)
    gl = []
    for g in gids:
        x = B.gaps.get(g) or {}; tg = x.get("target") or {}
        e = {k: x.get(k) for k in ("id", "type", "why", "n_attempts", "last_fail", "tasks")}
        e["target"] = {k: v for k, v in tg.items() if k not in ("legacy_triples",)}
        if tg.get("unit"): e["examples"] = [{"step": s, "changed": c} for s, c in (ex.by.get(tg["unit"]) or [])[:4]]
        if x.get("review_fix"): e["review_fix_rule"] = "审题意见只涉及断言时:clean_steps 原样不动(步骤签名不变 → 流水线离线重判、不重签),只改 tests;要改步骤才会重签"
        if x.get("review_fix"): e["review_fix"] = x["review_fix"]; e["review_fix_task"] = SC.jload(os.path.join(app, "tasks", "pipe", x["review_fix"]["task"] + ".json"), None)
        tris_ = [t for t in _dep_triples(app, tg) if isinstance(t, dict)]
        if tris_: e["dep_triples"] = [{k: t.get(k) for k in ("write_steps", "read_steps", "R0", "R1", "diff")} for t in tris_[:1]]
        gl.append(e)
    SMC, H = _hints(app)
    ch = SMC.brief_hints(app, [((B.gaps.get(g) or {}).get("target") or {}).get("writer") or ((B.gaps.get(g) or {}).get("target") or {}).get("unit") for g in gids], H) if H else None
    rules = (pack_rules(pack) if pack else RULES) + ([COVERAGE_RULE] if ch else [])
    out = {"dispatch": d, "app": app, "ts": SC.now(), "gaps": gl, "redo": redo, "rules": rules, "coverage_hints": ch,
           "home": {"op": tc.get("home_op"), "page": tc.get("home_page")}, "page_enter": tc.get("page_enter"), "ops": ops_of(app),
           "page_field": tc.get("page_field") or "page", "limits": {k: SC.cfg(tc, k) for k in ("min_steps", "max_steps", "max_steps_same_page", "max_tests_per_task")},
           "purposes": (tc.get("showcase") or {}).get("purposes") or {}}
    return out
