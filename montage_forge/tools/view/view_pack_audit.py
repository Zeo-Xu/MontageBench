#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_pack_audit.py — Stage 5C Read-Only Audit #3:
  1. Reference closure (Retained_Core ∪ Ancestors == published REPLICA_VIEW.tsv)
  2. Action VIEW_DROP downstream cascade & dual-sided exclusion counterexample self-check
  3. Strict `taskbook/` directory whitelist (`FORBIDDEN` on any extra file)
  4. `SHA256SUMS` integrity check
  5. Cross-dictionary anti-leak scan across `taskbook/` against `tasks/ledger.json`,
     `drive/ORIG_MAP.tsv`, and `drive/runtime_profile.json`
(REPLICA_VIEW.md §5 & §6).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "view")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import stage5_common as C  # noqa: E402
import view_build  # noqa: E402

TASKBOOK_WHITELIST: frozenset[str] = frozenset({
    "GIVEN_TASK.md",
    "id_kit/REPLICA_VIEW.tsv",
    "id_kit/SHA256SUMS",
})

_CSS_TOKEN_RE = re.compile(r"(?:[.#][A-Za-z_][A-Za-z0-9_-]{3,})")


def _task_ordered_steps(task: dict[str, Any] | None, pairs: list[tuple[str, str]]) -> list[str]:
    """Build canonical step timeline from task steps/clean_steps + assertion steps, with `final` last."""
    ordered: list[str] = []
    if isinstance(task, dict):
        raw_steps = task.get("steps") or task.get("clean_steps") or []
        for i, st in enumerate(raw_steps):
            raw_sid = (
                st["step_id"] if isinstance(st, dict) and st.get("step_id") is not None
                else st["id"] if isinstance(st, dict) and st.get("id") is not None
                else st.get("step") if isinstance(st, dict)
                else None
            )
            lbl = C._norm_step_label(raw_sid, f"step_{i + 1}")
            if lbl != "final" and lbl not in ordered:
                ordered.append(lbl)
    for st, _ in pairs:
        if st != "final" and st not in ordered:
            ordered.append(st)
    ordered.append("final")
    return ordered


def _step_order_index(step_id: str, ordered_steps: list[str]) -> int | None:
    if step_id in ordered_steps:
        return ordered_steps.index(step_id)
    return None


def _dual_sided_exclusion_check(
    heldout_assertions: dict[str, list[tuple[str, str]]],
    excluded_by_task: dict[str, set[str]],
    unjudged_rows: list[dict[str, str]],
) -> list[str]:
    """Verify dual-sided exclusion invariants (REPLICA_VIEW.md §5):
    (1) Mutating excluded exact_key does not change judged verdict.
    (2) Mutating any remaining judged exact_key flips verdict from PASS to FAIL.
    (3) 0 remaining judged assertions yields disposition == 'excluded_task' (never fake PASS).
    """
    errors: list[str] = []
    disp_by_task_key = {(r["task"], r["exact_key"]): r.get("disposition") for r in unjudged_rows}

    for tid, pairs in heldout_assertions.items():
        all_eks = [ek for _, ek in pairs]
        excl = excluded_by_task.get(tid, set())
        judged_eks = [ek for ek in all_eks if ek not in excl]

        def _score(sim_values: dict[str, Any], gt_values: dict[str, Any]) -> str:
            if not judged_eks:
                return "excluded_task"
            return "PASS" if all(sim_values[k] == gt_values[k] for k in judged_eks) else "FAIL"

        gt = {k: f"gt_{i}" for i, k in enumerate(all_eks)}
        base = dict(gt)

        # (1) Mutate all excluded keys -> verdict invariant
        mut_excl = dict(base)
        for k in excl:
            mut_excl[k] = "__TAMPERED_EXCLUDED__"
        if _score(mut_excl, gt) != _score(base, gt):
            errors.append(f"[{tid}] dual-sided check failed: mutating excluded keys changed verdict")

        # (2) Mutate each remaining judged key -> must flip PASS -> FAIL
        for k in judged_eks:
            mut_j = dict(base)
            mut_j[k] = "__TAMPERED_JUDGED__"
            if _score(mut_j, gt) != "FAIL":
                errors.append(f"[{tid}] dual-sided check failed: mutating judged key `{k}` did not flip to FAIL")

        # (3) 0 remaining judged assertions -> every UNJUDGED row for this task must be `excluded_task`
        if not judged_eks and all_eks:
            for k in excl:
                if (tid, k) in disp_by_task_key and disp_by_task_key[(tid, k)] != "excluded_task":
                    errors.append(
                        f"[{tid}] 0 remaining judged assertions, but UNJUDGED row `{k}` has "
                        f"disposition={disp_by_task_key[(tid, k)]!r} != 'excluded_task'"
                    )
    return errors


