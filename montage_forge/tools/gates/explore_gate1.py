#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]
import argparse, collections, hashlib, json, os, subprocess, sys, time

import gate_pass, forms, units as U, gate_approvals as GA
import cell_cap as CC
import saturation as SAT
import ctl_probe as CP

TOOLS = _mf_T
SKILL = os.path.dirname(TOOLS)
VERSION = "explore_gate1/1.0 "


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def _sha(p):
    try:
        with open(p, "rb") as f: return hashlib.sha256(f.read()).hexdigest()
    except OSError: return None


def check_saturation(app, form, recompute, fails, info):
    sp = os.path.join(app, "exploration", "saturation.json"); S = _load(sp)
    if not S: fails.append("缺 exploration/saturation.json(先跑 montage-forge explore saturation --write)"); return
    P = forms.params(app, form)
    if recompute:
        try:
            sets, pof, _ = SAT.units_by_round(app, S.get("unit", "key"))
            rows = SAT.rows_from_sets(sets, pof if P.get("new_view_as_page") else None)
        except Exception as e:
            fails.append("从 exploration/runs 重算逐轮单位失败:%s" % e); return
        mine = [(r["round"], r["n_new"], r["base"]) for r in rows]; theirs = [(r.get("round"), r.get("n_new"), r.get("base")) for r in S.get("rounds") or []]
        if mine != theirs: fails.append("saturation.json 的逐轮计数与 runs 重算不符(%s vs %s)→ 重跑 montage-forge explore saturation --write" % (theirs[:5], mine[:5])); return
    else:
        rows = S.get("rounds") or []
    J = SAT.judge(rows, P)
    info["saturation"] = {"verdict": J["verdict"], "stop_round": J["stop_round"], "form": J["form"], "n_rounds": J["n_rounds"], "new_views": J["new_views"]}
    if J["verdict"] != S.get("verdict"): fails.append("saturation.json verdict=%s 与按形态参数重判 %s 不符" % (S.get("verdict"), J["verdict"]))
    if J["verdict"] == "continue": fails.append("未饱和且未到封顶(%d / %d 轮)→ 继续爬" % (J["n_rounds"], J["cap_rounds"]))
    elif J["verdict"] == "unsaturated":
        ok, dec = GA.decision_ok(GA.load(app).get("unsaturated"))
        if not ok:
            fails.append("到封顶 %d 轮仍未饱和 → 交人工复核(在 %s 登记 unsaturated.decision;见 standards/POLICY.md)" % (J["cap_rounds"], GA.path(app)))
        else: info["saturation"]["approved_unsaturated"] = dec
    if J["new_views"]: info["saturation"]["note"] = "SaaS 新视图已登记为新页面:%s(须已单独爬过)" % J["new_views"][:10]


def run_fallback(app, fb):
    r = subprocess.run([sys.executable, fb, app, "--json", os.path.join(app, "exploration", "cell_fallback.json")], capture_output=True, text=True, timeout=1800)
    return r.returncode, (r.stdout or "")[-300:]


