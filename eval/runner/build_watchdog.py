#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-machine supervised Build watchdog for MontageBench (Windows & POSIX).

Provides a self-contained, single-app build loop suitable for running directly
inside an isolated Windows Build VM (or any single local machine):
  1. Stages read-only inputs (videos/, brief/TASK.md, view/REPLICA_VIEW.tsv) into
     the working directory without ever touching heldout/, gt/, or driver/.
  2. Launches config/agents/run_agent_guest.template.py in a supervised loop
     until <work_dir>/DONE appears, wall-clock budget expires (default 48 h), or
     --max-rounds is reached.
  3. Automatically resumes the same agent session across unexpected exits via
     run_agent_guest.template.py (scanning cc_run_*.jsonl).
  4. Applies exponential backoff on fast exits (<30 s) to avoid runaway retry loops
     when an API key or endpoint is misconfigured.
  5. Optional stall guard (--stall-timeout, default 1500 s = 25 min): if agent logs
     have not updated beyond the threshold, terminates the hung process tree and
     triggers an automatic session resume.
  6. Freezes <work_dir>/replica into <frozen_dir>/replica and writes frozen.sha256.json
     ready for `staging/_runtime/run_eval.py`.

Usage:
    python3 eval/runner/build_watchdog.py --app webaim_contrast --agent gpt61sol
    C:\\Python312\\python.exe -X utf8 eval\\runner\\build_watchdog.py ^
      --app webaim_contrast --agent gpt61sol --work-dir C:\\rebuild
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

RUNNER_DIR = Path(__file__).resolve().parent
EVAL_ROOT = RUNNER_DIR.parent
RELEASE_ROOT = EVAL_ROOT.parent
DEFAULT_GUEST_RUNNER = RELEASE_ROOT / "config" / "agents" / "run_agent_guest.template.py"

BACKOFF_SCHEDULE_SEC = (15, 30, 60, 120, 300)


def resolve_app_dir(apps_root: Path, app_slug: str) -> Path:
    """Resolve <apps_root>/<app_slug> or tiered layout <apps_root>/*--<app_slug>."""
    direct = apps_root / app_slug
    if direct.is_dir():
        return direct
    if apps_root.is_dir():
        matches = sorted(p for p in apps_root.glob(f"*--{app_slug}") if p.is_dir())
        if matches:
            return matches[0]
    return direct


def stage_inputs(app_dir: Path, work_dir: Path, force: bool = False) -> None:
    """Copy ONLY read-only build inputs (videos/, brief/TASK.md, view/REPLICA_VIEW.tsv)."""
    videos_src = app_dir / "videos"
    brief_src = app_dir / "brief" / "TASK.md"
    view_src = app_dir / "view" / "REPLICA_VIEW.tsv"

    for label, src in (("videos/", videos_src), ("brief/TASK.md", brief_src), ("view/REPLICA_VIEW.tsv", view_src)):
        if not src.exists():
            raise FileNotFoundError(f"Missing required build input {label} in {app_dir}")

    (work_dir / "videos").mkdir(parents=True, exist_ok=True)
    (work_dir / "id_kit").mkdir(parents=True, exist_ok=True)
    (work_dir / "replica").mkdir(parents=True, exist_ok=True)

    task_dst = work_dir / "TASK.md"
    view_dst = work_dir / "id_kit" / "REPLICA_VIEW.tsv"

    if force or not task_dst.is_file():
        shutil.copy2(brief_src, task_dst)
    if force or not view_dst.is_file():
        shutil.copy2(view_src, view_dst)

    existing_videos = list((work_dir / "videos").iterdir())
    if force or not existing_videos:
        shutil.copytree(videos_src, work_dir / "videos", dirs_exist_ok=True)


def _latest_log_mtime(work_dir: Path, agent: str) -> float:
    """Return newest mtime among agent stdout/stderr logs (and Codex session rollouts)."""
    candidates: list[Path] = []
    candidates.extend(work_dir.glob("cc_run_*.jsonl"))
    candidates.extend(work_dir.glob("cc_run_*.err"))
    agents_root = Path(os.environ.get("MONTAGE_AGENTS_ROOT", r"C:\Benchmark\agents"))
    for base in (agents_root / agent / ".codex" / "sessions", Path.home() / ".codex" / "sessions"):
        if base.is_dir():
            candidates.extend(base.rglob("rollout-*.jsonl"))
    mtimes: list[float] = []
    for p in candidates:
        try:
            mtimes.append(p.stat().st_mtime)
        except OSError:
            continue
    return max(mtimes) if mtimes else 0.0


