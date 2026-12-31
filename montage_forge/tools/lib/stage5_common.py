#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage5_common.py — Shared stdlib-only primitives, schemas, TSV atomic I/O,
slice-SHA256 calculators, and anomaly statistics for Stage 5 (50_drive_and_view).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------------------
# Closed vocabularies (STAGE5_SCHEMAS.md & REPLICA_VIEW.md & IDLOC_STANDARD.md)
# ---------------------------------------------------------------------------

ROLES: frozenset[str] = frozenset({
    # Standard ARIA interactive & container roles
    "button", "link", "textbox", "searchbox", "checkbox", "radio", "switch",
    "combobox", "listbox", "option", "menuitem", "menuitemcheckbox", "menuitemradio",
    "tab", "tablist", "tabpanel", "tree", "treeitem", "grid", "gridcell", "row",
    "columnheader", "rowheader", "table", "cell", "slider", "spinbutton", "progressbar",
    "dialog", "alertdialog", "alert", "status", "menu", "menubar", "toolbar",
    "navigation", "main", "region", "form", "group", "list", "listitem", "heading",
    "img", "tooltip", "separator", "scrollbar", "document", "application",
    # Desktop / canvas extension roles (4)
    "canvas", "window", "statusbar", "titlebar",
})

SYSTEM_TYPES: frozenset[str] = frozenset({
    "clipboard", "address_bar", "window", "download", "app_lifecycle", "native_dialog",
})

OS_EXEMPT_SYSTEM_TYPES: frozenset[str] = frozenset({
    "clipboard", "download", "app_lifecycle", "native_dialog",
})

GESTURE_CLASSES: frozenset[str] = frozenset({
    "click", "double_click", "right_click", "click_at", "type_text",
    "press_keys", "drag", "hover", "wheel",
})

ORIGIN_PRIORITY: tuple[str, ...] = ("system", "task", "demo_only", "tab_stop", "container")
ORIGINS: frozenset[str] = frozenset(ORIGIN_PRIORITY)

ROLE_SOURCES: frozenset[str] = frozenset({"idloc_ax", "visual_fallback"})
VIEW_CELL_STATUSES: frozenset[str] = frozenset({"candidate", "verified", "conflict", "unknown"})

DROP_CLASSES: frozenset[str] = frozenset({"A1", "A2", "B", "POLICY_EXCLUDE"})
DROP_SUBCLASSES: frozenset[str] = frozenset({"B_no_proj", "B_no_remap", "B_never_visible", "-"})
DROP_STATUSES: frozenset[str] = frozenset({"active", "fixed_by_gt_fix", "revoked"})

UNJUDGED_SOURCE_KINDS: frozenset[str] = frozenset({"tool_gap", "view_drop"})
UNJUDGED_IMPACT_KINDS: frozenset[str] = frozenset({"read_only", "action_impacted", "-"})
UNJUDGED_VERDICTS: frozenset[str] = frozenset({"orig_pass", "orig_fail", "orig_error"})
UNJUDGED_DISPOSITIONS: frozenset[str] = frozenset({"unjudged", "excluded_task"})

EXT_ALLOWED_KINDS: frozenset[str] = frozenset({
    "locate", "reveal", "gesture", "control", "read", "wait",
})
ALL_API_KINDS: frozenset[str] = EXT_ALLOWED_KINDS | frozenset({
    "web_geometry", "system", "util",
})

# ---------------------------------------------------------------------------
# Frozen TSV headers (STAGE5_SCHEMAS.md)
# ---------------------------------------------------------------------------

