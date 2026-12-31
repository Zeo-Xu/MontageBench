#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, fnmatch, json, os, re, sys

VERSION = "display_rules/1.0"
KINDS = ("date", "number", "seq")
UNORDERED_OPS = ("set_eq", "multiset", "set")
SKIP_OPS = ("ne", "not_null", "null", "absent", "not_contains")

MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
WD = r"(?:Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun)[a-z]*\.?"
TIME = r"(?:\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?|\d{1,2}\s*[AaPp]\.?[Mm]\.?)"
YEAR = r"(?:19|20)\d{2}"
_D1 = [("mon_d", r"%s\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+%s)?" % (MON, YEAR)),
       ("d_mon", r"\d{1,2}\s+%s(?:,?\s+%s)?" % (MON, YEAR)),
       ("iso", r"%s-\d{1,2}-\d{1,2}(?:[T ]%s)?" % (YEAR, TIME)),
       ("num", r"\d{1,2}[/.]\d{1,2}[/.](?:%s|\d{2})" % YEAR),
       ("zh", r"(?:%s\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日" % YEAR),
       ("rel", r"(?i:today|tomorrow|yesterday|now|just now|\d+\s+(?:second|minute|hour|day|week|month|year)s?\s+ago|in\s+\d+\s+(?:minute|hour|day|week|month|year)s?|"
               r"今天|明天|昨天|刚刚|\d+\s*(?:分钟|小时|天|周|个月|年)前)")]
DATE1 = "(?:%s)" % "|".join(r for _, r in _D1)
DATE_FULL = re.compile(r"^\s*(?:(?:%s),?\s+)?(%s)(?:\s*(?:-|–|—|to|~|至)\s*(%s))?(?:,?\s*(?:at\s+)?(%s))?\s*$" % (WD, DATE1, DATE1, TIME))
NUM_FULL = re.compile(r"^\s*(\()?\s*([-+−])?\s*([$€£¥₹]|USD|EUR|CNY|RMB)?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:[eE][-+]?\d+)?(\s*%|\s+[A-Za-z]{1,4})?\s*(\))?\s*$")


def _kind_of_date(s):
    for k, r in _D1:
        if re.fullmatch(r, s.strip()): return k
    return "other"


def date_category(s):
    if not isinstance(s, str) or len(s) > 60: return None
    m = DATE_FULL.match(s)
    if not m: return None
    a, b, tm = m.group(1), m.group(2), m.group(3)
    feats = set()
    if re.search(YEAR, a) or (b and re.search(YEAR, b)): feats.add("year")
    if tm or re.search(TIME, a.split("T")[-1] if "T" in a else ""): feats.add("time")
    if b: feats.add("range")
    if re.match(r"^\s*%s" % WD, s): feats.add("weekday")
    return ("date", _kind_of_date(a)) + tuple(sorted(feats))


def date_segments(s):
    if not isinstance(s, str): return []
    c = date_category(s)
    if c: return [c]
    out = []
    for line in re.split(r"[\n\r]+|\s[·|•]\s", s):
        c = date_category(line)
        if c: out.append(c)
    return out


def number_category(s):
    if not isinstance(s, str) or not s.strip() or len(s) > 40: return None
    m = NUM_FULL.match(s)
    if not m: return None
    par, sign, cur, ip, dec, suf, par2 = m.groups()
    feats = set()
    if "," in ip: feats.add("sep")
    if dec and len(dec) > 2 and dec.endswith("0"): feats.add("dec_pad")
    if cur: feats.add("cur")
    suf = (suf or "").strip() or None
    if suf == "%": feats.add("pct")
    if par and par2: feats.add("neg_paren")
    if re.search(r"\d[eE][-+]?\d", s): feats.add("sci")
    if suf and suf != "%" and not re.fullmatch(r"[eE]", suf): feats.add("unit")
    return ("number",) + tuple(sorted(feats)) if feats else None


def tmpl(path):
    return "/".join("*" if re.fullmatch(r"\d+|\d+[:,._-]\d+|[rR]\d+[cC]\d+", p) else p for p in str(path).split("/") if p != "")


def _walk(v, path, out):
    if isinstance(v, dict):
        for k, x in v.items():
            if str(k).startswith("_"): continue
            _walk(x, path + [str(k)], out)
    elif isinstance(v, list):
        out.append(("/".join(path), v))
        for i, x in enumerate(v): _walk(x, path + [str(i)], out)
    else:
        out.append(("/".join(path), v))
    return out


