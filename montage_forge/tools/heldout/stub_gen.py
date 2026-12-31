#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, glob, json, os, re, sys, time

SKILL = os.path.dirname(_mf_T)
TEMPLATE = os.path.join(SKILL, "templates", "heldout", "naive_stub_template.py")
OG_DIRS = ("oracle_generation", "oracle_generation_probe")
NAV_RE = re.compile(r"^(open|goto|go_|to_|nav|back|reload|refresh|escape|close|home|switch_page|view$)", re.I)
PAGE_FIELDS = ("page", "view", "route", "curPage", "current_page")
SETUP_FAIL_RE = re.compile(r"redteam: FAIL — (naive_stub 不存在|ops\.json 不存在|naive_stub 未通过健全性自检|stub 对声明 op 无实现)")


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def J(v): return json.dumps(v, sort_keys=True, ensure_ascii=False)


def load_ops(app, ops_rel="mech/ops.json"):
    o = jload(os.path.join(app, ops_rel))
    if isinstance(o, dict): return sorted(o)
    if isinstance(o, list): return sorted(str(x) for x in o)
    return None


def empty_of(v):
    if isinstance(v, list): return []
    if isinstance(v, dict): return {}
    return None


def og_starts(app, limit=400):
    out = []
    for d in OG_DIRS:
        for f in sorted(glob.glob(os.path.join(app, d, "*.json")))[:limit]:
            o = jload(f, {}) or {}
            for r in o.get("runs") or []:
                ss = r.get("states") or []
                if ss and isinstance(ss[0], dict): out.append(ss[0])
        if out: break
    return out


def infer_roots(app):
    starts = og_starts(app)
    if starts:
        vals = collections.defaultdict(collections.Counter)
        for s in starts:
            for k, v in s.items():
                if not str(k).startswith("_"): vals[k][J(v)] += 1
        roots = {k: json.loads(c.most_common(1)[0][0]) for k, c in sorted(vals.items())}
        return roots, "og 起点快照 %d 个" % len(starts)
    f = jload(os.path.join(app, "fields.json"), {}) or {}
    names = sorted((f.get("fields") or {}).keys()) if isinstance(f.get("fields"), dict) else []
    return {k: None for k in names if not k.startswith("_")}, "fields.json 字段名(没有 og,起点值给空)"


def nav_ops(ops, tc):
    nav = tc.get("nav_ops")
    nav = set(nav if isinstance(nav, list) else [nav] if nav else [])
    return sorted(o for o in ops if o in nav or NAV_RE.match(o))


def sanity_suite(roots):
    checks = [[k, "eq", v] for k, v in roots.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool) and v != ""][:3]
    return [{"name": "reset-seed", "ops": [], "checks": checks}]


def render(app, ops, roots, nav, page_field, seed_src):
    t = open(TEMPLATE, encoding="utf-8").read()
    rep = {"__APP__": os.path.basename(os.path.abspath(app)), "__TS__": time.strftime("%F %T"), "__SEED_SRC__": seed_src,
           "__ROOTS__": "json.loads(%r)" % json.dumps(roots, ensure_ascii=False, sort_keys=True),
           "__OPS__": "set(%r)" % sorted(ops), "__NAV__": "set(%r)" % sorted(nav), "__PAGE_FIELD__": repr(page_field)}
    for k, v in rep.items(): t = t.replace(k, v)
    return t


