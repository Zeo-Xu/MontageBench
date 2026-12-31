#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, hashlib, importlib, json, os, re, sys, time, uuid
import receipts as RC

SIGN_VERSION = "1.0"
COMPONENTS = {"probe_dep": SIGN_VERSION, "read_stable": "1.0"}
POS = ("dep", "precondition")


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def steps(c, part):
    v = c.get(part + "_steps")
    if v is None: v = c.get(part)
    return list(v) if isinstance(v, list) else []


def proj(snap, fields):
    snap = snap if isinstance(snap, dict) else {}
    return {f: snap.get(f) for f in fields} if fields else {k: v for k, v in snap.items() if not str(k).startswith("_")}


def diff(a, b, ignore=()):
    a = a or {}; b = b or {}
    return sorted(k for k in set(a) | set(b) if not str(k).startswith("_") and k not in ignore and J(a.get(k)) != J(b.get(k)))


def vkey_of(c):
    body = J([c.get("reader_view"), RC.norm_steps(steps(c, "read")), sorted(c.get("proj_fields") or [])])
    return "V" + hashlib.sha256(body.encode()).hexdigest()[:16]


def bkey_of(c):
    body = J([RC.norm_steps(steps(c, "setup")), c.get("reader_view"), RC.norm_steps(steps(c, "read")), sorted(c.get("proj_fields") or [])])
    return "B" + hashlib.sha256(body.encode()).hexdigest()[:16]


SETUP_NAME_ARGS = ("title", "name", "text", "label", "list", "folder", "tag", "project", "board", "card", "item")
SETUP_AWAY_RE = re.compile(r"(^|_)(delete|remove|trash|archive|complete|done|wont|abandon|hide|close|collapse|move|merge|clear|undo|restore|convert|rename|edit|update|set_title|retitle)(_|$)", re.I)
PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")


def _target_literal(v):
    parts = [p.strip() for p in PLACEHOLDER_RE.split(str(v or "")) if p.strip()]
    best = max(parts, key=len) if parts else ""
    return best if len(best) >= 2 else None


def setup_targets(c, cfg=None):
    cfg = cfg or {}
    name_args = tuple(cfg.get("name_args") or SETUP_NAME_ARGS)
    away = re.compile(cfg["away_ops_re"], re.I) if cfg.get("away_ops_re") else SETUP_AWAY_RE
    refs, moved = {}, set()
    for s in steps(c, "setup"):
        a = s.get("args") if isinstance(s.get("args"), dict) else {}
        r = a.get("ref")
        nm = None
        if isinstance(r, str) and r:
            nm = next((a[k] for k in name_args if isinstance(a.get(k), str) and a.get(k)), None)
            if nm is None: nm = next((v for k, v in a.items() if k != "ref" and isinstance(v, str) and len(v) >= 3 and v not in refs), None)
        lit = _target_literal(nm) if nm else None
        if lit and r not in refs:
            refs[r] = lit; continue
        if away.search(str(s.get("op") or "")):
            for v in a.values():
                if isinstance(v, str) and v in refs: moved.add(v)
    out = []
    for s in steps(c, "write"):
        a = s.get("args") if isinstance(s.get("args"), dict) else {}
        for k, v in a.items():
            if isinstance(v, str) and v in refs and v not in moved: out.append(refs[v])
            elif k in (cfg.get("target_args") or ()) and isinstance(v, str):
                lit = _target_literal(v)
                if lit: out.append(lit)
    return list(dict.fromkeys(out))


def missing_targets(targets, snap):
    txt = json.dumps(snap, ensure_ascii=False, default=str) if snap is not None else ""
    return [t for t in targets if t not in txt]


class MechRunner:

    def __init__(self, mech, app=None, form=None, setup_check=None):
        self.mech = mech; self.form = (form or "").lower()
        self.setup_check = setup_check
        if app is not None:
            import read_stable as RS
            self.RS = RS; self.mech = RS.wrap(mech, app, tool="deps_sign")
            ws = getattr(self.mech, "_ws", None)
            if ws is not None and self.form == "saas": ws.conf["rule3_explicit"] = True
        else: self.RS = None

    def _do(self, ops):
        errs = []
        for o in ops or []:
            try: self.mech.do(o["op"], o.get("args") or {})
            except Exception as e: errs.append({"op": o.get("op"), "err": repr(e)[:200]})
        return errs

    def ctx(self, cid, fields):
        ws = getattr(self.mech, "_ws", None)
        if ws: ws.ctx(task=cid); ws.fields = fields

    def take_ws(self):
        ws = getattr(self.mech, "_ws", None)
        if not ws: return None
        r = ws.take(); ws.fields = None; return r

    def run(self, c, write, recheck=None):
        ws = getattr(self.mech, "_ws", None)
        if recheck and ws: ws.saved_before_reload = bool(recheck.get("saved"))
        try:
            try: self.mech.reset()
            except Exception as e: return {"R": None, "errs": [{"op": "reset", "err": repr(e)[:200]}], "base_errs": []}
            e1 = self._do(steps(c, "setup"))
            sm = None
            if not write and not e1 and self.setup_check:
                tg = setup_targets(c, self.setup_check if isinstance(self.setup_check, dict) else None)
                if tg:
                    try: sm = missing_targets(tg, self.mech.snapshot())
                    except Exception: sm = None
            ew = self._do(steps(c, "write")) if write else []
            er = self._do(steps(c, "read"))
            if recheck and recheck.get("timed") and self.RS: self.RS.sleep_timed(self.mech, recheck["timed"])
            try: R = proj(self.mech.snapshot(), c.get("proj_fields"))
            except Exception as e: return {"R": None, "errs": e1 + ew + er + [{"op": "snapshot", "err": repr(e)[:200]}], "base_errs": []}
            if write: return {"R": R, "errs": e1 + ew + er, "base_errs": []}
            return {"R": R, "errs": e1, "base_errs": er, "setup_missing": sm}
        finally:
            if recheck and ws: ws.saved_before_reload = False

    def run_multi(self, c0, reads, write):
        try: self.mech.reset()
        except Exception as e: return {"Rs": [None] * len(reads), "errs": [{"op": "reset", "err": repr(e)[:200]}], "read_errs": [[] for _ in reads]}
        errs = self._do(steps(c0, "setup")) + (self._do(steps(c0, "write")) if write else [])
        Rs, rerrs = [], []
        for c in reads:
            self.ctx(c.get("cid"), list(c.get("proj_fields") or []))
            er = self._do(steps(c, "read"))
            try: R = proj(self.mech.snapshot(), c.get("proj_fields"))
            except Exception as e: R = None; er = er + [{"op": "snapshot", "err": repr(e)[:200]}]
            self.take_ws()
            Rs.append(R); rerrs.append(er)
        return {"Rs": Rs, "errs": errs, "read_errs": rerrs}

    def reveal(self, c):
        try:
            import reveal as RV
        except ImportError:
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "explore")); import reveal as RV
        ident = (c.get("needs_reveal") or {}).get("ident")
        if not RV.supported(self.mech): return None, {"why": "driver_no_reveal_hooks"}
        return RV.find_setup(self.mech, ident, steps(c, "setup"))

    def recheck_rules(self, c):
        if not self.RS or not getattr(self.mech, "_ws", None): return None
        timed = self.RS.timed_rules(self.mech, steps(c, "write"))
        saved = self.RS.has_reload(self.mech, steps(c, "setup") + steps(c, "write") + steps(c, "read"))
        if not timed and not saved: return None
        return {"timed": timed, "saved": bool(saved), "rules": (["R2"] if timed else []) + (["R3"] if saved else [])}

    def driver_cls(self):
        return type(self.mech)