TSV_HEADERS: dict[str, tuple[str, ...]] = {
    "ID_TABLE.tsv": (
        "id", "page", "role", "repeat", "container_id", "origin", "system_type", "semantic_note",
    ),
    "ORIG_MAP.tsv": ("id", "locator", "state_rules", "notes"),
    "GESTURES.tsv": ("gesture_class", "key_or_params", "scope", "demo_ref", "notes"),
    "LOCKED.tsv": (
        "task", "ver", "script_sha", "deps_sha", "idloc_pin",
        "orig_map_sha", "id_table_sha", "gestures_sha", "runtime_profile_sha",
        "orig_path_sig", "run_id_1", "run_id_2", "locked_at",
    ),
    "STRICT_RULES.tsv": ("rule_id", "scope", "stage4_rule_ref", "notes"),
    "REPLICA_VIEW.tsv": ("id", "role", "visible_name", "description", "repeat", "container_id", "demo_ref"),
    "DROPPED.tsv": (
        "task", "exact_key", "drop_class", "drop_subclass",
        "status", "evidence_ref", "approved_by", "notes",
    ),
    "UNJUDGED.tsv": (
        "task", "exact_key", "source_kind", "impact_kind", "dropped_ids",
        "trigger_step", "trigger_op_seq", "page", "current_verdict",
        "disposition", "evidence_ref",
    ),
    "DEAD_PATHS.tsv": ("file", "line", "id", "api", "category", "proof_ref", "notes"),
    "GT_FIX.tsv": (
        "task", "exact_key", "old_gt_sha", "new_gt_json",
        "orig_run_ids", "root_cause_ref", "approved_by",
    ),
    "PROJECTION_RULES.tsv": ("task", "exact_key", "raw_visible_expr", "enum_map_json", "notes"),
    "READ_REMAP.tsv": (
        "task", "exact_key", "orig_step", "visible_step", "no_cross_guard", "evidence_ref",
    ),
    "DA_WAIVERS.tsv": ("file", "line", "rule_id", "code_sha", "reason", "approved_by"),
}

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

ID_TOKEN_RE = re.compile(r"^[A-Z0-9_-]+$")
VISIBLE_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]*-\d{4}$")
SYS_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]*-S\d{3}$")
DEMO_REF_RE = re.compile(r"^(?P<demo>[A-Za-z0-9_.-]+)@(?P<t1>\d+)(?:–(?P<t2>\d+))?s$")
EXACT_KEY_RE = re.compile(r"^(\*|[A-Za-z0-9_.-]+:[A-Za-z0-9_./\[\]-]+)$")
EVIDENCE_ITEM_RE = re.compile(
    r"^(runs/[A-Za-z0-9_.-]+#op\d+|view/inventory_probe\.json#[A-Z0-9_-]+|tasks/ledger\.json#[A-Za-z0-9_.-]+)$"
)

# ---------------------------------------------------------------------------
# Hashing & canonical JSON helpers
# ---------------------------------------------------------------------------

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | os.PathLike[str]) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")


def canonical_json_sha256(obj: Any) -> str:
    return sha256_bytes(canonical_json_bytes(obj))


def canonical_rows_sha256(rows: Sequence[dict[str, str]], columns: Sequence[str], sort_keys: Sequence[str]) -> str:
    ordered = sorted(
        ({c: str(r.get(c, "")) for c in columns} for r in rows),
        key=lambda r: tuple(r.get(k, "") for k in sort_keys),
    )
    return canonical_json_sha256(ordered)


# ---------------------------------------------------------------------------
# Atomic JSON & TSV I/O with schema verification
# ---------------------------------------------------------------------------

def atomic_write_text(path: str | os.PathLike[str], content: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: str | os.PathLike[str], data: Any, *, indent: int = 2) -> None:
    text = json.dumps(data, indent=indent, ensure_ascii=False) + "\n"
    atomic_write_text(path, text)


def load_json(path: str | os.PathLike[str]) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_tsv(
    path: str | os.PathLike[str],
    expected_header: Sequence[str] | None = None,
) -> tuple[list[str], list[dict[str, str]]]:
    p = Path(path)
    raw = p.read_text(encoding="utf-8")
    if raw.startswith("\ufeff"):
        raise ValueError(f"{p}: UTF-8 BOM is forbidden in Stage 5 TSV files")
    if "\r" in raw:
        raise ValueError(f"{p}: CR (\\r) line endings are forbidden; use LF (\\n)")
    lines = raw.splitlines()
    if not lines:
        raise ValueError(f"{p}: empty TSV file (missing header)")
    header = lines[0].split("\t")
    if expected_header is not None and tuple(header) != tuple(expected_header):
        raise ValueError(f"{p}: header mismatch: got {header}, expected {list(expected_header)}")
    rows: list[dict[str, str]] = []
    ncols = len(header)
    for idx, line in enumerate(lines[1:], start=2):
        if line == "":
            continue
        parts = line.split("\t")
        if len(parts) != ncols:
            raise ValueError(f"{p}:{idx}: expected {ncols} columns, got {len(parts)}")
        rows.append(dict(zip(header, parts)))
    return header, rows


def read_tsv_if_exists(
    path: str | os.PathLike[str],
    expected_header: Sequence[str] | None = None,
) -> list[dict[str, str]]:
    p = Path(path)
    if not p.exists():
        return []
    _, rows = read_tsv(p, expected_header=expected_header)
    return rows


