# -*- coding: utf-8 -*-
"""kernel/cdp_backend.py — Production live Chrome DevTools Protocol (CDP) backend
implementing `BackendAdapter` with ZERO mandatory third-party dependencies.

Features:
- Built-in RFC 6455 stdlib WebSocket client (`_SimpleWS`), automatically using
  `websocket-client` if installed.
- Symmetric `--target replica` (`[data-testid~="<ID>"]`) vs `--target orig`
  (`ORIG_MAP.tsv` locator + declarative `state_rules` + `kbd_echo`).
- Trusted CDP physical mouse/keyboard/wheel/drag input dispatch.
- Sandboxed `cdp_eval_on` with outer global shadowing + synchronous `MutationObserver`
  check raising `KERNEL_MUTATION_VIOLATION` on any DOM mutation.
- Automatic `Page.javascriptDialogOpening` handling obeying `dialog_policy`.
- Real `Accessibility.getPartialAXTree` probing (`role_source="idloc_ax"`).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.parse
import urllib.request
from typing import Any

from idloc.errors import (
    CONFIG_ERROR,
    INPUT_ERROR,
    KERNEL_MUTATION_VIOLATION,
    NOT_FOUND,
    TIMEOUT,
    IdlocError,
)
from idloc.kernel import cdp_js as JS
from idloc.kernel import locator_dsl as DSL
from idloc.kernel import os_channels
from idloc.kernel.backends import BackendAdapter, Element, ElementGeometry, GeometryBox

_SKIP_URL_PREFIXES = (
    "devtools://", "edge://", "chrome://", "chrome-extension://", "extension://", "about:blank#blocked",
)

_STATELESS_IDEMPOTENT_CDP_METHODS = frozenset({
    "Page.enable",
    "Accessibility.enable",
    "Runtime.evaluate",
})

_MODIFIER_BITS = {"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "win": 4, "shift": 8}

_MODIFIER_KEY_SPECS: dict[str, tuple[str, str, int, int]] = {
    "alt": ("Alt", "AltLeft", 18, 1),
    "ctrl": ("Control", "ControlLeft", 17, 2),
    "control": ("Control", "ControlLeft", 17, 2),
    "meta": ("Meta", "MetaLeft", 91, 4),
    "cmd": ("Meta", "MetaLeft", 91, 4),
    "win": ("Meta", "MetaLeft", 91, 4),
    "shift": ("Shift", "ShiftLeft", 16, 8),
}

_SHIFTED_PUNCT: dict[str, tuple[str, int]] = {
    "!": ("Digit1", 49), "@": ("Digit2", 50), "#": ("Digit3", 51), "$": ("Digit4", 52),
    "%": ("Digit5", 53), "^": ("Digit6", 54), "&": ("Digit7", 55), "*": ("Digit8", 56),
    "(": ("Digit9", 57), ")": ("Digit0", 48), "_": ("Minus", 189), "+": ("Equal", 187),
    "{": ("BracketLeft", 219), "}": ("BracketRight", 221), "|": ("Backslash", 220),
    ":": ("Semicolon", 186), '"': ("Quote", 222), "<": ("Comma", 188), ">": ("Period", 190),
    "?": ("Slash", 191), "~": ("Backquote", 192),
}
_UNSHIFTED_PUNCT: dict[str, tuple[str, int]] = {
    "-": ("Minus", 189), "=": ("Equal", 187), "[": ("BracketLeft", 219), "]": ("BracketRight", 221),
    "\\": ("Backslash", 220), ";": ("Semicolon", 186), "'": ("Quote", 222), ",": ("Comma", 188),
    ".": ("Period", 190), "/": ("Slash", 191), "`": ("Backquote", 192), " ": ("Space", 32),
}

_SPECIAL_KEYS: dict[str, tuple[str, str, int]] = {
    "enter": ("Enter", "Enter", 13),
    "return": ("Enter", "Enter", 13),
    "tab": ("Tab", "Tab", 9),
    "escape": ("Escape", "Escape", 27),
    "esc": ("Escape", "Escape", 27),
    "backspace": ("Backspace", "Backspace", 8),
    "delete": ("Delete", "Delete", 46),
    "space": (" ", "Space", 32),
    "arrowleft": ("ArrowLeft", "ArrowLeft", 37),
    "left": ("ArrowLeft", "ArrowLeft", 37),
    "arrowup": ("ArrowUp", "ArrowUp", 38),
    "up": ("ArrowUp", "ArrowUp", 38),
    "arrowright": ("ArrowRight", "ArrowRight", 39),
    "right": ("ArrowRight", "ArrowRight", 39),
    "arrowdown": ("ArrowDown", "ArrowDown", 40),
    "down": ("ArrowDown", "ArrowDown", 40),
    "home": ("Home", "Home", 36),
    "end": ("End", "End", 35),
    "pageup": ("PageUp", "PageUp", 33),
    "pagedown": ("PageDown", "PageDown", 34),
}
for _fi in range(1, 13):
    _SPECIAL_KEYS[f"f{_fi}"] = (f"F{_fi}", f"F{_fi}", 111 + _fi)


class _SimpleWS:
    """Minimal RFC 6455 text WebSocket client built purely on Python stdlib `socket`."""

    def __init__(self, url: str, timeout: float = 30.0):
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("ws",):
            raise IdlocError(CONFIG_ERROR, f"Unsupported CDP WebSocket scheme: {parsed.scheme!r}")
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._buf = bytearray()

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self._sock.sendall(req)

        header_bytes = self._read_until(b"\r\n\r\n")
        status_line = header_bytes.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if "101" not in status_line:
            self.close()
            raise IdlocError(CONFIG_ERROR, f"CDP WebSocket handshake failed: {status_line}")

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket closed by remote peer")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _read_until(self, marker: bytes) -> bytes:
        while True:
            idx = self._buf.find(marker)
            if idx != -1:
                out = bytes(self._buf[:idx + len(marker)])
                del self._buf[:idx + len(marker)]
                return out
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket closed during HTTP handshake")
            self._buf.extend(chunk)

    def send(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])  # FIN + text frame
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x8A, 0x80 | min(125, len(payload))])
        header.extend(mask)
        body = payload[:125]
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(body))
        self._sock.sendall(bytes(header) + masked)

    def recv(self) -> str:
        fragments: list[bytes] = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            data = self._read_exact(length)
            if mask is not None:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:  # close
                raise ConnectionError("WebSocket closed")
            if opcode == 0x9:  # ping
                self._send_pong(data)
                continue
            if opcode == 0xA:  # pong
                continue
            fragments.append(data)
            if fin:
                return b"".join(fragments).decode("utf-8")

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass


def _open_ws(url: str, timeout: float = 30.0) -> Any:
    try:
        import websocket  # type: ignore[import-not-found]

        return websocket.create_connection(url, timeout=timeout, suppress_origin=True)
    except ImportError:
        return _SimpleWS(url, timeout=timeout)


class CdpBackend(BackendAdapter):
    """Live Chrome DevTools Protocol backend for Web & Electron apps."""

    backend_kind: str = "cdp"

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 9222,
        page_url: str | None = None,
        target: str = "orig",
        orig_map: dict[str, dict[str, str]] | None = None,
        dialog_policy: str = "auto_accept",
        download_dir: str | None = None,
        restart_cmd: list[str] | str | None = None,
        timeout: float = 30.0,
    ):
        self.host = host
        self.port = int(port)
        self.page_url = page_url
        self.target = target
        self.orig_map = orig_map or {}
        self.dialog_policy = dialog_policy
        self.download_dir = download_dir
        self.restart_cmd = restart_cmd
        self.timeout = float(timeout)
        self._ws: Any = None
        self._target_id: str | None = None
        self._msg_id = 0
        self._mouse_pos: tuple[float, float] = (0.0, 0.0)
        self._parsed_loc_cache: dict[str, DSL.ParsedLocator] = {}
        self._parsed_state_cache: dict[str, DSL.ParsedStateRules] = {}

    # ------------------------------------------------------------ Connection & JSON-RPC
    def _list_pages(self) -> list[dict[str, Any]]:
        url = f"http://{self.host}:{self.port}/json/list"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                pages = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise IdlocError(CONFIG_ERROR, f"CDP endpoint {url} unreachable: {exc}") from exc
        out = [
            p for p in pages
            if p.get("type") == "page" and not str(p.get("url", "")).startswith(_SKIP_URL_PREFIXES)
        ]
        if self.page_url:
            out = [p for p in out if self.page_url in str(p.get("url", ""))]
        return out

    def _bind(self, page: dict[str, Any]) -> None:
        self.close()
        ws_url = page.get("webSocketDebuggerUrl")
        if not ws_url:
            raise IdlocError(CONFIG_ERROR, f"Page target {page.get('id')} has no webSocketDebuggerUrl")
        self._ws = _open_ws(ws_url, timeout=self.timeout)
        self._target_id = str(page.get("id"))
        self._msg_id = 0
        try:
            self.call("Page.enable")
        except Exception:
            pass

    def close(self) -> None:
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
            self._ws = None

    def ensure_session(self, retry_s: float = 15.0) -> None:
        deadline = time.monotonic() + retry_s
        while True:
            pages = self._list_pages()
            if pages:
                if self._ws is not None and any(str(p.get("id")) == self._target_id for p in pages):
                    try:
                        vp = self.evaluate(JS.VIEWPORT)
                        if isinstance(vp, dict) and vp.get("vis") == "visible":
                            return
                    except Exception:
                        pass
                cands: list[tuple[dict[str, Any], dict[str, Any]]] = []
                for p in pages:
                    try:
                        self._bind(p)
                        vp = self.evaluate(JS.VIEWPORT)
                        if isinstance(vp, dict):
                            cands.append((p, vp))
                    except Exception:
                        continue
                visible = [c for c in cands if c[1].get("vis") == "visible"]
                non_blank = [c for c in visible if not str(c[1].get("url", "")).startswith("about:")]
                pool = non_blank or visible or cands
                focused = [c for c in pool if c[1].get("focus")]
                chosen = (focused or pool)[0][0] if pool else None
                if chosen is not None:
                    if str(chosen.get("id")) != self._target_id or self._ws is None:
                        self._bind(chosen)
                    return
            if time.monotonic() >= deadline:
                raise IdlocError(CONFIG_ERROR, f"No ready CDP page found on {self.host}:{self.port}")
            time.sleep(0.4)

    def _handle_event(self, msg: dict[str, Any]) -> None:
        if msg.get("method") == "Page.javascriptDialogOpening":
            accept = self.dialog_policy != "auto_dismiss"
            try:
                self._msg_id += 1
                self._ws.send(json.dumps({
                    "id": self._msg_id,
                    "method": "Page.handleJavaScriptDialog",
                    "params": {"accept": accept},
                }))
            except Exception:
                pass

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        max_attempts = 2 if method in _STATELESS_IDEMPOTENT_CDP_METHODS else 1
        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            if self._ws is None:
                self.ensure_session()
            self._msg_id += 1
            req_id = self._msg_id
            try:
                self._ws.send(json.dumps({"id": req_id, "method": method, "params": params}))
                while True:
                    msg = json.loads(self._ws.recv())
                    if "id" not in msg:
                        self._handle_event(msg)
                        continue
                    if msg.get("id") == req_id:
                        if "error" in msg:
                            raise IdlocError(CONFIG_ERROR, f"CDP {method}: {msg['error'].get('message', msg['error'])}")
                        return msg.get("result") or {}
            except IdlocError:
                raise
            except Exception as exc:
                last_exc = exc
                self.close()
                if attempt + 1 < max_attempts:
                    time.sleep(0.25)
                    continue
                raise IdlocError(CONFIG_ERROR, f"CDP transport error on {method}: {exc}") from exc
        raise IdlocError(CONFIG_ERROR, f"CDP transport error on {method}: {last_exc}")

    def evaluate(self, expression: str, *, by_value: bool = True) -> Any:
        res = self.call("Runtime.evaluate", expression=expression, returnByValue=by_value, awaitPromise=False)
        if "exceptionDetails" in res:
            desc = (res["exceptionDetails"].get("exception") or {}).get("description") or res["exceptionDetails"].get("text")
            raise IdlocError(CONFIG_ERROR, f"CDP evaluate error: {desc}")
        r = res.get("result") or {}
        return r.get("value") if by_value else r

    def _call_fn_on(self, object_id: str, fn_decl: str, args: list[Any] | None = None, *, by_value: bool = True) -> Any:
        cdp_args = [{"value": a} for a in (args or [])]
        res = self.call(
            "Runtime.callFunctionOn",
            objectId=object_id,
            functionDeclaration=fn_decl,
            arguments=cdp_args,
            returnByValue=by_value,
            awaitPromise=False,
        )
        if "exceptionDetails" in res:
            desc = (res["exceptionDetails"].get("exception") or {}).get("description") or res["exceptionDetails"].get("text")
            raise IdlocError(CONFIG_ERROR, f"CDP callFunctionOn error: {desc}")
        r = res.get("result") or {}
        return r.get("value") if by_value else r

    def _array_object_ids(self, arr_obj_id: str) -> list[str]:
        props = self.call("Runtime.getProperties", objectId=arr_obj_id, ownProperties=True).get("result") or []
        indexed: list[tuple[int, str]] = []
        for p in props:
            name = p.get("name", "")
            val = p.get("value") or {}
            if name.isdigit() and val.get("objectId"):
                indexed.append((int(name), str(val["objectId"])))
        indexed.sort(key=lambda x: x[0])
        return [oid for _, oid in indexed]

    def _root_object_id(self, within: Element | None) -> str:
        if within is not None:
            return str(within._native_ref["objectId"])
        doc = self.evaluate("window", by_value=False)
        return str(doc["objectId"])

    # ------------------------------------------------------------ ORIG_MAP parsing cache
    def _parsed_locator(self, target_id: str) -> DSL.ParsedLocator:
        if target_id not in self._parsed_loc_cache:
            row = self.orig_map.get(target_id)
            if not row or not row.get("locator"):
                raise IdlocError(CONFIG_ERROR, f"Missing ORIG_MAP.tsv locator for `{target_id}`", target_id=target_id)
            self._parsed_loc_cache[target_id] = DSL.parse_locator(row["locator"])
        return self._parsed_loc_cache[target_id]

    def _parsed_state_rules(self, target_id: str) -> DSL.ParsedStateRules:
        if target_id not in self._parsed_state_cache:
            row = self.orig_map.get(target_id) or {}
            self._parsed_state_cache[target_id] = DSL.parse_state_rules(row.get("state_rules", ""))
        return self._parsed_state_cache[target_id]

    # ------------------------------------------------------------ BackendAdapter contract
    def resolve_elements(self, target_id: str, *, within: Element | None = None) -> list[Any]:
        self.ensure_session()
        root_oid = self._root_object_id(within)
        if self.target == "replica":
            arr = self._call_fn_on(root_oid, JS.QUERY_REPLICA, [target_id, False], by_value=False)
            oids = self._array_object_ids(str(arr["objectId"]))
            return [{"objectId": oid, "logical_id": target_id, "transparent": False} for oid in oids]

        loc = self._parsed_locator(target_id)
        if loc.is_kbd_echo:
            assert loc.kbd_focus is not None and loc.kbd_echo is not None
            focus_arr = self._call_fn_on(
                root_oid, JS.QUERY_ORIG_CHAIN,
                [[s.to_dict() for s in loc.kbd_focus.segments], loc.transparent],
                by_value=False,
            )
            f_oids = self._array_object_ids(str(focus_arr["objectId"]))
            if not f_oids:
                return []
            # Focus and step once, then resolve echo element
            focus_ref = {"objectId": f_oids[0], "logical_id": target_id, "transparent": loc.transparent}
            self.dispatch_input("click", Element(target_id, "cdp", focus_ref, None), {})  # type: ignore[arg-type]
            self._dispatch_key_chord(loc.kbd_step_key)
            echo_arr = self._call_fn_on(
                root_oid, JS.QUERY_ORIG_CHAIN,
                [[s.to_dict() for s in loc.kbd_echo.segments], loc.transparent],
                by_value=False,
            )
            e_oids = self._array_object_ids(str(echo_arr["objectId"]))
            return [{"objectId": oid, "logical_id": target_id, "transparent": loc.transparent} for oid in e_oids]

        arr = self._call_fn_on(
            root_oid,
            JS.QUERY_ORIG_CHAIN,
            [[s.to_dict() for s in loc.segments], loc.transparent],
            by_value=False,
        )
        oids = self._array_object_ids(str(arr["objectId"]))
        return [{"objectId": oid, "logical_id": target_id, "transparent": loc.transparent} for oid in oids]

    def cdp_eval_on_native(self, native_ref: Any, fn_js: str, args: tuple[Any, ...]) -> Any:
        res = self._call_fn_on(str(native_ref["objectId"]), JS.SANDBOXED_EVAL, [fn_js, list(args)], by_value=True)
        if isinstance(res, dict) and res.get("__idloc_mutation__"):
            raise IdlocError(
                KERNEL_MUTATION_VIOLATION,
                f"cdp_eval_on mutated DOM ({res.get('count')} mutation records)",
            )
        return res.get("value") if isinstance(res, dict) else res

    def geometry_native(self, native_ref: Any) -> ElementGeometry:
        info = self._call_fn_on(
            str(native_ref["objectId"]),
            JS.GEOMETRY_INFO,
            [bool(native_ref.get("transparent", False))],
            by_value=True,
        )
        rb = info.get("raw_box") or [0.0, 0.0, 0.0, 0.0]
        vb = info.get("visible_box") or [0.0, 0.0, 0.0, 0.0]
        return ElementGeometry(
            raw_box=GeometryBox(float(rb[0]), float(rb[1]), float(rb[2]), float(rb[3])),
            visible_box=GeometryBox(float(vb[0]), float(vb[1]), float(vb[2]), float(vb[3])),
            clipped=bool(info.get("clipped", False)),
            occluded=bool(info.get("occluded", False)),
            visible_fraction=float(info.get("visible_fraction", 0.0)),
        )

    # ------------------------------------------------------------ Physical input via CDP Input domain
    def _point_in_element(self, target: Element, rx: float = 0.5, ry: float = 0.5) -> tuple[float, float]:
        geom = self.geometry_native(target._native_ref)
        vb = geom.visible_box
        if geom.visible_fraction <= 0.0 or vb.width <= 0 or vb.height <= 0:
            raise IdlocError(NOT_FOUND, f"Element {target.logical_id} has no visible box for input", target_id=target.logical_id)
        return vb.x + vb.width * rx, vb.y + vb.height * ry

    def _glide(self, x: float, y: float, steps: int = 5, buttons: int = 0) -> None:
        x0, y0 = self._mouse_pos
        for i in range(1, steps + 1):
            nx = x0 + (x - x0) * (i / steps)
            ny = y0 + (y - y0) * (i / steps)
            params: dict[str, Any] = {"type": "mouseMoved", "x": nx, "y": ny}
            if buttons:
                params["buttons"] = buttons
            self.call("Input.dispatchMouseEvent", **params)
            time.sleep(0.01)
        self._mouse_pos = (x, y)

    def _dispatch_key_chord(self, chord: str) -> None:
        raw = str(chord or "").strip()
        if raw == "+":
            parts = ["+"]
        elif raw.endswith("++"):
            parts = [*[p.strip() for p in raw[:-2].split("+") if p.strip()], "+"]
        else:
            parts = [p.strip() for p in raw.split("+") if p.strip()]
        if not parts:
            raise IdlocError(INPUT_ERROR, f"Empty key chord: {chord!r}")
        mod_bits = 0
        key_part = parts[-1]
        for p in parts[:-1]:
            bit = _MODIFIER_BITS.get(p.lower())
            if bit is None:
                raise IdlocError(INPUT_ERROR, f"Unknown modifier key {p!r} in {chord!r}")
            mod_bits |= bit

        low = key_part.lower()
        if low in _SPECIAL_KEYS:
            key, code, vk = _SPECIAL_KEYS[low]
        elif len(key_part) == 1:
            key = key_part
            code = f"Key{key_part.upper()}" if key_part.isalpha() else f"Digit{key_part}" if key_part.isdigit() else ""
            vk = ord(key_part.upper())
        else:
            key, code, vk = key_part, key_part, 0

        self.call(
            "Input.dispatchKeyEvent",
            type="rawKeyDown" if mod_bits else "keyDown",
            modifiers=mod_bits,
            windowsVirtualKeyCode=vk,
            nativeVirtualKeyCode=vk,
            key=key,
            code=code,
        )
        if not mod_bits and len(key) == 1:
            self.call("Input.dispatchKeyEvent", type="char", text=key, unmodifiedText=key)
        self.call(
            "Input.dispatchKeyEvent",
            type="keyUp",
            modifiers=mod_bits,
            windowsVirtualKeyCode=vk,
            nativeVirtualKeyCode=vk,
            key=key,
            code=code,
        )

    def _hold_mods(self, mods: list[str] | tuple[str, ...] | None) -> tuple[int, list[tuple[str, str, int, int]]]:
        bits = 0
        held: list[tuple[str, str, int, int]] = []
        for m in (mods or ()):
            spec = _MODIFIER_KEY_SPECS.get(str(m).strip().lower())
            if spec is None:
                raise IdlocError(INPUT_ERROR, f"Unknown modifier key: {m!r}")
            if not (bits & spec[3]):
                bits |= spec[3]
                held.append(spec)
                self.call(
                    "Input.dispatchKeyEvent",
                    type="rawKeyDown",
                    modifiers=bits,
                    windowsVirtualKeyCode=spec[2],
                    nativeVirtualKeyCode=spec[2],
                    key=spec[0],
                    code=spec[1],
                )
        return bits, held

    def _release_mods(self, held: list[tuple[str, str, int, int]]) -> None:
        bits = 0
        for spec in held:
            bits |= spec[3]
        for spec in reversed(held):
            bits &= ~spec[3]
            self.call(
                "Input.dispatchKeyEvent",
                type="keyUp",
                modifiers=bits,
                windowsVirtualKeyCode=spec[2],
                nativeVirtualKeyCode=spec[2],
                key=spec[0],
                code=spec[1],
            )

    def _dispatch_char_key(self, ch: str) -> None:
        if ch == "\n":
            self._dispatch_key_chord("Enter")
            return
        mod_bits = 0
        if ch.isalpha():
            code = f"Key{ch.upper()}"
            vk = ord(ch.upper())
            if ch.isupper():
                mod_bits = 8
        elif ch.isdigit():
            code = f"Digit{ch}"
            vk = ord(ch)
        elif ch in _SHIFTED_PUNCT:
            code, vk = _SHIFTED_PUNCT[ch]
            mod_bits = 8
        elif ch in _UNSHIFTED_PUNCT:
            code, vk = _UNSHIFTED_PUNCT[ch]
        else:
            # Non-ASCII / IME character: fall back to Input.insertText
            self.call("Input.insertText", text=ch)
            return

        self.call(
            "Input.dispatchKeyEvent",
            type="keyDown",
            modifiers=mod_bits,
            windowsVirtualKeyCode=vk,
            nativeVirtualKeyCode=vk,
            key=ch,
            code=code,
            text=ch,
            unmodifiedText=ch,
        )
        self.call(
            "Input.dispatchKeyEvent",
            type="keyUp",
            modifiers=mod_bits,
            windowsVirtualKeyCode=vk,
            nativeVirtualKeyCode=vk,
            key=ch,
            code=code,
        )

    def dispatch_input(self, gesture_class: str, target: Element | None, payload: dict[str, Any]) -> None:
        self.ensure_session()
        mods = payload.get("mods") or ()
        if gesture_class in ("click", "focus", "click_at"):
            assert target is not None
            x, y = self._point_in_element(target, float(payload.get("rx", 0.5)), float(payload.get("ry", 0.5)))
            self._glide(x, y)
            mod_bits, held = self._hold_mods(mods)
            try:
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1, modifiers=mod_bits)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1, modifiers=mod_bits)
            finally:
                self._release_mods(held)
        elif gesture_class == "double_click":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            self._glide(x, y)
            mod_bits, held = self._hold_mods(mods)
            try:
                for cnt in (1, 2):
                    self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=cnt, modifiers=mod_bits)
                    self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=cnt, modifiers=mod_bits)
            finally:
                self._release_mods(held)
        elif gesture_class == "right_click":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            self._glide(x, y)
            mod_bits, held = self._hold_mods(mods)
            try:
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="right", clickCount=1, modifiers=mod_bits)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="right", clickCount=1, modifiers=mod_bits)
            finally:
                self._release_mods(held)
        elif gesture_class in ("hover", "move_away"):
            assert target is not None
            x, y = self._point_in_element(target, float(payload.get("rx", 0.5)), float(payload.get("ry", 0.5)))
            self._glide(x, y)
        elif gesture_class == "wheel":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            self._glide(x, y)
            mod_bits, held = self._hold_mods(mods)
            try:
                self.call(
                    "Input.dispatchMouseEvent",
                    type="mouseWheel",
                    x=x,
                    y=y,
                    deltaX=float(payload.get("delta_x", 0.0)),
                    deltaY=float(payload.get("delta_y", 120.0)),
                    modifiers=mod_bits,
                )
            finally:
                self._release_mods(held)
        elif gesture_class == "drag":
            assert target is not None
            dst: Element = payload["target"]
            x0, y0 = self._point_in_element(target, float(payload.get("src_rx", 0.5)), float(payload.get("src_ry", 0.5)))
            x1, y1 = self._point_in_element(dst, float(payload.get("dst_rx", 0.5)), float(payload.get("dst_ry", 0.5)))
            self._glide(x0, y0)
            mod_bits, held = self._hold_mods(mods)
            try:
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x0, y=y0, button="left", clickCount=1, modifiers=mod_bits)
                for i in range(1, 13):
                    nx = x0 + (x1 - x0) * (i / 12)
                    ny = y0 + (y1 - y0) * (i / 12)
                    self.call("Input.dispatchMouseEvent", type="mouseMoved", x=nx, y=ny, buttons=1, modifiers=mod_bits)
                    time.sleep(0.012)
                self._mouse_pos = (x1, y1)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x1, y=y1, button="left", clickCount=1, modifiers=mod_bits)
            finally:
                self._release_mods(held)
        elif gesture_class == "type_text":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            self._glide(x, y)
            self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
            self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
            text = str(payload.get("text", ""))
            for ch in text:
                if ch == "\n":
                    self._dispatch_key_chord("Enter")
                else:
                    self.call("Input.insertText", text=ch)
                    time.sleep(0.015)
        elif gesture_class == "type_keys_text":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            self._glide(x, y)
            self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
            self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
            for ch in str(payload.get("text", "")):
                self._dispatch_char_key(ch)
                time.sleep(0.018)
        elif gesture_class == "press_keys":
            if target is not None:
                x, y = self._point_in_element(target, 0.5, 0.5)
                self._glide(x, y)
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
            self._dispatch_key_chord(str(payload["keys"]))
        elif gesture_class.startswith("canvas_op:"):
            assert target is not None
            if all(k in payload for k in ("x0", "y0", "x1", "y1")):
                x0, y0 = self._point_in_element(target, float(payload["x0"]), float(payload["y0"]))
                x1, y1 = self._point_in_element(target, float(payload["x1"]), float(payload["y1"]))
                self._glide(x0, y0)
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x0, y=y0, button="left", clickCount=1)
                self._glide(x1, y1, steps=12, buttons=1)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x1, y=y1, button="left", clickCount=1)
            else:
                rx = float(payload.get("rx", payload.get("x", 0.5)))
                ry = float(payload.get("ry", payload.get("y", 0.5)))
                x, y = self._point_in_element(target, rx, ry)
                self._glide(x, y)
                self.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
                self.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
        else:
            raise IdlocError(INPUT_ERROR, f"Unsupported CDP gesture_class: {gesture_class!r}")

    # ------------------------------------------------------------ Native read & AX probing
    def read_native(self, kind: str, target: Element | None, payload: dict[str, Any]) -> Any:
        if kind == "settle":
            time.sleep(max(0.0, float(payload.get("ms", 0)) / 1000.0))
            return None
        assert target is not None
        oid = str(target._native_ref["objectId"])

        if kind == "read_text":
            return self._call_fn_on(oid, JS.READ_TEXT)
        if kind == "read_value":
            return self._call_fn_on(oid, JS.READ_VALUE)
        if kind == "read_range":
            return self._call_fn_on(oid, JS.READ_RANGE)
        if kind == "read_color":
            return self._call_fn_on(oid, JS.READ_COLOR)
        if kind in ("is_checked", "is_selected", "is_expanded", "is_enabled"):
            sk = kind[3:]
            if self.target == "orig":
                rules = self._parsed_state_rules(target.logical_id)
                if sk in rules.binary:
                    return self._call_fn_on(oid, JS.ORIG_STATE_EVAL, [rules.binary[sk].to_dict()])
            return self._call_fn_on(oid, JS.STATE_BINARY, [sk])
        if kind == "read_enum":
            if self.target == "orig":
                rules = self._parsed_state_rules(target.logical_id)
                if rules.enum_branches:
                    return self._call_fn_on(oid, JS.ORIG_ENUM_EVAL, [[b.to_dict() for b in rules.enum_branches]])
            return self._call_fn_on(oid, JS.STATE_ENUM)
        if kind == "has_focus":
            return self._call_fn_on(oid, JS.HAS_FOCUS)
        if kind == "text_style":
            return self._call_fn_on(oid, JS.TEXT_STYLE)
        if kind == "caret_state":
            return self._call_fn_on(oid, JS.CARET_STATE)
        if kind == "char_before_caret":
            return self._call_fn_on(oid, JS.CHAR_BEFORE_CARET)
        if kind == "read_combobox_selection":
            return self._call_fn_on(oid, JS.COMBOBOX_SELECTION)
        if kind == "read_visible_document":
            return self._call_fn_on(oid, JS.READ_VISIBLE_DOCUMENT)
        if kind == "read_text_blocks":
            return self._call_fn_on(oid, JS.READ_TEXT_BLOCKS)
        if kind == "read_form_controls":
            return self._call_fn_on(oid, JS.READ_FORM_CONTROLS)
        if kind == "read_leaves":
            return self._call_fn_on(oid, JS.READ_LEAVES)
        if kind == "tree_state":
            return self._call_fn_on(oid, JS.TREE_STATE)
        if kind == "scroll_state":
            return self._call_fn_on(oid, JS.SCROLL_STATE)
        if kind == "canvas_text_boxes":
            return self._call_fn_on(oid, JS.CANVAS_TEXT_BOXES)
        if kind == "free_spot":
            return self._call_fn_on(oid, JS.FREE_SPOT)
        if kind == "line_geometry":
            return self._call_fn_on(oid, JS.LINE_GEOMETRY)
        if kind == "connected_elements":
            return self._call_fn_on(oid, JS.CONNECTED_ELEMENTS)
        if kind == "geometry":
            return self._call_fn_on(oid, JS.WEB_GEOMETRY)
        if kind == "name_of":
            return self._call_fn_on(oid, JS.NAME_OF)
        if kind == "read_selection":
            return self._call_fn_on(oid, JS.READ_SELECTION)
        if kind == "read_leaf_boxes":
            return self._call_fn_on(oid, JS.READ_LEAF_BOXES)
        if kind == "read_dialogs":
            return self._call_fn_on(oid, JS.READ_DIALOGS)
        if kind == "read_popups":
            return self._call_fn_on(oid, JS.READ_POPUPS)
        if kind == "find_named_member":
            res = self._call_fn_on(oid, JS.FIND_NAMED_MEMBER, [payload["name"]], by_value=False)
            return {"objectId": res["objectId"], "logical_id": target.logical_id, "transparent": False} if res.get("objectId") else None
        if kind == "related_row":
            res = self._call_fn_on(oid, JS.RELATED_ROW, by_value=False)
            return {"objectId": res["objectId"], "logical_id": payload["row_id"], "transparent": False} if res.get("objectId") else None
        if kind == "related_host":
            res = self._call_fn_on(oid, JS.RELATED_HOST, by_value=False)
            return {"objectId": res["objectId"], "logical_id": payload["host_id"], "transparent": False} if res.get("objectId") else None
        if kind == "containing_cell":
            res = self._call_fn_on(oid, JS.CONTAINING_CELL, by_value=False)
            return {"objectId": res["objectId"], "logical_id": payload["cell_id"], "transparent": False} if res.get("objectId") else None
        if kind == "wait_ui_quiet":
            quiet_s = max(0.05, float(payload.get("quiet_ms", 150)) / 1000.0)
            timeout_s = max(0.2, float(payload.get("timeout_ms", 5000)) / 1000.0)
            deadline = time.monotonic() + timeout_s
            last_sig = self._call_fn_on(oid, JS.SUBTREE_QUIET_SIG)
            stable_since = time.monotonic()
            while time.monotonic() < deadline:
                time.sleep(min(0.05, quiet_s / 3.0))
                cur = self._call_fn_on(oid, JS.SUBTREE_QUIET_SIG)
                if cur == last_sig:
                    if time.monotonic() - stable_since >= quiet_s:
                        return True
                else:
                    last_sig = cur
                    stable_since = time.monotonic()
            raise IdlocError(TIMEOUT, f"wait_ui_quiet timed out after {payload.get('timeout_ms')}ms")
        raise IdlocError(CONFIG_ERROR, f"Unsupported CDP read kind: {kind!r}")

    def probe_element_ax(self, native_ref: Any) -> dict[str, Any]:
        """Probe element role, visible_text, and node_sig using CDP Accessibility tree + DOM."""
        oid = str(native_ref["objectId"])
        dom_info = self._call_fn_on(oid, JS.ROLE_AND_SIG) or {}
        ax_role = ""
        ax_name = ""
        try:
            self.call("Accessibility.enable")
            node_desc = self.call("DOM.describeNode", objectId=oid)
            bid = (node_desc.get("node") or {}).get("backendNodeId")
            if bid:
                ax_res = self.call("Accessibility.getPartialAXTree", backendNodeId=bid, fetchRelatives=False)
                nodes = ax_res.get("nodes") or []
                if nodes:
                    ax_role = str((nodes[0].get("role") or {}).get("value") or "").lower()
                    ax_name = str((nodes[0].get("name") or {}).get("value") or "")
        except Exception:
            pass
        role = ax_role if ax_role and ax_role not in ("generic", "none", "ignored") else str(dom_info.get("role") or "")
        return {
            "role": role,
            "role_source": "idloc_ax" if role else "visual_fallback",
            "visible_text": ax_name or str(dom_info.get("visible_text") or ""),
            "node_sig": str(dom_info.get("node_sig") or ""),
        }

    def system_call(self, op: str, sys_id: str, payload: dict[str, Any]) -> Any:
        if op == "read_clipboard":
            return os_channels.read_clipboard()
        if op == "clear_clipboard":
            os_channels.clear_clipboard()
            return None
        if op == "read_download":
            from pathlib import Path

            dl = Path(self.download_dir) if self.download_dir else None
            return os_channels.read_download(dl, timeout_ms=int(payload.get("timeout_ms", 5000)))
        if op == "window_state":
            vp = self.evaluate(JS.VIEWPORT)
            return {"title": vp.get("title", ""), "url": vp.get("url", ""), "width": vp.get("w", 0), "height": vp.get("h", 0)}
        if op == "window_close":
            self.call("Page.close")
            return None
        if op == "restart_app":
            os_channels.restart_app(self.restart_cmd)
            self.close()
            return None
        raise IdlocError(CONFIG_ERROR, f"Unsupported CDP system_call: {op!r}")
