#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage5_gate5.py — Stage 5C Gate 5 HMAC signer (STAGE.md §5C.5 & STAGE5_SCHEMAS.md §3.5).

Checks before signing `gate_pass_5.json`:
  1. `gate_pass_4.json` passes HMAC verification.
  2. `drive/UNJUDGED.tsv` `tool_gap` slice SHA still matches `gate_pass_4.json.extra.tool_gap_sha256` (anti-tamper).
  3. All 3 independent read-only view audits pass (`view_contract`, `view_audit`, `view_pack_audit`).
  4. `drive/spot_check_report.json` exists, `all_passed == True`, and matches current `LOCKED.tsv` & `runtime_profile.json`.
  5. Full `anomaly_rate` (`include_view_drop=True`): if > 15% red band, requires human-signed `drive/anomaly_waiver_gate5.json` (`[HITL STOP #2]`).
  6. Signs `gate_pass_5.json` locking complete `UNJUDGED.tsv`, `spot_check_report.json`, `VIEW_EVIDENCE.json`, `taskbook/*`, and `FREEZE.md`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

GATES_DIR = Path(__file__).resolve().parent
TOOLS_DIR = GATES_DIR.parent
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "view"), str(GATES_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402
import stage5_gate4  # noqa: E402
import stage5_gate_pass as GP  # noqa: E402
import view_audit  # noqa: E402
import view_contract  # noqa: E402
import view_pack_audit  # noqa: E402


def run_gate5(app_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    drive_dir = app_dir / "drive"

    # 1. Gate 4 must be valid + defense-in-depth HITL #1 check
    ok4, msg4 = GP.verify("4", app_dir)
    if not ok4:
        return False, [f"Gate 4 prerequisite failed: {msg4}"]
    errors.extend(stage5_gate4._check_hitl1_pending(app_dir))

    # 2. Verify UNJUDGED.tsv tool_gap slice was NOT tampered with after Gate 4
    rec4 = C.load_json(GP.pass_path(app_dir, "4"))
    expected_tg_sha = (rec4.get("extra") or {}).get("tool_gap_sha256")
    unjudged_rows = C.read_tsv_if_exists(drive_dir / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
    actual_tg_sha = C.tool_gap_slice_sha(unjudged_rows)
    if expected_tg_sha != actual_tg_sha:
        errors.append(
            f"UNJUDGED.tsv `tool_gap` slice was modified after Gate 4 "
            f"(gate4={str(expected_tg_sha)[:12]}, current={actual_tg_sha[:12]}) — re-run Gate 4"
        )

    # 3. Three independent read-only view audits
    c_ok, c_errs = view_contract.audit_view_contract(app_dir)
    if not c_ok:
        errors.extend(f"[view-contract] {e}" for e in c_errs)
    a_ok, a_errs = view_audit.audit_view_text(app_dir)
    if not a_ok:
        errors.extend(f"[view-audit] {e}" for e in a_errs)
    p_ok, p_errs = view_pack_audit.audit_pack(app_dir)
    if not p_ok:
        errors.extend(f"[view-pack-audit] {e}" for e in p_errs)

    # 4. Fresh spot_check_report.json
    sc_path = drive_dir / "spot_check_report.json"
    if not sc_path.is_file():
        errors.append("Missing drive/spot_check_report.json — run `montage-forge drive spot-check`")
    else:
        sc = C.load_json(sc_path)
        if sc.get("all_passed") is not True:
            errors.append("drive/spot_check_report.json has all_passed != true")
        if sc.get("locked_tsv_sha256") != C.sha256_file(drive_dir / "LOCKED.tsv"):
            errors.append("drive/spot_check_report.json is stale (locked_tsv_sha256 mismatch)")
        if sc.get("runtime_profile_sha256") != C.sha256_file(drive_dir / "runtime_profile.json"):
            errors.append("drive/spot_check_report.json is stale (runtime_profile_sha256 mismatch)")

    # 5. Full anomaly_rate (including 5C view_drop) -> [HITL STOP #2] if RED (> 15%)
    stats = C.compute_anomaly_stats(app_dir, include_view_drop=True)
    waiver5_rel = "drive/anomaly_waiver_gate5.json"
    if stats["band"] == "red":
        wp = app_dir / waiver5_rel
        if not wp.is_file():
            errors.append(
                f"[HITL STOP #2] Full anomaly_rate={stats['anomaly_rate']:.2%} (>15% RED) requires human-signed {waiver5_rel}"
            )
        else:
            w = C.load_json(wp)
            ab = str(w.get("approved_by") or "").strip()
            if str(w.get("stage") or "").strip() not in ("5", "gate5"):
                errors.append(f"{waiver5_rel} stage must be '5' (got {w.get('stage')!r})")
            if not str(w.get("reason") or "").strip():
                errors.append(f"{waiver5_rel} requires a non-empty reason")
            if w.get("excluded_unique_sha256") != stats["excluded_unique_sha256"]:
                errors.append(f"{waiver5_rel} excluded_unique_sha256 does not match current full exclusions")
            if not ab or ab == "pending_approval" or ab == "-":
                errors.append(f"[HITL STOP #2] {waiver5_rel} requires human approved_by (got {ab!r})")

    # Required packed files
    for req in (
        "FREEZE.md",
        "MANIFEST.sha256",
        "view/VIEW_EVIDENCE.json",
        "taskbook/GIVEN_TASK.md",
        "taskbook/id_kit/REPLICA_VIEW.tsv",
        "taskbook/id_kit/SHA256SUMS",
    ):
        if not (app_dir / req).is_file():
            errors.append(f"Missing required Gate 5 artifact: {req}")

    if errors:
        return False, errors

    input_rels = [
        "gate_pass_4.json",
        "drive/LOCKED.tsv",
        "drive/spot_check_report.json",
        "view/VIEW_EVIDENCE.json",
        "taskbook/GIVEN_TASK.md",
        "taskbook/id_kit/REPLICA_VIEW.tsv",
        "taskbook/id_kit/SHA256SUMS",
        "FREEZE.md",
        "MANIFEST.sha256",
    ]
    absent_optional_inputs: list[str] = []
    for opt in ("drive/UNJUDGED.tsv", waiver5_rel):
        if (app_dir / opt).is_file():
            input_rels.append(opt)
        else:
            absent_optional_inputs.append(opt)
    for vp in C.list_demo_videos(app_dir):
        input_rels.append(vp.resolve().relative_to(app_dir.resolve()).as_posix())

    locked_rows = C.read_tsv(drive_dir / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])[1]
    extra = {
        "locked_tasks": len(locked_rows),
        "tool_gap_sha256": actual_tg_sha,
        "anomaly_rate": stats["anomaly_rate"],
        "judged_coverage": stats["judged_coverage"],
        "anomaly_band": stats["band"],
        "spot_check_passed": True,
        "absent_optional_inputs": absent_optional_inputs,
        "checks_rc": {"contract": 0, "audit": 0, "pack_audit": 0, "spot_check": 0},
    }
    GP.write_pass("5", app_dir, "PASS", input_rels, extra=extra)
    return True, []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C Gate 5 HMAC signer -> gate_pass_5.json")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)

    ok, errs = run_gate5(Path(args.app).resolve())
    if ok:
        print("[gate5] PASS")
        return 0
    for e in errs:
        print(f"[gate5] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
