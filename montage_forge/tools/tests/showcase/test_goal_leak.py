#!/usr/bin/env python3
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "heldout", "gates", "showcase")]; sys.dont_write_bytecode = True
import sc_common as SC
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


def task(obj, steps, asserts):
    return {"id": "S1", "objective": obj, "clean_steps": steps,
            "tests": [{"id": "r%d" % i, "rt": "valid", "logic": [dict(kind="value", op="eq", at=len(steps), **a)]} for i, a in enumerate(asserts)]}


def leaks(t): return [e for e in SC.lint(t, {}) if e.startswith("leak:")]


TYPE = lambda i, v: {"op": "type", "args": {"id": i, "text": v}}
CLICK = lambda i: {"op": "click", "args": {"id": i}}
OPEN = lambda p: {"op": "open", "args": {"page": p}}
ck("键入值 / 输入回显(本金 8000 键入后断言输入框 = 8000)不判", not leaks(task("改成本金 8000 重新算", [OPEN("calc/fin"), TYPE("pv", "8000"), CLICK("calculate")], [{"path": "in__pv", "value": 8000}])))
ck("往返核对(先算出电流,反推功率回到 2200,2200 是键入值)不判", not leaks(task("2200 W 的烤箱:先算电流,再反推能否回到 2200 W",
   [OPEN("w2a"), TYPE("w", "2200"), CLICK("calculate"), CLICK("swap"), TYPE("i", "10"), CLICK("calculate")], [{"path": "out__y", "value": "2200"}])))
ck("子串误匹配(2000 ⊂ 7200000、230 ⊂ 2300)不判", not leaks(task("换算 7200000 焦耳;第二台 2300 VA", [OPEN("e"), TYPE("j", "7200000"), CLICK("convert")],
   [{"path": "in__wh", "value": 2000}, {"path": "in__v2", "value": 230}])))
ck("按键表达式(3 . 5 → 3.5;5 0 % → 50%)不判", not leaks(task("单价 3.5 元买 4 件;再算 50% 加 1", [OPEN("calc"), CLICK("3"), CLICK("dpbtn"), CLICK("5"), CLICK("button@calcform5"),
   CLICK("4"), CLICK("enterbtn"), CLICK("5"), CLICK("0"), CLICK("pct")], [{"path": "in__calctxt", "value": "3.5"}, {"path": "in__calctxt", "value": "50%"}])))
ck("页面主题词(code/linux/gcc 的 gcc)不判", not leaks(task("弄清 GCC 编译不同语言时的编译器", [OPEN("code/linux/gcc"), {"op": "select", "args": {"id": "CM0", "value": "C++"}}],
   [{"path": "in__T1", "value": "gcc"}])))
ck("正例:算出来的结果(没键入)整词出现在目的句 → 判泄题", leaks(task("把 7/16 换成小数,结果应该是 0.4375", [OPEN("f2d"), TYPE("n", "7"), TYPE("d", "16"), CLICK("convert")],
   [{"path": "out__y", "value": "0.4375"}])), )
ck("正例:状态名期望值整词出现(没在步骤参数里)→ 判泄题", leaks(task("把任务改完后确认状态变成 Completed", [OPEN("main"), CLICK("status")], [{"path": "taskStatus", "value": "Completed"}])))
ck("正例:键入值的一部分不算输入(键入 12,结果 144 出现在目的句)→ 判泄题", leaks(task("算 12 的平方,应得 144", [OPEN("calc"), TYPE("x", "12"), CLICK("sq")], [{"path": "out__y", "value": 144}])))
ck("字段键 / op 名的泄题检查不变", leaks(task("调用 set_status_now 改状态", [OPEN("main"), {"op": "set_status_now", "args": {}}], [{"path": "taskStatus", "value": "Done"}])))
PASTE = lambda txt: {"op": "paste_table", "args": {"text": txt}}
TAB = "Plot\tSpecies\tCount\nNorth\tBirch\t17\nSouth\tPine\t9"
ck("粘贴表格按制表符 / 换行拆词:North / Birch / Count 出现在目的句不判",
   not leaks(task("样地表(制表符分隔):Plot/Species/Count;North/Birch/17;South/Pine/9,贴进来后删掉 Birch 那格,确认 North 与 Count 还在",
                  [OPEN("main"), PASTE(TAB), CLICK("cut")], [{"path": "cells/2:1", "value": "North"}, {"path": "cells/2:2", "value": "Birch"}, {"path": "cells/1:3", "value": "Count"}])))
