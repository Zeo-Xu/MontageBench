#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dead_paths.py — Stage 5B uncovered callsite classifier (a/b/c) & validator -> drive/DEAD_PATHS.tsv
(DRIVER_PROTOCOL.md §5.2 & STAGE5_SCHEMAS.md §2.2).
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402


def _scan_static_callsites(app_dir: Path) -> list[tuple[str, int, str, str]]:
    """Return list of (rel_file, line, logical_id_or_dash, api_name) for ctx.idloc.* calls."""
    drivers_dir = app_dir / "drive" / "drivers"
    calls: list[tuple[str, int, str, str]] = []
    if not drivers_dir.is_dir():
        return calls
    for py in sorted(drivers_dir.rglob("*.py")):
        if py.name == "__init__.py" or "__pycache__" in py.parts:
            continue
        rel = py.relative_to(app_dir).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        mod_consts: dict[str, str] = {}
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                    mod_consts[stmt.targets[0].id] = stmt.value.value
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                v = node.func.value
                if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == "ctx" and v.attr == "idloc":
                    api = node.func.attr
                    if api == "op_begin":
                        continue
                    lid = "-"
                    if node.args:
                        a0 = node.args[0]
                        if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                            lid = a0.value
                        elif isinstance(a0, ast.Name) and a0.id in mod_consts:
                            lid = mod_consts[a0.id]
                    calls.append((rel, node.lineno, lid, api))
    return calls


def _collect_executed_pairs(app_dir: Path) -> set[tuple[str, str]]:
    """Collect (api, id) pairs observed in locked original runs' idloc_trace.jsonl."""
    locked = C.read_tsv_if_exists(app_dir / "drive" / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])
    executed: set[tuple[str, str]] = set()
    for row in locked:
        for col in ("run_id_1", "run_id_2"):
            rid = row.get(col, "").strip()
            if not rid:
                continue
            tp = app_dir / "drive" / "runs" / rid / "idloc_trace.jsonl"
            if not tp.is_file():
                continue
            for line in tp.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                api = str(rec.get("api") or "")
                lid = str(rec.get("id") or "-")
                executed.add((api, lid))
                executed.add((api, "-"))
    return executed


def verify_dead_paths(app_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    calls = _scan_static_callsites(app_dir)
    executed = _collect_executed_pairs(app_dir)

    dp_path = app_dir / "drive" / "DEAD_PATHS.tsv"
    existing_rows = C.read_tsv_if_exists(dp_path, C.TSV_HEADERS["DEAD_PATHS.tsv"])
    by_key: dict[tuple[str, int, str], dict[str, str]] = {}
    for idx, r in enumerate(existing_rows, start=2):
        try:
            ln = int(r["line"])
        except (TypeError, ValueError):
            errors.append(f"DEAD_PATHS.tsv:{idx}: invalid non-integer line number `{r.get('line')}`")
            continue
        by_key[(r["file"], ln, r["api"])] = r

    probe_path = app_dir / "view" / "inventory_probe.json"
    probe_entries = (C.load_json(probe_path).get("entries") or {}) if probe_path.is_file() else {}

    # Validate existing DEAD_PATHS.tsv rows
    for idx, r in enumerate(existing_rows, start=2):
        cat = r.get("category")
        if cat not in ("a", "b", "c"):
            errors.append(f"DEAD_PATHS.tsv:{idx}: invalid category `{cat}` (must be a/b/c)")
        if cat == "b":
            lid = r.get("id", "")
            in_probe = lid in probe_entries and bool(probe_entries[lid].get("positive_read"))
            in_exec = any(e_id == lid for _, e_id in executed)
            if not (in_probe or in_exec):
                errors.append(
                    f"DEAD_PATHS.tsv:{idx}: category `b` ID `{lid}` lacks positive_read in locked runs or view/inventory_probe.json"
                )
        if cat == "c" and not C.is_valid_evidence_ref(r.get("proof_ref", "")):
            errors.append(f"DEAD_PATHS.tsv:{idx}: category `c` requires valid proof_ref (runs/<run_id>#op<N>)")

    # Check uncovered static callsites
    for rel, lineno, lid, api in calls:
        if (api, lid) in executed:
            continue
        if (rel, lineno, api) not in by_key:
            errors.append(
                f"Uncovered callsite `{rel}:{lineno}` ({api}, id={lid}) is not classified in drive/DEAD_PATHS.tsv"
            )

    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5B uncovered callsite classifier & DEAD_PATHS.tsv validator")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    ok, errs = verify_dead_paths(Path(args.app).resolve())
    if ok:
        print("[dead-paths] PASS (0 unclassified dead callsites)")
        return 0
    for e in errs:
        print(f"[dead-paths] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
