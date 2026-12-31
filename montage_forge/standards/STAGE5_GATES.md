# Stage 5 Gate Specification (`Gate 4` & `Gate 5`)

Stage 5 extends the Stage 00–40 HMAC-signed gate chain (`Gate A → Gate 1 → Gate 1b → Gate 2 → Gate 3`) with two deterministic hard gates: **Gate 4** (driver freeze) and **Gate 5** (replica view & deliverable package freeze).

All gate receipts use the exact `gate_pass_<stage>.json` HMAC-SHA256 envelope format shared with [tools/gates/gate_pass.py](../tools/gates/gate_pass.py):
- `write_pass()` has **no CLI write entry** and verifies `inspect.stack()[1]` matches the registered gate writer (`stage5_gate4.py` or `stage5_gate5.py`).
- Every receipt binds `writer_sha256`, `gate_pass_sha256`, and the SHA256 of every listed input artifact into `nonce`.
- Verify any stage receipt with `montage-forge gates pass --verify <1|1b|2|3|4|5> --app <app_dir>`.

---

## Gate 4 — Driver & `idloc` Freeze (`gate_pass_4.json`)

- **Command**: `montage-forge gates gate4 --app .`
- **Writer**: [tools/gates/stage5_gate4.py](../tools/gates/stage5_gate4.py)
- **When**: At the end of Stage 5B, after all active tasks are locked in `drive/LOCKED.tsv`.

### Mandatory Checks (All Must Pass)

| # | Check | Source / Rule |
|---|---|---|
| 1 | **`idloc` Core & Extension Integrity** | `montage-forge drive idloc-lint` passes (all 15 `CORE.sha256` files intact + 6 AST rules on every `tools/idloc/ext/*.py`). |
| 2 | **Driver Static Audit & Post-Lock Closure** | `montage-forge drive da --all --post-lock` passes with zero unwaived R1 / R2-gt / R3 / `DEPENDENCY_CHECK` findings. |
| 3 | **Uncovered Callsite Accounting** | `montage-forge drive dead-paths` passes (`drive/DEAD_PATHS.tsv` has zero unclassified callsites). |
| 4 | **`_nv` Review Queue Drained** | `drive/nv_review_queue.json` exists and zero items remain `disposition == "pending"`. |
| 5 | **Task Lock Coverage & 7-Slice SHA Integrity** | Every non-dropped held-out (`src == "heldout"`) task in `tasks/ledger.json` is locked in `drive/LOCKED.tsv`, and all 7 per-task slice SHAs (`script_sha`, `deps_sha`, `idloc_pin`, `orig_map_sha`, `id_table_sha`, `gestures_sha`, `runtime_profile_sha`) match live files. |
| 6 | **State Rules Evidence & Strict Rules** | Every `ORIG_MAP.tsv` row declaring `state_rules` has matching `rule_sha` evidence in `drive/state_rules_evidence.json`; `drive/STRICT_RULES.tsv` exists. |
| 7 | **`[HITL STOP #1]` Clearance** | Zero `pending_approval` rows in `GT_FIX.tsv`, `DROPPED.tsv(A1/POLICY_EXCLUDE)`, or `DA_WAIVERS.tsv`. If `anomaly_rate > 15%`, human-signed `drive/anomaly_waiver_gate4.json` must be present. |

### `tool_gap` Slice Anchor (Anti-Tamper Without Breaking 5C `VIEW_DROP`)

- Gate 4 locks `tasks/ledger.json`, `drive/{ID_TABLE,ORIG_MAP,GESTURES,LOCKED,STRICT_RULES}.tsv`, `drive/runtime_profile.json`, `drive/nv_review_queue.json`, all locked task driver scripts & static dependency closures, plus any present optional 5B tables (and records absent optional 5B tables in `extra.absent_optional_inputs` so they cannot be created post-Gate-4 without re-signing).
- `drive/UNJUDGED.tsv` is **intentionally not** hashed as a raw whole file in Gate 4 `inputs`, because Stage 5C is allowed to append `source_kind="view_drop"` rows without invalidating Gate 4.
- Instead, Gate 4 computes and HMAC-signs `extra.tool_gap_sha256` over the canonical slice of all `source_kind == "tool_gap"` rows. Gate 5 re-checks this exact slice hash so any post-Gate-4 tampering of `tool_gap` rows fails Gate 5 immediately.

---

## Gate 5 — Replica View & Whitelist Package Freeze (`gate_pass_5.json`)

- **Command**: `montage-forge gates gate5 --app .`
- **Writer**: [tools/gates/stage5_gate5.py](../tools/gates/stage5_gate5.py)
- **When**: At the end of Stage 5C, after `taskbook/` is packaged and spot-checked.

### Mandatory Checks (All Must Pass)

| # | Check | Source / Rule |
|---|---|---|
| 1 | **Gate 4 Still Valid** | `stage5_gate_pass.verify("4", app_dir)` passes. |
| 2 | **`tool_gap` Slice Unchanged** | Current `source_kind == "tool_gap"` rows in `drive/UNJUDGED.tsv` match Gate 4's signed `tool_gap_sha256`. |
| 3 | **View Audit #1 (`view-contract`)** | `REPLICA_VIEW.tsv` and `VIEW_EVIDENCE.json` are synced, source SHAs match, roles are within closed `ROLES`, `container_id` graph is acyclic, and `canonical_key` is unique. |
| 4 | **View Audit #2 (`view-audit`)** | Zero task-spoiler wording, zero positional/ordinal indexing, and `desc_check` `"..."` quote invariant passes. |
| 5 | **View Audit #3 (`view-pack-audit`)** | Reference closure complete, `VIEW_DROP` action cascade consistent, `taskbook/` matches the strict delivery whitelist (zero forbidden internal files or cross-dictionary leaks). |
| 6 | **Clean-Environment Spot-Check** | `drive/spot_check_report.json` exists, `all_passed == true`, and its `locked_tsv_sha256` + `runtime_profile_sha256` match the current workspace files. |
| 7 | **`[HITL STOP #2]` Clearance** | If 5C `VIEW_DROP` pushes total `anomaly_rate > 15%`, human-signed `drive/anomaly_waiver_gate5.json` must be present. |

### Signed Inputs of Gate 5

Mandatory inputs: `gate_pass_4.json`, `drive/LOCKED.tsv`, `drive/spot_check_report.json`, `view/VIEW_EVIDENCE.json`, `taskbook/GIVEN_TASK.md`, `taskbook/id_kit/REPLICA_VIEW.tsv`, `taskbook/id_kit/SHA256SUMS`, `FREEZE.md`, `MANIFEST.sha256`, and all deliverable `demos/*.mp4` videos.

Conditional inputs (locked when present, and recorded in `extra.absent_optional_inputs` when absent): `drive/UNJUDGED.tsv` and `drive/anomaly_waiver_gate5.json`.
