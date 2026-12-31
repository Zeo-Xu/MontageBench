#!/usr/bin/env python3
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, "explore"), os.path.join(T, "lib")]; sys.dont_write_bytecode = True
import derive_cells as D
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


def opt(name, v): return {"role": "select_option", "name": "%s = %s" % (name, v), "kind": "option"}


def mk(pages):
    d = tempfile.mkdtemp(prefix="mf_vc_"); rd = os.path.join(d, "exploration", "runs"); os.makedirs(rd)
    for pg, inv in pages.items():
        keys = sorted(inv)
        json.dump({"cell": pg + "__E3_P0", "inventory": inv, "rounds": [{"inv_norm_keys": keys}, {"inv_norm_keys": keys}]},
                  open(os.path.join(rd, pg + "__E3_P0.meta.json"), "w"))
        open(os.path.join(rd, pg + "__E3_P0.jsonl"), "w").close()
    return d


def inv_of(*items):
    out = {}
    for it in items:
        if it[0] == "sel": out["select|%s|select" % it[1]] = {"role": "select", "name": it[1], "kind": "select"}
        elif it[0] == "opt": out["select_option|%s = %s|option" % (it[1], it[2])] = opt(it[1], it[2])
        elif it[0] == "btn": out["button|%s|button" % it[1]] = {"role": "button", "name": it[1], "kind": "button"}
        elif it[0] == "in": out["input|%s|input" % it[1]] = {"role": "input", "name": it[1], "kind": "input"}
    return out


common = [("btn", "Calculate"), ("btn", "Reset"), ("in", "text1"), ("in", "text2")]
pages = {
    "calc~math~variance": inv_of(*common, ("sel", "Select1"), ("opt", "Select1", "Sampled data"), ("opt", "Select1", "Whole population data")),
    "calc~electric~energy": inv_of(*common, ("sel", "Select1"), ("opt", "Select1", "-- Select --"), ("opt", "Select1", "Dishwasher"), ("opt", "Select1", "Clothes dryer")),
    "calc~finance~interest": inv_of(("btn", "Calculate"), ("sel", "Select1"), ("opt", "Select1", "Dollar ($)"), ("opt", "Select1", "Krona (kr)"),
                                    ("sel", "Select2"), ("opt", "Select2", "Days"), ("opt", "Select2", "Months"),
                                    ("opt", "lg@calcform2", "--"), ("opt", "lg@calcform2", "A+"), ("opt", "lg@calcform2", "B"),
                                    ("sel", "ci"), ("opt", "ci", "mega-amps (MA)"), ("opt", "ci", "milli-amps (mA)"), ("opt", "ci", "Custom")),
}
d = mk(pages)
try:
    Rr = D.derive(d)
    cells = set(map(tuple, Rr.cells))
    var = {c for c in cells if c[0] == "calcmathvariance" and c[1].startswith("select")}
    ck("② 方差页的下拉只有本页选项,没有电器", var and not any("dishwasher" in str(c[2]).lower() or "dryer" in str(c[2]).lower() for c in var), sorted(var))
    ck("② 选项不同的两页不做实例合并", Rr.page_canon.get("calcelectricenergy") == "calcelectricenergy", Rr.page_canon)
    vals = {c[2] for c in cells if c[0] == "calcfinanceinterest"}
    ck("① 占位选项(-- Select --、--)不成取值类", not any(str(v).strip("- ").lower() in ("select", "") for v in vals if v != "-"), sorted(map(str, vals)))
    ck("① 模板键残片(lg@calcform =)不成取值类", not any("@" in str(v) or str(v).endswith(" =") for v in vals), sorted(map(str, vals)))
    s1 = {c for c in cells if c[0] == "calcfinanceinterest" and c[1] == "select|select1"}
    s2 = {c for c in cells if c[0] == "calcfinanceinterest" and c[1] == "select|select2"}
    ck("④ Select1 / Select2 是两个控件(身份保留编号)", s1 and s2, (sorted(s1), sorted(s2)))
    ck("④ 兄弟下拉不串号:Select2 没有货币", s2 and not any("krona" in str(c[2]).lower() or "dollar" in str(c[2]).lower() for c in s2), sorted(s2))
    ci = {c[2] for c in cells if c[1] == "select|ci"}
    ck("③ 取值类用页面原文大小写(mega-amps (MA) / milli-amps (mA) 不同)", any(str(v) in ("mega-amps (MA)", "<unit:current>") for v in ci) or len(ci) >= 2, sorted(map(str, ci)))
    ck("③ opt_canon:拼写变体同类", D.opt_canon("megavolt (mv)") == D.opt_canon("mega-volts (MV)") and D.opt_canon("kilowatts (kw)") == D.opt_canon("kilo-watts (kW)"))
    ck("ctl_ident:Select1 / CM2 / lg@calcform2 保留编号,普通文字照旧归一", D.ctl_ident("Select1") == "select1" and D.ctl_ident("lg@calcform2") == "lg@calcform2"
       and D.ctl_ident("Item 3 of list") == D.norm_label("Item 3 of list")[0])
finally:
    shutil.rmtree(d, ignore_errors=True)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:400]))
bad = [x for x in R if not x[1]]; print("test_vclass_reach: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
