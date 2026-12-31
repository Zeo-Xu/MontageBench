#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import hashlib, inspect, json, math, os, sys, time

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path: sys.path.insert(0, _LIB)
import readkit as RK

ALL_VISIBLE = {"*": True}
MB_VERSION = "1.0"
REQUIRED_DECL = ("DRIVER_VERSION", "VIS_MAP", "OP_CONTROLS", "FIELD_READERS", "TIMED_WRITERS")


def _src(obj):
    try: return inspect.getsource(obj)
    except (OSError, TypeError): return repr(obj)


def _h(s): return hashlib.sha256(s.encode("utf-8") if isinstance(s, str) else s).hexdigest()


def _J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False, default=repr)


class Mechanic:
    DRIVER_VERSION = None
    VIS_MAP = None
    OP_CONTROLS = None
    FIELD_READERS = None
    TIMED_WRITERS = None
    OP_ERR_BASE = None
    ENTITY_ATTR_FIELDS = ()
    ACCOUNT_PREFS_BASELINE = None

    def __init__(self, endpoint=None):
        self.endpoint = endpoint
        self._step = 0

    def reset(self): raise NotImplementedError

    def do(self, op, args): raise NotImplementedError

    def read_raw(self):
        if not self.FIELD_READERS: raise NotImplementedError("实现 read_raw(),或声明 FIELD_READERS 用缺省的逐字段读")
        snap = {}
        for f in self.FIELD_READERS:
            snap[f] = getattr(self, self.reader_for(f)["reader"])()
        return snap, self.step_visible(snap), {}

    def step_visible(self, snap):
        return {}

    def pin_readers(self, pins):
        self._pins = dict(pins or {})

    def reader_for(self, field):
        vs = [v for v in (self.FIELD_READERS or {}).get(field) or [] if isinstance(v, dict)]
        pin = (getattr(self, "_pins", None) or {}).get(field)
        if pin is not None:
            for v in vs:
                if v.get("v") == pin: return v
            raise KeyError("字段 %s 没有读法版本 %s" % (field, pin))
        live = [v for v in vs if not v.get("retired")] or vs
        return max(live, key=lambda v: v.get("v", 0))

    def field_reads(self, fields=None):
        return {f: self.reader_for(f)["v"] for f in (fields if fields is not None else (self.FIELD_READERS or {}))
                if f in (self.FIELD_READERS or {})}

    def canon(self, snap):
        return snap

    def snapshot(self):
        vm = self.vis_map()
        r = self.read_raw()
        if isinstance(r, tuple):
            snap, step_visible, extras = (list(r) + [None, None])[:3]
        else:
            snap, step_visible, extras = r, None, None
        snap = dict(snap or {}); extras = dict(extras or {})
        step_visible = dict(step_visible or snap.pop("_step_visible", None) or {})
        env = extras.get("env", snap.pop("_env", None))
        if self._step == 0 and getattr(self, "_account_prefs", None):
            env = dict(env or {}); env["account_prefs"] = self._account_prefs
        snap = self.canon(snap) or snap
        geo = {k: extras.get(k[1:], snap.pop(k, None)) for k in ("_geom", "_vp", "_offview")}
        if hasattr(self, "rk_flush"): self.rk_flush(snap)          # ReadKitMixin:_api_fallback / _typed_mismatch / _clip_inline
        for f, xs in (extras.get("hidden") or {}).items(): RK.note_hidden(snap, f, xs)
        for f, xs in (extras.get("pseudo") or {}).items(): RK.note_pseudo(snap, f, xs)
        RK.finalize_snapshot(snap, vm, step_visible, dups=extras.get("dups"), current_key=extras.get("current_key"),
                             entity_attr_fields=self.ENTITY_ATTR_FIELDS, env=env if self._step == 0 else None)
        snap["_nv"] = sorted(set(snap.get("_nv") or []))
        if isinstance(geo["_geom"], dict) and geo["_geom"]:
            snap["_geom"] = dict(sorted(geo["_geom"].items())[:self.GEOM_CAP])
        if geo["_vp"]: snap["_vp"] = list(geo["_vp"])
        if geo["_offview"] is not None: snap["_offview"] = sorted(set(geo["_offview"]))
        rv = getattr(self, "_mf_revealed_pending", None)
        if rv is not None: snap["_revealed"] = rv; self._mf_revealed_pending = None
        self._step += 1
        return snap

    def snapshot_light(self):
        return self.snapshot()

    def showing(self): return set()

    def vis_map(self):
        vm = self.VIS_MAP
        if vm is None: raise RuntimeError("%s 没声明 VIS_MAP(全可见请写 VIS_MAP = ALL_VISIBLE)" % type(self).__name__)
        return vm

    def read_account_prefs(self):
        raise NotImplementedError("声明了 ACCOUNT_PREFS_BASELINE 就要实现 read_account_prefs()")

    def set_account_pref(self, pref, value):
        raise NotImplementedError("声明了 ACCOUNT_PREFS_BASELINE 就要实现 set_account_pref()")

    @classmethod
    def account_prefs_sig(cls):
        b = cls.ACCOUNT_PREFS_BASELINE
        return ("ap1:" + _h(_J(b))[:16]) if b else None

    def ensure_account_prefs(self, strict=True):
        base = self.ACCOUNT_PREFS_BASELINE
        if not base:
            self._account_prefs = None; return None
        cur = dict(self.read_account_prefs() or {}); fixed = []
        for k, v in base.items():
            if cur.get(k) != v:
                self.set_account_pref(k, v); fixed.append(k)
        after = dict(self.read_account_prefs() or {}) if fixed else cur
        bad = {k: after.get(k) for k, v in base.items() if after.get(k) != v}
        rec = {"baseline": dict(base), "values": {k: after.get(k) for k in base}, "fixed": fixed, "ok": not bad, "sig": self.account_prefs_sig()}
        self._account_prefs = rec
        if bad and strict: raise RuntimeError("账号偏好没设回基线:%r" % bad)
        return rec

    @staticmethod
    def checkpoint_steps(task):
        ats = set()
        for te in (task or {}).get("tests") or []:
            if not isinstance(te, dict): continue
            for k in ("gate", "logic"):
                for x in te.get(k) or []:
                    if isinstance(x, dict) and isinstance(x.get("at"), int): ats.add(x["at"])
            if isinstance(te.get("at"), int): ats.add(te["at"])
        if not ats: return None
        ats.add(len((task or {}).get("clean_steps") or (task or {}).get("steps") or []))
        return ats

    def replay_stepwise(self, task, only_steps="auto"):
        steps = (task or {}).get("clean_steps") or (task or {}).get("steps") or []
        full = self.checkpoint_steps(task) if only_steps == "auto" else (set(only_steps) if only_steps is not None else None)
        self.reset(); self._step = 0
        states, errs = [], []
        s0 = self.snapshot(); s0["_step"] = 0; states.append(s0)
        for i, st in enumerate(steps, 1):
            try: self.do(st.get("op"), st.get("args") or {})
            except Exception as e: errs.append({"i": i - 1, "op": st.get("op"), "err": repr(e)[:300], "i_base": 0})
            s = self.snapshot() if (full is None or i in full) else self.snapshot_light()
            s["_step"] = i; states.append(s)
        return states, errs

    @staticmethod
    def read_checkpoints(states, task):
        out = []; n = len(states) - 1
        for k, te in enumerate((task or {}).get("tests") or []):
            if not isinstance(te, dict): continue
            ats = {x["at"] for kk in ("gate", "logic") for x in te.get(kk) or [] if isinstance(x, dict) and isinstance(x.get("at"), int)}
            if isinstance(te.get("at"), int): ats.add(te["at"])
            for at in sorted(ats or {n}):
                out.append((k, at, states[at] if 0 <= at <= n else None))
        return out

    # ================================================================ ⑨ reveal
    REVEAL_VERSION = "rv-1"
    GEOM_CAP = 200
    def reveal(self, path):
        return {"ok": None, "why": "not_implemented"}

    def reveal_hook(self, step):
        st = getattr(self, "_mf_reveal", None)
        paths = ((st or {}).get("at") or {}).get(step) or []
        if not paths: return None
        out = []
        if len(paths) >= 2 and callable(getattr(self, "reveal_many", None)):
            t0 = time.time()
            try: rs = self.reveal_many(list(paths)) or []
            except Exception as e: rs = [{"ok": False, "why": "exc %s: %s" % (type(e).__name__, str(e)[:160])}] * len(paths)
            dt = round(time.time() - t0, 2)
            for k, p in enumerate(paths):
                r = rs[k] if k < len(rs) and isinstance(rs[k], dict) else {"ok": False, "why": "no_result"}
                out.append(dict(r, path=p, dt=dt if k == 0 else 0.0, v=self.REVEAL_VERSION))
        else:
            for p in paths:
                t0 = time.time()
                try: r = self.reveal(p) or {}
                except Exception as e: r = {"ok": False, "why": "exc %s: %s" % (type(e).__name__, str(e)[:160])}
                out.append(dict(r, path=p, dt=round(time.time() - t0, 2), v=self.REVEAL_VERSION))
        st["calls"] = st.get("calls", 0) + 1
        if all(r.get("ok") is None and not r.get("scrolled") for r in out):
            st["unsupported"] = st.get("unsupported", 0) + len(out); return out
        self._mf_revealed_pending = out
        return out

    @classmethod
    def declaration_issues(cls):
        out = []
        for k in REQUIRED_DECL:
            if getattr(cls, k, None) is None:
                lvl = "block" if k in ("VIS_MAP", "DRIVER_VERSION", "FIELD_READERS") else "warn"
                out.append((lvl, "missing_" + k.lower(), "%s 没声明 %s" % (cls.__name__, k)))
        if cls.VIS_MAP is not None and not isinstance(cls.VIS_MAP, dict): out.append(("block", "bad_vis_map", "VIS_MAP 必须是 dict(全可见写 ALL_VISIBLE)"))
        if any("snapshot" in k.__dict__ for k in cls.__mro__ if k not in (Mechanic, object)):
            out.append(("block", "snapshot_overridden", "%s 覆盖了 snapshot():快照出口必须走 mech_base 模板方法(只实现 read_raw)" % cls.__name__))
        for f, vs in (cls.FIELD_READERS or {}).items():
            if not isinstance(vs, list) or not vs: out.append(("block", "bad_field_readers", "FIELD_READERS[%s] 必须是非空列表" % f)); continue
            seen = set()
            for v in vs:
                if not isinstance(v, dict) or not isinstance(v.get("v"), int) or not v.get("reader"):
                    out.append(("block", "bad_field_readers", "FIELD_READERS[%s] 条目要有 int v 和 reader:%r" % (f, v))); continue
                if v["v"] in seen: out.append(("block", "dup_reader_version", "FIELD_READERS[%s] 版本 %d 重复" % (f, v["v"])))
                seen.add(v["v"])
                if not callable(getattr(cls, v["reader"], None)): out.append(("block", "reader_missing", "FIELD_READERS[%s] v%d 的读法 %s 不是本类方法" % (f, v["v"], v["reader"])))
        b = cls.ACCOUNT_PREFS_BASELINE
        if b is not None:
            if not isinstance(b, dict): out.append(("block", "bad_account_prefs", "ACCOUNT_PREFS_BASELINE 必须是 dict {偏好: 已知值}"))
            elif b:
                for m in ("read_account_prefs", "set_account_pref"):
                    if getattr(cls, m) is getattr(Mechanic, m): out.append(("warn", "account_prefs_unimplemented", "声明了 ACCOUNT_PREFS_BASELINE 但没实现 %s()" % m))
        for w in cls.TIMED_WRITERS or []:
            if not isinstance(w, dict) or not w.get("op") or not isinstance(w.get("delay_s", w.get("delay_arg")), (int, float, str)):
                out.append(("warn", "bad_timed_writer", "TIMED_WRITERS 条目要有 op 和 delay_s / delay_arg:%r" % (w,)))
        return out

    @classmethod
    def reader_sources(cls):
        out = {}
        for f, vs in (cls.FIELD_READERS or {}).items():
            for v in vs if isinstance(vs, list) else []:
                fn = getattr(cls, (v or {}).get("reader") or "", None) if isinstance(v, dict) else None
                if fn is not None: out.setdefault(f, {})[v["v"]] = _h(_src(fn))
        return out

    @classmethod
    def js_constants(cls):
        out = {}
        for k in dir(cls):
            if k.endswith("_JS") and k != "SHOWING_JS":
                v = getattr(cls, k, None)
                if isinstance(v, str): out[k] = _h(v)
        return out

    @classmethod
    def driver_sig(cls, fields=None):
        rs = cls.reader_sources()
        if fields is not None: rs = {f: rs[f] for f in sorted(set(fields)) if f in rs}
        body = {"mb": MB_VERSION, "driver_version": cls.DRIVER_VERSION,
                "read_raw": _h(_src(cls.read_raw)), "canon": _h(_src(cls.canon)),
                "vis_map": _h(_J(cls.VIS_MAP)), "op_controls": _h(_J(cls.OP_CONTROLS)), "timed_writers": _h(_J(cls.TIMED_WRITERS)),
                "readers": rs, "js": cls.js_constants()}
        if cls.ACCOUNT_PREFS_BASELINE: body["account_prefs"] = cls.account_prefs_sig()
        return "ds1:" + _h(_J(body))[:32]

    @classmethod
    def timed_writers(cls):
        return [dict(w) for w in cls.TIMED_WRITERS or [] if isinstance(w, dict)]

    def eval(self, expr): raise NotImplementedError("api_call 不可用于此后端")
    def query(self, selector): raise NotImplementedError("dom_query 不可用于此后端")
    def menu(self, path): raise NotImplementedError
    def files(self, glob): raise NotImplementedError
    def start_recording(self): raise NotImplementedError("该 Mechanic 未实现录像钩子")
    def stop_recording(self): raise NotImplementedError("该 Mechanic 未实现录像钩子")
    def replay(self, task): raise NotImplementedError
    def health(self): return True
    def prepare(self, task): return None
    @classmethod
    def showing_from_snapshot(cls, snap): return set()
    def perturb_layout(self, on): return False

    CLOCK_ABSOLUTE = True
    CLOCK_TOLERANCE_S = 120

    def _clock_run(self, cmd, timeout=30):
        import urllib.request
        ep = (self.endpoint or "").rstrip("/")
        if not ep.startswith("http"): return None
        try:
            r = urllib.request.urlopen(urllib.request.Request(ep + "/run?t=%d" % int(timeout), data=cmd.encode("utf-8"), method="POST"), timeout=timeout + 15).read().decode("utf-8", "ignore")
        except Exception: return None
        try:
            o = json.loads(r)
            return str(o.get("out") or "") if o.get("rc", 0) in (0, None) else None
        except Exception:
            return r if ('"rc": 0' in r or '"rc":0' in r) else None

    @staticmethod
    def _clock_target(days):
        import datetime as _dt
        return (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=float(days or 0))).strftime("%Y-%m-%dT%H:%M:%SZ")

    def set_clock_offset(self, days):
        if not isinstance(days, (int, float)) or not math.isfinite(days): return False
        cmd = ('powershell -NoProfile -Command "Set-Date -Date ([DateTimeOffset]::Parse(\'%s\').LocalDateTime) | Out-Null; '
               '[DateTime]::UtcNow.ToString(\'o\')"' % self._clock_target(days))
        out = self._clock_run(cmd, 30)
        if out is None: return False
        self._clock_offset_days = days
        return True

    def read_clock_utc(self):
        import datetime as _dt
        out = self._clock_run('powershell -NoProfile -Command "[DateTime]::UtcNow.ToString(\'o\')"', 20)
        try: return _dt.datetime.fromisoformat(((out or "").split() or [""])[0][:26])
        except Exception: return None

    def normalize_clock(self, days=0, tolerance_s=None):
        import datetime as _dt
        tol = self.CLOCK_TOLERANCE_S if tolerance_s is None else tolerance_s
        vm = self.read_clock_utc(); out = {"ok": False, "drift_s": None, "set": False}
        if vm is not None:
            host = _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
            out["drift_s"] = round((vm - host).total_seconds() - float(days or 0) * 86400, 1)
            if abs(out["drift_s"]) <= tol: out["ok"] = True; self._clock_offset_days = days; return out
        out["set"] = True; out["ok"] = bool(self.set_clock_offset(days))
        return out

    def shift_clock(self, days):
        if not days: return True
        cur = getattr(self, "_clock_offset_days", 0) or 0
        if not self.set_clock_offset(cur + days): return False
        return True


