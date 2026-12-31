#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, contextlib, io, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_heldout as GH
import heldout_common as HC

WEAK = {"flip", "ne", "not_null", "ge", "le", "gt", "lt", "exists"}; FULL = {"eq", "set_eq", "in", "is_null"}
SRC_DEFAULT = ("heldout",)
OUT_DEFAULT = os.path.join("logs", "heldout_check.json")
def opk(x): return x.get("op") if x.get("kind") == "value" else x.get("kind")

def signature(t, tc, cat, with_values=False):
    pages = t.get("step_pages") or []; sig = []
    nav = set(tc.get("nav_ops") or []) | {tc.get("home_op") or "home"}
    for i, st in enumerate(t.get("clean_steps") or []):
        if st.get("op") in nav: continue
        pg = pages[i] if i < len(pages) else None
        args = {}
        for k, v in sorted((st.get("args") or {}).items()):
            kind = (((cat["pages"].get(pg) or {}).get("ops") or {}).get(st.get("op")) or {}).get("args", {}).get(k, {}).get("kind") if pg else None
            args[k] = v if (with_values or kind == "enum" or (kind is None and not isinstance(v, str))) else "<v>"
        item = (pg, st.get("op"), GH.J(args))
        if not sig or sig[-1] != item: sig.append(item)
    return GH.J(sig)

def page_of_main(t, P, page_field):
    S = GH.probe_states(P, t["id"]); steps = t.get("clean_steps") or []
    return [(S[i + 1].get(page_field) if i + 1 < len(S) else None) or "_app" for i in range(len(steps))] if S and any(page_field in s for s in S) else ["_app"] * len(steps)

def check_function(t, cat, tc, rules, lops):
    errs = []; pages = t.get("step_pages") or []
    nav = set(tc.get("nav_ops") or []) | {tc.get("home_op") or "home"}
    for i, st in enumerate(t.get("clean_steps") or []):
        op = st.get("op")
        if op in nav or (HC.reload_op_name(tc) and op == HC.reload_op_name(tc)): continue
        pg = pages[i] if i < len(pages) else "_app"; p = cat["pages"].get(pg)
        if not p: errs.append("step%d: 页面 %s 不在视频里" % (i, pg)); continue
        o = p["ops"].get(op)
        if not o: errs.append("step%d: %s 在页面 %s 上没被演示过" % (i, op, pg)); continue
        pos = HC.positional_args(tc)
        for k, v in (st.get("args") or {}).items():
            if k in pos: continue
            ak = o["args"].get(k)
            if ak is None: errs.append("step%d: %s 的参数 %s 没被演示过" % (i, op, k)); continue
            if ak["kind"] == "enum":
                dom = ak["domain"]
                if op == "select" and k == "value": dom = (o["args"].get("value@" + str(HC.ctl_id(st.get("args") or {}, tc))) or {}).get("domain") or dom   
                if op == "select" and k == "id" and v not in ak["seen"]: errs.append("step%d: 下拉 %s 没被演示过" % (i, v))
                elif dom and v not in dom and str(v) not in map(str, dom): errs.append("step%d: %s.%s=%r 不是合法取值" % (i, op, k, v))
        ev = GH.enum_violation(st, p)
        if ev: errs.append("step%d: 取值 %s 的效果视频里没演示过(选项/模式/控件只能用演示过的)" % (i, ev))
        for tok in GH.tokens_of(st, rules):
            if tok not in cat["tokens"]: errs.append("step%d: 语法/算子/快捷键 %r 没被演示过" % (i, tok))
        lc = GH.lifecycle_of(st, lops)
        if lc and lc not in cat["lifecycle"]: errs.append("step%d: 生命周期动作 %s 没被演示过" % (i, lc))
    return errs

def shown_setting_sets(L, P, page_field, setting_ops, nav):
    out = collections.defaultdict(list)
    for t in GH.main_tasks(L):
        pages = page_of_main(t, P, page_field); act = {}; cur = None
        for i, st in enumerate(t.get("clean_steps") or []):
            pg = pages[i] if i < len(pages) else "_app"
            if pg != cur: act = {}; cur = pg
            if st.get("op") in nav: continue
            if st.get("op") in setting_ops:
                a_ = st.get("args") or {}; ck = GH.ctl_of(st); act[ck] = GH.J({k: v for k, v in a_.items() if k not in ("text", "items", "query", "q")})
                out[pg].append(frozenset(act.items()))
    return out

