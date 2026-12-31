#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE)); SKILL = os.path.dirname(T)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "explore", "gates")]; sys.dont_write_bytecode = True
CTL = tempfile.mkdtemp(); os.environ["MONTAGE_GATE_APPROVALS"] = CTL
import derive_cells as D, forms, cell_cap as CC, precrawl_scope as PS
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


class FakeR:
    def __init__(self, n_pages, per):
        self.cells = [("*", "mech|copy", "-")] + [("p%02d" % i, "button|b%d_%d" % (i, j), "-") for i in range(n_pages) for j in range(per)]
        self.page_keys = {"p%02d" % i: {"button|b%d_%d" % (i, j) for j in range(per)} for i in range(n_pages)}
        self.capped = None


ck("所有形态 hard_cap 300 / scope_target 270 / scope_full_below 400",
   all(forms.params(form=f)["hard_cap"] == 300 and forms.params(form=f)["scope_target"] == 270 and forms.params(form=f)["scope_full_below"] == 400
       for f in ("toolsite", "single_webapp", "web_local", "electron", "native", "saas", "tool_hub")))
ck("derive_cells 常量 300 / 270 / 400", D.HARD_CAP == 300 and D.CELL_CAP == 300 and D.SOFT_TARGET == 270 and D.SOFT_FULL_BELOW == 400)
ck("precrawl_scope 缺省 300 / 270 / 400", PS.PARAMS["hard_cap"] == 300 and PS.PARAMS["target"] == 270 and PS.PARAMS["full_below"] == 400)
ck("例外比例:500 → 目标 450、全量阈值 650;300 → 270 / 400", CC.target_for(500) == 450 and CC.full_below_for(500) == 650
   and CC.target_for(300) == 270 and CC.full_below_for(300) == 400)

r = FakeR(30, 50); D.apply_cap(r, None)
D.apply_hard_cap(r, 300)
ck("推导后 1501 格 → 剔到 ≤300", 251 <= len(r.cells) <= 300, len(r.cells))
ck("整页剔(不截断单页)、'*' 保留、原因 cap_post_derive", all(sum(1 for c in r.cells if c[0] == p) in (0, 50) for p in r.page_keys) and ("*", "mech|copy", "-") in r.cells
   and set(r.capped["out_reason"].values()) == {"cap_post_derive"} and r.capped["dropped_post_derive"] and r.capped["cap"] == 300, r.capped)
r2 = FakeR(30, 50); D.apply_cap(r2, None)
order = ["p%02d" % i for i in range(30)]
D.apply_hard_cap(r2, 300, scope={"order": order})
ck("有爬前 order:从最晚加入的页开始剔(1501 格,含 * 1 格 → 剔 25 页到 251)", set(r2.capped["dropped_post_derive"]) == {"p%02d" % i for i in range(5, 30)}, r2.capped["dropped_post_derive"])
r3 = FakeR(30, 50); D.apply_cap(r3, None)
D.apply_hard_cap(r3, 300, scope={"order": order}, must_pages=["p29"])
ck("must 页不剔", "p29" not in r3.capped["dropped_post_derive"] and len(r3.cells) <= 300, r3.capped["dropped_post_derive"])
r4 = FakeR(5, 50); D.apply_cap(r4, None); D.apply_hard_cap(r4, 300)
ck("≤300 不动", r4.capped is None and len(r4.cells) == 251)

class OneBig:
    def __init__(self):
        sizes = {"main": 438, "main@view": 64, "main@selected": 9}
        self.cells = [("*", "mech|copy", "-")] + [(p, "button|%s_%d" % (p, j), "-") for p, n in sizes.items() for j in range(n)]
        self.page_keys = {p: {"button|%s_%d" % (p, j) for j in range(n)} for p, n in sizes.items()}; self.capped = None
r6 = OneBig(); D.apply_cap(r6, None); D.apply_hard_cap(r6, 300)
ck("单页超上限(main 438):不剔页、记 unresolved,有状态视图页保留", len(r6.cells) == 512 and r6.capped.get("unresolved") and not r6.capped.get("dropped_post_derive")
   and r6.capped["unresolved"]["top_page"] == "main", r6.capped)
r7 = OneBig(); D.apply_cap(r7, None); D.apply_hard_cap(r7, 600)
ck("同一 app 上限 600 → 不超,不动", r7.capped is None and len(r7.cells) == 512)

def mk_app(name, form):
    d = os.path.join(tempfile.mkdtemp(), name); os.makedirs(os.path.join(d, "exploration"))
    json.dump({"form": form}, open(os.path.join(d, "tier_config.json"), "w")); return d


def approve(name, entry):
    json.dump({"cell_cap": entry} if entry is not None else {}, open(os.path.join(CTL, name + ".json"), "w"))


