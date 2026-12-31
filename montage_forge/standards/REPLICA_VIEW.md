# Driver-First 7-Column Replica View and Delivery Isolation Standard (`REPLICA_VIEW.md`)

> Covers driver consumption and container closure, closed role vocabulary, description quote rules, dual-ID canonical keys, two-branch `VIEW_DROP` handling, taskbook template, and delivery whitelist.
>
> Related standards: [IDLOC_STANDARD.md](IDLOC_STANDARD.md) · [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) · [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md)

---

## 1. Core Principle: Driver Consumption Closure + Verify Facts First

The replica view has one job: **let the replica builder assign accurate logical IDs to every visible element used by the frozen driver, using only the 7-column `REPLICA_VIEW.tsv` and the delivered showcase recordings `demos/*.mp4`.**

### 1.1 Exact View Coverage (Single Source of Truth & Set Formula)
`montage-forge view build` computes the public `REPLICA_VIEW.tsv` with these exact set formulas. This prevents deleting live IDs by mistake and prevents orphan or broken container links:

1. `Base_Visible = IDs(Locked_Consumed_Callsites \ DEAD_PATHS(a)_Callsites) ∪ DEAD_PATHS(b,c)_IDs ∪ demo_only_IDs ∪ tab_stop_IDs`
   - **Subtract `DEAD_PATHS(a)` per callsite**: exclude an ID only if every locked callsite for it falls into category `a` (statically unreachable across all task parameters in the app). If the same ID is used in another live branch or in `demo_only`, keep it.
   - **`demo_only`**: visible controls operated in showcase recordings `demos/*.mp4` within Stage 3 scope (not excluded by `precrawl_scope.json`), even if held-out tasks do not directly hit them.
   - **`tab_stop`**: Tab-focus controls that are **visible in the delivered `demos/*.mp4`** (each must have a valid `demo_ref`). If a held-out task is blocked because Tab enters an undemonstrated page or modal, handle the preceding navigation trigger with an `action_impacted` `VIEW_DROP` rather than listing an unsourced `tab_stop`.
2. `Retained_Core = Base_Visible \ (role=system_IDs ∪ UNJUDGED_view_drop_IDs)` (excludes `<PREFIX>-S###` system-channel items and absent IDs logged with `source_kind=view_drop`).
3. `Final_View = Retained_Core ∪ Ancestor_Containers(Retained_Core)`: recursively compute the transitive closure of `container_id` ancestors over `Retained_Core` (pointing to a `[i]` group row is allowed), while automatically pruning orphan containers left behind by `VIEW_DROP`. **If any retained row's ancestor container is in `UNJUDGED_view_drop_IDs`, `montage-forge view build` fails with a blocking error** (preventing broken references to removed containers).

> Original-app node facts for `demo_only`, `tab_stop`, `origin=container` ancestors not directly called by drivers, and `DEAD_PATHS(b)` candidates are collected by **`montage-forge drive probe-ids`** into `view/inventory_probe.json` (initial probe in 5A; idempotent per-ID merge additions in 5B). This guarantees 5C closes 100% offline.

### 1.2 Closed 7 Columns, One-Way File Flow, and Cell State Machine
- The public deliverable `taskbook/id_kit/REPLICA_VIEW.tsv` is strictly fixed to **7 columns**. Never add evidence or notes columns.
- The internal evidence sidecar `view/VIEW_EVIDENCE.json` binds the final `view_sha256` and source-file SHA256 hashes. Each cell status must be one of `candidate`, `verified`, `conflict`, or `unknown`. **Only rows where every cell is `verified` may be delivered.**
- **One-way file flow (prevents dual-file drift and status deadlocks)**:
  1. `montage-forge view build` -> idempotently generates or updates the working draft **`view/REPLICA_VIEW.candidate.tsv`** and `view/VIEW_EVIDENCE.json` (keeps existing `verified` cells; marks new or changed cells `candidate`; marks source mismatches `conflict`; marks missing evidence `unknown`).
  2. Agents and humans **only edit `view/REPLICA_VIEW.candidate.tsv`**. Never edit `taskbook/id_kit/REPLICA_VIEW.tsv` or `view/VIEW_EVIDENCE.json` directly (inspect `view/VIEW_EVIDENCE.json` read-only to see which cells are marked `conflict` or `unknown`, then fix those cells in `view/REPLICA_VIEW.candidate.tsv`).
  3. Run **`montage-forge view sync-evidence --approve-reviewed`** (add `--allow-shrink` only when intentional `VIEW_DROP` removals shrink the published row count by more than 20%): validates every cell (requiring a non-empty `description` whenever `visible_name` is empty, valid acyclic `container_id` links, and matching source evidence), promotes reviewed cells from `candidate` to `verified` (clearing resolved `conflict`/`unknown` cells and blocking promotion if validation fails), applies a size circuit-breaker, **atomically publishes** to `taskbook/id_kit/REPLICA_VIEW.tsv`, and updates `view/VIEW_EVIDENCE.json` and `view_sha256`.

