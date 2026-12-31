#!/usr/bin/env python3
"""Render a MontageBench rebuilding brief (TASK.md) from TASK.template.md.

Works either by inspecting a packaged app directory (containing `videos/*.mp4`
and `view/REPLICA_VIEW.tsv` or `id_kit/REPLICA_VIEW.tsv`) or from explicit CLI
arguments, using only the Python standard library.

Examples:
  # Auto-fill from a packaged app directory (e.g., staging/webaim_contrast)
  python render_task_brief.py --app-dir ../../staging/webaim_contrast --platform web --out TASK.md

  # Explicit parameters for a new MontageForge desktop app
  python render_task_brief.py --platform desktop --clip-count 50 --clip-id-range "S0001…S0080" \
      --id-prefix APP --view-row-count 96 --out TASK.md
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

TEMPLATE_DEFAULT = Path(__file__).resolve().parent / "TASK.template.md"


def _inspect_app_dir(app_dir: Path) -> dict[str, str]:
    info: dict[str, str] = {}

    videos_dir = app_dir / "videos"
    if not videos_dir.is_dir():
        videos_dir = app_dir / "demos"
    if videos_dir.is_dir():
        clips = sorted(p.stem for p in videos_dir.glob("*.mp4"))
        if clips:
            info["clip_count"] = str(len(clips))
            info["clip_id_range"] = clips[0] if len(clips) == 1 else f"{clips[0]}…{clips[-1]}"

    view_candidates = [
        app_dir / "view" / "REPLICA_VIEW.tsv",
        app_dir / "id_kit" / "REPLICA_VIEW.tsv",
        app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv",
    ]
    view_path = next((p for p in view_candidates if p.is_file()), None)
    if view_path is not None:
        rows: list[str] = []
        with view_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, delimiter="\t")
            for row in reader:
                if not row:
                    continue
                first = row[0].strip()
                if not first or first.startswith("#") or first.lower() == "id":
                    continue
                rows.append(first)
        if rows:
            info["view_row_count"] = str(len(rows))
            m = re.match(r"^([A-Za-z0-9_]+)-", rows[0])
            if m:
                info["id_prefix"] = m.group(1)

    return info


def render_brief(template_text: str, values: dict[str, str]) -> str:
    rendered = re.sub(r"\A<!--[^\n]*-->\s*\n+", "", template_text)
    for key, val in values.items():
        rendered = rendered.replace("{{" + key + "}}", val)
    unresolved = sorted(set(re.findall(r"\{\{[A-Z0-9_]+\}\}", rendered)))
    if unresolved:
        raise ValueError(f"Unresolved template placeholders: {', '.join(unresolved)}")
    return rendered


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render TASK.md from TASK.template.md")
    ap.add_argument("--template", type=Path, default=TEMPLATE_DEFAULT, help="Path to TASK.template.md")
    ap.add_argument("--app-dir", type=Path, help="Optional app directory with videos/*.mp4 and view/REPLICA_VIEW.tsv")
    ap.add_argument("--platform", choices=("web", "desktop"), required=True, help="Target application form")
    ap.add_argument("--clip-count", type=int, help="Number of showcase video clips")
    ap.add_argument("--clip-id-range", help="Clip ID range string (e.g., T001…T3_020)")
    ap.add_argument("--id-prefix", help="Application control-ID prefix (e.g., WAC, DYN)")
    ap.add_argument("--view-row-count", type=int, help="Number of rows in REPLICA_VIEW.tsv")
    ap.add_argument("--work-dir", default="C:\\rebuild\\", help="Build VM working directory (default: C:\\rebuild\\)")
    ap.add_argument("--viewport", default="1280x800", help="Standard screen viewport (default: 1280x800)")
    ap.add_argument("--os-label", default="Windows x64 VM", help="OS label shown in §2.3")
    ap.add_argument("--python-path", default="C:\\Python312\\python.exe", help="Python interpreter path in §2.3")
    ap.add_argument("--npm-registry-note", default="configured-npm-registry", help="npm mirror description")
    ap.add_argument("--pypi-mirror-note", default="configured-pypi-mirror", help="PyPI mirror description")
    ap.add_argument("--cdp-port", type=int, default=9333, help="Local CDP debugging port (default: 9333)")
    ap.add_argument("--web-port", type=int, default=5173, help="Default local static web port (default: 5173)")
    ap.add_argument("--self-test-cmd", default="cua-driver call <tool>", help="Desktop GUI self-test CLI command")
    ap.add_argument("--max-subagents", type=int, default=8, help="Maximum concurrent depth-1 sub-agents (default: 8)")
    ap.add_argument("--out", type=Path, help="Output TASK.md path (omit to write to stdout)")
    args = ap.parse_args(argv)

    inferred = _inspect_app_dir(args.app_dir) if args.app_dir else {}

    clip_count = str(args.clip_count) if args.clip_count is not None else inferred.get("clip_count")
    clip_id_range = args.clip_id_range or inferred.get("clip_id_range")
    id_prefix = args.id_prefix or inferred.get("id_prefix")
    view_row_count = str(args.view_row_count) if args.view_row_count is not None else inferred.get("view_row_count")

    missing = [
        name
        for name, val in (
            ("--clip-count", clip_count),
            ("--clip-id-range", clip_id_range),
            ("--id-prefix", id_prefix),
            ("--view-row-count", view_row_count),
        )
        if not val
    ]
    if missing:
        ap.error(f"Missing required parameter(s) (pass explicitly or via --app-dir): {', '.join(missing)}")

    work_dir = args.work_dir if args.work_dir.endswith(("\\", "/")) else args.work_dir + "\\"

    if args.platform == "web":
        platform_line = "This is a **WEB app** → rebuild it as a statically servable web project."
        electron_mirror_note = ""
        build_target = (
            f"deliver a statically servable `dist/`, served on `http://127.0.0.1:{args.web_port}` "
            "or any local port you note"
        )
    else:
        platform_line = (
            "This is a **DESKTOP app** → rebuild it as a desktop program "
            "(an Electron app whose renderer is web is fine, so the DOM/accessibility tree matches)."
        )
        electron_mirror_note = " (the Electron binary comes from the preset `ELECTRON_MIRROR`)"
        build_target = (
            f"deliver a runnable desktop app under `{work_dir}replica\\`; "
            f"`npm start` must launch it with `--remote-debugging-port={args.cdp_port} --remote-allow-origins=*`, "
            "and it must run fully offline"
        )

    values = {
        "PLATFORM_LINE": platform_line,
        "WORK_DIR": work_dir,
        "CLIP_COUNT": clip_count,
        "CLIP_ID_RANGE": clip_id_range,
        "VIEWPORT": args.viewport,
        "ID_PREFIX": id_prefix,
        "VIEW_ROW_COUNT": view_row_count,
        "OS_LABEL": args.os_label,
        "PYTHON_PATH": args.python_path,
        "NPM_REGISTRY_NOTE": args.npm_registry_note,
        "PYPI_MIRROR_NOTE": args.pypi_mirror_note,
        "ELECTRON_MIRROR_NOTE": electron_mirror_note,
        "BUILD_TARGET": build_target,
        "CDP_PORT": str(args.cdp_port),
        "SELF_TEST_CMD": args.self_test_cmd,
        "MAX_SUBAGENTS": str(args.max_subagents),
    }

    template_text = args.template.read_text(encoding="utf-8")
    rendered = render_brief(template_text, values)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
