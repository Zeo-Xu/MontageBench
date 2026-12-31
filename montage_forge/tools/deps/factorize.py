#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, hashlib, json, math, os, random, re, sys, time

import units as U

VERSION = "deps_factorize/1.0 "
DEFAULTS = {
    "k": 2,
    "audit_every": 10,
    "draws": 200,
    "holdout_min_items": 60,
    "seed": 0,
}
THRESH = {"holdout_k1": 0.92, "holdout_k2": 0.94, "family_audit_min": 0.90}
CLEAN = ("dep", "no_dep")
POS = ("dep", "precondition")
NEG = ("no_dep", "random")
DEFAULT_PLACEMENT = r"(^|_)(nav|move|add_list|list_|folder|section|filter|mode|sort|group|complete|archive|trash|delete|done|select)"
PRED_V = ("predicted_dep", "predicted_no_dep")


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try: out.append(json.loads(line))
                    except Exception: pass
    return out


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def sha(v): return hashlib.sha256(J(v).encode()).hexdigest()[:16]


def tier(app): return _load(os.path.join(app, "tier_config.json"), {}) or {}


AUTO_FILE = "deps_mode_auto.json"


def explicit_mode(app):
    v = str(tier(app).get("deps_mode") or "").lower().strip()
    return v if v in ("factorized", "class") else None


def auto_state(app):
    return _load(os.path.join(app, "deps", AUTO_FILE), {}) or {}


def mode_src(app):
    e = explicit_mode(app)
    if e: return e, "explicit"
    a = auto_state(app)
    if a.get("mode") in ("factorized", "class", "coldstart"): return a["mode"], "auto"
    return "class", "default"


def mode_on(app):
    return mode_src(app)[0] == "factorized"


TIER_KEYS = ("draws", "seed")


def config(app=None, override=None):
    c = dict(DEFAULTS)
    if app: c.update({k: v for k, v in (((tier(app).get("deps_cfg") or {}).get("factorize")) or {}).items() if k in TIER_KEYS})
    c.update(override or {})
    c["k"] = max(1, int(c["k"]))
    return c


def holdout_min(k): return THRESH["holdout_k1"] if int(k) <= 1 else THRESH["holdout_k2"]


def vc_attr(vc):
    vc = str(vc or "")
    base, win = (vc.split("@", 1) + [None])[:2]
    a = base.split("=")[0]
    return a + ("@" + win if win else "")


def vc_root(vc):
    return str(vc or "").split("@")[0]


def ent(vc): return vc_root(vc).split("=")[0].split(".")[0]


def root(f):
    f = str(f).split("/")[0].split(".")[0]
    return f[:-3] if f.endswith("Str") else f


def diff_roots(a, b):
    a = a if isinstance(a, dict) else {}; b = b if isinstance(b, dict) else {}
    return sorted({root(k) for k in set(a) | set(b) if not str(k).startswith("_") and J(a.get(k)) != J(b.get(k))})


def steps(c, part):
    v = c.get(part + "_steps")
    if v is None: v = c.get(part)
    return list(v) if isinstance(v, list) else []


def ctx_of(c, entry, placement_re, applies_re=None):
    rx = placement_re if (applies_re is None or applies_re.search(str((entry or {}).get("vc") or ""))) else None
    ps = [s.get("op") for s in steps(c, "setup") if rx and rx.search(str(s.get("op") or ""))]
    ss = {J([s.get("op"), s.get("args")]) for s in steps(c, "setup")}
    ws = steps(c, "write")
    noop = bool((entry or {}).get("noop")) or (bool(ws) and all(J([s.get("op"), s.get("args")]) in ss for s in ws))
    return "p:%s|n:%d" % (",".join(ps) or "-", int(noop))


def load_inputs(app):
    dd = os.path.join(app, "deps")
    cands = [c for c in _jsonl(os.path.join(dd, "candidates.jsonl")) if c.get("cid")]
    classes = _load(os.path.join(dd, "classes.json"), {}) or {}
    V = _load(os.path.join(dd, "verdicts.json"), {}) or {}
    import scale as SC
    fam_of = {}
    for fid, m in (classes.get("_families") or {}).items():
        for v in m.get("views") or []: fam_of[v] = fid
    if not fam_of:
        try: fam_of, _ = SC.families_of_app(app)
        except Exception: fam_of = {}
    wg = ((classes.get("_meta") or {}).get("scale") or {}).get("writer_groups")
    if not wg:
        try: wg, _ = SC.annotate_writers(app, cands)
        except Exception: wg = {}
    return {"cands": cands, "cmap": {c["cid"]: c for c in cands}, "classes": classes, "V": V, "fam_of": fam_of, "wg": wg or {},
            "direct": SC.direct_verdicts(V)}


def family(fam_of, view): return fam_of.get(view) or ("RF:" + str(view))


def auto_entry(w, wg):
    g = wg.get(w) or {}
    pg, cell = U.parse_key(w)
    op = U.cell_op(cell) or "?"
    e = g.get("entity")
    a = ",".join(sorted(g.get("attr") or [])) or "*"
    vc = "%s.%s=%s" % (e, a, op) if e else "op:%s.%s=%s" % (op, a, op)
    return {"vc": vc, "side": [], "src": "auto", "why": "写端组 %s(datamodel 挂接);agent 未登记" % (g.get("group") or "-")}


def sig_fields_of(SIG, vc, auto_roots):
    base = vc_root(vc)
    for k in (base, base.split("=")[0], base.split(".")[0]):
        if k in SIG: return list(SIG[k] or [])
    return sorted(auto_roots or [])


def writer_evidence(app, I):
    ev = collections.defaultdict(lambda: {"probe": set(), "sign": set(), "sign_cids": []})
    C = (_load(os.path.join(app, "exploration", "controls.json"), {}) or {}).get("controls") or {}
    for hid, v in C.items():
        p = os.path.join(app, "exploration", "probe_log", hid + ".json")
        if not os.path.exists(p): continue
        r = _load(p, {}) or {}
        ch = diff_roots(r.get("s1"), r.get("s2"))
        for u in v.get("units") or ([v.get("unit")] if v.get("unit") else []): ev[u]["probe"] |= set(ch)
    for cid, d in I["direct"].items():
        c = I["cmap"].get(cid)
        if not c or c.get("distance") != "same_page": continue
        r = _load(os.path.join(app, "deps", "sign_log", cid + ".json"))
        if not r: continue
        ev[c["writer"]]["sign"] |= set(diff_roots(r.get("R0"), r.get("R1"))); ev[c["writer"]]["sign_cids"].append(cid)
    return ev


