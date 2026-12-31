#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readkit as RK
import readkit_js as RKJ

_LK = threading.Lock()


def load_cfg(app):
    tc = {}
    p = os.path.join(app, "tier_config.json")
    if os.path.exists(p):
        try: tc = json.load(open(p, encoding="utf-8"))
        except Exception: tc = {}
    ws = tc.get("wait_stable") if isinstance(tc.get("wait_stable"), dict) else {}
    cfg = RK.ws_cfg(ws)
    env = os.environ.get("RK_WAIT_STABLE")
    if env == "0": cfg["enabled"] = False
    elif env == "1": cfg["enabled"] = True
    ign = set(tc.get("volatile_fields") or []) | set(ws.get("ignore_fields") or [])
    rl = set(ws.get("reload_ops") or [])
    if not rl:
        r = tc.get("reload_op")
        if isinstance(r, str) and r: rl.add(r)
        elif isinstance(r, dict) and r.get("op"): rl.add(r["op"])
        lraw = tc.get("lifecycle_ops")
        lo = lraw.get("reload") if isinstance(lraw, dict) else (["reload"] if (lraw == "reload" or (isinstance(lraw, list) and "reload" in lraw)) else None)
        for x in (lo if isinstance(lo, list) else [lo] if lo else []):
            if isinstance(x, str) and x: rl.add(x)
            elif isinstance(x, dict) and x.get("op"): rl.add(x["op"])
        if not rl: rl.add("reload")
    batch = os.environ.get("RK_WAIT_STABLE_BATCH") or ws.get("batch", "tail+escalate")
    return {"transient": set(ws.get("transient_fields") or []), "rule3_explicit": ws.get("rule3") is True, "cfg": cfg, "ignore": sorted(ign), "reload_ops": sorted(rl), "settled_ops": set(ws.get("driver_settled_ops") or []),
            "probe": ws.get("probe") or {}, "timed": ws.get("timed_writers") or [], "batch": batch}


