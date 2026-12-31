#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, collections, hashlib, json, os, re, sys, time

VERSION = "deps_canon/1.0"
CANON_FILE = os.path.join("deps", "canon_map.json")
DECISION = "standards/POLICY.md"
SIGNED_CLASS = ("signed", "dep")
DEPTHS = ("deep", "mid")


def _load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default


def _sha16(p):
    try:
        with open(p, "rb") as f: return hashlib.sha256(f.read()).hexdigest()[:16]
    except Exception: return None


def writer_fn(w):
    w = str(w or "")
    return w.split("::", 1)[1] if "::" in w else w


def reader_mode(rv):
    rv = str(rv or "")
    if rv.startswith("view:"): return rv
    base, sep, mods = rv.partition("@")
    _pg, csep, sub = base.partition(":")
    return (":" + sub if csep else "") + ("@" + mods if sep else "")


def reader_page(rv):
    rv = str(rv or "")
    if rv.startswith("view:"): return rv.split("@", 1)[0]
    return rv.split("@", 1)[0].split(":", 1)[0]


def canon_key(c):
    return (writer_fn(c.get("writer")), reader_mode(c.get("reader_view")), tuple(sorted(str(f) for f in c.get("proj_fields") or [])))


def _root(f): return str(f).split("/")[0].split(".")[0].split("[")[0]


def dep_receipts(app, k, vc, vca):
    v = vc.get(k) or {}
    if str(v.get("verdict")) not in SIGNED_CLASS: return [], "class_verdict:%s" % v.get("verdict")
    out = []; why = "no_dep_receipt"
    for m in v.get("by") or []:
        cv = (vca.get(m) or {}).get("verdict")
        if cv != "dep": why = "member_verdict:%s" % cv; continue
        paths = [p for p in (vca.get(m) or {}).get("receipts") or [] if isinstance(p, str)] or [os.path.join("deps", "sign_log", "%s.json" % m)]
        for p in paths:
            R = _load(os.path.join(app, p))
            if isinstance(R, dict) and R.get("verdict") == "dep": out.append(R)
            elif isinstance(R, dict): why = "receipt_verdict:%s" % R.get("verdict")
            else: why = "receipt_missing:%s" % p
    return out, (None if out else why)


def effect_of(receipts):
    return tuple(sorted({_root(f) for R in receipts for f in R.get("diff") or [] if not str(f).startswith("__")}))


_EMPTY_TXT = re.compile(r"(?i)^\s*(|none|null|no .*|—|-|–|n/?a|未设置|无)\s*$")
_DATE_RX = re.compile(r"(?i)(\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}/\d{1,2}(/\d{2,4})?\b|"
                      r"\b(today|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)\b|\d+\s*月\s*\d+\s*日|今天|明天|昨天)")
_NUM_RX = re.compile(r"^\s*[-+]?\d+(\.\d+)?\s*%?\s*$")


def _empty(x):
    return x is None or x == "" or x == {} or x == [] or (isinstance(x, str) and bool(_EMPTY_TXT.match(x)))


def value_kind(a, b):
    if isinstance(a, list) or isinstance(b, list):
        la, lb = len(a or []), len(b or []); return "list" + ("+" if lb > la else "-" if lb < la else "~")
    if isinstance(a, dict) or isinstance(b, dict): return "dict~"
    if isinstance(a, bool) or isinstance(b, bool): return "bool"
    if any(isinstance(x, (int, float)) for x in (a, b)) or all(isinstance(x, str) and _NUM_RX.match(x) for x in (a, b) if not _empty(x)) and not (_empty(a) and _empty(b)):
        return "num"
    base = "date" if any(isinstance(x, str) and _DATE_RX.search(x) for x in (a, b)) else "text"
    return base + ("+" if _empty(a) and not _empty(b) else "-" if not _empty(a) and _empty(b) else "~")


def _shape(R, f):
    return value_kind((R.get("R0") or {}).get(f), (R.get("R1") or {}).get(f))


def change_kinds(receipts):
    return tuple(sorted({(_root(f), _shape(R, f)) for R in receipts for f in R.get("diff") or [] if not str(f).startswith("__")}))


GENERIC_ENTITIES = ("task", "subtask", "project", "section", "view", "tag", "label", "list", "card", "board", "comment", "checklist", "note", "folder", "file",
                    "team", "referee", "match", "field", "column", "row", "record", "table", "workspace", "member", "user", "assignee", "due", "date", "status",
                    "priority", "filter", "sort", "group", "event", "calendar", "page", "doc", "document", "form", "question", "answer", "slide", "pool", "round",
                    "player", "schedule", "result", "setting", "theme", "habit", "reminder", "attachment", "description", "title", "category", "contact")


