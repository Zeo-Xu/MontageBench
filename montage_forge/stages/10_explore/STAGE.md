# Stage 1: Exploration (`10_explore` — Crawl -> Feature Cells -> Probe)

> Based on exploration specifications **A2, A3, A4, A5, A6**. Gate conditions: [GATES.md — Gate 1](../../standards/GATES.md) · Policy: [POLICY.md](../../standards/POLICY.md).

## Inputs
- Stage 0 outputs: driver (`mech/`, `guest/`), `tier_config.json`, `fields.json`, `exploration/substrate_probe.md`.
- Application form profile in [profiles/README.md](../../profiles/README.md) (governs stop-crawl round caps and whether read/write tracing runs during crawling).

## Steps

### 1. Pre-Crawl Scoping & Hard Cap (Oversized Apps)
- **Pre-crawl scoping + hard cap (A2)**: Cluster pages by visible control signatures on page load (control type + normalized label; pages with unit Jaccard >= `0.85` count as alternate entry points to the same tool and only a representative page is clustered). Trial-crawl 1 page per cluster, plus ~10 multi-entry pairs for validation.
  - Estimated total **< 400 cells**: crawl the full site.
  - Estimated total **>= 400 cells**: select pages under the hard cap with a target of **270 cells**. Group pages by the site's own logical navigation/categories (falling back to URL prefixes or template clusters), allocate budget evenly across groups by cells already spent, and pick representative pages within each group (prioritizing uncovered page types, then higher control count and control-type diversity). Stop once the target of 270 is reached; record unselected pages as out-of-scope (`reason: cap`) and report page-type coverage (100% is not required; "at least 1 page per type" is a priority, not a hard floor). Preserving legacy shown pages (`--must`) applies only when continuing a legacy app.
- **Post-derivation cap**: If derived feature cells still exceed **300**, drop whole pages starting from the lowest-priority page (latest in pre-crawl selection order) until cell count <= `300`, marking dropped pages out-of-scope (`reason: cap_post_derive`). Never truncate inside a page automatically. If whole-page dropping cannot bring a single oversized page under 300 (common in single-page SaaS apps), derivation leaves it untouched and Gate 1 fails; the agent trims cells within the page during A3 review (see [GATES.md — Gate 1](../../standards/GATES.md)).
- **Unified hard cap**: **300 cells** across all app forms. For complex SaaS or native desktop apps with unconverged saturation and many stateful entities, request a maintainer exception (up to **500**, recorded as `cell_cap` in `gate_approvals`; values written inside the app directory are ignored).
- **Tool hubs (`tool_hub`)**: When pre-crawl scouting outputs `form_suggest: tool_hub`, confirm in `logs/PROGRESS.md`, set `tier_config.form = "tool_hub"`, and re-run planning (same 300 hard cap / 270 target; see [profiles/README.md](../../profiles/README.md)).

### 2. Full Crawl (A2 / A4)
- Crawl every in-scope page completely without deduplicating similar pages. Work through queued cells deterministically against your target environment.
- Start from the root / top-level entry points (anti-prior bias). For object-centric apps, every sidebar or top-level navigation item is a first-class frontier.
- **Read/write tracing during crawl**: Record cookies, `localStorage`, `sessionStorage`, `IndexedDB`, `fetch`/`XHR` write requests (and local file I/O for Electron), controlled by the form profile. Outputs feed Stage 2 as dependency candidates — never treated directly as verified dependencies.
- **Stop-crawl saturation rule** (canonical definition in [GATES.md — Gate 1](../../standards/GATES.md)): Stop when single-round newly discovered units are **< 2%** (minimum **2 rounds**, or **3 rounds** for SaaS). If still unsaturated at the profile round cap, mark `unsaturated` and escalate to a maintainer. In SaaS apps, if a round's new discoveries concentrate inside an unvisited view, register that view as its own page and crawl it separately.
- **Error-page detection**: Pre-crawl scoping and the crawler (`crawl_cell` / engine after navigation, before interaction) check every page with `tools/lib/error_page.py` — HTTP status >= `400`, or title / `h1` / short body (<= `3000` chars) matching 404 / "Not Found" / "Page not found" patterns (configurable via `tier_config.error_page`). Flagged pages are marked `error_page`, skipped without interaction, excluded from cell derivation (invalidating any earlier mis-crawled cells on that page), and excluded from pre-crawl scope. Fixing the driver's URL routing and re-crawling clears the flag automatically. Gate 1 lists flagged error pages as a warning so you can inspect driver URL construction / `goto`.
- **Right-click probing**: Disabled on web apps (including SaaS and Electron); enabled on native desktop crawlers (see profiles).
- Optional secondary sources: documentation (S2) and user forums (S3) per **A1**.

### 3. Derive Feature Cells (A3)
- Run `montage-forge explore cells`: each cell is `(page, control, value_class)`. Each menu item is one cell; multiple entry points to the same function merge; homogeneous dropdown options collapse into 1 value class (30 options is an advisory review threshold); free user data collapses into a single value class. Enforce the 300 hard cap (or maintainer-approved exception <= 500) by dropping lowest-priority whole pages (`cap_post_derive`), never truncating a page mid-way.
- **Fallback check** (`montage-forge explore fallback`): If any of **F1–F4** triggers (thresholds in [GATES.md — Gate 1](../../standards/GATES.md)), fall back to an agent-authored catalog.
- **Agent review**:
  - Add controls missed by crawling: canvas interactions, drag-and-drop, built-in driver ops, and submenus; remove clearly bogus cells.
  - Populate `op_controls` (`todo == 0`) and `page_alias` in `fields.json`.
  - If the catalog was hand-authored or edited, run naming lint and ensure `orphan == 0`.
  - **`page_alias` is mandatory for desktop and stateful apps** whose state-page names do not match crawled page names (see [SCHEMAS.md](../../standards/SCHEMAS.md)).

