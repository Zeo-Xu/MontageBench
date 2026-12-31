#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""forms.py — 形态参数(profiles/forms.json)读取。阶段 1(停爬封顶、边爬边记)和阶段 2(候选来源、等价类归并)共用。

  form_of(app)            → 规范形态名(tier_config.json 的 form 键;别名见 forms.json _aliases)
  params(app=None, form=None, override=None) → dict(该形态参数 + tier_config crawl_saturation / deps_cfg 覆盖 + override)
"""
import json, os

SKILL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FORMS_JSON = os.path.join(SKILL, "profiles", "forms.json")


def table():
    with open(FORMS_JSON, encoding="utf-8") as f: return json.load(f)


def canon(form):
    t = table(); f = str(form or "").strip()
    if f in t and not f.startswith("_"): return f
    al = t.get("_aliases") or {}
    if f in al: return al[f]
    if f.lower() in al: return al[f.lower()]
    raise KeyError("未知形态 %r(profiles/forms.json:%s)" % (form, ", ".join(k for k in t if not k.startswith("_"))))


def tier_config(app):
    p = os.path.join(app or ".", "tier_config.json")
    if not os.path.exists(p): return {}
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}


def form_of(app, default=None):
    f = tier_config(app).get("form") or default
    if not f: raise KeyError("tier_config.json 没有 form 键(toolsite / single_webapp / web_local / electron / native / saas),也没传 --form")
    return canon(f)


def params(app=None, form=None, override=None):
    tc = tier_config(app) if app else {}
    f = canon(form) if form else form_of(app)
    p = dict(table()[f]); p["form"] = f
    for k in ("crawl_saturation", "deps_cfg"):
        for kk, v in (tc.get(k) or {}).items(): p[kk] = v
    for kk, v in (override or {}).items():
        if v is not None: p[kk] = v
    return p
