#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, json, os, sys, time

VERSION = "sm_coverage/1.0 "
OUT = os.path.join("logs", "showcase", "coverage_hints.json")
POS = ("dep", "precondition")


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


def items_of(M):
    """→ [{id, kind, entity, machine, from, to, writers, readers, views, fields, effect?}]"""
    import statemodel as SMD
    R = M.get("readers") or {}
    def fields_views(pairs):
        fs, vs = set(), set()
        for rid, f in pairs:
            r = R.get(rid) or {}
            if r.get("needs_field"): continue
            fs |= {SMD.froot(x) for x in (f if f is not None else r.get("fields") or [])}
            v = str(r.get("view") or "").split("+")[0]
            if v and v != "-": vs.add(v)
        return sorted(fs), sorted(vs)
    out = []
    T = SMD.transitions_of(M)
    for tid, (eid, mid, t) in sorted(T.items()):
        m = ((M["entities"].get(eid) or {}).get("machines") or {}).get(mid) or {}
        reads = dict(m.get("reads") or {}); reads.update(t.get("reads") or {})
        rids = list(dict.fromkeys(list(t.get("only_readers") or list(reads)) + list((t.get("reads") or {}).keys())))
        fs, vs = fields_views([(r, reads.get(r)) for r in rids])
        out.append({"id": tid, "kind": "transition", "entity": eid, "machine": mid, "from": t.get("from"), "to": t.get("to"),
                    "writers": list(t.get("writers") or []), "readers": rids, "views": vs, "fields": fs})
    for c in M.get("cascades") or []:
        if c.get("trigger") not in T: continue
        eid, mid, t = T[c["trigger"]]
        fs, vs = fields_views([(r, None) for r in c.get("readers") or []])
        out.append({"id": c["id"], "kind": "cascade", "entity": eid, "machine": mid, "trigger": c["trigger"], "effect": c.get("effect"),
                    "writers": list(t.get("writers") or []), "readers": list(c.get("readers") or []), "views": vs, "fields": fs})
    return out


