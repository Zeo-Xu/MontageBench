#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, subprocess, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(T))
for d in ("lib", "gates"): sys.path.insert(0, os.path.join(TOOLS, d))
sys.dont_write_bytecode = True
import frames_check as FC
R = []
def ck(n, got, want): R.append((n, got == want, got, want))

DEC = "standards/POLICY.md"
tmp = tempfile.mkdtemp(prefix="mf_fdz_")
app = os.path.join(tmp, "app"); os.makedirs(os.path.join(app, "logs")); os.makedirs(os.path.join(app, "oracle_generation", "frames"))
def wj(rel, o):
    with open(os.path.join(app, rel), "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False)
tc = {"showcase": {"frames_dead_zone_ok": {"ops": ["setting_focus_value", "ui_settings_tab:Appearance"], "max_dead_s": 40, "decision": DEC}}}
wj("tier_config.json", tc)
with open(os.path.join(app, "logs", "op_timing.jsonl"), "w") as f:
    for r in ({"t": "x", "task": "S1", "op": "setting_focus_value", "dt": 14.3, "tree": 7}, {"t": "y", "task": "S1", "op": "ui_settings_tab", "dt": 3.8, "tree": 1},
              {"t": "z", "task": "S2", "op": "setting_focus_value", "dt": 1.0, "tree": 0}, {"t": "w", "task": "S9", "op": "setting_focus_value", "dt": 15, "tree": 7}):
        f.write(json.dumps(r) + "\n")

ck("_app_of_keep", FC._app_of_keep(os.path.join(app, "oracle_generation", "frames", "S1")), (app, "S1"))
ck("_app_of_keep 不是 app 目录 → None", FC._app_of_keep(os.path.join(tmp, "x", "y", "z", "S1"))[0], None)
cfg = FC.load_dead_zone_ok(app, "S1")
ck("load:只取本题 timing", [r["op"] for r in cfg["timing"]], ["setting_focus_value", "ui_settings_tab"])
ck("load:没登记 → None", FC.load_dead_zone_ok(tmp, "S1"), None)

SFV = {"op": "setting_focus_value", "args": {"id": "DurationText", "value": 30}}
wv, why = FC.dead_zone_waiver(cfg, SFV, 20.0)
ck("op 在清单 + 死区 ≤40 + 有读树记录 → 放行", (bool(wv), why), (True, None))
ck("放行记录带 timing", (wv["timing"]["dt"], wv["timing"]["tree"], wv["entry"]), (14.3, 7, "setting_focus_value"))
ck("死区 > max_dead_s → 不放行", FC.dead_zone_waiver(cfg, SFV, 41.0)[0], None)
ck("op 不在清单 → 不放行", FC.dead_zone_waiver(cfg, {"op": "schedule_open", "args": {}}, 10.0)[1], "op 不在例外清单")
ck("身份:Appearance 放行", bool(FC.dead_zone_waiver(cfg, {"op": "ui_settings_tab", "args": {"item": "Appearance"}}, 14.0)[0]), True)
ck("身份:More 不放行", FC.dead_zone_waiver(cfg, {"op": "ui_settings_tab", "args": {"item": "More"}}, 9.0)[1], "op 不在例外清单")
cfg2 = FC.load_dead_zone_ok(app, "S2")
ck("tree = 0 → 不放行", "读树记录" in (FC.dead_zone_waiver(cfg2, SFV, 12.0)[1] or ""), True)
ck("别的题的记录不算", FC.dead_zone_waiver(FC.load_dead_zone_ok(app, "S3"), SFV, 12.0)[0], None)
bad = dict(cfg, decision="standards/不存在的决定.md")
ck("decision 文件不存在 → 不放行", "decision" in (FC.dead_zone_waiver(bad, SFV, 12.0)[1] or ""), True)
ck("decision 不在 standards/ → 不放行", FC.dead_zone_waiver(dict(cfg, decision="/etc/passwd"), SFV, 12.0)[0], None)
cov = dict(cfg, require_dt_cover=True)
ck("require_dt_cover:dt 14.3 覆盖 18(-2×2.5)", bool(FC.dead_zone_waiver(cov, SFV, 18.0)[0]), True)
ck("require_dt_cover:dt 3.8 不覆盖 14", FC.dead_zone_waiver(cov, {"op": "ui_settings_tab", "args": {"item": "Appearance"}}, 14.0)[0], None)
ck("cfg None → 未登记", FC.dead_zone_waiver(None, SFV, 12.0), (None, "未登记"))

def have(x): return shutil.which(x) is not None
if have("ffmpeg") and have("ffprobe"):
    try:
        from PIL import Image; import random
        random.seed(1); im = Image.new("RGB", (320, 180))
        im.putdata([(random.randrange(256), random.randrange(256), random.randrange(256)) for _ in range(320 * 180)])
        png = os.path.join(tmp, "n.png"); im.save(png); mp4 = os.path.join(tmp, "v.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-t", "30", "-r", "5", "-pix_fmt", "yuv420p", mp4], check=True)
        t0 = 1000.0
        states = [{"_t": t0 + 0.5}, {"_t": t0 + 2.0}, {"_t": t0 + 22.0}, {"_t": t0 + 23.0}]
        steps = [{"op": "ui_settings_open", "args": {}}, SFV, {"op": "ui_close_windows", "args": {}}]
        kd = os.path.join(app, "oracle_generation", "frames", "S1")
        r_old = FC.check(mp4, states, t0, keep_dir=kd, steps=steps, dead_zone_ok=None)
        ck("集成:无例外 → 死区 FAIL", any("死区" in w for w in r_old["why"]), True)
        r_auto = FC.check(mp4, states, t0, keep_dir=kd, steps=steps)
        ck("集成:auto 从 keep_dir 读 tier_config → 死区放行", (any("死区" in w for w in r_auto["why"]), [x["step"] for x in r_auto.get("dead_zone_waived") or []]), (False, [2]))
        ck("集成:放行写进 warn", any("frames_dead_zone_ok" in w for w in r_auto["warn"]), True)
        r_exp = FC.check(mp4, states, t0, keep_dir=os.path.join(tmp, "elsewhere"), steps=steps, dead_zone_ok=FC.load_dead_zone_ok(app, "S1"))
        ck("集成:显式传参(keep_dir 推不出 app)→ 放行", any("死区" in w for w in r_exp["why"]), False)
        r_no = FC.check(mp4, states, t0, keep_dir=os.path.join(tmp, "elsewhere2"), steps=steps)
        ck("集成:auto 推不出 app → 不放行", any("死区" in w for w in r_no["why"]), True)
        steps2 = [{"op": "ui_settings_open", "args": {}}, {"op": "schedule_open", "args": {}}, {"op": "ui_close_windows", "args": {}}]
        r_other = FC.check(mp4, states, t0, keep_dir=kd, steps=steps2)
        ck("集成:别的 op 的死区照拦,记 denied", (any("死区" in w for w in r_other["why"]), [x["why"] for x in r_other.get("dead_zone_denied") or []]), (True, ["op 不在例外清单"]))
    except Exception as e:
        ck("集成段异常 %r" % (e,), False, True)
else:
    print("skip 集成段(没有 ffmpeg)")

shutil.rmtree(tmp, ignore_errors=True)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_frames_deadzone: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
