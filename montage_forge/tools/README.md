# Tools: Directory Layout, Conventions, and Inventory

This directory contains the complete Stage 00–50 construction and evaluation toolchain for **MontageForge**, organized by pipeline stage, plus the unified CLI (`bin/montage-forge`), shared judging and Stage 5 libraries (`lib/`), the 93-API public `idloc` library (`idloc/`), runtime utilities (`runtime/`), and both offline test suites (`tests/`).

---

## 1. Directory Layout

| Directory | Contents |
|---|---|
| `bin/` | Unified CLI entry point (`montage-forge`) |
| `lib/` | Shared core libraries: readkit (`readkit`, `readkit_js`, `read_stable`), unified unit keys (`units`), comparators & judging (`comparators`, `judge`, `oracle_contract`, `present_norm`), HMAC receipts & probes (`receipts`, `probe`), `Mechanic` base classes (`mech_base`), Forge VM HTTP client (`guest_client`), and shared task/assertion rules (`rules`, `rules_content`, `aux_mislabel`, `count_content`, `freeze_lint`, `display_rules`, etc.) |
| `explore/` | Stage 1 (`10_explore`): state-graph crawl engine (`engine/`), per-cell crawl runner, stop-crawl saturation, pre-crawl scoping, browser storage tracer (`tracer/`), feature-cell derivation/fallback/reconciliation, A6 control probing, and hidden-control reveal discovery |
| `deps/` | Stage 2 (`20_deps`): read-view discovery, candidate generation & NP filtering, equivalence-class merging, scale budget & reload-dedup validation, E6 real-machine dependency signing, error-rate circuit breaker, factorized two-stage signing, state-model integration, dependency graph labeling, and pattern-library coverage checks |
| `showcase/` | Stage 3 (`30_showcase`): F/D gap-ledger coverage & linting, task design helpers, single-task signing + synchronized recording, judge self-check/masking, and minimal-cover pre-seal video pruning |
| `heldout/` | Stage 4 (`40_heldout`): held-out catalog & task generation, offline precheck, gap ledger, single-task real-machine signing & GT filling, mutant/self-check/red-team/LLM-review gates, naive-stub generation & calibration, pre-freeze checklist (`preflight`), optional replica prerun diagnostic, and acceptance summary |
| `idloc/` | Stage 5 (`50_drive_and_view`) shared 93-API public ID-Locator library (`kernel/` stdlib CDP + Windows UIA + Win32 `SendInput` + DSL + OS channels, `std/` primitives, `ext/` standalone single-file extensions, `CORE.sha256` immutability manifest) |
| `drive/` | Stage 5A/5B (`50_drive_and_view`): environment doctor (`doctor.py`), Step-0 `_nv` extractor (`nv_queue.py`), API index generator (`api_index.py`), `idloc` AST linter (`idloc_lint.py`), original-app prober (`probe_ids.py`), driver AST auditor (`da.py`), task runner (`run.py`), dual-run locker (`lock.py`), dead-path classifier (`dead_paths.py`), strict-rules generator (`strict_rules.py`), 7-slice spot-checker (`spot_check.py`), and evaluator-only replica ID checker (`idcheck.py`) |
| `view/` | Stage 5C (`50_drive_and_view`): 4-source Replica View compiler (`view_build.py`), candidate→verified publisher (`view_sync.py`), three independent read-only auditors (`view_contract.py`, `view_audit.py`, `view_pack_audit.py`), and deliverable packager (`view_pack.py`) |
| `gates/` | Deterministic HMAC-locked stage gates (`env_preflight`, `driver_lint`, `explore_gate1`, `deps_gate1b`, `showcase_gate2`, `check_done_deps`, `record_verify`, `frames_check`, `tier_config_check`, `gate_pass`, `stage5_gate4`, `stage5_gate5`, `stage5_gate_pass`) |
| `runtime/` | Workspace initialization (`init_app.py`), environment diagnostics (`env_doctor.py`), and reader reach-scope verification (`reader_scope_lint.py`, `reader_scope_probe.py`, `reader_scope_fixture.html`) |
| `tests/` | Offline unit and regression tests for Stages 00–40 (`montage-forge lib test` -> `tests/run_heldout_tests.py`) and Stage 50 + `idloc` + loopback CDP (`montage-forge lib test-stage5` -> `tests/test_stage5_suite.py`) |