def write_tsv_atomic(
    path: str | os.PathLike[str],
    header: Sequence[str],
    rows: Sequence[dict[str, str]],
    *,
    max_shrink_ratio: float | None = None,
    allow_shrink: bool = False,
) -> None:
    p = Path(path)
    if max_shrink_ratio is not None and not allow_shrink and p.exists():
        _, old_rows = read_tsv(p, expected_header=header)
        if len(old_rows) > 0 and len(rows) == 0:
            raise RuntimeError(
                f"Shrink circuit-breaker tripped for {p}: old={len(old_rows)}, new=0 "
                f"(cannot wipe non-empty table); pass --allow-shrink to override"
            )
        if len(old_rows) >= 4:
            drop_ratio = (len(old_rows) - len(rows)) / float(len(old_rows))
            if drop_ratio > max_shrink_ratio:
                raise RuntimeError(
                    f"Shrink circuit-breaker tripped for {p}: old={len(old_rows)}, new={len(rows)} "
                    f"(drop={drop_ratio:.1%} > {max_shrink_ratio:.1%}); pass --allow-shrink to override"
                )
    out_lines = ["\t".join(header)]
    for i, row in enumerate(rows, start=2):
        cells: list[str] = []
        for col in header:
            val = "" if row.get(col) is None else str(row.get(col, ""))
            if "\t" in val or "\n" in val or "\r" in val:
                raise ValueError(f"{p}:{i}: cell '{col}' contains unescaped tab/newline")
            cells.append(val)
        out_lines.append("\t".join(cells))
    atomic_write_text(p, "\n".join(out_lines) + "\n")
    # Mandatory round-trip readback verification
    read_tsv(p, expected_header=header)


# ---------------------------------------------------------------------------
# Role & gesture validation helpers
# ---------------------------------------------------------------------------

def is_valid_role_cell(role_val: str, *, allow_system: bool = False) -> bool:
    role_val = role_val.strip()
    if not role_val:
        return False
    if allow_system and role_val == "system":
        return True
    parts = [p.strip() for p in role_val.split("/")]
    if len(parts) != len(set(parts)):
        return False
    return all(p in ROLES for p in parts)


def is_valid_gesture_class(gc: str) -> bool:
    if gc in GESTURE_CLASSES:
        return True
    if gc.startswith("canvas_op:") and len(gc) > len("canvas_op:"):
        op_name = gc[len("canvas_op:"):]
        return bool(re.fullmatch(r"[a-zA-Z0-9_.-]+", op_name))
    return False


def parse_demo_ref(val: str) -> tuple[str, int, int] | None:
    m = DEMO_REF_RE.fullmatch(val.strip())
    if not m:
        return None
    t1 = int(m.group("t1"))
    t2 = int(m.group("t2")) if m.group("t2") is not None else t1
    if t2 < t1:
        return None
    return m.group("demo"), t1, t2


def is_valid_evidence_ref(val: str) -> bool:
    val = val.strip()
    if not val or val == "-":
        return False
    items = [x.strip() for x in val.split(",") if x.strip()]
    return bool(items) and all(EVIDENCE_ITEM_RE.fullmatch(it) for it in items)


# ---------------------------------------------------------------------------
# Per-task slice SHA256 helpers (LOCKED.tsv & spot_check & Gate 4/5)
# ---------------------------------------------------------------------------

def ancestor_closure(id_rows: Sequence[dict[str, str]], seed_ids: Iterable[str]) -> set[str]:
    by_id = {r["id"]: r for r in id_rows}
    out: set[str] = set()
    stack = list(seed_ids)
    while stack:
        cid = stack.pop()
        if not cid or cid in out:
            continue
        out.add(cid)
        row = by_id.get(cid)
        if row:
            parent = row.get("container_id", "").strip()
            if parent and parent not in out:
                stack.append(parent)
    return out


def id_table_slice_sha(id_rows: Sequence[dict[str, str]], consumed_ids: Iterable[str]) -> str:
    closure = ancestor_closure(id_rows, consumed_ids)
    sliced = [r for r in id_rows if r["id"] in closure]
    return canonical_rows_sha256(sliced, TSV_HEADERS["ID_TABLE.tsv"], sort_keys=("id",))


