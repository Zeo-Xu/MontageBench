#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.dont_write_bytecode = True
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(T, "lib"), os.path.join(T, "heldout")]
import units as U, heldout_common as HC, fields_map as FM  # noqa
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
S = lambda op, **a: {"op": op, "args": a}
K = {("check", "id"): {"enum"}, ("check", "on"): {"enum"}, ("select", "value"): {"enum"}, ("select", "id"): {"enum"}, ("select", "field"): {"enum"},
     ("set_hex", "field"): {"enum"}, ("set_hex", "id"): {"enum"}, ("set_hex", "value"): {"free"}, ("eyedrop", "field"): {"enum"}, ("eyedrop", "at"): {"enum"},
     ("sleep", "ms"): {"enum"}, ("click_button", "label"): {"enum"}, ("fav", "index"): {"enum"}, ("type_text", "text"): {"free"}}

ck("身份:id 优先", U.ident({"id": "a", "field": "b", "label": "c"}), "a")
ck("身份:field 排在 label 前", U.ident({"field": "bg", "label": "Background"}), "bg")
ck("身份:空串 / None / bool / dict 不当身份", U.ident({"id": "", "field": None, "label": True, "mode": {"x": 1}, "item": "it"}), "it")
ck("控件格:set_hex(field=bg) = set_hex(id=bg)", (U.control_cell(S("set_hex", field="bg", value="fff")), U.control_cell(S("set_hex", id="bg"))), ("set_hex:bg", "set_hex:bg"))
ck("控件格:只有 op", U.control_cell(S("copy")), "copy")
ck("用到层:下拉 = 控件格 + 选项格", U.used_cells(S("select", field="sep", value="Comma")), ["select:sep", "select:sep=Comma"])
ck("用到层:没有 select:None / op:field 别名", U.used_cells(S("select", value="Comma")), ["select", "select=Comma"])
ck("用到层:开关取值不拆", U.used_cells(S("check", id="formatJs", on="toggle")), ["check:formatJs"])
ck("用到层:非下拉 op 不带取值类", U.used_cells(S("eyedrop", field="bg", at="page")), ["eyedrop:bg"])
cat_pg = {"controls": ["select:sep", "copy", "home"], "ops": {"select": {"args": {"value@sep": {"kind": "enum", "seen": ["Comma", "Tab", True, ""]}}}}}
ck("catalog 格:controls + 选项(去 drop、去开关 / 空)", U.catalog_cells(cat_pg, drop={"home"}), ["select:sep", "copy", "select:sep=Comma", "select:sep=Tab"])
ck("catalog ↔ 步骤同一把函数", set(U.used_cells(S("select", field="sep", value="Tab"))) <= set(U.catalog_cells(cat_pg)), True)
cells = {U.measured_cell(S("check", id="formatJs", on=v), K) for v in ("toggle", True, False, "true", "off", "Toggle")}
ck("测到层:toggle / true / false / off 同一单位", cells, {"check:formatJs"})
ck("测到层:id=bg 与 field=bg 同一单位(统一为同一单位)", {U.measured_cell(S("set_hex", id="bg", value="1"), K), U.measured_cell(S("set_hex", field="bg", value="2"), K)}, {"set_hex:bg"})
ck("测到层:其余 enum 参数进取值类", U.measured_cell(S("eyedrop", field="bg", at="page"), K), "eyedrop:bg=at=page")
ck("测到层:下拉单个 value 写裸值", U.measured_cell(S("select", id="sep", value="Comma"), K), "select:sep=Comma")
ck("测到层:没有身份只有 enum", U.measured_cell(S("sleep", ms=300), K), "sleep=ms=300")
ck("测到层:free 参数不进", U.measured_cell(S("type_text", text="hello"), K), "type_text")
ck("测到层:free_args 覆盖", U.measured_cell(S("fav", index=5), K, {"fav": ["index"]}), "fav")
ck("测到层:非开关 enum 取值照旧拆", U.measured_cell(S("select", value="toggle-case"), K), "select=toggle-case")
ck("测到层 coarse = 用到层控件格", U.coarse(U.measured_cell(S("eyedrop", field="bg", at="page"), K)), "eyedrop:bg")
ck("测到层 coarse:下拉保留选项", U.coarse(U.measured_cell(S("select", id="sep", value="Comma"), K)), "select:sep=Comma")
c = U.cell_str("select", "a:b=c", "x,y")
ck("转义:只转义身份里的 =;单个取值原样", (c, U.parse_cell(c)[:2], U.parse_cell(c)[2], U.cell_str("click", "2%")), ("select:a:b%3Dc=x,y", ("select", "a:b=c"), "x,y", "click:2%"))
ck("键:page::cell 拆分 + 兼容旧 page/cell", (U.parse_key("p::select:sep=Comma"), U.parse_key("p/copy")), (("p", "select:sep=Comma"), ("p", "copy")))
ck("cell_op", [U.cell_op(x) for x in ("select:sep=Comma", "sleep=ms=300", "live:type_text", "copy")], ["select", "sleep", "live", "copy"])
ck("HC.ctl_key = units.control_cell", HC.ctl_key(S("set_hex", field="bg")), "set_hex:bg")
ck("HC.step_cells = units.used_cells", HC.step_cells(S("select", field="unit", value="cm")), ["select:unit", "select:unit=cm"])
ck("HC.field_alias / select_none_match 退役", (HC.field_alias(S("set_hex", field="bg")), HC.select_none_match({})), (None, False))
ck("HC.page_cells 去 nav", HC.page_cells({"controls": ["home", "copy"]}, {"home_op": "home"}), ["copy"])
F = {"data_args": {"choose": ["label"]}}
ck("data_args:用户数据身份记 <data>", U.control_cell(S("choose", label="Blue"), F), "choose:<data>")
F2 = {"op_controls": {"select": {"status": "confirmed", "idents": {"sep": [["main", "select|separator", "-"]]}},
                      "calculate": {"status": "auto", "cells": [["main", "button|calculate", "-"]]},
                      "copy": {"status": "confirmed", "cells": [["*", "mech|copy", "-"]]},
                      "scroll": {"status": "noncontrol"}},
      "page_alias": {"tool": "main"}}
