#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
import test_env  # noqa
import heldout_gate as HG
R = []
def ck(n, got, want=True): R.append((n, got == want, got, want))

CFG = {"reload_op": {"op": "reload", "args": {}}, "lifecycle_ops": {"reload": {"op": "reload"}, "settings_reentry": {"op": "setting_focus_open", "args": {}}}}
st = lambda *ops: [{"op": o, "args": {}} for o in ops]
SEQ1 = st("task_add", "task_add", "ui_settings_open", "ui_settings_tab", "ui_settings_toggle", "ui_close_windows", "ui_settings_open", "ui_settings_tab")
ck("reload_ops_of:reload_op + lifecycle reload", HG.reload_ops_of(CFG), {"reload"})
ck("关设置再重开 → reopen", HG.readback_distance(CFG, SEQ1, 5, 7), "reopen")
ck("重开后再切 tab 读 @8 → reopen", HG.readback_distance(CFG, SEQ1, 5, 8), "reopen")
ck("同会话同页立刻读回(@5)→ None", HG.readback_distance(CFG, SEQ1, 5, 5), None)
ck("只关不开(读在关窗那步)→ None", HG.readback_distance(CFG, SEQ1, 5, 6), None)
ck("中间有 reload → reload", HG.readback_distance(CFG, st("ui_settings_open", "ui_settings_toggle", "reload", "ui_settings_open"), 2, 4), "reload")
ck("reentry op(lifecycle settings_reentry)单步就算重开", HG.readback_distance(CFG, st("setting_focus_value", "setting_focus_open"), 1, 2), "reopen")
ck("开在关之前不算", HG.readback_distance(CFG, st("ui_settings_toggle", "ui_settings_open", "ui_close_windows"), 1, 3), None)
ck("tier_config.setting_readback_reopen=false 只认刷新", HG.readback_distance(dict(CFG, setting_readback_reopen=False), SEQ1, 5, 7), None)
ck("显式登记 close / open 优先(不在登记里的不算)", HG.readback_distance(dict(CFG, setting_readback_reopen={"close": ["hide_panel"], "open": ["show_panel"]}), SEQ1, 5, 7), None)
ck("显式登记命中", HG.readback_distance(dict(CFG, setting_readback_reopen={"close": ["hide_panel"], "open": ["show_panel"]}), st("toggle", "hide_panel", "show_panel"), 1, 3), "reopen")
ck("is_open_op:ui_settings_open 是打开类", HG.is_open_op(CFG, "ui_settings_open"))
ck("is_open_op:ui_settings_toggle 不是", HG.is_open_op(CFG, "ui_settings_toggle"), False)
ck("reopen_source:@7 的改写者是重开步 7 → 真写步 5", HG.reopen_source(CFG, SEQ1, 7, {"ui_settings_toggle"}), 5)
ck("reopen_source:改写者不是打开类 → None", HG.reopen_source(CFG, SEQ1, 5, {"ui_settings_toggle"}), None)
ck("reopen_source:打开前没有关 → None(首次打开设置)", HG.reopen_source(CFG, SEQ1, 3, {"ui_settings_toggle"}), None)
ck("reopen_source:关之前不是设置写步 → None", HG.reopen_source(CFG, st("task_add", "ui_close_windows", "ui_settings_open"), 3, {"ui_settings_toggle"}), None)


class Ctx:
    def __init__(self, tc): self.tc = tc; self.app = "/nonexistent"

V = HG.QualityAuditor.__new__(HG.QualityAuditor)
V.ctx = Ctx(CFG); V.tc = CFG; V.app = "/nonexistent"; V.setting_ops = {"select", "check", "ui_settings_toggle"}; V.setting_fields = set()
t = {"id": "S001", "clean_steps": SEQ1}
ck("QualityAuditor.setting_readback: 同页立刻读回(@5,writer 5)→ True", V.setting_readback(t, {"path": "ui_settings_checks/OptionCheckBox", "writer": 5, "at": 5}))
ck("QualityAuditor.setting_readback: 重开后读回(@7,writer 5)→ False(算效果断言)", V.setting_readback(t, {"path": "ui_settings_checks/OptionCheckBox", "writer": 5, "at": 7}), False)
ck("QualityAuditor.setting_readback: 改写者是重开步(writer 7)→ False", V.setting_readback(t, {"path": "ui_settings_checks/OptionCheckBox", "writer": 7, "at": 7}), False)
ck("QualityAuditor.setting_readback: 非设置字段照旧 False", V.setting_readback(t, {"path": "task_titles", "writer": 1, "at": 7}), False)

for n, ok, got, want in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  got=%r want=%r" % (got, want)))
bad = [x for x in R if not x[1]]; print("test_setting_readback_reopen: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
