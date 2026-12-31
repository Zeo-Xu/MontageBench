# Shared Locator Library Standard (`IDLOC_STANDARD.md`)

> Defines the public `ctx.idloc` API surface, the internal `kernel`/`std`/`ext` 3-layer layout, the 5 controlled kernel entry points, `CORE.sha256` immutability, `@idloc_api` metadata, `idloc-lint` rules R1–R6, the locator/`state_rules` DSLs, and extension pinning.
>
> Related specs: [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) · [REPLICA_VIEW.md](REPLICA_VIEW.md) · [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md)

---

## 1. Purpose and Core Design

`idloc` is the **only allowed channel** for UI interaction and value reading between a Stage 5 single frozen driver and the target application:
- **CDP backend** for Web and Electron apps.
- **UIA backend** for native desktop apps.

Two rules guide the design:
1. **Simple public surface**: Driver authors and agents call one flat namespace (`ctx.idloc.<fn>`), easy to scan on a single screen.
2. **Strict internal separation**: Atomic protocol code (`kernel/`), standard primitives (`std/`), and per-app extensions (`ext/`) live in separate layers. Teams can ship apps in parallel with zero merge conflicts, and extensions cannot bypass driver audit gates.

Key guarantees:
- **Dual-target symmetry**: The driver makes the exact same `ctx.idloc.*` calls on the original app (`--target orig`) and on any replica (`--target replica`). The original app resolves IDs through `drive/ORIG_MAP.tsv`. Replicas resolve IDs through standard semantic attributes (`data-testid` on Web, `AutomationId` on Desktop).
- **Single source of truth (`@idloc_api`)**: Every public API carries machine-readable metadata via `@idloc_api`. The driver auditor (`da.py`), the library linter (`idloc-lint`), and the API index (`IDLOC_API.md`) all read this same metadata. `idloc-lint` verifies that metadata is truthful so no extension can weaken audit checks.

---

## 2. Replica Multi-ID Encoding and Exact Token Matching

Sometimes one UI element has both a **group ID** (`repeat=[i]`) and a **dedicated item ID** (`repeat=1`) (see [REPLICA_VIEW.md](REPLICA_VIEW.md) §3). Encode both IDs as space-separated tokens in the same attribute:

- **Web**: `data-testid="GRP-0001 SPEC-0002"`
- **Desktop**: `AutomationId="GRP-0001 SPEC-0002"`
- **Naming rule**: Logical IDs may contain only `[A-Z0-9_-]`. Whitespace inside an ID is forbidden.
- **Exact token matching**:
  - Web matches using `[data-testid~="<ID>"]`.
  - Desktop splits using `AutomationId.split()` and checks exact token membership.
  - **Substring matching is forbidden** (so `BTN-001` never matches `BTN-0010`).

---

## 3. Original-App Locator DSL, `state_rules` DSL, and OS-Channel Exemption

When running with `--target orig`, `idloc` resolves logical IDs and non-standard control states from `drive/ORIG_MAP.tsv` (see [STAGE5_SCHEMAS.md](STAGE5_SCHEMAS.md) §1.2).

### 3.1 Locator DSL (`locator` column in `drive/ORIG_MAP.tsv`)
- **CDP locators**: `css=<selector>`, `role=<role>[name="..."]`, `text/=<regex>`.
- **UIA locators**: `uia:ControlType=<t>&Name=<n>`, `uia:AutomationId=<aid>`.
- **Chaining and fixed text slices**:
  - `>>` chains a child locator under a parent locator.
  - `>> @text("<substring>")` targets a fixed visible text slice when the original app does not wrap it in its own DOM/UIA node.
- **Transparent panel passthrough**: `[transparent=true] <loc>` pierces transparent overlay panels on the original app.
- **Keyboard + echo locator**: `kbd_echo(focus=<loc>, step_key=<key>, echo=<loc>)` locates items via keyboard navigation and an on-screen echo readout on the original app only. Keys used here must be marked `scope=orig_only` in `drive/GESTURES.tsv`.
- **Container scoping**: When the driver passes `within=<parent>`, `idloc` resolves the target row's `locator` relative to `<parent>`'s subtree.

