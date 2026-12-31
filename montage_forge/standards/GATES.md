# GATES: Authoritative Gate Definitions

> Every gate's position, pass criteria, outputs, CLI tool, and failure handling are defined here as the single source of truth; individual `STAGE.md` guides link to this document.

## Overview

| Gate | Position | Key Pass Criteria | Artifacts | CLI Tool |
|---|---|---|---|---|
| **Gate A (Environment)** | Before every stage | Single session, fullscreen/fixed viewport, reachable input, healthy Forge VM & driver lint | Preflight report | `montage-forge env preflight --stage <stage> [--live]` |
| **Gate 1 (Controls)** | Exit of Stage 1 | Crawl saturated (≥ 2 rounds; SaaS ≥ 3), Census Gate B, Hypothesis Gate C′, verdict for every control, feature cells ≤ 300 (hard cap; maintainer exception ≤ 500) | `gate_pass_1.json`, `exploration/gaps_F.json` | `montage-forge gates gate1` |
| **Gate 1b (Dependencies)** | Exit of Stage 2 | Every writer has footprints/candidates, labeled dependency graph, verdict for every equivalence class, pattern gap-check complete, read views complete, scale-budget & merge-health pass | `gate_pass_1b.json`, `deps/dep_graph.json`, `deps/gaps_D.json` | `montage-forge gates gate1b` |
| **Gate 2 (Showcase Coverage & Consistency)** | Stage 3 | Feature-cell demo coverage ≥ 95%, deep/medium deps 100%, ≥ 1 task per category & dimension, deduplication, judging self-consistency | `gate_pass_2.json`, `logs/showcase/GATE2.md` | `montage-forge gates gate2` |
| **Gate 3 (Freeze & Video)** | Exit of Stage 3 | Tests frozen via dual runs, zero `manifest_rejects` errors, valid `.mp4` + `frames_check` pass, minimal-cover prune check | `gate_pass_3.json`, `tasks/manifest.json`, `demos/` | `montage-forge showcase seal` |
| **Held-Out Gate** | Inside Stage 4 | Used / tested / per-page tested / deep deps / interaction types / H1 / naive-stub / LLM review; final reseal via `gate2-heldout` | `logs/heldout/gaps.json` | `montage-forge heldout gapbook`, `montage-forge heldout check`, `montage-forge gates gate2-heldout --heldout` |
| **Preflight ①–⑮** | Stage 4 pre-freeze | Exit code `0` across all 15 checks | `logs/heldout/PREFLIGHT.md` / `.json` | `montage-forge heldout preflight`, `montage-forge heldout prerun` |
| **Acceptance Thresholds** | Stage 4 pre-freeze | All acceptance lines met | `logs/heldout/ACCEPTANCE.md` | `montage-forge heldout acceptance` |
| **Gate 4 (Stage 5B Driver Freeze)** | Exit of Stage 5B | `idloc-lint` (`CORE.sha256` intact), `da --all --post-lock`, `dead-paths`, all planned held-out (`src == "heldout"`) tasks locked, `nv_review_queue` resolved, `state_rules_evidence` verified, `[HITL STOP #1]` clear | `gate_pass_4.json`, `drive/LOCKED.tsv`, `drive/STRICT_RULES.tsv` | `montage-forge gates gate4` ([STAGE5_GATES.md](STAGE5_GATES.md)) |
| **Gate 5 (Stage 5C View & Pack Freeze)** | Exit of Stage 5C | `gate_pass_4` valid, `tool_gap_sha256` intact, all 3 read-only view audits (`contract`, `audit`, `pack-audit`), fresh `spot_check_report.json` (`all_passed: true`), `[HITL STOP #2]` clear | `gate_pass_5.json`, `taskbook/*`, `FREEZE.md`, `MANIFEST.sha256` | `montage-forge gates gate5` ([STAGE5_GATES.md](STAGE5_GATES.md)) |

