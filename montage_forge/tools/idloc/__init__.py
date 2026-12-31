# -*- coding: utf-8 -*-
"""tools/idloc — Public cross-platform ID-Locator Library (IDLOC_STANDARD.md v2.0).

Auto-discovers `kernel/`, `std/`, and star-topology `ext/*.py` into `API_META` & `API_FUNCS`.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path

from idloc._api_meta import API_FUNCS, API_META, ApiMeta, idloc_api
from idloc.errors import (
    ALL_ERROR_CODES,
    AMBIGUOUS,
    CONFIG_ERROR,
    GESTURE_NOT_ALLOWED,
    INPUT_ERROR,
    KERNEL_MUTATION_VIOLATION,
    NOT_FOUND,
    TIMEOUT,
    UNKNOWN_ID,
    IdlocError,
    ViewDropStop,
)
from idloc import kernel, std  # noqa: F401 — triggers core API registration
from idloc.kernel import (
    BackendAdapter,
    CdpBackend,
    Element,
    ElementGeometry,
    GeometryBox,
    IdlocSession,
    UiaBackend,
    connect_backend,
    locator_dsl,
)

_PKG_DIR = Path(__file__).resolve().parent
VERSION: str = (_PKG_DIR / "VERSION").read_text(encoding="utf-8").strip()


def load_deprecated() -> dict[str, dict[str, str]]:
    p = _PKG_DIR / "DEPRECATED.json"
    if not p.is_file():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    dep = data.get("deprecated")
    return dep if isinstance(dep, dict) else {}


def discover_extensions() -> list[str]:
    """Import all star-topology `ext/<fn>.py` modules (ignoring _* files) to register into API_META."""
    ext_dir = _PKG_DIR / "ext"
    loaded: list[str] = []
    if not ext_dir.is_dir():
        return loaded
    for py in sorted(ext_dir.glob("*.py")):
        if py.name.startswith("_"):
            continue
        mod_name = f"idloc.ext.{py.stem}"
        importlib.import_module(mod_name)
        loaded.append(py.stem)
    return loaded


LOADED_EXTENSIONS: list[str] = discover_extensions()

__all__ = [
    "VERSION",
    "API_META",
    "API_FUNCS",
    "ApiMeta",
    "idloc_api",
    "Element",
    "ElementGeometry",
    "GeometryBox",
    "BackendAdapter",
    "CdpBackend",
    "UiaBackend",
    "connect_backend",
    "locator_dsl",
    "IdlocSession",
    "IdlocError",
    "ViewDropStop",
    "ALL_ERROR_CODES",
    "NOT_FOUND",
    "AMBIGUOUS",
    "GESTURE_NOT_ALLOWED",
    "TIMEOUT",
    "UNKNOWN_ID",
    "CONFIG_ERROR",
    "INPUT_ERROR",
    "KERNEL_MUTATION_VIOLATION",
    "kernel",
    "std",
    "load_deprecated",
    "discover_extensions",
    "LOADED_EXTENSIONS",
]