### 3.2 `state_rules` DSL (`state_rules` column in `drive/ORIG_MAP.tsv`)
Used only when the original app does not expose standard ARIA or UIA states. Separate multiple rules with `;`. During `montage-forge drive lock`, `idloc` automatically writes real read evidence into `drive/state_rules_evidence.json`.
- **Binary state rules**: `::checked=<expr>`, `::selected=<expr>`, `::expanded=<expr>`, `::enabled=<expr>`.
- **Enumerated state rules**: `::enum=<expr1>→<val1> | <expr2>→<val2>` (must obey the blind-test fairness rule in [DRIVER_PROTOCOL.md](DRIVER_PROTOCOL.md) §3).
- **Expression primitives (`<expr>`)**: `class(.foo)`, `attr(aria-pressed="true")`, `style(display!="none")`, `text(/regex/)`, `uia(ToggleState=On)`. Supports `!` (negation) and `&` (logical AND).

### 3.3 OS-Channel Exemption (`role=system`)
System items use IDs of the form `<PREFIX>-S###`, have `role=system` in `drive/ID_TABLE.tsv`, and declare `system_type` from `{clipboard, address_bar, window, download, app_lifecycle, native_dialog}`:
- **Exempt from `ORIG_MAP.tsv`**: Pure OS-level channels (`clipboard`, `download`, `app_lifecycle`, `native_dialog`) do not bind to a UI node and are exempt from `drive/ORIG_MAP.tsv`.
- **Mapped as needed**: Node-based system items (`address_bar`, `window`) register in `drive/ORIG_MAP.tsv` when the original app needs a locator.
- All system API calls must pass a registered `sys_id`.

---

## 4. Internal 3-Layer Architecture and Public API Baseline

This baseline covers common patterns across Web, desktop, and canvas apps. It excludes app-specific wrappers, full-page DOM scans, raw RGB pixel scanning, and visibility-bypassing primitives.

### 4.1 Three-Layer Directory Layout and 5 Controlled Kernel Entry Points

- **`tools/idloc/CORE.sha256` (Full Core Immutability Lock)**:
  - During per-app development, `CORE.sha256` locks every file in `tools/idloc/` **except** `ext/` and `DEPRECATED.json` (specifically: `VERSION`, `__init__.py`, `_api_meta.py`, `errors.py`, `kernel/`, and `std/`).
  - Any byte change to a locked core file fails `idloc-lint`, `lock`, and `Gate 4`. This prevents bypassing `ext/` checks by editing `std/` or the registry.

- **`tools/idloc/kernel/` (Read-Only Atomic Kernel)**:
  - The only layer allowed to call raw CDP, UIA, or OS APIs and dispatch physical input.
  - Enforces the `drive/GESTURES.tsv` whitelist at runtime inside the physical input dispatcher (raising `GESTURE_NOT_ALLOWED` for unlisted gestures).
  - Protected by centralized W3C ARIA, HTML, and UIA regression tests.
  - Exposes standard kernel primitives plus exactly **5 controlled entry points** for `ext/` (`ext/` must never import `._cdp`, `._uia`, or low-level libraries, and must never read `._kind`):
    1. `kernel.dispatch_backend(el, *, cdp, uia)`: The sole legal way to branch by backend. Dispatches to non-empty `cdp` and `uia` callbacks (`idloc-lint` statically verifies both branches are non-empty and not `raise`-only stubs).
    2. `kernel.cdp_eval_on(el, fn_js, *args)`: Checks that `el` is visible, binds `this`, and runs synchronously. `fn_js` must be a static synchronous function string literal. At runtime, globals (`window`, `document`, `globalThis`, `fetch`, `Function`, `eval`, etc.) are shadowed, `MutationObserver.takeRecords()` is checked synchronously before returning (any DOM mutation raises `KERNEL_MUTATION_VIOLATION`), and only JSON primitives may be returned.
    3. `kernel.uia_query(el, *, scope="self"|"children"|"subtree", control_types=None, props=(), visible_only=True) -> list[dict]`: Declarative read-only UIA query. Forces `visible_only=True` and a read-only property whitelist. Never returns raw UIA Control or Pattern objects (preventing parent-tree escape and synthetic input).
    4. `kernel.element_geometry(el)`: Returns unified dual-backend `raw_box`, `visible_box`, clipping, and occlusion topology. Never exposes full-screen pixel scanning or absolute coordinate clicking.
    5. `kernel.bounded_iterate(step_fn, done_fn, *, max_steps)`: Controlled reveal loop primitive with a hard cap of `max_steps <= 50`. Automatically records a `folded_span` in trace so `path_sig` folds loop step counts.

