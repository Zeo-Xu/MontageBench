# SCHEMAS: File & Artifact Formats

> **Status tags**: **[Implemented]** verified against `tools/` code and active app workspaces; **[Planned]** finalized specification not yet wired into code; **[Spec]** normative contract.
> All CLI invocations below use the unified dispatcher `tools/bin/montage-forge`. Run `montage-forge help` for the full command table.

## 1. `fields.json` (Field Registry)

One file per app workspace, initialized in Stage 0 (`montage-forge env init`) and refined during Stage 1 by `montage-forge explore cells` and agent review.

### 1.1 Control Mapping (`op_controls`) [Implemented]

Written by `tools/explore/derive_cells.py` (`montage-forge explore cells`). When updating an existing file, only the three keys below plus `_op_controls_meta` are refreshed; all other keys are preserved untouched.

```jsonc
{
  "op_controls": {                       // Driver op <-> derived feature cell mapping
    "<op>": {
      "status": "auto|todo|noncontrol|confirmed|agent|no_control",
      "cells": [["<page|*>", "<type>|<normalized_label>", "<value_class>"]], // e.g. ["*", "mech|copy", "-"]
      "rule": null | "cls=input" | "cls=select",                             // Generic rule: drives all controls of this class on the page
      "how": "drv_mech|generic_rule|noncontrol_re|...",
      "note": ""                                                             // Required when status == "no_control"
    }
  },
  "derived_pages": {"*": 17, "main": 301, "main@selected": 29, "main@view": 70, "main@opened": 52},
  "page_alias": {"<task-step / catalog page name>": "<derived page name (optional @state)>"},
  "_op_controls_meta": {
    "generated_by": "derive_cells.py ...",
    "ts": "...",
    "app": "...",
    "n_ops": 138,
    "status": {"noncontrol": 9, "auto": 96, "todo": 33}
  }
}
```

- **Feature-cell tuple**: `(page, "<type>|<normalized_label>", value_class)`, where `<type>` is one of `input`, `select`, `option`, `radio`, `checkbox`, `button`, `menu`, `data`, or `mech`; `*` denotes a cross-page shared cell; stateful apps append state suffixes such as `@selected`, `@view`, or `@opened` to page names.
- **Desktop and stateful apps must populate `page_alias`**: if task-step or catalog page names do not match crawled derived page names, coverage accounting and shown-page mapping become distorted.
- **Acceptance**: `todo` must reach zero; `auto` entries should be reviewed and promoted to `confirmed`; `confirmed`, `agent`, and `no_control` entries are preserved verbatim across regeneration.

### 1.1b Presentation Normalization Tiers (`present_norm`) [Implemented]

Authoritative source on the task-construction side (`montage-forge env init` creates an empty object; populated field-by-field during workspace configuration). Keys are **root snapshot field names** (`path.split("/")[0]`, matching `path_root` on the judging side — e.g., `history/cards/0` maps to key `history`).

```jsonc
{
  "present_norm": {
    "history": {
      "tier": "separator_ws_insensitive",
      "separators": ["·"],
      "why": "Whitespace around the middle dot in monthly summary cards is visually indistinguishable and carries no semantic meaning"
    },
    "vehicle": "none",                                  // Explicit opt-out of relaxation (default is also "none")
    "exportCode": {
      "tier": "ws_insensitive",
      "why": "...",
      "attest": "Whitespace appears only between delimiters and numeric units"
    }
  }
}
```

- See [TIER_CONFIG.md](TIER_CONFIG.md) (`present_norm`) for the four tiers (`none`, `separator_ws_insensitive`, `ws_insensitive`, `casefold`) and per-tier required fields. The same object may be mirrored in `tier_config.json` (which downstream judging reads directly); **both copies must match verbatim**.
- Pre-freeze preflight check **#15** (`montage-forge heldout preflight`) warns (non-blocking) on three conditions: invalid schema declaration, composite expected values containing `·` / `|` / `–` with no explicit declaration, and `ws_insensitive` declared on a field whose samples contain inter-word spaces (which would equate `New York` with `NewYork` and erase semantic differences).
- Reference implementation: `tools/lib/present_norm.py` (`norm_value` / `equal`).

### 1.2 Reader Registry, Versioning, and Unified Unit Keys [Planned / Implemented]

**Reader registry [Planned]**: Planned top-level key `fields`, one entry per field, supporting multiple coexisting versions:

```jsonc
"fields": {
  "<field_id>": {
    "versions": [
      {
        "v": 1,
        "reader": "<reader method name, e.g. read_result_v1>",
        "src_sha": "<source hash of the reader method + called shared helpers>",
        "container": "<semantic container>",
        "cmp": "<comparator / tolerance range>",
        "class": "logic|aux|shell|setting|random",
        "attrs": {"ordered": true, "unit": "...", "indent_tab_width": 4},
        "known_issue": null,
        "retired": false
      }
    ]
  }
}
```

- **Append-only readers**: fixing a reader means adding a new version; prior versions remain intact and are marked `retired: true` rather than deleted so frozen bundles remain reproducible.
- Each task pins `(field, version)` at signing time, and the full table is frozen into the Stage-4 bundle.
- Field registrations currently split across `tier_config.json` (`field_cmp`, `nonvisible_fields`, `field_class`, etc.) and `FIELD_LABELS.md` converge into this table.
- Preflight rejects in-place edits where a registered version's source hash diverges from its recorded `src_sha` (including `.js` snapshot readers).

**Unified Unit Keys [Implemented, `tools/lib/units.py`]**: Feature-cell keys, gate keys, task-generation keys, and crawled cells all share one canonical generator:
- Key format: `page::op[:identity][=value_class]`.
- Identity is selected as the first non-empty scalar in priority order: `id > field > label > mode > item > cmd > col > type`.
- Boolean / toggle values (`true`, `false`, `on`, `off`, `toggle`) are omitted from the key.
- At the `used` layer, only dropdowns (`select`) carry a `value_class`; at the `measured` layer, all `kind=enum` non-identity parameters are included (joined as `k=v,...` when multiple). Only `=` in identity and `=` / `,` in multi-parameter value classes are escaped.
- Crawled cells map to the same canonical key via `op_controls[op].idents` (`{identity: [[page, ctrl_key, value_class], ...]}`) or identity-free `cells`, combined with `page_alias`.
- User-data ops record identity `<data>` (configured via `data_args: {op: [arg_name, ...]}`). Homogeneous values are merged via `value_classes: {"<page|*>::<op>:<identity>": {"map": {value: class}}}`.
- **Identity-free cell coverage rule**: when a seed feature cell has neither identity nor value class (`op_controls[op].cells` marks it identity-agnostic, e.g. `builder::add_question`), any step with the same page and op regardless of identity (e.g. `builder::add_question:email`) counts as using/covering that cell. Cells with an explicit identity require an exact identity match; wildcard `*` page mechanism cells match any page on op (+ identity). Implemented in `tools/showcase/sc_common.py` (`unit_hit`).
- Recommended generator: `tools/lib/fields_map.py` (`status=auto`), then promoted to `confirmed` by agent review.

### 1.3 Non-Visible Marker (`_nv`) and Geometry Metadata [Implemented]