def orig_map_slice_sha(orig_rows: Sequence[dict[str, str]], consumed_ids: Iterable[str]) -> str:
    wanted = set(consumed_ids)
    sliced = [r for r in orig_rows if r["id"] in wanted]
    return canonical_rows_sha256(sliced, TSV_HEADERS["ORIG_MAP.tsv"], sort_keys=("id",))


def gestures_slice_sha(gesture_rows: Sequence[dict[str, str]], consumed_gestures: Iterable[str]) -> str:
    wanted = set(consumed_gestures)
    sliced = [r for r in gesture_rows if r["gesture_class"] in wanted]
    return canonical_rows_sha256(
        sliced,
        TSV_HEADERS["GESTURES.tsv"],
        sort_keys=("gesture_class", "key_or_params", "scope"),
    )


def runtime_profile_slice_sha(profile: dict[str, Any], task_id: str) -> str:
    base = {k: v for k, v in profile.items() if k != "task_overrides"}
    override = (profile.get("task_overrides") or {}).get(task_id, {})
    return canonical_json_sha256({"base": base, "task_override": override})


def idloc_core_files(idloc_dir: Path) -> list[str]:
    """Return sorted relative POSIX paths of all CORE files covered by CORE.sha256."""
    rels: list[str] = []
    for rel in ("VERSION", "__init__.py", "_api_meta.py", "errors.py"):
        if (idloc_dir / rel).is_file():
            rels.append(rel)
    for sub in ("kernel", "std"):
        sub_dir = idloc_dir / sub
        if sub_dir.is_dir():
            for p in sorted(sub_dir.rglob("*.py")):
                if "__pycache__" in p.parts:
                    continue
                rels.append(p.relative_to(idloc_dir).as_posix())
    return sorted(set(rels))


def compute_core_manifest(idloc_dir: Path) -> dict[str, str]:
    return {rel: sha256_file(idloc_dir / rel) for rel in idloc_core_files(idloc_dir)}


def verify_core_sha256(idloc_dir: Path) -> tuple[bool, list[str]]:
    manifest_path = idloc_dir / "CORE.sha256"
    if not manifest_path.is_file():
        return False, [f"Missing {manifest_path}"]
    recorded: dict[str, str] = {}
    errors: list[str] = []
    for lineno, line in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 2:
            errors.append(f"CORE.sha256:{lineno}: malformed line")
            continue
        digest, rel = parts
        recorded[rel] = digest
    actual = compute_core_manifest(idloc_dir)
    if set(recorded.keys()) != set(actual.keys()):
        missing = sorted(set(recorded) - set(actual))
        extra = sorted(set(actual) - set(recorded))
        if missing:
            errors.append(f"CORE.sha256 missing files on disk: {missing}")
        if extra:
            errors.append(f"CORE.sha256 untracked core files on disk: {extra}")
    for rel in sorted(set(recorded) & set(actual)):
        if recorded[rel] != actual[rel]:
            errors.append(f"CORE.sha256 mismatch for {rel}: expected {recorded[rel][:12]}, got {actual[rel][:12]}")
    return (len(errors) == 0), errors


def idloc_pin_for_task(idloc_dir: Path, called_ext_names: Iterable[str]) -> str:
    ver_file = idloc_dir / "VERSION"
    semver = ver_file.read_text(encoding="utf-8").strip() if ver_file.is_file() else "0.0.0"
    entries: dict[str, str] = compute_core_manifest(idloc_dir)
    for fn in sorted(set(called_ext_names)):
        ext_path = idloc_dir / "ext" / f"{fn}.py"
        if ext_path.is_file():
            entries[f"ext/{fn}.py"] = sha256_file(ext_path)
    digest = canonical_json_sha256(entries)
    return f"{semver}@{digest[:12]}"


def tool_gap_slice_sha(unjudged_rows: Sequence[dict[str, str]]) -> str:
    tg = [r for r in unjudged_rows if r.get("source_kind") == "tool_gap"]
    return canonical_rows_sha256(tg, TSV_HEADERS["UNJUDGED.tsv"], sort_keys=("task", "exact_key"))


def single_orig_map_row_sha(row: dict[str, str]) -> str:
    payload = {
        "id": row.get("id", ""),
        "locator": row.get("locator", ""),
        "state_rules": row.get("state_rules", ""),
    }
    return canonical_json_sha256(payload)


# ---------------------------------------------------------------------------
# Ledger assertion & anomaly rate helpers
# ---------------------------------------------------------------------------

