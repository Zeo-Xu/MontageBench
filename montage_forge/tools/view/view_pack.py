#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_pack.py — Stage 5C packager generating:
  - `taskbook/GIVEN_TASK.md` (6-item non-sensitive skeleton, NEVER embeds REPLICA_VIEW.tsv)
  - `taskbook/id_kit/SHA256SUMS` (relative to taskbook/id_kit/)
  - `FREEZE.md` (dual metrics: pass_rate & judged_coverage + anomaly band)
  - `MANIFEST.sha256` (workspace-relative frozen artifact digest manifest)
(REPLICA_VIEW.md §6 & STAGE.md §5C.5).
"""
from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402
import strict_rules  # noqa: E402


def render_given_task(profile: dict) -> str:
    app_id = str(profile.get("app_id") or "Application")
    platform = str(profile.get("platform") or "web")
    disp = profile.get("display") or {}
    w = disp.get("width", 1280)
    h = disp.get("height", 800)
    dpr = disp.get("device_scale_factor", 1.0)
    locale = str(profile.get("locale") or "en-US")
    plat_label = "Web" if platform == "web" else "Desktop"

    return (
        f"# {app_id} Replica Taskbook\n\n"
        f"1. **Goal and Inputs**: Rebuild the target application using only `demos/*.mp4`, and tag every visible control listed in "
        f"`id_kit/REPLICA_VIEW.tsv` with its matching logical ID. (`id_kit/REPLICA_VIEW.tsv` is the single source of truth; do not expect a copy inside this file.)\n"
        f"2. **Target Runtime Baseline**: Platform `{plat_label}`, standard viewport or window size `{w}x{h}` (`DPR={dpr}`), locale `{locale}`.\n"
        f"3. **Logical ID Tagging**: On Web, set `data-testid`; on Desktop, set `AutomationId`. "
        f"IDs use only `[A-Z0-9_-]`. When one element carries both a repeating group ID (`[i]`) and a dedicated single ID (`1`), "
        f"separate them with a space (for example, `APP-0002 APP-0003`).\n"
        f"4. **Accessibility and State Exposure**: Expose standard visibility and control states (`checked`, `selected`, `expanded`, `enabled`) "
        f"through standard ARIA or UIA attributes. Use standard closed W3C ARIA enums where applicable (for example, `aria-sort` in `{{ascending, descending, none}}`).\n"
        f"5. **Interaction Model**: Evaluation interacts with visible elements using real OS-level mouse, keyboard, and clipboard events, "
        f"and expects standard keyboard navigation (`Tab`, `Enter`, `Escape`, arrow keys).\n"
        f"6. **Delivery and Clean Reset**: Provide a launch command or URL for the replica, plus a clean-state reset command or hook "
        f"so each evaluation task can run independently from a fresh initial state.\n"
    )


def pack_deliverable(app_dir: Path) -> None:
    drive_dir = app_dir / "drive"
    taskbook_dir = app_dir / "taskbook"
    id_kit_dir = taskbook_dir / "id_kit"
    pub_view = id_kit_dir / "REPLICA_VIEW.tsv"
    if not pub_view.is_file():
        raise FileNotFoundError(f"Missing published view {pub_view}; run `montage-forge view sync-evidence --approve-reviewed` first")

    profile = C.load_json(drive_dir / "runtime_profile.json")

    # 1. Re-verify/generate STRICT_RULES.tsv if missing
    if not (drive_dir / "STRICT_RULES.tsv").is_file():
        strict_rules.generate_strict_rules(app_dir)

    # 2. Write taskbook/GIVEN_TASK.md (strictly non-sensitive baseline)
    C.atomic_write_text(taskbook_dir / "GIVEN_TASK.md", render_given_task(profile))

    # 3. Write taskbook/id_kit/SHA256SUMS (relative to taskbook/id_kit/)
    view_sha = C.sha256_file(pub_view)
    C.atomic_write_text(id_kit_dir / "SHA256SUMS", f"{view_sha}  REPLICA_VIEW.tsv\n")

    # 4. Write FREEZE.md with dual metrics & anomaly band
    stats = C.compute_anomaly_stats(app_dir, include_view_drop=True)
    locked_rows = C.read_tsv_if_exists(drive_dir / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])
    _, view_rows = C.read_tsv(pub_view, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    freeze_lines = [
        f"# Stage 5 Freeze Report — `{profile.get('app_id', app_dir.name)}`",
        "",
        f"- **Frozen At**: `{now}`",
        f"- **Locked Held-Out Tasks**: `{len(locked_rows)}`",
        f"- **Published View Rows (`taskbook/id_kit/REPLICA_VIEW.tsv`)**: `{len(view_rows)}`",
        f"- **Frozen Total Assertions**: `{stats['frozen_total_assertions']}`",
        f"- **Excluded Unique Assertions (`DROPPED ∪ UNJUDGED`)**: `{stats['excluded_unique']}`",
        f"- **Anomaly Rate**: `{stats['anomaly_rate']:.2%}` (`{stats['band'].upper()}`)",
        f"- **Judged Coverage (`judged / frozen_total_assertions`)**: `{stats['judged_coverage']:.2%}` (`{stats['judged']}/{stats['frozen_total_assertions']}`)",
        "- **Original-Site Reference Pass Rate (`pass_rate = passed / judged`)**: `100.00%` (dual-run locked baseline)",
        "",
        "## Deliverable Package Boundary (Strict Whitelist)",
        "- `demos/*.mp4`",
        "- `taskbook/GIVEN_TASK.md`",
        "- `taskbook/id_kit/REPLICA_VIEW.tsv`",
        "- `taskbook/id_kit/SHA256SUMS`",
        "",
    ]
    if stats["band"] != "green":
        freeze_lines.append("## Anomaly Breakdown (Yellow/Red Disclosure)")
        for item in stats["excluded_unique_keys"]:
            freeze_lines.append(f"- `{item}`")
        freeze_lines.append("")

    C.atomic_write_text(app_dir / "FREEZE.md", "\n".join(freeze_lines))

    # 5. Write MANIFEST.sha256 covering frozen Stage 5 workspace artifacts
    manifest_targets = [
        "drive/ID_TABLE.tsv",
        "drive/ORIG_MAP.tsv",
        "drive/GESTURES.tsv",
        "drive/runtime_profile.json",
        "drive/LOCKED.tsv",
        "drive/STRICT_RULES.tsv",
        "drive/nv_review_queue.json",
        "drive/spot_check_report.json",
        "drive/DROPPED.tsv",
        "drive/UNJUDGED.tsv",
        "drive/DEAD_PATHS.tsv",
        "drive/GT_FIX.tsv",
        "drive/PROJECTION_RULES.tsv",
        "drive/READ_REMAP.tsv",
        "drive/DA_WAIVERS.tsv",
        "drive/state_rules_evidence.json",
        "view/VIEW_EVIDENCE.json",
        "taskbook/GIVEN_TASK.md",
        "taskbook/id_kit/REPLICA_VIEW.tsv",
        "taskbook/id_kit/SHA256SUMS",
        "FREEZE.md",
    ]
    manifest_lines: list[str] = []
    for rel in sorted(manifest_targets):
        p = app_dir / rel
        if p.is_file():
            manifest_lines.append(f"{C.sha256_file(p)}  {rel}")
    C.atomic_write_text(app_dir / "MANIFEST.sha256", "\n".join(manifest_lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C packager -> GIVEN_TASK.md, SHA256SUMS, FREEZE.md, MANIFEST.sha256")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    app_dir = Path(args.app).resolve()
    try:
        pack_deliverable(app_dir)
    except Exception as exc:
        print(f"[view-pack] FAIL: {exc}", file=sys.stderr)
        return 2
    print(f"[view-pack] PASS -> taskbook/GIVEN_TASK.md, taskbook/id_kit/SHA256SUMS, FREEZE.md, MANIFEST.sha256")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
