#!/usr/bin/env python3
"""env_doctor.py — `montage-forge env doctor` environment readiness checker for MontageForge.

Stdlib-only diagnostic tool that verifies local prerequisites, optional Python
packages, LLM CLI backend, and optional live Forge VM transport / Chrome CDP
endpoints, printing actionable fix commands for any missing piece.

Usage:
  montage-forge env doctor [--cdp http://127.0.0.1:<port>] [--guest <url>] [--strict] [--json]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]


def _check(name: str, status: str, detail: str, fix: str = "") -> dict:
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def check_python() -> dict:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) >= (3, 10):
        return _check("python", "OK", f"Python {ver} ({sys.executable})")
    return _check(
        "python",
        "FAIL",
        f"Python {ver} found; MontageForge requires Python >= 3.10",
        "Install Python 3.10+ and set PYTHON=/path/to/python3.10+",
    )


def check_skill_root() -> dict:
    required = [
        "SKILL.md",
        "tools/bin/montage-forge",
        "tools/lib/comparators.py",
        "standards/GATES.md",
        "standards/POLICY.md",
    ]
    missing = [rel for rel in required if not (SKILL_ROOT / rel).exists()]
    if not missing:
        return _check("skill_root", "OK", str(SKILL_ROOT))
    return _check(
        "skill_root",
        "FAIL",
        f"Incomplete skill root at {SKILL_ROOT}; missing: {', '.join(missing)}",
        "Re-clone MontageForge or point MONTAGE_FORGE_ROOT to the repository root",
    )


def check_binary(name: str, cmd: str, purpose: str, fix: str) -> dict:
    path = shutil.which(cmd)
    if path:
        return _check(name, "OK", f"{path} ({purpose})")
    return _check(name, "WARN", f"'{cmd}' not found on PATH ({purpose})", fix)


def check_python_pkg(mod: str, pkg_hint: str, purpose: str) -> dict:
    if importlib.util.find_spec(mod) is not None:
        return _check(f"pkg:{mod}", "OK", f"installed ({purpose})")
    return _check(
        f"pkg:{mod}",
        "WARN",
        f"not installed ({purpose})",
        f"pip install {pkg_hint}  # or: pip install -r {SKILL_ROOT}/requirements.txt",
    )


def check_llm_cli() -> dict:
    raw = os.environ.get("MONTAGE_LLM_CMD", "").strip()
    if not raw:
        return _check(
            "llm_cli",
            "WARN",
            "MONTAGE_LLM_CMD not set (only needed for Stage 40 LLM generation & review)",
            'Set export MONTAGE_LLM_CMD="python3 /path/to/your_llm_cli.py" (see docs/ENVIRONMENT.md)',
        )
    parts = shlex.split(raw)
    exe = parts[0] if parts else ""
    src = f"MONTAGE_LLM_CMD={raw!r}"
    path = shutil.which(exe) if exe else None
    if path:
        return _check("llm_cli", "OK", f"{path} via {src}")
    return _check(
        "llm_cli",
        "WARN",
        f"LLM CLI '{exe}' not found on PATH ({src}; needed for Stage 40 held-out generation & LLM review)",
        'Install the executable referenced by MONTAGE_LLM_CMD or update MONTAGE_LLM_CMD',
    )


def _http_get_json(url: str, timeout: float = 3.0) -> tuple[bool, str]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            if resp.status != 200:
                return False, f"HTTP {resp.status}: {body[:120]}"
            try:
                data = json.loads(body)
                return True, json.dumps(data, ensure_ascii=False)[:140]
            except json.JSONDecodeError:
                return True, body[:140]
    except urllib.error.URLError as e:
        return False, str(e.reason)
    except Exception as e:
        return False, str(e)


def check_guest(url: str) -> dict:
    base = url.rstrip("/")
    ok, msg = _http_get_json(f"{base}/ping")
    if ok:
        return _check(f"guest:{base}", "OK", f"reachable ({msg})")
    return _check(
        f"guest:{base}",
        "FAIL",
        f"cannot reach {base}/ping ({msg})",
        "Ensure your Forge VM transport endpoint is running and reachable at this URL",
    )


def check_cdp(url: str) -> dict:
    base = url.rstrip("/")
    ok, msg = _http_get_json(f"{base}/json/version")
    if ok:
        return _check(f"cdp:{base}", "OK", f"reachable ({msg})")
    return _check(
        f"cdp:{base}",
        "FAIL",
        f"cannot reach {base}/json/version ({msg})",
        "Launch Chromium/Chrome with: google-chrome --remote-debugging-port=<port> --user-data-dir=/tmp/mf-chrome",
    )


def run_doctor(
    guests: list[str] | None = None,
    cdps: list[str] | None = None,
) -> dict:
    checks: list[dict] = [
        check_python(),
        check_skill_root(),
        check_binary("bin:git", "git", "version/provenance stamps", "Install git via your OS package manager"),
        check_binary(
            "bin:ffmpeg",
            "ffmpeg",
            "Stage 30 screen recording & video verification",
            "Install ffmpeg (e.g., sudo apt install ffmpeg / brew install ffmpeg)",
        ),
        check_python_pkg("requests", "requests", "HTTP transport/CDP helpers"),
        check_python_pkg("websocket", "websocket-client", "raw CDP WebSocket control"),
        check_python_pkg("PIL", "pillow", "screenshot & frame analysis"),
        check_python_pkg("scipy", "scipy", "exact ILP showcase pruning (optional; greedy fallback works)"),
        check_llm_cli(),
    ]
    for g in guests or []:
        checks.append(check_guest(g))
    for c in cdps or []:
        checks.append(check_cdp(c))

    counts = {"OK": 0, "WARN": 0, "FAIL": 0}
    for item in checks:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"ok": counts["FAIL"] == 0, "summary": counts, "checks": checks}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="MontageForge environment readiness check (montage-forge env doctor)")
    ap.add_argument("--guest", action="append", default=[], help="Forge VM transport base URL to ping")
    ap.add_argument("--cdp", action="append", default=[], help="Browser CDP base URL to probe (e.g. http://127.0.0.1:9222)")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any WARN is present")
    ap.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    args = ap.parse_args(argv)

    rep = run_doctor(guests=args.guest, cdps=args.cdp)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(f"MontageForge Environment Doctor (root: {SKILL_ROOT})")
        print("-" * 72)
        for c in rep["checks"]:
            print(f"[{c['status']:4s}] {c['name']:18s}  {c['detail']}")
            if c["fix"]:
                print(f"       fix -> {c['fix']}")
        s = rep["summary"]
        print("-" * 72)
        print(f"Summary: {s['OK']} OK, {s['WARN']} WARN, {s['FAIL']} FAIL")
        if s["FAIL"] == 0 and s["WARN"] > 0:
            print("Core offline tools & gates are ready. Address WARN items only for the stages you plan to run.")

    if rep["summary"]["FAIL"] > 0:
        return 1
    if args.strict and rep["summary"]["WARN"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
