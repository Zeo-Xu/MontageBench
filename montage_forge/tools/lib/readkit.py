#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, re, difflib, unicodedata

CLIP = "$CLIP"

# ============================================================== $CLIP resolution
def _walk(v, path=""):
    if isinstance(v, dict):
        for k, x in v.items():
            if str(k).startswith("_"): continue
            yield from _walk(x, ("%s/%s" % (path, k)) if path else str(k))
    elif isinstance(v, (list, tuple)):
        for i, x in enumerate(v): yield from _walk(x, "%s[%d]" % (path, i))
    else:
        yield path, v

def find_literal_clip(states):
    out = []
    if states and isinstance(states[0], (list, tuple)):
        for st in states:
            for x in find_literal_clip(st):
                if x not in out: out.append(x)
        return out
    for i, snap in enumerate(states or []):
        if not isinstance(snap, dict): continue
        for p, v in _walk(snap):
            if isinstance(v, str) and CLIP in v: out.append((i, p))
    return out

def iter_og_states(og):
    if not isinstance(og, dict): return []
    runs = og.get("runs")
    if isinstance(runs, list) and runs:
        return [r.get("states") or [] for r in runs if isinstance(r, dict)]
    return [og.get("states") or []] if og.get("states") else []

class ClipEmpty(RuntimeError):
    pass

def resolve_clip(op, args, clip, keys=("text", "code", "value", "title"), paste_ops=None):
    args = dict(args or {})
    if CLIP not in json.dumps(args, ensure_ascii=False): return args, None
    if clip is None or clip == "": raise ClipEmpty("op %s: 参数含 $CLIP 但剪贴板为空" % op)
    pops = set(paste_ops or ())
    for k in keys:
        v = args.get(k)
        if not isinstance(v, str) or CLIP not in v: continue
        if op in pops:
            if v == CLIP:
                args[k] = ""; args["paste"] = True; return args, [("paste",)]
            if v.count(CLIP) == 1:
                pre, post = v.split(CLIP, 1)
                plan = ([("chars", pre)] if pre else []) + [("paste",)] + ([("chars", post)] if post else [])
                args[k] = pre + clip + post; return args, plan
        break
    enc = json.dumps(clip, ensure_ascii=False)[1:-1]
    new = json.loads(json.dumps(args, ensure_ascii=False).replace(CLIP, enc))
    return new, [("inline",)]

DEFAULT_STOPS = ("Related",)
def cut_at_stops(lines, stops=DEFAULT_STOPS):
    as_str = isinstance(lines, str)
    L = lines.split("\n") if as_str else list(lines or [])
    pats = [s if hasattr(s, "fullmatch") else None for s in stops]
    for i, ln in enumerate(L):
        t = norm_rendered(str(ln)).strip()
        for s, p in zip(stops, pats):
            if (p is not None and p.fullmatch(t)) or (p is None and t == str(s).strip()):
                L = L[:i]; return "\n".join(L) if as_str else L
    return "\n".join(L) if as_str else L

_NUMVAL = r"[-+−]?\d[\d,]*(?:\.\d+)?%?"
def label_value(text, label, value_re=None):
    if text is None: return None
    vr = value_re or _NUMVAL
    s = norm_rendered(text)
    m = re.search(r"(?<![\w])%s(?![\w])\s*[:：=]?\s*(%s)" % (re.escape(label), vr), s)
    if m: return m.group(1).strip()
    lines = s.split("\n")
    for i, ln in enumerate(lines):
        if ln.strip().rstrip(":：") == label and i + 1 < len(lines):
            m = re.match(r"\s*(%s)" % vr, lines[i + 1])
            if m: return m.group(1).strip()
    return None

_ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)
def norm_rendered(s):
    if s is None: return None
    s = str(s).replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").replace("\u202f", " ")
    return s.translate(_ZW)