def build_attr_map(app, I, prev=None):
    prev = prev or {}
    pw = prev.get("writers") or {}
    SIG = prev.get("sig_fields") or {}
    ev = writer_evidence(app, I)
    W = sorted({c["writer"] for c in I["cands"]})
    sm_e, sm_sig, sm_meta, sm_status = {}, {}, None, {}
    try:
        import statemodel as SMD
        M_, why_ = SMD.active(app)
        if M_ is not None:
            sm_e = SMD.attr_entries(M_, W); sm_sig = SMD.sig_defaults(M_); sm_status = SMD.status_defaults(M_)
            sm_meta = {"sha": SMD.sha(M_), "writers": len(sm_e)}
        elif os.path.exists(os.path.join(app, SMD.FILE)): sm_meta = {"off": why_}
    except Exception as ex_:
        sm_meta = {"error": repr(ex_)[:200]}
    out = {}
    for w in W:
        pe = pw.get(w) or {}
        if pe.get("src") not in (None, "auto") and not pe.get("sm_gen"): e = dict(pe)
        elif w in sm_e: e = dict(sm_e[w])
        else: e = auto_entry(w, I["wg"])
        vc = str(e.get("vc") or "unknown")
        if vc.startswith("ui.") and "@" not in vc: vc = "%s@%s" % (vc, U.parse_key(w)[0])
        e["vc"] = vc; e.setdefault("side", []); e["attr"] = vc_attr(vc)
        sig = set(sig_fields_of(dict(sm_sig, **SIG) if e.get("sm_gen") else SIG, vc, (I["wg"].get(w) or {}).get("attr")))
        pr = sorted(ev[w]["probe"] & sig); sp = sorted(ev[w]["sign"] & sig)
        e["probe_sig"] = pr; e["sign_sig"] = sp
        e["receipt"] = "probe" if pr else ("same_page_sign" if sp else ("no_sig_fields" if not sig else "not_seen"))
        if vc == "unknown": e["receipt"] = "unknown_vc"
        out[w] = e
    st = collections.Counter(e["receipt"] for e in out.values())
    return {"version": VERSION, "writers": out, "sig_fields": SIG, "status": prev.get("status") or sm_status or {}, "context": prev.get("context") or {},
            "statemodel": sm_meta,
            "_meta": {"n_writers": len(out), "n_vc": len({e["vc"] for e in out.values()}), "n_attr": len({e["attr"] for e in out.values()}),
                      "by_src": dict(collections.Counter(e.get("src") for e in out.values())), "by_receipt": dict(st),
                      "ts": time.strftime("%Y-%m-%d %H:%M:%S")}}


def attr_map_sha(am):
    return sha({"writers": {w: {k: e.get(k) for k in ("vc", "side", "noop")} for w, e in (am.get("writers") or {}).items()},
                "status": am.get("status"), "context": am.get("context")})


def items_of(I, am):
    ctxc = am.get("context") or {}
    rx = ctxc.get("placement_ops", DEFAULT_PLACEMENT)
    rx = re.compile("|".join(rx) if isinstance(rx, list) else rx) if rx else None
    ap_ = ctxc.get("applies_to")
    ap_ = re.compile("|".join(ap_) if isinstance(ap_, list) else ap_) if ap_ else None
    W = am.get("writers") or {}
    out = []
    for c in I["cands"]:
        e = W.get(c["writer"]) or {}
        d = I["direct"].get(c["cid"]) or {}
        raw = str(d.get("verdict") or "") or None
        out.append({"cid": c["cid"], "writer": c["writer"], "view": c.get("reader_view"), "family": family(I["fam_of"], c.get("reader_view")),
                    "dist": c.get("distance"), "vc": e.get("vc") or "unknown", "attr": e.get("attr") or vc_attr(e.get("vc")),
                    "side": list(e.get("side") or []), "ctx": ctx_of(c, e, rx, ap_) + ("|sm:%s" % c["sm_group"] if c.get("sm_group") else ""),
                    "truth": raw if raw in CLEAN else None, "raw": raw,
                    "receipt": e.get("receipt")})
    return out


def kfact(it, vc=None): return (vc or it["vc"], it["family"], it["dist"], it["ctx"])
def kattr(it, vc=None): return (vc_attr(vc) if vc else it["attr"], it["family"], it["dist"], it["ctx"])
def kstr(k): return " | ".join(map(str, k))


def status_guard(am, it, vc=None):
    st = am.get("status") or {}
    a = vc_attr(vc) if vc else it["attr"]
    if a.split("@")[0] not in set(st.get("attrs") or []): return False
    return it["family"] in set(st.get("families") or []) or it["view"] in set(st.get("views") or [])


def pools(items):
    P = {"fact": collections.defaultdict(list), "attr": collections.defaultdict(list)}
    for it in items:
        if it["truth"] is None: continue
        P["fact"][kfact(it)].append(it); P["attr"][kattr(it)].append(it)
    return P


def state_of(pool, k, excl_writer=None):
    by_w = collections.defaultdict(set); rep = {}
    for x in pool:
        if x["writer"] == excl_writer: continue
        by_w[x["writer"]].add(x["truth"]); rep.setdefault(x["writer"], x["cid"])
    if not by_w: return "empty", 0, []
    vals = set().union(*by_w.values())
    reps = [rep[w] for w in sorted(by_w)]
    if len(vals) > 1: return "mixed", len(by_w), reps
    if len(by_w) < k: return "short", len(by_w), reps
    return vals.pop(), len(by_w), reps


def mixed_attrs(P, k):
    n = collections.Counter()
    for key, pool in P["fact"].items():
        if state_of(pool, k)[0] == "mixed": n[vc_attr(key[0])] += 1
    return {a for a, m in n.items() if m >= 2}