def check_cells(app, fails, info):
    cp = os.path.join(app, "exploration", "cells_a3.json"); C = _load(cp)
    if not C: fails.append("缺 exploration/cells_a3.json(先跑 montage-forge explore cells)"); return None
    fb = os.path.join(TOOLS, "explore", "cell_fallback.py")
    if os.path.exists(fb):
        rc, tail = run_fallback(app, fb)
        info["fallback"] = {"exit": rc, "tail": tail}
        if rc == 3 and C.get("source") != "handwritten":
            fails.append("cell_fallback 命中 F1–F4(exit 3)→ 退回 agent 手写 catalog(cells_a3.json source=handwritten,命名 lint orphan=0)")
        elif rc not in (0, 3): fails.append("cell_fallback 出错(exit %d)" % rc)
        if C.get("source") == "handwritten" and (C.get("lint") or {}).get("orphan", 1) != 0:
            fails.append("手写 catalog 命名 lint orphan=%s ≠ 0" % (C.get("lint") or {}).get("orphan"))
    else:
        info["fallback"] = {"exit": None, "note": "cell_fallback.py 未就位"}; fails.append("tools/explore/cell_fallback.py 不存在")
    fj = _load(os.path.join(app, "fields.json"), {}) or {}
    todo = sorted(op for op, e in (fj.get("op_controls") or {}).items() if isinstance(e, dict) and e.get("status") == "todo")
    if todo: fails.append("fields.json op_controls 还有 %d 个 todo(%s …)" % (len(todo), todo[:6]))
    if not fj.get("op_controls"): fails.append("fields.json 没有 op_controls(先 montage-forge explore cells --fields fields.json,再 agent 复核)")
    n = len(C.get("cells") or [])
    capped = C.get("capped") or {}
    out_pages = set(capped.get("out_pages") or [])
    n_in = sum(1 for c in C.get("cells") or [] if c[0] not in out_pages)
    try:
        ec = CC.effective(app)
    except Exception:
        ec = {"cap": CC.DEFAULT_CAP, "source": "default"}
    cap = int(ec["cap"])
    info["hard_cap"] = cap
    info["cell_cap"] = {k: ec[k] for k in ("cap", "source", "default_cap", "decision", "rejected") if k in ec}
    if n_in > cap:
        fails.append("功能格 %d > %d(硬上限,A2 %s):重跑 montage-forge explore cells(会从最低优先级的页剔到 ≤%d,原因 cap_post_derive),或先 montage-forge explore scope 重划范围;"
                     "复杂 SaaS / 原生桌面饱和度没收敛且有状态实体多的,可经人工复核在 gate_approvals 登记 cell_cap 例外(≤500，见 standards/GATES.md Gate 1)%s"
                     % (n_in, cap, "；人工批准上限例外 %s" % ec.get("decision") if ec.get("source") == "approved_override" else "", cap,
                        ";已登记的 cell_cap 无效:%s" % ec["rejected"]["why"] if ec.get("rejected") else "")
                     + (";推导时整页剔不动(%s),要在 A3 复核里页内按格裁剪(先剔 exhausted / untestable、外壳 / 图标格,保留有效果 / 有依赖候选 / 有状态视图页的格,每格写理由 cap)" % (capped.get("unresolved") or {}).get("why", "")
                        if capped.get("unresolved") else ""))
    if capped.get("unresolved"): info["cap_unresolved"] = capped["unresolved"]
    if capped.get("dropped_post_derive"): info["cap_post_derive"] = len(capped["dropped_post_derive"])
    if capped: info["out_pages"] = len(capped.get("out_pages") or [])
    info["n_cells"] = n; info["n_cells_in_scope"] = n_in; info["fields_sha256"] = _sha(os.path.join(app, "fields.json"))
    return C


PLACEHOLDER = [r"^Proj[A-Z]$", r"^@(work|home|test|label\d*)$", r"^(ProjA|ProjB|foo|bar|placeholder|sample)$", r"^«r\d+»$", r"^item [A-Z]$"]
PLACEHOLDER_LABEL_CLASSES = ("input", "select", "option", "radio", "data")


def _is_placeholder(x):
    import re
    return any(re.match(p, str(x or "").strip(), re.I) for p in PLACEHOLDER)


def placeholder_cells(cells, probed=(), approved=()):
    out = []
    for c in cells or []:
        c = list(c) + ["-"] * (3 - len(c))
        k = json.dumps(c[:3], ensure_ascii=False)
        if k in probed or k in approved: continue
        cls, _, lab = str(c[1]).partition("|")
        if (c[2] not in ("-", None) and _is_placeholder(c[2])) or (cls in PLACEHOLDER_LABEL_CLASSES and _is_placeholder(lab)):
            out.append(c[:3])
    return out


def gate_overrides(app, item):
    e = (GA.load(app).get("gate1_overrides") or {}).get(item) or {}
    ok, dec = GA.decision_ok(e)
    return (set(json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x for x in e.get("items") or []) if ok else set()), dec


def instance_map(app, sc):
    if isinstance(sc.get("instances"), dict): return dict(sc["instances"])
    census = ((_load(os.path.join(app, "exploration", "census.json"), {}) or {}).get("pages")) or {}
    if not census: return {}
    import precrawl_scope as PS
    P = dict(PS.PARAMS); P.update(sc.get("params") or {})
    try: _, inst = PS.cluster(census, P)
    except Exception: return {}
    return {p: r for p, r in inst.items() if p != r}


