#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MontageBench unified Windows guest runner for all 6 evaluated native harnesses.

Usage:
    C:\\Python312\\python.exe -X utf8 run_agent_guest.template.py <slot> [work_dir] [--effort <tier>]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

def _build_prompts(wd: Path) -> tuple[str, str]:
    root = str(wd).rstrip("\\/")
    sep = "\\" if "\\" in root or os.name == "nt" else "/"
    p_r1 = (
        f"Read {root}{sep}TASK.md and complete the task fully and autonomously. "
        f"Videos are in {root}{sep}videos and the replica view is in {root}{sep}id_kit{sep}REPLICA_VIEW.tsv. "
        f"Plan your workflow freely, view every clip, build under {root}{sep}replica, "
        f"write {root}{sep}CATALOG.md, {root}{sep}SELFTEST.md, {root}{sep}replica{sep}USAGE.md, "
        f"and create the empty file {root}{sep}DONE when finished. Do not ask questions."
    )
    p_rn = (
        f"Continue the task in {root}{sep}TASK.md from where you left off. "
        f"Re-read {root}{sep}TASK.md, {root}{sep}CATALOG.md, {root}{sep}SELFTEST.md "
        f"and inspect {root}{sep}replica to recover context; do not restart from scratch. "
        f"Keep iterating until complete, then write {root}{sep}replica{sep}USAGE.md "
        f"and create the empty file {root}{sep}DONE."
    )
    return p_r1, p_rn

AGENTS_ROOT = Path(os.environ.get("MONTAGE_AGENTS_ROOT", r"C:\Benchmark\agents"))
TOOLS_ROOT = Path(os.environ.get("MONTAGE_TOOLS_ROOT", r"C:\Benchmark\tools"))
NPM_MODULES = AGENTS_ROOT / "npm" / "node_modules"
NODE_EXE = os.environ.get("MONTAGE_NODE_EXE", r"C:\Program Files\nodejs\node.exe")
GIT_BASH = os.environ.get("MONTAGE_GIT_BASH", r"C:\Program Files\Git\bin\bash.exe")

ZCODE_DISALLOWED = (
    "AskUserQuestion EnterPlanMode ExitPlanMode WebSearch WebFetch ListSessions "
    "ReadSession CreateSession ForkSession SendToSession WaitSessions InterruptSession "
    "RenameSession ListModels SendMessage TodoRead TodoWrite"
)
CODEBUDDY_TOOLS = "Agent,Read,Write,Edit,Bash,Glob,Grep,NotebookEdit,TaskStop,TaskOutput,ViewImage"
CODEBUDDY_DISALLOWED = (
    "WebFetch WebSearch Skill SendMessage SendUserMessage AskUserQuestion PowerShell "
    "TaskCreate TaskGet TaskUpdate TaskList EnterPlanMode ExitPlanMode Compact ToolSearch"
)

DEFAULT_EFFORT = {
    "opus55": "max",
    "gpt61sol": "max",
    "gpt63astra": "max",
    "dsv41f": "max",
    "muse13": "max",
    "glm53f": "max",
    "hy4": "high",
}


def _round_files(wd: Path) -> list[Path]:
    found: list[tuple[int, Path]] = []
    for path in wd.glob("cc_run_*.jsonl"):
        match = re.search(r"cc_run_(\d+)\.jsonl$", path.name)
        if match:
            found.append((int(match.group(1)), path))
    return [p for _, p in sorted(found)]


def find_session_id(slot: str, wd: Path) -> str:
    for fp in reversed(_round_files(wd)):
        try:
            with fp.open("r", encoding="utf-8", errors="replace") as fh:
                for idx, line in enumerate(fh):
                    if idx > 1000:
                        break
                    text = line.strip()
                    if not text.startswith("{"):
                        continue
                    try:
                        obj = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if slot in ("gpt61sol", "gpt63astra"):
                        if obj.get("type") == "thread.started" and obj.get("thread_id"):
                            return str(obj["thread_id"])
                    elif slot in ("opus55", "hy4"):
                        sid = obj.get("session_id") or obj.get("sessionId")
                        if sid:
                            return str(sid)
                    elif slot in ("dsv41f", "muse13", "glm53f"):
                        stream = obj.get("stream") if isinstance(obj.get("stream"), dict) else {}
                        sid = (
                            obj.get("session_id")
                            or obj.get("sessionId")
                            or (obj.get("data") or {}).get("session_id")
                            or (obj.get("payload") or {}).get("session_id")
                            or (stream.get("id") if stream.get("kind") == "session" else None)
                        )
                        if sid:
                            return str(sid)
        except OSError:
            continue
    return ""


