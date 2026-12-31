#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, re

MIN_TYPED = 6
PASTE_RE = re.compile(r"(?i)(?:^|[^a-z])paste(?:[^a-z]|$)")
COPY_RE = re.compile(r"(?i)(?:^|[^a-z])(copy|cut)(?:[^a-z]|$)")
CTRL_V = re.compile(r"(?i)\b(ctrl|cmd|control|command|meta)\s*[+\- ]\s*v\b")
CTRL_CX = re.compile(r"(?i)\b(ctrl|cmd|control|command|meta)\s*[+\- ]\s*[cx]\b")
TYPE_KEYS = ("text", "value", "content", "body", "title", "query", "input", "keys_text")
KEY_OPS = ("key", "keys", "hotkey", "press", "press_key", "shortcut", "type_keys")
CTL_KEYS = ("id", "label", "name", "control", "ctrl", "target", "button", "item", "ident", "key", "keys", "combo")


def shell_fields(tc):
    tc = tc or {}
    explicit = isinstance(tc.get("heldout_shell_fields"), list)
    sh = list(tc["heldout_shell_fields"]) if explicit else list(tc.get("shell_paths") or [])
    exact = {str(x) for x in sh if not str(x).endswith("*")} - {tc.get("page_field") or "page", "page"}
    prefix = tuple(str(x)[:-1] for x in sh if str(x).endswith("*") and len(str(x)) > 1)
    if not explicit:
        fc = tc.get("field_class") or {}
        exact = {f for f in exact if fc.get(f) != "logic"}
    return exact, prefix, ("heldout_shell_fields" if explicit else "shell_paths(回退;field_class=logic 的除外)"), explicit


def _steps(t):
    return t.get("clean_steps") or t.get("steps") or []


def shell_asserts(tasks, tc):
    exact, prefix, src, _ = shell_fields(tc)
    out = []
    for t in tasks or []:
        if not isinstance(t, dict): continue
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"): continue
            for i, a in enumerate(tt.get("logic") or []):
                r = str(a.get("path") or "").split("/")[0]
                if r and (r in exact or (prefix and r.startswith(prefix))):
                    out.append({"task": t.get("id"), "src": t.get("src"), "test": tt.get("id"), "idx": i, "at": a.get("at"), "path": a.get("path"),
                                "op": a.get("op", "eq"), "field": r, "value": a.get("value")})
    return out


def _ctl_text(args):
    vals = []
    for k in CTL_KEYS:
        v = (args or {}).get(k)
        if isinstance(v, (str, int, float)): vals.append(str(v))
        elif isinstance(v, list): vals += [str(x) for x in v if isinstance(x, (str, int, float))]
    return " ".join(vals)


def is_paste(step):
    op = str(step.get("op") or ""); args = step.get("args") or {}
    if "paste" in op.lower(): return True
    if op.lower() in KEY_OPS and CTRL_V.search(_ctl_text(args)): return True
    return bool(PASTE_RE.search(_ctl_text(args))) and not any(w in op.lower() for w in ("type", "input", "fill"))


def is_copy(step):
    op = str(step.get("op") or ""); args = step.get("args") or {}
    if re.search(r"(?i)copy|(^|_)cut($|_)", op): return True
    if op.lower() in KEY_OPS and CTRL_CX.search(_ctl_text(args)): return True
    return bool(COPY_RE.search(_ctl_text(args)))


def typed_texts(step):
    op = str(step.get("op") or "").lower(); args = step.get("args") or {}
    if is_paste(step): return []
    out = []
    for k in TYPE_KEYS:
        v = args.get(k)
        if isinstance(v, str) and len(v.strip()) >= MIN_TYPED and "$CLIP" not in v: out.append(v.strip())
    if not out and any(w in op for w in ("type", "input", "fill", "enter_text", "set_text")):
        for v in args.values():
            if isinstance(v, str) and len(v.strip()) >= MIN_TYPED and "$CLIP" not in v: out.append(v.strip())
    return out


def _norm(s): return re.sub(r"\s+", " ", s or "").strip()


def _leaves(v, out):
    if isinstance(v, dict):
        for x in v.values(): _leaves(x, out)
    elif isinstance(v, list):
        for x in v: _leaves(x, out)
    elif v is not None: out.append(str(v))
    return out


def _state_text(st):
    if not isinstance(st, dict): return ""
    return _norm(" \u0001 ".join(_leaves({k: v for k, v in st.items() if "clip" not in str(k).lower() and not str(k).startswith("_")}, [])))


def _val_text(v):
    return _norm(" \u0001 ".join(_leaves(v, [])) if not isinstance(v, str) else v)


def clipboard_residual(tasks, states_of=None):
    out = []
    for t in tasks or []:
        if not isinstance(t, dict): continue
        S = _steps(t); tid = t.get("id")
        states = states_of(tid) if states_of else None
        copied = False
        for p, st in enumerate(S, 1):
            if is_copy(st): copied = True; continue
            if not is_paste(st) or copied: continue
            if any(isinstance((st.get("args") or {}).get(k), str) and (st.get("args") or {}).get(k).strip() for k in TYPE_KEYS):
                continue
            prior = [(j, x) for j, s_ in enumerate(S[:p - 1], 1) for x in typed_texts(s_)]
            if not prior: continue
            before = _state_text(states[p - 1]) if states and len(states) > p - 1 else None
            gone = [(j, x) for j, x in prior if before is None or _norm(x) not in before]
            if before is None:
                ids = {}
                for j, s_ in enumerate(S[:p - 1], 1):
                    k = (s_.get("args") or {}).get("id") or (s_.get("args") or {}).get("target")
                    if typed_texts(s_): ids.setdefault(k, []).append(j)
                over = {j for js in ids.values() for j in js[:-1]}
                gone = [(j, x) for j, x in gone if j in over]
            if not gone: continue
            for tt in t.get("tests") or []:
                if tt.get("rt") in ("setup", "void"): continue
                for i, a in enumerate(tt.get("logic") or []):
                    at = int(a.get("at") or 0)
                    if at < p or a.get("op", "eq") in ("ne", "not_null", "null"): continue
                    ev = _val_text(a.get("value"))
                    retyped = {_norm(x) for s_ in S[p:at] for x in typed_texts(s_)}
                    hit = [(j, x) for j, x in gone if _norm(x) in ev and not any(_norm(x) in r for r in retyped)]
                    if hit:
                        out.append({"task": tid, "src": t.get("src"), "test": tt.get("id"), "idx": i, "at": at, "path": a.get("path"), "paste_step": p,
                                    "paste_op": st.get("op"), "typed_step": hit[0][0], "typed": hit[0][1][:80], "value": a.get("value")})
            break
    return out


def lint(tasks, tc, states_of=None):
    sa = shell_asserts(tasks, tc); cr = clipboard_residual(tasks, states_of)
    return {"shell_asserts": sa, "clipboard_residual": cr, "shell_fields": sorted(shell_fields(tc)[0]), "shell_src": shell_fields(tc)[2],
            "n_shell": len(sa), "n_clip": len(cr), "clip_tasks": sorted({x["task"] for x in cr})}


def og_states_of(root):
    import os
    def f(tid):
        p = os.path.join(root, "oracle_generation", "%s.json" % tid)
        try:
            og = json.load(open(p, encoding="utf-8"))
            r = og.get("runs") or []
            return r[0].get("states") if r else None
        except Exception:
            return None
    return f
