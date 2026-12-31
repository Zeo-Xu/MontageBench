# Stage 2: Dependency Discovery (`20_deps`)

> Based on candidate extraction, equivalence-class signing, delayed-effect rules, and the dependency pattern library. Taxonomy: [DEP_PATTERNS.md](../../standards/DEP_PATTERNS.md); gate conditions: [GATES.md — Gate 1b](../../standards/GATES.md); policy: [POLICY.md](../../standards/POLICY.md).

## Inputs
- Stage 1 outputs: feature cells, writer operations, read views (including reload views), and crawl read/write traces.

## Steps

Complete dependency discovery and Gate 1b before dispatching showcase tasks. **A 2-hour timeout is warning-only**: never truncate the signing set or auto-waive remaining candidates; finish signing before closing Gate 1b (see [GATES.md — Gate 1b](../../standards/GATES.md)).

### 0. Pre-Check Read-View Completeness (Fail Fast)
- Immediately after `montage-forge deps views` writes `deps/read_views.json`, it runs `deps_gate1b.check_read_views`: every page containing a writer must have a read view, and when `reload_op` is defined, every `kind=view` page must also have a `<page>@reload` view (hand-added state/tool pages are frequently missed). Missing views exit with code `4` and list the missing pages.
- `montage-forge deps candidates` re-runs the same check at startup (in case `deps/read_views.json` was edited directly) and refuses to generate candidates until resolved. Maintainer waivers use `gate1b_waive.reload_views_missing` in `gate_approvals`; Gate 1b enforces the same check at exit.

### 1. Build Dependency Candidates
Tag every candidate with its provenance (`sources`). **Writers** = probe-verified effective controls **plus** data-write driver ops lacking a crawled cell (archive, restore, rename, check, list/folder/tag CRUD, sourced from `mech/ops.json` + `fields.json` `op_controls`, using real call examples from existing tasks or marking `steps_todo`):
- **Writer x Read-View combinations**: Capped across **all** forms via `combo_view_cap` (default `3` for `toolsite` / `single_webapp`). Keep the top-3 read views by footprint overlap per writer, keep 1 reload/reopen view per reader family (reload views are always retained), never drop already-verdicted candidates, and guarantee >= `1` candidate per read view.
- **Upfront entity binding**: Bind each writer to `writer_entity` and `writer_attr` during candidate generation (preferring agent-edited entries in `deps/datamodel.json`, falling back to op noun/identity tables and then effect-field families).
- **Footprints**: Intersect fields changed by the writer with each read view's projected fields.
- **Crawl R/W trace (dataflow)**: Enabled for `toolsite` and `electron`; `saas` uses footprints only; `native_desktop` omits tracing (see `profiles/forms.json`).
- **In-scope actual pages (`tools/lib/scope_filter.py`)**: Consistent with Gate 1 — out-of-scope read-view pages are excluded; writers appearing only on out-of-scope pages (`*` writers evaluated by actual pages of same-family/same-name controls) are excluded (`writers_excluded.jsonl`, `reason=out_of_scope`); writers whose sole effect is shell/appearance fields are excluded (`reason=no_substantive_effect`). Gate 1b applies the same filter when emitting **D** gaps.
- **Tool hubs (`tool_hub`)**: Generate only intra-tool (same-page + reload) and site-wide state (cross-page cookie/theme/global-setting trace) candidates; omit cross-tool combo/footprint candidates (`deps_scope=tool_hub`, see [profiles/README.md](../../profiles/README.md)).
- **State-model candidates (`tools/deps/statemodel.py`, [SCHEMAS.md](../../standards/SCHEMAS.md))**: For applicable forms (`native_desktop`, `electron`, `web_local`; disabled by default for `single_webapp`, `toolsite`, `saas`, `tool_hub`, toggleable per app via `deps_cfg.statemodel`), author `deps/statemodel.json` describing entity state machines (states from snapshot fields, transitions from driver ops/controls), preconditions/gates, entity relations & cascades, settings, and optional `constraints` (used as held-out boundary material only, not gated).
  - Run `montage-forge deps statemodel init` (generates skeleton) -> agent completes -> `montage-forge deps statemodel check` (invalid structure is ignored) -> `montage-forge deps statemodel gen` (dry-run preview).
  - `montage-forge deps candidates` merges it automatically:
    - **Direct tier** (`a` transitions x readers, `b` gated sequencing, `c` relation cascades, conditional x write `d`): all enter candidates (`sources: statemodel:<kind>`), bypass `combo_view_cap` (restoring capped edges), and count toward the budget gate. Existing edges simply append provenance/target fields; edges needing distinct setup or read steps produce variants (`S...`, `sm_group`, own class).
    - **Gap-fill tier** (`e` reload persistence, pure-switch `d`): `<= 5` groups per app, sharing the pattern-library `<= 2` probes/pattern quota. Rule `e`: persistence across reload defaults to non-persistent unless backed by a reload receipt from the same writer. Gated ops automatically prepend prerequisite writers in setup (e.g., delete before restore). Report written to `deps/statemodel_gen.json`.