def url_belongs(c_member, c_rep):
    import urllib.parse as up
    um, ur = (c_member or {}).get("url"), (c_rep or {}).get("url")
    if not um or not ur: return False, "摸底缺 URL"
    hm, hr = up.urlsplit(um).netloc, up.urlsplit(ur).netloc
    if hm != hr: return False, "站点不同 %s ≠ %s" % (hm, hr)
    return True, "ok"


def check_census(app, C, fails, info):
    ctl = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    probed = {json.dumps(list(v.get("crawl_cell") or []), ensure_ascii=False) for v in ctl.values() if v.get("conclusion") in ("effect", "no_effect")}
    approved, dec = gate_overrides(app, "placeholder")
    ph = placeholder_cells(C.get("cells") or [], probed, approved)
    if ph: fails.append("普查门 B:%d 个功能格的取值 / 数据类标签是占位值(分母不保真;确是真控件就探针签收,或人工复核在 gate_approvals gate1_overrides.placeholder 单项放行):%s" % (len(ph), ph[:5]))
    if approved: info["placeholder_overrides"] = {"n": len(approved), "decision": dec}
    sc = _load(os.path.join(app, "exploration", "precrawl_scope.json"))
    if sc:
        rd = os.path.join(app, "exploration", "runs")
        crawled = {U.slug(U.cell_page(f)) for f in (os.listdir(rd) if os.path.isdir(rd) else []) if f.endswith(".meta.json")}
        sl = lambda p: U.slug(U.surface_to_page(p))
        inst = {sl(k): v for k, v in instance_map(app, sc).items()}
        census = {sl(k): v for k, v in (((_load(os.path.join(app, "exploration", "census.json"), {}) or {}).get("pages")) or {}).items()}
        miss, via_rep, bad_url = [], 0, []
        for p in sc.get("in_pages") or []:
            if sl(p) in crawled: continue
            r = inst.get(sl(p))
            if r is not None and sl(r) in crawled:
                ok, why = url_belongs(census.get(sl(p)), census.get(sl(r)))
                if ok: via_rep += 1; continue
                bad_url.append((p, r, why)); continue
            miss.append(p)
        ov_pages, _ = gate_overrides(app, "scope_missing")
        if ov_pages:
            miss = [p for p in miss if p not in ov_pages and U.surface_to_page(p) not in ov_pages]; info["scope_missing_overrides"] = len(ov_pages)
        if miss: fails.append("普查门 B:爬前限定范围的范围内页有 %d 个没爬过(不是已爬代表页的同工具入口):%s" % (len(miss), miss[:6]))
        if bad_url: fails.append("普查门 B:%d 个同工具入口的 URL 归属核对不过(按独立页补爬,或修摸底):%s" % (len(bad_url), bad_url[:4]))
        info["scope"] = {"full": bool(sc.get("full")), "in_pages": len(sc.get("in_pages") or []), "out_pages": len(sc.get("out_pages") or []),
                         "instance_pages_via_rep": via_rep, "params": (sc.get("params") or {}).get("status")}
    info["census_placeholder"] = len(ph)


def check_error_pages(app, info, warns):
    rd = os.path.join(app, "exploration", "runs"); crawl = {}
    for f in sorted(os.listdir(rd)) if os.path.isdir(rd) else []:
        if not f.endswith(".meta.json"): continue
        m = _load(os.path.join(rd, f)) or {}
        ep = m.get("error_page") if isinstance(m, dict) else None
        if not ep: continue
        pg = U.cell_page(str(m.get("cell") or f[:-10]))
        e = crawl.setdefault(pg, {"why": ep.get("why"), "url": ep.get("url"), "cells": []}); e["cells"].append(str(m.get("cell") or f[:-10]))
    sc = _load(os.path.join(app, "exploration", "precrawl_scope.json")) or {}
    census = {p: {"why": d.get("why"), "url": d.get("url")} for p, d in ((sc.get("error_pages") or {}) if isinstance(sc, dict) else {}).items()}
    in_pages = {U.slug(U.surface_to_page(p)) for p in (sc.get("in_pages") or [])} if isinstance(sc, dict) else set()
    in_scope_err = sorted(p for p in crawl if U.slug(p) in in_pages)
    info["error_pages"] = {"crawl": len(crawl), "census": len(census), "in_scope": len(in_scope_err),
                           "pages": {"crawl": crawl, "census": census}}
    if crawl: warns.append("错误页:%d 页爬到的是错误页(HTTP ≥400 / 404·Not Found 特征;范围内 %d 页),不产出格 —— 查驱动的 URL 拼法 / goto 后重爬:%s" % (
        len(crawl), len(in_scope_err), ["%s(%s)" % (p, (d.get("url") or "")) for p, d in sorted(crawl.items())][:8]))
    if census: warns.append("错误页:爬前摸底 %d 页是错误页,未进范围:%s" % (len(census), sorted(census)[:8]))