### 4. Control Probing: Verdict for Every Control (A5 / A6)
- Execute probes **one control at a time** (no batching, never merged into the crawler), clearing state and reloading between probes.
- Wait for page stability before reading (handled automatically by the shared readkit; see [JUDGING.md](../../standards/JUDGING.md)).
- Sign every receipt with driver signature, step signature, stepwise states, and field reader version (`montage-forge explore probe` stamps receipts via `lib/receipts.stamp`; see [SCHEMAS.md](../../standards/SCHEMAS.md)).
- Every in-scope control must reach one of four verdicts:
  1. `effective` (observable effect),
  2. `no_observable_effect` (no observable effect beyond its own display value — still usable in showcase tasks),
  3. `untestable` (requires structured reason code + machine-checked evidence),
  4. `probe_exhausted` (auto-assigned 2 hours after region saturation with no conclusion).
- Every waiver requires a signed receipt. `--allow-deferred` is disallowed.

### 5. Pass Gate 1
- Produce the feature-cell inventory and functional gaps **F** (one gap per in-scope feature cell).
- **Exclude out-of-scope leakage and shell-only cells from F** (`tools/lib/scope_filter.py`): Cells that only ever appear on out-of-scope pages (leaked via cross-page template merging or `*` cells, evaluated by pages where the same control family actually appeared during crawl/census) or whose sole observed effect is on shell/appearance fields (e.g., `heading`, `page` — held-out `shell U aux` set) are logged under `stats.excluded` (`out_of_scope_template`, `out_of_scope`, `no_substantive_effect`) and emit no F gap. Receipts probed on an out-of-scope template sibling do not credit effect fields to the cell (the cell still emits F, with `effect_fields` cleared).

## Commands

Run from the app workspace directory (`montage-forge` = `tools/bin/montage-forge`), in pipeline order:

| Action | Command | Output Artifacts |
|---|---|---|
| Gate A preflight | `montage-forge env preflight --stage explore [--live]` | Preflight report |
| Pre-crawl scoping (oversized apps only) | `montage-forge explore scope trial` -> trial crawl -> `montage-forge explore scope plan --trial-cells <json> [--must <shown_pages>]` | `exploration/scope_trial.json`, `exploration/precrawl_scope.json` |
| Crawl one cell | `montage-forge explore crawl-cell --app . --cell <cell_id> --backend <mod:factory> --budget <n>` | `exploration/runs/<cell>.jsonl`, `.meta.json` (each row includes `rw`) |
| Saturation check | `montage-forge explore saturation --write` (exit `0` saturated / `3` continue / `4` cap reached unsaturated) | `exploration/saturation.json`, `crawl_rounds.jsonl` |
| Aggregate R/W trace | `montage-forge explore rw-log` (for forms with tracing enabled) | `exploration/rw_log.json` |
| Derive feature cells | `montage-forge explore cells . --cells-out exploration/cells_a3.json --fields fields.json` | `exploration/cells_a3.json`, `fields.json` (`op_controls` suggestions) |
| Fallback check | `montage-forge explore fallback . --json exploration/cell_fallback.json` (exit `0` use derived / `3` manual catalog) | `exploration/cell_fallback.json` |
| Reconcile catalog | `montage-forge explore compare-catalog ...` | Comparison report |
| Probe one control | `montage-forge explore probe run --ctrl <id> --mech <mod:Cls> --endpoint <url> --act '<ops>' [--setup '<ops>']`; untestable: `montage-forge explore probe untestable --ctrl <id> --reason <enum> --tried '<check>'` | `exploration/probe_log/<ctrl_id>.json` (signed receipt) |
| Find reveal setup | `montage-forge explore reveal ...` (or pass `--reveal` to `probe run`) | Setup sequence for hidden controls |
| Conclude verdicts | `montage-forge explore conclude` (auto-marks controls still open 2h post-saturation as `probe_exhausted`) | `exploration/controls.json` |
| Gate 1 | `montage-forge gates gate1` | `gate_pass_1.json`, `exploration/gaps_F.json` |

See [tools/README.md](../../tools/README.md) and [SCHEMAS.md](../../standards/SCHEMAS.md) for full tool flags and schemas.

## Exit Gate
- [GATES.md — Gate 1 (Control Gate)](../../standards/GATES.md) -> `gate_pass_1.json`.
- Relevant policies: [POLICY.md](../../standards/POLICY.md) (untestable criteria and waiver evidence).

## Handoff Artifacts to Stage 2
- Feature-cell list (`exploration/cells_a3.json` or reviewed catalog) and functional gaps **F** (`exploration/gaps_F.json`).
- Writer operations list and read views list (including reload views).
- Crawl read/write trace log (`exploration/rw_log.json`) tagged with provenance for dependency candidate generation.
- Signed probe receipts in `exploration/probe_log/` and summarized verdicts in `exploration/controls.json`.
- Updated `fields.json` (`op_controls`, `page_alias`).

## Known Limitations
- Pre-crawl cell estimation has a heavy right tail; post-derivation `cap_post_derive` enforces the `<= 300` (or maintainer-approved exception) ceiling. Page-type coverage is a reported diagnostic rather than a 100% hard floor.
- Right-click probing is disabled for web, SaaS, and Electron apps (**A4**); SaaS context menus can only be discovered via explicit UI triggers or documentation and may be under-sampled.
- **A6** "effective" detection excludes direct write echo, page-identifier fields, and transient/clock fields; a control that only changes its own displayed value is recorded as `no_observable_effect` (and still enters showcase coverage).
