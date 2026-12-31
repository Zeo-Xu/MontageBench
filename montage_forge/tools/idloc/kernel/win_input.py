# -*- coding: utf-8 -*-
"""kernel/win_input.py — Clean Windows physical input (`SendInput`), foreground
window control, window enumeration, and Win32 clipboard utilities.

100% generic, stdlib-only (`ctypes`), zero app-specific logic.
Win32 DLL handles are loaded lazily so this module imports cleanly on Linux/macOS
for cross-platform unit tests and offline gates.
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Any

from idloc.errors import CONFIG_ERROR, INPUT_ERROR, IdlocError

VK: dict[str, int] = {
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "left": 0x25,
    "arrowleft": 0x25,
    "up": 0x26,
    "arrowup": 0x26,
    "right": 0x27,
    "arrowright": 0x27,
    "down": 0x28,
    "arrowdown": 0x28,
    "pageup": 0x21,
    "pagedown": 0x22,
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "insert": 0x2D,
    "win": 0x5B,
    "meta": 0x5B,
    "apps": 0x5D,
    "capslock": 0x14,
    "printscreen": 0x2C,
    "pause": 0x13,
    "+": 0xBB,
    "-": 0xBD,
    "=": 0xBB,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    ";": 0xBA,
    "'": 0xDE,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    "`": 0xC0,
}
for _i in range(1, 25):
    VK[f"f{_i}"] = 0x6F + _i

EXTENDED_VKS: frozenset[int] = frozenset({
    0x24, 0x23, 0x25, 0x26, 0x27, 0x28, 0x21, 0x22, 0x2E, 0x2D, 0x5B, 0x5D,
})


def vk_of(key: str) -> int:
    """Resolve a normalized key name (e.g. 'Ctrl', 'ArrowDown', 'A', 'F5') to a Win32 VK code."""
    k = str(key).strip().lower()
    if k in VK:
        return VK[k]
    if len(k) == 1 and k.isalnum():
        return ord(k.upper())
    raise IdlocError(INPUT_ERROR, f"Unknown Windows virtual key: {key!r}")


def split_key_chord(combo: str) -> list[str]:
    """Split a normalized key chord like 'Ctrl+Shift+A' or 'Ctrl++' into parts."""
    s = str(combo).strip()
    if not s:
        raise IdlocError(INPUT_ERROR, "Empty key chord")
    if s == "+":
        return ["+"]
    if s.endswith("++"):
        return [p.strip() for p in s[:-2].split("+") if p.strip()] + ["+"]
    return [p.strip() for p in s.split("+") if p.strip()]


_WIN_CACHE: dict[str, Any] = {}


def _win32() -> tuple[Any, Any, Any]:
    """Lazily load Win32 user32, kernel32, and wintypes."""
    if sys.platform != "win32":
        raise IdlocError(CONFIG_ERROR, "Windows SendInput / Win32 APIs are only available on Windows")
    if "loaded" not in _WIN_CACHE:
        from ctypes import wintypes

        u = ctypes.windll.user32
        k32 = ctypes.windll.kernel32

        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.OpenClipboard.restype = wintypes.BOOL
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = wintypes.HANDLE
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.WindowFromPoint.restype = wintypes.HWND
        u.GetAncestor.restype = wintypes.HWND
        u.GetForegroundWindow.restype = wintypes.HWND
        k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k32.GlobalLock.restype = ctypes.c_void_p
        k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

        class MI(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        class KI(ctypes.Structure):
            _fields_ = [
                ("wVk", wintypes.WORD),
                ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        class HI(ctypes.Structure):
            _fields_ = [
                ("uMsg", wintypes.DWORD),
                ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD),
            ]

        class IU(ctypes.Union):
            _fields_ = [("mi", MI), ("ki", KI), ("hi", HI)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", IU)]

        _WIN_CACHE["u"] = u
        _WIN_CACHE["k32"] = k32
        _WIN_CACHE["wintypes"] = wintypes
        _WIN_CACHE["MI"] = MI
        _WIN_CACHE["KI"] = KI
        _WIN_CACHE["INPUT"] = INPUT
        _WIN_CACHE["loaded"] = True
    return _WIN_CACHE["u"], _WIN_CACHE["k32"], _WIN_CACHE["wintypes"]


class Input:
    """Win32 SendInput physical mouse & keyboard dispatcher."""

    def __init__(self) -> None:
        u, _, wintypes = _win32()
        self.w = int(u.GetSystemMetrics(0))
        self.h = int(u.GetSystemMetrics(1))
        pt = wintypes.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        self.x, self.y = int(pt.x), int(pt.y)
        self._last = (0.0, -9999, -9999)

    def _separate(self, x: float, y: float) -> None:
        """Prevent consecutive independent clicks at the same spot from merging into a double-click."""
        u, _, _ = _win32()
        t, lx, ly = self._last
        dt = u.GetDoubleClickTime() / 1000.0
        if abs(x - lx) <= u.GetSystemMetrics(36) and abs(y - ly) <= u.GetSystemMetrics(37):
            wait = dt + 0.05 - (time.monotonic() - t)
            if wait > 0:
                time.sleep(wait)

    def _send(self, *evs: Any) -> None:
        u, _, _ = _win32()
        INPUT = _WIN_CACHE["INPUT"]
        arr = (INPUT * len(evs))(*evs)
        if u.SendInput(len(evs), arr, ctypes.sizeof(INPUT)) != len(evs):
            raise IdlocError(CONFIG_ERROR, "Win32 SendInput failed")

    def _m(self, flags: int, data: int = 0) -> Any:
        INPUT = _WIN_CACHE["INPUT"]
        MI = _WIN_CACHE["MI"]
        e = INPUT()
        e.type = 0
        e.u.mi = MI(0, 0, data, flags, 0, None)
        return e

    def _k(self, vk: int, up: bool = False) -> Any:
        INPUT = _WIN_CACHE["INPUT"]
        KI = _WIN_CACHE["KI"]
        e = INPUT()
        e.type = 1
        flags = (0x0002 if up else 0) | (0x0001 if vk in EXTENDED_VKS else 0)
        e.u.ki = KI(vk, 0, flags, 0, None)
        return e

    def move(self, x: float, y: float) -> None:
        u, _, _ = _win32()
        xi, yi = int(round(x)), int(round(y))
        u.SetCursorPos(xi, yi)
        self._send(self._m(0x0001))
        self.x, self.y = xi, yi

    def glide(self, x: float, y: float, n: int = 6, dt: float = 0.012) -> None:
        x0, y0 = self.x, self.y
        for i in range(1, n + 1):
            self.move(x0 + (x - x0) * i / n, y0 + (y - y0) * i / n)
            time.sleep(dt)

    def hold(self, mods: tuple[str, ...] = ()) -> list[int]:
        vks = [vk_of(m) for m in mods]
        if vks:
            self._send(*[self._k(v) for v in vks])
            time.sleep(0.03)
        return vks

    def release(self, vks: list[int]) -> None:
        if vks:
            self._send(*[self._k(v, True) for v in reversed(vks)])
            time.sleep(0.03)

    def click(self, x: float, y: float, mods: tuple[str, ...] = ()) -> None:
        self._separate(x, y)
        self.glide(x, y)
        time.sleep(0.03)
        vks = self.hold(mods)
        try:
            self._send(self._m(0x0002))
            time.sleep(0.04)
            self._send(self._m(0x0004))
        finally:
            self.release(vks)
        self._last = (time.monotonic(), int(round(x)), int(round(y)))
        time.sleep(0.1)

    def multi_click(self, x: float, y: float, n: int = 2, mods: tuple[str, ...] = ()) -> None:
        self._separate(x, y)
        self.glide(x, y)
        time.sleep(0.03)
        vks = self.hold(mods)
        try:
            for _ in range(n):
                self._send(self._m(0x0002))
                time.sleep(0.02)
                self._send(self._m(0x0004))
                time.sleep(0.05)
        finally:
            self.release(vks)
        self._last = (time.monotonic(), int(round(x)), int(round(y)))
        time.sleep(0.1)

    def right_click(self, x: float, y: float, mods: tuple[str, ...] = ()) -> None:
        self.glide(x, y)
        time.sleep(0.03)
        vks = self.hold(mods)
        try:
            self._send(self._m(0x0008))
            time.sleep(0.04)
            self._send(self._m(0x0010))
        finally:
            self.release(vks)
        time.sleep(0.12)

    def drag(self, x0: float, y0: float, x1: float, y1: float, steps: int = 16, mods: tuple[str, ...] = ()) -> None:
        self.glide(x0, y0)
        time.sleep(0.05)
        vks = self.hold(mods)
        self._send(self._m(0x0002))
        time.sleep(0.12)
        try:
            for i in range(1, steps + 1):
                self.move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
                time.sleep(0.02)
            time.sleep(0.08)
        finally:
            self._send(self._m(0x0004))
            self.release(vks)
        time.sleep(0.12)

    def wheel(self, x: float, y: float, delta: float, mods: tuple[str, ...] = ()) -> None:
        self.glide(x, y)
        vks = self.hold(mods)
        try:
            self._send(self._m(0x0800, ctypes.c_uint32(int(round(delta))).value))
        finally:
            self.release(vks)
        time.sleep(0.15)

    def hwheel(self, x: float, y: float, delta: float, mods: tuple[str, ...] = ()) -> None:
        self.glide(x, y)
        vks = self.hold(mods)
        try:
            self._send(self._m(0x1000, ctypes.c_uint32(int(round(delta))).value))
        finally:
            self.release(vks)
        time.sleep(0.15)

    def type_keys(self, text: str, dt: float = 0.025) -> None:
        """Per-key virtual-key dispatch via VkKeyScanW (emits real keyDown/keyUp + keyCode);
        falls back to Unicode SendInput for characters without a keyboard layout VK mapping.
        """
        u, _, _ = _win32()
        for ch in str(text):
            if ch == "\n":
                self.press_keys("Enter")
                continue
            r = int(u.VkKeyScanW(ord(ch))) if ord(ch) < 0x10000 else -1
            if r == -1 or (r & 0xFF) == 0xFF:
                self.type_text(ch, dt=dt)
                continue
            vk = r & 0xFF
            sh = (r >> 8) & 0xFF
            mods: list[int] = []
            if sh & 1:
                mods.append(0x10)  # Shift
            if sh & 2:
                mods.append(0x11)  # Ctrl
            if sh & 4:
                mods.append(0x12)  # Alt
            evs = [self._k(m) for m in mods] + [self._k(vk), self._k(vk, True)] + [self._k(m, True) for m in reversed(mods)]
            self._send(*evs)
            time.sleep(dt)

    def type_text(self, text: str, dt: float = 0.02) -> None:
        """Unicode character-by-character SendInput (`KEYEVENTF_UNICODE`); `\\n` sends Enter."""
        INPUT = _WIN_CACHE["INPUT"]
        KI = _WIN_CACHE["KI"]
        for ch in str(text):
            if ch == "\n":
                self.press_keys("Enter")
                continue
            data = ch.encode("utf-16-le")
            for j in range(0, len(data), 2):
                cu = int.from_bytes(data[j:j + 2], "little")
                down = INPUT()
                down.type = 1
                down.u.ki = KI(0, cu, 0x0004, 0, None)
                up = INPUT()
                up.type = 1
                up.u.ki = KI(0, cu, 0x0004 | 0x0002, 0, None)
                self._send(down, up)
            time.sleep(dt)

    def press_keys(self, combo: str) -> None:
        vks = [vk_of(p) for p in split_key_chord(combo)]
        self._send(*[self._k(v) for v in vks])
        time.sleep(0.03)
        self._send(*[self._k(v, True) for v in reversed(vks)])
        time.sleep(0.05)


_INPUT_SINGLETON: Input | None = None


def inp() -> Input:
    global _INPUT_SINGLETON
    if _INPUT_SINGLETON is None:
        _INPUT_SINGLETON = Input()
    return _INPUT_SINGLETON


# ---------------------------------------------------------------------------
# Window management & clipboard helpers
# ---------------------------------------------------------------------------

def pid_of(hwnd: int) -> int:
    u, _, wintypes = _win32()
    p = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
    return int(p.value)


def top_windows(pid: int | None = None) -> list[tuple[int, str, tuple[int, int, int, int], int, str]]:
    """Return visible top-level windows as `(hwnd, title, (l, t, r, b), pid, class_name)`."""
    u, _, wintypes = _win32()
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    out: list[tuple[int, str, tuple[int, int, int, int], int, str]] = []

    def _cb(h: int, _lparam: int) -> bool:
        if not u.IsWindowVisible(h):
            return True
        p = pid_of(h)
        if pid is not None and p != pid:
            return True
        title_buf = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(h, title_buf, 512)
        cls_buf = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, cls_buf, 256)
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        out.append((int(h), title_buf.value, (int(r.left), int(r.top), int(r.right), int(r.bottom)), p, cls_buf.value))
        return True

    u.EnumWindows(EnumProc(_cb), 0)
    return out


def root_of(hwnd: int | None) -> int | None:
    if not hwnd:
        return None
    u, _, _ = _win32()
    return int(u.GetAncestor(hwnd, 2) or 0) or None


def fg(hwnd: int | None, settle: float = 0.12) -> bool:
    """Bring top-level window to foreground without sending stray Alt keystrokes."""
    if not hwnd:
        return False
    u, k32, _ = _win32()
    if u.GetForegroundWindow() == hwnd:
        return True
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    if u.SetForegroundWindow(hwnd) and u.GetForegroundWindow() == hwnd:
        time.sleep(settle)
        return True
    cur = k32.GetCurrentThreadId()
    fgw = u.GetForegroundWindow()
    other = u.GetWindowThreadProcessId(fgw, None) if fgw else 0
    attached = False
    try:
        if other and other != cur:
            attached = bool(u.AttachThreadInput(cur, other, True))
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if attached:
            u.AttachThreadInput(cur, other, False)
    time.sleep(settle)
    return bool(u.GetForegroundWindow() == hwnd)


def close_window(hwnd: int) -> None:
    u, _, _ = _win32()
    WM_CLOSE = 0x0010
    u.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def screen_rect() -> tuple[int, int, int, int]:
    u, _, _ = _win32()
    x, y = int(u.GetSystemMetrics(76)), int(u.GetSystemMetrics(77))
    return (x, y, x + int(u.GetSystemMetrics(78)), y + int(u.GetSystemMetrics(79)))


def clipboard_text() -> str:
    """Read CF_UNICODETEXT from Windows clipboard."""
    u, k32, _ = _win32()
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise IdlocError(CONFIG_ERROR, "Windows clipboard is busy")
    try:
        h = u.GetClipboardData(13)
        if not h:
            return ""
        p = k32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p).replace("\r\n", "\n")
        finally:
            k32.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def clipboard_clear() -> None:
    """Clear Windows clipboard without writing any new value."""
    u, _, _ = _win32()
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise IdlocError(CONFIG_ERROR, "Windows clipboard is busy")
    try:
        u.EmptyClipboard()
    finally:
        u.CloseClipboard()