### 2. Remove Non-Dependency Edges (NP-01..06)
- Tag non-dependency bridges — clipboard hops, cross-tool file transfer, one-way export — as **NP-01..05** and exclude them from the dependency graph while keeping audit records in `deps/np_removed.jsonl`.
- **Transient UI state (NP-06)**: Opening/closing menus, popovers, panels, or dropdowns, hover, focus, scroll, selection highlight, toasts, and same-page diffs confined to the popover itself are filtered automatically before graph construction by `montage-forge deps graph` (`tools/deps/ui_diff.py`, extensible via `tier_config.deps_cfg.np06`; override false positives with `{"keep": true}` in `deps/labels.json`). See [DEP_PATTERNS.md](../../standards/DEP_PATTERNS.md).
- **UI / page / navigation-only signing diffs (`ui_diff.ui_judge`)**:
  - Diff confined to transient UI fields -> reclassify to `no_dep` (`NP-06`).
  - Diff confined to page/navigation fields or reader location (`location` / `url` / `route`) -> `NP-nav` (recorded in receipt `np`, `np_why`, `verdict_raw`). A location field whose new value contains the written string (e.g., breadcrumb updating after rename) does **not** count as page navigation.
  - Diff confined to account-level persistent UI fields (default: `sidebar`) on **shared-account SaaS apps** where `reset()` cannot restore them (default `form=saas`, configurable via `deps_cfg.ui_diff.account_state`) -> keep verdict, tag `account_state`, and block at Gate 1b for reviewer registration ([POLICY.md](../../standards/POLICY.md)). On locally resettable apps (`native_desktop`, `electron`, `toolsite`), persistent sidebar/view state is a genuine Class 9 dependency and stays `dep`.
  - Before tagging `account_state`, exclude navigation writers (clicking a nav button without setting a value -> `NP-nav`); only collapse/pin/preference controls take `account_state`. A data write (rename, change priority) whose diff appears only in the sidebar is a **`read_gap`** (add a proper reader and re-sign).
  - **Verify the write actually took effect**: If the writer is a value-selecting control (`select`, `set_status`, or unit key containing `=value`) yet the diff is UI-only and the receipt shows only a menu opening or no value passed -> `write_incomplete` (`probe_error`, fix write step and re-sign; do not file as NP).
  - **Empty-value read failures (`read_fail`)**: If business fields only toggle between empty values (`""` / `[]` / `{}` <-> `null`) or the write run reads empty, or if a popup/menu opens during the write run and fields drop from empty to unreadable -> classify as `read_fail` (`probe_error`: dismiss popup with `Esc` / wait for render / fix reader and re-sign). Graph construction applies these rules retroactively to prior receipts; Gate 1b lists `read_fail_classes` and `read_gap_classes` and fails if non-empty.
  - Field classification follows `field_class` and `tier_config.deps_cfg.ui_diff` (`ui_fields`, `nav_fields`, `location_fields`, `account_fields`, `enabled`). Note: `view` is not a location field by default (e.g., archiving a card also closes its detail modal); add `view` to `location_fields` only for apps where views are distinct pages.

