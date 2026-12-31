#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_contract.py — Stage 5C Read-Only Audit #1:
  - view_sha256 & sources_sha256 sync
  - 100% cells verified
  - closed 7 columns, valid ID syntax, closed ROLES (+ members evidence)
  - acyclic container links (no self-loop, no cycle, no deleted/system container)
  - canonical_key dual-ID rule (1 group + 1 single OK; 2 single BLOCKED)
  - 4-column identity collision check (role + visible_name + container_id + description)
  - demo_ref video existence, video_sha256, and 0 <= t1 <= t2 <= duration_s
(REPLICA_VIEW.md §2–§4).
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


def audit_view_contract(app_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    pub_path = app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv"
    ev_path = app_dir / "view" / "VIEW_EVIDENCE.json"
    if not pub_path.is_file():
        return False, [f"Missing published view: {pub_path}"]
    if not ev_path.is_file():
        return False, [f"Missing evidence sidecar: {ev_path}"]

    try:
        _, rows = C.read_tsv(pub_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    except Exception as exc:
        return False, [f"REPLICA_VIEW.tsv format error: {exc}"]

    ev = C.load_json(ev_path)
    actual_view_sha = C.sha256_file(pub_path)
    if ev.get("view_sha256") != actual_view_sha:
        errors.append("VIEW_EVIDENCE.json view_sha256 does not match taskbook/id_kit/REPLICA_VIEW.tsv")

    actual_sources = view_build.compute_sources_sha256(app_dir)
    rec_sources = ev.get("sources_sha256") or {}
    for k, v in actual_sources.items():
        if rec_sources.get(k) != v:
            errors.append(f"VIEW_EVIDENCE.json stale source sha for `{k}` (re-run `montage-forge view build` + `sync-evidence`)")

    ev_rows = ev.get("rows") or {}
    by_id: dict[str, dict[str, str]] = {}
    for idx, r in enumerate(rows, start=2):
        lid = r["id"]
        if not C.VISIBLE_ID_RE.fullmatch(lid):
            errors.append(f"REPLICA_VIEW.tsv:{idx}: invalid visible ID `{lid}` (must be <PREFIX>-<4 digits>)")
        if lid in by_id:
            errors.append(f"REPLICA_VIEW.tsv:{idx}: duplicate ID `{lid}`")
        by_id[lid] = r

    if set(by_id.keys()) != set(ev_rows.keys()):
        errors.append("Published REPLICA_VIEW.tsv row IDs do not match VIEW_EVIDENCE.json")

    id_table_rows = C.read_tsv_if_exists(app_dir / "drive" / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    system_ids = {r["id"] for r in id_table_rows if r.get("role") == "system"}

    # Track canonical_key & 4-column identity collisions
    ck_kinds: dict[tuple[str, str], list[tuple[str, str]]] = {}
    identity_seen: dict[tuple[str, str, str, str], str] = {}

    for idx, r in enumerate(rows, start=2):
        lid = r["id"]
        role = r["role"]
        vis_name = r["visible_name"]
        desc = r["description"]
        rep = r["repeat"]
        cont = r["container_id"]
        demo_ref = r["demo_ref"]

        if not C.is_valid_role_cell(role, allow_system=False):
            errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: role `{role}` not in closed ROLES vocabulary")
        if rep not in ("1", "[i]"):
            errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: repeat must be `1` or `[i]`, got `{rep}`")

        # Container validation + acyclicity
        if cont:
            if cont == lid:
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: self-referential container_id")
            elif cont in system_ids:
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: container_id `{cont}` is a system ID")
            elif cont not in by_id:
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: container_id `{cont}` not present in REPLICA_VIEW.tsv")
            else:
                seen = {lid}
                cur = cont
                while cur:
                    if cur in seen:
                        errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: cyclic container_id chain via `{cur}`")
                        break
                    seen.add(cur)
                    cur = by_id.get(cur, {}).get("container_id", "")

        # 4-column identity collision check (REPLICA_VIEW.md §3)
        id_tuple = (role, vis_name, cont, desc)
        if id_tuple in identity_seen:
            errors.append(
                f"REPLICA_VIEW.tsv:{idx} [{lid}]: 4-column identity collision with `{identity_seen[id_tuple]}` "
                f"(identical role/visible_name/container_id/description; differing demo_ref does not resolve collision)"
            )
        else:
            identity_seen[id_tuple] = lid

        # Evidence sidecar checks
        rev = ev_rows.get(lid)
        if not isinstance(rev, dict):
            errors.append(f"[{lid}]: missing row in VIEW_EVIDENCE.json")
            continue
        if rev.get("status") != "verified":
            errors.append(f"[{lid}]: VIEW_EVIDENCE row status={rev.get('status')!r} != 'verified'")
        cells = rev.get("cells") or {}
        for col in ("role", "visible_name", "description", "repeat", "container_id", "demo_ref"):
            cobj = cells.get(col) or {}
            if cobj.get("status") != "verified":
                errors.append(f"[{lid}].{col}: cell status={cobj.get('status')!r} != 'verified'")
            if str(cobj.get("value", "")) != str(r[col]):
                errors.append(f"[{lid}].{col}: evidence value mismatch with published TSV")

        role_cell = cells.get("role") or {}
        if role_cell.get("role_source") not in C.ROLE_SOURCES:
            errors.append(f"[{lid}].role: invalid role_source={role_cell.get('role_source')!r}")
        if "/" in role and not (role_cell.get("members") or []):
            errors.append(f"[{lid}].role: heterogeneous role `{role}` requires per-member evidence in cells.role.members")

        # Canonical key check (1 group + 1 single allowed; 2 single blocked)
        ck = rev.get("canonical_key") or {}
        node_sig = str(ck.get("node_sig", "")).strip()
        ck_kind = str(ck.get("kind", "")).strip()
        expected_ck_kind = "group" if rep == "[i]" else "single"
        if not node_sig:
            errors.append(f"[{lid}]: VIEW_EVIDENCE canonical_key.node_sig must be non-empty")
        if ck_kind != expected_ck_kind:
            errors.append(
                f"[{lid}]: VIEW_EVIDENCE canonical_key.kind={ck_kind!r} does not match repeat={rep!r} "
                f"(expected {expected_ck_kind!r})"
            )
        if node_sig:
            ck_key = (str(ck.get("page", "")), node_sig)
            ck_kinds.setdefault(ck_key, []).append((lid, ck_kind or expected_ck_kind))

        # Demo ref & time_chain checks
        parsed = C.parse_demo_ref(demo_ref)
        if not parsed:
            errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: invalid demo_ref `{demo_ref}`")
        else:
            d_id, t1, t2 = parsed
            vpath = C.resolve_demo_video(app_dir, d_id)
            if vpath is None:
                errors.append(f"[{lid}]: demo video `demos/{d_id}.mp4` (or `demos/final/{d_id}.mp4`) does not exist")
            else:
                tc = (cells.get("demo_ref") or {}).get("time_chain") or {}
                if tc.get("video_sha256") != C.sha256_file(vpath):
                    errors.append(f"[{lid}]: time_chain.video_sha256 mismatch for `{vpath.name}`")
                dur = tc.get("duration_s")
                if not isinstance(dur, (int, float)) or t1 < 0 or t2 > dur:
                    errors.append(f"[{lid}]: demo_ref `{demo_ref}` out of bounds [0, {dur}]")

    for ck_key, items in ck_kinds.items():
        if len(items) > 1:
            singles = [lid for lid, k in items if k == "single"]
            groups = [lid for lid, k in items if k == "group"]
            if len(singles) > 1 or len(groups) > 1 or len(items) > 2:
                errors.append(
                    f"Illegal canonical_key collision on {ck_key}: {items} "
                    f"(only `1 group + 1 single` dual-ID is permitted)"
                )

    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C Read-Only Audit #1: view-evidence contract check")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    ok, errs = audit_view_contract(Path(args.app).resolve())
    if ok:
        print("[view-contract] PASS")
        return 0
    for e in errs:
        print(f"[view-contract] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
