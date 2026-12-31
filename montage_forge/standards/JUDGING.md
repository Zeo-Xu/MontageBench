# JUDGING: Unified Judging Specification

> **Showcase ground-truth (GT) signing, held-out GT signing, and downstream replica evaluation all share the exact same observation and comparison code**: `tools/lib/comparators.py`, `tools/lib/judge.py`, `tools/lib/readkit.py`, and `tools/lib/oracle_contract.py`. For boundary policies, see [POLICY.md](POLICY.md).

## 1. Core Principles
1. **Observe only user-visible outcomes**: screen rendering, clipboard, and downloads. Never read internal application state.
2. **Prefer deterministic checks over models**: Tier A (deterministic comparison) > Tier B (structured extraction + deterministic comparison) > Tier C (vision model answering closed-ended questions).
3. **One ruler on both sides**: original-site GT signing and replica evaluation execute the same comparison code.
4. **Test only demonstrated capabilities**: presentation details such as modal vs. inline layout are not penalized.
5. **Only judge-side failures are unreadable**: if a replica cannot find a control or clicking produces no effect, the step/assertion fails normally.

## 2. Observation Channels & Read Semantics

### 2.1 Whitelisted Scoring Channels

| Channel | Content | Constraints |
|---|---|---|
| **V (Text)** | Rendered page text, input/output field values | — |
| **S (State)** | Toggles, checkboxes, selection state, expanded/collapsed state | — |
| **L (List)** | List items and their ordering | — |
| **C (Clipboard)** | Copied text | Write a sentinel string before copying; if the sentinel remains unchanged, fail immediately |
| **D (Download)** | Downloaded file contents | Do not compare raw byte size |
| **Y (Style)** | Color, visibility, bold/italic | Dimensions and coordinates are auxiliary only |
| **U (URL)** | URLs | Restricted to user-visible share/export links |
| **P (Screenshot)** | Screenshots | Restricted to structured extraction for QR codes, charts, and canvases |

### 2.2 Value Extraction & Five Read States
- **Original-site side (GT)**: capture only content visible to the user or reachable by scrolling; for truncated values, record only the visible prefix.
- **Replica side**: read the complete value within the declared output region regardless of window width, scroll position, or ellipsis truncation; rejoin soft line wraps caused by narrow viewports.
- **Five read states**:
  1. `VALUE` (non-empty value)
  2. `EMPTY_LIST`
  3. `NULL`
  4. `ABSENT` (target not found — scored as FAIL)
  5. `UNREAD` (read fault — judge-side errors only)
- **Handling `UNREAD` faults**: retry twice → if still failing, run a self-check against the original site and another replica (if self-check reads cleanly, the fault belongs to that replica and counts as FAIL; if self-check also fails, it is a judge bug—fix the judge and re-score everything) → remaining unresolvable `UNREAD` items are excluded from the denominator. If a replica's `UNREAD` rate exceeds 2%, do not publish scores for that replica.
- **Append-only read library**: Visibility helpers (`RK2_JS`, `uia_visible2`, `note_hidden`, `note_pseudo`) are additive; legacy `RK` and `uia_visible` remain untouched. New apps use these helpers; frozen apps are never retroactively switched.

### 2.3 Pre-Read Stability Wait (`wait_stable`)
- **Rule 1 (Default settle)**: before reading, wait until *no loading indicator* ∧ *network idle ≥ 500 ms* ∧ *3 consecutive identical reads spanning ≥ 1 s* (timeout cap: 8 s). Native desktop apps without network signals check consecutive stability of target control values. Automatically detects and excludes "clock fields" (a small set of fields that change on every read) from the stability check.
- **Rule 2 (Timed writers)**: for delayed-effect writes (auto-lock, clipboard auto-clear, autosave, "takes effect after N seconds"), before declaring `no_dep` / no effect, wait `duration + 20%` as registered in `tier_config.wait_stable.timed_writers` and perform 1 additional read. Unregistered writers do not trigger Rule 2.
- **Rule 3 (Reload persistence)**: for SaaS reload checks, before declaring `no_dep`, wait for an explicit "saved" indicator or network idle prior to triggering reload.
- Rules 2 and 3 activate only when an initial check reads no difference; they apply only to new signings, new probes, and new freezes (frozen bundles and existing signed receipts are not retroactively re-run). Individual app drivers should not re-implement ad-hoc pre-read waits.
- **Status**: Enabled via `tier_config.wait_stable.enabled`, with telemetry logged to `<app>/logs/wait_stable/telemetry.jsonl`.
- **Known limitations**:
  1. Timed writers must be declared in `tier_config.wait_stable.timed_writers` (Rule 2 does not trigger otherwise; new app templates must include this entry or explain its absence in `config_na`).
  2. Batch replay verifies stability only at the terminal state and cannot detect early reads at intermediate checkpoints → new app drivers should read step-by-step.
  3. `expect_change`, `debounce_ms`, `done_marker`, and GT-side timeout invalidation are not yet implemented.

