#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, random, re, sys, time

VERSION = "precrawl_scope/1.0"
PARAMS = {"method": "sig", "k": 1, "inst_check": 10, "full_below": 400, "target": 270, "hard_cap": 300, "strat": "groups",
          "inst_thr": 0.85, "tmpl_thr": 0.5, "status": "active"}


def jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 1.0


def leader(page_keys, thr, min_keys=0):
    items = sorted(page_keys.items(), key=lambda kv: (-len(kv[1]), kv[0])); leaders = []; out = {}
    for p, ks in items:
        ks = {k for k in ks if not k.endswith("|<data>")}
        if len(ks) < min_keys: out[p] = p; continue
        best, bj = None, 0.0
        for lp, lks in leaders:
            j = jaccard(ks, lks)
            if min_keys and ks and len(ks & lks) / len(ks) >= thr: j = max(j, len(ks & lks) / len(ks))
            if j > bj: best, bj = lp, j
        if best is not None and bj >= thr: out[p] = best
        else: leaders.append((p, ks)); out[p] = p
    return out


def _bucket(n): return 0 if n == 0 else 1 if n == 1 else 2 if n <= 3 else 3 if n <= 7 else 4


def url_pattern(u, name):
    u = re.sub(r"^https?://[^/]+", "", str(u or name or "")).split("?")[0].split("#")[0]
    segs = [s for s in u.strip("/").split("/") if s]
    if not segs: return "/"
    last = re.sub(r"\.(html?|php|aspx?)$", "", segs[-1].lower())
    toks = [t for t in re.split(r"[-_.]+", last) if t and not t.isdigit()]
    tail = re.sub(r"\d+", "#", toks[-1] if toks else "#")
    return "/" + "/".join(segs[:-1]) + "/*" + ("-" + tail if len(toks) > 1 else tail)


def cluster(census, P=PARAMS):
    cen = {p: set((v or {}).get("units") or []) for p, v in census.items()}
    ne = {p: ks for p, ks in cen.items() if ks}
    inst = {p: p for p in cen}; inst.update(leader(ne, P["inst_thr"], min_keys=3))
    reps = [p for p in cen if inst.get(p, p) == p]
    m = P["method"]
    if m == "sig":
        T = leader({p: cen[p] for p in reps if cen[p]}, P["tmpl_thr"]); lab = {p: T.get(p, "∅") for p in reps}
    elif m == "typecnt":
        lab = {p: "|".join("%s%d" % (k, _bucket(n)) for k, n in sorted(collections.Counter(u.split("|")[0] for u in cen[p] if not u.endswith("<data>")).items())) or "∅" for p in reps}
    elif m == "url":
        lab = {p: url_pattern((census[p] or {}).get("url"), p) for p in reps}
    else:
        raise ValueError("method %r" % m)
    g = collections.defaultdict(list)
    for p, l in lab.items(): g[l].append(p)
    return {k: sorted(v) for k, v in g.items()}, inst