def clock_mode(m):
    cls = type(m)
    own_shift = getattr(cls, "shift_clock", None) is not None and getattr(cls, "shift_clock", None) is not getattr(Mechanic, "shift_clock")
    own_abs = getattr(cls, "set_clock_offset", None) is not None and getattr(cls, "set_clock_offset", None) is not getattr(Mechanic, "set_clock_offset")
    if not hasattr(m, "set_clock_offset"):
        return "relative" if hasattr(m, "shift_clock") else None
    if own_shift and not own_abs: return "relative"
    if not getattr(m, "CLOCK_ABSOLUTE", True): return "relative" if hasattr(m, "shift_clock") else None
    return "absolute"


def _relative_sync_ok(m):
    return (isinstance(m, Mechanic) and getattr(type(m), "normalize_clock", None) is getattr(Mechanic, "normalize_clock")
            and getattr(m, "CLOCK_SYNC_RELATIVE", True) and getattr(m, "CLOCK_ABSOLUTE", True))


def clock_begin(m, run_i, shift_days):
    mode = clock_mode(m); sh = shift_days if run_i >= 1 else 0; info = {"mode": mode}
    if mode == "absolute":
        try:
            if sh: ok = bool(m.set_clock_offset(sh)); info["set"] = ok; return ok, info
            r = m.normalize_clock(0); info["sync"] = r if isinstance(r, dict) else {"ok": bool(r)}
        except Exception as e: info["err"] = repr(e)[:120]
        return False, info
    if mode == "relative" and _relative_sync_ok(m):
        try:
            r = m.normalize_clock(0); info["sync"] = r if isinstance(r, dict) else {"ok": bool(r)}
        except Exception as e: info["sync_err"] = repr(e)[:120]
    if mode == "relative" and sh:
        try: return bool(m.shift_clock(sh)), info
        except Exception as e: info["err"] = repr(e)[:120]; return False, info
    return False, info


