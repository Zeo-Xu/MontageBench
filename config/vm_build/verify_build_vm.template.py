#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pre-run verification gate for a MontageBench Build VM (Windows)."""
from __future__ import annotations

import argparse
import ctypes
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys

EXPECTED_EDGE_VERSION = os.environ.get("MONTAGE_EXPECTED_EDGE_VERSION", "").strip()
EXPECTED_SCREEN = (1280, 800)
MIN_NODE_VERSION = (24, 0, 0)
REQUIRED_PY_MODULES = ("websocket", "psutil", "comtypes", "fitz", "cv2", "numpy", "PIL")
REQUIRED_BINS = ("node", "npm", "git", "ffmpeg")


def check_screen() -> dict:
    if sys.platform != "win32":
        return {"ok": False, "detail": "Not Windows"}
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    return {"ok": (w, h) == EXPECTED_SCREEN, "actual": f"{w}x{h}", "expected": "1280x800"}


def check_edge() -> dict:
    exe = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    if not exe.is_file():
        return {"ok": False, "detail": "msedge.exe missing"}
    out = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
        text=True,
        encoding="utf-8",
    ).strip()
    ok = (out == EXPECTED_EDGE_VERSION) if EXPECTED_EDGE_VERSION else bool(out)
    res = {"ok": ok, "actual": out}
    if EXPECTED_EDGE_VERSION:
        res["expected"] = EXPECTED_EDGE_VERSION
    return res


def check_hklm_policies() -> dict:
    if sys.platform != "win32":
        return {"ok": False, "detail": "Not Windows"}
    import winreg

    checks = [
        (r"SOFTWARE\Policies\Microsoft\EdgeUpdate", "UpdateDefault", 0),
        (r"SOFTWARE\Policies\Microsoft\Edge", "PasswordManagerEnabled", 0),
        (r"SOFTWARE\Policies\Microsoft\Edge", "HideFirstRunExperience", 1),
        (r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "NoAutoUpdate", 1),
        (r"SYSTEM\CurrentControlSet\Control\Windows", "ErrorMode", 2),
    ]
    mismatches = {}
    for subkey, name, expected in checks:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey) as k:
                val, _ = winreg.QueryValueEx(k, name)
            if val != expected:
                mismatches[f"{subkey}\\{name}"] = {"actual": val, "expected": expected}
        except OSError as exc:
            mismatches[f"{subkey}\\{name}"] = {"error": str(exc), "expected": expected}
    return {"ok": not mismatches, "mismatches": mismatches}


def check_webview2_absent() -> dict:
    if sys.platform != "win32":
        return {"ok": True, "detail": "non-Windows"}
    import winreg
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments",
        ):
            return {"ok": False, "detail": "Replay-only WebView2 CDP policy MUST NOT exist on Build VM"}
    except FileNotFoundError:
        return {"ok": True}


def _pymupdf_ok(ver: str | None) -> bool:
    if not ver:
        return False
    m = re.match(r"(\d+)\.(\d+)", ver.strip())
    return bool(m and (int(m.group(1)), int(m.group(2))) >= (1, 24))


def check_python_deps() -> dict:
    missing = [m for m in REQUIRED_PY_MODULES if importlib.util.find_spec(m) is None]
    try:
        fitz_ver = importlib.metadata.version("PyMuPDF")
    except importlib.metadata.PackageNotFoundError:
        fitz_ver = None
    return {
        "ok": (not missing) and _pymupdf_ok(fitz_ver),
        "missing": missing,
        "pymupdf_version": fitz_ver,
        "min_pymupdf": "1.24",
    }


def check_binaries() -> dict:
    found = {b: shutil.which(b) for b in REQUIRED_BINS}
    node_ver_str = None
    node_ok = False
    if found["node"]:
        try:
            node_ver_str = subprocess.check_output([found["node"], "-v"], text=True, timeout=15).strip()
            m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", node_ver_str)
            if m:
                node_ok = tuple(int(x) for x in m.groups()) >= MIN_NODE_VERSION
        except Exception as exc:
            node_ver_str = f"error: {exc}"
    return {
        "ok": all(found.values()) and node_ok,
        "paths": found,
        "node_version": node_ver_str,
        "min_node_version": ".".join(str(x) for x in MIN_NODE_VERSION),
    }


def check_cua_driver(without_selftest: bool) -> dict:
    found = shutil.which("cua-driver") or shutil.which("cua-driver.cmd") or shutil.which("cua-driver.exe")
    if without_selftest:
        return {"ok": found is None, "mode": "without_selftest", "path": found}
    if not found:
        return {"ok": False, "mode": "with_selftest", "detail": "cua-driver not found on PATH (run setup_build_vm.template.ps1)"}
    try:
        out = subprocess.check_output([found, "--version"], text=True, timeout=15).strip()
        return {"ok": True, "mode": "with_selftest", "path": found, "version": out}
    except Exception as exc:
        return {"ok": False, "mode": "with_selftest", "path": found, "error": str(exc)}


def check_network_isolation() -> dict:
    # Public internet should be blocked inside an isolated Build VM.
    public_blocked = True
    try:
        s = socket.create_connection(("1.1.1.1", 443), timeout=2)
        s.close()
        public_blocked = False
    except OSError:
        public_blocked = True

    return {
        "ok": public_blocked,
        "public_internet_blocked": public_blocked,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-run acceptance gate for a MontageBench Build VM.")
    parser.add_argument("--without-selftest", action="store_true", help="Verify without-self-test mode (cua-driver absent)")
    args = parser.parse_args(argv)

    report = {
        "role": "vm_build",
        "screen": check_screen(),
        "edge": check_edge(),
        "hklm_policies": check_hklm_policies(),
        "webview2_policy_absent": check_webview2_absent(),
        "python_deps": check_python_deps(),
        "binaries": check_binaries(),
        "cua_driver": check_cua_driver(args.without_selftest),
        "network_isolation": check_network_isolation(),
    }
    report["ok"] = all(v["ok"] for v in report.values() if isinstance(v, dict) and "ok" in v)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
