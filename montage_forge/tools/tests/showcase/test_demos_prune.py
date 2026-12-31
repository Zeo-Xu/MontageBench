#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, sys, tempfile, time
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "heldout", "gates", "showcase"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import demos as DM
import sc_prune as SP
import heldout_common as HC
R = []; TMP = []
def ck(n, got, want): R.append((n, got == want, got, want))
def tmpd(p):
    d = tempfile.mkdtemp(prefix=p); TMP.append(d); return d
def wr(p, b=b"moov-fake"):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(b); return p
def jw(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False)

# ==== spec ================================================================================
app = tmpd("demos_")
ck("① final 路径", os.path.relpath(DM.final_path(app, "S0001"), app), "demos/final/S0001.mp4")
ap0 = DM.attempt_path(app, "S0001", 2, "20260101_120000")
ck("① attempts 路径带题号子目录 + 时刻 + 次数", os.path.relpath(ap0, app), "demos/attempts/S0001/S0001_20260101_120000_a2.mp4")
ck("① rejected 平铺", os.path.relpath(DM.rejected_path(app, "S0001", 1, "x"), app), "demos/rejected/S0001_x_a1.mp4")
ck("① pruned", os.path.relpath(DM.pruned_path(app, "S0001"), app), "demos/pruned/S0001.mp4")
ck("② 什么都没有 → None / layout empty", (DM.find(app, "S0001"), DM.layout(app)), (None, "empty"))
wr(ap0)
ck("② 只有 attempts → find 不认", DM.find(app, "S0001"), None)
wr(os.path.join(app, "demos", "_rejected", "S0001.mp4")); wr(DM.rejected_path(app, "S0001", 0, "y"))
ck("② 旧 _rejected / 新 rejected 都不认", DM.find(app, "S0001"), None)
leg = wr(DM.legacy_path(app, "S0002"))
ck("② 老布局根目录照认 / layout legacy", (DM.find(app, "S0002"), DM.layout(app)), (leg, "legacy"))
old = time.time() - 3600; os.utime(ap0, (old, old))
fp = DM.promote(app, "S0001", ap0)
ck("③ promote → final", fp, DM.final_path(app, "S0001"))
ck("③ 硬链接(同一文件)且过程录像保留", (DM.same_file(fp, ap0), os.path.isfile(ap0)), (True, True))
ck("③ mtime 保留(record_verify 核 og 不早于 mp4)", int(os.path.getmtime(fp)), int(old))
ck("③ 同一文件再 promote 不动", DM.promote(app, "S0001", fp), fp)
ck("③ src 不存在 → None", DM.promote(app, "S0009", os.path.join(app, "nope.mp4")), None)
ck("② final 优先于根目录", (wr(DM.legacy_path(app, "S0001")) and DM.find(app, "S0001")), fp)
ck("⑥ layout split", DM.layout(app), "split")
# ④ promote_from_og
ap3 = wr(DM.attempt_path(app, "S0003", 0, "z"), b"v3")
jw(os.path.join(app, "oracle_generation", "S0003.json"), {"id": "S0003", "video": DM.rel(app, ap3)})
ck("④ og.video 在 attempts → 提升到 final", DM.promote_from_og(app, "S0003"), DM.final_path(app, "S0003"))
ck("④ og.video 已是老布局根目录 → 不动", DM.promote_from_og(app, "S0002", {"video": "demos/S0002.mp4"}), leg)
ck("④ og 没有 video → 按 find", DM.promote_from_og(app, "S0002", {}), leg)
ck("④ is_attempt", (DM.is_attempt(app, ap3), DM.is_attempt(app, fp)), (True, False))
# ⑤ reject
ap4 = wr(DM.attempt_path(app, "S0004", 1, "w"))
rj = DM.reject(app, ap4, "S0004", 1)
ck("⑤ reject 移进 rejected/,attempts 里不留", (os.path.dirname(rj) == os.path.join(app, "demos", "rejected"), os.path.exists(ap4)), (True, False))
ck("⑤ reject 不存在的 → None", DM.reject(app, ap4, "S0004"), None)
# ⑥ final_ids / summary
ck("⑥ final_ids = final ∪ 根目录老布局", sorted(DM.final_ids(app)), ["S0001", "S0002", "S0003"])
sm = DM.summary(app)
ck("⑥ summary 段数", (sm["final"], sm["root_legacy"], sm["rejected"], sm["attempts"]), (2, 2, 2, 2))
# ⑦ export_flat
out = tmpd("export_")
done, miss = DM.export_flat(app, os.path.join(out, "demos"), ["S0001", "S0002", "S0004"])
ck("⑦ export 只拷 final / 老布局,平铺", (sorted(done), miss, sorted(os.listdir(os.path.join(out, "demos")))), (["S0001", "S0002"], ["S0004"], ["S0001.mp4", "S0002.mp4"]))
ck("⑦ export 不带子目录", any(os.path.isdir(os.path.join(out, "demos", f)) for f in os.listdir(os.path.join(out, "demos"))), False)


