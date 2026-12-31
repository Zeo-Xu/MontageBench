# Stage 5 Table Schemas, Driver Contract, and End-to-End Example (`STAGE5_SCHEMAS.md`)

> Single format source of truth for all Stage 5 core tables, conditional tables, JSON sidecars, and driver entrypoints, with a 3-control end-to-end example.
>
> Related standards: [IDLOC_STANDARD.md](IDLOC_STANDARD.md) · [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) · [REPLICA_VIEW.md](REPLICA_VIEW.md)
>
> **Common Format Rules and Shared Types**:
> - Every `.tsv` file must be UTF-8 (no BOM), `\t`-delimited, with `\n` line endings and no unescaped `\t` or `\n` inside cells. Write atomically (temp file + `os.replace`) and read back through the consumer parser to verify column counts. **Do not create a conditional table if it has 0 rows.**
> - **`exact_key`**: `<step_id>:<field_path>`, mapping 1-to-1 to `(step, path)` assertions in `tasks/ledger.json` (e.g., `step_3:tasks/0/title`, `final:urgent`). Use `*` for whole-task policy exclusion.
> - **`demo_ref`**: `<demo_id>@<t>s` or `<demo_id>@<t1>–<t2>s` (`<demo_id>` matches `demos/<demo_id>.mp4` exactly; range separator is en-dash `–`).
> - **`evidence_ref` / `proof_ref`**: unified reference format `runs/<run_id>#op<N>` (driver/verification run evidence), `view/inventory_probe.json#<ID>` (probe observation evidence), or `tasks/ledger.json#<tid>` (task parameter / upstream fact reference). Separate multiple entries with commas `,`.
> - **`role_source`**: closed enum `{"idloc_ax", "visual_fallback"}`.

---

## 1. Three Required Core Tables (Needed Before Starting 5B)

### 1.1 `drive/ID_TABLE.tsv` (Master Logical ID Table, Including System Items)
Header: `id | page | role | repeat | container_id | origin | system_type | semantic_note`

| Field | Constraints & Notes |
|---|---|
| `id` | Regular visible control: `<PREFIX>-<4 digits>` (e.g., `TODO-0001`). System item: `<PREFIX>-S<3 digits>` (e.g., `TODO-S001`). Only `[A-Z0-9_-]`, no whitespace. |
| `page` | Owning page or named section (page-first scoping). |
| `role` | Closed `ROLES` vocabulary in [REPLICA_VIEW.md](REPLICA_VIEW.md) §2.2 (mixed groups allow `role1 / role2`). System items always use `system`. |
| `repeat` | `1` or `[i]` (system items use `1`). |
| `container_id` | Strict node ancestor container ID (may point to a `[i]` group row); leave empty if none. |
| `origin` | Single origin value chosen by strict priority **`system > task > demo_only > tab_stop > container`**: `system` (system item) \| `task` (consumed by held-out driver) \| `demo_only` (demo-only control) \| `tab_stop` (Tab stop visible in delivered demos only) \| `container` (ancestor container only, not directly called by drivers). |
| `system_type` | Required only when `role=system`. Closed enum (`SYSTEM_TYPES`): `{clipboard, address_bar, window, download, app_lifecycle, native_dialog}`. Leave empty for regular controls. |
| `semantic_note` | Internal evaluator identification note (**never delivered to the replica builder**). |

### 1.2 `drive/ORIG_MAP.tsv` (Original-App Locator Map, Used Only by `--target orig`)
Header: `id | locator | state_rules | notes`

- **`locator` DSL quick reference**:
  - CDP: `css=<selector>`, `role=<role>[name="..."]`, `text/=<regex>`
  - UIA: `uia:ControlType=<t>&Name=<n>`, `uia:AutomationId=<aid>`
  - Chaining and piercing: `>>` chains child locators; `>> @text("fixed substring")` matches a text slice inside a non-standalone original-app node; prefix `[transparent=true] <loc>` pierces transparent panels. When a driver passes `within=<parent>`, the row's `locator` resolves relative to the `parent` subtree.
  - Original-app keyboard + echo locator: `kbd_echo(focus=<loc>, step_key=<key>, echo=<loc>)` (keys used must be marked `orig_only` in `GESTURES.tsv`).