def _tokens(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))
    out = set()
    for t in re.split(r"[^A-Za-z]+", s.lower()):
        if len(t) < 3: continue
        out.add(t)
        if t.endswith("ies"): out.add(t[:-3] + "y")
        elif t.endswith("es") and len(t) > 4: out.update((t[:-2], t[:-1]))
        elif t.endswith("s"): out.add(t[:-1])
    return out


class EntityModel:
    def __init__(self, app):
        D = _load(os.path.join(app, "deps", "datamodel.json"), {}) or {}
        self.writers = {k: v for k, v in (D.get("writers") or {}).items() if isinstance(v, dict)}
        ents = D.get("entities") or {}
        self.vocab = set(GENERIC_ENTITIES) | {k.lower() for k, v in ents.items() if isinstance(v, dict) and v.get("conf") == "高"}
        self.has_dm = bool(D)

    def entity_of(self, writer, fields):
        w = self.writers.get(writer) or {}
        fin = [str(x) for x in (w.get("final") or []) if x]
        if fin: return tuple(sorted(set(fin))), "datamodel"
        hit = _tokens(writer_fn(writer)) & self.vocab
        if hit: return tuple(sorted(hit)), "writer_name"
        hit = set().union(*[_tokens(f) for f in fields]) & self.vocab if fields else set()
        if hit: return tuple(sorted(hit)), "field_name"
        return (), "unknown"


