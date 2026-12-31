#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""<app>_driver.py — Web / Electron (CDP) Stage 0–4 Mechanic driver template.

Copy this file into `<app>/mech/<app>_driver.py` and customize every `# TODO(app):` section.

Key rules:
- Shared readkit modules (`readkit`, `readkit_js`, `read_stable`, `mech_base`) stay in the
  MontageForge release tree and are imported from `$MONTAGE_FORGE_ROOT/tools/lib` on the host
  (or deployed to the Forge VM via `montage-forge lib deploy-readkit`). Do not copy them into `<app>/mech/`.
- Gate A (`montage-forge gates driver-lint`) checks that `VIS_MAP`, `DRIVER_VERSION`, and `FIELD_READERS`
  are declared, `snapshot()` is not overridden, existing `FIELD_READERS` implementations are
  append-only, and `OP_CONTROLS` / `TIMED_WRITERS` are declared.
- Performance helpers (`FastCDPMixin` in `tools/lib/cdp_fast.py`) reduce round-trips without
  altering read semantics and fall back automatically on error (disable via `MONTAGE_FAST_OPS=0`).
- For login-required SaaS apps, declare `ACCOUNT_PREFS_BASELINE` and implement
  `read_account_prefs()` / `set_account_pref()` so `reset()` enforces a consistent baseline
  recorded in step-0 `_env.account_prefs`. Set `ACCOUNT_PREFS_BASELINE = None` for stateless apps.
- Liveness checks use `CDPMechanic.cdp_probe()` (port check + page-level `Runtime.evaluate('1')`
  with timeout + dismissing blocking `beforeunload` dialogs).
- Run-2 clock shifting uses `mech_base`'s absolute helpers `set_clock_offset(days)` and
  `normalize_clock()` (never relative date adjustments that can drift).