# ==== spec ================================================================================
def step(op, **a): return {"op": op, "args": a}

def mk_pack(tasks, cells, deps=None, tc=None, layout="split"):
    d = tmpd("prune_")
    jw(os.path.join(d, "tier_config.json"), tc or {"page_field": "page"})
    L = []
    for tid, steps, pg in tasks:
        L.append({"id": tid, "src": "showcase", "clean_steps": steps, "tests": [{"id": tid + "_t1", "rt": "valid"}], "target_gaps": ["cell:" + u for u, (s, by) in cells.items() if tid in by]})
        S = [{"page": pg}] + [{"page": pg, "x": i} for i in range(len(steps))]
        jw(os.path.join(d, "oracle_generation_probe", tid + ".json"), {"runs": [{"states": S, "op_errors": []}]})
        wr(DM.final_path(d, tid) if layout == "split" else DM.legacy_path(d, tid))
    jw(os.path.join(d, "tasks", "ledger.json"), L)
    M = {"cells": {u: {"status": s, "tasks": by} for u, (s, by) in cells.items()}, "dep_classes": {k: {"status": s, "tasks": by} for k, (s, by) in (deps or {}).items()}}
    jw(os.path.join(d, "logs", "showcase", "demo_manifest.json"), M)
    return d

tasks = [("S1", [step("sort", by="name"), step("filter", f="a")], "p"),
         ("S2", [step("sort", by="name")], "p"),
         ("S3", [step("sort", by="date")], "p"),
         ("S4", [step("sort", by="name"), step("retiredop")], "p"),
         ("S5", [step("filter", f="a"), step("filter", f="a"), step("filter", f="a")], "p")]
cells = {"p::sort": ("closed", ["S1", "S2", "S3"]), "p::filter": ("closed", ["S1", "S5"]), "p::r": ("retired", ["S4"])}
d = mk_pack(tasks, cells)
rep = SP.plan(d)
ck("⑧ 只演示退役单元的题列出来且不留(S4 的 retiredop 是 A6 新元素也只有它有 → 例外,见下)", rep["retired_only_tasks"], ["S4"])
tasks2 = [x if x[0] != "S4" else ("S4", [step("sort", by="name")], "p") for x in tasks]
d2 = mk_pack(tasks2, cells)
rep2 = SP.plan(d2)
ck("⑧ 退役题没有独占元素 → 不留", ("S4" in rep2["keep"], rep2["counts"]["retired_only"]), (False, 1))
ck("⑨ 覆盖完整", rep2["cover_complete"], True)
ck("⑨ 下限 = 2(S1 覆盖 sort / filter / name / a,S3 唯一覆盖 date)", (rep2["counts"]["floor"], sorted(rep2["keep"])), (2, ["S1", "S3"]))
ck("⑨ forced 至少含 S3(唯一演示 by=date)", "S3" in rep2["forced_tasks"], True)
ck("⑧ 退役题独占 A6 元素 → 留(报告单列)", ("S4" in rep["keep"], rep["counts"]["retired_only_kept"]), (True, 1))
ck("③ 现有 / 候选", (rep2["counts"]["current"], rep2["counts"]["candidates"]), (5, 5))
ck("⑬ 超限:5 > 2×1.3", rep2["over"], True)
tasks3 = [x for x in tasks2 if x[0] != "S1"]
cells3 = {"p::sort": ("closed", ["S2", "S3"]), "p::filter": ("closed", ["S5"]), "p::r": ("retired", ["S4"])}
rep3 = SP.plan(mk_pack(tasks3, cells3))
ck("⑩ 同覆盖时非退役题优先(S2 不选 S4)", sorted(rep3["keep"]), ["S2", "S3", "S5"])
r6 = SP.plan(mk_pack([("SA", [step("home"), step("sort", by="name")], "p"), ("SB", [step("sort", by="name")], "p")], {"p::sort": ("closed", ["SA", "SB"])}))
ck("⑩ 同覆盖时步数少的留", r6["keep"], ["SB"])
_ex0 = SP.exact_cover; SP.exact_cover = lambda *a, **k: None
try:
    r6g = SP.plan(mk_pack([("SA", [step("home"), step("sort", by="name")], "p"), ("SB", [step("sort", by="name")], "p")], {"p::sort": ("closed", ["SA", "SB"])}))
    ck("⑩ 贪心同样按步数", r6g["keep"], ["SB"])