def value_categories(v, base, kinds):
    out = set()
    for p, x in _walk(v, [x for x in str(base).split("/") if x != ""], []):
        t = tmpl(p)
        if isinstance(x, list):
            if "seq" in kinds and len(x) >= 2: out.add((t, ("seq", "multi")))
            continue
        if isinstance(x, str):
            if "date" in kinds:
                for c in date_segments(x): out.add((t, c))
            if "number" in kinds:
                c = number_category(x)
                if c: out.add((t, c))
    return out


def _get(st, path):
    cur = st
    for k in str(path).split("/"):
        if k == "": continue
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur


def _key(x): return json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)


def insert_positions(S, path):
    out = set()
    for k in range(1, len(S)):
        a, b = _get(S[k - 1], path), _get(S[k], path)
        if not (isinstance(a, list) and isinstance(b, list)) or len(b) != len(a) + 1 or len(a) < 1: continue
        ka, kb = [_key(x) for x in a], [_key(x) for x in b]
        for j in range(len(kb)):
            if kb[:j] + kb[j + 1:] == ka:
                out.add("head" if j == 0 else ("tail" if j == len(kb) - 1 else "mid")); break
    return out


def _list_paths(st, out, path=()):
    if isinstance(st, dict):
        for k, x in st.items():
            if not str(k).startswith("_"): _list_paths(x, out, path + (str(k),))
    elif isinstance(st, list):
        out.add("/".join(path))
        for i, x in enumerate(st): _list_paths(x, out, path + (str(i),))
    return out


def cfg(tc):
    c = dict((tc or {}).get("heldout_display_rules") or {})
    c.setdefault("enable", True); c.setdefault("kinds", list(KINDS)); c.setdefault("scope", "template")
    c.setdefault("ignore_fields", []); c.setdefault("block", False)
    return c


def _ignored(path, ign):
    r = str(path).split("/")[0]
    return any(fnmatch.fnmatchcase(r, g) or fnmatch.fnmatchcase(str(path), g) for g in ign)


def _unordered(x, tc):
    if (x.get("op") or "eq") not in UNORDERED_OPS: return False
    d = ((tc or {}).get("field_decl") or {}).get(str(x.get("path")).split("/")[0]) or {}
    return not d.get("list_ordered")


def shown_categories(shown_tasks, runs_of, kinds, scope="template"):
    cats = collections.defaultdict(set); lpaths = set()
    for t in shown_tasks or []:
        for S in runs_of(t.get("id")) or []:
            for st in S:
                if not isinstance(st, dict): continue
                for p, c in value_categories(st, "", kinds):
                    cats[p.split("/")[0] if scope == "root" else p].add(c)
                if "seq" in kinds: _list_paths(st, lpaths)
            if "seq" in kinds:
                for lp in lpaths:
                    for pos in insert_positions(S, lp):
                        tp = tmpl(lp); cats[tp.split("/")[0] if scope == "root" else tp].add(("seq", "insert_" + pos))
    return cats


def check(heldout_tasks, shown_tasks, runs_of, tc=None, gf=None):
    c = cfg(tc); kinds = tuple(k for k in c["kinds"] if k in KINDS); scope = c["scope"]
    if not c["enable"]: return {"enabled": False, "items": [], "n": 0, "tasks": [], "by_kind": {}, "cfg": c}
    shown = shown_categories(shown_tasks, runs_of, kinds, scope)
    anyf = collections.defaultdict(set)
    for p, cs in shown.items():
        for x in cs: anyf[x].add(p)
    items = []
    for t in heldout_tasks or []:
        tid = t.get("id"); runs = runs_of(tid) or []; seen = set()
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"): continue
            for i, x in enumerate(tt.get("logic") or []):
                if x.get("kind") not in (None, "value") or not x.get("path"): continue
                op = x.get("op") or "eq"
                if op in SKIP_OPS or _ignored(x["path"], c["ignore_fields"]): continue
                v = x.get("value")
                if v is None or (isinstance(v, str) and v.startswith("$GT")):
                    at = int(x.get("at") or 0); v = _get(runs[0][at], x["path"]) if runs and at < len(runs[0]) else None
                if v is None: continue
                cats = value_categories(v, x["path"], kinds)
                if _unordered(x, tc): cats = {pc for pc in cats if pc[1][0] != "seq"}
                if "seq" in kinds and isinstance(v, list) and len(v) >= 2 and not _unordered(x, tc):
                    at = int(x.get("at") or 0)
                    for S in runs:
                        for pos in insert_positions(S[:at + 1], x["path"]): cats.add((tmpl(x["path"]), ("seq", "insert_" + pos)))
                for p, cat in sorted(cats, key=str):
                    key = p.split("/")[0] if scope == "root" else p
                    if cat in shown.get(key, set()): continue
                    if (tid, tt.get("id"), i, key, cat) in seen: continue
                    seen.add((tid, tt.get("id"), i, key, cat))
                    items.append({"task": tid, "test": tt.get("id"), "idx": i, "at": x.get("at"), "path": x["path"], "field": key, "kind": cat[0],
                                  "category": "/".join(cat[1:]), "value": v if not isinstance(v, (list, dict)) else json.dumps(v, ensure_ascii=False)[:160],
                                  "shown_here": sorted("/".join(z[1:]) for z in shown.get(key, set()) if z[0] == cat[0]),
                                  "seen_elsewhere": sorted(anyf.get(cat, set()))[:5],
                                  "excluded_legacy": bool(gf and gf(t))})
    bk = collections.Counter("%s:%s" % (x["kind"], x["category"]) for x in items)
    return {"enabled": True, "version": VERSION, "cfg": c, "items": items, "n": len(items), "tasks": sorted({x["task"] for x in items}),
            "by_kind": dict(bk), "by_field": dict(collections.Counter(x["field"] for x in items)),
            "shown_categories": {p: sorted("/".join(z) for z in cs) for p, cs in sorted(shown.items())}}


