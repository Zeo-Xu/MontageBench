#!/usr/bin/env python3
import sys, os, json, tempfile, collections
import test_env
G = os.path.abspath(sys.argv[1])
sys.path.insert(0, G)
import heldout_common as HC
ok = 0
def check(c, msg):
    global ok
    assert c, msg; ok += 1

on = {}
st_field = {"op": "select", "args": {"field": "fmt", "value": "php"}}
st_id = {"op": "select", "args": {"id": "lang", "value": "js"}}
st_copy = {"op": "copy", "args": {}}
check(HC.step_cells(st_field) == ["select:fmt", "select:fmt=php"], "field 型下拉:身份格 + 选项格(无 None 别名)")
check(HC.step_cells(st_copy) == ["copy"], "其它 op 不变")
HC.set_rules(dict(on, heldout_select_none_match=True)); check("select:None=php" not in HC.step_cells(st_field), "开关键不再读取")
HC.set_rules(on)
cells = {("p1", "copy"), ("p2", "copy"), ("p3", "copy"), ("p1", "open_file"), ("p1", "click_button:Go"), ("p2", "fav")}
TU = HC.tested_units(cells, {}, on)
check(TU["entry"] == {("p1", "open_file")}, "入口格排除")
check(TU["unit_of"][("p1", "copy")] == (HC.MECH, "copy") and TU["mech_k"]["copy"] == 2 and TU["mech_k"]["fav"] == 1, "机制 k = min(2, 页数)")
check(len(TU["live"]) == 3, "单位 = copy 机制 + fav 机制 + p1/click_button:Go")
TU2 = HC.tested_units(cells, {"mech:copy": {}}, on); check((HC.MECH, "copy") not in TU2["live"], "mech:<格名> 豁免")
TU3 = HC.tested_units(cells, {"cell:p1::copy": 1, "cell:p2::copy": 1, "cell:p3::copy": 1}, on); check((HC.MECH, "copy") not in TU3["live"], "逐页全豁免 → 机制豁免")
TU4 = HC.tested_units(cells, {}, dict(on, heldout_entry_ops=[], heldout_mechanism_ops=[])); check(TU4["live"] == cells and not TU4["entry"], "两个开关都关 = 页×格口径")
if True:
    import rules as R
    d = tempfile.mkdtemp(prefix="covfix_ut_")
    os.makedirs(d + "/logs"); os.makedirs(d + "/tasks"); os.makedirs(d + "/exploration/heldout")
    json.dump([], open(d + "/tasks/ledger.json", "w")); json.dump({"pages": {"p1": {"enter": [{"op": "nav"}], "controls": ["copy", "click_button:Go"]}}}, open(d + "/exploration/heldout/catalog.json", "w"))
    def cand(i, logic_on_go, why):
        return {"task": {"id": "C%d" % i, "clean_steps": [{"op": "nav"}, {"op": "click_button", "args": {"label": "Go"}}, {"op": "copy"}], "step_pages": ["p1", "p1", "p1"],
                         "logic_points_declared": ["C"], "logic_spec": [{"point": "C", "steps": [1] if logic_on_go else [2]}]}, "why": [why], "by": "heldout_check:pre"}
    drops = [cand(1, True, "复杂度门: x"), cand(2, True, "复杂度门: x"), cand(3, True, "not_run_deprioritized"), cand(4, False, "复杂度门: x"), cand(5, True, "复杂度门: x"),
             cand(6, True, "original probe:run0:op_errors:[{'err': 'ctrl not found: button Go'}]"), cand(7, True, "control-not-found: Go"), cand(8, True, "GT missing: out")]
    json.dump(drops, open(d + "/logs/heldout_dropped.json", "w"))
    W = {"cell:p1/click_button:Go": {"reason": "原站做不到:点 Go 之后输出不确定,三次以上真实尝试均未签收 xxxxxxxx", "author": "a", "reviewer": "b", "attempts": [{"ids": ["C1"]}, {"ids": ["C2"]}, {"ids": ["C3"]}, {"ids": ["C4"]}]},
         "cell:p1/copy": {"reason": "这个格的候选都没能签收逻辑点,真实尝试见 attempts 列表 xxxxxxxx", "author": "a", "reviewer": "b", "attempts": [{"ids": ["C4"]}, {"ids": ["C1"]}, {"ids": ["C2"]}]},
         "page:p1": {"reason": "驱动已修复仍做不到:该页控件在原站上找不到,三次尝试都失败 xxxxxxxx", "author": "a", "reviewer": "b", "attempts": [{"ids": ["C6"]}, {"ids": ["C7"]}, {"ids": ["C8"]}]},
         }
    json.dump(W, open(d + "/logs/heldout_quota_waiver.json", "w"), ensure_ascii=False)
    iss = R.waiver_issues(R.load(d, {})); txt = "\n".join(iss)
    check("cell:p1/click_button:Go:[waiver_real_attempts_lt_min] 逻辑点落在该键上、且真跑过的尝试 2 < 3" in txt, "C3 没跑、C4 只路过 → 2 次真实尝试")
    check("cell:p1/copy:[waiver_reason_no_category]" in txt, "理由没写类别")
    check("cell:p1/copy:[waiver_real_attempts_lt_min]" in txt, "copy 格:C1/C2 逻辑点落在 Go 上,C4 落在 copy 上 → 1 次")
    check("page:p1:[waiver_driver_only]" not in txt, "类别写了驱动已修复 → 不报 driver_only")
    W["page:p1"]["reason"] = "原站做不到:该页控件在原站上找不到,三次尝试都失败 xxxxxxxx"; json.dump(W, open(d + "/logs/heldout_quota_waiver.json", "w"), ensure_ascii=False)
    check("page:p1:[waiver_driver_only]" in "\n".join(R.waiver_issues(R.load(d, {}))), "全是驱动类失败 → driver_only")
    iss0 = R.waiver_issues(R.load(d, {"waiver_strict": False}))
    check(not any("[waiver_" in x for x in iss0), "waiver_strict=false 关闭严格豁免校验")
    import shutil; shutil.rmtree(d, ignore_errors=True)
print("test_cov_fix: %d checks OK (%s)" % (ok, G))
