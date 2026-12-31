# -*- coding: utf-8 -*-
"""std/primitives.py — Standard baseline and optional domain primitives (IDLOC_STANDARD.md §3.2 & §3.3).

All standard primitives are built solely on top of `idloc.kernel` and locked by `CORE.sha256`.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from idloc._api_meta import idloc_api
from idloc.errors import (
    AMBIGUOUS,
    GESTURE_NOT_ALLOWED,
    INPUT_ERROR,
    NOT_FOUND,
    TIMEOUT,
    UNKNOWN_ID,
    IdlocError,
)
from idloc import kernel
from idloc.kernel import Element, IdlocSession


# ---- Locate & relational helpers ----

@idloc_api(tier="core", kind="locate", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def pick(ctx: IdlocSession, target: str, index: int = 0, within: str | Element | None = None) -> Element:
    """Pick the element at explicit index from a [i] group."""
    els = kernel.find_all(ctx, target, within=within)
    if index < 0 or index >= len(els):
        raise IdlocError(NOT_FOUND, f"Index {index} out of range for {target} (len={len(els)})", target_id=target)
    return els[index]


@idloc_api(tier="core", kind="locate", id_args=("target", "within"), text_args=("text",), raises=(NOT_FOUND, AMBIGUOUS, INPUT_ERROR, UNKNOWN_ID))
def find_text(ctx: IdlocSession, target: str, text: str, within: str | Element | None = None) -> Element:
    """Find the unique element within target matching exact non-empty visible text."""
    if not isinstance(text, str) or not text:
        raise IdlocError(INPUT_ERROR, "find_text requires non-empty text argument")
    hits = [el for el in kernel.find_all(ctx, target, within=within) if kernel.read_text(ctx, el) == text]
    if not hits:
        raise IdlocError(NOT_FOUND, f"No element in {target} matched text {text!r}", target_id=target)
    if len(hits) > 1:
        raise IdlocError(AMBIGUOUS, f"Multiple elements in {target} matched text {text!r}", target_id=target)
    return hits[0]


@idloc_api(tier="core", kind="locate", id_args=("container",), text_args=("name",), raises=(NOT_FOUND, AMBIGUOUS, INPUT_ERROR, UNKNOWN_ID))
def find_named_member(ctx: IdlocSession, container: str | Element, name: str) -> Element:
    """Locate a unique visible member inside container by visible name."""
    if not isinstance(name, str) or not name:
        raise IdlocError(INPUT_ERROR, "find_named_member requires non-empty name")
    el = kernel.find(ctx, container)
    res = ctx._backend.read_native("find_named_member", el, {"name": name})
    if not res:
        raise IdlocError(NOT_FOUND, f"Named member {name!r} not found in {el.logical_id}", target_id=el.logical_id)
    return Element(el.logical_id, ctx._backend.backend_kind, res, ctx)


@idloc_api(tier="core", kind="read", id_args=("container",), text_args=("name",), raises=(INPUT_ERROR, UNKNOWN_ID))
def named_member_visible(ctx: IdlocSession, container: str | Element, name: str) -> bool:
    """Return True iff a named member is currently visible inside container."""
    try:
        find_named_member(ctx, container, name)
        return True
    except IdlocError as exc:
        if exc.code == NOT_FOUND:
            return False
        raise


@idloc_api(tier="core", kind="locate", id_args=("anchor", "target"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def related(ctx: IdlocSession, anchor: str | Element, target: str) -> Element:
    """Locate target element structurally related to anchor element."""
    anchor_el = kernel.find(ctx, anchor)
    return kernel.find(ctx, target, within=anchor_el)


@idloc_api(tier="core", kind="locate", id_args=("anchor", "row_id"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def related_row(ctx: IdlocSession, anchor: str | Element, row_id: str) -> Element:
    """Locate the enclosing row element for anchor."""
    anchor_el = kernel.find(ctx, anchor)
    res = ctx._backend.read_native("related_row", anchor_el, {"row_id": row_id})
    if not res:
        raise IdlocError(NOT_FOUND, f"Related row {row_id} not found", target_id=row_id)
    return Element(row_id, ctx._backend.backend_kind, res, ctx)


@idloc_api(tier="core", kind="locate", id_args=("anchor", "host_id"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def related_host(ctx: IdlocSession, anchor: str | Element, host_id: str) -> Element:
    """Locate the semantic host container associated with anchor."""
    anchor_el = kernel.find(ctx, anchor)
    res = ctx._backend.read_native("related_host", anchor_el, {"host_id": host_id})
    if not res:
        raise IdlocError(NOT_FOUND, f"Related host {host_id} not found", target_id=host_id)
    return Element(host_id, ctx._backend.backend_kind, res, ctx)


@idloc_api(tier="core", kind="locate", id_args=("anchor", "cell_id"), raises=(NOT_FOUND, AMBIGUOUS, UNKNOWN_ID))
def containing_cell(ctx: IdlocSession, anchor: str | Element, cell_id: str) -> Element:
    """Locate the enclosing grid/table cell containing anchor."""
    anchor_el = kernel.find(ctx, anchor)
    res = ctx._backend.read_native("containing_cell", anchor_el, {"cell_id": cell_id})
    if not res:
        raise IdlocError(NOT_FOUND, f"Containing cell {cell_id} not found", target_id=cell_id)
    return Element(cell_id, ctx._backend.backend_kind, res, ctx)


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(UNKNOWN_ID,))
def count_ids(ctx: IdlocSession, target: str, within: str | Element | None = None) -> int:
    """Count currently visible elements matching logical ID target."""
    return len(kernel.find_all(ctx, target, within=within))


# ---- Controlled reveal primitives (all bounded via kernel.bounded_iterate) ----

@idloc_api(tier="core", kind="reveal", id_args=("container", "target"), gesture_classes=("wheel",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def ensure_visible(ctx: IdlocSession, container: str | Element, target: str | Element, *, max_steps: int = 20) -> Element:
    """Scroll container bi-directionally (down to bottom, then up toward top) via bounded_iterate until target becomes visible.

    Exits early with NOT_FOUND once both scroll directions stall instead of spinning until TIMEOUT.
    """
    if kernel.is_visible(ctx, target):
        return kernel.find(ctx, target)
    cont_el = kernel.find(ctx, container)
    state = {"dir": 1.0, "reversed": False}

    def _read_y() -> float:
        try:
            st = dict(ctx._backend.read_native("scroll_state", cont_el, {}) or {})
            return float(st.get("y_ratio", -1.0))
        except Exception:
            return -1.0

    def _step(_i: int) -> str:
        prev_y = _read_y()
        kernel.wheel(ctx, cont_el, delta_x=0.0, delta_y=240.0 * state["dir"])
        if kernel.is_visible(ctx, target):
            return "found"
        new_y = _read_y()
        if prev_y >= 0.0 and new_y >= 0.0 and abs(new_y - prev_y) < 1e-4:
            if not state["reversed"]:
                state["dir"] = -state["dir"]
                state["reversed"] = True
            else:
                return "exhausted"
        return "continue"

    kernel.bounded_iterate(_step, lambda _i, res: res in ("found", "exhausted"), max_steps=max_steps, session=ctx)
    return kernel.find(ctx, target)


@idloc_api(tier="core", kind="reveal", id_args=("grid", "target"), gesture_classes=("wheel",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def ensure_visible_grid(ctx: IdlocSession, grid: str | Element, target: str | Element, *, max_steps: int = 30) -> Element:
    """Reveal a target inside a 2D scrollable grid (serpentine sweep: vertical column, then step 1 column horizontally).

    Exits early with NOT_FOUND once both horizontal and vertical boundaries are exhausted.
    """
    if kernel.is_visible(ctx, target):
        return kernel.find(ctx, target)
    grid_el = kernel.find(ctx, grid)
    phase = {"dir_y": 1.0, "dir_x": 1.0, "x_reversed": False}

    def _read_xy() -> tuple[float, float]:
        try:
            st = dict(ctx._backend.read_native("scroll_state", grid_el, {}) or {})
            return float(st.get("x_ratio", -1.0)), float(st.get("y_ratio", -1.0))
        except Exception:
            return -1.0, -1.0

    def _step(_i: int) -> str:
        cx, cy = _read_xy()
        kernel.wheel(ctx, grid_el, delta_x=0.0, delta_y=240.0 * phase["dir_y"])
        if kernel.is_visible(ctx, target):
            return "found"
        _, ny = _read_xy()
        if cy >= 0.0 and ny >= 0.0 and abs(ny - cy) < 1e-4:
            phase["dir_y"] = -phase["dir_y"]
            kernel.wheel(ctx, grid_el, delta_x=240.0 * phase["dir_x"], delta_y=0.0)
            if kernel.is_visible(ctx, target):
                return "found"
            nx, _ = _read_xy()
            if cx >= 0.0 and nx >= 0.0 and abs(nx - cx) < 1e-4:
                if not phase["x_reversed"]:
                    phase["dir_x"] = -phase["dir_x"]
                    phase["x_reversed"] = True
                    kernel.wheel(ctx, grid_el, delta_x=240.0 * phase["dir_x"], delta_y=0.0)
                    if kernel.is_visible(ctx, target):
                        return "found"
                    nx2, _ = _read_xy()
                    if abs(nx2 - cx) < 1e-4:
                        return "exhausted"
                else:
                    return "exhausted"
        return "continue"

    kernel.bounded_iterate(_step, lambda _i, res: res in ("found", "exhausted"), max_steps=max_steps, session=ctx)
    return kernel.find(ctx, target)


@idloc_api(tier="core", kind="reveal", id_args=("container", "item_id"), gesture_classes=("wheel",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def read_all_scrolled(ctx: IdlocSession, container: str | Element, item_id: str, *, max_steps: int = 25) -> list[str]:
    """Collect visible item texts across a scrollable container via bounded_iterate until scroll reaches bottom."""
    cont_el = kernel.find(ctx, container)
    collected: list[str] = []
    seen: set[str] = set()
    last_y = [-1.0]

    def _step(_i: int) -> bool:
        added = 0
        for el in kernel.find_all(ctx, item_id, within=cont_el):
            txt = kernel.read_text(ctx, el)
            if txt not in seen:
                seen.add(txt)
                collected.append(txt)
                added += 1
        try:
            st = dict(ctx._backend.read_native("scroll_state", cont_el, {}) or {})
            prev_y = float(st.get("y_ratio", -1.0))
        except Exception:
            prev_y = -1.0
        kernel.wheel(ctx, cont_el, delta_x=0.0, delta_y=240.0)
        try:
            st2 = dict(ctx._backend.read_native("scroll_state", cont_el, {}) or {})
            new_y = float(st2.get("y_ratio", -1.0))
        except Exception:
            new_y = -1.0
        stalled = (prev_y >= 0.0 and new_y >= 0.0 and abs(new_y - prev_y) < 1e-4) or (prev_y < 0.0 and added == 0)
        last_y[0] = new_y
        return added == 0 and stalled

    kernel.bounded_iterate(_step, lambda _i, done: bool(done), max_steps=max_steps, session=ctx)
    return collected


@idloc_api(tier="core", kind="reveal", id_args=("container", "item_id"), gesture_classes=("wheel",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def read_members(ctx: IdlocSession, container: str | Element, item_id: str, *, max_steps: int = 20) -> list[str]:
    """Read visible member labels inside a scrollable/expandable container."""
    return read_all_scrolled(ctx, container, item_id, max_steps=max_steps)


@idloc_api(tier="core", kind="reveal", id_args=("trigger", "target"), gesture_classes=("hover",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def hover_reveal(ctx: IdlocSession, trigger: str | Element, target: str | Element, *, max_steps: int = 5) -> Element:
    """Hover trigger until target becomes visible via bounded_iterate."""
    trig_el = kernel.find(ctx, trigger)

    def _step(_i: int) -> bool:
        kernel.hover(ctx, trig_el)
        return kernel.is_visible(ctx, target)

    kernel.bounded_iterate(_step, lambda _i, ok: bool(ok), max_steps=max_steps, session=ctx)
    return kernel.find(ctx, target)


@idloc_api(tier="core", kind="reveal", id_args=("trigger", "target"), gesture_classes=("click",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def click_until_visible(ctx: IdlocSession, trigger: str | Element, target: str | Element, *, max_steps: int = 10) -> Element:
    """Click trigger via bounded_iterate until target becomes visible."""
    trig_el = kernel.find(ctx, trigger)

    def _step(_i: int) -> bool:
        if kernel.is_visible(ctx, target):
            return True
        kernel.click(ctx, trig_el)
        return kernel.is_visible(ctx, target)

    kernel.bounded_iterate(_step, lambda _i, ok: bool(ok), max_steps=max_steps, session=ctx)
    return kernel.find(ctx, target)


# ---- Additional gesture conveniences ----

@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("click_at",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def click_corner(ctx: IdlocSession, target: str | Element, corner: str = "top_left", within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Click near a named corner of target using relative [0.0, 1.0] coordinates."""
    coords = {
        "top_left": (0.1, 0.1),
        "top_right": (0.9, 0.1),
        "bottom_left": (0.1, 0.9),
        "bottom_right": (0.9, 0.9),
    }
    if corner not in coords:
        raise IdlocError(INPUT_ERROR, f"Unknown corner: {corner!r}")
    rx, ry = coords[corner]
    kernel.click_at(ctx, target, rx, ry, within=within, mods=mods)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), text_args=("text",), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def click_text(ctx: IdlocSession, target: str, text: str, within: str | Element | None = None, *, mods: tuple[str, ...] = ()) -> None:
    """Click the unique element in target matching non-empty visible text (supports modifier keys e.g. Ctrl/Shift multi-select)."""
    el = find_text(ctx, target, text, within=within)
    kernel.click(ctx, el, mods=mods)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), text_args=("text",), gesture_classes=("double_click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def double_click_text(ctx: IdlocSession, target: str, text: str, within: str | Element | None = None) -> None:
    """Double-click the unique element in target matching non-empty visible text."""
    el = find_text(ctx, target, text, within=within)
    kernel.double_click(ctx, el)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def click_many(ctx: IdlocSession, target: str | Element, count: int, within: str | Element | None = None) -> None:
    """Click target element a bounded number of times."""
    if not isinstance(count, int) or count < 1 or count > 20:
        raise IdlocError(INPUT_ERROR, f"click_many count must be in [1, 20], got {count!r}")
    el = kernel.find(ctx, target, within=within)
    for _ in range(count):
        kernel.click(ctx, el)


@idloc_api(tier="core", kind="gesture", id_args=("target", "within"), gesture_classes=("type_text",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def type_keys_text(ctx: IdlocSession, target: str | Element, text: str, within: str | Element | None = None) -> None:
    """Type character-by-character physical virtual-key events (keyDown/keyUp with keyCode / VkKeyScanW) into target."""
    ctx._enforce_gesture("type_text", "-")
    el = kernel.find(ctx, target, within=within)
    ctx._backend.dispatch_input("type_keys_text", el, {"text": str(text)})


@idloc_api(tier="core", kind="gesture", id_args=("source", "target"), text_args=("text",), gesture_classes=("drag",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def drag_text(ctx: IdlocSession, source: str, text: str, target: str | Element, *, mods: tuple[str, ...] = ()) -> None:
    """Drag the element in source matching visible text to target."""
    src_el = find_text(ctx, source, text)
    kernel.drag(ctx, src_el, target, mods=mods)


@idloc_api(tier="core", kind="gesture", id_args=("anchor",), gesture_classes=("hover",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def move_away(ctx: IdlocSession, anchor: str | Element) -> None:
    """Move pointer to a neutral corner of anchor to dismiss transient tooltips."""
    el = kernel.find(ctx, anchor)
    ctx._enforce_gesture("hover", "-")
    ctx._backend.dispatch_input("move_away", el, {"rx": 0.01, "ry": 0.01})


# ---- Standard control setters ----

def _norm_option_label(s: str) -> str:
    s = str(s or "").replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip().casefold()


def _strip_paren_label(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", " ", _norm_option_label(s))).strip()


def _norm_ordinal_label(s: str) -> str:
    return re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", _norm_option_label(s))


@idloc_api(tier="core", kind="control", id_args=("control", "option_id"), text_args=("label",), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def select_option(ctx: IdlocSession, control: str | Element, option_id: str, label: str) -> None:
    """Open a combobox/select control and click the visible option matching label.

    Preserves exact visible text matching first; falls back to unique normalized
    (case/dash, parenthetical-stripped, or ordinal) matching only when exact match returns zero hits.
    """
    kernel.click(ctx, control)
    try:
        click_text(ctx, option_id, label)
        return
    except IdlocError as exc:
        if exc.code != NOT_FOUND:
            raise
        els = kernel.find_all(ctx, option_id)
        pairs = [(el, kernel.read_text(ctx, el)) for el in els]
        want_norm = _norm_option_label(label)
        hits = [el for el, txt in pairs if _norm_option_label(txt) == want_norm]
        if len(hits) == 1:
            kernel.click(ctx, hits[0])
            return
        want_sp = _strip_paren_label(label)
        if want_sp:
            hits = [el for el, txt in pairs if _strip_paren_label(txt) == want_sp]
            if len(hits) == 1:
                kernel.click(ctx, hits[0])
                return
        want_ord = _norm_ordinal_label(label)
        if want_ord:
            hits = [el for el, txt in pairs if _norm_ordinal_label(txt) == want_ord]
            if len(hits) == 1:
                kernel.click(ctx, hits[0])
                return
        raise


@idloc_api(tier="core", kind="control", id_args=("control",), text_args=("label",), gesture_classes=("press_keys",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def select_by_keys(ctx: IdlocSession, control: str | Element, label: str, *, step_key: str = "ArrowDown", max_steps: int = 30) -> None:
    """Step through a focused control via bounded_iterate until visible selection matches label.

    Matches exact visible text or case/dash/whitespace-normalized text, and raises NOT_FOUND
    early if the visible label stalls for two consecutive key steps.
    """
    if not label:
        raise IdlocError(INPUT_ERROR, "select_by_keys requires non-empty label")
    el = kernel.find(ctx, control)
    want_norm = _norm_option_label(label)
    st = {"same": 0, "found": False}

    def _matches(cur: str) -> bool:
        return cur == label or _norm_option_label(cur) == want_norm

    def _step(_i: int) -> str:
        cur = kernel.read_text(ctx, el)
        if _matches(cur):
            st["found"] = True
            return "found"
        kernel.press_keys(ctx, step_key, target=el)
        nxt = kernel.read_text(ctx, el)
        if _matches(nxt):
            st["found"] = True
            return "found"
        if nxt == cur:
            st["same"] += 1
            if st["same"] >= 2:
                return "stalled"
        else:
            st["same"] = 0
        return "continue"

    kernel.bounded_iterate(_step, lambda _i, res: res in ("found", "stalled"), max_steps=max_steps, session=ctx)
    if not st["found"]:
        raise IdlocError(NOT_FOUND, f"Option {label!r} not reached by {step_key} on {el.logical_id}", target_id=el.logical_id)


@idloc_api(tier="core", kind="control", id_args=("slider",), gesture_classes=("press_keys",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def set_range(ctx: IdlocSession, slider: str | Element, target_value: float, *, max_steps: int = 50) -> None:
    """Step a range slider via bounded_iterate until target_value is reached."""
    el = kernel.find(ctx, slider)
    want = float(target_value)
    prev_val: list[float | None] = [None]

    def _step(_i: int) -> tuple[float, bool]:
        cur = float(kernel.read_range(ctx, el).get("value", 0.0))
        if cur == want:
            return cur, True
        key = "ArrowRight" if cur < want else "ArrowLeft"
        kernel.press_keys(ctx, key, target=el)
        nxt = float(kernel.read_range(ctx, el).get("value", 0.0))
        crossed = (cur < want < nxt) or (nxt < want < cur)
        stalled = prev_val[0] is not None and nxt == cur == prev_val[0]
        prev_val[0] = cur
        return nxt, (nxt == want or crossed or stalled)

    kernel.bounded_iterate(_step, lambda _i, res: bool(res[1]), max_steps=max_steps, session=ctx)


@idloc_api(tier="core", kind="control", id_args=("target", "within"), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED))
def set_expanded(ctx: IdlocSession, target: str | Element, expanded: bool, within: str | Element | None = None) -> None:
    """Idempotently set an expandable tree/disclosure item to target expanded state."""
    el = kernel.find(ctx, target, within=within)
    if kernel.is_expanded(ctx, el) != bool(expanded):
        kernel.click(ctx, el)


# ---- Extended visible readers & geometry/editor readers ----

@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_text_blocks(ctx: IdlocSession, container_id: str | Element) -> list[str]:
    """Read visible text blocks inside container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_text_blocks", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_form_controls(ctx: IdlocSession, container_id: str | Element) -> list[dict[str, Any]]:
    """Read visible form control summaries inside container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_form_controls", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_leaves(ctx: IdlocSession, container_id: str | Element) -> list[str]:
    """Read visible leaf text nodes inside container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_leaves", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_visible_document(ctx: IdlocSession, container_id: str | Element) -> str:
    """Read visible document text strictly scoped to container_id (never whole-page scan)."""
    el = kernel.find(ctx, container_id)
    return str(ctx._backend.read_native("read_visible_document", el, {}))


@idloc_api(tier="core", kind="read", id_args=("tree_id",), raises=(NOT_FOUND, AMBIGUOUS))
def tree_state(ctx: IdlocSession, tree_id: str | Element) -> list[dict[str, Any]]:
    """Read visible tree items and their expanded/selected state inside tree_id."""
    el = kernel.find(ctx, tree_id)
    return list(ctx._backend.read_native("tree_state", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def text_style(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> dict[str, Any]:
    """Read visible typographic style attributes (bold/italic/underline/font_size) of target."""
    el = kernel.find(ctx, target, within=within)
    return dict(ctx._backend.read_native("text_style", el, {}))


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def visibility_state(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> dict[str, Any]:
    """Read visibility, clipping, and occlusion flags of target."""
    g = kernel.box(ctx, target, within=within)
    return {"visible": g.visible_fraction > 0.0, "clipped": g.clipped, "occluded": g.occluded, "fraction": g.visible_fraction}


@idloc_api(tier="core", kind="read", id_args=("target", "within"), raises=(NOT_FOUND, AMBIGUOUS))
def visible_fraction(ctx: IdlocSession, target: str | Element, within: str | Element | None = None) -> float:
    """Return ratio in [0.0, 1.0] of target element currently unclipped and unoccluded on screen."""
    return float(kernel.box(ctx, target, within=within).visible_fraction)


@idloc_api(tier="core", kind="read", id_args=("editor_id",), raises=(NOT_FOUND, AMBIGUOUS))
def caret_state(ctx: IdlocSession, editor_id: str | Element) -> dict[str, Any]:
    """Read standard Selection / UIA TextPattern caret offset and selection range."""
    el = kernel.find(ctx, editor_id)
    return dict(ctx._backend.read_native("caret_state", el, {}))


@idloc_api(tier="core", kind="read", id_args=("editor_id",), raises=(NOT_FOUND, AMBIGUOUS))
def char_before_caret(ctx: IdlocSession, editor_id: str | Element) -> str:
    """Read the visible character immediately preceding the caret using standard selection APIs."""
    el = kernel.find(ctx, editor_id)
    return str(ctx._backend.read_native("char_before_caret", el, {}))


@idloc_api(tier="core", kind="read", id_args=("combobox_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_combobox_selection(ctx: IdlocSession, combobox_id: str | Element) -> str:
    """Read selected visible label of a collapsed combobox."""
    el = kernel.find(ctx, combobox_id)
    return str(ctx._backend.read_native("read_combobox_selection", el, {}))


@idloc_api(tier="core", kind="read", id_args=("canvas_id",), raises=(NOT_FOUND, AMBIGUOUS))
def canvas_text_boxes(ctx: IdlocSession, canvas_id: str | Element) -> list[dict[str, Any]]:
    """Read accessible / SVG / DOM text sub-boxes inside canvas_id (no OCR, no JS hooks)."""
    el = kernel.find(ctx, canvas_id)
    return list(ctx._backend.read_native("canvas_text_boxes", el, {}))


@idloc_api(tier="core", kind="read", id_args=("editor_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_selection(ctx: IdlocSession, editor_id: str | Element) -> str:
    """Read currently highlighted/selected text inside editor_id via standard Selection / UIA TextPattern."""
    el = kernel.find(ctx, editor_id)
    return str(ctx._backend.read_native("read_selection", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_leaf_boxes(ctx: IdlocSession, container_id: str | Element) -> list[dict[str, Any]]:
    """Read visible leaf text runs with normalized [0.0, 1.0] relative bounding boxes inside container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_leaf_boxes", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_dialogs(ctx: IdlocSession, container_id: str | Element) -> list[dict[str, Any]]:
    """Read visible open dialog/alertdialog summaries scoped to container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_dialogs", el, {}))


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def read_popups(ctx: IdlocSession, container_id: str | Element) -> list[dict[str, Any]]:
    """Read visible open popup/menu/listbox/tooltip summaries scoped to container_id."""
    el = kernel.find(ctx, container_id)
    return list(ctx._backend.read_native("read_popups", el, {}))


# ---- Wait & utility helpers ----

@idloc_api(tier="core", kind="wait", id_args=("target",), raises=(TIMEOUT, UNKNOWN_ID, INPUT_ERROR))
def wait_for(ctx: IdlocSession, target: str, *, state: str = "visible", max_steps: int = 20) -> bool:
    """Wait via bounded_iterate until target reaches visible or hidden state."""
    if state not in ("visible", "hidden"):
        raise IdlocError(INPUT_ERROR, f"wait_for state must be 'visible' or 'hidden', got {state!r}")
    poll_s = max(0.02, min(0.25, getattr(ctx, "gesture_settle_ms", 120) / 1000.0))

    def _step(_i: int) -> bool:
        vis = kernel.is_visible(ctx, target)
        ok = vis if state == "visible" else (not vis)
        if not ok:
            time.sleep(poll_s)
        return ok

    kernel.bounded_iterate(_step, lambda _i, ok: bool(ok), max_steps=max_steps, session=ctx)
    return True


@idloc_api(tier="core", kind="wait", id_args=("anchor",), raises=(NOT_FOUND, TIMEOUT))
def wait_ready(ctx: IdlocSession, anchor: str | Element, timeout_ms: int = 5000) -> bool:
    """Wait until anchor is visible and quiet."""
    wait_for(ctx, anchor if isinstance(anchor, str) else anchor.logical_id)
    return kernel.wait_ui_quiet(ctx, anchor, timeout_ms=timeout_ms)


@idloc_api(tier="core", kind="util", id_args=("target",), raises=(NOT_FOUND, AMBIGUOUS))
def name_of(ctx: IdlocSession, target: str | Element) -> str:
    """Return accessible visible name of target element."""
    el = kernel.find(ctx, target)
    return str(ctx._backend.read_native("name_of", el, {}))


@idloc_api(tier="core", kind="util", raises=())
def arg_text(ctx: IdlocSession, value: Any) -> str:
    """Convert a task argument value cleanly to text without washing observed UI output."""
    return "" if value is None else str(value)


# ---- Optional domain extensions (IDLOC_STANDARD.md §3.3) ----

@idloc_api(tier="core", kind="web_geometry", id_args=("target",), platforms=("cdp",), raises=(NOT_FOUND, AMBIGUOUS))
def line_geometry(ctx: IdlocSession, target: str | Element) -> dict[str, Any]:
    """Read standard SVG path/line endpoints and marker geometry (Web/CDP only; no framework classes)."""
    el = kernel.find(ctx, target)
    return dict(ctx._backend.read_native("line_geometry", el, {}))


@idloc_api(tier="core", kind="web_geometry", id_args=("target",), platforms=("cdp",), raises=(NOT_FOUND, AMBIGUOUS))
def connected_elements(ctx: IdlocSession, target: str | Element) -> list[dict[str, Any]]:
    """Read standard SVG/DOM topological connection relationships within target (Web/CDP only)."""
    el = kernel.find(ctx, target)
    return list(ctx._backend.read_native("connected_elements", el, {}))


@idloc_api(tier="core", kind="web_geometry", id_args=("target",), platforms=("cdp",), raises=(NOT_FOUND, AMBIGUOUS))
def geometry(ctx: IdlocSession, target: str | Element) -> dict[str, Any]:
    """Read standard Web relative layout/SVG geometry metrics within target (Web/CDP only)."""
    el = kernel.find(ctx, target)
    return dict(ctx._backend.read_native("geometry", el, {}))


@idloc_api(tier="core", kind="read", id_args=("canvas_id",), raises=(NOT_FOUND, AMBIGUOUS))
def free_spot(ctx: IdlocSession, canvas_id: str | Element) -> tuple[float, float]:
    """Return an unobstructed relative coordinate (rx, ry) in [0.0, 1.0] inside canvas_id."""
    el = kernel.find(ctx, canvas_id)
    rx, ry = ctx._backend.read_native("free_spot", el, {})
    return float(rx), float(ry)


@idloc_api(tier="core", kind="control", id_args=("calendar_id", "day_id"), text_args=("day_text",), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def pick_calendar_day(ctx: IdlocSession, calendar_id: str | Element, day_id: str, day_text: str) -> None:
    """Select a visible day cell inside a calendar widget."""
    cal_el = kernel.find(ctx, calendar_id)
    click_text(ctx, day_id, day_text, within=cal_el)


@idloc_api(tier="core", kind="read", id_args=("container_id",), raises=(NOT_FOUND, AMBIGUOUS))
def scroll_state(ctx: IdlocSession, container_id: str | Element) -> dict[str, float]:
    """Read normalized [0.0, 1.0] scroll position ratios of container_id."""
    el = kernel.find(ctx, container_id)
    return dict(ctx._backend.read_native("scroll_state", el, {}))


@idloc_api(tier="core", kind="reveal", id_args=("container_id",), gesture_classes=("wheel",), raises=(NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED))
def scroll_reset(ctx: IdlocSession, container_id: str | Element, *, max_steps: int = 30) -> None:
    """Scroll container_id back to top via bounded_iterate."""
    el = kernel.find(ctx, container_id)

    def _step(_i: int) -> float:
        st = scroll_state(ctx, el)
        if float(st.get("y_ratio", 0.0)) <= 0.0:
            return 0.0
        kernel.wheel(ctx, el, delta_x=0.0, delta_y=-320.0)
        return float(scroll_state(ctx, el).get("y_ratio", 0.0))

    kernel.bounded_iterate(_step, lambda _i, y: y <= 0.0, max_steps=max_steps, session=ctx)


@idloc_api(tier="core", kind="control", id_args=("control", "option_id"), text_args=("label",), gesture_classes=("click",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def select_option_overlay(ctx: IdlocSession, control: str | Element, option_id: str, label: str) -> None:
    """Select an option from an overlay popover listbox."""
    select_option(ctx, control, option_id, label)


@idloc_api(tier="core", kind="gesture", id_args=("target",), gesture_classes=("drag",), raises=(NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR))
def select_text(ctx: IdlocSession, target: str | Element, *, start_rx: float = 0.05, end_rx: float = 0.95) -> None:
    """Select visible text across target element via relative horizontal drag."""
    kernel.drag(ctx, target, target, src_rx=start_rx, src_ry=0.5, dst_rx=end_rx, dst_ry=0.5)
