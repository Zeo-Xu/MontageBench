#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, importlib.util, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_contract as oc

SANITY = [
    ("reset+add", [("add_items", {"items": ["A", "B"]})], [("names", "contains", "A"), ("names", "contains", "B")]),
    ("nested", [("add_items", {"items": ["P"]}), ("new_child", {"parent": "P", "text": "C1"})], [("tree/k/0/k/0/n", "eq", "C1")]),
    ("rename", [("add_items", {"items": ["X"]}), ("edit_item", {"find": "X", "text": "Y"})], [("names", "contains", "Y"), ("names", "not_contains", "X")]),
    ("delete", [("add_items", {"items": ["D"]}), ("delete", {"find": "D"})], [("names", "not_contains", "D")]),
    ("complete-flag", [("add_items", {"items": ["T"]}), ("complete", {"find": "T"})], [("completedNames", "contains", "T")]),
    ("search-substr", [("add_items", {"items": ["apple", "pear"]}), ("search", {"q": "app"})], [("searchResults", "contains", "apple"), ("searchResults", "not_contains", "pear")]),
    ("dup-independent", [("add_items", {"items": ["O"]}), ("duplicate", {"find": "O"})], [("childCount", "eq", 2)]),
]

def load_stub(p):
    spec = importlib.util.spec_from_file_location("naive_stub", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m.NaiveStub()

def sanity(stub, suite):
    bad = []
    for name, ops, checks in suite:
        stub.reset()
        for op, a in ops:
            try: stub.do(op, a)
            except Exception as e: bad.append("%s: do(%s) 抛异常 %r" % (name, op, e)); break
        st = stub.snapshot() or {}
        for path, op, val in checks:
            if not oc.rb_value(oc.get_path(st, path), op, val): bad.append("%s: 通用行为 %s %s %r 不成立(取到 %r)" % (name, path, op, val, oc.get_path(st, path)))
    return bad

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/ledger.json")
    ap.add_argument("--stub", default="mech/naive_stub.py"); ap.add_argument("--ops", default="mech/ops.json")
    ap.add_argument("--sanity", default=None, help="可选:app 形态自定义健全性套件 json(默认通用树)")
    ap.add_argument("--min-valid", type=int, default=3); ap.add_argument("--min-exact", type=int, default=0, help="C5:有规则句的页其主干任务精确输出断言下限(0=关)"); ap.add_argument("--tier3-min-valid", type=int, default=1, help="tier=cross_feature 任务的有效 test 下限"); ap.add_argument("--write-back", action="store_true"); ap.add_argument("--twin-min-valid", type=int, default=None, help="孪生(twin_of)有效 test 下限(默认 = --min-valid)"); ap.add_argument("--require-gate", action="store_true", help="每条 test gate 必须非空(前置门;默认关)")
    a = ap.parse_args(); app = os.path.abspath(a.app); oc.use_app(app)
    lp, sp, op_p = (os.path.join(a.app, x) for x in (a.ledger, a.stub, a.ops))
    for p, what in ((sp, "naive_stub"), (op_p, "ops.json")):
        if not os.path.exists(p): print("redteam: FAIL — %s 不存在: %s" % (what, p)); sys.exit(2)
    stub = load_stub(sp)
    suite = SANITY
    if a.sanity: suite = [(x["name"], [tuple(o) for o in x["ops"]], [tuple(c) for c in x["checks"]]) for x in json.load(open(os.path.join(a.app, a.sanity)))]
    else:
        _tc = json.load(open(os.path.join(a.app, "tier_config.json"), encoding="utf-8")) if os.path.exists(os.path.join(a.app, "tier_config.json")) else {}
        rs = _tc.get("redteam_sanity")
        if isinstance(rs, str): rs = json.load(open(os.path.join(a.app, rs), encoding="utf-8"))
        if isinstance(rs, list) and rs: suite = [(x["name"], [tuple(o) for o in x["ops"]], [tuple(c) for c in x["checks"]]) for x in rs]
    bad = sanity(stub, suite)
    if bad: print("redteam: FAIL — naive_stub 未通过健全性自检(表壳必须是正确的通用实现):"); [print("  -", b) for b in bad]; sys.exit(2)
    ops = set(json.load(open(op_p, encoding="utf-8")))
    unimpl = []
    for op in sorted(ops):
        stub.reset(); base = json.dumps(stub.snapshot(), sort_keys=True); r = None
        try: r = stub.do(op, {"items": ["z"], "text": "z", "find": "z", "parent": "z", "q": "z", "target": "z", "value": "z", "field": "z", "title": "z", "name": "z", "view": "z"})
        except NotImplementedError: unimpl.append(op); continue
        except Exception: pass
        if r is not True and json.dumps(stub.snapshot(), sort_keys=True) == base: unimpl.append(op)
    if unimpl: print("redteam: FAIL — stub 对声明 op 无实现: %s" % unimpl); sys.exit(2)

    tasks = json.load(open(lp, encoding="utf-8"))
    rejected = []; tot = {"valid": 0, "void": 0}; unknown = set(); audit_fail = []
    rule_pages = {}; slug_of = {}; exact_fields = set(); exempt = set()
    if a.min_exact:
        import glob
        tcp = os.path.join(app, "tier_config.json"); tc_ = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
        exact_fields = set(tc_.get("exact_output_fields") or ["output", "outputLines", "text", "clipboard"]); exempt = set(tc_.get("exact_exempt_slugs") or [])
        for io in [tc_.get("rule_io") or {}] + list((tc_.get("rule_io_by_shape") or {}).values()) + list((tc_.get("rule_io_by_slug") or {}).values()):
            if isinstance(io, dict) and io.get("out_field"): exact_fields.add(str(io["out_field"]).split("/")[0])
        for f in glob.glob(os.path.join(app, "exploration", "rule_inputs", "*.json")):
            try: r = json.load(open(f, encoding="utf-8")); rule_pages[r["slug"]] = len(r.get("rules") or [])
            except Exception: pass
        rule_pages = {k: v for k, v in rule_pages.items() if v}
        ip = os.path.join(app, "exploration", "dependency_inventory.jsonl")
        if os.path.exists(ip):
            for l in open(ip, encoding="utf-8"):
                if not l.strip(): continue
                e = json.loads(l); d = (e.get("doc") or "").rstrip("/")
                if d: slug_of[e["id"]] = d.split("/")[-1] if d.split("/")[-1] else "home"
    for t in tasks:
        for s in t.get("clean_steps", []):
            if s.get("op") not in ops: unknown.add(s.get("op"))
        af = [] if t.get("nonscoring") else oc.audit_task(t)
        if af: audit_fail += ["%s: %s" % (t.get("id"), f) for f in af]
        res = oc.run_task(stub, t)
        valid = void = 0
        setup = 0
        for tt in t.get("tests") or []:
            if tt.get("rt") == "setup": setup += 1; continue
            r = res.get(tt["id"]) or {}
            tag = "void" if r.get("logic") else "valid"
            if any(x.get("value") == "$GT" for x in tt.get("logic") or []):
                tag = "valid"; tt["rt_pending_gt"] = True
            else: tt.pop("rt_pending_gt", None)
            if tag == "void" and t.get("tier") == "cross_feature" and (str(tt.get("id", "")).split("_", 2)[-1].startswith("neg_") or str(tt.get("id", "")).split("_", 2)[-1].startswith("excl_")):
                xid = tt["id"].replace("_neg_", "_x_", 1).replace("_excl_", "_x_", 1); xr = res.get(xid) or {}
                if xid != tt["id"] and xr and not xr.get("logic"): tag = "valid"; tt["rt_paired"] = xid
                else: tt.pop("rt_paired", None)
            else: tt.pop("rt_paired", None)
            tt["rt"] = tag; void += tag == "void"; valid += tag == "valid"
        tot["valid"] += valid; tot["void"] += void; tot["setup"] = tot.get("setup", 0) + setup
        t["rt_summary"] = {"valid": valid, "void": void} | ({"setup": setup} if setup else {})
        if a.require_gate:
            for tt in t.get("tests") or []:
                if not tt.get("gate"): audit_fail.append("%s: %s: gate 为空(--require-gate:壳子前置层必须非空)" % (t.get("id"), tt.get("id")))
        mv = a.tier3_min_valid if t.get("tier") == "cross_feature" else ((a.twin_min_valid if a.twin_min_valid is not None else a.min_valid) if t.get("twin_of") else a.min_valid)
        if valid < mv and not t.get("nonscoring"): rejected.append("%s: 有效 test %d < %d(void=%d 表壳也过)" % (t.get("id"), valid, mv, void))
        if a.min_exact and not t.get("twin_of") and t.get("tier") != "cross_feature" and not t.get("nonscoring"):
            slug = slug_of.get(t.get("rep_edge") or (t.get("dep_edges") or [None])[0])
            if slug and slug in rule_pages and slug not in exempt:
                ex = sum(1 for tt in t.get("tests") or [] if tt.get("rt") == "valid" and any(x.get("kind") == "value" and x.get("op") in ("eq", "set_eq") and str(x.get("path", "")).split("/")[0] in exact_fields and ((isinstance(x.get("value"), str) and len(x["value"]) >= 4) or (isinstance(x.get("value"), list) and x["value"]) or (isinstance(x.get("value"), (int, float)) and not isinstance(x.get("value"), bool) and tt.get("src") == "rule_input")) for x in tt.get("logic") or []))
                if ex < a.min_exact: rejected.append("%s: 精确输出断言 %d < %d(页 %s 有 %d 条规则句;C5:按规则×等价类补输入 + $GT 回填)" % (t.get("id"), ex, a.min_exact, slug, rule_pages[slug]))
    print("=" * 60); print("  tasks=%d  valid_tests=%d  void_tests=%d  setup_tests=%d" % (len(tasks), tot["valid"], tot["void"], tot.get("setup", 0))); print("=" * 60)
    if a.write_back:
        bad_ids = {f.split(":")[0] for f in audit_fail}
        for t in tasks:
            if t.get("id") in bad_ids: t["audit_fail"] = [f.split(": ", 1)[-1] for f in audit_fail if f.split(":")[0] == t.get("id")][:5]
            else: t.pop("audit_fail", None)
        json.dump(tasks, open(lp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if unknown: print("redteam: FAIL — ledger 使用 ops.json 之外的 op %s" % sorted(x for x in unknown if x)); sys.exit(2)
    if audit_fail: print("redteam: FAIL — 结构审计/配额(闸2/闸3) %d 项:" % len(audit_fail)); [print("  -", f) for f in audit_fail[:60]]; sys.exit(2)
    if rejected: print("redteam: FAIL — %d 任务拒收" % len(rejected)); [print("  -", r) for r in rejected]; sys.exit(2)
    print("redteam: PASS")

if __name__ == "__main__": main()
