# -*- coding: utf-8 -*-
"""tools/idloc/kernel — Read-only atomic kernel & 5 controlled entries (locked by CORE.sha256)."""
from idloc.kernel.backends import (
    BackendAdapter,
    Element,
    ElementGeometry,
    GeometryBox,
    IdlocSession,
    bounded_iterate,
    cdp_eval_on,
    dispatch_backend,
    element_geometry,
    uia_query,
)
from idloc.kernel import locator_dsl, os_channels, win_input
from idloc.kernel.cdp_backend import CdpBackend
from idloc.kernel.uia_backend import UiaBackend
from idloc.kernel import primitives as _primitives  # noqa: F401 — registers core @idloc_api entries


def connect_backend(
    profile: dict,
    *,
    target: str = "orig",
    orig_map: dict | None = None,
    target_config: dict | None = None,
    cdp_host: str | None = None,
    cdp_port: int | None = None,
    page_url: str | None = None,
    task_id: str | None = None,
) -> BackendAdapter:
    """Instantiate a live `CdpBackend` (Web/Electron) or `UiaBackend` (Windows desktop)
    from `drive/runtime_profile.json` and optional CLI/target overrides.
    """
    prof = dict(profile or {})
    if task_id and isinstance(prof.get("task_overrides"), dict):
        ov = prof["task_overrides"].get(task_id)
        if isinstance(ov, dict):
            prof.update(ov)

    entry = dict(target_config or {})
    if not entry and isinstance(prof.get("target_entry"), dict):
        entry = dict(prof["target_entry"].get(target) or {})

    backend_name = str(prof.get("backend") or ("cdp" if prof.get("platform", "web") == "web" else "uia")).lower()
    if backend_name == "cdp":
        port = int(cdp_port if cdp_port is not None else entry.get("cdp_port", prof.get("cdp_port", 9222)))
        host = str(cdp_host if cdp_host is not None else entry.get("cdp_host", prof.get("cdp_host", "127.0.0.1")))
        url = page_url if page_url is not None else entry.get("url")
        return CdpBackend(
            host=host,
            port=port,
            page_url=str(url) if url else None,
            target=target,
            orig_map=orig_map,
            dialog_policy=str(prof.get("dialog_policy", "auto_accept")),
            download_dir=entry.get("download_dir") or prof.get("download_dir"),
            restart_cmd=entry.get("restart_hook") or entry.get("cmd"),
        )
    if backend_name == "uia":
        procs = entry.get("processes") or prof.get("processes") or ()
        if isinstance(procs, str):
            procs = (procs,)
        pids = entry.get("pids") or prof.get("pids") or ()
        return UiaBackend(
            processes=tuple(procs),
            pids=tuple(int(p) for p in pids),
            target=target,
            orig_map=orig_map,
            download_dir=entry.get("download_dir") or prof.get("download_dir"),
            restart_cmd=entry.get("restart_hook") or entry.get("cmd"),
        )
    from idloc.errors import CONFIG_ERROR, IdlocError

    raise IdlocError(CONFIG_ERROR, f"Unsupported runtime_profile backend: {backend_name!r}")
from idloc.kernel.primitives import (
    aux_windows,
    box,
    canvas_op,
    clear_clipboard,
    click,
    click_at,
    double_click,
    drag,
    find,
    find_all,
    find_sys,
    focus,
    has_focus,
    hover,
    is_checked,
    is_enabled,
    is_expanded,
    is_selected,
    is_visible,
    op_begin,
    press_keys,
    read_clipboard,
    read_color,
    read_download,
    read_enum,
    read_range,
    read_text,
    read_value,
    restart_app,
    right_click,
    settle,
    top_window_keys,
    type_text,
    wait_ui_quiet,
    wheel,
    window_close,
    window_key_of,
    window_state,
)

__all__ = [
    "BackendAdapter", "CdpBackend", "UiaBackend", "connect_backend",
    "locator_dsl", "os_channels", "win_input",
    "Element", "ElementGeometry", "GeometryBox", "IdlocSession",
    "dispatch_backend", "cdp_eval_on", "uia_query", "element_geometry", "bounded_iterate",
    "find", "find_all", "find_sys", "click", "double_click", "right_click", "click_at",
    "type_text", "press_keys", "drag", "hover", "wheel", "focus", "canvas_op",
    "read_text", "read_value", "read_enum", "read_range", "read_color",
    "is_visible", "is_checked", "is_selected", "is_expanded", "is_enabled", "has_focus",
    "box", "op_begin", "settle", "wait_ui_quiet",
    "read_clipboard", "clear_clipboard", "read_download",
    "window_state", "window_close", "restart_app",
    "aux_windows", "top_window_keys", "window_key_of",
]