def vis_rule_ok(rule, snap):
    if rule is None or rule is True: return True
    if rule is False: return False
    if callable(rule): return bool(rule(snap))
    if not isinstance(rule, dict): return True
    if "all" in rule: return all(vis_rule_ok(r, snap) for r in rule["all"])
    if "any" in rule: return any(vis_rule_ok(r, snap) for r in rule["any"])
    pf = rule.get("page_field", "page"); ok = True
    if "page" in rule:
        want = rule["page"]; want = want if isinstance(want, (list, tuple, set)) else [want]
        ok &= snap.get(pf) in want
    if "page_re" in rule: ok &= bool(re.search(rule["page_re"], str(snap.get(pf) or "")))
    if "field" in rule:
        v = snap.get(rule["field"])
        if "eq" in rule: ok &= v == rule["eq"]
        if "ne" in rule: ok &= v != rule["ne"]
        if rule.get("truthy"): ok &= bool(v)
    return bool(ok)

def _field_matches(name, key):
    return name == key or (key.endswith("*") and name.startswith(key[:-1]))

def mask_nonvisible(snap, vis_map, step_visible=None):
    if not isinstance(snap, dict): return snap
    nv = set(snap.get("_nv") or [])
    for name in list(snap.keys()):
        if str(name).startswith("_"): continue
        for key, rule in (vis_map or {}).items():
            if _field_matches(name, key) and not vis_rule_ok(rule, snap): nv.add(name); break
    for name, vis in (step_visible or {}).items():
        if vis is False and not str(name).startswith("_"): nv.add(name)
    if snap.get("_typed_mismatch"): nv |= set(snap["_typed_mismatch"])
    if nv: snap["_nv"] = sorted(nv)
    return snap

def lv_visible_columns(widths, min_px=1):
    return [i for i, w in enumerate(widths or []) if (w or 0) >= min_px]

def _rect(r):
    if r is None: return None
    if isinstance(r, dict): return (r.get("left", r.get("x", 0)), r.get("top", r.get("y", 0)),
                                    r.get("right", r.get("x", 0) + r.get("w", r.get("width", 0))),
                                    r.get("bottom", r.get("y", 0) + r.get("h", r.get("height", 0))))
    return tuple(r[:4])

def uia_visible(node, win_rect=None, parent_visible=True):
    if not parent_visible or not isinstance(node, dict): return False
    if node.get("visible") is False: return False
    r = _rect(node.get("rect") or node.get("BoundingRectangle"))
    if not r or r[2] - r[0] <= 0 or r[3] - r[1] <= 0: return False
    w = _rect(win_rect)
    if w and (r[2] <= w[0] or r[0] >= w[2] or r[3] <= w[1] or r[1] >= w[3]): return False
    return True

def utf16_units(s):
    out = []
    for ch in s or "":
        o = ord(ch)
        if o <= 0xFFFF: out.append(o)
        else: o -= 0x10000; out += [0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)]
    return out

def type_plan(text, tab="literal", newline="enter"):
    s = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    plan, buf = [], []
    def flush():
        if buf: plan.append(("chars", "".join(buf))); buf.clear()
    for ch in s:
        if ch == "\t":
            flush(); plan.append(("key", "tab") if tab == "key" else ("tab_literal",))
        elif ch == "\n":
            flush(); plan.append(("enter",) if newline == "enter" else ("newline_literal",))
        else: buf.append(ch)
    flush(); return plan

def typed_matches(want, got, mode="replace", prefix=""):
    n = lambda x: (x or "").replace("\r\n", "\n").replace("\r", "\n")
    w, g = n(want), n(got)
    if mode == "append": return g == n(prefix) + w
    if mode == "contains": return w in g
    return g == w

class TypedMismatch(RuntimeError):
    pass

