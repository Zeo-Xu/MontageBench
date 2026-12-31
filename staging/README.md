# MontageBench — Open-Source Evaluation Release (`staging/`)

MontageBench evaluates autonomous coding agents on full-stack interactive web, SaaS, and Windows desktop application rebuilding from silent screen recordings alone across **57 closed-source applications** and **11,946 held-out functional tasks**.

## Directory Structure

```text
staging/
├── README.md                          # This guide
├── APP_INDEX.tsv                      # Master index of all 57 apps (domain, platform, task counts)
├── _runtime/                          # Unified zero-drift evaluation runtime & CLI
│   ├── README.md                      # Quick-start guide for running rebuild evaluations
│   ├── run_eval.py                    # Out-of-the-box CLI: run / materialize / score
│   ├── montagebench_eval/             # Python runtime package (ID-anchored driver & locator materializer)
│   ├── runner/                        # Frozen Windows guest runner (idloc_run.py, web_nav.py, etc.)
│   └── idloc_store/                   # Content-addressed deduplicated pinned locator store (1,519 blobs, ~43 MB)
├── _judging/                          # Official deterministic MontageBench judge (TaskPass & FuncPass)
│   ├── JUDGING_GUIDE.md               # Official scoring definitions & 112 display-equivalence rules (W1–W10)
│   ├── display_equiv_rules.json       # Machine-readable 112 audited field-scoped display-equivalence rules
│   ├── display_equiv_scorer.py        # Display-equivalence & FuncPass deduplicated scorer
│   └── judgelib/                      # Field-type comparator & execution engine (gtkey_standalone.py, judge.py, comparators.py)
└── <app>/                             # 57 self-contained application packages (e.g., cssgradient)
    ├── brief/TASK.md                  # Pre-rendered agent task brief (app name withheld; template in ../config/vm_build/TASK.template.md)
    ├── videos/*.mp4                   # Silent demonstration screen recordings
    ├── view/REPLICA_VIEW.tsv          # Companion 7-column control-ID table (public element identity only)
    ├── heldout/driver_view/<TID>.json # Held-out task step specifications (without frozen answers)
    ├── driver/
    │   ├── manifest.json              # Per-task script, pinned locator SHA, & helper variant map (v2)
    │   ├── eval_config.json           # Runtime timeouts, settle env vars, & target flags
    │   ├── tasks/<TID>.py             # Flattened ID-anchored held-out driver scripts (SHA-256 verified)
    │   ├── lib/                       # Deduplicated shared helper modules (+ _variants/ where forked)
    │   └── tables/                    # Sanitized runtime tables (ID_TABLE, GESTURES, ARG_EQUIV, CANVAS_OPS, STATE_RULES)
    └── gt/
        ├── tasks/ledger.json          # Held-out task ground-truth steps & assertions
        ├── tasks/manifest.json        # Held-out scored test IDs
        ├── tier_config.json           # Field-type comparator declarations
        ├── DROPPED.tsv                # Visibility & driver exclusions
        ├── FIELD_EQUIV.tsv            # Symmetric field normalization rules
        ├── STRICT_RULES.tsv           # Exact field comparator rule table
        └── *.tsv                      # Optional per-app judging tables (e.g., GT_FIX, READ_AT, SLOT_MAP, UNJUDGED)
```

## Official Evaluation Standard (`TaskPass` & `FuncPass`)

MontageBench uses a single deterministic, LLM-free grading standard:
- Every held-out task is executed by the application's frozen **ID-anchored driver** against the rebuild, grounding controls exclusively via the companion **control-ID table**.
- Visible results are compared against frozen answers captured on the original application using exact field-type comparators augmented by our closed, audited **112-rule display-equivalence suite (W1–W10)** (zero false positives verified across all 57 applications).
- Two complementary headline metrics are reported in `eval_score.json`:
  - **`TaskPass`**: End-to-end held-out task pass rate (passes only if every step executes and every scored structure & outcome check passes).
  - **`FuncPass`**: Deduplicated distinct functional assertion pass rate (collapses repeated checks of the same functional assertion fingerprint across tasks before averaging).

## Quick-Start Evaluation

### 1. Run & Score Against Your Own Rebuild (Windows)

```bash
# Option A: One-command evaluation by pointing directly at your rebuild folder (auto-launches & resets)
python _runtime/run_eval.py run \
  --app cssgradient \
  --model my_agent \
  --replica-dir ./my_rebuilds/cssgradient \
  --out ./eval_out/cssgradient

# Option B: Batch-evaluate all available rebuilds under a root folder
python _runtime/run_eval.py run \
  --app all \
  --model my_agent \
  --replica-root ./my_rebuilds \
  --out ./eval_out

# Option C: Evaluate against an already-running web rebuild (Edge/Chromium CDP port 9333)
python _runtime/run_eval.py run \
  --app cssgradient \
  --tasks TH002 \
  --model my_agent \
  --cdp-port 9333 \
  --url http://127.0.0.1:5173 \
  --out ./eval_out/cssgradient
```

### 2. Offline Re-Judging (`reads.json` -> `eval_score.json`)

```bash
python _runtime/run_eval.py score \
  --app cssgradient \
  --model my_agent \
  --runs-dir ./eval_out/cssgradient/runs \
  --out ./eval_out/cssgradient
```

See [_runtime/README.md](_runtime/README.md) and [_judging/JUDGING_GUIDE.md](_judging/JUDGING_GUIDE.md) for full details.
