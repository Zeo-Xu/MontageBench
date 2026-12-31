#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gate_approvals.py — Human-in-the-loop gate approval registry for Gate 1 / Gate 1b / Held-out.

Lookup order:
  1. $MONTAGE_GATE_APPROVALS/<app>.json if MONTAGE_GATE_APPROVALS is set (prevents workspace self-approval)
  2. <app>/gate_approvals.json (workspace-local default for standalone setups)

Entry format:
  {"unsaturated": {"decision": "standards/POLICY.md", "by": "reviewer", "ts": "..."},
   "waived_classes": {"<class_id>": {"decision": "standards/POLICY.md", "by": "...", "ts": "..."}},
   "gate1_overrides": {"placeholder" | "scope_missing" | "unmapped": {"items": [...], "decision": "standards/POLICY.md", "by": "...", "ts": "..."}},
   "gate1b_waive": {"reload_views_missing": {"pages": ["Summary"], "decision": "standards/POLICY.md", "by": "...", "ts": "..."}},
   "heldout_cell_class": {"<page>::<cell>": {"class": "effect|untestable|entry|lifecycle|input|setting", "decision": "standards/POLICY.md", "reason": "..."}}}

`decision` must be either:
  - A relative path under `standards/` pointing to an existing policy file, or
  - A policy reference code (`P<n>` / `R<n>`).
"""
import json, os, re

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def approvals_dir():
    return os.environ.get("MONTAGE_GATE_APPROVALS") or ""


def path(app):
    ext = approvals_dir()
    if ext:
        return os.path.join(ext, os.path.basename(os.path.abspath(app).rstrip("/")) + ".json")
    return os.path.join(os.path.abspath(app), "gate_approvals.json")


def load(app):
    try:
        with open(path(app), encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def decision_ok(entry):
    """-> (ok, decision_str). Accepts an existing file under standards/, or a policy ref 'P<n>'/'R<n>'."""
    if not isinstance(entry, dict):
        return False, None
    dec = entry.get("decision") or entry.get("ruling") or entry.get("reason")
    if not dec or not isinstance(dec, str):
        return False, dec
    s = dec.strip()
    if os.path.isabs(s) or ".." in s:
        return False, s
    if s.startswith("standards/"):
        return decision_exists(s), s
    if re.match(r"^[PR]\d+\b", s):
        return True, s
    return False, s


def decision_exists(dec):
    """Check if a relative decision file exists under SKILL_ROOT or canonical root."""
    if os.path.exists(os.path.join(SKILL_ROOT, dec)):
        return True
    try:
        import forge_paths as FP
        return os.path.exists(os.path.join(FP.canon_skill(), dec))
    except Exception:
        return False