## Universal Rules (All Gates)
- **Gates are locks, not hints**: at each stage exit, the gate script writes an HMAC-signed `gate_pass_<stage>.json` (see [SCHEMAS.md](SCHEMAS.md)). Downstream tools start by verifying the upstream pass via `montage-forge gates pass --verify <stage>` (`tools/gates/gate_pass.py`): the file must exist with `PASS`, input artifact hashes must match, and the pass timestamp must be newer than input mtimes. Any mismatch exits non-zero.
- **Append-only denominators**: altering denominators or labels after passing a gate invalidates the input hash and requires re-running the gate. Adding new items requires re-running the gate to obtain a fresh pass.
- **Signed receipts only**: gate verdicts accept only in-process cryptographically signed probe/signing receipts; free-text rationales automatically `FAIL`.
- **Read-only gate scripts**: gate scripts live outside the app workspace and have no CLI bypass to forge passes. Report gate bugs to the maintainer.
- **Evidence-backed waivers**: every waiver must specify its category, rationale, and attempt records (task IDs and signed receipts), approved by a human reviewer in `gate_approvals` (`$MONTAGE_GATE_APPROVALS/<app>.json`, or workspace-local `<app>/gate_approvals.json`, citing [standards/POLICY.md](POLICY.md)). Verbal waivers have no effect. Waiver categories and attempt-counting rules are defined in [POLICY.md](POLICY.md).
- **Hard gates are never relaxed**: a gate `FAIL` remains `FAIL` until the underlying defect is fixed or an evidence-backed waiver is registered in `gate_approvals`.
- **Gate script pinning (`gate_pin`)**: `gate_pass.py` verifies the writing gate script's SHA-256 against the current script and any approved `gate_pin` (`{"commit", "decision", "writers"}`) registered in `gate_approvals`. Input hashes, mtimes, and nonces are always verified.
- **Showcase subset binding for Gate 2 & Gate 3**: `showcase_gate2.py` and `record_verify.py` bind to the virtual input `tasks/ledger.json#showcase` (canonical SHA-256 of `src == "showcase"` tasks sorted by ID, without mtime coupling). Appending, editing, or removing held-out tasks in `tasks/ledger.json` therefore does not invalidate Gate 2 or Gate 3, whereas any change to showcase tasks invalidates them immediately. Final held-out reseal (`montage-forge gates gate2-heldout`) binds the full `tasks/ledger.json`.

---

## Gate A: Environment Gate
- **Position**: before every stage (exploration, dependencies, showcase signing/recording, held-out signing, replay).
- **Pass criteria**:
  1. **Single session**: only one instance of the target app/tab is open; close extras.
  2. **Fullscreen / fixed viewport**: maximized desktop window or fixed browser viewport matching `tier_config.record_screen` (default `1280×800`); record `wid`/`pid`/`rect` or `tab_id`.
  3. **Input reachability (three tiers)**: (1) synthetic keyboard/mouse input lands cleanly → normal; (2) keyboard blocked but app scripting API exists → data ops use API, UI ops use mouse, proceed normally; (3) neither available → `blocked`.
  4. **Health**: non-empty UIA tree / DOM ready; target endpoint ready; dismiss OS error dialogs before recording; sufficient free disk space.
- **Artifacts**: preflight report written to app logs (`logs/env_preflight.json`).
- **Tools**:
  - `montage-forge env preflight --stage <stage> [--live --live-cmd "<cmd>"]` (`tools/gates/env_preflight.py`): runs static checks (`montage-forge gates driver-lint`, `montage-forge lib overrides check`—blocking on unapproved local modifications to required shared tools—and required `tier_config.json` keys), recording the current toolkit commit. With `--live`, also runs `--live-cmd` (or an optional workspace `<app>/tools/preflight.py` if present).
  - For new workspaces, also run `montage-forge env reader-lint --app .` and `montage-forge env reader-probe --app .` to verify reach-scope snapshot compliance.
- **On failure**: check for modal popups, unlocked interactive desktop, foreground focus, or orphan processes. Only Tier 3 escalates as `blocked` to a maintainer; replace degraded environments with a clean image.

---