finally: SP.exact_cover = _ex0
_ex = SP.exact_cover; SP.exact_cover = lambda *a, **k: None
try:
    repg = SP.plan(d2)
    ck("⑨ 纯贪心 + 去冗余同样 2 段", (repg["method"], sorted(repg["keep"])), ("greedy", ["S1", "S3"]))
finally: SP.exact_cover = _ex

# ⑪ apply / restore
SP.write_report(d2, rep2)
ck("③ 报告 PRUNE.json / PRUNE.md", (os.path.isfile(os.path.join(d2, SP.REPORT)), os.path.isfile(os.path.join(d2, SP.REPORT_MD))), (True, True))
rec = SP.apply(d2, rep2)
ck("⑪ apply 精简 3 题", sorted(rec["pruned"]), ["S2", "S4", "S5"])
ck("⑪ 录像移 demos/pruned,final 只剩保留的", (sorted(os.listdir(os.path.join(d2, "demos", "pruned"))), sorted(os.listdir(os.path.join(d2, "demos", "final")))),
   (["S2.mp4", "S4.mp4", "S5.mp4"], ["S1.mp4", "S3.mp4"]))
ck("⑪ ledger / og 不动", (len(json.load(open(os.path.join(d2, "tasks", "ledger.json")))), os.path.isfile(os.path.join(d2, "oracle_generation_probe", "S2.json"))), (5, True))
ck("⑫ pruned_ids(sc_prune / heldout_common 同口径)", (sorted(SP.pruned_ids(d2)), sorted(HC.pruned_ids(d2))), (["S2", "S4", "S5"], ["S2", "S4", "S5"]))
ck("⑪ apply_log 一行", len(open(os.path.join(d2, SP.APPLY_LOG)).read().strip().splitlines()), 1)
rep2b = SP.plan(d2)
ck("③ apply 后现有 = 2、已精简 3、下限不变", (rep2b["counts"]["current"], rep2b["counts"]["already_pruned"], rep2b["counts"]["floor"], rep2b["over"]), (2, 3, 2, False))
back = SP.restore(d2)
ck("⑪ restore 录像移回 final、清单删掉", (sorted(back), sorted(os.listdir(os.path.join(d2, "demos", "final"))), os.path.exists(os.path.join(d2, SP.CANDS))),
   (["S2", "S4", "S5"], ["S1.mp4", "S2.mp4", "S3.mp4", "S4.mp4", "S5.mp4"], False))
