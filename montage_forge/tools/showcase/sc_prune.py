#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sc_prune.py — Minimal-cover showcase video pruning before Gate 3 sealing."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates", "showcase")) if _p not in _mf_sys.path]
import argparse, collections, hashlib, json, os, sys, time

SCHEMA = "showcase_prune/1"
PRUNE_DIR = os.path.join("logs", "showcase", "prune")
REPORT = os.path.join(PRUNE_DIR, "PRUNE.json")
REPORT_MD = os.path.join(PRUNE_DIR, "PRUNE.md")
CANDS = os.path.join(PRUNE_DIR, "FREEZE_CANDIDATES.json")
APPLY_LOG = os.path.join(PRUNE_DIR, "apply_log.jsonl")
DEFAULT_RATIO = 1.3
LIVE_SKIP = ("waived", "retired")
EXIT_OVER = 4


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
def now(): return time.strftime("%Y-%m-%d %H:%M:%S")


def cfg(tc):
    c = ((tc or {}).get("showcase") or {}).get("prune")
    c = c if isinstance(c, dict) else ({"gate": c} if isinstance(c, bool) else {})
    return {"gate": c.get("gate", "auto"), "ratio": float(c.get("ratio") or DEFAULT_RATIO)}


def pruned_ids(app):
    c = jload(os.path.join(app, CANDS), {}) or {}
    return set(c.get("pruned") or []) if isinstance(c, dict) else set()


def showcase_sha(app):
    try:
        import gate_pass as GP
        return GP.subset_sha(app, "tasks/ledger.json#showcase")
    except Exception:
        return None, None


def file_sha(p):
    try: return hashlib.sha256(open(p, "rb").read()).hexdigest()
    except Exception: return None


def a6_items(app, tc, L):
    import gen_heldout as GH, heldout_common as HC
    P = lambda *x: os.path.join(app, *x)
    tc = HC.norm_tc(tc or {})
    page_field = tc.get("page_field") or "page"; home_op = tc.get("home_op") or "home"; nav_ops = set(tc.get("nav_ops") or []) | {home_op}
    free_keys = set(tc.get("heldout_free_keys") or ["text", "items", "query", "q", "note", "delta"])
    obj_keys = set(tc.get("heldout_object_keys") or ["find", "parent", "target", "into", "a", "b"])
    rules = tc.get("heldout_token_rules") or GH.DEFAULT_TOKEN_RULES
    lops = tc.get("lifecycle_ops") or {"undo": {"op": "undo"}, "redo": {"op": "redo"}, "reload": {"op": "reload"}}
    fields_j = jload(P("fields.json"), {}) or {}
    pos = HC.positional_args(tc) if hasattr(HC, "positional_args") else set()
    try: RL = GH._rules()
    except Exception: RL = None
    deferred = HC.deferred_ids(app) if tc.get("heldout_deferred_exclude", True) is not False else set()
    try: scope = HC.heldout_scope(app, tc)
    except Exception: scope = None
    in_scope = (lambda pg: scope.page_in(pg)) if scope is not None else (lambda pg: True)
    kinds = {}; out = {}; occ = []; enum_any = set()
    doms = tc.get("control_domains") or {}
    for t in GH.main_tasks(L):
        if t.get("tier") == "cross_feature" or t.get("id") in deferred: continue
        steps = t.get("clean_steps") or []; RS = GH.probe_runs(P, t["id"]); S = RS[0] if RS else []
        has_pf = bool(S) and any(page_field in s for s in S)
        pages_of = [(S[i + 1].get(page_field) if has_pf and i + 1 < len(S) else None) or "_app" for i in range(len(steps))]
        items = set()
        for i, st in enumerate(steps):
            pg = pages_of[i]
            if RL is not None and in_scope(pg):
                for v in (st.get("args") or {}).values():
                    if isinstance(v, str):
                        for q in RL.quirk_features(v, tc): items.add(("quirk", pg, q))
            op = st.get("op")
            if op in nav_ops: continue
            for tok in GH.tokens_of(st, rules): items.add(("token", tok))
            lc = GH.lifecycle_of(st, lops)
            if lc: items.add(("life", lc))
            if not in_scope(pg): continue
            items.add(("op", pg, op)); items.add(("ctl", pg, HC.ctl_key(st)))
            for k, v in (st.get("args") or {}).items():
                items.add(("arg", pg, op, k))
                kk = (pg, op, k); kd = HC.arg_kind(op, k, v, tc, fields_j, free_keys, obj_keys)
                if kk not in kinds: kinds[kk] = kd
                if kd == "enum": enum_any.add(kk)
                if k not in pos: occ.append((t["id"], kk, J(v)))
            if op == "select":
                items.add(("selval", pg, str(HC.ctl_id(st.get("args") or {}, tc)), J((st.get("args") or {}).get("value"))))
        out[t["id"]] = items
    for tid, (pg, op, k), jv in occ:
        if (pg, op, k) not in enum_any and kinds.get((pg, op, k)) != "enum" and not (op == "select" and k == "id"): continue
        dom = [True, False] if (op == "check" and k == "on") else doms.get("%s.%s" % (op, k))
        if dom and set(map(str, dom)) <= {"True", "False"}: continue
        out[tid].add(("val", pg, op, k, jv))
    return out