def load_ledger_tasks(app_dir: Path) -> list[dict[str, Any]]:
    ledger_path = app_dir / "tasks" / "ledger.json"
    if not ledger_path.is_file():
        return []
    raw = load_json(ledger_path)
    if isinstance(raw, dict):
        return [t for t in (raw.get("tasks") or []) if isinstance(t, dict)]
    if isinstance(raw, list):
        return [t for t in raw if isinstance(t, dict)]
    return []


def is_heldout_task(task_obj: dict[str, Any]) -> bool:
    """Return True for planned held-out tasks (`src == "heldout"`, excluding injection variants)."""
    if not isinstance(task_obj, dict):
        return False
    if task_obj.get("inj_of"):
        return False
    return task_obj.get("src") == "heldout"


def _norm_step_label(raw_step: Any, fallback: str) -> str:
    if raw_step is None or raw_step == "":
        return fallback
    if isinstance(raw_step, int) and not isinstance(raw_step, bool):
        return f"step_{raw_step}"
    return str(raw_step)


def iter_task_assertions(task_obj: dict[str, Any]) -> list[dict[str, Any]]:
    """Return normalized assertions across Stage 5 (`assertions`, `steps[].assertions`) and Stage 4 (`tests[].logic`)."""
    out: list[dict[str, Any]] = []
    seen_items: set[tuple[str, str, str, str]] = set()

    def _add(step_id: str, path: str, op: str, expected: Any) -> None:
        if not path:
            return
        ek = f"{step_id}:{path}"
        sig = (step_id, ek, op, json.dumps(expected, sort_keys=True, default=str))
        if sig in seen_items:
            return
        seen_items.add(sig)
        out.append({"step": step_id, "path": path, "exact_key": ek, "op": op, "expected": expected})

    # Layout 1: top-level `assertions`
    assertions = task_obj.get("assertions")
    if isinstance(assertions, list):
        for a in assertions:
            if not isinstance(a, dict) or a.get("kind") == "pin":
                continue
            raw_step = a["step"] if a.get("step") is not None else (a["step_id"] if a.get("step_id") is not None else a.get("at"))
            step = _norm_step_label(raw_step, "final")
            path = str(a.get("path") or a.get("field") or a.get("field_path") or "")
            op = "flip" if a.get("kind") == "flip" and not a.get("op") else str(a.get("op") or a.get("comparator") or "eq")
            exp = a.get("expected", a.get("gt", a.get("value", a.get("val"))))
            _add(step, path, op, exp)

    # Layout 2: per-step `steps[].assertions` or `clean_steps[].assertions`
    steps = task_obj.get("steps") or task_obj.get("clean_steps")
    if isinstance(steps, list):
        for idx, st in enumerate(steps):
            if not isinstance(st, dict):
                continue
            raw_sid = st["step_id"] if st.get("step_id") is not None else st.get("id")
            step_id = _norm_step_label(raw_sid, f"step_{idx + 1}")
            for a in (st.get("assertions") or []):
                if not isinstance(a, dict) or a.get("kind") == "pin":
                    continue
                path = str(a.get("path") or a.get("field") or a.get("field_path") or "")
                op = "flip" if a.get("kind") == "flip" and not a.get("op") else str(a.get("op") or a.get("comparator") or "eq")
                exp = a.get("expected", a.get("gt", a.get("value", a.get("val"))))
                _add(step_id, path, op, exp)

    # Layout 3: Stage 4 ledger `tests[].logic` (and optional `tests[].assertions`)
    tests = task_obj.get("tests")
    if isinstance(tests, list):
        for t_idx, tc in enumerate(tests):
            if not isinstance(tc, dict):
                continue
            if tc.get("rt") in ("void", "setup"):
                continue
            raw_def = tc["at"] if tc.get("at") is not None else (tc["step"] if tc.get("step") is not None else tc.get("step_id"))
            default_step = _norm_step_label(raw_def, f"test_{t_idx + 1}")
            for bucket in (tc.get("logic") or [], tc.get("assertions") or []):
                if not isinstance(bucket, list):
                    continue
                for a in bucket:
                    if not isinstance(a, dict) or a.get("kind") == "pin":
                        continue
                    raw_step = a["at"] if a.get("at") is not None else (a["step"] if a.get("step") is not None else a.get("step_id"))
                    step = _norm_step_label(raw_step, default_step)
                    path = str(a.get("path") or a.get("field") or a.get("field_path") or "")
                    op = "flip" if a.get("kind") == "flip" and not a.get("op") else str(a.get("op") or a.get("comparator") or "eq")
                    exp = a.get("expected", a.get("gt", a.get("value", a.get("val"))))
                    _add(step, path, op, exp)

    return out


