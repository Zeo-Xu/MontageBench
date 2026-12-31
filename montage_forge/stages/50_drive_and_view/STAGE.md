# Stage 5: ID-Based Driver & Replica View (`50_drive_and_view`)

> Designed for reliable autonomous agent execution; consumes the frozen Stage 0–4 package and finishes at the **5C frozen release package**; run all commands via the unified CLI dispatcher `tools/bin/montage-forge` from the app workspace root — or pass `--app <dir>` if running elsewhere.
>
> **Authoritative References (this document controls the workflow and state machine; see each standard for detailed specs)**:
> - Environment setup & `montage-forge drive doctor` check: [ENVIRONMENT.md](../../docs/ENVIRONMENT.md) / [QUICKSTART.md](../../docs/QUICKSTART.md)
> - Gate 4 & Gate 5 HMAC gate rules: [STAGE5_GATES.md](../../standards/STAGE5_GATES.md)
> - Shared locator library, atomic layers & `idloc-lint`: [IDLOC_STANDARD.md](../../standards/IDLOC_STANDARD.md)
> - Single frozen driver, same-path rule, static gates, spot-check & anomaly handling: [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md)
> - Driver-first 7-column replica view, set closure, `VIEW_DROP` & delivery allowlist: [REPLICA_VIEW.md](../../standards/REPLICA_VIEW.md)
> - All table schemas, JSON sidecars, driver `ctx` contract & 3 control examples: [STAGE5_SCHEMAS.md](../../standards/STAGE5_SCHEMAS.md)

---

## 0. Goal, Workspace Layout, Overview & Human Stop Protocol

### Goal
Using only the frozen Stage 0–4 package—and **without touching any replica**—produce two strictly isolated, mutually consistent frozen packages:
1. **Evaluator frozen driver package (NEVER share with the replica builder)**: A single frozen driver running through `ctx.idloc`, locked with dual runs on the original app, verified by static gates, path signatures, anomaly classification, and clean-environment Replay VM / container spot checks.
2. **Replica builder delivery package (strict allowlist)**: `demos/*.mp4` + `taskbook/{GIVEN_TASK.md, id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}}`.

### Workspace Layout (Read-Only Upstream / Internal Workspace / Strict External Delivery)

```text
<app_workspace>/
├── [Upstream Frozen Package, Stage 0–4 — READ-ONLY]
│   ├── tasks/{ledger.json, manifest.json}      # showcase + held-out tasks, steps, params & assertions
│   ├── exploration/{controls.json, cells_a3.json, precrawl_scope.json}
│   ├── deps/dep_graph.json
│   ├── demos/*.mp4                             # Flat Stage 3 demo videos (if not flattened yet: demos/final/)
│   ├── oracle_generation/<tid>.json            # Dual-run frozen GT, per-step _nv, runs[].t0 & frames_check
│   ├── mech/ops.json, fields.json, tier_config.json
│   ├── logs/heldout/{PREFLIGHT.md, ACCEPTANCE.md, CLOSEOUT.md}
│   ├── logs/showcase/demo_manifest.json              # Optional: Stage 3 gap-to-video-segment index
│   ├── logs/showcase/judge_mask.json        # Optional: showcase judging mask
│   └── gate_pass_{1,1b,2,3}.json, judge_version.json
│
├── [Stage 5 Evaluator Internal Artifacts — NEVER SHARE WITH REPLICA BUILDER]
│   ├── drive/
│   │   ├── ID_TABLE.tsv                        # Required core table #1 (includes origin & role=system rows)
│   │   ├── ORIG_MAP.tsv                        # Required core table #2
│   │   ├── GESTURES.tsv                        # Required core table #3 (shortcuts & canvas_op:<name>)
│   │   ├── runtime_profile.json                # Initialized in 5A.2; cross-stack baseline, hooks & task_overrides
│   │   ├── LOCKED.tsv                          # Required 5B lock ledger (per-task slice SHAs, dual run_ids & orig_path_sig)
│   │   ├── STRICT_RULES.tsv                    # 5B/5C machine-generated read-only minimal comparison rules
│   │   ├── nv_review_queue.json                # _nv review queue generated in Step 0 by `montage-forge drive nv-queue`
│   │   ├── state_rules_evidence.json           # On-demand: auto-collected live read evidence for declarative state / ::enum rules
│   │   ├── spot_check_report.json              # 5C `montage-forge drive spot-check` verification report
│   │   ├── drivers/{__init__.py, ops.py, fields.py, local_*.py, tasks/<task_id>.py}
│   │   ├── runs/<run_id>/{reads.json, idloc_trace.jsonl, path_sig.txt, meta.json}
│   │   └── [Conditional tables/sidecars — omit if 0 rows]
│   │       ├── DROPPED.tsv, UNJUDGED.tsv, DEAD_PATHS.tsv
│   │       └── GT_FIX.tsv, PROJECTION_RULES.tsv, READ_REMAP.tsv, DA_WAIVERS.tsv, anomaly_waiver_gate{4,5}.json
│   ├── view/
│   │   ├── inventory_probe.json                # 5A/5B idempotently merged probe snapshot (demo_only/tab_stop/container/DEAD_PATHS(b))
│   │   ├── REPLICA_VIEW.candidate.tsv          # The ONLY working draft edited by humans or agents in 5C
│   │   └── VIEW_EVIDENCE.json                  # 5C four-source cross-checked internal evidence sidecar
│   ├── FREEZE.md, MANIFEST.sha256
│   └── gate_pass_{4,5}.json                    # HMAC gate certificates compatible with Stages 1–4
│
└── [Stage 5 Replica Builder Delivery Package — STRICT ALLOWLIST]
    └── taskbook/
        ├── GIVEN_TASK.md
        └── id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}
```

