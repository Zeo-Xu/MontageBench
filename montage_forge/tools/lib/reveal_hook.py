#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path: sys.path.insert(0, _LIB)

VERSION = "reveal/1"
ON_FORMS = ("toolsite", "single_webapp")
DEFAULTS = {"margin": 24, "dwell_s": 1.2, "max_iters": 8, "settle_s": 0.5, "px_per_notch": 100, "max_notches": 6}


def _side(tc, path):
    try:
        import oracle_selftest as _OS
        return _OS.side_channel(tc, path)
    except Exception:
        r = str(path or "").split("/")[0].lower()
        return "C" if "clipboard" in r else ("D" if r.startswith("download") else None)


def resolve(app=None, tc=None):
    tc = tc or {}
    sc = tc.get("showcase") if isinstance(tc.get("showcase"), dict) else {}
    v = sc.get("reveal") if isinstance(sc, dict) else None
    cfg = dict(DEFAULTS)
    if isinstance(v, dict): cfg.update({k: x for k, x in v.items() if k != "on"})
    if app and os.path.exists(os.path.join(app, "gate_pass_3.json")):
        return dict(cfg, on=False, why="已过门3: 录制阶段已结束，reveal 关闭")
    if isinstance(v, bool): return dict(cfg, on=v, why="tier_config.showcase.reveal = %s" % str(v).lower())
    if isinstance(v, dict) and "on" in v: return dict(cfg, on=bool(v["on"]), why="tier_config.showcase.reveal.on = %s" % str(bool(v["on"])).lower())
    form = tc.get("form")
    on = form in ON_FORMS
    return dict(cfg, on=on, why="缺省按形态:form=%s → %s" % (form, "开" if on else "关"))


def paths_by_step(task, tc=None):
    out = {}
    for te in (task or {}).get("tests") or []:
        if not isinstance(te, dict): continue
        for a in te.get("logic") or []:
            if not isinstance(a, dict) or not a.get("path") or not isinstance(a.get("at"), int): continue
            if _side(tc, a["path"]): continue
            lst = out.setdefault(a["at"], [])
            if a["path"] not in lst: lst.append(a["path"])
    return out


def arm(mech, task, cfg, tc=None):
    disarm(mech)
    if not cfg or not cfg.get("on"): return None
    plan = paths_by_step(task, tc)
    if not plan: return None
    st = {"at": plan, "cfg": {k: cfg.get(k) for k in DEFAULTS}, "calls": 0, "step": 0, "depth": 0}
    mech._mf_reveal = st
    cls = type(mech)
    def _reset(*a, **k):
        st["depth"] += 1
        try: return cls.reset(mech, *a, **k)
        finally: st["depth"] -= 1; st["step"] = 0
    def _do(op, args=None, *a, **k):
        st["depth"] += 1
        try: r = cls.do(mech, op, args, *a, **k)
        finally: st["depth"] -= 1
        if st["depth"] == 0:
            st["step"] += 1
            mech.reveal_hook(st["step"])
        return r
    mech.reset = _reset; mech.do = _do
    return st


def disarm(mech):
    st = getattr(mech, "_mf_reveal", None)
    for k in ("reset", "do"):
        if k in getattr(mech, "__dict__", {}): 
            try: delattr(mech, k)
            except Exception: pass
    try: mech._mf_reveal = None; mech._mf_revealed_pending = None
    except Exception: pass
    return st


def reveal_seconds(state):
    rv = (state or {}).get("_revealed") if isinstance(state, dict) else None
    return round(sum(float(r.get("dt") or 0) for r in rv or [] if isinstance(r, dict) and r.get("scrolled")), 2)


def summary(runs_states, armed, cfg=None):
    cfg = cfg or {}
    out = {"version": VERSION, "on": bool(cfg.get("on")), "why": cfg.get("why"), "runs": []}
    for k, sts in enumerate(runs_states or []):
        st = armed[k] if k < len(armed or []) else None
        if not st: out["runs"].append({"applied": False, "why": "未挂(开关关或本题没有要断言的屏上路径)"}); continue
        rows = [dict(r, step=i) for i, s in enumerate(sts or []) if isinstance(s, dict) for r in (s.get("_revealed") or []) if isinstance(r, dict)]
        want = sum(len(v) for v in (st.get("at") or {}).values())
        applied = st.get("calls", 0) > 0
        out["runs"].append({"applied": applied, "planned_paths": want, "called": st.get("calls", 0),
                            "scrolled": sum(1 for r in rows if r.get("scrolled")),
                            "failed": [{"step": r["step"], "path": r.get("path"), "why": r.get("why")} for r in rows if r.get("ok") is False and not r.get("seen")],
                            "seen_only": [{"step": r["step"], "path": r.get("path")} for r in rows if r.get("ok") is False and r.get("seen")],
                            "unsupported": sum(1 for r in rows if r.get("ok") is None) + st.get("unsupported", 0),
                            **({} if applied or not want else {"why": "驱动自写 replay 没走 replay_stepwise / reveal_hook,本趟没执行 reveal"})})
    return out
