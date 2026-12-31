#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import math

import forms
import gate_approvals as GA

DEFAULT_CAP = 300
DEFAULT_TARGET = 270
DEFAULT_FULL_BELOW = 400
EXC_MAX = 500
EXC_FORMS = ("saas", "native")


def _round50(x):
    return int(math.ceil(x / 50.0) * 50)


def target_for(cap):
    return int(cap * 0.9)


def full_below_for(cap):
    return _round50(cap * 1.3)


def defaults(app=None, form=None):
    try:
        fp = forms.params(app, form)
    except Exception:
        fp = {}
    cap = int(fp.get("hard_cap") or DEFAULT_CAP)
    return {"cap": cap, "target": int(fp.get("scope_target") or target_for(cap)),
            "full_below": int(fp.get("scope_full_below") or full_below_for(cap)), "form": fp.get("form")}


def check_exception(entry, form, default_cap):
    if not entry: return False, None, None, None
    if not isinstance(entry, dict): return False, None, None, "cell_cap 不是对象"
    ok, dec = GA.decision_ok(entry)
    if not ok: return False, None, dec, "缺 decision 或 decision 无效"
    try: cap = int(entry.get("cap"))
    except Exception: return False, None, dec, "cap 不是整数"
    if cap > EXC_MAX: return False, cap, dec, "cap %d > 例外上限 %d" % (cap, EXC_MAX)
    if cap <= default_cap: return False, cap, dec, "cap %d 不高于形态缺省 %d(不需要例外)" % (cap, default_cap)
    if form not in EXC_FORMS: return False, cap, dec, "形态 %s 不在例外范围(只限 %s)" % (form, " / ".join(EXC_FORMS))
    return True, cap, dec, None


def effective(app=None, form=None):
    """→ {cap, target, full_below, form, source: "forms" | "approved_override", default_cap, decision?, rejected?}"""
    d = defaults(app, form)
    out = dict(d, source="forms", default_cap=d["cap"])
    if not app: return out
    entry = GA.load(app).get("cell_cap")
    ok, cap, dec, why = check_exception(entry, d["form"], d["cap"])
    if ok:
        out.update({"cap": cap, "target": target_for(cap), "full_below": full_below_for(cap), "source": "approved_override", "decision": dec})
    elif entry:
        out["rejected"] = {"entry": entry, "why": why}
    return out