def _build_leak_dictionary(app_dir: Path) -> list[tuple[str, str]]:
    """Build cross-dictionary sensitive tokens from ledger, ORIG_MAP, and runtime_profile."""
    leaks: list[tuple[str, str]] = []
    trivial = {"true", "false", "none", "null", "button", "switch", "listitem", "textbox", "main", "final"}

    # 1. Held-out task IDs, args, and GT expectations from tasks/ledger.json
    def _walk_args(obj: Any) -> None:
        if isinstance(obj, str) and len(obj) >= 6 and obj.lower() not in trivial:
            leaks.append(("ledger.arg", obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk_args(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk_args(v)

    for t in C.load_ledger_tasks(app_dir):
        if not C.is_heldout_task(t):
            continue
        tid = str(t.get("id") or "")
        if len(tid) >= 3:
            leaks.append(("ledger.heldout_id", tid))
        _walk_args(t.get("args") or {})
        for st in (t.get("steps") or t.get("clean_steps") or []):
            if isinstance(st, dict):
                _walk_args(st.get("args") or {})
        for a in C.iter_task_assertions(t):
            exp = a.get("expected")
            if isinstance(exp, str) and len(exp) >= 6 and exp.lower() not in trivial:
                leaks.append(("ledger.gt", exp))

    # 2. Original-site locators & private selectors from drive/ORIG_MAP.tsv
    for r in C.read_tsv_if_exists(app_dir / "drive" / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"]):
        loc = r.get("locator", "").strip()
        if len(loc) >= 6:
            leaks.append(("orig_map.locator", loc))
        for field_name in ("locator", "state_rules"):
            raw_val = r.get(field_name, "")
            for tok in _CSS_TOKEN_RE.findall(raw_val):
                if len(tok) >= 5 and tok.lower() not in trivial:
                    leaks.append((f"orig_map.{field_name}_selector", tok))

    # 3. Sensitive runtime_profile fields (target_entry.orig URL/cmd/reset_hook, gesture_settle_ms, dialog_policy, task_overrides)
    prof_path = app_dir / "drive" / "runtime_profile.json"
    if prof_path.is_file():
        prof = C.load_json(prof_path)
        for key_name in ("gesture_settle_ms", "dialog_policy"):
            leaks.append(("runtime_profile.key", key_name))
        orig_entry = (prof.get("target_entry") or {}).get("orig") or {}
        for k in ("url", "reset_hook"):
            val = str(orig_entry.get(k) or "").strip()
            if len(val) >= 6:
                leaks.append((f"runtime_profile.orig.{k}", val))
        cmd_val = orig_entry.get("cmd")
        if isinstance(cmd_val, str):
            if len(cmd_val.strip()) >= 6:
                leaks.append(("runtime_profile.orig.cmd", cmd_val.strip()))
        elif isinstance(cmd_val, list):
            for item in cmd_val:
                if isinstance(item, str) and len(item) >= 6:
                    leaks.append(("runtime_profile.orig.cmd", item))

        def _walk_overrides(obj: Any) -> None:
            if isinstance(obj, str) and len(obj) >= 6 and obj.lower() not in trivial:
                leaks.append(("runtime_profile.task_overrides", obj))
            elif isinstance(obj, dict):
                for v in obj.values():
                    _walk_overrides(v)
            elif isinstance(obj, list):
                for v in obj:
                    _walk_overrides(v)

        _walk_overrides(prof.get("task_overrides") or {})

    return leaks


def audit_pack(app_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    taskbook_dir = app_dir / "taskbook"
    if not taskbook_dir.is_dir():
        return False, [f"Missing taskbook directory: {taskbook_dir}"]

    # 1. Strict whitelist check (FORBIDDEN on any extra file)
    found_files: set[str] = set()
    for p in sorted(taskbook_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(taskbook_dir).as_posix()
            found_files.add(rel)
            if rel not in TASKBOOK_WHITELIST:
                errors.append(f"FORBIDDEN file in taskbook/: `{rel}` (whitelist={sorted(TASKBOOK_WHITELIST)})")

    for req in sorted(TASKBOOK_WHITELIST):
        if req not in found_files:
            errors.append(f"Missing required deliverable file in taskbook/: `{req}`")

    # 2. SHA256SUMS verification
    sums_path = taskbook_dir / "id_kit" / "SHA256SUMS"
    pub_view = taskbook_dir / "id_kit" / "REPLICA_VIEW.tsv"
    if sums_path.is_file() and pub_view.is_file():
        expected_line = f"{C.sha256_file(pub_view)}  REPLICA_VIEW.tsv"
        actual_lines = [ln.strip() for ln in sums_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if actual_lines != [expected_line]:
            errors.append(f"taskbook/id_kit/SHA256SUMS mismatch: got {actual_lines}, expected [{expected_line!r}]")

    # 3. Reference closure vs REPLICA_VIEW.tsv
    if pub_view.is_file():
        try:
            expected_ids, _, _ = view_build.compute_final_view_ids(app_dir)
            _, pub_rows = C.read_tsv(pub_view, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
            actual_ids = sorted(r["id"] for r in pub_rows)
            if actual_ids != expected_ids:
                missing = sorted(set(expected_ids) - set(actual_ids))
                extra = sorted(set(actual_ids) - set(expected_ids))
                errors.append(f"Reference closure mismatch: missing={missing}, extra={extra}")
        except Exception as exc:
            errors.append(f"Reference closure error: {exc}")

    # 4. Action VIEW_DROP downstream cascade + read_only trace verification + dual-sided exclusion self-check
    heldout = C.frozen_heldout_assertions(app_dir)
    tasks_by_id = {str(t.get("id")): t for t in C.load_ledger_tasks(app_dir) if t.get("id")}
    unjudged_rows = C.read_tsv_if_exists(app_dir / "drive" / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
    dropped_rows = C.read_tsv_if_exists(app_dir / "drive" / "DROPPED.tsv", C.TSV_HEADERS["DROPPED.tsv"])
    locked_by_task = {
        r["task"]: r
        for r in C.read_tsv_if_exists(app_dir / "drive" / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])
    }

    excluded_by_task: dict[str, set[str]] = {}
    for r in dropped_rows:
        if r.get("status") == "active":
            tid = r["task"]
            if r.get("drop_class") == "POLICY_EXCLUDE" and r.get("exact_key") == "*":
                excluded_by_task.setdefault(tid, set()).update(ek for _, ek in heldout.get(tid, []))
            else:
                excluded_by_task.setdefault(tid, set()).add(r["exact_key"])
    for r in unjudged_rows:
        excluded_by_task.setdefault(r["task"], set()).add(r["exact_key"])

    for idx, r in enumerate(unjudged_rows, start=2):
        if r.get("source_kind") == "view_drop" and r.get("impact_kind") == "read_only":
            tid = r["task"]
            dropped_ids = {
                x.strip() for x in r.get("dropped_ids", "").split(",") if x.strip() and x.strip() != "-"
            }
            rid = (locked_by_task.get(tid) or {}).get("run_id_1", "").strip()
            tp = app_dir / "drive" / "runs" / rid / "idloc_trace.jsonl" if rid else None
            if dropped_ids and tp and tp.is_file():
                for line in tp.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    rec_ids = set(str(x) for x in (rec.get("ids") or []) if x)
                    if rec.get("id"):
                        rec_ids.add(str(rec["id"]))
                    hit_ids = rec_ids & dropped_ids
                    if not hit_ids:
                        continue
                    api_name = str(rec.get("api") or "")
                    meta = idloc.API_META.get(api_name)
                    rec_kind = str(rec.get("kind") or (meta.kind if meta else ""))
                    if rec_kind in ("gesture", "control", "reveal"):
                        errors.append(
                            f"UNJUDGED.tsv:{idx} [{tid}]: marked impact_kind=read_only, but trace invokes "
                            f"{rec_kind} `{api_name}` on dropped ID `{sorted(hit_ids)[0]}` (must be action_impacted)"
                        )
                        break

        if r.get("source_kind") == "view_drop" and r.get("impact_kind") == "action_impacted":
            tid = r["task"]
            trig_step = r.get("trigger_step", "").strip()
            trig_op = r.get("trigger_op_seq", "").strip()
            if not trig_step or trig_step == "-" or not trig_op.isdigit():
                errors.append(f"UNJUDGED.tsv:{idx} [{tid}]: action_impacted requires valid trigger_step & numeric trigger_op_seq")
                continue
            pairs = heldout.get(tid, [])
            ordered_steps = _task_ordered_steps(tasks_by_id.get(tid), pairs)
            trig_idx = _step_order_index(trig_step, ordered_steps)
            if trig_idx is None:
                errors.append(
                    f"UNJUDGED.tsv:{idx} [{tid}]: unknown trigger_step `{trig_step}` (expected one of {ordered_steps})"
                )
                continue
            for st, ek in pairs:
                st_idx = _step_order_index(st, ordered_steps)
                if st_idx is not None and st_idx >= trig_idx:
                    if ek not in excluded_by_task.get(tid, set()):
                        errors.append(
                            f"UNJUDGED.tsv:{idx} [{tid}]: action VIEW_DROP at `{trig_step}` leaves downstream assertion `{ek}` unexcluded"
                        )

    errors.extend(_dual_sided_exclusion_check(heldout, excluded_by_task, unjudged_rows))

    # 5. Cross-dictionary anti-leak scan across all taskbook/ files
    leaks = _build_leak_dictionary(app_dir)
    for rel in sorted(found_files & TASKBOOK_WHITELIST):
        if rel == "id_kit/SHA256SUMS":
            continue
        text = (taskbook_dir / rel).read_text(encoding="utf-8")
        text_lower = text.lower()
        # Ensure GIVEN_TASK.md does not embed REPLICA_VIEW.tsv header
        if rel == "GIVEN_TASK.md" and "id\trole\tvisible_name" in text:
            errors.append("taskbook/GIVEN_TASK.md must NOT embed a copy of REPLICA_VIEW.tsv")
        for src_label, token in leaks:
            if token.lower() in text_lower:
                errors.append(f"ANTI-LEAK [{src_label}] token `{token}` leaked into `taskbook/{rel}`")

    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C Read-Only Audit #3: closure, VIEW_DROP cascade, whitelist & anti-leak")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    ok, errs = audit_pack(Path(args.app).resolve())
    if ok:
        print("[view-pack-audit] PASS")
        return 0
    for e in errs:
        print(f"[view-pack-audit] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