### 1.3 Three-Question Filter (Prevent Behavior Spoilers and Inflated Scores)
For each piece of information you plan to put in the view or taskbook, ask these three questions in order (judged by what a faithful replica truly needs):

1. Could a replica built faithfully from the demos still assign the right ID without this detail? (No -> keep in identity description; Yes -> go to Q2.)
2. Is this a general observation rule shared across all apps (ARIA semantics, standard input/keyboard navigation, multi-ID encoding, viewport/locale baseline)? (Yes -> put in `GIVEN_TASK.md` general terms; No -> go to Q3.)
3. Does it describe behavior, value formatting, how an item is tested, or how the driver reads it? (Yes -> **strictly forbidden**.)

---

## 2. Closed 7-Column Schema, Role Vocabulary, and `desc_check` Quote Rule

Fixed TSV header: `id | role | visible_name | description | repeat | container_id | demo_ref`

### 2.1 Column Definitions and Blocking Rules

| Column | Authoritative Value Rule | Hard Blocks (`montage-forge view contract` / `montage-forge view audit`) |
|---|---|---|
| **`id`** | `<PREFIX>-<4 digits>` (`[A-Z0-9_-]` only, no whitespace). Page-scoped first and reused across tasks; never encode task IDs, assertions, or values. | Duplicate ID; wrong prefix; assigning different IDs to the same object on the same page without justification. |
| **`role`** | Public normalized role from the **§2.2 closed `ROLES` vocabulary** (from the locked `idloc` version). Supports deduplicated role sets (`role1 / role2`) and honest visual fallback typing when native AX is missing (see §4.2). | Invented role outside `ROLES`; empty role; unresolved conflict; labeling a container as a control; faking AX readings. |
| **`visible_name`** | Exact stable text visibly rendered by the element **itself** on screen. Leave empty if there is no stable visible text, and identify the element using `description` and `container_id`. | Hidden `aria-label` or `title`; CSS classes; internal field names; user input or output samples; nearby labels leaking into `visible_name`. |
| **`description`** | When non-empty, use the 3-part format `Location: ...; Appearance: ...; Boundary: ...` (with optional `excluding "..."` for nearby non-self labels), **strictly following §2.3**. Leave empty only when `role + visible_name + container_id` is proven unique on the relevant page with a clear boundary. | Behavior or spoiler phrasing (`"after clicking"`, `"used to assert"`, `"ground truth"`, `"data-testid"`, `"AutomationId"`, `"step size"`, `"persists after reload"`, usage rules, value formats, focus behavior, test params, or internal terms); ordinal/index phrasing (`"2nd"`, `"second item"`, `"item #2"`, `"by index"`, `"nth"`); redundant container phrase (`"inside <container_id>"` / `"in <container_id>"` when `container_id` is already filled); violating the §2.3 quote rule. |
| **`repeat`** | `1` (at most one target in the relevant state) or `[i]` (an intentionally defined group of sibling items sharing one group ID). | Letting a broken multi-match locator pass as `[i]`; passing off the first N items or a fixed count as a full group. |
| **`container_id`** | Fill only when identity truly depends on a container **and** a strict node ancestor relationship exists on screen; otherwise leave empty. **No implicit parent-container contracts**: whenever a driver scopes a singleton (`repeat=1`) ID with `within=PARENT`, `PARENT` must appear in that ID's `container_id` ancestor chain so `REPLICA_VIEW.tsv` explicitly discloses the required nesting (enforced statically by `montage-forge drive da` rule `R3-within`). | Container missing from the delivered table; pointing to a dropped or system ID; self-reference or cycle; assuming parent-child from visual overlap alone; writing a same-element group ID as `container_id`; undeclared `within=` nesting in drivers. |
| **`demo_ref`** | Format `<demo_id>@<t>s` or `<demo_id>@<t1>–<t2>s` (`<demo_id>` must exactly match `demos/<demo_id>.mp4`, `0 ≤ t ≤ duration_s`, range separator must be an en-dash `–`). | Filename missing from delivered `demos/`; timestamp out of bounds; dropping disambiguating parameters (`form`/`field`/`control`/`n`); mixing timestamps from different recordings; using held-out timestamps as showcase demos. |

