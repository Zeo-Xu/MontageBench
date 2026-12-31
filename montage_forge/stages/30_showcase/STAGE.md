# Stage 3: Showcase Task Design & Recording (`30_showcase` — Core + Tier 3)

> Gate conditions: [GATES.md — Gate 2 & Gate 3](../../standards/GATES.md) · Policy: [POLICY.md](../../standards/POLICY.md).

## Inputs
- Functional gaps **F** (`exploration/gaps_F.json` from Stage 1) and dependency gaps **D** (`deps/gaps_D.json` from Stage 2).
- Dependency graph (`deps/dep_graph.json`) and canonical mapping (`deps/canon_map.json`).
- `fields.json` (`op_controls` mapping used to compute which feature cells a task closes).

## Architecture & Rules

### Unified Coverage Ledger (`F` & `D` Gaps)
- Core showcase and Tier-3 dependency tasks share one ledger (`logs/showcase/gaps.json`). Gap types: `cell` (F), `dep` (D), `dep_cat`, `dep_dim`.
- **Closing F**: A merged showcase task exercises the cell; if the cell is effective, its effect must be verified by a substantive assertion.
- **Closing D**: A merged showcase task executes a write step followed by a read step, with a substantive assertion on the read view verifying the write effect.
- A single task may close multiple F and D gaps. Only gate evaluation on merged tasks closes gaps; a gap still unclosed after **2 real-device signing rounds** moves to `waiver_proposed` for human review ([POLICY.md](../../standards/POLICY.md)).

### Single-Task Quality Standard
- Identical to held-out ([JUDGING.md — §8](../../standards/JUDGING.md)): `>= 1` signing point, `>= 1` valid test with a full-value assertion, assertions placed on processed results, visually observable, stub-calibrated, and LLM-reviewed.
- **Unified judging self-check**: Offline lint blocks assertions on `presentation` / `aux` fields and literal `eq` over `>= 8` items. Post-sign checks run `judge_mask.selfcheck`; failing assertions return to design to split or replace. For already-sealed workspaces, build a mask via `montage-forge showcase judge-mask build --out logs/showcase/judge_mask.json`.
- **Count + content pairing (A4)**: Whenever a task asserts a summary count/badge (comment count, checklist `n/m`, date badge), the same task must also assert the underlying content.

### State-Transition Coverage Hints (Soft)
- For apps with `deps/statemodel.json`, run `montage-forge showcase hints` (`lib/sm_coverage.py`) to list signed-but-untested state transitions and cascades (`logs/showcase/coverage_hints.json`) as ranking hints when choosing task designs.

### Natural, Recordable Task Design
- Start every task with a single user-goal sentence. Begin from the home page, navigate strictly by clicking visible links (no URL jumps), and drive a real cursor.
- Typical length: **6–15 steps** (up to **20 steps** for same-page single-step controls such as dropdowns/switches).
- Dwell `>= 1 s` on each step's result; avoid hidden preconditions, no-op steps, and long idle waits. Never create pure navigation tasks.

### Signing & Synchronized Recording Workflow
1. **Design & offline lint**: Author candidate showcase tasks targeting open F/D gaps (mechanically via `tools/showcase/sc_design.py` or agent-authored), and verify with `sc_common.lint` (goal sentence, start-from-home, no URL jumps, step budget, prompt-leakage check, step-signature dedup, presentation/aux checks).
2. **Dual-run sign + synchronized recording (`montage-forge showcase sign`)**:
   - **Run 1 (unrecorded probe)**: executes steps, populates `$GT` placeholders, and drops step-effect assertions that did not change on their writer step.
   - **Run 2 (recorded pass)**: executes the exact same steps while recording a silent `1280 × 800` `.mp4` with visible cursor, runs `frames_check` (non-empty video, timestamp alignment, non-blank frames, inter-step pixel change, dead-zone and intro-lag limits), and freezes only assertions matching across both runs.
   - For desktop UIA apps managing `ffmpeg` directly, use `tools/lib/rec_ffmpeg.py` (deployed via `montage-forge lib deploy-readkit`) for CFR timestamp alignment.
   - Below-fold asserted results auto-scroll into view via real mouse-wheel scrolling when `tier_config.showcase.reveal` is enabled (`REVEAL_LOCATORS`).
