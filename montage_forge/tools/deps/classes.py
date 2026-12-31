#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, json, os, sys, time
import units as U

CLASSES_VERSION = "1.0"
NO_MERGE_FORMS = {"saas"}


def load_jsonl(p):
    out = []
    if not os.path.exists(p): return out
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            try: out.append(json.loads(line))
            except Exception: pass
    return out


def app_form(app, form=None):
    if form: return str(form).lower()
    p = os.path.join(app, "tier_config.json")
    try: tc = json.load(open(p, encoding="utf-8"))
    except Exception: tc = {}
    f = tc.get("form") or tc.get("app_form")
    return str(f).lower() if f else None


def steps_of(c, part):
    return list(c.get(part + "_steps") or c.get(part) or []) if isinstance(c.get(part + "_steps") or c.get(part) or [], list) else []


def writer_op(c, granularity="op"):
    pg, cell = U.parse_key(c.get("writer"))
    if granularity == "unit": return U.key(pg, cell)
    return U.key(pg, U.cell_op(cell))


def reader_op(c):
    r = c.get("reader")
    if not r: return None
    return U.cell_op(U.parse_key(r)[1])


def class_key(c, granularity="op", entity_of=None):
    if granularity == "none": return None
    wo = writer_op(c, granularity)
    e = (entity_of or {}).get(c.get("writer"))
    if e: wo = "%s@%s" % (wo, e)
    return [wo, c.get("reader_view"), c.get("distance"), reader_op(c)]


def strength(c):
    srcs = set(c.get("sources") or [])
    ev = c.get("evidence") or {}
    fp = ev.get("footprint_fields")
    if fp is None and isinstance(ev.get("footprint"), dict):
        fp = ev["footprint"].get("fields")
    s = len(fp) if isinstance(fp, (list, tuple, set)) else (ev.get("n_changed") or ev.get("n_hits") or 0)
    try: s = float(s)
    except Exception: s = 0.0
    n = len(steps_of(c, "setup")) + len(steps_of(c, "write")) + len(steps_of(c, "read"))
    return (-len(srcs), -s, n, str(c.get("cid")))


DERIVED_NOT = ("reload", "restart")
DERIVED_DECISION = "standards/POLICY.md"


def derived_cfg(app):
    tc = {}
    try:
        with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: tc = json.load(f) or {}
    except Exception: pass
    dc = tc.get("deps_cfg") or {}
    v = dc.get("derived_writer_merge", True)
    en = bool(v.get("enabled", True)) if isinstance(v, dict) else bool(v)
    states = list(v.get("states")) if isinstance(v, dict) and isinstance(v.get("states"), list) else None
    fam = {}
    rf = dc.get("reader_families")
    if isinstance(rf, dict):
        for f_, vs in rf.items():
            for x in vs or []: fam[x] = f_
    return {"enabled": en, "states": states, "families": fam}


def base_page(pg, states=None):
    pg = str(pg or "")
    if "@" not in pg: return pg
    b, _, st = pg.partition("@")
    parts = st.split("@")
    if any(x in DERIVED_NOT for x in parts): return pg
    if states is not None and not all(x in states for x in parts): return pg
    return b


def base_writer(w, states=None):
    pg, cell = U.parse_key(w)
    return U.key(base_page(pg, states), cell)