## 3. Comparators
- **Supported core comparators**: `exact` / `text`, `num`, `json`, `multiset` / `set` (allowed only when two original-site runs differ in order or the UI explicitly declares unordered semantics), `prefix`, `css_color` (±2 per RGB channel), `re`, and length comparators (character count, line count, item count).
- **Retired loose comparators** (disabled; must not be used): fuzzy whitespace (`ws_insensitive`), substring match (`token_contains`), dropping extra keys (`drop_extra_keys`), and dropping extra list items (`list_drop_items`).
- **Whitelist of allowed representation differences (W1–W10)**: only these 10 equivalences count as equal, each strictly bounded to its declared scope:

| ID | Allowed Difference | Scope |
|---|---|---|
| **W1** | Line endings (`CRLF` / `CR` / `LF`) | All fields |
| **W2** | Invisible whitespace: trailing spaces on lines, leading/trailing blank lines, leading/trailing spaces in input values | All fields |
| **W3** | Non-breaking spaces and zero-width characters | All fields (unless `zero_width_semantic` is set) |
| **W4** | Color notation (`#abc` / `#AABBCC` / `rgb()`) | Color fields only |
| **W5** | Superscript/subscript digits (`m²` = `m2`) | `unit_label` fields only |
| **W6** | Straight vs. curly apostrophes | User-authored names (`name_text`) only |
| **W7** | Numeric formatting (thousands separators, trailing zeros) | Disabled when the task modifies precision or number format (`precision_sensitive`) |
| **W8** | Tabs vs. spaces | Leading line indentation only (`indent_tab_width`) |
| **W9** | Empty-value equivalence | Empty option in dropdowns/inputs (`empty_select`) only |
| **W10** | Paragraph-level rich-text comparison | Fields explicitly declared with `paragraphs` |

