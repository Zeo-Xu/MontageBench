# Single Frozen Driver Protocol (`DRIVER_PROTOCOL.md`)

> Defines the Stage 5B single frozen driver architecture, the One-Path Principle, normalized `path_sig`, `ORIG_MAP.tsv`, static AST audit rules, dual-run locking, clean-environment spot-checking, and 4-tier discrepancy governance.
>
> Related specs: [IDLOC_STANDARD.md](IDLOC_STANDARD.md) · [REPLICA_VIEW.md](REPLICA_VIEW.md) · [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md)

---

## 1. Single Frozen Driver Architecture (Zero Replica Adapters)

A **single frozen driver** means one shared driver implementation per app. The exact same code runs during original-site locking (`--target orig`) and during replay on every replica (`--target replica`). There are no replica-specific adapters, workarounds, or branches.

### 1.1 `drive/drivers/` Package Layout and Contracts

`drive/drivers/` is a Python package (containing `__init__.py`). Full runner details are in [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md) §4.

- **Shared operations (`drive/drivers/ops.py` and `drive/drivers/local_*.py`)**:
  - Hold reusable UI actions (`ops.py`) and app-specific workflows (`local_*.py`) shared across tasks.
  - Every locate, gesture, and read call must go through the injected handle **`ctx.idloc.*`**.
  - Top-level operations call `ctx.idloc.op_begin("<op_name>")` once; internal helpers must not emit duplicate `op_begin` calls.
  - Allowed imports: only `from idloc import IdlocError` and pure standard data modules (such as `re`, `math`, `dataclasses`). Direct `import tools.idloc` is forbidden.

- **Shared snapshot readers (`drive/drivers/fields.py`)**:
  - Read visible screen state at assertion checkpoints and return a snapshot `dict`.
  - Snapshot entry points call `ctx.idloc.op_begin("snapshot:<step_id>")`.
  - Wrap each fallible `ctx.idloc.*` read in `try / except IdlocError as e:` so a single read failure does not abort the rest of the snapshot:
    - Set the failed field value to `None`.
    - Record `e.code` under `_readErrors[field_name]`.
    - Return `"_readErrors": errs` inside the snapshot `dict` (empty `{}` when all reads succeed).
  - Example snapshot written to `reads.json`:
    ```json
    {
      "task": "H01",
      "snapshots": {
        "step_1": {"urgent": true, "_readErrors": {}},
        "final": {"items": null, "urgent": true, "_readErrors": {"items": "NOT_FOUND"}}
      },
      "stopped_by_view_drop": null
    }
    ```

- **Thin task entry points (`drive/drivers/tasks/<task_id>.py`)**:
  - Must expose exactly one entry function: `def run(ctx) -> None:`.
  - Import shared helpers via `from drive.drivers import ops, fields` (and `local_*` as needed).
  - Read task parameters from the read-only dict **`ctx.args`** extracted from `tasks/ledger.json` (or `ctx.steps[i]["args"]` when multiple steps reuse a parameter name).
  - Persist each checkpoint incrementally via **`ctx.record_snapshot(step_id, data)`** so earlier snapshots are safely written to `reads.json` even if a later step triggers `ViewDropStop`.

- **Original-site isolation layer (`drive/ORIG_MAP.tsv` + original-site `idloc` backend)**:
  - Holds all original-site DOM quirks, non-standard state classes, and unnamed desktop controls.
  - Driver source files must contain zero original-site selectors, domains, or URL routes.

---

## 2. One-Path Principle and Normalized Path Signature (`path_sig`)

### 2.1 One-Path Principle
**The driver must execute the exact same code path on a replica as it executed on the original site during locking.** Do not add fallback branches to look "robust"—any branch never exercised on the original site can cause false positives or hide real bugs on replicas.

**Strictly forbidden** (blocked by both `da.py` `R3-onepath` and runtime `path_sig`):
1. Switching to a different API, ID, or selection rule based on a read result (`None`, empty string, wrong count, or unexpected format).
2. Re-locating, switching read methods, or issuing recovery gestures inside an `except` block.
3. Deciding whether to scroll, hover, click, or press keys based on a read result (except the 4 allowed patterns below).
4. Maintaining multiple read methods for the same field and choosing dynamically at runtime (including `if ctx.idloc.is_visible(A): ... else: ... read(B)`).