"""
import os
import sys

_SKILL = (
    os.environ.get("MONTAGE_FORGE_ROOT")
    or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
)
sys.path.insert(0, os.path.join(_SKILL, "tools", "lib"))

from mech_base import CDPMechanic, ALL_VISIBLE      # noqa: E402,F401
import readkit as RK                                # noqa: E402
from readkit_js import RK2_JS, RKW_JS, RKG_JS       # noqa: E402,F401
from cdp_fast import FastCDPMixin                   # noqa: E402

# In-page snapshot script: reads rendered display text and computes `_step_visible` via RK2_JS.
SNAP_JS = RK2_JS + RKG_JS + r"""
(function(){
  var out = {}, vis = {}, els = {};
  var res = RK.resultScope(document.body, {markers: '.result'});         // TODO(app): result container
  out.result = res ? res.lines : null; out._res_stop = res ? res.stopped_at : null;
  var inp = document.querySelector('#input'); out.input = RK.text(inp); els.input = inp;  // TODO(app): main input
  els.result = document.querySelector('.result');
  var faq = document.querySelector('.faq [aria-expanded=true]');
  out.faqOpen = !!faq; vis.faqOpen = faq ? RK.vis(faq).inView : true;
  out._step_visible = vis;
  var g = RKG.meta(els); out._geom = g.geom; out._vp = g.vp; out._offview = g.offview;
  out._env = {screen: [screen.width, screen.height], inner: [innerWidth, innerHeight], dpr: devicePixelRatio, browser_ver: navigator.userAgent};
  return out;
})()"""


class Driver(FastCDPMixin, CDPMechanic, RK.ReadKitMixin):
    DRIVER_VERSION = "1"                         # Bump when driver behavior changes; keep old FIELD_READERS intact
    # Declarative field visibility map (`readkit.vis_rule_ok` format). Use `VIS_MAP = ALL_VISIBLE` if all fields are always visible.
    VIS_MAP = {
        "history*": {"page": "history"},         # TODO(app): example page-scoped field
        "faqOpen": {"field": "faqOpen", "truthy": True},
    }
    # Primary control binding per op (kept in sync with fields.json `op_controls`).
    OP_CONTROLS = {
        "type_text": {"control": "input|input", "page": "main"},
        "convert": {"control": "button|convert", "page": "main"},
        "copy": {"control": "mech|copy", "page": "*"},
        "reload": {"control": None, "note": "Lifecycle action, no single control"},
    }
    # Append-only field reader registry (add v2 instead of editing v1 in place).
    FIELD_READERS = {
        "result": [{"v": 1, "reader": "rd_result_v1", "container": ".result", "class": "logic"}],
        "input": [{"v": 1, "reader": "rd_input_v1", "class": "shell"}],
        "faqOpen": [{"v": 1, "reader": "rd_faq_v1", "class": "aux"}],
    }
    # Timed background writers (e.g. auto-clearing clipboard or auto-lock). Use `[]` if none.
    TIMED_WRITERS = [
        {"op": "copy", "delay_s": 30, "fields": ["clipboard"], "note": "Example: clipboard auto-clear"},
    ]

    # ---- FastCDPMixin settings ----
    READY_SIG_JS = "[...document.querySelectorAll('.result, #input')].map(e => e.value ?? e.innerText)"  # TODO(app)
    FAST_OPS = {"type_text": ("type", "#input", "text")}                  # TODO(app): op -> (type|select|click, selector, arg_key)
    PREROLL_SELECTOR = ".result"                                          # TODO(app): scroll target at recording start
    REVEAL_LOCATORS = {"result": ".result", "input": "#input"}            # TODO(app): root field -> CSS selector for reveal
    RELAY = None                                                          # Optional persistent CDP relay config; None disables
    ENTITY_ATTR_FIELDS = ()
    PASTE_OPS = ()

    # ---- Account preference baseline (set to None for apps without user accounts) ----
    ACCOUNT_PREFS_BASELINE = None  # Example: {"theme": "light", "keyboard_shortcuts": True}

    # ---- Snapshot reading ----
    def read_raw(self):
        raw = self._eval(SNAP_JS) or {}
        self._raw = raw
        snap = {f: getattr(self, self.reader_for(f)["reader"])() for f in self.FIELD_READERS}
        snap["_res_stop"] = raw.get("_res_stop")
        return (
            snap,
            raw.get("_step_visible") or {},
            {"env": raw.get("_env"), "geom": raw.get("_geom"), "vp": raw.get("_vp"), "offview": raw.get("_offview")},
        )

    def rd_result_v1(self): return self._raw.get("result")
    def rd_input_v1(self): return self._raw.get("input")
    def rd_faq_v1(self): return self._raw.get("faqOpen")

    # ---- Optional reveal hooks for hidden / dynamic controls ----
    def is_visible(self, ident):
        """Return True/False if control `ident` is currently visible, or None if unimplemented."""
        return None

    def reveal_candidates(self):
        """Return single-step actions [{"op": ..., "args": ...}] that may reveal hidden controls on this page."""
        return []

    # ---- Account preferences (read via API/DOM, write via real UI input only) ----
    def read_account_prefs(self):
        raise NotImplementedError("TODO(app): read current account preferences")

    def set_account_pref(self, pref, value):
        raise NotImplementedError("TODO(app): toggle account preference through real UI controls")

    # ---- Actions ----
    def reset(self):
        self._reset_impl()
        self.ensure_account_prefs()

    def _reset_impl(self):
        raise NotImplementedError("TODO(app): restore clean initial state (clear data, close modals, return to default view)")

    def do(self, op, args):
        if self.try_fast(op, args):
            return None
        args, plan = RK.resolve_clip(
            op, args, self._clipboard() if "$CLIP" in repr(args) else None, paste_ops=self.PASTE_OPS
        )
        self.rk_note_clip(plan)
        if op == "type_text":
            return self.type_and_verify("input", args.get("text", ""), mode="replace", field="input")
        raise NotImplementedError(f"TODO(app): implement real-input handler for op {op!r}")

    # ---- Type-and-verify hooks (ReadKitMixin) ----
    def _rk_clear(self, target):
        self._input("hotkey ctrl a")
        self._input("key delete")

    def _rk_type(self, target, text, plan):
        for st in plan:
            if st[0] == "chars":
                self._input("type " + st[1])
            elif st[0] == "enter":
                self._input("key enter")
            elif st[0] == "key":
                self._input("key " + st[1])

    def _rk_set(self, target, text, how):
        raise NotImplementedError("TODO(app): fallback single-shot input setter")

    def read_back(self, target):
        return self._eval("RK.text(document.querySelector('#input'))")

    def _clipboard(self):
        raise NotImplementedError("TODO(app): Unicode-safe clipboard read")

    def _ready(self, expected=None):
        if self.wait_ready_inpage(expected):
            return
        raise NotImplementedError("TODO(app): fallback readiness wait")

    # ---- Recording ----
    def start_recording(self):
        t0 = self._start_recording_impl()
        self.preroll()
        return t0

    def _start_recording_impl(self):
        raise NotImplementedError("TODO(app): start Forge VM recording and return Forge VM timestamp")

    # ---- CDP liveness probe ----
    CDP_PROBE_TIMEOUT_S = 8.0

    def _cdp_port_ok(self):
        return None  # TODO(app): return True if GET http://127.0.0.1:<port>/json/version succeeds

    def health(self):
        r = self.cdp_probe()
        self._last_probe = r
        return bool(r.get("ok"))

    def _cdp_ok(self):
        return self.health()

    # ---- Low-level Forge VM / CDP transport primitives ----
    def _eval(self, js): return self._eval_fast(js)
    def _eval_direct(self, js): raise NotImplementedError("TODO(app): execute CDP Runtime.evaluate")
    def _cmd(self, command, params=None): raise NotImplementedError("TODO(app): send CDP command via browser/VM transport")
    def _input_cmds(self, cmds): raise NotImplementedError("TODO(app): send input batch to Forge VM transport")
    def _input(self, cmd): raise NotImplementedError("TODO(app): send single real-input command to Forge VM transport")
