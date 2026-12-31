#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "deps", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, subprocess, sys, time

import gate_pass, forms, units as U, receipts as RC, gate_approvals as GA

TOOLS = _mf_T
SKILL = os.path.dirname(TOOLS)
VERSION = "deps_gate1b/1.0 "
TIMEOUT_H = 2.0
CONTENT_OPS_DEFAULT = ("type_text", "editor_set", "append_text", "set_text")


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip(): out.append(json.loads(line))
    return out


def _commit():
    try: return subprocess.run(["git", "-C", SKILL, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception: return None


def _key():
    import probe as _lp
    return _lp._secret()


def check(app, form, fails, info):
    dd = os.path.join(app, "deps"); P = forms.params(app, form); tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    for f in gate_pass.STAGE_INPUTS["1b"]:
        if not os.path.exists(os.path.join(app, f)) and not f.endswith("gaps_D.json"): fails.append("缺 %s" % f)
    cands = _jsonl(os.path.join(dd, "candidates.jsonl")); nps = _jsonl(os.path.join(dd, "np_removed.jsonl"))
    content = set(tc.get("content_input_ops") or CONTENT_OPS_DEFAULT)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    W = {uk for v in C.values() if v.get("conclusion") == "effect" for uk in v.get("units") or [] if U.cell_op(U.parse_key(uk)[1]) not in content}
    excl = _jsonl(os.path.join(dd, "writers_excluded.jsonl"))
    oos = {e["writer"] for e in excl if e.get("reason") in ("out_of_scope", "no_substantive_effect")}
    covered = {c["writer"] for c in cands} | {(r.get("evidence") or {}).get("writer") for r in nps} | oos
    miss = sorted(W - covered)
    vcand = (_load(os.path.join(dd, "verdicts.json"), {}) or {}).get("candidates") or {}
    for e in excl:
        if e.get("reason") != "dynamic_reveal": continue
        vs = [str((vcand.get(c["cid"]) or {}).get("verdict") or "unsigned") for c in cands if c["writer"] == e["writer"]]
        if vs and all(v in ("absent", "inferred:absent") for v in vs):
            miss.append(e["writer"]); e["reason"] = "dynamic_unlocated"
    miss = sorted(set(miss))
    dyn = sorted(e["writer"] for e in excl if e.get("reason") == "dynamic_unlocated" and e["writer"] in miss)
    if miss: fails.append("%d 个写操作没有候选 / NP 记录、或候选全部 absent(补足迹或读视图%s):%s" % (len(miss), ";其中动态控件 %d 个(reveal 找不到铺垫或驱动没实现钩子):在 tier_config.deps_cfg.star_pages 指定所在页并给铺垫,或判 untestable" % len(dyn) if dyn else "", miss[:6]))
    if oos: info["writers_out_of_scope"] = sorted(oos)[:20]
    if P.get("trace"):
        rw = _load(os.path.join(app, "exploration", "rw_log.json"), {}) or {}
        if not rw.get("ctrls"): fails.append("形态 %s 开数据流追踪,但 exploration/rw_log.json 缺失或为空(爬取时没开 tracer?)" % P["form"])
    info.update(writers=len(W), candidates=len(cands), np_removed=len(nps), np_by=dict(collections.Counter(r.get("np") for r in nps)),
                by_source=dict(collections.Counter(s for c in cands for s in c.get("sources") or [])))
    G = _load(os.path.join(dd, "dep_graph.json"), {}) or {}
    edges = G.get("edges") or {}
    unl = [e for e, x in edges.items() if x.get("category") is None or not x.get("depth") or not x.get("dims")]
    if unl: fails.append("%d 条边缺类别 / 维度 / 深度(在 deps/labels.json 补后重跑 montage-forge deps graph):%s" % (len(unl), unl[:6]))
    info.update(edges=len(edges), by_depth=dict(collections.Counter(str(x.get("depth")) for x in edges.values())))
    classes = {k: v for k, v in (_load(os.path.join(dd, "classes.json"), {}) or {}).items() if not k.startswith("_")}
    kv = (_load(os.path.join(dd, "verdicts.json"), {}) or {}).get("classes") or {}
    waivers = GA.load(app).get("waived_classes") or {}
    st = collections.Counter(); bad = []
    k = None
    import scale as _SC
    fz, fz_why = _SC.factorized_view(app, _load(os.path.join(dd, "classes.json"), {}) or {})
    PRED = ("predicted_dep", "predicted_no_dep")
    concl = {cid for cid in classes if (kv.get(cid) or {}).get("verdict") in ("signed", "no_dep") + (PRED if fz else ())}
    for cid, c in classes.items():
        v = (kv.get(cid) or {}).get("verdict") or "pending"
        if v in PRED and not fz: v = "predicted?"
        if v == "waived":
            if not GA.decision_ok(waivers.get(cid))[0]: v = "waived?"
        if v == "shallow_sampled":
            if c.get("status") != "shallow_sampled" or not (set(c.get("shallow_samples") or []) & concl): v = "shallow_sampled?"
        st[v] += 1
        if v == "signed":
            for m in (kv.get(cid) or {}).get("by") or []:
                rp = os.path.join(dd, "sign_log", m + ".json"); r = _load(rp)
                if r is None: bad.append((cid, m, "缺回执")); continue
                k = k or _key()
                ok, why = RC.verify(r, k, require=("components", "step_sig"))
                if not ok: bad.append((cid, m, why))
    okv = ("signed", "no_dep", "waived", "pending", "waived?", "absent", "shallow_sampled") + (PRED if fz else ())
    pend = st.get("pending", 0) + st.get("waived?", 0) + sum(n for v, n in st.items() if v not in okv)
    if pend: fails.append("%d 个等价类没有结论(签收 / 确认无依赖 / 已豁免 / 浅依赖抽样剔出且同族样本已签%s;豁免由人工复核登记在 gate_approvals waived_classes 并指向 standards/):%s%s" % (
        pend, " / 两段式预测且两段式生效" if fz else "", dict(st), (";predicted? = 有预测结论但两段式未生效(%s),退回按类签" % fz_why) if st.get("predicted?") else ""))
    if bad: fails.append("%d 张签收回执无效:%s" % (len(bad), bad[:5]))
    _G = _load(os.path.join(dd, "dep_graph.json"), {}) or {}
    winc = [k_ for k_ in _G.get("write_incomplete_classes") or [] if not GA.decision_ok(waivers.get(k_))[0]]
    if winc:
        info["write_incomplete_classes"] = winc
        fails.append("%d 个已签类的签收回执是选值类写端只开了菜单 / 写步骤没给值(write_incomplete,规则要求):视为写步骤失败,修写步骤后重签:%s" % (len(winc), winc[:10]))
    for key_, txt_ in (("read_fail_classes", "签收差异的业务字段只是空值互转(\"\" ↔ null)或写趟读到空值(read_fail,规则要求):读取失败不是效果,先关弹层 / 等渲染补读后重签"),
                       ("read_gap_classes", "写端是数据写(不是导航、也不是折叠 / 固定 / 偏好类设置)而签收差异只在账号级字段(read_gap,规则要求):读法没读到业务字段,补读数后重签,不能按账号级偏好豁免")):
        lst_ = [k_ for k_ in _G.get(key_) or [] if not GA.decision_ok(waivers.get(k_))[0]]
        if lst_:
            info[key_] = lst_
            fails.append("%d 个已签类%s:%s" % (len(lst_), txt_, lst_[:10]))
    acct = sorted(k_ for k_, x in (_G.get("classes") or {}).items()
                  if x.get("account_state") and not GA.decision_ok(waivers.get(k_))[0])
    if acct:
        info["account_state_classes"] = acct
        fails.append("%d 个已签等价类的签收差异只在账号级持久字段(account_state,如 sidebar):不能当依赖进 D,交人工复核按 standards/POLICY.md 处理"
                     "(人工复核在 gate_approvals waived_classes 登记;若其实是读法没读到业务字段,补读法后重签):%s" % (len(acct), acct[:10]))
    info.update(n_classes=len(classes), signed=st.get("signed", 0), no_dep=st.get("no_dep", 0), waived=st.get("waived", 0), shallow_sampled=st.get("shallow_sampled", 0),
                predicted_dep=st.get("predicted_dep", 0), predicted_no_dep=st.get("predicted_no_dep", 0))
    check_factorized(app, dd, classes, kv, fz, fz_why, fails, info)
    try:
        import scale as SC
        b = SC.budget(app, None, "gate", classes=_load(os.path.join(dd, "classes.json"), {}) or {}, cands=cands,
                      verdicts=_load(os.path.join(dd, "verdicts.json"), {}) or {})
        info["sign_budget"] = {x: b.get(x) for x in ("n_cells", "to_sign_classes", "pending_classes", "shallow_sampled", "est_hours", "reasons", "approved", "approval")}
        info["merge_health"] = b.get("merge_health")
        if b["blocked"] and not b["approved"]:
            fails.append("规模预算闸:%s(先补数据模型 / 读者族后重跑 montage-forge deps candidates / classes;确需全签由人工复核在 gate_approvals sign_budget 批准):%s" % (
                ";".join(b["reasons"]), SC.render(b).replace("\n", " | ")[:900]))
        mh = b.get("merge_health") or {}
        for w_ in mh.get("warn") or []: print("  [告警·归并健康度] " + w_)
        irr = _jsonl(os.path.join(dd, "entity_irrelevant.jsonl"))
        irr_probs = SC.jsonl_require(irr, ("cid", "group"), "deps/entity_irrelevant.jsonl")
        vc_ = (_load(os.path.join(dd, "verdicts.json"), {}) or {}).get("candidates") or {}
        stale = sorted({r["group"] for r in irr if isinstance(r, dict) and r.get("group") and str((vc_.get(r.get("spot_check")) or {}).get("verdict") or "") in ("dep", "precondition")})
        info["entity_irrelevant"] = {"dropped": len(irr), "groups": len({r.get("group") for r in irr if isinstance(r, dict) and r.get("group")}), "stale_groups": stale, "schema_problems": irr_probs[:6]}
        if stale: fails.append("C 规则抽检签出 dep、写端组仍被 entity_irrelevant 剔:%s(重跑 montage-forge deps classes 展开后补签)" % stale[:8])
        if irr_probs: fails.append("deps/entity_irrelevant.jsonl 字段缺失(应由 montage-forge deps classes 产出,必需列 cid / group / spot_check):%s" % "；".join(irr_probs[:4]))
        rdr, rd_probs = SC.reload_dedup_load(app); bad_g = []
        def _pol(x):
            v = str((vc_.get(x) or {}).get("verdict") or "").split(":")[-1]
            return "pos" if v in ("dep", "precondition", "signed") else "neg" if v in ("no_dep", "random") else None
        for g in sorted({r["group"] for r in rdr if r.get("group")}):
            rs = [r for r in rdr if r.get("group") == g]
            ps = {_pol(x) for x in ([rs[0].get("spot_check")] + list(rs[0].get("kept") or [])) if x} - {None}
            if len(ps) > 1: bad_g.append(g)
        info["reload_dedup"] = {"dropped": len(rdr), "groups": len({r.get("group") for r in rdr if r.get("group")}), "stale_groups": bad_g,
                                "schema_problems": rd_probs[:6], "inferred_rows": sum(1 for r in rdr if r.get("_inferred"))}
        if bad_g: fails.append("刷新去重抽检与留下的刷新族结论不一致、写端组仍被去重:%s(重跑 montage-forge deps classes 展开后补签)" % bad_g[:8])
        if rd_probs:
            fails.append("deps/reload_dedup.jsonl 字段缺失(这份文件应由 montage-forge deps classes 产出,app 不要自己造;已自写的跑 montage-forge deps reload-dedup --fix 规整):%s。%s"
                         % ("；".join(rd_probs[:4]), SC.reload_dedup_schema_text()))
        if mh.get("degraded"):
            fails.append("merge_degraded:%s(先补数据模型 —— montage-forge deps datamodel 改实体挂接、tier_config.deps_cfg.reader_families —— 再 montage-forge deps candidates / classes)" % ";".join(mh.get("why") or []))
    except Exception as e:
        fails.append("规模预算闸算不出:%r" % (e,))
    PC = _load(os.path.join(dd, "patterns_check.json"), {}) or {}
    pc = {p: v for p, v in PC.items() if not p.startswith("_")}
    if not pc: fails.append("缺 deps/patterns_check.json(montage-forge deps patterns check)")
    pend_p = sorted(p for p, v in pc.items() if v.get("signal") and v.get("status") not in ("confirmed", "checked_none"))
    over = sorted(p for p, v in pc.items() if v.get("over_budget"))
    if pend_p: fails.append("%d 个模式有识别信号但查漏未完成:%s" % (len(pend_p), pend_p[:8]))
    if over: fails.append("定向探针超过每模式 2 次:%s" % over)
    meta = PC.get("_meta") or {}
    info.update(pattern_probes=meta.get("probes"), only_by_patterns=meta.get("only_by_patterns"), only_by_patterns_rate=meta.get("only_by_patterns_rate"))
    check_read_views(app, (_load(os.path.join(dd, "read_views.json"), {}) or {}).get("views") or {}, W, tc, fails, info)
    try:
        import datamodel as DM
        dm = _load(os.path.join(dd, "datamodel.json")) or DM.build(app, write=False)
        sc = dm.get("soft_checks") or {}
        info["datamodel_soft_checks"] = {k: (len(v), list(v)[:8]) for k, v in sc.items()}
        info["datamodel_probe_budget"] = (dm.get("_meta") or {}).get("probe_budget")
        warn = ["%s %d" % (k, len(v)) for k, v in sc.items() if v]
        if warn: print("  [软检查·数据模型图] " + ";".join(warn) + "(只告警;真漏触发补探针,与模式库查漏共用 ≤10% 预算)")
        pb = (dm.get("_meta") or {}).get("probe_budget") or {}
        if pb.get("share_of_candidates", 0) > pb.get("limit", 0.1): print("  [软检查] 查漏探针占候选 %.1f%% > 10%%" % (100 * pb["share_of_candidates"]))
    except Exception as e:
        info["datamodel_soft_checks"] = {"error": repr(e)[:200]}
    T = _load(os.path.join(dd, "timing.json"), {}) or {}
    if T.get("start") and T.get("end"):
        h = (T["end"] - T["start"]) / 3600.0; info["hours"] = round(h, 2); info["timeout"] = h > TIMEOUT_H
    else: info["timeout"] = None
    return G, classes, kv


def effect_writers(app, tc=None):
    tc = tc if tc is not None else (_load(os.path.join(app, "tier_config.json"), {}) or {})
    content = set(tc.get("content_input_ops") or CONTENT_OPS_DEFAULT)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    return {uk for v in C.values() if v.get("conclusion") == "effect" for uk in v.get("units") or [] if U.cell_op(U.parse_key(uk)[1]) not in content}


def read_views_precheck(app, V=None):
    tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    if V is None: V = (_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
    fails, info = [], {}
    check_read_views(app, V, effect_writers(app, tc), tc, fails, info)
    return fails, info


def check_read_views(app, V, W, tc, fails, info):
    vpages = {v.get("page") for v in V.values() if v.get("kind") == "view"}
    wpages = {U.parse_key(w)[0] for w in W} - {"*"}
    nov = sorted(wpages - vpages)
    if nov: fails.append("写操作所在页没有读视图:%s" % nov[:8])
    has_reload = tc.get("reload_op", True) is not False
    if has_reload:
        norl = sorted(p for p in vpages if not any(v.get("kind") == "reload" and v.get("page") == p for v in V.values()))
        norl, wv = reload_waive(app, norl)
        if wv: info["reload_views_waived"] = wv
        if norl: fails.append("读视图缺刷新视图(<页>@reload):%s%s" % (norl[:8], "(人工复核豁免只认 gate_approvals gate1b_waive.reload_views_missing.pages 且 decision 存在)" if not wv.get("ok") else ""))
    info["views"] = len(V)


def _vpage_norm(p):
    p = str(p or "").strip()
    return p[5:] if p.startswith("view:") else p


def reload_waive(app, norl):
    ent = ((GA.load(app).get("gate1b_waive") or {}).get("reload_views_missing")) or None
    if not ent: return norl, {}
    ok, dec = GA.decision_ok(ent)
    pages = {_vpage_norm(x) for x in (ent.get("pages") or []) if str(x or "").strip()}
    if not ok: return norl, {"ok": False, "decision": dec, "why": "decision 缺失或无效"}
    waived = sorted(p for p in norl if _vpage_norm(p) in pages)
    used = {_vpage_norm(p) for p in waived}
    return [p for p in norl if p not in waived], {"ok": True, "decision": dec, "waived": waived, "unused": sorted(pages - used)}


def check_factorized(app, dd, classes, kv, fz, fz_why, fails, info):
    import factorize as FZ
    mode, src = FZ.mode_src(app)
    au = FZ.auto_state(app)
    info["deps_mode"] = {"mode": mode, "src": src, "auto": {x: au.get(x) for x in ("mode", "would", "reason", "holdout_line", "ts")} if au else None}
    if au: print("  [签收方式] %s" % (au.get("progress_line") or au.get("reason")))
    if mode != "factorized":
        info["factorized"] = None; return
    if not fz:
        info["factorized"] = {"enabled": False, "reason": fz_why, "src": src}
        print("  [两段式签收] deps_mode=factorized(%s)未生效,已退回按类签:%s" % ({"explicit": "tier_config 显式", "auto": "自动试启"}.get(src, src), fz_why)); return
    V = _load(os.path.join(dd, "verdicts.json"), {}) or {}
    cv = V.get("candidates") or {}
    prior = {c: v for c, v in cv.items() if str(v.get("verdict") or "") in ("dep", "no_dep")}
    pred = [c for c, v in kv.items() if v.get("verdict") in ("predicted_dep", "predicted_no_dep") and c in classes]
    bad_basis, bad_rc = [], []
    key = None
    checked = set()
    for c in pred:
        basis = kv[c].get("basis") or {}
        if not basis: bad_basis.append((c, "无 basis")); continue
        for m, b in basis.items():
            if b.get("level") == "direct": continue
            if b.get("level") not in ("fact", "attr", "writer", "fact+side", "attr+side", "writer+side", "side", "side+side"):
                bad_basis.append((c, m, "回退层级 %s" % b.get("level"))); continue
            reps = b.get("reps") or []
            if not reps: bad_basis.append((c, m, "没有代表")); continue
            for r in reps:
                if r not in prior: bad_basis.append((c, m, "代表 %s 不是干净直接结论" % r)); continue
                if r in checked: continue
                checked.add(r)
                rr = _load(os.path.join(dd, "sign_log", r + ".json"))
                if rr is None: bad_rc.append((r, "缺回执")); continue
                key = key or _key()
                ok, why = RC.verify(rr, key, require=("components", "step_sig"))
                if not ok: bad_rc.append((r, why))
    st = fz.get("state") or {}
    aud = st.get("audits") or {}
    every = int(FZ.config(app).get("audit_every") or 10)
    need = -(-len(pred) // every) if pred else 0
    done_a = [a for a in aud.values() if a.get("status") in ("agree", "disagree", "fault")]
    pend_a = sorted(c for c, a in aud.items() if a.get("status") == "pending")
    exp = st.get("expanded") or {}
    stale = sorted({c for c in pred for m, b in (kv[c].get("basis") or {}).items() if b.get("level", "").startswith("fact") and b.get("cell") in exp})
    fb = set(fz.get("fallback_families") or [])
    in_fb = sorted({c for c in pred if ((fz.get("classes") or {}).get(c) or {}).get("state") != "predicted"} | {c for c in pred if (classes.get(c) or {}).get("family") in fb})
    info["factorized"] = {"enabled": True, "src": src, "reason": fz.get("reason"), "holdout": {x: (fz.get("holdout") or {}).get(x) for x in ("n_items", "k", "coverage", "accuracy")},
                          "predicted_classes": len(pred), "audits_needed": need, "audits_done": len(done_a), "audits_pending": len(pend_a),
                          "audits_disagree": sum(1 for a in done_a if a.get("status") == "disagree"), "expanded_cells": len(exp),
                          "fallback_families": sorted(fb), "attr_map_sha": fz.get("attr_map_sha")}
    if bad_basis: fails.append("两段式:%d 处预测依据不可追溯(没有代表 / 代表不是干净直接结论 / 回退超过 实体.属性):%s" % (len(bad_basis), bad_basis[:5]))
    if bad_rc: fails.append("两段式:%d 张代表回执无效:%s" % (len(bad_rc), bad_rc[:5]))
    if len(done_a) < need: fails.append("两段式:抽检记录不齐:预测类 %d 个,每 %d 个抽 1 → 要 %d 条,已签 %d 条(签收清单里的 audit 签完后重跑 montage-forge deps factorize)" % (len(pred), every, need, len(done_a)))
    if pend_a: fails.append("两段式:%d 条抽检还没签:%s" % (len(pend_a), pend_a[:6]))
    if in_fb: fails.append("两段式:%d 个类在 attr_view 里是按类签 / 等代表(含抽检 <90%% 退回的读者族 %s),verdicts.json 却记着预测(重跑 montage-forge deps factorize):%s" % (len(in_fb), sorted(fb), in_fb[:6]))
    if stale: fails.append("两段式:%d 个预测类的依据格已展开(代表 / 抽检不一致),预测过期(重跑 montage-forge deps factorize 后补签):%s" % (len(stale), stale[:6]))


def scope_drop(app, gcls):
    try:
        import scope_filter as SF
    except Exception:
        return {}, {}
    tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    scope = SF.load_scope(app); PR = SF.Presence(app, scope=scope) if scope.limited else None
    spec = SF.nonsubst_spec(tc)
    content = set(tc.get("content_input_ops") or CONTENT_OPS_DEFAULT)
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    roots = collections.defaultdict(set)
    for v in C.values():
        if v.get("conclusion") != "effect": continue
        for uk in v.get("units") or []:
            if U.cell_op(U.parse_key(uk)[1]) in content: continue
            roots[uk] |= {str(f).split("/")[0] for f in v.get("effect_fields") or []}
    oos, nosub = {}, {}
    for k, c in gcls.items():
        w = c.get("writer") or ""; rv = c.get("reader_view") or ""
        if PR is not None and w:
            ok, why, _ = PR.unit_scope(w)
            if not ok: oos[k] = "writer:" + why; continue
        if rv and not scope.page_in(str(rv)): oos[k] = "reader_view_out_of_scope:%s" % rv; continue
        if PR is not None and w and U.parse_key(w)[0] == "*" and rv:
            pg_, how = PR.pages_of(w)
            sp = U.slug(str(rv).split("@")[0])
            if pg_ and sp not in pg_: oos[k] = "writer_not_on_reader_page:%s(%s)" % (rv, how); continue
        if w in roots and SF.no_substantive(tc, roots[w], spec): nosub[k] = "writer_effect_only_shell:%s" % sorted(roots[w])
    return oos, nosub


def build_D(app, G, info):
    gcls = G.get("classes") or {}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    oos, nosub = scope_drop(app, gcls); acct_d = {}
    def gap(gid, typ, target, why):
        return {"id": gid, "type": typ, "status": "open", "source": "gate1b:D", "n_attempts": 0, "attempts": [], "tasks": [], "priority": 0,
                "opened": now, "closed": None, "dispatch": None, "cooldown": False, "why": why, "target": target, "log": []}
    gaps = {}; cats = collections.defaultdict(list); dims = collections.defaultdict(list)
    for k, c in sorted(gcls.items()):
        if c.get("depth") not in ("deep", "mid"): continue
        if k in oos or k in nosub: continue
        if c.get("account_state"): acct_d[k] = c["account_state"].get("why") if isinstance(c["account_state"], dict) else True; continue
        gid = "dep:" + k
        gaps[gid] = gap(gid, "dep", {"class_id": k, "writer": c["writer"], "reader_view": c["reader_view"], "reader": c.get("reader"),
                                     "proj_fields": c.get("proj_fields") or [], "distance": c.get("distance"), "depth": c["depth"],
                                     "category": c.get("category"), "pattern": c.get("pattern"), "dims": c.get("dims") or [],
                                     "rep_edge": c.get("rep_edge"), "members": c.get("members") or [], "receipt": c.get("receipt"),
                                     "setup": c.get("setup") or [], "predicted": bool(c.get("predicted"))},
                        "深 / 中依赖等价类须被展示题演示:先写(命中 writer)后读(reader_view 上对 proj_fields 实质断言)"
                        + (";本类结论来自两段式预测(predicted_dep),展示层真机签收签不出就退回" if c.get("predicted") else ""))
        if c.get("category") is not None: cats[c["category"]].append(k)
        for d in c.get("dims") or []: dims[d].append(k)
    for cat, ks in sorted(cats.items(), key=lambda kv: str(kv[0])):
        gid = "dep_cat:%s" % cat
        gaps[gid] = gap(gid, "dep_cat", {"category": cat, "classes": ks}, "依赖图中存在的类别至少一题(图覆盖检查)")
    for d, ks in sorted(dims.items()):
        gid = "dep_dim:%s" % d
        gaps[gid] = gap(gid, "dep_dim", {"dim": d, "classes": ks}, "依赖图中存在的维度至少一题(图覆盖检查)")
    n_dep = sum(1 for g in gaps.values() if g["type"] == "dep")
    D = {"version": 1, "kind": "D", "app": os.path.abspath(app), "created": now, "writer": "deps_gate1b.py", "units_version": U.VERSION,
         "skill_commit": _commit(), "tier3_na": n_dep == 0,
         "stats": {"n": len(gaps), "by_type": dict(collections.Counter(g["type"] for g in gaps.values())),
                   "predicted_dep_gaps": sum(1 for g in gaps.values() if g["type"] == "dep" and (g.get("target") or {}).get("predicted")),
                   "shallow_classes": sum(1 for c in gcls.values() if c.get("depth") == "shallow"),
                   "out_of_scope": {k: v for k, v in sorted(oos.items()) if (gcls.get(k) or {}).get("depth") in ("deep", "mid")},
                   "no_substantive": {k: v for k, v in sorted(nosub.items()) if (gcls.get(k) or {}).get("depth") in ("deep", "mid")},
                   "account_state": acct_d},
         "gaps": gaps if n_dep else {}}
    with open(os.path.join(app, "deps", "gaps_D.json"), "w", encoding="utf-8") as f: json.dump(D, f, ensure_ascii=False, indent=1)
    info.update(n_D=len(D["gaps"]), tier3_na=D["tier3_na"], categories=sorted(map(str, cats)), dims=sorted(dims),
                D_out_of_scope=len(D["stats"]["out_of_scope"]), D_no_substantive=len(D["stats"]["no_substantive"]))
    return D


def main(argv=None):
    ap = argparse.ArgumentParser(description="门1b 依赖门")
    ap.add_argument("--app", default="."); ap.add_argument("--form", default=None)
    ap.add_argument("--skip-gate1", action="store_true", help="不校验 gate_pass_1(离线测试;此模式不写通行证)")
    a = ap.parse_args(argv); app = a.app
    fails, info = [], {"version": VERSION}
    if not a.skip_gate1:
        ok, msg = gate_pass.verify(1, app)
        if not ok: fails.append("门1 未过或输入已改:%s" % msg)
    G, classes, kv = check(app, a.form, fails, info)
    if not fails: build_D(app, G, info)
    print("=" * 60); print(json.dumps(info, ensure_ascii=False, indent=1)[:3000]); print("=" * 60)
    if fails:
        print("deps_gate1b: FAIL (%d)" % len(fails)); [print("  -", f) for f in fails[:200]]
        with open(gate_pass.pass_path(app, "1b"), "w", encoding="utf-8") as f:
            json.dump({"stage": "1b", "result": "FAIL", "ts": 0, "writer": "deps_gate1b.py", "fails": fails[:200]}, f, ensure_ascii=False, indent=1)
        return 2
    if info.get("timeout"): print(" [超时] 依赖发现 %.1f h > 2 h:交人工复核决定(豁免或延长)" % info["hours"])
    if a.skip_gate1:
        print("deps_gate1b: PASS(离线模式 --skip-gate1,不写通行证)"); return 0
    print("deps_gate1b: PASS"); gate_pass.write_pass("1b", app, "PASS", info); return 0


if __name__ == "__main__":
    sys.exit(main())