**Only 4 controlled dynamic patterns are allowed**:
1. **Controlled reveal**: Call `@idloc_api(kind="reveal")` primitives (backed by `kernel.bounded_iterate`, single container, hard cap `<= 50`, no read-method switching).
2. **Read-error isolation**: Use `try / except IdlocError` to log the error code in `_readErrors`, set the field to `None`, and keep reading remaining fields without switching paths. **Bare `except:` and `except Exception:` are strictly forbidden** so they never swallow `ViewDropStop`.
3. **Single same-gesture verification retry**: Retry the exact same ID, gesture, and arguments at most once if verification shows no effect; fail immediately if it still fails.
4. **Set-to-target-state**: Read a control's current standard state (checkbox, switch, radio, expanded state, or `select_by_keys`) and perform the single matching gesture only if it differs from the target parameter.

> Branches determined solely by **task parameters (`ctx.args`) or task steps** are allowed because both targets run with identical parameters.

### 2.2 Normalized Path Signature (`path_sig`) and `runtime_profile.json`
Both original-site locking and replica replay extract the top-level `(op_seq, api, id, gesture_classes)` sequence from `idloc_trace.jsonl`, apply **5 normalization rules**, and store the SHA256 digest in `drive/LOCKED.tsv` (`orig_path_sig`):

1. Fold `folded_span` iteration steps emitted by `@idloc_api(kind="reveal")` and `kernel.bounded_iterate` (0 steps and `n` steps normalize identically).
2. Fold the allowed 0-or-1 same-gesture retry.
3. Ignore the 0-gesture case when a set-to-target-state control already matches the target.
4. Allow recording error codes inside `_readErrors` blocks, while **forbidding** any new API/ID call after an error that did not occur on the original site.
5. **Legal `VIEW_DROP` prefix truncation (`--target replica` only)**: When replica replay hits a registered action/container `VIEW_DROP` in `drive/UNJUDGED.tsv`, the runner raises `ViewDropStop` at `trigger_op_seq` and stops cleanly. `path_sig` checks only the prefix `op_seq < trigger_op_seq` against the original-site prefix instead of reporting `path_switch`.

Any sequence mismatch outside these 5 rules fails immediately with **`path_switch`**.

Freeze `drive/runtime_profile.json` alongside the driver (platform/backend, viewport or window geometry, DPI, locale/timezone, runtime baseline version, `gesture_settle_ms`, `dialog_policy`, target launch/reset hooks, and optional `task_overrides`; see [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md) §3.1).

---

## 3. `ORIG_MAP.tsv` and Original-Site Mechanisms (`--target orig` Only)

1. **Declarative state rules (`::selected`, `::checked`, `::expanded`, `::enabled`)**:
   - Used when the original site does not expose standard ARIA or UIA states. `drive/ORIG_MAP.tsv` is the single source of truth (syntax in [IDLOC_STANDARD.md](IDLOC_STANDARD.md) §3.2 and [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md) §1.2).
   - **No chicken-and-egg deadlock**: `montage-forge drive da` checks syntax only. Positive and negative read evidence (`>= 1` real observation each) is written automatically to `drive/state_rules_evidence.json` during `montage-forge drive lock` and enforced at **Gate 4**. If a state never occurs on the original site, never guess a one-sided rule: **delete the unverified `state_rules` entry from `ORIG_MAP.tsv`** and record affected assertions in `UNJUDGED.tsv` (`source_kind=tool_gap`).
2. **Enumerated state rules (`::enum`) and blind-test fairness**:
   - When the driver calls `ctx.idloc.read_enum`, the original site evaluates `::enum` in `ORIG_MAP.tsv` while replicas read standard accessibility enum values (such as `aria-sort` or `aria-valuetext`). Observed values are recorded in `drive/state_rules_evidence.json`.
   - **Fairness rule**: Allowed `::enum` output labels must come exclusively from either (a) text **visible verbatim on screen** in Stage 3 showcase recordings (`demos/*.mp4`), or (b) **cross-app standard ARIA closed enums** listed in `taskbook/GIVEN_TASK.md` (such as `aria-sort` in `{ascending, descending, none}`). Otherwise `::enum` is forbidden and the assertions move to `UNJUDGED.tsv`.
