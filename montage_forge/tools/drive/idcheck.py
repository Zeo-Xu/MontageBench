#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""idcheck.py — Evaluator-only read-only replica ID smoke check.
NEVER shipped inside `taskbook/` (REPLICA_VIEW.md §6).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import stage5_common as C  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evaluator-only read-only replica ID smoke check (NEVER ship in taskbook/)")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--target", choices=("replica",), default="replica")
    ap.add_argument("--target-config", default=None, help="Replica entry JSON")
    ap.add_argument("--cdp-host", default=None, help="Override CDP host")
    ap.add_argument("--cdp-port", type=int, default=None, help="Override CDP port")
    ap.add_argument("--page-url", default=None, help="Optional CDP page URL filter")
    ap.add_argument("--observed-ids", default=None, help="Optional JSON list of observed data-testid/AutomationId tokens")
    args = ap.parse_args(argv)

    app_dir = Path(args.app).resolve()
    view_path = app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv"
    if not view_path.is_file():
        print(f"[idcheck] FAIL: missing {view_path}", file=sys.stderr)
        return 2
    _, rows = C.read_tsv(view_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    expected_ids = [r["id"] for r in rows]

    if args.observed_ids:
        obs = set(C.load_json(Path(args.observed_ids)))
        missing = sorted(set(expected_ids) - obs)
        if missing:
            print(f"[idcheck] WARN: {len(missing)} view IDs not observed on initial screen: {missing[:10]}")
            return 1
        print(f"[idcheck] PASS: all {len(expected_ids)} view IDs observed")
        return 0

    profile_path = app_dir / "drive" / "runtime_profile.json"
    if not profile_path.is_file():
        print(f"[idcheck] Loaded {len(expected_ids)} view IDs from {view_path}; missing runtime_profile.json for live check.")
        return 0

    profile = C.load_json(profile_path)
    target_cfg = C.load_json(Path(args.target_config)) if args.target_config else None
    backend = idloc.connect_backend(
        profile,
        target="replica",
        target_config=target_cfg,
        cdp_host=args.cdp_host,
        cdp_port=args.cdp_port,
        page_url=args.page_url,
    )
    found = 0
    missing: list[str] = []
    try:
        for lid in expected_ids:
            refs = backend.resolve_elements(lid)
            if refs:
                found += 1
            else:
                missing.append(lid)
    except Exception as exc:
        print(f"[idcheck] FAIL: live replica connection failed: {exc}", file=sys.stderr)
        return 2
    finally:
        if hasattr(backend, "close"):
            backend.close()  # type: ignore[attr-defined]

    print(f"[idcheck] live replica scan: visible={found}/{len(expected_ids)}, not_on_initial_screen={len(missing)}")
    return 0 if found > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