### 2.2 Closed Role Vocabulary (`ROLES`)
The public `role` column may only use values from this closed vocabulary (kept strictly in sync with normalized `idloc` roles and `montage-forge view contract`):

- **Standard ARIA interactive and container roles**: `button`, `link`, `textbox`, `searchbox`, `checkbox`, `radio`, `switch`, `combobox`, `listbox`, `option`, `menuitem`, `menuitemcheckbox`, `menuitemradio`, `tab`, `tablist`, `tabpanel`, `tree`, `treeitem`, `grid`, `gridcell`, `row`, `columnheader`, `rowheader`, `table`, `cell`, `slider`, `spinbutton`, `progressbar`, `dialog`, `alertdialog`, `alert`, `status`, `menu`, `menubar`, `toolbar`, `navigation`, `main`, `region`, `form`, `group`, `list`, `listitem`, `heading`, `img`, `tooltip`, `separator`, `scrollbar`, `document`, `application`.
- **Desktop / canvas extension roles (4)**: `canvas`, `window`, `statusbar`, `titlebar`.

### 2.3 Description Quote Rule (`desc_check` Machine Invariant)
Machines verify self-rendered text directly from `description`. To avoid confusing nearby labels or titles with the element's own text:

- **Rule**: Double-quoted strings `"..."` appearing **before `excluding`** strictly denote text rendered by the element itself (when `visible_name` is non-empty, every `"..."` quote before `excluding` must match text from `visible_name`). Never use `"..."` inside `Location:` or `Appearance:` before `excluding` to quote surrounding dialog titles, section names, or headers. Always place text of nearby non-self labels after `excluding`. Additionally, if `visible_name` is empty, `description` must be non-empty so the element remains uniquely identifiable.
- **Valid example (pass)**: `Location: Basic Profile dialog on the Settings page; Appearance: single-line text input; Boundary: input box itself, excluding "Email" label on the left`
- **Invalid example (blocked)**: `Location: "Basic Profile" dialog on the Settings page next to the "Email" label; Appearance: single-line input; Boundary: input box itself` (`"Basic Profile"` and `"Email"` both appear before `excluding`, so `desc_check` treats them as text rendered by the input itself and blocks the row.)

---

## 3. Identity Resolution, Page-First Scoping, and Dual-ID Rules

- **Page-first scoping (do not force cross-page merges)**: similar controls on different pages may keep separate IDs. Check for identity overlap or ambiguity only when two IDs are consumed on the **same page**.
- **Three kinds of collisions**:
  1. **Different objects with colliding descriptions** (e.g., two forms on the same page each have a `Calculate` button) -> add real visible section or adjacent-label details to tell them apart; never merge.
  2. **Duplicate IDs for the same object on the same page** -> count every reference, run a versioned merge migration, and re-lock all affected tasks; never just delete a view row.
  3. **The only legal dual-ID on one element (group ID `[i]` + dedicated single ID `1`)**:
     - **Encoding**: follow the space-separated multi-token protocol in [IDLOC_STANDARD.md](IDLOC_STANDARD.md) §2 (e.g., `data-testid="TODO-0002 TODO-0003"`).
     - **View wording**: on the single-ID row, state in `Boundary:` that it is the same element as the matching item in `<group_id>`, and leave `<group_id>` **out** of `container_id`.
     - **Canonical key in evidence**: in `VIEW_EVIDENCE.json`, the group row uses `canonical_key.kind = "group"` and the single row uses `canonical_key.kind = "single"`. `montage-forge view contract` allows `1 group + 1 single` on the same node and hard-blocks `2 single`.
- **4-column identity collision block**: two rows with identical `role + visible_name + container_id + description` are a blocking ambiguity. Add object-level distinguishing detail; differing `demo_ref` values do not clear the collision.

---

## 4. Four-Source Cross-Check, Role Representation, and Dual Provenance Chains