class ReadKitMixin:
    RK_TAB = "literal"
    RK_NEWLINE = "enter"
    RK_AUTOFORMAT_OK = False
    def _rk_type(self, target, text, plan): raise NotImplementedError
    def _rk_clear(self, target): raise NotImplementedError
    def _rk_set(self, target, text, how): raise NotImplementedError
    def read_back(self, target): raise NotImplementedError
    def rk_meta(self):
        if not hasattr(self, "_rk_meta"): self._rk_meta = {"_api_fallback": [], "_typed_mismatch": {}}
        return self._rk_meta
    def rk_note_clip(self, plan):
        if plan == [("inline",)]: self.rk_meta()["_clip_inline"] = 1
    def rk_flush(self, snap):
        m = self.rk_meta()
        if m.get("_api_fallback"): snap["_api_fallback"] = sorted(set(snap.get("_api_fallback") or []) | set(m["_api_fallback"]))
        if m.get("_typed_mismatch"): snap.setdefault("_typed_mismatch", {}).update(m["_typed_mismatch"])
        for k, v in m.items():
            if k not in ("_api_fallback", "_typed_mismatch") and str(k).startswith("_") and v not in (None, [], {}): snap[k] = v
        self._rk_meta = {"_api_fallback": [], "_typed_mismatch": {}}
        return snap
    def type_and_verify(self, target, text, mode="replace", read_back=None, fallback="insertText", field=None, prefix=None):
        rb = read_back or (lambda: self.read_back(target))
        field = field or str(target)
        if mode == "append" and prefix is None: prefix = rb() or ""
        plan = type_plan(text, tab=self.RK_TAB, newline=self.RK_NEWLINE)
        for attempt in range(2):
            if mode == "replace": self._rk_clear(target)
            self._rk_type(target, text, plan)
            got = rb()
            if got is not None and typed_matches(text, got, mode, prefix or ""): return got
        if fallback:
            self._rk_set(target, (prefix or "") + text if mode == "append" else text, fallback)
            self.rk_meta()["_api_fallback"].append(field)
            got = rb()
            if got is not None and typed_matches(text, got, mode, prefix or ""): return got
        if self.RK_AUTOFORMAT_OK:
            self.rk_meta()["_typed_mismatch"][field] = got; return got
        raise TypedMismatch("%s: 读回 %r ≠ 输入 %r(mode=%s)" % (field, (got or "")[:80], text[:80], mode))

def index_unique(rows, key, id_key):
    g = (lambda r, k: r.get(k)) if rows and isinstance(rows[0], dict) else (lambda r, k: r[k])
    seen, dups = {}, set()
    for r in rows or []:
        kv, iv = g(r, key), g(r, id_key)
        if kv in seen and seen[kv] != iv: dups.add(kv)
        else: seen.setdefault(kv, iv)
    return {k: v for k, v in seen.items() if k not in dups}, dups

def finalize_snapshot(snap, vis_map=None, step_visible=None, dups=None, current_key=None, entity_attr_fields=(), env=None):
    if dups: snap["_dup"] = sorted(dups, key=str)
    if env: snap["_env"] = env
    mask_nonvisible(snap, vis_map, step_visible)
    if dups and current_key is not None and current_key in dups and entity_attr_fields:
        snap["_nv"] = sorted(set(snap.get("_nv") or []) | {f for f in entity_attr_fields if f in snap})
    return snap


def uia_visible2(node, win_rect=None, parent_visible=True, occluders=()):
    if not parent_visible: return False, "parent_hidden"
    if not isinstance(node, dict): return False, "missing"
    if node.get("visible") is False: return False, "visible=false"
    r = _rect(node.get("rect") or node.get("BoundingRectangle"))
    if not r or r[2] - r[0] <= 0 or r[3] - r[1] <= 0: return False, "zero-size"
    w = _rect(win_rect)
    if w and (r[2] <= w[0] or r[0] >= w[2] or r[3] <= w[1] or r[1] >= w[3]): return False, "outside-window"
    for o in occluders or ():
        q = _rect(o)
        if q and q[0] <= r[0] and q[1] <= r[1] and q[2] >= r[2] and q[3] >= r[3]: return False, "occluded"
    return True, None


def note_hidden(snap, field, hidden_texts):
    hs = [str(x).strip() for x in (hidden_texts or []) if str(x).strip()]
    if not hs or not isinstance(snap, dict): return snap
    cur = snap.setdefault("_hidden_src", {}).setdefault(field, [])
    for x in hs:
        if x not in cur: cur.append(x)
    return snap


def note_pseudo(snap, field, pseudo_texts):
    hs = [str(x) for x in (pseudo_texts or []) if str(x).strip()]
    if not hs or not isinstance(snap, dict): return snap
    cur = snap.setdefault("_pseudo_src", {}).setdefault(field, [])
    for x in hs:
        if x not in cur: cur.append(x)
    return snap


import time as _time

WS_DEFAULTS = {
    "enabled": True,
    "rule1": True, "rule2": True, "rule3": True,
    "cap_s": 8.0,
    "net_idle_ms": 500,
    "same_reads": 3,
    "min_span_s": 1.0,
    "poll_s": 0.5,
    "timed_margin": 0.2,
    "timed_max_s": 900,
    "saved_cap_s": 30.0,
    "saved_reads": 2,
    "inflight_max_age_ms": 5000,
    "fp_switch_s": 2.0,
}

