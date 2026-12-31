#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, json, os, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_pass
import heldout_common as HC
import tier_config_check as TCC

def run_heldout_gate(app, tasks, tc, std):
    import heldout_gate as HG
    if hasattr(HC, "set_rules"):
        HC.set_rules(tc)
    fg, led = HG.heldout_gate(app, tasks, tc, std)
    print("  heldout_gate: %s(账本 %s)" % (HG.J(HG.ledger_line(led)), HG.cfg(tc, "heldout_ledger")))
    return fg


def _twin_mv(app, given):
    tcp = os.path.join(app, "tier_config.json")
    try:
        tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    except Exception:
        return given
    if not (isinstance(tc, dict) and tc.get("heldout_enabled", True) is not False):
        return given
    v = tc.get("heldout_min_valid")
    return int(v) if v is not None else 1

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--min-steps", type=int, default=10)
    ap.add_argument("--min-valid", type=int, default=3); ap.add_argument("--clone-jaccard", type=float, default=0.6)
    ap.add_argument("--tier3-min-steps", type=int, default=3, help="tier3 步数下限(默认 3,建议 10)"); ap.add_argument("--tier3-min-valid", type=int, default=1, help="tier3 有效 test 下限(默认 1,建议 2)")
    ap.add_argument("--require-gate", action="store_true", help="每条 test gate 非空(传给 redteam)"); ap.add_argument("--twin-min-valid", type=int, default=None, help="孪生有效 test 下限(传给 redteam;默认 = --min-valid)")
    ap.add_argument("--step-sig-clone", action="store_true", help="主干两两 mask 数据槽后 op 序列相同 / objective 去参数相同 → 克隆 FAIL")
    ap.add_argument("--tier3-dep-coverage", default=None, help="dep_denominator.json —— 签收三元组每个 ≥1 条 tier3(dep_triples);A 门签收率/B 门覆盖率"); ap.add_argument("--tier3-sign-rate", type=float, default=0.5); ap.add_argument("--tier3-coverage", type=float, default=0.9); ap.add_argument("--tier3-type-coverage", default=None, help="dep_types.json —— 每个依赖类型 ≥1 条 tier3(允许 logs/tier3_type_gap.json 里写了理由的类型为 0)")
    ap.add_argument("--heldout", dest="heldout", action="store_true", help="启用 held-out 全量封版门(tier_config.heldout_enabled=true 时自动开启)")
    ap.add_argument("--skip-selfcheck", action="store_true", help="跳过判卷自洽门(仅离线调试用)")
    ap.add_argument("--depth-gate", default=None, help="stats.json —— 深度门(producer_ratio≥0.6, chain_depth4_ratio≥0.5, isolated/edges≤0.1;默认关)")
    a = ap.parse_args(); app = a.app
    gate_pass.require(1, app)
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, __import__("forge_paths").find("redteam.py"), "--app", app, "--min-valid", str(a.min_valid), "--tier3-min-valid", str(a.tier3_min_valid), "--write-back"] + (["--require-gate"] if a.require_gate else []) + (["--twin-min-valid", str(_twin_mv(app, a.twin_min_valid))] if _twin_mv(app, a.twin_min_valid) is not None else []))
    if r.returncode != 0: print("check_done_deps: FAIL — 门F 红队未过"); gate_pass.write_pass(2, app, "FAIL"); sys.exit(2)
    dep_inv_p = os.path.join(app, "exploration/dependency_inventory.jsonl")
    deps = [json.loads(l) for l in open(dep_inv_p, encoding="utf-8") if l.strip()] if os.path.exists(dep_inv_p) else []
    tasks = json.load(open(os.path.join(app, "tasks/ledger.json"), encoding="utf-8"))
    tcp = os.path.join(app, "tier_config.json"); tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    if tc.get("heldout_enabled", True) is not False: a.heldout = True
    fails = []
    if a.heldout or a.tier3_dep_coverage: fails += ["tier_config: " + g for g in TCC.gaps(app, tc)]
    if a.heldout:
        try:
            import rules as RL
            rl_fails = RL.gate2_issues(app, tc)
        except Exception as e:
            rl_fails = ["rules: 内部错误 %s: %s" % (type(e).__name__, e)]
        fails += rl_fails
    nav_policy = tc.get("nav_policy", "none"); nav_roles = set(tc.get("nav_roles") or ["nav", "footer", "link", "lang", "navbtn"])
    if nav_policy == "none":
        deps = [d for d in deps if d.get("template") or (d.get("control") or "").split("|")[0] not in nav_roles]
        for t in tasks:
            if t.get("nav_task"): fails.append("%s: 导航任务(nav_policy=none 不造导航任务/导航视频)" % t["id"])
            n_ra = sum(1 for tt in t.get("tests") or [] if tt.get("src") == "reach_anchor")
            if n_ra: fails.append("%s: %d 条到达锚 test(nav_policy=none 时不生成 reach_anchor)" % (t["id"], n_ra))
    cap = int(tc.get("max_tests_per_task", 10))
    for t in tasks:
        n_sc = sum(1 for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup"))
        if cap and n_sc > cap: fails.append("%s: 计分 test %d > 上限 %d(请精简/合并多余检查点)" % (t["id"], n_sc, cap))
    for t in tasks:
        if t.get("audit_fail"): fails.append("%s: 结构审计/配额不过 %s" % (t["id"], t["audit_fail"][:2]))
    if not a.skip_selfcheck:
        rs = subprocess.run([sys.executable, __import__("forge_paths").find("judge_selfcheck.py"), "--app", app], capture_output=True, text=True)
        print((rs.stdout or "").splitlines()[0] if rs.stdout else "judge_selfcheck: (no output)")
        if rs.returncode != 0: fails.append("判卷自洽门: %s(见 logs/judge_selfcheck.json;judge_selfcheck --apply 删掉后重跑 redteam)" % ((rs.stdout or "").splitlines()[0][:200] if rs.stdout else rs.stderr[-200:]))
    dep_ids = {d["id"] for d in deps}
    std = [t for t in tasks if not t.get("twin_of")]; main_std = [t for t in std if t.get("tier") != "cross_feature" and not t.get("nav_task")]
    nav_std = [t for t in std if t.get("nav_task")]
    cover = {d: [] for d in dep_ids}
    for t in std:
        t3 = t.get("tier") == "cross_feature"; ms = a.tier3_min_steps if t3 else a.min_steps; mv = a.tier3_min_valid if t3 else a.min_valid
        if len(t.get("clean_steps", [])) < ms: fails.append("%s: 步数 <%d" % (t.get("id"), ms))
        if not t.get("objective"): fails.append("%s: 无 objective" % t.get("id"))
        eds = set(t.get("dep_edges") or [])
        if dep_ids:
            if not eds and not (t3 and t.get("dep_triples")): fails.append("%s: 无 dep_edges(任务必须声明它覆盖哪条依赖边)" % t.get("id"))
            if nav_policy == "none": eds = {e for e in eds if e in dep_ids}
            for e in eds:
                if e not in dep_ids: fails.append("%s: dep_edge %s 不在 dependency_inventory" % (t.get("id"), e))
                else: cover[e].append(t.get("id"))
        if (t.get("rt_summary") or {}).get("valid", 0) < mv and not t.get("nonscoring"): fails.append("%s: 红队有效断言不足(<%d)" % (t.get("id"), mv))
    for i in range(len(main_std)):
        for j in range(i + 1, len(main_std)):
            A, B = set(main_std[i].get("dep_edges") or []), set(main_std[j].get("dep_edges") or [])
            if A and B and len(A & B) / len(A | B) > a.clone_jaccard: fails.append("克隆: %s ~ %s 依赖边 Jaccard>%.1f" % (main_std[i]["id"], main_std[j]["id"], a.clone_jaccard))
    if a.step_sig_clone:
        import re as _re
        def _mask(t): return json.dumps([(s.get("op"), sorted((s.get("args") or {}).keys())) for s in t.get("clean_steps") or []])
        def _lits(t):
            out = set()
            def walk(o):
                if isinstance(o, str) and len(o) >= 2: out.add(o)
                elif isinstance(o, list): [walk(x) for x in o]
                elif isinstance(o, dict): [walk(v) for v in o.values()]
            for s_ in t.get("clean_steps") or []: walk(s_.get("args") or {})
            for tt in t.get("tests") or []:
                for x in (tt.get("gate") or []) + (tt.get("logic") or []):
                    if "value" in x: walk(x["value"])
            return out
        def _obj(t):
            o = t.get("objective") or ""
            for v in sorted(_lits(t), key=len, reverse=True):
                if len(_re.sub(r"\{\w+\}", "", v).strip()) >= 2: o = _re.sub(_re.escape(v), "<v>", o, flags=_re.I)
            o = _re.sub(r"\{\w+\}", "<v>", o); o = _re.sub(r"(<v>)+", "<v>", o); return _re.sub(r"\s+", "", o.lower())
        def _t3sig(t): return "|" + ",".join(sorted(t.get("dep_triples") or [])) if t.get("dep_triples") else ""
        for key, fn in (("op 序列", lambda t: _mask(t) + _t3sig(t)), ("objective", lambda t: _obj(t) + _t3sig(t))):
            by = {}
            for t in std:
                if t.get("nav_task"): continue
                by.setdefault(fn(t), []).append(t["id"])
            for k, ids in by.items():
                if len(ids) > 1: fails.append("克隆(%s 签名相同): %s" % (key, ids))
    if a.tier3_type_coverage:
        tp = os.path.join(app, a.tier3_type_coverage)
        if os.path.exists(tp):
            types = json.load(open(tp, encoding="utf-8")); have = {t.get("dep_type") for t in std if t.get("tier") == "cross_feature"}
            gap_p = os.path.join(app, "logs", "tier3_type_gap.json"); gap = json.load(open(gap_p, encoding="utf-8")) if os.path.exists(gap_p) else {}
            gap = set(gap.keys()) if isinstance(gap, dict) else set(gap)
            drop_p = os.path.join(app, "logs", "tier3_validate_dropped.json"); dropped_types = set()
            if os.path.exists(drop_p):
                try:
                    cand = {t["id"]: t for t in json.load(open(os.path.join(app, "tasks", "tier3_candidates.json"), encoding="utf-8"))} if os.path.exists(os.path.join(app, "tasks", "tier3_candidates.json")) else {}
                    for x in json.load(open(drop_p, encoding="utf-8")): dropped_types.add((cand.get(x["id"]) or {}).get("dep_type"))
                except Exception: pass
            for k in types:
                if k not in have and k not in gap and k not in dropped_types: fails.append("tier3 覆盖门: 依赖类型 %s 无 tier3 且 logs/tier3_type_gap.json / tier3_validate_dropped.json 无理由" % k)
    if a.tier3_dep_coverage:
        dp = os.path.join(app, a.tier3_dep_coverage)
        if not os.path.exists(dp): fails.append("tier3 依赖门: %s 不存在(先运行 montage-forge deps candidates → montage-forge deps sign → montage-forge deps graph)" % a.tier3_dep_coverage)
        else:
            dd = json.load(open(dp, encoding="utf-8"))
            signed = {c["dep_id"] for c in dd.get("signed") or [] if HC.dep_depth(c, tc) == "deep"}
            n_shallow = sum(1 for c in dd.get("signed") or [] if HC.dep_depth(c, tc) != "deep")
            if dd.get("probe_error", 0): fails.append("tier3 依赖门: probe_error=%d(候选未全部实测/通道错误),不算结论" % dd["probe_error"])
            bd = (dd.get("by_depth") or {}).get("deep")
            n_deep_cand = bd["candidates"] if bd else len(signed) + sum(1 for c in dd.get("rejected") or [] if isinstance(c, dict) and HC.dep_depth(c, tc) == "deep")
            rate = dd.get("gate_A_sign_rate_deep") if bd else None
            wv = os.path.join(app, "logs", "tier3_deep_waiver.json")
            if not n_deep_cand and not signed and not os.path.exists(wv):
                fails.append("tier3 依赖门: 没有深依赖候选(只有页内设置 %d 条);先运行 montage-forge deps candidates / montage-forge deps sign 补跨页与刷新候选,确属无跨页/持久状态写 logs/tier3_deep_waiver.json" % n_shallow)
            if rate is not None and rate < a.tier3_sign_rate: fails.append("tier3 A 门: 签收率 %.2f < %.2f — 候选提取规则/reader_ops 有误,回头修(不放宽)" % (rate, a.tier3_sign_rate))
            covered = {d for t in std if t.get("tier") == "cross_feature" for d in (t.get("dep_triples") or [])}
            cov_p = os.path.join(app, "tasks", "tier3_coverage.json"); unc_reason = {}
            if os.path.exists(cov_p):
                try: unc_reason = json.load(open(cov_p, encoding="utf-8")).get("uncovered") or {}
                except Exception: pass
            drop_p = os.path.join(app, "logs", "tier3_validate_dropped.json"); dropped = set()
            if os.path.exists(drop_p):
                try:
                    for x in json.load(open(drop_p, encoding="utf-8")): dropped |= set(x.get("dep_triples") or x.get("chain") or [])
                except Exception: pass
            WL = {"bind_fail", "danger", "unreachable_in_chain", "max_steps", "no_projection_diff", "validate_dropped"}
            miss = [d for d in signed if d not in covered and (unc_reason.get(d) or ("validate_dropped" if d in dropped else None)) not in WL]
            cov = len(signed & covered) / len(signed) if signed else 1.0
            if miss: fails.append("tier3 B 门: %d 个签收三元组无 tier3 覆盖且无白名单理由: %s" % (len(miss), miss[:8]))
            if signed and cov < a.tier3_coverage: fails.append("tier3 B 门: 覆盖率 %.2f < %.2f" % (cov, a.tier3_coverage))
            print("tier3 依赖门(只计深依赖): signed_deep=%d covered=%d (B=%.2f) sign_rate_deep(A)=%s shallow=%d(只作素材) probe_error=%d" % (len(signed), len(signed & covered), cov, rate, n_shallow, dd.get("probe_error", 0)))
    if a.depth_gate and not a.tier3_dep_coverage:
        sp = os.path.join(app, a.depth_gate)
        if os.path.exists(sp):
            st_ = json.load(open(sp, encoding="utf-8")); n = max(1, st_.get("edges", 1))
            if st_.get("producer_ratio", 0) < 0.6: fails.append("深度门: producer_ratio %.2f < 0.6 — 快照派生字段太浅,先回探索补字段" % st_.get("producer_ratio", 0))
            if st_.get("chain_depth4_ratio", 0) < 0.5: fails.append("深度门: chain_depth4_ratio %.2f < 0.5" % st_.get("chain_depth4_ratio", 0))
            if st_.get("isolated", 0) / n > 0.10: fails.append("深度门: 孤立点 %d/%d > 10%%" % (st_.get("isolated", 0), n))
    uncovered = [d for d, ts in cover.items() if not ts]
    if uncovered: fails.append("未覆盖依赖边: %s" % sorted(uncovered))
    if a.heldout:
        fails += run_heldout_gate(app, tasks, tc, std)
        twins = [t for t in tasks if t.get("twin_of") and t.get("src") == "heldout" and not t.get("inj_of")]
        twins_all = [t for t in tasks if t.get("twin_of")]
        if any(t["twin_of"] not in {x["id"] for x in std} for t in twins_all): fails.append("held-out twin_of 指向不存在的标准任务")
        print("=" * 60); print("  standard=%d (tier3=%d nav=%d) heldout=%d deps=%d covered=%d nav_policy=%s" % (len(std), sum(1 for t in std if t.get("tier") == "cross_feature"), len(nav_std), len(twins), len(dep_ids), len(dep_ids) - len([d for d, ts in cover.items() if not ts]), nav_policy)); print("=" * 60)
        if fails: print("check_done_deps: FAIL (%d)" % len(fails)); [print("  -", f) for f in fails[:200]]; gate_pass.write_pass(2, app, "FAIL"); sys.exit(2)
        print("check_done_deps: PASS"); gate_pass.write_pass(2, app, "PASS", {"standard": len(std), "tier3": sum(1 for t in std if t.get("tier") == "cross_feature"), "heldout": len(twins), "nav_policy": nav_policy}); _seal(app); return
    twins = [t for t in tasks if t.get("twin_of")]; want = max(6, -(-len(main_std) * 20 // 100))
    if len(twins) < want: fails.append("孪生 %d < 标准×20%%=%d" % (len(twins), want))
    if any(t["twin_of"] not in {x["id"] for x in std} for t in twins): fails.append("孪生 twin_of 指向不存在的标准任务")
    print("=" * 60); print("  standard=%d (tier3=%d) twins=%d deps=%d covered=%d" % (len(std), len(std) - len(main_std), len(twins), len(dep_ids), len(dep_ids) - len(uncovered))); print("=" * 60)
    if fails: print("check_done_deps: FAIL (%d)" % len(fails)); [print("  -", f) for f in fails[:200]]; gate_pass.write_pass(2, app, "FAIL"); sys.exit(2)
    print("check_done_deps: PASS"); gate_pass.write_pass(2, app, "PASS", {"standard": len(std), "tier3": len(std) - len(main_std), "twins": len(twins)})

def _seal(app):
    try:
        import rules as RL
        rc, msg = RL.seal(app, issues=[]); print(msg)
    except Exception as e: print("rules seal: 内部错误 %s: %s(手动跑 rules.py --app . seal)" % (type(e).__name__, e))

if __name__ == "__main__": main()