**Import convention**: CLI scripts include a lightweight bootstrap adding `tools/{lib,heldout,gates}` to `sys.path`, allowing flat module imports across tools. The `--gates` argument on legacy-compatible entry points resolves to `tools/lib/` (`lib/forge_paths.py`), which houses both `judge` and `rules`.

---

## 2. Design Principles

- **Invoke tools as libraries — never vendor core tools into app workspaces**: An app workspace should contain only its driver (`mech/`), Forge VM helper scripts, `tier_config.json`, `fields.json`, and stage artifacts. Shared logic is imported from `tools/` or invoked via `montage-forge`.
- **Two tool classes (`must` vs. `ref`)**: Defined authoritatively in [lib/tool_classes.json](lib/tool_classes.json) (unlisted tools default to `ref`).
  - **`must`**: Normative gates, unit-key definitions, comparators, judging primitives, and signing/ledger core. Every app must run the identical version. Any temporary local override placed under `<workspace>/app_tools/` is automatically detected by `lib/overrides.py` and blocks preflight until explicitly approved by a maintainer.
  - **`ref`**: Reference implementations (crawlers, task designers, schedulers, runtime helpers) that may be copied, adapted, or overridden locally under `<workspace>/app_tools/`; overrides are logged for traceability without requiring approval.
- **Runtime readkit deployment**: Readkit and common Forge VM helper code are **not** copied into app workspaces; `lib/deploy_readkit.py` deploys them to the Forge VM at runtime and records a manifest (`rk_manifest.json`).
- **Read-only gates**: App workflows never edit files under `tools/gates/`. Gate passes (`gate_pass_<stage>.json`) are HMAC-signed and tied to gate script hashes.
- **Append-only field readers**: Fixing a field reader in an app driver requires adding a new versioned method and registering it in `FIELD_READERS` and `fields.json`; `gates/driver_lint.py` rejects in-place edits to previously registered reader versions so frozen ground truth remains reproducible.
- **Single source of truth**: Unified feature-cell unit keys live exclusively in `lib/units.py`, and assertion comparators live exclusively in `lib/comparators.py`.
- **Bundle provenance**: Frozen bundles record exact comparator/judge provenance in `judge_version.json` (`montage-forge heldout freeze-stamp`).

---

## 3. Unified CLI (`bin/montage-forge`)

Run `montage-forge help` or `montage-forge <stage> help` to list commands, and `montage-forge version` to print the active version and root path. Available stage namespaces:

- `env`: `doctor`, `init`, `preflight`, `reader-lint`, `reader-probe`
- `explore`: `crawl-cell`, `saturation`, `scope`, `rw-log`, `cells`, `fallback`, `compare-catalog`, `probe`, `conclude`, `reveal`
- `deps`: `views`, `candidates`, `classes`, `budget`, `reload-dedup`, `sign`, `graph`, `patterns`, `datamodel`, `factorize`, `breaker`, `mr-trial`, `statemodel`, `sm-merge`, `canon`
- `showcase`: `sign`, `demos`, `prune`, `seal`, `manifest`, `judge-mask`, `hints`
- `heldout`: `sign`, `gapbook`, `gen` (`catalog`), `check`, `count-content`, `probe-logic`, `probe-states`, `fill-gt`, `mutant`, `selfcheck`, `redteam`, `stub-gen`, `review`, `stub-calib`, `preflight`, `prerun`, `acceptance`, `freeze-stamp`
- `drive`: `doctor`, `nv-queue`, `api-index`, `idloc-lint`, `probe-ids`, `da`, `run`, `lock`, `dead-paths`, `strict-rules`, `spot-check`, `idcheck`
- `view`: `build`, `sync-evidence`, `contract`, `audit`, `pack`, `pack-audit`
- `gates`: `gate1`, `gate1b`, `gate2`, `gate2-heldout`, `gate4`, `gate5`, `pass`, `driver-lint`
- `review`: `override`
- `lib`: `overrides`, `units`, `units-key`, `deploy-readkit`, `comparators`, `field-class-expand`, `test`, `test-stage5`

---

## 4. Tool Inventory

Class tags below (`must` / `ref`) match [lib/tool_classes.json](lib/tool_classes.json) (tools not explicitly listed in `tool_classes.json` default to `ref`).

### 4.1 `tools/lib/` — Shared Libraries & Judging Core

