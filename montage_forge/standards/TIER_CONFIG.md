# TIER_CONFIG: `tier_config.json` Reference

> Every app workspace owns a `<app>/tier_config.json`. All MontageForge tools read configuration from this file rather than hardcoding per-app constants.
> Field-level declarations will progressively unify with `fields.json` (see [SCHEMAS.md](SCHEMAS.md)); until fully migrated, declare judging fields here as documented below.

## 1. Required / Stage 0 Bootstrap Keys

| Key | Default | Description |
|---|---|---|
| `heldout_enabled` | **Required:** `true` | Enables the full Held-Out pipeline and gates |
| `record_screen` | `[1280, 800]` | Recording and replay client-area dimensions; both `.mp4` frames and `states[0]._env.screen` must match |
| `reload_op` | `{"op": "reload"}` | Reload operation implemented in `mech/ops.json` (required for reload-persistence dependencies and persistence tasks) |
| `lifecycle_ops` | Same-named `undo` / `redo` / `reload` ops | Mapping of lifecycle actions to driver ops |
| `page_field` | `"page"` | Snapshot field identifying the current page/view |
| `today_field` / `relative_date_fields` | `"todayStr"` / — | Clock-derived fields shifted relative to evaluation date; if inapplicable, document why in `config_na` |
| `nonvisible_fields` | `[]` | Fields invisible to the user (including aria/title/hover-only strings); forbidden in scored assertions |
| `field_class` | **Required** | `{root_field: "logic" \| "presentation"}`. Wildcard keys (e.g., `in__*`) are recognized by `scope_filter` and `judge_mask`, whereas held-out `rules` requires exact keys—run `montage-forge lib field-class-expand --write` to expand wildcards into exact keys. `_signoff` is signed by a non-author reviewer |
| `config_na` | `{}` | `{key: rationale (>= 8 chars)}`: documents why a standard key is genuinely inapplicable for this app |
| `random_fields` | — | Non-deterministic/random fields (also auto-detected when two original-site runs differ); judged with structural assertion pairs |

## 2. Judging Field Declarations (Controls W5–W10; Omission Is Stricter)

| Key | Description |
|---|---|
| `field_cmp` | `{field or "field@page": "exact" \| "text" \| "ws" \| "num"}`: maps comparator names into the unified comparator registry (retired loose comparators `ws_insensitive`, `token_contains`, `drop_extra_keys`, `list_drop_items` are disabled) |
| `field_decl` | Native field registry (highest priority): `cmp`, `channel` (`V`/`S`/`L`/`C`/`D`/`Y`/`U`/`P`), `unit_label` (W5), `name_text` (W6), `precision_sensitive` (disables W7), `indent_tab_width` (W8), `empty_select` (W9), `paragraphs` (W10), `delimited`, `zero_width_semantic` (disables W3 zero-width stripping), `icon_glyphs` |
| `heldout_setting_fields` | Root fields representing settings (shared by H2 setting-readback, H3, and `split_struct`) |
| `struct_split` / `struct_split_list_paths` / `struct_split_dict_paths` | Whole-structure assertion scoping: assert only touched keys/items; registers set-semantic lists and non-setting whole dicts |
| `aux_justification` | Rationale when a visible field modified by the task genuinely must remain `aux`; flagged for human reviewer inspection (Preflight ⑧) |
| `present_norm` | **Presentation normalization tier**: `{field_root: "none" \| {"tier": ...}}`. Four tiers: `none` (default, strict comparison), `separator_ws_insensitive` (normalizes whitespace **only** around declared `separators`, which is required), `ws_insensitive` (strips **all** whitespace; requires `why` + `attest`), `casefold` (requires `why`). **Authoritative source is `fields.json`**; mirrored here so downstream judging reads it from the frozen bundle. **If declared in both files, they must match verbatim or tooling raises an error.** Never enable `ws_insensitive` globally across text fields—it collapses semantically distinct strings like `New York` and `NewYork` (see [POLICY.md](POLICY.md)). Omitting this key defaults all fields to `none` |
| `present_norm_enforce` | Default `false` (`montage-forge env init` sets `true` for new apps). Enforces that judging only reads declared tiers rather than adding ad-hoc normalizations: if a normalize rule relaxes an undeclared field, `false` logs a `present_norm` line in `rule_report` whereas `true` fails as `fatal`. Exceptions carrying an approved `decision` log as `exception` without fataling, but the tier must still be written back into `fields.json` |