class Ctl:
    def __init__(self, mech, app, tool, conf):
        self.mech, self.app, self.tool, self.conf, self.cfg = mech, app, tool, conf, conf["cfg"]
        self._ctx = {}; self.fields = None; self.saved_before_reload = False; self.suspend = False
        self.only_steps = None
        self.tickers = set()
        self.page_ticks = False
        self.saw_save = False
        self.decor = set()
        self.last_op = None; self.step = 0; self.events = []; self.snap_calls = 0
        self.channel = None; self._probe_ok = None
        self.tpath = os.path.join(app, "logs", "wait_stable", "telemetry.jsonl")

    # ---- context / telemetry
    def ctx(self, **kw):
        self._ctx = {k: v for k, v in kw.items() if v is not None}; self.step = 0; self.last_op = None

    def log(self, d):
        d = dict(d, ts=round(time.time(), 3), tool=self.tool, app=os.path.basename(self.app.rstrip("/")), **self._ctx)
        self.events.append(d)
        try:
            os.makedirs(os.path.dirname(self.tpath), exist_ok=True)
            with _LK, open(self.tpath, "a", encoding="utf-8") as f: f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
        except Exception: pass

    def take(self):
        ev, self.events = self.events, []
        w = [e.get("waited_s") or 0 for e in ev if e.get("rule") in ("R1", "R1-tail", "R2", "R3")]
        by = {}
        for e in ev: by[e.get("rule")] = by.get(e.get("rule"), 0) + 1
        return {"n": len(ev), "by_rule": by, "waited_s": round(sum(w), 3), "max_s": round(max(w), 3) if w else 0,
                "unstable": sum(1 for e in ev if e.get("rule") == "R1" and e.get("stable") is False),
                "events": [{k: e.get(k) for k in ("rule", "step", "op", "waited_s", "reads", "stable", "why", "changed", "via", "fields_changed", "gate_block", "mode", "first_ok", "channel", "decor_learned", "kept_transient", "tickers") if e.get(k) is not None} for e in ev][:200]}

    # ---- signals
    def _evaluator(self):
        if getattr(self, "_ev", 0) != 0: return self._ev
        self._ev = None
        if callable(getattr(self.mech, "_tree", None)) and not callable(getattr(self.mech, "_eval", None)): self.channel = "uia"; return None
        for nm in ("_eval", "eval"):
            fn = getattr(self.mech, nm, None)
            if not callable(fn): continue
            try: fn("1")
            except NotImplementedError: continue
            except Exception: pass
            self._ev = fn; break
        if self._ev is None: self.channel = self.channel or "snap"
        return self._ev

    def install(self):
        if self._probe_ok is False: return
        ev = self._evaluator()
        if ev is None: return
        o = dict(self.conf["probe"], inflight_max_age_ms=self.cfg["inflight_max_age_ms"], decor=sorted(self.decor), fp=False)
        try: ev(RKJ.RKW_JS + "\n;(function(){if(window.RKW)window.RKW.probe(" + json.dumps(o) + ");return 1;})()")
        except Exception: pass

    def settle(self, cap_ms=None):
        if self._probe_ok is False or getattr(self, "_settle_ok", None) is False: return None
        ev = self._evaluator()
        if ev is None: return None
        c = self.cfg
        o = dict(self.conf["probe"], inflight_max_age_ms=c["inflight_max_age_ms"], decor=sorted(self.decor), poll_ms=300, cap_ms=int(cap_ms if cap_ms is not None else c["cap_s"] * 1000),
                 min_span_ms=int(c["min_span_s"] * 1000), same_reads=c["same_reads"], net_idle_ms=c["net_idle_ms"])
        try: r = ev(RKJ.rkw_settle_js(o))
        except Exception: r = None
        if isinstance(r, dict) and "stable" in r and "quiet0_ms" in r:
            lp = r.get("last") or {}
            if lp.get("saving") or lp.get("saved") is not None: self.saw_save = True
            self._settle_ok = True; self._probe_ok = True; self.channel = "cdp"; return r
        self._settle_bad = getattr(self, "_settle_bad", 0) + 1
        if self._settle_bad >= 2 and not getattr(self, "_settle_ok", None): self._settle_ok = False
        return None

    def probe(self):
        if self._probe_ok is False: return None
        ev = self._evaluator()
        if ev is None: self._probe_ok = False; return None
        o = dict(self.conf["probe"], inflight_max_age_ms=self.cfg["inflight_max_age_ms"], decor=sorted(self.decor))
        r = None
        try:
            r = ev(RKJ.rkw_probe_short_js(o))
            if r == "__noRKW" or not isinstance(r, dict): r = ev(RKJ.rkw_probe_js(o))
        except NotImplementedError: r = None
        except Exception: r = None
        if isinstance(r, dict) and "net_idle_ms" in r:
            if r.get("saving") or r.get("saved") is not None: self.saw_save = True
            self._probe_ok = True; self.channel = "cdp"; self._bad = 0; return r
        self._bad = getattr(self, "_bad", 0) + 1
        if self._probe_ok is None and self._bad >= 3: self._probe_ok = False; self.channel = "snap"
        return None


import re as _re
_BUSY_TXT = _re.compile(r"^\s*(processing|loading|saving|please wait|calculating|generating|converting|uploading|running)\b", _re.I)
_EMPTY = (None, "", [], {})
_MSG_NAME = _re.compile(r"(toast|message|msg|notice|notif|alert|snack|flash|banner|dialog|popup|tooltip)", _re.I)


def keep_transient(first, v, explicit=()):
    if not (isinstance(first, dict) and isinstance(v, dict)) or v is first: return []
    kept = []
    for k, x in first.items():
        if str(k).startswith("_"): continue
        if k in explicit or (_MSG_NAME.search(str(k)) and x not in _EMPTY and v.get(k) in _EMPTY and not (isinstance(x, str) and _BUSY_TXT.match(x))):
            if v.get(k) != x: v[k] = x; kept.append(k)
    return kept