def plan(app, ratio=None, B=None, cov=None, tc=None):
    import sc_common as SC
    app = os.path.abspath(app)
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    c = cfg(tc); ratio = float(ratio or c["ratio"])
    L = SC.ledger(app)
    import heldout_common as HC
    deferred = HC.deferred_ids(app)
    cands = [t for t in L if isinstance(t, dict) and t.get("src") == SC.SRC and t.get("id") not in deferred]
    cid = [t["id"] for t in cands]; steps = {t["id"]: len(t.get("clean_steps") or []) for t in cands}
    tgaps = {t["id"]: list(t.get("target_gaps") or []) for t in cands}
    gaps_p = os.path.join(app, "logs", "showcase", "gaps.json")
    if B is not None or os.path.exists(gaps_p):
        B = B or SC.Book(app); cov = cov if cov is not None else SC.coverage(app, B, tc=tc); gap_src = "coverage"
        gtab = {gid: {"type": g.get("type"), "status": g.get("status")} for gid, g in B.gaps.items()}
    else:
        M = jload(os.path.join(app, "logs", "showcase", "demo_manifest.json"), {}) or {}
        gtab, cov = {}, {}
        for kind, typ, pre in (("cells", "cell", "cell:"), ("dep_classes", "dep", "dep:")):
            for k, e in (M.get(kind) or {}).items():
                gtab[pre + k] = {"type": typ, "status": e.get("status")}; cov[pre + k] = {"by": list(e.get("tasks") or [])}
        gap_src = "demo_manifest" if M else "none"
    live = {gid: g for gid, g in gtab.items() if g.get("type") in ("cell", "dep", "dep_cat", "dep_dim") and g.get("status") not in LIVE_SKIP}
    cover = collections.defaultdict(set)
    uncoverable = []
    cset = set(cid)
    for gid in sorted(live):
        by = [x for x in (cov.get(gid) or {}).get("by") or [] if x in cset]
        if not by: uncoverable.append(gid); continue
        for x in by: cover[x].add(("gap", gid))
    A6 = a6_items(app, tc, L)
    fixed_items = set().union(*[v for k, v in A6.items() if k not in cset]) if A6 else set()
    for x in cid:
        for it in A6.get(x) or ():
            if it not in fixed_items: cover[x].add(("a6",) + tuple(it))
    universe = set().union(*cover.values()) if cover else set()
    holders = collections.defaultdict(list)
    for x, its in cover.items():
        for it in its: holders[it].append(x)
    live_by_task = {x: {it for it in cover.get(x, ()) if it[0] == "gap"} for x in cid}
    def retired_only(x):
        if live_by_task[x]: return False
        tg = tgaps[x]
        return all((gtab.get(g) or {}).get("status") in LIVE_SKIP or g not in gtab for g in tg)
    ret_only = sorted(x for x in cid if retired_only(x))
    forced = sorted({h[0] for it, h in holders.items() if len(h) == 1})
    left = set(universe); chosen = []; rset = set(ret_only)
    while left:
        best = None
        for x in cid:
            new = cover.get(x, set()) & left
            if not new: continue
            key = (0 if x in rset else 1, len(new), sum(1 for it in new if it[0] == "gap"), -steps.get(x, 0))
            if best is None or key > best[0] or (key == best[0] and x < best[1]): best = (key, x)
        if best is None: break
        chosen.append(best[1]); left -= cover[best[1]]
    keep = list(chosen)
    for x in reversed(chosen):
        rest = [y for y in keep if y != x]
        cov_rest = set().union(*[cover[y] for y in rest]) if rest else set()
        if universe <= cov_rest: keep = rest
    greedy_n = len(keep); method = "greedy"
    ex = exact_cover(cid, cover, universe, steps, rset, live_by_task)
    if ex is not None and len(ex) <= len(keep): keep = ex; method = "milp"
    keep_set = set(keep)
    ok_cover = universe <= (set().union(*[cover[y] for y in keep]) if keep else set())
    cur_pruned = pruned_ids(app)
    current = [x for x in cid if x not in cur_pruned]
    floor = len(keep)
    limit = floor * ratio
    why_keep = {x: sorted(item_str(it) for it in cover[x] if holders[it] == [x])[:6] for x in keep}
    by_type = collections.Counter(it[0] if it[0] == "gap" else "a6:" + it[1] for it in universe)
    gap_types = collections.Counter((gtab.get(it[1]) or {}).get("type") for it in universe if it[0] == "gap")
    ssha, n_sc = showcase_sha(app)
    rep = {"schema": SCHEMA, "ts": now(), "app": app, "method": method, "greedy_floor": greedy_n,
           "gap_source": gap_src,
           "inputs": {"showcase_sha": ssha, "n_showcase": n_sc, "gaps_sha": file_sha(gaps_p),
                      "deferred": sorted(deferred & {t.get("id") for t in L if isinstance(t, dict)})},
           "counts": {"candidates": len(cid), "current": len(current), "already_pruned": len(cur_pruned & cset), "floor": floor, "forced": len(forced),
                      "suggest_keep": floor, "suggest_drop": len(cid) - floor, "retired_only": len(ret_only),
                      "retired_only_kept": len(set(ret_only) & keep_set), "uncoverable_gaps": len(uncoverable),
                      "elements": len(universe), "elements_gap": sum(1 for it in universe if it[0] == "gap"), "elements_a6": sum(1 for it in universe if it[0] == "a6")},
           "elements_by_type": dict(sorted(by_type.items())), "gap_elements_by_type": dict(sorted((str(k), v) for k, v in gap_types.items())),
           "ratio": ratio, "limit": round(limit, 1), "over": len(current) > limit, "cover_complete": ok_cover,
           "keep": sorted(keep), "drop": sorted(set(cid) - keep_set), "retired_only_tasks": ret_only, "uncoverable": uncoverable[:200],
           "forced_tasks": forced, "why_keep": why_keep,
           "note": "floor = 贪心 + 倒序去冗余后的题数(覆盖全部活缺口与 A6 元素的近似最小集,上界);forced = 某元素唯一覆盖题数(下界)。"
                   "--apply 只改冻结候选清单(FREEZE_CANDIDATES.json)、视频移 demos/pruned,不删文件、不改 ledger / og。"}
    return rep


