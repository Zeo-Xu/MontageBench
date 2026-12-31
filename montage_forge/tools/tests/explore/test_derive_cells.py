#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys, tempfile
T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(T, "explore"), os.path.join(T, "lib")]
import derive_cells as D  # noqa: E402
import units as UK  # noqa: E402
import cell_fallback as F  # noqa: E402

N = [0, 0]


def ok(cond, name):
    N[0 if cond else 1] += 1
    print(("PASS " if cond else "FAIL ") + name)


g = D._group_select_values
vcs, how, vm = g("currency", "", ["USD", "EUR", "GBP", "JPY", "CNY", "Other"], None, 20)
ok(vcs == ["<enum>", "other"] and how == "select:homo_currency", "货币同质合并 + Other 单列")
vcs, how, _ = g("purchase-order-template · currency", "", ["US Dollar", "Euro"] + ["cur%d" % i for i in range(177)], None, 20, page="purchaseordertemplate")
ok(vcs == ["<enum>"], "去页面前缀:order 不再命中 MODE_RE(%s)" % how)
ok(D.strip_page_prefix("purchase-order-template · currency") == "currency", "strip_page_prefix 分隔符")
ok(D.strip_page_prefix("code formatter indent", page="codeformatter") == "indent", "strip_page_prefix 页名词")
vcs, how, _ = g("source language", "", ["Auto-detect", "English", "French", "German", "Spanish", "Japanese"], None, 20)
ok(vcs == ["auto-detect", "<enum>"] or set(vcs) == {"auto-detect", "<enum>"}, "自然语言同质 + Auto-detect 单列")
vcs, how, _ = g("time zone", "", ["America/New_York", "Europe/London", "Asia/Tokyo", "UTC"], None, 20)
ok(vcs == ["<enum>"], "时区同质")
vcs, how, _ = g("font", "", ["Arial", "Helvetica", "Georgia", "Verdana"], None, 20)
ok(vcs == ["<enum>"], "字体同质")
langs = ["javascript", "python", "java", "c++", "go", "rust", "ruby", "php", "perl", "swift", "kotlin", "scala", "sql", "html", "css", "xml",
         "json", "yaml", "markdown", "bash", "lua", "r", "dart", "haskell", "elixir", "erlang", "clojure", "groovy", "pascal", "fortran", "cobol", "julia"]
vcs, how, _ = g("language", "", langs, None, 20)
ok(len(vcs) == len(langs), "编程语言 32 种全保留(不截断成 <enum>)")
vcs, how, _ = g("output format", "", ["csv", "xml", "pdf", "json"], None, 20)
ok(sorted(vcs) == ["csv", "json", "pdf", "xml"], "3 字母格式名不误判成货币")
vcs, how, vm = g("from unit", "", ["meter", "km", "inch", "feet", "kg", "pound", "celsius", "fahrenheit", "frobnicate"], None, 20)
ok(set(vcs) == {"<unit:length>", "<unit:mass>", "celsius", "fahrenheit", "frobnicate"} and how == "select:unit_quantity", "单位按物理量合并、温度单列、未知保留")
vcs, how, _ = g("year", "", ["-- select --", "2020", "2021", "2022"], None, 20)
ok(vcs == ["<enum>"], "数字型 + 占位项不算取值")
vcs, how, _ = g("charset mode", "", ["iso-8859-1", "iso-8859-2", "iso-8859-9", "koi8-r"], None, 20)
ok(len(vcs) <= 2, "字符集同质/同族合并(%s)" % vcs)


def _w(n):
    out = ""
    n += 26
    while n:
        out = chr(97 + n % 26) + out; n //= 26
    return "w" + out