def _kill_process_tree(proc: subprocess.Popen[bytes], work_dir: Path) -> None:
    """Terminate the runner subprocess and any child agent PID recorded in agent_pid.txt."""
    pids: list[int] = []
    pid_file = work_dir / "agent_pid.txt"
    if pid_file.is_file():
        raw = pid_file.read_text(encoding="utf-8", errors="ignore").strip()
        if raw.isdigit():
            pids.append(int(raw))
    pids.append(proc.pid)

    if os.name == "nt":
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        for pid in pids:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except Exception:
                try:
                    os.kill(pid, signal.SIGTERM)
                except Exception:
                    pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            for pid in pids:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGKILL)
                except Exception:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except Exception:
                        pass


def freeze_replica(work_dir: Path, frozen_dir: Path, meta: dict) -> int:
    """Copy replica/ + deliverables into frozen_dir and generate frozen.sha256.json."""
    if frozen_dir.exists():
        shutil.rmtree(frozen_dir)
    (frozen_dir / "replica").mkdir(parents=True, exist_ok=True)

    src_rep = work_dir / "replica"
    if src_rep.is_dir():
        shutil.copytree(src_rep, frozen_dir / "replica", dirs_exist_ok=True)

    for doc in ("CATALOG.md", "SELFTEST.md", "DONE"):
        sp = work_dir / doc
        if sp.is_file():
            shutil.copy2(sp, frozen_dir / doc)

    files: dict[str, str] = {}
    for p in sorted(frozen_dir.rglob("*")):
        if not p.is_file() or p.name in ("frozen.sha256.json", "build_meta.json"):
            continue
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        files[p.relative_to(frozen_dir).as_posix()] = h.hexdigest()

    (frozen_dir / "frozen.sha256.json").write_text(
        json.dumps({"files": files}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    meta["frozen_files"] = len(files)
    (frozen_dir / "build_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return len(files)


def main() -> int:
    ap = argparse.ArgumentParser(description="Single-machine MontageBench Build watchdog & auto-freezer.")
    ap.add_argument("--app", required=True, help="Application slug (e.g. webaim_contrast)")
    ap.add_argument("--agent", required=True, help="Agent slot (opus55|gpt61sol|gpt63astra|dsv41f|muse13|glm53f|hy4)")
    ap.add_argument("--effort", default="", help="Optional reasoning effort override (low|medium|high|xhigh|max)")
    ap.add_argument("--apps-root", type=Path, default=Path(os.environ.get("MONTAGE_APPS_ROOT", str(RELEASE_ROOT / "staging"))))
    ap.add_argument("--replicas-root", type=Path, default=Path(os.environ.get("MONTAGE_REPLICAS_ROOT", str(RELEASE_ROOT / "replicas"))))
    ap.add_argument("--work-dir", type=Path, default=None, help="Working directory (default: <replicas_root>/<app>__<agent>/work)")
    ap.add_argument("--frozen-dir", type=Path, default=None, help="Frozen output dir (default: <replicas_root>/<app>__<agent>/frozen)")
    ap.add_argument("--guest-runner", type=Path, default=DEFAULT_GUEST_RUNNER, help="Path to run_agent_guest.template.py")
    ap.add_argument("--timeout-sec", type=int, default=int(os.environ.get("MONTAGE_BUILD_TIMEOUT_SEC", "172800")), help="Wall-clock budget in seconds (default: 172800 = 48h)")
    ap.add_argument("--max-rounds", type=int, default=60, help="Maximum continuation rounds before freezing (default: 60)")
    ap.add_argument("--stall-timeout", type=int, default=1500, help="Kill & resume if logs are idle >N sec (default: 1500; 0 disables)")
    ap.add_argument("--poll-sec", type=int, default=15, help="Watchdog poll interval in seconds (default: 15)")
    ap.add_argument("--skip-stage", action="store_true", help="Do not copy inputs from --apps-root (assume --work-dir is pre-staged)")
    ap.add_argument("--force-stage", action="store_true", help="Overwrite TASK.md / REPLICA_VIEW.tsv / videos/ even if already staged")
    ap.add_argument("--skip-freeze", action="store_true", help="Do not copy replica into --frozen-dir at the end")
    ap.add_argument("--dry-run", action="store_true", help="Validate inputs and print execution plan without launching agent")
    args = ap.parse_args()

    cell_dir = args.replicas_root / f"{args.app}__{args.agent}"
    work_dir = args.work_dir or (cell_dir / "work")
    frozen_dir = args.frozen_dir or (cell_dir / "frozen")
    app_dir = resolve_app_dir(args.apps_root, args.app)

    if not args.guest_runner.is_file():
        print(f"[error] Guest runner not found: {args.guest_runner}", file=sys.stderr)
        return 1
    if not args.skip_stage and not app_dir.is_dir():
        print(f"[error] App package not found: {app_dir}", file=sys.stderr)
        return 1

    cmd = [sys.executable, "-X", "utf8", str(args.guest_runner), args.agent, str(work_dir)]
    if args.effort.strip():
        cmd.extend(["--effort", args.effort.strip()])

    if args.dry_run:
        plan = {
            "dry_run": True,
            "app": args.app,
            "agent": args.agent,
            "effort": args.effort.strip() or "(default)",
            "app_dir": str(app_dir),
            "work_dir": str(work_dir),
            "frozen_dir": str(frozen_dir),
            "timeout_sec": args.timeout_sec,
            "max_rounds": args.max_rounds,
            "stall_timeout": args.stall_timeout,
            "command": cmd,
        }
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0

    if not args.skip_stage:
        print(f"[watchdog] Staging read-only inputs from {app_dir} -> {work_dir}", flush=True)
        stage_inputs(app_dir, work_dir, force=args.force_stage)
    else:
        (work_dir / "replica").mkdir(parents=True, exist_ok=True)

    start_ts = time.time()
    rounds_run = 0
    fast_failures = 0
    stop_reason = "unknown"

    while True:
        if (work_dir / "DONE").is_file():
            stop_reason = "done_marker"
            print(f"[watchdog] Found {work_dir / 'DONE'} after {rounds_run} round(s).", flush=True)
            break

        elapsed = time.time() - start_ts
        remaining = args.timeout_sec - elapsed
        if remaining <= 0:
            stop_reason = "timeout"
            print(f"[watchdog] Reached wall-clock cap ({args.timeout_sec}s) without DONE marker.", flush=True)
            break

        if rounds_run >= args.max_rounds:
            stop_reason = "max_rounds"
            print(f"[watchdog] Reached --max-rounds ({args.max_rounds}) without DONE marker.", flush=True)
            break

        rounds_run += 1
        round_start = time.time()
        print(
            f"[watchdog] Launching round {rounds_run}/{args.max_rounds} "
            f"(agent={args.agent}, remaining={int(remaining)}s)",
            flush=True,
        )

        popen_kwargs: dict = {"cwd": str(work_dir)}
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **popen_kwargs)

        stalled = False
        timed_out = False

        while proc.poll() is None:
            now = time.time()
            if (now - start_ts) >= args.timeout_sec:
                timed_out = True
                print("[watchdog] Wall-clock cap reached while agent is running -> terminating process tree.", flush=True)
                _kill_process_tree(proc, work_dir)
                break

            if args.stall_timeout > 0 and (now - round_start) >= args.stall_timeout:
                last_mt = _latest_log_mtime(work_dir, args.agent)
                idle_s = now - max(last_mt, round_start)
                if idle_s >= args.stall_timeout:
                    stalled = True
                    print(
                        f"[watchdog] Stall detected (idle={int(idle_s)}s) -> "
                        "killing process tree to auto-resume.",
                        flush=True,
                    )
                    _kill_process_tree(proc, work_dir)
                    break

            time.sleep(max(1, args.poll_sec))

        rc = proc.wait()
        round_dur = time.time() - round_start
        print(
            f"[watchdog] Round {rounds_run} ended rc={rc} dur={round_dur:.1f}s "
            f"stalled={stalled} timed_out={timed_out} done={(work_dir / 'DONE').is_file()}",
            flush=True,
        )

        if (work_dir / "DONE").is_file():
            stop_reason = "done_marker"
            break
        if timed_out:
            stop_reason = "timeout"
            break

        if round_dur < 30.0 and not stalled:
            wait_s = BACKOFF_SCHEDULE_SEC[min(fast_failures, len(BACKOFF_SCHEDULE_SEC) - 1)]
            fast_failures += 1
            print(f"[watchdog] Fast exit ({round_dur:.1f}s); backing off {wait_s}s before resume.", flush=True)
            time.sleep(wait_s)
        else:
            fast_failures = 0
            time.sleep(5)

    meta = {
        "app": args.app,
        "agent": args.agent,
        "effort": args.effort.strip() or "(default)",
        "started_at": int(start_ts),
        "finished_at": int(time.time()),
        "elapsed_sec": round(time.time() - start_ts, 2),
        "rounds_run": rounds_run,
        "completed_with_done": (work_dir / "DONE").is_file(),
        "stop_reason": stop_reason,
    }

    if not args.skip_freeze:
        n_files = freeze_replica(work_dir, frozen_dir, meta)
        print(f"[watchdog] Froze {n_files} files -> {frozen_dir / 'frozen.sha256.json'}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