### Workflow Overview & Mandatory Human Stop Protocol (`[HITL STOP]`)

```text
Step 0 Verify Upstream ──► [5A] Element Inventory, runtime_profile Setup & Live Probing
                             ▼
                           [5B] On-Demand Library Ext + Single Frozen Driver, Static Gates & Dual-Run Lock ──► [HITL STOP #1 (if needed)] ──► Gate 4
                             ▼
                           [5C] Build 7-Column View, One-Way Sync & Audits, Spot-Check & Allowlist Pack ─────► [HITL STOP #2 (if needed)] ──► Gate 5
```

**Anomaly Rate Bands** (evaluated at Gate 4 and again with 5C `view_drop` at Gate 5):
- **`<= 5%` (green)**: Passes automatically.
- **`5%–15%` (yellow)**: Allowed, but every anomaly item must be explained in `FREEZE.md`.
- **`> 15%` (red)**: Blocked until a human reviewer signs the corresponding anomaly waiver.

> **Hard Agent Stop Rule**: Stage 5 has **only 2 `[HITL STOP]` points**. If neither triggers, run end-to-end automatically. When either triggers, **pause immediately**, report the pending rows, `evidence_ref`/`root_cause_ref`, and anomaly rate to the human reviewer, and wait for human sign-off before running the gate. **NEVER self-fill `approved_by`.**
> - **`[HITL STOP #1]` (before Gate 4)**: Any `pending_approval` row exists in `GT_FIX.tsv`, `DROPPED.tsv` (`A1` or `POLICY_EXCLUDE`), or `DA_WAIVERS.tsv`, OR the 5B `anomaly_rate > 15%` red band triggers (requires a human-signed `drive/anomaly_waiver_gate4.json`).
> - **`[HITL STOP #2]` (before Gate 5, if needed)**: New 5C `VIEW_DROP` entries push the full `anomaly_rate > 15%` into the red band (requires a human-signed `drive/anomaly_waiver_gate5.json`; do not overwrite the Gate 4 waiver).

---

## Step 0: Verify Upstream Frozen Package (Required Before Starting)

- **Input**: Read-only upstream Stage 0–4 workspace.
- **Actions**:
  1. Run Stage 5 environment preflight first (`montage-forge drive doctor --app .`).
  2. Verify every upstream gate certificate one at a time (`--verify` accepts a single value; skip if running Stage 5 standalone with `--standalone`):
     ```bash
     for g in 1 1b 2 3; do montage-forge gates pass --verify "$g"; done
     ```
  3. Confirm Stage 4 exit files exist and show a passing status (`logs/heldout/PREFLIGHT.md`, `logs/heldout/ACCEPTANCE.md`, and `judge_version.json` — also check `tasks/judge_version.json` or `logs/heldout/judge_version.json` depending on where Stage 4 stamped it). Confirm flat `demos/*.mp4` files are ready (if videos only exist in `demos/final/*.mp4`, create read-only symlinks or flat copies without modifying the originals).
  4. Run `montage-forge drive nv-queue` to generate `drive/nv_review_queue.json`, and run `montage-forge drive api-index` to refresh `standards/IDLOC_API.md`.
- **Outputs**: `drive/nv_review_queue.json`, `standards/IDLOC_API.md`.
- **Exit Gate**: `montage-forge drive doctor` passes, all present upstream gate checks return `rc=0`, and `demos/*.mp4` is non-empty.

---

## Stage 5A: Pre-Drive Inventory & Live Probing

**Goal: Identify every required control by feature, initialize the runtime baseline, and verify reliable element matching on the original app before writing drivers in bulk.**

