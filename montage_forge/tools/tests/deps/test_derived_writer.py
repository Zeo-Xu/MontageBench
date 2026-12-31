#!/usr/bin/env python3
""" spec:派生页(page@opened / @selected / @view)上的同一控件与基础页合成一个写端组(standards/POLICY.md,多状态派生页写端归并)。
none 粒度(SaaS)按"基础写端 + 读者(族)+ 距离 + 读端"并类、每类 1 代表(已签优先、其次基础页);op 粒度写操作取基础页;family 粒度不变;
@reload / @restart 不算派生;tier_config.deps_cfg.derived_writer_merge=false 关。python3 test_derived_writer.py"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps")]; sys.dont_write_bytecode = True
import classes as CL
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
ck("main@opened → main", CL.base_page("main@opened") == "main")
ck("main@view@x → main", CL.base_page("main@view@x") == "main")
ck("@reload 不算派生", CL.base_page("main@reload") == "main@reload" and CL.base_page("main@opened@reload") == "main@opened@reload")
ck("states 限定", CL.base_page("main@view", ["opened"]) == "main@view" and CL.base_page("main@opened", ["opened"]) == "main")
ck("无 @ / * 原样", CL.base_page("home") == "home" and CL.base_page("*") == "*")
ck("base_writer", CL.base_writer("main@selected::click_ctrl:button|x") == "main::click_ctrl:button|x")
def c(cid, w, rv, dist="same_page", reader=None): return {"cid": cid, "writer": w, "reader_view": rv, "distance": dist, "reader": reader, "sources": ["footprint"], "evidence": {}}
C = [c("K1", "main::set_due", "main"), c("K2", "main@opened::set_due", "main"), c("K3", "main@selected::set_due", "main@selected"),
     c("K4", "home::set_due", "main"), c("K5", "main@view::set_due", "main@reload", "reload"), c("K6", "main::set_due", "main@reload", "reload"),
     c("K7", "main::rename", "main")]
D_on = {"enabled": True, "states": None, "families": {}}
D_fam = {"enabled": True, "states": None, "families": {"main": "list", "main@selected": "list"}}
def sets(cl): return sorted(sorted(v["members"]) for k, v in cl.items() if not k.startswith("_"))
off = CL.build(C, "saas", "none")
ck("关:SaaS 每条一类(与改前一致)", sets(off) == [[x["cid"]] for x in sorted(C, key=lambda x: x["cid"])] or len(off) == len(C), sets(off))
on = CL.build(C, "saas", "none", derived=D_on)
ck("开(无读者族):K1+K2 同组、K5+K6 同组(刷新视图保留),home 不并", sets(on) == sorted([["K1", "K2"], ["K3"], ["K4"], ["K5", "K6"], ["K7"]]), sets(on))
g = [v for v in on.values() if v["members"] == ["K1", "K2"]][0]
ck("  合组类 granularity=derived_page、merge、代表在基础页", g["granularity"] == "derived_page" and g["merge"] and g["rep"] == "K1", g)
s1 = [v for v in on.values() if v["members"] == ["K7"]][0]
s0 = [v for v in off.values() if v["members"] == ["K7"]][0]
ck("  没合并的类记录与改前一致", s1 == s0, (s1, s0))
fam = CL.build(C, "saas", "none", derived=D_fam)
ck("开(登记读者族):main@selected 读者并入 list 族", sets(fam) == sorted([["K1", "K2", "K3"], ["K4"], ["K5", "K6"], ["K7"]]), sets(fam))
pr = CL.build(C, "saas", "none", derived=D_on, prior={"K2": {"verdict": "dep"}})
ck("已签成员排前当代表", [v for v in pr.values() if "K2" in v["members"]][0]["rep"] == "K2")
op_off = CL.build(C, "toolsite", "op"); op_on = CL.build(C, "toolsite", "op", derived=D_on)
ck("op 粒度:写操作取基础页(K1 / K2 同类)", any(v["members"] == ["K1", "K2"] for v in op_on.values()) and not any(v["members"] == ["K1", "K2"] for v in op_off.values()), (sets(op_off), sets(op_on)))
# derived_cfg
tmp = tempfile.mkdtemp(prefix="mf_dw_")
def cfg(dc): json.dump({"deps_cfg": dc}, open(os.path.join(tmp, "tier_config.json"), "w")); return CL.derived_cfg(tmp)
ck("缺省开", cfg({})["enabled"] is True)
ck("false 关", cfg({"derived_writer_merge": False})["enabled"] is False)
ck("dict states", cfg({"derived_writer_merge": {"states": ["opened"]}})["states"] == ["opened"])
ck("reader_families 显式登记才用", cfg({"reader_families": {"list": ["main", "main@selected"]}})["families"] == {"main": "list", "main@selected": "list"} and cfg({})["families"] == {})
bad = [r for r in R if not r[1]]
for n, ok, info in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("%d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
