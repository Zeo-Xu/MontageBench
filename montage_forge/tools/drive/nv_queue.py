#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nv_queue.py — Step 0 extractor for Stage 4 `_nv` & `tier_config.nonvisible_fields`
review queue -> drive/nv_review_queue.json (STAGE5_SCHEMAS.md §3.6 & STAGE.md Step 0).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402

VALID_DISPOSITIONS = frozenset({"pending", "restored", "dropped", "unjudged_tool_gap"})


def build_nv_queue(app_dir: Path) -> dict:
    out_path = app_dir / "drive" / "nv_review_queue.json"
    existing_disp: dict[tuple[str, str], str] = {}
    if out_path.is_file():
        old = C.load_json(out_path)
        for it in (old.get("items") or []):
            if isinstance(it, dict) and it.get("disposition") in VALID_DISPOSITIONS:
                existing_disp[(str(it.get("task")), str(it.get("exact_key")))] = str(it["disposition"])

    found: dict[tuple[str, str], str] = {}
    heldout = C.frozen_heldout_assertions(app_dir)

    # Source 1: oracle_generation/<tid>.json (with fallback to Stage 4 oracle_generation_probe/<tid>.json)
    og_dir = app_dir / "oracle_generation"
    og_probe_dir = app_dir / "oracle_generation_probe"
    for tid in sorted(heldout.keys()):
        fp = og_dir / f"{tid}.json"
        if not fp.is_file():
            fp = og_probe_dir / f"{tid}.json"
        if not fp.is_file():
            continue
        try:
            data = C.load_json(fp)
        except Exception:
            continue
        runs = data.get("runs") if isinstance(data, dict) else None
        snaps_sources: list[dict[str, Any]] = []
        if isinstance(runs, list):
            for r in runs:
                if not isinstance(r, dict):
                    continue
                if isinstance(r.get("snapshots"), dict):
                    snaps_sources.append(r["snapshots"])
                # Stage 4 oracle_generation schema: runs[*]["states"][i] is either a flat snapshot dict
                # (with `_nv` directly on the element) or a wrapper {"step": ..., "snap": {...}}
                if isinstance(r.get("states"), list):
                    state_map: dict[str, Any] = {}
                    states_list = r["states"]
                    has_final_assertion = any(st == "final" for st, _ in heldout.get(tid, []))
                    for s_idx, st_obj in enumerate(states_list):
                        if not isinstance(st_obj, dict):
                            continue
                        snap_dict = st_obj["snap"] if isinstance(st_obj.get("snap"), dict) else st_obj
                        raw_step = (
                            st_obj["step_id"] if st_obj.get("step_id") is not None
                            else st_obj["at"] if st_obj.get("at") is not None
                            else st_obj.get("step")
                        )
                        default_lbl = (
                            "final"
                            if (raw_step is None and s_idx == len(states_list) - 1 and has_final_assertion)
                            else f"step_{s_idx}"
                        )
                        step_label = C._norm_step_label(raw_step, default_lbl)
                        state_map[step_label] = snap_dict
                    if state_map:
                        snaps_sources.append(state_map)
        if isinstance(data, dict) and isinstance(data.get("snapshots"), dict):
            snaps_sources.append(data["snapshots"])
        for snaps in snaps_sources:
            for step_id, snap in snaps.items():
                if not isinstance(snap, dict):
                    continue
                nv = snap.get("_nv")
                nv_fields = list(nv.keys()) if isinstance(nv, dict) else (list(nv) if isinstance(nv, list) else [])
                for fpath in nv_fields:
                    ek = f"{step_id}:{fpath}"
                    found.setdefault((tid, ek), "oracle_nv")

    # Source 2: tier_config.json -> nonvisible_fields
    tc_path = app_dir / "tier_config.json"
    if tc_path.is_file():
        tc = C.load_json(tc_path)
        nv_cfg = tc.get("nonvisible_fields") if isinstance(tc, dict) else None
        nv_patterns = set(nv_cfg) if isinstance(nv_cfg, list) else set()
        if nv_patterns:
            for tid, pairs in sorted(heldout.items()):
                for step_id, ek in pairs:
                    fpath = ek.split(":", 1)[1] if ":" in ek else ek
                    if fpath in nv_patterns or any(fpath.endswith(f"/{p}") for p in nv_patterns):
                        found.setdefault((tid, ek), "tier_config")

    items = []
    for (tid, ek), src in sorted(found.items()):
        items.append({
            "task": tid,
            "exact_key": ek,
            "source": src,
            "disposition": existing_disp.get((tid, ek), "pending"),
        })

    payload = {
        "schema_version": "stage5.nv_review_queue.v1",
        "items": items,
    }
    C.atomic_write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract Stage 4 _nv / nonvisible_fields into drive/nv_review_queue.json")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    app_dir = Path(args.app).resolve()
    payload = build_nv_queue(app_dir)
    n_pending = sum(1 for x in payload["items"] if x["disposition"] == "pending")
    print(f"[nv-queue] wrote {app_dir / 'drive' / 'nv_review_queue.json'} (total={len(payload['items'])}, pending={n_pending})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
