#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Replay VM acceptance gate & local Edge CDP smoke test (Windows, v1.0).

Verifies:
  1. Desktop resolution is locked to 1280x800.
  2. Pinned Microsoft Edge and HKLM baseline policies are active.
  3. Replay-only EdgeWebView2 CDP 9333 Group Policy is present and exact.
  4. Python 3.12 dependencies (websocket-client, psutil, comtypes, PyMuPDF>=1.24)
     and Node.js runtime are installed.
  5. Zero agent profiles / credentials exist and public internet is blocked.
  6. Real Microsoft Edge CDP attachment, `[data-testid~="..."]` space-separated
     token DOM evaluation, and PNG screenshot capture succeed against an ephemeral
     loopback HTTP server.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import http.server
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
import tempfile
import threading
import time
import urllib.request
import websocket

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EXPECTED_EDGE_VERSION = os.environ.get("MONTAGE_EXPECTED_EDGE_VERSION", "").strip()
EXPECTED_SCREEN = (1280, 800)
EXPECTED_WV2_ARGS = "--remote-debugging-port=9333 --remote-allow-origins=*"
REQUIRED_PY_MODULES = ("websocket", "psutil", "comtypes", "fitz")
CDP_PORT = 19333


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
    exe = Path(EDGE_EXE)
    if not exe.is_file():
        return {"ok": False, "detail": "msedge.exe missing"}
    ver = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
        text=True,
        encoding="utf-8",
    ).strip()
    ok = (ver == EXPECTED_EDGE_VERSION) if EXPECTED_EDGE_VERSION else bool(ver)
    res = {"ok": ok, "actual": ver}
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
        (r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments", "*", EXPECTED_WV2_ARGS),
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


def _pymupdf_ok(ver: str | None) -> bool:
    if not ver:
        return False
    m = re.match(r"(\d+)\.(\d+)", ver.strip())
    return bool(m and (int(m.group(1)), int(m.group(2))) >= (1, 24))


def check_python_and_node() -> dict:
    missing = [m for m in REQUIRED_PY_MODULES if importlib.util.find_spec(m) is None]
    try:
        fitz_ver = importlib.metadata.version("PyMuPDF")
    except importlib.metadata.PackageNotFoundError:
        fitz_ver = None
    node_path = shutil.which("node")
    return {
        "ok": (not missing) and _pymupdf_ok(fitz_ver) and bool(node_path),
        "missing_python_modules": missing,
        "pymupdf_version": fitz_ver,
        "min_pymupdf": "1.24",
        "node_path": node_path,
    }


def check_isolation(skip_network_check: bool) -> dict:
    agents_root = Path(os.environ.get("MONTAGE_AGENTS_ROOT", r"C:\Benchmark\agents"))
    forbidden = [agents_root] + [
        Path.home() / dot for dot in (".claude", ".codex", ".codebuddy", ".zcode", ".dsh", "dsh_home")
    ] + [Path.home() / ".config" / "muse"]
    present = [str(p) for p in forbidden if p.exists()]

    public_blocked = True
    if not skip_network_check:
        try:
            s = socket.create_connection(("1.1.1.1", 443), timeout=2)
            s.close()
            public_blocked = False
        except OSError:
            public_blocked = True

    return {
        "ok": (not present) and public_blocked,
        "unexpected_agent_dirs": present,
        "public_internet_blocked": public_blocked,
        "network_check_skipped": skip_network_check,
    }


def run_cdp_smoke(work_root: Path) -> dict:
    html = b'<!doctype html><html><body><button data-testid="other-id smoke-check">montage-replay-ok</button></body></html>'

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    profile = work_root / "replay_smoke_profile"
    args = [
        EDGE_EXE,
        f"--remote-debugging-port={CDP_PORT}",
        f"--remote-allow-origins=http://127.0.0.1:{CDP_PORT}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=msEdgeSidebarV2",
        "--window-size=1280,800",
        f"http://127.0.0.1:{server.server_port}",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    counter = 0

    def cdp_call(method: str, params: dict | None = None) -> dict:
        nonlocal counter
        counter += 1
        req_id = counter
        ws.send(json.dumps({"id": req_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error: {msg['error']}")
                return msg.get("result", {})

    try:
        pages = []
        for _ in range(45):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=2) as resp:
                    listed = json.load(resp)
                pages = [
                    p for p in listed
                    if p.get("type") == "page" and f"127.0.0.1:{server.server_port}" in p.get("url", "")
                ]
                if pages:
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not pages:
            raise RuntimeError("Edge CDP page target did not become ready")

        ws = websocket.create_connection(
            pages[0]["webSocketDebuggerUrl"],
            timeout=20,
            origin=f"http://127.0.0.1:{CDP_PORT}",
        )

        value = None
        for _ in range(40):
            dom = cdp_call(
                "Runtime.evaluate",
                {
                    "expression": "document.querySelector('[data-testid~=\"smoke-check\"]')?.textContent",
                    "returnByValue": True,
                },
            )
            value = dom.get("result", {}).get("value")
            if value == "montage-replay-ok":
                break
            time.sleep(0.5)
        if value != "montage-replay-ok":
            raise RuntimeError(f"DOM assertion failed: got {value!r}")

        png_bytes = base64.b64decode(cdp_call("Page.captureScreenshot", {"format": "png"})["data"])
        if not png_bytes.startswith(b"\x89PNG"):
            raise RuntimeError("Invalid PNG screenshot payload")

        out_png = work_root / "replay_smoke.png"
        out_png.write_bytes(png_bytes)
        return {
            "ok": True,
            "dom": value,
            "png_bytes": len(png_bytes),
            "cdp_port": CDP_PORT,
            "external_network": False,
        }
    finally:
        if ws is not None:
            try:
                cdp_call("Browser.close")
            except Exception:
                pass
            ws.close()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.terminate()
        server.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay VM acceptance gate & local Edge CDP smoke test.")
    parser.add_argument("--skip-network-check", action="store_true", help="Skip outbound 1.1.1.1:443 isolation probe")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="montage_replay_smoke_") as tmp:
        cdp_res = run_cdp_smoke(Path(tmp)) if sys.platform == "win32" else {"ok": False, "detail": "Not Windows"}

    report = {
        "role": "vm_replay",
        "version": "v1.0",
        "screen": check_screen(),
        "edge": check_edge(),
        "hklm_policies": check_hklm_policies(),
        "runtimes": check_python_and_node(),
        "isolation": check_isolation(args.skip_network_check),
        "cdp_smoke": cdp_res,
    }
    report["ok"] = all(v["ok"] for v in report.values() if isinstance(v, dict) and "ok" in v)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
