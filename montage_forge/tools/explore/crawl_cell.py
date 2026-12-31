#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore")) if _p not in _mf_sys.path]
import argparse, importlib, json, os, sys

import forms
import error_page as EP
from engine.engine import Engine
from engine import matrix as M


def parse_cell(cell):
    import units as U
    m = U.CELL_NAME_RE.match(cell)
    if not m or not m.group("surf"): raise ValueError("格名应为 <surface>__<E>_<P>:%r" % cell)
    return m.group("surf"), m.group("E"), m.group("P")


def load_factory(spec, app):
    sys.path.insert(0, os.path.abspath(app))
    mod, fn = spec.split(":"); return getattr(importlib.import_module(mod), fn)


def main(argv=None):
    ap = argparse.ArgumentParser(description="爬一个格")
    ap.add_argument("--app", default="."); ap.add_argument("--cell", required=True); ap.add_argument("--backend", required=True)
    ap.add_argument("--profile", default=None); ap.add_argument("--budget", type=int, default=250); ap.add_argument("--settle-ms", type=int, default=350)
    ap.add_argument("--min-rounds", type=int); ap.add_argument("--max-rounds", type=int); ap.add_argument("--form", default=None)
    ap.add_argument("--trace", choices=("auto", "off"), default="auto", help="Runtime RW tracing hook (pass backend.rw to attach CrawlRW)")
    ap.add_argument("--cdp-port", type=int, default=None)
    ap.add_argument("--url-re", default=None); ap.add_argument("--endpoint", default=os.environ.get("ENDPOINT"))
    a = ap.parse_args(argv)
    P = forms.params(a.app, a.form)
    prof_p = a.profile or os.path.join(a.app, "exploration", "profile.json")
    with open(prof_p, encoding="utf-8") as f: prof = json.load(f)
    prof.setdefault("rightclick", P.get("rightclick"))
    surface, E, Pc = parse_cell(a.cell)
    if M.structural_na(E, Pc): print("crawl_cell %s: 结构性 n/a(行入口在空状态)" % a.cell); return 0
    backend = load_factory(a.backend, a.app)(a.endpoint)
    rw = getattr(backend, "rw", None) if a.trace != "off" else None
    mn = a.min_rounds or P["min_rounds"]; mx = a.max_rounds or P["cap_rounds"]
    eng = Engine(backend, prof, os.path.join(a.app, "exploration"), budget=a.budget, settle_ms=a.settle_ms, error_cfg=EP.cfg(a.app))
    meta_p = os.path.join(a.app, "exploration", "runs", M.cell_id(surface, E, Pc) + ".meta.json")
    m = json.load(open(meta_p, encoding="utf-8")) if os.path.exists(meta_p) else None
    start = len((m or {}).get("rounds") or [])
    for seed in range(start, mx):
        m = eng.run_cell(surface, E, Pc, seed=seed, prev_inventory=((m or {}).get("inventory") if seed else None), rw=rw, thr=P.get("thr", 0.02))
        if m.get("error_page"): break
        if seed + 1 >= mn and m.get("converged"): break
    if m.get("error_page"):
        print("crawl_cell %s: 错误页(%s),不爬、不产出格;门1 普查检查会列出(只告警)—— 查驱动的 URL 拼法 / goto" % (a.cell, "; ".join(m["error_page"].get("why") or [])))
        return 0
    print("crawl_cell %s: 轮 %d,收敛 %s,预算耗尽 %s,读写记录 %s" % (a.cell, len(m.get("rounds") or []), m.get("converged"), m.get("budget_exhausted"), "开" if rw else "关"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
