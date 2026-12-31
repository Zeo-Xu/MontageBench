#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gate A environment preflight check for a MontageBench Forge VM (Windows)."""
from __future__ import annotations

import ctypes
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

EXPECTED_SCREEN = (1280, 800)
REQUIRED_PY_MODULES = ("websocket", "psutil", "comtypes", "fitz", "PIL")
MIN_FREE_GB = 15.0


def check_screen() -> dict:
    if sys.platform != "win32":
        return {"ok": False, "detail": "Not Windows"}
    user32 = ctypes.windll.user32
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    return {"ok": (w, h) == EXPECTED_SCREEN, "actual": f"{w}x{h}", "expected": "1280x800"}


def check_edge() -> dict:
    exe = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    if not exe.is_file():
        return {"ok": False, "detail": "msedge.exe missing"}
    ver = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
        text=True,
        encoding="utf-8",
    ).strip()
    return {"ok": bool(ver), "version": ver}


def check_error_mode() -> dict:
    if sys.platform != "win32":
        return {"ok": False, "detail": "Not Windows"}
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Windows") as key:
            val, _ = winreg.QueryValueEx(key, "ErrorMode")
        return {"ok": val == 2, "actual": val, "expected": 2}
    except OSError as exc:
        return {"ok": False, "detail": str(exc)}


def check_python_deps() -> dict:
    missing = [m for m in REQUIRED_PY_MODULES if importlib.util.find_spec(m) is None]
    try:
        fitz_ver = importlib.metadata.version("PyMuPDF")
    except importlib.metadata.PackageNotFoundError:
        fitz_ver = None
    return {"ok": not missing, "missing": missing, "pymupdf_version": fitz_ver}


def check_ffmpeg_and_disk() -> dict:
    ffmpeg_path = shutil.which("ffmpeg")
    usage = shutil.disk_usage("C:\\" if sys.platform == "win32" else "/")
    free_gb = round(usage.free / (1024 ** 3), 2)
    return {
        "ok": bool(ffmpeg_path) and free_gb >= MIN_FREE_GB,
        "ffmpeg": ffmpeg_path,
        "free_gb": free_gb,
        "min_free_gb": MIN_FREE_GB,
    }


def main() -> int:
    report = {
        "role": "vm_forge",
        "gate": "Gate A",
        "screen": check_screen(),
        "edge": check_edge(),
        "error_mode": check_error_mode(),
        "python_deps": check_python_deps(),
        "ffmpeg_and_disk": check_ffmpeg_and_disk(),
    }
    report["ok"] = all(v["ok"] for k, v in report.items() if isinstance(v, dict) and "ok" in v)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
