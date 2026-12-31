#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "gates")) if _p not in _mf_sys.path]
import argparse, json, os, shlex, subprocess, sys

import forms
import overrides as OV

STAGES = ("explore", "deps", "showcase", "record", "heldout", "eval", "generate", "oracle")


def _load(p):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None


def static_checks(app):
    blocks, warns = [], []
    r = subprocess.run([sys.executable, os.path.join(_mf_T, "gates", "driver_lint.py"), "--app", app, "--json"], capture_output=True, text=True, timeout=600)
    dl = {"exit": r.returncode}
    try: dl["report"] = json.loads(r.stdout)
    except Exception: dl["tail"] = (r.stdout or r.stderr or "")[-600:]
    if r.returncode == 3: blocks.append("driver_lint 有拦截(montage-forge gates driver-lint --app . 看明细)")
    elif r.returncode != 0: blocks.append("driver_lint 出错(exit %d)" % r.returncode)
    ov = OV.scan(app)
    for x in OV.preflight_issues(ov): blocks.append("必须用类工具 %s 有本地修改(%s ≠ 共享版 %s)未经人工复核批准(overrides approve)" % (x["name"], x["local_sha"], x["shared_sha"]))
    dl["overrides_banner"] = OV.banner(ov); dl["skill_commit"] = ov.get("skill_commit")
    tc = _load(os.path.join(app, "tier_config.json"))
    if tc is None: blocks.append("缺 tier_config.json 或不可解析")
    else:
        try: forms.canon(tc.get("form"))
        except Exception as e: blocks.append("tier_config.form:%s" % e)
        if not tc.get("record_screen"): warns.append("tier_config.record_screen 未填(缺省 1280×800)")
        if not tc.get("reload_op") and "reload_op" not in (tc.get("config_na") or {}): warns.append("tier_config.reload_op 未填(没有刷新类依赖候选)")
        ws = tc.get("wait_stable") or {}
        if not ws.get("timed_writers") and "wait_stable.timed_writers" not in (tc.get("config_na") or {}):
            blocks.append("tier_config.wait_stable.timed_writers 未登记(没有定时类写端在 config_na 写理由)")
    return blocks, warns, dl


def main(argv=None):
    ap = argparse.ArgumentParser(description="门A 环境门")
    ap.add_argument("--app", default="."); ap.add_argument("--stage", required=True, choices=STAGES)
    ap.add_argument("--live", action="store_true"); ap.add_argument("--live-cmd", default=None); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        blocks, warns, dl = static_checks(a.app)
        live = None
        if a.live:
            default_pf = os.path.join(os.path.abspath(a.app), "tools", "preflight.py")
            if a.live_cmd:
                argv_cmd = shlex.split(a.live_cmd)
                r = subprocess.run(argv_cmd, cwd=a.app, capture_output=True, text=True, timeout=900)
                live = {"cmd": a.live_cmd, "exit": r.returncode, "tail": (r.stdout or "")[-800:] + (r.stderr or "")[-400:]}
                if r.returncode != 0: blocks.append("在线预检不过(exit %d):%s" % (r.returncode, a.live_cmd))
            elif os.path.isfile(default_pf):
                argv_cmd = [sys.executable, default_pf, "--stage", a.stage]
                r = subprocess.run(argv_cmd, cwd=a.app, capture_output=True, text=True, timeout=900)
                live = {"cmd": " ".join(argv_cmd), "exit": r.returncode, "tail": (r.stdout or "")[-800:] + (r.stderr or "")[-400:]}
                if r.returncode != 0: blocks.append("在线预检不过(exit %d):%s" % (r.returncode, " ".join(argv_cmd)))
            else:
                warns.append("--live 未提供 --live-cmd 且工作区无 tools/preflight.py;可用 `montage-forge env doctor --cdp <url>` 或传入 `--live-cmd` 做在线探活")
    except Exception as e:
        print("env_preflight: 出错 %s" % e, file=sys.stderr); return 2
    res = {"stage": a.stage, "blocks": blocks, "warns": warns, "driver_lint_exit": dl.get("exit"), "live": live,
           "skill_commit": dl.get("skill_commit"), "overrides": dl.get("overrides_banner"), "ts": __import__("time").strftime("%Y-%m-%d %H:%M:%S")}
    try:
        os.makedirs(os.path.join(a.app, "logs"), exist_ok=True)
        with open(os.path.join(a.app, "logs", "env_preflight.json"), "w", encoding="utf-8") as f: json.dump(res, f, ensure_ascii=False, indent=1)
    except OSError: pass
    if a.json: print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print("  [共享工具]", dl.get("overrides_banner"), "| skill", dl.get("skill_commit"))
        for w in warns: print("  [提示]", w)
        for b in blocks: print("  [拦]", b)
        if live: print(live["tail"])
        print("env_preflight(%s): %s" % (a.stage, "PASS" if not blocks else "BLOCK %d" % len(blocks)))
    return 3 if blocks else 0


if __name__ == "__main__":
    sys.exit(main())