def trial_pages(clusters, P=PARAMS, seed=0):
    rng = random.Random(seed); k = P["k"]
    return {g: rng.sample(ps, min(len(ps), (max(1, -(-len(ps) // 10)) if k == "p10" else int(k)))) for g, ps in sorted(clusters.items())}


def inst_groups(inst, P=PARAMS, seed=0):
    mem = collections.defaultdict(list)
    for p, r in inst.items():
        if r != p: mem[r].append(p)
    rng = random.Random(seed + 99991)
    reps = rng.sample(sorted(mem), min(int(P.get("inst_check") or 0), len(mem)))
    return {r: rng.sample(sorted(mem[r]), min(2, len(mem[r]))) for r in sorted(reps)}


def estimate(clusters, census, trial, trial_cells, inst=None):
    cen = {p: set((v or {}).get("units") or []) for p, v in census.items()}
    star = float(trial_cells.get("*", 0)); pe = {}
    for g, ps in clusters.items():
        S = [p for p in trial.get(g) or [] if p in trial_cells]
        if not S:
            for p in ps: pe[p] = None
            continue
        cells = sum(trial_cells[p] for p in S); u = sum(len(cen.get(p) or ()) for p in S)
        r = cells / u if u >= 5 else None; avg = cells / len(S)
        for p in ps:
            pe[p] = trial_cells[p] if p in trial_cells else ((r * len(cen[p])) if (r is not None and cen.get(p)) else avg)
    known = [v for v in pe.values() if v is not None]
    fill = (sum(known) / len(known)) if known else 0.0
    pe = {p: (v if v is not None else fill) for p, v in pe.items()}
    inc = trial_cells.get("_inst_inc") or {}
    i1 = [x[0] for x in inc.values() if x]; i2 = [x[1] for x in inc.values() if len(x) > 1]
    a1 = (sum(i1) / len(i1)) if i1 else 0.0; a2 = (sum(i2) / len(i2)) if i2 else a1
    q = min(0.98, a2 / a1) if a1 > 0 else 0.0
    members = collections.Counter(r for p, r in (inst or {}).items() if r != p)
    for r, n in members.items():
        for j, p in enumerate(sorted(pp for pp, rr in inst.items() if rr == r and pp != r)):
            pe[p] = a1 * (q ** j)
    return pe, star, star + sum(pe.values())


def site_group(page, census_entry=None):
    e = census_entry or {}
    g = e.get("nav_group") or e.get("category") or e.get("section")
    if g: return "nav:" + str(g)
    u = e.get("url")
    if u:
        path = re.sub(r"^https?://[^/]+", "", str(u)).split("?")[0].split("#")[0]
        segs = [x for x in path.strip("/").split("/") if x]
        if len(segs) >= 2: return "url:/" + "/".join(segs[:min(2, len(segs) - 1)])
    segs = [x for x in re.split(r"[~/]", str(page)) if x]
    if len(segs) >= 2: return "path:" + "/".join(segs[:min(2, len(segs) - 1)])
    return None


def page_score(units):
    us = set(units or ())
    return len(us) + 5 * len({u.split("|")[0] for u in us})


def select_pages(cands, cost, group_of, type_of, score, target, must=(), base=0.0):
    groups = collections.defaultdict(list)
    for p in cands: groups[group_of(p)].append(p)
    chosen = []; used = float(base); spent = collections.Counter(); covered = set()
    for p in must:
        if p in cands and p not in chosen:
            chosen.append(p); used += cost(p); spent[group_of(p)] += cost(p); covered.add(type_of(p))
    left = {g: [p for p in ps if p not in chosen] for g, ps in groups.items()}
    while True:
        best = None
        for g in sorted(left, key=lambda g: (spent[g], str(g))):
            ps = [p for p in left[g] if used + cost(p) <= target]
            if not ps: continue
            ps.sort(key=lambda p: (type_of(p) in covered, -score(p), str(p)))
            best = (g, ps[0]); break
        if best is None: break
        g, p = best; left[g].remove(p); chosen.append(p); used += cost(p); spent[g] += cost(p); covered.add(type_of(p))
    out = {p: "cap" for p in cands if p not in chosen}
    return chosen, used, out


TOOL_TYPES = [
    ("unit_convert", re.compile(r"(convert|converter|conversion|[a-z]-to-[a-z]|\bto\b.*\b(units?|celsius|fahrenheit|meters?|feet|inch|kg|lbs?|bytes?)\b|换算|转换)", re.I)),
    ("generator", re.compile(r"(generat|maker|\brandom\b|\bcreate\b|builder|\bqr\b|password|lorem|uuid|生成)", re.I)),
    ("form_calc", re.compile(r"(calculat|\bcalc\b|compute|solver|estimat|计算)", re.I)),
    ("text_process", re.compile(r"(\btext\b|\bwords?\b|\bcase\b|string|\bcount(er)?\b|\bsort\b|remove|replace|encode|decode|format|minif|beautif|\bdiff\b|ascii|unicode|\bhtml\b|\bjson\b|\bxml\b|文本|字数)", re.I)),
]
SHELL_PAGE_RE = re.compile(r"(^|[/~])(about|contact|privacy|terms|legal|login|signin|signup|register|sitemap|search|faq|help|feedback|cookie)s?([/~]|$)", re.I)
STATEFUL_RE = re.compile(r"(setting|preference|history|recent|saved?\b|bookmark|favou?rite|theme|dark mode|remember|storage|load\b|设置|历史|保存|收藏)", re.I)


def tool_type(page, e):
    e = e or {}
    path = re.sub(r"^https?://[^/]+", "", str(e.get("url") or page))
    path = re.sub(r"\.(html?|php|aspx?)(\b|$)", "", path)
    txt = " ".join(str(x) for x in (re.sub(r"[/~_\-]+", " ", path), e.get("title"), e.get("h1")) if x)
    for t, rx in TOOL_TYPES:
        if rx.search(txt): return t
    return "other"


def is_stateful(e):
    e = e or {}
    if e.get("stateful"): return True
    return bool(STATEFUL_RE.search(" ".join([str(e.get("title") or "")] + [str(u) for u in e.get("units") or []])))


def site_ranks(census, census_raw=None):
    rk = {}
    for p, e in (census or {}).items():
        e = e or {}
        for k in ("home_rank", "nav_rank", "popular_rank"):
            if isinstance(e.get(k), (int, float)): rk[p] = min(rk.get(p, 1e9), e[k])
        if e.get("featured") or e.get("popular"): rk[p] = min(rk.get(p, 1e9), -1)
    if census_raw:
        url2p = {}
        for p, e in (census or {}).items():
            u = (e or {}).get("url")
            if u: url2p[u.rstrip("/")] = p
        for r in census_raw:
            if r.get("page") in ("home", "index", "/") or re.fullmatch(r"https?://[^/]+/?", str(r.get("url") or "")):
                for i, u in enumerate(r.get("links") or []):
                    p = url2p.get(str(u).rstrip("/"))
                    if p is not None and p not in rk: rk[p] = i
                break
    return rk


def detect_tool_hub(census, clusters, inst, census_raw=None, coupling=None):
    reps = [p for p in inst if inst.get(p, p) == p]
    n_types = len(clusters)
    ranks = site_ranks(census, census_raw)
    home_tools = sum(1 for p in ranks if p in census and ((census[p] or {}).get("units")))
    n_nav = len({site_group(p, census.get(p)) for p in census if site_group(p, census.get(p))})
    ok = n_types >= 20 and (home_tools >= 20 or n_nav >= 5) and (coupling is None or coupling <= 0.1)
    return {"suggest": "tool_hub" if ok else None, "n_pages": len(census or {}), "n_reps": len(reps), "n_types": n_types,
            "home_tool_links": home_tools, "n_site_groups": n_nav, "coupling": coupling,
            "rule": "页面类型 ≥20 且(首页并列工具入口 ≥20 或站点分组 ≥5)且跨页耦合 ≤0.1(没有追踪数据时不看)",
            "note": "建议;会话在 PROGRESS 确认后把 tier_config.form 改为 tool_hub 才生效,人工复核可改判"}


def plan_tool_hub(clusters, inst, page_est, star, P, must=(), census=None, legacy=False, census_raw=None):
    census = census or {}
    pg = {p: g for g, ps in clusters.items() for p in ps}
    mem_est = collections.defaultdict(float)
    for p, r in inst.items():
        if r != p: mem_est[r] += page_est.get(p, 0.0)
    cost = {p: page_est.get(p, 0.0) + mem_est.get(p, 0.0) for p in pg}
    rk = site_ranks(census, census_raw)
    st = {p: is_stateful(census.get(p)) for p in pg}
    ttype = {p: ("stateful" if st[p] else tool_type(p, census.get(p))) for p in pg}
    key = lambda p: (rk.get(p, 1e9), not st[p], -page_score((census.get(p) or {}).get("units")), str(p))
    out_reason = {}
    best_of = {}
    for g, ps in clusters.items():
        ps = sorted(ps, key=key)
        best_of[g] = ps[0]
        for p in ps[1:]: out_reason[p] = "same_template_as:%s" % ps[0]
    has_ctl = lambda p: (bool((census.get(p) or {}).get("units")) or any((census.get(p) or {}).get(k) for k in ("n_in", "n_btn", "n_opts"))) and not SHELL_PAGE_RE.search(str(p))
    for p in list(best_of.values()):
        if not has_ctl(p): out_reason[p] = "site_shell" if SHELL_PAGE_RE.search(str(p)) else "no_controls"
    cands = sorted((p for p in best_of.values() if has_ctl(p)), key=key)
    must_reps = [inst.get(p, p) for p in must] if legacy else []
    order, used, out = select_pages(cands, lambda p: cost[p], lambda p: ttype[p], lambda p: pg.get(p),
                                    lambda p: -key(p)[0] * 1000 + (500 if st[p] else 0) + page_score((census.get(p) or {}).get("units")),
                                    P["target"], must_reps, base=star)
    for p in out: out_reason[p] = "cap"
    in_reason = {p: "type=%s%s%s%s" % (ttype[p], "; site_rank=%d" % rk[p] if p in rk and rk[p] < 1e9 else "", "; stateful" if st[p] else "",
                                         "; first_of_template" if best_of.get(pg.get(p)) == p else "") for p in order}
    all_pages = sorted(inst)
    ins = sorted(p for p in all_pages if inst.get(p, p) in set(order))
    out_pages = sorted(set(all_pages) - set(ins))
    for p in out_pages:
        if p not in out_reason: out_reason[p] = "instance_of_out:%s" % inst.get(p, p) if inst.get(p, p) != p else "cap"
    types_all = {ttype[p] for p in pg}; types_in = {ttype[p] for p in order}
    tmpl_all = set(clusters); tmpl_in = {pg[p] for p in order}
    return {"full": False, "in_pages": ins, "out_pages": out_pages, "out_reason": {p: out_reason[p] for p in out_pages}, "in_reason": in_reason,
            "order": order, "est_in": round(used, 1), "hard_cap": P.get("hard_cap", 300), "strat": "tool_hub",
            "type_coverage": round(len(tmpl_in) / len(tmpl_all), 4) if tmpl_all else 1.0, "n_types": len(tmpl_all), "n_types_in": len(tmpl_in),
            "logic_types": {t: sum(1 for p in order if ttype[p] == t) for t in sorted(types_all)}, "logic_types_missing": sorted(types_all - types_in),
            "must_honored": bool(must_reps), "instances": instances_of(inst, ins)}


def plan(clusters, inst, page_est, star, P=PARAMS, must=(), trial=None, seed=0, census=None, legacy=False, census_raw=None):
    total = star + sum(page_est.values()); all_pages = sorted(inst)
    if total < P["full_below"]:
        return {"full": True, "in_pages": all_pages, "out_pages": [], "est_total": round(total, 1), "est_in": round(total, 1),
                "instances": instances_of(inst, all_pages)}
    if P.get("strat") == "tool_hub":
        r = plan_tool_hub(clusters, inst, page_est, star, P, must, census, legacy, census_raw); r["est_total"] = round(total, 1); return r
    if P.get("strat") != "groups":
        return plan_soft(clusters, inst, page_est, star, P, must, trial, seed)
    census = census or {}
    pg = {p: g for g, ps in clusters.items() for p in ps}
    mem_est = collections.defaultdict(float)
    for p, r in inst.items():
        if r != p: mem_est[r] += page_est.get(p, 0.0)
    cost = {p: page_est.get(p, 0.0) + mem_est.get(p, 0.0) for p in pg}
    gof = lambda p: site_group(p, census.get(p)) or ("tmpl:" + str(pg.get(p)))
    must_reps = [inst.get(p, p) for p in must] if legacy else []
    order, used, out = select_pages(list(pg), lambda p: cost[p], gof, lambda p: pg.get(p), lambda p: page_score((census.get(p) or {}).get("units")),
                                    P["target"], must_reps, base=star)
    ins = sorted(p for p in all_pages if inst.get(p, p) in set(order))
    types_all = set(clusters); types_in = {pg[p] for p in order if p in pg}
    out_pages = sorted(set(all_pages) - set(ins))
    return {"full": False, "in_pages": ins, "out_pages": out_pages, "out_reason": {p: "cap" for p in out_pages}, "order": order,
            "est_total": round(total, 1), "est_in": round(used, 1), "hard_cap": P.get("hard_cap", 300),
            "type_coverage": round(len(types_in) / len(types_all), 4) if types_all else 1.0, "n_types": len(types_all), "n_types_in": len(types_in),
            "types_out": sorted(types_all - types_in)[:200],
            "groups": {g: {"pages": sum(1 for p in order if gof(p) == g), "est": round(sum(cost[p] for p in order if gof(p) == g), 1)}
                       for g in sorted({gof(p) for p in pg})},
            "must_honored": bool(must_reps), "instances": instances_of(inst, ins)}


def plan_soft(clusters, inst, page_est, star, P=PARAMS, must=(), trial=None, seed=0):
    rng = random.Random(seed + 7)
    total = star + sum(page_est.values()); all_pages = sorted(inst)
    if total < P["full_below"]:
        return {"full": True, "in_pages": all_pages, "out_pages": [], "est_total": round(total, 1), "est_in": round(total, 1),
                "instances": instances_of(inst, all_pages)}
    pg = {p: g for g, ps in clusters.items() for p in ps}
    mem_est = collections.defaultdict(float)
    for p, r in inst.items():
        if r != p: mem_est[r] += page_est.get(p, 0.0)
    page_est = {p: page_est.get(p, 0.0) + mem_est.get(p, 0.0) for p in pg}
    sel = {p for v in (trial or {}).values() for p in v} | {inst.get(p, p) for p in must}
    used = star + sum(page_est.get(p, 0) for p in sel)
    rest = {g: [p for p in rng.sample(ps, len(ps)) if p not in sel] for g, ps in clusters.items()}
    if P["strat"] == "unif":
        progress = True; order = sorted(clusters, key=lambda g: rng.random())
        while progress:
            progress = False
            for g in order:
                if rest[g] and used + page_est[rest[g][-1]] <= P["target"]:
                    p = rest[g].pop(); sel.add(p); used += page_est[p]; progress = True
    else:
        have = collections.Counter(pg[p] for p in sel if p in pg); lo, hi = 0.0, 1.0
        def pick(f):
            add = []
            for g in clusters:
                q = min(len(clusters[g]), int(round(f * len(clusters[g])))); add += rest[g][:max(0, q - have[g])]
            return add
        for _ in range(30):
            mid = (lo + hi) / 2
            if used + sum(page_est[p] for p in pick(mid)) <= P["target"]: lo = mid
            else: hi = mid
        for p in pick(lo): sel.add(p); used += page_est[p]
    ins = sorted(p for p in all_pages if inst.get(p, p) in sel)
    return {"full": False, "in_pages": ins, "out_pages": sorted(set(all_pages) - set(ins)), "est_total": round(total, 1), "est_in": round(used, 1),
            "instances": instances_of(inst, ins)}


def instances_of(inst, pages):
    ps = set(pages)
    return {p: r for p, r in sorted(inst.items()) if p != r and p in ps}


def _params(app):
    P = dict(PARAMS)
    try:
        import cell_cap
        ec = cell_cap.effective(app)
        P.update({"target": ec["target"], "hard_cap": ec["cap"], "full_below": ec["full_below"], "form": ec.get("form"), "cap_source": ec["source"]})
        if ec.get("decision"): P["cap_decision"] = ec["decision"]
        if ec.get("rejected"): P["cap_rejected"] = ec["rejected"]["why"]
        if ec.get("form") == "tool_hub": P["strat"] = "tool_hub"
    except Exception: pass
    try:
        with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: P.update(json.load(f).get("precrawl_scope") or {})
    except Exception: pass
    return P


def split_error_pages(census, app=None):
    import error_page as EP
    c = EP.cfg(app); ok, err = {}, {}
    for p, e in (census or {}).items():
        d = EP.detect(e if isinstance(e, dict) else {}, c, page=p)
        if d: d["url"] = (e or {}).get("url"); err[p] = d
        else: ok[p] = e
    return ok, err


def _census_raw(app):
    p = os.path.join(app, "exploration", "census_raw.jsonl")
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                try: out.append(json.loads(line))
                except Exception: pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=("trial", "plan")); ap.add_argument("--app", default=".")
    ap.add_argument("--census", default=None); ap.add_argument("--trial-cells", default=None); ap.add_argument("--must", default="")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--legacy", choices=("auto", "yes", "no"), default="auto", help="迁移已有工作区(from_existing)时让 --must 的 shown 页必选;auto = 有 legacy/ 目录")
    a = ap.parse_args(argv); P = _params(a.app)
    with open(a.census or os.path.join(a.app, "exploration", "census.json"), encoding="utf-8") as f: census = json.load(f)["pages"]
    census, err = split_error_pages(census, a.app)
    if err: print("precrawl_scope: %d 个摸底页是错误页(HTTP ≥400 / 404·Not Found 特征),不聚类、不进范围,门1 普查检查列出:%s" % (len(err), sorted(err)[:6]))
    G, inst = cluster(census, P); tr = trial_pages(G, P, a.seed); ig = inst_groups(inst, P, a.seed)
    ex = os.path.join(a.app, "exploration"); os.makedirs(ex, exist_ok=True)
    if a.cmd == "trial":
        out = {"version": VERSION, "params": P, "n_pages": len(census), "n_reps": sum(len(v) for v in G.values()), "n_clusters": len(G),
               "trial": tr, "inst_check": ig, "error_pages": err, "form_suggest": detect_tool_hub(census, G, inst, _census_raw(a.app)), "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        with open(os.path.join(ex, "scope_trial.json"), "w", encoding="utf-8") as f: json.dump(out, f, ensure_ascii=False, indent=1)
        print("precrawl_scope trial: %d 页 → %d 代表页 / %d 类,每类试爬 1 页共 %d 页;同工具多入口校验 %d 组" % (out["n_pages"], out["n_reps"], len(G), sum(len(v) for v in tr.values()), len(ig)))
        return 0
    with open(a.trial_cells, encoding="utf-8") as f: tc = json.load(f)
    pe, star, tot = estimate(G, census, tr, tc, inst)
    legacy = a.legacy == "yes" or (a.legacy == "auto" and os.path.isdir(os.path.join(a.app, "legacy")))
    raw = _census_raw(a.app)
    res = plan(G, inst, pe, star, P, [x for x in a.must.split(",") if x], tr, a.seed, census=census, legacy=legacy, census_raw=raw)
    res.update({"version": VERSION, "params": P, "error_pages": err, "clusters": {g: len(v) for g, v in G.items()}, "must": a.must.split(",") if a.must else [],
                "form_suggest": detect_tool_hub(census, G, inst, raw), "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
    for fn in ("precrawl_scope.json", "scope.json"):
        with open(os.path.join(ex, fn), "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
    if res["form_suggest"].get("suggest") and P.get("form") != "tool_hub":
        print("precrawl_scope: 摸底判断像工具集合站(tool_hub)—— 会话在 PROGRESS 确认后改 tier_config.form=tool_hub 再重跑 plan;%s" % json.dumps({k: res["form_suggest"][k] for k in ("n_types", "home_tool_links", "n_site_groups")}))
    print("precrawl_scope plan: 估计 %.0f 格,%s;范围内 %d 页、范围外 %d 页" % (
        res["est_total"], "<%d 全量" % P["full_below"] if res["full"] else "硬上限 %d 选页,范围内估计 %.0f(目标 %d),页面类型覆盖 %.0f%%" % (P["hard_cap"], res["est_in"], P["target"], 100 * res.get("type_coverage", 1)),
        len(res["in_pages"]), len(res["out_pages"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