- **`tools/idloc/std/` (Read-Only Standard Primitives)**:
  - Common reveal loops, control wrappers, and built-in optional extensions built purely on `kernel/`. Locked read-only by `CORE.sha256`.

- **`tools/idloc/ext/` (Per-App Incremental Extensions)**:
  - Strictly **1 file = 1 public `@idloc_api` function** with the exact same name: `ext/<verb>_<object>[_<qualifier>].py` (at least 2 words to avoid generic name collisions).
  - May import only from `kernel/` and `std/` (plus allowed pure standard-library modules).
  - `ext/` files must **never import each other** and must **never create `ext/_*.py`** helpers (star topology, zero transitive dependencies).

### 4.2 Core Public API Reference (`ctx.idloc.<fn>`)

> **Platform and coordinate rules**:
> - Unless marked otherwise, every API supports both **CDP and UIA**.
> - `id` accepts a statically resolvable logical ID string or a located `Element`.
> - `sys_id` requires a `role=system` ID (`<PREFIX>-S###`).
> - All interactive coordinates (`click_at`, `drag`, `canvas_op`, `free_spot`) accept and return **only `[0.0, 1.0]` relative ratios** inside the target element's bounding box—never absolute screen pixels.

| Intent | Public APIs | Key Contracts |
|---|---|---|
| **Locate controls & relations** | `Element`, `find`, `find_all`, `pick`, `find_text`, `find_named_member`, `named_member_visible`, `find_sys`, `related`, `related_row`, `related_host`, `containing_cell`, `count_ids` | Locates one unique visible element (multiple hits raise `AMBIGUOUS`) or a group `[i]` list. Supports `within=` container scoping. `find_text` requires a non-empty text argument. `Element` is an opaque handle. |
| **Reveal on screen** | `ensure_visible`, `ensure_visible_grid`, `read_all_scrolled`, `read_members`, `hover_reveal`, `click_until_visible` | Built on `kernel.bounded_iterate` (`kind="reveal"`). Steps through one container with a fixed cap, never switches read methods, and folds iteration counts in `path_sig`. |
| **Real mouse, keyboard & canvas input** | `click`, `double_click`, `right_click`, `click_at`, `click_corner`, `click_text`, `double_click_text`, `click_many`, `type_text`, `type_keys_text`, `press_keys`, `drag`, `drag_text`, `hover`, `move_away`, `wheel`, `focus`, `canvas_op` | Dispatches real OS/trusted input (`isTrusted`). Kernel enforces `drive/GESTURES.tsv` at runtime (`GESTURE_NOT_ALLOWED` if unlisted). `click_at`, `drag`, and `canvas_op` use `[0.0, 1.0]` relative coordinates only. No hardcoded anchor variants (`*_anchor`). |
| **Set standard controls** | `select_option`, `select_by_keys`, `set_range`, `set_expanded` | Dropdown selection, step-by-step keyboard selection with verification, slider stepping, and tree expand/collapse. |
| **Read visible text & standard states** | `read_text`, `read_value`, `read_enum`, `read_range`, `read_color`, `read_text_blocks`, `read_form_controls`, `read_leaves`, `read_visible_document`, `is_visible`, `is_checked`, `is_selected`, `is_expanded`, `is_enabled`, `has_focus`, `tree_state` | Reads only **on-screen visible** raw text or standard states (`True`/`False`/`None`) within the element box. `read_visible_document(container_id)` requires a container ID. `read_color` is allowed only for explicit color GT assertions (never for state projection). Kernel guarantees full W3C ARIA + native HTML/UIA equivalence (for example, `radio` accepts `aria-checked`, `checked`, or `aria-selected`). **Returns raw text only—no format cleaning.** |
| **Read geometry, style & editor state** | `box`, `text_style`, `visibility_state`, `visible_fraction`, `caret_state`, `char_before_caret`, `read_combobox_selection`, `canvas_text_boxes` | Unified geometry and clip ratio across both backends (`visible_fraction` on both CDP and UIA). Standard selection / TextPattern caret (`char_before_caret` forbids framework-private CSS classes). Collapsed combobox selection. `canvas_text_boxes` reads accessible/SVG/DOM text boxes only (no OCR, no JS hooks). |
| **Markers, waits & system channels** | `op_begin(op_name)`, `read_clipboard`, `clear_clipboard`, `read_download`, `window_state`, `window_close`, `restart_app`, `wait_for`, `wait_ready`, `wait_ui_quiet`, `settle`, `name_of`, `arg_text` | `op_begin` increments a flat monotonic `op_seq` (called only at top-level ops and snapshot entries `op_begin("snapshot:<step_id>")`, never inside internal helpers). `wait_ui_quiet(anchor, ...)` must bind to a container ID (DOM quiet on CDP, subtree quiet on UIA). `settle` uses `gesture_settle_ms`. System APIs require `sys_id`. |
| **Errors & stop signal** | `IdlocError`, `ViewDropStop`, `NOT_FOUND`, `AMBIGUOUS`, `GESTURE_NOT_ALLOWED`, `TIMEOUT`, `UNKNOWN_ID`, `CONFIG_ERROR`, `INPUT_ERROR`, `KERNEL_MUTATION_VIOLATION` | `IdlocError` codes are caught in snapshot `_readErrors` blocks. `ViewDropStop` is **not** an `IdlocError`; it cleanly aborts replica replay on a Stage 5C action `VIEW_DROP` so prefix snapshots stay intact. |