def predict_member(it, P, k, am, expanded, no_bo, excl_writer=None, nw=None):
    kf = kfact(it)
    fp = P["fact"].get(kf) or []
    ke = lambda key: max(1, min(k, (nw or {}).get(key, k)))
    st, n, reps = state_of(fp, ke(kf), excl_writer)
    out = {"cell": kstr(kf)}
    if kstr(kf) in expanded or st == "mixed":
        own = {x["truth"] for x in fp if x["writer"] == it["writer"]}
        if len(own) == 1:
            out.update(pred=own.pop(), level="writer", reps=[x["cid"] for x in fp if x["writer"] == it["writer"]][:3], need=None)
        else: out.update(pred=None, level=None, reps=reps, need=("expand", kf, 1))
    elif st in CLEAN:
        out.update(pred=st, level="fact", reps=reps, need=None)
    else:
        guard = status_guard(am, it)
        got = None
        if not guard and it["attr"] not in no_bo:
            ka = kattr(it)
            sa, na, ra = state_of(P["attr"].get(ka) or [], ke(ka), excl_writer)
            if sa in CLEAN and kstr(ka) not in expanded: got = {"pred": sa, "level": "attr", "reps": ra, "need": None, "cell_attr": kstr(ka)}
        if got: out.update(got)
        else: out.update(pred=None, level=None, reps=reps, need=("status_rep" if guard else "cell_rep", kf, max(1, ke(kf) - n)))
    side = []
    for sv in it.get("side") or []:
        ks = kfact(it, sv)
        ss, sn, sr = state_of(P["fact"].get(ks) or [], ke(ks), excl_writer)
        side.append({"vc": sv, "cell": kstr(ks), "state": ss, "reps": sr})
        if ss == "dep" and kstr(ks) not in expanded:
            out.update(pred="dep", level=(out.get("level") or "side") + "+side", need=None)
            out["reps"] = list(dict.fromkeys(list(out.get("reps") or []) + list(sr)))
    if side: out["side"] = side
    return out


def holdout(items, am, k, draws=200, seed=0):
    rng = random.Random(seed)
    lab = [x for x in items if x["truth"] in CLEAN]
    P = pools(lab)
    def draw(pool, w_ex):
        by_w = collections.defaultdict(list)
        for x in pool:
            if x["writer"] != w_ex: by_w[x["writer"]].append(x["truth"])
        if len(by_w) < k: return None
        ws = sorted(by_w); rng.shuffle(ws)
        vs = {rng.choice(by_w[w]) for w in ws[:k]}
        return vs.pop() if len(vs) == 1 else "expand"
    rows = []; fam = collections.defaultdict(collections.Counter); per = {}
    for it in lab:
        guard = status_guard(am, it)
        cnt = collections.Counter()
        for _ in range(draws):
            p = draw(P["fact"].get(kfact(it)) or [], it["writer"])
            if p is None and not guard: p = draw(P["attr"].get(kattr(it)) or [], it["writer"])
            if p in (None, "no_dep", "expand"):
                for sv in it.get("side") or []:
                    if draw(P["fact"].get(kfact(it, sv)) or [], it["writer"]) == "dep": p = "dep"; break
            cnt[p or "none"] += 1
        per[it["cid"]] = {x: n / draws for x, n in cnt.items()}
        for p, n in cnt.items():
            w = n / draws
            rows.append((p, it["truth"], w))
            if p in CLEAN: fam[it["family"]]["pred"] += w; fam[it["family"]]["ok"] += w * (p == it["truth"])
    m = collections.Counter()
    for p, t, w in rows:
        m["n"] += w
        if p in CLEAN:
            m["pred"] += w; m["ok"] += w * (p == t)
            m["tp"] += w * (p == "dep" and t == "dep"); m["fp"] += w * (p == "dep" and t == "no_dep"); m["fn"] += w * (p == "no_dep" and t == "dep")
        else: m[p] += w
    r = {"n_items": len(lab), "n_dep": sum(1 for x in lab if x["truth"] == "dep"), "k": k, "draws": draws,
         "predicted": round(m["pred"], 1), "coverage": round(m["pred"] / m["n"], 3) if m["n"] else None,
         "accuracy": round(m["ok"] / m["pred"], 4) if m["pred"] else None,
         "precision": round(m["tp"] / (m["tp"] + m["fp"]), 3) if (m["tp"] + m["fp"]) else None,
         "recall": round(m["tp"] / (m["tp"] + m["fn"]), 3) if (m["tp"] + m["fn"]) else None,
         "expand_rate": round(m["expand"] / m["n"], 3) if m["n"] else None, "none_rate": round(m["none"] / m["n"], 3) if m["n"] else None,
         "by_family": {f: {"predicted": round(c["pred"], 1), "accuracy": round(c["ok"] / c["pred"], 3) if c["pred"] else None} for f, c in sorted(fam.items())}}
    return r, per


DONE_REAL = ("signed", "no_dep", "waived", "absent", "shallow_sampled")
S1_UNSURE = ("not_seen", "unknown_vc")


def classes_sha(classes):
    return sha({k: sorted(v.get("members") or []) for k, v in (classes or {}).items() if not k.startswith("_")})


def _strength_index(classes):
    idx = {}
    for k, v in classes.items():
        if k.startswith("_"): continue
        for i, m in enumerate(v.get("order") or v.get("members") or []): idx.setdefault(m, i)
    return idx


def audit_priority(res, it):
    s = 0
    lv = str(res.get("level") or "")
    if lv.startswith("attr"): s += 4
    if "side" in lv: s += 2
    if it["dist"] in ("reload", "restart"): s += 1
    s += 1.0 / max(1, len(res.get("reps") or []))
    return s