- **`state_rules` DSL quick reference** (`;`-separated, single source of truth; positive/negative and enum runtime evidence is auto-written by `montage-forge drive lock` to `drive/state_rules_evidence.json`):
  - Binary states: `::checked=<expr>`, `::selected=<expr>`, `::expanded=<expr>`, `::enabled=<expr>`
  - Enum states: `::enum=<expr1>→<val1> | <expr2>→<val2>` (must obey the blind-test fairness rule in [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) §3)
  - Primitive predicates `<expr>`: `class(.foo)`, `attr(aria-pressed="true")`, `style(display!="none")`, `text(/regex/)`, `uia(ToggleState=On)`, supporting `!` negation and `&` conjunction.

### 1.3 `drive/GESTURES.tsv` (Unified Whitelist for Gestures, Shortcuts, and Relative Canvas Ops)
Header: `gesture_class | key_or_params | scope | demo_ref | notes`

- `gesture_class`: matches the closed `GESTURE_CLASSES` vocabulary in `@idloc_api(gesture_classes=...)` (`click`, `double_click`, `right_click`, `click_at`, `type_text`, `press_keys`, `drag`, `hover`, `wheel`). Canvas apps use **`canvas_op:<op_name>`**.
- `key_or_params`:
  - Shortcuts use capitalized modifier names joined by `+` (e.g., `Ctrl+A`, `Ctrl+V`, `Shift+Tab`, `Escape`, `Enter`, `ArrowDown`).
  - Relative canvas operations declare relative parameter signatures using `[0.0, 1.0]` coordinates only (e.g., `stroke(x0,y0,x1,y1)`, `place(rx,ry)`); absolute pixel coordinates are forbidden.
  - Parameterless gestures (`click`/`hover`) use `-`; `wheel`/`drag` may specify a direction or `-`.
- `scope`: `both` (shared across original and replica) or `orig_only` (used only by original-app `kbd_echo` locators).
- `demo_ref`: follows the top `demo_ref` format; `orig_only` rows use `orig_locator_only`. If an element is visible in demos and the action is a standard platform mouse/keyboard operation listed in `GIVEN_TASK.md` (click, type, Tab, Enter, Escape) that was not directly shown in the video, `standard_platform` is allowed (non-standard shortcuts and `canvas_op:*` still require a real `demo_ref`).

---

## 2. Required Output Tables and Conditional Tables (3 Required + 7 Conditional; Omit If 0 Rows)

### 2.1 Required Stage Output Tables (3)

| File Path | Stage | Frozen Header (`\t`-delimited) | Key Constraints |
|---|---|---|---|
| `drive/LOCKED.tsv` | 5B | `task \| ver \| script_sha \| deps_sha \| idloc_pin \| orig_map_sha \| id_table_sha \| gestures_sha \| runtime_profile_sha \| orig_path_sig \| run_id_1 \| run_id_2 \| locked_at` | **All hashes are per-task dependency slice SHA256s (not full-table hashes)**: `id_table_sha` (sorted rows for IDs statically or trace-consumed by this task plus their `container_id` transitive closure), `orig_map_sha` (sorted mapping rows for this task's consumed IDs), `gestures_sha` (sorted rows for gestures used by this task), `runtime_profile_sha` (shared baseline + this task's `task_overrides`), and `idloc_pin` (`<semver>@<first 12 hex of sha256>`, computed from `CORE.sha256` full core + `ext/` modules called by this task, excluding `DEPRECATED.json`). This ensures incremental locking and unrelated `ext/` additions do not invalidate old tasks. |
| `drive/STRICT_RULES.tsv` | 5B/5C | `rule_id \| scope \| stage4_rule_ref \| notes` | **Auto-generated by `montage-forge drive strict-rules` (never hand-edited by agents)**. `scope` is `global \| task:<tid> \| field:<path>`. Must be a minimal subset of upstream frozen `present_norm`/comparator rules, strict-only (never looser). |
| `taskbook/id_kit/REPLICA_VIEW.tsv` | 5C (public) | `id \| role \| visible_name \| description \| repeat \| container_id \| demo_ref` | Closed 7 columns; never add columns. Published atomically only by `montage-forge view sync-evidence --approve-reviewed`. |

