#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Aggregate MontageBench eval_score.json / score.json files into leaderboards with 95% BCa CIs.

Supports layouts produced by `staging/_runtime/run_eval.py` and `eval/scoring/score_cell.py`:
  - <results-root>/<app>/<agent>/{eval_score.json,score.json}
  - <results-root>/<app>/<agent>/<round>/{eval_score.json,score.json}
  - <results-root>/<app>/eval_score.json  (agent/model read from JSON `model` or `agent` field)
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import math
from pathlib import Path
import random
import statistics


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    p = min(max(p, 1e-12), 1.0 - 1e-12)
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def bca_ci(values: list[float], n_boot: int = 10000, alpha: float = 0.05, seed: int = 42) -> tuple[float, float]:
    n = len(values)
    if n == 0:
        return (0.0, 0.0)
    if n == 1 or len(set(values)) == 1:
        return (values[0], values[0])
    theta = sum(values) / n
    rng = random.Random(seed)
    boots = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))

    less = sum(1 for b in boots if b < theta)
    z0 = _norm_ppf(min(max(less / n_boot, 1e-6), 1.0 - 1e-6))

    total = sum(values)
    jack = [(total - v) / (n - 1) for v in values]
    jmean = sum(jack) / n
    diffs = [jmean - j for j in jack]
    num = sum(d ** 3 for d in diffs)
    den = 6.0 * (sum(d ** 2 for d in diffs) ** 1.5)
    acc = (num / den) if den > 1e-12 else 0.0

    z_lo = _norm_ppf(alpha / 2.0)
    z_hi = _norm_ppf(1.0 - alpha / 2.0)
    a1 = _norm_cdf(z0 + (z0 + z_lo) / max(1e-9, 1.0 - acc * (z0 + z_lo)))
    a2 = _norm_cdf(z0 + (z0 + z_hi) / max(1e-9, 1.0 - acc * (z0 + z_hi)))
    lo = boots[min(max(int(a1 * n_boot), 0), n_boot - 1)]
    hi = boots[min(max(int(a2 * n_boot), 0), n_boot - 1)]
    return (lo, hi)


def _extract_metrics(data: dict) -> tuple[float, int, int, float]:
    """Return (task_pass_rate, task_passed, task_scored, func_pass_rate) from either schema."""
    if isinstance(data.get("TaskPass"), dict):
        tp = data["TaskPass"]
        tp_rate = float(tp.get("rate", 0.0))
        tp_pass = int(tp.get("passed", 0))
        tp_scored = int(tp.get("scored", 0))
    else:
        m = data.get("main") or {}
        tp_rate = float(m.get("rate", 0.0))
        tp_pass = int(m.get("pass", 0))
        tp_scored = int(m.get("kept", 0))

    if isinstance(data.get("FuncPass"), dict):
        fp_rate = float(data["FuncPass"].get("rate", 0.0))
    else:
        fp_rate = float((data.get("func") or {}).get("rate", 0.0))

    return tp_rate, tp_pass, tp_scored, fp_rate


