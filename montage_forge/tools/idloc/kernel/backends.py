# -*- coding: utf-8 -*-
"""kernel/backends.py — Opaque Element handle, IdlocSession, runtime GESTURES.tsv
enforcement, and the 5 controlled kernel entries (IDLOC_STANDARD.md §4.1):
  1. dispatch_backend(el, *, cdp, uia)
  2. cdp_eval_on(el, fn_js, *args)
  3. uia_query(el, *, scope="self", control_types=None, props=, visible_only=True)
  4. element_geometry(el)
  5. bounded_iterate(step_fn, done_fn, *, max_steps)
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from idloc.errors import (
    CONFIG_ERROR,
    GESTURE_NOT_ALLOWED,
    INPUT_ERROR,
    KERNEL_MUTATION_VIOLATION,
    NOT_FOUND,
    TIMEOUT,
    IdlocError,
    ViewDropStop,
)

UIA_READONLY_PROPS: frozenset[str] = frozenset({
    "Name", "ControlType", "AutomationId", "Value", "IsEnabled", "IsOffscreen",
    "ToggleState", "SelectionState", "ExpandCollapseState", "RangeValue",
    "BoundingRectangle", "HasKeyboardFocus", "HelpText", "LocalizedControlType",
})

CDP_FORBIDDEN_JS_TOKENS: tuple[str, ...] = (
    "document", "window", "globalThis", "self", "top", "parent", "frames",
    "ownerDocument", "getRootNode", "closest", "parentNode", "parentElement",
    "offsetParent", "Sibling", "Function", "eval", "constructor", "__proto__",
    "prototype", "Reflect", "Proxy", "import", "async", "await", "Promise",
    "setTimeout", "queueMicrotask", "dispatchEvent", ".click(", ".focus(",
    ".blur(", ".select(", ".submit(", "scrollIntoView",
    "setAttribute", "innerHTML", "outerHTML", "insertAdjacentHTML",
    ".remove(", ".append(", ".prepend(", "replaceWith",
    "dataset", "__react", "__vue", "shadowRoot", "defaultView",
    "querySelector", "getElementsByTagName",
    "fetch", "XMLHttpRequest", "WebSocket", "indexedDB",
    "navigator", "location", "history", "importScripts",
    "textContent", "localStorage", "sessionStorage",
    "Object.assign", "Object.defineProperty", "Object.setPrototypeOf",
    "getPrototypeOf", "fromCharCode",
)

# Reject non-integer computed bracket indexing (e.g. this[c], ['constr'+'uctor']) and JS mutation operators.
_CDP_BRACKET_STR_RE = re.compile(r"\[\s*(?!\d+\s*\])[^]]+\]|['\"`]\s*\+\s*['\"`]")
_CDP_MUTATION_OP_RE = re.compile(r"(?<![=!<>])=(?![=>])|[+\-]{2}|\bdelete\b")


def validate_cdp_eval_js(fn_js: str) -> list[str]:
    """Single source of truth for static (idloc-lint) and runtime (cdp_eval_on) JS sandbox validation."""
    errs: list[str] = []
    if not isinstance(fn_js, str) or not fn_js.strip():
        return ["cdp_eval_on requires a non-empty static JS function string"]
    for tok in CDP_FORBIDDEN_JS_TOKENS:
        if tok in fn_js:
            errs.append(f"forbidden JS token `{tok}` in cdp_eval_on")
    if _CDP_BRACKET_STR_RE.search(fn_js):
        errs.append("computed bracket access or string concatenation is forbidden in cdp_eval_on")
    # Strip string literals & local `const/let/var <id> =` declarations before scanning for mutations
    stripped_js = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`", '""', fn_js)
    stripped_no_decl = re.sub(r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=", "DECL ", stripped_js)
    if _CDP_MUTATION_OP_RE.search(stripped_no_decl):
        errs.append("assignment or mutation operator is forbidden in read-only cdp_eval_on")
    return errs

_MOD_CANON: dict[str, str] = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "shift": "Shift",
    "alt": "Alt",
    "meta": "Meta",
    "cmd": "Meta",
    "command": "Meta",
    "win": "Meta",
    "super": "Meta",
}


def _normalize_gesture_key(key_or_params: str) -> str:
    """Canonicalize modifier/chord strings (case-insensitive & modifier-order-insensitive)."""
    raw = str(key_or_params or "").strip()
    if not raw or raw in ("-", "*"):
        return raw or "-"
    if "(" in raw:
        return raw
    # Split chord preserving trailing '+' key (e.g. 'Ctrl++' -> ['Ctrl', '+'])
    if raw == "+":
        return "+"
    if raw.endswith("++"):
        head = [p.strip() for p in raw[:-2].split("+") if p.strip()]
        parts = [*head, "+"]
    else:
        parts = [p.strip() for p in raw.split("+") if p.strip()]
    if not parts:
        return raw
    # If all parts are modifiers (e.g. click mods=('Shift','Ctrl')), sort canonically
    if all(p.lower() in _MOD_CANON for p in parts):
        mods = sorted({_MOD_CANON[p.lower()] for p in parts})
        return "+".join(mods)
    mods = sorted({_MOD_CANON.get(p.lower(), p) for p in parts[:-1]})
    last = parts[-1]
    last_norm = last.upper() if len(last) == 1 and last.isalpha() else last
    return "+".join([*mods, last_norm]) if mods else last_norm

MAX_BOUNDED_ITERATE_STEPS = 50


@dataclass(frozen=True)
class GeometryBox:
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class ElementGeometry:
    raw_box: GeometryBox
    visible_box: GeometryBox
    clipped: bool
    occluded: bool
    visible_fraction: float


class Element:
    """Opaque cross-platform element handle (IDLOC_STANDARD.md §4.2)."""

    __slots__ = ("logical_id", "_backend_kind", "_native_ref", "_session")

    def __init__(self, logical_id: str, backend_kind: str, native_ref: Any, session: "IdlocSession"):
        if backend_kind not in ("cdp", "uia"):
            raise IdlocError(CONFIG_ERROR, f"Unsupported backend kind: {backend_kind!r}")
        self.logical_id = logical_id
        self._backend_kind = backend_kind
        self._native_ref = native_ref
        self._session = session

    def __repr__(self) -> str:
        return f"Element(id={self.logical_id!r}, backend={self._backend_kind!r})"


class BackendAdapter:
    """Abstract runtime backend interface for live CDP / UIA or offline simulation."""

    backend_kind: str = "cdp"

    def resolve_elements(self, target_id: str, *, within: Element | None = None) -> list[Any]:
        raise NotImplementedError("Live CDP/UIA backend adapter must be attached for runtime execution")

    def cdp_eval_on_native(self, native_ref: Any, fn_js: str, args: tuple[Any, ...]) -> Any:
        raise NotImplementedError("Live CDP backend required for cdp_eval_on")

    def uia_query_native(
        self,
        native_ref: Any,
        *,
        scope: str,
        control_types: tuple[str, ...] | None,
        props: tuple[str, ...],
        visible_only: bool,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError("Live UIA backend required for uia_query")

    def geometry_native(self, native_ref: Any) -> ElementGeometry:
        raise NotImplementedError("Live backend required for element_geometry")

    def dispatch_input(self, gesture_class: str, target: Element | None, payload: dict[str, Any]) -> None:
        raise NotImplementedError("Live backend required for physical input dispatch")

    def read_native(self, kind: str, target: Element | None, payload: dict[str, Any]) -> Any:
        raise NotImplementedError("Live backend required for native read")

    def system_call(self, op: str, sys_id: str, payload: dict[str, Any]) -> Any:
        raise NotImplementedError("Live backend required for OS system channel")


class IdlocSession:
    """Bound per-run idloc session injected as `ctx.idloc`."""

    def __init__(
        self,
        *,
        target: str = "orig",
        platform: str = "web",
        backend: BackendAdapter | None = None,
        allowed_gestures: Iterable[tuple[str, str, str]] = (),
        id_table: dict[str, dict[str, str]] | None = None,
        orig_map: dict[str, dict[str, str]] | None = None,
        view_drop_triggers: dict[str, int] | None = None,
        gesture_settle_ms: int = 120,
        trace_path: Path | None = None,
    ):
        self.target = target
        self.platform = platform
        self._backend = backend or BackendAdapter()
        self._allowed_gestures: set[tuple[str, str]] = set()
        for gc, key_or_params, scope in allowed_gestures:
            if target == "replica" and scope == "orig_only":
                continue
            self._allowed_gestures.add((gc, _normalize_gesture_key(key_or_params)))
        self._id_table = id_table or {}
        self._orig_map = orig_map or {}
        self._view_drop_triggers = dict(view_drop_triggers or {})
        self.gesture_settle_ms = int(gesture_settle_ms)
        self._trace_path = trace_path
        self._depth = 0
        self._seq = 0
        self._op_seq = 0
        self._current_op = ""
        self._last_folded_span = 0
        self.trace_records: list[dict[str, Any]] = []

    def _enter_api(self) -> bool:
        self._depth += 1
        return self._depth == 1

    def _exit_api(self) -> None:
        self._depth = max(0, self._depth - 1)

    def _check_view_drop(self, target_id: str | None) -> None:
        if self.target != "replica" or not target_id:
            return
        if target_id in self._view_drop_triggers:
            trig = self._view_drop_triggers[target_id]
            if self._op_seq >= trig:
                raise ViewDropStop(dropped_id=target_id, trigger_op_seq=trig)

    def _enforce_gesture(self, gesture_class: str, key_or_params: str = "-") -> None:
        if not self._allowed_gestures:
            raise IdlocError(
                GESTURE_NOT_ALLOWED,
                f"Gesture {gesture_class!r} ({key_or_params}) rejected: GESTURES.tsv whitelist is empty",
            )
        norm_k = _normalize_gesture_key(key_or_params)
        if (gesture_class, norm_k) in self._allowed_gestures:
            return
        if (gesture_class, "*") in self._allowed_gestures:
            return
        raise IdlocError(
            GESTURE_NOT_ALLOWED,
            f"Gesture {gesture_class!r} ({key_or_params}) is not registered in drive/GESTURES.tsv for target={self.target}",
        )

    def _record_trace(
        self,
        *,
        api: str,
        target_id: str | None,
        target_ids: list[str] | None = None,
        gesture_classes: list[str],
        args_summary: dict[str, str],
        result_status: str,
        duration_ms: int,
        folded_span: int,
        state_val: Any = None,
    ) -> None:
        self._seq += 1
        rec: dict[str, Any] = {
            "seq": self._seq,
            "op_seq": self._op_seq,
            "ts_ms": int(time.time() * 1000),
            "api": api,
            "id": target_id,
            "gesture_classes": gesture_classes,
            "args": args_summary,
            "result": result_status,
            "duration_ms": duration_ms,
            "folded_span": folded_span,
        }
        if target_ids:
            rec["ids"] = list(target_ids)
        if state_val is not None:
            rec["state_val"] = state_val
        self.trace_records.append(rec)
        if self._trace_path is not None:
            self._trace_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._trace_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def __getattr__(self, name: str) -> Any:
        from idloc._api_meta import API_FUNCS

        if name in API_FUNCS:
            fn = API_FUNCS[name]
            return lambda *args, **kwargs: fn(self, *args, **kwargs)
        raise AttributeError(f"IdlocSession has no public API {name!r}")


# ---------------------------------------------------------------------------
# The 5 controlled kernel entries (IDLOC_STANDARD.md §4.1)
# ---------------------------------------------------------------------------

def dispatch_backend(el: Element, *, cdp: Callable[[], Any], uia: Callable[[], Any]) -> Any:
    """Controlled Entry #1: Symmetrical backend dispatch requiring both non-empty callbacks."""
    if not isinstance(el, Element):
        raise IdlocError(INPUT_ERROR, "dispatch_backend expects an Element handle")
    if not callable(cdp) or not callable(uia):
        raise IdlocError(CONFIG_ERROR, "dispatch_backend requires both callable cdp and uia branches")
    if el._backend_kind == "cdp":
        return cdp()
    if el._backend_kind == "uia":
        return uia()
    raise IdlocError(CONFIG_ERROR, f"Unknown element backend: {el._backend_kind!r}")