### 4.1 Four-Source Cross-Check and Automated Build (Exact Stage 1–4 Files)
In 5C, `montage-forge view build` combines four sources to generate `view/REPLICA_VIEW.candidate.tsv` and `view/VIEW_EVIDENCE.json` (idempotently keeping existing `verified` wording). Three independent read-only checks (`montage-forge view contract`, `montage-forge view audit`, `montage-forge view pack-audit`) then validate the result:

1. `drive/ID_TABLE.tsv`;
2. Locked `drive/ORIG_MAP.tsv`;
3. Locked run `trace` + 5A `view/inventory_probe.json`;
4. Upstream showcase recording sources (split cleanly):
   - **Demo step list and full parameters**: `tasks/ledger.json` (`clean_steps` and parameters of showcase tasks);
   - **`t0`, per-step timestamps, and video duration**: `oracle_generation/<tid>.json` (`runs[].t0`, `frames_check.steps`, `frames_check.duration`);
   - **Gap-to-segment index (optional helper)**: `logs/showcase/demo_manifest.json` (`segments: [{task, video, t_start, t_end, steps}]`);
   - **Video file SHA256**: computed live in 5C over `demos/<demo_id>.mp4` and saved in `VIEW_EVIDENCE.json`.

Do not extract frames by default. Only extract targeted frames when text and node facts cannot confirm a visible boundary; never run batch OCR.

### 4.2 Role Sets and Visual Fallback When Native AX Is Missing
- If a locked driver uses a genuinely mixed group (or one object whose role changes across states), you may write a deduplicated role set in `role` (every entry must be in §2.2 `ROLES`, e.g., `group / listitem`) backed by full member/state evidence in `VIEW_EVIDENCE.json` `members`. Never merge conflicting evidence into a role set.
- If an element has no native AX attributes, is clearly visible, and the driver does not filter by role, map its visible control type to §2.2 `ROLES` and set `role_source = "visual_fallback"` in `VIEW_EVIDENCE.json`. Never fake AX readings.

### 4.3 Object Chain and Time Chain
- **Object chain**: `canonical element -> original-app target and boundary -> full demo action/params (form/field/control/n) / full field path / named section -> visible object in video`.
- **Time chain**: `demo step index -> verify 0-based/1-based and pre-/post-action state numbering -> same-recording video t0 anchor and duration bounds (0 ≤ t ≤ duration_s)`.

---

## 5. Closing Absent Elements: Two-Branch `VIEW_DROP` + Exact `UNJUDGED` Closure

When a bounded substantive check of all delivered showcase recordings, full step lists/parameters, and time chains confirms that a consumed ID never appears in any delivered demo, handle it through one of two strict branches:

| Branch | Applies To | View & Replay Runner Handling | `drive/UNJUDGED.tsv` Logging Rule |
|---|---|---|---|
| **Branch 1: Read-only leaf ID** | Appears only inside a snapshot `except IdlocError` (`_readErrors`) isolation block; never used by any gesture, navigation, or `within=` container | Remove from public `REPLICA_VIEW.tsv`. Keep the locked driver untouched. During replay, the read-only field logs to `_readErrors` and sets its value to `None`. | `source_kind=view_drop`, `impact_kind=read_only`, `disposition=unjudged`; exclude only the exact affected `exact_key`. |
| **Branch 2: Action / navigation / container ID** | Consumed by any gesture, page navigation, or as a `within=` parent container | Remove from public `REPLICA_VIEW.tsv`. The replay runner loads `UNJUDGED.tsv` and raises a non-`IdlocError` `ViewDropStop` when hitting `dropped_ids` (`trigger_op_seq`) for a **deterministic clean stop** (earlier step snapshots are saved via `ctx.record_snapshot`, and `path_sig` is checked against the valid prefix — see [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) §2.2). **Never modify the frozen driver.** | `source_kind=view_drop`, `impact_kind=action_impacted`, with `trigger_step` and `trigger_op_seq` filled in. **Log every downstream assertion at `trigger_step` and all later steps one by one** (if the task has 0 remaining gradable assertions, mark each row `disposition=excluded_task` and do not duplicate into `DROPPED.tsv`). |

