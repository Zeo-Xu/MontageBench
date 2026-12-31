#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_env  # noqa: F401
import heldout_gate as HG
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
DEC = "standards/POLICY.md"
tmp = tempfile.mkdtemp(prefix="t_pclass_"); app = os.path.join(tmp, "appx"); ga = os.path.join(tmp, "ga")
os.makedirs(os.path.join(app, "logs", "showcase")); os.makedirs(ga)
os.environ["MONTAGE_GATE_APPROVALS"] = ga

def st(lab): return {"op": "click_ctrl", "args": {"id": lab}}
def rec(lab, eff=("tasks",), nav=False): return {"eff": tuple(eff), "echo": (), "aux_only": False, "shell": False, "nav": nav, "task": "S1", "step": 1, "st": st(lab), "hc": "click_ctrl:" + lab}
LABS = ["a", "b", "c", "d", "e", "f"]
def mk(tc=None):
    c = HG.AppCtx(app, tc or {}, cat={"pages": {}}, ledger=[])
    c._occ = {("main", c.cell(st(x))): [rec(x, eff=() if x == "f" else ("tasks",))] for x in LABS}
    return c
c0 = mk(); cell = {x: c0.cell(st(x)) for x in LABS}
def gap(lab, concl, dec, hist=True):
    t = {"unit": "main::" + cell[lab], "conclusion": concl}
    if hist: t["conclusion_history"] = [{"ts": "x", "from": "effect", "decision": dec}]
    return {"type": "cell", "status": "closed", "target": t}
json.dump({"gaps": {"cell:a": gap("a", "no_effect", DEC + "(策略依据)"),
                    "cell:b": gap("b", "no_effect", "standards/不存在的.md"),
                    "cell:c": gap("c", "no_effect", DEC, hist=False),
                    "cell:d": gap("d", "effect", DEC)}}, open(os.path.join(app, "logs", "showcase", "gaps.json"), "w"))
U = mk().units()["cells"]
ck("重探改判(有效决定、非 effect)→ untestable", U[("main", cell["a"])]["class"], "untestable")
ck("  untestable_kind = probe_ruling", U[("main", cell["a"])].get("untestable_kind"), "probe_ruling")
ck("  probe_class 记 from / src / decision", {k: U[("main", cell["a"])]["probe_class"][k] for k in ("from", "src", "decision")}, {"from": "effect", "src": "ruling", "decision": DEC})
ck("决定文件不存在 → 不认", U[("main", cell["b"])]["class"], "effect")
ck("没有 conclusion_history → 不认", U[("main", cell["c"])]["class"], "effect")
ck("改判结论 effect → 不动", U[("main", cell["d"])]["class"], "effect")
ck("演示无变化的格照旧 untestable/no_observable_change", (U[("main", cell["f"])]["class"], U[("main", cell["f"])].get("untestable_kind")), ("untestable", "no_observable_change"))
ck("降类的格不进测到单位", "main::" + cell["a"] in mk().units()["units"], False)
U = mk({"heldout_probe_class": "off"}).units()["cells"]
ck("heldout_probe_class=off → 不认重探改判", U[("main", cell["a"])]["class"], "effect")
json.dump({"heldout_cell_class": {"main::" + cell["b"]: {"class": "untestable", "decision": DEC},
                                  cell["c"]: {"class": "setting", "decision": DEC},
                                  "main::" + cell["d"]: {"class": "untestable"},
                                  "main::" + cell["e"]: {"class": "bogus", "decision": DEC},
                                  "main::" + cell["f"]: {"class": "effect", "decision": DEC},
                                  "main::" + cell["a"]: {"class": "entry", "decision": DEC}}}, open(os.path.join(ga, "appx.json"), "w"))
c = mk(); U = c.units()["cells"]
ck("审核逐格: 页::格", (U[("main", cell["b"])]["class"], U[("main", cell["b"])].get("untestable_kind")), ("untestable", "approved_class"))
ck("维护者逐格:不带页的格名", U[("main", cell["c"])]["class"], "setting")
ck("维护者逐格:缺 decision 不生效", U[("main", cell["d"])]["class"], "effect")
ck("维护者逐格:class 不认识不生效", U[("main", cell["e"])]["class"], "effect")
ck("无效条目记 invalid", sorted(x["key"] for x in c._pclass_invalid), sorted(["main::" + cell["d"], "main::" + cell["e"]]))
ck("维护者逐格可升 effect(进测到单位)", "main::" + cell["f"] in c.units()["units"], True)
ck("维护者逐格优先于重探改判", U[("main", cell["a"])]["class"], "entry")
ck("app 目录里写的 gate_approvals 不认(换目录后不生效)", (os.environ.update(MONTAGE_GATE_APPROVALS=os.path.join(tmp, "nope")) or mk().units()["cells"][("main", cell["b"])]["class"]), "effect")
W = {"untestable:u1": {"reason": "临时界面格"}, "untestable:u2": {"rule": "ui_transient"}, "untestable:u3": {"rule": "site_cannot", "reason": "提到临时界面但 rule 不是 ui_transient"},
     "untestable:main::x": {"rule": "site_cannot"}}
u = HG.untestable_waived(W, 10, superseded={"main::x"})
ck("rule 字段优先(site_cannot 条目 reason 提到临时界面不算 ui_transient)", u["n_ui_transient"], 2)
ck("已改类格的条目不计入", (u["n"], u["n_superseded"], u["share"]), (3, 1, round(3 / 13.0, 3)))
ck("不给 superseded 则全计入", HG.untestable_waived(W, 10)["n"], 4)
bad = [r for r in R if not r[1]]
for n, ok, got, want in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (got, want)))
print("%d/%d" % (len(R) - len(bad), len(R)))
sys.exit(1 if bad else 0)
