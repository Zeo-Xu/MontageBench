#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, json, os, re, sys
SPEC_WORDS = re.compile(r"(≈|~=|computed from|split on|counts? as|equals? \d|regardless|rounded to|constant|algorithm|formula|capitali[sz]es (every|each|the first)|unchanged when|invalidates|re-runs|=\s*\d)", re.I)
VISIBLE_KEYS = {"label", "text", "placeholder", "match", "rowglyph", "css", "within", "tag", "role", "control", "sibling"}
def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items(): yield from walk(v, path + "/" + str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from walk(v, path + "/%d" % i)
    elif isinstance(o, str): yield path, o
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--contract", default="driver-contract.json"); ap.add_argument("--objectives", action="store_true"); ap.add_argument("--extra-text", default=None, help="逗号分隔的额外可见文本文件(TASK.md 等)")
    ap.add_argument("--vocab", default=None, help="--objectives:逗号分隔的可见文案 JSON(driver 的标题/字段/占位表);其中字符串不算泄露"); ap.add_argument("--include-full", action="store_true", help="--objectives:连 objective_full 也查(默认只查复刻方可见的 objective;objective_full 只进 answer_key)")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    L = json.load(open(os.path.join(app, "tasks/ledger.json"), encoding="utf-8"))
    if a.objectives: return audit_objectives(app, a, L)
    c = json.load(open(os.path.join(app, a.contract), encoding="utf-8"))
    # visible vocabulary that is legitimately in the contract (captions/labels the driver locates by)
    vis = set()
    for k, v in (c.get("controls") or {}).items():
        for sp in (v.get("required_any_of") or []) + (v.get("original_only_fallback") or []):
            for kk, vv in sp.items():
                if isinstance(vv, str): vis.add(vv.lower())
    # expected values from the oracle
    # expectations on UI-vocabulary fields (captions/labels/option text the driver locates by) are visible strings, not secrets
    VOCAB_FIELDS = {"toolbar", "panels", "cards", "view", "font", "size", "spacing", "units", "listType", "delimiter", "modal", "page", "heading", "summary"}
    # generic: tier_config.contract_vocab_fields extends the UI-vocabulary field set per app (fields whose values are captions/labels/option text/page ids)
    tcp = os.path.join(app, "tier_config.json")
    if os.path.exists(tcp): VOCAB_FIELDS |= set((json.load(open(tcp, encoding="utf-8")).get("contract_vocab_fields") or []))
    # vocab sections that are machine-dumped visible strings are visible by definition (leaf strings only; still subject to spec-wording check B)
    for path, s in walk(c.get("vocab") or {}): vis.add(s.lower())
    # render_variants: accepted renderings are visible forms, but they must never be oracle expected values → checked below like any other text
    exp = set()
    for t in L:
        for tt in t["tests"]:
            for x in (tt.get("gate") or []) + (tt.get("logic") or []):
                v = x.get("value")
                if str(x.get("path", "")).split("/")[0] in VOCAB_FIELDS: continue
                if isinstance(v, (int, float)) and not isinstance(v, bool) and len(str(v)) >= 2: exp.add(str(v))
                elif isinstance(v, str) and len(v) >= 4 and v.lower() not in vis: exp.add(v)
                elif isinstance(v, list):
                    for y in v:
                        if isinstance(y, str) and len(y) >= 4 and y.lower() not in vis: exp.add(y)
    fails = []
    for path, s in walk(c):
        top = path.split("/")[1] if "/" in path else ""
        if top == "controls": continue
        if top in ("scope", "generated_by", "generated_ts", "driver", "how_to_read", "ops", "app", "origin"): continue
        if top == "contracts" and path.endswith(("/notes", "/handling")): continue   # driver-side notes (timings/thresholds of the driver itself), not product rules
        if top == "observations" and "/render_variants/" in path:                        # accepted-rendering entries: strings must not be expected values (A) — checked below; wording (B) checked too
            pass
        # pure vocabulary entries (a caption/label/option set) are visible by definition
        if top == "vocab" and (re.fullmatch(r"[A-Za-z0-9 .,&()/'’:%+×\-–]{1,40}", s) or "/" in path and path.count("/") >= 3 and len(s) <= 40): continue
        low = s.lower()
        for e in exp:
            el = e.lower()
            if el in vis: continue
            if re.fullmatch(r"-?\d+(\.\d+)?", e) and float(e) not in (10, 12, 14, 40, 100):
                if re.search(r"(?<![\w.])" + re.escape(e) + r"(?![\w.])", s) and not re.search(r"(?i)(x" + re.escape(e) + r"|size|font|\b" + re.escape(e) + r"\s*(sec|min|words|chars|lines))", s): fails.append(("A:expected-number", path, e, s[:90]))
            elif el in low and len(el) >= 6: fails.append(("A:expected-string", path, e[:40], s[:90]))
        m = SPEC_WORDS.search(s)
        if m and top in ("vocab", "contracts", "observations"):
            # observations.how may describe WHERE to read, not rules — allow a narrow set
            if top == "observations" and m.group(0).lower() in ("includes", "excludes", "is the", "are the"): continue
            fails.append(("B:spec-wording", path, m.group(0), s[:110]))
    seen = set(); fails = [f for f in fails if not (f[:3] in seen or seen.add(f[:3]))]
    print("audit_contract_leak: expected-values=%d visible-vocab=%d findings=%d" % (len(exp), len(vis), len(fails)))
    for f in fails[:80]: print("  -", f)
    sys.exit(2 if fails else 0)
def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o: yield from _keys(v)
def audit_objectives(app, a, L):
    tcp = os.path.join(app, "tier_config.json"); tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    VOCAB_FIELDS = set(tc.get("contract_vocab_fields") or []) | {"page", "heading", "title", "overlays", "ctlKeys", "ctlLabels"}
    vis = set()
    for f in (a.vocab or "").split(","):
        fp = os.path.join(app, f.strip())
        if f.strip() and os.path.exists(fp):
            for _, s_ in walk(json.load(open(fp, encoding="utf-8"))): vis.add(s_.lower())
            for k_ in _keys(json.load(open(fp, encoding="utf-8"))): vis.add(k_.lower())
    def inputs_of(t):
        lits = []
        for st in t.get("clean_steps") or []:
            for v in (st.get("args") or {}).values():
                if isinstance(v, str) and v: lits.append(v.lower())
                elif isinstance(v, list): lits.extend(str(y).lower() for y in v)
                elif isinstance(v, (int, float)) and not isinstance(v, bool): lits.append(str(v))
        return lits
    field_names = set()
    for t in L:
        for tt in t.get("tests") or []:
            for x in (tt.get("gate") or []) + (tt.get("logic") or []):
                p_ = str(x.get("path", "")).split("/")[0]
                if len(p_) >= 6 and re.search(r"[a-z][A-Z]|_", p_) and p_.lower() not in vis: field_names.add(p_)
    fails = []; n_exp = 0
    extra = []
    for f in (a.extra_text or "").split(","):
        if f.strip() and os.path.exists(os.path.join(app, f.strip())): extra.append((f.strip(), open(os.path.join(app, f.strip()), encoding="utf-8").read()))
    SPEC_OBJ = re.compile(r"(≈|~=|computed from|split on|counts? as|regardless|rounded to|(is|stays|remains|kept) constant|algorithm|formula|capitali[sz]es (every|each|the first)|unchanged when|invalidates)", re.I)
    for t in L:
        exp = set(); ins = inputs_of(t)
        def from_input(el): return any(el == l or (len(el) >= 4 and el in l) for l in ins)
        for tt in t.get("tests") or []:
            for x in (tt.get("gate") or []) + (tt.get("logic") or []):
                v = x.get("value"); pth = str(x.get("path", "")).split("/")[0]
                if pth in VOCAB_FIELDS or pth.startswith("ctl_") or v == "$GT": continue
                vals = v if isinstance(v, list) else [v]
                for y in vals:
                    if isinstance(y, bool) or y is None: continue
                    if isinstance(y, (int, float)) and len(str(y)) >= 2 and str(y) not in ins: exp.add(str(y))
                    elif isinstance(y, str) and len(y) >= 4 and not from_input(y.lower()) and y.lower() not in vis: exp.add(y)
        n_exp += len(exp)
        texts = [("objective", t.get("objective") or "")] + ([("objective_full", t.get("objective_full") or "")] if a.include_full else []) + extra
        for where, s in texts:
            low = s.lower()
            for e in exp:
                el = e.lower()
                if re.fullmatch(r"-?\d+(\.\d+)?", e):
                    if re.search(r"(?<![\w.])" + re.escape(e) + r"(?![\w.])", s): fails.append(("A:expected-number", t["id"], where, e, s[:90]))
                elif len(el) >= 6 and el in low: fails.append(("A:expected-string", t["id"], where, e[:40], s[:90]))
            m = SPEC_OBJ.search(s)
            if m: fails.append(("B:spec-wording", t["id"], where, m.group(0), s[:110]))
            for fld in field_names:
                if re.search(r"(?<![A-Za-z0-9_])" + re.escape(fld) + r"(?![A-Za-z0-9])", s): fails.append(("C:field-name", t["id"], where, fld, s[:90]))
    seen = set(); fails = [f for f in fails if not (f[:4] in seen or seen.add(f[:4]))]
    print("audit_contract_leak[objectives]: tasks=%d expected-values=%d findings=%d" % (len(L), n_exp, len(fails)))
    for f in fails[:80]: print("  -", f)
    sys.exit(2 if fails else 0)
if __name__ == "__main__": main()
