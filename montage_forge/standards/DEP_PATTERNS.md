# DEP_PATTERNS: Dependency Pattern Library Summary

> **Authoritative Reference**: [dep_patterns.json](dep_patterns.json) in this directory.
> This document provides a one-page summary and usage guide. For full pattern definitions—recognition signals, verification rules, and metadata—consult [dep_patterns.json](dep_patterns.json).

## 1. Core Definitions

### 1.1 What Counts as a Dependency
- Ask **whether the application stores or parses the data**, not merely whether data moves from A to B.
- Let A = any preceding action and B = any observable outcome. A dependency exists if and only if **performing A versus not performing A produces an observable difference in B**.

### 1.2 The 18 Dependency Categories (Category 16 Excluded)
Category IDs preserve numbering; Category 16 is excluded from the library.

| Category | Name | Patterns |
|---|---|---|
| 1 | Create / Edit Data → Appears in Another View | DP-01, DP-02 |
| 2 | Derived Statistics / Aggregations (includes script/formula → output) | DP-03, DP-04, DP-05 |
| 3 | Settings → Behavior Elsewhere (includes validation rules → other views) | DP-06, DP-07, DP-32 |
| 4 | Mode / Tab → Available Controls & Outcomes | DP-08, DP-09 |
| 5 | Referential Integrity (Rename / Delete Cascades) | DP-10, DP-11 |
| 6 | State Machine Transitions (Status / Archive / Trash / Lock / Favorite) | DP-12, DP-13 |
| 7 | Variable / Template Substitution | DP-14, DP-15 |
| 8 | History / Recents / Undo Stack | DP-16, DP-17 |
| 9 | Sort / Filter / View State Persistence | DP-18, DP-19 |
| 10 | Import / Export & App-Maintained Copies | DP-21 (round-trip), DP-31 (synchronized copy) |
| 11 | Search Indexing (read view enters the newly written query, or searches the old value after deletion; wait for index lag per wait-stable R2) | DP-22 |
| 12 | Time-Dependent Behavior | DP-23, DP-24 |
| 13 | Version Control | DP-25 |
| 14 | Multi-Object Accumulation | DP-26 |
| 15 | Persistence (Reload / Reopen) | DP-27 |
| 17 | Selection / Focus → Target of Subsequent Actions | DP-28 |
| 18 | Session / Workspace / Account State → Visible Data (sparse evidence) | DP-29 |
| 19 | Events → Notifications / Reminders / Badges | DP-30 |

- Category 16 ("In-page parameter / control → output on the same page", i.e. form coupling) is kept as reference material only; it is not included in the pattern library and does not generate dependency gaps.
- `DP-20` is deprecated (ID reserved).

### 1.3 Seven Orthogonal Dimensions
1. **Distance**
2. **Chain Length** (hops performed solely via clipboard copy-paste do not count)
3. **Multi-Entity**
4. **History / Order**
5. **Conditional Interaction**
6. **State Machine**
7. **Cross-View Consistency**

Dimensions 1, 2, 6, and 7 can be labeled automatically. Dimension 3 is prone to under-detection automatically—use an entity-identity probe. Dimension 4 uses an order-swap probe. Dimension 5 uses a two-factor (`condition × write`) probe.

### 1.4 Three Depth Levels

| Depth | Definition | Coverage Requirement |
|---|---|---|
| **Deep** | Read side is in another view / page / window / tool; or read happens after leaving, reloading, reopening, or restarting (including returning to the same view) | Full equivalence-class coverage |
| **Medium** | Same page, read side is in a different component (e.g., typing in an editor → word count in the status bar) | Full equivalence-class coverage |
| **Shallow** | Within the same component | Does not generate dependency gaps; covered by single-feature tasks |

## 2. Out of Scope
Multi-user collaboration, cross-device sync, external integrations (third-party services, remote repositories, external accounts, public network APIs), and paid-tier features.

## 3. Non-Dependencies (NP-01..06)
Non-dependencies are excluded from the dependency graph, do not generate `D` gaps, and are not used as sources for multi-feature / held-out dependency tasks. They apply to all application forms. Tag and remove them with their `NP` code before graph construction while retaining the evidence in the ledger.

| ID | Case | How to Cover |
|---|---|---|
| **NP-01** | Plain copy → paste into another tool or another location in the same app where the app does not track provenance | Cover Copy as a single-feature cell (assert clipboard contents via sentinel); cover post-paste processing as B's single feature |
| **NP-02** | Special parsing performed at paste time (e.g., splitting multiline paste into subtasks) | Cover as B's "paste handling" single feature |
| **NP-03** | Direct in-app value forwarding (e.g., color picker output filling the next input, "Use as input") | In-page coupling: medium depth if read side is another component on the same page (full equivalence-class coverage); shallow if within the same component |
| **NP-04** | Cross-tool file transfer (A exports a file; B imports and parses it without restoring A's state) | Cover A's export and B's import separately as single features |
| **NP-05** | One-way export → file (never re-imported) | Cover as the export feature's single-feature task, asserting file contents |
| **NP-06** | Ephemeral UI state: opening/closing menus, popovers, panels, or dropdowns; hover, focus, scroll, selection highlight, toast; same-page diff appears only in the overlay or UI chrome itself | Cover the open action as that control's single feature; automatically filtered before graph construction by `tools/deps/ui_diff.py`. **Exceptions retained as real dependencies**: overlays displaying values saved by another write action, or UI state persisting across reload/reopen (Category 9) |

- **Still deep dependencies**: app-maintained synchronized copies that track source linkage (`DP-31`), and export → re-import round-trips that restore original state (`DP-21`).
- A clipboard manager that stores copied items into its own history is persisting data (`DP-17`) and is **not** filtered as `NP-01`.

## 4. How to Use the Pattern Library
- **Discover first, consult second**: Always discover dependencies empirically via `write × read-view` combinations, footprints, and data-flow tracing first. Do **not** consult the pattern library during initial discovery.
- Once discovery finishes, use the library for **three purposes only**:
  1. **Labeling**: Assign category and pattern IDs to discovered edges. Edges that do not match an existing pattern are tagged as `"new_pattern"` and kept—never discarded.
  2. **Gap-checking**: For patterns whose recognition signals appeared in the app without a matching edge, run targeted probes (at most 2 probes per pattern per app; total gap-check Forge VM time ≤ 10% of discovery time).
  3. **Task templates**: Reference setup templates, task templates, generalization strategies, and common pitfalls when authoring dependency showcase tasks and held-out tasks.
- **Prohibited uses**:
  - Never delete or downgrade an empirically verified dependency because it is absent from the library.
  - Never add a dependency without live-machine verification (pattern matches only trigger probes).
  - Never treat pattern counts as quotas, ratios, or mandatory coverage targets.
  - Never use an app-form profile to skip gap-checking or declare a category "should not exist."
- **Monitoring**: Track the fraction of edges found *only* via pattern gap-checking. A high fraction indicates gaps in upstream discovery—fix the crawler, tracer, or footprint logic rather than relying on the library.
- **Versioning**: Record the pattern library version on every labeled edge. Adding or splitting patterns increments the minor version; changing category semantics increments the major version. Rule expansions apply only to new apps.

## 5. Relation to Verification Signing
The differential signing protocol runs 1 pass with action A and 1 pass without action A; if no difference is observed, it concludes `no_dep` immediately; if a difference is observed, it runs 1 confirming pass with action A. Baselines are shared across candidates, and each read view runs 2 initial passes to detect randomness. See [stages/20_deps/STAGE.md](../stages/20_deps/STAGE.md) Step 4 and [standards/POLICY.md](POLICY.md).