def load_scores(results_root: Path, round_filter: str = "") -> dict[str, dict[str, dict]]:
    by_agent: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    # Collect candidate score files, preferring eval_score.json over score.json in the same directory
    dirs_seen: dict[Path, Path] = {}
    for fname in ("score.json", "eval_score.json"):
        for sp in sorted(results_root.rglob(fname)):
            dirs_seen[sp.parent] = sp

    for cell_dir, score_path in sorted(dirs_seen.items()):
        rel = score_path.relative_to(results_root).parts
        try:
            data = json.loads(score_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue

        if len(rel) == 1:
            app = str(data.get("app") or "").strip()
            agent = str(data.get("model") or data.get("agent") or "default").strip()
            rnd = ""
        elif len(rel) == 2:
            app = str(data.get("app") or rel[0]).strip()
            agent = str(data.get("model") or data.get("agent") or "default").strip()
            rnd = ""
        elif len(rel) == 3:
            app = str(data.get("app") or rel[0]).strip()
            agent = str(data.get("model") or data.get("agent") or rel[1]).strip()
            rnd = ""
        elif len(rel) == 4:
            app = str(data.get("app") or rel[0]).strip()
            agent = str(data.get("model") or data.get("agent") or rel[1]).strip()
            rnd = rel[2]
        else:
            continue

        if not app:
            continue
        if round_filter and rnd != round_filter:
            continue
        by_agent[agent][app] = data
    return by_agent


def load_app_meta(tsv_path: Path | None) -> dict[str, dict[str, str]]:
    if tsv_path is None or not tsv_path.is_file():
        return {}
    meta: dict[str, dict[str, str]] = {}
    with tsv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            slug = (row.get("app") or "").strip()
            if slug:
                meta[slug] = row
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Aggregate MontageBench replay scores into leaderboard summaries.")
    ap.add_argument("--results-root", required=True, type=Path)
    ap.add_argument("--round", default="", help="Optional run subfolder filter (e.g. run1)")
    ap.add_argument("--app-meta", type=Path, default=None, help="Optional TSV with columns app, domain, platform")
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--out-md", type=Path, default=None)
    ap.add_argument("--boot", type=int, default=10000)
    args = ap.parse_args()

    by_agent = load_scores(args.results_root, args.round)
    meta = load_app_meta(args.app_meta)
    rows: list[dict] = []

    for agent, app_map in sorted(by_agent.items()):
        tp_vals: list[float] = []
        fp_vals: list[float] = []
        pooled_pass = 0
        pooled_scored = 0
        by_domain: dict[str, list[float]] = collections.defaultdict(list)
        by_platform: dict[str, list[float]] = collections.defaultdict(list)

        for app, d in sorted(app_map.items()):
            tp_r, tp_p, tp_s, fp_r = _extract_metrics(d)
            tp_vals.append(tp_r)
            fp_vals.append(fp_r)
            pooled_pass += tp_p
            pooled_scored += tp_s
            if app in meta:
                if meta[app].get("domain"):
                    by_domain[meta[app]["domain"]].append(tp_r)
                if meta[app].get("platform"):
                    by_platform[meta[app]["platform"]].append(tp_r)

        tp_mean = statistics.fmean(tp_vals) if tp_vals else 0.0
        tp_lo, tp_hi = bca_ci(tp_vals, n_boot=args.boot)
        fp_mean = statistics.fmean(fp_vals) if fp_vals else 0.0
        fp_lo, fp_hi = bca_ci(fp_vals, n_boot=args.boot)
        task_pass_pooled = (pooled_pass / pooled_scored) if pooled_scored else 0.0

        rows.append(
            {
                "agent": agent,
                "n_apps": len(app_map),
                "task_pass_macro": round(tp_mean, 6),
                "task_pass_ci95": [round(tp_lo, 6), round(tp_hi, 6)],
                "func_pass_macro": round(fp_mean, 6),
                "func_pass_ci95": [round(fp_lo, 6), round(fp_hi, 6)],
                "task_pass_pooled": round(task_pass_pooled, 6),
                "by_domain": {k: round(statistics.fmean(v), 6) for k, v in sorted(by_domain.items())},
                "by_platform": {k: round(statistics.fmean(v), 6) for k, v in sorted(by_platform.items())},
            }
        )

    rows.sort(key=lambda r: (r["task_pass_macro"], r["func_pass_macro"]), reverse=True)
    payload = {"n_agents": len(rows), "agents": rows}
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md_lines = [
        "# MontageBench Leaderboard Summary",
        "",
        "| Rank | Agent | Apps | TaskPass Macro (95% BCa CI) | FuncPass Macro (95% BCa CI) | TaskPass Pooled |",
        "|---:|---|---:|---:|---:|---:|",
    ]
    for idx, r in enumerate(rows, 1):
        t_lo, t_hi = r["task_pass_ci95"]
        f_lo, f_hi = r["func_pass_ci95"]
        md_lines.append(
            f"| {idx} | `{r['agent']}` | {r['n_apps']} | "
            f"**{r['task_pass_macro']*100:.2f}%** [{t_lo*100:.2f}%, {t_hi*100:.2f}%] | "
            f"**{r['func_pass_macro']*100:.2f}%** [{f_lo*100:.2f}%, {f_hi*100:.2f}%] | "
            f"{r['task_pass_pooled']*100:.2f}% |"
        )
    md_text = "\n".join(md_lines) + "\n"
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md_text, encoding="utf-8")
    print(md_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
