#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_sync.py — Stage 5C candidate -> verified promoter & shrink circuit-breaker
atomic publisher to `taskbook/id_kit/REPLICA_VIEW.tsv` (REPLICA_VIEW.md §1.2).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "view")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402
import view_build  # noqa: E402


def sync_evidence(
    app_dir: Path,
    *,
    approve_reviewed: bool = False,
    allow_shrink: bool = False,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    cand_path = app_dir / "view" / "REPLICA_VIEW.candidate.tsv"
    ev_path = app_dir / "view" / "VIEW_EVIDENCE.json"
    pub_path = app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv"

    if not cand_path.is_file() or not ev_path.is_file():
        return False, ["Run `montage-forge view build` first: missing candidate TSV or VIEW_EVIDENCE.json"]

    _, cand_rows = C.read_tsv(cand_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    ev = C.load_json(ev_path)
    ev_rows = ev.get("rows") or {}

    actual_sources = view_build.compute_sources_sha256(app_dir)
    if (ev.get("sources_sha256") or {}) != actual_sources:
        return False, ["VIEW_EVIDENCE.json sources_sha256 is stale — re-run `montage-forge view build` before syncing"]

    cand_ids = {r["id"] for r in cand_rows}
    if cand_ids != set(ev_rows.keys()):
        return False, ["Candidate TSV IDs diverge from VIEW_EVIDENCE.json; re-run `montage-forge view build`"]

    cand_by_id = {r["id"]: r for r in cand_rows}
    for r in cand_rows:
        lid = r["id"]
        row_ev = ev_rows[lid]
        cells = row_ev.get("cells") or {}
        for col in ("role", "visible_name", "description", "repeat", "container_id", "demo_ref"):
            val = r[col]
            cell = cells.setdefault(col, {"status": "candidate", "value": val})
            cell["value"] = val

            # Re-validate critical facts before allowing promotion
            if col == "role" and not C.is_valid_role_cell(val):
                cell["status"] = "conflict"
                errors.append(f"[{lid}] invalid role `{val}`")
                continue
            if col == "description" and not val and not r["visible_name"]:
                cell["status"] = "conflict"
                errors.append(f"[{lid}] blank description is forbidden when visible_name is empty")
                continue
            if col == "repeat" and val not in ("1", "[i]"):
                cell["status"] = "conflict"
                errors.append(f"[{lid}] invalid repeat `{val}`")
                continue
            if col == "container_id" and val:
                if val == lid or val not in cand_by_id:
                    cell["status"] = "conflict"
                    errors.append(f"[{lid}] invalid container_id `{val}` (missing or self-referential)")
                    continue
                seen_chain = {lid}
                cur_c = val
                cyclic = False
                while cur_c:
                    if cur_c in seen_chain:
                        cyclic = True
                        break
                    seen_chain.add(cur_c)
                    cur_c = cand_by_id.get(cur_c, {}).get("container_id", "")
                if cyclic:
                    cell["status"] = "conflict"
                    errors.append(f"[{lid}] cyclic container_id chain via `{val}`")
                    continue
            if col == "demo_ref":
                parsed = C.parse_demo_ref(val)
                if not parsed:
                    cell["status"] = "unknown"
                    errors.append(f"[{lid}] invalid or missing demo_ref `{val}`")
                    continue
                d_id, t1, t2 = parsed
                vpath = C.resolve_demo_video(app_dir, d_id)
                if vpath is None:
                    cell["status"] = "unknown"
                    errors.append(f"[{lid}] demo video missing: demos/{d_id}.mp4 (or demos/final/{d_id}.mp4)")
                    continue
                tc = cell.setdefault("time_chain", {})
                tc["video_file"] = vpath.resolve().relative_to(app_dir.resolve()).as_posix()
                tc["video_sha256"] = C.sha256_file(vpath)
                tc["t_sec"] = t1
                dur = int(tc.get("duration_s") or max(60, t2 + 10))
                tc["duration_s"] = dur
                if t2 > dur:
                    cell["status"] = "conflict"
                    errors.append(f"[{lid}] demo_ref `{val}` exceeds video duration_s={dur}")
                    continue

            if cell.get("status") in ("conflict", "unknown"):
                # Only allow promotion once the cell value above passed re-validation
                if approve_reviewed:
                    cell["status"] = "verified"
                else:
                    errors.append(f"[{lid}].{col} has unresolved status={cell.get('status')}")
            elif cell.get("status") == "candidate":
                if approve_reviewed:
                    cell["status"] = "verified"
                else:
                    errors.append(f"[{lid}].{col} is still `candidate` (pass --approve-reviewed to promote)")

        if all(cells[c].get("status") == "verified" for c in ("role", "visible_name", "description", "repeat", "container_id", "demo_ref")):
            row_ev["status"] = "verified"

    if errors:
        C.atomic_write_json(ev_path, ev)
        return False, errors

    # Atomic publish with shrink circuit-breaker (>20% drop threshold unless --allow-shrink)
    try:
        C.write_tsv_atomic(
            pub_path,
            C.TSV_HEADERS["REPLICA_VIEW.tsv"],
            cand_rows,
            max_shrink_ratio=0.20,
            allow_shrink=allow_shrink,
        )
    except RuntimeError as exc:
        return False, [str(exc)]
    ev["view_sha256"] = C.sha256_file(pub_path)
    ev["sources_sha256"] = actual_sources
    C.atomic_write_json(ev_path, ev)
    return True, []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C promote candidate view -> verified & publish taskbook/id_kit/REPLICA_VIEW.tsv")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--approve-reviewed", action="store_true", help="Promote reviewed candidate cells to verified and publish")
    ap.add_argument("--allow-shrink", action="store_true", help="Override shrink circuit-breaker (>20% row drop)")
    args = ap.parse_args(argv)

    ok, errs = sync_evidence(
        Path(args.app).resolve(),
        approve_reviewed=args.approve_reviewed,
        allow_shrink=args.allow_shrink,
    )
    if ok:
        print("[view-sync] PASS -> published taskbook/id_kit/REPLICA_VIEW.tsv & refreshed VIEW_EVIDENCE.json")
        return 0
    for e in errs:
        print(f"[view-sync] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