def cmd_gen(a):
    app = os.path.abspath(a.app); tc = jload(os.path.join(app, "tier_config.json"), {}) or {}
    out = os.path.join(app, a.out); so = os.path.join(app, a.sanity_out)
    if os.path.exists(out) and not a.force: print("stub-gen: %s 已存在(--force 才覆盖;手改过的表壳别覆盖)" % out); return 2
    ops = load_ops(app, a.ops)
    if ops is None: print("stub-gen: 没有 %s(先按驱动的 op 表写 ops.json)" % a.ops); return 2
    roots, src = infer_roots(app)
    if not roots: print("stub-gen: 找不到快照字段(没有 og,也没有 fields.json fields)"); return 2
    page_field = next((k for k in PAGE_FIELDS if k in roots), None)
    nav = nav_ops(ops, tc)
    code = render(app, ops, roots, nav, page_field, src)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write(code)
    if not os.path.exists(so) or a.force: json.dump(sanity_suite(roots), open(so, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("stub-gen: 写出 %s(op %d、导航 %d、快照根 %d,起点 = %s)与 %s" % (out, len(ops), len(nav), len(roots), src, so))
    rs = tc.get("redteam_sanity")
    if not rs: print("  tier_config.json 加:\"redteam_sanity\": \"%s\"(没有它 redteam 用通用树套件,非树形 app 必挂)" % a.sanity_out)
    print("  下一步:按 app 形态补 do() 里的直接动作 → `montage-forge heldout stub-gen check --app .` → 再开签收")
    return check(app, a.out, a.ops, quiet=False, sanity_rel=None if rs else a.sanity_out)


def check(app, stub_rel="mech/naive_stub.py", ops_rel="mech/ops.json", quiet=True, sanity_rel=None):
    import redteam as RT
    app = os.path.abspath(app); bad = []
    sp, op_p = os.path.join(app, stub_rel), os.path.join(app, ops_rel)
    for p, what in ((sp, "红队表壳 %s" % stub_rel), (op_p, ops_rel)):
        if not os.path.exists(p): bad.append("%s 不存在(`montage-forge heldout stub-gen gen --app .` 生成)" % what)
    if not bad:
        try:
            stub = RT.load_stub(sp)
        except Exception as e:
            bad.append("表壳加载失败:%r" % e); stub = None
        if stub is not None:
            import oracle_contract as oc
            oc.use_app(app)
            tc = jload(os.path.join(app, "tier_config.json"), {}) or {}
            suite = RT.SANITY; rs = sanity_rel or tc.get("redteam_sanity")
            if isinstance(rs, str): rs = jload(os.path.join(app, rs))
            if isinstance(rs, list) and rs: suite = [(x["name"], [tuple(o) for o in x["ops"]], [tuple(c) for c in x["checks"]]) for x in rs]
            bad += ["健全性:" + b for b in RT.sanity(stub, suite)]
            ops = load_ops(app, ops_rel) or []; unimpl = []
            for op in ops:
                stub.reset(); base = json.dumps(stub.snapshot(), sort_keys=True, default=str); r = None
                try: r = stub.do(op, {"items": ["z"], "text": "z", "find": "z", "parent": "z", "q": "z", "target": "z", "value": "z", "field": "z", "title": "z", "name": "z", "view": "z"})
                except NotImplementedError: unimpl.append(op); continue
                except Exception: pass
                if r is not True and json.dumps(stub.snapshot(), sort_keys=True, default=str) == base: unimpl.append(op)
            if unimpl: bad.append("表壳对声明 op 无实现:%s" % unimpl)
    if bad or not quiet:
        print("stub-gen check: %s" % ("FAIL" if bad else "PASS")); [print("  -", b) for b in bad]
    return 2 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("gen"); g.add_argument("--app", default="."); g.add_argument("--out", default="mech/naive_stub.py")
    g.add_argument("--sanity-out", default="mech/redteam_sanity.json"); g.add_argument("--ops", default="mech/ops.json"); g.add_argument("--force", action="store_true")
    c = sp.add_parser("check"); c.add_argument("--app", default="."); c.add_argument("--stub", default="mech/naive_stub.py"); c.add_argument("--ops", default="mech/ops.json")
    a = ap.parse_args(argv)
    if a.cmd == "gen": return cmd_gen(a)
    return check(a.app, a.stub, a.ops, quiet=False)


if __name__ == "__main__":
    sys.exit(main())
