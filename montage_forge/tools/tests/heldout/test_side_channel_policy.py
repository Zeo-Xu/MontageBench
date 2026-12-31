#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile
import test_env  # noqa
import rules as RL, oracle_selftest as OS, heldout_common as HC, heldout_gate as HG
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

# ---------------------------------------------------------------- side channels
tc = {}
st = {"page": "p", "clipboard": "abc", "clipboardText": "abc", "result": "x", "downloadLast": {"name": "a.txt"}, "_nv": ["clipboard", "result", "downloadLast"]}
ck("side_channel: clipboard → C、download* → D、result → None", [OS.side_channel(tc, f) for f in ("clipboard", "clipboardText/0", "downloadLast", "result")], ["C", "C", "D", None])
ck("side_channel: field_decl.channel 优先", (OS.side_channel({"field_decl": {"copied": {"channel": "C"}}}, "copied"), OS.side_channel({"field_decl": {"clipboard": {"channel": "V"}}}, "clipboard")), ("C", None))
ck("side_channel: heldout_side_effect_fields 登记", OS.side_channel({"heldout_side_effect_fields": ["copiedValue"]}, "copiedValue"), "C")
ck("assertable: 剪贴板字段打了 _nv 也收", RL.assertable(tc, "clipboard", "p", st), (True, None))
ck("assertable: 下载字段打了 _nv 也收", RL.assertable(tc, "downloadLast/name", "p", st), (True, None))
ck("assertable: 屏上字段照旧按 _nv 拒收", RL.assertable(tc, "result", "p", st), (False, "nv"))
ck("assertable: nonvisible_fields 登记照旧拒收(C 通道也不例外)", RL.assertable({"nonvisible_fields": ["clipboard"]}, "clipboard", "p", st), (False, "nonvisible"))
H = [{"id": "H1", "clean_steps": [{"op": "copy", "args": {}}], "tests": [{"id": "t1", "rt": "valid", "logic": [
    {"path": "clipboard", "op": "eq", "value": "abc", "at": 1}, {"path": "result", "op": "eq", "value": "x", "at": 1}]}]}]
runs = {"H1": [[{"page": "p"}, st]]}
g = OS.gt_visibility(H, [], lambda tid: runs.get(tid), tc)
ck("preflight ⑨:只报屏上字段的 nv_step", sorted((i["path"], i["kind"]) for i in g["items"]), [("result", "nv_step")])

# ---------------------------------------------------------------- deferred exclusions
app = tempfile.mkdtemp(prefix="mf_def_")
try:
    os.makedirs(os.path.join(app, "tasks")); os.makedirs(os.path.join(app, "oracle_generation_probe"))
    L = [{"id": "T001", "clean_steps": [{"op": "set_field", "args": {"field": "a", "value": "1"}}, {"op": "calc", "args": {}}]},
         {"id": "T002", "clean_steps": [{"op": "set_field", "args": {"field": "a", "value": "2"}}, {"op": "fancy", "args": {"id": "x"}}]},
         {"id": "T003", "clean_steps": [{"op": "calc", "args": {}}], "twin_of": "T001"},
         {"id": "H001", "src": "heldout", "clean_steps": [{"op": "fancy", "args": {"id": "x"}}]}]
    for t in L:
        S = [{"page": "main"}] + [{"page": "main", "v": i} for i in range(len(t["clean_steps"]))]
        json.dump({"runs": [{"states": S}]}, open(os.path.join(app, "oracle_generation_probe", t["id"] + ".json"), "w"))
    open(os.path.join(app, "tasks", "DEFERRED.txt"), "w").write("# 搁置\nT002  # 录像修不动\n")
    ck("deferred deferred_ids", HC.deferred_ids(app), {"T002"})
    only = HC.deferred_only_cells(app, L, {})
    ck("deferred 只出现在 DEFERRED 展示题里的格", only, {("main", "fancy:x")})
    ck("deferred 与已冻结题共有的格照常计入", ("main", "set_field:a") in only, False)
    HC.write_deferred_catalog(app, only, {"T002"})
    md = open(os.path.join(app, "logs", "heldout", "DEFERRED_CATALOG.md"), encoding="utf-8").read()
    ck("deferred DEFERRED_CATALOG.md 写出移出清单", ("main::fancy:x" in md, "T002" in md), (True, True))
    ck("deferred 没有 DEFERRED.txt → 空", HC.deferred_only_cells(tempfile.gettempdir(), L, {}, ids=set()), set())
    cat = {"page_field": "page", "pages": {"main": {"controls": ["set_field:a", "calc", "fancy:x"], "ops": {}, "main_tasks": ["T001"]}}, "lifecycle": [], "deps": []}
    tc3 = {"heldout_enabled": True, "heldout_llm_review_required": False, "heldout_stub_calib": False}
    _, G = HG.heldout_gate(app, L, tc3, write_ledger=False, cat=cat, waiver={})
    ck("门: 用到缺口不含 DEFERRED 独有格，单列 deferred_only", (G["used"]["cells_missing"], G["used"]["deferred_only"]), (["main::calc", "main::set_field:a"], ["main::fancy:x"]))
    _, G2 = HG.heldout_gate(app, L, dict(tc3, heldout_deferred_exclude=False), write_ledger=False, cat=cat, waiver={})
    ck("门: heldout_deferred_exclude=false 关掉 → 照旧计入", (G2["used"]["cells_missing"], G2["used"]["deferred_only"]), (["main::calc", "main::fancy:x", "main::set_field:a"], []))
finally:
    shutil.rmtree(app, ignore_errors=True)

bad = sum(1 for x in R if not x[1])
for n, ok, g_, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g_, w)))
print("test_side_channel_policy: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