### 4.3 Optional Domain Extensions (App-Agnostic, Built into Core)
- **Web-only vector & layout** (`kind="web_geometry"`, `platforms=("cdp",)`, allowed by `da.py` `R3-webgeom` only when `platform == "web"`): `line_geometry` (standard SVG paths/markers only, no framework-private class names), `connected_elements`, `geometry`.
- **Dual-backend canvas, calendar & scroll**: `free_spot` (`[0.0, 1.0]` ratios only), `pick_calendar_day`, `scroll_state`, `scroll_reset`, `select_option_overlay`, `select_text`.
- **OS multi-window channel** (`kind="system"`, `platforms=("uia",)`, requires `sys_id` with `system_type=window`): `aux_windows`, `top_window_keys`, `window_key_of`.

---

## 5. Machine-Readable API Metadata (`@idloc_api`)

The `@idloc_api` decorator and `API_META` registry live in `tools/idloc/_api_meta.py`. At import time, `tools/idloc/__init__.py` scans `kernel/`, `std/`, and `ext/` and populates `idloc.API_META` automatically (no hand-maintained whitelist). `da.py`, `idloc-lint`, and `montage-forge drive api-index` all consume `idloc.API_META`.

```python
@idloc_api(
    tier="core",                       # "core" | "ext" (must be "ext" under ext/)
    kind="read",                       # "locate" | "reveal" | "gesture" | "control" | "read" | "web_geometry" | "system" | "wait" | "util"
    id_args=("target", "within"),      # Parameter names checked by da.py against ID_TABLE / ORIG_MAP
    sys_args=(),                       # Parameter names checked for role=system IDs
    text_args=(),                      # Parameter names checked for non-empty text (R1-textarg)
    gesture_classes=(),                # Gesture classes checked against GESTURES.tsv (STAGE5_SCHEMAS §1.3)
    platforms=("cdp", "uia"),          # ext/ must always declare both ("cdp", "uia"); single-platform is core-only (system / web_geometry)
    raises=("NOT_FOUND", "AMBIGUOUS"), # IdlocError codes this API may raise (checked by R3-snapraise)
)
```

**Trace recording and re-entrancy**: The `@idloc_api` wrapper maintains a call-depth counter. It writes one JSON line to `idloc_trace.jsonl` **only at top-level `ctx.idloc.*` calls**:
`{"seq", "op_seq", "ts_ms", "api", "id", "gesture_classes", "args", "result", "duration_ms", "folded_span"}`
Nested calls from `ext/` into `std/` or `kernel/` do not write duplicate trace entries, keeping `path_sig` clean.

---

## 6. Placement Rules, `idloc-lint` (R1–R6), and Extension Lifecycle

### 6.1 Where New Capabilities Belong

