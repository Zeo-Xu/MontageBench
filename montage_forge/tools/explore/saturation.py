#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, sys, time

import forms

VERSION = "saturation/1.0"


def rows_from_sets(sets, pages_of=None, keep_new=400):
    rows, cum, seen_pages = [], set(), set()
    for i, U in enumerate(sets):
        new = set(U) - cum
        r = {"round": i + 1, "n_units": len(U), "base": len(cum), "n_new": len(new),
             "new_rate": (len(new) / len(cum)) if cum else None,
             "new_units": sorted(map(_s, new))[:keep_new]}
        if pages_of is not None:
            pg_new = collections.Counter(pages_of(u) for u in new)
            r["new_on_unseen"] = {p: n for p, n in pg_new.items() if p not in seen_pages and p is not None}
            seen_pages |= {pages_of(u) for u in U}
        rows.append(r); cum |= set(U)
    return rows


def _s(u):
    return "|".join(map(str, u)) if isinstance(u, (tuple, list)) else str(u)


def judge(rows, params, view_share=0.5):
    thr = float(params.get("thr", 0.02)); mn = int(params["min_rounds"]); cap = int(params["cap_rounds"])
    rate = lambda r: r.get("new_rate") if r.get("new_rate") is not None or "base" not in r else ((r["n_new"] / r["base"]) if r.get("base") else None)
    stop = None
    for r in rows:
        k = r["round"]; x = rate(r)
        if k > cap: break
        if k >= mn and k >= 2 and x is not None and x < thr:
            stop = k; break
    n = len(rows)
    if stop: verdict = "saturated"
    elif n >= cap: verdict = "unsaturated"
    else: verdict = "continue"
    new_views = []
    if params.get("new_view_as_page"):
        for r in rows[1:]:
            nu = r.get("new_on_unseen") or {}
            if r.get("n_new") and sum(nu.values()) >= view_share * r["n_new"]:
                new_views += [p for p in sorted(nu) if p not in new_views]
    return {"version": VERSION, "form": params.get("form"), "min_rounds": mn, "cap_rounds": cap, "thr": thr,
            "rounds": rows, "verdict": verdict, "stop_round": stop, "n_rounds": n,
            "rebound_after_stop": [r["round"] for r in rows if stop and r["round"] > stop and (rate(r) or 0) >= thr],
            "new_views": new_views, "unit_def": "模板 × 最终控件规范键(用户数据 / 内容表合成取值类)",
            "ts": time.strftime("%Y-%m-%d %H:%M:%S")}


def units_by_round(app, unit="key", derive_kw=None):
    import derive_cells as D
    R = D.derive(app, **(derive_kw or {}))
    T = D.templates(R.page_keys, 0.5)
    U = collections.defaultdict(set); page_of = {}
    nfall = 0
    for (page, i, key, u) in R.round_units:
        if u is None: continue
        cls, n = u.split("|", 1)
        fin = (getattr(R, "final_of", None) or {}).get((page, cls, n))
        if not fin: nfall += 1; fin = {(page, u)}
        for fp, ck in sorted(fin):
            if ck == "select|<dupopt>": continue
            t = "*" if fp == "*" else T.get(fp, fp)
            x = (t, ck) if unit == "key" else (t, ck.split("|")[0])
            U[i].add(x); page_of.setdefault(x, str(fp).split("@")[-1] if "@" in str(fp) else fp)
    nr = (max(U) + 1) if U else 0
    sets = [U[i] for i in range(nr)]
    return sets, (lambda x: page_of.get(x)), {"n_cells": len(R.cells), "n_fallback": nfall, "n_templates": len(set(T.values()))}


def main(argv=None):
    ap = argparse.ArgumentParser(description="A2 停爬判定")
    ap.add_argument("--app", default=None); ap.add_argument("--form", default=None)
    ap.add_argument("--rows", default=None, help="离线:逐轮计数 json([{round,n_new,base}])")
    ap.add_argument("--unit", default="key", choices=("key", "type"))
    ap.add_argument("--min-rounds", type=int); ap.add_argument("--cap-rounds", type=int); ap.add_argument("--thr", type=float)
    ap.add_argument("--write", action="store_true"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        P = forms.params(a.app, a.form, {"min_rounds": a.min_rounds, "cap_rounds": a.cap_rounds, "thr": a.thr})
        info = {}
        if a.rows:
            with open(a.rows, encoding="utf-8") as f: rows = json.load(f)
        else:
            if not a.app: ap.error("--app 或 --rows 必填")
            sets, pof, info = units_by_round(a.app, a.unit)
            rows = rows_from_sets(sets, pof if P.get("new_view_as_page") else None)
        res = judge(rows, P); res["derive"] = info; res["unit"] = a.unit
    except Exception as e:
        print("saturation: 出错 %s" % e, file=sys.stderr); return 2
    if a.write and a.app:
        ex = os.path.join(a.app, "exploration"); os.makedirs(ex, exist_ok=True)
        with open(os.path.join(ex, "saturation.json"), "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
        with open(os.path.join(ex, "crawl_rounds.jsonl"), "w", encoding="utf-8") as f:
            for r in res["rounds"]: f.write(json.dumps({k: v for k, v in r.items() if k != "new_units"}, ensure_ascii=False) + "\n")
    if a.json: print(json.dumps({k: v for k, v in res.items() if k != "rounds"}, ensure_ascii=False))
    else:
        for r in res["rounds"]:
            x = r.get("new_rate")
            print("  第 %d 轮 单位 %s 新增 %s(%s)" % (r["round"], r.get("n_units", "-"), r.get("n_new"), "-" if x is None else "%.2f%%" % (100 * x)))
        print("saturation: %s(form=%s 最少 %d 轮 / 封顶 %d 轮 / 线 %.0f%%)stop=%s%s" % (
            res["verdict"], res["form"], res["min_rounds"], res["cap_rounds"], 100 * res["thr"], res["stop_round"],
            ";新视图 %s" % res["new_views"] if res["new_views"] else ""))
    return {"saturated": 0, "continue": 3, "unsaturated": 4}[res["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