def mk_app(n_pages=30, per_page=40, sel_opts=None):
    d = tempfile.mkdtemp(prefix="mf_dc_")
    rd = os.path.join(d, "exploration", "runs"); os.makedirs(rd)
    for i in range(n_pages):
        inv = {}
        for j in range(per_page):
            inv["input|field%d_%d|input" % (j, i)] = {"role": "input", "name": "%s %s" % (_w(i), _w(j + 7)), "kind": "input",
                                                          "attrs": {"id": "f%d" % j}}
        if sel_opts:
            inv["select|Language|select"] = {"role": "select", "name": "Language", "kind": "select", "attrs": {"options": sel_opts}}
        meta = {"cell": "tool%02d__E1_P0" % i, "inventory": inv, "rounds": [{"inv_norm_keys": list(inv)}, {"inv_norm_keys": list(inv)}]}
        json.dump(meta, open(os.path.join(rd, "tool%02d__E1_P0.meta.json" % i), "w"))
        open(os.path.join(rd, "tool%02d__E1_P0.jsonl" % i), "w").close()
    return d


d = mk_app(n_pages=3, per_page=5, sel_opts=langs)
R = D.derive(d)
ok(len(R.warn_select_over30) >= 1 and all(w["n_classes"] == 32 for w in R.warn_select_over30), "分组后 >30 类只提醒(warn_select_over30)")
d2 = mk_app(n_pages=3, per_page=5, sel_opts=["USD", "EUR", "GBP", "JPY"])
R2 = D.derive(d2)
ok(any(v["map"].get("USD") == "<enum>" for v in R2.value_classes.values()), "同质合并登记 value_classes(<页>::select|<标签>;键用页面原文 USD,步骤里选的就是原文)")
d3 = mk_app(n_pages=30, per_page=40)
R3 = D.derive(d3)
n0 = len(R3.cells)
D.apply_cap(R3, 300, must_pages=["tool29"])
ok(n0 > 300 and R3.capped and len(R3.cells) <= 300 and "tool29" in R3.capped["sampled_pages"], "上限分层抽页:≤cap、must 页必选(%d→%d)" % (n0, len(R3.cells)))
pages = {}
for c in R3.cells:
    pages[c[0]] = pages.get(c[0], 0) + 1
full = {}
for c in R3.cells_all:
    full[c[0]] = full.get(c[0], 0) + 1
ok(all(pages[p] == full[p] for p in pages), "不截断单页:选中页的格全量保留")
ok(set(R3.capped["sampled_pages"]) | set(R3.capped["out_pages"]) == {p for p in full if p != "*"}, "抽中 + 范围外 = 全部页")
R4 = D.derive(d3); D.apply_cap(R4, 300, must_pages=["tool29"])
ok(R4.capped["sampled_pages"] == R3.capped["sampled_pages"], "抽页可复现(同 seed)")
D.apply_cap(R4, 10**6)
ok(R4.capped is None, "未超线不封顶")
pg = R2.cells[0][0]
fj = {"op_controls": {"select": {"status": "confirmed", "idents": {"lang": [[pg, "select|language", "<enum>"]]}}}}
um = D.unit_map(R2, fj)
hit = [v for k, v in um.items() if json.loads(k)[1] == "select|language"]
ok(hit and UK.key(pg, "select:lang") in hit[0], "爬虫格 → units 键(ctrl_units)")
doc = D.cells_doc(R2, app=d2, fields=fj)
ok(all(k in doc for k in ("cells", "units", "dropped", "merged", "n_cells", "capped", "value_classes", "warn_select_over30")), "cells_a3.json 键齐(SCHEMAS §7.2)")
cnt = F.step_keys([{"clean_steps": [{"op": "select", "args": {"id": "lang", "value": "python"}}, {"op": "set", "args": {"field": "n1", "value": "3"}}]}])
ok(set(cnt) == {"select:lang", "select:lang=python", "set:n1"}, "cell_fallback 步骤键走 units(%s)" % sorted(cnt))
ok(D.slug("Ab-C 1") == UK.slug("Ab-C 1"), "slug 委托 units")
print("passed %d / failed %d" % tuple(N))
sys.exit(1 if N[1] else 0)