DEC = "standards/POLICY.md"
ck("decision 文件在 standards/ 下存在(测试前提)", os.path.exists(os.path.join(SKILL, DEC)))
a_saas = mk_app("capx_saas", "saas"); a_nat = mk_app("capx_native", "native"); a_tool = mk_app("capx_tool", "toolsite"); a_none = mk_app("capx_none", "saas")
approve("capx_saas", {"cap": 450, "decision": DEC}); approve("capx_native", {"cap": 500, "decision": DEC}); approve("capx_tool", {"cap": 450, "decision": DEC})
e = CC.effective(a_saas)
ck("saas + 有效例外 450 → cap 450 / 目标 405 / 全量阈值 600、source approved_override", (e["cap"], e["target"], e["full_below"], e["source"]) == (450, 405, 600, "approved_override"), e)
ck("native 例外 500(上限值)生效", CC.effective(a_nat)["cap"] == 500)
e = CC.effective(a_tool)
ck("toolsite 登记例外不生效(只限 saas / native),原因写进 rejected", e["cap"] == 300 and e["source"] == "forms" and "形态" in e["rejected"]["why"], e)
ck("没登记 → 缺省 300", CC.effective(a_none)["cap"] == 300 and "rejected" not in CC.effective(a_none))
for nm, ent, why in [("无 decision", {"cap": 450}, "decision"), ("decision 文件不存在", {"cap": 450, "decision": "standards/不存在.md"}, "decision"),
                     ("decision 不在 standards/", {"cap": 450, "decision": "README.md"}, "decision"),
                     ("cap > 500", {"cap": 600, "decision": DEC}, "> 例外上限"), ("cap ≤ 缺省", {"cap": 280, "decision": DEC}, "不高于"),
                     ("cap 不是整数", {"cap": "多", "decision": DEC}, "整数")]:
    approve("capx_none", ent); e = CC.effective(a_none)
    ck("无效登记(%s)→ 沿用 300" % nm, e["cap"] == 300 and why in (e.get("rejected") or {}).get("why", ""), e)
approve("capx_none", None)
json.dump({"cell_cap": {"cap": 500, "decision": DEC}}, open(os.path.join(a_none, "exploration", "ctl_approvals.json"), "w"))
ck("app 目录里自己写的例外不认", CC.effective(a_none)["cap"] == 300)

ck("derive_cells.hard_cap_of 读例外(saas 450)", D.hard_cap_of(a_saas) == 450 and D.hard_cap_of(a_none) == 300 and D.hard_cap_of(a_tool) == 300)
P = PS._params(a_saas)
ck("precrawl_scope._params 读例外(450 / 405 / 600,cap_decision 记录)", (P["hard_cap"], P["target"], P["full_below"]) == (450, 405, 600) and P.get("cap_decision") == DEC, P)
P0 = PS._params(a_tool)
ck("precrawl_scope._params 无效例外 → 300 / 270 / 400,记 cap_rejected", (P0["hard_cap"], P0["target"], P0["full_below"]) == (300, 270, 400) and P0.get("cap_rejected"), P0)
r5 = FakeR(10, 45); D.apply_cap(r5, None); D.apply_hard_cap(r5, D.hard_cap_of(a_saas))
ck("推导后按例外 450 剔(451 格 → 剔 1 页到 406)", len(r5.cells) == 406, len(r5.cells))

import explore_gate1 as G1
G1.run_fallback = lambda app_, fb: (0, "")


def gate_cells(d, n, out_pages=None):
    json.dump({"cells": [["p%d" % (i // 10), "button|b%d" % i, "-"] for i in range(n)], "capped": {"out_pages": out_pages} if out_pages else None},
              open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    json.dump({"op_controls": {"x": {"status": "confirmed"}}}, open(os.path.join(d, "fields.json"), "w"))
    f, i = [], {}; G1.check_cells(d, f, i); return f, i


f, i = gate_cells(a_none, 320)
ck("门1:范围内 320 格 → FAIL(硬上限 300)", any("> 300" in x and "硬上限" in x for x in f) and i["hard_cap"] == 300, f)
f, i = gate_cells(a_none, 320, ["p%d" % k for k in range(30, 32)])
ck("门1:剔掉范围外页后 300 格 → 不因格数拦", not any("硬上限" in x for x in f), (f, i.get("n_cells_in_scope")))
f, i = gate_cells(a_saas, 440)
ck("门1:saas 有效例外 450,440 格 → 不拦,extra 记 source / decision", not any("硬上限" in x for x in f) and i["cell_cap"]["source"] == "approved_override" and i["cell_cap"]["decision"] == DEC, (f, i.get("cell_cap")))
f, i = gate_cells(a_saas, 460)
ck("门1:saas 例外 450,460 格 → FAIL 且提示例外 decision", any("> 450" in x and DEC in x for x in f), f)
json.dump({"cells": [["main", "button|b%d" % k, "-"] for k in range(400)], "capped": {"cap": 300, "unresolved": {"why": "整页剔到不了上限"}}},
          open(os.path.join(a_none, "exploration", "cells_a3.json"), "w"))
f, i = [], {}; G1.check_cells(a_none, f, i)
ck("门1:推导整页剔不动 → FAIL 并提示页内按格裁剪,extra 记 cap_unresolved", any("页内按格裁剪" in x for x in f) and i.get("cap_unresolved"), f)
f, i = gate_cells(a_tool, 320)
ck("门1:toolsite 登记例外无效 → 按 300 FAIL,并提示无效原因", any("> 300" in x and "无效" in x for x in f) and i["cell_cap"].get("rejected"), (f, i.get("cell_cap")))

shutil.rmtree(CTL)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_hard_cap: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