def _base_env(slot_home: Path) -> dict[str, str]:
    env = dict(os.environ)
    no_proxy = env.get("NO_PROXY") or env.get("no_proxy") or "127.0.0.1,localhost"
    env.update(
        {
            "USERPROFILE": str(slot_home),
            "PYTHONUTF8": "1",
            "NO_PROXY": no_proxy,
            "no_proxy": no_proxy,
            # Export your provider API key env var before launching.
            "CLAUDE_CODE_GIT_BASH_PATH": GIT_BASH,
        }
    )
    return env


def build_command(slot: str, round_num: int, wd: Path, effort: str) -> tuple[list[str], dict[str, str], str]:
    sid = "" if round_num == 1 else find_session_id(slot, wd)
    prompt_r1, prompt_rn = _build_prompts(wd)
    prompt = prompt_r1 if round_num == 1 else prompt_rn
    slot_home = AGENTS_ROOT / slot
    env = _base_env(slot_home)

    if slot == "opus55":
        cdir = slot_home / ".claude"
        settings_path = cdir / "settings.json"
        if settings_path.is_file():
            settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
            env.update({k: str(v) for k, v in (settings.get("env") or {}).items()})
        env.update(
            {
                "CLAUDE_CONFIG_DIR": str(cdir),
                "CLAUDE_EFFORT": effort,
                "CLAUDE_CODE_EFFORT_LEVEL": effort,
                "CLAUDE_CODE_GIT_BASH_PATH": GIT_BASH,
            }
        )
        pkg = TOOLS_ROOT / "node_modules" / "@anthropic-ai" / "claude-code"
        entry = None
        if (pkg / "package.json").is_file():
            meta = json.loads((pkg / "package.json").read_text(encoding="utf-8"))
            rel = (meta.get("bin") or {}).get("claude")
            if rel and (pkg / rel).is_file():
                entry = pkg / rel
        base = (
            ([str(entry)] if entry.suffix.lower() == ".exe" else [NODE_EXE, str(entry)])
            if entry is not None
            else [str(TOOLS_ROOT / "node_modules" / ".bin" / "claude.cmd")]
        )
        extra = ["--resume", sid] if (round_num > 1 and sid) else []
        cmd = [
            *base,
            "-p",
            "--output-format", "stream-json",
            "--verbose",
            "--effort", effort,
            "--dangerously-skip-permissions",
            *extra,
            prompt,
        ]
        return cmd, env, sid

    if slot in ("gpt61sol", "gpt63astra"):
        env["CODEX_HOME"] = str(slot_home / ".codex")
        matches = list((TOOLS_ROOT / "node_modules").glob("**/codex.exe"))
        exe = str(matches[0]) if matches else "codex"
        effort_override = ["-c", f'model_reasoning_effort="{effort}"']
        if round_num == 1:
            cmd = [exe, "exec", *effort_override, "--skip-git-repo-check", "--json", "-C", str(wd), prompt]
        else:
            cmd = [exe, "exec", "resume", sid or "--last", *effort_override, "--skip-git-repo-check", "--json", prompt]
        return cmd, env, sid

    if slot == "dsv41f":
        env.update(
            {
                "DSH_HOME": str(slot_home / "dsh_home"),
                "DSH_PERMISSION_MODE": "danger-full-access",
                "DSH_TELEMETRY_MODE": "DISABLED",
            }
        )
        dsh_bin = NPM_MODULES / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
        extra = ["--session-id", sid] if (round_num > 1 and sid) else []
        cmd = [NODE_EXE, str(dsh_bin), "--profile", "headless", "--approval-policy", "never", "--json", *extra, prompt]
        return cmd, env, sid

    if slot == "muse13":
        env.update(
            {
                "XDG_CONFIG_HOME": str(slot_home / ".config"),
                "MUSE_NO_AUTO_UPDATE": "1",
            }
        )
        prompt_file = wd / f"_muse_prompt_r{round_num}.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        muse_exe = AGENTS_ROOT / "muse" / "muse.exe"
        extra = ["--session-id", sid] if (round_num > 1 and sid) else []
        cmd = [
            str(muse_exe), "exec", "--json", "--yolo",
            "--model", "muse-spark-1.3", "--reasoning-effort", effort,
            "--disable-reminders", "--approval-judge", "off", "--disable-web-tools",
            "--no-foreign-personal-context", "--disable-request-user-input",
            "-c", "telemetry.enabled=false", "-c", "feature_config.enabled=false",
            *extra, "--prompt-file", str(prompt_file),
        ]
        return cmd, env, sid

    if slot == "glm53f":
        env.update(
            {
                # Point control-plane URL to localhost discard port in offline Build VMs.
                "ZCODE_BASE_URL": env.get("ZCODE_BASE_URL", "http://127.0.0.1:9"),
                "ZCODE_MODEL_TELEMETRY_ENABLED": "0",
                "ZCODE_DATA_BASE_DIR": str(slot_home),
            }
        )
        zcode_cjs = Path(os.environ.get("MONTAGE_ZCODE_CJS", str(AGENTS_ROOT / "zcode" / "zcode.cjs")))
        extra = ["--resume", sid] if (round_num > 1 and sid) else []
        cmd = [
            NODE_EXE, str(zcode_cjs),
            *extra,
            "--prompt", prompt,
            "--cwd", str(wd),
            "--mode", "yolo",
            "--workflow-mode", "disabled",
            "--disallowed-tools", ZCODE_DISALLOWED,
            "--output-format", "stream-json",
            "--no-color",
        ]
        return cmd, env, sid

    if slot == "hy4":
        cdir = slot_home / ".codebuddy"
        settings_path = cdir / "settings.json"
        if settings_path.is_file():
            settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
            env.update({k: str(v) for k, v in (settings.get("env") or {}).items()})
        env.update(
            {
                "CODEBUDDY_IS_SANDBOX": "1",
                "CODEBUDDY_CONFIG_DIR": str(cdir),
                "CODEBUDDY_GIT_BASH_PATH": GIT_BASH,
            }
        )
        cb_bin = NPM_MODULES / "@tencent-ai" / "codebuddy-code" / "bin" / "codebuddy"
        extra = ["--resume", sid] if (round_num > 1 and sid) else []
        cmd = [
            NODE_EXE, str(cb_bin),
            "-p", "-y", "--model", "hy4", "--effort", effort,
            "--tools", CODEBUDDY_TOOLS,
            "--disallowedTools", CODEBUDDY_DISALLOWED,
            "--output-format", "stream-json", "--verbose",
            *extra, prompt,
        ]
        return cmd, env, sid

    raise SystemExit(f"Unsupported agent slot: {slot}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a MontageBench native coding agent on Windows.")
    parser.add_argument("slot", choices=sorted(DEFAULT_EFFORT.keys()))
    parser.add_argument("work_dir", nargs="?", default=r"C:\rebuild")
    parser.add_argument("--effort", default="", help="Override reasoning effort tier.")
    args = parser.parse_args()

    wd = Path(args.work_dir)
    (wd / "replica").mkdir(parents=True, exist_ok=True)
    os.chdir(str(wd))

    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/IM", "electron.exe", "/T"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    effort = args.effort.strip() or DEFAULT_EFFORT[args.slot]

    round_file = wd / "cc_round.txt"
    round_num = int(round_file.read_text(encoding="utf-8").strip()) + 1 if round_file.is_file() else 1
    round_file.write_text(f"{round_num}\n", encoding="utf-8")

    status_file = wd / "cc_status.txt"
    with status_file.open("a", encoding="utf-8") as sf:
        sf.write(f"START round {round_num} slot={args.slot} effort={effort} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    cmd, env, sid = build_command(args.slot, round_num, wd, effort)
    if round_num > 1:
        with status_file.open("a", encoding="utf-8") as sf:
            sf.write(f"resume session/thread {sid or '(none->fresh/last)'}\n")

    out_jsonl = wd / f"cc_run_{round_num}.jsonl"
    out_err = wd / f"cc_run_{round_num}.err"
    pid_file = wd / "agent_pid.txt"

    with out_jsonl.open("wb") as fo, out_err.open("wb") as fe:
        proc = subprocess.Popen(cmd, cwd=str(wd), env=env, stdin=subprocess.DEVNULL, stdout=fo, stderr=fe)
        pid_file.write_text(f"{proc.pid}\n", encoding="utf-8")
        rc = proc.wait()

    pid_file.unlink(missing_ok=True)
    with status_file.open("a", encoding="utf-8") as sf:
        sf.write(f"END round {round_num} rc={rc} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
