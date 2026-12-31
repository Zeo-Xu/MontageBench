#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import re

TC_KEY = "present_norm"
ENFORCE_KEY = "present_norm_enforce"
DEFAULT_TIER = "none"
TIERS = ("none", "separator_ws_insensitive", "ws_insensitive", "casefold")

TIER_CMP = {"none": None, "separator_ws_insensitive": None, "ws_insensitive": "ws_insensitive", "casefold": "casefold_eq"}
TIER_NEEDS = {"separator_ws_insensitive": ("separators",), "ws_insensitive": ("why", "attest"), "casefold": ("why",)}
PRESENT_CMPS = ("ws", "ws_insensitive", "casefold_eq", "text")
SEP_CANDIDATES = ("·", "•", "|", "–", "—", "~")


class Registry(object):

    def __init__(self, table=None, errors=None, enforce=False, sources=None):
        self.table = table or {}
        self.errors = list(errors or [])
        self.enforce = bool(enforce)
        self.sources = sources or {}

    @property
    def declared(self):
        return bool(self.table)

    def entry(self, field):
        return self.table.get(field)

    def tier(self, field):
        e = self.table.get(field)
        return (e or {}).get("tier", DEFAULT_TIER)

    def separators(self, field):
        return list(((self.table.get(field) or {}).get("separators") or []))

    def summary(self):
        if not self.table:
            return "呈现归一档位登记 0 个字段(全部按 none 严格比)"
        by = {}
        for f, e in sorted(self.table.items()):
            by.setdefault(e.get("tier", DEFAULT_TIER), []).append(f)
        return "呈现归一档位:" + ";".join("%s=%d(%s)" % (t, len(fs), ",".join(fs[:6])) for t, fs in sorted(by.items()))


def _one(field, raw, src):
    e = {"tier": raw, "src": src} if isinstance(raw, str) else dict(raw or {})
    e.setdefault("src", src)
    bad = []
    if not isinstance(raw, (str, dict)):
        return None, ["present_norm[%s]: 必须是档位字符串或对象(实际 %s)" % (field, type(raw).__name__)]
    tier = (e.get("tier") or "").strip()
    if tier not in TIERS:
        bad.append("档位 %r 不在 %s 里(要「不放宽」就显式写 none)" % (tier or None, list(TIERS)))
    else:
        e["tier"] = tier
        for k in TIER_NEEDS.get(tier, ()):
            v = e.get(k)
            if not v or (isinstance(v, (list, tuple)) and not len(v)):
                bad.append("档位 %s 缺 %s(%s)" % (tier, k, {
                    "separators": "分隔符要逐个列出,不许靠猜",
                    "why": "要写明为什么这属于呈现而不是语义",
                    "attest": "必须逐字段核过「空白只出现在分隔符 / 数值与单位之间」—— 多词内容请改用 separator_ws_insensitive",
                }.get(k, "必填")))
        seps = e.get("separators")
        if seps is not None and tier == "separator_ws_insensitive":
            if not isinstance(seps, list) or not all(isinstance(x, str) and len(x) >= 1 for x in seps):
                bad.append("separators 必须是非空字符串数组(实际 %r)" % (seps,))
    if bad:
        return None, ["present_norm[%s]: %s" % (field, ";".join(bad))]
    return e, []


def load(app=None, tc=None, fields=None):
    tc = tc or {}
    if fields is None and app:
        fields = _jload(os.path.join(app, "fields.json")) or {}
    fields = fields or {}
    table, errors, sources = {}, [], {}
    for src, raw in (("fields", (fields or {}).get(TC_KEY)), ("tier_config", tc.get(TC_KEY))):
        if raw in (None, "", [], {}):
            continue
        if not isinstance(raw, dict):
            errors.append("%s.%s 必须是对象 {字段: 档位}(实际 %s)" % (src, TC_KEY, type(raw).__name__)); continue
        for f, v in raw.items():
            if f.startswith("_"):
                continue
            e, errs = _one(f, v, src)
            errors += errs
            if not e:
                continue
            old = table.get(f)
            if old and _cmp_key(old) != _cmp_key(e):
                errors.append("present_norm[%s]: `fields.json` 与 `tier_config` 登记不一致(%s vs %s)—— "
                              "两处必须逐字一致,不然判卷读到的和造题写的不是一回事" % (f, _cmp_key(old), _cmp_key(e)))
                continue
            table[f] = e
            sources.setdefault(f, []).append(src)
    return Registry(table, errors, bool(tc.get(ENFORCE_KEY)), sources)


def _cmp_key(e):
    return (e.get("tier"), tuple((e.get("separators") or [])))


