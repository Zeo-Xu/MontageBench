#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""api_index.py — Auto-generates standards/IDLOC_API.md from idloc.API_META
excluding entries registered in tools/idloc/DEPRECATED.json (IDLOC_STANDARD.md §4-5).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
SKILL_ROOT = TOOLS_DIR.parent
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import stage5_common as C  # noqa: E402

KIND_ORDER = (
    ("locate", "Locate & Relations (`locate`)"),
    ("reveal", "Controlled Reveal (`reveal`, bounded via `kernel.bounded_iterate`)"),
    ("gesture", "Physical Gestures & Canvas (`gesture`, checked against `GESTURES.tsv`)"),
    ("control", "Standard Control Setters (`control`)"),
    ("read", "Visible Readers & Geometry (`read`, raw on-screen output only)"),
    ("web_geometry", "Optional Web Vector/SVG Geometry (`web_geometry`, Web/CDP only)"),
    ("wait", "Synchronization & Quiescence (`wait`)"),
    ("system", "OS / System Channels (`system`, requires `role=system` `sys_id`)"),
    ("util", "Tracing & Utilities (`util`)"),
)


def render_api_markdown() -> str:
    deprecated = idloc.load_deprecated()
    metas = [m for name, m in idloc.API_META.items() if name not in deprecated]
    lines: list[str] = [
        "# `idloc` Public API Quick-Reference (`IDLOC_API.md`)",
        "",
        f"> **Auto-generated** by `montage-forge drive api-index` from `tools/idloc` (`VERSION={idloc.VERSION}`). Do NOT edit manually.",
        f"> Active public APIs: **{len(metas)}** (hidden deprecated aliases: **{len(deprecated)}**).",
        "> All drivers MUST invoke these exclusively via `ctx.idloc.<fn>(...)`.",
        "",
    ]

    for kind, heading in KIND_ORDER:
        group = sorted((m for m in metas if m.kind == kind), key=lambda m: (m.tier != "core", m.name))
        if not group:
            continue
        lines.append(f"## {heading}")
        lines.append("")
        lines.append("| Function | Tier | Platforms | Gestures | Raises | Purpose |")
        lines.append("|---|---|---|---|---|---|")
        for m in group:
            plat = "+".join(m.platforms)
            gest = ", ".join(m.gesture_classes) if m.gesture_classes else "-"
            raises = ", ".join(m.raises) if m.raises else "-"
            summary = m.summary.replace("|", "\\|")
            lines.append(f"| `{m.name}{m.signature}` | `{m.tier}` | `{plat}` | `{gest}` | `{raises}` | {summary} |")
        lines.append("")

    if deprecated:
        lines.append("## Deprecated Aliases (Hidden from New Drivers, Preserved for Historical Pins)")
        lines.append("")
        lines.append("| Deprecated Name | Replacement | Note |")
        lines.append("|---|---|---|")
        for name, info in sorted(deprecated.items()):
            rep = info.get("replacement", "-") if isinstance(info, dict) else str(info)
            note = info.get("note", "") if isinstance(info, dict) else ""
            lines.append(f"| `{name}` | `{rep}` | {note} |")
        lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Auto-generate standards/IDLOC_API.md from idloc.API_META")
    ap.add_argument(
        "--out",
        default=str(SKILL_ROOT / "standards" / "IDLOC_API.md"),
        help="Output markdown path (default: <skill>/standards/IDLOC_API.md)",
    )
    args = ap.parse_args(argv)
    md = render_api_markdown()
    out_path = Path(args.out)
    C.atomic_write_text(out_path, md)
    print(f"[api-index] wrote {out_path} ({len(idloc.API_META)} total registered APIs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