- **Per-step `_nv`**: The mechanic writes `snap["_nv"] = [<field names not visible on screen at this step>]` into every snapshot without altering the underlying field values. Downstream consumers (`gen_heldout`, `rules`, preflight check #9) skip these fields. Visibility comes from declarative `vis_map` (e.g. `{"history*": {"page": "history"}}`, `{"zoom": {"field": "statusBar", "eq": true}}`) combined with runtime visibility measurements (`RK.vis(e).inView` on web; `uia_visible` on desktop). Fields exposed only in `aria-label`, `title`, or hover tooltips must read as `null` and be registered in `nonvisible_fields`.
- **Mandatory `_nv` (`tools/lib/mech_base.py` + Gate A `montage-forge gates driver-lint`)**: Every new app driver must emit `_nv` on every step (empty list `[]` when all fields are visible). Preflight blocks bundles whose snapshots lack the `_nv` key entirely — otherwise `nv_step == 0` means "unverifiable", not "clean".
- **Geometry metadata** (recorded for diagnostics/reveal only; ignored by judging and `readkit`):
  - `_geom`: `{path: [left, top, right, bottom]}` in viewport coordinates (or UIA `BoundingRectangle` screen coordinates; capped at 200 entries per step).
  - `_vp`: `[innerWidth, innerHeight, scrollX, scrollY]` (or UIA window client rect).
  - `_offview`: `[path, ...]` — rendered elements with zero intersection against the viewport or clipping ancestors (visible only after scrolling; on UIA, `IsOffscreen` or disjoint from the window). Drivers supply `geom` / `vp` / `offview` via `read_raw` `extras` (`RKG.meta({path: el})` from `readkit_js.RKG_JS` on web; `UIAMechanic.uia_geom` on UIA), and `mech_base.py` writes them verbatim.
  - `_revealed`: `[{path, ok, scrolled, dt, dwell_s, ratio, occluded, why, seen?, ...}]` — per-step reveal outcomes (`tools/lib/reveal_hook.py`; `ok=true` means in-viewport and unoccluded at snapshot time; `ok=null` means the driver provided no locator; `seen=true` means individually scrolled into view when a group could not fit simultaneously).
  - Top-level `oracle_generation` `reveal` summary: `{version, on, why, runs: [{applied, planned_paths, called, scrolled, failed, seen_only, unsupported}]}` (matching `og.runs` order).

---

## 2. `gaps.json` (Gap Ledger)

Held-out uses `logs/heldout/gaps.json` [Implemented]; the showcase layer (`F` / `D`) uses the same structure at `logs/showcase/gaps.json` [Implemented].

### 2.1 Top-Level Schema [Implemented]

```jsonc
{
  "version": 1,
  "app": "<absolute path to app workspace>",
  "created": "...",
  "updated": "...",
  "max_attempts": 2,
  "dispatch_seq": 6527,
  "gaps": {"<gid>": { ... }},
  "history": [
    {
      "ts": "...",
      "label": "init(pipe)|refresh...",
      "open": 409,
      "in_flight": 0,
      "closed": 0,
      "waiver_proposed": 0,
      "waived": 0,
      "driver_issue": 0,
      "total": 409,
      "closed_now": 0,
      "opened_now": 409
    }
  ]
}
```

### 2.2 Gap Entry Schema [Implemented]

```jsonc
{
  "id": "used_cell:<page>/<cell>",
  "type": "used_cell",
  "target": {"page": "...", "cell": "..."},
  "why": "...",
  "source": "gate|review|gaps|init:<...>",
  "status": "open",
  "n_attempts": 0,
  "attempts": [
    {
      "dispatch": "D0001",
      "ts": "...",
      "tasks": ["H001"],
      "stage": "sign|gate|offline|...",
      "reason": "...",
      "evidence": "<path>",
      "counted": true
    }
  ],
  "tasks": ["..."],
  "last_fail": "<stage>:<reason>",
  "priority": 0,
  "opened": "...",
  "closed": "...|null",
  "dispatch": null,
  "cooldown": false,
  "design_route": "mech|agent",
  "design_note": "...",
  "redesigns": 0,
  "waiver_evidence": [ ... ],
  "log": [["<ts>", "<status>", "<note>"]]
}
```

- **Held-out gap types** (`gid` prefix == `type`): `used_page`, `used_cell`, `used_merged`, `used_life`, `tested`, `page_tested`, `dep`, `itype`, `h1`, `stub`, `review`.
- **Showcase gap types**: `cell` (`F`), `dep` (`D`, by equivalence class), `dep_cat`, `dep_dim` (see §2.4).

### 2.3 State Machine [Implemented]

```text
open ──claim(dispatch)──► in_flight ──gate confirms coverage──► closed
  ▲                          │
  │   fail (counted < max)   │ fail (counted == max_attempts, default 2)
  └──────────────────────────┼──────────────► waiver_proposed ──reviewer waive──► waived
                             │
                             └─ driver issue (uncounted)──► driver_issue ──reopen-driver──► open
```

- A gap can only be dispatched to one task at a time (`in_flight` lock); consecutive dispatches of the same gap require at least one gate recomputation in between (`cooldown`).
- Empty outputs from the mechanical designer, infrastructure failures, unit-key renames, and design-side failures (rejected inputs, offline gate blocks) are not counted and are reverted on refresh.
- Closure is determined exclusively by the gate's evaluation of merged tasks; on refresh, covered gaps close, newly detected gaps open, and `history` appends the updated counts.

### 2.4 Showcase Seed Ledgers `F` and `D` [Implemented]

Gate 1 (`montage-forge gates gate1`, `tools/gates/explore_gate1.py`) writes `exploration/gaps_F.json`; Gate 1b (`montage-forge gates gate1b`, `tools/gates/deps_gate1b.py`) writes `deps/gaps_D.json`. Both files are **immutable seeds** frozen into their respective `gate_pass` `inputs`. The showcase pipeline merges them into its mutable ledger (`logs/showcase/gaps.json`, same schema and state machine as §2.1–2.3) with `source = "gate1:F"` or `"gate1b:D"`.

Seed file top-level schema:

```jsonc
{
  "version": 1,
  "kind": "F" | "D",
  "app": "<absolute path to app workspace>",
  "created": "YYYY-MM-DD HH:MM:SS",
  "writer": "explore_gate1.py | deps_gate1b.py",
  "units_version": "units/1.0",
  "skill_commit": "<git HEAD>",
  "tier3_na": false,                       // D only: true when no cross-feature dependencies exist (gaps is {})
  "stats": {"n": 412, "by_type": {"cell": 412}, ...},
  "gaps": {"<gid>": { /* §2.2 entry with status="open", n_attempts=0, and target below */ }}
}
```

**Seed `F`: `cell` (one entry per feature cell)**

```jsonc
"cell:<page>::<cell>": {
  "id": "cell:<page>::<cell>",
  "type": "cell",
  "status": "open",
  "source": "gate1:F",
  "target": {
    "unit": "<page>::<cell>",              // units.key(page, cell); cell = units.cell_str(op, identity, value_class)
    "page": "<step page name>",
    "cell": "<cell>",
    "crawl_cells": [["<derived_page>", "<type>|<normalized_label>", "<value_class>"]], // Merged crawl entry points
    "conclusion": "effect | no_effect | untestable | exhausted",                       // Control probe verdict (§7.3)
    "effect_fields": ["<field>", ...],     // Fields observed changing when conclusion == "effect"
    "receipt": "exploration/probe_log/<ctrl_id>.json",                                 // Signed receipt (receipts.verify)
    "scope": "in | sampled_out",           // sampled_out pages generate no gaps (counted in stats only)
    "page_type": "<template_id>"
  },
  "why": "Feature cell must be exercised in a showcase task",
  "priority": 0
}
```

- **Close condition**: A merged showcase task hits `target.unit` via `units.used_cells`; if `conclusion == "effect"`, the task must also include a substantive assertion on at least one field in `effect_fields` (or a derived field thereof).
- `no_effect` cells still require usage (closed once exercised). `untestable` and `exhausted` cells **do not generate gaps**; they are recorded in `stats.excluded` (`{unit: conclusion}`), excluded from the Gate 2 denominator, and listed separately in the coverage report.
- `tools/lib/scope_filter.py` also records three exclusion reasons in `stats.excluded`: `out_of_scope_template` (`*` cell seen only on out-of-scope pages), `out_of_scope` (cell's page is out of scope), and `no_substantive_effect` (all observed effect fields are shell/presentation fields). Details live in `stats.out_of_scope` (`{unit: reason}`). When a cell's effect fields came exclusively from out-of-scope probe receipts, `stats.effect_out_of_scope_dropped` (`{unit: [evidence]}`) and `target.effect_out_of_scope_dropped` record the dropped fields and `effect_fields` is cleared (any substantive assertion closes the cell). `stats.scope_src` records the scope definition source.
- Crawled cells unmapped to any driver op in `op_controls` fail Gate 1 (either map the op or record an `untestable` probe verdict with a reason).

**Seed `D`: `dep` / `dep_cat` / `dep_dim`**

```jsonc
"dep:<class_id>": {
  "id": "dep:<class_id>",
  "type": "dep",
  "status": "open",
  "source": "gate1b:D",
  "target": {
    "class_id": "EC0007",                  // Equivalence class ID in deps/classes.json
    "writer": "<page>::<cell>",            // Writer unit key (units.key)
    "reader_view": "<page>[@state]",       // Reader view
    "reader": "<page>::<cell>" | null,     // Reader-side op unit key (null if purely observational)
    "proj_fields": ["<field>", ...],       // Reader projection fields (assertion targets)
    "distance": "same_component | same_page | other_view | reload | restart",
    "depth": "deep | mid",                 // Shallow dependencies do not enter D
    "category": 15,
    "pattern": "DP-27",
    "dims": ["①", "⑦"],
    "rep_edge": "E00031",
    "members": ["E00031", "E00045"],
    "receipt": "deps/sign_log/<edge_id>.json",
    "setup": [{"op": "...", "args": { ... }}]  // Setup template from signing (reusable in task design)
  },
  "why": "Deep/mid dependency equivalence class must be demonstrated in a showcase task",
  "priority": 0
}
"dep_cat:<category_num>": {"type": "dep_cat", "target": {"category": 15, "classes": ["EC0007", ...]}, ...}
"dep_dim:<dim>":          {"type": "dep_dim", "target": {"dim": "④", "classes": ["EC0012", ...]}, ...}
```

- **`dep` close condition**: A showcase task executes a write step hitting `writer`, followed by a read step on `reader_view`, with a substantive assertion on `proj_fields` verifying the write effect.
- **`dep_cat` / `dep_dim` close condition**: Closed once at least one `dep` gap belonging to that category or dimension is closed. Generated only for categories/dimensions actually present in the dependency graph (shallow dependencies excluded).
- When `tier3_na == true`, `gaps` is `{}` and the showcase layer dispatches no dependency tasks.
- Deep/mid classes that are out of scope, have no substantive write effect, or differ only on account-level fields are omitted from `D` (and excluded from category/dimension counts) and logged under `stats.out_of_scope`, `stats.no_substantive`, and `stats.account_state` (`{class_id: reason}`).

### 2.5 Showcase Judge Mask (`logs/showcase/judge_mask.json`) [Implemented]

Generated by `montage-forge showcase judge-mask` (`tools/showcase/judge_mask.py build`) for showcase packs that have already passed Gate 3: task files and frozen tests remain untouched while the mask is frozen alongside the bundle so downstream judging skips or splits masked assertions cleanly.

```jsonc
{
  "schema": "judge_mask/v1",
  "app": "example_app",
  "generated": "...",
  "version": "judge_mask/1.0",
  "decision": "...",
  "source": {"tool": "...", "builder": "..."},
  "usage": ["...judging instructions..."],
  "summary": {
    "entries": 0, "by_reason": {}, "by_action": {}, "by_reason_action": {},
    "split_assertions_total": 0, "category_counts_with_overlap": {},
    "split_children_dropped": 0, "selfcheck_why_counts_logic": {},
    "showcase_tasks": 0, "scoring_asserts": 0,
    "tasks_without_scoring_after_mask": 0, "tests_without_scoring_after_mask": 0
  },
  "tasks_without_scoring_after_mask": ["S0002"],
  "tests_without_scoring_after_mask": {"<task>": ["<test>"]},
  "mask": [
    {
      "task": "S0001", "test": "s1_t1", "idx": 0,            // 0-based index into test.logic
      "path": "cards", "op": "eq", "at": 2,                  // Verified before judging; mismatch => stale (judged as-is)
      "reason": "presentation | nv | big_struct | other",
      "selfcheck_why": ["big_struct", "nv"],
      "in_frozen": true,
      "action": "skip | split",
      "note": "...",
      "split": [                                             // action=="split": replace original with sub-assertions (all must pass; total weight stays 1)
        {"kind": "value", "path": "cards/8/title", "op": "eq", "value": "...", "at": 2}
      ],
      "split_rule": "...",
      "changed": ["..."],
      "split_dropped": [{ /* ..., */ "why": "null | nv | pin_only" }],
      "split_nv_subpaths": [],
      "split_selfcheck_fail": [ ... ]                        // If any split child fails original-site self-check, the whole entry falls back to skip
    }
  ]
}
```

- Reason precedence: `presentation > nv > big_struct > other`. `presentation`, `nv`, and `other` map to `action: "skip"`; `big_struct` maps to `split` when projectable onto items modified by the task, else `skip`.
- Judging API: `judge_mask.apply_mask(task, mask)` returns `(rewritten_task_copy, stale_list)`. Gate 2 and post-sign offline checks treat self-check issues covered by the mask as resolved.

---

## 3. Receipt Schemas

### 3.1 Legacy Control Probe Receipt (`exploration/probe_log/<hyp_id>.json`) [Implemented]

Keys: `hyp_id`, `kind`, `mech_class`, `endpoint`, `ts`, `probe_sha256`, `drive_a`, `mutate_b`, `s1`, `s2`, `changed_fields`, `indirect_changed`, `verdict`, `sig` (HMAC signature; `probe_sha256` hashes the probe script).

### 3.2 Legacy Dependency Signing Receipt (`exploration/dep_probe_log/<dep_id>.json`) [Implemented]

Keys: `dep_id`, `writer_op`, `reader_op`, `field`, `proj_fields`, `setup`, `write`, `read`, `src_task`, `mech_class`, `endpoint`, `ts`, `probe_sha256`, `probe_dep_sha256`, `R0`, `R1`, `diff`, `stable`, `verdict` (`signed|no_dependency|nondeterministic|signed·precondition|probe_error`), `errs`, `sig`.

### 3.3 Unified Provenance Fields (Shared Across All Four Receipt Types) [Implemented / Planned]

Applied uniformly to control probes, dependency signing, showcase signing, and held-out signing via `tools/lib/receipts.py`:

```jsonc
{
  "driver_sig": "<driver signature: per-method / reader-version hash including .js snapshots>",
  "step_sig": "<step signature: hash of normalized op + args sequence>",
  "steps": [
    {"i": 0, "op": "...", "args": { ... }, "ok": true, "err": null, "t": 1.23, "state_ref": "<snapshot digest or file>"}
  ],
  "field_reads": {"<field_id>": 1},           // Reader version numbers referencing fields.json §1.2
  "setup_template": "<setup template id>",    // Dependency receipts: groups shared-baseline runs (setup + reader_view + proj_fields)
  "baseline_ref": "<shared no-A baseline id>" // Shared baseline reference
}
```

- Enables selective re-execution after driver upgrades (matching `field_reads` / `step_sig`) and provides cryptographic evidence for control-probe waivers.

---

## 4. `gate_pass_<N>.json` [Implemented]

```jsonc
{
  "stage": 1,
  "result": "PASS|FAIL",
  "ts": 1700000100.0,
  "writer": "explore_gate1.py|deps_gate1b.py|showcase_gate2.py|check_done_deps.py|record_verify.py",
  "writer_sha256": "...",
  "gate_pass_sha256": "...",
  "inputs": {
    "<relative artifact path>": {"sha256": "...", "mtime": 1700000000.0}
  },
  "extra": { ... },               // Gate-specific metadata
  "nonce": "..."
}
```

- **Verification**: `montage-forge gates pass --verify <N>` checks existence, `result == "PASS"`, matching SHA-256 hashes on every input, and `ts >= input.mtime`.
- **Gate 3 `extra`**: `{total, sha, video, runs, min_tests, deferred: {n, file, sha, ids}, readable_pending: {...}}`.
- **Virtual input `"tasks/ledger.json#showcase"`**: Gate 2 (`montage-forge gates gate2`, `showcase_gate2.py`) and Gate 3 (`montage-forge showcase seal`, `record_verify.py`) hash only the showcase slice of the ledger instead of the full file:
  ```jsonc
  {
    "sha256": "<sha256 of JSON-serialized showcase tasks sorted by id with sort_keys=True, separators=(',', ':'), ensure_ascii=False>",
    "mtime": 1700000000.0,       // Recorded for audit only; not enforced
    "virtual": true,
    "n_tasks": 120
  }
  ```
  - Showcase Gate 2 `inputs`: `exploration/gaps_F.json`, `deps/gaps_D.json`, `logs/showcase/gaps.json`, `tasks/ledger.json#showcase`.
  - Gate 3 `inputs`: `tasks/ledger.json#showcase`, `tasks/manifest.json`.
  - Held-out final reseal (`montage-forge gates gate2-heldout`, `check_done_deps.py`) continues to hash the entire `tasks/ledger.json`.

---

## 5. Snapshot Metadata Keys [Implemented]

All `_`-prefixed keys in snapshots are treated as metadata and ignored by downstream comparators:
- `_nv`: list of field names not visible on screen at this step.
- `_dup`: duplicate-named objects detected during read.
- `_clip_inline`, `_api_fallback`, `_typed_mismatch`, `_res_stop` (result-region boundary marker).
- `_env` (present on `states[0]` only): `{screen, window, inner, dpr, browser_ver}`.
- `_t`: Forge VM timestamp used for video synchronization.
- `_geom`, `_vp`, `_offview`, `_revealed`: geometry and reveal diagnostics (see §1.3).

---

## 6. `skill_version.json` (Workspace Provenance) [Implemented]

Written in the app root directory by `montage-forge env init` (Stage 0) for provenance tracking only. Judging provenance is authoritative in the frozen bundle's `judge_version.json` (§9.2).

```jsonc
{
  "skill": "montage-forge",
  "commit": "<git rev-parse HEAD>",
  "started": "YYYY-MM-DD HH:MM:SS",
  "by": "<session / agent identifier>",
  "migrations": []
}
```

---

## 7. Stage 1 & Stage 2 Artifacts [Implemented]

### 7.1 Crawl Saturation Verdict (`exploration/saturation.json`)

Written by `montage-forge explore saturation`:

```jsonc
{
  "form": "toolsite|single_webapp|saas|electron|native",
  "min_rounds": 2,
  "cap_rounds": 3,
  "thr": 0.02,
  "rounds": [
    {"round": 1, "n_units": 340, "n_new": 340, "new_rate": null, "new_units": ["<template>|<ctrl_type>|..."], "new_views": []},
    {"round": 2, "n_units": 345, "n_new": 5, "new_rate": 0.0147, ...}
  ],
  "verdict": "saturated | continue | unsaturated",
  "stop_round": 2,
  "new_views": ["<view>"],                // SaaS: newly discovered unvisited views to register and crawl
  "unit_def": "template x control_type (user data / content tables collapsed into value classes)",
  "ts": "..."
}
```

- `continue`: below `min_rounds`, or `new_rate >= 0.02` and below `cap_rounds`.
- `unsaturated`: still `>= 0.02` at `cap_rounds` (requires reviewer ruling per [POLICY.md](POLICY.md)).

### 7.2 Derived Feature Cells (`exploration/cells_a3.json`)

Written by `montage-forge explore cells`:

```jsonc
{
  "app": "...",
  "cells": [["<page>", "<type>|<normalized_label>", "<value_class>"]],
  "units": {"<crawl_cell_json>": ["<page>::<cell>", ...]},
  "dropped": { ... },
  "merged": { ... },
  "n_cells": 0,
  "capped": {
    "cap": 300,
    "hard": true,
    "sampled_pages": [ ... ],
    "out_pages": [ ... ],
    "out_reason": {"<page>": "cap" | "cap_post_derive"},
    "dropped_post_derive": [ ... ]
  } | null,
  "value_classes": { ... },
  "warn_select_over30": [ ... ]
}
```

### 7.2b Error-Page Detection (`tools/lib/error_page.py`)

- **Crawl cell metadata** (`exploration/runs/<cell>.meta.json`): on error pages, records `"error_page": {"why": ["status 404" | "title match ..." | "body match ..."], "status": 404 | null, "title": "...", "url": "..."}`, `inventory: {}`, `converged: true`, and mirrors the object in `rounds[-1].error_page`. A subsequent clean crawl deletes the `error_page` key.
- **Census & scope planning** (`exploration/census.json`, `precrawl_scope.json`, `scope_trial.json`): page entries may include `status`, `title`, `h1`, `text`, `text_len`. Detected error pages are recorded in `"error_pages": {"<page>": {<verdict>, "url": "..."}}` and excluded from clustering, `in_pages`, and `out_pages`.
- **`cells_a3.json`**: records `"error_pages": {"<page>": {"why", "url", "cells": [...]}}` and skips derivation for those pages.
- **Backend hook**: optional `page_info()` returning `{"status", "title", "h1", "text", "text_len"}` (`CDPBackend` uses Navigation Timing `responseStatus`; falls back to `fine()._title`).
- **Config (`tier_config.error_page`)**: `enabled` (`true`), `status_min` (`400`), `title_re` / `body_re` (regex lists overriding defaults), `extra_re` (appended to both), `body_max_chars` (`3000`), `allow_pages` (explicit non-error page allowlist).

### 7.3 Control Probe Verdicts (`exploration/controls.json`)

Written per control by `montage-forge explore probe` and aggregated by `montage-forge explore conclude`:

```jsonc
{
  "version": "ctl_probe/1.0",
  "ts": "...",
  "stats": {
    "effect": 0, "no_effect": 0, "untestable": 0, "exhausted": 0,
    "pending": 0, "n": 0, "exhausted_rate": 0.0, "yellow": false, "n_bad": 0
  },
  "controls": {
    "<ctrl_id>": {                          // ctrl_id = "C" + sha1(json([page, ctrl_key, value_class]))[:10]
      "unit": "<page>::<cell>" | null,
      "units": ["<page>::<cell>", ...],     // Computed dynamically via units.ctrl_units against current fields.json
      "crawl_cell": ["<page>", "<ctrl_key>", "<value_class>"],
      "conclusion": "effect | no_effect | untestable | exhausted | pending",
      "reason": "security_review | doc_mismatch | crawl_frozen | paid | external | destructive | native_dialog | network | session_destroy", // Required when untestable
      "effect_fields": [ ... ],
      "receipt": "exploration/probe_log/<ctrl_id>.json",
      "region": "<page>",
      "region_saturated_ts": 1700000000
    }
  }
}
```

- **Probe receipt** (`exploration/probe_log/<ctrl_id>.json`): `{ctrl_id, crawl_cell, kind: "ctl_probe", verdict, setup, act, s1, s2, changed_fields, effect_fields, errs, timed_reread, ...}` plus §3.3 provenance fields stamped via `lib/receipts.stamp` (`components.ctl_probe = "1.0"`).
- `effect` requires at least one changed field beyond the directly written value, page identifier, transient/clock fields, and `_`-prefixed metadata. `exhausted` is written automatically by `conclude` 2 hours after region saturation (signed with `auto: true`; saturation timestamp read from `exploration/regions.json` `{page: epoch}` or fallback `saturation.json` mtime).

### 7.4 Dependency Stage Artifacts (`<app>/deps/`)

| File | Writer | Schema & Semantics |
|---|---|---|
| `read_views.json` | `montage-forge deps views` | `{"views": {vid: {page, proj_fields, reader, kind: "view"\|"reload"\|"restart", read_steps, src: "auto"\|"agent"}}}`; `src="agent"` entries survive reruns. |
| `candidates.jsonl` | `montage-forge deps candidates` (`patterns plan` appends) | One JSON object per line: `{cid, writer, reader_view, reader, proj_fields, distance: "same_page"\|"other_view"\|"reload"\|"restart", sources: ["combo"\|"footprint"\|"trace"\|"refresh"\|"driver_op"\|"pattern:DP-xx"], evidence: {...}, setup_steps, write_steps, read_steps, steps_todo}` (`sign.py` also accepts `setup`/`write`/`read`). |
| `np_removed.jsonl` | `montage-forge deps candidates` / `montage-forge deps graph` | Filtered non-dependency edges (NP-01..06, NP-nav): `{cid, np, why, evidence, rule?, diff_kinds?, class_id?, receipt?}`. NP-02/03 honor only agent entries in `np_labels.json`. |
| `writers_excluded.jsonl` | `montage-forge deps candidates` | Excluded writers: `{writer, reason: "out_of_scope"\|"no_substantive_effect"\|"dynamic_unlocated"\|"dynamic_reveal", why}`. Gate 1b treats `out_of_scope` and `no_substantive_effect` as covered. `candidates_stats.json` also records `views_out_of_scope`, `writers_out_of_scope`, `writers_no_substantive`, `scope_src`. |
| `classes.json` | `montage-forge deps classes` | `{"EC0001": {"key": [writer_op, reader_view, distance, reader_op], "members": [cid...], "rep": cid, "order": [cid...], "merge": bool, "granularity": "family"\|"op"\|"unit"\|"none"}, "_meta": {...}}`. `order[0]` is the representative; SaaS does not merge by default. `family` granularity (default; `tool_hub` defaults to `op`) is detailed in §7.6. |
| `sign_log/<cid>.json` | `montage-forge deps sign` | Per-candidate signing receipt: §3.2 keys + §3.3 fields + `{modes: ["baseline"\|"baseline_shared"\|"with_a"\|"with_a_confirm"\|"recheck"], R1_confirm, baseline_ref (null on random views), setup_template, random_view, runs, ws_recheck, session}`. UI/page/nav-only diffs reclassify to `no_dep` with `{np: "NP-06"\|"NP-nav", np_why, ui_diff: {field: kind}, verdict_raw: "dep"}`; account-level-only diffs keep verdict and add `account_state: {why, diff_kinds}`; read failures reclassify to `probe_error` with `read_fail: {why, swap, to_null, real, overlay?}` + `verdict_raw`; data writes whose diff appears only in account-level fields reclassify to `probe_error` with `read_gap: "<reason>"`. |
| `baselines/<bkey>.json` | `montage-forge deps sign` | Shared no-A baseline (`bkey` = setup + reader_view + read_steps + proj_fields; reused within a session, recorded for audit). |
| `verdicts.json` | `montage-forge deps sign` / `montage-forge deps classes` | `{"candidates": {cid: {verdict: "dep"\|"no_dep"\|"random"\|"precondition"\|"probe_error"\|"absent"\|"inferred:<class/subclass verdict>", runs, receipts, class_id, baseline_ref, by?}}, "classes": {class_id: {verdict: "signed"\|"no_dep"\|"pending"\|"waived"\|"absent"\|"shallow_sampled", by: [cid...], tried, reason?, mode?, review?, expanded?: {sub: {verdict, by, tried, members}}, samples?, carried?}}, "_meta": {...}}`. Class waivers are registered in `gate_approvals` (`lib/gate_approvals.py`: `waived_classes: {class_id: {"decision": "..."}}`). |
| `labels.json` | Agent (optional) | `{cid: {category, pattern, dims, depth, distance}}` overrides automatic classification (dimensions ③/④/⑤ require dedicated probe results recorded here). |
| `dep_graph.json` | `montage-forge deps graph` | `{"edges": {cid: {writer, reader_view, reader, proj_fields, sources, class_id, verdict, inferred_from, receipt, pattern, pattern_score, new_pattern, category, category_src, dims, depth, distance, patterns_version, account_state?}}, "classes": {class_id: {depth, category, pattern, dims, rep_edge, members, writer, reader_view, reader, proj_fields, distance, receipt, setup, account_state?}}, "account_state_classes": [...], "ui_diff_removed": {"NP-06": n, "NP-nav": n}, "read_fail": [...], "read_gap": [...], "read_fail_classes": [...], "read_gap_classes": [...], "_meta": {unlabeled, new_pattern, by_category, by_depth}}`. Classes with all members dropped by `read_fail`/`read_gap` fail Gate 1b. |
| `patterns_plan.json` / `patterns_check.json` | `montage-forge deps patterns plan` / `check` | `check`: `{pattern_id: {name, signal, signal_hits, found, status: "not_applicable"\|"confirmed"\|"checked_none"\|"pending", probes: [cid...] (<=2), over_budget, note}, "_meta": {probes, only_by_patterns, only_by_patterns_rate, probe_share, by_status}}`. |
| `timing.json` | Session | `{"start": epoch, "end": epoch}` (used for 2-hour discovery timeout accounting). |
| `gaps_D.json` | `montage-forge gates gate1b` | Dependency seed ledger (see §2.4). |
| `canon_map.json` | `montage-forge deps canon` | Canonical dependency class map (see §7.10). |

### 7.5 Data-Model Graph (`deps/datamodel.json`)

Written by `montage-forge deps datamodel` (soft check; does not hard-block Gate 1b):

```jsonc
{
  "version": "datamodel/0.1",
  "app": "...",
  "entities": {"<eid>": {"name": "...", "kind": "...", "parent": "...", "evidence": [...], "conf": 0.9, "src": "auto|agent"}},
  "readers": {"<rid>": {"name": "...", "fields": [...], "roots": [...], "pat": "...", "reads": [...], "reads_src": "auto|agent", "evidence": [...]}},
  "writers": {"<unit_key|op:name>": {"auto": [...], "auto_rules": [...], "final": [...], "src": "auto|agent", "in_candidates": true}},
  "matrix": {"<eid>|<rid>": {"st": "S|N|P|X|W*", "edges_S": [...], "edges_N": [...], "edges_P": [...], "missing_writers": [...]}},
  "gaps": [{"entity": "...", "reader": "...", "status": "...", "verdict": "...", "why": "...", "pattern": "...", "probe": "...", "missing_writers": [...]}],
  "soft_checks": {
    "entity_no_candidate_writer": [...],
    "reader_not_projected": [...],
    "cap_removed_all_of_reader": [...],
    "class_mixed_entity": [...]
  },
  "_meta": {
    "by_status": {},
    "inferred_cross_entity": 0,
    "probe_budget": {"pattern_probes": 0, "datamodel_probes": 0, "share_of_candidates": 0.0, "limit": 0.1}
  }
}
```

- Agent edits to `entities[*]`, `readers[*].reads` (`reads_src="agent"`), `writers[*].final` (`src="agent"`), and `gaps[*].{verdict,why,probe}` are preserved on rerun.
- `deps/cap_skipped.jsonl` lists candidates dropped by combo capping (neither waived nor `no_dep`).

### 7.6 Scale Guardrails (`tools/deps/scale.py`, `montage-forge deps budget`)

- **Derived-page grouping (`classes.json` on `none`/SaaS granularity)**: adds `granularity: "derived_page"`, `merge: true`, `key: [base_writer, reader(family), distance, reader_op, "derived_page_group"]`, `writers`, `views`; `_meta.derived_writer_merge = {enabled, states, decision, writers, writer_groups, groups, reader_families}`. `candidates_stats.json` adds `writer_groups_base`.
- **`family`-granularity classes (`classes.json`)**: add `mode: "rep_review"|"single"|"expanded"`, `review` (review-member `cid`), `family` (reader family ID), `writer_group` (`"entity|attr"`), `writers`, `views`, `subs: {sub_key: [cid...]}` (`subs_src` records source), `shallow`, `shallow_role: "sample"|"sampled_out"`, `status: "shallow_sampled"`, `shallow_samples: [class_id...]`, `expand_reason`. Top-level adds `_families: {fid: {views, kind, src: "auto"|"agent"|"off", rule, min_jaccard, shared_fields}}`, `_meta.scale = {writer_groups: {writer: {entity, attr, group}}, ubiquitous_roots, cfg, n_writer_groups, n_families}`, `_meta.n_to_sign`, `_meta.n_shallow_sampled`.
- **`entity_irrelevant.jsonl`** (`montage-forge deps classes`, Rule C): per line `{cid, writer, reader_view, group, family, entity, spot_check, why}`. `classes.json._meta.entity_irrelevant = {enabled, classified, classified_signed, classified_dep, dropped, kept_pinned, groups, groups_expanded, spot_checks: {writer_group: {cid, src}}}`. Classes carrying a spot-check record `spot_check: [writer_group]`.
- **`reload_dedup.jsonl`** (`montage-forge deps reload-dedup`, off by default per [POLICY.md](POLICY.md)): per line `{cid, writer, reader_view, group, family, kept_family, kept: [cid...], spot_check, why}`; `_meta.reload_dedup = {enabled, refresh_candidates, groups, groups_multi_family, dropped, groups_dropped, spot_checks, every, signed_inconsistent_groups, groups_expanded, signed_refresh, group_by?}`.
- **`candidates.jsonl` / `candidates_stats.json`**: candidates add `writer_entity` and `writer_attr`; stats add `cap_pinned_signed` and `writers_entity_attached`.
- **`carry_report.json`** (written by `montage-forge deps classes` when carrying over verdicts): `{old_concluded, preserved, pending, changed: [...] (must be empty), new_classes, new_concluded, new_pending, expanded_at_carry, same_members, renamed_waived, waived_lost, backup: [deps/verdicts.pre_<ts>.json, deps/classes.pre_<ts>.json]}`.
- **Budget gate report (`montage-forge deps budget --json`; embedded in `gate_pass_1b.extra.{sign_budget, merge_health}`)**:
  `{mode, n_cells, to_sign_classes, pending_classes, shallow_sampled, est_signs, runs_per_cand(+_src), trip_sec(+_src), vms(+_src), est_hours, reasons, blocked, approved, approval, merge_health: {applicable, writers, attached, attach_rate, to_sign_classes, classes_per_writer, degraded, why}, diagnostics: {top_writers, top_readers, top_sources}}`.
- **Gate approvals registry (`tools/lib/gate_approvals.py`)**: resolved in lookup order `$MONTAGE_GATE_APPROVALS/<app>.json` -> `<app>/gate_approvals.json`:
  - `sign_budget`: `{decision: "...", by, ts, max_classes?, max_hours?}` (invalidated automatically if actuals exceed `max_*`).
  - `heldout_cell_class`: `{"<page>::<cell>" | "<cell>": {class: "effect|untestable|entry|lifecycle|input|setting", decision: "...", reason?, by?, ts?}}`. Held-out (`heldout_gate.AppCtx.units`) applies the registered class directly (invalid entries are ignored and logged in `probe_class.invalid`). Separately, if a showcase gap's `target.conclusion_history` reclassifies an `effect` cell to non-effect with a valid decision, the gate downgrades it to `untestable` (`untestable_kind = "probe_ruling"`, downgrade-only; disabled via `tier_config.heldout_probe_class = "off"`). Ledger records `probe_class: {mode, n_registered, changed: [{page, cell, from, to, src: "approval"|"ruling", decision, key, conclusion}], invalid}` and supersedes duplicate `untestable:<uid>` entries (`untestable_waived.n_superseded`).
  - `gate1b_waive`: `{reload_views_missing: {pages: [page...], decision: "...", by, ts}}` — exempts listed pages (matched after stripping `view:` prefix) from requiring `<page>@reload`; recorded in `gate_pass_1b.extra.reload_views_waived: {ok, decision, waived, unused}`.

### 7.7 Two-Stage Factorized Signing (`tools/deps/factorize.py`, `montage-forge deps factorize`)

- **`deps/attr_map.json`** (Stage 1; `src != "auto"` entries and top-level `sig_fields` / `status` / `context` survive reruns):
  ```jsonc
  {
    "version": "...",
    "writers": {
      "<writer_unit_key>": {
        "vc": "entity.attr=value_class[@window]",
        "side": ["<side_effect_vc>", ...],
        "src": "statemodel|op|agent|auto",
        "why": "...",
        "noop": false,
        "attr": "entity.attr",
        "receipt": "probe|same_page_sign|no_sig_fields|not_seen|unknown_vc",
        "probe_sig": "...",
        "sign_sig": "..."
      }
    },
    "sig_fields": {"<vc|entity.attr|entity>": ["<field_root>", ...]},
    "status": {"attrs": ["entity.attr", ...], "views": ["<reader_view>", ...], "families": ["<family>", ...]},
    "context": {"placement_ops": ["<regex>", ...], "applies_to": ["<regex>", ...]},
    "_meta": { ... }
  }
  ```
  `ui.*` value classes automatically append `@<writer_page>`.
- **`deps/attr_view.json`** (Stage 2 + signing plan; recomputed each run):
  `{version, deps_mode, deps_mode_src, enabled, reason, k, thresholds, holdout: {n_items, n_dep, k, draws, predicted, coverage, accuracy, precision, recall, expand_rate, none_rate, by_family}, attr_map_sha, classes_sha, classes: {cid_cls: {state: "predicted|waiting|real_signed|real_no_dep|class", predicted?, why?, waiting?, by?}}, class_states, sign_list: [{cid, kinds: ["cell_rep"|"status_rep"|"s1_confirm"|"expand"|"audit"], writer, reader_view, cell}], status_reps: {cells, coverage: [{vc, view, family, have_writers, pick, src: "candidates"|"cap_skipped"|"none"}], restore: [cid...]}, no_backoff_attrs, families: {fam: {audits, judged, agree, accuracy, fallback}}, fallback_families, state: {expanded: {cell_key: {reason: "rep_disagree"|"audit_disagree", ...}}, audits: {cid: {class_id, cell, cell_attr?, predicted, level, family, status: "pending"|"agree"|"disagree"|"fault", verdict?}}}, cost: {sign_list, status_restore, by_kind, class_mode_classes, class_mode_signs, total_signs, est_hours, baseline_*}, cells: {"fact:"|"attr:" + cell_key: {state, writers, reps, n_dep, n_no_dep, expanded}}, breaker, ts}`.
  Cell key format: `vc | reader_family | distance | p:<placement_op>|n:<0/1>` (at attribute level, `vc` is replaced by `entity.attr`). `state.expanded` and `state.audits` persist across rounds (cleared if holdout validation fails).
- **`verdicts.json` increments**: predicted classes carry `{verdict: "predicted_dep"|"predicted_no_dep", predicted: "dep"|"no_dep", mode: "factorized", basis: {cid: {pred, level: "fact"|"attr"|"writer"|"direct[+side]", cell, cell_attr?, reps}}, attr_map_sha, ts}`; directly resolved classes carry `{verdict: "signed"|"no_dep", mode: "factorized", predicted_run: true}`; predicted members carry `{verdict: "inferred:predicted_dep"|"inferred:predicted_no_dep", predicted: true, cell, level, by: [rep_cid...]}`; `_meta.factorize`. Before rewriting, `factorize` resets prior `mode: "factorized"` entries to `pending`, backs up `deps/verdicts.pre_factorize.json`, and refuses to write while `record.lock` is active.
- **`dep_graph.json` / `gaps_D.json`**: edges/classes add `predicted` (`true` when predicted, `verdict: "inferred:predicted_dep"`, `cell`); `_meta.predicted_edges` / `_meta.predicted_classes`; `gaps_D.json` adds `target.predicted` and `stats.predicted_dep_gaps`; held-out `catalog.deps` preserves `predicted`.
- **One-write multi-read receipts (`sign_log/<cid>.json`, `montage-forge deps mr-trial`)**: `modes: ["mr_control", "mr_control2", "mr_with_a", "mr_confirm"?]`, `R0`, `R0b`, `R1`, `R1_confirm`, amortized `runs`, `multi_read: {group: "M<hash>", pos, order: [cid...], trips: {control: [g:c1, g:c2], with_a: g:w1, confirm: g:w2|null}, read_at: {control, with_a, confirm}, guard: {baseline_ref, same, diff}}`; `verdicts._meta.multi_read` tracks group/fallback counts.
- **Gate 1b `extra.factorized`**: `{enabled, src, reason, holdout, predicted_classes, audits_needed, audits_done, audits_pending, audits_disagree, expanded_cells, fallback_families, attr_map_sha}` (`null` if disabled). Budget report adds `factorized`, `factorized_off`, `count_unit` (`classes|sign_list`), `n_count`.

### 7.8 Dependency Workflow Automation (`deps_mode_auto`, Circuit Breaker, Setup Self-Check)

- **`deps/deps_mode_auto.json`** (auto-written after `montage-forge deps classes` or via `montage-forge deps factorize --auto`):
  `{version, ts, mode: "factorized"|"class"|"coldstart", src: "auto"|"explicit", would, explicit, reason, holdout_line, holdout: {n_items, n_dep, k, predicted, coverage, accuracy, precision, recall, expand_rate}, thresholds: {accuracy, min_items}, pending_classes, classes_sha, attr_map_src, coldstart: {cap, cells, uncovered_cells, picks: [{cell, class, cid, n_classes}]} | null, coldstart_prev: {cids, done} | null, progress_line}`. Mode changes append `- [deps_mode] <progress_line>` to `logs/PROGRESS.md`. Explicit `tier_config.deps_mode` takes precedence over this file. Gate 1b records `extra.deps_mode: {mode, src, auto}`.
- **`deps/sign_breaker.json`** (`montage-forge deps breaker`):
  `{status: "tripped"|"resumed", epoch, trip: {ts, at, scope: "round"|"window", source: "sign"|"factorize"|"scan", session, segment, round, thresholds, since?, at_cid?, at_index?}, history: [{event: "trip"|"resume", ts, at, ..., note?}], version}`, where `segment` / `round` = `{n, n_err, n_probe_error, n_precondition, rate, by_reason: [{reason, label, n, hint}], by_phase, top_writers, top_msgs, err_cids}`.
  Reason codes: `cdp_conn`, `timeout`, `setup_incomplete`, `step_args`, `read_fail`, `write_incomplete`, `unstable`, `app_state`, `reset`, `setup_missing`, `control_not_found`, `snapshot`, `read_error`, `precondition`, `other`.
- **`deps/sign_breaker.jsonl`** (shared error log, locked via `deps/sign_breaker.lock`): one line per signed candidate `{ts, cid, verdict, err, writer, reader_view, session, reason?, phase?, msg?}`.
- **Setup self-check failure**: receipt gets `verdict: "probe_error"`, `errs[0] = {op: "setup", err: "setup_incomplete: ..."}` (reset errors preserve original `errs`), `setup_incomplete: {kind: "setup_error"|"target_missing"|"reset_error", why, missing?}`; faulty baselines are never cached under `baselines/`.

### 7.9 State Model & Coverage Hints (`tools/deps/statemodel.py`, `montage-forge deps statemodel`)

- **`deps/statemodel.json`** (authored by agent; scaffolded via `montage-forge deps statemodel init` and validated via `montage-forge deps statemodel check`):
  ```jsonc
  {
    "version": "statemodel/1.0",
    "app": "...",
    "src": "...",
    "entities": {
      "<entity>": {
        "name": "...", "kind": "record|pref|state", "parent": "...", "evidence": "...", "src": "auto|agent",
        "machines": {
          "<machine>": {
            "states": {"<value>": "<description>"},      // Non-empty values taken from snapshot fields
            "persist": true | false | null,
            "status": true,                              // Optional: marks status value class for factorize
            "src": "auto|agent",
            "reads": {"<reader>": ["<field>", ...] | null}, // null => all reader fields
            "transitions": [
              {
                "id": "<globally unique id>",
                "from": "...", "to": "...",
                "writers": ["op", "op:label"],
                "reads": {"<reader>": ["<field>", ...] | null},
                "only_readers": ["<reader>"],
                "setup": "...", "setup_for": {"<reader>": "..."},
                "setup_steps": [{"op": "...", "args": { ... }}]
              }
            ],
            "gated": [
              {
                "id": "...", "op": "<gated op spec>", "requires": "<required state>",
                "writers": ["<prereq writer spec>"], "reader": "<reader>",
                "fields": ["..."], "read_via": "<pre-read op>", "note": "...",
                "setup_steps": [{"op": "...", "args": { ... }}]
              }
            ]
          }
        }
      }
    },
    "readers": {
      "<reader>": {
        "name": "...",
        "view": "<reader_view>[+<pre-read step>...]",    // Steps after '+' use op / op:label / op(k=v,...)
        "fields": ["<field>", ...],
        "page_nav": ["op(k=v)", ...],                    // Navigation back to reader after reload ($WRITE_PAGE supported)
        "needs_field": false
      }
    },
    "reload_views": {"<reader_view>": "<reload_view>"},
    "relations": [{"id": "...", "kind": "contains|m2m|ref|mirror|other", "parent": "...", "child": "...", "via": "..."}],
    "cascades": [{"id": "...", "trigger": "<transition_id>", "rel": "<relation_id>", "readers": [...], "effect": "...", "pattern": "...", "setup": "...", "setup_steps": [...], "child_vc": "entity.attr=vc", "target": "as_is"}],
    "settings": [{"id": "...", "writers": [...], "readers": [...], "kind": "cond_write|toggle", "read_via": "...", "effect": "...", "pattern": "...", "setup": "...", "persist": true}],
    "constraints": [{"entity": "...", "field": "...", "kind": "required|unique|max_len|min_len|range|format|paid|quota|other", "value": "...", "note": "...", "evidence": "..."}], // Held-out boundary-task material only; no dep gate
    "ui_ops": ["<UI open/close spec>"],
    "nav_read_steps": ["<navigation-only read op>"],
    "_hints": { /* init output: gated_ops, enum_values, todo */ },
    "_meta": { ... }
  }
  ```
  Writer specs `op` / `op:label` match unit keys `page::op[:identity]` (case-insensitive on `label`).
- **Optional analytical sections in `deps/statemodel.json`** (ignored by dependency signing; available for downstream analysis):
  - `deep_layers`: `{presentation_fields?, path_readers?: {root|root.sub: [reader]}, surfaces?: {reader_view: surface}, surface_start?, surface_enter?: {op: surface}, surface_reset_ops?, reload_ops?, crud_transitions?, canon?: {transitions, cascades, gates}, computed_readers?, computed_pairs?: [[reader, transition]], rule_transitions?: [{transition, readers?, label?}], arg_variants?: [{op, args?, transitions}], badge_cascades?, _why?}` (element-level flags: `transitions[].{crud,canon,rule}`, `cascades[].canon`, `gated[].canon`, `readers.<r>.computed`; reader fields support prefix wildcards `out__*`).
  - `decision_rules`: `[{id, inputs: [>=2 input dimensions], outputs: [reader], note}]`.
  - `account_plan`: `{plan: "free|trial|paid|n/a", covers_core_rules: "yes|partial|no|n/a", paid_only: [...], evidence: [...], note}`.
- **`deps/statemodel_gen.json`** (written by `montage-forge deps candidates`; dry-printed by `montage-forge deps statemodel gen`):
  `{enabled, why?, version, ts, model_sha, hypotheses, gen: {dropped: {R-A/R-B/R-D counts}, detail, owned, popup_only_ops, by_type, by_tier: {direct, probe, known, default_no}, e_persist: {receipt, default_false}, e_claim_unproven}, new, merged, cap_restored, setup_patched, new_by_type, new_by_tier, new_steps_todo, probe: {groups_total, picked: [...], limit: 5, pattern_max: 2, log: [{group, hid, picked, why?, pattern?}]}, skipped, groups_direct, rows: [{hid, cid, act: "new"|"merged"|"cap_restored"}], patched: [cid...]}`.
  `candidates_stats.json.statemodel` mirrors this without `rows`/`patched`/`gen` (or `{enabled: false, why}`).
- **`candidates.jsonl` state-model fields**: `sources` includes `statemodel:a|b|c|d|e`; `statemodel_tier: "direct"|"probe"`; `target_fields` (supports sub-keys like `cards.dueText`); `evidence.statemodel = {hid, model_refs, tier, target_fields, setup_note, pattern, persist_basis, group}` (or `{hids, target_fields, groups}` when merged). New/variant candidates also set `sm_group` (`"T:<trans>|<reader>"`, `"G:<gate>|<reader>"`, `"C:<cascade>|<reader>"`, `"S:<setting>|<reader>"`; type `e` appends `@reload`), `reader = "statemodel:<reader>"`, optional `cap_restored: "statemodel"`, and `evidence.setup_patch`. `scale.family_key` appends `"sm:<group>"` so state-model groups form dedicated classes and are never sampled out as shallow.
- **`attr_map.json` increments**: writer entries add `src: "statemodel"`, `sm_gen: true`, `sm_ref: "transition:<id>"|"setting:<id>"`, `prereq: [gate_id...]`; top-level adds `statemodel: {sha, writers} | {off} | {error} | null`; `attr_view` appends `|sm:<group>` to setup context (`k_eff = 1`).
- **`logs/showcase/coverage_hints.json`** (written by `montage-forge showcase hints` and refreshed by non-dry Gate 2):
  `{version, app, ts, enabled: true, statemodel_sha, stats: {items, transitions, cascades, signed, tested, signed_tested, hint_targets, showcase_tasks, signed_tested_share}, untested_writers: [...], items: [{id, kind: "transition"|"cascade", entity, machine, from?, to?, trigger?, effect?, writers, readers, views, fields, signed, signed_cids, predicted_cids, tested_by: [task_id...], untested, hint}], note}`. Gate 2 embeds `info.statemodel_coverage = {stats, untested, warn}` and `extra.statemodel_coverage = stats` (soft warning only).
- **`deps/sm_merge_<ts>.json`** (`montage-forge deps sm-merge --apply`):
  `{version, ts, app, src, app_name, rows: [{cid, hid, types, writer, reader_view, target_fields, receipt, verdict, diff, target_hit?, act: "merge"|"skip"|"exists", why?, candidate?, baseline?, runs?}], counts, merge_by_verdict, applied, baselines_copied, backup_suffix}`.

### 7.10 Canonical Dependency Classes (`deps/canon_map.json`)

Generated by `montage-forge deps canon` (`tools/lib/canon.py`). Covers `depth in {"deep", "mid"}` classes in `dep_graph.json`. Original classes, `gaps_D.json`, and verdicts are never modified; when this file is absent, gates and task generators behave identically to pre-canonical mode.

**Five merge/split rules (all required for merge)**:
1. Identical page-stripped writer identity (`"<page>[@state]::<cell>"` -> `<cell>`, stripping `*` and `@view`/`@opened`/`@selected`).
2. Identical reader mode (`reader_view` with leading page name stripped, preserving `:subview` and all `@state` suffixes, e.g. `main@opened@reload` -> `@opened@reload`; named `view:<name>` views kept whole).
3. Identical `proj_fields` set.
4. Both classes signed as `dep` (`verdicts.classes` in `signed`/`dep`, representative candidate `dep`, receipt `sign_log/<cid>.json` present with `verdict == "dep"`; `precondition`, `predicted_dep`, or missing receipts remain solo with `solo_why`). Merged groups are then split if their receipt diff root-field sets differ (`splits`, `by: "effect_fields"`).
5. Consistent change signature and entity class: per-changed-field value-type transition (`R0 -> R1`: `list+`, `list-`, `list~`, `dict~`, `bool`, `num`, `date±`, `date~`, `text±`, `text~`; placeholders like `"No due date"`, `"none"`, `"—"` count as empty) plus entity resolved strictly from `datamodel.json` `writers[writer].final` (inferences from writer/field names alone are treated as `unknown`, blocking merge with `solo_why = "unknown_entity"`). Signature mismatches split with `by: "feature"`.

**Format**:
```jsonc
{
  "version": "...", "ts": "...", "app": "...", "decision": "...", "rule": "...",
  "inputs": {"dep_graph": "<sha16>", "verdicts": "<sha16>"},
  "map": {"<class_id>": "<canon_id>"},         // canon_id = "CN_" + lexicographically smallest member class_id
  "canon": {
    "<canon_id>": {
      "members": ["EC0001", ...],
      "canon_key": {"writer": "...", "reader_mode": "...", "proj_fields": [...]},
      "effect_fields": [...], "basis": "...", "writers": [...], "reader_views": [...],
      "depths": [...], "merged": true, "entity": "...", "entity_src": "...", "changes": {},
      "solo_why": "..."                        // Present only for solo ineligible classes
    }
  },
  "splits": [{"by": "effect_fields|feature", "canon_key": {}, "effect_fields": [...], "groups": [...]}],
  "unknown_entity": [{"canon_key": {}, "effect_fields": [...], "unknown_members": [...], "others": [...]}],
  "stats": {
    "n_classes": 0, "n_canon": 0, "n_merged_canon": 0, "n_classes_in_merged": 0,
    "n_solo_ineligible": 0, "by_solo_why": {}, "n_splits": 0, "n_splits_effect": 0,
    "n_splits_feature": 0, "n_unknown_blocked": 0, "n_unknown_classes": 0,
    "entity_src": {}, "datamodel": true, "mixed_depth_canon": 0, "multi_reader_page_canon": 0
  }
}
```

- **Consumers (active only when `deps/canon_map.json` exists)**:
  - Held-out deep-dependency gate: `deps.mode = "canon"`, `total / covered_strict` counted by canonical class, `missing` holds representative `dep_id` per uncovered canonical class (plus `missing_canon`, `canon_members`, `rep_ok`, `canon_of`, `mixed_depth`, `raw`); staleness reported in `deps.canon_map.stale`.
  - Gap ledger: `dep` gaps gain `target.{canon_id, canon_members, rep_ok}`; sibling member gaps are retired with `retired.canon = true`.
  - T-task canonical cap: `tier_config.heldout_t_canon_cap` (default `2`; dropped tasks tagged `by = "t_canon_cap"`).
  - Showcase Gate 2 (`D`): `GATE2.json` `info.D.mode = "canon"` with `canon`, `canon_closed`, `canon_excluded`, `canon_open`, `raw_open`.

---

## 8. `gate_pass_1.json` & `gate_pass_1b.json` [Implemented]

- **`gate_pass_1.json`**:
  - Writer: `explore_gate1.py` (`montage-forge gates gate1`).
  - `inputs`: `exploration/saturation.json`, `exploration/cells_a3.json`, `exploration/controls.json`, `exploration/gaps_F.json` (`fields.json` is excluded from `inputs` because showcase may append `page_alias`; its SHA is recorded in `extra.fields_sha256`).
  - `extra`: `{saturation: {verdict, stop_round, form}, n_cells, n_units, concl: {effect, no_effect, untestable, exhausted}, exhausted_rate, yellow: bool, fallback: {exit, hits}, n_F, scope: {...}, fields_sha256}`.
- **`gate_pass_1b.json`** (`stage: "1b"`):
  - Writer: `deps_gate1b.py` (`montage-forge gates gate1b`).
  - `inputs`: `deps/candidates.jsonl`, `deps/np_removed.jsonl`, `deps/classes.json`, `deps/verdicts.json`, `deps/dep_graph.json`, `deps/patterns_check.json`, `deps/gaps_D.json`.
  - `extra`: `{n_classes, signed, no_dep, waived, shallow_sampled, categories: [...], dims: [...], pattern_probes, only_by_patterns, tier3_na, n_D, timeout: bool, sign_budget: {...}, merge_health: {...}, deps_mode: {...}, factorized: {...}, reload_views_waived?: {...}}`.
- **Verification**: `montage-forge gates pass --verify 1` / `montage-forge gates pass --verify 1b`.

---

## 9. Local Overrides & Judging Provenance (`tools/lib/overrides.py`) [Implemented]

### 9.1 `<app>/logs/local_overrides.json`

Rewritten on every `montage-forge lib overrides scan` or `montage-forge lib overrides check`:

```jsonc
{
  "kind": "local_overrides",
  "version": 1,
  "ts": "...",
  "app": "<absolute path>",
  "skill_commit": "<sha>[+dirty]",
  "manifest_sha": "<tool_classes.json sha12>",
  "overrides": [
    {
      "name": "comparators.py",
      "class": "must|ref",
      "group": "judge",
      "local_path": "app_tools/comparators.py",
      "local_sha": "<12>",
      "shared_path": "...",
      "shared_sha": "<12>",
      "same_as_shared": false,
      "approved": false,            // Meaningful for class=="must" only; null for "ref"
      "approval": null | {"local_sha": "<64>", "by": "reviewer", "reason": "...", "ts": "..."},
      "first_seen": "...",
      "last_seen": "..."
    }
  ],
  "unregistered": [{"path": "app_tools/my_crawler.py", "local_sha": "<12>"}], // Treated as ref class
  "ext": [{"path": "ext/readers.py", "local_sha": "<12>"}],                   // Extension points
  "summary": {"must_local": 1, "must_unapproved": 1, "ref_local": 0, "unregistered": 1, "ext": 1}
}
```

- Byte-identical copies of shared tools are not counted as local overrides.
- Approvals for `must`-class tools are stored under `$MONTAGE_OVERRIDE_APPROVALS/<app>.json` (or workspace-local `<app>/logs/override_approvals.json` when unset, keyed `{filename: {local_sha, by, reason, ts}}` bound to the full SHA-256). When `$MONTAGE_OVERRIDE_APPROVALS` is configured, self-written approval files inside the app directory are rejected.

### 9.2 Frozen Bundle `judge_version.json`

Written by `montage-forge heldout freeze-stamp --app . --out <bundle>/judge_version.json`:

```jsonc
{
  "kind": "judge_version",
  "ts": "...",
  "skill_commit": "<sha>",
  "files": {
    "<filename>": {"sha": "<12>", "path": "...", "local": false}
  }
}
```

Covers the four `must`-class core groups (judging, scoring, unit keys, and readkit), including any active approved local overrides, ensuring bit-exact reproducibility during downstream scoring.

### 9.3 `app_tools/` Directory Conventions

- `app_tools/<shared_tool_filename>`: local override loaded via `overrides.resolve` (use `app_tools/<subdir>/<filename>` to disambiguate filename collisions).
- Extension points loaded by `tools/lib/app_ext.py`: `app_tools/ext/readers.py` (`READERS = {field: fn}`), `design_hints.md` / `.json`, and `checks.py` (`check_*(app) -> list`).

---

## 10. Frozen Stage-4 Bundle Contract (Handoff to Stage 5) [Spec]

Stages 00–40 (`00_env` through `40_heldout`) produce an immutable **Frozen Stage-4 Bundle** completely prior to replica construction. Downstream Stage 5 (`50_drive_and_view`: [stages/50_drive_and_view/STAGE.md](../stages/50_drive_and_view/STAGE.md), Unified ID-Locator Driver & Replica View Protocol) consumes this frozen bundle directly.

### 10.1 Frozen Bundle Layout

| Bundle Path | Producer | Purpose |
|---|---|---|
| `tasks/ledger.json` & `tasks/manifest.json` | Stage 3 / Stage 4 (`montage-forge showcase seal`, `montage-forge gates gate2-heldout`) | Frozen showcase + held-out tasks, steps, assertions, and family metadata |
| `demos/*.mp4` | `montage-forge showcase demos export --out <bundle>/demos` | Flat directory of showcase task recordings only (the sole visual input given to replica builders; `attempts/`, `rejected/`, and `pruned/` are excluded) |
| `oracle_generation/` | `montage-forge showcase sign` / `montage-forge heldout probe-states` | Dual-run original-site ground-truth snapshots with mandatory `_nv` visibility markers |
| `mech/ops.json`, `fields.json`, `tier_config.json` | Stage 0–4 | Driver op registry, field types, `present_norm` declarations, and comparator configuration |
| `exploration/cells_a3.json`, `exploration/controls.json`, `deps/dep_graph.json` | Stage 1 & Stage 2 | Feature cells, control verdicts, and dependency graph (inputs to downstream `ID_TABLE` / `REPLICA_VIEW` mapping) |
| `gate_pass_{1,1b,2,3}.json` & `judge_version.json` | `montage-forge gates *`, `montage-forge heldout freeze-stamp` | HMAC-signed gate passes and SHA provenance stamp for `comparators.py`, `judge.py`, `rules.py`, `units.py`, `present_norm.py`, and `readkit.py` |
| `logs/heldout/PREFLIGHT.md`, `logs/heldout/ACCEPTANCE.md`, `logs/heldout/CLOSEOUT.md`, `logs/heldout_quota_waiver.json` | `montage-forge heldout preflight`, `montage-forge heldout acceptance` | Acceptance report and structured waiver disclosures |
| `logs/showcase/judge_mask.json` *(optional)* | `montage-forge showcase judge-mask` | Optional showcase assertion skip/split mask (§2.5) |

---

## 11. Review & Self-Check Overrides (`tools/lib/review_override.py`) [Implemented]

Managed via `montage-forge review override add` / `montage-forge review override check` (see [POLICY.md](POLICY.md)).

### 11.1 LLM Task-Review Override

Files: `logs/showcase/llm_review_resolved.json` (showcase) and `logs/heldout_llm_review_resolved.json` (held-out), keyed `{task_id: entry}`:

```jsonc
{
  "S0010": {
    "kind": "override",
    "reason": "Verified on real device that width and height are independent; reviewer misread an unloaded frame",
    "by": "reviewer",
    "ts": "YYYY-MM-DD HH:MM:SS",
    "decision": "standards/POLICY.md",
    "evidence": [
      {"type": "real_device", "ref": "logs/showcase/override_evidence/S0010.json", "note": "..."}
    ],                                       // type in: real_device | receipt | driver | frames | oracle | decision_ref
    "task_sha": "<16-char sha matching heldout_llm_review.task_sha; invalidated if task changes>",
    "rule": "evidence_override" | "used_only_override",
    "cell": "<required for used_only_override: incidental cell exercised>",
    "src": "showcase" | "heldout",
    "version": "review_override/1.0"
  }
}
```

- Legacy entries (`{reason, by, ts}` without `kind`) remain accepted for `delete` / `gt_ok != "ok"` resolutions. Entries with `kind == "override"` must pass `review_override.validate` or the gate treats the task as unresolved.
- The review prompt `heldout_llm_review_prompt.txt` provides a `{LAYER_RULE}` placeholder (`heldout_llm_review.LAYER_RULES`) distinguishing held-out vs. showcase expectations; showcase payloads include `layer: "showcase"` and `target_gaps` (`task.target_gaps`).

### 11.2 Per-Assertion Judging Self-Check Override

Files: `logs/showcase/selfcheck_override.json` and `logs/heldout_selfcheck_override.json` (both read by `judge_selfcheck.scan`, `judge_mask.selfcheck`, and `rules.all_assert_issues` via `review_override.selfcheck_resolve`), keyed `{task_id: [entry, ...]}`:

```jsonc
{
  "S0011": [
    {
      "kind": "selfcheck_override",
      "test": "t2",
      "part": "logic",
      "idx": 1,
      "path": "current_date_header",            // Must match the current assertion at (test, part, idx)
      "why": ["date_unshiftable"],           // Self-check codes overridden; all other codes still block
      "reason": "... (>= 8 characters)",
      "decision": "standards/POLICY.md",
      "evidence": [{"type": "receipt", "ref": "..."}],
      "attest": ["value contains no seed date", "date is explicitly set by task steps"], // Required for date_unshiftable; rejected if expected value embeds a seed date
      "task_sha": "<required; invalidated if task changes>",
      "rule": "evidence_override",
      "src": "showcase",
      "by": "...",
      "ts": "...",
      "version": "review_override/1.0"
    }
  ]
}
```

- Only entries passing `review_override.validate_selfcheck` take effect. Active overrides move matching issues from blocking errors to `overridden` (with provenance), emit warnings during post-sign checks, and increment `judge_selfcheck.summary.overridden` in Gate 2 `info`. Overridden assertions continue to be scored normally (they are not masked out).
- CLI:
  - Add: `montage-forge review override add --scope selfcheck --src showcase|heldout --id <tid> --test <test> --part logic --idx <N> --why <code> --reason "..." --decision "..." --evidence <type>:<ref> [--attest "..."]`
  - Inspect: `montage-forge review override check --scope selfcheck`