def prefs_consistency(tasks, runs_of):
    n = 0; w = 0; wo = []; bad = []; diff = []; seen = {}
    for t in tasks or []:
        for k, S in enumerate(runs_of(t.get("id")) or []):
            if not S: continue
            n += 1; ap = ((S[0] or {}).get("_env") or {}).get("account_prefs")
            if not ap: wo.append(t.get("id")); continue
            w += 1
            if not ap.get("ok", True): bad.append({"task": t.get("id"), "run": k, "values": ap.get("values")})
            key = _key(ap.get("baseline")); v = _key(ap.get("values"))
            seen.setdefault(key, set()).add(v)
    for key, vs in seen.items():
        if len(vs) > 1: diff.append({"baseline": json.loads(key), "n_value_sets": len(vs)})
    return {"n_runs": n, "with": w, "without": len(wo) if w else 0, "without_tasks": sorted(set(wo))[:20] if w else [],
            "not_ok": bad[:40], "values_differ": diff, "baselines": len(seen)}


def pack_runs_of(root):
    cache = {}
    def f(tid):
        if tid in cache: return cache[tid]
        out = []
        for d in ("oracle_generation_probe", "oracle_generation"):
            p = os.path.join(root, d, "%s.json" % tid)
            try: o = json.load(open(p, encoding="utf-8"))
            except Exception: continue
            rs = [[s if isinstance(s, dict) else {} for s in r.get("states") or []] for r in o.get("runs") or [] if not r.get("op_errors")]
            if rs: out = rs; break
        cache[tid] = out
        return out
    return f


def run_pack(root):
    root = os.path.abspath(root)
    raw = json.load(open(os.path.join(root, "tasks", "ledger.json"), encoding="utf-8"))
    L = raw.get("tasks") if isinstance(raw, dict) else raw
    tc = {}
    try: tc = json.load(open(os.path.join(root, "tier_config.json"), encoding="utf-8"))
    except Exception: pass
    H = [t for t in L if isinstance(t, dict) and t.get("src") == "heldout" and not t.get("inj_of")]
    S = [t for t in L if isinstance(t, dict) and t.get("src") != "heldout" and not t.get("inj_of")]
    ro = pack_runs_of(root)
    r = check(H, S, ro, tc)
    r.update({"pack": root, "n_heldout": len(H), "n_shown": len(S), "account_prefs": prefs_consistency(H + S, ro)})
    return r


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="未演示的显示规则(只读)")
    ap.add_argument("--pack", required=True, action="append"); ap.add_argument("--json", action="store_true"); ap.add_argument("--limit", type=int, default=12)
    a = ap.parse_args(argv)
    res = []
    for p in a.pack:
        r = run_pack(p); res.append(r)
        if a.json: continue
        ap_ = r["account_prefs"]
        print("== %s:held-out %d 题 / 展示 %d 题 → 未演示 %d 条断言 / %d 题  %s;账号偏好留痕 %d / %d 趟" % (
            os.path.basename(r["pack"]), r["n_heldout"], r["n_shown"], r["n"], len(r["tasks"]), r["by_kind"], ap_["with"], ap_["n_runs"]))
        for x in r["items"][:a.limit]:
            print("   %s %s#%d @%s %s  %s:%s  值=%r  展示题同字段=%s%s" % (x["task"], x["test"], x["idx"], x["at"], x["path"], x["kind"], x["category"],
                                                               str(x["value"])[:60], x["shown_here"] or "无", ("  别的字段见过:%s" % x["seen_elsewhere"]) if x["seen_elsewhere"] else ""))
    if a.json: print(json.dumps([{k: v for k, v in r.items() if k != "shown_categories"} for r in res], ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
