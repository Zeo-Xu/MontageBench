# -*- coding: utf-8 -*-
"""kernel/os_channels.py — Cross-platform OS system channels for `role=system`
IDs (`clipboard`, `download`, `app_lifecycle`).

100% generic, stdlib-only (uses Win32 ctypes via win_input on Windows and standard
OS clipboard utilities on Linux/macOS).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from idloc.errors import CONFIG_ERROR, TIMEOUT, IdlocError


def read_clipboard() -> str:
    if sys.platform == "win32":
        from idloc.kernel import win_input

        return win_input.clipboard_text()
    for cmd in (
        ["wl-paste", "--no-newline"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
        ["pbpaste"],
    ):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if proc.returncode == 0:
                return proc.stdout.replace("\r\n", "\n")
    raise IdlocError(CONFIG_ERROR, "No OS clipboard reader available on this platform")


def clear_clipboard() -> None:
    if sys.platform == "win32":
        from idloc.kernel import win_input

        win_input.clipboard_clear()
        return
    for cmd in (
        ["wl-copy", "--clear"],
        ["xclip", "-selection", "clipboard", "-i"],
        ["xsel", "--clipboard", "--clear"],
        ["pbcopy"],
    ):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, input="", text=True, capture_output=True, timeout=5)
            return
    raise IdlocError(CONFIG_ERROR, "No OS clipboard writer available on this platform")


def read_download(download_dir: Path | None = None, *, timeout_ms: int = 5000) -> dict[str, Any]:
    """Wait for and inspect the latest completed file in the configured download directory."""
    dl = download_dir or Path(os.environ.get("STAGE5_DOWNLOAD_DIR") or (Path.home() / "Downloads"))
    if not dl.is_dir():
        raise IdlocError(CONFIG_ERROR, f"Download directory does not exist: {dl}")
    deadline = time.monotonic() + max(0.1, timeout_ms / 1000.0)
    temp_suffixes = (".crdownload", ".part", ".tmp", ".download")
    while True:
        files = [
            p for p in dl.iterdir()
            if p.is_file() and not p.name.startswith(".") and not p.name.endswith(temp_suffixes)
        ]
        if files:
            newest = max(files, key=lambda p: p.stat().st_mtime)
            size = newest.stat().st_size
            preview = ""
            if size <= 1 << 20:
                try:
                    preview = newest.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    preview = ""
            return {
                "filename": newest.name,
                "size": size,
                "mtime": newest.stat().st_mtime,
                "text": preview,
            }
        if time.monotonic() >= deadline:
            raise IdlocError(TIMEOUT, f"No completed download found in {dl} within {timeout_ms}ms")
        time.sleep(0.1)


def restart_app(restart_cmd: list[str] | str | None) -> None:
    if not restart_cmd:
        raise IdlocError(CONFIG_ERROR, "restart_app requires target_entry.restart_hook or cmd in runtime_profile.json")
    if isinstance(restart_cmd, str):
        proc = subprocess.run(restart_cmd, shell=True, capture_output=True, text=True, timeout=60)
    else:
        proc = subprocess.run(list(restart_cmd), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise IdlocError(CONFIG_ERROR, f"restart_app failed (rc={proc.returncode}): {proc.stderr.strip()}")