def cdp_eval_on(el: Element, fn_js: str, *args: Any) -> Any:
    """Controlled Entry #2: Element-scoped read-only sync JS evaluation with global shadowing & MutationObserver guard."""
    if not isinstance(el, Element) or el._backend_kind != "cdp":
        raise IdlocError(INPUT_ERROR, "cdp_eval_on requires a CDP Element")
    js_errs = validate_cdp_eval_js(fn_js)
    if js_errs:
        code = INPUT_ERROR if not isinstance(fn_js, str) or not fn_js.strip() else KERNEL_MUTATION_VIOLATION
        raise IdlocError(code, js_errs[0])
    geom = el._session._backend.geometry_native(el._native_ref)
    if geom.visible_fraction <= 0.0:
        raise IdlocError(NOT_FOUND, f"Element {el.logical_id} is not visible on screen", target_id=el.logical_id)
    res = el._session._backend.cdp_eval_on_native(el._native_ref, fn_js, args)
    if not isinstance(res, (type(None), bool, int, float, str, list, dict)):
        raise IdlocError(KERNEL_MUTATION_VIOLATION, "cdp_eval_on must return JSON-primitive values only")
    return res


def uia_query(
    el: Element,
    *,
    scope: str = "self",
    control_types: tuple[str, ...] | None = None,
    props: tuple[str, ...] = (),
    visible_only: bool = True,
) -> list[dict[str, Any]]:
    """Controlled Entry #3: Declarative read-only UIA subtree query returning plain dicts only."""
    if not isinstance(el, Element) or el._backend_kind != "uia":
        raise IdlocError(INPUT_ERROR, "uia_query requires a UIA Element")
    if scope not in ("self", "children", "subtree"):
        raise IdlocError(INPUT_ERROR, f"Invalid uia_query scope: {scope!r}")
    if visible_only is not True:
        raise IdlocError(INPUT_ERROR, "uia_query requires visible_only=True")
    bad_props = [p for p in props if p not in UIA_READONLY_PROPS]
    if bad_props:
        raise IdlocError(INPUT_ERROR, f"Non-whitelisted UIA props: {bad_props}")
    return el._session._backend.uia_query_native(
        el._native_ref,
        scope=scope,
        control_types=control_types,
        props=props,
        visible_only=True,
    )


