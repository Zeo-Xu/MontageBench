#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Open-source Windows Desktop GUI Self-Test CLI (`cua-driver`).

Drop-in MIT-licensed CLI helper for MontageBench Build VMs, providing the
`cua-driver call <tool>` JSON stdin/stdout interface referenced in task briefs
for inspecting and interacting with desktop/web replicas during self-testing.

Dependencies (all included in the standard Build VM Python 3.12 stack):
  - Python 3.12 (Windows standard library `ctypes` / Win32 APIs)
  - Pillow (`PIL.ImageGrab`) for screenshots

Supported usage:
  cua-driver list
  cua-driver --list-tools
  cua-driver call <tool> ['{"x": 640, "y": 400}'] [--screenshot-out-file <path>]
  echo {"x": 640, "y": 400} | cua-driver call click
  cua-driver call screenshot --screenshot-out-file C:\\rebuild\\shot.png
"""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import io
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        # Ensure physical pixel coordinates match the 1280x800 viewport.
        user32.SetProcessDPIAware()
    except Exception:
        pass
else:
    user32 = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Win32 SendInput structures (Windows x64/x86 compatible)
# ---------------------------------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


VK_MAP: dict[str, int] = {
    "backspace": 0x08, "back": 0x08, "tab": 0x09, "return": 0x0D, "enter": 0x0D,
    "shift": 0x10, "ctrl": 0x11, "control": 0x11, "alt": 0x12, "menu": 0x12,
    "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "pageup": 0x21, "page_up": 0x21, "pagedown": 0x22, "page_down": 0x22,
    "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "insert": 0x2D, "delete": 0x2E, "del": 0x2E, "win": 0x5B, "super": 0x5B, "meta": 0x5B,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    **{str(i): 0x30 + i for i in range(10)},
    **{chr(ord("a") + i): 0x41 + i for i in range(26)},
}


def _require_windows() -> None:
    if sys.platform != "win32" or user32 is None:
        raise RuntimeError("cua-driver requires Windows (win32)")


def _screen_size() -> tuple[int, int]:
    _require_windows()
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def _send_inputs(items: list[INPUT]) -> None:
    _require_windows()
    arr = (INPUT * len(items))(*items)
    sent = user32.SendInput(len(items), ctypes.byref(arr), ctypes.sizeof(INPUT))
    if sent != len(items):
        raise OSError(f"SendInput sent {sent}/{len(items)} events (err={ctypes.get_last_error()})")


def _abs_coords(x: int, y: int) -> tuple[int, int]:
    sw, sh = _screen_size()
    ax = int(round(max(0, min(sw - 1, int(x))) * 65535 / max(1, sw - 1)))
    ay = int(round(max(0, min(sh - 1, int(y))) * 65535 / max(1, sh - 1)))
    return ax, ay


def _mouse_event(flags: int, x: int | None = None, y: int | None = None, data: int = 0) -> INPUT:
    dx, dy = (0, 0)
    if x is not None and y is not None:
        dx, dy = _abs_coords(x, y)
        flags |= MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE
    return INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=data & 0xFFFFFFFF, dwFlags=flags, time=0, dwExtraInfo=0))


def _vk_from_name(name: str) -> int:
    key = name.strip().lower()
    if key in VK_MAP:
        return VK_MAP[key]
    if len(key) == 1:
        vk = user32.VkKeyScanW(ord(key)) & 0xFF
        if vk != 0xFF:
            return vk
    raise ValueError(f"Unsupported key name: {name!r}")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------
def tool_screen_size(_: dict[str, Any]) -> dict[str, Any]:
    w, h = _screen_size()
    return {"width": w, "height": h}


def tool_screenshot(payload: dict[str, Any], out_file: str | None = None) -> dict[str, Any]:
    _require_windows()
    from PIL import ImageGrab

    region = payload.get("region")
    bbox = tuple(int(v) for v in region) if isinstance(region, (list, tuple)) and len(region) == 4 else None
    img = ImageGrab.grab(bbox=bbox, all_screens=False)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()

    target_path = out_file or payload.get("path") or payload.get("out_file")
    if target_path:
        p = Path(str(target_path))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return {"ok": True, "width": img.width, "height": img.height, "path": str(p), "bytes": len(raw)}

    return {
        "ok": True,
        "width": img.width,
        "height": img.height,
        "mime_type": "image/png",
        "image_base64": base64.b64encode(raw).decode("ascii"),
    }


def tool_move(payload: dict[str, Any]) -> dict[str, Any]:
    x, y = int(payload["x"]), int(payload["y"])
    _send_inputs([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, x, y)])
    return {"ok": True, "x": x, "y": y}


def tool_click(payload: dict[str, Any], button: str = "left", clicks: int = 1) -> dict[str, Any]:
    x, y = int(payload["x"]), int(payload["y"])
    btn = str(payload.get("button", button)).lower()
    down_flag, up_flag = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }[btn]
    _send_inputs([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, x, y)])
    time.sleep(0.02)
    for _ in range(int(payload.get("clicks", clicks))):
        _send_inputs([_mouse_event(down_flag), _mouse_event(up_flag)])
        time.sleep(0.04)
    return {"ok": True, "x": x, "y": y, "button": btn, "clicks": int(payload.get("clicks", clicks))}


def tool_drag(payload: dict[str, Any]) -> dict[str, Any]:
    x1, y1 = int(payload.get("from_x", payload.get("x1", 0))), int(payload.get("from_y", payload.get("y1", 0)))
    x2, y2 = int(payload.get("to_x", payload.get("x2", 0))), int(payload.get("to_y", payload.get("y2", 0)))
    steps = max(2, int(payload.get("steps", 12)))
    _send_inputs([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, x1, y1), _mouse_event(MOUSEEVENTF_LEFTDOWN)])
    for i in range(1, steps + 1):
        cx = int(round(x1 + (x2 - x1) * i / steps))
        cy = int(round(y1 + (y2 - y1) * i / steps))
        _send_inputs([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, cx, cy)])
        time.sleep(0.015)
    _send_inputs([_mouse_event(MOUSEEVENTF_LEFTUP)])
    return {"ok": True, "from": [x1, y1], "to": [x2, y2]}


def tool_scroll(payload: dict[str, Any]) -> dict[str, Any]:
    if "x" in payload and "y" in payload:
        _send_inputs([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, int(payload["x"]), int(payload["y"]))])
        time.sleep(0.02)
    direction = str(payload.get("direction", "down")).lower()
    amount = int(payload.get("amount", 3))
    delta = 120 * amount
    if direction in ("down", "left"):
        delta = -delta
    flag = MOUSEEVENTF_HWHEEL if direction in ("left", "right") else MOUSEEVENTF_WHEEL
    _send_inputs([_mouse_event(flag, data=delta)])
    return {"ok": True, "direction": direction, "amount": amount}


def tool_type_text(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("text", ""))
    events: list[INPUT] = []
    for ch in text:
        code = ord(ch)
        events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)))
        events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)))
    if events:
        _send_inputs(events)
    return {"ok": True, "length": len(text)}


def tool_press_key(payload: dict[str, Any]) -> dict[str, Any]:
    key = str(payload.get("key", ""))
    vk = _vk_from_name(key)
    _send_inputs([
        INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)),
        INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)),
    ])
    return {"ok": True, "key": key}


def tool_hotkey(payload: dict[str, Any]) -> dict[str, Any]:
    raw = payload.get("keys") or payload.get("hotkey") or ""
    keys = [k.strip() for k in raw.split("+") if k.strip()] if isinstance(raw, str) else [str(k) for k in raw]
    vks = [_vk_from_name(k) for k in keys]
    downs = [INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)) for vk in vks]
    ups = [INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)) for vk in reversed(vks)]
    _send_inputs(downs + ups)
    return {"ok": True, "keys": keys}


def tool_list_windows(payload: dict[str, Any]) -> dict[str, Any]:
    _require_windows()
    filter_pid = payload.get("pid")
    windows: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd: int, _: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if filter_pid is not None and int(pid.value) != int(filter_pid):
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        windows.append({
            "hwnd": hex(hwnd),
            "pid": int(pid.value),
            "title": buf.value,
            "rect": [rect.left, rect.top, rect.right, rect.bottom],
        })
        return True

    user32.EnumWindows(enum_cb, 0)
    return {"ok": True, "windows": windows}


def tool_focus_window(payload: dict[str, Any]) -> dict[str, Any]:
    _require_windows()
    hwnd_val = payload.get("hwnd")
    if isinstance(hwnd_val, str):
        hwnd = int(hwnd_val, 0)
    elif isinstance(hwnd_val, int):
        hwnd = hwnd_val
    else:
        title_sub = str(payload.get("title", "")).lower()
        matches = [w for w in tool_list_windows({"pid": payload.get("pid")})["windows"] if title_sub in w["title"].lower()]
        if not matches:
            return {"ok": False, "error": f"No visible window matching title={title_sub!r}"}
        hwnd = int(matches[0]["hwnd"], 16)
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return {"ok": True, "hwnd": hex(hwnd)}


def tool_launch_app(payload: dict[str, Any]) -> dict[str, Any]:
    cmd = payload.get("command") or payload.get("cmd") or payload.get("path")
    args = payload.get("args") or []
    cwd = payload.get("cwd")
    if not cmd:
        raise ValueError("Missing required field 'command' (or 'path')")
    argv = [str(cmd), *[str(a) for a in args]] if isinstance(cmd, str) else [str(x) for x in cmd]
    proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "pid": proc.pid}


TOOLS = {
    "screen_size": tool_screen_size,
    "get_screen_size": tool_screen_size,
    "screenshot": tool_screenshot,
    "move": tool_move,
    "mouse_move": tool_move,
    "click": lambda p: tool_click(p, button="left", clicks=1),
    "left_click": lambda p: tool_click(p, button="left", clicks=1),
    "double_click": lambda p: tool_click(p, button="left", clicks=2),
    "right_click": lambda p: tool_click(p, button="right", clicks=1),
    "drag": tool_drag,
    "scroll": tool_scroll,
    "type": tool_type_text,
    "type_text": tool_type_text,
    "key": tool_press_key,
    "press_key": tool_press_key,
    "hotkey": tool_hotkey,
    "list_windows": tool_list_windows,
    "focus_window": tool_focus_window,
    "bring_to_front": tool_focus_window,
    "launch_app": tool_launch_app,
}


def _read_stdin_payload() -> dict[str, Any]:
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Payload JSON must be an object")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cua-driver", description="Open-source Windows GUI self-test CLI for MontageBench.")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--list-tools", action="store_true", help="List available GUI tools as JSON")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", help="List available GUI tools as JSON")

    call_p = sub.add_parser("call", help="Invoke a GUI tool with optional JSON payload (positional, --json, or stdin)")
    call_p.add_argument("tool", help="Tool name (see `cua-driver list`)")
    call_p.add_argument("payload", nargs="?", default=None, help="Optional positional JSON payload")
    call_p.add_argument("--json", dest="json_arg", default=None, help="Inline JSON payload (overrides positional/stdin)")
    call_p.add_argument("--screenshot-out-file", default=None, help="Write PNG screenshot directly to file path")

    args = parser.parse_args(argv)
    if args.version:
        print("montagebench-cua-driver 1.0.0")
        return 0
    if args.list_tools or args.cmd == "list":
        print(json.dumps({"tools": sorted(TOOLS.keys())}, indent=2))
        return 0
    if args.cmd != "call":
        parser.print_help()
        return 2

    tool_name = args.tool.strip().lower()
    if tool_name not in TOOLS:
        print(json.dumps({"ok": False, "error": f"Unknown tool: {tool_name}", "available": sorted(TOOLS.keys())}))
        return 1

    try:
        raw_json = args.json_arg if args.json_arg is not None else args.payload
        payload = json.loads(raw_json) if raw_json is not None else _read_stdin_payload()
        if not isinstance(payload, dict):
            raise ValueError("Payload JSON must be an object")
        if tool_name == "screenshot":
            result = tool_screenshot(payload, out_file=args.screenshot_out_file)
        else:
            result = TOOLS[tool_name](payload)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