### 2.2 Conditional Tables (Create Only When Non-Empty; 2 Groups, 7 Tables Total)

**Group A: Drop, Unjudged, and Dead-Path Ledgers (3)**

| File Path | Frozen Header (`\t`-delimited) | Field Enums & Constraints |
|---|---|---|
| `drive/DROPPED.tsv` | `task \| exact_key \| drop_class \| drop_subclass \| status \| evidence_ref \| approved_by \| notes` | `drop_class ∈ {A1, A2, B, POLICY_EXCLUDE}` (whole-task policy exclusion uses `POLICY_EXCLUDE` + `exact_key=*`); `drop_subclass ∈ {B_no_proj, B_no_remap, B_never_visible, -}`; `status ∈ {active, fixed_by_gt_fix, revoked}`; `POLICY_EXCLUDE` and `A1` require human sign-off in `approved_by` (all others use `-`). |
| `drive/UNJUDGED.tsv` | `task \| exact_key \| source_kind \| impact_kind \| dropped_ids \| trigger_step \| trigger_op_seq \| page \| current_verdict \| disposition \| evidence_ref` | `source_kind ∈ {tool_gap, view_drop}`. For `view_drop`, `impact_kind ∈ {read_only, action_impacted}`: `action_impacted` requires `trigger_step` and `trigger_op_seq` (first `op_seq` in `drive/runs/<run_id_1>/idloc_trace.jsonl` where `id ∈ dropped_ids`; if a task matches multiple rows, runtime triggers `ViewDropStop` at the minimum `trigger_op_seq`); `read_only` uses `trigger_step=-` and `trigger_op_seq=-`. For `tool_gap`, set `impact_kind=-`, `dropped_ids=-`, `trigger_step=-`, `trigger_op_seq=-`. `current_verdict ∈ {orig_pass, orig_fail, orig_error}` (`view_drop` must be `orig_pass`; `tool_gap` is `orig_fail`/`orig_error`). Separate multiple `dropped_ids` with commas `,`. `disposition ∈ {unjudged, excluded_task}` (use `excluded_task` whenever 0 gradable assertions remain for the task for any reason). |
| `drive/DEAD_PATHS.tsv` | `file \| line \| id \| api \| category \| proof_ref \| notes` | `category ∈ {a, b, c}`; `a` is excluded from the view, while `b` and `c` are kept in the view. |

**Group B: Grading Patches and Gate Waivers (4; first 3 are consumed by the grader, not executed by drivers)**

| File Path | Frozen Header (`\t`-delimited) | Field Constraints |
|---|---|---|
| `drive/GT_FIX.tsv` | `task \| exact_key \| old_gt_sha \| new_gt_json \| orig_run_ids \| root_cause_ref \| approved_by` | A1 only. `orig_run_ids` lists both verification run IDs separated by a comma `,`. `approved_by` may hold `pending_approval` during development, which **`Gate 4` hard-blocks**. |
| `drive/PROJECTION_RULES.tsv` | `task \| exact_key \| raw_visible_expr \| enum_map_json \| notes` | Consumed by the grader. `raw_visible_expr` syntax: `field_path` or `field_path.attr` (e.g., `priority_badge` or `tasks/0/badge.icon_class`), mapped to a discrete enum in `enum_map_json`. Exact RGB values and pixel widths are forbidden. |
| `drive/READ_REMAP.tsv` | `task \| exact_key \| orig_step \| visible_step \| no_cross_guard \| evidence_ref` | Consumed by the grader. Driver records an extra read at `visible_step` into `reads.json`. `no_cross_guard=verified` proves no cross-page, save, or restart boundary sits between the two steps. |
| `drive/DA_WAIVERS.tsv` | `file \| line \| rule_id \| code_sha \| reason \| approved_by` | Line-level waiver bound to `code_sha`. Wildcard waivers are forbidden. `Gate 4` hard-blocks `pending_approval`. |