- **`montage-forge view pack-audit` hard blocks**:
  1. Checks `trigger_step` on every `action_impacted` row and blocks if `tasks/ledger.json` still has any unexcluded scored assertion at or after `trigger_step`.
  2. Runs a **dual-sided exclusion counterexample self-check**: (a) tampering only with excluded `exact_key` read values must not change the task verdict; (b) tampering with any remaining unexcluded scored assertion must reliably cause a FAIL; (c) when zero scored assertions remain, the verdict must be `excluded_task`, never a fake `PASS`.
- **Element absent vs. behavior undemonstrated**: if the element itself **appeared** in the delivered recordings and only a specific action or value was not shown, **keep it in the view and score it normally**.

**Only valid view closure set** = `verified public retained rows` ∪ `bounded VIEW_DROP + complete exact UNJUDGED closure` ∪ `role=system / DEAD_PATHS(a)`.

---

## 6. Strict Delivery Whitelist, `GIVEN_TASK.md` Skeleton, and Anti-Leak Checks

The delivery bundle sent to the replica builder uses a **strict whitelist**. Any unlisted file triggers a `FORBIDDEN` hard block in `montage-forge view pack-audit`:

- `demos/*.mp4` (Stage 3 showcase recordings only; no held-out videos)
- `taskbook/GIVEN_TASK.md` (generated by `montage-forge view pack` from the skeleton below; **never embed a copy of `REPLICA_VIEW.tsv`**)
- `taskbook/id_kit/REPLICA_VIEW.tsv`
- `taskbook/id_kit/SHA256SUMS` (SHA256 checksums with paths relative to `taskbook/id_kit/`)

### Required `taskbook/GIVEN_TASK.md` Skeleton (6 Minimal Contract Items)
> Copy only **non-sensitive environment baselines** from `runtime_profile.json` (platform, viewport/window size, DPI, locale). Never leak `gesture_settle_ms`, `dialog_policy`, or original-app configuration. When packaged for delivery to the replica builder, `demos/*.mp4`, `GIVEN_TASK.md`, and `id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}` sit in the same delivery root directory (inside the workspace, `GIVEN_TASK.md` and `id_kit/` are staged in `taskbook/` to isolate them for whitelist auditing).

```markdown
# <App Name> Replica Taskbook
1. Task & Inputs: Recreate the target application using only `demos/*.mp4`, and tag visible elements with logical IDs strictly following `id_kit/REPLICA_VIEW.tsv` (`id_kit/REPLICA_VIEW.tsv` is the single source of truth; do not embed a copy here).
2. Target Runtime Baseline: Platform (Web / Desktop), standard viewport or window size (e.g., 1280x800, DPR=1.0), and locale (e.g., en-US).
3. Logical ID Tagging Protocol: Use `data-testid` on Web and `AutomationId` on Desktop; IDs use only `[A-Z0-9_-]`; when one element carries both a group ID `[i]` and a dedicated single ID `1`, separate them with a single space (e.g., `TODO-0002 TODO-0003`).
4. Accessibility & State Conventions: Expose element visibility and standard states (`checked` / `selected` / `expanded` / `enabled`) via standard ARIA / UIA; for standard enumerated states, use closed W3C ARIA enums (e.g., `aria-sort ∈ {ascending, descending, none}`).
5. Evaluation Interaction Mode: The evaluator interacts with visible elements only through real OS-level keyboard, mouse, and clipboard events, and expects standard platform keyboard navigation (Tab / Enter / Escape / Arrow keys).
6. Delivery & Clean Reset Interface: Provide the app launch command or URL along with a clean-state reset method for independent multi-task replay.
```

### Two-Layer Anti-Leak Hard Blocks (`montage-forge view pack-audit`)
1. **Directory whitelist block**: any file in `taskbook/` other than `{GIVEN_TASK.md, id_kit/REPLICA_VIEW.tsv, id_kit/SHA256SUMS}` (especially `tools/idloc/`, `idcheck`, `ORIG_MAP.tsv`, `ID_TABLE.tsv`, `VIEW_EVIDENCE.json`, driver source, GT, or anomaly tables) immediately returns `FORBIDDEN`.
2. **Cross-dictionary text scan**: scans all text in `taskbook/` against `tasks/ledger.json` (held-out task IDs, task parameters, GT expected values), `drive/ORIG_MAP.tsv` (original-app selectors, private class names, internal domains, test accounts), and `drive/runtime_profile.json` (`target_entry.orig` URLs/domains/commands/paths plus `gesture_settle_ms` and `dialog_policy` key names). Any match blocks delivery.
