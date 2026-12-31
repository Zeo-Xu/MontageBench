#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage5_gate4.py — Stage 5B Gate 4 HMAC signer (STAGE.md §5B.5 & STAGE5_SCHEMAS.md §3.5).

Checks before signing `gate_pass_4.json`:
  1. Built-in `idloc-lint` (including CORE.sha256 byte-for-byte zero modification).
  2. Built-in `da --all --post-lock` + `dead_paths.verify_dead_paths`.
  3. All planned held-out tasks (`src == "heldout"`) are either locked in `drive/LOCKED.tsv` or approved `POLICY_EXCLUDE`.
  4. `drive/nv_review_queue.json` exists and 100% items are resolved (none `pending`).
  5. `drive/state_rules_evidence.json` covers every `ORIG_MAP.tsv` row with `state_rules` & matching `rule_sha`.
  6. `[HITL STOP #1]` zero `pending_approval` in `GT_FIX.tsv`, `DROPPED.tsv(A1/POLICY_EXCLUDE)`, `DA_WAIVERS.tsv`.
  7. 5B `anomaly_rate` (`include_view_drop=False`): if > 15% red band, requires signed `drive/anomaly_waiver_gate4.json`.
  8. Anchors `UNJUDGED.tsv` ONLY via `extra.tool_gap_sha256` (does NOT lock whole UNJUDGED.tsv so 5C VIEW_DROP won't break Gate 4).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

GATES_DIR = Path(__file__).resolve().parent
TOOLS_DIR = GATES_DIR.parent
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive"), str(GATES_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import da  # noqa: E402
import dead_paths  # noqa: E402
import idloc  # noqa: E402
import idloc_lint  # noqa: E402
import spot_check  # noqa: E402
import stage5_common as C  # noqa: E402
import stage5_gate_pass as GP  # noqa: E402


def _check_hitl1_pending(app_dir: Path) -> list[str]:
    errs: list[str] = []
    drive_dir = app_dir / "drive"

    for idx, r in enumerate(C.read_tsv_if_exists(drive_dir / "GT_FIX.tsv", C.TSV_HEADERS["GT_FIX.tsv"]), start=2):
        ab = r.get("approved_by", "").strip()
        if not ab or ab == "pending_approval" or ab == "-":
            errs.append(f"[HITL STOP #1] drive/GT_FIX.tsv:{idx} requires human approved_by (got {ab!r})")

    for idx, r in enumerate(C.read_tsv_if_exists(drive_dir / "DROPPED.tsv", C.TSV_HEADERS["DROPPED.tsv"]), start=2):
        if r.get("status") == "active":
            dc = r.get("drop_class")
            ek = r.get("exact_key", "").strip()
            if ek == "*" and dc != "POLICY_EXCLUDE":
                errs.append(
                    f"[DROPPED.tsv:{idx}] exact_key='*' is only allowed for drop_class='POLICY_EXCLUDE' (got {dc!r})"
                )
            if dc in ("A1", "POLICY_EXCLUDE"):
                ab = r.get("approved_by", "").strip()
                if not ab or ab == "pending_approval" or ab == "-":
                    errs.append(
                        f"[HITL STOP #1] drive/DROPPED.tsv:{idx} ({dc}) requires human approved_by (got {ab!r})"
                    )

    for idx, r in enumerate(C.read_tsv_if_exists(drive_dir / "DA_WAIVERS.tsv", C.TSV_HEADERS["DA_WAIVERS.tsv"]), start=2):
        ab = r.get("approved_by", "").strip()
        if not ab or ab == "pending_approval" or ab == "-":
            errs.append(f"[HITL STOP #1] drive/DA_WAIVERS.tsv:{idx} requires human approved_by (got {ab!r})")

    return errs


def _check_state_rules_evidence(app_dir: Path) -> list[str]:
    errs: list[str] = []
    drive_dir = app_dir / "drive"
    orig_rows = C.read_tsv_if_exists(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    needed = [r for r in orig_rows if r.get("state_rules", "").strip()]
    if not needed:
        return errs

    ev_path = drive_dir / "state_rules_evidence.json"
    if not ev_path.is_file():
        return ["Missing drive/state_rules_evidence.json for ORIG_MAP.tsv state_rules"]

    entries = (C.load_json(ev_path).get("entries") or {})
    for r in needed:
        lid = r["id"]
        expected_sha = C.single_orig_map_row_sha(r)
        try:
            parsed = idloc.locator_dsl.parse_state_rules(r["state_rules"])
        except Exception as exc:
            errs.append(f"ORIG_MAP.tsv `{lid}` invalid state_rules: {exc}")
            continue
        state_kinds = list(parsed.binary.keys())
        if parsed.enum_branches:
            state_kinds.append("enum")
        for sk in state_kinds:
            key = f"{lid}::{sk}"
            ev = entries.get(key)
            if not isinstance(ev, dict):
                errs.append(f"state_rules_evidence.json missing `{key}`")
                continue
            if ev.get("rule_sha") != expected_sha:
                errs.append(f"state_rules_evidence.json `{key}` rule_sha mismatch (stale evidence)")
            obs = ev.get("observed") or {}
            if sk == "enum":
                if not obs or not any(bool(v) for v in obs.values()):
                    errs.append(f"state_rules_evidence.json `{key}` (::enum) lacks observed tier evidence")
            else:
                if not obs.get("true") or not obs.get("false"):
                    errs.append(f"state_rules_evidence.json `{key}` requires both true and false observed evidence (>=1 each)")
    return errs


def run_gate4(app_dir: Path, *, idloc_dir: Path, standalone: bool = False) -> tuple[bool, list[str]]:
    errors: list[str] = []
    drive_dir = app_dir / "drive"

    # 0. Verify upstream gate_pass_{1,1b,2,3}.json if present (full Stages 00-50 workspace)
    if not standalone:
        present_up = [g for g in ("1", "1b", "2", "3") if (app_dir / f"gate_pass_{g}.json").is_file()]
        if present_up:
            for g in ("1", "1b", "2", "3"):
                ok_g, msg_g = GP.verify(g, app_dir)
                if not ok_g:
                    errors.append(f"[upstream gate_pass_{g}] {msg_g}")

    # Required files
    req_files = [
        "drive/ID_TABLE.tsv",
        "drive/ORIG_MAP.tsv",
        "drive/GESTURES.tsv",
        "drive/LOCKED.tsv",
        "drive/STRICT_RULES.tsv",
        "drive/runtime_profile.json",
        "drive/nv_review_queue.json",
        "tasks/ledger.json",
    ]
    for rel in req_files:
        if not (app_dir / rel).is_file():
            errors.append(f"Missing required Gate 4 input: {rel}")
    if errors:
        return False, errors

    # 1. Built-in idloc-lint (including CORE.sha256)
    lint_ok, lint_errs = idloc_lint.lint_idloc_tree(idloc_dir, app_dir=app_dir)
    if not lint_ok:
        errors.extend(f"[idloc-lint] {e}" for e in lint_errs)

    # 2. Built-in da --all --post-lock
    da_ok, da_findings = da.run_da(app_dir, task_id=None, post_lock=True)
    if not da_ok:
        errors.extend(f"[da/{f.rule_id}] {f.file}:{f.line}: {f.message}" for f in da_findings)

    # 2b. Verify all 7 per-task slice SHAs in drive/LOCKED.tsv against live files
    l1_ok, l1_errs = spot_check.verify_layer1_slices(app_dir, idloc_dir)
    if not l1_ok:
        errors.extend(f"[locked-slices] {e}" for e in l1_errs)

    # 3. Dead paths cleared
    dp_ok, dp_errs = dead_paths.verify_dead_paths(app_dir)
    if not dp_ok:
        errors.extend(f"[dead-paths] {e}" for e in dp_errs)

    # 4. All planned held-out tasks locked or POLICY_EXCLUDE
    heldout = C.frozen_heldout_assertions(app_dir)
    locked_tasks = {r["task"] for r in C.read_tsv(drive_dir / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])[1]}
    policy_excl = {
        r["task"]
        for r in C.read_tsv_if_exists(drive_dir / "DROPPED.tsv", C.TSV_HEADERS["DROPPED.tsv"])
        if r.get("status") == "active" and r.get("drop_class") == "POLICY_EXCLUDE" and r.get("exact_key") == "*"
    }
    missing_tasks = sorted(set(heldout.keys()) - (locked_tasks | policy_excl))
    if missing_tasks:
        errors.append(f"Unlocked held-out tasks missing from LOCKED.tsv / POLICY_EXCLUDE: {missing_tasks}")

    # 5. nv_review_queue 100% resolved
    nv_q = C.load_json(drive_dir / "nv_review_queue.json")
    pending_nv = [it for it in (nv_q.get("items") or []) if it.get("disposition") == "pending"]
    if pending_nv:
        errors.append(f"drive/nv_review_queue.json has {len(pending_nv)} unresolved `pending` items")

    # 6. state_rules_evidence coverage
    errors.extend(_check_state_rules_evidence(app_dir))

    # 7. [HITL STOP #1] pending_approval hard block
    errors.extend(_check_hitl1_pending(app_dir))

    # 8. 5B anomaly_rate (tool_gap + DROPPED only; exclude 5C view_drop)
    stats = C.compute_anomaly_stats(app_dir, include_view_drop=False)
    waiver4_rel = "drive/anomaly_waiver_gate4.json"
    if stats["band"] == "red":
        wp = app_dir / waiver4_rel
        if not wp.is_file():
            errors.append(
                f"[HITL STOP #1] 5B anomaly_rate={stats['anomaly_rate']:.2%} (>15% RED) requires human-signed {waiver4_rel}"
            )
        else:
            w = C.load_json(wp)
            ab = str(w.get("approved_by") or "").strip()
            if str(w.get("stage") or "").strip() not in ("4", "gate4"):
                errors.append(f"{waiver4_rel} stage must be '4' (got {w.get('stage')!r})")
            if not str(w.get("reason") or "").strip():
                errors.append(f"{waiver4_rel} requires a non-empty reason")
            if w.get("excluded_unique_sha256") != stats["excluded_unique_sha256"]:
                errors.append(f"{waiver4_rel} excluded_unique_sha256 does not match current 5B exclusions")
            if not ab or ab == "pending_approval" or ab == "-":
                errors.append(f"[HITL STOP #1] {waiver4_rel} requires human approved_by (got {ab!r})")

    if errors:
        return False, errors

    # Build inputs list (NOTE: NEVER locks whole drive/UNJUDGED.tsv; anchors tool_gap slice in extra)
    input_rels = list(req_files)
    # Lock every locked task script and its static driver dependency closure
    for tid in sorted(locked_tasks):
        tf = drive_dir / "drivers" / "tasks" / f"{tid}.py"
        if tf.is_file():
            input_rels.append(tf.resolve().relative_to(app_dir.resolve()).as_posix())
            deps, _ = da.compute_task_deps_closure(app_dir, tf)
            for dep in deps:
                if dep.is_file():
                    input_rels.append(dep.resolve().relative_to(app_dir.resolve()).as_posix())
    opt_list = (
        "drive/DROPPED.tsv",
        "drive/DEAD_PATHS.tsv",
        "drive/GT_FIX.tsv",
        "drive/PROJECTION_RULES.tsv",
        "drive/READ_REMAP.tsv",
        "drive/DA_WAIVERS.tsv",
        "drive/state_rules_evidence.json",
        waiver4_rel,
    )
    absent_optional_inputs: list[str] = []
    for opt in opt_list:
        if (app_dir / opt).is_file():
            input_rels.append(opt)
        else:
            absent_optional_inputs.append(opt)

    unjudged_rows = C.read_tsv_if_exists(drive_dir / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
    tg_sha = C.tool_gap_slice_sha(unjudged_rows)

    extra = {
        "locked_tasks": len(locked_tasks),
        "tool_gap_sha256": tg_sha,
        "anomaly_rate": stats["anomaly_rate"],
        "judged_coverage": stats["judged_coverage"],
        "anomaly_band": stats["band"],
        "absent_optional_inputs": absent_optional_inputs,
        "checks_rc": {"idloc_lint": 0, "da": 0, "dead_paths": 0},
    }
    GP.write_pass("4", app_dir, "PASS", input_rels, extra=extra)
    return True, []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5B Gate 4 HMAC signer -> gate_pass_4.json")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--idloc-dir", default=str(TOOLS_DIR / "idloc"), help="Path to tools/idloc")
    ap.add_argument("--standalone", action="store_true", help="Skip verifying upstream gate_pass_{1,1b,2,3}.json")
    args = ap.parse_args(argv)

    ok, errs = run_gate4(Path(args.app).resolve(), idloc_dir=Path(args.idloc_dir).resolve(), standalone=args.standalone)
    if ok:
        print("[gate4] PASS")
        return 0
    for e in errs:
        print(f"[gate4] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