def build(app, out=None, write=True):
    app = os.path.abspath(app); dd = os.path.join(app, "deps")
    G = _load(os.path.join(dd, "dep_graph.json"), {}) or {}
    V = _load(os.path.join(dd, "verdicts.json"), {}) or {}
    gcls = G.get("classes") or {}; vc = V.get("classes") or {}; vca = V.get("candidates") or {}
    if not gcls: raise SystemExit("canon: 缺 deps/dep_graph.json 或里面没有 classes(先 montage-forge deps graph)")
    groups = collections.defaultdict(list); solo = {}; recs = {}
    n_scope = 0
    for k, c in sorted(gcls.items()):
        if c.get("depth") not in DEPTHS: continue
        n_scope += 1
        rs, why = dep_receipts(app, k, vc, vca)
        if why: solo[k] = why; continue
        recs[k] = rs
        groups[canon_key(c)].append(k)
    canon, cmap, splits, notes = {}, {}, [], []

    def add(members, key, eff, merged, solo_why=None):
        members = sorted(members); cid = "CN_" + members[0]
        cs = [gcls[m] for m in members]
        basis = ("写控件 %s | 读取方式 %r | proj_fields %d 项 | 效果字段 %s | %d 份 dep 回执" % (key[0], key[1], len(key[2]), list(eff), sum(len(recs.get(m) or []) for m in members))
                 if solo_why is None else "不合并:%s" % solo_why)
        canon[cid] = {"members": members, "canon_key": {"writer": key[0], "reader_mode": key[1], "proj_fields": list(key[2])}, "effect_fields": list(eff),
                      "basis": basis, "writers": sorted({c.get("writer") for c in cs}), "reader_views": sorted({c.get("reader_view") for c in cs}),
                      "depths": sorted({c.get("depth") for c in cs}), "merged": bool(merged)}
        if solo_why: canon[cid]["solo_why"] = solo_why
        for m in members: cmap[m] = cid
        return cid

    def finish_features():
        for cid, x in canon.items():
            fs = [feats[m] for m in x["members"] if m in feats]
            if fs: x.update(entity=fs[0]["entity"], entity_src=sorted({f["entity_src"] for f in fs}), changes=fs[0]["changes"])
            if fs and not x.get("solo_why"): x["basis"] += " | 实体 %s | 变化 %s" % (fs[0]["entity"], fs[0]["changes"])

    EM = EntityModel(app); feats = {}; unknown = []
    for key, ks in sorted(groups.items()):
        by_eff = collections.defaultdict(list)
        for k in ks: by_eff[effect_of(recs[k])].append(k)
        for eff, mem in sorted(by_eff.items()):
            sub = collections.defaultdict(list); unk = []
            for k in mem:
                ent, src = EM.entity_of(gcls[k].get("writer"), list(eff))
                feats[k] = {"entity": list(ent), "entity_src": src, "changes": ["%s:%s" % x for x in change_kinds(recs[k])]}
                if src != "datamodel": unk.append(k); continue
                sub[(ent, change_kinds(recs[k]))].append(k)
            cids = [(f, m, add(m, key, eff, len(m) > 1)) for f, m in sorted(sub.items(), key=lambda kv: sorted(kv[1]))]
            for k in unk:
                cid = add([k], key, eff, False, "unknown_entity"); cids.append(("unknown", [k], cid))
            if len(mem) > 1 and unk:
                unknown.append({"canon_key": {"writer": key[0], "reader_mode": key[1], "proj_fields": list(key[2])}, "effect_fields": list(eff),
                                "unknown_members": sorted(unk), "others": sorted(set(mem) - set(unk)),
                                "unknown_src": {k: feats[k]["entity_src"] for k in sorted(unk)}})
            if len(sub) > 1:
                splits.append({"by": "feature", "canon_key": {"writer": key[0], "reader_mode": key[1], "proj_fields": list(key[2])}, "effect_fields": list(eff),
                               "groups": [{"entity": list(f[0]), "changes": ["%s:%s" % x for x in f[1]], "members": sorted(m), "canon_id": cid}
                                          for f, m, cid in cids if f != "unknown"]})
        if len(by_eff) > 1:
            splits.append({"by": "effect_fields", "canon_key": {"writer": key[0], "reader_mode": key[1], "proj_fields": list(key[2])},
                           "groups": [{"effect_fields": list(e), "members": sorted(m), "canon_ids": sorted({cmap[x] for x in m})} for e, m in sorted(by_eff.items())]})
    for k, why in sorted(solo.items()):
        c = gcls[k]; add([k], canon_key(c), (), False, why)
    finish_features()
    st = {"n_classes": n_scope, "n_canon": len(canon), "n_merged_canon": sum(1 for x in canon.values() if x["merged"]),
          "n_classes_in_merged": sum(len(x["members"]) for x in canon.values() if x["merged"]),
          "n_solo_ineligible": len(solo), "by_solo_why": dict(collections.Counter(w.split(":")[0] for w in solo.values())),
          "n_splits": len(splits), "n_splits_effect": sum(1 for x in splits if x["by"] == "effect_fields"),
          "n_splits_feature": sum(1 for x in splits if x["by"] == "feature"), "n_unknown_blocked": len(unknown),
          "n_unknown_classes": sum(len(u["unknown_members"]) for u in unknown),
          "entity_src": dict(collections.Counter(f["entity_src"] for f in feats.values())), "n_unknown_by_src": dict(collections.Counter(feats[k]["entity_src"] for u in unknown for k in u["unknown_members"])), "datamodel": EM.has_dm, "n_shape_notes": len(notes),
          "mixed_depth_canon": sorted(cid for cid, x in canon.items() if len(x["depths"]) > 1),
          "multi_reader_page_canon": sorted(cid for cid, x in canon.items() if len({reader_page(r) for r in x["reader_views"]}) > 1)}
    M = {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "app": app, "decision": DECISION,
         "rule": "writer 去页前缀(含 * / @状态)+ 读取方式(reader_view 去页名;view:* 整串)+ proj_fields 集合 + 两边都有 dep 回执;再按回执效果字段拆;再按变化特征(实体类别 + 值类型变化)拆,实体只认 datamodel writers.final,推不出 = unknown 不合",
         "inputs": {"dep_graph": _sha16(os.path.join(dd, "dep_graph.json")), "verdicts": _sha16(os.path.join(dd, "verdicts.json"))},
         "map": dict(sorted(cmap.items())), "canon": dict(sorted(canon.items())), "splits": splits, "unknown_entity": unknown, "shape_notes": notes, "stats": st}
    if write:
        p = out or os.path.join(app, CANON_FILE)
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        tmp = p + ".tmp%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f: json.dump(M, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    return M


_CACHE = {}


def load(app):
    if not app: return None
    p = os.path.join(os.path.abspath(app), CANON_FILE)
    try: mt = os.path.getmtime(p)
    except OSError: return None
    hit = _CACHE.get(p)
    if hit and hit[0] == mt: return hit[1]
    M = _load(p)
    M = M if isinstance(M, dict) and isinstance(M.get("map"), dict) else None
    _CACHE[p] = (mt, M); return M


def stale(app, M=None):
    M = M or load(app)
    if not M: return []
    dd = os.path.join(os.path.abspath(app), "deps"); inp = M.get("inputs") or {}
    return [n for n in ("dep_graph", "verdicts") if inp.get(n) and _sha16(os.path.join(dd, n + ".json")) != inp.get(n)]


