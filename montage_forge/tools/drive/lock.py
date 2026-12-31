#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lock.py — Stage 5B dual-run reset + clock-shift locker -> drive/LOCKED.tsv
with built-in idloc-lint pre-check, ne non-degeneracy check, state_rules_evidence
collection, and per-task 7-slice SHA computation (DRIVER_PROTOCOL.md §6.1).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import comparators as CMPR  # noqa: E402
import da  # noqa: E402
import idloc_lint  # noqa: E402
import run as runner  # noqa: E402
import spot_check  # noqa: E402
import stage5_common as C  # noqa: E402


def _load_tier_config(app_dir: Path) -> dict[str, Any]:
    tcp = app_dir / "tier_config.json"
    if tcp.is_file():
        try:
            d = C.load_json(tcp)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _reads_equiv(app_dir: Path, r1: dict[str, Any], r2: dict[str, Any]) -> bool:
    """Compare two reads.json payloads using frozen tier_config, present_norm, and comparators.py."""
    if r1 == r2:
        return True
    if not isinstance(r1, dict) or not isinstance(r2, dict):
        return False
    s1, s2 = r1.get("snapshots"), r2.get("snapshots")
    if not isinstance(s1, dict) or not isinstance(s2, dict) or set(s1.keys()) != set(s2.keys()):
        return False
    tc = _load_tier_config(app_dir)
    decls = CMPR.FieldDecls(tc, app=str(app_dir))
    volatile = set(tc.get("volatile_fields") or ())
    page_field = tc.get("page_field") or "page"
    for sk in s1:
        sn1, sn2 = s1[sk], s2[sk]
        if sn1 == sn2:
            continue
        if not isinstance(sn1, dict) or not isinstance(sn2, dict):
            return False
        keys1 = {k for k in sn1 if k not in volatile and not str(k).startswith("_")}
        keys2 = {k for k in sn2 if k not in volatile and not str(k).startswith("_")}
        if keys1 != keys2:
            return False
        page = sn1.get(page_field)
        for k in keys1:
            if sn1[k] == sn2[k]:
                continue
            d = decls.lookup(k, page)
            try:
                if CMPR.compare5(sn2[k], "eq", sn1[k], d) is not CMPR.PASS:
                    return False
            except Exception:
                return False
    return True


def _lookup_field(snap: dict[str, Any], path: str) -> Any:
    cur: Any = snap
    for seg in path.split("/"):
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        elif isinstance(cur, list) and seg.isdigit() and int(seg) < len(cur):
            cur = cur[int(seg)]
        else:
            return None
    return cur


