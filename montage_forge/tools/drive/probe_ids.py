#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_ids.py — Stage 5A/5B idempotent original-site probe -> view/inventory_probe.json
(STAGE5_SCHEMAS.md §3.2 & STAGE.md §5A.2).

Supports both live CDP/UIA probing (`idloc.connect_backend` + `probe_element_ax`)
and offline `--from-json` idempotent merge.
"""
from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import stage5_common as C  # noqa: E402


def merge_probe_entries(app_dir: Path, new_entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out_path = app_dir / "view" / "inventory_probe.json"
    merged: dict[str, dict[str, Any]] = {}
    if out_path.is_file():
        old = C.load_json(out_path)
        if isinstance(old, dict) and isinstance(old.get("entries"), dict):
            merged.update(old["entries"])

    for lid, rec in new_entries.items():
        if not isinstance(rec, dict):
            continue
        role_src = rec.get("role_source", "idloc_ax")
        if role_src not in C.ROLE_SOURCES:
            raise ValueError(f"probe_ids: invalid role_source {role_src!r} for {lid}")
        merged[lid] = rec

    payload = {
        "schema_version": "stage5.inventory_probe.v1",
        "probed_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": dict(sorted(merged.items())),
    }
    C.atomic_write_json(out_path, payload)
    return payload


def probe_live(
    app_dir: Path,
    *,
    ids: list[str] | None = None,
    cdp_host: str | None = None,
    cdp_port: int | None = None,
    page_url: str | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    drive_dir = app_dir / "drive"
    profile = C.load_json(drive_dir / "runtime_profile.json")
    _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    _, orig_rows = C.read_tsv(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    orig_map = {r["id"]: r for r in orig_rows}

    id_by_id = {r["id"]: r for r in id_rows}
    if ids:
        target_ids = list(ids)
    else:
        target_ids = [
            r["id"] for r in id_rows
            if r.get("role") != "system" and r["id"] in orig_map
        ]

    backend = idloc.connect_backend(
        profile,
        target="orig",
        orig_map=orig_map,
        cdp_host=cdp_host,
        cdp_port=cdp_port,
        page_url=page_url,
    )
    probed: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    try:
        for lid in target_ids:
            try:
                refs = backend.resolve_elements(lid)
            except Exception:
                missing.append(lid)
                continue
            if not refs:
                missing.append(lid)
                continue
            if hasattr(backend, "probe_element_ax"):
                info = backend.probe_element_ax(refs[0])  # type: ignore[attr-defined]
            else:
                info = {"role": "", "role_source": "visual_fallback", "visible_text": "", "node_sig": ""}
            id_row = id_by_id.get(lid) or {}
            probed[lid] = {
                "origin": id_row.get("origin", ""),
                "page": id_row.get("page", ""),
                "role": info.get("role") or "",
                "role_source": info.get("role_source") or "idloc_ax",
                "visible_text": info.get("visible_text") or "",
                "node_sig": info.get("node_sig") or "",
                "match_count": len(refs),
                "positive_read": len(refs) > 0,
            }
    finally:
        if hasattr(backend, "close"):
            backend.close()  # type: ignore[attr-defined]
    return probed, missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5A/5B idempotent original-site probe -> view/inventory_probe.json")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--ids", nargs="*", default=[], help="Optional subset of logical IDs to probe")
    ap.add_argument("--attach", action="store_true", help="Attach to currently open interactive app state")
    ap.add_argument("--pre-step", default=None, help="Optional <demo_id>:<step> setup before probing")
    ap.add_argument("--cdp-host", default=None, help="Override CDP host")
    ap.add_argument("--cdp-port", type=int, default=None, help="Override CDP remote debugging port")
    ap.add_argument("--page-url", default=None, help="Optional CDP page URL substring filter")
    ap.add_argument("--from-json", default=None, help="Import probed entries from a JSON file (idempotent merge)")
    args = ap.parse_args(argv)

    app_dir = Path(args.app).resolve()
    if args.pre_step:
        print(
            "[probe-ids] --pre-step automatic replay is not implemented; navigate the original app "
            "to the target dialog/state manually, then re-run `montage-forge drive probe-ids --app . --ids ...` "
            "(or pass `--from-json <file>`).",
            file=sys.stderr,
        )
        return 2
    if args.from_json:
        raw = C.load_json(Path(args.from_json))
        entries = raw.get("entries", raw) if isinstance(raw, dict) else {}
        payload = merge_probe_entries(app_dir, entries)
        print(f"[probe-ids] merged {len(entries)} entries -> {app_dir / 'view' / 'inventory_probe.json'} (total={len(payload['entries'])})")
        return 0

    parsed_ids = [tok.strip() for raw in (args.ids or []) for tok in str(raw).split(",") if tok.strip()]
    try:
        probed, missing = probe_live(
            app_dir,
            ids=parsed_ids or None,
            cdp_host=args.cdp_host,
            cdp_port=args.cdp_port,
            page_url=args.page_url,
        )
    except Exception as exc:
        print(f"[probe-ids] FAIL: {exc}", file=sys.stderr)
        return 2

    payload = merge_probe_entries(app_dir, probed)
    print(
        f"[probe-ids] probed={len(probed)} not_visible={len(missing)} "
        f"-> {app_dir / 'view' / 'inventory_probe.json'} (total={len(payload['entries'])})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