def _jload(p):
    try:
        import json
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def norm_value(s, tier, separators=()):
    if not isinstance(s, str):
        return s
    t = (tier or DEFAULT_TIER)
    if t == "none":
        return s
    if t == "separator_ws_insensitive":
        out = s
        for sep in (separators or ()):
            if not sep:
                continue
            out = re.sub(r"[ \t   ]*%s[ \t   ]*" % re.escape(sep), sep, out)
        return out
    if t == "ws_insensitive":
        return re.sub(r"\s+", "", s)
    if t == "casefold":
        return s.casefold()
    return s


def equal(a, b, tier, separators=()):
    return norm_value(a, tier, separators) == norm_value(b, tier, separators)


_WORD_WS = re.compile(r"[0-9A-Za-z一-鿿]\s+[0-9A-Za-z一-鿿]")


def _leaf_strings(v, out, cap=40):
    if len(out) >= cap:
        return
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, dict):
        for x in v.values():
            _leaf_strings(x, out, cap)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _leaf_strings(x, out, cap)


def samples_by_field(tasks):
    out = {}
    for t in (tasks or []):
        for tt in (t.get("tests") or []):
            for a in (tt.get("logic") or []):
                if not isinstance(a, dict) or a.get("kind") not in ("value", "flip"):
                    continue
                root = ((a.get("path") or "")).split("/")[0]
                if not root:
                    continue
                buf = out.setdefault(root, [])
                _leaf_strings(a.get("value"), buf)
    return out


def missing_tiers(tasks, reg, samples=None):
    samples = samples if samples is not None else samples_by_field(tasks)
    cand, risky = [], []
    for root, vals in sorted(samples.items()):
        seps = sorted({c for v in vals if isinstance(v, str) for c in SEP_CANDIDATES if c in v})
        e = reg.entry(root) if reg else None
        if seps and not e:
            ex = next((v for v in vals if any(c in v for c in seps)), "")
            cand.append({"field": root, "separators": seps, "n_samples": len(vals), "example": ex[:80]})
        if e and e.get("tier") == "ws_insensitive":
            hit = next((v for v in vals if isinstance(v, str) and _WORD_WS.search(v)), None)
            if hit:
                risky.append({"field": root, "example": hit[:80],
                              "why": "样本里有词间空白 —— 去掉全部空白会让它与去空格版等价(= 抹掉真实差异),"
                                     "请改用 separator_ws_insensitive 并逐个列分隔符"})
    return cand, risky


def rule_cmp_is_present(cmp_name):
    return (cmp_name or "") in PRESENT_CMPS


def check_rules(items, reg):
    out = []
    for it in (items or []):
        if (it or {}).get("status") not in ("cmp", "flags"):
            continue
        cmpn = (it.get("registered") or {})
        for f in (it.get("fields") or []):
            decl = (reg.entry(f) if reg else None)
            eff = (cmpn.get(f) or {}).get("cmp") or it.get("comparator")
            if not rule_cmp_is_present(eff) and not rule_cmp_is_present(it.get("comparator")):
                continue
            if decl:
                out.append({"rule": it.get("rule"), "field": f, "verdict": "declared",
                            "tier": decl.get("tier"), "why": ""})
            elif it.get("decision"):
                out.append({"rule": it.get("rule"), "field": f, "verdict": "exception",
                            "tier": None, "decision": it.get("decision"),
                            "why": "人工复核审批的例外(%s):**必须把档位写回 `fields` / `tier_config` 并记一行**,"
                                   "不许只在判卷侧临时生效(否则下次重判结果会变)" % it.get("decision")})
            else:
                out.append({"rule": it.get("rule"), "field": f, "verdict": "undeclared", "tier": None,
                            "why": "字段 %s 没有呈现归一档位声明,而规则 %s 在判卷侧把它按 %s 放宽了 —— "
                                   "归一必须来自造题侧声明(`fields.present_norm`);确实漏登记的走「人工复核审批 + 写回 fields + 记一行」"
                                   % (f, it.get("rule"), eff or it.get("comparator"))})
    return out


def rules_verdict(checks, enforce):
    und = [c for c in (checks or []) if c["verdict"] == "undeclared"]
    exc = [c for c in (checks or []) if c["verdict"] == "exception"]
    if enforce and und:
        return len(und), len(exc), (
            "present_norm:%d 条 normalize 规则把没有档位声明的字段按呈现放宽了(%s)—— "
            "`tier_config.present_norm_enforce` 为真时这是硬错:先在 `fields.present_norm` / `tier_config.present_norm` "
            "登记档位(要不放宽就显式写 none),或走人工复核审批的例外(规则里带 `decision`)"
            % (len(und), ",".join(sorted({c["field"] for c in und}))[:200]))
    return len(und), len(exc), None
