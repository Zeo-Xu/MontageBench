# Stage 4: Held-Out (`40_heldout`)

> Gate conditions: [GATES.md — Held-Out Gate / Preflight / Acceptance Thresholds](../../standards/GATES.md) · Policy: [POLICY.md](../../standards/POLICY.md).

## Inputs
- **Start condition**: Stage 3 showcase **F** and **D** gaps are all closed or waived, and both Gate 2 and Gate 3 have passed.
- Demonstrated feature cells and dependency equivalence classes from `logs/showcase/demo_manifest.json` (strict testable scope; undemonstrated behaviors are never tested).
- Frozen showcase tasks (targets for `twin` links).

## Task Design Rules
- Held-out tasks test generalization with fresh inputs and fresh entities, **without video recording**, and form the primary benchmark score.
- Single-feature, rules, and robustness tasks derive from demonstrated feature cells; lifecycle, dataflow, deep-dependency (`T`), multi-entity, state-machine, and cross-view consistency tasks derive from demonstrated dependency patterns.
- Pure copy -> paste chains and cross-tool file transfers (**NP-01..05**) never generate F/T tasks; test copy and target processing separately.
- Every task records a `twin` link and `category × dimension` tags. Free-text inputs vary freely; enum/dropdown values must be demonstrated in showcase videos.
- **`tool_hub` scope filtering**: Filters catalog, denominators, task generation, and ledger through `tools/lib/scope_filter.py` when `exploration/precrawl_scope.json` exists.
- **Single-task quality standard**: Identical to Stage 3 ([JUDGING.md — §8](../../standards/JUDGING.md)).

## Steps

### 0. Prepare Naive Stub & Field Configuration
- Scaffold and verify the minimal red-team naive stub (`mech/naive_stub.py`):
  ```bash
  montage-forge heldout stub-gen gen --app .
  # Implement direct-action -> direct-result handlers in mech/naive_stub.py
  montage-forge heldout stub-gen check --app .
  ```
- Set `"heldout_enabled": true` in `tier_config.json`, register field types (`unit_label`, `name_text`, `num`, `indent_tab_width`, `empty_select`, `paragraphs`, input fields, `aux`, shell fields; see [TIER_CONFIG.md](../../standards/TIER_CONFIG.md)), and document rationales in `logs/heldout/FIELD_LABELS.md`.

### 1. Initialize Gap Ledger & Catalog
- Build the held-out catalog (`montage-forge heldout gen catalog --app .`) and initialize/refresh the gap ledger (`montage-forge heldout gapbook init` / `refresh` -> `logs/heldout/gaps.json`).

### 2. Gap-Driven Task Generation & Offline Lint
- Generate candidate tasks for open gaps (`montage-forge heldout gen build` / `single` / `tstate`, or agent-authored task JSONs conforming to [SCHEMAS.md](../../standards/SCHEMAS.md)).
  - **Receipt conformation (`heldout_receipt.conform`)**: For deep-dependency `T` tasks carrying a dependency signing receipt, preserve op, arg keys, and control-identity args while substituting fresh entities/inputs for data args.
  - **Coverage hints**: When `logs/showcase/coverage_hints.json` exists, prioritize signed state transitions not yet exercised in showcase tasks.
- Run offline lint (`montage-forge heldout check --app . --ledger <candidate.json> --stage pre`): blocks shallow tasks, template buzzwords / leaked control IDs, showcase duplication, op-assertion mismatches, prompt leakage, weak assertions, and missing count-content pairings (patch existing tasks via `montage-forge heldout count-content fix --app .`).

### 3. Real-Machine Signing & GT Freeze (Single-Target Dual Run)
- Execute dual runs against the live original application (`montage-forge heldout sign <app> <tid> <port> mech.<mod>:<Cls>` — or step-by-step `montage-forge heldout probe-logic` -> `probe-states` -> `fill-gt`), with clock shift on run 2.
- Only assertions matching across both real-machine runs freeze. Design rejections and transient environment failures do not count toward waiver attempts; driver bugs are marked `driver_issue` (uncounted) and reopened via `montage-forge heldout gapbook reopen-driver` after fixing the driver.

