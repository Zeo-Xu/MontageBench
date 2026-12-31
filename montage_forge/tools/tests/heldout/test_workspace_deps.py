#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, subprocess, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import heldout_common as HC, gen_heldout as GH
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
def jw(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(v, open(p, "w", encoding="utf-8"), ensure_ascii=False)

ck("life_short_str", HC.norm_lifecycle_ops({"reload": "reload"}), {"reload": {"op": "reload"}})
ck("life_list", HC.norm_lifecycle_ops(["reload", "undo"]), {"reload": {"op": "reload"}, "undo": {"op": "undo"}})
ck("life_str", HC.norm_lifecycle_ops("reload"), {"reload": {"op": "reload"}})
ck("life_full_kept", GH.lifecycle_of({"op": "key", "args": {"key": "ctrl+z"}}, {"undo": [{"op": "key", "args": {"key": "ctrl+z"}}, {"op": "undo"}]}), "undo")
ck("life_of_short", GH.lifecycle_of({"op": "reload", "args": {}}, {"reload": "reload"}), "reload")
ck("life_set_short", "reload" in HC.life_set({"lifecycle_ops": {"reload": "reload"}}), True)
ck("norm_tc", HC.norm_tc({"lifecycle_ops": {"reload": "reload"}})["lifecycle_ops"], {"reload": {"op": "reload"}})

ak = lambda op, k, v, tc=None, f=None: HC.arg_kind(op, k, v, tc, f, {"text", "q"}, {"find"})
ck("kind_title", ak("add_card", "title", "Venue walkthrough"), "name")
ck("kind_list", ak("move_current_card", "list", "Doing"), "name")
ck("kind_to_list", ak("drag_card", "to_list", "Doing"), "name")
ck("kind_date_val", ak("set_dates", "when", "2026-01-15"), "name")
ck("kind_color_enum", ak("create_label", "color", "red"), "enum")
ck("kind_bool_enum", ak("set_label", "present", False), "enum")
ck("kind_ident_enum", ak("click_ctrl", "label", "button|Save"), "enum")
ck("kind_free_kept", ak("type_ctrl", "text", "hello"), "free")
ck("kind_obj_kept", ak("x", "find", "abc"), "object")
ck("kind_tc_free_args", ak("pick", "mode", "fast", {"heldout_free_args": {"pick": ["mode"]}}), "name")
ck("kind_fields_data_args", ak("pick", "mode", "fast", None, {"data_args": {"pick": ["mode"]}}), "name")
ck("kind_default_off", ak("add_card", "title", "x", {"heldout_free_default": False}), "enum")
cat_ = {"pages": {"main": {"ops": {"add_card": {"args": {"title": {"kind": "name"}, "pos": {"kind": "enum"}}}, "t": {"args": {"text": {"kind": "free"}}}}}}}
ck("free_args_of_catalog", {k: sorted(v) for k, v in HC.free_args_of_catalog(cat_).items()}, {"add_card": ["title"], "t": ["text"]})

def mk_app():
    app = tempfile.mkdtemp(prefix="mfdeps_")
    def tgt(cid, depth, dist, cat, dims, writer="*::clear_dates"):
        return {"type": "dep", "target": {"class_id": cid, "writer": writer, "reader_view": "main", "reader": None, "proj_fields": ["cards", "detailDates"],
                "distance": dist, "depth": depth, "category": cat, "pattern": "DP-23", "dims": dims, "rep_edge": "K" + cid, "members": ["K" + cid],
                "receipt": "deps/sign_log/K%s.json" % cid, "setup": [{"op": "open_card", "args": {"title": "Budget"}}]}}
    jw(os.path.join(app, "deps", "gaps_D.json"), {"gaps": {
        "dep:EC1": tgt("EC1", "mid", "same_page", 12, ["①", "③"]),
        "dep:EC2": tgt("EC2", "deep", "reload", 15, ["⑥"], writer="main::set_dates"),
        "dep:EC3": tgt("EC3", "deep", "reload", 10, ["⑦"]),
        "dep:EC4": tgt("EC4", "deep", "reload", 12, []),
        "dep:EC5": tgt("EC5", "shallow", "same_page", 12, []),
        "cell:x": {"type": "cell", "target": {}}}})
    jw(os.path.join(app, "deps", "dep_graph.json"), {"edges": {"KEC2": {"sources": ["footprint"], "pattern": "DP-23"}}})
    for cid, w in (("EC1", {"op": "clear_dates", "args": {}}), ("EC2", {"op": "set_dates", "args": {"due": "2026-01-15"}}), ("EC3", {"op": "clear_dates", "args": {}})):
        jw(os.path.join(app, "deps", "sign_log", "K%s.json" % cid), {"write": [w], "read": [], "reader_op": None, "diff": ["_meta", "detailDates", "cards"]})
    jw(os.path.join(app, "logs", "showcase", "demo_manifest.json"), {"all_closed": True, "demonstrated_dep_classes": ["EC1", "EC2", "EC3", "EC5"],
                                                               "dep_classes": {"EC2": {"status": "closed", "tasks": ["S0007"]}}})
    return app
app = mk_app()
pages = {"main": {"ops": {"clear_dates": {}, "set_dates": {}, "open_card": {}}}}
deps, info = HC.workspace_deps(app, {"lifecycle_ops": {"reload": "reload"}}, pages)
by = {d["dep_id"]: d for d in deps}
ck("ws_ids", sorted(by), ["EC1", "EC2", "EC3"])
ck("ws_skipped", sorted(info["skipped"]), ["EC4", "EC5"])
ck("ws_source", (info["source"], info["manifest_all_closed"]), ("workspace", True))
ck("ws_writer_star", (by["EC1"]["writer_page"], by["EC1"]["reader_page"], by["EC1"]["writer_op"]), ("main", "main", "clear_dates"))
ck("ws_mid", (by["EC1"]["depth"], by["EC1"]["synthetic"], by["EC1"]["reader_op"], by["EC1"]["heldout_types"]), ("mid", False, None, ["T", "multi_entity"]))
ck("ws_deep_reload", (by["EC2"]["depth"], by["EC2"]["synthetic"], by["EC2"]["reader_op"], by["EC2"]["write_args"]), ("deep", "reload", "reload", {"due": "2026-01-15"}))
ck("ws_types_E_state", by["EC2"]["heldout_types"], ["T", "E", "state_machine"])
ck("ws_types_F", by["EC3"]["heldout_types"], ["T", "E", "F", "cross_view"])
ck("ws_field", by["EC2"]["field"], "detailDates")
ck("ws_meta", (by["EC2"]["category"], by["EC2"]["dims"], by["EC2"]["demo_tasks"], by["EC2"]["edge_sources"]), (15, ["⑥"], ["S0007"], ["footprint"]))
deps2, _ = HC.workspace_deps(app, {"heldout_dep_depths": ["deep"]}, pages)
ck("ws_depths_cfg", sorted(d["dep_id"] for d in deps2), ["EC2", "EC3"])
deps3, info3 = HC.workspace_deps(app, {}, {"other": {"ops": {"x": {}}}})
ck("ws_writer_op_missing", (deps3, sorted(info3["skipped"])), ([], ["EC1", "EC2", "EC3", "EC4", "EC5"]))
ck("ws_none_without_gapsD", HC.workspace_deps(tempfile.mkdtemp(), {}, pages)[0], None)
shutil.rmtree(app)

# ⑤ validate_tstate
dmid = {"dep_id": "EC1", "writer_page": "main", "reader_page": "main", "writer_op": "clear_dates", "reader_op": None, "depth": "mid"}
sc = {"steps": [{"page": "main", "op": "open_card", "args": {}}, {"page": "main", "op": "clear_dates", "args": {}}, {"page": "main", "op": "add_comment", "args": {}, "check": True}]}
ck("vt_mid_ok", GH.validate_tstate(sc, dmid, {}), None)
ddeep = dict(dmid, depth="deep", reader_op="reload", dep_id="EC2")
ck("vt_deep_needs_reload", GH.validate_tstate(sc, ddeep, {"lifecycle_ops": {"reload": "reload"}}), "dep_not_exercised:EC2")
sc2 = {"steps": sc["steps"][:2] + [{"page": "main", "op": "reload", "args": {}, "check": True}]}
ck("vt_deep_reload_ok", GH.validate_tstate(sc2, ddeep, {"lifecycle_ops": {"reload": "reload"}}), None)
ck("vt_no_write", GH.validate_tstate({"steps": [sc["steps"][2]]}, dmid, {}), "dep_not_exercised:EC1")

def mini_ws(ws_mode):
    app = mk_app() if ws_mode else tempfile.mkdtemp(prefix="mfdeps_denom_")
    steps = [{"op": "open_card", "args": {"title": "Budget"}}, {"op": "set_dates", "args": {"due": "2026-01-15"}}, {"op": "clear_dates", "args": {}}]
    jw(os.path.join(app, "tier_config.json"), {"lifecycle_ops": {"reload": "reload"}})
    jw(os.path.join(app, "tasks", "ledger.json"), [{"id": "S0001", "status": "shown", "steps": steps, "step_pages": ["main"] * 3, "pages": ["main"]}])
    if not ws_mode:
        jw(os.path.join(app, "exploration", "dep_denominator.json"), {"signed": [{"dep_id": "D1", "writer_page": "main", "reader_page": "main", "writer_op": "set_dates",
            "reader_op": "reload", "synthetic": "reload", "field": "detailDates", "depth": "deep", "write_steps": [{"op": "set_dates", "args": {"due": "2026-01-15"}}]}]})
    return app
for ws_mode in (True, False):
    app = mini_ws(ws_mode)
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "heldout", "gen_heldout.py"), "catalog", "--app", app], capture_output=True, text=True, timeout=300)
    cp = os.path.join(app, "exploration", "heldout", "catalog.json")
    if not os.path.exists(cp):
        R.append(("catalog_run_%s" % ws_mode, None, (r.stdout + r.stderr)[-600:], "catalog.json")); shutil.rmtree(app); continue
    c = json.load(open(cp, encoding="utf-8"))
    src = (c.get("deps_source") or {}).get("source")
    if ws_mode:
        ck("cat_ws_source", src, "workspace")
        ck("cat_ws_deps_or_skipped", bool(c["deps"]) or len((c.get("deps_source") or {}).get("skipped") or {}) == 5, True)
    else:
        ck("cat_legacy_source", src in ("dep_denominator", "none"), True)
    shutil.rmtree(app)

