# MontageBench Evaluation Toolkit (`eval/`)

Deterministic comparators, offline scoring, leaderboard aggregation, and Build VM launchers for MontageBench (zero LLM-as-a-judge).

## Layout

- [`comparators/`](comparators/): Official deterministic field comparators (`comparators.py`, `judge.py`, `gtkey_standalone.py`, `derive/__init__.py`, `display_equiv_scorer.py`, `display_equiv_rules.json`, `comparator_patches.json`, `tt_floating_projection.py`, and [`SHA256SUMS`](comparators/SHA256SUMS)).
- [`scoring/`](scoring/):
  - [`score_cell.py`](scoring/score_cell.py): Offline deterministic cell scorer (`reads.json` + `DONE.json` → `eval_score.json`, `score.json`, `per_task.jsonl`).
  - [`aggregate_scores.py`](scoring/aggregate_scores.py): Leaderboard aggregation (`TaskPass`, `FuncPass`, pooled TaskPass, domain/platform splits, and 95% BCa bootstrap CIs).
- [`runner/`](runner/):
  - [`build_watchdog.py`](runner/build_watchdog.py) & [`run_build.template.sh`](runner/run_build.template.sh): Single-machine supervised Build VM loop (read-only staging, session resume, 48 h wall-clock cap, SHA256 freezing).
  - [`autospec.py`](runner/autospec.py): Multi-form replica launch spec detector.

## Quick Usage

For full Build VM / Replay VM setup and end-to-end replay via `staging/_runtime/run_eval.py`, see [`../docs/EVALUATION.md`](../docs/EVALUATION.md).

```bash
# 1. Run replay & scoring on a Replay VM (using the downloaded dataset runtime)
python staging/_runtime/run_eval.py run \
  --app webaim_contrast \
  --model <slot> \
  --replica-dir ./replicas/webaim_contrast__<slot>/frozen/replica \
  --out ./results/webaim_contrast/<slot>

# 2. Offline re-scoring from saved runs/
python3 eval/scoring/score_cell.py \
  --app webaim_contrast \
  --agent <slot> \
  --app-dir staging/webaim_contrast \
  --runs-dir results/webaim_contrast/<slot>/runs \
  --out-dir results/webaim_contrast/<slot>

# 3. Aggregate leaderboard & 95% BCa CIs
python3 eval/scoring/aggregate_scores.py \
  --results-root results \
  --app-meta staging/APP_INDEX.tsv \
  --out-json results/leaderboard.json \
  --out-md results/LEADERBOARD.md
```