def exact_cover(cid, cover, universe, steps, rset, live_by_task, time_limit=60):
    try:
        import numpy as np
        from scipy.optimize import milp, LinearConstraint, Bounds
        from scipy.sparse import lil_matrix
    except Exception:
        return None
    xs = [x for x in cid if cover.get(x)]
    if not xs or not universe: return []
    el = sorted(universe, key=lambda it: J(it)); ei = {it: i for i, it in enumerate(el)}
    A = lil_matrix((len(el), len(xs)))
    for j, x in enumerate(xs):
        for it in cover[x]: A[ei[it], j] = 1
    ms = max(1, max(steps.get(x, 0) for x in xs)); mg = max(1, max(len(live_by_task.get(x) or ()) for x in xs)); n = len(xs)
    c = np.array([1.0 + (0.5 / n) * (x in rset) + (0.3 / n) * steps.get(x, 0) / ms - (0.1 / n) * len(live_by_task.get(x) or ()) / mg + (0.01 / n) * j / n
                  for j, x in enumerate(xs)])
    try:
        r = milp(c, constraints=LinearConstraint(A.tocsr(), lb=np.ones(len(el)), ub=np.inf), integrality=np.ones(n), bounds=Bounds(0, 1),
                 options={"time_limit": time_limit, "disp": False})
    except Exception:
        return None
    if r is None or r.x is None or r.status != 0: return None
    keep = [x for j, x in enumerate(xs) if r.x[j] > 0.5]
    got = set().union(*[cover[x] for x in keep]) if keep else set()
    return keep if universe <= got else None


