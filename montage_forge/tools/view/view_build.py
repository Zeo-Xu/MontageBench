#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_build.py — Stage 5C 4-source closure compiler ->
`view/REPLICA_VIEW.candidate.tsv` + `view/VIEW_EVIDENCE.json`
(REPLICA_VIEW.md §1.1, §1.2, §4.1).
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import da  # noqa: E402
import stage5_common as C  # noqa: E402


def _collect_locked_consumed_ids(app_dir: Path) -> tuple[set[str], set[tuple[str, int, str]]]:
    """Collect all IDs consumed by locked tasks (static AST + run_id_1 trace)."""
    drive_dir = app_dir / "drive"
    locked = C.read_tsv_if_exists(drive_dir / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])
    id_rows = C.read_tsv_if_exists(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    orig_rows = C.read_tsv_if_exists(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    gest_rows = C.read_tsv_if_exists(drive_dir / "GESTURES.tsv", C.TSV_HEADERS["GESTURES.tsv"])
    prof = C.load_json(drive_dir / "runtime_profile.json") if (drive_dir / "runtime_profile.json").is_file() else {}
    platform = str(prof.get("platform", "web"))

    id_by_id = {r["id"]: r for r in id_rows}
    orig_by_id = {r["id"]: r for r in orig_rows}
    gest_set = {r["gesture_class"] for r in gest_rows}

    dp_rows = C.read_tsv_if_exists(drive_dir / "DEAD_PATHS.tsv", C.TSV_HEADERS["DEAD_PATHS.tsv"])
    dead_a_callsites: set[tuple[str, int, str]] = set()
    for r in dp_rows:
        if r.get("category") == "a":
            try:
                dead_a_callsites.add((r["file"], int(r["line"]), r["id"]))
            except (TypeError, ValueError):
                raise ValueError(f"DEAD_PATHS.tsv contains non-integer line number: {r.get('line')!r}")
    dead_bc_ids = {r["id"] for r in dp_rows if r.get("category") in ("b", "c") and r.get("id") and r.get("id") != "-"}

    consumed: set[str] = set(dead_bc_ids)
    callsites_seen: set[tuple[str, int, str]] = set()

    for row in locked:
        tid = row["task"]
        tf = drive_dir / "drivers" / "tasks" / f"{tid}.py"
        if tf.is_file():
            deps, _ = da.compute_task_deps_closure(app_dir, tf)
            for mod_path, is_entry in [(tf, True), *((d, False) for d in deps)]:
                if not mod_path.is_file():
                    continue
                rel = mod_path.resolve().relative_to(app_dir.resolve()).as_posix()
                tree = ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))
                mod_consts = da._collect_module_const_strings(tree)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        api = da._is_ctx_idloc_call(node)
                        if not api:
                            continue
                        for expr in [*node.args, *(kw.value for kw in node.keywords)]:
                            cand_vals: set[str] = set()
                            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                                cand_vals.add(expr.value)
                            elif isinstance(expr, ast.Name) and expr.id in mod_consts:
                                cand_vals.update(mod_consts[expr.id])
                            elif isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name) and expr.value.id in mod_consts:
                                cand_vals.update(mod_consts[expr.value.id])
                            for val in cand_vals:
                                if val in id_by_id:
                                    cs = (rel, node.lineno, val)
                                    callsites_seen.add(cs)
                                    if cs not in dead_a_callsites:
                                        consumed.add(val)
                _, s_ids, _, _ = da.audit_driver_file(
                    app_dir, mod_path,
                    id_table_by_id=id_by_id,
                    orig_map_by_id=orig_by_id,
                    gesture_classes_allowed=gest_set,
                    platform=platform,
                    gt_strings=set(),
                    is_task_entry=is_entry,
                )
                for sid in s_ids:
                    # Only subtract ID if EVERY callsite of sid is in dead_a_callsites
                    live_cs = [c for c in callsites_seen if c[2] == sid and c not in dead_a_callsites]
                    dead_cs = [c for c in dead_a_callsites if c[2] == sid]
                    if live_cs or not dead_cs:
                        consumed.add(sid)

        # Trace IDs from locked run_id_1
        rid = row.get("run_id_1", "").strip()
        tp = drive_dir / "runs" / rid / "idloc_trace.jsonl" if rid else None
        if tp and tp.is_file():
            for line in tp.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("id") and rec["id"] in id_by_id:
                    consumed.add(str(rec["id"]))

    return consumed, dead_a_callsites


