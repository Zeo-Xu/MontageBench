#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Official cell-level deterministic scorer for MontageBench.

Delegates to the exact standalone MontageBench judging engine
(`staging/_judging/judgelib/gtkey_standalone.py` + `staging/_judging/display_equiv_scorer.py`
+ the 112 audited display-equivalence rules in `display_equiv_rules.json`), producing
100% identical TaskPass and FuncPass scores to `staging/_runtime/run_eval.py score`.

Consumes:
  - Frozen GT package (<app-dir>/gt/tasks/{ledger.json,manifest.json}, tier_config.json, *.tsv)
  - Per-task replay outputs (<runs-dir>/<task_id>/{reads.json,DONE.json} or legacy result.json)

Outputs:
  - <out-dir>/per_task.jsonl
  - <out-dir>/eval_score.json  (schema: montagebench-eval-score/v1)
  - <out-dir>/score.json       (compatible leaderboard summary)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

EVAL_ROOT = Path(__file__).resolve().parent.parent
RELEASE_ROOT = EVAL_ROOT.parent


def _resolve_judging_dirs(staging_root: Path) -> tuple[Path, Path]:
    judging = staging_root / "_judging"
    judgelib = judging / "judgelib"
    if (judgelib / "gtkey_standalone.py").is_file() and (judging / "display_equiv_scorer.py").is_file():
        return judging, judgelib
    fallback = RELEASE_ROOT / "staging" / "_judging"
    if (fallback / "judgelib" / "gtkey_standalone.py").is_file():
        return fallback, fallback / "judgelib"
    raise FileNotFoundError(
        f"Cannot find MontageBench standalone judge under {judging} or {fallback}. "
        "Pass --staging-root pointing to the downloaded MontageBench dataset directory."
    )