| File | Class | Purpose |
|---|---|---|
| `units.py` | `must` | Unified unit-key family (`control_cell`, `used_cells`, `measured_cell`, `key`, `parse_key`) aligning exploration, showcase, and held-out layers |
| `comparators.py` | `must` | Authoritative comparator registry with built-in self-test (`montage-forge lib comparators`) |
| `judge.py` | `must` | Core assertion and task judge implementing the unified judging specification (bidirectional matching, five-state verdicts, ERROR semantics) |
| `oracle_contract.py` | `must` | Channel-agnostic oracle contract validation |
| `oracle_selftest.py` | `must` | Offline GT self-check (preflight checks ⑨–⑩; supports side-channel C/D handling) |
| `heldout_common.py` | `must` | Shared held-out difficulty definitions, deep-dependency denominators, lifecycle op normalization, and `arg_kind` defaults |
| `rules.py` | `must` | Task and assertion validation rules (side-channel rules, `units.parse_key` exemptions, canonical `T`-task caps) |
| `rules_content.py` | `must` | Content-category per-assertion validators |
| `aux_mislabel.py` | `must` | Detects mislabeled `aux` fields and `changed_by_task` consistency issues |
| `audit_contract_leak.py` | `must` | Contract-leak gate ensuring task specs expose only user-visible interface contracts |
| `count_content.py` | `must` | Enforces content-assertion pairing whenever a count field is asserted (A4) |
| `freeze_lint.py` | `must` | Pre-freeze task linter flagging shell-field assertions and clipboard-residual dependencies (preflight check ⑫) |
| `display_rules.py` | `must` | Checks held-out expectations for undemonstrated date, ordering, or numeric display rules and verifies account-preference baselines (preflight check ⑬) |
| `scope_filter.py` | `must` | Computes in-scope active pages and shell-effect classification shared by Gate 1, dependency candidates, and Gate 1b |
| `review_override.py` | `must` | Audited override registry (`montage-forge review override add / check`) for LLM review and self-check overrides |
| `overrides.py` | `must` | Shared-tool fingerprint registry, local `app_tools/` override auditing, and `judge_version.json` stamping (`montage-forge lib overrides`) |
| `tool_classes.json` | `must` | Authoritative `must` vs. `ref` tool classification manifest |
| `probe.py` | `must` | Real-machine diff probe and HMAC receipt signing (`.gate_secret` auto-generated on first use, never committed) |
| `receipts.py` | `must` | A5 receipt signing and verification (`driver_sig`, `step_sig`, stepwise states, semantic component version registry) |
| `readkit.py` | `must` | Python-side reading contract helpers (`finalize_snapshot`, `uia_visible2`, `_nv` visibility tracking) |
| `readkit_js.py` | `must` | Browser/Forge VM JS reading helpers (`RK2_JS`, `RKG_JS` viewport/geometry/reveal helpers) |
| `read_stable.py` | `must` | Pre-read stability wait, including automatic live-clock field detection |
| `deploy_readkit.py` | `must` | Runtime deployment of readkit (and optional `rec_ffmpeg.py`) to the Forge VM (`montage-forge lib deploy-readkit`) |
| `mech_base.py` | `must` | Abstract `Mechanic` base classes (`CDPMechanic`, `UIAMechanic`), `snapshot()` template method, `ObjectRegistry`, and `ACCOUNT_PREFS_BASELINE` hook |
| `demos.py` | `must` | Showcase video directory conventions (`demos/final/`, `attempts/`, `rejected/`, `pruned/`) and flat bundle export (`montage-forge showcase demos`) |
| `canon.py` | `ref` | Canonical dependency class mapping (`montage-forge deps canon` -> `deps/canon_map.json`) shared across Stage 2, Stage 3, and Stage 4 |
| `cell_cap.py` | `ref` | Effective feature-cell hard cap helper (300 default; up to 500 only with maintainer `gate_approvals` for `saas`/`native`) |
| `gate_approvals.py` | `ref` | Human-in-the-loop gate approval registry for Gate 1, Gate 1b, and held-out waivers/exceptions |
| `error_page.py` | `ref` | Shared HTTP/broken-page detection used across pre-crawl scoping, crawling, and Gate 1 |
| `forms.py` | `ref` | Loader for machine-readable app-form parameters in [profiles/forms.json](../profiles/forms.json) |
| `fields_map.py` | `ref` | Automatic suggestions for `page_alias`, `op_controls.idents`, and `data_args` in `fields.json` |
| `field_class_expand.py` | `ref` | Expands wildcard keys in `tier_config.field_class` into exact observed field keys (`montage-forge lib field-class-expand`) |
| `app_ext.py` | `ref` | App-level extension loader for custom readers, design hints, and auxiliary checks under `<workspace>/app_tools/ext/` |
| `guest_client.py` | `ref` | Lightweight stdlib HTTP client for optional Forge VM HTTP transport |
| `cdp_fast.py` | `ref` | Optional CDP driver accelerators (`wait_ready_inpage`, `try_fast`, `preroll`) with automatic fallback |
| `rec_ffmpeg.py` | `ref` | Forge VM `ffmpeg gdigrab` screen recorder and host-side `HostRecorder` sync helper for heavy UIA desktop apps |
| `reveal_hook.py` | `ref` | Automatic scroll-into-view hook during showcase recording when asserted elements lie below the fold |
| `nd_readers.py` | `ref` | Declaration and structural verification of non-deterministic readers |
| `present_norm.py` | `ref` | Declaration, structural checks, and reference implementations for presentation-normalization tiers |
| `mode_fields.py` | `ref` | Maps page calculation modes to active input fields |
| `split_struct.py` | `ref` | Splits whole-structure assertions to changed keys only |
| `twin_anchor.py` | `ref` | Selects the closest showcase `twin_of` anchor for held-out tasks by page × operation overlap |
| `sm_coverage.py` | `ref` | Soft state-transition coverage hints for showcase task design (`montage-forge showcase hints`) |
| `forge_paths.py` | `ref` | Canonical skill root path resolution, tools directory layout, and judging registry pinning |
| `stage5_common.py` | `must` | Stage 50 shared schemas, TSV atomic I/O, slice-SHA256, and anomaly-rate helpers |