### 3. Equivalence-Class Merging (Scale Guardrails)
- **Merge key**: `writer_group (entity x attr) + reader_family + reader_distance + read_op` (`granularity=family`, `tools/deps/scale.py`). SaaS apps do **not** merge (signed individually; derived pages `@opened` / `@selected` / `@view` still group identical controls with their base page at 1 representative per group via `deps_cfg.derived_writer_merge`). `tool_hub` uses `op` granularity (`write_op + entity x read_view`).
- **Reader families**: Read views of the same `kind` with complete-linkage projected-field Jaccard >= `0.8` merge into one family (e.g., multiple output formats of one table or multiple grouped views of one list). Override or disable via `tier_config.deps_cfg.reader_families`; inferred families are saved in `classes.json` (`_families`).
- **Same-page shallow sampling**: Classes that are same-page, unmatched by the pattern library on writer text, and unedited in `labels.json` (projected Class 16) sign only **2 classes per reader family**; the rest are marked `shallow_sampled`.
- **Rule C (`entity_irrelevant`)**: Combo-only candidates (no footprint, trace, pattern, or driver-op evidence) whose reader family projects no fields of the writer's entity are moved to `deps/entity_irrelevant.jsonl` (verdicted candidates are never dropped). Spot-check **1 candidate per writer group**; if it signs `dep`, re-run `montage-forge deps classes` to expand the whole group.
- **Reload deduplication (opt-in, off by default)**: Requires explicit maintainer approval (`reload_dedup` in `gate_approvals/<app>.json`) because cross-reload-family verdicts diverge ~50% of the time. When enabled, keeps 1 reload family per writer group and records the rest in `deps/reload_dedup.jsonl`.
- **Carry-forward existing verdicts**: If `deps/verdicts.json` exists, candidate-level direct verdicts are preserved, classes decidable from signed members close immediately, mixed-verdict classes expand to prior equivalence classes, and unchanged classes keep their class IDs (report: `deps/carry_report.json`; `changed` must be `0`).
- **Capped-candidate retention**: Even after `combo_view_cap`, every read view keeps >= `1` candidate; capped candidates are logged in `deps/cap_skipped.jsonl`.