def clock_end(m, shifted, shift_days, info=None):
    if not shifted: return None
    mode = (info or {}).get("mode") or clock_mode(m)
    try:
        if mode == "absolute": return bool(m.set_clock_offset(0))
        return bool(m.shift_clock(-shift_days))
    except Exception: return False


class ObjectRegistry:
    def __init__(self, app, key=None, endpoint=None):
        import re as _re
        ep = endpoint or os.environ.get("ENDPOINT") or ""
        key = key or (_re.search(r":(\d+)", ep).group(1) if _re.search(r":(\d+)", ep) else "default")
        self.path = os.path.join(app, "logs", "obj_state", "%s.json" % key)
        self.data = {}
        try:
            with open(self.path, encoding="utf-8") as f: self.data = json.load(f) or {}
        except (OSError, ValueError): self.data = {}

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def put(self, name, info=None): self.data[name] = info if info is not None else True; self._save()
    def get(self, name, default=None): return self.data.get(name, default)
    def drop(self, name):
        if name in self.data: del self.data[name]; self._save()
    def items(self, prefix=""): return [(k, v) for k, v in sorted(self.data.items()) if k.startswith(prefix)]
    def clear(self): self.data = {}; self._save()


class CDPMechanic(Mechanic):
    SHOWING_JS = r"""(function(){var out=[];var els=document.querySelectorAll('button,[role],a,input,select,textarea,[contenteditable],[data-testid],h1,h2,h3');
      els.forEach(function(e){var r=e.getBoundingClientRect();if(r.width<2||r.height<2)return;var cs=getComputedStyle(e);if(cs.visibility==='hidden'||cs.display==='none')return;
      var role=e.getAttribute('role')||e.tagName.toLowerCase();var name=(e.getAttribute('aria-label')||e.getAttribute('data-testid')||e.getAttribute('placeholder')||(e.innerText||e.value||'')).trim().slice(0,60);
      if(name)out.push(role+'|'+name);});return Array.from(new Set(out));})()"""

    def showing(self):
        r = self._eval(self.SHOWING_JS)
        if not isinstance(r, list): r = []
        return {x for x in r if isinstance(x, str)}

    def eval(self, expr): return self._eval(expr)
    def query(self, selector): return self._eval("(function(){var n=document.querySelectorAll(%s);return {hits:n.length,texts:[...n].slice(0,5).map(x=>(x.innerText||'').slice(0,80))};})()" % repr(selector))
    def _eval(self, js): raise NotImplementedError
    def _input(self, cmd): raise NotImplementedError

    CDP_PROBE_TIMEOUT_S = 8.0
    BEFOREUNLOAD_TEXTS = ("Leave site?", "Reload site?", "Changes you made may not be saved.",
                          "离开此网站?", "重新加载此网站?", "系统可能不会保存您所做的更改。")
    BEFOREUNLOAD_BUTTONS = ("Leave", "Reload", "离开", "重新加载")

    def _cdp_port_ok(self):
        return None

    def _eval_with_timeout(self, js, timeout):
        import threading
        box = {}
        def run():
            try: box["v"] = ("ok", self._eval(js))
            except BaseException as e: box["v"] = ("error", repr(e)[:200])
        th = threading.Thread(target=run, daemon=True, name="cdp_probe"); th.start(); th.join(timeout)
        return box.get("v") or ("timeout", None)

    def _uia_run(self, ps, timeout=30):
        return self._clock_run('powershell -NoProfile -ExecutionPolicy Bypass -Command "%s"' % ps.replace('"', '\\"'), timeout)

    def beforeunload_dialog(self, dismiss=True):
        texts = ",".join("'%s'" % t.replace("'", "''") for t in self.BEFOREUNLOAD_TEXTS)
        btns = ",".join("'%s'" % t.replace("'", "''") for t in self.BEFOREUNLOAD_BUTTONS)
        ps = ("Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes; $A=[System.Windows.Automation.AutomationElement]; "
              "$TS=[System.Windows.Automation.TreeScope]; $W=[System.Windows.Automation.TreeWalker]::ControlViewWalker; "
              "$texts=@(%s); $btns=@(%s); $found=@(); $clicked=$null; "
              "$wins=$A::RootElement.FindAll($TS::Children,(New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty,'Chrome_WidgetWin_1'))); "
              "foreach($w in $wins){ foreach($t in $texts){ $hit=$w.FindFirst($TS::Descendants,(New-Object System.Windows.Automation.PropertyCondition($A::NameProperty,$t))); "
              "if($hit){ $found+=$t; if(%s -and -not $clicked){ $p=$hit; for($k=0;$k -lt 4 -and $p -and -not $clicked;$k++){ $p=$W.GetParent($p); if(-not $p){break}; "
              "foreach($b in $btns){ $bt=$p.FindFirst($TS::Descendants,(New-Object System.Windows.Automation.AndCondition((New-Object System.Windows.Automation.PropertyCondition($A::NameProperty,$b)),"
              "(New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button))))); "
              "if($bt){ $bt.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); $clicked=$b; break } } } } } } }; "
              "@{found=@($found);clicked=$clicked} | ConvertTo-Json -Compress") % (texts, btns, "$true" if dismiss else "$false")
        out = self._uia_run(ps, 40)
        if out is None: return {"found": None, "clicked": None, "texts": []}
        try:
            o = json.loads(out.strip().splitlines()[-1])
            f = o.get("found") or []; f = [f] if isinstance(f, str) else list(f)
            return {"found": bool(f), "clicked": o.get("clicked"), "texts": f}
        except Exception:
            return {"found": None, "clicked": None, "texts": [], "raw": out[-200:]}

    def cdp_probe(self, timeout=None, dismiss_beforeunload=True):
        to = float(self.CDP_PROBE_TIMEOUT_S if timeout is None else timeout)
        out = {"ok": False, "port": None, "eval": None, "why": ""}
        try: out["port"] = self._cdp_port_ok()
        except Exception as e: out["port"] = False; out["why"] = "port: %r" % (e,)
        if out["port"] is False: out["why"] = out["why"] or "CDP 端口不通"; return out
        st, v = self._eval_with_timeout("1", to)
        out["eval"] = st if st != "ok" else ("ok" if v in (1, 1.0, "1") else "bad")
        if out["eval"] == "ok": out["ok"] = True; return out
        if dismiss_beforeunload:
            d = self.beforeunload_dialog(dismiss=True); out["dialog"] = d
            if d.get("clicked"):
                time.sleep(1.0)
                st2, v2 = self._eval_with_timeout("1", to)
                out["eval_after_dialog"] = st2
                if st2 == "ok" and v2 in (1, 1.0, "1"): out["ok"] = True; out["why"] = "beforeunload 对话框已关(%s)" % d["clicked"]; return out
        out["why"] = "页面级 evaluate('1') %s(端口%s)" % (out["eval"], "通" if out["port"] else "未查")
        return out

    REVEAL_LOCATORS = {}
    REVEAL_MARGIN = 24
    REVEAL_DWELL_S = 1.2
    REVEAL_SETTLE_S = 0.5
    REVEAL_MAX_ITERS = 8
    REVEAL_WHEEL_UNIT = 120
    REVEAL_PX_PER_UNIT = 100.0 / 120
    REVEAL_MAX_NOTCHES = 6
    REVEAL_BURST_MS = 120
    REVEAL_MAX_UNITS_PER_ITER = 120 * 60

    def reveal_locate_js(self, path):
        import fnmatch
        root = str(path or "").split("/")[0]
        for pat, sel in (self.REVEAL_LOCATORS or {}).items():
            if root == pat or fnmatch.fnmatchcase(root, pat):
                rest = root.split("__", 1)[1] if "__" in root else root
                return "document.querySelector(%s)" % json.dumps(str(sel).replace("{rest}", rest).replace("{root}", root))
        return None

    def reveal_origin(self):
        if hasattr(self, "screen_origin"):
            try: return list(self.screen_origin())
            except Exception: pass
        return list(self._eval("[Math.max(0, screenX + Math.max(0, (outerWidth - innerWidth) / 2)), Math.max(0, screenY + Math.max(0, outerHeight - innerHeight))]") or [0, 0])

    def _reveal_wheel(self, x, y, delta):
        cap = self.REVEAL_MAX_NOTCHES * self.REVEAL_WHEEL_UNIT; left = int(delta); cmds = [["glideto", int(x), int(y)]]
        while left:
            d = max(-cap, min(cap, left)); left -= d
            cmds.append(["wheel", int(x), int(y), d])
            if left: cmds.append(["sleep", int(self.REVEAL_BURST_MS)])
        if hasattr(self, "_input_cmds"):
            try: return self._input_cmds(cmds)
            except NotImplementedError: pass
        return self._input(cmds)

    def reveal(self, path):
        return self.reveal_many([path])[0]

    def reveal_many(self, paths):
        from readkit_js import RKG_JS
        locs = [(p, self.reveal_locate_js(p)) for p in paths]
        res = {p: {"ok": None, "why": "no_locator"} for p, l in locs if not l}
        live = [(p, l) for p, l in locs if l]
        if live:
            one = lambda l: "(function(){try{return (%s);}catch(x){return null;}})()" % l
            arr = "[" + ",".join(one(l) for p, l in live) + "]"
            r = self._reveal_expr(RKG_JS, arr, len(live))
            for k, (p, l) in enumerate(live): res[p] = r[k]
            miss = [(p, l) for p, l in live if len(live) > 1 and res[p].get("ok") is False and str(res[p].get("why") or "").startswith("not_in_view")]
            if miss:
                for p, l in miss:
                    s1 = self._reveal_expr(RKG_JS, "[" + one(l) + "]", 1)[0]
                    res[p] = dict(res[p], seen=bool(s1.get("ok")), seen_ratio=s1.get("ratio"))
                r2 = self._reveal_expr(RKG_JS, arr, len(live))
                for k, (p, l) in enumerate(live):
                    keep = {"seen": res[p].get("seen"), "seen_ratio": res[p].get("seen_ratio")} if "seen" in res[p] else {}
                    res[p] = dict(r2[k], scrolled=True, **keep)
        return [res[p] for p in paths]

    def _reveal_expr(self, RKG_JS, loc, n):
        call = lambda fn, extra="": self._eval(RKG_JS + "\n;(function(){var e=(%s);return RKG.%s(e%s);})()" % (loc, fn, extra))
        opt = ", " + json.dumps({"margin": self.REVEAL_MARGIN})
        ppu = float(self.REVEAL_PX_PER_UNIT); sign = 1; still = 0; units = 0; it = 0; scrolled = False; last = None; outer = False; why = None
        for it in range(1, self.REVEAL_MAX_ITERS + 1):
            p = call("plan", opt)
            if not isinstance(p, dict): return [{"ok": False, "why": "plan 求值失败 %r" % (p,), "scrolled": scrolled}] * n
            if not p.get("need"):
                why = p.get("why"); break
            outer = outer or bool(p.get("outer"))
            if last is not None and p.get("rect") and last.get("rect") and bool(p.get("outer")) == bool(last.get("outer")):
                moved = last["rect"][1] - p["rect"][1]
                if moved and (moved > 0) == (last["delta"] * sign < 0): ppu = max(0.05, abs(moved / float(last["delta"]))); still = 0
                elif moved: sign = -sign; ppu = max(0.05, abs(moved / float(last["delta"]))); still = 0
                else:
                    still += 1
                    if still == 1: sign = -sign
                    elif still >= 3: why = "wheel_no_effect"; break
            dy = float(p["dy"]); cap = self.REVEAL_MAX_UNITS_PER_ITER
            delta = -sign * (int(max(-cap, min(cap, round(dy / ppu)))) or (1 if dy > 0 else -1))
            o = self.reveal_origin(); pt = p.get("point") or [0, 0]
            self._reveal_wheel(o[0] + pt[0], o[1] + pt[1], delta)
            units += abs(delta); scrolled = True; last = dict(p, delta=delta)
            time.sleep(self.REVEAL_SETTLE_S)
        if scrolled: time.sleep(self.REVEAL_DWELL_S)
        cs = call("check")
        cs = cs if isinstance(cs, list) else [cs or {}] * n
        out = []
        for c in cs:
            c = c if isinstance(c, dict) else {}
            ok = bool(c.get("inView")) and not c.get("occluded")
            out.append({"ok": ok, "scrolled": scrolled, "iters": it if scrolled else 0, "wheel_units": units, "outer": outer, "group": n,
                        "dwell_s": self.REVEAL_DWELL_S if scrolled else 0, "ratio": c.get("ratio"), "occluded": c.get("occluded"),
                        "why": None if ok else (("hidden" if c.get("shown") is False else None) or ("occluded" if c.get("occluded") else None)
                                                or why or "not_in_view(ratio=%s)" % c.get("ratio"))})
        return out