ck("爬虫层:idents 映射到 页::op:身份(派生页经 page_alias 反查)", U.ctrl_units("main", "select|separator", "-", F2), ["tool::select:sep"])
ck("爬虫层:取值类进下拉键(同时给控件格)", U.ctrl_units("main", "select|separator", "comma", F2), ["tool::select:sep=comma", "tool::select:sep"])
ck("爬虫层:无身份 op", U.ctrl_units("main", "button|calculate", "-", F2), ["tool::calculate"])
ck("爬虫层:* 机制格", U.ctrl_units("main", "mech|copy", "-", F2), ["tool::copy"])
ck("爬虫层:没有映射 → []", U.ctrl_units("main", "button|other", "-", F2), [])
ck("爬虫层:步骤页 slug 对上派生页", U.step_page_of("squarefootage", {}, ["square_footage"]), "square_footage")
cells_ = [("bmi", "input|bmi/height", "-"), ("bmi", "input|bmi/weight", "-"), ("bmi", "select|bmi/height_unit", "-"), ("*", "mech|copy", "-")]
f3 = FM.enrich_fields({"op_controls": {"set_field": {"status": "auto", "cells": [], "rule": "cls=input"}}}, cells_, {"bmi": [S("set_field", field="height", value="1"), S("select", field="height_unit", value="cm")]})
ck("fields_map:身份按词对到控件", (f3["op_controls"]["set_field"]["idents"].get("height"), f3["op_controls"]["select"]["idents"].get("height_unit")),
   ([["bmi", "input|bmi/height", "-"]], [["bmi", "select|bmi/height_unit", "-"]]))
ck("fields_map:建议后 ctrl_units 与步骤键一致", U.ctrl_units("bmi", "input|bmi/height", "-", f3, ["bmi"]), [U.key("bmi", U.control_cell(S("set_field", field="height")))])

bad = sum(1 for x in R if not x[1])
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_units: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