| Situation | Required Location |
|---|---|
| An existing API in `IDLOC_API.md` already does the job | **Call it directly.** |
| App-specific workflow built by combining existing `idloc` APIs | Put it in the app's **`drive/drivers/local_*.py`**, not in `tools/idloc/`. |
| Original-site quirk or missing ARIA/UIA attribute (standard replica works directly) | Put it in **`drive/ORIG_MAP.tsv`**, do not add a new API. |
| Assertion target is not visible on screen at that step (internal state, hidden node, closed view) | Use **Class B drop (`DROPPED.tsv`)**, `READ_REMAP.tsv`, or `PROJECTION_RULES.tsv`. Do not add a new API. |
| Genuine missing general capability (controlled reveal loop, element-scoped dual-backend read-only query, or relative geometry) | Add one standalone file **`tools/idloc/ext/<verb>_<object>.py`** using `@idloc_api` and the 5 kernel entry points + `std/`. Pass `montage-forge drive idloc-lint`, run `montage-forge drive api-index`, and use it immediately (no central approval wait). |
| Core bug (e.g., missing W3C ARIA semantics), Web-only vector API (`web_geometry`), or new OS protocol (`system`) | **Out of scope for per-app `ext/`**: file a core minor release (update `CORE.sha256` with kernel regression tests). If non-blocking, record affected assertions as `tool_gap` in `drive/UNJUDGED.tsv`. |

### 6.2 Six Automated AST Rules for `ext/` (`montage-forge drive idloc-lint`, R1–R6)

`montage-forge drive idloc-lint` runs in under 1 second and is automatically executed inside `montage-forge drive lock` and `Gate 4`. Every file in `tools/idloc/ext/` must pass all 6 rules:

- **R1 — Star-Shaped Single File, Locked Core, and Sandboxed Imports**:
  - Only add `tools/idloc/ext/<fn_name>.py` (1 file = 1 public `@idloc_api` function matching the filename, `>= 2` words).
  - `tools/idloc/CORE.sha256` (`VERSION`, `__init__.py`, `_api_meta.py`, `errors.py`, `kernel/`, `std/`) must have **zero byte changes**.
  - No `ext/` file may import another `ext/` file, and no `ext/_*.py` helper modules are allowed.
  - Allowed imports are strictly pure-computation stdlib modules (`math`, `re`, `dataclasses`, `typing`, `collections`, `itertools`) plus `kernel`, `std`, `_api_meta`, and `errors`.
  - Strictly forbidden: `time`, `os`, `sys`, `subprocess`, `pathlib`, `socket`, `open`, `eval`, `exec`, module-level mutable state (`global`, `lru_cache`), and accessing private `._*` attributes.

- **R2 — Metadata Honesty (Prevents Bypassing `da.py`)**:
  - `tier` must be `"ext"`.
  - `id_args`, `sys_args`, and `text_args` must match the function signature and include every argument forwarded to corresponding parameters of `std/` or `kernel/`.
  - `raises` and `gesture_classes` must be supersets of the `raises` and `gesture_classes` of all `std/` and `kernel/` calls inside the function body.
  - Functions with `kind in {"locate", "read"}` must never call any `gesture`, `control`, or `reveal` API.

- **R3 — ID-Bound, Visibility-Guarded, Anti-Escape Channels**:
  - `id_args` must be non-empty.
  - Only the 5 controlled kernel entry points (§4.1) and `std/` may be called.
  - In `kernel.cdp_eval_on`, `fn_js` must be a static synchronous constant string literal. Lexical screening blocks: `document`, `window`, `globalThis`, `self`, `top`, `parent`, `frames`, `ownerDocument`, `getRootNode`, `closest`, `parentNode`, `parentElement`, `offsetParent`, `Sibling`, `Function`, `eval`, `constructor`, `__proto__`, `prototype`, `Reflect`, `Proxy`, `import`, `async`, `await`, `Promise`, `setTimeout`, `queueMicrotask`, `dispatchEvent`, `.click(`, `.focus(`, `setAttribute`, `innerHTML`, `outerHTML`, `dataset`, `__react`, `__vue`, `textContent`, `localStorage`, and `sessionStorage`.

- **R4 — One-Path Inheritance and Zero Value-Cleaning**:
  - No `while` loops. No `gesture`, `control`, `reveal`, or `wait` calls inside plain `for` loops (use `kernel.bounded_iterate` for UI loops; pure in-memory geometry/list `for` loops are allowed).
  - No cross-ID or cross-method fallback: `except` blocks must not call locate, read, or gesture APIs.
  - **No value cleaning**: No `ext/` function may run `.lower()`, `.upper()`, `.replace()`, `re.sub()`, or non-W3C business enum mapping on visible text from `read_text`/`read_value`.
  - Workspace `R2-gt` check runs on `ext/` to block hardcoded ground-truth answers.

- **R5 — Zero App-Specific Artifacts**:
  - Function names, parameters, and source code must contain no app names or ID prefixes, no original-site URLs or app-specific routes (`http://`, `https://`, etc.), no framework-private or app-private CSS classes (`.cm-`, `.el-`, `.ant-`, `.mui-`, etc.), and no literal logical IDs.