---

## 3. Core JSON Sidecar Formats

### 3.1 `drive/runtime_profile.json` (Shared Runtime Baseline, Target Launch/Reset, and Per-Task Overrides)
```json
{
  "schema_version": "stage5.runtime_profile.v1",
  "app_id": "demo_todo",
  "platform": "web",
  "backend": "cdp",
  "display": {"width": 1280, "height": 800, "device_scale_factor": 1.0},
  "locale": "en-US",
  "timezone": "UTC",
  "runtime_baseline": {"engine": "chromium", "version": "131.0"},
  "gesture_settle_ms": 120,
  "dialog_policy": "auto_accept",
  "target_entry": {"orig": {"url": "http://127.0.0.1:3000", "cdp_port": 9222, "reset_hook": "scripts/reset_orig.sh"}},
  "task_overrides": {}
}
```
> - Desktop apps (`platform: "desktop"`, `backend: "uia"`): `display` records client window width/height and OS DPI scale, `runtime_baseline` records OS and app version, and `target_entry.orig` uses `{"cmd": ["<exe>", ...], "processes": ["<exe_name>"], "reset_hook": "..."}`.
> - Replica replay injects the replica URL or launch command and clean reset hook via `--target-config <replica_entry.json>`. For desktop/Electron/WebView2 replicas, declare app-owned persistence directories (`state_paths`, e.g., OS user-profile app-data folders) and process ownership markers (`own_markers`) in `<replica_entry.json>` so `reset_hook` wipes leftover state cleanly between independent tasks; always parse `package.json` manifests with `utf-8-sig` to tolerate Windows UTF-8 BOMs.
> - `task_overrides` (optional): per-task overrides such as `{"<task_id>": {"dialog_policy": "auto_dismiss"}}`.

### 3.2 `view/inventory_probe.json` (5A/5B Probe Snapshot, Merged Idempotently by ID)
Generated and merged per ID by `montage-forge drive probe-ids` (supports `--ids <id1,id2>`, `--cdp-port <port>`, `--page-url <substr>`, and `--from-json <path>` to merge pre-collected probe facts; for controls inside modals or error banners, open that UI state in the attached app first or pass `--from-json`). Covers `origin=demo_only`, `origin=tab_stop`, `origin=container` ancestors not directly called by drivers, and `DEAD_PATHS(b)` positive reads added in 5B:
```json
{
  "schema_version": "stage5.inventory_probe.v1",
  "probed_at": "2025-01-01T10:00:00Z",
  "entries": {
    "TODO-0005": {
      "origin": "demo_only",
      "page": "settings",
      "role": "button",
      "role_source": "idloc_ax",
      "visible_text": "Export JSON",
      "node_sig": "button.export-btn",
      "positive_read": true,
      "pre_state_note": "opened settings modal"
    }
  }
}
```

### 3.3 `drive/state_rules_evidence.json` (Auto-Collected Evidence for Declarative States and `::enum`)
Automatically collected and updated by `montage-forge drive lock` from `ORIG_MAP.tsv`, and strictly verified by `Gate 4` (binary states need ≥1 `true` and ≥1 `false` observation; `::enum` needs ≥1 observation for every used value). `entries` is keyed by **`"<ID>::<state_kind>"`** (allowing one ID to declare multiple `;`-separated state rules). `rule_sha` hashes only that single row (`id + locator + state_rules`), so adding unrelated rows never invalidates it:
```json
{
  "schema_version": "stage5.state_rules_evidence.v1",
  "entries": {
    "TODO-0004::checked": {
      "state_kind": "checked",
      "rule_sha": "<sha256 of single ORIG_MAP row>",
      "observed": {"true": ["run_orig_01#op4"], "false": ["run_orig_01#op1"]}
    }
  }
}
```