ck("粘贴里的小数 71.25 / 月份 Mar 不判", not leaks(task("收支表:Month/Sales/Cost;Jan/420/83.5;Feb/380/71.25;Mar/515/90,排序后 Mar 在最前,71.25 不变",
   [OPEN("md"), PASTE("Month\tSales\tCost\nJan\t420\t83.5\nFeb\t380\t71.25\nMar\t515\t90"), CLICK("sort")], [{"path": "c", "value": "71.25"}, {"path": "c2", "value": "Mar"}])))
ck("导入类参数(CSV 文件)再按逗号拆:Apple / Qty 不判", not leaks(task("库存清单(CSV):Item,Qty / Apple,3 / Pear,5 导入后确认 Apple 和 Qty",
   [OPEN("html"), {"op": "choose_csv_file", "args": {"text": "Item,Qty\nApple,3\nPear,5\n"}}, CLICK("submit")], [{"path": "c", "value": "Apple"}, {"path": "c2", "value": "Qty"}])))
ck("键入值紧跟标点(Washers,)不判", not leaks(task("在第一条记录填上 Washers,最后把 CSV 结果复制给我", [OPEN("csv"), {"op": "edit_cell", "args": {"row": 2, "column": 1, "text": "Washers"}}, CLICK("copy")],
   [{"path": "outputLines/2", "value": "Washers,"}])))
ck("键入值的空白分隔词段(North Field; ⊂ North Field; A)不判", not leaks(task("改成全称 North Field; A,贴回后第一格是 North Field;",
   [OPEN("csv"), {"op": "edit_cell", "args": {"row": 2, "column": 1, "text": "North Field; A"}}, CLICK("ok")], [{"path": "cells/2:1", "value": "North Field;"}])))
ck("追加键入的拼接结果(Plot + \" ID\" = Plot ID)不判", not leaks(task("把表头 Plot 改成 Plot ID",
   [OPEN("html"), PASTE(TAB), {"op": "append_cell", "args": {"row": 1, "column": 1, "text": " ID"}}], [{"path": "cells/1:1", "value": "Plot ID"}])))
ck("导入框键入后退格删掉末尾花括号:期望值 = 键入值去尾部标点不判", not leaks(task("照草稿填 \\begin{tabular}{ll}\nA & B\n\\end{tabular}} 再退格",
   [OPEN("latex"), {"op": "set_field", "args": {"field": "import_latex_pasted", "text": "\\begin{tabular}{ll}\nA & B\n\\end{tabular}}"}}, {"op": "key", "args": {"key": "backspace"}}],
   [{"path": "dlg", "value": "\\begin{tabular}{ll}\nA & B\n\\end{tabular}"}])))
ck("正例:粘贴数据算出来的合计 126 整词出现在目的句 → 仍判泄题", leaks(task("样地表 North/Birch/117;South/Pine/9,合计应为 126", [OPEN("main"), PASTE(TAB), CLICK("sum")],
   [{"path": "out__sum", "value": "126"}])))
ck("正例:键入 Washer、期望 Washers(不是键入值的词段)→ 仍判泄题", leaks(task("填 Washer 后系统会改成 Washers", [OPEN("csv"), {"op": "edit_cell", "args": {"row": 2, "column": 1, "text": "Washer"}}],
   [{"path": "cells/2:1", "value": "Washers"}])))
ck("正例:非导入类单行键入不按逗号拆(键入 \"a,b\" 不让 Total 之类漏网)", leaks(task("输入 x,y 后结果显示 Total", [OPEN("m"), TYPE("q", "x,y"), CLICK("go")], [{"path": "out", "value": "Total"}])))
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_goal_leak: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