### 4. Post-Sign Quality Gates (Mutant, Self-Check, Red-Team, LLM Review)
- Run post-sign verification:
  - `montage-forge heldout check --app . --stage post`
  - `montage-forge heldout mutant --app .` (discriminating-step sensitivity)
  - `montage-forge heldout selfcheck --app .` (judging self-consistency)
  - `montage-forge heldout redteam --app .` & `montage-forge heldout stub-calib --app .` (defeats no-op and echo naive stubs)
  - `montage-forge heldout review --app .` (LLM review & family clustering; audited overrides via `montage-forge review override add --src heldout`)
- Merge verified tasks into `tasks/ledger.json` and refresh `logs/heldout/gaps.json`. A gap unclosed after **2 real-device attempts** moves to `waiver_proposed` for human review (audit every attempt's true root cause before requesting waivers; see [POLICY.md](../../standards/POLICY.md)).

### 5. Pre-Freeze Preflight (`montage-forge heldout preflight --app .`)
- Runs checks **①–⑮** (see [GATES.md — Preflight](../../standards/GATES.md)), including check ⑫ (freeze lint for shell assertions and clipboard-residue expectations), check ⑭ (count-with-content pairing), and check ⑮ (presentation-normalization declarations).
- Check ⑪ (`prerun`) is optional by default (`FORGE_PRERUN=optional`) so Stage 4 freezes cleanly before any replica exists.
- Run final reseal (`montage-forge gates gate2-heldout --app . --heldout`) and generate the acceptance report (`montage-forge heldout acceptance` -> `logs/heldout/ACCEPTANCE.md`).

### 6. Freeze the Stage-4 Bundle
- Freeze into a new directory `<out_dir>/<app>_stage4_frozen/` (never overwrite an existing frozen bundle), write the judge provenance stamp (`montage-forge heldout freeze-stamp --app . --out <bundle>/judge_version.json`), and export flat showcase videos (`montage-forge showcase demos export --app . --out <bundle>/demos`). **Do not modify the driver or readkit after freezing.**

## Commands

| Action | Command |
|---|---|
| Generate / check naive stub | `montage-forge heldout stub-gen gen --app .` / `montage-forge heldout stub-gen check --app .` |
| Build catalog / generate tasks | `montage-forge heldout gen catalog --app .` / `montage-forge heldout gen build --app .` |
| Gap ledger operations | `montage-forge heldout gapbook init \| refresh \| status \| reopen-driver` |
| Approve waiver (human reviewer) | `montage-forge heldout gapbook waive --gap <id> --by <reviewer> --reason "..." [--category <cat>]` |
| Single-task real-machine signing | `montage-forge heldout sign <app> <tid> <port> mech.<mod>:<Cls>` |
| Offline / post-sign lint | `montage-forge heldout check --app . --stage pre \| post` |
| Count-content pairing check/fix | `montage-forge heldout count-content fix --app . [--apply]` |
| Mutant / selfcheck / redteam / review | `montage-forge heldout mutant` / `selfcheck` / `redteam` / `stub-calib` / `review` |
| Review / self-check override | `montage-forge review override add --src heldout ...` (or `--scope selfcheck`) |
| Pre-freeze preflight (①–⑮) | `montage-forge heldout preflight --app .` (exit `0` ready / `3` blocked / `2` error) |
| Final held-out reseal gate | `montage-forge gates gate2-heldout --app . --heldout` |
| Judge provenance stamp & report | `montage-forge heldout freeze-stamp --app . --out <bundle>/judge_version.json` & `montage-forge heldout acceptance` |

## Stage 4 -> Stage 5 Frozen Stage-4 Bundle Handoff Contract

| Artifact Path | Purpose |
|---|---|
| `tasks/ledger.json` & `tasks/manifest.json` | Frozen showcase + held-out tasks, steps, assertions, and family metadata |
| `demos/*.mp4` (flat export via `montage-forge showcase demos export`) | Showcase recordings only — the sole video input provided to candidate replica builders |
| `oracle_generation/` | Original-site dual-run frozen GT snapshots and `_nv` visibility tags |
| `mech/ops.json`, `fields.json`, `tier_config.json` | Operation table, field types / presentation-normalization declarations, and comparator config |
| `exploration/cells_a3.json`, `exploration/controls.json`, `deps/dep_graph.json` | Feature cells, control verdicts, and dependency graph |
| `gate_pass_{1,1b,2,3}.json` & `judge_version.json` | HMAC-signed gate passes and judging-core SHA provenance stamp |
| `logs/heldout/PREFLIGHT.md`, `logs/heldout/ACCEPTANCE.md` | Acceptance reports and waiver disclosure |
