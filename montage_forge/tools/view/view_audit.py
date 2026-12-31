#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""view_audit.py — Stage 5C Read-Only Audit #2:
  - anti-spoiler scan (behavior, format, step size, focus, persistence, internal words)
  - forbids ordinal indexing ("2nd", "3rd item", "item #2", "by index", "nth", "index=")
  - forbids redundant "inside <container_id>" / "in <container_id>" when `container_id` is set
  - enforces `desc_check` quote invariant (double-quoted strings `"..."` before `excluding`
    refer strictly to self-rendered text; forbidden inside `Location:` / `Appearance:` before
    `excluding` to quote surrounding titles/labels)
(REPLICA_VIEW.md §2.1 & §2.3).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402

ORDINAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b\d+(?:st|nd|rd|th)\b", re.IGNORECASE),
    re.compile(r"\b(?:first|second|third|fourth|fifth)\s+(?:item|row|col|column|tab|button|option|card|entry|field)\b", re.IGNORECASE),
    re.compile(r"\b(?:item|row|col|column|tab|button|option|card|entry)\s*#\s*\d+\b", re.IGNORECASE),
    re.compile(r"\b(?:by\s+index|nth|index\s*=)\b", re.IGNORECASE),
)

SPOILER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "behavior/usage",
        re.compile(
            r"\b(?:after\s+clicking|when\s+clicked|after\s+pressing|triggers?|used\s+to\s+assert|"
            r"assertion|ground\s+truth|gt|held-?out|original\s+app|original\s+site|"
            r"replica\s+team|driver\s+reads?|judging|oracle)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "css/internal",
        re.compile(
            r"(?:data-testid|AutomationId|css=|xpath=|aria-label|innerText|localStorage)",
            re.IGNORECASE,
        ),
    ),
    (
        "format/step",
        re.compile(
            r"\b(?:step\s+size|decimal\s+places|persists?\s+after\s+reload|auto-?focus(?:es|ed)?)\b",
            re.IGNORECASE,
        ),
    ),
)

QUOTE_RE = re.compile(r'"([^"]+)"')
EXCL_SPLIT_RE = re.compile(r"\bexcluding\b", re.IGNORECASE)


def check_desc_quote_invariant(lid: str, vis_name: str, desc: str) -> list[str]:
    """Enforce REPLICA_VIEW.md §2.3 `desc_check` quote invariant.

    Rules:
    - Any double-quoted string `"..."` appearing BEFORE `excluding` strictly denotes
      text rendered by the element itself.
    - Therefore, `Location:` and `Appearance:` segments before `excluding` must NEVER
      use `"..."` to quote nearby titles, dialogs, or neighboring labels.
    - If `visible_name` is non-empty, any `"..."` before `excluding` must match `visible_name`
      (either substring or superstring); quotes for excluded neighbors belong after `excluding`.
    """
    errs: list[str] = []
    if not desc:
        return errs
    before_excl = EXCL_SPLIT_RE.split(desc, maxsplit=1)[0]
    quotes_before = QUOTE_RE.findall(before_excl)
    if not quotes_before:
        return errs

    if not vis_name:
        errs.append(
            f"[{lid}] desc_check violation: quoted text `\"...\"` before `excluding` is forbidden when "
            f"`visible_name` is empty (element has no self-rendered text to quote)"
        )
        return errs

    for seg_label in ("Location:", "Appearance:"):
        m = re.search(
            rf"{seg_label}(.*?)(?=(?:Location:|Appearance:|Boundary:|$))",
            before_excl,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if m and QUOTE_RE.search(m.group(1)):
            errs.append(
                f"[{lid}] desc_check violation: quoted text `\"...\"` inside `{seg_label}` before `excluding` is forbidden "
                f"(do not quote nearby titles/labels before `excluding`)"
            )

    norm_vis = " ".join(vis_name.split())
    vis_words = set(re.findall(r"[A-Za-z0-9_]+", norm_vis))
    for q in quotes_before:
        norm_q = " ".join(q.split())
        if not norm_q:
            continue
        is_exact = norm_q == norm_vis
        is_whole_word = (len(norm_q) >= 2) and (norm_q in vis_words)
        if not (is_exact or is_whole_word):
            errs.append(
                f"[{lid}] desc_check violation: `\"{q}\"` before `excluding` does not match self visible_name `{vis_name}` "
                f"(move adjacent label quotes after `excluding`)"
            )
    return errs


def audit_view_text(app_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    pub_path = app_dir / "taskbook" / "id_kit" / "REPLICA_VIEW.tsv"
    if not pub_path.is_file():
        return False, [f"Missing published view: {pub_path}"]

    _, rows = C.read_tsv(pub_path, C.TSV_HEADERS["REPLICA_VIEW.tsv"])
    short_key_counts: dict[tuple[str, str, str], int] = {}
    for r in rows:
        k = (r["role"], r["visible_name"], r["container_id"])
        short_key_counts[k] = short_key_counts.get(k, 0) + 1

    for idx, r in enumerate(rows, start=2):
        lid = r["id"]
        role = r["role"]
        vis_name = r["visible_name"]
        desc = r["description"]
        cont = r["container_id"]

        # Blank description only allowed when visible_name is non-empty AND (role, visible_name, container_id) is unique
        if not desc:
            if not vis_name:
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: blank `description` is forbidden when `visible_name` is empty")
            elif short_key_counts[(role, vis_name, cont)] > 1:
                errors.append(
                    f"REPLICA_VIEW.tsv:{idx} [{lid}]: blank `description` is forbidden when (role, visible_name, container_id) is not unique"
                )

        # Anti-ordinal check
        for pat in ORDINAL_PATTERNS:
            if pat.search(desc):
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: ordinal indexing `{pat.pattern}` is forbidden in `description`")

        # Anti-spoiler check on visible_name + description
        for label, pat in SPOILER_PATTERNS:
            if pat.search(desc) or pat.search(vis_name):
                errors.append(f"REPLICA_VIEW.tsv:{idx} [{lid}]: anti-spoiler violation ({label}) detected")

        # Redundant container reference
        if cont and re.search(rf"\b(?:in|inside|within)\s+{re.escape(cont)}\b", desc, flags=re.IGNORECASE):
            errors.append(
                f"REPLICA_VIEW.tsv:{idx} [{lid}]: redundant container reference `inside {cont}` in `description` "
                f"(already captured by `container_id`)"
            )

        # desc_check quote invariant
        errors.extend(check_desc_quote_invariant(lid, vis_name, desc))

    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5C Read-Only Audit #2: anti-spoiler, anti-ordinal & desc_check")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    ok, errs = audit_view_text(Path(args.app).resolve())
    if ok:
        print("[view-audit] PASS")
        return 0
    for e in errs:
        print(f"[view-audit] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