## Gate 1: Control Gate
- **Position**: exit of Stage 1 (`10_explore`).
- **Pass criteria**:
  1. **Crawl saturation**: new discoveries are measured by `(page_type × control_type)` (collapsing user-data/content rows into value classes) against the cumulative union of prior rounds; **stop when single-round growth `< 2%`**. **Minimum rounds**: ≥ 2 for all forms, ≥ 3 for SaaS. **Cap rounds**: 3 for toolsite / single_webapp, 4 for desktop (native & Electron), 5 for SaaS (see [profiles/](../profiles/)). Reaching the cap without saturating marks `unsaturated` and requires human reviewer review. If a SaaS round's new units concentrate in an unvisited view, register that view as a separate page and crawl it.
  2. **Census Gate B (denominator fidelity)**: no placeholder values in value/data control labels (inputs, dropdowns, options, radios, data rows; button/menu/mechanism labels carry native app copy and are exempt; controls with signed probe verdicts are exempt), and crawl breadth matches measured scope.
     **Error pages** (warning-only, never blocks): pages matching HTTP ≥ 400 or 404/Not Found title/heading/short-body signatures (`tools/lib/error_page.py`, configurable via `tier_config.error_page`) emit no cells and are listed under `extra.error_pages` / `extra.warnings`.
  3. **Hypothesis Gate C′ (verdict completeness)**: every in-scope hypothesis/control has a concluded verdict; **`deferred = 0`**, and `--allow-deferred` is prohibited.
  4. **Per-control A6 verdict**: every control receives one of four verdicts backed by signed receipts: `effect` (becomes a feature cell), `no_effect`, `untestable` (with reason category: security review, doc mismatch, crawl freeze, etc.), or `exhausted` (auto-assigned after 2 h without conclusion post-saturation). Apps with `exhausted > 5%` of in-scope controls are flagged yellow (`extra.yellow = true`) for human reviewer inspection.
  5. **Every region marked saturated**.
  6. **Feature cells derived and verified**: `montage-forge explore fallback` (`cell_fallback`) returns exit `0` to use derived cells; otherwise fall back to a handwritten catalog if any trigger fires:
     - **F1**: derived cells cover `< 0.85` of controls used in pre-existing legacy shown tasks (assertion-bearing feature steps only; setup/navigation excluded). When no legacy tasks exist, **F1′**: `< 0.60` of driver ops have derived cell proposals.
     - **F2**: canvas or drag-and-drop controls `> 20%`.
     - **F3**: unrecognized UIA roles `> 30%` or unnamed controls `> 20%`.
     - **F4**: feature cells `< 5` or raw keys `< 50`.
     Handwritten catalogs must pass naming lint (`orphan = 0`). `fields.json` `op_controls` must contain no `todo` entries, and `page_alias` must map task page names to derived page names for desktop/stateful apps.
  7. **Hard cell cap of 300** (unified across all forms: `hard_cap = 300`, `scope_target = 270`, `scope_full_below = 400`, read via `tools/lib/cell_cap.py` by pre-crawl scoping, post-derive pruning, and Gate 1):
     - **Approved override (up to 500)**: restricted to complex `saas` or `native` apps meeting **both** (i) saturation did not converge at the cap or post-cap new units concentrate in pruned stateful views, and (ii) the app has too many stateful CRUD entity types to fit their primary read/write controls in 300 cells. Registered in `gate_approvals` as `"cell_cap": {"cap": <=500, "decision": "standards/POLICY.md", "by", "ts"}`. Exception targets scale to `0.9 × cap` and full-crawl threshold `ceil_50(1.3 × cap)`.
     - **Pre-crawl scoping (`montage-forge explore scope`)**: clusters pages by visible control signatures (`type + normalized label`; pages with Jaccard ≥ 0.85 are grouped as multi-entry `instances` of the same tool, where crawling the representative page plus verifying URL membership in `census.json` suffices). If estimated cells `< 400`, crawl all pages; if `≥ 400`, select pages up to target `270` by distributing budget evenly across site logical groups and prioritizing uncovered page types, higher control counts, and stateful tools (for `tool_hub`, see [profiles/README.md](../profiles/README.md)). Excluded pages are logged as out-of-scope (`cap`).
     - **Post-derive pruning**: if derived cells still exceed the effective cap, prune whole pages starting from lowest priority (`cap_post_derive`) without truncating individual pages. If whole-page pruning cannot fit under the cap (e.g., a single-page SaaS main view exceeds 300 cells), derivation skips whole-page pruning (`capped.unresolved`) and Gate 1 `FAIL`s until the author performs **in-page cell trimming** during A3 review—dropping `exhausted`/`untestable` first, then shell/icon cells, then entity-unrelated `no_effect` cells, preserving `effect`, dependency candidates, and stateful views—recording `cap`-prefixed rationales in `exploration/cells_review.json` for reviewer sign-off ([POLICY.md](POLICY.md)).
     - **In-scope feature cells > effective cap → `FAIL`**.
- **Artifacts**: `gate_pass_1.json`, feature cell list (`exploration/cells_a3.json`), and feature gaps `exploration/gaps_F.json` (one per eligible cell).
  - **F-gap closure**: at least one showcase task uses the cell; if the cell has `effect`, its effect must be verified by a substantive assertion.
  - **Cells excluded from F** (`tools/lib/scope_filter.py`, shared across Gate 1, dependency candidates, and Gate 1b): (1) cells appearing only on out-of-scope pages (`out_of_scope_template` / `out_of_scope`; `*` cells are checked by same-family/same-name appearance in crawl/census); (2) cells whose sole effect is shell/chrome/presentation/aux (`shell_paths`, `page_field`, `nav_fields`, `field_class == "presentation"` / `aux` → `no_substantive_effect`). Effect fields recorded on out-of-scope action pages are stripped (`effect_out_of_scope_dropped`).
- **Tools**: `montage-forge gates gate1` (`tools/gates/explore_gate1.py`), preceded by `montage-forge explore saturation`, `montage-forge explore cells`, `montage-forge explore fallback`, `montage-forge explore probe`, and `montage-forge explore conclude`. Recomputes per-round saturation from `exploration/runs`, verifies Census Gate B, runs `cell_fallback`, recomputes control verdicts directly from signed receipts (ignoring hand-edited summaries), blocks unmapped unit keys, and writes `exploration/gaps_F.json` + `gate_pass_1.json`.
- **On failure**: unsaturated → continue crawling or refine crawler (at cap, requires maintainer `unsaturated` approval in `gate_approvals`, [POLICY.md](POLICY.md)); `deferred` / missing verdicts → add readers/probes; fallback triggered → author handwritten catalog.

