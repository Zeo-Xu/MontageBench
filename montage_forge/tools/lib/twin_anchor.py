#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)


def _jl(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


class Anchor(object):
    def __init__(self, app, ledger=None, tc=None):
        self.app = os.path.abspath(app)
        raw = ledger if ledger is not None else (_jl(os.path.join(self.app, "tasks", "ledger.json"), []) or [])
        self.L = raw.get("tasks") if isinstance(raw, dict) else raw
        self.tc = tc if tc is not None else (_jl(os.path.join(self.app, "tier_config.json"), {}) or {})
        self.pf = self.tc.get("page_field") or "page"
        cat = _jl(os.path.join(self.app, "exploration", "heldout", "catalog.json"), {}) or {}
        self.cat_pages = collections.defaultdict(list)
        for pg, p in (cat.get("pages") or {}).items():
            for tid in (p or {}).get("main_tasks") or []: self.cat_pages[tid].append(pg)
        self.nav = set(self.tc.get("nav_ops") or []) | {"open", "nav_logo", "nav_menu", "home", "link"}
        self.shown = {t["id"]: self.feat(t) for t in self.L if isinstance(t, dict) and t.get("id") and self.is_shown(t)}
        self.shown = {k: v for k, v in self.shown.items() if v[1]}
        tier = {t["id"]: t.get("tier") for t in self.L if isinstance(t, dict) and t.get("id")}
        self.trunk = {k: v for k, v in self.shown.items() if tier.get(k) != "cross_feature"}
        self.load = collections.Counter(t.get("twin_of") for t in self.L if isinstance(t, dict) and self.is_heldout(t) and t.get("twin_of"))

    @staticmethod
    def is_heldout(t): return t.get("src") == "heldout" or bool(t.get("heldout_scope")) or t.get("twin_kind") == "heldout"

    def is_shown(self, t):
        return not self.is_heldout(t) and not t.get("twin_of") and not t.get("nav_task") and not t.get("nonscoring") and not t.get("inj_of")

    def pages_of(self, t):
        steps = t.get("clean_steps") or []
        sp = list(t.get("step_pages") or [])
        if len(sp) >= len(steps) and any(sp): return sp[:len(steps)]
        for d in ("oracle_generation", "oracle_generation_probe"):
            o = _jl(os.path.join(self.app, d, str(t.get("id")) + ".json"), None)
            for r in (o or {}).get("runs") or []:
                S = r.get("states") or []
                if len(S) == len(steps) + 1: return [(s or {}).get(self.pf) if isinstance(s, dict) else None for s in S[1:]]
        cp = self.cat_pages.get(t.get("id")) or []
        return [cp[0] if len(cp) == 1 else None] * len(steps)

    def feat(self, t):
        steps = t.get("clean_steps") or []; pages = self.pages_of(t)
        po = {(p, st.get("op")) for st, p in zip(steps, pages) if p and st.get("op") not in self.nav}
        pg = {p for p in pages if p} | set(self.cat_pages.get(t.get("id")) or [])
        return po, pg

    def nearest(self, t, count=True):
        po, pg = self.feat(t)
        if not pg: return None
        for pool in (self.trunk, self.shown):
            r = self._best(po, pg, pool)
            if r:
                if count: self.load[r] += 1
                return r
        return None

    def _best(self, po, pg, pool):
        best = None
        for sid, (spo, spg) in pool.items():
            cp = pg & spg
            if not cp: continue
            j1 = len(po & spo) / max(1, len(po | spo)); j2 = len(cp) / max(1, len(pg | spg))
            key = (round(j1 + 0.1 * j2, 6), len(cp), -self.load.get(sid, 0), [-ord(c) for c in sid])
            if best is None or key > best[0]: best = (key, sid)
        return best[1] if best else None


def anchor_share(L):
    H = [t for t in L if isinstance(t, dict) and t.get("src") == "heldout" and not t.get("inj_of")]
    c = collections.Counter(t.get("twin_of") for t in H)
    n = len(H); top = c.most_common(3)
    return {"n": n, "top": [[a, k, round(k / n, 3) if n else None] for a, k in top], "empty": c.get(None, 0)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/ledger.json"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); app = os.path.abspath(a.app); lp = os.path.join(app, a.ledger)
    raw = _jl(lp, []); L = raw.get("tasks") if isinstance(raw, dict) else raw
    A = Anchor(app, L); A.load = collections.Counter()
    before = anchor_share(L); ch = 0
    for t in L:
        if not (isinstance(t, dict) and t.get("src") == "heldout" and not t.get("inj_of")): continue
        nv = A.nearest(t)
        if nv != t.get("twin_of"):
            t.setdefault("twin_of_before_backfill", t.get("twin_of")); t["twin_of"] = nv; t["twin_anchor_by"] = "twin_anchor.py(页面 × 操作重合度,%s)" % time.strftime("%F %T"); ch += 1
    after = anchor_share(L)
    print(json.dumps({"changed": ch, "before": before, "after": after, "apply": a.apply}, ensure_ascii=False))
    if a.apply and ch:
        bk = lp + ".bak_twinanchor_%s" % time.strftime("%m%d%H%M%S"); shutil.copy2(lp, bk)
        tmp = lp + ".tmp_twin"; json.dump(raw if isinstance(raw, dict) else L, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, lp)
        print("已回填(只改 twin_of 元数据,task_sha 不变,不重签);备份 %s" % bk)


if __name__ == "__main__":
    main()