def compute_sources_sha256(app_dir: Path) -> dict[str, str | None]:
    def _opt_sha(rel: str) -> str | None:
        p = app_dir / rel
        return C.sha256_file(p) if p.is_file() else None

    return {
        "id_table": _opt_sha("drive/ID_TABLE.tsv"),
        "orig_map": _opt_sha("drive/ORIG_MAP.tsv"),
        "locked": _opt_sha("drive/LOCKED.tsv"),
        "ledger": _opt_sha("tasks/ledger.json"),
        "inventory_probe": _opt_sha("view/inventory_probe.json"),
        "dead_paths": _opt_sha("drive/DEAD_PATHS.tsv"),
        "unjudged": _opt_sha("drive/UNJUDGED.tsv"),
        "demo_manifest": _opt_sha("logs/showcase/demo_manifest.json"),
    }


def compute_final_view_ids(app_dir: Path) -> tuple[list[str], dict[str, dict[str, str]], set[str]]:
    """Apply REPLICA_VIEW.md §1.1 exact set closure formula.

    Returns (sorted_final_ids, id_table_by_id, view_drop_ids).
    Raises RuntimeError if any retained ID depends on an ancestor in view_drop_ids.
    """
    drive_dir = app_dir / "drive"
    _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    id_by_id = {r["id"]: r for r in id_rows}

    locked_consumed, _ = _collect_locked_consumed_ids(app_dir)
    demo_only_ids = {r["id"] for r in id_rows if r.get("origin") == "demo_only"}
    tab_stop_ids = {r["id"] for r in id_rows if r.get("origin") == "tab_stop"}
    system_ids = {r["id"] for r in id_rows if r.get("role") == "system" or r.get("origin") == "system"}

    unjudged_rows = C.read_tsv_if_exists(drive_dir / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
    view_drop_ids: set[str] = set()
    for r in unjudged_rows:
        if r.get("source_kind") == "view_drop":
            for did in [x.strip() for x in r.get("dropped_ids", "").split(",") if x.strip() and x.strip() != "-"]:
                view_drop_ids.add(did)

    base_visible = locked_consumed | demo_only_ids | tab_stop_ids
    retained_core = base_visible - (system_ids | view_drop_ids)

    # Ancestor container transitive closure + broken-chain hard check
    ancestors: set[str] = set()
    for cid in retained_core:
        seen_chain: set[str] = {cid}
        cur = id_by_id.get(cid, {}).get("container_id", "").strip()
        while cur:
            if cur in seen_chain:
                raise RuntimeError(f"Container cycle detected starting from `{cid}` at `{cur}`")
            if cur in view_drop_ids:
                raise RuntimeError(
                    f"Broken container chain: retained ID `{cid}` depends on VIEW_DROP ancestor container `{cur}`"
                )
            if cur in system_ids:
                raise RuntimeError(f"Invalid container chain: `{cid}` points to system ID `{cur}`")
            if cur not in id_by_id:
                raise RuntimeError(f"Missing container_id `{cur}` referenced by `{cid}`")
            seen_chain.add(cur)
            ancestors.add(cur)
            cur = id_by_id[cur].get("container_id", "").strip()

    final_ids = sorted(retained_core | ancestors)
    return final_ids, id_by_id, view_drop_ids


def _lookup_demo_duration(app_dir: Path, demo_id: str) -> int | None:
    """Look up real demo video duration (seconds) from demo_manifest.json or oracle_generation/<demo_id>.json."""
    dm = app_dir / "logs" / "showcase" / "demo_manifest.json"
    if dm.is_file():
        try:
            data = C.load_json(dm)
            entries = data if isinstance(data, list) else (data.get("demos") or data.get("videos") or data.get("items") or [])
            if isinstance(entries, dict):
                entry = entries.get(demo_id)
                if isinstance(entry, dict):
                    dur = entry.get("duration_s") or entry.get("duration") or entry.get("dt")
                    if isinstance(dur, (int, float)) and dur > 0:
                        return int(round(dur))
            elif isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and str(entry.get("id") or entry.get("demo_id") or "") == demo_id:
                        dur = entry.get("duration_s") or entry.get("duration") or entry.get("dt")
                        if isinstance(dur, (int, float)) and dur > 0:
                            return int(round(dur))
        except Exception:
            pass
    og = app_dir / "oracle_generation" / f"{demo_id}.json"
    if og.is_file():
        try:
            data = C.load_json(og)
            fc = data.get("frames_check") or {}
            dur = fc.get("duration_s") or fc.get("duration")
            if isinstance(dur, (int, float)) and dur > 0:
                return int(round(dur))
            runs = data.get("runs") or []
            if runs and isinstance(runs[0], dict):
                dt = runs[0].get("dt")
                if isinstance(dt, (int, float)) and dt > 0:
                    return int(round(dt))
        except Exception:
            pass
    return None


def _default_demo_ref(app_dir: Path) -> tuple[str, dict[str, Any]]:
    """Find a valid default deliverable demo video and its sha256/duration metadata."""
    videos = C.list_demo_videos(app_dir)
    if not videos:
        return "", {}
    v = videos[0]
    demo_id = v.stem
    v_sha = C.sha256_file(v)
    rel_video = v.resolve().relative_to(app_dir.resolve()).as_posix()
    real_dur = _lookup_demo_duration(app_dir, demo_id)
    return f"{demo_id}@1s", {
        "video_file": rel_video,
        "video_sha256": v_sha,
        "oracle_sha256": None,
        "state_index_base": 0,
        "step_idx": 0,
        "pre_state": 0,
        "post_state": 0,
        "t0": 0.0,
        "t_sec": 1,
        "duration_s": real_dur if real_dur is not None else 60,
    }


def build_view(app_dir: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    final_ids, id_by_id, _ = compute_final_view_ids(app_dir)
    drive_dir = app_dir / "drive"
    view_dir = app_dir / "view"
    view_dir.mkdir(parents=True, exist_ok=True)

    orig_by_id = {r["id"]: r for r in C.read_tsv_if_exists(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])}
    probe_path = view_dir / "inventory_probe.json"
    probe_entries = (C.load_json(probe_path).get("entries") or {}) if probe_path.is_file() else {}

    cand_path = view_dir / "REPLICA_VIEW.candidate.tsv"
    old_cand = {
        r["id"]: r
        for r in C.read_tsv_if_exists(cand_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    }
    ev_path = view_dir / "VIEW_EVIDENCE.json"
    old_ev_rows = (C.load_json(ev_path).get("rows") or {}) if ev_path.is_file() else {}

    default_ref, default_tc = _default_demo_ref(app_dir)
    cand_rows: list[dict[str, str]] = []
    ev_rows: dict[str, Any] = {}

    for lid in final_ids:
        id_row = id_by_id[lid]
        probe = probe_entries.get(lid) or {}
        prev_cand = old_cand.get(lid) or {}
        prev_ev = old_ev_rows.get(lid) or {}
        prev_cells = prev_ev.get("cells") or {}

        role_val = prev_cand.get("role") or id_row.get("role", "")
        vis_name = prev_cand.get("visible_name") if lid in old_cand else str(probe.get("visible_text", ""))
        desc_val = prev_cand.get("description") if lid in old_cand else ""
        rep_val = id_row.get("repeat", "1")
        cont_val = id_row.get("container_id", "")
        demo_ref = prev_cand.get("demo_ref") or default_ref

        cand_rows.append({
            "id": lid,
            "role": role_val,
            "visible_name": vis_name,
            "description": desc_val,
            "repeat": rep_val,
            "container_id": cont_val,
            "demo_ref": demo_ref,
        })

        def _cell_status(col: str, val: str, default_status: str = "candidate") -> str:
            pc = prev_cells.get(col)
            if isinstance(pc, dict) and pc.get("status") == "verified" and str(pc.get("value", "")) == str(val):
                return "verified"
            return default_status

        node_sig = str(
            (prev_ev.get("canonical_key") or {}).get("node_sig")
            or probe.get("node_sig")
            or orig_by_id.get(lid, {}).get("locator")
            or f"node:{lid}"
        )
        ck_kind = "group" if rep_val == "[i]" else "single"
        role_source = str(probe.get("role_source") or (prev_cells.get("role") or {}).get("role_source") or "idloc_ax")

        parsed_ref = C.parse_demo_ref(demo_ref) if demo_ref else None
        tc = dict((prev_cells.get("demo_ref") or {}).get("time_chain") or default_tc)
        if parsed_ref:
            d_id, t1, _ = parsed_ref
            vpath = C.resolve_demo_video(app_dir, d_id)
            tc["video_file"] = (
                vpath.resolve().relative_to(app_dir.resolve()).as_posix() if vpath else f"demos/{d_id}.mp4"
            )
            tc["t_sec"] = t1
            if vpath is not None:
                tc["video_sha256"] = C.sha256_file(vpath)
            real_dur = _lookup_demo_duration(app_dir, d_id)
            if real_dur is not None:
                tc["duration_s"] = real_dur
            else:
                tc.setdefault("duration_s", max(60, t1 + 10))

        cells = {
            "role": {
                "status": _cell_status("role", role_val, "candidate" if C.is_valid_role_cell(role_val) else "conflict"),
                "role_source": role_source,
                "value": role_val,
                "members": (prev_cells.get("role") or {}).get("members", []),
            },
            "visible_name": {"status": _cell_status("visible_name", vis_name), "value": vis_name},
            "description": {"status": _cell_status("description", desc_val), "value": desc_val},
            "repeat": {"status": _cell_status("repeat", rep_val), "value": rep_val},
            "container_id": {"status": _cell_status("container_id", cont_val), "value": cont_val},
            "demo_ref": {
                "status": _cell_status("demo_ref", demo_ref, "candidate" if parsed_ref else "unknown"),
                "value": demo_ref,
                "object_chain": (prev_cells.get("demo_ref") or {}).get("object_chain", {}),
                "time_chain": tc,
            },
        }
        row_statuses = {c["status"] for c in cells.values()}
        if "conflict" in row_statuses:
            rstatus = "conflict"
        elif "unknown" in row_statuses:
            rstatus = "unknown"
        elif row_statuses == {"verified"}:
            rstatus = "verified"
        else:
            rstatus = "candidate"

        ev_rows[lid] = {
            "status": rstatus,
            "canonical_key": {"kind": ck_kind, "page": id_row.get("page", ""), "node_sig": node_sig},
            "cells": cells,
        }

    C.write_tsv_atomic(cand_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"], cand_rows)

    pub_path = app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv"
    evidence = {
        "schema_version": "stage5.view_evidence.v1",
        "view_sha256": C.sha256_file(pub_path) if pub_path.is_file() else None,
        "sources_sha256": compute_sources_sha256(app_dir),
        "rows": ev_rows,
    }
    C.atomic_write_json(ev_path, evidence)
    return cand_rows, evidence


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C 4-source closure compiler -> candidate view + VIEW_EVIDENCE.json")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    app_dir = Path(args.app).resolve()
    try:
        rows, _ = build_view(app_dir)
    except Exception as exc:
        print(f"[view-build] FAIL: {exc}", file=sys.stderr)
        return 2
    print(f"[view-build] wrote view/REPLICA_VIEW.candidate.tsv ({len(rows)} rows) + view/VIEW_EVIDENCE.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