### 4.2 `tools/explore/` — Stage 1 (Exploration)

| File / Dir | Class | Purpose |
|---|---|---|
| `saturation.py` | `must` | A2 stop-crawl saturation check (`montage-forge explore saturation`): compares each round against cumulative union (< 2% threshold, form-specific min/cap rounds) |
| `derive_cells.py` | `must` | Unified derivation of feature cells `(page, canonical_control_key, value_class)` from raw crawl inventories (`montage-forge explore cells`) |
| `cell_fallback.py` | `must` | Determines whether A3 automatic derivation passes or requires manual catalog fallback (`montage-forge explore fallback`) |
| `ctl_probe.py` | `must` | A6 control probe (`montage-forge explore probe` / `conclude`): classifies every in-scope control into `effect`, `no_effect`, `untestable`, or `exhausted` with signed receipts |
| `engine/` | `ref` | App-agnostic state-graph crawl engine (`engine.py`, `matrix.py`, `backend_{base,cdp,uia,sim}.py`); see [explore/engine/README.md](explore/engine/README.md) |
| `tracer/` | `ref` | Browser storage/network read-write tracer (`tracer.py`, `guest/df_hook.js`) used during crawling (`montage-forge explore rw-log`) |
| `crawl_cell.py` | `ref` | Single-cell crawl runner applying form parameters from `profiles/forms.json` (`montage-forge explore crawl-cell`) |
| `precrawl_scope.py` | `ref` | Pre-crawl census, trial crawl, cell-count estimation, `tool_hub` detection, and stratified page selection (`montage-forge explore scope`) |
| `compare_catalog.py` | `ref` | Reconciles derived feature cells against an existing catalog (`montage-forge explore compare-catalog`) |
| `reveal.py` | `ref` | Discovers setup sequences that expose hidden controls (`montage-forge explore reveal`) |

### 4.3 `tools/deps/` — Stage 2 (Dependency Discovery)