import inspect, heldout_gate as HG
src = inspect.getsource(HG.heldout_gate)
ck("gate_mid_rule", 'ctx.dep_depth.get(d) == "mid" and an_of[t["id"]].get("has_subst")' in src, True)
ck("task_mid_only_rule", "mid_only" in inspect.getsource(HG.task_issues), True)

if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
    src_app = sys.argv[1]; tmp = tempfile.mkdtemp(prefix="mfdeps_sample_")
    shutil.copytree(src_app, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.mp4", "*.png", "*.jpg", "*.webm", "guest", "legacy", "demos"))
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "heldout", "gen_heldout.py"), "catalog", "--app", tmp], capture_output=True, text=True, timeout=900)
    c = json.load(open(os.path.join(tmp, "exploration", "heldout", "catalog.json"), encoding="utf-8"))
    nd = sum(1 for d in c["deps"] if d.get("depth") == "deep")
    print("sample catalog: deps=%d deep=%d mid=%d source=%s" % (len(c["deps"]), nd, len(c["deps"]) - nd, (c.get("deps_source") or {}).get("source")))
    ck("sample_deep_deps", nd > 0, True)
    tc = json.load(open(os.path.join(tmp, "tier_config.json"), encoding="utf-8"))
    raw = json.load(open(os.path.join(tmp, "tasks", "ledger.json"), encoding="utf-8")); L = raw.get("tasks") if isinstance(raw, dict) else raw
    _, G = HG.heldout_gate(tmp, L, tc, write_ledger=False)
    print("sample gate deps:", {k: (v if k != "missing" else len(v)) for k, v in G["deps"].items()}, "units:", G["tested"]["units"])
    ck("sample_gate_deps_total", G["deps"]["total"] > 0, True)
    shutil.rmtree(tmp)

bad = [r for r in R if not r[1]]
for n, ok, got, want in R: print(("ok  " if ok else "FAIL") + " %s%s" % (n, "" if ok else ": got %r want %r" % (got, want)))
print("test_workspace_deps: %d/%d ok" % (len(R) - len(bad), len(R)))
sys.exit(1 if bad else 0)