class UIAMechanic(Mechanic):
    def showing(self):
        return {"%s|%s" % (n.get("role", ""), (n.get("name") or "").strip()[:60]) for n in (self._tree() or []) if (n.get("name") or "").strip()}

    def query(self, selector):
        want = dict(kv.split("=", 1) for kv in selector.split(";") if "=" in kv)
        hits = []
        for n in (self._tree() or []):
            ok = True
            for k, v in want.items():
                if k.endswith("~"): ok &= v.lower() in (n.get(k[:-1]) or "").lower()
                else: ok &= (n.get(k) or "") == v
            if ok: hits.append({"role": n.get("role"), "name": n.get("name")})
        return {"hits": len(hits), "items": hits[:5]}

    def menu(self, path): return [n for n in (self._tree() or []) if n.get("role") in ("menu item", "menu")]

    @staticmethod
    def uia_step_visible(field_nodes, win_rect=None, occluders=()):
        vis, why = {}, {}
        for f, node in (field_nodes or {}).items():
            ok, r = RK.uia_visible2(node, win_rect, True, occluders) if node is not None else (False, "missing")
            vis[f] = ok
            if r: why[f] = r
        return vis, why

    @staticmethod
    def uia_geom(field_nodes, win_rect=None):
        geom, off = {}, []
        w = RK._rect(win_rect) if win_rect else None
        for f, n in (field_nodes or {}).items():
            if not isinstance(n, dict): continue
            r = RK._rect(n.get("rect") or n.get("BoundingRectangle"))
            if r: geom[f] = [int(round(v)) for v in r]
            if n.get("offscreen") or n.get("IsOffscreen") or (r and w and (r[2] <= w[0] or r[0] >= w[2] or r[3] <= w[1] or r[1] >= w[3])): off.append(f)
        return geom, off

    REVEAL_DWELL_S = 1.2
    REVEAL_SETTLE_S = 0.5
    REVEAL_MAX_ITERS = 8
    REVEAL_MARGIN = 16
    REVEAL_PX_PER_NOTCH = 60.0

    def reveal_node(self, path):
        return None

    def reveal_host_rect(self, path):
        return None

    def _reveal_wheel(self, x, y, notches):
        raise NotImplementedError

    def reveal(self, path):
        n = self.reveal_node(path); host = self.reveal_host_rect(path)
        if n is None or host is None: return {"ok": None, "why": "no_locator"}
        H = RK._rect(host); scrolled = False; notches = 0; ppn = float(self.REVEAL_PX_PER_NOTCH); last = None; it = 0
        def need(node):
            r = RK._rect((node or {}).get("rect") or (node or {}).get("BoundingRectangle"))
            if not r: return None, None
            top, bot = H[1] + self.REVEAL_MARGIN, H[3] - self.REVEAL_MARGIN
            if r[1] < top: return r, r[1] - top
            if r[3] > bot: return r, min(r[3] - bot, r[1] - top)
            return r, 0
        for it in range(1, self.REVEAL_MAX_ITERS + 1):
            r, dy = need(n)
            if r is None: return {"ok": False, "why": "no_rect", "scrolled": scrolled}
            if abs(dy) < 2 and not (n.get("offscreen") or n.get("IsOffscreen")): break
            if last is not None and last[1] and r[1] != last[0][1]: ppn = max(5.0, abs((last[0][1] - r[1]) / float(last[1])))
            k = int(max(-6, min(6, round(dy / ppn)))) or (1 if dy > 0 else -1)
            try: self._reveal_wheel((H[0] + H[2]) // 2, (H[1] + H[3]) // 2, k)
            except NotImplementedError: return {"ok": None, "why": "no_wheel"}
            scrolled = True; notches += abs(k); last = (r, k)
            time.sleep(self.REVEAL_SETTLE_S); n = self.reveal_node(path) or n
        if scrolled: time.sleep(self.REVEAL_DWELL_S); n = self.reveal_node(path) or n
        r, dy = need(n)
        ok, why = RK.uia_visible2(n, host, True, ()) if r else (False, "no_rect")
        ok = bool(ok) and dy is not None and abs(dy) < 2 and not (n.get("offscreen") or n.get("IsOffscreen"))
        return {"ok": ok, "scrolled": scrolled, "iters": it if scrolled else 0, "notches": notches, "dwell_s": self.REVEAL_DWELL_S if scrolled else 0,
                "why": None if ok else (why or "not_in_view")}

    def _tree(self): raise NotImplementedError
    def _act(self, node, action): raise NotImplementedError


def op_err_base(errs, driver=None):
    bs = {e.get("i_base") for e in errs or [] if isinstance(e, dict) and e.get("i_base") in (0, 1)}
    if len(bs) == 1: return bs.pop()
    b = getattr(driver, "OP_ERR_BASE", None) if driver is not None else None
    return b if b in (0, 1) else None


def op_err_step1(e, base=None):
    i = e.get("i") if isinstance(e, dict) else None
    if not isinstance(i, int): return i
    b = e.get("i_base") if e.get("i_base") in (0, 1) else base
    return i + 1 if b == 0 else i