def a_not_novel(t, sets, setting_ops):
    pages = t.get("step_pages") or []; steps = t.get("clean_steps") or []
    for s in t.get("logic_spec") or []:
        if s.get("point") != "A": continue
        idx = [i for i in s.get("steps") or [] if 0 <= i < len(steps)]
        if not idx: continue
        pg = pages[idx[0]] if idx[0] < len(pages) else "_app"
        combo = frozenset((GH.ctl_of(steps[i]), GH.J({k: v for k, v in (steps[i].get("args") or {}).items() if k not in ("text", "items", "query", "q")})) for i in idx)
        if any(combo <= x for x in sets.get(pg, [])): return True
    return False

def check_labels(t, tc, lops, setting_ops, relaxed_f=True):
    errs = []; lp = t.get("logic_points") or []; steps = t.get("clean_steps") or []; n = len(steps)
    if not lp or any(x not in "ABCDEF" for x in lp): errs.append("logic_points 为空或非法: %s" % lp)
    specs = t.get("logic_spec") or []
    have = {s.get("point") for s in specs}
    for p in lp:
        if p not in have: errs.append("逻辑点 %s 没有 logic_spec" % p)
    for s in specs:
        pt = s.get("point"); idx = list(s.get("steps") or []) + [i for b in (s.get("blocks") or []) for i in b] + [s[k] for k in ("step", "target") if isinstance(s.get(k), int)] + list(s.get("drop") or [])
        if any(i is None or not (0 <= int(i) < n) for i in idx) or not idx: errs.append("%s: 下标非法 %s" % (pt, idx)); continue
        if pt == "A" and (len(s.get("steps") or []) < 2 or any(steps[i]["op"] not in setting_ops for i in s["steps"])): errs.append("A: 需要 ≥2 个设置步(%s)" % sorted(setting_ops)[:6])
        if pt == "B":
            b = s.get("blocks") or []
            if len(b) != 2 or not (b[0][0] <= b[0][1] < b[1][0] <= b[1][1]): errs.append("B: blocks 必须是两段不重叠且有序 %s" % b)
        if pt == "C" and len(s.get("steps") or []) < 2: errs.append("C: 需要 ≥2 步")
        if pt == "E" and not GH.lifecycle_of(steps[s["step"]], lops): errs.append("E: step 不是生命周期动作")
        if pt == "D" and not isinstance(s.get("target"), int): errs.append("D: 需要 target(作用在语境上的那一步)")
        if pt == "F" and not (s.get("alt") or s.get("drop")): errs.append("F: 需要 alt 或 drop")
        if pt == "F" and not relaxed_f and t.get("heldout_scope") != "T" and not any("$CLIP" in GH.J(x.get("args")) or x.get("op") in set(tc.get("paste_ops") or ["paste", "paste_text"]) for x in steps[(s.get("step") or 0) + 1:]): errs.append("F: 下游没有经剪贴板取上游结果")
    return errs

def check_asserts(t, ctx=None):
    import oracle_contract as OC
    errs = []; n_all = n_weak = 0
    sg = any(sp.get("signed") for sp in t.get("logic_spec") or []) if t.get("logic_spec") else None
    for tt in t.get("tests") or []:
        if tt.get("rt") in ("setup", "void"): continue
        lg = [x for x in (tt.get("logic") or []) if not OC.is_pin(x)]
        st = [OC.assert_strength(x, tt, sg) for x in lg]
        try:
            import aux_mislabel as _AM
            st = ["strong" if (s_ == "weak" and _AM.empty_eq_ok(x, t, ctx) is True) else s_ for s_, x in zip(st, lg)]
        except Exception: pass
        n_all += sum(1 for x in st if x != "uncounted"); n_weak += sum(1 for x in st if x == "weak")
        if not any(x == "strong" for x in st): errs.append("%s: 没有强断言(全值相等 / 结构相等，in 不含空值、期望非空)" % tt["id"])
        for x in lg:
            for m in OC.assert_lint(x): errs.append("%s: lint %s(%s %s)" % (tt["id"], m, x.get("path"), x.get("op")))
        if any(x.get("op") == "unchanged" for x in lg) and "strong" not in st: errs.append("%s: unchanged 是弱断言，同 test 必须另有强断言" % tt["id"])
    return errs, n_all, n_weak