- **R6 — 100% Dual-Backend Symmetry and Relative Geometry**:
  - `ext/` `kind` is restricted to `{"locate", "reveal", "gesture", "control", "read", "wait"}` (`system`, `util`, and `web_geometry` are core-only).
  - `platforms` must be `("cdp", "uia")`. Single-platform `ext/` functions are forbidden.
  - Any call to `kernel.cdp_eval_on` or `kernel.uia_query` must be inside `kernel.dispatch_backend(el, cdp=..., uia=...)` with both branches non-empty and not stubbed.
  - Pixel dimensions from `kernel.element_geometry` must never be compared against magic numbers other than `0` or `1`; use only `[0.0, 1.0]` relative ratios and topology.

### 6.3 Per-Task Pinning and Non-Breaking Extension Lifecycle

- **Per-task `idloc_pin`**:
  - In `drive/LOCKED.tsv`, `montage-forge drive lock` computes `idloc_pin` as `<semver>@<sha256_first12>` from **all files covered by `CORE.sha256` plus only the `ext/<fn>.py` files actually called by that task** (excluding `__pycache__` and `DEPRECATED.json`).
  - Because `ext/` files have zero cross-imports, adding a new `ext/` file does not change `idloc_pin` for previously locked tasks that do not call it—no re-locking needed.

- **Non-breaking deprecations (`DEPRECATED.json`)**:
  - When replacing an older `ext/*.py` helper with a preferred name, keep **both** `ext/*.py` files byte-for-byte unchanged so existing `idloc_pin` hashes remain valid without re-locking. Record the deprecated name and its replacement in the unpinned manifest `tools/idloc/DEPRECATED.json`. `montage-forge drive api-index` hides deprecated names from new drivers. Remove old files only during an explicit major-version re-lock.
  - Never overwrite an existing `ext/<fn>.py` with a different signature or behavior while locked tasks still pin it; add a distinctly named file instead.

- **Delivery boundary**: `tools/idloc/` is evaluation infrastructure and must **never** be packaged into `taskbook/id_kit/` (see [REPLICA_VIEW.md](REPLICA_VIEW.md) §6).

---

## 7. Built-In Cross-Replica Resilience Guarantees

To prevent false failures on faithful replicas built with different UI frameworks without adding app-specific logic, `tools/idloc/` core enforces these generic W3C/UIA invariants out of the box:

1. **Multi-token ID matching**: Replica queries always use space-separated token matching (`[data-testid~="<ID>"]` on Web and token matching on UIA), supporting legal `group [i] + single 1` dual IDs on one element.
2. **Bug-free tree nesting depth (`tree_state`)**: Computes 1-based `level` from true DOM ancestor containment and single-item branch wrappers (never treating sibling rows under the same parent as ancestors), falling back to standard positive integer `aria-level` when DOM nesting is flat.
3. **Two-tier unobstructed spot detection (`free_spot`)**: First searches for a clear rectangle avoiding all child boxes; if dense layout wrappers cover the area, falls back to a hit-tested point inside the target container that avoids all interactive descendants (`a`, `button`, `input`, `textarea`, `select`, `contenteditable`, and interactive ARIA roles).
4. **Standard state & option fallbacks**: `is_selected` checks native/ARIA states first (`OPTION`, `aria-selected`, `aria-current`, `aria-pressed`, and `radio` `aria-checked`/`checked`), falling back as a lowest-priority tier to standard toggle-state attributes (`data-selected`, `data-active`, `data-state`). `select_option` tries exact visible text first and falls back to a **unique** case/dash-normalized, parenthetical-stripped, or ordinal match only when exact matching returns zero hits; `select_by_keys` matches normalized labels and exits early with `NOT_FOUND` on stall.
5. **Scroll-stagnation early exit & CDP transport resilience**: `ensure_visible` and `ensure_visible_grid` exit early with `NOT_FOUND` once all scroll directions stall (avoiding wheel-spin `TIMEOUT` on absent elements). OS address-bar channels (`-S` UIA IDs) restore omitted `http://` prefixes on `127.0.0.1` / `localhost` URLs, and `CdpBackend` binds visible focused non-blank targets with single-retry reconnect for stateless idempotent CDP calls (never retrying non-idempotent physical inputs).
