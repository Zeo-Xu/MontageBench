#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""spot_check.py — Stage 5C Layer 1 full 7-slice offline SHA verifier +
Layer 2 deterministic risk-weighted clean-env sampler -> drive/spot_check_report.json
(DRIVER_PROTOCOL.md §6.2 & STAGE5_SCHEMAS.md §3.6).
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import platform as _plat
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import da  # noqa: E402
import idloc  # noqa: E402
import stage5_common as C  # noqa: E402


def _consumed_from_task_and_trace(
    app_dir: Path,
    task_file: Path,
    locked_row: dict[str, str],
    id_table_by_id: dict[str, dict[str, str]],
    orig_map_by_id: dict[str, dict[str, str]],
    gesture_classes_allowed: set[str],
    platform_name: str,
) -> tuple[list[Path], set[str], set[str], set[str]]:
    deps, _ = da.compute_task_deps_closure(app_dir, task_file)
    all_ids: set[str] = set()
    all_gests: set[str] = set()
    all_exts: set[str] = set()
    for p, is_entry in [(task_file, True), *((d, False) for d in deps)]:
        if not p.is_file():
            continue
        _, s_ids, s_gests, s_exts = da.audit_driver_file(
            app_dir, p,
            id_table_by_id=id_table_by_id,
            orig_map_by_id=orig_map_by_id,
            gesture_classes_allowed=gesture_classes_allowed,
            platform=platform_name,
            gt_strings=set(),
            is_task_entry=is_entry,
        )
        all_ids |= s_ids
        all_gests |= s_gests
        all_exts |= s_exts

    # Merge runtime trace IDs / gestures / ext calls from locked run_id_1
    rid = locked_row.get("run_id_1", "").strip()
    tp = app_dir / "drive" / "runs" / rid / "idloc_trace.jsonl" if rid else None
    if tp and tp.is_file():
        for line in tp.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("id"):
                all_ids.add(str(rec["id"]))
            for gc in (rec.get("gesture_classes") or []):
                all_gests.add(str(gc))
            api = str(rec.get("api") or "")
            meta = idloc.API_META.get(api)
            if meta and meta.tier == "ext":
                all_exts.add(api)

    return deps, all_ids, all_gests, all_exts