| File | Class | Purpose |
|---|---|---|
| `scale.py` | `must` | Scale defense: reader families, writer groups, shallow-dependency sampling, budget & merge-health gate (`montage-forge deps budget`), and `reload_dedup.jsonl` schema validation (`montage-forge deps reload-dedup`) |
| `sign.py` | `must` | E6 real-machine dependency signer (`montage-forge deps sign`): single-pass check + confirmation rerun, shared baseline, random-view guard, representative review, and `--mode multi_read` |
| `candidates.py` | `ref` | Read-view learning (`montage-forge deps views`), candidate generation across combo/footprint/trace/reload sources, and NP-01..05 filtering (`montage-forge deps candidates`) |
| `classes.py` | `ref` | Equivalence-class merging (`montage-forge deps classes`) with automatic verdict carry-over |
| `graph.py` | `ref` | Builds the labeled dependency graph (`montage-forge deps graph` -> `deps/dep_graph.json`) with 18 categories, 7 dimensions, and depth tags |
| `ui_diff.py` | `ref` | Filters transient UI/navigation-only diffs (NP-06 / NP-nav) and tags account-level diffs before graph construction |
| `patterns.py` | `ref` | Post-discovery dependency pattern-library coverage check (`montage-forge deps patterns`) |
| `datamodel.py` | `ref` | Soft `entity × reader` data-model consistency check (`montage-forge deps datamodel`) |
| `factorize.py` | `ref` | Factorized two-stage signing (`montage-forge deps factorize`): `attr_map`, `attr_view`, automatic holdout validation (`deps_mode_auto.json`), and prediction guardrails |
| `statemodel.py` | `ref` | State-model skeleton init, schema check, and candidate augmentation (`montage-forge deps statemodel`) |
| `sm_merge.py` | `ref` | Merges externally signed state-model candidates and receipts into the workspace (`montage-forge deps sm-merge`) |
| `breaker.py` | `ref` | Signing error-rate circuit breaker (`montage-forge deps breaker status / scan / resume`) |
| `mr_trial.py` | `ref` | Side-by-side trial comparing single-read vs. one-write multi-read signing (`montage-forge deps mr-trial`) |

### 4.4 `tools/showcase/` — Stage 3 (Showcase Tasks & Recording)

| File | Class | Purpose |
|---|---|---|
| `sc_common.py` | `must` | Unified F/D showcase gap ledger (`logs/showcase/gaps.json`), coverage computation shared with Gate 2, offline linting, and `demo_manifest.json` export (`montage-forge showcase manifest`) |
| `sign_record.py` | `must` | Single-task real-machine signing + synchronized screen recording (`montage-forge showcase sign`): probe pass fills `$GT`, recording pass runs `frames_check`, freezes on two-pass agreement; includes offline re-judging for assertion-only fixes |
| `judge_mask.py` | `must` | Showcase judge self-check and frozen-bundle visibility-mask builder (`montage-forge showcase judge-mask`) |
| `sc_prune.py` | `must` | Minimal-cover showcase video pruning prior to sealing (`montage-forge showcase prune`), preserving all live F/D gaps and A6 catalog elements (greedy + optional HiGHS MILP) |
| `sc_design.py` | `ref` | Mechanical task designer (D-chains, per-page F-batches, `$GT` step assertions) and agent design briefs |

### 4.5 `tools/heldout/` — Stage 4 (Held-Out & GT Freeze)

