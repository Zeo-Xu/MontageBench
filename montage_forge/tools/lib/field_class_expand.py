#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""field_class_expand.py — 把 tier_config.field_class 里的通配键(如 "in__*": "logic")按该 app 实际出现的字段展开成精确键(见 standards/TIER_CONFIG.md)。

为什么:held-out 判卷代码 rules.field_class 只认精确键;当 field_class 使用了 in__* / out__* / res__* 通配时,
 展开为精确键可避免判卷自检误报 unclassified。
字段来源(根字段,去掉 "_" 开头的元数据键):
 ① tasks/ledger.json 全部题的断言路径根(gate + logic);② oracle_generation / oracle_generation_probe 各趟 states 的顶层键;
 ③ exploration/probe_log 回执 s1 / s2 的顶层键;④ deps/read_views.json 的 proj_fields;⑤ fields.json 的 fields 键(有的话)。
展开规则:已有精确键不动;没有精确键的字段按通配匹配(fnmatch,大小写敏感),多个通配都匹配 → 取最长(最具体)的模式;
 展开出的值只能是 logic / presentation / aux(与原通配相同)。通配键本身保留(scope_filter / judge_mask 也认通配,新出现的字段仍能匹配)。
用法:
 field_class_expand.py --app <app> 只算,打印汇总,写派生文件 <app>/logs/field_class_expanded.json(不改 tier_config)
 field_class_expand.py --app <app> --write 写回 tier_config.json(先备份 tier_config.json.bak_fcexpand_<ts>);rules 直接读到
退出码:0
"""
import argparse, collections, fnmatch, glob, json, os, shutil, sys, time

VERSION = "field_class_expand/1.0 "


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _roots_of_state(s, out):
    if isinstance(s, dict):
        for k in s:
            if isinstance(k, str) and k and not k.startswith("_"): out[k] += 1


def observed_fields(app, max_files=None):
    """→ Counter{根字段: 出现次数}"""
    c = collections.Counter()
    raw = _load(os.path.join(app, "tasks", "ledger.json"), []) or []
    L = raw["tasks"] if isinstance(raw, dict) else raw
    for t in L if isinstance(L, list) else []:
        for tt in (t or {}).get("tests") or []:
            for a in (tt.get("gate") or []) + (tt.get("logic") or []):
                r = str(a.get("path") or "").split("/")[0]
                if r and not r.startswith("_"): c[r] += 1
    for d in ("oracle_generation", "oracle_generation_probe"):
        fs = sorted(glob.glob(os.path.join(app, d, "*.json")))
        for p in fs[:max_files] if max_files else fs:
            o = _load(p, {}) or {}
            for r in o.get("runs") or []:
                for s in (r or {}).get("states") or []: _roots_of_state(s, c)
    for p in glob.glob(os.path.join(app, "exploration", "probe_log", "*.json")):
        o = _load(p, {}) or {}
        for k in ("s1", "s2"): _roots_of_state(o.get(k), c)
    for v in ((_load(os.path.join(app, "deps", "read_views.json"), {}) or {}).get("views") or {}).values():
        for f in v.get("proj_fields") or []: c[str(f).split("/")[0]] += 1
    fj = (_load(os.path.join(app, "fields.json"), {}) or {}).get("fields")
    if isinstance(fj, dict):
        for k in fj: c[str(k).split("/")[0]] += 1
    return c


def expand(fc, fields):
    """→ (新增精确键 {字段: 类}, 没匹配到任何键的字段 [..], 通配命中 {模式: n})"""
    exact = {k: v for k, v in (fc or {}).items() if not any(ch in k for ch in "*?[")}
    pats = sorted(((k, v) for k, v in (fc or {}).items() if any(ch in k for ch in "*?[")), key=lambda kv: -len(kv[0].replace("*", "")))
    add, miss, hit = {}, [], collections.Counter()
    for f in sorted(fields):
        if f in exact: continue
        m = next(((k, v) for k, v in pats if fnmatch.fnmatchcase(f, k)), None)
        if m: add[f] = m[1]; hit[m[0]] += 1
        else: miss.append(f)
    return add, miss, dict(hit)


def main(argv=None):
    ap = argparse.ArgumentParser(description="field_class 通配 → 精确键")
    ap.add_argument("--app", default="."); ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv); app = os.path.abspath(a.app)
    tcp = os.path.join(app, "tier_config.json"); tc = _load(tcp, {}) or {}
    fc = tc.get("field_class") or {}
    obs = observed_fields(app)
    add, miss, hit = expand(fc, obs)
    rep = {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "app": app, "wildcards": {k: v for k, v in fc.items() if any(ch in k for ch in "*?[")},
           "observed_fields": len(obs), "added": add, "n_added": len(add), "wildcard_hits": hit, "unmatched": miss, "n_unmatched": len(miss)}
    print("field_class_expand: 观察到字段 %d,通配展开新增精确键 %d(%s),仍未分类 %d%s" % (len(obs), len(add), hit, len(miss), (":%s" % miss[:12]) if miss else ""))
    if a.write:
        if add:
            bak = tcp + ".bak_fcexpand_" + time.strftime("%Y%m%d%H%M%S"); shutil.copy(tcp, bak)
            nfc = dict(fc); nfc.update(add); tc["field_class"] = nfc
            with open(tcp, "w", encoding="utf-8") as f: json.dump(tc, f, ensure_ascii=False, indent=1)
            print("  写回 %s(备份 %s)" % (tcp, os.path.basename(bak)))
        else:
            print("  无需写回")
    else:
        os.makedirs(os.path.join(app, "logs"), exist_ok=True)
        with open(os.path.join(app, "logs", "field_class_expanded.json"), "w", encoding="utf-8") as f: json.dump(rep, f, ensure_ascii=False, indent=1)
        print("  派生文件 logs/field_class_expanded.json(--write 才写回 tier_config.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