def extract_task_assertion_keys(task_obj: dict[str, Any]) -> list[tuple[str, str]]:
    """Return ordered list of unique (step_id, exact_key) pairs for a held-out task."""
    seen: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str]] = []
    for a in iter_task_assertions(task_obj):
        pair = (a["step"], a["exact_key"])
        if pair not in seen:
            seen.add(pair)
            pairs.append(pair)
    return pairs


def frozen_heldout_assertions(app_dir: Path) -> dict[str, list[tuple[str, str]]]:
    """Return mapping task_id -> [(step_id, exact_key), ...] for all held-out tasks."""
    tasks = load_ledger_tasks(app_dir)
    result: dict[str, list[tuple[str, str]]] = {}
    for t in tasks:
        if is_heldout_task(t):
            tid = str(t.get("id") or t.get("task_id") or "")
            if tid:
                result[tid] = extract_task_assertion_keys(t)
    return result


def resolve_demo_video(app_dir: Path, demo_id: str) -> Path | None:
    """Resolve a demo video path, preferring flat `demos/<id>.mp4` with fallback to `demos/final/<id>.mp4`."""
    flat = app_dir / "demos" / f"{demo_id}.mp4"
    if flat.is_file():
        return flat
    nested = app_dir / "demos" / "final" / f"{demo_id}.mp4"
    if nested.is_file():
        return nested
    return None


def list_demo_videos(app_dir: Path) -> list[Path]:
    """Return deliverable showcase mp4 files, preferring flat `demos/*.mp4` over `demos/final/*.mp4`."""
    demos_dir = app_dir / "demos"
    flat = sorted(demos_dir.glob("*.mp4")) if demos_dir.is_dir() else []
    if flat:
        return flat
    final_dir = demos_dir / "final"
    return sorted(final_dir.glob("*.mp4")) if final_dir.is_dir() else []


def compute_anomaly_stats(
    app_dir: Path,
    *,
    include_view_drop: bool,
) -> dict[str, Any]:
    heldout = frozen_heldout_assertions(app_dir)
    all_keys: set[tuple[str, str]] = set()
    for tid, pairs in heldout.items():
        for _, ek in pairs:
            all_keys.add((tid, ek))

    dropped_rows = read_tsv_if_exists(app_dir / "drive" / "DROPPED.tsv", TSV_HEADERS["DROPPED.tsv"])
    unjudged_rows = read_tsv_if_exists(app_dir / "drive" / "UNJUDGED.tsv", TSV_HEADERS["UNJUDGED.tsv"])

    excluded: set[tuple[str, str]] = set()
    for r in dropped_rows:
        if r.get("status") != "active":
            continue
        tid = r["task"]
        ek = r["exact_key"]
        if r.get("drop_class") == "POLICY_EXCLUDE" and ek == "*":
            for _, k in heldout.get(tid, []):
                excluded.add((tid, k))
        else:
            excluded.add((tid, ek))

    for r in unjudged_rows:
        sk = r.get("source_kind")
        if sk == "view_drop" and not include_view_drop:
            continue
        excluded.add((r["task"], r["exact_key"]))

    # Restrict excluded to frozen universe if frozen universe is non-empty
    if all_keys:
        excluded_in_universe = excluded & all_keys
        total = len(all_keys)
    else:
        excluded_in_universe = excluded
        total = len(excluded)

    excluded_sorted = sorted(f"{t}|{k}" for t, k in excluded_in_universe)
    excluded_count = len(excluded_sorted)
    anomaly_rate = (excluded_count / total) if total > 0 else 0.0
    judged = max(0, total - excluded_count)
    judged_coverage = (judged / total) if total > 0 else 1.0
    band = "green" if anomaly_rate <= 0.05 else ("yellow" if anomaly_rate <= 0.15 else "red")
    return {
        "frozen_total_assertions": total,
        "excluded_unique": excluded_count,
        "excluded_unique_keys": excluded_sorted,
        "excluded_unique_sha256": canonical_json_sha256(excluded_sorted),
        "judged": judged,
        "anomaly_rate": round(anomaly_rate, 6),
        "judged_coverage": round(judged_coverage, 6),
        "band": band,
    }


def resolve_stage5_root() -> Path:
    return Path(__file__).resolve().parents[2]