3. **Structured video directories (`lib/demos.py`)**: Attempts write to `demos/attempts/<tid>/`; failures move to `demos/rejected/`; merged tasks promote to `demos/final/<tid>.mp4`; pruned tasks move to `demos/pruned/`. Gate 3, `demo_manifest.json`, and bundle export read strictly from `demos/final/`.
4. **Post-sign check & LLM review**: Verify with `montage-forge showcase judge-mask check`, naive-stub calibration, and `montage-forge heldout review --src showcase` (audited overrides via `montage-forge review override add --src showcase`). Merge passing tasks into `tasks/ledger.json` (`src = "showcase"`).

### Minimal-Cover Video Pruning Before Freeze (`montage-forge showcase prune`)
Run **after Gate 2 passes and before Gate 3 (`montage-forge showcase seal`)**:
1. Drops tasks covering only retired/out-of-scope units (unless uniquely covering a held-out **A6** feature-gate element).
2. Solves minimal set cover preserving `>= 1` recording for every live F/D gap and every held-out **A6** element (writes `logs/showcase/prune/PRUNE.md` and `PRUNE.json`).
3. Gate 3 blocks sealing if video count exceeds `lower_bound × 1.3` (configurable via `tier_config.showcase.prune`) or the report is stale.
4. `montage-forge showcase prune --apply [--keep-extra tid,...]` updates `FREEZE_CANDIDATES.json` and moves pruned videos to `demos/pruned/` without deleting files or mutating `ledger.json` (`--restore` reverts).

### Stage 3 Completion
Once all F and D gaps are closed or waived and both Gate 2 and Gate 3 pass, run `montage-forge showcase manifest` to export `logs/showcase/demo_manifest.json` and hand off to Stage 4.

## Commands

| Action | Command | Notes |
|---|---|---|
| Sign + record one task | `montage-forge showcase sign --tid <id> --mech mech.<mod>:<Cls> --endpoint http://127.0.0.1:<port>` | Probe pass + synchronized video recording + `frames_check` |
| Coverage hints | `montage-forge showcase hints [--no-write]` | Writes `logs/showcase/coverage_hints.json` (when `statemodel.json` exists) |
| Judge self-check / mask | `montage-forge showcase judge-mask check` / `build --out logs/showcase/judge_mask.json` | Verifies showcase assertions under unified judging core |
| Gate 2 (showcase) | `montage-forge gates gate2 [--dry]` | Checks F >= `95%`, deep deps `100%`, category/dim floors, consistency, dedup, leakage -> `gate_pass_2.json` |
| Minimal-cover prune | `montage-forge showcase prune [--ratio 1.3]` / `--apply` / `--restore` | Exit `4` if over `lower_bound × ratio` |
| Demo directory tool | `montage-forge showcase demos status` / `export --out <bundle>/demos` | Exports flat `demos/final/` videos for bundle handoff |
| Gate 3 (seal) | `montage-forge showcase seal --app . --mech mech.<mod>:<Cls> --endpoint <url>` | Verifies `.mp4` + `frames_check`, writes `gate_pass_3.json` + `tasks/judge_version.json` |
| Export demo manifest | `montage-forge showcase manifest` | Exports `logs/showcase/demo_manifest.json` for Stage 4 |

## Exit Gates & Handoff to Stage 4
- **Exit Gates**: [GATES.md — Gate 2 & Gate 3](../../standards/GATES.md) (`gate_pass_2.json`, `gate_pass_3.json`).
- **Handoff**: Frozen showcase tasks (`tasks/ledger.json`, `tasks/manifest.json`, `oracle_generation/`), `demos/final/*.mp4`, `logs/showcase/demo_manifest.json`, and evidence-backed waivers.