### 3b. Scale Budget Gate (`montage-forge deps budget`)
`montage-forge deps sign` runs this automatically before full signing (any custom signing wrapper **must** invoke `montage-forge deps budget` first; exit code `4` = blocked).
- **Estimated time** = `pending_count x runs_per_candidate x seconds_per_run` (measured from this app's receipts).
- **Blocks** if **unconcluded pending classes > feature-cell count** OR **estimated time > 2 hours** (counting only unconcluded classes — signed, `no_dep`, waived, absent, and inherited verdicts are excluded). Only a maintainer entry `sign_budget` in `gate_approvals/<app>.json` overrides the block.
- **Merge health**: `merge_degraded` (fewer than `50%` of writers bound to an entity, ignored for `tool_hub`) blocks signing. `pending_classes / writers > 0.8` emits a warning: enrich entity bindings and reader families via `montage-forge deps datamodel` before re-running `candidates` and `classes`. Gate 1b re-checks the same budget and verifies receipts for every signed class.

### 3c. Factorized Two-Stage Signing (`montage-forge deps factorize`, Auto-Trial Enabled)
Runs between `montage-forge deps classes` and `montage-forge deps sign` to predict class verdicts and sign only gaps/representatives:
- **Auto-mode evaluation**: `montage-forge deps classes` automatically runs holdout validation (`--no-auto-mode` to disable), writes `deps/deps_mode_auto.json`, logs `[deps_mode]` in `logs/PROGRESS.md` on mode changes, and reports in Gate 1b:
  1. **Passes threshold** (2-representative agreement >= `94%` AND predictable samples >= `60`) without explicit `"deps_mode": "class"` in `tier_config.json` -> activates `factorized` mode.
  2. **Agreement below threshold** -> falls back to per-class signing with reason logged.
  3. **Insufficient samples -> cold start**: Sign a small representative batch first — 1 pending class per `(entity.attr x reader_family)` cell, capped at `max(30, 10% of pending classes)` (largest cells first) via `montage-forge deps sign --coldstart --mech ... --endpoint ...`. Completion automatically re-runs holdout validation to pick `factorized` vs `class`. Explicit `tier_config.deps_mode` (`factorized` or `class`) overrides auto-selection.
- **Stage 1 (`deps/attr_map.json`)**: Maps each writer -> `entity.attr=value_class` (with side effects, provenance, receipt evidence). Agent-authored from statemodel/datamodel + `OP_SCHEMA` + probe diffs; unlisted writers auto-fill (`src=auto`). Also declares `status` (status value classes & status-dedicated views), `context` (setup landing ops), and `sig_fields`. If `deps/statemodel.json` exists, transitions (`entity.fsm=target`), cascades (`side`), and gates (`prereq`) auto-populate as `src=statemodel, sm_gen=true` (agent entries without `sm_gen` take precedence). Statemodel candidates use `sm:<group>` cell keys and sign 1 representative per cell.
- **Stage 2 (`deps/attr_view.json`)**: Maps `(value_class, reader_family, distance, setup_context)` -> `dep` / `no_dep` / `mixed` + representative (clean direct verdicts only) and annotates pending classes with `predicted`.
- **Signing list**: missing representatives + unresolved Stage-1 writers + mixed-cell expansion + `1-in-10` random spot-checks on predicted classes + status-view representatives (restore capped status-view candidates first via `montage-forge deps factorize --restore-status`, then re-run `classes` -> `factorize`). The budget gate counts this signing list.
- **Guardrails**: any reader family with spot-check accuracy `< 90%` reverts to per-class signing; inconsistent cells expand completely; fallback stops at `entity.attr`; read-failure receipts never act as representatives; Stage-1 edits recompute everything. Predicted classes record `predicted_dep` / `predicted_no_dep` (`inferred:predicted_*`) and propagate `predicted: true` to `dep_graph.json`, **D** gaps, and held-out catalogs.
- **Suitability**: Works well on entity-centric apps with multiple views over shared entities (tasks, lists, notes, tables). Naturally fails holdout validation and falls back to per-class signing on navigation-heavy SaaS or disjoint-tool hubs.

### 4. Real-Machine Dependency Signing
For each edge `A -> B` (`A` = write/precondition, `B` = observable read):
- Run **with-A** and **without-A** once each. If `no_dep`, close immediately; if `dep`, run **1 confirmation with-A** pass to filter random/flaky readers.
- Share `without-A` baselines by `(setup, read_view, proj_fields)`. On first use of each read view, run baseline twice to detect randomness; never share random views.
- **Equivalence-class verification**: For `family`-granularity multi-member classes (`writer_group x reader_family`), sign the representative **plus 1 additional member** (preferring a different read view or writer). Agreement closes the class; disagreement expands the family to per-edge granularity and signs individually. Single-member and `op`-granularity classes keep the rule "if the representative is `no_dep`, sign 1 extra member before closing".
- Preload direct verdicts from `deps/verdicts.json` without re-signing (`--fresh` disables).
- **Setup self-check**: After setup in the baseline run, take a full-page (unprojected) snapshot and verify every setup-created object referenced by the write step (`ref`-tagged creation ops not later deleted/moved by setup) actually exists. Setup errors, reset errors, or missing objects yield `setup_incomplete` (`probe_error`), skip the write runs, and never share the baseline. Tune false positives via `deps_cfg.setup_selfcheck` (`false` / `name_args` / `target_args` / `away_ops_re`).
- **Error-rate circuit breaker (`tools/deps/breaker.py`)**: Errors = `probe_error + precondition`. If the current process **or** the shared rolling window (last `20` verdicts recorded in `deps/sign_breaker.jsonl`) exceeds **`20%` error rate with >= `10` samples**, the breaker trips: stops signing (flushing already-signed verdicts into `verdicts.json`), prints a breakdown by root cause (CDP/connection, timeout, missing setup object, step args, read failure, leftover app state, reset failure, locator miss), phase, top writers, and top errors, and prompts you to batch-fix the driver or setup. While tripped, `montage-forge deps sign` exits with code `5`; resume only after fixing via `montage-forge deps sign --resume-after-fix [--fix-note "..."]`. `montage-forge deps factorize` replays recent receipts and trips the breaker if over threshold. Custom signing wrappers should attach `breaker.Breaker(APP, session)` or run `montage-forge deps breaker scan --since "<ts>" --write`. Thresholds are fixed; `deps_cfg.breaker.enabled=false` requires maintainer approval.
- **Factorized signing loop**: Full signing runs the `attr_view.json` signing list plus fallback classes and re-runs `factorize` automatically up to `--rounds` (default `3`). If splitting a long run into smaller batches, partition with `montage-forge deps factorize --shards N`, sign each batch via `montage-forge deps sign --only <batch>`, and re-run `montage-forge deps factorize`.
- **One-write multi-read (`--mode multi_read` or `deps_cfg.sign_mode: multi_read`)**: Execute one write for a shared writer group and read all views in fixed order (non-reload views first, then reload views); run 2 no-write control passes in the same order to subtract navigation side effects and detect randomness; confirm diffs with 1 extra write pass. Fall back to single-edge signing for any slot that disagrees with single-signing baselines or follows a read error. Trial with `montage-forge deps mr-trial` before enabling in production.
- **Dynamic controls (`needs_reveal`)**: Automatically invoke `reveal` before signing; if a setup sequence is found, sign with it, otherwise mark `absent`. Requires driver `is_visible` and `reveal_candidates` hooks.
- **Pre-read stability & timed writers**: Apply pre-read stability waiting automatically; for timed writers (auto-lock, clipboard clear, auto-save), wait `duration + 20%` before concluding `no_dep`; for SaaS, wait for save completion before reload.
- **Search-index dependencies (Class 11, DP-22)**: Type the just-written value as the search query (for rename: verify new value hits and old value no longer hits; for delete: verify old value no longer hits). Account for index lag via `tier_config.wait_stable.timed_writers` (**R2**) rather than fixed sleeps.

### 5. Build & Label the Dependency Graph
Run `montage-forge deps graph`: label every edge with its **category (18 classes)**, **dimensions (7 orthogonal tags)**, and **depth (deep / medium / shallow)**. Dimensions ①②⑥⑦ are labeled automatically; dimensions ③④⑤ (entity identity, order swap, condition x write) require dedicated probes recorded in `deps/labels.json`.

### 6. Gap-Filling & Soft Checks
- **Pattern-library gap-fill**: Consult the pattern library *only after* primary discovery completes. For patterns whose trigger signal fired with no discovered edge, run at most **2 targeted probes per pattern**, keeping gap-fill Forge VM time **<= 10%** of total dependency-discovery time. Never use the pattern library to delete or downgrade discovered edges. Statemodel gap-fill (`e` / pure-switch `d`, `<= 5` groups/app) shares the 2-probe/pattern quota (`e` = `DP-27`).
- **Showcase coverage hints (soft)**: Run `montage-forge showcase hints` after signing to write `logs/showcase/coverage_hints.json` (signed statemodel transitions/cascades not yet exercised by showcase tasks). Used only for ranking in Stages 3 and 4; adds no gaps and no gates.
- **Data-model map (soft check, non-blocking)**: Run `montage-forge deps datamodel` -> `deps/datamodel.json` (entity x reader matrix, [SCHEMAS.md](../../standards/SCHEMAS.md)). Gate 1b attaches four advisory warnings: entities with data-write ops but no candidate writers; entities with read fields but no read-view projection; readers completely emptied by capping; equivalence classes spanning multiple entities. Agent edits (`src=agent`) persist across re-runs; real misses trigger targeted probes sharing the `<= 10%` gap-fill budget.

### 7. Emit Dependency Gaps D & Pass Gate 1b
Run `montage-forge gates gate1b` -> `gate_pass_1b.json` + `deps/gaps_D.json`. Apps with zero cross-feature dependencies record `tier3 not applicable`.

### 8. Canonical Dependency Classes (`montage-forge deps canon`)
After Gate 1b passes, run `montage-forge deps canon` -> `deps/canon_map.json` ([SCHEMAS.md](../../standards/SCHEMAS.md)). Two edges merge into one canonical class only when **all five criteria** hold:
1. Same writer control (after stripping page prefix);
2. Same read mechanism (`reader_view` after stripping page name);
3. Identical `proj_fields`;
4. Both have `dep` receipts (then split by receipt effect fields);
5. Matching change signature (per-changed-field value-type transition + entity category). Entity category is taken **strictly from `datamodel.json` `writers.final`** (never inferred from control/field names; `unknown` entities never merge, and apps without `datamodel.json` perform no merges under Criterion 5).
Review the console summary (largest merged canon classes, split groups, mixed deep/medium classes) and escalate if clearly distinct features merged. Downstream Stage 3 Gate 2 **D** coverage, Stage 4 deep-dependency gaps, and **T**-family caps all count by canonical class. Always re-run `montage-forge deps canon` if `dep_graph.json` or `verdicts.json` changes.

## Commands

Run from the app workspace directory (`montage-forge` = `tools/bin/montage-forge`), in pipeline order:

| Action | Command | Output Artifacts |
|---|---|---|
| Gate A preflight | `montage-forge env preflight --stage deps [--live]` | Preflight report |
| Build read views | `montage-forge deps views` (auto-checks completeness; exit `4` on missing views; preserves `src: agent` edits) | `deps/read_views.json` |
| State model (applicable forms) | `montage-forge deps statemodel init` -> edit -> `montage-forge deps statemodel check` -> `montage-forge deps statemodel gen` | `deps/statemodel.json`, `deps/statemodel_gen.json` |
| Build candidates + NP filter | `montage-forge deps candidates` (auto-merges statemodel; NP-01/04/05 auto, NP-02/03 via `deps/np_labels.json`) | `deps/candidates.jsonl`, `deps/np_removed.jsonl`, `deps/candidates_stats.json` |
| Merge equivalence classes | `montage-forge deps classes [--granularity family\|op\|unit\|none] [--no-auto-mode]` | `deps/classes.json`, `deps/carry_report.json`, `deps/deps_mode_auto.json` |
| Data-model soft check | `montage-forge deps datamodel` | `deps/datamodel.json` |
| Factorized two-stage signing | `montage-forge deps factorize [--report] [--restore-status] [--auto]` | `deps/attr_map.json`, `deps/attr_view.json`, predicted verdicts |
| Cold-start representative batch | `montage-forge deps sign --coldstart --mech <mod:Cls> --endpoint <url>` | `deps/sign_log/`, `deps/verdicts.json` |
| Budget & merge-health gate | `montage-forge deps budget [--mode sign\|gate]` (exit `4` = blocked) | Console / `--json` report |
| Error-rate breaker | `montage-forge deps breaker status \| scan --since "<ts>" [--write] \| resume --note "..."` (exit `5` = tripped) | `deps/sign_breaker.json`, `deps/sign_breaker.jsonl` |
| Multi-read trial | `montage-forge deps mr-trial --mech <mod:Cls> --endpoint <url> --pick 10` | `deps/mr_trial_<ts>/compare.json` |
| Sign dependencies | `montage-forge deps sign --mech <mod:Cls> --endpoint <url> [--mode single\|multi_read] [--rounds 3] [--dry-run] [--only cid,...] [--resume-after-fix]` | `deps/sign_log/<cid>.json`, `deps/verdicts.json`, `deps/baselines/` |
| Merge external trial receipts | `montage-forge deps sm-merge --src <dir> --app-name <app> --prefix <cid_prefix> [--apply]` | Updated candidates/receipts/baselines/verdicts + backups |
| Validate/fix reload dedup | `montage-forge deps reload-dedup [--fix]` | Normalized `deps/reload_dedup.jsonl` |
| Build & label graph | `montage-forge deps graph` (edit `deps/labels.json` for dims ③④⑤ / overrides and re-run) | `deps/dep_graph.json` |
| Pattern-library gap-fill | `montage-forge deps patterns plan` -> `montage-forge deps classes` -> `montage-forge deps sign --only ...` -> `montage-forge deps graph` -> `montage-forge deps patterns check` | `deps/patterns_check.json` |
| Gate 1b | `montage-forge gates gate1b` | `gate_pass_1b.json`, `deps/gaps_D.json` |
| Canonical classes | `montage-forge deps canon [--dry] [--out <path>]` | `deps/canon_map.json` |

See [tools/README.md](../../tools/README.md) and [SCHEMAS.md](../../standards/SCHEMAS.md) for full details.

## Exit Gate
- [GATES.md — Gate 1b (Dependency Gate)](../../standards/GATES.md) -> `gate_pass_1b.json`.
- Relevant policies: [POLICY.md](../../standards/POLICY.md) & [DEP_PATTERNS.md](../../standards/DEP_PATTERNS.md).

## Handoff Artifacts to Stage 3
- Labeled dependency graph `deps/dep_graph.json` (writer, read view, category, dimensions, depth, equivalence class, provenance, signing receipt) and canonical mapping `deps/canon_map.json`.
- Dependency gaps **D** (`deps/gaps_D.json`) for seeding the showcase ledger ([SCHEMAS.md](../../standards/SCHEMAS.md)).
- Non-dependency removal log (`deps/np_removed.jsonl`).
- `tier3 not applicable` flag (when applicable).

## Known Limitations
- State-model generated candidates frequently start with `steps_todo` (prose setup notes only); populate concrete steps via `evidence.statemodel.setup_note` or `setup_steps` in `deps/statemodel.json`.
- Pairwise A/B signing covers two-step dependencies; multi-step chained dependencies are partially covered by deep-dependency / tier3 tasks, while cross-session and cross-device sync remain out of scope.
- SaaS endpoint-to-cell mapping can be sparse without thorough `op_controls` coverage, limiting equivalence-class compression.
- Dimensions ④ and ⑤ cannot be inferred from text alone and require dedicated probes.
- Automatic labeling defaults unmatched same-page edges to Class 16 (shallow, excluded from **D**); if an unmatched same-page edge genuinely propagates to a separate component (medium dependency), reclassify it in `deps/labels.json` so it is neither dropped from **D** nor down-sampled as shallow.
- Single-member / `op`-granularity classes do not run the extra positive confirmation member; any rare member mis-inference is still caught during Stage 3/4 real-machine task signing.