## 3. Held-Out Authoring Keys (Read When `heldout_enabled: true`)

| Key | Default | Description |
|---|---|---|
| `heldout_probe_class` | `"ruling"` | Respects re-probe reclassifications in the showcase ledger (`conclusion_history` citing a valid policy doc with non-`effect` verdict downgrades an effect cell to `untestable/probe_ruling`); `"off"` ignores reclassifications. Per-cell overrides in `gate_approvals` (`heldout_cell_class`) always take effect |
| `heldout_full_ops` | `["eq", "set_eq", "in"]` | Candidate operators for substantive assertions |
| `heldout_storage_fields` / `heldout_side_effect_fields` | Inferred / `[]` | H4 storage and side-effect fields (report-only) |
| `heldout_field_families` | `{}` | Manual H1 field-family mapping (overrides built-in heuristics) |
| `heldout_render_families` / `h1_extra_families` | 5 built-in families / — | Render families included in H1 ratio checks; optional app-specific extra families (e.g., dialogs) |
| `heldout_stub_calib` | `true` | Naive-stub calibration gate; set `false` only with maintainer approval |
| `count_content_lint` / `count_fields` / `count_content_scope` | `true` / default rules / `"task"` | Count-assertion content-pairing rule (shared by showcase & held-out; [JUDGING.md §8](JUDGING.md#8-single-task-standard-shared-by-showcase--held-out)). `count_content_lint`: `false` disables, `"report"` / `"enforce"` sets mode explicitly (default enforces on new workspaces and reports on frozen/legacy bundles). `count_fields`: list of `{"field": "itemCount", "shape": "int_line" \| "frac_line" \| {"match": regex}, "content": ["items"], "what": "item count", "owner": {"count": "title", "content": "current"}}` or shorthand `{"<count_field>": [content_fields]}` (`[]` = no count fields); falls back to state model `readers.<id>.count_of`, then built-in heuristics. `count_content_scope`: `"task"` (same task), `"read"` (same read step), or `"strict"` (same `at`) |
| `heldout_scope_filter` | Enabled when `form == "tool_hub"` and `exploration/precrawl_scope.json` exists | Restricts held-out denominators and tasks to in-scope pages; set `false` only with maintainer approval |
| `heldout_tstate_receipt` | `true` | Deep-dependency T-tasks copy write/read segments directly from representative edge signing receipts, automatically remapping `logic_spec` step indices when steps are inserted, moved, or dropped |
| `heldout_tstate_locked_args` / `heldout_tstate_data_args` | None | `{op: [arg_keys]}`: forces parameters to be treated as locked control identity (copied verbatim from receipt) or replaceable data values when copying receipts, overriding catalog kind inference |
| `heldout_display_rules` | `{"enable": true, "kinds": ["date", "number", "seq"], "scope": "template", "ignore_fields": [], "block": false}` | Preflight ⑬ undemonstrated display-rule check. `scope`: `"template"` (path template replacing indices/coords with `*`) or `"root"` (root field only); `ignore_fields`: root fields or path globs to skip (document rationale); `block: true` blocks new/revised tasks (default is warning-only) |
| `prerun.runner` | — | Optional replay command template for Stage 4 prerun diagnostic (`{app} {plan} {out} {replica}`) |

## 4. Feature & Guardrail Flags

| Key | Default | Description |
|---|---|---|
| `heldout_precheck_d2` | `true` | Enables offline prompt-leakage precheck (blocks tasks relying solely on static strings present in ≥ 90% of live receipts on that page) |
| `heldout_precheck_weak_assert` | `true` | Offline weak-assertion precheck: blocks tasks whose assertions all target input controls themselves, literal inputs, or input-invariant values |
| `heldout_mech_assert_filter` | `true` | Strips echo, static, and input-form mirror fields from mechanically generated tasks |
| `presentation_changed_keep` | `true` | Prevents downgrading `presentation` fields to `not_null` when the field was modified by the task's steps |
| `error_page` | See description | Error-page classifier (`tools/lib/error_page.py`): `enabled`, `status_min` (`400`), `title_re`, `body_re`, `extra_re`, `body_max_chars` (`3000`), `allow_pages`. Matched pages are tagged `error_page`, emit no cells, and appear as Gate 1 warnings |
| `wait_stable.enabled` | `true` | Master switch for pre-read stability waiting |
| `wait_stable.timed_writers` | — | Registry of timed writers and their durations; triggers a `+20%` delay re-read before declaring `no_dep` (Rule 2). **Required for new apps** (or document absence in `config_na`) |
| `wait_stable.batch` | `"tail+escalate"` | Batch-replay mode: runs stability check on the terminal state and escalates to step-by-step replay if the tail state is still changing |
| `wait_stable.driver_settled_ops` | — | Ops whose driver implementation already performs an equivalent settle wait (avoids double waiting) |
| `deps_cfg.ui_diff.location_token_strict` | `true` when `form == "tool_hub"` | When a written value appears in a new location token, counts as same-page only if a segment of the old location was replaced by or augmented with the written value; full page swaps classify as `NP-nav` |
| `showcase.reader_page_alias` | Unset | Maps custom business read views (e.g., `view:Primary`) to snapshot `page_field` values: `{"view:*": "main", "view:Detail": "detail"}` (keys support wildcards; values may be lists). Optional: coverage resolution (`showcase/sc_common.CovCtx`) also infers mappings automatically from `deps/read_views.json` and post-navigation snapshots |
| `showcase.prune` | `{"gate": "auto", "ratio": 1.3}` | Pre-freeze minimal-cover showcase video gate (`montage-forge showcase prune` → verified by `montage-forge showcase seal`): blocks if frozen showcase videos exceed `lower_bound * ratio` or if the prune report is stale. `gate: "auto"` enforces only before a first `PASS` `gate_pass_3.json`; `true` / `false` forces on/off. Adjusting `ratio` or disabling requires maintainer approval |
| `showcase.frames_dead_zone_ok` | Unset | Per-op dead-zone exception in `frames_check`: `{"ops": ["<op>" or "<op>:<ident>"], "max_dead_s": 40, "decision": "standards/POLICY.md", "require_dt_cover": false}`. Waives a dead zone only when the op matches, dead duration ≤ `max_dead_s`, decision passes validation, and `logs/op_timing.jsonl` records that task+op (`tree >= 1`; if `require_dt_cover: true`, also requires `dt >= dead_s - 2 * slack`). Waived cases log to `warn` and `dead_zone_waived` |
| `showcase.reveal` | On for `toolsite` / `single_webapp`; off otherwise (**always off once Gate 3 has passed**) | Automatically scrolls off-screen asserted targets into the viewport before snapshot capture during showcase probe & recording passes (`true`/`false` or `{"on": ..., "margin": 24, "dwell_s": 1.2}`), dwelling ≥ 1 s and verifying DOM visibility/non-occlusion. Writes `_revealed` to the snapshot and `reveal` to `og`; elements still invisible after scrolling are marked `_nv` for Preflight ⑨. Requires driver locators (`REVEAL_LOCATORS` / `reveal_locate_js`; UIA: `reveal_node` / `reveal_host_rect` / `_reveal_wheel`) |
| `showcase.writer_alt_cross_page_guard` | `false` (`montage-forge env init` sets `true` for new apps) | Applies the `page_ok` cross-page guard to D-side single-page writer fallback so a writer registered on page A does not fall back to an unrelated page B. Note that when `len(seen) == 1`, setting `true` effectively disables D-side single-page fallback; legacy workspaces keep `false` unless explicitly changed by a maintainer |
| `nondeterministic_readers` | `[]` (`montage-forge env init` writes `[]` explicitly) | Registry of site-side non-deterministic read views: `[{"reader": "search" or "search@reload", "kind": "index_lag\|async_refresh\|external\|other", "evidence": "logs/xxx.json", "path_roots": ["tree"], "note": ""}]`. Causes `montage-forge heldout review` to deterministically `FAIL` tasks whose assertions land on a registered reader and direct authors to an equivalent deterministic local reader. **Three strict rules**: (1) `evidence` is required and the file must exist on disk; (2) **wildcards are forbidden** (bare page name covers all views of that page; `@` strings require exact match); (3) malformed entries cause `exit 2` instead of being silently ignored. See [POLICY.md](POLICY.md) |
| `reader_scope_lint` | `"report"` (`montage-forge env init` sets `"blocking"` for new apps) | Reach-scope static lint (`montage-forge env reader-lint --app .`) checking `mech/*_snap.py` / `SNAP_JS` for five violations of reach-read semantics: **R1** viewport filtering (`inView` gating collection), **R2** detached-clone text extraction (loses CSS visibility, leaking hidden content into GT), **R3** single-source visibility flagging (marks visible content invisible on fallback-reader paths), **R4** container-only text reads (misses visible overlays mounted outside the container), **R5** leaking implementation attributes (`className` / `data-*`) into values. `"report"` exits 0; `"blocking"` exits 2 on `high` findings; `"off"` disables. Complement with dynamic fixture probe `montage-forge env reader-probe --app .` (`tools/runtime/reader_scope_fixture.html`) in Stage 0 |

## 5. Dependency Stage `deps_cfg` (Per-Key Overrides of `profiles/forms.json`)

| Key | Default | Description |
|---|---|---|
| `deps_cfg.combo_view_cap` | `3` for `toolsite` / `single_webapp`; `null` (uncapped) otherwise | Pairs each write op with at most the top `N` read views ranked by footprint overlap. Retains 1 reload/reopen view per reader family, preserves already-decided candidates, keeps at least 1 candidate per read view, and logs skipped pairs to `deps/cap_skipped.jsonl` |
| `deps_cfg.derived_writer_merge` | `true` | Merges controls on derived pages (`page@opened`, `@selected`, `@view`, excluding `@reload` / `@restart`) with their base page into one writer group (`op`/`unit` granularity uses base page; `none` granularity merges candidates sharing base writer + explicitly declared reader family + distance + read side under `granularity: "derived_page"`, signing 1 representative). Signed verdicts carry over (`carry_report.changed` must be 0). Set `false` to disable or `{"states": ["opened", ...]}` to restrict states |
| `deps_cfg.reader_families` | Auto | `{family_name: [read_views...]}` manual reader-family grouping (overrides auto-clustering); `false` disables grouping (one family per read view) |
| `deps_cfg.scale` | See `tools/deps/scale.py` `DEFAULTS` | Tunables: `family_jaccard` (`0.8`), `attr_ubiquitous` (`0.4`), `shallow_sample` (`2`), `shallow_match` (`"writer"`), `entity_filter` (`true`, C-rule), `reload_spot_every` (`10`), `trip_sec` (`45`), `runs_per_cand` (`2.6`), `vms` (`1`). **Hard gate thresholds** (`max_hours: 2`, `health_attach_min: 0.5`, `health_ratio_max: 0.8`, `health_min_classes: 30`) and `reload_dedup` (default off) **cannot be relaxed in `tier_config.json`**—exceptions require maintainer registration in `gate_approvals` |
| `deps_mode` | Unset (**auto-trial**) | **Top-level key.** When unset, `montage-forge deps classes` automatically runs holdout validation (`k=2` representatives, accuracy ≥ 94%, predictable samples ≥ 60): passes → enables factorized two-stage signing; fails → class-by-class signing; insufficient samples → cold-start (`montage-forge deps sign --coldstart`). Result is logged to `deps/deps_mode_auto.json`. Set `"factorized"` explicitly (still requires holdout validation to pass) or `"class"` to force class-by-class signing |
| `deps_cfg.setup_selfcheck` | `true` | Pre-signing setup verification: if the object referenced by the write step is absent from the post-setup baseline snapshot or setup/reset errors, classifies as `setup_incomplete` (`probe_error`) and skips the write pass. Set `false` to disable or pass a dict with `name_args`, `target_args`, `away_ops_re` |
| `deps_cfg.breaker` | `true` | Signing error-rate circuit breaker (`montage-forge deps breaker`; thresholds hardcoded: `> 20%`, sample `>= 10`, window `20`). Accepts only `{"enabled": false}` with maintainer approval |
| `deps_cfg.ui_diff` | See `tools/deps/ui_diff.py` | Controls classification of diffs confined to UI/page/nav/account fields: `enabled`, `ui_fields`, `nav_fields`, `location_fields` (default `location`/`url`/`route`), `account_fields` (default `sidebar`), `persist_fields_re`, `account_state` (`true`/`false`; defaults to `true` only when `form == "saas"`), `write_check`, `value_ops_re`, `settings_re`, `data_label_re`, `nav_writer_ops_re`, `account_writer_check` |
| `deps_cfg.factorize` | — | Accepts only `draws` (holdout resample count, default `200`) and `seed`. Hard parameters (`k=2`, spot-check `1/10`, thresholds `94%` / `90%`, minimum samples) cannot be overridden in `tier_config.json` |
| `deps_cfg.statemodel` | By form (`profiles/forms.json`: on for `native`, `electron`, `web_local`; off otherwise) | Enables integrating `deps/statemodel.json` into factorized signing (`true`/`false`; no-op if `statemodel.json` is absent). Cap limits (5 groups/app, 2 probes/pattern) are hardcoded |
| `deps_cfg.sign_mode` | `"single"` | `"multi_read"` executes one write per writer group and reads all target read views in fixed order (falling back to single-signing wherever baseline reads disagree). CLI `montage-forge deps sign --mode` takes precedence. Experimental: validate with `montage-forge deps mr-trial` before production use |
| `deps_cfg.np06` | See `tools/deps/ui_diff.py` | Extends transient-UI (`NP-06`) op/field patterns (`ops_re`, `ui_fields_re`) or sets `enabled: false` |
| `deps_cfg.star_pages` | — | Pages hosting `*` dynamic controls (controls appearing only after adding a row/item), paired with setup sequences |

Scale-budget thresholds (unresolved pending classes > cell count, or estimated hours > 2 h) **cannot be waived in `tier_config.json`**; exceptions must be registered by a maintainer in `gate_approvals` (`sign_budget`; see [GATES.md Gate 1b](GATES.md#gate-1b-dependency-gate)).

## 6. Minimal Fill Order for a New App
1. **Stage 0 (`00_env`)**: Fill all §1 keys plus initial `nonvisible_fields`, `field_class`, `wait_stable.timed_writers`, `nondeterministic_readers: []`, `reader_scope_lint: "blocking"`, and `present_norm_enforce: true`.
2. **After Stage 1 (`10_explore`)**: Populate §2 judging field declarations (`field_decl`, `present_norm`, `heldout_setting_fields`) from real snapshots.
3. **Before Stage 3 (`30_showcase`)**: Configure showcase options (`showcase.reveal`, `showcase.reader_page_alias`, `showcase.prune`, etc.) as needed.
4. **Stage 4 kickoff (`40_heldout`)**: Configure §3 keys and document field classification rationale in `logs/heldout/FIELD_LABELS.md`.

## 7. Deprecated Keys (Do Not Use in New Apps)
- `nav_policy`: always `"none"` (do not author navigation-only tasks or record navigation videos).
- Legacy held-out quota keys (`heldout_quota`, `heldout_point_min`, `heldout_min_tasks`, `heldout_chain_ratio`, etc.): replaced by the Held-Out gap ledger.
