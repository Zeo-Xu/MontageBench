# -*- coding: utf-8 -*-
"""kernel/uia_backend.py — Production Windows UI Automation (UIA) backend
implementing `BackendAdapter` via lazy `comtypes` + `UIAutomationCore.dll`.

100% generic, zero app-specific workarounds, zero third-party `uiautomation`
package dependency. Imports cleanly on Linux/macOS (COM is initialized lazily
on first live Windows call) so cross-platform unit tests & offline gates work
everywhere.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Any

from idloc.errors import (
    CONFIG_ERROR,
    INPUT_ERROR,
    NOT_FOUND,
    TIMEOUT,
    IdlocError,
)
from idloc.kernel import locator_dsl as DSL
from idloc.kernel import os_channels, win_input
from idloc.kernel.backends import (
    UIA_READONLY_PROPS,
    BackendAdapter,
    Element,
    ElementGeometry,
    GeometryBox,
)

# Standard UIA TreeScope & Property / Pattern IDs
TS_ELEMENT, TS_CHILDREN, TS_DESC, TS_SUBTREE = 1, 2, 4, 7
P_RUNTIME, P_RECT, P_PID, P_CTYPE, P_NAME, P_FOCUS, P_ENABLED, P_AID, P_CLASS = (
    30000, 30001, 30002, 30003, 30005, 30008, 30010, 30011, 30012,
)
P_HELP, P_OFFSCREEN, P_FRAMEWORK, P_LOCALIZED_TYPE = 30013, 30022, 30024, 30004
P_HAS_SCROLL, P_HAS_SELITEM, P_HAS_TEXT, P_HAS_TOGGLE, P_HAS_VALUE = (
    30034, 30036, 30040, 30041, 30043,
)
P_VALUE, P_SELECTED, P_TOGGLE, P_EXPAND_STATE = 30045, 30079, 30086, 30070
P_RANGE_VAL, P_RANGE_MIN, P_RANGE_MAX = 30047, 30049, 30050
P_LEGACY_STATE = 30096
PAT_VALUE, PAT_RANGE, PAT_SCROLL, PAT_TEXT = 10002, 10003, 10004, 10014

UIA_TYPES: dict[int, str] = {
    50000: "Button",
    50001: "Calendar",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50006: "Image",
    50007: "ListItem",
    50008: "List",
    50009: "Menu",
    50010: "MenuBar",
    50011: "MenuItem",
    50012: "ProgressBar",
    50013: "RadioButton",
    50014: "ScrollBar",
    50015: "Slider",
    50016: "Spinner",
    50017: "StatusBar",
    50018: "Tab",
    50019: "TabItem",
    50020: "Text",
    50021: "ToolBar",
    50022: "ToolTip",
    50023: "Tree",
    50024: "TreeItem",
    50025: "Custom",
    50026: "Group",
    50027: "Thumb",
    50028: "DataGrid",
    50029: "DataItem",
    50030: "Document",
    50031: "SplitButton",
    50032: "Window",
    50033: "Pane",
    50034: "Header",
    50035: "HeaderItem",
    50036: "Table",
    50037: "TitleBar",
    50038: "Separator",
}
_TYPE_ID_BY_LOWER: dict[str, int] = {v.lower(): k for k, v in UIA_TYPES.items()}
_TYPE_ID_BY_LOWER.update({f"{v.lower()}control": k for k, v in UIA_TYPES.items()})

# Mapping from UIA ControlType name to closed Stage 5 ROLES vocabulary
UIA_TO_STAGE5_ROLE: dict[str, str] = {
    "Button": "button",
    "SplitButton": "button",
    "Hyperlink": "link",
    "CheckBox": "checkbox",
    "RadioButton": "radio",
    "ComboBox": "combobox",
    "Edit": "textbox",
    "Document": "textbox",
    "Spinner": "spinbutton",
    "Slider": "slider",
    "Tab": "tablist",
    "TabItem": "tab",
    "Menu": "menu",
    "MenuBar": "menu",
    "MenuItem": "menuitem",
    "List": "listbox",
    "ListItem": "option",
    "Tree": "tree",
    "TreeItem": "treeitem",
    "DataGrid": "grid",
    "Table": "table",
    "DataItem": "row",
    "Header": "row",
    "HeaderItem": "gridcell",
    "ToolBar": "toolbar",
    "ToolTip": "tooltip",
    "StatusBar": "status",
    "ProgressBar": "progressbar",
    "Window": "dialog",
    "Pane": "region",
    "Group": "region",
    "Text": "status",
}

_SKIP_WINDOW_CLASSES = frozenset({"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW"})
_HIT_SPOTS: tuple[tuple[float, float], ...] = (
    (0.5, 0.5), (0.5, 0.25), (0.5, 0.75), (0.25, 0.5), (0.75, 0.5),
    (0.15, 0.5), (0.85, 0.5), (0.3, 0.3), (0.7, 0.3), (0.3, 0.7), (0.7, 0.7),
)


# ---------------------------------------------------------------------------
# Pure-Python helpers (testable cross-platform without Windows COM)
# ---------------------------------------------------------------------------

def match_automation_id_token(raw_automation_id: str | None, target_id: str) -> bool:
    """Exact space-separated token match for replica AutomationId (never substring/prefix)."""
    if not raw_automation_id or not target_id:
        return False
    return target_id in str(raw_automation_id).split()


def strip_mnemonic(name: str | None) -> str:
    """Strip Win32/WinForms '&' access-key prefix while turning '&&' into literal '&'."""
    s = str(name or "")
    if "&" not in s:
        return s
    sentinel = "\x00"
    s = s.replace("&&", sentinel)
    s = re.sub(r"&(?=\S)", "", s)
    return s.replace(sentinel, "&")


def uia_type_id(name: str) -> int | None:
    return _TYPE_ID_BY_LOWER.get(str(name or "").strip().lower())


def map_uia_role(ctype_name: str) -> str:
    return UIA_TO_STAGE5_ROLE.get(ctype_name, "region")


def intersect_rect(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float, float] | None:
    l, t, r, bt = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (l, t, r, bt) if r > l and bt > t else None


# ---------------------------------------------------------------------------
# Lazy Windows COM UIA loader
# ---------------------------------------------------------------------------

_UIA_STATE: dict[str, Any] = {}


def _uia() -> Any:
    if sys.platform != "win32":
        raise IdlocError(CONFIG_ERROR, "UiaBackend requires Windows with UIAutomationCore.dll")
    if "uia" not in _UIA_STATE:
        try:
            import comtypes  # type: ignore[import-not-found]
            import comtypes.client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise IdlocError(
                CONFIG_ERROR,
                "Windows UIA backend requires `comtypes` (pip install comtypes)",
            ) from exc
        try:
            from comtypes.gen import UIAutomationClient as U  # type: ignore[import-not-found]
        except ImportError:
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as U  # type: ignore[import-not-found]
        uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        _UIA_STATE["U"] = U
        _UIA_STATE["uia"] = uia
        _UIA_STATE["cwalker"] = uia.ControlViewWalker
        _UIA_STATE["rwalker"] = uia.RawViewWalker
    return _UIA_STATE["uia"]


def _prop(el: Any, pid: int, default: Any = None) -> Any:
    try:
        v = el.GetCurrentPropertyValue(pid)
        return default if v is None else v
    except Exception:
        return default


def _rect(el: Any) -> tuple[float, float, float, float]:
    r = el.CurrentBoundingRectangle
    return (float(r.left), float(r.top), float(r.right), float(r.bottom))


def _rid(el: Any) -> tuple[Any, ...] | None:
    try:
        r = tuple(el.GetRuntimeId())
        if r:
            return r
    except Exception:
        return None
    try:
        return ("path", el.CurrentControlType, el.CurrentName or "", el.CurrentAutomationId or "", _rect(el))
    except Exception:
        return None


def _eval_uia_predicate(el: Any, pred: DSL.StatePredicate) -> bool | None:
    if pred.kind == "native":
        return None
    res: bool | None = None
    if pred.kind == "text":
        txt = strip_mnemonic(el.CurrentName or "")
        res = DSL.match_op(pred.op, pred.value, txt)
    elif pred.kind == "uia":
        prop_map = {
            "name": lambda: strip_mnemonic(el.CurrentName or ""),
            "value": lambda: str(_prop(el, P_VALUE, "") or ""),
            "automationid": lambda: str(el.CurrentAutomationId or ""),
            "classname": lambda: str(el.CurrentClassName or ""),
            "helptext": lambda: str(_prop(el, P_HELP, "") or ""),
            "toggle": lambda: str(_prop(el, P_TOGGLE, "")),
            "togglestate": lambda: str(_prop(el, P_TOGGLE, "")),
            "selected": lambda: str(bool(_prop(el, P_SELECTED, False))).lower(),
            "expandstate": lambda: str(_prop(el, P_EXPAND_STATE, "")),
            "enabled": lambda: str(bool(_prop(el, P_ENABLED, True))).lower(),
        }
        fn = prop_map.get(pred.name.lower())
        if fn is not None:
            res = DSL.match_op(pred.op, pred.value, fn())
    if res is None:
        return None
    return (not res) if pred.neg else res


def _eval_uia_state_expr(el: Any, expr: DSL.StateExpr) -> bool | None:
    vals = [_eval_uia_predicate(el, p) for p in expr.predicates]
    if any(v is False for v in vals):
        return False
    if any(v is None for v in vals):
        return None
    return True


_LOOPBACK_NO_SCHEME_RE = re.compile(r"^(?:127\.0\.0\.1|localhost)(?::\d+)?(?:/|\?|#|$)")


def normalize_system_url_text(logical_id: str, text: str) -> str:
    """Restore omitted `http://` scheme on loopback URLs read from OS browser address bars (`-S` system IDs)."""
    if "-S" in str(logical_id) and isinstance(text, str):
        s = text.strip()
        if _LOOPBACK_NO_SCHEME_RE.match(s):
            return "http://" + s
    return text


class UiaBackend(BackendAdapter):
    """Live Windows UI Automation backend for native desktop apps."""

    backend_kind: str = "uia"

    def __init__(
        self,
        *,
        processes: tuple[str, ...] = (),
        pids: tuple[int, ...] = (),
        target: str = "orig",
        orig_map: dict[str, dict[str, str]] | None = None,
        download_dir: str | None = None,
        restart_cmd: list[str] | str | None = None,
    ):
        self.processes = tuple(p.lower() for p in processes)
        self.pids = tuple(int(p) for p in pids)
        self.target = target
        self.orig_map = orig_map or {}
        self.download_dir = download_dir
        self.restart_cmd = restart_cmd
        self._parsed_loc_cache: dict[str, DSL.ParsedLocator] = {}
        self._parsed_state_cache: dict[str, DSL.ParsedStateRules] = {}

    # ------------------------------------------------------------ Window discovery
    def _target_pids(self, extra_proc: str | None = None) -> set[int]:
        names = {extra_proc.lower()} if extra_proc else set(self.processes)
        pids = set() if extra_proc else set(self.pids)
        if names:
            try:
                import psutil  # type: ignore[import-not-found]

                for p in psutil.process_iter(["name"]):
                    if (p.info.get("name") or "").lower() in names:
                        pids.add(int(p.pid))
            except ImportError:
                pass
        return pids

    def _roots(self, extra_proc: str | None = None) -> list[Any]:
        uia = _uia()
        pids = self._target_pids(extra_proc)
        restrict = bool(self.processes or self.pids or extra_proc)
        arr = uia.GetRootElement().FindAll(TS_CHILDREN, uia.CreateTrueCondition())
        cands = [arr.GetElement(i) for i in range(arr.Length if arr else 0)]
        for h, _title, r, p, cls in win_input.top_windows():
            if cls in _SKIP_WINDOW_CLASSES or (restrict and p not in pids) or (r[2] - r[0]) < 2:
                continue
            try:
                cands.append(uia.ElementFromHandle(h))
            except Exception:
                pass
        out: list[Any] = []
        seen: set[Any] = set()
        for w in cands:
            try:
                k = _rid(w)
                if k in seen:
                    continue
                seen.add(k)
                if restrict and int(w.CurrentProcessId) not in pids:
                    continue
                if (w.CurrentClassName or "") in _SKIP_WINDOW_CLASSES:
                    continue
                out.append(w)
            except Exception:
                continue
        return out

    # ------------------------------------------------------------ ORIG_MAP parsing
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

    # ------------------------------------------------------------ Element resolution
    def _build_uia_cond(self, terms: tuple[tuple[str, str, str], ...]) -> Any:
        uia = _uia()
        conds: list[Any] = []
        for key, op, val in terms:
            if op != "=":
                continue
            if key == "AutomationId":
                conds.append(uia.CreatePropertyCondition(P_AID, val))
            elif key == "Name":
                conds.append(uia.CreatePropertyCondition(P_NAME, val))
            elif key == "ClassName":
                conds.append(uia.CreatePropertyCondition(P_CLASS, val))
            elif key == "ControlType":
                alts = [v.strip() for v in val.split("|") if v.strip()]
                tc = None
                for a in alts:
                    tid = uia_type_id(a)
                    if tid is None:
                        raise IdlocError(CONFIG_ERROR, f"Unknown UIA ControlType: {a!r}")
                    one = uia.CreatePropertyCondition(P_CTYPE, tid)
                    tc = one if tc is None else uia.CreateOrCondition(tc, one)
                if tc is not None:
                    conds.append(tc)
        if not conds:
            return uia.CreateTrueCondition()
        c = conds[0]
        for x in conds[1:]:
            c = uia.CreateAndCondition(c, x)
        return c

    def _match_uia_terms(self, el: Any, terms: tuple[tuple[str, str, str], ...], *, strip_amp: bool = False) -> bool:
        for key, op, val in terms:
            if key == "Process":
                continue
            try:
                if key == "ControlType":
                    got = UIA_TYPES.get(int(el.CurrentControlType), "")
                    if op == "=" and "|" in val:
                        if got.lower() not in {v.strip().lower() for v in val.split("|")}:
                            return False
                        continue
                elif key == "AutomationId":
                    got = str(el.CurrentAutomationId or "")
                elif key == "Name":
                    got = strip_mnemonic(el.CurrentName or "") if strip_amp else str(el.CurrentName or "")
                elif key == "ClassName":
                    got = str(el.CurrentClassName or "")
                else:
                    return False
            except Exception:
                return False
            if not DSL.match_op(op, val, got):
                return False
        return True

    def resolve_elements(self, target_id: str, *, within: Element | None = None) -> list[Any]:
        uia = _uia()
        if self.target == "replica":
            roots = [(within._native_ref["el"], TS_DESC)] if within is not None else [(w, TS_SUBTREE) for w in self._roots()]
            out: list[Any] = []
            seen: set[Any] = set()
            for root, scope in roots:
                try:
                    arr = root.FindAll(scope, uia.CreateTrueCondition())
                except Exception:
                    continue
                for i in range(arr.Length if arr else 0):
                    el = arr.GetElement(i)
                    try:
                        if not match_automation_id_token(el.CurrentAutomationId, target_id):
                            continue
                        k = _rid(el)
                        if k in seen:
                            continue
                        seen.add(k)
                        ref = {"el": el, "logical_id": target_id}
                        if self.geometry_native(ref).visible_fraction > 0.0:
                            out.append(ref)
                    except Exception:
                        continue
            return out

        loc = self._parsed_locator(target_id)
        extra_proc: str | None = None
        if loc.segments and loc.segments[0].kind == "uia":
            for k, _op, v in loc.segments[0].uia_terms:
                if k == "Process":
                    extra_proc = v
        cur: list[tuple[Any, int]] = (
            [(within._native_ref["el"], TS_DESC)]
            if within is not None
            else [(w, TS_SUBTREE) for w in self._roots(extra_proc)]
        )
        hits: list[Any] = []
        for seg in loc.segments:
            if seg.kind != "uia":
                raise IdlocError(CONFIG_ERROR, f"UIA backend requires `uia:` locator segments, got {seg.kind!r}")
            cond = self._build_uia_cond(seg.uia_terms)
            seg_hits: list[Any] = []
            seen = set()
            for root, scope in cur:
                try:
                    arr = root.FindAll(scope, cond)
                except Exception:
                    continue
                for i in range(arr.Length if arr else 0):
                    el = arr.GetElement(i)
                    k = _rid(el)
                    if k in seen:
                        continue
                    seen.add(k)
                    if self._match_uia_terms(el, seg.uia_terms, strip_amp=False):
                        seg_hits.append(el)
            if not seg_hits and any(k == "Name" for k, _, _ in seg.uia_terms):
                cond2 = self._build_uia_cond(tuple(t for t in seg.uia_terms if t[0] != "Name"))
                seen = set()
                for root, scope in cur:
                    try:
                        arr = root.FindAll(scope, cond2)
                    except Exception:
                        continue
                    for i in range(arr.Length if arr else 0):
                        el = arr.GetElement(i)
                        k = _rid(el)
                        if k in seen:
                            continue
                        seen.add(k)
                        if self._match_uia_terms(el, seg.uia_terms, strip_amp=True):
                            seg_hits.append(el)
            if seg.text_filters:
                seg_hits = [
                    e for e in seg_hits
                    if all(DSL.match_op(op, val, self._read_el_text(e)) for op, val in seg.text_filters)
                ]
            if seg.nth is not None:
                seg_hits = [seg_hits[seg.nth]] if 0 <= seg.nth < len(seg_hits) else []
            hits = seg_hits
            cur = [(e, TS_DESC) for e in hits]

        visible_refs: list[Any] = []
        for el in hits:
            ref = {"el": el, "logical_id": target_id}
            if self.geometry_native(ref).visible_fraction > 0.0:
                visible_refs.append(ref)
        return visible_refs

    # ------------------------------------------------------------ Geometry & hit-testing
    def _is_descendant_or_self(self, candidate: Any, target: Any) -> bool:
        t_rid = _rid(target)
        if _rid(candidate) == t_rid:
            return True
        walker = _UIA_STATE["rwalker"]
        cur = candidate
        for _ in range(16):
            try:
                cur = walker.GetParentElement(cur)
            except Exception:
                return False
            if not cur:
                return False
            if _rid(cur) == t_rid:
                return True
        return False

    def geometry_native(self, native_ref: Any) -> ElementGeometry:
        uia = _uia()
        el = native_ref["el"]
        try:
            offscreen = bool(el.CurrentIsOffscreen)
            raw = _rect(el)
        except Exception:
            z = GeometryBox(0.0, 0.0, 0.0, 0.0)
            return ElementGeometry(raw_box=z, visible_box=z, clipped=True, occluded=True, visible_fraction=0.0)

        rw, rh = max(0.0, raw[2] - raw[0]), max(0.0, raw[3] - raw[1])
        raw_box = GeometryBox(raw[0], raw[1], rw, rh)
        if offscreen or rw < 2.0 or rh < 2.0:
            z = GeometryBox(raw[0], raw[1], 0.0, 0.0)
            return ElementGeometry(raw_box=raw_box, visible_box=z, clipped=True, occluded=False, visible_fraction=0.0)

        vb = intersect_rect(raw, win_input.screen_rect())
        # Clip against ancestor scroll containers
        walker = _UIA_STATE["cwalker"]
        cur = el
        for _ in range(12):
            if vb is None:
                break
            try:
                cur = walker.GetParentElement(cur)
            except Exception:
                break
            if not cur:
                break
            if _prop(cur, P_HAS_SCROLL, False):
                try:
                    vb = intersect_rect(vb, _rect(cur))
                except Exception:
                    pass

        if vb is None or (vb[2] - vb[0]) < 2.0 or (vb[3] - vb[1]) < 2.0:
            z = GeometryBox(raw[0], raw[1], 0.0, 0.0)
            return ElementGeometry(raw_box=raw_box, visible_box=z, clipped=True, occluded=False, visible_fraction=0.0)

        vw, vh = vb[2] - vb[0], vb[3] - vb[1]
        clipped = (vw < rw - 1.0) or (vh < rh - 1.0)

        # Multi-point ElementFromPoint hit-testing
        from ctypes import wintypes

        hit_ok = False
        for rx, ry in _HIT_SPOTS:
            px, py = int(vb[0] + vw * rx), int(vb[1] + vh * ry)
            try:
                hit = uia.ElementFromPoint(wintypes.POINT(px, py))
                if hit and self._is_descendant_or_self(hit, el):
                    hit_ok = True
                    break
            except Exception:
                continue

        if not hit_ok:
            return ElementGeometry(
                raw_box=raw_box,
                visible_box=GeometryBox(vb[0], vb[1], vw, vh),
                clipped=clipped,
                occluded=True,
                visible_fraction=0.0,
            )

        frac = min(1.0, max(0.0, (vw * vh) / max(1.0, rw * rh)))
        return ElementGeometry(
            raw_box=raw_box,
            visible_box=GeometryBox(vb[0], vb[1], vw, vh),
            clipped=clipped,
            occluded=False,
            visible_fraction=frac,
        )

    # ------------------------------------------------------------ Declarative read-only uia_query
    def _extract_props(self, el: Any, props: tuple[str, ...]) -> dict[str, Any]:
        want = props or ("Name", "ControlType", "AutomationId", "IsEnabled")
        out: dict[str, Any] = {}
        for p in want:
            if p not in UIA_READONLY_PROPS:
                raise IdlocError(INPUT_ERROR, f"Non-whitelisted UIA prop: {p!r}")
            try:
                if p == "Name":
                    out[p] = strip_mnemonic(el.CurrentName or "")
                elif p == "ControlType":
                    out[p] = UIA_TYPES.get(int(el.CurrentControlType), str(el.CurrentControlType))
                elif p == "AutomationId":
                    out[p] = str(el.CurrentAutomationId or "")
                elif p == "Value":
                    out[p] = str(_prop(el, P_VALUE, "") or "")
                elif p == "IsEnabled":
                    out[p] = bool(_prop(el, P_ENABLED, True))
                elif p == "IsOffscreen":
                    out[p] = bool(_prop(el, P_OFFSCREEN, False))
                elif p == "ToggleState":
                    out[p] = _prop(el, P_TOGGLE, None)
                elif p == "SelectionState":
                    out[p] = _prop(el, P_SELECTED, None)
                elif p == "ExpandCollapseState":
                    out[p] = _prop(el, P_EXPAND_STATE, None)
                elif p == "RangeValue":
                    out[p] = _prop(el, P_RANGE_VAL, None)
                elif p == "BoundingRectangle":
                    r = _rect(el)
                    out[p] = {"x": r[0], "y": r[1], "width": r[2] - r[0], "height": r[3] - r[1]}
                elif p == "HasKeyboardFocus":
                    out[p] = bool(_prop(el, P_FOCUS, False))
                elif p == "HelpText":
                    out[p] = str(_prop(el, P_HELP, "") or "")
                elif p == "LocalizedControlType":
                    out[p] = str(_prop(el, P_LOCALIZED_TYPE, "") or "")
            except Exception:
                out[p] = None
        return out

    def uia_query_native(
        self,
        native_ref: Any,
        *,
        scope: str,
        control_types: tuple[str, ...] | None,
        props: tuple[str, ...],
        visible_only: bool,
    ) -> list[dict[str, Any]]:
        uia = _uia()
        el = native_ref["el"]
        scope_flag = {"self": TS_ELEMENT, "children": TS_CHILDREN, "subtree": TS_SUBTREE}[scope]
        if control_types:
            cond = None
            for ct in control_types:
                tid = uia_type_id(ct)
                if tid is None:
                    raise IdlocError(INPUT_ERROR, f"Unknown UIA ControlType: {ct!r}")
                c = uia.CreatePropertyCondition(P_CTYPE, tid)
                cond = c if cond is None else uia.CreateOrCondition(cond, c)
        else:
            cond = uia.CreateTrueCondition()
        arr = el.FindAll(scope_flag, cond)
        out: list[dict[str, Any]] = []
        for i in range(arr.Length if arr else 0):
            node = arr.GetElement(i)
            if visible_only:
                try:
                    if bool(node.CurrentIsOffscreen):
                        continue
                    r = _rect(node)
                    if (r[2] - r[0]) < 2.0 or (r[3] - r[1]) < 2.0:
                        continue
                except Exception:
                    continue
            out.append(self._extract_props(node, props))
        return out

    # ------------------------------------------------------------ Physical input via Win32 SendInput
    def _ensure_fg(self, el: Any) -> None:
        try:
            hwnd = int(el.CurrentNativeWindowHandle or 0)
            if hwnd:
                win_input.fg(win_input.root_of(hwnd) or hwnd)
        except Exception:
            pass

    def _point_in_element(self, target: Element, rx: float = 0.5, ry: float = 0.5) -> tuple[float, float]:
        self._ensure_fg(target._native_ref["el"])
        geom = self.geometry_native(target._native_ref)
        vb = geom.visible_box
        if geom.visible_fraction <= 0.0 or vb.width <= 0 or vb.height <= 0:
            raise IdlocError(NOT_FOUND, f"UIA element {target.logical_id} is not visible", target_id=target.logical_id)
        return vb.x + vb.width * rx, vb.y + vb.height * ry

    def dispatch_input(self, gesture_class: str, target: Element | None, payload: dict[str, Any]) -> None:
        ip = win_input.inp()
        mods = tuple(str(m) for m in (payload.get("mods") or ()))
        if gesture_class in ("click", "focus", "click_at"):
            assert target is not None
            x, y = self._point_in_element(target, float(payload.get("rx", 0.5)), float(payload.get("ry", 0.5)))
            ip.click(x, y, mods=mods)
        elif gesture_class == "double_click":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            ip.multi_click(x, y, n=2, mods=mods)
        elif gesture_class == "right_click":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            ip.right_click(x, y, mods=mods)
        elif gesture_class in ("hover", "move_away"):
            assert target is not None
            x, y = self._point_in_element(target, float(payload.get("rx", 0.5)), float(payload.get("ry", 0.5)))
            ip.glide(x, y)
        elif gesture_class == "wheel":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            dy = float(payload.get("delta_y", 120.0))
            dx = float(payload.get("delta_x", 0.0))
            if dy:
                ip.wheel(x, y, -dy, mods=mods)  # Win32 WHEEL_DELTA positive = scroll up
            if dx:
                ip.hwheel(x, y, dx, mods=mods)
        elif gesture_class == "drag":
            assert target is not None
            dst: Element = payload["target"]
            x0, y0 = self._point_in_element(target, float(payload.get("src_rx", 0.5)), float(payload.get("src_ry", 0.5)))
            x1, y1 = self._point_in_element(dst, float(payload.get("dst_rx", 0.5)), float(payload.get("dst_ry", 0.5)))
            ip.drag(x0, y0, x1, y1, mods=mods)
        elif gesture_class == "type_text":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            ip.click(x, y)
            ip.type_text(str(payload.get("text", "")))
        elif gesture_class == "type_keys_text":
            assert target is not None
            x, y = self._point_in_element(target, 0.5, 0.5)
            ip.click(x, y)
            ip.type_keys(str(payload.get("text", "")))
        elif gesture_class == "press_keys":
            if target is not None:
                x, y = self._point_in_element(target, 0.5, 0.5)
                ip.click(x, y)
            ip.press_keys(str(payload["keys"]))
        elif gesture_class.startswith("canvas_op:"):
            assert target is not None
            if all(k in payload for k in ("x0", "y0", "x1", "y1")):
                x0, y0 = self._point_in_element(target, float(payload["x0"]), float(payload["y0"]))
                x1, y1 = self._point_in_element(target, float(payload["x1"]), float(payload["y1"]))
                ip.drag(x0, y0, x1, y1)
            else:
                rx = float(payload.get("rx", payload.get("x", 0.5)))
                ry = float(payload.get("ry", payload.get("y", 0.5)))
                x, y = self._point_in_element(target, rx, ry)
                ip.click(x, y)
        else:
            raise IdlocError(INPUT_ERROR, f"Unsupported UIA gesture_class: {gesture_class!r}")

    # ------------------------------------------------------------ Native reads & AX probing
    def _read_el_text(self, el: Any) -> str:
        if _prop(el, P_HAS_TEXT, False):
            try:
                U = _UIA_STATE["U"]
                pat = el.GetCurrentPattern(PAT_TEXT).QueryInterface(U.IUIAutomationTextPattern)
                return str(pat.DocumentRange.GetText(-1) or "")
            except Exception:
                pass
        if _prop(el, P_HAS_VALUE, False):
            val = _prop(el, P_VALUE, "")
            if val:
                return str(val)
        return strip_mnemonic(el.CurrentName or "")

    def read_native(self, kind: str, target: Element | None, payload: dict[str, Any]) -> Any:
        if kind == "settle":
            time.sleep(max(0.0, float(payload.get("ms", 0)) / 1000.0))
            return None
        assert target is not None
        el = target._native_ref["el"]

        if kind == "read_text":
            return normalize_system_url_text(target.logical_id, self._read_el_text(el))
        if kind == "read_value":
            val = _prop(el, P_VALUE, None)
            return str(val) if val is not None else self._read_el_text(el)
        if kind == "read_range":
            return {
                "value": float(_prop(el, P_RANGE_VAL, 0.0) or 0.0),
                "min": float(_prop(el, P_RANGE_MIN, 0.0) or 0.0),
                "max": float(_prop(el, P_RANGE_MAX, 100.0) or 100.0),
            }
        if kind in ("is_checked", "is_selected", "is_expanded", "is_enabled"):
            sk = kind[3:]
            if self.target == "orig":
                rules = self._parsed_state_rules(target.logical_id)
                if sk in rules.binary:
                    v = _eval_uia_state_expr(el, rules.binary[sk])
                    if v is not None:
                        return v
            if kind == "is_checked":
                ts = _prop(el, P_TOGGLE, None)
                if ts is not None:
                    return int(ts) == 1
                ls = _prop(el, P_LEGACY_STATE, None)
                return bool(int(ls) & 0x10) if ls is not None else None
            if kind == "is_selected":
                sel = _prop(el, P_SELECTED, None)
                return None if sel is None else bool(sel)
            if kind == "is_expanded":
                ex = _prop(el, P_EXPAND_STATE, None)
                if ex is None:
                    return None
                return int(ex) in (1, 2)
            if kind == "is_enabled":
                en = _prop(el, P_ENABLED, None)
                return None if en is None else bool(en)
        if kind == "read_enum":
            if self.target == "orig":
                rules = self._parsed_state_rules(target.logical_id)
                for br in rules.enum_branches:
                    if _eval_uia_state_expr(el, br.expr) is True:
                        return br.label
            val = _prop(el, P_VALUE, None)
            return str(val) if val else (strip_mnemonic(el.CurrentName or "") or None)
        if kind == "has_focus":
            return bool(_prop(el, P_FOCUS, False))
        if kind == "name_of":
            return strip_mnemonic(el.CurrentName or "")
        if kind in ("read_visible_document",):
            return self._read_el_text(el)
        if kind in ("read_text_blocks", "read_leaves"):
            rows = self.uia_query_native(target._native_ref, scope="subtree", control_types=("Text", "Edit", "Document"), props=("Name", "Value"), visible_only=True)
            return [r["Value"] or r["Name"] for r in rows if (r.get("Value") or r.get("Name"))]
        if kind == "read_form_controls":
            return self.uia_query_native(
                target._native_ref,
                scope="subtree",
                control_types=("Edit", "CheckBox", "RadioButton", "ComboBox", "Slider", "Spinner"),
                props=("Name", "ControlType", "Value", "ToggleState", "IsEnabled"),
                visible_only=True,
            )
        if kind == "tree_state":
            rows = self.uia_query_native(
                target._native_ref,
                scope="subtree",
                control_types=("TreeItem",),
                props=("Name", "ExpandCollapseState", "SelectionState"),
                visible_only=True,
            )
            return [
                {
                    "name": r.get("Name", ""),
                    "expanded": None if r.get("ExpandCollapseState") is None else int(r["ExpandCollapseState"]) in (1, 2),
                    "selected": bool(r.get("SelectionState")) if r.get("SelectionState") is not None else None,
                    "level": 1,
                }
                for r in rows
            ]
        if kind == "read_combobox_selection":
            val = _prop(el, P_VALUE, None)
            return str(val) if val is not None else strip_mnemonic(el.CurrentName or "")
        if kind == "scroll_state":
            try:
                U = _UIA_STATE["U"]
                pat = el.GetCurrentPattern(PAT_SCROLL).QueryInterface(U.IUIAutomationScrollPattern)
                return {
                    "x_ratio": max(0.0, min(1.0, float(pat.CurrentHorizontalScrollPercent) / 100.0)),
                    "y_ratio": max(0.0, min(1.0, float(pat.CurrentVerticalScrollPercent) / 100.0)),
                }
            except Exception:
                return {"x_ratio": 0.0, "y_ratio": 0.0}
        if kind == "caret_state":
            try:
                U = _UIA_STATE["U"]
                pat = el.GetCurrentPattern(PAT_TEXT).QueryInterface(U.IUIAutomationTextPattern)
                sel = pat.GetSelection()
                if sel and sel.Length > 0:
                    rng = sel.GetElement(0)
                    txt = str(rng.GetText(-1) or "")
                    return {"start": 0, "end": len(txt), "collapsed": len(txt) == 0, "selected_text": txt}
            except Exception:
                pass
            return {"start": 0, "end": 0, "collapsed": True, "selected_text": ""}
        if kind == "char_before_caret":
            return ""
        if kind == "read_selection":
            try:
                U = _UIA_STATE["U"]
                pat = el.GetCurrentPattern(PAT_TEXT).QueryInterface(U.IUIAutomationTextPattern)
                sel = pat.GetSelection()
                if sel and sel.Length > 0:
                    return str(sel.GetElement(0).GetText(-1) or "")
            except Exception:
                pass
            return ""
        if kind == "read_leaf_boxes":
            rr = _rect(el)
            rw, rh = max(1.0, rr[2] - rr[0]), max(1.0, rr[3] - rr[1])
            rows = self.uia_query_native(
                target._native_ref,
                scope="subtree",
                control_types=("Text", "Edit", "Button", "ListItem", "TreeItem"),
                props=("Name", "Value", "BoundingRectangle"),
                visible_only=True,
            )
            out: list[dict[str, Any]] = []
            for r in rows:
                txt = str(r.get("Value") or r.get("Name") or "").strip()
                b = r.get("BoundingRectangle") or {}
                if not txt or not b:
                    continue
                out.append({
                    "text": txt,
                    "rx": max(0.0, min(1.0, (float(b["x"]) - rr[0]) / rw)),
                    "ry": max(0.0, min(1.0, (float(b["y"]) - rr[1]) / rh)),
                    "rw": max(0.0, min(1.0, float(b["width"]) / rw)),
                    "rh": max(0.0, min(1.0, float(b["height"]) / rh)),
                })
            return out
        if kind == "read_dialogs":
            rows = self.uia_query_native(
                target._native_ref,
                scope="subtree",
                control_types=("Window",),
                props=("Name", "ControlType"),
                visible_only=True,
            )
            return [{"role": "dialog", "name": r.get("Name", ""), "text": r.get("Name", "")} for r in rows]
        if kind == "read_popups":
            rows = self.uia_query_native(
                target._native_ref,
                scope="subtree",
                control_types=("Menu", "List", "ToolTip"),
                props=("Name", "ControlType"),
                visible_only=True,
            )
            return [
                {"role": map_uia_role(str(r.get("ControlType") or "")), "name": r.get("Name", ""), "text": r.get("Name", "")}
                for r in rows
            ]
        if kind == "find_named_member":
            want = DSL.norm_ws(payload["name"])
            uia = _uia()
            arr = el.FindAll(TS_DESC, uia.CreateTrueCondition())
            hits = []
            for i in range(arr.Length if arr else 0):
                n = arr.GetElement(i)
                try:
                    if bool(n.CurrentIsOffscreen):
                        continue
                    if DSL.norm_ws(strip_mnemonic(n.CurrentName or "")) == want:
                        hits.append(n)
                except Exception:
                    continue
            return {"el": hits[0], "logical_id": target.logical_id} if len(hits) == 1 else None
        if kind in ("related_row", "related_host", "containing_cell"):
            want_types = {
                "related_row": {50029, 50007, 50024},
                "related_host": {50032, 50033, 50026, 50008, 50023, 50028, 50036},
                "containing_cell": {50029, 50035},
            }[kind]
            walker = _UIA_STATE["cwalker"]
            cur = el
            for _ in range(12):
                try:
                    cur = walker.GetParentElement(cur)
                except Exception:
                    return None
                if not cur:
                    return None
                if int(cur.CurrentControlType) in want_types:
                    return {"el": cur, "logical_id": payload.get("row_id") or payload.get("host_id") or payload.get("cell_id", "")}
            return None
        if kind == "wait_ui_quiet":
            quiet_s = max(0.05, float(payload.get("quiet_ms", 150)) / 1000.0)
            timeout_s = max(0.2, float(payload.get("timeout_ms", 5000)) / 1000.0)
            deadline = time.monotonic() + timeout_s
            def _sig() -> Any:
                rows = self.uia_query_native(target._native_ref, scope="subtree", control_types=None, props=("Name", "Value"), visible_only=True)
                return (len(rows), tuple((r.get("Name"), r.get("Value")) for r in rows[:64]))
            last = _sig()
            stable_since = time.monotonic()
            while time.monotonic() < deadline:
                time.sleep(min(0.06, quiet_s / 3.0))
                cur = _sig()
                if cur == last:
                    if time.monotonic() - stable_since >= quiet_s:
                        return True
                else:
                    last = cur
                    stable_since = time.monotonic()
            raise IdlocError(TIMEOUT, f"UIA wait_ui_quiet timed out after {payload.get('timeout_ms')}ms")
        if kind == "canvas_text_boxes":
            return self.read_native("read_leaf_boxes", target, payload)
        if kind == "free_spot":
            boxes = self.read_native("read_leaf_boxes", target, payload)
            for ry in (0.15, 0.35, 0.55, 0.75, 0.85):
                for rx in (0.15, 0.35, 0.55, 0.75, 0.85):
                    hit = any(
                        b["rx"] <= rx <= b["rx"] + b["rw"] and b["ry"] <= ry <= b["ry"] + b["rh"]
                        for b in boxes
                    )
                    if not hit:
                        return [rx, ry]
            return [0.5, 0.5]
        if kind == "read_color":
            val = _prop(el, P_VALUE, None)
            return str(val or strip_mnemonic(el.CurrentName or "")).strip()
        if kind == "text_style":
            return {"bold": None, "italic": None, "underline": None, "font_size": None}
        raise IdlocError(CONFIG_ERROR, f"Unsupported UIA read kind: {kind!r}")

    def probe_element_ax(self, native_ref: Any) -> dict[str, Any]:
        """Probe UIA ControlType, Name, and signature (`role_source="idloc_ax"`)."""
        el = native_ref["el"]
        ctype_name = UIA_TYPES.get(int(el.CurrentControlType), "Custom")
        role = map_uia_role(ctype_name)
        name = strip_mnemonic(el.CurrentName or "")
        cls = str(el.CurrentClassName or "")
        return {
            "role": role,
            "role_source": "idloc_ax",
            "visible_text": name,
            "node_sig": f"uia:{ctype_name}:{cls}",
        }

    def system_call(self, op: str, sys_id: str, payload: dict[str, Any]) -> Any:
        if op == "read_clipboard":
            return os_channels.read_clipboard()
        if op == "clear_clipboard":
            os_channels.clear_clipboard()
            return None
        if op == "read_download":
            dl = Path(self.download_dir) if self.download_dir else None
            return os_channels.read_download(dl, timeout_ms=int(payload.get("timeout_ms", 5000)))
        if op == "restart_app":
            os_channels.restart_app(self.restart_cmd)
            return None
        pids = self._target_pids()
        wins = [w for w in win_input.top_windows() if not pids or w[3] in pids]
        if op == "window_state":
            if not wins:
                return {"open": False, "title": "", "width": 0, "height": 0}
            h, title, r, p, cls = wins[0]
            return {"open": True, "hwnd": h, "title": title, "pid": p, "class": cls, "width": r[2] - r[0], "height": r[3] - r[1]}
        if op == "window_close":
            if wins:
                win_input.close_window(wins[0][0])
            return None
        if op == "aux_windows":
            return [
                {"key": f"hwnd:{h}", "title": title, "class": cls, "width": r[2] - r[0], "height": r[3] - r[1]}
                for h, title, r, _p, cls in wins[1:]
            ]
        if op == "top_window_keys":
            return [f"hwnd:{h}" for h, *_ in wins]
        if op == "window_key_of":
            return f"hwnd:{wins[0][0]}" if wins else ""
        raise IdlocError(CONFIG_ERROR, f"Unsupported UIA system_call: {op!r}")
