#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""<app>_driver.py — Native Desktop (UIA) Stage 0–4 Mechanic driver template.

Copy this file into `<app>/mech/<app>_driver.py` and customize every `# TODO(app):` section.

Key rules:
- Compute per-field visibility via `UIAMechanic.uia_step_visible` (`readkit.uia_visible2`:
  zero-size, off-window, or occluded by a modal dialog -> invisible).
- Declare panel/toggle visibility dependencies in `VIS_MAP`.
- Run-2 clock shifting uses `mech_base`'s absolute helpers `set_clock_offset(days)` and
  `normalize_clock()` (override `_clock_run` if using a custom Forge VM transport, or set
  `CLOCK_ABSOLUTE = False` if unsupported).
"""
import os
import sys

_SKILL = (
    os.environ.get("MONTAGE_FORGE_ROOT")
    or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
)
sys.path.insert(0, os.path.join(_SKILL, "tools", "lib"))

from mech_base import UIAMechanic, ALL_VISIBLE      # noqa: E402,F401
import readkit as RK                                # noqa: E402


class Driver(UIAMechanic):
    DRIVER_VERSION = "1"
    # Declarative field visibility rules (e.g., side panels that hide dependent fields when closed).
    VIS_MAP = {
        "attrs*": {"field": "panes", "truthy": True},          # TODO(app): customize per app
        "sidebarItems": {"field": "sidePane", "eq": True},
        "statusText": {"field": "statusBar", "eq": True},
    }
    OP_CONTROLS = {
        "new_item": {"control": "button|new item", "page": "main"},
        "set_title": {"control": "input|title", "page": "main@selected"},
        "menu_export": {"control": "menu|export", "page": "*"},
    }
    FIELD_READERS = {
        "title": [{"v": 1, "reader": "rd_title_v1", "class": "logic"}],
        "attrs": [{"v": 1, "reader": "rd_attrs_v1", "class": "logic"}],
        "statusText": [{"v": 1, "reader": "rd_status_v1", "class": "aux"}],
    }
    TIMED_WRITERS = []                     # Must be explicitly declared even when empty
    ENTITY_ATTR_FIELDS = ("attrs",)        # Fields marked `_nv` when the active entity name is duplicated
    ACCOUNT_PREFS_BASELINE = None          # Example: {"sidebar_visible": True, "sort_mode": "name"}

    def read_raw(self):
        tree = self._tree() or []
        win = next((n.get("rect") for n in tree if n.get("role") == "window"), None)
        nodes = {
            "title": self._find(tree, "edit", "Title"),
            "attrs": self._find(tree, "table", "Attributes"),
            "statusText": self._find(tree, "status bar", None),
        }
        self._nodes = nodes
        snap = {f: getattr(self, self.reader_for(f)["reader"])() for f in self.FIELD_READERS}
        snap["panes"] = nodes["attrs"] is not None
        snap["statusBar"] = nodes["statusText"] is not None
        vis, _why = self.uia_step_visible({f: nodes.get(f) for f in self.FIELD_READERS}, win)
        rows = [{"title": n.get("name"), "id": n.get("path")} for n in tree if n.get("role") == "tree item"]
        _, dups = RK.index_unique(rows, "title", "id")
        geom, off = self.uia_geom({f: nodes.get(f) for f in self.FIELD_READERS}, win)
        return snap, vis, {"dups": dups, "current_key": snap.get("title"), "geom": geom, "offview": off, "vp": win}

    def rd_title_v1(self):
        n = self._nodes.get("title")
        return (n or {}).get("value")

    def rd_attrs_v1(self):
        n = self._nodes.get("attrs")
        return (n or {}).get("value")

    def rd_status_v1(self):
        n = self._nodes.get("statusText")
        return RK.norm_rendered((n or {}).get("name"))

    # ---- Optional showcase reveal hooks (for scrolling off-screen fields into view) ----
    def reveal_node(self, path):
        return (getattr(self, "_nodes", None) or {}).get(str(path).split("/")[0])

    def reveal_host_rect(self, path):
        return None  # TODO(app): return scrollable viewport rect [l, t, r, b], or None if unsupported

    def _reveal_wheel(self, x, y, notches):
        raise NotImplementedError("TODO(app): move pointer to (x, y) and send MOUSEEVENTF_WHEEL (-120 * notches)")

    # ---- Optional dynamic-control reveal hooks ----
    def is_visible(self, ident):
        """Return True/False if control `ident` is currently visible, or None if unimplemented."""
        return None

    def reveal_candidates(self):
        """Return single-step actions [{"op": ..., "args": ...}] that may reveal hidden controls."""
        return []

    @staticmethod
    def _find(tree, role, name):
        return next(
            (n for n in tree if n.get("role") == role and (name is None or (n.get("name") or "") == name)),
            None,
        )

    def reset(self):
        self._reset_impl()
        self.ensure_account_prefs()

    # ---- Screen recording (recommended for native UIA apps: deploy `tools/lib/rec_ffmpeg.py` via deploy-readkit) ----
    REC_GUEST_DIR = r"C:\Windows\Temp\forge_rec"
    REC_CLOCK = "host"

    def start_recording(self):
        import rec_ffmpeg as RF
        self._rec = RF.HostRecorder(
            self._rec_call, self._guest_get, self.REC_GUEST_DIR, clock=self.REC_CLOCK, debug_log=None
        )
        t0 = self._rec.start()
        self.rec_t0_err = self._rec.t0_err
        return t0

    def stop_recording(self):
        rec, self._rec = getattr(self, "_rec", None), None
        return rec.stop() if rec else None

    def _rec_call(self, op, **kw):
        raise NotImplementedError("TODO(app): forward recording op to Forge VM rec_ffmpeg.dispatch()")

    def _guest_get(self, path):
        raise NotImplementedError("TODO(app): fetch recorded mp4 bytes from the Forge VM (GET /get?path=)")

    def _reset_impl(self): raise NotImplementedError("TODO(app): close dialogs, clear state, return to default view")
    def do(self, op, args): raise NotImplementedError("TODO(app): perform real UIA/SendInput action")
    def _tree(self): raise NotImplementedError("TODO(app): return current window UIA tree")
    def _act(self, node, action): raise NotImplementedError
