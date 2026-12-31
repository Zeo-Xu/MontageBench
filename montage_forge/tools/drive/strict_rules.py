#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""strict_rules.py — Machine-generated read-only minimal equivalence subset
`drive/STRICT_RULES.tsv` (DRIVER_PROTOCOL.md §7.2 & STAGE5_SCHEMAS.md §2.1).
Strictly no looser than upstream Stage 4 tier_config / comparator rules.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stage5_common as C  # noqa: E402


def generate_strict_rules(app_dir: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    # Source 1: Upstream tier_config.json present_norm / field_cmp / strict_rules
    tc_path = app_dir / "tier_config.json"
    if tc_path.is_file():
        tc = C.load_json(tc_path)
        for rule in (tc.get("strict_rules") or tc.get("present_norm_rules") or []):
            if isinstance(rule, dict) and rule.get("rule_id"):
                rid = str(rule["rule_id"])
                scope = str(rule.get("scope") or "global")
                ref = str(rule.get("stage4_rule_ref") or f"tier_config.json#{rid}")
                note = str(rule.get("notes") or "derived from frozen Stage 4 tier_config")
                if (rid, scope) not in seen:
                    seen.add((rid, scope))
                    rows.append({"rule_id": rid, "scope": scope, "stage4_rule_ref": ref, "notes": note})
        # Stage 4 dict format: present_norm: {field: {"tier": ...} | "none"}
        pnorm = tc.get("present_norm")
        if isinstance(pnorm, dict):
            for fkey, spec in sorted(pnorm.items()):
                tier = spec.get("tier") if isinstance(spec, dict) else str(spec)
                if not tier or tier == "none":
                    continue
                rid = f"present_norm:{tier}"
                scope = f"field:{fkey}"
                if (rid, scope) not in seen:
                    seen.add((rid, scope))
                    rows.append({
                        "rule_id": rid,
                        "scope": scope,
                        "stage4_rule_ref": f"tier_config.json#present_norm.{fkey}",
                        "notes": "derived from Stage 4 tier_config.present_norm",
                    })
        # Stage 4 dict format: field_cmp: {field: comparator_name | {"cmp": ...}}
        fcmp = tc.get("field_cmp")
        if isinstance(fcmp, dict):
            for fkey, spec in sorted(fcmp.items()):
                cname = spec.get("cmp") if isinstance(spec, dict) else str(spec)
                if not cname:
                    continue
                rid = f"comp:{cname}"
                scope = f"field:{fkey}"
                if (rid, scope) not in seen:
                    seen.add((rid, scope))
                    rows.append({
                        "rule_id": rid,
                        "scope": scope,
                        "stage4_rule_ref": f"tier_config.json#field_cmp.{fkey}",
                        "notes": "derived from Stage 4 tier_config.field_cmp",
                    })

    # Source 2: Held-out assertions' explicit comparator types in tasks/ledger.json
    for t in C.load_ledger_tasks(app_dir):
        if not C.is_heldout_task(t):
            continue
        tid = str(t.get("id") or "")
        for a in C.iter_task_assertions(t):
            comp = a["op"]
            path = a["path"]
            rid = f"comp:{comp}"
            scope = f"field:{path}"
            ref = f"tasks/ledger.json#{tid}"
            if (rid, scope) not in seen:
                seen.add((rid, scope))
                rows.append({
                    "rule_id": rid,
                    "scope": scope,
                    "stage4_rule_ref": ref,
                    "notes": "machine-derived minimal Stage 4 comparator subset",
                })

    if not rows:
        rows.append({
            "rule_id": "comp:exact_eq",
            "scope": "global",
            "stage4_rule_ref": "tools/lib/comparators.py#exact_eq",
            "notes": "default strict equality baseline",
        })

    rows.sort(key=lambda r: (r["scope"], r["rule_id"]))
    out_path = app_dir / "drive" / "STRICT_RULES.tsv"
    C.write_tsv_atomic(out_path, C.TSV_HEADERS["STRICT_RULES.tsv"], rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Auto-generate read-only drive/STRICT_RULES.tsv from Stage 4 frozen rules")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    app_dir = Path(args.app).resolve()
    rows = generate_strict_rules(app_dir)
    print(f"[strict-rules] wrote {app_dir / 'drive' / 'STRICT_RULES.tsv'} ({len(rows)} rules)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