def class_of(dep, deps_by_id=None):
    if isinstance(dep, dict): return dep.get("class_id") or dep.get("dep_id")
    x = (deps_by_id or {}).get(dep)
    return (x.get("class_id") or dep) if isinstance(x, dict) else dep


def canon_of(M, dep, deps_by_id=None):
    cid = class_of(dep, deps_by_id)
    return ((M or {}).get("map") or {}).get(cid) or "CN_%s" % cid


def members_of(M, canon_id):
    x = ((M or {}).get("canon") or {}).get(canon_id)
    return list(x.get("members") or []) if x else [canon_id[3:]] if str(canon_id).startswith("CN_") else []


def group(M, dep_ids, deps_by_id=None):
    out = collections.OrderedDict()
    for d in dep_ids: out.setdefault(canon_of(M, d, deps_by_id), []).append(d)
    return out


def cover(M, items, ok_strict, ok_cross, waived=None, canon_waived=None):
    waived = waived or (lambda d: False); canon_waived = canon_waived or (lambda c: False)
    byid = {d: {"class_id": c} for d, c, _ in items}; depth = {d: dp for d, _, dp in items}
    G = group(M, [d for d, _, _ in items], byid)
    out = {"groups": dict(G), "covered": {}, "waived": [], "missing": [], "rep": {}, "rep_ok": {}, "mixed": []}
    for cid, ids in G.items():
        is_mid = {d: depth.get(d) == "mid" for d in ids}
        has_deep = not all(is_mid.values())
        if has_deep and any(is_mid.values()): out["mixed"].append(cid)
        hit = [d for d in ids if d in (ok_cross if has_deep else ok_strict)]
        if hit: out["covered"][cid] = hit; continue
        wv = {d: bool(waived(d)) for d in ids}
        if canon_waived(cid) or all(wv.values()): out["waived"].append(cid); continue
        out["missing"].append(cid)
        order = sorted(ids, key=lambda d: (wv[d], is_mid[d], str(d)))
        out["rep"][cid] = order[0]; out["rep_ok"][cid] = [d for d in order if is_mid[d] == is_mid[order[0]] and not wv[d]]
    return out


# ============================================================================ CLI
def summary(M, top=10):
    st = M["stats"]
    lines = ["canon: %d 个深 / 中依赖等价类 → %d 个 canon 类(合并的 %d 个,涵盖 %d 类;签收不合格不合并 %d 个 %s;效果字段不同拆 %d 处;变化特征不同拆 %d 处;实体 unknown 挡住 %d 组 / %d 类)"
             % (st["n_classes"], st["n_canon"], st["n_merged_canon"], st["n_classes_in_merged"], st["n_solo_ineligible"], st["by_solo_why"],
                st.get("n_splits_effect", 0), st.get("n_splits_feature", 0), st.get("n_unknown_blocked", 0), st.get("n_unknown_classes", 0))]
    big = sorted(M["canon"].items(), key=lambda kv: (-len(kv[1]["members"]), kv[0]))[:top]
    for cid, x in big:
        if len(x["members"]) < 2: break
        lines.append("  %-10s %2d 类  %s  例:%s" % (cid, len(x["members"]), x["basis"], x["writers"][:3]))
    for s_ in M["splits"][:6]:
        lines.append("  拆开(%s):%s %r → %s" % (s_["by"], s_["canon_key"]["writer"], s_["canon_key"]["reader_mode"],
                                            [(g.get("entity"), g.get("changes"), g["members"]) if s_["by"] == "feature" else (g["effect_fields"], g["members"]) for g in s_["groups"]]))
    for u in (M.get("unknown_entity") or [])[:6]:
        lines.append("  实体 unknown 不合:%s %r 成员 %s(其余 %s)" % (u["canon_key"]["writer"], u["canon_key"]["reader_mode"], u["unknown_members"], u["others"]))
    if st.get("mixed_depth_canon"): lines.append("  深 / 中混合的 canon 类 %d 个:%s" % (len(st["mixed_depth_canon"]), st["mixed_depth_canon"][:6]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="依赖规范类 canon → deps/canon_map.json")
    ap.add_argument("--app", default="."); ap.add_argument("--out", default=None, help="写到别处(回归对比用;缺省 <app>/deps/canon_map.json)")
    ap.add_argument("--dry", action="store_true", help="只打印,不写文件"); ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    M = build(a.app, out=a.out, write=not a.dry)
    if not a.quiet: print(summary(M))
    print("canon: %s%s" % ("(dry-run,未写)" if a.dry else "已写 " + (a.out or os.path.join(a.app, CANON_FILE)), ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