d4 = mk_pack(tasks2, cells, layout="legacy"); r4 = SP.plan(d4); SP.write_report(d4, r4); SP.apply(d4, r4, keep_extra=["S5"])
ck("⑪ 老布局 apply:根目录 → pruned;--keep-extra 额外保留", (sorted(os.listdir(os.path.join(d4, "demos", "pruned"))), sorted(SP.pruned_ids(d4))), (["S2.mp4", "S4.mp4"], ["S2", "S4"]))
SP.restore(d4)
ck("⑪ 老布局 restore 回根目录", sorted(f for f in os.listdir(os.path.join(d4, "demos")) if f.endswith(".mp4")), ["S1.mp4", "S2.mp4", "S3.mp4", "S4.mp4", "S5.mp4"])

# ⑬ gate_check
SP.write_report(d2, rep2)
act, fails, info = SP.gate_check(d2, {}, ["S1", "S2", "S3", "S4", "S5"])
ck("⑬ auto + 没过门3 → 生效,5 > 2.6 拦", (act, len(fails), info["floor"], info["limit"]), (True, 1, 2, 2.6))
act, fails, info = SP.gate_check(d2, {}, ["S1", "S3"])
ck("⑬ 精简到建议清单 → 过", (act, fails), (True, []))
act, fails, _ = SP.gate_check(d2, {"showcase": {"prune": {"ratio": 3}}}, ["S1", "S2", "S3", "S4", "S5"])
ck("⑬ ratio 可配(3 → 5 ≤ 6 不拦)", fails, [])
act, fails, _ = SP.gate_check(d2, {"showcase": {"prune": False}}, ["S1", "S2", "S3", "S4", "S5"])
ck("⑬ 开关 false → 不生效不拦", (act, fails), (False, []))
act, fails, _ = SP.gate_check(d2, {"showcase": {"prune": {"gate": True, "ratio": 1.3}}}, ["S1", "S2", "S3", "S4", "S5"])
ck("⑬ 开关 true → 生效", (act, len(fails)), (True, 1))
jw(os.path.join(d2, "gate_pass_3.json"), {"stage": 3, "result": "PASS"})
act, fails, info = SP.gate_check(d2, {}, ["S1", "S2", "S3", "S4", "S5"])
ck("⑬ auto + 已过门3 → 已过门3跳过", (act, fails), (False, []))
os.remove(os.path.join(d2, "gate_pass_3.json"))
L = json.load(open(os.path.join(d2, "tasks", "ledger.json"))); L[0]["objective"] = "changed"; jw(os.path.join(d2, "tasks", "ledger.json"), L)
act, fails, info = SP.gate_check(d2, {}, ["S1", "S3"])
ck("⑬ 展示题集合变了 → 报告过期要重跑", (info["stale"], len(fails)), (True, 1))
os.remove(os.path.join(d2, SP.REPORT))
act, fails, _ = SP.gate_check(d2, {}, ["S1"])
ck("⑬ 没跑过 prune → 生效时拦", (act, len(fails)), (True, 1))
ck("⑬ cfg 缺省 auto / 1.3", SP.cfg({}), {"gate": "auto", "ratio": 1.3})

tasks5 = [("S1", [step("check", label="dark", on=True)], "p"), ("S2", [step("check", label="dark", on=False)], "p"),
          ("S3", [step("mode", m="x")], "p"), ("S4", [step("mode", m="y")], "p")]
cells5 = {"p::check": ("closed", ["S1", "S2"]), "p::mode": ("closed", ["S3", "S4"])}
r5 = SP.plan(mk_pack(tasks5, cells5))
ck("⑭ check.on 两态不单列(1 段够)、enum 每个取值都要一段(2 段)", r5["counts"]["floor"], 3)
items = SP.a6_items(mk_pack(tasks5, cells5), {"page_field": "page"}, [{"id": t[0], "src": "showcase", "clean_steps": t[1]} for t in tasks5])
ck("⑭ A6 元素含 (val, p, mode, m, \"x\")", ("val", "p", "mode", "m", '"x"') in items["S3"], True)

src = open(os.path.join(TOOLS, "heldout", "gen_heldout.py"), encoding="utf-8").read()
ck("⑫ catalog 跳过 pruned 题", "t.get(\"id\") in pruned" in src and "HC.pruned_ids(app)" in src, True)

for d_ in TMP: shutil.rmtree(d_, ignore_errors=True)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_demos_prune: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