def item_str(it):
    if it[0] == "gap": return it[1]
    return "a6:" + "|".join(str(y) for y in it[1:])


def write_report(app, rep):
    jdump(rep, os.path.join(app, REPORT))
    c = rep["counts"]
    md = ["# 展示视频最小覆盖检查(montage-forge showcase prune)", "",
          "- 时间:%s;app:%s" % (rep["ts"], rep["app"]),
          "- 现有 %d 段(候选 %d,已精简 %d);**下限 %d 段**(唯一覆盖 %d 段);下限 × %.2f = %.1f → %s" % (
              c["current"], c["candidates"], c["already_pruned"], c["floor"], c["forced"], rep["ratio"], rep["limit"], "**超过,门3 会拦**" if rep["over"] else "未超"),
          "- 要保住的元素 %d 个:缺口 %d(%s)、A6 %d(%s);按 by 列表关不上的缺口 %d 个(本来就没关,不算)" % (
              c["elements"], c["elements_gap"], rep["gap_elements_by_type"], c["elements_a6"],
              {k: v for k, v in rep["elements_by_type"].items() if k != "gap"}, c["uncoverable_gaps"]),
          "- 只演示退役单元的题 %d 道(其中因独占 A6 元素保留 %d 道)" % (c["retired_only"], c["retired_only_kept"]),
          "- 覆盖完整:%s" % rep["cover_complete"], "",
          "## 建议保留(%d)" % len(rep["keep"]), "", ", ".join(rep["keep"]), "",
          "## 建议精简(%d)" % len(rep["drop"]), "", ", ".join(rep["drop"]), "",
          "执行:`montage-forge showcase prune --apply`(只改冻结候选清单,录像移 demos/pruned,不删文件);撤销:`montage-forge showcase prune --restore`。"]
    with open(os.path.join(app, REPORT_MD), "w", encoding="utf-8") as f: f.write("\n".join(md) + "\n")


def apply(app, rep, keep_extra=()):
    import demos as DM
    keep = set(rep["keep"]) | set(keep_extra or ())
    cands = set(rep["keep"]) | set(rep["drop"])
    drop = sorted(cands - keep)
    moved = []
    for tid in drop:
        r = DM.prune_move(app, tid)
        if r: moved.append({"tid": tid, "src": os.path.relpath(r[0], app), "dst": os.path.relpath(r[1], app)})
    rec = {"schema": SCHEMA, "ts": now(), "keep": sorted(keep & cands), "pruned": drop, "keep_extra": sorted(set(keep_extra or ())),
           "report_sha": file_sha(os.path.join(app, REPORT)), "showcase_sha": rep["inputs"]["showcase_sha"], "floor": rep["counts"]["floor"], "moved": moved}
    jdump(rec, os.path.join(app, CANDS))
    with open(os.path.join(app, APPLY_LOG), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": rec["ts"], "op": "apply", "n_keep": len(rec["keep"]), "n_pruned": len(drop), "n_moved": len(moved), "pruned": drop}, ensure_ascii=False) + "\n")
    return rec


def restore(app):
    import demos as DM
    c = jload(os.path.join(app, CANDS), {}) or {}
    back = []
    for tid in c.get("pruned") or []:
        src = DM.pruned_path(app, tid)
        if not os.path.isfile(src): continue
        m = next((x for x in c.get("moved") or [] if x.get("tid") == tid), None)
        dst = os.path.join(app, m["src"]) if m else DM.final_path(app, tid)
        DM.ensure_dir(dst); os.replace(src, dst); back.append(tid)
    if os.path.exists(os.path.join(app, CANDS)): os.remove(os.path.join(app, CANDS))
    os.makedirs(os.path.join(app, PRUNE_DIR), exist_ok=True)
    with open(os.path.join(app, APPLY_LOG), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now(), "op": "restore", "n_back": len(back), "back": back}, ensure_ascii=False) + "\n")
    return back