### 5A.1 Offline Inventory & Demo-Absence Risk Flagging
- **Inputs**: `tasks/ledger.json` (scan both `src == "heldout"` and showcase `clean_steps` inside `exploration/precrawl_scope.json`), `exploration/controls.json`, `fields.json`, `oracle_generation/<tid>.json`, `demos/*.mp4`.
- **Actions**:
  1. Break down control requirements while keeping **full distinguishing parameters (for example, which form, field, control name, or repeat index `form`/`field`/`control`/`n`), before/after states, and full field paths**. Never deduplicate by `(page, op)` alone.
  2. Build a reverse index (`control -> operation/field -> task_id`). Identify `demo_only` controls and `tab_stop` controls visible in the delivered demo videos. In an internal draft (such as `view/inventory_notes.json`, never delivered), flag candidate controls that appear only in held-out tasks and may be absent from the demos.
  3. **Hard rule (prevent 5A/5B gaps)**: Demo-absence flags in 5A are **risk notes only**. Never skip creating IDs, never skip writing drivers in 5B, and never apply `VIEW_DROP` early. Create IDs and mappings normally in 5A, and lock tasks on the original app in 5B so real `op_seq` values and pre-step snapshots are captured (suspected missing read-only leaves naturally land in the `_readErrors` isolation block). Defer all `VIEW_DROP` decisions to 5C after checking all delivered demo videos.
  4. Record system channels (clipboard, window, address bar, downloads, app lifecycle, native dialogs) in `ID_TABLE.tsv` with `role=system` and `origin=system` (`<PREFIX>-S###`). Assign each ID a single `origin` using strict priority: `system > task > demo_only > tab_stop > container`.

### 5A.2 Initialize Baseline, Probe the Original App by Feature & Populate Core Tables
- **Inputs**: 5A.1 inventory list, live original app.
- **Actions**:
  1. **Initialize `drive/runtime_profile.json` first**. At minimum, set platform/backend, viewport or window geometry, DPI, locale/timezone, baseline version, `target_entry.orig`, and a clean `reset_hook`. (Add `gesture_settle_ms`, `dialog_policy`, and `task_overrides` in 5B.)
  2. Feature by feature, verify before/during/after states on the original app and populate all 3 required core tables together: **`drive/ID_TABLE.tsv`**, **`drive/ORIG_MAP.tsv`** (OS-level system channels exempt), and **`drive/GESTURES.tsv`** (record relative canvas actions as `canvas_op:<name>`).
  3. **Table discipline**: If an ID already exists without a mapping, add its first binding in `ORIG_MAP.tsv` instead of creating a new ID. Multiple matches do not automatically justify `[i]` indexing. A missing mapping is not an empty list. For legacy JS or absolute-coordinate steps, confirm an equivalent visible UI control first.
  4. Run `montage-forge drive probe-ids` (supports `--ids <id1,id2>`, `--cdp-port <port>`, `--page-url <substr>`, or `--from-json <path>` for pre-collected probe facts; for controls inside modals or error banners, open that UI state in the attached app first or pass `--from-json`) to **idempotently merge** element facts by ID into `view/inventory_probe.json`. Cover: `origin=demo_only`, `origin=tab_stop`, **`origin=container` ancestor containers not called directly by drivers**, and known `DEAD_PATHS` class `b` (visible-then-read guard) candidates.
- **Outputs**: `drive/runtime_profile.json`, `drive/{ID_TABLE,ORIG_MAP,GESTURES}.tsv`, `view/inventory_probe.json`.
- **Exit Gate**: A feature module may enter 5B once every ID, mapping, gesture, and state rule it needs matches reliably on the original app.

---

## Stage 5B: On-Demand Library Extensions, Single Frozen Driver & Dual-Run Locking

**Goal: Build one frozen driver on top of the shared locator library, pass static checks first, lock every task with dual runs on the original app, classify anomalies, and sign Gate 4.**

### 5B.1 Search the Shared Library & Add Extensions Without Blocking
- **Actions**: First `grep` the purpose/return columns in `standards/IDLOC_API.md` (never guess function names). Follow the placement rules in [IDLOC_STANDARD.md](../../standards/IDLOC_STANDARD.md) §6:
  - App-specific workflow composition -> write in `drive/drivers/local_*.py`.
  - Original-app locator or non-standard state quirks -> write in `drive/ORIG_MAP.tsv`.
  - Truly missing reusable low-level capability -> add a standalone file `tools/idloc/ext/<verb>_<object>.py` (decorated with `@idloc_api`, calling only the 5 controlled `kernel/` entry points and `std/`, with zero imports between sibling `ext/*.py` files, 100% symmetric across both backends, no hand-written fake mock unit tests). Run **`montage-forge drive idloc-lint`** (1-second automated check of 6 strict mechanical rules plus byte-exact verification that `tools/idloc/CORE.sha256` is untouched), then run **`montage-forge drive api-index`** to refresh the lookup table and use it immediately. (No blocking; previously locked tasks do not call the new file, so their `idloc_pin` stays intact and they do not need re-locking.)

