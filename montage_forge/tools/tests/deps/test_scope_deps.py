#!/usr/bin/env python3
import json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps", "explore", "gates")]; sys.dont_write_bytecode = True
src = open(os.path.join(T, "tests", "explore", "test_scope_shell.py"), encoding="utf-8").read().split("\nd, controls = mk()")[0]
ns = {"__file__": os.path.join(T, "tests", "explore", "test_scope_shell.py")}; exec(compile(src, "test_scope_shell_fixture", "exec"), ns)
import candidates as CA
import deps_gate1b as G1B
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

d, controls = ns["mk"]()
try:
    V = {pg: {"page": pg, "proj_fields": ["out__r", "in__avg0", "in__x", "heading"], "kind": "view", "read_steps": []} for pg in ("in1", "out1")}
    V.update({pg + "@reload": {"page": pg, "proj_fields": ["out__r"], "kind": "reload", "read_steps": [{"op": "reload"}]} for pg in ("in1", "out1")})
    json.dump({"views": V}, open(os.path.join(d, "deps", "read_views.json"), "w"))
    kept, removed, st = CA.build(d)
    ex = {json.loads(l)["writer"]: json.loads(l)["reason"] for l in open(os.path.join(d, "deps", "writers_excluded.jsonl")) if l.strip()}
    ck("候选:范围外页的读视图不当读端", all(not e["reader_view"].startswith("out1") for e in kept) and set(st["views_out_of_scope"]) == {"out1", "out1@reload"}, st["views_out_of_scope"])
    ck("候选:只在范围外出现的写端不生成,记 out_of_scope(out1::click:x、*::click:clear)",
       ex.get("out1::click:x") == "out_of_scope" and ex.get("*::click:clear") == "out_of_scope" and not any(e["writer"] in ("out1::click:x", "*::click:clear") for e in kept), ex)
    ck("候选:唯一效果是壳子字段的写端不生成,记 no_substantive_effect(in1::click:full、unit=Mass)",
       ex.get("in1::click:full") == "no_substantive_effect" and ex.get("in1::select:unit=Mass") == "no_substantive_effect", ex)
    ck("候选:范围内写端照常(in1::click:go → in1)", any(e["writer"] == "in1::click:go" and e["reader_view"] == "in1" for e in kept), [(e["writer"], e["reader_view"]) for e in kept])
    ck("候选:没有无候选的写操作", not st["writers_without_candidate"], st["writers_without_candidate"])
    def cls(w, rv, cat, dims=("①",), depth="mid"):
        return {"writer": w, "reader_view": rv, "reader": None, "depth": depth, "category": cat, "dims": list(dims), "proj_fields": ["out__r"], "distance": "same_page",
                "rep_edge": "K" + w[-3:], "members": ["K" + w[-3:]], "receipt": None}
    G = {"classes": {"EC1": cls("in1::click:go", "in1", 1), "EC2": cls("out1::click:x", "out1", 7), "EC3": cls("in1::click:go", "out1@reload", 15, depth="deep"),
                     "EC4": cls("in1::click:full", "in1", 11, ("①", "③")), "EC5": cls("*::click:reset1", "in1", 2), "EC6": cls("*::check:c", "in1", 9, ("②",))}}
    info = {}; D = G1B.build_D(d, G, info)
    st = D["stats"]
    ck("门1b D:写端 / 读视图在范围外、'*' 写端只在范围外的类不进 D(记 out_of_scope)", set(st["out_of_scope"]) == {"EC2", "EC3", "EC6"}, st["out_of_scope"])
    ck("门1b D:写端唯一效果是壳子字段的类不进 D(记 no_substantive)", set(st["no_substantive"]) == {"EC4"}, st["no_substantive"])
    ck("门1b D:留下 EC1、EC5;类别 / 维度只按留下的类算(dep_cat:7 / dep_cat:9 / dep_dim:② / ③ 不出)",
       sorted(k for k in D["gaps"] if k.startswith("dep:")) == ["dep:EC1", "dep:EC5"] and "dep_cat:7" not in D["gaps"] and "dep_cat:9" not in D["gaps"]
       and "dep_dim:②" not in D["gaps"] and "dep_dim:③" not in D["gaps"] and "dep_cat:1" in D["gaps"] and "dep_cat:2" in D["gaps"], sorted(D["gaps"]))
    fails = []; G1B.check(d, None, fails, {})
    ck("门1b 第 1 条:out_of_scope / no_substantive_effect 的写端不算'无候选'", not any("没有候选" in f for f in fails), [f for f in fails if "没有候选" in f])
finally:
    shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_scope_deps: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