def _check_assertions_and_ne(
    app_dir: Path,
    task_id: str,
    reads: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Verify assertions against held-out GT (respecting DROPPED/UNJUDGED(tool_gap)/GT_FIX) + ne non-degeneracy."""
    errors: list[str] = []
    task_obj = next((t for t in C.load_ledger_tasks(app_dir) if str(t.get("id")) == task_id), None)
    if not task_obj:
        return True, []

    dropped_rows = C.read_tsv_if_exists(app_dir / "drive" / "DROPPED.tsv", C.TSV_HEADERS["DROPPED.tsv"])
    dropped: set[tuple[str, str]] = set()
    for r in dropped_rows:
        if r.get("status") != "active":
            continue
        if r.get("exact_key") == "*" and r.get("drop_class") != "POLICY_EXCLUDE":
            errors.append(
                f"[{r['task']}] DROPPED.tsv illegal wildcard `exact_key=*` with drop_class={r.get('drop_class')!r} "
                "(only POLICY_EXCLUDE allows `*`)"
            )
            continue
        dropped.add((r["task"], r["exact_key"]))
    unjudged_tg = {
        (r["task"], r["exact_key"])
        for r in C.read_tsv_if_exists(app_dir / "drive" / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
        if r.get("source_kind") == "tool_gap"
    }
    gt_fix = {
        (r["task"], r["exact_key"]): json.loads(r["new_gt_json"])
        for r in C.read_tsv_if_exists(app_dir / "drive" / "GT_FIX.tsv", C.TSV_HEADERS["GT_FIX.tsv"])
    }
    read_remap = {
        (r["task"], r["exact_key"]): r["visible_step"]
        for r in C.read_tsv_if_exists(app_dir / "drive" / "READ_REMAP.tsv", C.TSV_HEADERS["READ_REMAP.tsv"])
        if r.get("visible_step")
    }
    proj_rules: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    for r in C.read_tsv_if_exists(app_dir / "drive" / "PROJECTION_RULES.tsv", C.TSV_HEADERS["PROJECTION_RULES.tsv"]):
        try:
            proj_rules[(r["task"], r["exact_key"])] = (r["raw_visible_expr"], json.loads(r["enum_map_json"]))
        except Exception as exc:
            errors.append(f"[{r['task']}] invalid PROJECTION_RULES.tsv for `{r['exact_key']}`: {exc}")

    tc = _load_tier_config(app_dir)
    decls = CMPR.FieldDecls(tc, app=str(app_dir))
    page_field = tc.get("page_field") or "page"
    snaps = reads.get("snapshots") or {}
    for a in C.iter_task_assertions(task_obj):
        step = a["step"]
        path = a["path"]
        ek = a["exact_key"]
        if (task_id, ek) in dropped or (task_id, "*") in dropped or (task_id, ek) in unjudged_tg:
            continue
        eff_step = read_remap.get((task_id, ek), step)
        snap = snaps.get(eff_step) or {}
        read_errs = snap.get("_readErrors") or {}
        if (task_id, ek) in proj_rules:
            expr, emap = proj_rules[(task_id, ek)]
            raw_v = _lookup_field(snap, expr.replace(".", "/"))
            actual = emap.get(str(raw_v), raw_v) if raw_v is not None else None
        else:
            actual = _lookup_field(snap, path)
        op = a["op"]
        expected = gt_fix.get((task_id, ek), a["expected"])
        decl = decls.lookup(path, snap.get(page_field))
        cmp_op = {"exact_eq": "eq", "regex": "re"}.get(op, op)

        if op == "ne":
            # Mandatory non-degeneracy check (DRIVER_PROTOCOL.md §6.1)
            top_key = path.split("/", 1)[0]
            if actual is None or actual == "" or top_key in read_errs or path in read_errs:
                errors.append(f"[{task_id}] `ne` assertion `{ek}` degenerate (actual={actual!r}, readError={read_errs.get(top_key)})")
                continue
            if actual == expected:
                errors.append(f"[{task_id}] `ne` assertion `{ek}` failed: actual == forbidden {expected!r}")
        elif op == "exact_eq":
            if actual != expected:
                errors.append(f"[{task_id}] assertion `{ek}` mismatch: expected={expected!r}, actual={actual!r}")
        elif op == "eq":
            if actual != expected:
                try:
                    ok_eq = CMPR.compare5(actual, "eq", expected, decl) is CMPR.PASS
                except Exception:
                    ok_eq = False
                if not ok_eq:
                    errors.append(f"[{task_id}] assertion `{ek}` mismatch: expected={expected!r}, actual={actual!r}")
        elif op == "not_null":
            if actual is None or actual == "":
                errors.append(f"[{task_id}] `not_null` assertion `{ek}` failed: actual={actual!r}")
        elif op == "is_null":
            if actual is not None:
                errors.append(f"[{task_id}] `is_null` assertion `{ek}` failed: actual={actual!r}")
        elif op in ("contains", "not_contains", "in", "set_eq", "set", "multiset", "len_eq", "len_chars", "len_items", "len_lines", "prefix", "ge", "le"):
            try:
                ok_c = CMPR.compare5(actual, cmp_op, expected, decl) is CMPR.PASS
            except Exception:
                ok_c = False
            if not ok_c:
                errors.append(f"[{task_id}] `{op}` assertion `{ek}` failed: expected={expected!r}, actual={actual!r}")
        elif op in ("gt", "lt"):
            try:
                av, ev = float(actual), float(expected)
                ok_num = (av > ev) if op == "gt" else (av < ev)
            except Exception:
                ok_num = False
            if not ok_num:
                errors.append(f"[{task_id}] `{op}` assertion `{ek}` failed: actual={actual!r}, expected={expected!r}")
        elif op in ("re", "regex"):
            import re as _re

            if not isinstance(actual, str) or not _re.search(str(expected), actual):
                errors.append(f"[{task_id}] `{op}` assertion `{ek}` failed: pattern={expected!r}, actual={actual!r}")
        elif op == "unchanged":
            snap_keys = list(snaps.keys())
            prev_val = None
            if eff_step in snap_keys:
                idx = snap_keys.index(eff_step)
                if idx > 0:
                    prev_val = _lookup_field(snaps.get(snap_keys[idx - 1]) or {}, path)
            try:
                ok_u = CMPR.compare5(actual, "unchanged", None, decl, before=prev_val) is CMPR.PASS
            except Exception:
                ok_u = False
            if not ok_u:
                errors.append(f"[{task_id}] `unchanged` assertion `{ek}` failed: before={prev_val!r}, actual={actual!r}")
        elif op == "flip":
            if actual is None:
                errors.append(f"[{task_id}] `flip` assertion `{ek}` failed: actual is None")
            else:
                snap_keys = list(snaps.keys())
                if eff_step in snap_keys:
                    idx = snap_keys.index(eff_step)
                    prev_vals = []
                    for pk in snap_keys[:idx]:
                        psnap = snaps.get(pk) or {}
                        if (task_id, ek) in proj_rules:
                            expr, emap = proj_rules[(task_id, ek)]
                            raw_pv = _lookup_field(psnap, expr.replace(".", "/"))
                            pv = emap.get(str(raw_pv), raw_pv) if raw_pv is not None else None
                        else:
                            pv = _lookup_field(psnap, path)
                        if pv is not None:
                            prev_vals.append(pv)
                    if prev_vals and actual == prev_vals[-1]:
                        errors.append(
                            f"[{task_id}] `flip` assertion `{ek}` failed: value did not change from previous snapshot ({actual!r})"
                        )
        else:
            errors.append(f"[{task_id}] unsupported assertion comparator `{op}` on `{ek}`")

    return (len(errors) == 0), errors


def _update_state_rules_evidence(app_dir: Path, orig_rows: list[dict[str, str]], run_id: str, trace_records: list[dict[str, Any]], reads: dict[str, Any]) -> None:
    """Update drive/state_rules_evidence.json for IDs declaring state_rules in ORIG_MAP.tsv."""
    rules_rows = [r for r in orig_rows if r.get("state_rules", "").strip()]
    if not rules_rows:
        return
    ev_path = app_dir / "drive" / "state_rules_evidence.json"
    entries: dict[str, Any] = {}
    if ev_path.is_file():
        old = C.load_json(ev_path)
        if isinstance(old, dict) and isinstance(old.get("entries"), dict):
            entries.update(old["entries"])

    state_api_map = {
        "is_checked": "checked",
        "is_selected": "selected",
        "is_expanded": "expanded",
        "is_enabled": "enabled",
        "read_enum": "enum",
    }
    by_id = {r["id"]: r for r in rules_rows}
    for rec in trace_records:
        lid = rec.get("id")
        api = str(rec.get("api") or "")
        if lid in by_id and api in state_api_map:
            sk = state_api_map[api]
            key = f"{lid}::{sk}"
            row = by_id[lid]
            new_sha = C.single_orig_map_row_sha(row)
            entry = entries.get(key)
            if entry is None or entry.get("rule_sha") != new_sha:
                # Reset stale observations whenever the ORIG_MAP.tsv rule changes
                entry = {
                    "state_kind": sk,
                    "rule_sha": new_sha,
                    "observed": {},
                }
                entries[key] = entry
            ref = f"runs/{run_id}#op{rec.get('op_seq', 0)}"
            # Record exact observed state value directly from idloc trace record
            sv = rec.get("state_val")
            obs_label: str | None = None
            if sk == "enum" and isinstance(sv, str) and sv:
                obs_label = sv
            elif sk != "enum" and isinstance(sv, bool):
                obs_label = "true" if sv else "false"
            if obs_label is not None:
                lst = entry["observed"].setdefault(obs_label, [])
                if ref not in lst:
                    lst.append(ref)

    C.atomic_write_json(ev_path, {"schema_version": "stage5.state_rules_evidence.v1", "entries": dict(sorted(entries.items()))})


def _run_reset_hook(app_dir: Path, profile: dict[str, Any], *, clock_shift_sec: int) -> None:
    orig_entry = (profile.get("target_entry") or {}).get("orig") or {}
    hook = orig_entry.get("reset_hook")
    if not hook:
        return
    env = dict(os.environ)
    env["STAGE5_CLOCK_SHIFT_SEC"] = str(int(clock_shift_sec))
    if isinstance(hook, str):
        proc = subprocess.run(hook, shell=True, cwd=str(app_dir), env=env, capture_output=True, text=True, timeout=120)
    else:
        proc = subprocess.run(list(hook), cwd=str(app_dir), env=env, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"orig.reset_hook failed (rc={proc.returncode}): {proc.stderr.strip()}")


def lock_task(
    app_dir: Path,
    task_id: str,
    *,
    idloc_dir: Path,
    mock_fixture: Path | None = None,
    cdp_host: str | None = None,
    cdp_port: int | None = None,
    page_url: str | None = None,
) -> tuple[bool, list[str]]:
    # Built-in pre-check #1: idloc-lint (including CORE.sha256)
    lint_ok, lint_errs = idloc_lint.lint_idloc_tree(idloc_dir, app_dir=app_dir)
    if not lint_ok:
        return False, [f"idloc-lint pre-check failed: {e}" for e in lint_errs]

    # Built-in pre-check #2: da.py static audit
    da_ok, da_findings = da.run_da(app_dir, task_id=task_id, post_lock=False)
    if not da_ok:
        return False, [f"da [{f.rule_id}] {f.file}:{f.line}: {f.message}" for f in da_findings]

    profile = C.load_json(app_dir / "drive" / "runtime_profile.json")
    fixture_data = C.load_json(mock_fixture) if mock_fixture else None
    backend1 = runner.MockFixtureBackend(fixture_data) if fixture_data is not None else None
    backend2 = runner.MockFixtureBackend(fixture_data) if fixture_data is not None else None

    if fixture_data is None:
        try:
            _run_reset_hook(app_dir, profile, clock_shift_sec=0)
        except Exception as exc:
            return False, [f"Pre-Run-1 reset_hook failed: {exc}"]

    rc1, dir1, meta1 = runner.execute_task(
        app_dir, task_id, target="orig", backend=backend1,
        cdp_host=cdp_host, cdp_port=cdp_port, page_url=page_url, clock_shift_sec=0,
    )

    if fixture_data is None:
        try:
            _run_reset_hook(app_dir, profile, clock_shift_sec=86400)
        except Exception as exc:
            return False, [f"Pre-Run-2 (+86400s) reset_hook failed: {exc}"]

    rc2, dir2, meta2 = runner.execute_task(
        app_dir, task_id, target="orig", backend=backend2,
        cdp_host=cdp_host, cdp_port=cdp_port, page_url=page_url, clock_shift_sec=86400,
    )
    if rc1 != 0 or rc2 != 0:
        return False, [f"Dual-run execution failed: run1={meta1.get('error')}, run2={meta2.get('error')}"]

    reads1 = C.load_json(dir1 / "reads.json")
    reads2 = C.load_json(dir2 / "reads.json")
    if not _reads_equiv(app_dir, reads1, reads2):
        return False, [f"Run 1 != Run 2 reads mismatch (retained runs: {dir1.name}, {dir2.name})"]
    if meta1["path_sig"] != meta2["path_sig"]:
        return False, [f"Run 1 != Run 2 path_sig mismatch (retained runs: {dir1.name}, {dir2.name})"]

    ok_gt, gt_errs = _check_assertions_and_ne(app_dir, task_id, reads1)
    if not ok_gt:
        return False, [f"{e} (retained runs: {dir1.name}, {dir2.name})" for e in gt_errs]

    # Compute per-task 7-slice SHAs and upsert into drive/LOCKED.tsv
    drive_dir = app_dir / "drive"
    _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    _, orig_rows = C.read_tsv(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    _, gest_rows = C.read_tsv(drive_dir / "GESTURES.tsv", C.TSV_HEADERS["GESTURES.tsv"])
    profile = C.load_json(drive_dir / "runtime_profile.json")
    tf = drive_dir / "drivers" / "tasks" / f"{task_id}.py"

    trace_records = [
        json.loads(line)
        for line in (dir1 / "idloc_trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    _update_state_rules_evidence(app_dir, orig_rows, dir1.name, trace_records, reads1)

    row_stub = {"task": task_id, "run_id_1": dir1.name, "run_id_2": dir2.name}
    deps, consumed_ids, consumed_gests, called_exts = spot_check._consumed_from_task_and_trace(
        app_dir,
        tf,
        row_stub,
        {r["id"]: r for r in id_rows},
        {r["id"]: r for r in orig_rows},
        {r["gesture_class"] for r in gest_rows},
        str(profile.get("platform", "web")),
    )

    locked_path = drive_dir / "LOCKED.tsv"
    existing = C.read_tsv_if_exists(locked_path, C.TSV_HEADERS["LOCKED.tsv"])
    prev_ver = 0
    kept = []
    for r in existing:
        if r["task"] == task_id:
            try:
                prev_ver = int(r["ver"])
            except ValueError:
                prev_ver = 0
        else:
            kept.append(r)

    new_row = {
        "task": task_id,
        "ver": str(prev_ver + 1),
        "script_sha": C.sha256_file(tf),
        "deps_sha": da.compute_deps_sha(app_dir, deps),
        "idloc_pin": C.idloc_pin_for_task(idloc_dir, called_exts),
        "orig_map_sha": C.orig_map_slice_sha(orig_rows, consumed_ids),
        "id_table_sha": C.id_table_slice_sha(id_rows, consumed_ids),
        "gestures_sha": C.gestures_slice_sha(gest_rows, consumed_gests),
        "runtime_profile_sha": C.runtime_profile_slice_sha(profile, task_id),
        "orig_path_sig": meta1["path_sig"],
        "run_id_1": dir1.name,
        "run_id_2": dir2.name,
        "locked_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    kept.append(new_row)
    kept.sort(key=lambda r: r["task"])
    C.write_tsv_atomic(locked_path, C.TSV_HEADERS["LOCKED.tsv"], kept)
    return True, []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5B dual-run reset + clock-shift locker -> drive/LOCKED.tsv")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--task", required=True, help="Task ID to lock")
    ap.add_argument("--idloc-dir", default=str(TOOLS_DIR / "idloc"), help="Path to tools/idloc")
    ap.add_argument("--cdp-host", default=None, help="Override CDP host")
    ap.add_argument("--cdp-port", type=int, default=None, help="Override CDP port")
    ap.add_argument("--page-url", default=None, help="Optional CDP page URL filter")
    ap.add_argument("--mock-fixture", default=None, help="Offline JSON fixture backend for testing")
    args = ap.parse_args(argv)

    ok, errs = lock_task(
        Path(args.app).resolve(),
        args.task,
        idloc_dir=Path(args.idloc_dir).resolve(),
        mock_fixture=Path(args.mock_fixture).resolve() if args.mock_fixture else None,
        cdp_host=args.cdp_host,
        cdp_port=args.cdp_port,
        page_url=args.page_url,
    )
    if ok:
        print(f"[lock] LOCKED task={args.task} -> drive/LOCKED.tsv")
        return 0
    for e in errs:
        print(f"[lock] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