def check_controls(app, fails, info):
    out, st = CP.conclude(app, write=False)
    info["concl"] = {k: st[k] for k in ("effect", "no_effect", "untestable", "exhausted", "pending")}
    info["exhausted_rate"] = st["exhausted_rate"]; info["yellow"] = st["yellow"]
    if st["pending"]: fails.append("%d 个控件没有结论(四选一:有效果 / 无可观测效果 / 测不了 / 探针用尽)" % st["pending"])
    if st["n_bad"]: fails.append("%d 张回执非法(签名 / 组件版本 / 结论枚举):%s" % (st["n_bad"], st["bad_receipts"][:5]))
    saved = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    diff = [cid for cid, v in out.items() if (saved.get(cid) or {}).get("conclusion") != v["conclusion"]]
    if diff or set(saved) != set(out): fails.append("exploration/controls.json 与回执重算不一致 %d 条(先 montage-forge explore conclude)" % (len(diff) + len(set(saved) ^ set(out))))
    ov_unm, _ = gate_overrides(app, "unmapped")
    unm = [(cid, v["crawl_cell"]) for cid, v in out.items() if v["conclusion"] in ("effect", "no_effect") and not v["units"]
           and cid not in ov_unm and json.dumps(list(v["crawl_cell"]), ensure_ascii=False) not in ov_unm]
    if ov_unm: info["unmapped_overrides"] = len(ov_unm)
    if unm: fails.append("%d 个有结论的控件没映射到单位键(fields.json op_controls / page_alias):%s" % (len(unm), unm[:5]))
    return out