| File | Class | Purpose |
|---|---|---|
| `heldout_gate.py` | `must` | Unified held-out gate, quality auditor (`H1`/`H2`/`H4`/stub calibration), unit-key scoring definitions (`page::cell`, deferred exclusions), and demo-occurrence cache |
| `gapbook.py` | `must` | Unified held-out gap ledger (`logs/heldout/gaps.json`, `montage-forge heldout gapbook`) with wildcard page matching and waiver handling |
| `heldout_check.py` | `must` | Offline held-out gate (`montage-forge heldout check --stage pre / post`) |
| `judge_selfcheck.py` | `must` | Oracle judging self-consistency gate (`montage-forge heldout selfcheck`) |
| `redteam.py` | `must` | Red-team naive-stub gate (`montage-forge heldout redteam`) |
| `stub_calib.py` | `must` | Offline naive-stub calibration (`montage-forge heldout stub-calib`) |
| `preflight.py` | `must` | Pre-freeze checklist ①–⑮ (`montage-forge heldout preflight`; exit 0 ready / 3 blocked / 2 error) |
| `prerun.py` | `must` | Optional post-hoc replica diagnostic runner (`montage-forge heldout prerun`) |
| `acceptance.py` | `must` | Generates the acceptance summary report (`montage-forge heldout acceptance`) |
| `gen_heldout.py` | `ref` | Catalog builder, task generator, merger, and `tstate` opportunity finder (`montage-forge heldout gen` / `catalog`) |
| `heldout_gen.py` | `ref` | Held-out authoring backend invoked by `gen_heldout.py` |
| `sign_task.sh` | `ref` | Single-task real-machine held-out signing script (`montage-forge heldout sign`) |
| `heldout_precheck.py` | `ref` | Offline pre-run task precheck |
| `heldout_llm_review.py` + `*_prompt.txt` | `ref` | LLM task review gate and task-family clustering (`montage-forge heldout review`) |
| `probe_logic.py` | `ref` | Real-machine differential probe for declared logic points (`montage-forge heldout probe-logic`) |
| `probe_states.py` | `ref` | Real-machine N-run replay capturing GT state traces (`montage-forge heldout probe-states`) |
| `fill_gt.py` | `ref` | Populates `$GT` placeholders from real-machine observations (`montage-forge heldout fill-gt`) |
| `mutant_check.py` | `ref` | Offline mutant sensitivity gate (`montage-forge heldout mutant`) |
| `stub_gen.py` | `ref` | Red-team naive-stub generator and pre-start verifier (`montage-forge heldout stub-gen`, using `templates/heldout/naive_stub_template.py`) |
| `count_content_fix.py` | `ref` | Checks and patches missing content assertions paired with count assertions (`montage-forge heldout count-content`) |
| `heldout_receipt.py` | `ref` | Reuses signed dependency receipts for held-out `T`-type tasks |
| `heldout_llm_review.py` | `ref` | LLM task review gate and family clustering (`montage-forge heldout review`, using `heldout_llm_review_prompt.txt` & `heldout_llm_families_prompt.txt`) |

### 4.6 `tools/gates/` — Stage Gates

| File | Class | Purpose |
|---|---|---|
| `env_preflight.py` | `must` | **Gate A** (`montage-forge env preflight`): runs `driver_lint`, `montage-forge lib overrides check`, and `tier_config` validation; `--live` adds an online driver check |
| `driver_lint.py` | `must` | **Gate A** static driver linter (`montage-forge gates driver-lint`): requires `VIS_MAP`, `_nv` emission, and append-only `FIELD_READERS` |
| `explore_gate1.py` | `must` | **Gate 1** (`montage-forge gates gate1`): recomputes A2 saturation, validates cell cap/fallback/A6 control receipts, writes `gate_pass_1.json` and `exploration/gaps_F.json` |
| `deps_gate1b.py` | `must` | **Gate 1b** (`montage-forge gates gate1b`): verifies all 5 dependency-gate rules and `reload_dedup`/`entity_irrelevant` schemas, writes `gate_pass_1b.json` and `deps/gaps_D.json` |
| `showcase_gate2.py` | `must` | **Gate 2 (Showcase)** (`montage-forge gates gate2`): verifies F/D ledger coverage and per-task consistency against `gate_pass_1` + `gate_pass_1b`, writes `gate_pass_2.json` |
| `check_done_deps.py` | `must` | **Gate 2 (Held-Out Reseal)** (`montage-forge gates gate2-heldout --heldout`): final held-out reseal check for Stage 4 |
| `record_verify.py` | `must` | **Gate 3** (`montage-forge showcase seal`): rebuilds manifest, verifies dual-run recordings, writes `tasks/judge_version.json` and `gate_pass_3.json` |
| `gate_pass.py` | `must` | Stage 1–3 HMAC hard-lock verifier enforcing authorized stage writers and optional gate pinning |
| `stage5_gate4.py` | `must` | **Gate 4** (`montage-forge gates gate4`): verifies `idloc-lint`, `da --all --post-lock`, `dead-paths`, locked held-out tasks, `nv_review_queue`, `state_rules_evidence`, and `[HITL STOP #1]`; writes `gate_pass_4.json` anchoring `tool_gap_sha256` |
| `stage5_gate5.py` | `must` | **Gate 5** (`montage-forge gates gate5`): verifies `gate_pass_4`, `tool_gap_sha256`, all 3 view audits, fresh `spot_check_report.json`, and `[HITL STOP #2]`; writes `gate_pass_5.json` sealing `taskbook/*` |
| `stage5_gate_pass.py` | `must` | Unified Stage 1–5 HMAC verifier (`montage-forge gates pass --verify 1\|1b\|2\|3\|4\|5`) delegating `1\|1b\|2\|3` to `gate_pass.py` and verifying `4\|5` directly |
| `tier_config_check.py` | `must` | Validates `tier_config.json` schema and required fields |
| `frames_check.py` | `ref` | Pure-video step-aligned recording verifier (duration, resolution, timestamp alignment, blank frames, pixel diff, dead-zone & preamble checks) |

