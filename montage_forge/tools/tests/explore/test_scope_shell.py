#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps", "explore", "gates")]; sys.dont_write_bytecode = True
import scope_filter as SF
import explore_gate1 as G1
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

INV = {"in1": ["input|c|input", "checkbox|C2|checkbox", "button|reset1|button", "button|full|button", "button|go|button", "button|t|button"],
       "out1": ["checkbox|c|checkbox", "checkbox|c2|checkbox", "button|reset0|button", "button|clear|button", "button|x|button"]}


def mk():
    d = tempfile.mkdtemp(prefix="mf_scope_"); [os.makedirs(os.path.join(d, x)) for x in ("exploration/probe_log", "exploration/runs", "deps")]
    json.dump({"form": "toolsite", "page_field": "page", "shell_paths": ["page", "heading"],
               "field_class": {"page": "presentation", "heading": "presentation", "deco__*": "presentation", "out__*": "logic", "in__*": "logic"}},
              open(os.path.join(d, "tier_config.json"), "w"))
    for pg, keys in INV.items():
        iv = {k: {"role": k.split("|")[0], "name": k.split("|")[1], "kind": k.split("|")[2]} for k in keys}
        json.dump({"cell": pg + "__E3_P0", "inventory": iv, "rounds": [{"inv_norm_keys": sorted(iv)}, {"inv_norm_keys": sorted(iv)}]},
                  open(os.path.join(d, "exploration", "runs", pg + "__E3_P0.meta.json"), "w"))
        open(os.path.join(d, "exploration", "runs", pg + "__E3_P0.jsonl"), "w").close()
    json.dump({"full": False, "in_pages": ["in1"], "out_pages": ["out1"]}, open(os.path.join(d, "exploration", "precrawl_scope.json"), "w"))
    def rc(name, p1, p2=None):
        json.dump({"s1": {"page": p1}, "s2": {"page": p2 or p1}, "act": [], "setup": []}, open(os.path.join(d, "exploration", "probe_log", name + ".json"), "w"))
        return "exploration/probe_log/%s.json" % name
    C = {
        "C1": {"units": ["*::check:c"], "crawl_cell": ["*", "checkbox|c", "-"], "conclusion": "no_effect", "effect_fields": [], "receipt": rc("C1", "out1")},
        "C2": {"units": ["*::check:c2"], "crawl_cell": ["*", "checkbox|c#", "-"], "conclusion": "no_effect", "effect_fields": [], "receipt": rc("C2", "in1")},
        "C3": {"units": ["*::click:reset1"], "crawl_cell": ["*", "button|reset#", "-"], "conclusion": "effect", "effect_fields": ["in__avg0"], "receipt": rc("C3", "out1")},
        "C4": {"units": ["in1::click:full"], "crawl_cell": ["in1", "button|full", "-"], "conclusion": "effect", "effect_fields": ["heading"], "receipt": rc("C4", "in1")},
        "C5": {"units": ["in1::click:go"], "crawl_cell": ["in1", "button|go", "-"], "conclusion": "effect", "effect_fields": ["out__r"], "receipt": rc("C5", "in1")},
        "C6": {"units": ["*::click:clear"], "crawl_cell": ["*", "mech|clear", "-"], "conclusion": "effect", "effect_fields": ["in__x"], "receipt": rc("C6", "out1")},
        "C7": {"units": ["out1::click:x"], "crawl_cell": ["out1", "button|x", "-"], "conclusion": "effect", "effect_fields": ["out__r"], "receipt": rc("C7", "out1")},
        "C8": {"units": ["in1::click:t"], "crawl_cell": ["in1", "button|t", "-"], "conclusion": "effect", "effect_fields": ["deco__a", "page"], "receipt": rc("C8", "in1")},
        "C9": {"units": ["in1::select:unit=Mass"], "crawl_cell": ["in1", "select|unit", "Mass"], "conclusion": "effect", "effect_fields": ["heading"], "receipt": rc("C9", "in1", "out1")},
    }
    json.dump({"controls": C}, open(os.path.join(d, "exploration", "controls.json"), "w"))
    json.dump({"cells": [], "capped": {"out_pages": ["out1"]}}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    return d, C


d, controls = mk()
try:
    S = SF.load_scope(d)
    ck("范围:in1 在、out1 不在、两边都没列的页按在", S.page_in("in1") and not S.page_in("out1") and not S.page_in("out1@reload") and S.page_in("other") and S.page_in("*"))
    P = SF.Presence(d, scope=S)
    ck("同族同名:check:c 只在 out1(in1 的 c 是输入框)→ 范围外", P.unit_scope("*::check:c")[0] is False, P.pages_of("*::check:c"))
    ck("大小写:check:c2 只认 out1 的 c2,不等于 in1 的 C2", P.unit_scope("*::check:c2")[0] is False, P.pages_of("*::check:c2"))
    ck("机制格 mech|clear 不限族:只在 out1 → 范围外", P.unit_scope("*::click:clear")[0] is False, P.pages_of("*::click:clear"))
    ck("模板格 reset1 在 in1 出现 → 范围内", P.unit_scope("*::click:reset1")[0] is True)
    tc = json.load(open(os.path.join(d, "tier_config.json")))
    ck("壳子:heading / page / deco__*(presentation 通配)无实质;out__r 有", SF.no_substantive(tc, ["heading"]) and SF.no_substantive(tc, ["deco__a", "page"])
       and not SF.no_substantive(tc, ["heading", "out__r"]) and not SF.no_substantive(tc, []))
    ck("回执证据:探针在 out1 → out_receipt;in1 上动作后跳到 out1 仍算范围内", SF.evidence_scope(d, S, controls["C3"]["receipt"]) == "out_receipt"
       and SF.evidence_scope(d, S, controls["C9"]["receipt"]) == "in")
    C = json.load(open(os.path.join(d, "exploration", "cells_a3.json")))
    info = {}; F = G1.build_F(d, C, controls, info)
    ex = F["stats"]["excluded"]; g = F["gaps"]
    ck("门1 F:只在范围外的 '*' 格不出(out_of_scope_template)", ex.get("*::check:c") == ex.get("*::check:c2") == ex.get("*::click:clear") == "out_of_scope_template", ex)
    ck("门1 F:范围外页的格不出(out_of_scope)", ex.get("out1::click:x") == "out_of_scope", ex)
    ck("门1 F:唯一效果是壳子字段 → no_substantive_effect(heading;presentation 通配 + page;跳出范围的 unit=Mass 只剩 heading)",
       ex.get("in1::click:full") == ex.get("in1::click:t") == ex.get("in1::select:unit=Mass") == "no_substantive_effect", ex)
    t3 = (g.get("cell:*::click:reset1") or {}).get("target") or {}
    ck("门1 F:效果字段只来自范围外回执 → 不算该格效果(effect、effect_fields 空 = 任一实质断言),记 effect_out_of_scope_dropped",
       t3.get("conclusion") == "effect" and t3.get("effect_fields") == [] and t3.get("effect_out_of_scope_dropped") == ["in__avg0"], t3)
    ck("门1 F:范围内正常格不受影响", (g.get("cell:in1::click:go") or {}).get("target", {}).get("effect_fields") == ["out__r"] and len(g) == 2, sorted(g))
    ck("门1 F:stats 记 out_of_scope 原因", F["stats"]["out_of_scope"].get("*::check:c", "").startswith("only_out_of_scope_pages"), F["stats"]["out_of_scope"])
    os.remove(os.path.join(d, "exploration", "precrawl_scope.json"))
    json.dump({"cells": [], "capped": {}}, open(os.path.join(d, "exploration", "cells_a3.json"), "w"))
    info = {}; F2 = G1.build_F(d, {"cells": [], "capped": {}}, controls, info)
    ck("没有范围文件:不剔范围外(只剩壳子判定)", "cell:*::check:c" in F2["gaps"] and "cell:out1::click:x" in F2["gaps"]
       and F2["gaps"]["cell:*::click:reset1"]["target"]["effect_fields"] == ["in__avg0"], sorted(F2["stats"]["excluded"].items()))
finally:
    shutil.rmtree(d)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_scope_shell: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