---

## Gate 1b: Dependency Gate
- **Position**: exit of Stage 2 (`20_deps`).
- **Pass criteria**:
  1. **Coverage of write operations**: every write op has footprints or generated candidates. Forms with data-flow tracing enabled (`toolsite`, `tool_hub`, `electron`) must include trace logs. `tool_hub` apps generate intra-tool (same-page + reload) and site-wide state candidates only—never cross-tool pairs (`deps_scope = tool_hub`).
  2. **Labeled dependency graph**: `deps/dep_graph.json` is built with every edge labeled by category (18 categories), dimensions (7 dimensions), and depth (`deep` / `medium` / `shallow`). `NP-01..06` non-dependencies are filtered out with records retained.
  3. **Verdict for every equivalence class**: each class is `signed`, `no_dep`, or `waived` (signed receipts verified cryptographically via `receipts.verify`; if a representative fails to establish a dependency, sign 1 additional member before closing; see [stages/20_deps/STAGE.md](../stages/20_deps/STAGE.md) Step 4). `shallow_sampled` classes count as concluded only when at least 1 same-family sample class has a signed verdict.
  4. **Pattern gap-check complete**: every library pattern whose recognition signals matched without an existing edge is either confirmed or checked negative (≤ 2 targeted probes per pattern).
  5. **Complete read-view set (including reload views)**: every writer page has a read view, and when `reload_op` is configured, every read-view page has a `<page>@reload` view. Checked early by `montage-forge deps views` and `montage-forge deps candidates` as well as Gate 1b. Exceptions require `gate1b_waive.reload_views_missing {pages, decision}` in `gate_approvals` ([POLICY.md](POLICY.md)).
  6. **Scale-budget & merge-health guardrail**:
     - **Unresolved pending equivalence classes > feature cell count**, OR **estimated signing time for unresolved classes > 2 hours** → `FAIL` (counts only unresolved classes; already-concluded `signed`/`no_dep`/`waived`/`absent`/inherited/`shallow_sampled` classes do not trigger the cap; under factorized mode, counts remaining signing-list items + state-page returns + class-signed items). Exceptions require `sign_budget {decision, max_classes?, max_hours?}` in `gate_approvals` ([POLICY.md](POLICY.md)).
     - **Merge health (`merge_degraded`)**: writer-to-entity attachment `< 50%` (excluding `tool_hub` and `saas`) → `FAIL` (expand data model and re-run candidates/classes). Pending classes / writers `> 0.8` is warning-only.
     - **Spot-check consistency**: if an `entity_irrelevant` (C-rule) spot-check discovers a real dependency while the writer group remains filtered, or a `reload_dedup` spot-check disagrees with the retained reload family while deduplication remains active → `FAIL`.
  7. **Factorized two-stage signing (`deps_mode: factorized` or auto-trial)**: when active, `predicted_dep` and `predicted_no_dep` count as concluded (reported separately under `extra.predicted_dep` / `extra.predicted_no_dep` / `extra.factorized`) provided: (i) every predicted member traces to a clean, signature-valid direct representative with fallback depth ≤ `entity.attr`; (ii) spot-check coverage ≥ `predicted_classes / 10` and all spot-checks are signed; (iii) every disagreed cell is expanded; (iv) no residual predictions remain on reader families that fell back (`< 90%` spot-check accuracy). If holdout validation fails or artifacts are stale, predictions revert to unresolved and the report records fallback to class-by-class signing.
  8. **UI / page / nav / account-only diff filtering (`ui_diff.ui_judge`)**: diffs restricted to ephemeral UI fields classify as `NP-06`; diffs restricted to page/nav/location fields classify as `NP-nav` (neither forms an edge; a written value appearing inside a breadcrumb/location token is not a page swap). Under shared-account forms (`form == "saas"` by default), diffs restricted to account-level persistent fields (e.g., `sidebar`) for settings-type writers classify as `account_state` and `FAIL` until registered in `gate_approvals.waived_classes` ([POLICY.md](POLICY.md)); navigation writers classify as `NP-nav`, while data-mutating writers whose diff appears only in account fields classify as `read_gap` (`probe_error`, `read_gap_classes` non-empty → `FAIL`, cannot waive—fix reader and re-sign). Value-selecting writers whose diff is UI-only with an open menu or missing write value classify as `write_incomplete` (`write_incomplete_classes` non-empty → `FAIL`).
  9. **Read failures never count as effects (`ui_diff.read_fail`)**: business-field diffs consisting solely of empty-value flips (`""`/`[]`/`{}` ↔ `null`), write passes reading `null` (excluding clear/delete/archive/close writers), or empty flips accompanied by an obstructing popup/menu classify as `read_fail` (`read_fail_classes` non-empty → `FAIL`; dismiss overlay / wait for render and re-sign).
  - **Signing error-rate circuit breaker**: enforced during signing (`montage-forge deps breaker`; blocks `montage-forge deps sign` until `--resume-after-fix`); not itself a Gate 1b criterion, though unsigned classes fail Criterion 3.
  - **Soft checks (warnings only)**: `deps/datamodel.json` reports four diagnostic checks (entities with write ops but no candidate writers; entities with read fields but no read-view projection; reader views completely dropped by view capping; cross-entity equivalence classes) and warns if gap-check probes exceed 10% of candidates.
  - **2-hour discovery timeout (warning only, non-truncating)**: logged in `gate_pass_1b.extra` (`hours`/`timeout`) for reviewer awareness; never truncates the signing set or auto-waives unsigned classes.