def plan(app, I, am, cfg, enabled, reason, prev_av=None, now=None):
    now = now or time.strftime("%Y-%m-%d %H:%M:%S")
    prev_av = prev_av or {}
    k = cfg["k"]
    items = items_of(I, am); imap = {x["cid"]: x for x in items}
    P = pools(items)
    nw = collections.defaultdict(set)
    for it in items: nw[kfact(it)].add(it["writer"]); nw[kattr(it)].add(it["writer"])
    nw = {key: len(v) for key, v in nw.items()}
    for key in list(nw):
        if "|sm:" in str(key[-1]): nw[key] = 1
    st0 = prev_av.get("state") or {}
    expanded = dict(st0.get("expanded") or {})
    audits = {c: dict(a) for c, a in (st0.get("audits") or {}).items()}
    fam = collections.defaultdict(lambda: {"audits": 0, "judged": 0, "agree": 0, "fault": 0, "pending": 0})
    for cid, a in audits.items():
        it = imap.get(cid); raw = (it or {}).get("raw")
        f = fam[a.get("family") or (it or {}).get("family")]; f["audits"] += 1
        if raw is None: a["status"] = "pending"; f["pending"] += 1; continue
        if raw not in CLEAN: a["status"] = "fault"; a["verdict"] = raw; f["fault"] += 1; continue
        a["verdict"] = raw; f["judged"] += 1
        if raw == a.get("predicted"): a["status"] = "agree"; f["agree"] += 1
        else:
            a["status"] = "disagree"
            for ck in [a.get("cell")] + ([a["cell_attr"]] if a.get("cell_attr") else []):
                if ck: expanded.setdefault(ck, {"reason": "audit_disagree", "cid": cid, "ts": now})
    fallback = set()
    for fid, f in fam.items():
        f["accuracy"] = round(f["agree"] / f["judged"], 3) if f["judged"] else None
        f["fallback"] = f["judged"] > 0 and f["accuracy"] < THRESH["family_audit_min"]
        if f["fallback"]: fallback.add(fid)
    for key, pool in P["fact"].items():
        s, n, reps = state_of(pool, k)
        if s == "mixed": expanded.setdefault(kstr(key), {"reason": "rep_disagree", "reps": reps, "ts": now})
    no_bo = mixed_attrs(P, k)
    W = am.get("writers") or {}
    classes = I["classes"]; kv = (I["V"].get("classes") or {})
    sidx = _strength_index(classes)
    cplan, needs, s1_need = {}, collections.defaultdict(lambda: {"need": 0, "members": set()}), collections.defaultdict(set)
    for kid in sorted(x for x in classes if not x.startswith("_")):
        c = classes[kid]; v = (kv.get(kid) or {}).get("verdict")
        if (kv.get(kid) or {}).get("mode") == "factorized": v = None
        if c.get("status") == "shallow_sampled" or v in DONE_REAL: continue
        if not enabled: cplan[kid] = {"state": "class", "why": reason}; continue
        mem = [m for m in c.get("members") or [] if m in imap]
        fams = {imap[m]["family"] for m in mem}
        if fams & fallback: cplan[kid] = {"state": "class", "why": "family_fallback:" + ",".join(sorted(fams & fallback))}; continue
        res_m, waiting, why_cls = {}, [], None
        for m in mem:
            it = imap[m]
            if it["raw"] is not None:
                if it["raw"] == "absent": continue
                res_m[m] = {"pred": "dep" if it["raw"] in POS else "no_dep", "level": "direct", "raw": it["raw"]}; continue
            rc = (W.get(it["writer"]) or {}).get("receipt")
            if rc in S1_UNSURE:
                tried = any(x["writer"] == it["writer"] and x["raw"] is not None and x["dist"] == "same_page" for x in items)
                if tried or rc == "unknown_vc": why_cls = "s1_unconfirmed:" + it["writer"]; break
                s1_need[it["writer"]].add(m); waiting.append(m); continue
            r = predict_member(it, P, k, am, expanded, no_bo, nw=nw)
            res_m[m] = r
            if r["need"]:
                kind, kf, n = r["need"]
                if kind == "expand":
                    needs[("expand", kstr(kf), it["writer"])]["need"] = 1; needs[("expand", kstr(kf), it["writer"])]["members"].add(m)
                else:
                    nd = needs[(kind, kstr(kf), None)]; nd["need"] = max(nd["need"], n); nd["members"].add(m); nd["key"] = kf
                waiting.append(m)
        if why_cls: cplan[kid] = {"state": "class", "why": why_cls}; continue
        real_dep = [m for m, r in res_m.items() if r.get("level") == "direct" and r["pred"] == "dep"]
        pred_dep = [m for m, r in res_m.items() if r.get("pred") == "dep"]
        if real_dep: cplan[kid] = {"state": "real_signed", "by": real_dep[:3], "members": res_m}
        elif pred_dep: cplan[kid] = {"state": "predicted", "predicted": "dep", "members": res_m}
        elif waiting: cplan[kid] = {"state": "waiting", "waiting": sorted(waiting), "members": res_m}
        elif res_m and all(r.get("level") == "direct" for r in res_m.values()): cplan[kid] = {"state": "real_no_dep", "members": res_m}
        elif res_m: cplan[kid] = {"state": "predicted", "predicted": "no_dep", "members": res_m}
        else: cplan[kid] = {"state": "class", "why": "no_members"}
    sl = {}
    def add(cid, kind, **kw):
        e = sl.setdefault(cid, {"cid": cid, "kinds": [], "writer": I["cmap"][cid]["writer"], "reader_view": I["cmap"][cid].get("reader_view")})
        if kind not in e["kinds"]: e["kinds"].append(kind)
        for a, b in kw.items(): e.setdefault(a, b)
    by_cell = collections.defaultdict(list)
    for it in items:
        if it["raw"] is None: by_cell[kstr(kfact(it))].append(it)
    status_cells = []
    for (kind, ks, wr), nd in sorted(needs.items(), key=lambda x: (x[0][0], x[0][1], str(x[0][2]))):
        if kind == "expand":
            m = sorted(nd["members"], key=lambda x: (sidx.get(x, 99), x))[0]; add(m, "expand", cell=ks); continue
        have = {x["writer"] for x in P["fact"].get(nd["key"]) or []}
        pool = sorted(by_cell.get(ks) or [], key=lambda x: (x["cid"] not in nd["members"], sidx.get(x["cid"], 99), x["cid"]))
        got, ws = [], set()
        for x in pool:
            if x["writer"] in have or x["writer"] in ws: continue
            ws.add(x["writer"]); got.append(x["cid"]); add(x["cid"], kind, cell=ks)
            if len(got) >= nd["need"]: break
        if kind == "status_rep": status_cells.append({"cell": ks, "need": nd["need"], "have": len(have), "pick": got})
    status_reps = []
    stc = am.get("status") or {}
    s_views = sorted(set(stc.get("views") or []) | {v for v, f in I["fam_of"].items() if f in set(stc.get("families") or [])})
    s_vcs = sorted({it["vc"] for it in items if it["attr"].split("@")[0] in set(stc.get("attrs") or [])})
    capped = [c for c in _jsonl(os.path.join(app, "deps", "cap_skipped.jsonl")) if c.get("cid") and c.get("writer") in W]
    restore = []
    for vc in s_vcs:
        for view in s_views:
            f = family(I["fam_of"], view)
            have = sorted({x["writer"] for x in items if x["vc"] == vc and x["view"] == view and x["truth"] in CLEAN})
            row = {"vc": vc, "view": view, "family": f, "have_writers": have, "pick": None, "src": None}
            if not have:
                un = sorted([x for x in items if x["vc"] == vc and x["view"] == view and x["raw"] is None], key=lambda x: (sidx.get(x["cid"], 99), x["cid"]))
                if un:
                    row.update(pick=un[0]["cid"], src="candidates")
                    if enabled: add(un[0]["cid"], "status_rep", cell=kstr(kfact(un[0])))
                else:
                    cp = sorted([c for c in capped if (W.get(c["writer"]) or {}).get("vc") == vc and c.get("reader_view") == view],
                                key=lambda c: (len(steps(c, "setup")) + len(steps(c, "read")), c["cid"]))
                    if cp:
                        row.update(pick=cp[0]["cid"], src="cap_skipped")
                        if enabled: restore.append(cp[0])
                    else: row["src"] = "none"
            status_reps.append(row)
    for w, ms in sorted(s1_need.items()):
        cs = sorted([x for x in items if x["writer"] == w and x["raw"] is None],
                    key=lambda x: (x["dist"] != "same_page", x["cid"] not in ms, sidx.get(x["cid"], 99), x["cid"]))
        if cs: add(cs[0]["cid"], "s1_confirm", cell=kstr(kfact(cs[0])))
    pred_cls = sorted(k_ for k_, p in cplan.items() if p["state"] == "predicted")
    need_a = math.ceil(len(pred_cls) / max(1, int(cfg["audit_every"]))) if pred_cls else 0
    for cid in [c for c, a in audits.items() if a.get("status") == "pending" and a.get("class_id") not in pred_cls]: audits.pop(cid)
    have_a = {a.get("class_id") for a in audits.values()}
    cand_a = []
    for kid in pred_cls:
        if kid in have_a: continue
        for m, r in cplan[kid]["members"].items():
            if r.get("level") in (None, "direct") or r.get("pred") is None: continue
            cand_a.append((-audit_priority(r, imap[m]), kid, m, r))
    cand_a.sort(key=lambda x: (x[0], x[1], x[2]))
    used = set()
    for pr, kid, m, r in cand_a:
        if len(audits) >= need_a: break
        if kid in used: continue
        used.add(kid)
        audits[m] = {"class_id": kid, "cell": r.get("cell"), "cell_attr": r.get("cell_attr"), "predicted": r["pred"], "level": r.get("level"),
                     "family": imap[m]["family"], "status": "pending", "ts": now}
    for cid, a in audits.items():
        if a.get("status") == "pending" and imap.get(cid, {}).get("raw") is None: add(cid, "audit", cell=a.get("cell"))
    cells = {}
    for lv in ("fact", "attr"):
        for key, pool in sorted(P[lv].items(), key=lambda x: kstr(x[0])):
            s, n, reps = state_of(pool, k)
            cells[lv + ":" + kstr(key)] = {"level": lv, "key": list(key), "state": s, "writers": n, "reps": reps[:6],
                                           "n_dep": sum(1 for x in pool if x["truth"] == "dep"), "n_no_dep": sum(1 for x in pool if x["truth"] == "no_dep"),
                                           "expanded": (expanded.get(kstr(key)) or {}).get("reason")}
    state = {"expanded": expanded, "audits": audits}
    status = {"cells": status_cells, "coverage": status_reps, "restore": [c["cid"] for c in restore], "_restore_rows": restore}
    return cplan, sorted(sl.values(), key=lambda e: (e["kinds"][0], e["cid"])), state, {f: dict(v) for f, v in fam.items()}, cells, status, sorted(no_bo)


