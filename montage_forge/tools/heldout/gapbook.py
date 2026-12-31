#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, contextlib, fcntl, glob, json, os, re, sys, time
import units as UK

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)

BOOK = os.path.join("logs", "heldout", "gaps.json")
STATUSES = ("open", "in_flight", "closed", "waiver_proposed", "waived", "driver_issue", "retired")
TYPE_PRIO = {"review": 0, "stub": 0, "dep": 1, "tested": 2, "page_tested": 2, "used_page": 3, "used_cell": 3, "used_merged": 3, "used_life": 3,
             "itype": 4, "h1": 5}
MAX_ATTEMPTS = 2
MAX_REDESIGN = 3


def now(): return time.strftime("%Y-%m-%d %H:%M:%S")


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def jdump(o, p):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    tmp = p + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, p)


@contextlib.contextmanager
def locked(app):
    lp = os.path.join(app, "logs", "heldout", "gaps.lock"); os.makedirs(os.path.dirname(lp), exist_ok=True)
    with open(lp, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(fh, fcntl.LOCK_UN)


def gaps_from_gate(G, app=None, tc=None):
    """G = heldout_ledger.json。→ {gid: {type, target, why, source}}"""
    out = {}
    def add(gid, typ, target, why, src="gate"):
        out[gid] = {"type": typ, "target": target, "why": why, "source": src}
    U = G.get("used") or {}
    for p in U.get("pages_missing") or []: add("used_page:%s" % p, "used_page", {"page": p}, "页没有 held-out 用到")
    for c in UK.check_keys(U.get("cells_missing"), "used.cells_missing"):
        pg, cl = UK.parse_key(c); add("used_cell:%s" % c, "used_cell", {"page": pg, "cell": cl}, "功能格没有 held-out 用到")
    for g in U.get("merged_groups_missing") or []:
        uid = str(g).split("(")[0]; add("used_merged:%s" % uid, "used_merged", {"unit": uid}, "跨页合并功能用到的页数不够:%s" % g)
    for x in U.get("lifecycle_missing") or []: add("used_life:%s" % x, "used_life", {"lifecycle": x}, "生命周期动作没有 held-out 用到")
    T = G.get("tested") or {}
    ex = set(((G.get("quality") or {}).get("tested") or {}).get("exempt_with_evidence") or {})
    for u in T.get("untested") or []:
        if u in ex: continue
        add("tested:%s" % u, "tested", {"unit": u}, "有效果功能没有被测到(签收点 / 实质断言的最后改写者)")
    for p in T.get("pages_untested") or []: add("page_tested:%s" % p, "page_tested", {"page": p}, "有效果的页面没有任何功能被测到")
    D_ = G.get("deps") or {}; mc = D_.get("missing_canon") or {}
    for d in D_.get("missing") or []:
        if d in mc:
            c = mc[d]
            add("dep:%s" % d, "dep", {"dep_id": d, "canon_id": c, "canon_members": (D_.get("canon_members") or {}).get(c) or [d], "rep_ok": (D_.get("rep_ok") or {}).get(c) or [d]},
                "深依赖 canon 类 %s 没有带跨视图实质断言的 T 题(同类 %d 个等价类任一有合格 T 题即关)" % (c, len((D_.get("canon_members") or {}).get(c) or [d])))
        else: add("dep:%s" % d, "dep", {"dep_id": d}, "深依赖没有带跨视图实质断言的 T 题")
    I = G.get("interaction") or {}
    for k in I.get("missing") or []: add("itype:%s" % k, "itype", {"type": k, "opportunity": (I.get("opportunities") or {}).get(k)}, "app 具备但没签下的交互类型")
    Q = G.get("quality") or {}
    for fam in ((Q.get("H1") or {}).get("missing") or []):
        sh = (((Q.get("H1") or {}).get("shown") or {}).get("share") or {}).get(fam)
        add("h1:%s" % fam, "h1", {"family": fam, "shown_share": sh, "examples": (((Q.get("H1") or {}).get("shown") or {}).get("examples") or {}).get(fam)},
            "H1:展示题里占比 ≥5% 的渲染类字段族,held-out 里为 0")
    for x in ((Q.get("stub_calib") or {}).get("blocked") or []):
        add("stub:%s" % x["task"], "stub", {"task": x["task"], "stub_type": x.get("type")}, "空壳校准不合格:%s" % x.get("fix"))
    for b in ((G.get("llm_review") or {}).get("blocked") or []):
        tid = str(b).split("(")[0]; add("review:%s" % tid, "review", {"task": tid}, "审题门 delete / gt_ok≠ok 未处理:%s" % str(b)[:160], "review")
    return out


def gaps_from_review(app, tc=None):
    import heldout_gate as HG
    tc = tc or {}; out = {}
    recs, resolved, have = HG.load_reviews(app, tc)
    if not have: return out
    L = jload(os.path.join(app, "tasks", "ledger.json"), []) or []
    for t in (L.get("tasks") if isinstance(L, dict) else L):
        if not isinstance(t, dict) or t.get("src") != "heldout" or t.get("inj_of"): continue
        r = recs.get(t.get("id")) or {}; v = str(r.get("verdict") or "").lower()
        if v not in ("fix", "delete"): continue
        if r.get("task_sha") and r["task_sha"] != HG.task_sha(t): continue
        st, why = HG.review_status(t, recs, resolved)
        if st == "resolved" or (st == "ok" and v == "fix" and r.get("resolved")): continue
        import review_override as RO
        if RO.applies(app, t, "heldout", resolved)[0]: continue
        out["review:%s" % t["id"]] = {"type": "review", "target": {"task": t["id"], "verdict": v, "gt_ok": r.get("gt_ok"), "fix_plan": r.get("fix_plan")},
                                       "why": "审题门 verdict=%s:%s" % (v, str(r.get("verdict_reason") or why or "")[:160]), "source": "review"}
    return out


def gaps_from_heldout_gaps(app):
    out = {}; g = jload(os.path.join(app, "exploration", "heldout", "heldout_gaps.json"), {}) or {}
    for k in g.get("types_unsigned") or []:
        kk = k.get("type") if isinstance(k, dict) else k
        out["itype:%s" % kk] = {"type": "itype", "target": {"type": kk}, "why": "gen_heldout gaps:题型没签下", "source": "gaps"}
    return out


def scope_out_gaps(app, gaps, tc=None, G=None):
    import heldout_common as HC
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    sc = HC.heldout_scope(app, tc)
    if sc is None or not gaps: return {}
    cat = jload(os.path.join(app, "exploration", "heldout", "catalog.json"), {}) or {}
    ex = (HC.scope_catalog(cat, sc, tc) if cat else {}).get("scope_excluded") or {}
    exd = ex.get("deps") or {}; exl = ex.get("lifecycle") or {}
    merges = {m.get("unit") for m in (G or {}).get("merges") or []} if G is not None else None
    out = {}
    for gid, info in gaps.items():
        tg = (info or {}).get("target") or {}; typ = (info or {}).get("type")
        pg = tg.get("page")
        if pg is None and tg.get("unit") and not str(tg["unit"]).startswith("merged::"): pg = UK.parse_key(str(tg["unit"]))[0]
        if pg and not sc.page_in(pg): out[gid] = "范围外页 %s(held-out 只考 tool_hub 范围内页,%s)" % (pg, sc.src)
        elif typ == "dep" and tg.get("dep_id") in exd: out[gid] = "深依赖 %s 的写页 / 读页在范围外(%s)" % (tg["dep_id"], (exd[tg["dep_id"]] or {}).get("why"))
        elif typ == "used_life" and tg.get("lifecycle") in exl: out[gid] = "生命周期 %s 只在范围外页演示过" % tg["lifecycle"]
        elif merges is not None and str(tg.get("unit") or "").startswith("merged::") and tg["unit"] not in merges:
            out[gid] = "跨页合并单位 %s 在范围过滤后不成立(合并页多在范围外;范围内页的格按页单独计)" % tg["unit"]
    return out


def current_gaps(app, tc=None, gate_ledger=None):
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    G = gate_ledger if gate_ledger is not None else (jload(os.path.join(app, tc.get("heldout_ledger") or "logs/heldout_ledger.json"), {}) or {})
    cur = {}
    cur.update(gaps_from_heldout_gaps(app))
    cur.update(gaps_from_review(app, tc))
    cur.update(gaps_from_gate(G, app, tc))
    for gid in scope_out_gaps(app, cur, tc): cur.pop(gid, None)
    return cur, G


def run_gate(app, tc=None):
    import heldout_gate as HG
    tc = tc if tc is not None else (jload(os.path.join(app, "tier_config.json"), {}) or {})
    raw = jload(os.path.join(app, "tasks", "ledger.json"), []) or []
    L = raw.get("tasks") if isinstance(raw, dict) else raw
    return HG.heldout_gate(app, L, tc, write_ledger=True)


def acceptance_lines(G, tc=None):
    tc = tc or {}; out = []
    T = G.get("tested") or {}; Q = G.get("quality") or {}; TQ = Q.get("tested") or {}
    rate = TQ.get("deducted_rate", T.get("rate"))
    out.append({"line": "测到(分母扣凭证据豁免的测不了)", "target": ">= %.2f" % float(tc.get("heldout_tested_min", 0.85)), "value": rate, "raw": TQ.get("raw_rate"),
                "ok": rate is not None and rate >= float(tc.get("heldout_tested_min", 0.85))})
    U = G.get("used") or {}
    used_ok = not (U.get("pages_missing") or U.get("cells_missing") or U.get("merged_groups_missing") or U.get("lifecycle_missing"))
    out.append({"line": "用到 100%(凭证据豁免)", "target": "100%", "value": "缺 页%d/格%d/合并%d/生命周期%d" % (len(U.get("pages_missing") or []), len(U.get("cells_missing") or []),
                len(U.get("merged_groups_missing") or []), len(U.get("lifecycle_missing") or [])), "ok": used_ok})
    D = G.get("deps") or {}
    out.append({"line": "深依赖 100%(凭证据豁免)", "target": "100%", "value": "%s/%s" % (D.get("covered_strict"), D.get("total")), "ok": not D.get("missing")})
    hot = T.get("evenness_hot") or {}
    out.append({"line": "单个功能单位占比 ≤ max(40%, 2/单位数)", "target": "<= %s" % T.get("evenness_cap"), "value": hot or "无超限", "ok": not hot})
    per = G.get("per_task") or {}
    nosub = [t for t, p in per.items() if p.get("has_subst") is False]
    out.append({"line": "没有实质断言的有效 test <5%(机检代理:按题)", "target": "< 5%", "value": "%d/%d 题" % (len(nosub), len(per)), "ok": (len(nosub) / max(1, len(per))) < 0.05})
    W = (Q.get("weak_all") or {})
    if W: out.append({"line": "弱断言占比 ≤20%", "target": "<= 20%", "value": W.get("ratio"), "ok": (W.get("ratio") or 0) <= 0.20})
    if Q.get("stub_calib"):
        sc = Q["stub_calib"]
        out.append({"line": "空壳校准(0 容忍)", "target": "0", "value": len(sc.get("blocked") or []), "ok": not sc.get("blocked")})
    out.append({"line": "held-out 门(全部机检项)", "target": "0 fails", "value": G.get("fails"), "ok": not G.get("fails")})
    return out


HUMAN_LINES = ["GT 错误 <5%(盲审 30 题,允许错 1 题)", "GT 可疑 <5%", "判卷误判 <2%(挂题归因,评测侧)", "浅题 <15%", "题面泄露控件 id / 模板句 = 0"]


SWITCH_VALUES = UK.SWITCH_VALUES


def norm_switch_gid(gid):
    gid = str(gid)
    if "::" in gid: head, sep, cell = gid.rpartition("::")
    elif "/" in gid: head, sep, cell = gid.rpartition("/")
    else: head, sep, cell = "", "", gid
    op, c, args = cell.partition(":")
    if not c: return gid
    parts = args.split(",")
    keep = [x for x in parts if not ("=" in x and x.split("=", 1)[1].strip().lower() in SWITCH_VALUES)]
    if len(keep) == len(parts): return gid
    return head + sep + op + ((":" + ",".join(keep)) if keep else "")


def _unit_split(u):
    u = str(u or "")
    if u.startswith("merged::"): return None, u.split("::")[1] if u.count("::") >= 1 else ""
    return UK.parse_key(u)


STAR = "*"
FACE = "@"


def page_faces(p):
    s = str(p or ""); base, sep, face = s.partition(FACE)
    return base, (face if sep else None)


_SPELL = re.compile(r"[-_\s]+")


def page_spell(p):
    return _SPELL.sub("", str(p or "").lower())


def _pspell(p):
    b, f = page_faces(p)
    return page_spell(b), (page_spell(f) if f else None)


def page_links(p, fields=None):
    out = set()
    if not fields: return out
    fwd, rev = UK.page_alias(fields)
    x = str(p or "")
    v = fwd.get(x)
    if isinstance(v, str) and v: out.add(v)
    out |= {y for y in (rev.get(x) or []) if isinstance(y, str) and y}
    b, f = page_faces(x)
    if f:
        vb = fwd.get(b)
        if isinstance(vb, str) and vb: out.add(vb + FACE + f)
        out |= {y + FACE + f for y in (rev.get(b) or []) if isinstance(y, str) and y}
    return out


def _same(a, b, fields):
    if _pspell(a) == _pspell(b): return True
    tb = _pspell(b); ta = _pspell(a)
    return any(_pspell(x) == tb for x in page_links(a, fields)) or any(_pspell(x) == ta for x in page_links(b, fields))


def page_rel(reg, exe, fields=None, child=True):
    if reg is None: return "same"
    if exe is None: return ""
    if str(reg) == STAR or str(exe) == STAR: return "same"
    if _same(reg, exe, fields): return "same"
    rb, rf = page_faces(reg); eb, ef = page_faces(exe)
    if child and ef and not rf and _same(reg, eb, fields): return "child"
    return ""


def page_match(gp, np_, child=False, fields=None):
    if not child and not fields:
        if gp is None: return True
        if np_ is None: return False
        return gp == np_ or gp == STAR or np_ == STAR
    return bool(page_rel(gp, np_, fields, child))


def unit_match(gate_unit, gen_unit, child=False, fields=None):
    if str(gate_unit) == str(gen_unit): return True
    gp, gc = _unit_split(gate_unit); np_, nc = _unit_split(gen_unit)
    if not page_match(gp, np_, child, fields): return False
    if gc == nc: return True
    gop, gid_, gvc = UK.parse_cell(gc); nop, nid, nvc = UK.parse_cell(nc)
    if gop == "live": return nop == "live" or (nop or "").startswith("live")
    if gop != nop or gid_ != nid: return False
    return nvc is None or nvc == gvc


def gate_to_gen(gate_unit, gen_units):
    m = [u for u in gen_units if unit_match(gate_unit, u)]
    if not m: return []
    if _unit_split(gate_unit)[1].partition(":")[0] == "live": return sorted(m)
    exact = [u for u in m if UK.parse_cell(_unit_split(u)[1])[2] is not None]
    return sorted(exact or m)


class Book:
    def __init__(self, app):
        self.app = os.path.abspath(app); self.path = os.path.join(self.app, BOOK)
        self.d = jload(self.path, None) or {"version": 1, "app": self.app, "created": now(), "gaps": {}, "history": [], "dispatch_seq": 0}

    def save(self):
        self.d["updated"] = now(); jdump(self.d, self.path)

    @property
    def gaps(self): return self.d["gaps"]

    def counts(self):
        c = collections.Counter(g["status"] for g in self.gaps.values())
        return {s: c.get(s, 0) for s in STATUSES}

    def new_gap(self, gid, info, status="open"):
        g = {"id": gid, "type": info.get("type"), "target": info.get("target"), "why": info.get("why"), "source": info.get("source"),
             "status": status, "n_attempts": 0, "attempts": [], "tasks": [], "last_fail": None, "priority": TYPE_PRIO.get(info.get("type"), 9),
             "opened": now(), "closed": None, "dispatch": None, "log": [[now(), "open", info.get("source")]]}
        self.gaps[gid] = g
        return g

    def set_status(self, g, st, why=""):
        if g["status"] != st:
            g["log"].append([now(), st, why[:200]]); g["status"] = st
            if st == "closed": g["closed"] = now()

    def refresh(self, cur, label="refresh"):
        wd = self.withdraw_empty_attempts()
        cur, canon_renamed = self.canon_remap(cur)
        seen = set(cur)
        closed_now = []; opened_now = []
        for g in self.gaps.values(): g.pop("cooldown", None)
        for gid, info in cur.items():
            g = self.gaps.get(gid)
            if g is None: self.new_gap(gid, info); opened_now.append(gid); continue
            g["why"] = info.get("why"); g["target"] = info.get("target") or g.get("target")
            if g["status"] == "retired" and ((g.get("retired") or {}).get("scope") or (g.get("retired") or {}).get("canon")):
                prev = (g.pop("retired") or {}).get("prev_status") or "open"
                self.set_status(g, prev if prev not in ("in_flight", "closed") else "open", "回到 held-out 范围内,恢复"); opened_now.append(gid); continue
            if g["status"] == "closed": self.set_status(g, "open", "门里又出现(reopened)"); opened_now.append(gid)
        renorm = []
        tc_ = jload(os.path.join(self.app, "tier_config.json"), {}) or {}
        sco = scope_out_gaps(self.app, {gid: g for gid, g in self.gaps.items() if gid not in seen and g["status"] in ("open", "in_flight", "waiver_proposed", "driver_issue")}, tc_,
                             G=jload(os.path.join(self.app, tc_.get("heldout_ledger") or "logs/heldout_ledger.json"), {}) or {})
        for gid, why in sorted(sco.items()):
            g = self.gaps[gid]
            g["retired"] = {"reason": why, "scope": True, "ts": now(), "prev_status": g["status"], "closed": g.get("closed"), "tasks": list(g.get("tasks") or [])}
            g["dispatch"] = None; self.set_status(g, "retired", "范围外退役:%s" % why)
        scope_retired = sorted(sco)
        rep_of = {}
        for gid_, info_ in cur.items():
            tg_ = info_.get("target") or {}
            for m in tg_.get("canon_members") or []: rep_of[m] = (tg_.get("canon_id"), gid_)
        canon_retired = []
        for gid, g in sorted(self.gaps.items()):
            if gid in seen or g["status"] not in ("open", "in_flight", "waiver_proposed", "driver_issue") or g.get("type") != "dep": continue
            d_ = (g.get("target") or {}).get("dep_id")
            if d_ not in rep_of: continue
            c_, by_ = rep_of[d_]
            g["retired"] = {"reason": "canon 合并:canon 类 %s 由 %s 代表" % (c_, by_), "canon": True, "canon_id": c_, "represented_by": by_,
                            "decision": "standards/POLICY.md", "ts": now(), "prev_status": g["status"],
                            "closed": g.get("closed"), "tasks": list(g.get("tasks") or [])}
            g["dispatch"] = None; self.set_status(g, "retired", "canon 合并退役:%s 由 %s 代表" % (c_, by_)); canon_retired.append(gid)
        for gid, g in self.gaps.items():
            if gid not in seen and g["status"] in ("open", "in_flight", "waiver_proposed", "driver_issue"):
                ng = norm_switch_gid(gid)
                if ng != gid:
                    for a in g.get("attempts") or []:
                        if a.get("counted"): a["counted"] = False; a["withdrawn"] = "%s 撤回:单位键带开关取值(%s),出题侧写不出,共享代码 bug 不计次" % (now(), gid)
                    g["n_attempts"] = 0; g.pop("waiver_evidence", None); g["renamed_to"] = ng
                    self.set_status(g, "closed", "单位键归一 → %s(%s)" % (ng, "门里仍缺,已作为 open 缺口" if ng in seen else "门已覆盖"))
                    renorm.append(gid); closed_now.append(gid); continue
                if g.get("suspended"): g["log"].append([now(), "unsuspend", "门已覆盖,解除挂起(%s)" % g.pop("suspended")]); g.pop("suspended_by", None)
                self.set_status(g, "closed", "门已覆盖(%s)" % label); closed_now.append(gid)
        c = self.counts(); c.update(ts=now(), label=label, total=len(self.gaps), closed_now=len(closed_now), opened_now=len(opened_now))
        if wd: c["withdrawn_empty_attempts"] = len(wd)
        if renorm: c["renormalized_switch_units"] = renorm
        if scope_retired: c["scope_retired"] = len(scope_retired)
        if canon_retired: c["canon_retired"] = len(canon_retired)
        if canon_renamed: c["canon_rep_kept"] = canon_renamed
        self.d["history"].append(c)
        return closed_now, opened_now

    def canon_remap(self, cur):
        LIVE = {"in_flight": 0, "waiver_proposed": 1, "open": 2, "driver_issue": 3}
        out, renamed = {}, []
        for gid, info in cur.items():
            tg = info.get("target") or {}
            if info.get("type") != "dep" or not tg.get("canon_id"): out[gid] = info; continue
            cands = [gid] + ["dep:%s" % m for m in tg.get("rep_ok") or [] if "dep:%s" % m != gid]
            def rank(k):
                g = self.gaps.get(k)
                return (LIVE.get((g or {}).get("status"), 9), k != gid, -int((g or {}).get("n_attempts") or 0), k)
            k = min(cands, key=rank)
            if k == gid or rank(k)[0] >= rank(gid)[0]: out[gid] = info; continue
            ni = dict(info); ni["target"] = dict(tg, dep_id=k.split(":", 1)[1]); out[k] = ni; renamed.append([gid, k])
        return out, renamed

    def claim(self, n, dispatch, types=None, exclude=(), route=None):
        cand = [g for g in self.gaps.values() if g["status"] == "open" and not g.get("suspended") and g["id"] not in set(exclude) and (not types or g["type"] in types) and not g.get("cooldown")
                and not (route == "mech" and g.get("design_route") == "agent")]
        cand.sort(key=lambda g: (g["priority"], g["n_attempts"], g["opened"], g["id"]))
        out = []
        for g in cand[:max(0, int(n))]:
            self.set_status(g, "in_flight", "dispatch %s" % dispatch); g["dispatch"] = dispatch; g["redesigns"] = 0; out.append(g)
        return out

    def attach(self, gid, tids):
        g = self.gaps.get(gid)
        if g is None: return
        for t in tids:
            if t not in g["tasks"]: g["tasks"].append(t)

    def record_attempt(self, gid, dispatch, stage, reason, tasks=(), evidence=None, driver=False):
        g = self.gaps.get(gid)
        if g is None or g["status"] in ("closed", "waived"): return g
        if g["status"] == "retired":
            g["attempts"].append({"dispatch": dispatch, "ts": now(), "tasks": list(tasks), "stage": stage, "reason": str(reason)[:400], "evidence": evidence,
                                  "counted": False, "retired": True}); g["dispatch"] = None
            return g
        if g.get("suspended"):
            g["attempts"].append({"dispatch": dispatch, "ts": now(), "tasks": list(tasks), "stage": stage, "reason": str(reason)[:400], "evidence": evidence,
                                  "counted": False, "suspended": g["suspended"]})
            g["dispatch"] = None; g["log"].append([now(), "suspended_attempt", "挂起中(%s):派发 %s 的结果不改状态、不计次" % (g["suspended"], dispatch)])
            return g
        if not driver and self.is_design_attempt(stage, reason):
            g["attempts"].append({"dispatch": dispatch, "ts": now(), "tasks": list(tasks), "stage": stage, "reason": str(reason)[:400], "evidence": evidence,
                                  "counted": False, "design": True})
            g["last_fail"] = "%s:%s" % (stage, str(reason)[:200]); g["dispatch"] = None; g["cooldown"] = True
            if g["status"] in ("in_flight", "open"): self.set_status(g, "open", "设计侧失败(不计次):%s" % str(reason)[:120])
            return g
        rec = {"dispatch": dispatch, "ts": now(), "tasks": list(tasks), "stage": stage, "reason": str(reason)[:400], "evidence": evidence, "counted": not driver}
        g["attempts"].append(rec); g["last_fail"] = "%s:%s" % (stage, str(reason)[:200]); g["dispatch"] = None
        g["cooldown"] = True
        if driver:
            self.set_status(g, "driver_issue", "驱动问题(不计次):%s" % reason); return g
        g["n_attempts"] = sum(1 for a in g["attempts"] if a.get("counted"))
        mx = int(self.d.get("max_attempts") or MAX_ATTEMPTS)
        if g["n_attempts"] >= mx:
            self.set_status(g, "waiver_proposed", "%d 次尝试仍未关闭 → 交人工复核审批豁免" % g["n_attempts"])
            g["waiver_evidence"] = [{k: a.get(k) for k in ("dispatch", "tasks", "stage", "reason", "evidence", "ts")} for a in g["attempts"] if a.get("counted")]
        else:
            self.set_status(g, "open", "尝试 %d 次未关闭" % g["n_attempts"])
        return g

    COUNTED_STAGES = ("sign", "sign_fail", "import")

    def is_design_attempt(self, stage, reason):
        r = str(reason or "")
        return str(stage or "") not in self.COUNTED_STAGES or self.EMPTY_RX in r or bool(self.DESIGN_RX.search(r))

    def route_agent(self, gid, why="", kind=None):
        g = self.gaps.get(gid)
        if g is None or g["status"] in ("closed", "waived"): return g
        if g["status"] == "retired":
            g["dispatch"] = None; return g
        if g.get("suspended"): g["dispatch"] = None; return g
        g["design_route"] = "agent"; g["dispatch"] = None
        if kind: g["design_route_why"] = kind
        g["log"].append([now(), "route_agent", (("机械设计空产物,改派 agent(不计次):" if not kind else "改派 agent(%s,不计次):" % kind) + str(why))[:200]])
        if g["status"] in ("in_flight", "open"): self.set_status(g, "open", "改派 agent 设计")
        return g

    EMPTY_RX = "设计没产出题"
    DESIGN_RX = re.compile(r"(?i)typed value mismatch|value mismatch|输入被拒|input (was )?rejected|被门移出|签收流程里被移出|merge_reject|merge 没并入|实质断言的最后改写者")

    def withdraw_empty_attempts(self):
        out = []; mx = int(self.d.get("max_attempts") or MAX_ATTEMPTS)
        for g in self.gaps.values():
            hit = False
            for a in g.get("attempts") or []:
                if a.get("counted") and self.EMPTY_RX in str(a.get("reason") or "") and not str(a.get("dispatch") or "").startswith("A"):
                    a["counted"] = False; a["withdrawn"] = "%s 撤回:机械设计器空产物不计次,改派 agent" % now(); hit = True
                elif a.get("counted") and g.get("type") == "review" and "dup:existing" in str(a.get("reason") or ""):
                    a["counted"] = False; a["withdrawn"] = "%s 撤回:审题 fix 重设计被改名后 dup:existing(重设计改名重复)不计次" % now(); hit = "design" if hit is False else hit
                elif a.get("counted") and self.DESIGN_RX.search(str(a.get("reason") or "")):
                    a["counted"] = False; a["withdrawn"] = "%s 撤回:设计问题不计次" % now(); hit = "design" if hit is False else hit
                elif a.get("counted") and self.is_design_attempt(a.get("stage"), a.get("reason")):
                    a["counted"] = False; a["withdrawn"] = "%s 撤回: 设计侧失败不计次，只算真机签收失败" % now(); hit = "design" if hit is False else hit
            if not hit: continue
            g["n_attempts"] = sum(1 for a in g["attempts"] if a.get("counted"))
            if hit is True: g["design_route"] = "agent"
            if g["status"] == "waiver_proposed" and g["n_attempts"] < mx:
                self.set_status(g, "open", "撤回不计次的尝试后 %d 次 < %d,回 open" % (g["n_attempts"], mx)); g.pop("waiver_evidence", None)
            g["log"].append([now(), "withdraw_empty", "撤回空产物尝试,现计 %d 次" % g["n_attempts"]])
            out.append(g["id"])
        return out

    def release(self, gid, why="released"):
        g = self.gaps.get(gid)
        if g and g["status"] == "in_flight": self.set_status(g, "open", why); g["dispatch"] = None

    WAIVER_FILE = os.path.join("logs", "heldout_quota_waiver.json")
    WAIVER_CAT_DEFAULT = "site_cannot"

    def waiver_key(self, gid, g=None):
        g = g if g is not None else self.gaps[gid]
        tg = g.get("target") or {}; typ = g.get("type")
        cand = {"tested": "untestable:%s" % tg.get("unit"), "used_cell": "cell:" + UK.key(tg.get("page"), tg.get("cell")), "used_page": "page:%s" % tg.get("page"),
                "dep": ("canon:%s" % tg["canon_id"]) if tg.get("canon_id") else "dep:%s" % tg.get("dep_id"), "itype": str(tg.get("type")),
                "h1": "h1:%s" % tg.get("family"), "used_life": "life:%s" % tg.get("lifecycle"), "page_tested": "page:%s" % tg.get("page")}.get(typ)
        need = {"tested": ("unit",), "used_cell": ("page", "cell"), "used_page": ("page",), "itype": ("type",),
                "dep": ("canon_id",) if tg.get("canon_id") else ("dep_id",),
                "h1": ("family",), "used_life": ("lifecycle",), "page_tested": ("page",)}.get(typ)
        if not cand or not need or any(tg.get(k) in (None, "") for k in need): return str(gid)
        return cand

    def waive(self, gid, by, reason, write_waiver=True, category=None):
        g = self.gaps[gid]
        key = self.waiver_key(gid, g)
        wp = os.path.join(self.app, self.WAIVER_FILE); W = (jload(wp, {}) or {}) if write_waiver else {}
        old = W.get(key) if isinstance(W.get(key), dict) else {}
        cat = str(category or g.get("waive_category") or old.get("category") or self.WAIVER_CAT_DEFAULT)
        self.set_status(g, "waived", "%s:%s" % (by, reason)); g["waived_by"] = by; g["waive_reason"] = reason; g["waive_category"] = cat
        if write_waiver:
            ev = [{"id": ",".join(a.get("tasks") or []) or a.get("dispatch"), "task": (a.get("tasks") or [None])[0], "evidence": a.get("evidence") or BOOK,
                   "result": "%s:%s" % (a.get("stage"), a.get("reason")), "dispatch": a.get("dispatch")} for a in g["attempts"] if a.get("counted")]
            new = dict(old)
            new.update({"reason": "%s(缺口 %s,%d 次尝试未关闭;%s)" % (reason, gid, g.get("n_attempts", 0), g.get("last_fail")),
                        "category": cat, "attempts": (ev or old.get("attempts") or []), "author": "gapbook", "reviewer": by, "gap": gid, "ts": now()})
            if old:
                prev = [x for x in (old.get("prev") or []) if isinstance(x, dict)][-4:]
                new["prev"] = prev + [{k: old.get(k) for k in ("reason", "category", "gap", "reviewer", "ts") if k in old}]
                new["gaps"] = sorted(set((old.get("gaps") or []) + ([old.get("gap")] if old.get("gap") else []) + [gid]))
            W[key] = new
            jdump(W, wp); g["waiver_key"] = key
        return g

    RULING_FLAGS = ("ruling", "only_used", "used_only", "target_used_only", "conclusion_history", "conclusion_note")
    RULING_PAIRED = {"unit": ("page",)}

    @classmethod
    def keep_rulings(cls, old, new):
        old = old if isinstance(old, dict) else {}; new = new if isinstance(new, dict) else {}
        orig = [k for k in old if k.endswith("_orig") and len(k) > 5]
        flags = [k for k in cls.RULING_FLAGS if k in old]
        if not (orig or flags): return new, []
        out = dict(new); kept = []
        for k in flags + orig:
            out[k] = old[k]; kept.append(k)
        for k in orig:
            base = k[:-5]
            for x in (base,) + cls.RULING_PAIRED.get(base, ()):
                if x in old: out[x] = old[x]; kept.append(x)
        if "conclusion_history" in old:
            for x in ("conclusion", "effect_fields"):
                if x in old: out[x] = old[x]; kept.append(x)
        elif "ruling" in old and isinstance(old.get("effect_fields"), list):
            ef = list(new.get("effect_fields") or []) if isinstance(new.get("effect_fields"), list) else []
            extra = [f for f in old["effect_fields"] if f not in ef]
            if extra: out["effect_fields"] = ef + extra; kept.append("effect_fields")
        return out, sorted(set(kept))

    @staticmethod
    def retired_by_merge(g):
        r = g.get("retired") or {}
        if r.get("by") == "merge_seed" or r.get("scope"): return True
        for e in reversed(g.get("log") or []):
            if len(e) >= 3 and e[1] == "retired": return str(e[2]).startswith("merge_seed:")
        return True

    def merge_seed(self, new_gaps, reason="seed re-derived", source=None):
        out = {"added": [], "kept": [], "retired": [], "revived": [], "rulings_kept": []}
        for gid, ng in (new_gaps or {}).items():
            g = self.gaps.get(gid)
            if g is None:
                x = self.new_gap(gid, {"type": ng.get("type"), "target": ng.get("target"), "why": ng.get("why"), "source": ng.get("source") or source})
                x["log"] = [[now(), "open", "merge_seed:新增(%s)" % reason]]; out["added"].append(gid); continue
            tgt, kept = self.keep_rulings(g.get("target"), ng.get("target") or g.get("target"))
            g["target"] = tgt; g["why"] = ng.get("why") or g.get("why")
            if kept:
                out["rulings_kept"].append(gid)
                if (g.get("log") or [[None, None, ""]])[-1][2] != "merge_seed:保留人工复核改判 %s" % ",".join(kept):
                    g.setdefault("log", []).append([now(), g["status"], "merge_seed:保留人工复核改判 %s" % ",".join(kept)])
            if g["status"] == "retired" and not self.retired_by_merge(g):
                if gid not in out["rulings_kept"]: out["rulings_kept"].append(gid)
                out["kept"].append(gid)
            elif g["status"] == "retired":
                prev = (g.get("retired") or {}).get("prev_status") or "open"
                g.pop("retired", None); self.set_status(g, prev if prev != "in_flight" else "open", "merge_seed:重新出现,恢复退役前状态(%s)" % reason)
                out["revived"].append(gid)
            else:
                out["kept"].append(gid)
        for gid, g in self.gaps.items():
            if gid in (new_gaps or {}) or g["status"] == "retired": continue
            if source and not str(g.get("source") or "").startswith(source): continue
            g["retired"] = {"reason": reason, "ts": now(), "prev_status": g["status"], "closed": g.get("closed"), "tasks": list(g.get("tasks") or []), "by": "merge_seed"}
            g["dispatch"] = None
            self.set_status(g, "retired", "merge_seed:新种子里没有 → 退役(%s)" % reason); out["retired"].append(gid)
        c = self.counts(); c.update(ts=now(), label="merge_seed(%s)" % reason, total=len(self.gaps), added=len(out["added"]), retired_now=len(out["retired"]),
                                    revived=len(out["revived"]), rulings_kept=len(out["rulings_kept"]))
        self.d["history"].append(c)
        return out

    def reopen_driver(self, gid=None):
        n = 0
        for g in self.gaps.values():
            if g["status"] == "driver_issue" and (gid is None or g["id"] == gid) and not g.get("suspended"): self.set_status(g, "open", "驱动已修复,重新派发"); n += 1
        return n

    def suspend(self, gid, reason, by="reviewer"):
        g = self.gaps[gid]
        g["suspended"] = str(reason); g["suspended_by"] = by
        if g["status"] not in ("closed", "waived"): self.set_status(g, "driver_issue", "挂起(%s,%s)" % (reason, by))
        return g

    def unsuspend(self, gid, by, reason="", status="open"):
        g = self.gaps[gid]
        was = g.pop("suspended", None); g.pop("suspended_by", None)
        g["log"].append([now(), "unsuspend", "解除挂起(%s → %s,%s)" % (was, by, reason)])
        if g["status"] not in ("closed", "waived"): self.set_status(g, status, "解除挂起:%s" % reason)
        return g

    def trend(self, k=12):
        return [(h.get("ts"), h.get("label"), h.get("open"), h.get("in_flight"), h.get("closed")) for h in self.d["history"][-k:]]

    def next_dispatch(self, prefix="D"):
        self.d["dispatch_seq"] = int(self.d.get("dispatch_seq") or 0) + 1
        return "%s%04d" % (prefix, self.d["dispatch_seq"])


def import_records(book, app, files=None):
    st = collections.Counter()
    fs = files or (sorted(glob.glob(os.path.join(app, "logs", "heldout", "attempt_budget.json"))) + sorted(glob.glob(os.path.join(app, "logs", "heldout", "GAP_ATTEMPTS.json")))
                   + sorted(glob.glob(os.path.join(app, "logs", "heldout", "b*_targets.json"))) + sorted(glob.glob(os.path.join(app, "logs", "heldout", "gate_targets*.json"))))
    def gid_of(x):
        u = x.get("gate_unit") or x.get("unit")
        if u and (x.get("gap") in (None, "unit") or x.get("sub", "").startswith("gate_")):
            if x.get("sub") == "gate_unused_cell": return "used_cell:" + UK.key(x.get("page"), x.get("unit_or_cell"))
            if x.get("sub") == "gate_unused_page": return "used_page:%s" % x.get("page")
            return "tested:%s" % u
        if x.get("gap") == "dep" or str(x.get("dep_id") or "").startswith("DEP"): return "dep:%s" % (x.get("dep_id") or x.get("unit_or_cell"))
        return None
    for f in fs:
        o = jload(f, None)
        if o is None: continue
        base = os.path.basename(f)
        if base == "attempt_budget.json":
            for x in o.get("gaps") or []:
                gid = gid_of(x)
                if not gid: st["unmapped"] += 1; continue
                g = book.gaps.get(gid) or book.new_gap(gid, {"type": gid.split(":")[0], "target": {"unit": x.get("gate_unit"), "page": x.get("page")}, "why": x.get("why"), "source": "init:" + base})
                n = int(x.get("real_attempts") or 0)
                have = sum(1 for a in g["attempts"] if a.get("stage") == "import")
                for i in range(have, n):
                    g["attempts"].append({"dispatch": "import", "ts": now(), "tasks": list(x.get("ids") or [])[:6], "stage": "import", "reason": "历次批次真机尝试(attempt_budget.json real_attempts)", "evidence": os.path.relpath(f, app), "counted": True})
                for t in x.get("ids") or []:
                    if t not in g["tasks"]: g["tasks"].append(t)
                st["attempt_budget"] += 1
        elif base == "GAP_ATTEMPTS.json":
            for k, v in o.items():
                if k.startswith("_") or not isinstance(v, dict): continue
                gid = ("dep:%s" % k[4:]) if k.startswith("dep:") else ("tested:%s" % k)
                g = book.gaps.get(gid) or book.new_gap(gid, {"type": gid.split(":")[0], "target": {"unit": k}, "why": v.get("category"), "source": "init:" + base})
                at = v.get("real_vm_attempts") or v.get("attempts") or []
                have = sum(1 for a in g["attempts"] if a.get("stage") == "import")
                for a in at[have:]:
                    g["attempts"].append({"dispatch": "import:%s" % (a.get("batch") if isinstance(a, dict) else ""), "ts": now(), "tasks": [a.get("id")] if isinstance(a, dict) else [],
                                          "stage": "import", "reason": str(v.get("category") or "")[:300], "evidence": os.path.relpath(f, app), "counted": True})
                st["gap_attempts"] += 1
        else:
            for x in (o.get("targets") if isinstance(o, dict) else o) or []:
                if not isinstance(x, dict): continue
                gid = gid_of(x)
                if gid and gid in book.gaps:
                    book.gaps[gid].setdefault("dispatch_history", []).append(base); st["targets_seen"] += 1
    for g in book.gaps.values():
        g["n_attempts"] = sum(1 for a in g["attempts"] if a.get("counted"))
        if g["status"] in ("open",) and g["n_attempts"] >= int(book.d.get("max_attempts") or MAX_ATTEMPTS):
            book.set_status(g, "waiver_proposed", "导入的历次尝试 %d 次 → 交人工复核审批豁免" % g["n_attempts"])
            g["waiver_evidence"] = [{k: a.get(k) for k in ("dispatch", "tasks", "stage", "reason", "evidence")} for a in g["attempts"] if a.get("counted")]
            st["waiver_proposed"] += 1
    return dict(st)


# ============================================================================ CLI
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["init", "refresh", "claim", "attempt", "waive", "reopen-driver", "status", "release", "suspend", "unsuspend"])
    ap.add_argument("--app", default="."); ap.add_argument("--run-gate", action="store_true"); ap.add_argument("--from-gate", action="store_true")
    ap.add_argument("--import", dest="imports", action="append", default=None); ap.add_argument("--n", type=int, default=10); ap.add_argument("--dispatch")
    ap.add_argument("--gap"); ap.add_argument("--stage"); ap.add_argument("--reason", default=""); ap.add_argument("--tasks", default="")
    ap.add_argument("--evidence"); ap.add_argument("--driver", action="store_true"); ap.add_argument("--by", default="reviewer"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--category", default=None, help="豁免类别,写进 heldout_quota_waiver.json;缺省 site_cannot")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    tc = jload(os.path.join(app, "tier_config.json"), {}) or {}
    with locked(app):
        B = Book(app)
        if a.cmd == "init":
            if os.path.exists(B.path) and not a.force: print("账本已存在:%s(--force 重建)" % B.path); return 1
            if a.force: B = Book.__new__(Book); B.app = app; B.path = os.path.join(app, BOOK); B.d = {"version": 1, "app": app, "created": now(), "gaps": {}, "history": [], "dispatch_seq": 0}
            if a.run_gate or a.from_gate and not os.path.exists(os.path.join(app, tc.get("heldout_ledger") or "logs/heldout_ledger.json")): run_gate(app, tc)
            cur, G = current_gaps(app, tc)
            B.refresh(cur, "init")
            st = import_records(B, app, a.imports)
            B.save(); print("init:", B.counts(), "导入", st)
        elif a.cmd == "refresh":
            if a.run_gate: run_gate(app, tc)
            cur, G = current_gaps(app, tc)
            c, o = B.refresh(cur, "refresh"); B.save(); print("refresh: 关 %d 开 %d → %s" % (len(c), len(o), B.counts()))
        elif a.cmd == "claim":
            d = a.dispatch or B.next_dispatch(); gs = B.claim(a.n, d); B.save()
            print(json.dumps({"dispatch": d, "gaps": [{k: g[k] for k in ("id", "type", "target", "why", "n_attempts", "last_fail")} for g in gs]}, ensure_ascii=False, indent=1))
        elif a.cmd == "attempt":
            g = B.record_attempt(a.gap, a.dispatch, a.stage, a.reason, [x for x in a.tasks.split(",") if x], a.evidence, a.driver); B.save(); print(g and g["status"])
        elif a.cmd == "release":
            B.release(a.gap, a.reason or "released"); B.save()
        elif a.cmd == "waive":
            g = B.waive(a.gap, a.by, a.reason, category=a.category); B.save(); print(g["status"], g.get("waiver_key"))
        elif a.cmd == "reopen-driver":
            print(B.reopen_driver(a.gap)); B.save()
        elif a.cmd == "suspend":
            print(B.suspend(a.gap, a.reason, a.by)["status"]); B.save()
        elif a.cmd == "unsuspend":
            print(B.unsuspend(a.gap, a.by, a.reason)["status"]); B.save()
        else:
            print(json.dumps({"counts": B.counts(), "trend": B.trend()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