def gate_check(app, tc=None, kept_ids=None):
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    c = cfg(tc); g = c["gate"]
    if g == "auto":
        gp = jload(os.path.join(app, "gate_pass_3.json"), {}) or {}
        active = not (isinstance(gp, dict) and gp.get("result") == "PASS")
        why = "auto:还没有 PASS 的 gate_pass_3" if active else "auto:已过门3(已过 Gate 3 后跳过拦截)"
    else:
        active = bool(g); why = "tier_config.showcase.prune.gate=%s" % g
    info = {"active": active, "why": why, "ratio": c["ratio"]}
    rep = jload(os.path.join(app, REPORT), None)
    if not isinstance(rep, dict) or rep.get("schema") != SCHEMA:
        info["report"] = None
        return active, (["展示视频最小覆盖检查没跑过:先 `montage-forge showcase prune`,按报告 `--apply` 精简后再封门3"] if active else []), info
    ssha, _ = showcase_sha(app)
    stale = rep["inputs"].get("showcase_sha") != ssha
    floor = int(rep["counts"]["floor"]); limit = floor * c["ratio"]
    if kept_ids is None:
        import sc_common as SC
        kept_ids = [t["id"] for t in SC.showcase_tasks(app) if t["id"] not in pruned_ids(app)]
    n = len(set(kept_ids))
    info.update(report=os.path.relpath(os.path.join(app, REPORT), app), floor=floor, kept=n, limit=round(limit, 1), stale=stale, report_ts=rep.get("ts"))
    fails = []
    if active and stale: fails.append("展示视频最小覆盖报告过期(展示题集合变了):重跑 `montage-forge showcase prune`")
    elif active and n > limit:
        fails.append("展示视频 %d 段 > 下限 %d × %.2f = %.1f:`montage-forge showcase prune --apply` 精简到建议保留清单(%d 段),或人工复核在 tier_config.showcase.prune 调 ratio / 关 gate" % (n, floor, c["ratio"], limit, floor))
    return active, fails, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", default="."); ap.add_argument("--ratio", type=float, default=None)
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--keep-extra", default="")
    ap.add_argument("--restore", action="store_true"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-write", action="store_true", help="只打印,不写报告(离线核对用)")
    a = ap.parse_args(argv); app = os.path.abspath(a.app)
    if a.restore:
        back = restore(app); print("prune --restore:%d 段录像移回,FREEZE_CANDIDATES.json 已删" % len(back)); return 0
    rep = plan(app, a.ratio)
    if not a.no_write: write_report(app, rep)
    c = rep["counts"]
    if a.json: print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print("prune:现有 %d / 下限 %d(唯一覆盖 %d)/ 建议保留 %d、精简 %d;下限 × %.2f = %.1f → %s;元素 %d(缺口 %d、A6 %d);只演示退役单元 %d(留 %d);关不上的缺口 %d;覆盖完整 %s" % (
            c["current"], c["floor"], c["forced"], c["suggest_keep"], c["suggest_drop"], rep["ratio"], rep["limit"], "超过" if rep["over"] else "未超",
            c["elements"], c["elements_gap"], c["elements_a6"], c["retired_only"], c["retired_only_kept"], c["uncoverable_gaps"], rep["cover_complete"]))
        if not a.no_write: print("  报告:%s / %s" % (REPORT, REPORT_MD))
    if a.apply:
        if a.no_write: print("prune --apply 不能和 --no-write 一起用"); return 2
        rec = apply(app, rep, [x for x in a.keep_extra.split(",") if x])
        print("prune --apply:保留 %d、精简 %d(录像移 demos/pruned %d 段)→ %s" % (len(rec["keep"]), len(rec["pruned"]), len(rec["moved"]), CANDS))
        return 0
    return EXIT_OVER if rep["over"] else 0


if __name__ == "__main__":
    sys.exit(main())
