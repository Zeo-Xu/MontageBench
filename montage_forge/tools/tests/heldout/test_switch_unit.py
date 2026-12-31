#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
import test_env; test_env.defaults(test_env.HELDOUT)
import heldout_gate as HG, gapbook as GB
R = []
def ck(n, g, w): R.append((n, g == w, g, w))

class C(HG.AppCtx):
    def __init__(self): self.free_args = {}; self.kinds = {("check", "id"): {"enum"}, ("check", "on"): {"enum"}, ("select", "value"): {"enum"}}
c = C()
cells = {c.cell({"op": "check", "args": {"id": "formatJs", "on": v}}) for v in ("toggle", True, False, "true", "off", "Toggle")}
ck("① check.on=toggle / true / false / off 同一功能格(键:身份不带键名)", cells, {"check:formatJs"})
ck("① 非开关 enum 取值照旧拆单位(键:取值类写在 = 后)", c.cell({"op": "select", "args": {"value": "toggle-case"}}), "select=toggle-case")
ck("② norm_switch_gid", [GB.norm_switch_gid(x) for x in ("tested:html-formatter::check:id=formatJs,on=toggle", "tested:a::check:field=Amend,on=toggle,scope=main",
                                                          "tested:image::ctrl:action=click,ctrl=x", "used_cell:p/check:on=toggle", "review:H001")],
   ["tested:html-formatter::check:id=formatJs", "tested:a::check:field=Amend,scope=main", "tested:image::ctrl:action=click,ctrl=x", "used_cell:p/check", "review:H001"])

app = tempfile.mkdtemp(prefix="sw_"); os.makedirs(os.path.join(app, "logs", "heldout"))
try:
    B = GB.Book(app)
    for gid in ("tested:p::check:id=a,on=toggle", "tested:p::check:id=b,on=toggle", "tested:p::other:x=1"):
        B.new_gap(gid, {"type": "tested", "target": {}})
    for gid in ("tested:p::check:id=a,on=toggle", "tested:p::check:id=b,on=toggle"):
        for k in (1, 2): B.record_attempt(gid, "A%d" % k, "sign", "功能门: check.on=toggle 不是合法取值")
    ck("前置:两次尝试 → waiver_proposed", B.gaps["tested:p::check:id=a,on=toggle"]["status"], "waiver_proposed")
    cur = {"tested:p::check:id=a": {"type": "tested", "target": {}}, "tested:p::other:x=1": {"type": "tested", "target": {}}}
    closed, opened = B.refresh(cur, "test"); B.save()
    ga, gb, gn = B.gaps["tested:p::check:id=a,on=toggle"], B.gaps["tested:p::check:id=b,on=toggle"], B.gaps["tested:p::check:id=a"]
    ck("③ 旧缺口 a:closed、改名指向、尝试撤回不计次", (ga["status"], ga.get("renamed_to"), ga["n_attempts"], [x["counted"] for x in ga["attempts"]]),
       ("closed", "tested:p::check:id=a", 0, [False, False]))
    ck("③ 归一后门里仍缺 → 新缺口 open、0 次", (gn["status"], gn["n_attempts"], "tested:p::check:id=a" in opened), ("open", 0, True))
    ck("③ 旧缺口 b 归一后已覆盖 → closed、不计次", (gb["status"], gb["n_attempts"], "门已覆盖" in gb["log"][-1][2]), ("closed", 0, True))
    ck("③ 普通缺口不受影响", B.gaps["tested:p::other:x=1"]["status"], "open")
    ck("③ history 记下归一", sorted(B.d["history"][-1].get("renormalized_switch_units") or []), ["tested:p::check:id=a,on=toggle", "tested:p::check:id=b,on=toggle"])
finally:
    shutil.rmtree(app, ignore_errors=True)

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_switch_unit: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
