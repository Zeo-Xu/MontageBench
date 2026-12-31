# -*- coding: utf-8 -*-
"""@_api_meta: Machine-readable @idloc_api decorator, API_META registry,
and re-entrancy-depth top-level trace wrapper (IDLOC_STANDARD.md §4).
"""
from __future__ import annotations

import functools
import inspect
import time
from dataclasses import dataclass
from typing import Any, Callable

VALID_TIERS = frozenset({"core", "ext"})
VALID_KINDS = frozenset({
    "locate", "reveal", "gesture", "control", "read",
    "web_geometry", "system", "wait", "util",
})
VALID_PLATFORMS = frozenset({"cdp", "uia"})


@dataclass(frozen=True)
class ApiMeta:
    name: str
    module: str
    tier: str
    kind: str
    id_args: tuple[str, ...]
    sys_args: tuple[str, ...]
    text_args: tuple[str, ...]
    gesture_classes: tuple[str, ...]
    platforms: tuple[str, ...]
    raises: tuple[str, ...]
    summary: str
    signature: str


API_META: dict[str, ApiMeta] = {}
API_FUNCS: dict[str, Callable[..., Any]] = {}


def _extract_all_id_args(bound: inspect.BoundArguments, meta: ApiMeta) -> list[str]:
    out: list[str] = []
    for arg_name in (*meta.id_args, *meta.sys_args):
        val = bound.arguments.get(arg_name)
        if val is None:
            continue
        lid = val if isinstance(val, str) else (str(val.logical_id) if hasattr(val, "logical_id") else None)
        if lid and lid not in out:
            out.append(lid)
    return out


def _extract_id_arg(bound: inspect.BoundArguments, meta: ApiMeta) -> str | None:
    ids = _extract_all_id_args(bound, meta)
    return ids[0] if ids else None


_STATE_READ_APIS = frozenset({"is_checked", "is_selected", "is_expanded", "is_enabled", "read_enum"})


def idloc_api(
    *,
    tier: str = "core",
    kind: str,
    id_args: tuple[str, ...] = (),
    sys_args: tuple[str, ...] = (),
    text_args: tuple[str, ...] = (),
    gesture_classes: tuple[str, ...] = (),
    platforms: tuple[str, ...] = ("cdp", "uia"),
    raises: tuple[str, ...] = (),
    summary: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    if tier not in VALID_TIERS:
        raise ValueError(f"Invalid @idloc_api tier: {tier!r}")
    if kind not in VALID_KINDS:
        raise ValueError(f"Invalid @idloc_api kind: {kind!r}")
    if not platforms or any(p not in VALID_PLATFORMS for p in platforms):
        raise ValueError(f"Invalid @idloc_api platforms: {platforms!r}")

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(fn)
        doc_summary = summary or ((fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else "")
        meta = ApiMeta(
            name=fn.__name__,
            module=fn.__module__,
            tier=tier,
            kind=kind,
            id_args=tuple(id_args),
            sys_args=tuple(sys_args),
            text_args=tuple(text_args),
            gesture_classes=tuple(gesture_classes),
            platforms=tuple(platforms),
            raises=tuple(raises),
            summary=doc_summary,
            signature=str(sig),
        )

        @functools.wraps(fn)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            # First positional arg is `ctx` (IdlocSession) when called through IdlocSession
            session = args[0] if args else kwargs.get("ctx")
            can_trace = hasattr(session, "_enter_api") and hasattr(session, "_exit_api")
            if not can_trace:
                return fn(*args, **kwargs)
            is_top = session._enter_api()
            t0 = time.monotonic()
            bound = sig.bind_partial(*args, **kwargs)
            all_ids = _extract_all_id_args(bound, meta)
            target_id = all_ids[0] if all_ids else None
            folded_before = getattr(session, "_last_folded_span", 0)
            try:
                if is_top:
                    for lid in all_ids:
                        session._check_view_drop(lid)
                result = fn(*args, **kwargs)
                if is_top:
                    dt_ms = int((time.monotonic() - t0) * 1000)
                    folded_after = getattr(session, "_last_folded_span", 0)
                    state_val = result if meta.name in _STATE_READ_APIS and isinstance(result, (bool, str)) else None
                    session._record_trace(
                        api=meta.name,
                        target_id=target_id,
                        target_ids=all_ids,
                        gesture_classes=list(meta.gesture_classes),
                        args_summary={k: repr(v)[:80] for k, v in bound.arguments.items() if k != "ctx"},
                        result_status="ok",
                        duration_ms=dt_ms,
                        folded_span=(folded_after - folded_before) if meta.kind == "reveal" else 0,
                        state_val=state_val,
                    )
                return result
            except Exception as exc:
                if is_top:
                    dt_ms = int((time.monotonic() - t0) * 1000)
                    code = getattr(exc, "code", type(exc).__name__)
                    session._record_trace(
                        api=meta.name,
                        target_id=target_id,
                        target_ids=all_ids,
                        gesture_classes=list(meta.gesture_classes),
                        args_summary={k: repr(v)[:80] for k, v in bound.arguments.items() if k != "ctx"},
                        result_status=f"err:{code}",
                        duration_ms=dt_ms,
                        folded_span=0,
                    )
                raise
            finally:
                session._exit_api()

        wrapped._idloc_meta = meta  # type: ignore[attr-defined]
        API_META[meta.name] = meta
        API_FUNCS[meta.name] = wrapped
        return wrapped

    return decorator