### 4.7 `tools/runtime/` — Workspace & Execution Utilities

| File | Class | Purpose |
|---|---|---|
| `env_doctor.py` | `ref` | Stdlib-only readiness checker (`montage-forge env doctor`) verifying Python 3.10+, system binaries, optional packages, LLM backend, and optional live Forge VM / CDP endpoints |
| `init_app.py` | `ref` | Initializes a new MontageForge app workspace (`montage-forge env init --app <name> --form <form>`) |
| `reader_scope_lint.py` | `ref` | Stage 0 static lint checking `SNAP_JS` readers for reach-scope hygiene (`montage-forge env reader-lint`) |
| `reader_scope_probe.py` | `ref` | Stage 0 dynamic reach-scope probe executing driver readers against `reader_scope_fixture.html` (`montage-forge env reader-probe`) |
| `reader_scope_fixture.html` | `ref` | Standard HTML fixture page used by `reader_scope_probe.py` |

### 4.8 `tools/idloc/`, `tools/drive/`, and `tools/view/` — Stage 5 (`50_drive_and_view`)

| Path | Class | Purpose |
|---|---|---|
| `idloc/kernel/` | `must` (`CORE.sha256`) | Stdlib-only CDP engine (`_SimpleWS`, `cdp_backend.py`, `cdp_js.py`), Windows UIA + Win32 `SendInput` (`uia_backend.py`, `win_input.py`), locator & `state_rules` DSL (`locator_dsl.py`), OS channels (`os_channels.py`), backend router (`backends.py`), and low-level primitives (`primitives.py`) |
| `idloc/std/` | `must` (`CORE.sha256`) | 93 generic public primitives (`primitives.py`, exposed via `idloc/__init__.py`) indexed in [standards/IDLOC_API.md](../standards/IDLOC_API.md) |
| `idloc/ext/` | `ext` (linted) | Standalone single-file generic extensions (`<verb>_<object>.py`); verified by `montage-forge drive idloc-lint` |
| `drive/idloc_lint.py`, `da.py`, `nv_queue.py`, `probe_ids.py`, `lock.py`, `dead_paths.py`, `strict_rules.py`, `spot_check.py` | `must` | Core Stage 5A/5B audit, probe, dual-run locking, dead-path classification, strict-rules, and 7-slice spot-check tools |
| `drive/doctor.py`, `api_index.py`, `run.py`, `idcheck.py` | `ref` | Stage 5 preflight diagnostics, API index generator, single-task runner, and evaluator-only replica ID checker |
| `view/view_build.py`, `view_sync.py`, `view_contract.py`, `view_audit.py`, `view_pack.py`, `view_pack_audit.py` | `must` | Stage 5C 4-source view compiler, candidate→verified atomic publisher, 3 independent read-only view audits, and strict-whitelist deliverable packager |

### 4.9 Driver Templates & Tests

- **Driver templates** (`../templates/driver/` and `../templates/drive/`): Reference Stage 00–40 drivers (`web_cdp_driver.py`, `uia_driver.py`) plus Stage 50 starter profiles (`runtime_profile.{web,desktop}.json`), driver starters (`ops.py`, `fields.py`, `task_template.py`), and `ext_atom_template.py`.
- **Test suites** (`tools/tests/`):
  ```bash
  montage-forge lib test           # Stages 00–40 unit & regression tests
  montage-forge lib test-stage5    # Stage 50 + idloc + loopback CDP tests
  # or selectively:
  python3 tools/tests/run_heldout_tests.py --only units,comparators_selftest,driver_lint
  ```
  Subdirectories mirror the toolchain: `tests/explore/`, `tests/deps/`, `tests/showcase/`, `tests/heldout/`, `tests/runtime/`, plus top-level tests for `lib/` (`units`, `readkit`, `mech_base`, `receipts`, `driver_lint`, `deploy_readkit`, `overrides`, `cdp_fast`, etc.) and shared fixtures under `tests/fixtures/`.