def verify_layer1_slices(app_dir: Path, idloc_dir: Path) -> tuple[bool, list[str]]:
    """Layer 1: 100% offline verification of all 7 per-task slice SHAs/pins in LOCKED.tsv."""
    errors: list[str] = []
    drive_dir = app_dir / "drive"
    locked_path = drive_dir / "LOCKED.tsv"
    if not locked_path.is_file():
        return False, ["Missing drive/LOCKED.tsv"]

    _, locked_rows = C.read_tsv(locked_path, C.TSV_HEADERS["LOCKED.tsv"])
    _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    _, orig_rows = C.read_tsv(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    _, gest_rows = C.read_tsv(drive_dir / "GESTURES.tsv", C.TSV_HEADERS["GESTURES.tsv"])
    profile = C.load_json(drive_dir / "runtime_profile.json")
    platform_name = str(profile.get("platform", "web"))

    id_table_by_id = {r["id"]: r for r in id_rows}
    orig_map_by_id = {r["id"]: r for r in orig_rows}
    gest_allowed = {r["gesture_class"] for r in gest_rows}

    for row in locked_rows:
        tid = row["task"]
        tf = drive_dir / "drivers" / "tasks" / f"{tid}.py"
        if not tf.is_file():
            errors.append(f"[{tid}] task script missing: {tf}")
            continue

        deps, consumed_ids, consumed_gests, called_exts = _consumed_from_task_and_trace(
            app_dir, tf, row, id_table_by_id, orig_map_by_id, gest_allowed, platform_name
        )

        checks = {
            "script_sha": C.sha256_file(tf),
            "deps_sha": da.compute_deps_sha(app_dir, deps),
            "idloc_pin": C.idloc_pin_for_task(idloc_dir, called_exts),
            "orig_map_sha": C.orig_map_slice_sha(orig_rows, consumed_ids),
            "id_table_sha": C.id_table_slice_sha(id_rows, consumed_ids),
            "gestures_sha": C.gestures_slice_sha(gest_rows, consumed_gests),
            "runtime_profile_sha": C.runtime_profile_slice_sha(profile, tid),
        }
        for field_name, actual in checks.items():
            expected = row.get(field_name, "")
            if actual != expected:
                errors.append(
                    f"[{tid}] Layer-1 slice mismatch on `{field_name}`: locked={expected[:16]}, actual={actual[:16]}"
                )
    return (len(errors) == 0), errors


def select_risk_weighted_sample(app_dir: Path, locked_rows: list[dict[str, str]]) -> list[str]:
    """Deterministic risk-weighted selection of max(5, ceil(10% * N)) tasks (all if N < 5)."""
    n = len(locked_rows)
    if n == 0:
        return []
    k = n if n < 5 else max(5, math.ceil(0.10 * n))

    risky_tasks: set[str] = set()
    for fname in ("DROPPED.tsv", "GT_FIX.tsv", "READ_REMAP.tsv"):
        for r in C.read_tsv_if_exists(app_dir / "drive" / fname, C.TSV_HEADERS[fname]):
            risky_tasks.add(r["task"])

    # Priority: risky exception tasks first, then oldest locked_at, then task id
    ranked = sorted(
        locked_rows,
        key=lambda r: (
            0 if r["task"] in risky_tasks else 1,
            str(r.get("locked_at", "")),
            r["task"],
        ),
    )
    return [r["task"] for r in ranked[:k]]


def run_spot_check(
    app_dir: Path,
    *,
    idloc_dir: Path,
    expand_closure: str | None = None,
    env_fingerprint: str | None = None,
    offline_only: bool = False,
    live_rerun: bool = False,
    cdp_host: str | None = None,
    cdp_port: int | None = None,
    page_url: str | None = None,
) -> tuple[bool, dict[str, Any], list[str]]:
    ok_l1, errs = verify_layer1_slices(app_dir, idloc_dir)
    drive_dir = app_dir / "drive"
    locked_path = drive_dir / "LOCKED.tsv"
    profile_path = drive_dir / "runtime_profile.json"
    _, locked_rows = C.read_tsv(locked_path, C.TSV_HEADERS["LOCKED.tsv"])

    sampled = select_risk_weighted_sample(app_dir, locked_rows)
    expanded: list[str] = []
    if expand_closure:
        # Include all tasks sharing dependencies with expand_closure
        tf0 = drive_dir / "drivers" / "tasks" / f"{expand_closure}.py"
        base_deps = set(da.compute_task_deps_closure(app_dir, tf0)[0]) if tf0.is_file() else set()
        for r in locked_rows:
            tid = r["task"]
            if tid in sampled:
                continue
            tfi = drive_dir / "drivers" / "tasks" / f"{tid}.py"
            deps_i = set(da.compute_task_deps_closure(app_dir, tfi)[0]) if tfi.is_file() else set()
            if tid == expand_closure or (base_deps & deps_i):
                expanded.append(tid)

    # Layer 2 consistency check against locked run artifacts (+ optional live rerun on orig)
    l2_ok = True
    if ok_l1:
        for tid in [*sampled, *expanded]:
            task_ok = True
            row = next((r for r in locked_rows if r["task"] == tid), None)
            if not row:
                l2_ok = False
                errs.append(f"[{tid}] missing from LOCKED.tsv")
                continue
            r1 = drive_dir / "runs" / row["run_id_1"]
            r2 = drive_dir / "runs" / row["run_id_2"]
            for rdir in (r1, r2):
                for req in ("reads.json", "idloc_trace.jsonl", "path_sig.txt", "meta.json"):
                    if not (rdir / req).is_file():
                        task_ok = False
                        l2_ok = False
                        errs.append(f"[{tid}] missing locked run artifact {rdir / req}")
            if task_ok:
                sig1 = (r1 / "path_sig.txt").read_text(encoding="utf-8").strip()
                sig2 = (r2 / "path_sig.txt").read_text(encoding="utf-8").strip()
                if sig1 != row["orig_path_sig"] or sig2 != row["orig_path_sig"]:
                    task_ok = False
                    l2_ok = False
                    errs.append(f"[{tid}] path_sig mismatch between runs and LOCKED.tsv")
            if task_ok and live_rerun and not offline_only:
                import lock as locker
                import run as runner

                profile = C.load_json(profile_path)
                locker._run_reset_hook(app_dir, profile, clock_shift_sec=0)
                rc, live_dir, live_meta = runner.execute_task(
                    app_dir, tid, target="orig",
                    cdp_host=cdp_host, cdp_port=cdp_port, page_url=page_url,
                )
                if rc != 0:
                    l2_ok = False
                    errs.append(f"[{tid}] Layer-2 live rerun failed: {live_meta.get('error')}")
                else:
                    if live_meta["path_sig"] != row["orig_path_sig"]:
                        l2_ok = False
                        errs.append(f"[{tid}] Layer-2 live rerun orig_path_sig drift ({live_meta['path_sig'][:12]} != {row['orig_path_sig'][:12]})")
                    locked_reads = C.load_json(r1 / "reads.json")
                    live_reads = C.load_json(live_dir / "reads.json")
                    if not locker._reads_equiv(app_dir, locked_reads, live_reads):
                        l2_ok = False
                        errs.append(f"[{tid}] Layer-2 live rerun reads.json mismatch against {row['run_id_1']}")

    all_passed = ok_l1 and l2_ok
    mode_tag = "live-rerun" if (live_rerun and not offline_only) else "offline-layer1"
    fp = env_fingerprint or f"{mode_tag}:{_plat.system().lower()}-py{_plat.python_version()}"
    report = {
        "schema_version": "stage5.spot_check.v1",
        "checked_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "locked_tsv_sha256": C.sha256_file(locked_path),
        "runtime_profile_sha256": C.sha256_file(profile_path),
        "env_fingerprint": fp,
        "sampled_tasks": sampled,
        "expanded_tasks": expanded,
        "all_passed": all_passed,
    }
    C.atomic_write_json(drive_dir / "spot_check_report.json", report)
    return all_passed, report, errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C Layer-1 7-slice SHA verifier + Layer-2 risk-weighted spot-check")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--idloc-dir", default=str(TOOLS_DIR / "idloc"), help="Path to tools/idloc")
    ap.add_argument("--expand-closure", default=None, help="Expand closure around a failing task id")
    ap.add_argument("--env-fingerprint", default=None, help="Clean environment fingerprint label")
    ap.add_argument("--offline-only", action="store_true", help="Run deterministic offline Layer-1 + artifact consistency check")
    ap.add_argument("--live-rerun", action="store_true", help="Re-execute sampled tasks against live original site via CDP/UIA")
    ap.add_argument("--cdp-host", default=None, help="Override CDP host for --live-rerun")
    ap.add_argument("--cdp-port", type=int, default=None, help="Override CDP port for --live-rerun")
    ap.add_argument("--page-url", default=None, help="Optional CDP page URL filter for --live-rerun")
    args = ap.parse_args(argv)

    ok, report, errs = run_spot_check(
        Path(args.app).resolve(),
        idloc_dir=Path(args.idloc_dir).resolve(),
        expand_closure=args.expand_closure,
        env_fingerprint=args.env_fingerprint,
        offline_only=args.offline_only,
        live_rerun=args.live_rerun,
        cdp_host=args.cdp_host,
        cdp_port=args.cdp_port,
        page_url=args.page_url,
    )
    if ok:
        print(f"[spot-check] PASS (sampled={report['sampled_tasks']}, expanded={report['expanded_tasks']})")
        return 0
    for e in errs:
        print(f"[spot-check] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