### 3.4 `view/VIEW_EVIDENCE.json` (5C Four-Source Internal Evidence Sidecar — Never Delivered)
```json
{
  "schema_version": "stage5.view_evidence.v1",
  "view_sha256": "<sha256 of taskbook/id_kit/REPLICA_VIEW.tsv>",
  "sources_sha256": {
    "id_table": "<sha256>",
    "orig_map": "<sha256>",
    "locked": "<sha256>",
    "ledger": "<sha256>",
    "inventory_probe": "<sha256 or null>",
    "dead_paths": "<sha256 or null>",
    "unjudged": "<sha256 or null>",
    "demo_manifest": "<sha256 or null>"
  },
  "rows": {
    "TODO-0001": {
      "status": "verified",
      "canonical_key": {"kind": "single", "page": "main", "node_sig": "button#submit-btn"},
      "cells": {
        "role": {"status": "verified", "role_source": "idloc_ax", "value": "button", "members": []},
        "visible_name": {"status": "verified", "value": "Add Task"},
        "description": {"status": "verified", "value": ""},
        "repeat": {"status": "verified", "value": "1"},
        "container_id": {"status": "verified", "value": ""},
        "demo_ref": {
          "status": "verified",
          "value": "demo_01@12s",
          "object_chain": {"demo_op": "add_task", "params": {"title": "Buy milk"}, "field_path": "tasks/0/title"},
          "time_chain": {
            "video_file": "demos/demo_01.mp4",
            "video_sha256": "<computed_sha256>",
            "oracle_sha256": "<sha256 of oracle_generation/<tid>.json>",
            "state_index_base": 0,
            "step_idx": 3,
            "pre_state": 2,
            "post_state": 3,
            "t0": 1734688000.0,
            "t_sec": 12,
            "duration_s": 48
          }
        }
      }
    }
  }
}
```
> Mixed-group roles (e.g., `group / listitem`) record each member in `cells.role.members` as `{"node_sig", "role", "role_source"}`. For a legal dual-ID on one element, the group row sets `canonical_key.kind = "group"` and the dedicated single row sets `canonical_key.kind = "single"`.

### 3.5 `gate_pass_4.json` and `gate_pass_5.json` (Compatible with Upstream Stage 1–4 `gate_pass.py` HMAC Envelope)
Written in-process by `montage-forge gates gate4` / `montage-forge gates gate5` via `stage5_gate_pass.write_pass()`, using the exact Stage 1–4 top-level envelope with Stage 5 metrics inside `extra`:
- **Split input anchoring (prevents 5C `VIEW_DROP` additions from breaking Gate 4)**: `gate_pass_4.json` locks `tasks/ledger.json`, `LOCKED.tsv`, `STRICT_RULES.tsv`, `runtime_profile.json`, `nv_review_queue.json`, 5B anomaly tables, and optional `anomaly_waiver_gate4.json`, and requires `idloc_lint: 0` in `extra.checks_rc` (including `CORE.sha256` verification). It **does not lock the full `UNJUDGED.tsv`**; instead, it stores the normalized hash of `source_kind=tool_gap` rows in `extra.tool_gap_sha256`. `gate_pass_5.json` locks the full `UNJUDGED.tsv`, `spot_check_report.json`, `VIEW_EVIDENCE.json`, `taskbook/`, `demos/*.mp4`, and optional `anomaly_waiver_gate5.json`, and re-verifies that the `tool_gap` slice did not change after Gate 4.
```json
{
  "stage": "5",
  "result": "PASS",
  "ts": 1766227200,
  "writer": "tools/gates/stage5_gate5.py",
  "writer_sha256": "<sha256>",
  "gate_pass_sha256": "<sha256>",
  "inputs": {
    "drive/LOCKED.tsv": {"sha256": "<sha256>", "mtime": 1766227100},
    "drive/spot_check_report.json": {"sha256": "<sha256>", "mtime": 1766227150}
  },
  "extra": {
    "locked_tasks": 30,
    "tool_gap_sha256": "<sha256>",
    "anomaly_rate": 0.032,
    "judged_coverage": 0.968,
    "anomaly_band": "green",
    "spot_check_passed": true,
    "checks_rc": {"contract": 0, "audit": 0, "pack_audit": 0, "spot_check": 0}
  },
  "nonce": "<hmac>"
}
```

