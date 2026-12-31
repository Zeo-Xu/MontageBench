#!/usr/bin/env python3
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "deps")]; sys.dont_write_bytecode = True
import ui_diff as UD
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
UI = {"location_fields": ["heading", "page", "location", "url", "route"]}
hub = UD.ui_config(tc={"form": "tool_hub", "deps_cfg": {"ui_diff": UI}})
web = UD.ui_config(tc={"form": "web", "deps_cfg": {"ui_diff": UI}})
ck("缺省:tool_hub 开 strict,其余关", hub["location_token_strict"] and not web["location_token_strict"])
W1 = [{"op": "select", "args": {"id": "unit", "value": "Color"}}]
R0 = {"heading": "Length Converter", "in__x": "1"}; R1 = {"heading": "Color conversion", "in__x": "2"}
ck("tool_hub 整页换了 → 算换页", UD.location_moved(["heading", "in__x"], hub, W1, R1, R0) == ["heading"])
ck("tool_hub ui_judge → NP-nav", UD.ui_judge(["heading", "in__x"], hub, "tools/unit/::select", W1, R0, R1)[0] == "NP-nav")
ck("非 tool_hub 照旧(写入值在新标题 → 不算换页)", UD.location_moved(["heading", "in__x"], web, W1, R1, R0) == [])
W2 = [{"op": "select", "args": {"id": "unit1", "value": "Percent"}}]
ck("部分词相同但整页换了 → 算换页", UD.location_moved(["heading"], hub, W2, {"heading": "Percent to decimal conversion"}, {"heading": "Fraction to Decimal Converter"}) == ["heading"])
WR = [{"op": "rename", "args": {"id": "title", "text": "Budget 2026"}}]
ck("改名 → 面包屑一段换成写入值,不算换页", UD.location_moved(["location"], hub, WR, {"location": "Home / Boards / Budget 2026"}, {"location": "Home / Boards / Draft"}) == [])
ck("改名 + 结尾标点也不算换页", UD.location_moved(["heading"], hub, WR, {"heading": "Budget 2026 *"}, {"heading": "Old"}) == [])
ck("同页标题插进写入值(Speed Test → 12 Seconds Speed Test)→ 不算换页",
   UD.location_moved(["heading"], hub, [{"op": "type", "args": {"id": "timer", "text": "12"}}], {"heading": "12 Seconds Speed Test"}, {"heading": "Speed Test"}) == [])
ck("javascript-link → html-link(换了工具页)→ 算换页", UD.location_moved(["heading"], hub, [{"op": "select", "args": {"id": "linksel", "value": "HTML link"}}], {"heading": "HTML link code"}, {"heading": "Javascript link"}) == ["heading"])
ck("旧位置为空(新出现)→ 例外照旧", UD.location_moved(["heading"], hub, WR, {"heading": "Budget 2026"}, {"heading": None}) == [])
ck("不给 R0(旧调用)→ 行为同旧", UD.location_moved(["heading"], hub, W1, {"heading": "Color conversion"}) == [])
ck("写入值不在新位置 → 换页(两种形态一致)", UD.location_moved(["heading"], hub, W1, {"heading": "Area"}, {"heading": "Length"}) == ["heading"] == UD.location_moved(["heading"], web, W1, {"heading": "Area"}, {"heading": "Length"}))
ck("显式关:deps_cfg.ui_diff.location_token_strict=false", not UD.ui_config(tc={"form": "tool_hub", "deps_cfg": {"ui_diff": dict(UI, location_token_strict=False)}})["location_token_strict"])
bad = 0
for n, ok, info in R:
    bad += not ok; print("%-4s %s %s" % ("ok" if ok else "FAIL", n, info))
print("test_location_toolhub: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