def build(cands, form=None, granularity="op", entity_of=None, derived=None, prior=None):
    gran = "none" if (form or "") in NO_MERGE_FORMS else granularity
    dv = derived if (derived and derived.get("enabled")) else None
    seen = set(); groups = {}; keys = {}; dgroup = set()
    for c in cands:
        cid = c.get("cid")
        if not cid or cid in seen: continue
        seen.add(cid)
        if dv and gran != "none":
            c2 = dict(c, writer=base_writer(c.get("writer"), dv["states"]))
            k = class_key(c2, gran, entity_of)
        elif dv:
            bw = base_writer(c.get("writer"), dv["states"]); rv = c.get("reader_view")
            k = [bw, dv["families"].get(rv, rv), c.get("distance"), c.get("reader"), "derived_page_group"]
            dgroup.add(json.dumps(k, ensure_ascii=False))
        else:
            k = class_key(c, gran, entity_of)
        kk = json.dumps(k, ensure_ascii=False) if k is not None else "__single__:" + str(cid)
        groups.setdefault(kk, []).append(c); keys[kk] = k if k is not None else [c.get("writer"), c.get("reader_view"), c.get("distance"), reader_op(c)]
    for kk in list(dgroup):
        if len(groups[kk]) == 1:
            c = groups[kk][0]; keys[kk] = [c.get("writer"), c.get("reader_view"), c.get("distance"), reader_op(c)]; dgroup.discard(kk)
    prior = prior or {}
    def known(x): return bool(str((prior.get(x) or {}).get("verdict") or ""))
    out = {}
    for i, kk in enumerate(sorted(groups, key=lambda x: json.dumps(keys[x], ensure_ascii=False, default=str)), 1):
        mem = sorted(groups[kk], key=strength)
        if kk in dgroup:
            mem = sorted(mem, key=lambda m: (not known(m["cid"]), U.parse_key(m.get("writer"))[0] != U.parse_key(keys[kk][0])[0], mem.index(m)))
        order = [m["cid"] for m in mem]
        out["EC%04d" % i] = {"key": keys[kk], "members": sorted(order), "rep": order[0], "order": order,
                             "merge": gran != "none" or kk in dgroup, "granularity": gran}
        if kk in dgroup:
            out["EC%04d" % i].update({"granularity": "derived_page", "writers": sorted({m.get("writer") for m in mem}),
                                      "views": sorted({m.get("reader_view") for m in mem})})
    return out