### 3.6 Three Lightweight Workflow Sidecars (`nv_review_queue`, `spot_check_report`, Optional `anomaly_waiver_gate{4,5}`)
- **`drive/nv_review_queue.json`** (generated in Step 0 by `montage-forge drive nv-queue`; `Gate 4` verifies 100% of items have `disposition != "pending"`):
  `{"schema_version":"stage5.nv_review_queue.v1","items":[{"task":"H01","exact_key":"final:internal_id","source":"oracle_nv|tier_config","disposition":"pending|restored|dropped|unjudged_tool_gap"}]}`
- **`drive/spot_check_report.json`** (written in 5C by `montage-forge drive spot-check`; `Gate 5` verifies freshness of `locked_tsv_sha256` and `runtime_profile_sha256`, plus `all_passed == true`):
  `{"schema_version":"stage5.spot_check.v1","checked_at":"2025-01-01T12:00:00Z","locked_tsv_sha256":"<sha>","runtime_profile_sha256":"<sha>","env_fingerprint":"clean-container:chromium-131","sampled_tasks":["H01"],"expanded_tasks":[],"all_passed":true}`
- **`drive/anomaly_waiver_gate4.json` / `drive/anomaly_waiver_gate5.json`** (optional; written with human sign-off only when `anomaly_rate > 15%` triggers a red flag in that stage; two separate files prevent 5C from overwriting Gate 4's waiver; both hard-block `pending_approval`):
  `{"schema_version":"stage5.anomaly_waiver.v1","stage":"4|5","excluded_unique_sha256":"<sha>","anomaly_rate":0.168,"reason":"<itemized rationale>","approved_by":"<human_reviewer>"}`

---

## 4. Driver Entrypoint, `ctx` Interface, and `reads.json` Contract

- **Unified invocation**: `montage-forge drive run --task <task_id> --target orig|replica [--target-config <cfg.json>] [--out <run_dir>] [--verify-branch <file:line>]` (omitting `--out` writes to `drive/runs/<run_id>/`; `--target orig` runs smoke execution and records `gt_diff_errors` in `meta.json` — authoritative dual-run GT locking is performed by `montage-forge drive lock`).
- **Required task entrypoint and import rules**:
  - Every task script `drive/drivers/tasks/<task_id>.py` must expose one entrypoint: **`def run(ctx) -> None:`**.
  - `drive/drivers/` is a Python package (containing an empty `__init__.py`). The runner automatically adds `<app_workspace>` and `tools/` to `sys.path`. Task scripts import helpers via `from drive.drivers import ops, fields` (or `local_*`) and catch locator errors via `from idloc import IdlocError`.
- **Public `ctx` interface** (the only interaction context available to drivers):
  - `ctx.idloc`: public locator library instance already bound to the current `--target` (scripts must never bypass injection with `import tools.idloc`).
  - `ctx.args`: read-only parameter dictionary extracted by the runner from `tasks/ledger.json` for this task (preserves original parameter nesting; when multiple steps share parameter names, read per-step args via `ctx.steps[i]["args"]`).
  - `ctx.record_snapshot(step_id: str, data: dict)`: incrementally writes that step's snapshot into `<run_dir>/reads.json` at each checkpoint (so earlier snapshots survive if an action `VIEW_DROP` raises `ViewDropStop`).
- **Fixed 4 artifacts in `<run_dir>/`**: `reads.json`, `idloc_trace.jsonl`, `path_sig.txt`, `meta.json`.
- **`reads.json` structure and `exact_key` mapping**:
```json
{
  "task": "H01",
  "snapshots": {
    "step_1": {"urgent": true, "_readErrors": {}},
    "final": {"items": ["Welcome", "Buy milk"], "urgent": true, "_readErrors": {}}
  },
  "stopped_by_view_drop": null
}
```
> When the grader looks up `exact_key = "<step_id>:<field_path>"`, it reads `field_path` directly from `reads["snapshots"][step_id]` (matching `tasks/ledger.json` assertions 1-to-1).

---

## 5. End-to-End 3-Control Example (Standard Button + `[i]` List Dual-ID + Non-ARIA Switch)

Todo app (prefix `TODO`): `TODO-0001` standard button "Add Task"; `TODO-0002` list-item group `[i]`; `TODO-0003` pinned welcome item single ID `1` (same element as its entry in `TODO-0002`); `TODO-0004` custom non-ARIA switch "Urgent".

**1. `drive/ID_TABLE.tsv`**
```tsv
id	page	role	repeat	container_id	origin	system_type	semantic_note
TODO-0001	main	button	1		task		Submit button to add a task
TODO-0002	main	listitem	[i]		task		Main task list item group
TODO-0003	main	listitem	1		task		Default pinned welcome item (same element as matching group item)
TODO-0004	main	switch	1		task		Urgent toggle switch (no native ARIA on orig)
```

**2. `drive/ORIG_MAP.tsv` & `drive/GESTURES.tsv`**
```tsv
id	locator	state_rules	notes
TODO-0001	role=button[name="Add Task"]		Standard button
TODO-0002	css=ul.task-list > li.task-item		Full list group
TODO-0003	css=ul.task-list > li.task-item[data-pinned="1"]		Dedicated pinned item
TODO-0004	css=div.urgent-toggle	::checked=class(.is-on)	Custom div toggle on orig
```
```tsv
gesture_class	key_or_params	scope	demo_ref	notes
click	-	both	demo_01@12s	Button and switch click
```

**3. Shared Driver Helpers and Thin Task Script (follows `ctx.idloc`, `_readErrors` -> `None`, and `record_snapshot`)**
```python
# drive/drivers/ops.py
def click_add(ctx):
    ctx.idloc.op_begin("click_add")
    ctx.idloc.click("TODO-0001")

def set_urgent(ctx, enabled: bool):
    ctx.idloc.op_begin("set_urgent")
    el = ctx.idloc.find("TODO-0004")
    if ctx.idloc.is_checked(el) != enabled:   # Controlled dynamic pattern #4: set to target state
        ctx.idloc.click(el)

# drive/drivers/fields.py
from idloc import IdlocError

def snapshot_main(ctx, step_id: str = "final") -> dict:
    ctx.idloc.op_begin(f"snapshot:{step_id}")
    reads, errs = {}, {}
    try:
        reads["items"] = [ctx.idloc.read_text(x) for x in ctx.idloc.find_all("TODO-0002")]
    except IdlocError as e:                   # Controlled dynamic pattern #2: isolate read error and set None
        reads["items"] = None
        errs["items"] = e.code
    try:
        reads["urgent"] = ctx.idloc.is_checked("TODO-0004")
    except IdlocError as e:
        reads["urgent"] = None
        errs["urgent"] = e.code
    reads["_readErrors"] = errs
    return reads

# drive/drivers/tasks/H01.py
from drive.drivers import ops, fields

def run(ctx) -> None:
    ops.set_urgent(ctx, enabled=ctx.args["urgent"])
    ops.click_add(ctx)
    ctx.record_snapshot("final", fields.snapshot_main(ctx))
```

**4. Public Deliverable `taskbook/id_kit/REPLICA_VIEW.tsv` (Closed 7 Columns, Following the `desc_check` Quote Rule)**
```tsv
id	role	visible_name	description	repeat	container_id	demo_ref
TODO-0001	button	Add Task		1		demo_01@12s
TODO-0002	listitem		Location: task list area on the main page; Appearance: single-row list item for each task; Boundary: single task row container	[i]		demo_01@12–18s
TODO-0003	listitem		Location: top of the task list on the main page; Appearance: welcome task row with a pin icon; Boundary: same element as the matching item in TODO-0002	1		demo_01@05s
TODO-0004	switch		Location: right side of the top new-task form; Appearance: rounded slider switch; Boundary: switch control itself, excluding "Urgent" label on the left	1		demo_01@10s
```
> The replica builder tags the welcome item with `data-testid="TODO-0002 TODO-0003"` and exposes `role="switch"` + `aria-checked` on the toggle, enabling 100% identical replay with the frozen original-app driver.