def exact_sig(t, tc):
    pages = t.get("step_pages") or []; nav = HC.nav_set(tc)
    return GH.J([(pages[i] if i < len(pages) else None, st.get("op"), st.get("args") or {}) for i, st in enumerate(t.get("clean_steps") or []) if st.get("op") not in nav])

def check_complexity(t, cat, tc):
    import heldout_gate as HG
    errs = []; steps = t.get("clean_steps") or []; pages = t.get("step_pages") or []
    mp = int(HG.cfg(tc, "heldout_min_points"))
    if HC.n_signed(t) < mp: errs.append("签收点 %d < %d(probe_logic 之后只数真机成立的)" % (HC.n_signed(t), mp))
    if t.get("chain") is True and t.get("chain_verified") is False: errs.append("组合链未通过逐段签收却仍标 chain")
    tests = [tt for tt in t.get("tests") or [] if tt.get("rt") not in ("setup", "void")]
    nav = HC.nav_set(tc); segs = []; cur = None
    for i, st in enumerate(steps):
        if st.get("op") in nav: continue
        pg = pages[i] if i < len(pages) else None
        if pg != cur: segs.append([i, i]); cur = pg
        else: segs[-1][1] = i
    ats = [int(x["at"]) for tt in tests for x in tt.get("logic") or [] if isinstance(x.get("at"), int)]
    for a0, a1 in segs if len(segs) > 1 else []:
        if not any(a0 + 1 <= at <= a1 + 1 for at in ats): errs.append("第 %d–%d 步这一段没有检查点" % (a0, a1))
    if t.get("heldout_scope") == "T" and not t.get("heldout_dep_ids"): errs.append("T 范围任务没有 heldout_dep_ids(T 只认深依赖，由 gen_heldout tstate 出)")
    return errs

def check_branch(t, cat):
    try: RL = GH._rules()
    except Exception as e: return ["rules 不可用: %s" % e]
    tc = GH._RULES.get("tc") or {}; errs = []; pages = t.get("step_pages") or []
    for i, st in enumerate(t.get("clean_steps") or []):
        pg = pages[i] if i < len(pages) else "_app"; p = (cat.get("pages") or {}).get(pg) or {}
        if "quirks_shown" not in p: continue
        for v in GH._str_vals(st.get("args") or {}):
            q = RL.quirk_features(v, tc) - set(p["quirks_shown"])
            if q: errs.append("step%d: 输入含本页视频没演示过的怪癖类 %s(页 %s 演示过 %s)" % (i, sorted(q), pg, p["quirks_shown"]))
    return errs

def check_clip_literal(t, P):
    errs = []
    if any("$CLIP" in GH.J(x.get("value")) for tt in t.get("tests") or [] for k in ("gate", "logic") for x in tt.get(k) or []): errs.append("期望值含字面 $CLIP")
    try: import readkit as MR; fl = MR.find_literal_clip
    except Exception as e: return errs + ["readkit.find_literal_clip 不可用(%s),无法扫字面 $CLIP" % str(e)[:60]]
    st = [s_ for r in GH.probe_runs(P, t["id"]) for s_ in r]
    hits = fl(st) if st else []
    if hits: errs.append("真机 states 含字面 $CLIP %d 处(如 %s)—— 先修 Mechanic 的 $CLIP 替换再重 probe" % (len(hits), list(hits)[:2]))
    return errs

