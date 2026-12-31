#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, shutil, subprocess, sys, tempfile
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(T, "lib"), os.path.join(T, "gates")]
sys.dont_write_bytecode = True
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
tmp = tempfile.mkdtemp(prefix="ovw_"); os.environ["MONTAGE_OVERRIDE_APPROVALS"] = os.path.join(tmp, "ctl")
import overrides as OV, env_preflight as EP  # noqa
try:
    app = os.path.join(tmp, "demoapp"); os.makedirs(os.path.join(app, "app_tools")); os.makedirs(os.path.join(app, "tasks"))
    json.dump([], open(os.path.join(app, "tasks", "ledger.json"), "w"))
    json.dump({"heldout_enabled": True, "form": "toolsite", "record_screen": "1280x800", "reload_op": {"op": "reload"},
               "wait_stable": {"timed_writers": [{"op": "x", "delay_s": 1}]}}, open(os.path.join(app, "tier_config.json"), "w"))
    # ---- env_preflight
    b, w, dl = EP.static_checks(app)
    ck("门A:不再要求 skill_version.json", any("skill_version" in x for x in b), False)
    ck("门A:没有本地修改 → 无 overrides 拦截", any("必须用类" in x for x in b), False)
    open(os.path.join(app, "app_tools", "comparators.py"), "w").write("# 本地临时修\n")
    b, w, dl = EP.static_checks(app)
    ck("门A:必须用类本地修改未批准 → 拦", any("comparators.py" in x and "未经人工复核批准" in x for x in b), True)
    ck("门A:记录当前 skill commit", bool(dl.get("skill_commit")), True)
    # ---- preflight ⓪
    skip = "hcheck,gate,shallow,fields,auxlabel,fidelity,vis,xform,prerun,acceptance"
    run = lambda: subprocess.run([sys.executable, os.path.join(T, "heldout", "preflight.py"), "--app", app, "--skip", skip], capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    r = run(); pf = json.load(open(os.path.join(app, "logs", "heldout", "PREFLIGHT.json")))
    ck("preflight ⓪:未批准 → 退出码 3、⓪ 拦", (r.returncode, pf["rows"][0]["check"].startswith("⓪"), pf["rows"][0]["status"]), (3, True, "拦截"))
    ck("preflight:首屏有共享工具一行", "共享工具: 必须用类有 1 处本地修改" in open(os.path.join(app, "logs", "heldout", "PREFLIGHT.md"), encoding="utf-8").read(), True)
    ck("preflight:拦截时不写 judge_version.json", os.path.exists(os.path.join(app, "logs", "heldout", "judge_version.json")), False)
    os.makedirs(os.path.join(app, "logs"), exist_ok=True)
    json.dump({"comparators.py": {"local_sha": OV.sha256_file(os.path.join(app, "app_tools", "comparators.py")), "by": "会话"}}, open(os.path.join(app, "logs", "local_overrides_approved.json"), "w"))
    ck("app logs/ 下自写的批准不认", run().returncode, 3)
    OV.approve(app, "comparators.py", "维护者", "测试:临时修复,出分前合回共享版")
    ck("批准记录写在维护者目录 <ctl>/<app>.json", os.path.isfile(os.path.join(tmp, "ctl", "demoapp.json")), True)
    r = run()
    ck("维护者批准后 → 退出码 0", r.returncode, 0)
    jv = json.load(open(os.path.join(app, "logs", "heldout", "judge_version.json")))
    ck("可以冻结 → 写 judge_version.json(含本地覆盖标记)", (jv["kind"], jv["files"]["comparators.py"]["local"]), ("judge_version", True))
    # ---- freeze-stamp CLI
    out = os.path.join(tmp, "pack", "judge_version.json"); os.makedirs(os.path.dirname(out))
    r = subprocess.run([os.path.join(T, "bin", "montage-forge"), "heldout", "freeze-stamp", "--app", app, "--out", out], capture_output=True, text=True)
    ck("montage-forge heldout freeze-stamp 写冻结包版本戳", (r.returncode, json.load(open(out))["kind"]), (0, "judge_version"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
bad = [x for x in R if not x[1]]
for n, ok, g, w in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_overrides_wiring: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