- **Artifacts**: `gate_pass_1b.json`, `deps/dep_graph.json`, and dependency gaps `deps/gaps_D.json`:
  - One gap per signed `deep` or `medium` equivalence class (excluding classes whose writer/reader is out of scope, `*` writers absent from the reader page, shell/presentation-only writers, and `account_state` classes).
  - At least one gap per category and per dimension present in the surviving graph (`shallow` dependencies do not generate D gaps).
  - **D-gap closure**: a showcase task contains the write step followed by the read step, with a substantive assertion on the read view verifying the write effect.
  - Apps with zero cross-feature dependencies are recorded as dependency-tier not applicable.
- **Tools**: `montage-forge gates gate1b` (`tools/gates/deps_gate1b.py`), preceded by `montage-forge deps views / candidates / classes / budget / sign / graph / patterns`. Verifies `gate_pass_1.json` first.
- **On failure**: filter `NP-01..06` ([POLICY.md](POLICY.md)); check representative rules ([POLICY.md](POLICY.md)); fill missing footprints/candidates/verdicts/gap-checks; submit unresolvable classes through the evidence-backed waiver flow.

---

## Gate 2: Showcase Coverage & Consistency Gate
- **Position**: Stage 3 (`30_showcase`), computed incrementally in the pipeline and sealed before Gate 3.
- **Prerequisites**: both `gate_pass_1.json` and `gate_pass_1b.json` must be `PASS`.
- **Pass criteria**:
  1. **Feature-cell demonstration coverage ≥ 95%** (denominator = filtered F-gaps from Gate 1, not raw inventory).
  2. **Deep/medium dependency demonstration coverage = 100%** (by D-gaps). When `deps/canon_map.json` exists (`montage-forge deps canon`), coverage is evaluated per canonical class: closing any member satisfies the class (if the canon class contains any `deep` member, a `deep` member must be closed—a same-page `medium` member does not substitute); a canon class exits the denominator only when *all* members are waived or validly retired.
  3. **Category & dimension coverage**: ≥ 1 showcase task per dependency category and per dimension present in the graph.
  4. **Evidence-backed waivers & retired exclusions**: undemonstrated gaps may only be waived for `paid`, `destructive`, `external`, `site_cannot`, or `harness_rule` (structured evidence required; [POLICY.md](POLICY.md)). Gaps marked `status == "retired"` exit the denominators of Criteria 1–3 **only** when backed by a valid ruling code (`retired.rule` in [POLICY.md](POLICY.md)) or an existing rationale file (`retired.decision`). Unbacked `retired` entries remain open and trigger a warning.
  5. **Deduplication**: clone gate verifies no duplicate tasks by normalized step signature, de-parameterized goal, and covered gap set.
  6. **Judging self-consistency**: all original-site signing passes must pass under the shared judging code with zero empty negatives, contradictions, invisible fields, placeholder literals, or hardcoded dates.
  7. **Single-task standard**: every task satisfies [JUDGING.md §8](JUDGING.md#8-single-task-standard-shared-by-showcase--held-out) (verified logic point ≥ 1, effective tests ≥ 1 with strong assertion, weak assertions ≤ 20%, processed outcome, observable, naive-stub calibration + LLM review `keep`, scored tests ≤ `max_tests_per_task` default `10`). When a review `fix`/`delete` verdict contradicts live-machine evidence or driver capabilities, use the structured override path (`montage-forge review override`, [POLICY.md](POLICY.md)).
  8. **Prompt-leakage gate**: replica-visible task descriptions must not leak non-input expected values, internal field names, or rule templates. Exact-word matching excludes typed/selected inputs, keystroke expressions, page topic words, pasted/imported tokens (split on tabs/newlines and `, ; | &` for imports), trailing punctuation, whitespace-delimited input segments, and concatenated appended inputs.
  9. **Judge self-check parity**: all merged showcase tasks pass `heldout/judge_selfcheck.scan` (`self_fail`, `_nv`, whole-collection `eq` with ≥ 8 items, volatile fields, unclassified fields) and place zero `logic` assertions on `presentation`/`aux` fields. Masked entries in `logs/showcase/judge_mask.json` (`montage-forge showcase judge-mask`) are excluded.
  10. **Count-content pairing**: enforced on new apps via `lib/count_content.py` ([JUDGING.md §8.6](JUDGING.md#8-single-task-standard-shared-by-showcase--held-out)); controlled by `tier_config.count_content_lint`.
- **Report-only diagnostics (non-blocking)**:
  - **State-transition coverage (`info.statemodel_coverage`)**: when `deps/statemodel.json` exists, reports signed transitions covered vs. uncovered by showcase tasks (`montage-forge showcase hints`).
- **Artifacts**: `gate_pass_2.json` (bound to `tasks/ledger.json#showcase`) and `logs/showcase/GATE2.md` / `.json`.
- **Tools**: `montage-forge gates gate2` (`tools/gates/showcase_gate2.py`; `--dry` generates `GATE2.md` without sealing). Final held-out reseal uses `montage-forge gates gate2-heldout` (`tools/gates/check_done_deps.py --heldout`).
- **On failure**: uncovered gaps stay `open` for dispatch; after 2 genuine live-machine failures (excluding design/infra failures per [POLICY.md](POLICY.md)), transition to `waiver_proposed` for human reviewer review; self-consistency errors remove offending assertions and re-run.

---

## Gate 3: Freeze & Video Gate
- **Position**: exit of Stage 3 (`30_showcase`).
- **Pass criteria**:
  1. **Dual-run test freeze**: only tests that pass cleanly across both live runs (the recording run + the reused non-recorded probe run) are frozen into `tasks/manifest.json`.
  2. **Zero reject errors**: `manifest_rejects.json` contains no `error` entries (fix flaky/failed tests before removing).
  3. **Valid showcase videos**: every showcase task has a playable `.mp4` (properly closed `moov` atom, stored under `demos/final/<id>.mp4`) passing `frames_check`: non-empty, timestamp-aligned, non-blank, inter-step pixel change, no unwaived dead zones, valid preamble, and resolution matching `tier_config.record_screen`.
  4. **Video-verified seal**: final seal must run with video verification enabled (`gate_pass_3.extra.video = true`).
  5. **Human audit**: per-batch manual spot-frame check, dirty-state audit, and 1 fps video prompt-leakage check.
  6. **Minimal-cover video pruning**: run `montage-forge showcase prune` before sealing. Pruned tasks listed in `FREEZE_CANDIDATES.json` are excluded from `manifest.json` (`extra.pruned`); frozen showcase videos must be `<= lower_bound * ratio` (default `1.3`) and the prune report must be fresh (`tier_config.showcase.prune`, default `auto`).
- **Artifacts**: `gate_pass_3.json` (bound to `tasks/ledger.json#showcase` + `tasks/manifest.json`), `demos/`, `oracle_generation/<id>.json`, `tasks/manifest.json`, and `tasks/judge_version.json` (provenance stamp written on `PASS`).
- **Tools**: per-task signing & recording via `montage-forge showcase sign` (`tools/showcase/sign_record.py`); final seal via `montage-forge showcase seal` (`tools/gates/record_verify.py --seal --min-tests 1 --tier3-min-tests 1` + `frames_check.py`).
- **On failure**: re-record failed videos up to 3 times; unresolvable tasks are held out of the freeze or recorded in `tasks/DEFERRED.txt` (deferred ≠ passed; always reported).
- **Stage 3 → Stage 4 handoff**: once Gate 2 and Gate 3 both `PASS` and all F/D gaps are closed or waived, export `logs/showcase/demo_manifest.json` via `montage-forge showcase manifest`, then begin Stage 4 (`40_heldout`).

---

## Held-Out Gate
- **Position**: inside Stage 4 (`40_heldout`), followed by final reseal via `montage-forge gates gate2-heldout --heldout --tier3-dep-coverage deps/dep_denominator.json`.
- **Single-task standard**: every held-out task must satisfy [JUDGING.md §8](JUDGING.md#8-single-task-standard-shared-by-showcase--held-out).
- **Deterministic pre-LLM review checks** (executed before invoking LLM review):
  1. `kind=pin` tag validity.
  2. **Non-deterministic readers**: any assertion targeting a reader listed in `tier_config.nondeterministic_readers` fails deterministically (`exit 2`) and directs the author to an equivalent deterministic local reader; malformed registry entries (missing evidence file, wildcard, unknown `kind`) also `exit 2` ([POLICY.md](POLICY.md)).
- **Core coverage & quality dimensions**:
  - **Used** (pages / feature cells / cross-page merges / lifecycle ops)
  - **Tested** (functional units; denominator deducts evidence-backed `untestable` waivers while reporting raw rate alongside)
  - **Per-page tested**
  - **Deep dependencies** (100% by equivalence class, or by canonical class when `deps/canon_map.json` exists—closing any qualifying member covers the canon class; waiving uses `canon:<canon_id>`; per-canon T-task cap controlled by `tier_config.heldout_t_canon_cap`, default `2`)
  - **Single-unit concentration cap** (`<= max(40%, 2 / n_units)`)
  - **Interaction types**
  - **Judging quality checks**: weak assertion share ≤ 20%, H1 render-family ratio (≥ 1/3 of showcase share for families ≥ 5%), H2 shallow-task detection, H4 side-effect coverage (report-only), whole-structure assertion splitting (`split_struct`), naive-stub calibration, LLM review `keep`, and `count_content` pairing (`montage-forge heldout check --stage pre|post`).
- **In-scope filtering (`tool_hub`)**: when `form == "tool_hub"` and `exploration/precrawl_scope.json` restricts scope, all held-out denominators (used, tested, per-page tested, deep deps, interaction opportunities, H1 baseline) include only in-scope pages via `tools/lib/scope_filter.py`; out-of-scope gaps transition to `retired`.
- **Artifacts**: `logs/heldout/gaps.json` (single task source) and `logs/heldout/CLOSEOUT.md` on stop.
- **Tools**: `montage-forge heldout gapbook`, `montage-forge heldout sign`, `montage-forge heldout check`, `montage-forge heldout review`, `montage-forge heldout mutant`, `montage-forge heldout selfcheck`, `montage-forge heldout redteam`, `montage-forge heldout stub-calib`, and `montage-forge gates gate2-heldout`.
- **Stop condition**: all machine-checked acceptance thresholds pass AND `open == 0` AND `in_flight == 0`.
- **On failure**: failed tasks return their gap to `open` for redesign; after 2 genuine live-machine attempts (excluding design/infra failures per [POLICY.md](POLICY.md); review `fix` never waives; legitimate overrides use `montage-forge review override`), transition to `waiver_proposed` for maintainer approval via `montage-forge heldout gapbook waive` (`logs/heldout_quota_waiver.json`). Driver bugs mark `driver_issue` (non-counted) and resume via `montage-forge heldout gapbook reopen-driver`.

---

## Preflight ①–⑮
- **Position**: Stage 4 pre-freeze (must be re-run after any optional prerun diagnostic and exit `0` before freezing the Stage-4 bundle).
- **Checklist**:

| # | Check |
|---|---|
| **①** | Pre-signing lint (`montage-forge heldout check --stage pre`: ≥ 1 strong assertion per scored test; weak-assertion lint; task-set weak assertions ≤ 20%) |
| **②** | Held-Out gate + `heldout_gate` + naive-stub calibration |
| **③** | Shallow tasks (no substantive assertion / H2 / stub `no_substantive` / acceptance definition, consolidated) |
| **④** | Field declaration consistency (blocks unordered comparators when dual runs agree on order; blocks setting declarations placed on computed result fields; warns on remaining items) |
| **⑤** | Original-site read fidelity (superscripts/subscripts, hidden elements, pseudo-element text, soft wraps, leaked button labels → warnings) |
| **⑥** | H1 / H4 one-line summary |
| **⑦** | Acceptance thresholds table |
| **⑧** | Misclassified `aux` fields (blocks when a field modified by the task's write steps and visible in video is marked `aux`) |
| **⑨** | GT visibility (blocks new/revised tasks whose expected values come from `nonvisible_fields`, step-level `_nv`, hidden/pseudo elements, or on-screen masked secrets) |
| **⑩** | Equivalence-transform self-test (visually identical pairs must compare equal; visually distinct pairs must compare unequal; failures indicate comparator bugs) |
| **⑪** | Pre-freeze replica prerun diagnostic (blocks if prerun was configured and not completed, clusters remain unattributed, or judge fixes were not swept across the full set; skipped with notice when no replica exists) |
| **⑫** | Pre-freeze authoring lint (`tools/lib/freeze_lint.py`): blocks held-out assertions targeting shell fields or expected values dependent on residual clipboard state (enforced on already-signed tasks too) |
| **⑬** | Undemonstrated display rules (`tools/lib/display_rules.py`): flags expected values relying on date/number/sequence display formats never demonstrated on that field in showcase `og`, and verifies step-0 `_env.account_prefs` baseline hygiene. Warning-only by default; blocks new/revised tasks when `tier_config.heldout_display_rules.block = true` |
| **⑭** | Count assertions paired with content assertions (`tools/lib/count_content.py`, runs alongside ⑫): blocks new tasks asserting a count field without a substantive content assertion in scope. Repair via `montage-forge heldout count-content fix --app .` → `--apply` (re-review modified tasks) |
| **⑮** | Presentation normalization tiers (`tools/lib/present_norm.py`): scans `fields.json` / `tier_config.json` `present_norm` for malformed entries, undeclared concatenated fields containing `·` / `\|` / `–`, or `ws_insensitive` on fields with multi-word whitespace samples. Always advisory (yellow, never blocks freeze) |

- Temporary report-only environment overrides for debugging: `FORGE_VIS=report` (⑨), `FORGE_SELFTEST=report` (⑩), `FORGE_PRERUN=report` (⑪), `FORGE_COUNT_CONTENT=report` (⑭).
- **Artifacts**: `logs/heldout/PREFLIGHT.md` / `.json` (read-only).
- **Tools**: `montage-forge heldout preflight --app .` (`exit 0` ready to freeze / `exit 3` blocked / `exit 2` tool error); optional diagnostic `montage-forge heldout prerun plan → run → judge` (samples 30 tasks by field coverage, or 50 when `> 30` fields).
- **On failure**: fix blocking findings (visibility, clipboard, `aux` — see [POLICY.md](POLICY.md)); any judge fix must be swept across the full task set (`swept: true` + `sweep_ref`) before re-running preflight. Stamp provenance on freeze via `montage-forge heldout freeze-stamp`.

---

## Acceptance Thresholds
- **Position**: Stage 4 pre-freeze (machine-checked items) plus blind audit; downstream judging quality verified in Stage 5. Stop iterating once all thresholds are met and document residual caveats as known limitations.

| Metric | Threshold |
|---|---|
| GT error rate (30-task blind audit) | `< 5%` |
| GT suspicious rate | `< 5%` |
| Effective tests without a substantive assertion | `< 5%` |
| Shallow-task share | `< 15%` |
| Tested rate (strict: deducts evidence-backed `untestable` waivers; raw rate also reported) | `>= 85%` |
| Used rate | `100%` (evidence-backed waivers allowed) |
| Deep dependency coverage | `100%` (evidence-backed waivers allowed) |
| Single functional unit concentration | `<= max(40%, 2 / n_units)` |
| Prompt leakage of control IDs / rule templates | `0` |
| Judge misjudgment rate (share of failing tasks; downstream Stage 5) | `< 2%` |

- **Report-only (not acceptance gates)**: pass-side spot-check rate, residual false-negative rate, third-pass backfeed, sensitivity injection, naive-stub pass rate, and same-anchor share ([POLICY.md](POLICY.md)).
- **Artifacts**: `logs/heldout/ACCEPTANCE.md` (embeds Preflight's acceptance table).
- **Tool**: `montage-forge heldout acceptance` (`tools/heldout/acceptance.py`, also invoked inside `montage-forge heldout preflight`).

---

## Stage 5 Gates (Gate 4 & Gate 5)
Once Stage 4 passes Preflight ①–⑮ and acceptance thresholds and writes `judge_version.json`, the workspace satisfies the Frozen Stage-4 Bundle Contract and flows directly into Stage 5 (`50_drive_and_view`: [stages/50_drive_and_view/STAGE.md](../stages/50_drive_and_view/STAGE.md)).

Stage 5 adds two HMAC-signed hard gates using the same envelope and unified verifier (`montage-forge gates pass --verify 4|5 --app .`):
- **Gate 4 (`montage-forge gates gate4` -> `gate_pass_4.json`)**: Locks the single frozen ID-Locator driver (`drive/LOCKED.tsv`), verifies `idloc` `CORE.sha256` + `ext/` AST lint, static driver audit (`da --all --post-lock`), dead-path classification, `nv_review_queue` closure, `state_rules_evidence`, and `[HITL STOP #1]`. Anchors only the `tool_gap` slice of `UNJUDGED.tsv` so Stage 5C `VIEW_DROP` entries do not invalidate Gate 4.
- **Gate 5 (`montage-forge gates gate5` -> `gate_pass_5.json`)**: Verifies `gate_pass_4.json` and `tool_gap_sha256`, passes all three independent read-only view audits (`montage-forge view contract`, `montage-forge view audit`, `montage-forge view pack-audit`), verifies a fresh `drive/spot_check_report.json`, checks `[HITL STOP #2]`, and seals the strict-whitelist `taskbook/` deliverable (`GIVEN_TASK.md`, `id_kit/REPLICA_VIEW.tsv`, `id_kit/SHA256SUMS`), `FREEZE.md`, and `MANIFEST.sha256`.

For full pass criteria, split-anchoring mechanics, and HITL stop rules, see [standards/STAGE5_GATES.md](STAGE5_GATES.md).