def check_chain_echo(t, tc):
    if not t.get("chain"): return []
    segs = HC.segments(t, tc); steps = t.get("clean_steps") or []; errs = []
    for a0, a1, pg in segs:
        lits = set()
        for st in steps[a0:a1 + 1]:
            for v in GH._str_vals(st.get("args") or {}): lits.add(v.strip())
        vals = [x.get("value") for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup") for x in tt.get("logic") or []
                if x.get("kind") == "value" and x.get("op") in FULL and isinstance(x.get("at"), int) and a0 + 1 <= x["at"] <= a1 + 1]
        if not vals: continue
        def echo(v): return (isinstance(v, str) and v.strip() in lits) or (isinstance(v, list) and v and all(str(y).strip() in lits for y in v)) or v in (None, "", [], {}, "$GT")
        if all(echo(v) for v in vals): errs.append("第 %d–%d 步这一段(%s)的检查点全是回显输入" % (a0, a1, pg))
    return errs

def state_diffs(t, P, k=6):
    S = GH.probe_states(P, t["id"]); out = []
    if not S: return out
    ats = sorted({int(x["at"]) for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup") for x in tt.get("logic") or [] if isinstance(x.get("at"), int)})
    prev = 0
    for at in ats:
        if at >= len(S): continue
        a_, b_ = S[prev], S[at]
        ch = [f for f in b_ if not f.startswith("_") and GH.J(a_.get(f)) != GH.J(b_.get(f))][:k]
        out.append("after step %d: " % (at - 1) + "; ".join("%s: %s -> %s" % (f, GH.J(a_.get(f))[:60], GH.J(b_.get(f))[:80]) for f in ch))
        prev = at
    return out

def llm_review_with_ctx(items, model, ctx):
    life = "; ".join("%s = %s" % (k, v) for k, v in (ctx.get("lifecycle_semantics") or {}).items()) or "(not specified)"
    prompt = ("You review held-out test tasks for an app. APP BACKGROUND:\n%s\nSeed data in the app: %s\nLifecycle actions in this app: %s\n"
              "Tasks with scope T test that a state the user set survives leaving the view (another page, reload / reopen): a user leaving mid-task and coming back to continue is a REAL scenario; "
              "do not lower realism just because the task contains a reload or a page change — judge only whether the task itself is natural.\n"
              "For each task give:\n"
              "  realism 1-5: would a real user plausibly do this, with natural steps and realistic inputs? (1 = contrived puzzle / test-style actions; 5 = clearly a real everyday task)\n"
              "  consistent true|false: do the listed steps actually accomplish the stated goal (settings, objects and order match the goal)?\n"
              "  unneeded_steps: 0-based indices of steps that do not serve the goal (padding, a setting with no effect on what the user wants, an action repeated for no reason); ignore navigation steps; [] if every step is needed.\n"
              "  objective_match true|false|null: when RECORDED EFFECTS are given, does the goal describe the effects that were actually recorded on the real app? (null when no effects are given)\n"
              "  reason: <= 20 words.\nOutput JSON only: {\"reviews\":{<id>:{\"realism\":int,\"consistent\":bool,\"unneeded_steps\":[int],\"objective_match\":bool|null,\"reason\":str}}}\n\n") % (
              ctx.get("background") or "(none)", ctx.get("seed") or "(not specified)", life)
    prompt += "\n\n".join("ID %s\nSCOPE: %s%s\nGOAL: %s\nWHY LOGIC: %s\nSTEPS:\n%s%s" % (
        i, sc, (" (depends on: %s)" % dep) if dep else "", g, w, "\n".join("  %d. %s %s" % (k, s_[0], GH.J(s_[1])) for k, s_ in enumerate(steps)),
        ("\nRECORDED EFFECTS:\n  " + "\n  ".join(eff)) if eff else "") for i, sc, dep, g, w, steps, eff in items)
    j = GH.llm(prompt, model) or {}
    return j.get("reviews") or {}

def llm_review(items, model):
    prompt = ("You review held-out test tasks for an app. For each task give:\n"
              "  realism 1-5: would a real user plausibly do this, with natural steps and realistic inputs? (1 = contrived puzzle / test-style actions; 5 = clearly a real everyday task)\n"
              "  consistent true|false: do the listed steps actually accomplish the stated goal (settings, objects and order match the goal)?\n"
              "  unneeded_steps: 0-based indices of steps that do not serve the goal (padding, a setting that has no effect on what the user wants, an action repeated for no reason); "
              "ignore navigation steps; [] if every step is needed.\n"
              "  reason: <= 20 words.\nOutput JSON only: {\"reviews\":{<id>:{\"realism\":int,\"consistent\":bool,\"unneeded_steps\":[int],\"reason\":str}}}\n\n" +
              "\n\n".join("ID %s\nGOAL: %s\nWHY LOGIC: %s\nSTEPS: %s" % (i, g, w, s) for i, g, w, s in items))
    j = GH.llm(prompt, model) or {}
    return j.get("reviews") or {}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/heldout_candidates.json"); ap.add_argument("--only-src", default=None)
    ap.add_argument("--stage", choices=["pre", "post"], default="pre"); ap.add_argument("--llm", action="store_true"); ap.add_argument("--model", default=None); ap.add_argument("--max-weak", type=float, default=0.2)
    ap.add_argument("--vocab", default="", help="--stage post 的泄题检查:可见文案表(同 audit_contract_leak --vocab)"); ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default=None, help="结果文件,缺省 logs/heldout_check.json")
    a = ap.parse_args(); app = os.path.abspath(a.app); P, tc, L = GH.load(app)
    GH.configure(tc); HC.set_rules(tc)
    cat = json.load(open(P("exploration", "heldout", "catalog.json"), encoding="utf-8"))
    raw = json.load(open(P(a.ledger), encoding="utf-8")); C = raw["tasks"] if isinstance(raw, dict) else raw
    srcs = (a.only_src,) if a.only_src else SRC_DEFAULT
    todo = [t for t in C if t.get("src") in srcs]
    rules = tc.get("heldout_token_rules") or GH.DEFAULT_TOKEN_RULES; lops = tc.get("lifecycle_ops") or {"undo": {"op": "undo"}, "redo": {"op": "redo"}, "reload": {"op": "reload"}}
    setting_ops = set(tc.get("setting_ops") or ["select", "check", "stepper", "set_field", "swap", "case", "click_button", "turn_into", "sort", "format_key"])
    page_field = cat.get("page_field") or "page"
    import heldout_gate as HG
    import oracle_contract as _OC; _OC.use_app(app)
    shown_exact = {exact_sig(dict(t, step_pages=page_of_main(t, P, page_field)), tc) for t in GH.main_tasks(L) if t.get("tier") != "cross_feature"}
    ctx3 = HG.AppCtx(app, tc, cat, ledger=L + [t for t in C if t.get("id") not in {x.get("id") for x in L}]) if a.stage == "post" else None
    QA = HG.QualityAuditor(ctx3) if ctx3 is not None else None
    rep = {}; seen = {}; tot_all = tot_weak = 0; _ccm = None
    for t in todo:
        e = []
        if t.get("src") in SRC_DEFAULT and t.get("step_pages"): e += ["功能门: " + x for x in check_function(t, cat, tc, rules, lops)]
        if not t.get("inj_of"):
            sp2, dr = GH.apply_logic_point_rules(t.get("logic_spec") or [], t.get("clean_steps") or [], t.get("step_pages") or [], tc)
            if dr:
                t["logic_spec"] = sp2; left = {x.get("point") for x in sp2}
                t["logic_points"] = [x for x in t.get("logic_points") or [] if x in left]; t["logic_points_declared"] = [x for x in (t.get("logic_points_declared") or []) if x in left]
                if not t["logic_points"]: e.append("计数口径门: 逻辑点按 tier_config.logic_point_rules 不算数(%s)，且没有别的逻辑点" % ",".join(dr))
            if not HG.is_robust(t): e += ["分支门: " + x for x in check_branch(t, cat)]
            e += ["标签门: " + x for x in check_labels(t, tc, lops, setting_ops, relaxed_f=True)]
            if exact_sig(t, tc) in shown_exact: e.append("新颖性门: 步骤序列与全部取值都与某个 shown 主干完全相同")
        sv = signature(t, tc, cat, with_values=True) + ("|inj" if t.get("inj_of") else "")
        if sv in seen: e.append("判重: 与 %s 相同" % seen[sv])
        else: seen[sv] = t["id"]
        ae, na, nw = check_asserts(t, ctx3); tot_all += na; tot_weak += nw
        e += ["断言门: " + x for x in ae]
        if not t.get("inj_of"):
            import count_content as _CC
            if _ccm is None: _ccm = _CC.mode(app, tc)[0]
            if _ccm != "off":
                cl = [x for ls in _CC.task_lines(_CC.scan([t], tc, None, app)["items"]).values() for x in ls]
                if cl and _ccm != "enforce": t["_count_content_report"] = cl; cl = []
                else: t.pop("_count_content_report", None)
                e += ["计数配内容门: " + x for x in cl]
        if not t.get("inj_of"): e += ["复杂度门: " + x for x in check_complexity(t, cat, tc)]
        if a.stage == "post":
            e += ["$CLIP 门: " + x for x in check_clip_literal(t, P)]
            if not t.get("inj_of"): e += ["链段回显门: " + x for x in check_chain_echo(t, tc)]
            if not t.get("inj_of"):
                an3 = ctx3.analyze(t); d53 = ctx3.d5(t, an3)
                if an3.get("has_subst") is False: e.append("实质断言门: 没有实质断言(%d 条全值断言全是回显 / 静态 / 壳子 / aux: %s)%s" % (
                    an3["n_full"], an3["counts"],
                    ("" if not an3.get("n_pin") else "；另有 kind=pin 断言 %d 条不计分不计比例(计入 %d / pin %d / 总 %d)" % (
                        an3["n_pin"], an3["n_full"], an3["n_pin"], an3["n_full"] + an3["n_pin"]))))
                if d53["n_strong"]: e.append("GT 异常门: D5 强类 %s(%s)" % (d53["strong_types"], HG.short(HG.J([x["evidence"] for x in d53["candidates"] if x["strength"] == "strong"][:1]), 160)))
                qitems, _ = QA.task_issues(t, an3)
                e += ["质量门: [%s] %s" % (c_, m_) for c_, m_, b_ in qitems if b_ and c_ not in ("H2_shallow_after_void", "setting_only")]
        rep[t["id"]] = {"errors": e}
    if a.llm:
        cp = P("exploration", "heldout", "llm_review_cache.json"); cache = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
        ctx = {"background": "\n".join("- page %s: %s" % (sl, (pg.get("summary") or "")[:140]) for sl, pg in sorted(cat["pages"].items())[:12]),
               "seed": tc.get("seed_data_note"), "lifecycle_semantics": tc.get("lifecycle_semantics") or {}}
        key = lambda t: GH.J([t.get("objective"), t.get("clean_steps")])
        def item(t):
            deps_ = "; ".join(d.get("text") or d.get("dep_id") for d in cat.get("deps") or [] if d.get("dep_id") in set(t.get("heldout_dep_ids") or []))
            return (t["id"], t.get("heldout_scope") or "", ((t.get("heldout_direction") or "") + " " + deps_).strip(), t.get("objective"), (t.get("scenario") or {}).get("why_logic") or "",
                    [[s_["op"], s_.get("args")] for s_ in t["clean_steps"]], state_diffs(t, P) if a.stage == "post" else [])
        def batches(ts, max_chars=12000, max_n=8):
            cur, n_ = [], 0
            for t in ts:
                ln = len(GH.J(item(t)))
                if cur and (n_ + ln > max_chars or len(cur) >= max_n): yield cur; cur, n_ = [], 0
                cur.append(t); n_ += ln
            if cur: yield cur
        need = [t for t in todo if not t.get("inj_of") and key(t) not in cache]
        for batch in batches(need):
            rv = llm_review_with_ctx([item(t) for t in batch], a.model, ctx)
            for t in batch:
                if t["id"] in rv: cache[key(t)] = rv[t["id"]]
        rmin = tc.get("heldout_realism_min", 4); rr = set(tc.get("realism_rereview") or [3])
        rgate = bool(tc.get("heldout_realism_gate", False))
        for t in (todo if rgate else []):
            r = cache.get(key(t))
            if t.get("inj_of") or not r or r.get("realism") not in rr or "rereview" in r: continue
            rv = llm_review_with_ctx([item(t)], a.model, dict(ctx, background=ctx["background"] + "\n(second review: judge this task on its own merits)"))
            r["rereview"] = rv.get(t["id"]) or {}
        json.dump(cache, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for t in todo:
            if t.get("inj_of"): continue
            r = cache.get(key(t))
            if not r: rep[t["id"]]["errors"].append("真实度门: 无 LLM 评审结果"); continue
            r2 = r.get("rereview") or {}
            realism = r2.get("realism") if r2.get("realism") is not None else r.get("realism")
            t["realism_score"] = realism; t["consistent"] = r.get("consistent")
            if r2: t["realism_first"] = r.get("realism")
            t["realism_below_min"] = (realism or 0) < rmin
            if rgate and (realism or 0) < rmin: rep[t["id"]]["errors"].append("真实度门: %s < %s(%s)" % (realism, rmin, r2.get("reason") or r.get("reason")))
            if r.get("consistent") is False: rep[t["id"]]["errors"].append("目标-步骤一致门: %s" % r.get("reason"))
            if r.get("objective_match") is False: rep[t["id"]]["errors"].append("objective_mismatch: 题面描述的效果不是录下来的变化(%s)" % r.get("reason"))
            nav_ = HC.nav_set(tc); un = [i for i in r.get("unneeded_steps") or [] if isinstance(i, int) and 0 <= i < len(t["clean_steps"]) and t["clean_steps"][i].get("op") not in nav_]
            if un: rep[t["id"]]["errors"].append("逐步必要性门: 步骤 %s 不服务于目标(%s)" % (un, r.get("reason")))
    else: print("heldout_check: 未开 --llm,真实度/一致性门未判(merge 前必须补跑)")
    if a.stage == "post":
        import audit_contract_leak as ACL
        ns = argparse.Namespace(vocab=a.vocab, extra_text=None, include_full=False); buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try: ACL.audit_objectives(app, ns, todo)
            except SystemExit: pass
        for line in buf.getvalue().splitlines():
            m = re.search(r"\('([A-C]:[\w-]+)', '([^']+)'", line)
            if m and m.group(2) in rep: rep[m.group(2)]["errors"].append("泄题检查: %s" % line.strip()[:160])
    bad = [tid for tid, r in rep.items() if r["errors"]]
    weak = round(tot_weak / tot_all, 3) if tot_all else 0.0
    summary = {"checked": len(todo), "fail": len(bad), "pass": len(todo) - len(bad), "weak_ratio": weak, "weak_ok": weak <= a.max_weak,
               "by_gate": dict(collections.Counter(e.split(":")[0] for r in rep.values() for e in r["errors"]))}
    os.makedirs(P("logs"), exist_ok=True)
    outp = P(a.out) if a.out else P(OUT_DEFAULT)
    os.makedirs(os.path.dirname(outp) or ".", exist_ok=True)
    json.dump({"summary": summary, "tasks": rep, "out": os.path.relpath(outp, app), "srcs": list(srcs)}, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("heldout_check[%s]:" % a.stage, GH.J(summary))
    for tid in bad[:30]: print("  -", tid, rep[tid]["errors"][:3])
    if a.apply:
        for t in todo: t["heldout_check"] = {"stage": a.stage, "ok": not rep[t["id"]]["errors"]}
        dp = P("logs", "heldout_dropped.json"); dropped = json.load(open(dp, encoding="utf-8")) if os.path.exists(dp) else []
        dropped += [{"task": t, "why": rep[t["id"]]["errors"], "by": "heldout_check:" + a.stage} for t in todo if rep[t["id"]]["errors"]]
        keep = [t for t in C if t["id"] not in set(bad)]
        json.dump(dropped, open(dp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(dict(raw, tasks=keep) if isinstance(raw, dict) else keep, open(P(a.ledger), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("applied: kept %d, dropped %d → logs/heldout_dropped.json" % (len(keep), len(bad)))
    sys.exit(0 if summary["weak_ok"] else 2)
if __name__ == "__main__": main()