def compute(app, write=True):
    import statemodel as SMD
    app = os.path.abspath(app)
    M, why = SMD.active(app)
    if M is None: return {"enabled": False, "why": why}
    cands = {c["cid"]: c for c in _jsonl(os.path.join(app, "deps", "candidates.jsonl")) if c.get("cid")}
    V = (_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates") or {}
    L = _load(os.path.join(app, "tasks", "ledger.json"), []) or []
    L = L.get("tasks") if isinstance(L, dict) else L
    tasks = [t for t in L or [] if isinstance(t, dict) and t.get("src") == "showcase"]
    items = items_of(M)
    for it in items:
        sig, pred = [], []
        for cid, v in V.items():
            vd = str((v or {}).get("verdict") or "")
            c = cands.get(cid)
            if not c or c.get("reader_view") not in it["views"] and str(c.get("reader_view") or "").split("@reload")[0] not in it["views"]: continue
            if not any(SMD.spec_match(s, c.get("writer") or "") for s in it["writers"]): continue
            if vd in POS: sig.append(cid)
            elif vd.startswith("inferred") and "dep" in vd and "no_dep" not in vd: pred.append(cid)
        it["signed"] = bool(sig); it["signed_cids"] = sorted(sig)[:8]; it["predicted_cids"] = sorted(pred)[:8]
        by = []
        for t in tasks:
            steps = t.get("clean_steps") or t.get("steps") or []
            idx = [i for i, s in enumerate(steps) if isinstance(s, dict) and any(SMD.step_match(w, s) for w in it["writers"])]
            if not idx: continue
            first = idx[0]
            ok = False
            for tt in t.get("tests") or []:
                for lg in tt.get("logic") or []:
                    path = SMD.froot(lg.get("path") or "")
                    at = lg.get("at")
                    if path in set(it["fields"]) and (at is None or int(at) > first): ok = True; break
                if ok: break
            if ok: by.append(t.get("id"))
        it["tested_by"] = sorted(x for x in by if x)[:8]
        it["untested"] = not it["tested_by"]
        it["hint"] = it["signed"] and it["untested"]
    st = {"items": len(items), "transitions": sum(1 for x in items if x["kind"] == "transition"), "cascades": sum(1 for x in items if x["kind"] == "cascade"),
          "signed": sum(1 for x in items if x["signed"]), "tested": sum(1 for x in items if not x["untested"]),
          "signed_tested": sum(1 for x in items if x["signed"] and not x["untested"]), "hint_targets": sum(1 for x in items if x["hint"]),
          "showcase_tasks": len(tasks)}
    st["signed_tested_share"] = round(st["signed_tested"] / st["signed"], 3) if st["signed"] else None
    out = {"version": VERSION, "app": os.path.basename(app), "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "enabled": True, "statemodel_sha": SMD.sha(M),
           "stats": st, "untested_writers": sorted({w for x in items if x["hint"] for w in x["writers"]}),
           "items": items, "note": "软提示:不新增缺口、不设门、不增加题量;提示目标 = 已签且没有展示题考过的转移 / 连带"}
    if write:
        p = os.path.join(app, OUT); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f: json.dump(out, f, ensure_ascii=False, indent=1)
    return out


_CACHE = {}


def load_hints(app):
    p = os.path.join(os.path.abspath(app), OUT)
    try: mt = os.path.getmtime(p)
    except OSError: return None
    c = _CACHE.get(p)
    if c and c[0] == mt: return c[1]
    h = _load(p)
    h = h if isinstance(h, dict) and h.get("enabled") else None
    _CACHE[p] = (mt, h)
    return h


def targets_for_writer(H, writer):
    if not H or not writer: return []
    import statemodel as SMD
    w = str(writer)
    u = w if "::" in w else "*::" + w
    return [x for x in H.get("items") or [] if x.get("hint") and any(SMD.spec_match(s, u) for s in x.get("writers") or [])]


def _gap_writer(app, g):
    tg = (g or {}).get("target") or {}
    w = tg.get("writer") or tg.get("unit") or tg.get("writer_op")
    if w: return w
    cid = tg.get("class_id") or tg.get("dep_id")
    if not cid: return None
    D = _load(os.path.join(app, "deps", "gaps_D.json"), {}) or {}
    return (((D.get("gaps") or {}).get("dep:" + str(cid)) or {}).get("target") or {}).get("writer")


def gap_rank(app, g, H=None):
    H = H if H is not None else load_hints(app)
    if not H: return 0
    return 0 if targets_for_writer(H, _gap_writer(app, g)) else 1


def rank_deps(app, deps, H=None):
    H = H if H is not None else load_hints(app)
    if not H: return list(deps)
    def k(d):
        w = d.get("writer") or (("%s::%s" % (d.get("writer_page") or "*", d.get("writer_op"))) if d.get("writer_op") else None)
        return 0 if targets_for_writer(H, w) else 1
    return sorted(deps, key=k)


def brief_hints(app, writers, H=None, limit=8):
    H = H if H is not None else load_hints(app)
    if not H: return None
    rows, seen = [], set()
    for w in writers or []:
        for x in targets_for_writer(H, w):
            if x["id"] in seen: continue
            seen.add(x["id"])
            rows.append({k: x.get(k) for k in ("id", "kind", "entity", "machine", "from", "to", "effect", "writers", "views", "fields")})
    return {"untested_transitions": rows[:limit], "stats": H.get("stats"),
            "rule": "能关同样缺口的候选组合里,优先选能顺带覆盖这些未考状态转移 / 连带效果的组合(软提示:不加题、不为它单独出题)"} if rows else None


def prompt_hint(app, H=None, limit=6):
    H = H if H is not None else load_hints(app)
    if not H: return ""
    rows = [x for x in H.get("items") or [] if x.get("hint")][:limit]
    if not rows: return ""
    return ("\nPrefer (soft hint, do not force) workflows that also go through these verified state changes that no showcase task covers yet: %s.\n" %
            "; ".join("%s (%s.%s: %s -> %s)" % ("/".join(x["writers"][:2]), x["entity"], x["machine"], x.get("from"), x.get("to") or x.get("effect")) for x in rows))


def gate2_section(app, write=True):
    h = compute(app, write=write)
    if not h.get("enabled"): return None
    st = h["stats"]
    warn = []
    if st["hint_targets"]:
        warn.append("状态转移覆盖:已签 %d 个转移 / 连带里 %d 个没有展示题考过(软提示,不拦):%s" % (
            st["signed"], st["hint_targets"], [x["id"] for x in h["items"] if x["hint"]][:10]))
    return {"stats": st, "untested": [x["id"] for x in h["items"] if x["hint"]][:50], "warn": warn}


def main(argv=None):
    ap = argparse.ArgumentParser(description="展示层覆盖提示:statemodel × 已签结论 × 展示题步骤 → logs/showcase/coverage_hints.json")
    ap.add_argument("--app", default="."); ap.add_argument("--json", action="store_true"); ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    h = compute(a.app, write=not a.no_write)
    if a.json: print(json.dumps(h, ensure_ascii=False, indent=1)); return 0
    if not h.get("enabled"): print("coverage hints:不生效(%s)—— 没有 statemodel.json 时一切照旧" % h.get("why")); return 0
    st = h["stats"]
    print("coverage hints:转移 %d、连带 %d;已签 %d,已考 %d(已签里已考 %s);提示目标(已签未考)%d;展示题 %d%s" % (
        st["transitions"], st["cascades"], st["signed"], st["tested"], st["signed_tested_share"], st["hint_targets"], st["showcase_tasks"],
        "" if a.no_write else " → " + OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