3. **Fixed text slices (`<parent> >> @text("<substring>")`)**:
   - Fixed substrings without dedicated DOM/UIA nodes live only in `ORIG_MAP.tsv`, never in driver code.
4. **Original-site access ladder** (for hard-to-locate controls):
   - **Step 1**: Standard CDP/UIA locators or visible text regex (`text/=<regex>`).
   - **Step 2**: Transparent panel passthrough (`[transparent=true] <loc>`) or original-site keyboard + echo locating (`kbd_echo(...)`, with keys marked `scope=orig_only` in `GESTURES.tsv`; zero changes to driver or replica).
   - **Fallback**: If Steps 1–2 still cannot locate or read the control automatically, record affected assertions in `drive/UNJUDGED.tsv` (`source_kind=tool_gap`). **Manual-run exemptions are forbidden**—if it cannot be locked automatically on the original site, it is not scored.

---

## 4. Driver Implementation Rules and Action Alignment

- **Match original demo gestures**: Use clipboard paste (`Ctrl+A` / `Ctrl+V`) for paste steps, `type_text` for character-by-character typing, and `drag` for drag-selection. Never mutate the DOM with JavaScript or dispatch synthetic events.
- **Unconditional cleanup steps**: Cleanup steps that belong to the demo flow (such as `move_away` or `Escape` to dismiss a tooltip) must run unconditionally, never gated on a read value.
- **Unified settle timing**: Configure app-level settle delay once in `runtime_profile.json` (`gesture_settle_ms`) and wait via `ctx.idloc.settle(...)` symmetrically on both targets. Never scatter `time.sleep` in task scripts.
- **Native dialog policy**: Declare `auto_accept` or `auto_dismiss` for native `alert`/`confirm` in `runtime_profile.json` (`dialog_policy`, with optional per-task override `task_overrides.<task_id>.dialog_policy`). Native `prompt` is unsupported. When an in-app modal covers background elements, handle background assertions via Class B checks—do not add extra close/reopen gestures.
- **Native `<select>` popup hover-jump safety**: On Windows Edge/Chromium, leaving the pointer over an opened native `<select>` popup causes hover events to hijack subsequent `Home`/`ArrowDown`/`Enter` steps. Prefer `ctx.idloc.select_option(...)`, or move the pointer away (`move_away`) / close the popup while focused before stepping with arrow keys.
- **Return raw visible text only**: Drivers report exact on-screen text without trimming formats, changing case, or regex cleaning. Normalization belongs strictly in the frozen upstream judge core (`tools/lib/{comparators,judge,rules,units,present_norm,oracle_contract}.py`).

---

## 5. Static AST Gate (`da.py`), `DEPENDENCY_CHECK`, and `DEAD_PATHS`

### 5.1 Static Driver Audit (`montage-forge drive da [--task <id> | --all]`)

`da.py` reads `idloc.API_META` (auto-aggregated from `kernel/`, `std/`, and `ext/` by `tools/idloc/__init__.py`) and audits each task script, its full import closure, and all core tables:

| Rule Group | Rule IDs | Blocking Conditions and Boundaries |
|---|---|---|
| **`R1` Channel & Safety** | `R1-import`, `R1-idloc`, `R1-dyn` | Blocks browser, UIA, network, subprocess, filesystem, screenshot, and OCR imports (`R1-import`). Blocks dynamic code execution and file/builtin escapes such as `eval`, `exec`, `open`, `__import__` (`R1-dyn`). Allows only `ctx.idloc.*` and `from idloc import IdlocError` — forbids aliasing `ctx.idloc`, direct `idloc` imports, private attributes, or raw `Element` backend handles (`R1-idloc`). |
| **`R1` Tables & Args** | `R1-id`, `R1-idlit`, `R1-sys`, `R1-orig`, `R1-gesture`, `R1-textarg`, `R1-tables` | Every visible ID must exist in `ID_TABLE.tsv` and `ORIG_MAP.tsv` (`R1-id`, `R1-orig`). Every `role=system` ID must exist in `ID_TABLE.tsv` with a valid `system_type` (`R1-sys`); **OS-level channels (`clipboard`, `download`, `app_lifecycle`, `native_dialog`) are exempt from `ORIG_MAP.tsv`** (`address_bar` and `window` register as needed). **`R1-idlit` allows only 3 static forms**: (1) string literal, (2) module-level constant dict/tuple of string literals (e.g., `TAB_MAP = {"a": "APP-0001"}`), (3) local `Element` bound in the same scope by `find`/`find_all`/`pick`/`related*`. Gestures, hotkeys, and `canvas_op:<op_name>` must be listed in `GESTURES.tsv` (checked via `API_META[fn].gesture_classes`), **and every literal/constant key chord in `press_keys()` / `select_by_keys()` across all code branches (including fallback branches) must be registered for `scope=both/replica`**. `find_text`/`click_text` reject empty strings (`R1-textarg`). |
| **`R2` Anti-Hardcoding** | `R2-gt` | **Hard block**: Driver and local helper code must never contain task GT expected values as literals or long substrings (exempting task input parameters and generic booleans/enum tokens). |
| **`R3` Contracts & One-Path** | `R3-readfmt`, `R3-snapraise`, `R3-findrep`, `R3-domain`, `R3-stack`, `R3-onepath`, `R3-webgeom`, `R3-optstate`, `R3-within` | **`R3-readfmt`**: No value formatting or cleaning on reads. **`R3-snapraise`**: Every `ctx.idloc.*` call reachable from a snapshot that lists errors in `API_META[fn].raises` must be isolated by `except IdlocError` and set the field to `None`; hard-blocks bare `except:`, `except Exception:`, and catching `ViewDropStop`. **`R3-findrep`**: Group `[i]` IDs cannot be passed directly to `find()` (except row-scoped children via `within=`). **`R3-domain`**: No original-site domains or app-specific URL routes. **`R3-stack`**: No backend/platform branching (`_kind == 'uia'`/`'cdp'`) and no absolute pixel coordinate bands or fixed control pixel sizes. **`R3-onepath`**: Enforces the One-Path Principle (§2.1). **`R3-webgeom`**: APIs with `kind="web_geometry"` are allowed only when `runtime_profile.platform == "web"`. **`R3-optstate`**: Forbids raising when optional state readers (`is_checked`/`is_selected`/`is_expanded`/`read_enum`) return `None` or fail `is not True` (including inline `if` calls; explicit `is False` checks remain legal), unless waived because `REPLICA_VIEW.tsv` explicitly mandates that ARIA attribute. **`R3-within`**: Forbids implicit parent-container contracts (`within=PARENT` on a `repeat=1` singleton ID when `PARENT` is not in that ID's `container_id` ancestor chain in `ID_TABLE.tsv`). |
| **`DEPENDENCY_CHECK`** | Two-phase closure & private-reader audit | **Phase 1 — Pre-lock (`montage-forge drive da`)**: Verifies the static import closure resolves cleanly, checks for unregistered private readers or hidden cross-page state, and validates `ORIG_MAP.tsv` `state_rules` syntax (does not require `LOCKED.tsv` yet). **Phase 2 — Post-lock (locked tasks, `Gate 4`, and `spot-check` Layer 1)**: Enforces a 100% match between the static import graph and `LOCKED.tsv` `deps_sha`. |

> Rare false positives use line-scoped waivers in `drive/DA_WAIVERS.tsv` (`file + line + rule_id + code_sha + reason + approved_by`). Wildcard waivers are forbidden, and `pending_approval` is blocked at Gate 4.

### 5.2 `DEAD_PATHS` Audit (`drive/DEAD_PATHS.tsv`)

After original-site locking, run `montage-forge drive dead-paths` to find every `ctx.idloc.*` call site in the driver that never executed on the original site. Classify each call site in `drive/DEAD_PATHS.tsv` (do not create the file if 0 rows) and clear all unapproved entries:

| Category | Definition | Approval Requirement | Stage 5C `REPLICA_VIEW.tsv` Handling |
|---|---|---|---|
| **`a` (Unreachable across all task params)** | Branch in a shared helper that is statically unreachable under **all frozen task parameters** of this app. | Statically proven unreachable across all frozen task parameters. | **Exclude from view** (unless the same ID is used by another live call site or `demo_only`). |
| **`b` (Visible-then-read guard)** | Pattern like `if ctx.idloc.is_visible(ERR_ID): read_text(ERR_ID)`. | (1) No `else` branch switching to another control (avoids violating `R3-onepath`); (2) at least 1 real positive read of that ID in another locked task or in 5A `view/inventory_probe.json`. | **Must keep in view** (`id`, `role`, `visible_name`, `description`, `repeat`, `container_id`, `demo_ref`). |
| **`c` (Reveal / idempotent guard)** | Pattern like `if ctx.idloc.is_checked(el) != target: click(el)`. | Prove the same branch executed in another locked run of that function; otherwise run a stateless one-off verification `montage-forge drive run --task <id> --target orig --verify-branch <file:line>` before freeze and record `proof_ref` (`runs/<run_id>#op<N>`) without altering task params or `LOCKED.tsv`. | **Must keep in view**. |

---

## 6. Dual-Run Original-Site Locking (5B) and Clean-Environment Spot-Check (5C)

### 6.1 Stage 5B Dual-Run Locking (`montage-forge drive lock --task <id>`)

Run on every `src == "heldout"` task in `tasks/ledger.json` except human-approved `POLICY_EXCLUDE` tasks. **`montage-forge drive lock` automatically runs `montage-forge drive idloc-lint` (including `CORE.sha256` verification) before execution.**

1. **Clean reset + clock shift**: Between Run 1 and Run 2, call `reset_hook` from `runtime_profile.json` to restore a clean baseline state, and apply a **clock shift** to Run 2 (for example, `+1 day`, matching Stage 4 dual-run rules).
2. **Normalized agreement & non-degeneracy**:
   - Compare Run 1 and Run 2 `reads.json` using the frozen upstream `present_norm` and `comparators.py` (including date/time comparison rules). Both runs must produce identical normalized values, identical `orig_path_sig`, and identical judge verdicts. Record `run_id_1` and `run_id_2` in `drive/LOCKED.tsv`.
   - **Mandatory `ne` (not-equal) non-degeneracy check**: Every `ne` assertion must read a value that is not `None`, not an empty string, and not listed in `_readErrors` (so read failures never falsely pass `ne`).
3. **Exception-table overlay & failure evidence preservation**:
   - During judging, `montage-forge drive lock` applies current `DROPPED.tsv`, `UNJUDGED.tsv` (`source_kind=tool_gap` only; ignores 5C `view_drop`), `GT_FIX.tsv`, `PROJECTION_RULES.tsv`, and `READ_REMAP.tsv`.
   - If an unclassified GT mismatch occurs, **`montage-forge drive lock` keeps both `drive/runs/<run_id_1>` and `drive/runs/<run_id_2>` on disk and prints a per-assertion diff** (you can also debug quickly with `montage-forge drive run --task <id> --target orig`). Use those run IDs as evidence (e.g., `GT_FIX.tsv` `orig_run_ids`), update the relevant table, and re-run `montage-forge drive lock`.
   - Columns requiring human sign-off (`approved_by` in `GT_FIX.tsv`, `DROPPED.tsv` for `A1`/`POLICY_EXCLUDE`, and `DA_WAIVERS.tsv`) may temporarily hold `pending_approval` while locking, but **`montage-forge gates gate4` hard-blocks `pending_approval`** (`[HITL STOP #1]`). Agents must never fill in a human approver name.
4. **`POLICY_EXCLUDE` whole-task exemption**:
   - Held-out tasks excluded by policy (for example, human-approved ToS, privacy, or safety exclusions) do not need a `tasks/<id>.py` script or locking. Record one row in `drive/DROPPED.tsv` (`drop_class=POLICY_EXCLUDE`, `exact_key=*`, `approved_by=pending_approval`) for `[HITL STOP #1]` sign-off.
5. **Stage 4 `_nv` mask handoff**:
   - At Step 0, `montage-forge drive nv-queue` extracts `drive/nv_review_queue.json` from `oracle_generation/<tid>.json` (`snap["_nv"]`) and `tier_config.json` (`nonvisible_fields`). During 5B, review every item with the Class B 4 questions; Gate 4 requires 100% resolution (`restored`, `dropped`, or `unjudged_tool_gap`).

### 6.2 Stage 5C Slice-SHA Verification and Clean-Environment Spot-Check (`montage-forge drive spot-check [--live-rerun]`)

Instead of re-running 100% of tasks, `montage-forge drive spot-check` runs Layer 1 (offline slice-SHA check) by default and Layer 2 (live sample rerun) when `--live-rerun` is passed, writing `drive/spot_check_report.json`:

1. **Layer 1 — 100% offline per-task slice SHA verification**:
   - Verifies all **7 hashes/pins** for every row in `drive/LOCKED.tsv` against the current workspace: `script_sha`, `deps_sha`, `idloc_pin` (`kernel/` + `std/` + task-called `ext/`), `orig_map_sha` (task's consumed ID rows), `id_table_sha` (task's consumed IDs + container closure rows), `gestures_sha` (task's consumed gesture rows), and `runtime_profile_sha` (shared baseline + task `task_overrides`).
   - Adding unrelated tasks or unrelated `ext/` files never breaks unaffected tasks, while any real change to a task's dependencies is caught 100% of the time.

2. **Layer 2 — Clean-environment risk-weighted sample rerun**:
   - **Sample size & deterministic selection**: `max(5, ceil(10% * locked_tasks))` (or all tasks if `< 5`), chosen with a fixed seed prioritized by: (1) oldest lock timestamp (longest drift window), (2) tasks touching `DROPPED`, `GT_FIX`, `READ_REMAP`, or revoked drops, and (3) tasks exercising core shared `ops`/`local_*` and complex pages.
   - **Clean environment**: Use a fresh clean container or empty profile matching `runtime_profile.json` for single-app pipelines; use a clean Replay VM for long-running or full-suite reruns.
   - **Original-site parity check**: Run under `--target orig`, applying `source_kind=tool_gap` only and **ignoring 5C `source_kind=view_drop`** (`view_drop` applies only to `--target replica`). Judge verdict, normalized `reads.json`, and `orig_path_sig` must all match `drive/LOCKED.tsv`.
   - **Failure expansion & circuit breaker**:
     - If **1 task fails**: diagnose the root cause and run `montage-forge drive spot-check --expand-closure <task_id>` to re-verify the affected closure (same page family union tasks sharing the same `local_*.py` or underlying `idloc` API family).
     - If **`>= 2` tasks fail** or a shared-layer defect is found: trip the circuit breaker, fix the defect, and re-verify 100% of the affected closure. Any edit to drivers, mappings, or runtime profile must rerun the invalidation loop (`da → lock → dead-paths → strict-rules → Gate 4`; see [STAGE.md](../stages/50_drive_and_view/STAGE.md) §5C).

---

## 7. Four-Tier Discrepancy Classification, Decision Tree, and Scoring Governance

When dual-run original-site readings disagree with the upstream frozen ground truth (`oracle_generation/` + `tasks/ledger.json`), **never edit upstream frozen files in place**. Classify every discrepancy into one of the four tiers below (no "other" bucket):

```text
Original-site dual-run read != Upstream frozen GT
 ├─ Whole task excluded by policy? ──────────────────────────────► DROPPED.tsv (drop_class=POLICY_EXCLUDE, exact_key=*)
 ├─ Original GT itself is wrong (A1)? ───────────────────────────► Attach root-cause proof + human approval (blocked at Gate 4)
 │                                                                 ├─ Reproducible via dual-run lock ──► GT_FIX.tsv (keeps scoring)
 │                                                                 └─ Cannot be re-measured ───────────► DROPPED.tsv (drop_class=A1)
 ├─ Original site changed so steps no longer reproduce (A2)? ────► DROPPED.tsv (drop_class=A2)
 ├─ Assertion target is completely invisible at that step? ──────► Ask the Class B 4 Questions in order:
 │     ├─ (1) Finite enum with 1-to-1 visible effect now? ───────► Yes → PROJECTION_RULES.tsv (keeps scoring)
 │     │                                                           └─ No → DROPPED.tsv (B, B_no_proj)
 │     ├─ (2) Visible on screen, but idloc/OS cannot read it? ───► UNJUDGED.tsv (source_kind=tool_gap)
 │     ├─ (3) Visible at another existing step? ─────────────────► Meets all 4 guards → READ_REMAP.tsv (keeps scoring)
 │     │                                                           └─ Fails guards or 3 off-screen exceptions → DROPPED.tsv (B, B_no_remap)
 │     └─ (4) Never rendered on screen at any step? ─────────────► DROPPED.tsv (B, B_never_visible)
 └─ Element never appears in any delivered demo video? (Stage 5C) ► VIEW_DROP + UNJUDGED.tsv (source_kind=view_drop)
```

### 7.1 Class B Four Questions and Anti-Abuse Rules

1. **B#1 — Visible-effect projection (`drive/PROJECTION_RULES.tsv`, judge-side)**:
   - The driver returns raw visible values only (obeying `R3-readfmt`). The judge projects values using `raw_visible_expr` and `enum_map_json`.
   - Allowed only for **finite discrete visible semantics** (visibility, checked state, standard icon class, visible label text). **Exact RGB color values and pixel widths are forbidden.**
2. **B#2 — Tool gap (`drive/UNJUDGED.tsv`)**:
   - Visible on screen, but `idloc` or platform accessibility cannot read it. Record in `drive/UNJUDGED.tsv` with `source_kind=tool_gap`, `impact_kind=-`, `dropped_ids=-`, `trigger_step=-`, `trigger_op_seq=-`. Never file tool gaps under Class B.
3. **B#3 — Remap to visible step (`drive/READ_REMAP.tsv`, judge-side)**:
   - The driver reads the field at an existing `visible_step` into `reads.json`; the judge remaps the assertion using `READ_REMAP.tsv`.
   - Must satisfy all **4 hard guards**: (1) original-site dual-run GT is identical at both steps; (2) no mutating action occurs between the two steps; (3) `visible_step` is an existing step of the task; (4) **must never cross a page navigation, save/submit action, or app restart** (to avoid hiding persistence bugs).
4. **B#4 — Never visible (`drive/DROPPED.tsv`, `drop_subclass=B_never_visible`)**:
   - Applies to localStorage, internal model fields, `visually-hidden` nodes, hover-only `title` attributes, or hidden option text leaked into original `innerText`.

> **Off-screen is not invisible**: Content reachable via `ensure_visible` or `read_all_scrolled` must be read by default. Only 3 exceptions may be filed as `DROPPED.tsv` (`drop_class=B`, `drop_subclass=B_no_remap`): (1) the field is explicitly defined as "current viewport only", (2) reading requires adding a modal-dismiss gesture not present in the original task, or (3) scrolling automatically closes the element.

### 7.2 `GT_FIX.tsv`, `STRICT_RULES.tsv`, and Zero-Flip Revocation

- **`GT_FIX.tsv` (prevents self-validation loops)**: Allowed for `A1` only. The replacement value must come verbatim from stable original-site dual-run lock runs, accompanied by independent proof of the original GT bug, human `approved_by` (Gate 4 blocks `pending_approval`), and non-degeneracy verification. If an assertion was first placed in `DROPPED.tsv` and later fixed, change its `DROPPED.tsv` row to `status=fixed_by_gt_fix`; if fixed directly on the first pass, do not add a `DROPPED.tsv` row.
- **`STRICT_RULES.tsv` (strict-only, never looser)**: Automatically generated by `montage-forge drive strict-rules` after 5B locking and re-checked in 5C (never hand-edited). Must be the minimal subset of upstream frozen `present_norm` / comparator rules—**never looser than Stage 4**.
- **Zero-flip revocation rule**: Before revoking an active drop to restore scoring, original-site verification must prove `pass == n`, `fail == 0`, and `null == 0`.

### 7.3 Anomaly Rate Thresholds and Dual-Metric Reporting

Gate 4, Gate 5, and `FREEZE.md` compute anomaly rates using an **exact set union** (preventing double-counting across tables):
- Let `excluded_unique = |DROPPED_active_keys ∪ UNJUDGED_keys|` (where `POLICY_EXCLUDE` with `exact_key=*` expands to all frozen assertion keys of that task).
- `anomaly_rate = excluded_unique / frozen_total_assertions`:
  - **Green (`<= 5%`)**: Passes normally.
  - **Yellow (`5% – 15%`)**: Must document per-item root causes in `FREEZE.md`.
  - **Red (`> 15%`)**: **Hard-blocked** at both `Gate 4` (5B `tool_gap` + `DROPPED`) and `Gate 5` (recomputed with 5C `view_drop`). Requires a human-approved waiver saved separately as **`drive/anomaly_waiver_gate4.json`** or **`drive/anomaly_waiver_gate5.json`** (each binding `excluded_unique_sha256`, `anomaly_rate`, `reason`, and non-`pending_approval` `approved_by`; separate files ensure 5C never overwrites Gate 4), or fixing driver/library gaps.

Every evaluation report and `FREEZE.md` must report **both metrics side by side**:
- **Primary pass rate**: `pass_rate = passed / judged` (where `judged = frozen_total_assertions - excluded_unique`)
- **Judged coverage**: `judged_coverage = judged / frozen_total_assertions`

---

## 8. Cross-Replica Replay Fairness, Reset Hygiene, and Deduplicated Scoring

Large-scale unified replay across independent replicas can surface failure modes that never trigger during original-site locking. Apply these five engineering invariants to keep replay scores focused purely on true rebuild quality:

1. **Cross-task clean-state reset (`state_paths` & isolated profiles)**:
   - Desktop and Electron replicas often persist state under OS user-profile directories (such as `%APPDATA%`/`%LOCALAPPDATA%` on Windows or `$XDG_CONFIG_HOME`/`$XDG_DATA_HOME` on Linux). Isolate user-profile storage per task on full reset (while preserving the current task's profile across an explicit in-task `app.restart` / `app.reload` step), declare `state_paths` and `own_markers` in the replica target config, and verify CDP/HTTP ports are cleanly released between tasks.
   - Parse `package.json` and JSON manifests with `utf-8-sig` so optional UTF-8 BOM headers never break manifest loading.
   - Under `--target replica`, skip any origin-only external network probe so offline replay environments never stall on DNS/TCP timeouts.
2. **Non-blocking startup health gate & resilient CDP transport**:
   - During replay startup, wait strictly for expected initial IDs (matched via whitespace-delimited `[data-testid~="<id>"]`) during a bounded startup grace window (for example, 10 seconds). Once the page reaches `readyState=complete` with visible rendered content (excluding 404/directory error pages), hand off to the frozen driver rather than failing the whole suite when a single optional initial ID is absent.
   - In the shared CDP runtime layer (never via driver-side fallback branches), handle transient WebSocket disconnects on stateless navigation/reload calls and deterministic `beforeunload` dismissal on explicit reload steps.
3. **Isolated per-task execution & closure-only packaging**:
   - When replaying multi-task suites in an isolated VM or container, package only each task's static AST dependency closure plus pinned `idloc` artifacts (zero unused historical files, zero symlinks, zero `.pyc`), verify `MANIFEST.sha256` integrity, and execute tasks in isolated per-task child processes to eliminate cross-task state bleed.
4. **Unambiguous presentation normalization vs. logic red lines**:
   - Keep raw driver outputs untouched (`R3-readfmt`) and preserve frozen original-site GT. Any offline presentation normalization rule (such as stripping editor line-number gutters, normalizing currency whitespace, or comparing unordered tag lists) must be documented, versioned, and strictly audited so it never waives business-logic errors.
5. **Deduplicated independent feature-point metrics (`dedup_func`)**:
   - Full-task pass rate strictly measures end-to-end multi-step closure, while raw assertion pass rate can over-weight high-frequency controls tested across many tasks.
   - Alongside full-task pass rate and `judged_coverage`, report **deduplicated logic feature-point scores** computed over outcome (`logic`) assertions only (excluding structural `gate` existence checks) grouped by unique `(page, op, normalized_field_path)`:
     - **`dedup_mean` (recommended primary diagnostic)**: average pass rate per unique feature point, then equal-weighted mean across all unique feature points.
     - **`dedup_strict`**: fraction of unique feature points that passed 100% of their occurrences.
     - **`dedup_cov`**: fraction of unique feature points that passed at least once.