def wrap(mech, app, tool="probe"):
    conf = load_cfg(os.path.abspath(app))
    if not conf["cfg"]["enabled"]:
        mech._ws = None; return mech
    ws = Ctl(mech, os.path.abspath(app), tool, conf); mech._ws = ws
    o_snap, o_do = mech.snapshot, mech.do
    o_replay = getattr(mech, "replay", None); o_prep = getattr(mech, "prepare", None)
    cfg, ign = conf["cfg"], conf["ignore"]

    def snapshot():
        ws.snap_calls += 1
        if ws.suspend or not cfg["rule1"]: return o_snap()
        first = None
        if ws.only_steps is not None and ws.step not in ws.only_steps:
            first = o_snap(); ws.last_pair = (first, first, None); return first
        if ws.last_op in conf["settled_ops"]:
            first = o_snap(); ws.last_pair = (first, first, None)
            ws.log({"rule": "R1", "waited_s": 0, "reads": 1, "stable": None, "why": "driver_settled", "step": ws.step, "op": ws.last_op}); return first
        try:
            if ws.channel in (None, "cdp") and getattr(ws, "_settle_ok", None) is not False and ws._probe_ok is not False and not ws.page_ticks:
                tb = time.monotonic(); first = o_snap(); ta = time.monotonic()
                if isinstance(first, dict) and first.get("_err"): return first
                r = ws.settle(cap_ms=max(1500, cfg["cap_s"] * 1000 - (ta - tb) * 1000))
                if r is not None and r.get("ticking"):
                    ws.page_ticks = True; r = None
                    ws.log({"rule": "R1-mode", "why": "page_ticks", "waited_s": 0, "step": ws.step, "op": ws.last_op})
                if r is not None:
                    host_ms = (time.monotonic() - tb) * 1000.0
                    first_ok = bool(r.get("stable")) and not r.get("changed") and not r.get("blocks_n") and (r.get("quiet0_ms") or 0) >= host_ms - (r.get("waited_ms") or 0)
                    v = first if first_ok else o_snap()
                    kept = []
                    if v is not first and isinstance(v, dict) and isinstance(first, dict):
                        for k, x in first.items():
                            if str(k).startswith("_") and k not in v: v[k] = x
                        kept = keep_transient(first, v, conf["transient"])
                    tl = {"rule": "R1", "waited_s": round(time.monotonic() - ta, 3), "reads": 1 if first_ok else 2, "probes": 1, "mode": "settle",
                          "stable": bool(r.get("stable")), "why": "stable" if r.get("stable") else "cap", "changed": r.get("changed"), "page_waited_ms": r.get("waited_ms"),
                          "samples": r.get("samples"), "first_ok": first_ok, "quiet0_ms": r.get("quiet0_ms")}
                    if r.get("blocks"): tl["gate_block"] = r["blocks"]; tl["gate_block_n"] = r.get("blocks_n")
                    if kept: tl["kept_transient"] = kept
                    tl["snap_s"] = round(ta - tb, 3)
                    gb = tl.get("gate_block") or []
                    if tl["why"] == "cap" and gb and len(set(gb)) == 1 and (gb[0].startswith("busy:anim:") or (gb[0].startswith("busy:sel:") and not tl.get("changed"))):
                        ws.decor.add(gb[0][5:]); tl["decor_learned"] = gb[0][5:]
                    tl.update(step=ws.step, op=ws.last_op, channel=ws.channel); ws.log(tl)
                    if not tl["stable"] and isinstance(v, dict): v = dict(v, _ws_timeout=1)
                    ws.last_pair = (first, v, tl)
                    return v
                t1 = ta; pre = None; pre_t = None
            elif ws.page_ticks:
                t1 = time.monotonic(); first = o_snap(); pre = None; pre_t = None
            else:
                pre = None; pre_t = None
                if ws.channel in (None, "cdp") and ws._probe_ok is not False:
                    p0 = ws.probe()
                    if isinstance(p0, dict) and RK._probe_gate(p0, cfg)[0]: pre = p0.get("fp"); pre_t = time.monotonic()
                t1 = time.monotonic(); first = o_snap()
            if isinstance(first, dict) and first.get("_err"): return first
            prb = (lambda: dict(ws.probe() or {}, fp=None)) if ws.page_ticks and ws._probe_ok else ws.probe
            v, tl = RK.wait_stable(o_snap, probe=prb, cfg=cfg, fields=ws.fields, ignore=tuple(ign) + tuple(sorted(ws.tickers)), first=first, first_t=t1, pre_fp=pre, pre_t=pre_t)
            if tl.get("tickers"): ws.tickers.update(tl["tickers"])
            if isinstance(v, dict) and isinstance(first, dict) and v is not first:
                for k, x in first.items():
                    if str(k).startswith("_") and k not in v: v[k] = x
                kept = keep_transient(first, v, conf["transient"])
                if kept: tl["kept_transient"] = kept
            gb = tl.get("gate_block") or []
            if tl.get("why") == "cap" and gb and len(set(gb)) == 1 and (gb[0].startswith("busy:anim:") or (gb[0].startswith("busy:sel:") and tl.get("changed", 0) == 0)):
                ws.decor.add(gb[0][5:]); tl["decor_learned"] = gb[0][5:]
            tl.update(step=ws.step, op=ws.last_op, channel=ws.channel); ws.log(tl)
            if not tl.get("stable") and isinstance(v, dict): v = dict(v, _ws_timeout=1)
            ws.last_pair = (first, v, tl)
            return v
        except Exception as e:
            ws.log({"rule": "ERR", "where": "snapshot", "err": repr(e)[:200], "step": ws.step, "op": ws.last_op})
            return first if first is not None else o_snap()

    def do(op, args=None):
        if ws.saved_before_reload and cfg["rule3"] and op in conf["reload_ops"]:
            try:
                tl = RK.wait_saved(ws.probe, cfg)
                tl.update(step=ws.step, op=op, channel=ws.channel); ws.log(tl)
            except Exception as e: ws.log({"rule": "ERR", "where": "wait_saved", "err": repr(e)[:200], "op": op})
        ws.step += 1; ws.last_op = op
        if cfg["rule1"] and not ws.suspend: ws.install()
        return o_do(op, args) if args is not None else o_do(op, {})

    def _flag(task):
        if isinstance(task, dict) and cfg["rule1"]:
            task["_wait_stable"] = {"cap_s": cfg["cap_s"], "net_idle_ms": cfg["net_idle_ms"], "same_reads": cfg["same_reads"], "min_span_s": cfg["min_span_s"],
                                    "poll_s": cfg["poll_s"], "inflight_max_age_ms": cfg["inflight_max_age_ms"], "ignore": ign, "probe": conf["probe"],
                                    "settled_ops": sorted(conf["settled_ops"])}

    def prepare(task):
        _flag(task)
        if conf["batch"] == "stepwise" and cfg["rule1"] and callable(getattr(mech, "replay_arm", None)):
            ws.log({"rule": "R1-mode", "why": "stepwise_skip_prepare_arm", "waited_s": 0}); return None
        r = o_prep(task) if o_prep else None
        if cfg["rule1"]:
            prev = ws.suspend; ws.suspend = True
            try: ws.install()
            finally: ws.suspend = prev
        return r

    def stepwise(task):
        ws.step = 0; ws.last_op = None
        states = [snapshot()]; errs = []
        for i, st in enumerate(task.get("clean_steps") or []):
            try: do(st.get("op"), st.get("args") or {})
            except Exception as e: errs.append({"i": i, "op": st.get("op"), "err": repr(e)[:200]})
            sn = snapshot()
            if isinstance(sn, dict): sn.setdefault("_t", time.time())
            states.append(sn)
        return states, errs

    def replay(task):
        n0 = ws.snap_calls; ws.step = 0; ws.last_op = None
        mode = conf["batch"]
        if mode == "stepwise" and cfg["rule1"]:
            t0 = time.monotonic(); r = stepwise(task)
            ws.log({"rule": "R1-mode", "why": "stepwise", "waited_s": 0, "dt": round(time.monotonic() - t0, 2)}); return r
        try:
            if isinstance(task, dict) and "_wait_stable" not in task: _flag(task)
            states, errs = o_replay(task)
        finally:
            if isinstance(task, dict): task.pop("_wait_stable", None)
        if ws.snap_calls > n0: return states, errs
        guest = [s.get("_ws") for s in (states or [])[1:] if isinstance(s, dict) and isinstance(s.get("_ws"), dict)]
        if guest:
            for i, g in enumerate(guest): ws.log(dict(g, rule=g.get("rule", "R1"), step=i + 1, where="guest"))
            return states, errs
        if mode == "off" or not cfg["rule1"] or not states or errs:
            ws.log({"rule": "R1-uncovered", "why": "guest_batch", "waited_s": 0}); return states, errs
        ch = []
        try:
            ws.suspend = True; t_end = time.monotonic()
            r = ws.settle() if ws.channel in (None, "cdp") and ws._probe_ok is not False and not ws.page_ticks else None
            if r is not None and r.get("ticking"): ws.page_ticks = True; r = None
            last_t = (states[-1] or {}).get("_t") if isinstance(states[-1], dict) else None
            if r is not None and r.get("stable") and not r.get("changed") and not r.get("blocks_n") and isinstance(last_t, (int, float)) and \
                    r.get("t0_epoch_ms") and (r["t0_epoch_ms"] - (r.get("quiet0_ms") or 0)) <= last_t * 1000.0 - 50:
                ws.log({"rule": "R1-tail", "mode": "settle", "waited_s": round(time.monotonic() - t_end, 3), "stable": True, "why": "stable", "reads": 0,
                        "quiet0_ms": r.get("quiet0_ms"), "step": len(states) - 1, "fields_changed": [], "channel": ws.channel})
                return states, errs
            if r is not None:
                v = o_snap()
                tl = {"rule": "R1", "mode": "settle", "stable": bool(r.get("stable")), "why": "stable" if r.get("stable") else "cap", "reads": 1,
                      "waited_s": round(time.monotonic() - t_end, 3), "quiet0_ms": r.get("quiet0_ms")}
            else:
                prb = (lambda: dict(ws.probe() or {}, fp=None)) if ws.page_ticks and ws._probe_ok else ws.probe
                v, tl = RK.wait_stable(o_snap, probe=prb, cfg=cfg, ignore=tuple(ign) + tuple(sorted(ws.tickers)))
                if tl.get("tickers"): ws.tickers.update(tl["tickers"])
            last = states[-1] if isinstance(states[-1], dict) else {}
            ch = sorted(k for k in set(last) | set(v if isinstance(v, dict) else {}) if not str(k).startswith("_") and k not in ign and k not in ws.tickers
                        and RK.ws_key((last or {}).get(k)) != RK.ws_key((v or {}).get(k)))
            if ch:
                v2 = o_snap()
                tk = [k for k in ch if RK.ws_key((v or {}).get(k)) != RK.ws_key((v2 or {}).get(k))] if isinstance(v2, dict) else []
                if tk and len(tk) <= max(2, len(ch) // 2):
                    ws.tickers.update(tk); ch = [k for k in ch if k not in tk]; tl["tickers"] = tk
            if ch and isinstance(last, dict): last["_ws_tail"] = {"fields_changed": ch[:20]}
            tl.update(rule="R1-tail", step=len(states) - 1, fields_changed=ch[:20], channel=ws.channel); ws.log(tl)
        except Exception as e: ws.log({"rule": "ERR", "where": "tail", "err": repr(e)[:200]})
        finally: ws.suspend = False
        if ch and mode == "tail+escalate" and isinstance(task, dict):
            try:
                hr = getattr(mech, "health", None)
                if callable(hr): hr()
                t0 = time.monotonic(); s2, e2 = stepwise(task)
                ws.log({"rule": "R1-mode", "why": "escalated", "waited_s": 0, "dt": round(time.monotonic() - t0, 2), "op_errors": len(e2)})
                if not e2 and len(s2) == len(states):
                    kept_n = 0
                    for b, x in zip(states[1:], s2[1:]):
                        if isinstance(x, dict):
                            x["_ws_escalated"] = 1
                            kept_n += len(keep_transient(b, x, conf["transient"]))
                    if kept_n: ws.log({"rule": "R1-mode", "why": "escalated_kept_transient", "n": kept_n, "waited_s": 0})
                    return s2, e2
            except Exception as e: ws.log({"rule": "ERR", "where": "escalate", "err": repr(e)[:200]})
        return states, errs

    def _quiet(fn):
        def f(*a, **k):
            prev = ws.suspend; ws.suspend = True
            try: return fn(*a, **k)
            finally: ws.suspend = prev
        return f
    for nm in ("reset", "health", "heal"):
        fn = getattr(mech, nm, None)
        if callable(fn): setattr(mech, nm, _quiet(fn))
    mech.snapshot = snapshot; mech.do = do
    if o_prep is not None: mech.prepare = prepare
    if o_replay is not None: mech.replay = replay
    return mech


def timed_rules(mech, steps):
    ws = getattr(mech, "_ws", None)
    if not ws or not ws.cfg["rule2"]: return []
    return RK.timed_rules_for(steps, ws.conf["timed"])


def sleep_timed(mech, rules, since_s=0.0):
    ws = mech._ws; s, cut = RK.timed_wait_s(rules, ws.cfg, since_s)
    t0 = time.monotonic(); time.sleep(s)
    ws.log({"rule": "R2", "waited_s": round(time.monotonic() - t0, 3), "delay_s": max(r["delay_s"] for r in rules), "ops": [r["op"] for r in rules], "cut": cut})
    return s


def has_reload(mech, steps):
    ws = getattr(mech, "_ws", None)
    if not ws or not ws.cfg["rule3"]: return False
    if not (ws.conf.get("rule3_explicit") or ws.saw_save): return False
    return any((s or {}).get("op") in ws.conf["reload_ops"] for s in steps or [])


def assert_steps(task):
    try:
        ats = set()
        for te in task.get("tests") or []:
            if not isinstance(te, dict): continue
            for k in ("gate", "logic"):
                for x in te.get(k) or []:
                    if isinstance(x, dict) and isinstance(x.get("at"), int): ats.add(x["at"])
        if not ats: return None
        ats.add(len(task.get("clean_steps") or []))
        return ats
    except Exception: return None


def ctl_assert_steps(c, P):
    try:
        of = c.get("of"); t = None
        for rel in (("tasks", "pipe", "%s.json" % of), ("tasks", "heldout_candidates.json"), ("tasks", "ledger.json")):
            p = P(*rel)
            if not os.path.exists(p): continue
            L = json.load(open(p, encoding="utf-8")); L = L.get("tasks") if isinstance(L, dict) else L
            t = next((x for x in L or [] if isinstance(x, dict) and x.get("id") == of), None)
            if t: break
        ats = assert_steps(t) if t else None
        if not ats: return None
        oi = c.get("orig_idx") or []
        pos = {o: k for k, o in enumerate(oi) if o is not None}
        out = {len(c.get("clean_steps") or [])}
        for at in ats:
            if at <= 0: out.add(0); continue
            for k in range(at - 1, -1, -1):
                if k in pos: out.add(pos[k] + 1); break
        return out
    except Exception: return None