def run(app, write=True, write_verdicts=True, override=None, now=None):
    app = os.path.abspath(app); dd = os.path.join(app, "deps")
    now = now or time.strftime("%Y-%m-%d %H:%M:%S")
    cfg = config(app, override)
    I = load_inputs(app)
    am = build_attr_map(app, I, _load(os.path.join(dd, "attr_map.json"), {}) or {})
    prev_av = _load(os.path.join(dd, "attr_view.json"), {}) or {}
    items = items_of(I, am)
    ho, _ = holdout(items, am, cfg["k"], int(cfg["draws"]), int(cfg["seed"]))
    on = mode_on(app); thr = holdout_min(cfg["k"])
    if not on: enabled, reason = False, "deps_mode 未开(%s:%s)" % mode_src(app)[::-1]
    elif not ho.get("predicted") or ho["predicted"] < float(cfg["holdout_min_items"]):
        enabled, reason = False, "留出验证样本不足:可预测 %s 条 < %s(干净已签 %d 条)→ 退回按类签" % (ho.get("predicted"), cfg["holdout_min_items"], ho["n_items"])
    elif ho["accuracy"] < thr:
        enabled, reason = False, "留出验证吻合率 %.1f%% < %.0f%%(k=%d)→ 不启用两段式,退回按类签" % (100 * ho["accuracy"], 100 * thr, cfg["k"])
    else: enabled, reason = True, "留出验证吻合率 %.1f%% ≥ %.0f%%(k=%d,覆盖 %.0f%%)" % (100 * ho["accuracy"], 100 * thr, cfg["k"], 100 * (ho["coverage"] or 0))
    cplan, sl, state, fam, cells, status_reps, no_bo = plan(app, I, am, cfg, enabled, reason, prev_av if enabled else {}, now)
    import scale as SC
    scfg = SC.config(app)
    (rpc, rpc_src), (trip, trip_src) = SC.measured(app, scfg)
    nv, nv_src = SC.n_vms(app, scfg)
    n_cls = collections.Counter(p["state"] for p in cplan.values())
    class_mode = [k_ for k_, p in cplan.items() if p["state"] == "class"]
    prior = I["direct"]
    est_class = sum(SC.est_signs(I["classes"][k_], prior) for k_ in class_mode)
    restore_rows = status_reps.pop("_restore_rows", [])
    n_sign = len(sl) + est_class + len(status_reps["restore"])
    cost = {"sign_list": len(sl), "status_restore": len(status_reps["restore"]), "by_kind": dict(collections.Counter(x for e in sl for x in e["kinds"][:1])),
            "class_mode_classes": len(class_mode), "class_mode_signs": est_class, "total_signs": n_sign,
            "runs_per_cand": round(rpc, 2), "trip_sec": round(trip, 1), "vms": nv,
            "est_hours": round(n_sign * rpc * trip / max(1, nv) / 3600.0, 2), "src": {"runs": rpc_src, "trip": trip_src, "vms": nv_src}}
    pend_now = [k_ for k_, v in I["classes"].items() if not k_.startswith("_") and I["classes"][k_].get("status") != "shallow_sampled"
                and ((I["V"].get("classes") or {}).get(k_) or {}).get("verdict") not in DONE_REAL]
    cost["baseline_classes_pending"] = len(pend_now)
    cost["baseline_signs"] = sum(SC.est_signs(I["classes"][k_], prior) for k_ in pend_now)
    cost["baseline_hours"] = round(cost["baseline_signs"] * rpc * trip / max(1, nv) / 3600.0, 2)
    av = {"version": VERSION, "deps_mode": "factorized" if on else None, "deps_mode_src": mode_src(app)[1], "enabled": enabled, "reason": reason, "k": cfg["k"],
          "thresholds": dict(THRESH), "holdout": ho, "attr_map_sha": attr_map_sha(am), "classes_sha": classes_sha(I["classes"]),
          "n_direct_clean": sum(1 for x in items if x["truth"]), "classes": {k_: {x: y for x, y in p.items() if x != "members"} for k_, p in cplan.items()},
          "class_states": dict(n_cls), "sign_list": sl, "status_reps": status_reps, "no_backoff_attrs": no_bo, "families": fam,
          "fallback_families": sorted(f for f, v in fam.items() if v.get("fallback")), "state": state, "cost": cost, "cells": cells, "ts": now}
    av["_restore_rows"] = restore_rows
    if write and prev_av.get("ts"):
        try:
            import breaker as BR
            br = BR.scan(app, BR.parse_ts(prev_av["ts"]), write=True, source="factorize")
            av["breaker"] = {"n": br["whole"]["n"], "n_err": br["whole"]["n_err"], "rate": br["whole"]["rate"], "tripped": br["tripped"], "scope": br.get("scope")}
            if br["tripped"]: av["_breaker_text"] = BR.render_state(BR.state(app))
        except Exception as e:
            av["breaker"] = {"error": repr(e)[:200]}
    if write:
        json.dump(am, open(os.path.join(dd, "attr_map.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({k: v for k, v in av.items() if not k.startswith("_")}, open(os.path.join(dd, "attr_view.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if write_verdicts: apply_verdicts(app, I, am, av, cplan)
    av["_plan"] = cplan
    return av


def apply_verdicts(app, I, am, av, cplan):
    dd = os.path.join(app, "deps"); vp = os.path.join(dd, "verdicts.json")
    lock = os.path.join(app, "logs", "record.lock")
    if os.path.exists(lock):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and pid != os.getpid() and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive:
            print("factorize: 签收进行中(pid %d),不写 verdicts.json(签完再跑)" % pid); return False
    V = _load(vp, {}) or {}
    V.setdefault("candidates", {}); V.setdefault("classes", {})
    for k_, v in list(V["classes"].items()):
        if v.get("mode") == "factorized" and (v.get("verdict") in PRED_V or v.get("predicted_run")):
            V["classes"][k_] = {"verdict": "pending", "by": [], "tried": [], "reason": "factorize_reset"}
    for cid, v in list(V["candidates"].items()):
        if str(v.get("verdict") or "").startswith("inferred:predicted"): V["candidates"][cid] = {"verdict": "inferred:pending", "runs": 0, "receipts": [], "class_id": v.get("class_id")}
    ams = av["attr_map_sha"]
    for k_, p in cplan.items():
        mem = p.get("members") or {}
        if p["state"] == "predicted":
            vv = "predicted_" + p["predicted"]
            basis = {m: {x: r.get(x) for x in ("pred", "level", "cell", "cell_attr", "reps", "raw") if r.get(x) is not None} for m, r in mem.items()}
            V["classes"][k_] = {"verdict": vv, "predicted": p["predicted"], "mode": "factorized", "by": [], "tried": [], "basis": basis,
                                "attr_map_sha": ams, "ts": av["ts"]}
            for m, r in mem.items():
                if r.get("level") == "direct": continue
                V["candidates"][m] = {"verdict": "inferred:predicted_" + (r.get("pred") or p["predicted"]), "runs": 0, "receipts": [], "class_id": k_,
                                      "by": list(r.get("reps") or []), "predicted": True, "cell": r.get("cell"), "level": r.get("level")}
        elif p["state"] == "real_signed":
            V["classes"][k_] = {"verdict": "signed", "by": p["by"], "tried": p["by"], "mode": "factorized", "predicted_run": True, "reason": "member_signed_dep"}
            for m, r in mem.items():
                if r.get("level") == "direct": continue
                if r.get("pred") in CLEAN:
                    V["candidates"][m] = {"verdict": "inferred:predicted_" + r["pred"], "runs": 0, "receipts": [], "class_id": k_, "by": list(r.get("reps") or []),
                                          "predicted": True, "cell": r.get("cell"), "level": r.get("level")}
                else: V["candidates"][m] = {"verdict": "inferred:signed", "runs": 0, "receipts": [], "class_id": k_, "by": p["by"]}
        elif p["state"] == "real_no_dep":
            V["classes"][k_] = {"verdict": "no_dep", "by": [], "tried": sorted(mem), "mode": "factorized", "predicted_run": True, "reason": "all_members_signed"}
    V.setdefault("_meta", {})["factorize"] = {"ts": av["ts"], "enabled": av["enabled"], "attr_map_sha": ams, "class_states": av["class_states"]}
    try: json.dump(_load(vp, {}) or {}, open(os.path.join(dd, "verdicts.pre_factorize.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception: pass
    json.dump(V, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return True


def active(app, classes=None):
    if not mode_on(app): return None, "deps_mode 未开(%s:%s)" % mode_src(app)[::-1]
    av = _load(os.path.join(app, "deps", "attr_view.json"))
    if not av: return None, "deps_mode=factorized 但没有 deps/attr_view.json(先 montage-forge deps factorize)"
    if not av.get("enabled"): return None, av.get("reason") or "留出验证未过"
    classes = classes if classes is not None else (_load(os.path.join(app, "deps", "classes.json"), {}) or {})
    if av.get("classes_sha") != classes_sha(classes): return None, "classes.json 在 factorize 之后改过(重跑 montage-forge deps factorize)"
    am = _load(os.path.join(app, "deps", "attr_map.json"), {}) or {}
    if av.get("attr_map_sha") != attr_map_sha(am): return None, "attr_map.json 在 factorize 之后改过(第 1 段改动要重算:重跑 montage-forge deps factorize)"
    return av, None


def render(av):
    ho = av["holdout"]; c = av["cost"]
    L = ["两段式签收(%s):%s;%s" % ("启用" if av["enabled"] else "未启用", av["deps_mode"] or "deps_mode 未开", av["reason"])]
    L.append("  留出验证:干净已签 %d 条(dep %d),k=%d,覆盖 %s,吻合 %s,精确 %s,召回 %s,展开 %s" % (
        ho["n_items"], ho["n_dep"], ho["k"], ho["coverage"], ho["accuracy"], ho["precision"], ho["recall"], ho["expand_rate"]))
    L.append("  类状态:%s" % json.dumps(av["class_states"], ensure_ascii=False))
    L.append("  签收清单 %d 条(%s)+ 状态页补候选 %d 条;按类签 %d 类 / %d 条;合计 %d 条 × %.2f 趟 × %.0f s ÷ %d VM = %.2f h(现行按类签:未结论 %d 类 / %d 条 / %.2f h)" % (
        c["sign_list"], json.dumps(c["by_kind"], ensure_ascii=False), c["status_restore"], c["class_mode_classes"], c["class_mode_signs"], c["total_signs"],
        c["runs_per_cand"], c["trip_sec"], c["vms"], c["est_hours"], c["baseline_classes_pending"], c["baseline_signs"], c["baseline_hours"]))
    sr = av.get("status_reps") or {}
    cov = sr.get("coverage") or []
    if cov:
        L.append("  状态专用页覆盖:状态取值类 × 状态页 %d 格,已有代表 %d,要补签 %d(从未签候选 %d、从封顶剔除里放回 %d、无候选 %d)" % (
            len(cov), sum(1 for r in cov if r["have_writers"]), sum(1 for r in cov if not r["have_writers"]),
            sum(1 for r in cov if r["src"] == "candidates"), sum(1 for r in cov if r["src"] == "cap_skipped"), sum(1 for r in cov if r["src"] == "none")))
        if sr.get("restore"): L.append("  [要先放回] montage-forge deps factorize --restore-status 把 %d 条状态页代表从 cap_skipped 放回 candidates.jsonl,再 montage-forge deps classes / factorize" % len(sr["restore"]))
    if av.get("fallback_families"): L.append("  [护栏] 抽检 <90%% 退回按类签的读者族:%s" % av["fallback_families"])
    ex = av["state"]["expanded"]
    if ex: L.append("  展开格 %d 个(%s)" % (len(ex), json.dumps(dict(collections.Counter(v.get("reason") for v in ex.values())), ensure_ascii=False)))
    return "\n".join(L)


COLDSTART_MIN = 30
COLDSTART_FRAC = 0.10


def _pending_classes(I):
    kv = I["V"].get("classes") or {}
    out = []
    for kid in sorted(x for x in I["classes"] if not x.startswith("_")):
        c = I["classes"][kid]; v = (kv.get(kid) or {})
        if c.get("status") == "shallow_sampled": continue
        vv = v.get("verdict")
        if v.get("mode") == "factorized": vv = None
        if vv in DONE_REAL: continue
        out.append(kid)
    return out


def coldstart_plan(I, am, pend):
    items = {x["cid"]: x for x in items_of(I, am)}
    cells = collections.OrderedDict()
    for kid in pend:
        c = I["classes"][kid]
        order = list(c.get("order") or c.get("members") or [])
        rep = next((m for m in order if m in items), None)
        if rep is None: continue
        it = items[rep]
        cells.setdefault((it["attr"], it["family"]), []).append((kid, rep))
    cap = max(COLDSTART_MIN, int(math.ceil(COLDSTART_FRAC * len(pend))))
    ranked = sorted(cells.items(), key=lambda kv_: (-len(kv_[1]), kstr(kv_[0])))
    picks = [{"cell": kstr(k_), "class": v[0][0], "cid": v[0][1], "n_classes": len(v)} for k_, v in ranked[:cap]]
    return {"cap": cap, "cells": len(cells), "picks": picks, "uncovered_cells": max(0, len(cells) - cap)}


def auto_trial(app, write=True, override=None, now=None):
    app = os.path.abspath(app); dd = os.path.join(app, "deps")
    now = now or time.strftime("%Y-%m-%d %H:%M:%S")
    cfg = config(app, override)
    I = load_inputs(app)
    am = build_attr_map(app, I, _load(os.path.join(dd, "attr_map.json"), {}) or {})
    items = items_of(I, am)
    ho, _ = holdout(items, am, cfg["k"], int(cfg["draws"]), int(cfg["seed"]))
    thr = holdout_min(cfg["k"]); mn = float(cfg["holdout_min_items"])
    enough = bool(ho.get("predicted")) and ho["predicted"] >= mn
    passed = enough and (ho.get("accuracy") or 0) >= thr
    pend = _pending_classes(I)
    prev = auto_state(app)
    exp = explicit_mode(app)
    cs = None
    prev_cs = [p["cid"] for p in ((prev.get("coldstart") or {}).get("picks") or [])]
    cs_done = bool(prev_cs) and all(I["direct"].get(c) for c in prev_cs)
    hs = "留出验证 k=%d:可预测 %s 条(干净已签 %d),吻合 %s" % (cfg["k"], ho.get("predicted"), ho["n_items"],
                                                           ("%.1f%%" % (100 * ho["accuracy"])) if ho.get("accuracy") is not None else "-")
    if passed:
        would, why = "factorized", "过线(吻合 ≥ %.0f%%、可预测 ≥ %d)" % (100 * thr, mn)
    elif enough:
        would, why = "class", "吻合 %.1f%% < %.0f%% → 按类签" % (100 * (ho.get("accuracy") or 0), 100 * thr)
    elif not pend:
        would, why = "class", "样本不足(可预测 %s < %d),但没有未结论的待签类,不需要冷启动 → 按类签" % (ho.get("predicted"), mn)
    elif cs_done:
        would, why = "class", "冷启动代表 %d 条已签完,样本仍不足(可预测 %s < %d)→ 按类签" % (len(prev_cs), ho.get("predicted"), mn)
    elif len(pend) <= max(COLDSTART_MIN, int(math.ceil(COLDSTART_FRAC * len(pend)))):
        would, why = "class", "样本不足(可预测 %s < %d),未结论待签类只有 %d 个(≤ 冷启动上限),冷启动等于全签 → 直接按类签" % (ho.get("predicted"), mn, len(pend))
    else:
        cs = coldstart_plan(I, am, pend)
        would, why = "coldstart", "样本不足(可预测 %s < %d)→ 冷启动:先按类签 %d 个代表类(每个 实体.属性 × 读者族 格 1 个,上限 %d;格 %d 个%s),签完重跑留出验证" % (
            ho.get("predicted"), mn, len(cs["picks"]), cs["cap"], cs["cells"], (",%d 格超上限未覆盖" % cs["uncovered_cells"]) if cs["uncovered_cells"] else "")
    if exp == "class": mode, src, why2 = "class", "explicit", "tier_config 显式 deps_mode=class(自动试启结论:%s,%s)" % (would, why)
    elif exp == "factorized": mode, src, why2 = "factorized", "explicit", "tier_config 显式 deps_mode=factorized(自动试启结论:%s,%s;是否生效仍看留出验证)" % (would, why)
    else: mode, src, why2 = would, "auto", why
    res = {"version": VERSION, "ts": now, "mode": would if exp is None else mode, "src": src, "would": would, "explicit": exp, "reason": why2, "holdout_line": hs,
           "holdout": {x: ho.get(x) for x in ("n_items", "n_dep", "k", "predicted", "coverage", "accuracy", "precision", "recall", "expand_rate")},
           "thresholds": {"accuracy": thr, "min_items": mn}, "pending_classes": len(pend), "classes_sha": classes_sha(I["classes"]),
           "attr_map_src": (am.get("_meta") or {}).get("by_src"), "coldstart": cs,
           "coldstart_prev": {"cids": prev_cs, "done": cs_done} if prev_cs else None}
    res["progress_line"] = "%s 依赖签收方式:%s(%s)—— %s;%s" % (now, {"factorized": "两段式 factorized", "class": "按类签", "coldstart": "冷启动(先按类签代表再定)"}[res["mode"]],
                                                         {"explicit": "tier_config 显式", "auto": "montage-forge deps classes 后自动试启", "default": "缺省"}[src], why2, hs)
    if write:
        os.makedirs(dd, exist_ok=True)
        json.dump(res, open(os.path.join(dd, AUTO_FILE), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        pp = os.path.join(app, "logs", "PROGRESS.md")
        if os.path.exists(pp) and (prev.get("mode"), prev.get("src"), prev.get("would")) != (res["mode"], res["src"], res["would"]):
            with open(pp, "a", encoding="utf-8") as f: f.write("\n- [deps_mode] " + res["progress_line"] + "\n")
    return res


def coldstart_cids(app):
    a = auto_state(app)
    if a.get("mode") != "coldstart": return []
    return [p["cid"] for p in ((a.get("coldstart") or {}).get("picks") or [])]


def render_auto(r):
    L = ["依赖签收方式(自动试启):%s【%s】—— %s" % ({"factorized": "两段式", "class": "按类签", "coldstart": "冷启动"}[r["mode"]], r["src"], r["reason"]),
         "  " + r["holdout_line"] + ";未结论待签类 %d" % r["pending_classes"]]
    if r["mode"] == "factorized" and r["src"] == "auto": L.append("  → 下一步 montage-forge deps factorize(写 attr_map / attr_view / 预测),再 montage-forge deps sign;不想用两段式:tier_config 写 \"deps_mode\": \"class\"")
    if r["mode"] == "coldstart": L.append("  → 下一步 montage-forge deps sign --coldstart --mech … --endpoint …(只签 %d 个代表类;签完自动重跑留出验证)" % len((r.get("coldstart") or {}).get("picks") or []))
    return "\n".join(L)


def restore_status(app):
    app = os.path.abspath(app); dd = os.path.join(app, "deps")
    av = run(app, write=False)
    rows = av.get("_restore_rows") or []
    if not rows: print("factorize --restore-status:没有要放回的候选"); return 0
    cp = os.path.join(dd, "candidates.jsonl"); kp = os.path.join(dd, "cap_skipped.jsonl")
    ts = time.strftime("%Y%m%d_%H%M%S")
    import shutil
    shutil.copy(cp, os.path.join(dd, "candidates.pre_status_%s.jsonl" % ts)); shutil.copy(kp, os.path.join(dd, "cap_skipped.pre_status_%s.jsonl" % ts))
    ids = {c["cid"] for c in rows}
    with open(cp, "a", encoding="utf-8") as f:
        for c in rows:
            c = {k: v for k, v in c.items() if k != "cap"}; c["sources"] = sorted(set(c.get("sources") or []) | {"status_rep"})
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    left = [c for c in _jsonl(kp) if c.get("cid") not in ids]
    with open(kp, "w", encoding="utf-8") as f:
        for c in left: f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print("factorize --restore-status:放回 %d 条(备份 *.pre_status_%s.jsonl);下一步 montage-forge deps classes → montage-forge deps factorize" % (len(rows), ts))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="两段式依赖签收:第 1 段写端 → 取值类,第 2 段取值类 × 读者族 → 读视图;预测 + 只签缺口")
    ap.add_argument("--app", default=".")
    ap.add_argument("--report", action="store_true", help="只算不写(deps_mode 没开也能看留出验证)")
    ap.add_argument("--no-write-verdicts", action="store_true", help="写 attr_map / attr_view,不动 verdicts.json")
    ap.add_argument("--k", type=int, default=None); ap.add_argument("--json", action="store_true")
    ap.add_argument("--restore-status", action="store_true",
                    help="把状态专用页缺的代表从 deps/cap_skipped.jsonl 放回 candidates.jsonl(sources 加 status_rep,备份原文件);之后 montage-forge deps classes → montage-forge deps factorize")
    ap.add_argument("--shards", type=int, default=0, help="把 attr_view.json 的签收清单分成 N 批打印(供 --only 分批签收)")
    ap.add_argument("--multi-read-groups", action="store_true", help="--shards 时同写端组放同一份(一写多读)")
    ap.add_argument("--auto", action="store_true", help="只做默认试启判断(montage-forge deps classes 之后自动跑的那一步):写 deps/deps_mode_auto.json")
    a = ap.parse_args(argv)
    if a.restore_status: return restore_status(a.app)
    if a.auto:
        r = auto_trial(a.app, write=True)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else render_auto(r)); return 0
    if a.shards:
        av = _load(os.path.join(os.path.abspath(a.app), "deps", "attr_view.json"), {}) or {}
        cids = [e["cid"] for e in av.get("sign_list") or []]
        if a.multi_read_groups:
            import sign as SG
            cm = {c["cid"]: c for c in _jsonl(os.path.join(os.path.abspath(a.app), "deps", "candidates.jsonl"))}
            gs = collections.OrderedDict()
            for c in cids: gs.setdefault(SG.Signer.write_key(cm[c]), []).append(c)
            parts = [[] for _ in range(a.shards)]
            for g in sorted(gs.values(), key=len, reverse=True): min(parts, key=len).extend(g)
        else: parts = [cids[i::a.shards] for i in range(a.shards)]
        for i, p in enumerate(parts): print("shard %d (%d): %s" % (i, len(p), ",".join(p)))
        return 0
    if a.k and not a.report: print("factorize: --k 只能和 --report 一起用(启用口径固定 k=%d)" % DEFAULTS["k"]); return 2
    av = run(a.app, write=not a.report, write_verdicts=not a.no_write_verdicts, override={"k": a.k} if a.k else None)
    av.pop("_plan", None); av.pop("_restore_rows", None)
    bt = av.pop("_breaker_text", None)
    if bt: print(bt)
    if a.json: print(json.dumps({k: v for k, v in av.items() if k not in ("cells", "classes")}, ensure_ascii=False, indent=1))
    else: print(render(av))
    return 0


if __name__ == "__main__":
    sys.exit(main())