def ws_cfg(over=None):
    c = dict(WS_DEFAULTS)
    for k, v in (over or {}).items():
        if k in c: c[k] = v
    return c

def ws_key(v, fields=None, ignore=()):
    if isinstance(v, dict):
        if fields: v = {f: v.get(f) for f in fields}
        v = {k: x for k, x in v.items() if not str(k).startswith("_") and k not in ignore}
    try: return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
    except Exception: return repr(v)

def _probe_gate(p, cfg):
    if not isinstance(p, dict): return True, None
    if p.get("busy"): return False, "busy:%s" % str(p.get("busy"))[:60]
    inf = p.get("inflight")
    if isinstance(inf, (int, float)) and inf > 0: return False, "net:inflight=%d" % inf
    idle = p.get("net_idle_ms")
    if isinstance(idle, (int, float)) and idle < cfg["net_idle_ms"]: return False, "net:idle=%dms" % idle
    return True, None

def _tickers(vals, ignore, n):
    if len(vals) < n: return []
    vs = [v for _, v in vals[-n:]]
    keys = set().union(*[set(v) for v in vs])
    T = [k for k in sorted(keys) if not str(k).startswith("_") and k not in ignore and
         all(ws_key(vs[i].get(k)) != ws_key(vs[i + 1].get(k)) for i in range(n - 1))]
    if not T: return []
    real = [k for k in keys if not str(k).startswith("_") and k not in ignore]
    if len(real) - len(T) < 1 or len(T) > max(2, int(0.2 * len(real))): return []
    rest = [ws_key(v, None, tuple(ignore) + tuple(T)) for v in vs]
    return T if len(set(rest)) == 1 else []

def wait_stable(read, probe=None, cfg=None, fields=None, ignore=(), first=None, first_t=None, pre_fp=None, pre_t=None, clock=_time.monotonic, sleep=_time.sleep):
    c = ws_cfg(cfg); t0 = clock()
    tail = []; changed = 0; reads = 0; probes = 0; blocks = []; probe_err = None; last = None
    mode = "value"; fp_seen = []; fp_t0 = None; vals = []; tickers = []
    if first is not None and first_t is not None and isinstance(first, dict): vals.append((first_t, first))
    if first is not None:
        reads = 1; last = first
    def tele(stable, why):
        d = {"rule": "R1", "waited_s": round(clock() - t0, 3), "reads": reads, "probes": probes, "mode": mode, "stable": stable, "why": why, "changed": changed}
        if blocks: d["gate_block"] = blocks[-5:]; d["gate_block_n"] = len(blocks)
        if probe_err: d["probe_err"] = probe_err
        if tickers: d["tickers"] = tickers[:10]
        return d
    val_started = False
    if pre_fp is not None and pre_t is not None and first is not None:
        tail.append((pre_t, pre_fp)); fp_seen.append(pre_fp); fp_t0 = pre_t
    while True:
        if tail:
            need = min(c["poll_s"], c["min_span_s"] / max(1, c["same_reads"] - 1))
            dt = need - (clock() - tail[-1][0])
            if dt > 0: sleep(dt)
        ok = True; p = None
        if probe is not None:
            try: p = probe(); probes += 1
            except Exception as e: p = None; probe_err = repr(e)[:120]
            ok, why = _probe_gate(p, c)
            if not ok: blocks.append(why); tail = []
        fp = p.get("fp") if isinstance(p, dict) and mode != "value_forced" else None
        if ok and fp is not None and mode in ("value", "fp") and not val_started:
            mode = "fp"; t = clock()
            if fp_t0 is None: fp_t0 = t
            if tail and tail[-1][1] != fp: changed += 1; tail = []
            tail.append((t, fp)); fp_seen.append(fp)
            if len(tail) >= c["same_reads"] and tail[-1][0] - tail[0][0] >= c["min_span_s"] - 1e-6:
                if first is not None and pre_fp is not None and all(x == pre_fp for x in fp_seen):
                    return first, tele(True, "stable")
                last = read(); reads += 1
                return last, tele(True, "stable")
            if not tail[:-1] and t - fp_t0 >= c.get("fp_switch_s", 2.0) and changed >= 2:
                mode = "value_forced"; tail = []
        elif ok:
            if mode == "fp": mode = "value_forced"
            if not val_started and first is not None and first_t is not None and not tail and not blocks:
                tail.append((first_t, ws_key(first, fields, ignore)))
                gap = min(c["poll_s"], c["min_span_s"] / max(1, c["same_reads"] - 1)) - (clock() - first_t)
                if gap > 0: sleep(gap)
            val_started = True
            t = clock(); v = read(); reads += 1; k = ws_key(v, fields, ignore); last = v
            if isinstance(v, dict) and not fields:
                vals.append((t, v))
                tk = _tickers(vals, ignore, c["same_reads"])
                if tk:
                    ignore = tuple(ignore) + tuple(tk); tickers.extend(x for x in tk if x not in tickers)
                    tail = [(tt, ws_key(vv, fields, ignore)) for tt, vv in vals[-c["same_reads"]:]]; k = tail[-1][1]
                    if len(set(x[1] for x in tail)) == 1 and tail[-1][0] - tail[0][0] >= c["min_span_s"] - 1e-6:
                        return v, tele(True, "stable")
            if tail and tail[-1][1] != k: changed += 1; tail = []
            if not tail or tail[-1][0] != t: tail.append((t, k))
            if len(tail) >= c["same_reads"] and tail[-1][0] - tail[0][0] >= c["min_span_s"] - 1e-6:
                return v, tele(True, "stable")
        if clock() - t0 >= c["cap_s"]:
            if mode == "fp" or not ok or last is None:
                last = read(); reads += 1
            return last, tele(False, "cap")
        if not ok: sleep(min(c["poll_s"], 0.3))