- Field declarations in `tier_config.json` (`field_decl`: `unit_label`, `name_text`, `num`, `indent_tab_width`, `empty_select`, `paragraphs`) control whether W5–W10 activate. Omitting a declaration makes comparison strictly tighter, never looser.
- **Presentation normalization (`present_norm`)**: declared per field root in `fields.json` and mirrored verbatim in `tier_config.json` (`none` | `separator_ws_insensitive` | `ws_insensitive` | `casefold`). See [TIER_CONFIG.md §2](TIER_CONFIG.md#2-judging-field-declarations-controls-w5w10-omission-is-stricter) and [POLICY.md](POLICY.md).
- **Symmetry & global scope**: every comparison rule applies to the entire field in both directions (pass and fail). Ad-hoc relaxation for a single failing assertion is forbidden; modifying a rule requires re-scoring the full set and reporting deltas in both directions.

## 4. State-Type Judging Rules

| State Type | Judging Rule |
|---|---|
| Text | Full-value comparison; long text additionally reports line-level pass rate |
| List / Ordering | Full-value ordered comparison; delete operations additionally assert item absence |
| Toggle / Switch | Boolean state **and** its observable downstream effect must both be asserted |
| Persistence | True reload (page reload or process restart) followed by re-reading |
| Cross-View | Read back the written outcome from a different view |
| Settings | Must assert the behavioral effect; the setting value itself is auxiliary; compare only keys modified by the task (**H3**, setting fields only) |
| Composite Structures | For settings, compare only touched elements/keys (`split_struct`); for computed outputs, compare the entire structure strictly |
| Random / Time | Assert length and format (regex); clock-derived dates shift relative to evaluation date |
| Downloads | Compare JSON structurally; extract text for PDF; never compare file size |
| Charts / Canvas | Compare rendered labels and marker counts, never raw pixels; mark unextractable visuals as untestable |
| Editors | Read rendered lines with soft wraps rejoined into logical lines; for syntax highlighting, assert presence only |
| Robustness | Assert behavior class only: error message shown / output empty / input rejected |

## 5. Assertion Requirements
- **At least one substantive assertion per effective test**: a strong assertion (exact/full-value or structural equality) that is **not** an echo (reading back the literal input from the same control), **not** a static value (unchanged throughout the task), and **not** an auxiliary (`aux`) field.
- **Weak assertions** (`ne`, `contains`, `not_null`, `unchanged`, etc.) cannot carry a test alone and must stay **≤ 20%** of the task set. Lint rejects vacuous assertions (e.g., `contains ""`, `in` with only empty values).
- **Visible changes caused by task actions are never downgraded**: counts, formatting, units, or date displays that change due to the task's actions and are visible to the user count as substantive assertions; only fields untouched by the task qualify as `aux` (`tier_config.presentation_changed_keep`). Misclassified `aux` fields are blocked by Preflight ⑧.
- **Random fields** use structural assertion pairs: at least 2 assertions on the same field (length + regex) count as one strong assertion.
- **GT visibility**: expected values must be read on steps where they are visible to the user (Preflight ⑨). Clipboard (`C`) and download (`D`) channels are asserted as side effects and are exempt from `_nv` rejection.
- **Naive-stub calibration**: against two naive stubs ("echo input verbatim" and "do nothing"), every task must fail at least 1 substantive assertion on **both** stubs; new and revised tasks failing calibration are blocked.
- **Coverage & quality checks (H1–H4)**:
  - **H1**: Any render family representing ≥ 5% of showcase tasks must represent at least 1/3 of that share in held-out tasks.
  - **H2**: Tasks that collapse to only setting readbacks or input echoes once key checks are invalidated count as shallow tasks.
  - **H4**: Operations with observable side effects should carry assertions (report-only).

## 6. Scoring & Attribution
- **Task-level pass (B1)**: all non-shell steps execute cleanly and all scored assertions pass.
- **Shell steps do not fail the task**: steps in held-out tasks present solely to exercise a `used_cell:` gap—with no subsequent assertion depending on them—are tagged `role: shell` (derived offline from the ledger and original-site `og` without modifying the frozen bundle). Task-level pass depends only on scored assertions and **non-shell steps**; shell-step execution rate is reported separately as "shell coverage score."
- **Showcase judge masks (`judge_mask/v1`)**: optional `skip` / `split` assertion masks for frozen showcase bundles are stored in `logs/showcase/judge_mask.json` (`tools/showcase/judge_mask.py`; see [SCHEMAS.md](SCHEMAS.md)).
- **App primary score**: equal-weighted by task type with family-level aggregation. The primary formulation folds task types with `< 5` tasks or `< 3` families into `"Other"`, reported alongside the ungrouped legacy score, 95% confidence intervals, and raw B1. Family clusters are frozen upon first generation.
- **Two-way failure attribution** (no `convention` bucket):

| Class | Meaning | Handling |
|---|---|---|
| **`genuine`** (sub-tag `blocked`) | The replica produced the wrong result or could not execute the step | Scored normally; `blocked` additionally reports executability rate |
| **`artifact`** | Strictly limited to wrong GT, invisible expected value, or judge read fault—must attach evidence | Exclude that assertion simultaneously across **all** evaluated replicas |

- **Attribution order**: check visibility first → check allowed representation differences (W1–W10) → verify GT and observation accuracy → attribute all remaining failures to the replica. Anything visibly demonstrated in the showcase video is fair game.
- **Original-site bugs**: never test undemonstrated bugs; demonstrated quirks may be tested, but cannot be the sole substantive assertion of a task.
- **Code-backed rulings**: every judging ruling must be implemented in versioned, shared code used by both sides; verbal exceptions have no effect.
- **Downstream evaluation**: Stage 5 replica driving and scoring (Unified ID-Locator Protocol) consumes the Frozen Stage-4 Bundle Contract; see [stages/50_drive_and_view/STAGE.md](../stages/50_drive_and_view/STAGE.md).

## 7. Viewport & Visibility Policy
- **Original-site signing (`showcase.reveal`)**: during showcase signing, each step's logic-asserted targets (excluding `C`/`D` channels) are scrolled into the viewport before snapshot capture (`_revealed`). `_nv` records only targets that remain invisible even after scrolling.
- **Replica evaluation (reach semantics)**: the replay driver does **not** scroll for visibility checks; an element counts as visible if it is reachable via scrolling (`reach` semantics). For showcase scoring, assertions whose path or ancestor appears in the step's original-site `_nv` are masked out, and tests/tasks with all assertions masked are excluded from the denominator. Held-out scoring is unchanged.
- **Out of scope**: games and AI-video judging remain out of scope.

## 8. Single-Task Standard (Shared by Showcase & Held-Out)
> **Single source of truth.** Showcase tasks (both single-feature and dependency tasks) and held-out tasks obey the exact same task-level standard enforced by Gate 2, Held-Out gates, and Preflight.

A task is eligible for scoring if and only if it satisfies **all six** criteria:
1. **Verified logic point ≥ 1**: at least one step satisfies *"removing or altering this step changes the outcome of at least one assertion,"* verified via live-machine counterfactual replay (non-recorded probe pass for showcase; `probe_logic` / `mutant` for held-out). Echo-only points do not qualify.
2. **Effective tests ≥ 1**: every effective test has at least 1 strong (full-value) assertion; weak assertions remain ≤ 20% across the task set (§5). Scored tests per task ≤ `max_tests_per_task` (default `10`).
3. **Assertions target processed outcomes**: outputs, lists, counts, derived fields, clipboard, or downloaded contents—never raw echoes, static values, or `aux` fields (§5).
4. **Observable assertions**: expected values are read on user-visible steps (§2.2, Preflight ⑨; `C`/`D` channels are asserted as side effects).
5. **Naive-stub calibration + LLM review gate**: at least 1 substantive assertion fails on both the echo stub and the no-op stub, and the LLM review gate returns `keep` (accurate GT, substantive assertions, steps match assertions).
6. **Count assertions paired with content assertions (`count_content`)**: whenever a scored count field (e.g., card comment count, checklist `n/m`, badge count, line/word count—resolved via `tier_config.count_fields` > state model `readers.count_of` > default rules; presentation-only counts excluded) is asserted, the same scope (`count_content_scope`, default `task`) must also include a substantive assertion verifying the underlying counted content (comment text, checklist items/states, detail dates, etc.). Enforced on new tasks; report-only for frozen bundles and legacy workspaces. Auto-repair via `montage-forge heldout count-content fix` (backfills from existing signed reads without adding steps or re-signing).