def class_of(classes):
    """classes → {cid: class_id}"""
    return {m: k for k, v in (classes or {}).items() if not k.startswith("_") for m in v.get("members") or []}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Dependency equivalence-class merger")
    ap.add_argument("--app", default=".")
    ap.add_argument("--form", default=None)
    ap.add_argument("--granularity", default=None, choices=("family", "op", "unit", "none"),
                    help="缺省:SaaS none,tool_hub op,其余 family(写端组 × 读者族,规模防线);op = 按写 op + 实体 × 读视图")
    ap.add_argument("--candidates", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-entity", action="store_true", help="op 粒度下不按实体拆(旧 op 粒度)")
    ap.add_argument("--no-carry", action="store_true", help="不继承已签结论(缺省:有 deps/verdicts.json 就按新类重算并备份旧文件)")
    ap.add_argument("--no-auto-mode", action="store_true", help="归并后不自动跑两段式默认试启(留出验证 → deps/deps_mode_auto.json)")
    a = ap.parse_args(argv)
    app = os.path.abspath(a.app)
    cp = a.candidates or os.path.join(app, "deps", "candidates.jsonl")
    cands = load_jsonl(cp)
    if not cands: print("classes: %s 为空或不存在 — 先跑 montage-forge deps candidates" % cp); return 2
    form = app_form(app, a.form)
    import scale as SC
    th = SC.deps_scope(app, form) == "tool_hub"
    gran = "none" if (form or "") in NO_MERGE_FORMS else (a.granularity or ("op" if th else "family"))
    op = a.out or os.path.join(app, "deps", "classes.json")
    vp = os.path.join(app, "deps", "verdicts.json")
    lock = os.path.join(app, "logs", "record.lock")
    if os.path.exists(lock) and not a.no_carry and os.path.exists(vp) and op == os.path.join(app, "deps", "classes.json"):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive: print("classes: 签收进行中(pid %d),重建类会让 verdicts.json 的类号错位;签完再跑" % pid); return 3
    old_v = json.load(open(vp, encoding="utf-8")) if os.path.exists(vp) and not a.no_carry else None
    old_cl = json.load(open(op, encoding="utf-8")) if os.path.exists(op) else None
    smeta = None
    if gran == "family":
        import scale as SC
        cl, smeta = SC.build_family_classes(app, cands, form, prior=SC.direct_verdicts(old_v) if old_v else None,
                                            pinned=SC.pinned_cids(old_v) if old_v else None)
    else:
        ent = {}
        if not a.no_entity and gran != "none":
            try:
                import datamodel as DM
                ent = DM.entity_of_writer(app, cands, roots=False)
            except Exception as e: print("classes: 实体挂接失败,按原键归并:%s" % e)
        import scale as SC
        cfg_ = SC.config(app)
        if cfg_.get("reload_dedup"):
            views_ = (SC._load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}
            fam_of_, fam_meta_ = SC.families_of_app(app, views_, cfg_)
            wann_ = {}
            for c in cands:
                w = c.get("writer")
                if w in wann_: continue
                wann_[w] = {"entity": c.get("writer_entity"), "attr": c.get("writer_attr") or [], "group": w}
            if th:
                fam_of_ = {vid: "%s@%s" % (f, (views_.get(vid) or {}).get("page")) for vid, f in fam_of_.items()}
                fam_meta_ = {fid: {"views": [v for v, f in fam_of_.items() if f == fid]} for fid in set(fam_of_.values())}
            pv = SC.direct_verdicts(old_v) if old_v else {}
            cands, rd_, rd_st_ = SC.reload_dedup(app, cands, wann_, fam_of_, fam_meta_, views_, pv,
                                                 (SC.pinned_cids(old_v) if old_v else set()) | set(pv), int(cfg_.get("reload_spot_every") or 10))
            rd_st_["enabled"] = True; rd_st_["group_by"] = "writer" + ("+page" if th else "")
            smeta = {"reload_dedup": rd_, "reload_dedup_stats": rd_st_, "_op_path": True}
        dcfg = derived_cfg(app)
        cl = build(cands, form, gran, ent, derived=dcfg, prior=SC.direct_verdicts(old_v) if old_v else None)
    old_cls = {k: v for k, v in (old_cl or {}).items() if not k.startswith("_")}
    if old_cls and not a.no_carry:
        import scale as SC
        cl = SC.keep_ids(cl, old_cls)
    n_merge = sum(1 for v in cl.values() if len(v["members"]) > 1)
    n_sh = sum(1 for v in cl.values() if v.get("status") == "shallow_sampled")
    meta = {"version": CLASSES_VERSION, "form": form, "granularity": gran,
            "n_candidates": len({c.get("cid") for c in cands if c.get("cid")}), "n_classes": len(cl), "n_multi": n_merge,
            "n_shallow_sampled": n_sh, "n_to_sign": len(cl) - n_sh, "units_version": U.VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    if gran != "family":
        dcfg_ = derived_cfg(app); W0 = {c.get("writer") for c in cands if c.get("writer")}
        meta["derived_writer_merge"] = {"enabled": dcfg_["enabled"], "states": dcfg_["states"], "decision": DERIVED_DECISION,
                                        "writers": len(W0), "writer_groups": len({base_writer(w, dcfg_["states"]) for w in W0}) if dcfg_["enabled"] else len(W0),
                                        "groups": sum(1 for v in cl.values() if isinstance(v, dict) and v.get("granularity") == "derived_page"),
                                        "reader_families": "tier_config" if dcfg_["families"] else "none"}
    import scale as SC
    if smeta and smeta.get("_op_path"):
        meta["reload_dedup"] = smeta.get("reload_dedup_stats") or {}
        SC.reload_dedup_write(app, smeta.get("reload_dedup") or [])
        smeta = None
    if smeta:
        cl["_families"] = smeta["families"]
        ist = smeta.get("entity_irrelevant_stats") or {}
        meta["entity_irrelevant"] = ist
        with open(os.path.join(app, "deps", "entity_irrelevant.jsonl"), "w", encoding="utf-8") as f:
            for r in smeta.get("entity_irrelevant") or []: f.write(json.dumps(r, ensure_ascii=False) + "\n")
        meta["reload_dedup"] = smeta.get("reload_dedup_stats") or {}
        SC.reload_dedup_write(app, smeta.get("reload_dedup") or [])
        meta["scale"] = {"writer_groups": smeta["writer_groups"], "ubiquitous_roots": smeta["ubiquitous_roots"], "cfg": smeta["cfg"],
                         "n_writer_groups": len({v["group"] for v in smeta["writer_groups"].values()}), "n_families": len(smeta["families"])}
    cl["_meta"] = meta
    os.makedirs(os.path.dirname(op), exist_ok=True)
    rep = None
    if old_v is not None and op == os.path.join(app, "deps", "classes.json"):
        import scale as SC
        ts = time.strftime("%Y%m%d_%H%M%S")
        json.dump(old_v, open(os.path.join(app, "deps", "verdicts.pre_%s.json" % ts), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if old_cl: json.dump(old_cl, open(os.path.join(app, "deps", "classes.pre_%s.json" % ts), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        nv, rep = SC.carry(cl, old_v, cands, {k: v for k, v in (old_cl or {}).items() if not k.startswith("_")})
        for cid, v in (old_v.get("candidates") or {}).items():
            if cid not in nv["candidates"]: nv["candidates"][cid] = v
        json.dump(nv, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        json.dump(dict(rep, ts=ts, backup=["deps/verdicts.pre_%s.json" % ts, "deps/classes.pre_%s.json" % ts]),
                  open(os.path.join(app, "deps", "carry_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(cl, open(op, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    m = cl["_meta"]
    print("classes: 候选 %d → 等价类 %d(多成员 %d,压缩比 %.2f;待签 %d,浅依赖抽样剔出 %d;形态 %s,粒度 %s)→ %s" % (
        m["n_candidates"], m["n_classes"], n_merge, m["n_candidates"] / max(1, m["n_classes"]), m["n_to_sign"], n_sh, form, gran, op))
    ist = (m.get("entity_irrelevant") or {})
    if ist.get("enabled"): print("  C 规则 entity_irrelevant:判不相关 %d 条(其中已签 %d、dep %d → 已签的不剔),剔 %d 条,抽检 %d 组,因抽检 / 已签 dep 展开 %d 组 → deps/entity_irrelevant.jsonl" % (
        ist["classified"], ist["classified_signed"], ist["classified_dep"], ist["dropped"], len(ist.get("spot_checks") or {}), len(ist.get("groups_expanded") or [])))
    rst = (m.get("reload_dedup") or {})
    if rst.get("enabled"): print("  刷新去重 reload_dedup:刷新候选 %d(写端组 %d,多族 %d),剔 %d 条 / %d 组,抽检 %d,已签跨族不一致 %d 组(展开)→ deps/reload_dedup.jsonl" % (
        rst["refresh_candidates"], rst["groups"], rst["groups_multi_family"], rst["dropped"], rst["groups_dropped"], len(rst.get("spot_checks") or {}),
        len(rst.get("signed_inconsistent_groups") or [])))
    if smeta: print("  写端组 %d、读者族 %d(%s)" % (m["scale"]["n_writer_groups"], m["scale"]["n_families"],
                                                   ";".join("%s=%d 视图" % (f, len(x["views"])) for f, x in sorted(smeta["families"].items()) if len(x["views"]) > 1)[:400]))
    if rep: print("  继承:旧已结论类 %d → 保留 %d、待复核 %d、变化 %d;新类已结论 %d / %d → deps/carry_report.json" % (
        rep["old_concluded"], rep["preserved"], rep["pending"], len(rep["changed"]), rep["new_concluded"], rep["new_classes"]))
    if op == os.path.join(app, "deps", "classes.json") and not a.no_auto_mode:
        try:
            import factorize as FZ
            print(FZ.render_auto(FZ.auto_trial(app, write=True)))
        except Exception as e:
            print("classes: 两段式默认试启没算出来(按类签):%r" % (e,))
    return 0


if __name__ == "__main__": sys.exit(main())