def build_F(app, C, controls, info):
    out_pages = set(((C.get("capped") or {}).get("out_pages")) or [])
    tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    pfield = tc.get("page_field") or "page"
    try:
        import scope_filter as SF
        scope = SF.load_scope(app); PR = SF.Presence(app, scope=scope) if scope.limited else None
    except Exception as ex:
        SF = None; scope = None; PR = None; info["scope_filter_error"] = repr(ex)[:200]
    by_unit = collections.OrderedDict(); excluded = {}; oos_detail = {}; ev_dropped = {}
    rank = {"effect": 0, "no_effect": 1, "untestable": 2, "exhausted": 3}
    for cid, v in sorted(controls.items()):
        evs = "in"
        if SF is not None and scope is not None and scope.limited and v.get("receipt"):
            evs = SF.evidence_scope(app, scope, v["receipt"], pfield)
        for uk in v["units"]:
            e = by_unit.setdefault(uk, {"crawl_cells": [], "conclusions": [], "effect_fields": set(), "receipts": [], "oos_ev": []})
            e["crawl_cells"].append(v["crawl_cell"])
            if evs == "out_receipt":
                e["oos_ev"].append({"ctrl": cid, "evidence": evs, "conclusion": v["conclusion"], "effect_fields": sorted(v["effect_fields"] or []), "receipt": v["receipt"]})
                continue
            e["conclusions"].append(v["conclusion"])
            e["effect_fields"] |= set(v["effect_fields"] or []); e["receipts"].append(v["receipt"])
    gaps = {}
    spec = SF.nonsubst_spec(tc) if SF is not None else None
    for uk, e in by_unit.items():
        pg, cell = U.parse_key(uk)
        if PR is not None:
            ok, why, _ins = PR.unit_scope(uk)
            if not ok:
                excluded[uk] = "out_of_scope_template" if pg == "*" else "out_of_scope"; oos_detail[uk] = why; continue
        if e["oos_ev"]: ev_dropped[uk] = e["oos_ev"]
        if not e["conclusions"]:
            concls = [x["conclusion"] for x in e["oos_ev"]]
            concl = min(concls, key=lambda c: rank.get(c, 9)) if concls else "no_effect"
            eff = set()
        else:
            concl = min(e["conclusions"], key=lambda c: rank.get(c, 9)); eff = e["effect_fields"]
        if concl in ("untestable", "exhausted"): excluded[uk] = concl; continue
        if concl == "effect" and SF is not None and SF.no_substantive(tc, eff, spec):
            excluded[uk] = "no_substantive_effect"; oos_detail[uk] = "effect_fields=%s" % sorted(eff); continue
        gid = "cell:" + uk
        tg = {"unit": uk, "page": pg, "cell": cell, "crawl_cells": e["crawl_cells"], "conclusion": concl,
              "effect_fields": sorted(eff) if concl == "effect" else [],
              "receipt": next((r for r in e["receipts"] if r), None) or next((x["receipt"] for x in e["oos_ev"] if x.get("receipt")), None), "scope": "in"}
        if e["oos_ev"]: tg["effect_out_of_scope_dropped"] = sorted({f for x in e["oos_ev"] for f in x["effect_fields"]})
        gaps[gid] = {"id": gid, "type": "cell", "status": "open", "source": "gate1:F", "n_attempts": 0, "attempts": [], "tasks": [],
                     "priority": 0, "opened": time.strftime("%Y-%m-%d %H:%M:%S"), "closed": None, "dispatch": None, "cooldown": False,
                     "why": "功能格须在展示题中被用到" + ("(有效果:须对 effect_fields 之一有实质断言)" if concl == "effect" else ""),
                     "target": tg, "log": []}
    n_out = sum(1 for c in C.get("cells") or [] if c[0] in out_pages)
    F = {"version": 1, "kind": "F", "app": os.path.abspath(app), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
         "writer": "explore_gate1.py", "units_version": U.VERSION, "skill_commit": _commit(),
         "stats": {"n": len(gaps), "by_type": {"cell": len(gaps)}, "excluded": excluded, "sampled_out_cells": n_out,
                   "out_of_scope": oos_detail, "effect_out_of_scope_dropped": ev_dropped, "scope_src": getattr(scope, "src", None),
                   "effect": sum(1 for g in gaps.values() if g["target"]["conclusion"] == "effect")},
         "gaps": gaps}
    with open(os.path.join(app, "exploration", "gaps_F.json"), "w", encoding="utf-8") as f: json.dump(F, f, ensure_ascii=False, indent=1)
    info["n_F"] = len(gaps); info["n_units"] = len(by_unit); info["excluded"] = len(excluded)
    info["excluded_by"] = dict(collections.Counter(excluded.values()))
    return F


def _commit():
    try: return subprocess.run(["git", "-C", SKILL, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception: return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gate 1: control & exploration gate")
    ap.add_argument("--app", default="."); ap.add_argument("--form", default=None)
    ap.add_argument("--no-recompute-sat", action="store_true", help="不从 runs 重算逐轮单位(离线检查用;此模式不写通行证)")
    a = ap.parse_args(argv); app = a.app
    fails, info, warns = [], {"version": VERSION}, []
    check_error_pages(app, info, warns)
    check_saturation(app, a.form, not a.no_recompute_sat, fails, info)
    C = check_cells(app, fails, info)
    if C: check_census(app, C, fails, info)
    controls = check_controls(app, fails, info) if C else {}
    if C and not fails: build_F(app, C, controls, info)
    print("=" * 60); print(json.dumps(info, ensure_ascii=False, indent=1)[:3000]); print("=" * 60)
    for w in warns: print("  [告警]", w)
    if warns: info["warnings"] = warns
    if fails:
        print("explore_gate1: FAIL (%d)" % len(fails)); [print("  -", f) for f in fails[:200]]
        gp = gate_pass.pass_path(app, 1)
        with open(gp, "w", encoding="utf-8") as f: json.dump({"stage": 1, "result": "FAIL", "ts": 0, "writer": "explore_gate1.py", "fails": fails[:200]}, f, ensure_ascii=False, indent=1)
        return 2
    if info.get("yellow"): print(" [黄] 探针用尽 %.1f%% > 5%%:标黄交人工复核(门不拦)" % (100 * info["exhausted_rate"]))
    if a.no_recompute_sat:
        print("explore_gate1: PASS(离线模式 --no-recompute-sat,不写通行证)"); return 0
    print("explore_gate1: PASS"); gate_pass.write_pass(1, app, "PASS", info); return 0


if __name__ == "__main__":
    sys.exit(main())
