#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore")) if _p not in _mf_sys.path]
import argparse, json, os, sys

MAX_TRIES = 40


def supported(mech):
    return callable(getattr(mech, "is_visible", None)) and callable(getattr(mech, "reveal_candidates", None))


def _run(mech, ops):
    for o in ops or []: mech.do(o["op"], o.get("args") or {})


def find_setup(mech, ident, base_setup=(), max_tries=MAX_TRIES):
    if not supported(mech): return None, {"why": "driver_no_reveal_hooks"}
    mech.reset(); _run(mech, base_setup)
    v0 = mech.is_visible(ident)
    if v0 is None: return None, {"why": "driver_hooks_empty"}
    if v0: return [], {"tries": 0}
    cands = list(mech.reveal_candidates() or [])
    tries = 0; errs = 0
    for c in cands:
        if tries >= max_tries: break
        tries += 1
        try:
            mech.reset(); _run(mech, base_setup); _run(mech, [c])
            if mech.is_visible(ident): return [c], {"tries": tries, "n_candidates": len(cands), "errs": errs}
        except Exception:
            errs += 1
    return None, {"tries": tries, "n_candidates": len(cands), "errs": errs, "why": "not_found"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="找让隐藏控件出现的铺垫")
    ap.add_argument("--app", default="."); ap.add_argument("--mech", required=True); ap.add_argument("--endpoint", required=True)
    ap.add_argument("--items", required=True); ap.add_argument("--max-tries", type=int, default=MAX_TRIES)
    a = ap.parse_args(argv)
    import ctl_probe as CP
    mech = CP.load_mech(a.mech, a.endpoint, a.app)
    if not supported(mech): print("reveal: 驱动没有 is_visible / reveal_candidates 钩子", file=sys.stderr); return 2
    outp = os.path.join(a.app, "exploration", "reveal.json")
    for it in json.load(open(a.items, encoding="utf-8")):
        page, ident = it[0], it[1]; base = it[2] if len(it) > 2 else []
        k = "%s|%s" % (page, ident)
        res = json.load(open(outp, encoding="utf-8")) if os.path.exists(outp) else {}
        if k in res: continue
        try: found, tele = find_setup(mech, ident, base, a.max_tries)
        except Exception as e: found, tele = None, {"why": repr(e)[:200]}
        res[k] = {"setup": (list(base) + found) if found is not None else None, "tele": tele}
        with open(outp, "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
        print(k, res[k]["setup"], tele, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