def element_geometry(el: Element) -> ElementGeometry:
    """Controlled Entry #4: Unified cross-platform raw_box / visible_box / clipping / occlusion geometry."""
    if not isinstance(el, Element):
        raise IdlocError(INPUT_ERROR, "element_geometry expects an Element handle")
    return el._session._backend.geometry_native(el._native_ref)


def bounded_iterate(
    step_fn: Callable[[int], Any],
    done_fn: Callable[[int, Any], bool],
    *,
    max_steps: int,
    session: IdlocSession | None = None,
) -> tuple[bool, int, Any]:
    """Controlled Entry #5: Bounded reveal loop (hard cap max_steps <= 50) recording folded_span."""
    if not isinstance(max_steps, int) or max_steps < 1 or max_steps > MAX_BOUNDED_ITERATE_STEPS:
        raise IdlocError(INPUT_ERROR, f"bounded_iterate max_steps must be in [1, {MAX_BOUNDED_ITERATE_STEPS}]")
    last_val: Any = None
    for step in range(1, max_steps + 1):
        last_val = step_fn(step)
        if session is not None:
            session._last_folded_span += 1
        if done_fn(step, last_val):
            return True, step, last_val
    raise IdlocError(TIMEOUT, f"bounded_iterate exceeded max_steps={max_steps}")