### 5B.2 Validate 1–3 Representative Tasks First, Then Scale Out
- **Actions**:
  1. Create the `drive/drivers/` package (with `__init__.py`), and put reusable actions in `ops.py` and visible state readers in `fields.py`. First get 1–3 representative tasks covering key actions and core snapshots passing on the original app to catch shared reading bugs early. Then write the remaining `drive/drivers/tasks/<task_id>.py` files (required entry point: `def run(ctx) -> None:`). For whole tasks excluded by policy (`POLICY_EXCLUDE`, such as ToS/privacy/safety exclusions approved by a human reviewer), skip writing a script and skip locking; record them directly in `DROPPED.tsv` with `exact_key=*` and `approved_by=pending_approval` for human sign-off.
  2. **Five strict coding rules** (see [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md) §1–§4):
     - Call only `ctx.idloc.*` (never touch underlying automation libraries, raw original-app selectors, backend branches, or absolute pixel coordinates).
     - Call `op_begin` once at each top-level action and once at each snapshot entry point.
     - Call `ctx.record_snapshot(step_id, data)` at every checkpoint.
     - Obey the same-path rule strictly (only the 4 approved dynamic patterns are allowed; snapshot error isolation may catch ONLY `except IdlocError` and record `None`—**never write bare `except:` or `except Exception:`**, which would swallow `ViewDropStop`).
     - Return raw text without reformatting, and include zero GT literals.
  3. Fill in `gesture_settle_ms`, `dialog_policy`, and per-task `task_overrides` in `drive/runtime_profile.json`.

### 5B.3 Pass Static Checks Before Live Locking
- **Actions**: Run `montage-forge drive da --task <id>` during single-task debugging, and `montage-forge drive da --all` before batch locking. This executes `R1` / `R2-gt` / `R3` plus pre-lock `DEPENDENCY_CHECK` (checks static import closure, bans unauthorized private readers, and validates `ORIG_MAP` state rule syntax, without blocking new tasks not yet in `LOCKED.tsv` or state rules awaiting live read evidence).
- **Exit Gate**: `montage-forge drive da` returns `rc=0`.

### 5B.4 Dual-Run Locking on the Original App, Failure Triage, Dead Paths & Strict Rules
- **Actions**:
  1. Run `montage-forge drive lock --task <id>` (performs full reset + dual run with a clock offset on Run 2, verifies normalized equality and non-degenerate `ne` assertions, auto-collects `state_rules_evidence.json`, and writes per-task slice SHAs into `LOCKED.tsv`).
  2. If `lock` fails, keep the dual-run logs (`drive/runs/<run_id_1>` and `<run_id_2>`) and per-field diff (you can also run `montage-forge drive run --task <id> --target orig` for a quick single-run smoke execution that records `gt_diff_errors` in `meta.json`; authoritative dual-run GT locking always happens in `montage-forge drive lock`). Triage with the table below before re-locking:

| `lock` Failure Symptom | Standard Fix (NEVER patch drivers blindly or add fallback branches) |
|---|---|
| `Run 1 != Run 2` | Check `reset_hook` state leakage and Run 2 clock-offset effects (verify Stage 4 comparison rules for date/time fields). |
| Degenerate `ne` assertion blocked | Read value is `None`, empty string, or logged in `_readErrors`. Fix the `ORIG_MAP` locator or element visibility; never bypass this check. |
| `AMBIGUOUS` multiple matches | Tighten the `ORIG_MAP.tsv` locator or narrow with a `within=` container. Never treat an unintended multi-match as `[i]`. |
| Dual runs match stably, but `!= GT` | Follow the decision tree in [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md) §7 (including `nv_review_queue.json`) to assign exactly one table: `DROPPED`, `UNJUDGED(tool_gap)`, `GT_FIX` (cite this run's `run_id_1,run_id_2`), `PROJECTION_RULES`, or `READ_REMAP` (put `pending_approval` in sign-off columns until reviewed). |
| `state_rules` only observed one state side | Never guess rules. Remove the unverified rule from `ORIG_MAP.tsv` and log the affected assertion in `UNJUDGED(tool_gap)`. |

  3. Drain `drive/nv_review_queue.json`: review each item using the Class B 4 questions in [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md) §7.1 and edit each item's `disposition` field directly in `drive/nv_review_queue.json` from `"pending"` to `"restored"`, `"dropped"`, or `"unjudged_tool_gap"` (updating `DROPPED.tsv` or `UNJUDGED.tsv` when dropping/unjudging).
  4. Once all planned held-out tasks are locked, run in order:
     - `montage-forge drive dead-paths`: Clear all unresolved entries and write `drive/DEAD_PATHS.tsv` as needed (for class `b` — visible-then-read guards missing positive live reads — run incremental `montage-forge drive probe-ids`; for class `c` — reveal/idempotent guards whose branch was not hit during locking — run `montage-forge drive run --task <id> --target orig --verify-branch <file:line>` to record `proof_ref`).
     - `montage-forge drive strict-rules`: Auto-generate read-only `drive/STRICT_RULES.tsv`.
- **Outputs**: `drive/LOCKED.tsv`, `drive/STRICT_RULES.tsv`, `drive/state_rules_evidence.json` (on-demand), and any needed anomaly tables.

### 5B.5 `[HITL STOP #1]` & Signing Gate 4
- **Actions**:
  1. Check for any `pending_approval` row (`GT_FIX`, `DROPPED(A1, POLICY_EXCLUDE)`, `DA_WAIVERS`) or 5B `anomaly_rate > 15%` (red band). **If triggered, stop immediately at `[HITL STOP #1]` and report to the human reviewer.**
  2. After all human approvals are recorded, run `montage-forge gates gate4 --app .` (add `--standalone` when running Stage 5 standalone without upstream `gate_pass_{1,1b,2,3}.json`). It verifies: all held-out (`src == "heldout"`) tasks except signed-off `POLICY_EXCLUDE` are locked; **built-in `montage-forge drive idloc-lint` passes including untouched `CORE.sha256`**; `montage-forge drive da --all` and post-lock `DEPENDENCY_CHECK` have zero blockers; `DEAD_PATHS` is clean; `nv_review_queue.json` is 100% resolved; `state_rules_evidence.json` covers all active state rules; zero `pending_approval` rows remain; and the anomaly rate meets policy (`<= 5%` green, `5%–15%` yellow, or `> 15%` red with valid `drive/anomaly_waiver_gate4.json`). On pass, it signs `gate_pass_4.json` in-process (anchoring only the `tool_gap` slice of `UNJUDGED.tsv` as `extra.tool_gap_sha256`, not the entire `UNJUDGED.tsv`).
- **Exit Gate**: `montage-forge gates pass --verify 4` returns `rc=0`.

---

## Stage 5C: Compile 7-Column View, One-Way Sync & Audits, Spot-Check & Allowlist Pack

**Goal: Close out the external replica view 100% offline, pass three independent read-only audits, verify clean-environment reproducibility, and sign Gate 5.**

> **Standard 5C Linear Command Sequence**:
> `montage-forge view build` -> (edit ONLY `view/REPLICA_VIEW.candidate.tsv`; for any confirmed demo-absent ID, add `VIEW_DROP` to `drive/UNJUDGED.tsv` and re-run `montage-forge view build`) -> `montage-forge view sync-evidence --approve-reviewed` -> `montage-forge view contract` -> `montage-forge view audit` -> `montage-forge drive spot-check` -> `montage-forge view pack` -> `montage-forge view pack-audit` -> `[HITL STOP #2 (if needed)]` -> `montage-forge gates gate5`

### 5C.1 Compile Candidate View, Polish Descriptions, Apply `VIEW_DROP` & Publish One-Way
- **Inputs**: `drive/{ID_TABLE,ORIG_MAP,LOCKED}.tsv`, `view/inventory_probe.json`, optional `drive/{DEAD_PATHS,UNJUDGED}.tsv`, upstream `tasks/ledger.json` + `oracle_generation/` + `demos/*.mp4`.
- **7-Column Schema for `REPLICA_VIEW.tsv`**:
  `id`, `role`, `visible_name`, `description`, `repeat`, `container_id`, `demo_ref`
- **Description Format & `desc_check` Quote Rule**:
  - Format: `Location: ...; Appearance: ...; Boundary: ...` (with optional `excluding "..."` for nearby labels that are NOT part of this control).
  - Quote rule (`desc_check`): Double-quoted text `"..."` before `excluding` strictly means text rendered by the element itself. Never use `"..."` inside `Location:` or `Appearance:` before `excluding` to quote surrounding titles or labels.
- **Actions**:
  1. Run `montage-forge view build`: Cross-checks the four sources using the exact set formula in [REPLICA_VIEW.md](../../standards/REPLICA_VIEW.md) §1.1 to generate or update `view/REPLICA_VIEW.candidate.tsv` and `view/VIEW_EVIDENCE.json`. Existing `verified` cells are preserved; new or changed cells are marked `candidate`; contradictions are marked `conflict`; missing evidence is marked `unknown`.
  2. **Edit ONLY `view/REPLICA_VIEW.candidate.tsv`** (NEVER edit `taskbook/id_kit/REPLICA_VIEW.tsv` or `view/VIEW_EVIDENCE.json` directly): inspect any `conflict` or `unknown` cells reported in `view/VIEW_EVIDENCE.json` (read-only), fix the corresponding row values in `view/REPLICA_VIEW.candidate.tsv` (providing a non-empty `description` whenever `visible_name` is empty, following the `Location: ...; Appearance: ...; Boundary: ...` format and the `desc_check` quote rule above, and supplying valid `demo_ref` / acyclic `container_id` values), and then promote them via `montage-forge view sync-evidence --approve-reviewed`.
  3. If an ID is confirmed absent after inspecting all delivered demo videos, log a `VIEW_DROP` entry in `drive/UNJUDGED.tsv` using the two branches (`read_only` vs `action_impacted`, filling in `trigger_step` and `trigger_op_seq` from `idloc_trace.jsonl` and cascading downstream assertions). Then re-run `montage-forge view build` to remove the dropped rows and any orphan containers automatically.
  4. Run `montage-forge view sync-evidence --approve-reviewed` (if intentional `VIEW_DROP` removals shrink the published row count by more than 20%, pass `--allow-shrink`): validates every cell, promotes reviewed cells to `verified`, atomically publishes `taskbook/id_kit/REPLICA_VIEW.tsv` with a shrinkage circuit breaker, and refreshes `VIEW_EVIDENCE.json` and `view_sha256`.
- **Outputs**: `taskbook/id_kit/REPLICA_VIEW.tsv`, `view/VIEW_EVIDENCE.json`.

### 5C.2 Two Independent Read-Only View Audits
- **Actions**: Run `montage-forge view contract` (checks view-vs-evidence sync, source SHAs, closed `role` set, acyclic `container_id` chains, canonical multi-ID keys, and zero collisions), then run `montage-forge view audit` (checks anti-spoiler rules, no ordinal indexing, and the `desc_check` quote invariant).
- **Exit Gate**: Both commands return `rc=0`.

### 5C.3 Full Slice-SHA Verification & Clean-Environment Spot-Check
- **Actions**: Run `montage-forge drive spot-check --app .` (Layer-1 offline check by default; add `--live-rerun` to also run Layer-2 live sample reruns):
  - Layer 1 (default): 100% offline verification of all 7 per-task slice SHAs/pins in `LOCKED.tsv` (`script`, `deps`, `idloc_pin`, `orig_map`, `id_table`, `gestures`, `runtime_profile`).
  - Layer 2 (`--live-rerun`): Risk-weighted live re-run of `max(5, ceil(10%))` tasks in a clean container or fresh Replay VM (`--target orig`, **applying `tool_gap` only and ignoring 5C `view_drop`**), verifying `verdict`, normalized `reads.json`, and `orig_path_sig`. On 1 failure, expand to the dependency closure with `--expand-closure`; on `>= 2` failures or a core defect, trip the circuit breaker (see [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md) §6.2).
- **Output & Exit Gate**: `drive/spot_check_report.json` (`all_passed == true`), `rc=0`.

### 5C.4 Minimal-Impact Change & Invalidation Matrix

| Change Type | Minimum Required Re-Check & Re-Sign Chain |
|---|---|
| Public `description` wording or `demo_ref` timestamps only | Edit `candidate.tsv` -> `montage-forge view sync-evidence --approve-reviewed` -> `contract` / `audit` -> `montage-forge view pack` -> `pack-audit` -> `montage-forge gates gate5` (**no re-lock, no Gate 4 re-sign**). |
| 5C `VIEW_DROP` added or revised (`UNJUDGED.tsv` changed) | `montage-forge view build` -> polish `candidate.tsv` -> `sync-evidence --approve-reviewed` -> `contract` / `audit` -> (confirm valid `spot_check_report.json` exists) -> `pack` -> `pack-audit` -> `[HITL STOP #2 (if needed)]` -> `montage-forge gates gate5` (**no re-lock, no Gate 4 re-sign**). |
| New ID unused by locked tasks, or new `ext/<fn>.py` | `montage-forge drive idloc-lint` (if `ext/` changed) -> run `da -> lock -> dead-paths -> strict-rules -> gate4` for the new task/object -> refresh view (`build -> sync-evidence -> contract -> audit`) -> `spot-check` new tasks -> `pack -> pack-audit -> gate5` (**existing task slice SHAs do not change; old tasks need no re-lock**). |
| Locator rule, container, gesture, shared module, or existing `ext/<fn>.py` changed, or same-page IDs merged/split | Migrate all references (if merged/split) -> use the 5A reverse index to re-run affected tasks: `idloc-lint` (if needed) -> `da` -> `lock` -> `dead-paths` -> `strict-rules` -> **re-sign `Gate 4`** -> refresh view (`build -> sync-evidence -> contract -> audit`) -> `spot-check` affected closure -> `pack -> pack-audit -> gate5`. |
| Shared baseline in `runtime_profile.json` changed, or `tools/idloc/` core files upgraded (`CORE.sha256` changed) | **Full invalidation**: re-run everything: `idloc-lint` (verify new `CORE.sha256`) -> `da -> lock -> dead-paths -> strict-rules -> Gate 4` -> refresh view (`build -> sync-evidence -> contract -> audit`) -> fresh `spot-check` -> `pack -> pack-audit -> gate5`. |

### 5C.5 Packaging, Pack Audit, `[HITL STOP #2]` & Signing Gate 5
- **Actions**:
  1. Run `montage-forge view pack`: Generates `taskbook/GIVEN_TASK.md` from template (non-sensitive baseline only), re-checks `STRICT_RULES.tsv`, writes relative-path `taskbook/id_kit/SHA256SUMS`, root-relative `MANIFEST.sha256`, and `FREEZE.md` with both metrics (`pass_rate` + `judged_coverage`) and the anomaly rate band.
  2. Run `montage-forge view pack-audit` (third independent read-only audit): Verifies locked reference closure, zero leftover downstream assertions after action `VIEW_DROP`, two-sided exclusion counterexamples, strict `taskbook/` allowlist, and cross-dictionary anti-leak scanning.
  3. Check the recalculated full `anomaly_rate` (including 5C `view_drop`):
     - `<= 5%` (green): Pass.
     - `5%–15%` (yellow): Explain every item in `FREEZE.md`.
     - `> 15%` (red): If no valid `drive/anomaly_waiver_gate5.json` exists, **pause at `[HITL STOP #2]` for human sign-off**.
  4. Run `montage-forge gates gate5`: Verifies Gate 4 is valid, the `tool_gap` slice of `UNJUDGED.tsv` was not modified after Gate 4, all three audits passed with zero errors, `spot_check_report.json` is fresh with `all_passed == true`, all `taskbook/` allowlist files are intact, and the full anomaly rate meets policy. Signs `gate_pass_5.json`.
- **Exit Gate**: `montage-forge gates pass --verify 5` returns `rc=0`.

---

## Unified CLI Command Table (`must` Required Gate vs `ref` Helper)

| Command | Level | Stage | Purpose |
|---|---|---|---|
| `montage-forge drive doctor` | `ref` | Step 0 | Checks Stage 5 workspace readiness, `idloc` core integrity, `demos/*.mp4`, and optional live CDP/UIA connectivity. |
| `montage-forge gates pass --verify <1\|1b\|2\|3\|4\|5>` | **`must`** | Step 0 / Re-check | Read-only check of a single stage's HMAC gate certificate (takes one value). |
| `montage-forge drive nv-queue` | **`must`** | Step 0 | Builds `drive/nv_review_queue.json` from Stage 4 `_nv` records and `tier_config.json`. |
| `montage-forge drive api-index` | `ref` | Step 0 / 5B | Refreshes `standards/IDLOC_API.md` from `idloc.API_META`. |
| `montage-forge drive idloc-lint [--app .]` | **`must`** (built into `lock` & `gate4`) | 5B | 1-second automated check of 6 mechanical rules on `tools/idloc/ext/*.py` (metadata honesty, 5 controlled entry points, same-path, no value reformatting, `R2-gt` when `--app .` is passed) plus byte-exact `CORE.sha256` verification. |
| `montage-forge drive probe-ids` | **`must`** (when `demo_only`/`tab_stop`/`container`/`DEAD_PATHS(b)` exist) | 5A / 5B | Probes live original-app nodes and idempotently merges facts by ID into `view/inventory_probe.json`. |
| `montage-forge drive da [--task <id> \| --all]` | **`must`** | 5B | Runs driver static audit (`R1`/`R2-gt`/`R3`) plus two-stage `DEPENDENCY_CHECK`. |
| `montage-forge drive run --task <id> --target orig\|replica` | `ref` | 5B / Replay | Runs a driver once (saves under `drive/runs/<run_id>/`; records `gt_diff_errors` in `meta.json` on `orig`; supports `--verify-branch <file:line>` for `DEAD_PATHS(c)`). |
| `montage-forge drive lock --task <id>` | **`must`** | 5B | Runs dual lock (reset + clock offset + non-degenerate `ne` + state evidence capture + preserves both runs and diff on failure) and writes per-task slice SHAs to `LOCKED.tsv`. |
| `montage-forge drive dead-paths` | **`must`** | 5B | Scans and validates uncovered call sites classified as `a`/`b`/`c` into `drive/DEAD_PATHS.tsv`. |
| `montage-forge drive strict-rules` | **`must`** | 5B / 5C | Auto-generates read-only minimal equivalence comparison rules in `drive/STRICT_RULES.tsv`. |
| `montage-forge gates gate4 [--standalone]` | **`must`** | 5B | Validates Gate 4 (including `[HITL STOP #1]`, `nv_review_queue` resolution, and `tool_gap` slice anchoring) and signs `gate_pass_4.json`. Pass `--standalone` if running Stage 5 without upstream `gate_pass_{1,1b,2,3}.json`. |
| `montage-forge view build` | **`must`** | 5C | Cross-checks the 4 sources using the exact set formula and idempotently compiles `view/REPLICA_VIEW.candidate.tsv` and `VIEW_EVIDENCE.json`. |
| `montage-forge view sync-evidence --approve-reviewed` | **`must`** | 5C | Promotes reviewed cells to `verified`, atomically publishes `taskbook/id_kit/REPLICA_VIEW.tsv` with a shrinkage breaker, and refreshes `VIEW_EVIDENCE.json`. |
| `montage-forge view contract` | **`must`** | 5C | Independently checks view-evidence sync, source SHAs, closed `role` values, acyclic `container_id` chains, canonical multi-ID keys, and zero collisions. |
| `montage-forge view audit` | **`must`** | 5C | Independent read-only scan for spoilers, ordinal indexing, and `desc_check` quote invariants. |
| `montage-forge drive spot-check [--live-rerun]` | **`must`** | 5C | Verifies all 7 slice SHAs across `LOCKED.tsv` (Layer 1 offline by default; add `--live-rerun` for Layer-2 clean-environment risk-weighted sample re-runs), writing `drive/spot_check_report.json`. |
| `montage-forge view pack` | **`must`** | 5C | Generates `GIVEN_TASK.md`, `SHA256SUMS`, `FREEZE.md`, and `MANIFEST.sha256`. |
| `montage-forge view pack-audit` | **`must`** | 5C | Independently checks reference closure, action `VIEW_DROP` cascades, two-sided exclusion counterexamples, strict allowlist, and cross-dictionary leak prevention. |
| `montage-forge gates gate5` | **`must`** | 5C | Validates Gate 5 (Gate 4 validity, intact `tool_gap` slice, all 3 audits, fresh `spot_check_report.json`, and `[HITL STOP #2]` on red anomaly rate) and signs `gate_pass_5.json`. |
| `montage-forge drive idcheck --target replica` | `ref` (evaluator pre-replay) | Downstream replay | Evaluator-only read-only ID smoke check (**NEVER share with the replica builder**). |

---

## Replica Replay Readiness Checklist (Evaluator Reference)

Before running a frozen Stage 5 driver suite across external replicas, verify these 5 cross-replica fairness checks (see [DRIVER_PROTOCOL.md](../../standards/DRIVER_PROTOCOL.md) §5.1 & §8):

1. **Full-branch key whitelist (`R1-gesture`)**: Every `press_keys` / `select_by_keys` key chord across all driver branches (including fallback paths) is registered in `drive/GESTURES.tsv` (`scope=both/replica`).
2. **No implicit parent-container contracts (`R3-within`)**: Every `within=PARENT` call on a singleton (`repeat=1`) ID has `PARENT` declared in its `container_id` chain so `REPLICA_VIEW.tsv` explicitly discloses the nesting.
3. **Optional ARIA state safety (`R3-optstate`)**: Drivers do not raise unconditionally when `is_checked` / `is_selected` / `is_expanded` / `read_enum` returns `None`, unless `REPLICA_VIEW.tsv` explicitly mandates that attribute.
4. **Clean cross-task reset & health gate**: Desktop/Electron target configs declare `state_paths` / `own_markers` for between-task cleanup and hand off rendered pages after a bounded startup grace timeout.
5. **Balanced metric reporting**: Report full-task pass rate + `judged_coverage` alongside deduplicated logic feature-point scores (`dedup_mean` / `dedup_strict` / `dedup_cov`).

---

## Downstream Handoff (Replica Builder vs Evaluator)

Stage 5 ends at the **5C frozen release package**, with both sides strictly separated:

| Consumer | Handoff Package | Interface Contract |
|---|---|---|
| **Replica Builder** | `demos/*.mp4` + `GIVEN_TASK.md` + `id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}` (placed under one delivery root when packaged) | Returns an accessible URL or launch command plus a clean initial-state reset hook (for the evaluator's `--target-config`). |
| **Evaluator / Replay Harness** | Upstream frozen GT (`tasks/ledger.json` + `oracle_generation/` + `fields.json` + `tier_config.json`) + Stage 5 frozen `drive/` directory + pinned `tools/idloc/` + `FREEZE.md` + `MANIFEST.sha256` + upstream shared judging core `tools/lib/{comparators,judge,rules,units,present_norm,oracle_contract}.py` | Run `montage-forge drive idcheck --target replica` as a read-only smoke check before replay; then run `montage-forge drive run --target replica --target-config <replica.json>` to replay the frozen driver, verify `path_sig`, and emit both metrics (`pass_rate` + `judged_coverage`). |

---

## Appendix: 5C-Only Fast Path for View Revisions on Locked Drivers

When an app has already passed Gate 4 (no changes to drivers, mappings, or `runtime_profile.json`) and you only need to revise view wording, add `demo_ref` timestamps, or finalize `VIEW_DROP`, start directly at **5C**:
1. Run `montage-forge gates pass --verify 4` to confirm `gate_pass_4.json` and `LOCKED.tsv` are still valid.
2. If adding or editing `VIEW_DROP`, update `drive/UNJUDGED.tsv` and run `montage-forge view build` -> edit ONLY `view/REPLICA_VIEW.candidate.tsv` -> `montage-forge view sync-evidence --approve-reviewed` -> `montage-forge view contract` -> `montage-forge view audit` -> (if no valid `drive/spot_check_report.json` matches the current `LOCKED.tsv`, run `montage-forge drive spot-check` before packing) -> `montage-forge view pack` -> `montage-forge view pack-audit` -> `[HITL STOP #2 (if needed)]` -> `montage-forge gates gate5` (**no re-locking on the original app, no re-signing Gate 4**).
