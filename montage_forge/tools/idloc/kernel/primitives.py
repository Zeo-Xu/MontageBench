# -*- coding: utf-8 -*-
"""kernel/primitives.py — Core atomic @idloc_api primitives backed by kernel/backends.py."""
from __future__ import annotations

from typing import Any

from idloc._api_meta import idloc_api
from idloc.errors import (
    AMBIGUOUS,
    CONFIG_ERROR,
    GESTURE_NOT_ALLOWED,
    INPUT_ERROR,
    NOT_FOUND,
    TIMEOUT,
    UNKNOWN_ID,
    IdlocError,
)
from idloc.kernel.backends import Element, ElementGeometry, IdlocSession, element_geometry


_ALLOWED_MODS: frozenset[str] = frozenset({"ctrl", "control", "shift", "alt", "meta", "cmd", "win"})


def _validate_mods(mods: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    if not mods:
        return ()
    out: list[str] = []
    for m in mods:
        ms = str(m).strip()
        if ms.lower() not in _ALLOWED_MODS:
            raise IdlocError(INPUT_ERROR, f"Unsupported modifier key {m!r}; expected one of Ctrl/Shift/Alt/Meta")
        out.append(ms)
    return tuple(out)


def _validate_rel_coord(name: str, val: float) -> float:
    if not isinstance(val, (int, float)) or not (0.0 <= float(val) <= 1.0):
        raise IdlocError(INPUT_ERROR, f"{name} must be a relative ratio in [0.0, 1.0], got {val!r}")
    return float(val)


def _resolve_one(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> Element:
    if isinstance(target, Element):
        ctx._check_view_drop(target.logical_id)
        return target
    if not isinstance(target, str) or not target:
        raise IdlocError(INPUT_ERROR, "target must be a logical ID string or Element")
    ctx._check_view_drop(target)
    if ctx._id_table and target not in ctx._id_table:
        raise IdlocError(UNKNOWN_ID, f"Unknown logical ID: {target}", target_id=target)
    within_el = _resolve_one(ctx, within) if within is not None else None
    refs = ctx._backend.resolve_elements(target, within=within_el)
    if not refs:
        raise IdlocError(NOT_FOUND, f"Element not found: {target}", target_id=target)
    if len(refs) > 1:
        raise IdlocError(AMBIGUOUS, f"Multiple elements ({len(refs)}) matched {target}", target_id=target)
    return Element(target, ctx._backend.backend_kind, refs[0], ctx)


# ---- Locate primitives ----

@idloc_api(tier="core", kind="locate", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def find(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> Element:
    """Locate a single visible element by logical ID (raises AMBIGUOUS on multi-match)."""
    return _resolve_one(ctx, target, within=within)


@idloc_api(tier="core", kind="locate", id_args=("target", "within"), raises=(UNKNOWN_ID,))
def find_all(ctx: IdlocSession, target: str, within: str | Element | None = None) -> list[Element]:
    """Locate all visible elements matching a [i] group logical ID."""
    ctx._check_view_drop(target)
    if ctx._id_table and target not in ctx._id_table:
        raise IdlocError(UNKNOWN_ID, f"Unknown logical ID: {target}", target_id=target)
    within_el = _resolve_one(ctx, within) if within is not None else None
    refs = ctx._backend.resolve_elements(target, within=within_el)
    return [Element(target, ctx._backend.backend_kind, r, ctx) for r in refs]


@idloc_api(tier="core", kind="locate", sys_args=("sys_id",), raises=(NOT_FOUND, UNKNOWN_ID))
def find_sys(ctx: IdlocSession, sys_id: str) -> Element:
    """Locate a role=system channel handle registered in ID_TABLE.tsv."""
    ctx._check_view_drop(sys_id)
    if ctx._id_table and sys_id not in ctx._id_table:
        raise IdlocError(UNKNOWN_ID, f"Unknown system ID: {sys_id}", target_id=sys_id)
    refs = ctx._backend.resolve_elements(sys_id, within=None)
    if not refs:
        raise IdlocError(NOT_FOUND, f"System channel unavailable: {sys_id}", target_id=sys_id)
    return Element(sys_id, ctx._backend.backend_kind, refs[0], ctx)


# ---- Physical gesture primitives (all runtime-checked against GESTURES.tsv) ----

@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def click(ctx: IdlocSession, target: str | Element, within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Perform a trusted physical mouse click on a visible element (optional modifier keys e.g. mods=('Ctrl',))."""
    m = _validate_mods(mods)
    ctx._enforce_gesture("click", "+".join(m) if m else "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("click", el, {"mods": m} if m else {})


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("double_click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def double_click(ctx: IdlocSession, target: str | Element, within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Perform a trusted physical double-click on a visible element."""
    m = _validate_mods(mods)
    ctx._enforce_gesture("double_click", "+".join(m) if m else "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("double_click", el, {"mods": m} if m else {})


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("right_click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def right_click(ctx: IdlocSession, target: str | Element, within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Perform a trusted physical context-menu right-click on a visible element."""
    m = _validate_mods(mods)
    ctx._enforce_gesture("right_click", "+".join(m) if m else "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("right_click", el, {"mods": m} if m else {})


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("click_at",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def click_at(ctx: IdlocSession, target: str | Element, rx: float, ry: float, within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Click at relative coordinates (rx, ry) in [0.0, 1.0] inside target element's visible box."""
    rx_f = _validate_rel_coord("rx", rx)
    ry_f = _validate_rel_coord("ry", ry)
    m = _validate_mods(mods)
    ctx._enforce_gesture("click_at", "+".join(m) if m else "-")
    el = _resolve_one(ctx, target, within=within)
    payload: dict[str, Any] = {"rx": rx_f, "ry": ry_f}
    if m:
        payload["mods"] = m
    ctx._backend.dispatch_input("click_at", el, payload)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("type_text",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def type_text(ctx: IdlocSession, target: str | Element, text: str, within: str | Element | None = None) -> None:
    """Focus and type literal text into an editable element via trusted keyboard input."""
    ctx._enforce_gesture("type_text", "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("type_text", el, {"text": str(text)})


@idloc_api(tier="core", kind="gesture", id_args=("target",), gesture_classes=("press_keys",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def press_keys(ctx: IdlocSession, keys: str, target: str | Element | None = None) -> None:
    """Send a normalized key chord (e.g. Ctrl+A, Enter, Escape) registered in GESTURES.tsv."""
    ctx._enforce_gesture("press_keys", keys)
    el = _resolve_one(ctx, target) if target is not None else None
    ctx._backend.dispatch_input("press_keys", el, {"keys": keys})


@idloc_api(tier="core", kind="gesture", id_args=("source", "target"), gesture_classes=("drag",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def drag(
    ctx: IdlocSession,
    source: str | Element,
    target: str | Element,
    *,
    src_rx: float = 0.5,
    src_ry: float = 0.5,
    dst_rx: float = 0.5,
    dst_ry: float = 0.5,
    mods: tuple[str, ...] = (),
) -> None:
    """Drag using [0.0, 1.0] relative coordinates from source element to target element (supports modifier keys)."""
    m = _validate_mods(mods)
    payload: dict[str, Any] = {
        "src_rx": _validate_rel_coord("src_rx", src_rx),
        "src_ry": _validate_rel_coord("src_ry", src_ry),
        "dst_rx": _validate_rel_coord("dst_rx", dst_rx),
        "dst_ry": _validate_rel_coord("dst_ry", dst_ry),
    }
    if m:
        payload["mods"] = m
    ctx._enforce_gesture("drag", "+".join(m) if m else "-")
    src_el = _resolve_one(ctx, source)
    dst_el = _resolve_one(ctx, target)
    ctx._backend.dispatch_input("drag", src_el, {"target": dst_el, **payload})


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("hover",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def hover(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> None:
    """Move pointer over the visible center of target element."""
    ctx._enforce_gesture("hover", "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("hover", el, {})


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("wheel",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def wheel(
    ctx: IdlocSession,
    target: str | Element,
    delta_x: float = 0.0,
    delta_y: float = 120.0,
    within: str | Element | None = None,
    *,
    mods: tuple[str, ...] = (),
) -> None:
    """Dispatch a physical mouse wheel scroll over target element (optional modifier keys e.g. Ctrl+wheel zoom)."""
    m = _validate_mods(mods)
    ctx._enforce_gesture("wheel", "+".join(m) if m else "-")
    el = _resolve_one(ctx, target, within=within)
    payload: dict[str, Any] = {"delta_x": float(delta_x), "delta_y": float(delta_y)}
    if m:
        payload["mods"] = m
    ctx._backend.dispatch_input("wheel", el, payload)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def focus(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> None:
    """Focus a visible element through physical interaction."""
    ctx._enforce_gesture("click", "-")
    el = _resolve_one(ctx, target, within=within)
    ctx._backend.dispatch_input("focus", el, {})


@idloc_api(tier="core", kind="gesture", id_args=("canvas_id",), gesture_classes=(), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def canvas_op(ctx: IdlocSession, canvas_id: str | Element, op_name: str, **rel_params: float) -> None:
    """Execute a registered canvas_op:<op_name> using strictly relative [0.0, 1.0] coordinates."""
    if not op_name:
        raise IdlocError(INPUT_ERROR, "canvas_op requires non-empty op_name")
    for k, v in rel_params.items():
        _validate_rel_coord(k, v)
    ctx._enforce_gesture(f"canvas_op:{op_name}", "-")
    el = _resolve_one(ctx, canvas_id)
    ctx._backend.dispatch_input(f"canvas_op:{op_name}", el, dict(rel_params))


# ---- Read & State primitives ----

@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def read_text(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> str:
    """Read raw visible on-screen text inside target element (no formatting/washing)."""
    el = _resolve_one(ctx, target, within=within)
    return str(ctx._backend.read_native("read_text", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def read_value(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> str:
    """Read raw visible input/control value."""
    el = _resolve_one(ctx, target, within=within)
    return str(ctx._backend.read_native("read_value", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def read_enum(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> str | None:
    """Read standardized discrete enum state (ORIG_MAP ::enum on orig; standard ARIA/UIA enum on replica)."""
    el = _resolve_one(ctx, target, within=within)
    return ctx._backend.read_native("read_enum", el, {})


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def read_range(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> dict[str, float]:
    """Read numeric range control value/min/max."""
    el = _resolve_one(ctx, target, within=within)
    return dict(ctx._backend.read_native("read_range", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def read_color(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> str:
    """Read explicit visible color value (for explicit color GT assertions only; forbidden for state projection)."""
    el = _resolve_one(ctx, target, within=within)
    return str(ctx._backend.read_native("read_color", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(UNKNOWN_ID,))
def is_visible(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool:
    """Check whether target element is currently visible on screen."""
    try:
        el = _resolve_one(ctx, target, within=within)
        return element_geometry(el).visible_fraction > 0.0
    except IdlocError as exc:
        if exc.code == NOT_FOUND:
            return False
        raise


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def is_checked(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool | None:
    """Read W3C ARIA / HTML / UIA checked state (True / False / None)."""
    el = _resolve_one(ctx, target, within=within)
    return ctx._backend.read_native("is_checked", el, {})


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def is_selected(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool | None:
    """Read W3C ARIA / HTML / UIA selected state (True / False / None)."""
    el = _resolve_one(ctx, target, within=within)
    return ctx._backend.read_native("is_selected", el, {})


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def is_expanded(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool | None:
    """Read W3C ARIA / HTML / UIA expanded state (True / False / None)."""
    el = _resolve_one(ctx, target, within=within)
    return ctx._backend.read_native("is_expanded", el, {})


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def is_enabled(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool | None:
    """Read enabled/disabled state (True / False / None)."""
    el = _resolve_one(ctx, target, within=within)
    return ctx._backend.read_native("is_enabled", el, {})


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def has_focus(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> bool:
    """Check whether target element currently holds keyboard focus."""
    el = _resolve_one(ctx, target, within=within)
    return bool(ctx._backend.read_native("has_focus", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def box(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> ElementGeometry:
    """Read unified cross-platform geometry box and visibility clipping metadata."""
    el = _resolve_one(ctx, target, within=within)
    return element_geometry(el)


# ---- Trace / Wait / OS System primitives ----

@idloc_api(tier="core", kind="util", raises=())
def op_begin(ctx: IdlocSession, op_name: str) -> int:
    """Start a flat top-level action or `snapshot:<step_id>` span with monotonically increasing op_seq."""
    ctx._op_seq += 1
    ctx._current_op = str(op_name)
    return ctx._op_seq


@idloc_api(tier="core", kind="wait", raises=())
def settle(ctx: IdlocSession, ms: int | None = None) -> None:
    """Symmetric runtime settle using runtime_profile.json `gesture_settle_ms`."""
    delay = ctx.gesture_settle_ms if ms is None else int(ms)
    if delay > 0:
        ctx._backend.read_native("settle", None, {"ms": delay})


@idloc_api(tier="core", kind="wait", id_args=("anchor",), raises=(NOT_FOUND, TIMEOUT))
def wait_ui_quiet(ctx: IdlocSession, anchor: str | Element, quiet_ms: int = 150, timeout_ms: int = 5000) -> bool:
    """Wait for anchor subtree quiescence (CDP DOM quiet / UIA subtree quiet); requires anchor ID."""
    el = _resolve_one(ctx, anchor)
    return bool(ctx._backend.read_native("wait_ui_quiet", el, {"quiet_ms": quiet_ms, "timeout_ms": timeout_ms}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def read_clipboard(ctx: IdlocSession, sys_id: str) -> str:
    """Read OS clipboard contents via registered role=system (clipboard) ID."""
    return str(ctx._backend.system_call("read_clipboard", sys_id, {}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def clear_clipboard(ctx: IdlocSession, sys_id: str) -> None:
    """Clear OS clipboard contents via registered role=system (clipboard) ID."""
    ctx._backend.system_call("clear_clipboard", sys_id, {})


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, TIMEOUT, CONFIG_ERROR))
def read_download(ctx: IdlocSession, sys_id: str, timeout_ms: int = 5000) -> dict[str, Any]:
    """Read latest downloaded file metadata/content via role=system (download) ID."""
    return dict(ctx._backend.system_call("read_download", sys_id, {"timeout_ms": timeout_ms}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def window_state(ctx: IdlocSession, sys_id: str) -> dict[str, Any]:
    """Read top-level window state via role=system (window) ID."""
    return dict(ctx._backend.system_call("window_state", sys_id, {}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def window_close(ctx: IdlocSession, sys_id: str) -> None:
    """Close target OS window via role=system (window) ID."""
    ctx._backend.system_call("window_close", sys_id, {})


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def restart_app(ctx: IdlocSession, sys_id: str) -> None:
    """Restart target application via role=system (app_lifecycle) ID."""
    ctx._backend.system_call("restart_app", sys_id, {})


# ---- Optional OS multi-window system primitives (UIA-only, core-only) ----

@idloc_api(tier="core", kind="system", sys_args=("sys_id",), platforms=("uia",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def aux_windows(ctx: IdlocSession, sys_id: str) -> list[dict[str, Any]]:
    """List auxiliary OS windows via registered role=system (window) ID (UIA)."""
    return list(ctx._backend.system_call("aux_windows", sys_id, {}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), platforms=("uia",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def top_window_keys(ctx: IdlocSession, sys_id: str) -> list[str]:
    """Return identifiers of currently visible top-level windows (UIA)."""
    return list(ctx._backend.system_call("top_window_keys", sys_id, {}))


@idloc_api(tier="core", kind="system", sys_args=("sys_id",), platforms=("uia",), raises=(UNKNOWN_ID, CONFIG_ERROR))
def window_key_of(ctx: IdlocSession, sys_id: str) -> str:
    """Return stable key of the OS window bound to sys_id (UIA)."""
    return str(ctx._backend.system_call("window_key_of", sys_id, {}))