def timed_rules_for(steps, registry):
    out = []
    for i, s in enumerate(steps or []):
        op = (s or {}).get("op"); args = (s or {}).get("args") or {}
        for r in registry or []:
            pat = str(r.get("op") or "")
            hit = (re.search(pat[3:], op or "") is not None) if pat.startswith("re:") else (pat == op)
            if hit and isinstance(r.get("args"), dict):
                hit = all((str(v)[3:] and re.search(str(v)[3:], str(args.get(k, ""))) is not None) if str(v).startswith("re:") else args.get(k) == v for k, v in r["args"].items())
            if not hit: continue
            d = r.get("delay_s")
            if r.get("delay_arg") and isinstance(args.get(r["delay_arg"]), (int, float, str)):
                try: d = float(args[r["delay_arg"]]) * float(r.get("arg_scale", 1))
                except Exception: pass
            if isinstance(d, (int, float)) and d > 0:
                out.append({"op": op, "i": i, "delay_s": float(d), "fields": list(r.get("fields") or []), "note": r.get("note")})
    return out

def timed_wait_s(rules, cfg=None, since_s=0.0):
    c = ws_cfg(cfg)
    if not rules: return 0.0, False
    need = max(r["delay_s"] for r in rules) * (1 + c["timed_margin"])
    cut = need > c["timed_max_s"]
    return max(0.0, min(need, c["timed_max_s"]) - max(0.0, since_s)), cut

def wait_saved(probe, cfg=None, clock=_time.monotonic, sleep=_time.sleep):
    c = ws_cfg(cfg); t0 = clock(); n = 0; samples = 0; via = None; err = None
    while clock() - t0 < c["saved_cap_s"]:
        try: p = probe()
        except Exception as e: p = None; err = repr(e)[:120]
        samples += 1
        if not isinstance(p, dict):
            via = "no_signal"; break
        g_ok, _ = _probe_gate(dict(p, busy=None), c)
        if p.get("saving"): ok = False; v = None
        elif p.get("saved"): ok = True; v = "saved"
        elif p.get("saved") is None and g_ok and not p.get("busy"): ok = True; v = "net_idle"
        else: ok = False; v = None
        n = n + 1 if ok else 0
        if n >= c["saved_reads"]:
            via = v; break
        sleep(0.5)
    d = {"rule": "R3", "waited_s": round(clock() - t0, 3), "ok": via not in (None, "no_signal"), "via": via or "cap", "samples": samples}
    if err: d["probe_err"] = err
    return d