def _load_task_run(runs_dir: Path, tid: str) -> tuple[dict, dict | None]:
    """Load DONE.json and reads.json (or legacy result.json) for a single task."""
    tdir = runs_dir / tid
    if not tdir.is_dir():
        cands = sorted(runs_dir.glob(f"{tid}_*"), key=lambda p: p.stat().st_mtime)
        tdir = cands[-1] if cands else tdir
    done_obj: dict = {}
    reads_obj: dict | None = None
    if not tdir.is_dir():
        return done_obj, reads_obj

    dp = tdir / "DONE.json"
    if dp.is_file():
        try:
            done_obj = json.loads(dp.read_text(encoding="utf-8-sig"))
        except Exception:
            done_obj = {}

    rp = tdir / "reads.json"
    if rp.is_file():
        try:
            raw = json.loads(rp.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("results"), list) and raw["results"]:
                reads_obj = raw["results"][0]
            elif isinstance(raw, dict) and "per_step" in raw:
                reads_obj = raw
        except Exception:
            reads_obj = None

    # Fallback: legacy result.json format
    if reads_obj is None:
        lp = tdir / "result.json"
        if lp.is_file():
            try:
                raw = json.loads(lp.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    if isinstance(raw.get("results"), list) and raw["results"]:
                        reads_obj = raw["results"][0]
                    elif "per_step" in raw:
                        reads_obj = raw
                    if not done_obj:
                        done_obj = {"rc": 0 if raw.get("ok", True) and not raw.get("error") else 1, "error": raw.get("error")}
            except Exception:
                reads_obj = None
    return done_obj, reads_obj


def score_cell(
    app: str,
    agent: str,
    app_dir: Path,
    runs_dir: Path,
    out_dir: Path,
    staging_root: Path | None = None,
    tier: str = "current",
    tasks_filter: list[str] | None = None,
) -> dict:
    app_dir = app_dir.resolve()
    runs_dir = runs_dir.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    staging = (staging_root or app_dir.parent).resolve()
    judging_dir, judgelib_dir = _resolve_judging_dirs(staging)
    for p in (str(judging_dir), str(judgelib_dir)):
        if p not in sys.path:
            sys.path.insert(0, p)

    import gtkey_standalone as GT  # noqa: E402
    import display_equiv_scorer as EQ  # noqa: E402

    GT.configure_staging(staging)

    dm_path = app_dir / "driver" / "manifest.json"
    if dm_path.is_file():
        dm = json.loads(dm_path.read_text(encoding="utf-8"))
        app_short = dm.get("app") or app
        all_tids = sorted((dm.get("tasks") or {}).keys())
        task_sha = {k: (v.get("idloc_sha") if isinstance(v, dict) else None) for k, v in (dm.get("tasks") or {}).items()}
    else:
        app_short = app
        all_tids = GT.all_tasks(app_short)
        task_sha = {}

    tids = [t for t in tasks_filter if t in set(all_tids)] if tasks_filter else all_tids

    per_task_rows = []
    for tid in tids:
        done_obj, reads_obj = _load_task_run(runs_dir, tid)
        sc = GT.score_task(app_short, tid, reads_obj, tier=tier)
        per_task_rows.append({
            "task": tid,
            "app": app_short,
            "model": agent,
            "rc": done_obj.get("rc"),
            "secs": done_obj.get("secs"),
            "status": sc["status"],
            "n_pass": sc.get("n_pass", 0),
            "n_total": sc.get("n_total", 0),
            "not_executed": sc.get("not_executed", []),
            "detail": sc.get("detail", ""),
            "asserts": sc.get("asserts", []),
            "error": done_obj.get("error"),
            "idloc_sha": task_sha.get(tid),
        })

    per_task_p = out_dir / "per_task.jsonl"
    with per_task_p.open("w", encoding="utf-8") as fh:
        for row in per_task_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    rules_cfg = json.loads((judging_dir / "display_equiv_rules.json").read_text(encoding="utf-8"))
    raw = EQ.score_cell(
        app=app_short,
        per_task_path=per_task_p,
        rules_cfg=rules_cfg,
        driver_view_dir=app_dir / "heldout" / "driver_view",
        runs_dir=runs_dir,
        model=agent,
    )
    tp = raw.get("task_pass") or {}
    fp = raw.get("func_pass") or {}
    ap = raw.get("assertion_pass") or {}

    official = {
        "schema": "montagebench-eval-score/v1",
        "app": app_short,
        "model": agent,
        "TaskPass": {
            "passed": int(tp.get("pass", 0)),
            "scored": int(tp.get("kept", 0)),
            "rate": float(tp.get("rate", 0.0)),
        },
        "FuncPass": {
            "rate": float(fp.get("mean", 0.0)),
            "strict_bound": float(fp.get("strict", 0.0)),
            "coverage_bound": float(fp.get("cov", 0.0)),
            "n_fingerprints": int(fp.get("n_unique", 0)),
        },
        "assertion_pass_rate": {
            "passed": int(ap.get("pass", 0)),
            "total": int(ap.get("total", 0)),
            "rate": float(ap.get("rate", 0.0)),
        },
        "display_equiv_resolved_tasks": raw.get("resolved_tasks", []),
    }
    (out_dir / "eval_score.json").write_text(json.dumps(official, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Also emit compatible score.json for aggregate_scores.py
    summary = {
        "schema": "montagebench-eval-score/v1",
        "app": app_short,
        "agent": agent,
        "model": agent,
        "scope": "held-out",
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "TaskPass": official["TaskPass"],
        "FuncPass": official["FuncPass"],
        "assertion_pass_rate": official["assertion_pass_rate"],
        "main": {
            "pass": official["TaskPass"]["passed"],
            "kept": official["TaskPass"]["scored"],
            "rate": round(official["TaskPass"]["rate"], 6),
        },
        "func": {
            "n_fingerprints": official["FuncPass"]["n_fingerprints"],
            "rate": round(official["FuncPass"]["rate"], 6),
        },
    }
    (out_dir / "score.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return official


def main() -> int:
    ap = argparse.ArgumentParser(description="Score a MontageBench replay cell using the official deterministic judge.")
    ap.add_argument("--app", "--app-name", dest="app", required=True, help="Application slug")
    ap.add_argument("--agent", "--agent-name", "--model", dest="agent", required=True, help="Agent or model name")
    ap.add_argument("--app-dir", required=True, type=Path, help="Path to <staging>/<app>")
    ap.add_argument("--runs-dir", required=True, type=Path, help="Path containing <task_id>/reads.json & DONE.json")
    ap.add_argument("--out-dir", required=True, type=Path, help="Output directory for eval_score.json, score.json, per_task.jsonl")
    ap.add_argument("--staging-root", type=Path, default=None, help="MontageBench staging root (default: parent of --app-dir)")
    ap.add_argument("--tier", default="current", choices=["current", "strict"], help="Judging tier (default: current)")
    ap.add_argument("--tasks", default="", help="Optional comma-separated subset of task IDs")
    args = ap.parse_args()

    t_filter = [t.strip() for t in args.tasks.split(",") if t.strip()] or None
    off = score_cell(
        app=args.app,
        agent=args.agent,
        app_dir=args.app_dir,
        runs_dir=args.runs_dir,
        out_dir=args.out_dir,
        staging_root=args.staging_root,
        tier=args.tier,
        tasks_filter=t_filter,
    )
    tp = off["TaskPass"]
    fp = off["FuncPass"]
    print(
        f"SCORED {off['app']}/{off['model']}: "
        f"TaskPass={tp['rate']*100:.2f}% ({tp['passed']}/{tp['scored']}) "
        f"FuncPass={fp['rate']*100:.2f}% ({fp['n_fingerprints']} fingerprints)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
