# -*- coding: utf-8 -*-
import json, os, re

DEFAULTS = {
    "enabled": True,
    "status_min": 400,
    "title_re": [r"(?<![\d.])404(?![\d.])", r"\bnot\s+found\b", r"\bpage\s+(?:does\s*n[o']?t|doesn't|not)\s+exist", r"找不到(?:该|此|这个)?页面",
                 r"页面(?:不存在|未找到|找不到)", r"\b(?:error|http)\s*(?:40[0-9]|410|5\d\d)\b"],
    "body_re": [r"\bpage\s+not\s+found\b", r"(?<![\d.])404(?![\d.])\s*(?:[-:|]\s*)?(?:page\s+)?not\s+found", r"\bthe\s+page\s+you\s+(?:are|were|'re)\s+looking\s+for\b",
                r"找不到(?:该|此|这个|您要的)?页面", r"页面(?:不存在|未找到|找不到)", r"\bpage\s+(?:does\s*n[o']?t|doesn't)\s+exist"],
    "extra_re": [],
    "body_max_chars": 3000,
    "allow_pages": [],
}


def cfg(app=None, override=None):
    c = dict(DEFAULTS)
    if app:
        try:
            with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: c.update((json.load(f) or {}).get("error_page") or {})
        except Exception: pass
    if override: c.update(override)
    return c


def _rx(v):
    if not v: return []
    return [v] if isinstance(v, str) else list(v)


def _hit(pats, s):
    for p in pats:
        try:
            if re.search(p, s, re.I): return p
        except re.error: continue
    return None


def detect(info, conf=None, page=None):
    c = conf or DEFAULTS
    if not c.get("enabled", True) or not isinstance(info, dict): return None
    if page is not None and page in set(c.get("allow_pages") or []): return None
    why = []
    st = info.get("status")
    try: st = int(st) if st not in (None, "", 0, "0") else None
    except (TypeError, ValueError): st = None
    if st is not None and st >= int(c.get("status_min", 400)): why.append("status %d" % st)
    tpat = _rx(c.get("title_re")) + _rx(c.get("extra_re"))
    for k in ("title", "h1"):
        s = str(info.get(k) or "").strip()
        if s:
            p = _hit(tpat, s)
            if p: why.append("%s 命中 %r: %s" % (k, p, s[:80]))
    body = str(info.get("text") or "")
    blen = info.get("text_len") if isinstance(info.get("text_len"), int) else len(body.strip())
    if body and blen <= int(c.get("body_max_chars", 3000)):
        p = _hit(_rx(c.get("body_re")) + _rx(c.get("extra_re")), body)
        if p: why.append("正文命中 %r" % p)
    if not why: return None
    return {"why": why, "status": st, "title": info.get("title")}