class Signer:

    def __init__(self, runner, key=None, out=None, session=None, ignore=(), max_tries=2, meta=None, now=time.time, ui_cfg=None,
                 breaker=None, setup_check=True):
        self.r = runner; self.key = key; self.out = out; self.session = session or uuid.uuid4().hex[:12]
        self.breaker = breaker
        self.setup_check = setup_check
        self.ui_cfg = ui_cfg
        self.ignore = set(ignore or ()); self.max_tries = max_tries; self.meta = meta or {}; self.now = now
        self.baselines = {}        # bkey → {"R0", "random", "runs", "ref", "errs", "base_errs"}
        self.views = {}
        self.cand = {}
        self.receipts = {}
        self.warnings = []
        self.runs_total = 0
        self.mr_stats = {"groups": 0, "signed": 0, "fallback_order": 0, "fallback_other": 0, "fallback_setup_err": 0, "fallback_write_err": 0}

    def _ui_post(self, verdict, dif, rec):
        if verdict not in ("dep", "precondition") or not self.ui_cfg: return verdict
        import ui_diff as N6
        rf, rwhy, rdet = N6.read_fail(dif, self.ui_cfg, rec.get("R0"), rec.get("R1"), rec.get("writer"), rec.get("write"))
        if rf:
            rec.update(verdict_raw=verdict, read_fail={"why": rwhy, **rdet})
            rec["errs"] = (rec.get("errs") or []) + [{"op": "read", "err": "read_fail: " + rwhy}]; return "probe_error"
        if verdict != "dep": return verdict
        lab, why, det = N6.ui_judge(dif, self.ui_cfg, rec.get("writer"), rec.get("write"), rec.get("R0"), rec.get("R1"))
        if lab == "write_incomplete":
            rec.update(verdict_raw="dep", write_incomplete=why, ui_diff=det.get("kinds"))
            rec["errs"] = (rec.get("errs") or []) + [{"op": "write", "err": "write_incomplete: " + why}]; return "probe_error"
        if lab == "read_gap":
            rec.update(verdict_raw="dep", read_gap=why, ui_diff=det.get("kinds"))
            rec["errs"] = (rec.get("errs") or []) + [{"op": "read", "err": "read_gap: " + why}]; return "probe_error"
        if lab in ("NP-06", "NP-nav"):
            rec.update(verdict_raw="dep", np=lab, np_why=why, ui_diff=det.get("kinds")); return "no_dep"
        if lab == "account_state": rec["account_state"] = {"why": why, "diff_kinds": det.get("kinds")}
        return verdict

    def _run(self, c, write, recheck=None):
        self.runs_total += 1
        return self.r.run(c, write, recheck)

    def baseline(self, c):
        k = bkey_of(c); vk = vkey_of(c)
        b = self.baselines.get(k)
        if b is not None and not self.views.get(vk): return b, False, 0
        first = vk not in self.views
        x1 = self._run(c, False); xs = [x1]
        if first: xs.append(self._run(c, False))
        rnd = first and all(x["R"] is not None for x in xs) and bool(diff(xs[0]["R"], xs[1]["R"], self.ignore))
        if first: self.views[vk] = rnd
        nb = {"bkey": k, "vkey": vk, "R0": x1["R"], "R0b": xs[1]["R"] if first else None, "random": rnd, "random_view": bool(self.views.get(vk)),
              "runs": len(xs), "errs": sum((x["errs"] for x in xs), [])[:5], "base_errs": sum((x["base_errs"] for x in xs), [])[:5],
              "ref": "deps/baselines/%s.json" % k, "first_cid": c.get("cid"), "session": self.session, "ts": self.now()}
        sm = sorted({t for x in xs for t in (x.get("setup_missing") or [])})
        if sm: nb["setup_missing"] = sm
        if nb["errs"] or sm:
            nb["ref"] = None
        elif not self.views.get(vk):
            self.baselines[k] = nb; self._dump_baseline(nb)
        else: nb["ref"] = None
        return nb, True, len(xs)

    def _dump_baseline(self, b):
        if not self.out: return
        d = os.path.join(self.out, "baselines"); os.makedirs(d, exist_ok=True)
        rec = dict(b); rec["driver_class"] = getattr(self.r.driver_cls(), "__name__", None)
        try: rec["driver_sig"] = self.r.driver_cls().driver_sig()
        except Exception: rec["driver_sig"] = None
        json.dump(rec, open(os.path.join(d, b["bkey"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)

    def setup_issue(self, b):
        if not self.setup_check: return None
        if b.get("errs"):
            e = b["errs"][0]
            kind = "reset_error" if e.get("op") == "reset" else "setup_error"
            return {"kind": kind, "why": "基线趟%s报错 %s: %s" % ("复位" if kind == "reset_error" else "铺垫", e.get("op"), str(e.get("err"))[:160]), "errs": b["errs"][:3]}
        if b.get("setup_missing"):
            return {"kind": "target_missing", "missing": b["setup_missing"], "why": "铺垫后整页快照里找不到写步引用的对象 %s" % b["setup_missing"][:4]}
        return None

    def _note(self, cid, verdict, rec):
        if self.breaker is not None: self.breaker.note(cid, verdict, rec)

    def sign_candidate(self, c):
        cid = c["cid"]; fields = list(c.get("proj_fields") or [])
        if self.breaker is not None: self.breaker.check()
        if c.get("needs_reveal"):
            found, tele = self.r.reveal(c) if hasattr(self.r, "reveal") else (None, {"why": "runner_no_reveal"})
            if found is None:
                if tele.get("why") in ("driver_no_reveal_hooks", "driver_hooks_empty", "runner_no_reveal"):
                    self.warnings.append("驱动没实现 reveal 钩子(is_visible / reveal_candidates):%s 退回现行做法 —— 在 tier_config.deps_cfg.star_pages 指定所在页并给铺垫,或判测不了" % c.get("writer"))
                rec = {"dep_id": cid, "cid": cid, "writer": c.get("writer"), "reader_view": c.get("reader_view"), "verdict": "absent", "reveal": tele,
                       "setup": steps(c, "setup"), "write": steps(c, "write"), "read": steps(c, "read"), "proj_fields": fields, "modes": ["reveal"], "runs": 0,
                       "baseline_ref": None, "setup_template": None, "session": self.session, "ts": self.now(), "errs": []}
                self.receipts[cid] = rec; self.cand[cid] = {"verdict": "absent", "runs": 0, "receipts": ["deps/sign_log/%s.json" % cid], "baseline_ref": None}
                self._dump_receipt(rec); self._note(cid, "absent", rec)
                return "absent"
            c = dict(c, setup_steps=steps(c, "setup") + list(found), reveal_setup=list(found), reveal_tele=tele)
        self.r.ctx(cid, fields)
        runs0 = self.runs_total
        b, fresh, _ = self.baseline(c)
        modes = ["baseline" if fresh else "baseline_shared"]
        rec = {"dep_id": cid, "cid": cid, "writer": c.get("writer"), "reader_view": c.get("reader_view"), "reader": c.get("reader"),
               "writer_op": (steps(c, "write") or [{}])[0].get("op"), "reader_op": (steps(c, "read") or [{}])[-1].get("op") if steps(c, "read") else None,
               "field": (fields or [None])[0], "proj_fields": fields, "setup": steps(c, "setup"), "write": steps(c, "write"), "read": steps(c, "read"),
               "src_task": c.get("src_task"), "sources": c.get("sources"), "baseline_ref": b["ref"], "setup_template": b["bkey"],
               "random_view": bool(b["random_view"]), "session": self.session}
        rec.update({k: v for k, v in self.meta.items() if k not in rec})
        if c.get("reveal_setup") is not None: rec["reveal_setup"] = c["reveal_setup"]; rec["reveal"] = c.get("reveal_tele")
        R0 = b["R0"]
        si = self.setup_issue(b)
        if si:
            verdict, dif, R1, R1b, ws_re = "probe_error", [], None, None, None
            if si["kind"] == "setup_error": rec["errs"] = [{"op": "setup", "err": "setup_incomplete: " + si["why"]}] + list(b.get("errs") or [])[:4]
            elif si["kind"] == "target_missing": rec["errs"] = [{"op": "setup", "err": "setup_incomplete: " + si["why"]}]
            else: rec["errs"] = list(b.get("errs") or [])[:5]
            rec["setup_incomplete"] = {k: v for k, v in si.items() if k != "errs"}
        else:
            x = self._run(c, True); modes.append("with_a"); R1 = x["R"]
            verdict, dif, R1b, ws_re = None, [], None, None
            if x["errs"] or R1 is None:
                verdict = "probe_error"; rec["errs"] = x["errs"][:5]
            elif b["base_errs"] or R0 is None:
                y = self._run(c, True); modes.append("with_a_confirm"); R1b = y["R"]
                if not y["errs"] and R1b is not None and not diff(R1, R1b, self.ignore):
                    verdict = "precondition"; dif = ["__reader_requires_writer__"]
                else: verdict = "probe_error"; rec["errs"] = (y["errs"] or [{"op": "?", "err": "write pass unstable with failing baseline"}])[:5]
                rec["base_errs"] = b["base_errs"][:3]
            elif b["random"] or b["random_view"]:
                verdict = "random"; dif = diff(R0, R1, self.ignore); rec["errs"] = [{"op": "?", "err": "baseline unstable across 2 runs (random view)"}]
            else:
                dif = diff(R0, R1, self.ignore)
                if not dif:
                    rr = self.r.recheck_rules(c)
                    if rr:
                        xr0 = self._run(c, False, rr); xr1 = self._run(c, True, rr); modes.append("recheck")
                        ws_re = {"rules": rr.get("rules"), "R0": xr0["R"], "R1": xr1["R"], "errs": (xr0["errs"] + xr1["errs"])[:3]}
                        if not ws_re["errs"] and xr0["R"] is not None and xr1["R"] is not None:
                            d2 = diff(xr0["R"], xr1["R"], self.ignore); ws_re["diff"] = d2
                            if d2: R0, R1, dif = xr0["R"], xr1["R"], d2; ws_re["kind"] = "timed" if rr.get("timed") else "saved_reload"
                if not dif: verdict = "no_dep"
                else:
                    y = self._run(c, True, ws_re and ws_re.get("kind") and self.r.recheck_rules(c)); modes.append("with_a_confirm"); R1b = y["R"]
                    if y["errs"] or R1b is None: verdict = "probe_error"; rec["errs"] = y["errs"][:5]
                    elif diff(R1, R1b, self.ignore): verdict = "random"; rec["errs"] = [{"op": "?", "err": "with-A unstable across 2 runs"}]
                    else: verdict = "dep"
        rec["R0"], rec["R1"] = R0, R1
        verdict = self._ui_post(verdict, dif, rec)
        runs = self.runs_total - runs0
        rec.update(R0=R0, R1=R1, R1_confirm=R1b, diff=dif, stable=verdict in ("dep", "no_dep", "precondition"), verdict=verdict,
                   kind={"precondition": "precondition"}.get(verdict) or (ws_re or {}).get("kind"), modes=modes, runs=runs)
        rec.setdefault("errs", [])
        if ws_re: rec["ws_recheck"] = ws_re
        ws = self.r.take_ws()
        if ws: rec["wait_stable"] = ws
        rec["ts"] = self.now()
        self.receipts[cid] = rec
        self.cand[cid] = {"verdict": verdict, "runs": runs, "receipts": ["deps/sign_log/%s.json" % cid], "baseline_ref": b["ref"]}
        self._dump_receipt(rec); self._note(cid, verdict, rec)
        return verdict

    def _dump_receipt(self, rec):
        if self.key is not None:
            st = rec["setup"] + rec["write"] + rec["read"]
            RC.stamp(rec, self.key, mech=self.r.driver_cls(), steps=st, fields=rec["proj_fields"] or None, components=dict(COMPONENTS),
                     tool_files={"probe_dep": os.path.abspath(__file__)}, setup_template=rec["setup_template"], baseline_ref=rec["baseline_ref"])
        if not self.out: return
        d = os.path.join(self.out, "sign_log"); os.makedirs(d, exist_ok=True)
        json.dump(rec, open(os.path.join(d, "%s.json" % rec["cid"]), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)

    REFRESH_OPS = ("reload", "restart", "relaunch", "app_restart")

    @staticmethod
    def write_key(c):
        return "M" + hashlib.sha256(J([c.get("writer"), RC.norm_steps(steps(c, "setup")), RC.norm_steps(steps(c, "write"))]).encode()).hexdigest()[:16]

    def mr_order(self, group):
        def refresh(c):
            return c.get("distance") in ("reload", "restart") or any((x or {}).get("op") in self.REFRESH_OPS for x in steps(c, "read"))
        return sorted(group, key=lambda c: (refresh(c), str(c.get("reader_view")), str(c.get("cid"))))

    def _mr_run(self, c0, order, write):
        self.runs_total += 1
        return self.r.run_multi(c0, order, write)

    def sign_multi(self, group):
        out = {}
        group = [c for c in group if c["cid"] not in self.cand]
        single = [c for c in group if c.get("needs_reveal") or self.r.recheck_rules(c)]
        order = self.mr_order([c for c in group if c not in single])
        if len(order) < 2 or not hasattr(self.r, "run_multi"):
            for c in group: out[c["cid"]] = self.sign_candidate(c)
            return out
        gid = self.write_key(order[0]); runs0 = self.runs_total
        ctl1 = self._mr_run(order[0], order, False); ctl2 = self._mr_run(order[0], order, False)
        st = self.mr_stats; st["groups"] += 1
        if ctl1["errs"] or ctl2["errs"]:
            st["fallback_setup_err"] += len(order)
            for c in group: out[c["cid"]] = self.sign_candidate(c)
            return out
        w1 = self._mr_run(order[0], order, True)
        if w1["errs"]:
            st["fallback_write_err"] += len(order)
            for c in group: out[c["cid"]] = self.sign_candidate(c)
            return out
        n = len(order); pre = [None] * n; fallback = set(); first_err = None
        for i, c in enumerate(order):
            if first_err is not None and i > first_err: fallback.add(i); continue
            e_ctl = ctl1["read_errs"][i] or ctl2["read_errs"][i]; e_w = w1["read_errs"][i]
            if e_w or w1["Rs"][i] is None:
                first_err = i if first_err is None else first_err; fallback.add(i); continue
            if e_ctl: pre[i] = "pre?"; first_err = i if first_err is None else first_err; continue
            if ctl1["Rs"][i] is None or ctl2["Rs"][i] is None: fallback.add(i); continue
            if diff(ctl1["Rs"][i], ctl2["Rs"][i], self.ignore): pre[i] = "random"; continue
            pre[i] = "dep?" if diff(ctl1["Rs"][i], w1["Rs"][i], self.ignore) else "no_dep"
        w2 = None
        if any(p in ("dep?", "pre?") for p in pre): w2 = self._mr_run(order[0], order, True)
        guard = {}
        for i, c in enumerate(order):
            if i in fallback or pre[i] in (None, "pre?"): continue
            b, _f, _n = self.baseline(c)
            same = b["R0"] is not None and not b["base_errs"] and not self.views.get(b["vkey"]) and not diff(b["R0"], ctl1["Rs"][i], self.ignore)
            guard[i] = {"baseline_ref": b["ref"], "same": bool(same), "diff": [] if same else diff(b["R0"], ctl1["Rs"][i], self.ignore)}
            if not same and pre[i] != "random": fallback.add(i)
        share = (self.runs_total - runs0) / max(1, n - len(fallback))
        for i, c in enumerate(order):
            if i in fallback: continue
            p = pre[i]; R1b = None; dif = diff(ctl1["Rs"][i], w1["Rs"][i], self.ignore); errs = []
            if p == "dep?":
                R1b = (w2 or {}).get("Rs", [None] * n)[i]
                if (w2 or {}).get("errs") or (w2 or {}).get("read_errs", [[]] * n)[i] or R1b is None: fallback.add(i); continue
                v = "random" if diff(w1["Rs"][i], R1b, self.ignore) else "dep"
                if v == "random": errs = [{"op": "?", "err": "with-A unstable across 2 runs (multi_read)"}]
            elif p == "pre?":
                R1b = (w2 or {}).get("Rs", [None] * n)[i]
                if (w2 or {}).get("errs") or (w2 or {}).get("read_errs", [[]] * n)[i] or R1b is None or diff(w1["Rs"][i], R1b, self.ignore):
                    fallback.add(i); continue
                v = "precondition"; dif = ["__reader_requires_writer__"]
            elif p == "random": v = "random"; errs = [{"op": "?", "err": "baseline unstable across 2 runs (multi_read control)"}]
            else: v = "no_dep"
            ui_rec = {"writer": c.get("writer"), "write": steps(c, "write"), "R0": ctl1["Rs"][i], "R1": w1["Rs"][i]}
            if v in ("dep", "precondition"): v = self._ui_post(v, dif, ui_rec)
            for k_ in ("writer", "write", "R0", "R1"): ui_rec.pop(k_, None)
            cid = c["cid"]; fields = list(c.get("proj_fields") or [])
            rec = {"dep_id": cid, "cid": cid, "writer": c.get("writer"), "reader_view": c.get("reader_view"), "reader": c.get("reader"),
                   "writer_op": (steps(c, "write") or [{}])[0].get("op"), "reader_op": (steps(c, "read") or [{}])[-1].get("op") if steps(c, "read") else None,
                   "field": (fields or [None])[0], "proj_fields": fields, "setup": steps(c, "setup"), "write": steps(c, "write"), "read": steps(c, "read"),
                   "src_task": c.get("src_task"), "sources": c.get("sources"), "baseline_ref": (guard.get(i) or {}).get("baseline_ref"),
                   "setup_template": bkey_of(c), "random_view": p == "random", "session": self.session,
                   "R0": ctl1["Rs"][i], "R0b": ctl2["Rs"][i], "R1": w1["Rs"][i], "R1_confirm": R1b, "diff": dif, "verdict": v,
                   "stable": v in ("dep", "no_dep", "precondition"), "kind": "precondition" if v == "precondition" else None,
                   "modes": ["mr_control", "mr_control2", "mr_with_a"] + (["mr_confirm"] if R1b is not None else []), "runs": round(share, 3), "errs": errs,
                   "multi_read": {"group": gid, "pos": i, "order": [x["cid"] for x in order],
                                  "trips": {"control": ["%s:c1" % gid, "%s:c2" % gid], "with_a": "%s:w1" % gid, "confirm": ("%s:w2" % gid) if R1b is not None else None},
                                  "read_at": {"control": i, "with_a": i, "confirm": i if R1b is not None else None}, "guard": guard.get(i)},
                   "ts": self.now()}
            if p == "pre?": rec["base_errs"] = (ctl1["read_errs"][i] or ctl2["read_errs"][i])[:3]
            rec.update(ui_rec)
            rec.update({k: v_ for k, v_ in self.meta.items() if k not in rec})
            self.receipts[cid] = rec
            self.cand[cid] = {"verdict": v, "runs": round(share, 3), "receipts": ["deps/sign_log/%s.json" % cid], "baseline_ref": rec["baseline_ref"], "multi_read": gid}
            self._dump_receipt(rec); out[cid] = v; st["signed"] += 1
            self._note(cid, v, rec)
        st["fallback_order"] += sum(1 for i in fallback if i in guard and not guard[i]["same"])
        st["fallback_other"] += sum(1 for i in fallback if not (i in guard and not guard[i]["same"]))
        for i in sorted(fallback): out[order[i]["cid"]] = self.sign_candidate(order[i])
        for c in single: out[c["cid"]] = self.sign_candidate(c)
        return out

    def sign_cids(self, cids, cands, multi_read=False):
        todo = [cands[c] for c in dict.fromkeys(cids) if c in cands and c not in self.cand]
        out = {}
        if not multi_read:
            for c in todo: out[c["cid"]] = self.sign_candidate(c)
            return out
        groups = {}
        for c in todo: groups.setdefault(self.write_key(c), []).append(c)
        for k in sorted(groups):
            g = groups[k]
            if len(g) >= 2: out.update(self.sign_multi(g))
            else: out[g[0]["cid"]] = self.sign_candidate(g[0])
        return out

    def prefetch_classes(self, classes, cands, only=None):
        want = []
        for k in sorted(x for x in classes if not x.startswith("_")):
            v = classes[k]
            if v.get("status") == "shallow_sampled": continue
            order = list(v.get("order") or ([v.get("rep")] + [m for m in v.get("members") or [] if m != v.get("rep")]))
            if only and not (set(order) & only): continue
            if not order: continue
            want.append(order[0])
            if v.get("mode") == "rep_review":
                rv = v.get("review") if v.get("review") and v.get("review") != order[0] else (order[1] if len(order) > 1 else None)
                if rv: want.append(rv)
        return self.sign_cids(want, cands, multi_read=True)

    def _v(self, cid, cands):
        if cid in self.cand: return self.cand[cid]["verdict"]
        c = cands.get(cid)
        if c is None: return None
        return self.sign_candidate(c)

    def sign_class(self, cid_order, cands, cls=None):
        mode = (cls or {}).get("mode")
        if mode == "rep_review": return self._rep_review(list(cid_order), cands, cls)
        if mode == "expanded" and (cls or {}).get("subs"): return self._expand(cands, cls, [], None, (cls or {}).get("expand_reason") or "expanded")
        return self._e3(list(cid_order), cands)

    def _e3(self, cid_order, cands):
        tried = []
        for cid in cid_order:
            if len(tried) >= self.max_tries: break
            v = self._v(cid, cands)
            if v is None: continue
            tried.append(cid)
            if v in POS: return {"verdict": "signed", "by": [cid], "tried": tried}
            if v == "probe_error": return {"verdict": "pending", "by": [], "tried": tried, "reason": "probe_error"}
            if v == "absent": tried.pop(); continue
        if not tried:
            if any((self.cand.get(x) or {}).get("verdict") == "absent" for x in cid_order):
                return {"verdict": "absent", "by": [], "tried": [x for x in cid_order if x in self.cand], "reason": "control_not_reachable"}
            return {"verdict": "pending", "by": [], "tried": [], "reason": "no_member"}
        vs = [self.cand[x]["verdict"] for x in tried]
        if "no_dep" in vs: return {"verdict": "no_dep", "by": [], "tried": tried}
        return {"verdict": "no_dep", "by": [], "tried": tried, "reason": "random_reader"}

    def _first(self, order, cands, skip=()):
        for cid in order:
            if cid in skip: continue
            v = self._v(cid, cands)
            if v is None or v == "absent": continue
            return cid, v
        return None, None

    def _rep_review(self, order, cands, cls):
        rep, a = self._first(order, cands)
        if rep is None:
            r = self._e3(order, cands); r["mode"] = "rep_review"; return r
        if a == "probe_error": return {"verdict": "pending", "by": [], "tried": [rep], "reason": "probe_error", "mode": "rep_review"}
        rv0 = cls.get("review")
        rv_order = ([rv0] if rv0 and rv0 != rep else []) + [x for x in order if x not in (rep, rv0)]
        rv, b = self._first(rv_order, cands)
        if rv is None:
            return {"verdict": "signed" if a in POS else "no_dep", "by": [rep] if a in POS else [], "tried": [rep], "review": None,
                    "reason": "no_review_member", "mode": "rep_review"}
        if b == "probe_error": return {"verdict": "pending", "by": [], "tried": [rep, rv], "reason": "probe_error", "mode": "rep_review"}
        if (a in POS) == (b in POS):
            r = {"verdict": "signed" if a in POS else "no_dep", "by": [rep, rv] if a in POS else [], "tried": [rep, rv], "review": rv, "mode": "rep_review"}
            if a not in POS and a == b == "random": r["reason"] = "random_reader"
            return r
        if not cls.get("subs"):
            pos = rep if a in POS else rv
            return {"verdict": "signed", "by": [pos], "tried": [rep, rv], "review": rv, "mode": "rep_review", "reason": "review_disagree_single_sub"}
        return self._expand(cands, cls, [rep, rv], rv, "review_disagree")

    def _expand(self, cands, cls, tried0, rv, reason):
        res = {}
        for sk, so in sorted((cls.get("subs") or {}).items()):
            r = self._e3(list(so), cands); r["members"] = list(so); res[sk] = r
        vs = [r["verdict"] for r in res.values()]
        verdict = "pending" if "pending" in vs else "signed" if "signed" in vs else "absent" if all(v == "absent" for v in vs) else "no_dep"
        return {"verdict": verdict, "by": sorted({b_ for r in res.values() for b_ in r.get("by") or []}),
                "tried": sorted({t for r in res.values() for t in r.get("tried") or []} | set(tried0)), "review": rv, "mode": cls.get("mode"),
                "reason": reason, "expanded": res}

    def sign_all(self, classes, cands, only=None):
        cls_out = {}
        n0 = len(self.cand)
        for k in sorted(x for x in classes if not x.startswith("_")):
            v = classes[k]
            order = list(v.get("order") or ([v.get("rep")] + [m for m in v.get("members") or [] if m != v.get("rep")]))
            if only and not (set(order) & only): continue
            if v.get("status") == "shallow_sampled":
                cls_out[k] = {"verdict": "shallow_sampled", "by": [], "tried": [], "samples": v.get("shallow_samples") or []}; continue
            cls_out[k] = self.sign_class(order, cands, v)
        cand_out = {}
        for k, v in classes.items():
            if k.startswith("_") or k not in cls_out: continue
            r = cls_out[k]
            for m in v.get("members") or []:
                if m in self.cand: cand_out[m] = dict(self.cand[m], class_id=k); continue
                sub = next((x for x in (r.get("expanded") or {}).values() if m in (x.get("members") or [])), None)
                vv = (sub or r)["verdict"]
                cand_out[m] = {"verdict": "inferred:" + vv, "runs": 0, "receipts": [], "class_id": k, "by": list((sub or r).get("by") or [])}
        n = len(cand_out)
        meta = {"session": self.session, "version": SIGN_VERSION, "runs_total": self.runs_total, "n_candidates": n,
                "n_signed_this_session": len(self.cand) - n0,
                "runs_per_candidate_signed": round(self.runs_total / max(1, len(self.cand) - n0), 3), "runs_per_candidate_all": round(self.runs_total / max(1, n), 3),
                "n_baselines": len(self.baselines), "n_views": len(self.views), "random_views": sum(1 for v in self.views.values() if v), "warnings": sorted(set(self.warnings))[:50], "ts": self.now()}
        if self.mr_stats["groups"]: meta["multi_read"] = dict(self.mr_stats)
        return {"candidates": cand_out, "classes": cls_out, "_meta": meta}

    def preload(self, verdicts):
        n = 0
        for cid, v in ((verdicts or {}).get("candidates") or {}).items():
            x = str(v.get("verdict") or "")
            if x and not x.startswith("inferred") and x not in ("probe_error", "unsigned", "shallow_sampled"):
                self.cand[cid] = {k: v.get(k) for k in ("verdict", "runs", "receipts", "baseline_ref")}; n += 1
        return n


# ============================================================================ CLI
def load_mech(spec, endpoint, app):
    for p in (app, os.path.join(app, "mech"), os.path.join(app, "tools")): sys.path.insert(0, p)
    mod, cls = spec.split(":"); return getattr(importlib.import_module(mod), cls)(endpoint)


def plan(classes, cands, only=None):
    seen_b = set(); seen_v = set(); rows = []; est = 0.0
    for k in sorted(x for x in classes if not x.startswith("_")):
        v = classes[k]; order = list(v.get("order") or v.get("members") or [])
        if only and not (set(order) & only): continue
        rep = order[0] if order else None; c = cands.get(rep) or {}
        bk = bkey_of(c) if c else None; vk = vkey_of(c) if c else None
        nb = 0 if bk in seen_b else (1 if vk in seen_v else 2); seen_b.add(bk); seen_v.add(vk); e = nb + 1 + 0.5
        est += e
        rows.append("%s rep=%s  members=%d  writer=%s  view=%s  dist=%s  bkey=%s%s  est_runs≈%.1f" % (
            k, rep, len(v.get("members") or []), c.get("writer"), c.get("reader_view"), c.get("distance"), bk, {0: "(共享)", 1: "(新基线×1)", 2: "(新读视图,基线×2)"}[nb], e))
    return rows, est


def merge_verdicts(vp, res, extra):
    old = json.load(open(vp, encoding="utf-8")) if os.path.exists(vp) else {"candidates": {}, "classes": {}}
    old.setdefault("candidates", {}).update(res.get("candidates") or {})
    old.setdefault("classes", {}).update(res.get("classes") or {})
    for cid, v in (extra or {}).items():
        prev = old["candidates"].get(cid) or {}
        old["candidates"][cid] = dict(v, class_id=v.get("class_id") or prev.get("class_id"))
    if res.get("_meta"): old["_meta"] = dict(old.get("_meta") or {}, **res["_meta"])
    json.dump(old, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return old


def sign_factorized(app, a, S, classes, cands, fzv, mode, vp):
    import factorize as FZ, scale as SC
    from collections import Counter
    for rnd in range(1, max(1, a.rounds) + 1):
        sl = [e["cid"] for e in fzv.get("sign_list") or [] if e["cid"] in cands and e["cid"] not in S.cand]
        cls_mode = {k: classes[k] for k, p in (fzv.get("classes") or {}).items() if p.get("state") == "class" and k in classes}
        if not sl and not cls_mode: break
        print("sign[两段式 第 %d 轮]:签收清单 %d 条(%s),按类签 %d 类" % (rnd, len(sl), mode, len(cls_mode)))
        got = S.sign_cids(sl, cands, multi_read=(mode == "multi_read"))
        if cls_mode and mode == "multi_read": S.prefetch_classes(cls_mode, cands)
        res = S.sign_all(dict(cls_mode, _meta={}), cands) if cls_mode else {"candidates": {}, "classes": {}, "_meta": None}
        extra = {c: dict(S.cand[c]) for c in got if c in S.cand}
        merge_verdicts(vp, res, extra)
        av = FZ.run(app)
        av.pop("_plan", None)
        print(FZ.render(av))
        fzv = SC.factorized_view(app, classes)[0]
        if not fzv: print("sign: 两段式在本轮后失效(%s),剩余按类签:重跑 montage-forge deps sign" % (av.get("reason"))); break
        if cls_mode: break
    V = json.load(open(vp, encoding="utf-8"))
    print("sign: 类结论 %s;真机趟数 %d → %s" % (dict(Counter(v.get("verdict") for v in V.get("classes", {}).values())), S.runs_total, vp))
    if S.mr_stats["groups"]: print("sign: 一写多读 %s" % S.mr_stats)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="E6 依赖签收")
    ap.add_argument("--app", default="."); ap.add_argument("--mech"); ap.add_argument("--endpoint")
    ap.add_argument("--classes", default=None); ap.add_argument("--candidates", default=None)
    ap.add_argument("--only", default=None); ap.add_argument("--session", default=None); ap.add_argument("--form", default=None)
    ap.add_argument("--max-tries", type=int, default=2); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--vms", type=int, default=None, help="预算估时用的并行度(缺省 1)")
    ap.add_argument("--fresh", action="store_true", help="不预载旧 verdicts.json 的候选级直接结论(缺省预载:新归并下已签候选不重签)")
    ap.add_argument("--mode", choices=("single", "multi_read"), default=None,
                    help="single = 每条候选单签(缺省);multi_read = 一写多读(同写端组一趟写、按固定顺序读全部读视图;tier_config.deps_cfg.sign_mode 也可设)")
    ap.add_argument("--rounds", type=int, default=3, help="两段式生效时:签收清单 → 重算预测 的最多轮数")
    ap.add_argument("--resume-after-fix", action="store_true",
                    help="出错率熔断后修完驱动 / 铺垫再续签(没有这个参数,熔断状态下拒签,退出码 5;见 tools/deps/breaker.py)")
    ap.add_argument("--fix-note", default=None, help="--resume-after-fix 时记一句修了什么(写进 deps/sign_breaker.json history)")
    ap.add_argument("--coldstart", action="store_true",
                    help="两段式冷启动:只签 deps/deps_mode_auto.json 里的冷启动代表类(每个 实体.属性 × 读者族 格 1 个),签完自动重跑留出验证")
    a = ap.parse_args(argv)
    import classes as CL
    app = os.path.abspath(a.app); dd = os.path.join(app, "deps")
    cl_p = a.classes or os.path.join(dd, "classes.json"); cp = a.candidates or os.path.join(dd, "candidates.jsonl")
    cands = {c["cid"]: c for c in CL.load_jsonl(cp) if c.get("cid")}
    if not cands: print("sign: 候选为空 %s" % cp); return 2
    classes = json.load(open(cl_p, encoding="utf-8")) if os.path.exists(cl_p) else CL.build(list(cands.values()), CL.app_form(app, a.form))
    only = set(a.only.split(",")) if a.only else None
    if a.coldstart:
        import factorize as FZ
        cs = FZ.coldstart_cids(app)
        if not cs: print("sign --coldstart:deps/deps_mode_auto.json 里没有冷启动代表(先 montage-forge deps classes / montage-forge deps factorize --auto)"); return 2
        only = set(cs); print("sign --coldstart:冷启动代表 %d 条(按类签它们所在的类)" % len(only))
    import scale as SC
    tcfg = (SC.tier(app).get("deps_cfg") or {})
    mode = a.mode or ("multi_read" if str(tcfg.get("sign_mode") or "") == "multi_read" else "single")
    fzv, fz_why = SC.factorized_view(app, classes)
    if not fzv and not only and not a.dry_run:
        import factorize as FZ
        if FZ.mode_on(app) and fz_why and ("attr_view" in fz_why or "改过" in fz_why):
            print("sign: 两段式开着(%s)但 %s → 先跑 montage-forge deps factorize" % (FZ.mode_src(app)[1], fz_why))
            _av = FZ.run(app); _av.pop("_plan", None); print(FZ.render(_av))
            fzv, fz_why = SC.factorized_view(app, classes)
    if a.dry_run:
        if fzv and not only:
            sl = [e for e in fzv.get("sign_list") or [] if e["cid"] in cands]
            print("sign --dry-run(两段式生效,签收方式 %s):签收清单 %d 条 %s;按类签 %d 类" % (
                mode, len(sl), dict(__import__("collections").Counter(e["kinds"][0] for e in sl)),
                sum(1 for p in (fzv.get("classes") or {}).values() if p.get("state") == "class")))
            if mode == "multi_read":
                g = {}
                for e in sl: g.setdefault(Signer.write_key(cands[e["cid"]]), []).append(e["cid"])
                print("  一写多读:%d 个写端组(≥2 条的 %d 组)" % (len(g), sum(1 for v in g.values() if len(v) >= 2)))
        else:
            if fz_why: print("sign --dry-run:两段式未生效(%s),按类签" % fz_why)
            rows, est = plan(classes, cands, only)
            print("\n".join(rows)); print("sign --dry-run: 等价类 %d,候选 %d,预计真机趟数 ≈ %.0f(不含'代表不成立再签 1 个成员')" % (len(rows), len(cands), est))
        print(SC.render(SC.budget(app, a.vms, "sign", classes=classes, cands=list(cands.values()))))
        import breaker as BR
        print(BR.render_state(BR.state(app)))
        return 0
    if not a.mech or not a.endpoint: print("sign: 需要 --mech / --endpoint(或 --dry-run)"); return 2
    import breaker as BR
    ok_, msg_ = BR.guard(app, a.resume_after_fix, a.fix_note)
    if msg_: print("sign: " + msg_)
    if not ok_: return BR.EXIT_TRIPPED
    if not only:
        b = SC.budget(app, a.vms, "sign", classes=classes, cands=list(cands.values()))
        print(SC.render(b))
        if (b.get("merge_health") or {}).get("degraded"):
            print("sign: merge_degraded —— 先补数据模型(实体挂接 / 读者族)再生成候选、归并,不签"); return 4
        if b["blocked"] and not b["approved"]: print("sign: 预算闸拦下(%s),需人工在 gate_approvals 批准 sign_budget 才全量签" % ";".join(b["reasons"])); return 4
    lock = os.path.join(app, "logs", "record.lock")
    if os.path.exists(lock):
        try: pid = int(open(lock).read().strip() or 0)
        except Exception: pid = 0
        try: alive = pid > 0 and (os.kill(pid, 0) is None)
        except PermissionError: alive = True
        except OSError: alive = False
        if alive: print("sign: target VM busy pid", pid); return 3
    os.makedirs(os.path.dirname(lock), exist_ok=True); open(lock, "w").write(str(os.getpid()))
    try:
        import probe as P
        key = P._secret()
        mech = load_mech(a.mech, a.endpoint, app)
        sck = setup_check_cfg(app)
        runner = MechRunner(mech, app, CL.app_form(app, a.form), setup_check=sck)
        import ui_diff as _UD
        import hashlib as _hl
        ep_sig = _hl.sha256(str(a.endpoint or "").encode()).hexdigest()[:12]
        S = Signer(runner, key=key, out=dd, session=a.session, max_tries=a.max_tries, meta={"mech_class": a.mech, "endpoint_sha12": ep_sig},
                   ui_cfg=_UD.ui_config(app), setup_check=bool(sck))
        S.breaker = BR.Breaker(app, S.session)
        vp = os.path.join(dd, "verdicts.json")
        old0 = json.load(open(vp, encoding="utf-8")) if os.path.exists(vp) else {}
        if not a.fresh: print("sign: 预载旧候选级直接结论 %d 条(不重签)" % S.preload(old0))
        try:
            rc_ = _sign_body(app, a, S, classes, cands, fzv, fz_why, mode, vp, only, old0)
            print("sign: " + BR.render_round(S.breaker.close_round("sign")))
            return rc_
        except BR.BreakerTripped as e:
            print("sign: " + BR.render_round(S.breaker.close_round("sign", tripped=True)))
            fresh = {c: dict(v) for c, v in S.cand.items() if c in S.receipts}
            if fresh: merge_verdicts(vp, {"candidates": {}, "classes": {}, "_meta": None}, fresh)
            print("sign: 出错率熔断,本进程停签(已签 %d 条的候选级结论已合并进 verdicts.json;类结论没动,续签后照常按类判)" % len(fresh))
            print(str(e))
            print("sign: 修完后 montage-forge deps sign --resume-after-fix [--fix-note \"修了什么\"] … 续签")
            return BR.EXIT_TRIPPED
    finally:
        if os.path.exists(lock): os.remove(lock)


def setup_check_cfg(app):
    try: tc = json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8")) or {}
    except Exception: tc = {}
    v = (tc.get("deps_cfg") or {}).get("setup_selfcheck", {})
    if v is False: return None
    return v if isinstance(v, dict) and v else {"enabled": True}


def _sign_body(app, a, S, classes, cands, fzv, fz_why, mode, vp, only, old0):
    dd = os.path.join(app, "deps")
    if True:
        if fzv and not only:
            return sign_factorized(app, a, S, classes, cands, fzv, mode, vp)
        if fzv and only:
            got = S.sign_cids(sorted(only), cands, multi_read=(mode == "multi_read"))
            merge_verdicts(vp, {"candidates": {}, "classes": {}, "_meta": None}, {c: dict(S.cand[c]) for c in got if c in S.cand})
            from collections import Counter
            print("sign[两段式 --only]:签 %d 条 %s(%s);全部批次签完后重跑 montage-forge deps factorize" % (len(got), dict(Counter(got.values())), mode))
            return 0
        if fz_why: print("sign: 两段式未生效(%s),按类签" % fz_why)
        if mode == "multi_read": print("sign: 一写多读预取 %d 条" % len(S.prefetch_classes(classes, cands, only)))
        res = S.sign_all(classes, cands, only)
        if not only and not a.fresh:
            for cid, v in (old0.get("candidates") or {}).items():
                if cid not in res["candidates"] and not str(v.get("verdict") or "").startswith("inferred"): res["candidates"][cid] = dict(v, orphan=True)
        if only and os.path.exists(vp):
            old = json.load(open(vp, encoding="utf-8"))
            old.get("candidates", {}).update(res["candidates"]); old.get("classes", {}).update(res["classes"]); old["_meta"] = res["_meta"]; res = old
        json.dump(res, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        from collections import Counter
        print("sign: 类结论 %s;候选结论 %s;真机趟数 %d(每签 1 条 %.2f)→ %s" % (
            dict(Counter(v["verdict"] for v in res["classes"].values())), dict(Counter(v["verdict"] for v in res["candidates"].values())),
            res["_meta"]["runs_total"], res["_meta"]["runs_per_candidate_signed"], vp))
        if a.coldstart:
            import factorize as FZ
            r_ = FZ.auto_trial(app, write=True)
            print(FZ.render_auto(r_))
        return 0


if __name__ == "__main__": sys.exit(main())
