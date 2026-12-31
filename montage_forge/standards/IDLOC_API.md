# `idloc` Public API Quick-Reference (`IDLOC_API.md`)

> **Auto-generated** by `montage-forge drive api-index` from `tools/idloc` (`VERSION=2.0.0`). Do NOT edit manually.
> Active public APIs: **93** (hidden deprecated aliases: **0**).
> All drivers MUST invoke these exclusively via `ctx.idloc.<fn>(...)`.

## Locate & Relations (`locate`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `containing_cell(ctx: 'IdlocSession', anchor: 'str | Element', cell_id: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Locate the enclosing grid/table cell containing anchor. |
| `find(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Locate a single visible element by logical ID (raises AMBIGUOUS on multi-match). |
| `find_all(ctx: 'IdlocSession', target: 'str', within: 'str | Element | None' = None) -> 'list[Element]'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID` | Locate all visible elements matching a [i] group logical ID. |
| `find_named_member(ctx: 'IdlocSession', container: 'str | Element', name: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, INPUT_ERROR, UNKNOWN_ID` | Locate a unique visible member inside container by visible name. |
| `find_sys(ctx: 'IdlocSession', sys_id: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, UNKNOWN_ID` | Locate a role=system channel handle registered in ID_TABLE.tsv. |
| `find_text(ctx: 'IdlocSession', target: 'str', text: 'str', within: 'str | Element | None' = None) -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, INPUT_ERROR, UNKNOWN_ID` | Find the unique element within target matching exact non-empty visible text. |
| `pick(ctx: 'IdlocSession', target: 'str', index: 'int' = 0, within: 'str | Element | None' = None) -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Pick the element at explicit index from a [i] group. |
| `related(ctx: 'IdlocSession', anchor: 'str | Element', target: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Locate target element structurally related to anchor element. |
| `related_host(ctx: 'IdlocSession', anchor: 'str | Element', host_id: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Locate the semantic host container associated with anchor. |
| `related_row(ctx: 'IdlocSession', anchor: 'str | Element', row_id: 'str') -> 'Element'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, UNKNOWN_ID` | Locate the enclosing row element for anchor. |

## Controlled Reveal (`reveal`, bounded via `kernel.bounded_iterate`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `click_until_visible(ctx: 'IdlocSession', trigger: 'str | Element', target: 'str | Element', *, max_steps: 'int' = 10) -> 'Element'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Click trigger via bounded_iterate until target becomes visible. |
| `ensure_visible(ctx: 'IdlocSession', container: 'str | Element', target: 'str | Element', *, max_steps: 'int' = 20) -> 'Element'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Scroll container bi-directionally (down to bottom, then up toward top) via bounded_iterate until target becomes visible. |
| `ensure_visible_grid(ctx: 'IdlocSession', grid: 'str | Element', target: 'str | Element', *, max_steps: 'int' = 30) -> 'Element'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Reveal a target inside a 2D scrollable grid (serpentine sweep: vertical column, then step 1 column horizontally). |
| `hover_reveal(ctx: 'IdlocSession', trigger: 'str | Element', target: 'str | Element', *, max_steps: 'int' = 5) -> 'Element'` | `core` | `cdp+uia` | `hover` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Hover trigger until target becomes visible via bounded_iterate. |
| `read_all_scrolled(ctx: 'IdlocSession', container: 'str | Element', item_id: 'str', *, max_steps: 'int' = 25) -> 'list[str]'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Collect visible item texts across a scrollable container via bounded_iterate until scroll reaches bottom. |
| `read_members(ctx: 'IdlocSession', container: 'str | Element', item_id: 'str', *, max_steps: 'int' = 20) -> 'list[str]'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Read visible member labels inside a scrollable/expandable container. |
| `scroll_reset(ctx: 'IdlocSession', container_id: 'str | Element', *, max_steps: 'int' = 30) -> 'None'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Scroll container_id back to top via bounded_iterate. |

## Physical Gestures & Canvas (`gesture`, checked against `GESTURES.tsv`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `canvas_op(ctx: 'IdlocSession', canvas_id: 'str | Element', op_name: 'str', **rel_params: 'float') -> 'None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Execute a registered canvas_op:<op_name> using strictly relative [0.0, 1.0] coordinates. |
| `click(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Perform a trusted physical mouse click on a visible element (optional modifier keys e.g. mods=('Ctrl',)). |
| `click_at(ctx: 'IdlocSession', target: 'str | Element', rx: 'float', ry: 'float', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `click_at` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Click at relative coordinates (rx, ry) in [0.0, 1.0] inside target element's visible box. |
| `click_corner(ctx: 'IdlocSession', target: 'str | Element', corner: 'str' = 'top_left', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `click_at` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Click near a named corner of target using relative [0.0, 1.0] coordinates. |
| `click_many(ctx: 'IdlocSession', target: 'str | Element', count: 'int', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Click target element a bounded number of times. |
| `click_text(ctx: 'IdlocSession', target: 'str', text: 'str', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Click the unique element in target matching non-empty visible text (supports modifier keys e.g. Ctrl/Shift multi-select). |
| `double_click(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `double_click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Perform a trusted physical double-click on a visible element. |
| `double_click_text(ctx: 'IdlocSession', target: 'str', text: 'str', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `double_click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Double-click the unique element in target matching non-empty visible text. |
| `drag(ctx: 'IdlocSession', source: 'str | Element', target: 'str | Element', *, src_rx: 'float' = 0.5, src_ry: 'float' = 0.5, dst_rx: 'float' = 0.5, dst_ry: 'float' = 0.5, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `drag` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Drag using [0.0, 1.0] relative coordinates from source element to target element (supports modifier keys). |
| `drag_text(ctx: 'IdlocSession', source: 'str', text: 'str', target: 'str | Element', *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `drag` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Drag the element in source matching visible text to target. |
| `focus(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Focus a visible element through physical interaction. |
| `hover(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `hover` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Move pointer over the visible center of target element. |
| `move_away(ctx: 'IdlocSession', anchor: 'str | Element') -> 'None'` | `core` | `cdp+uia` | `hover` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Move pointer to a neutral corner of anchor to dismiss transient tooltips. |
| `press_keys(ctx: 'IdlocSession', keys: 'str', target: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `press_keys` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Send a normalized key chord (e.g. Ctrl+A, Enter, Escape) registered in GESTURES.tsv. |
| `right_click(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `right_click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Perform a trusted physical context-menu right-click on a visible element. |
| `select_text(ctx: 'IdlocSession', target: 'str | Element', *, start_rx: 'float' = 0.05, end_rx: 'float' = 0.95) -> 'None'` | `core` | `cdp+uia` | `drag` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Select visible text across target element via relative horizontal drag. |
| `type_keys_text(ctx: 'IdlocSession', target: 'str | Element', text: 'str', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `type_text` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Type character-by-character physical virtual-key events (keyDown/keyUp with keyCode / VkKeyScanW) into target. |
| `type_text(ctx: 'IdlocSession', target: 'str | Element', text: 'str', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `type_text` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Focus and type literal text into an editable element via trusted keyboard input. |
| `wheel(ctx: 'IdlocSession', target: 'str | Element', delta_x: 'float' = 0.0, delta_y: 'float' = 120.0, within: 'str | Element | None' = None, *, mods: 'tuple[str, ...]' = ()) -> 'None'` | `core` | `cdp+uia` | `wheel` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Dispatch a physical mouse wheel scroll over target element (optional modifier keys e.g. Ctrl+wheel zoom). |

## Standard Control Setters (`control`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `pick_calendar_day(ctx: 'IdlocSession', calendar_id: 'str | Element', day_id: 'str', day_text: 'str') -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Select a visible day cell inside a calendar widget. |
| `select_by_keys(ctx: 'IdlocSession', control: 'str | Element', label: 'str', *, step_key: 'str' = 'ArrowDown', max_steps: 'int' = 30) -> 'None'` | `core` | `cdp+uia` | `press_keys` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Step through a focused control via bounded_iterate until visible selection matches label. |
| `select_option(ctx: 'IdlocSession', control: 'str | Element', option_id: 'str', label: 'str') -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Open a combobox/select control and click the visible option matching label. |
| `select_option_overlay(ctx: 'IdlocSession', control: 'str | Element', option_id: 'str', label: 'str') -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED, INPUT_ERROR` | Select an option from an overlay popover listbox. |
| `set_expanded(ctx: 'IdlocSession', target: 'str | Element', expanded: 'bool', within: 'str | Element | None' = None) -> 'None'` | `core` | `cdp+uia` | `click` | `NOT_FOUND, AMBIGUOUS, GESTURE_NOT_ALLOWED` | Idempotently set an expandable tree/disclosure item to target expanded state. |
| `set_range(ctx: 'IdlocSession', slider: 'str | Element', target_value: 'float', *, max_steps: 'int' = 50) -> 'None'` | `core` | `cdp+uia` | `press_keys` | `NOT_FOUND, TIMEOUT, GESTURE_NOT_ALLOWED` | Step a range slider via bounded_iterate until target_value is reached. |

## Visible Readers & Geometry (`read`, raw on-screen output only)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `box(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'ElementGeometry'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read unified cross-platform geometry box and visibility clipping metadata. |
| `canvas_text_boxes(ctx: 'IdlocSession', canvas_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read accessible / SVG / DOM text sub-boxes inside canvas_id (no OCR, no JS hooks). |
| `caret_state(ctx: 'IdlocSession', editor_id: 'str | Element') -> 'dict[str, Any]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read standard Selection / UIA TextPattern caret offset and selection range. |
| `char_before_caret(ctx: 'IdlocSession', editor_id: 'str | Element') -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read the visible character immediately preceding the caret using standard selection APIs. |
| `count_ids(ctx: 'IdlocSession', target: 'str', within: 'str | Element | None' = None) -> 'int'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID` | Count currently visible elements matching logical ID target. |
| `free_spot(ctx: 'IdlocSession', canvas_id: 'str | Element') -> 'tuple[float, float]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Return an unobstructed relative coordinate (rx, ry) in [0.0, 1.0] inside canvas_id. |
| `has_focus(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Check whether target element currently holds keyboard focus. |
| `is_checked(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool | None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read W3C ARIA / HTML / UIA checked state (True / False / None). |
| `is_enabled(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool | None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read enabled/disabled state (True / False / None). |
| `is_expanded(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool | None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read W3C ARIA / HTML / UIA expanded state (True / False / None). |
| `is_selected(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool | None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read W3C ARIA / HTML / UIA selected state (True / False / None). |
| `is_visible(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'bool'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID` | Check whether target element is currently visible on screen. |
| `named_member_visible(ctx: 'IdlocSession', container: 'str | Element', name: 'str') -> 'bool'` | `core` | `cdp+uia` | `-` | `INPUT_ERROR, UNKNOWN_ID` | Return True iff a named member is currently visible inside container. |
| `read_color(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read explicit visible color value (for explicit color GT assertions only; forbidden for state projection). |
| `read_combobox_selection(ctx: 'IdlocSession', combobox_id: 'str | Element') -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read selected visible label of a collapsed combobox. |
| `read_dialogs(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible open dialog/alertdialog summaries scoped to container_id. |
| `read_enum(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'str | None'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read standardized discrete enum state (ORIG_MAP ::enum on orig; standard ARIA/UIA enum on replica). |
| `read_form_controls(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible form control summaries inside container_id. |
| `read_leaf_boxes(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible leaf text runs with normalized [0.0, 1.0] relative bounding boxes inside container_id. |
| `read_leaves(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[str]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible leaf text nodes inside container_id. |
| `read_popups(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible open popup/menu/listbox/tooltip summaries scoped to container_id. |
| `read_range(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'dict[str, float]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read numeric range control value/min/max. |
| `read_selection(ctx: 'IdlocSession', editor_id: 'str | Element') -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read currently highlighted/selected text inside editor_id via standard Selection / UIA TextPattern. |
| `read_text(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read raw visible on-screen text inside target element (no formatting/washing). |
| `read_text_blocks(ctx: 'IdlocSession', container_id: 'str | Element') -> 'list[str]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible text blocks inside container_id. |
| `read_value(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read raw visible input/control value. |
| `read_visible_document(ctx: 'IdlocSession', container_id: 'str | Element') -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible document text strictly scoped to container_id (never whole-page scan). |
| `scroll_state(ctx: 'IdlocSession', container_id: 'str | Element') -> 'dict[str, float]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read normalized [0.0, 1.0] scroll position ratios of container_id. |
| `text_style(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'dict[str, Any]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible typographic style attributes (bold/italic/underline/font_size) of target. |
| `tree_state(ctx: 'IdlocSession', tree_id: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visible tree items and their expanded/selected state inside tree_id. |
| `visibility_state(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'dict[str, Any]'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Read visibility, clipping, and occlusion flags of target. |
| `visible_fraction(ctx: 'IdlocSession', target: 'str | Element', within: 'str | Element | None' = None) -> 'float'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Return ratio in [0.0, 1.0] of target element currently unclipped and unoccluded on screen. |

## Optional Web Vector/SVG Geometry (`web_geometry`, Web/CDP only)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `connected_elements(ctx: 'IdlocSession', target: 'str | Element') -> 'list[dict[str, Any]]'` | `core` | `cdp` | `-` | `NOT_FOUND, AMBIGUOUS` | Read standard SVG/DOM topological connection relationships within target (Web/CDP only). |
| `geometry(ctx: 'IdlocSession', target: 'str | Element') -> 'dict[str, Any]'` | `core` | `cdp` | `-` | `NOT_FOUND, AMBIGUOUS` | Read standard Web relative layout/SVG geometry metrics within target (Web/CDP only). |
| `line_geometry(ctx: 'IdlocSession', target: 'str | Element') -> 'dict[str, Any]'` | `core` | `cdp` | `-` | `NOT_FOUND, AMBIGUOUS` | Read standard SVG path/line endpoints and marker geometry (Web/CDP only; no framework classes). |

## Synchronization & Quiescence (`wait`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `settle(ctx: 'IdlocSession', ms: 'int | None' = None) -> 'None'` | `core` | `cdp+uia` | `-` | `-` | Symmetric runtime settle using runtime_profile.json `gesture_settle_ms`. |
| `wait_for(ctx: 'IdlocSession', target: 'str', *, state: 'str' = 'visible', max_steps: 'int' = 20) -> 'bool'` | `core` | `cdp+uia` | `-` | `TIMEOUT, UNKNOWN_ID, INPUT_ERROR` | Wait via bounded_iterate until target reaches visible or hidden state. |
| `wait_ready(ctx: 'IdlocSession', anchor: 'str | Element', timeout_ms: 'int' = 5000) -> 'bool'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, TIMEOUT` | Wait until anchor is visible and quiet. |
| `wait_ui_quiet(ctx: 'IdlocSession', anchor: 'str | Element', quiet_ms: 'int' = 150, timeout_ms: 'int' = 5000) -> 'bool'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, TIMEOUT` | Wait for anchor subtree quiescence (CDP DOM quiet / UIA subtree quiet); requires anchor ID. |

## OS / System Channels (`system`, requires `role=system` `sys_id`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `aux_windows(ctx: 'IdlocSession', sys_id: 'str') -> 'list[dict[str, Any]]'` | `core` | `uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | List auxiliary OS windows via registered role=system (window) ID (UIA). |
| `clear_clipboard(ctx: 'IdlocSession', sys_id: 'str') -> 'None'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Clear OS clipboard contents via registered role=system (clipboard) ID. |
| `read_clipboard(ctx: 'IdlocSession', sys_id: 'str') -> 'str'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Read OS clipboard contents via registered role=system (clipboard) ID. |
| `read_download(ctx: 'IdlocSession', sys_id: 'str', timeout_ms: 'int' = 5000) -> 'dict[str, Any]'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, TIMEOUT, CONFIG_ERROR` | Read latest downloaded file metadata/content via role=system (download) ID. |
| `restart_app(ctx: 'IdlocSession', sys_id: 'str') -> 'None'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Restart target application via role=system (app_lifecycle) ID. |
| `top_window_keys(ctx: 'IdlocSession', sys_id: 'str') -> 'list[str]'` | `core` | `uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Return identifiers of currently visible top-level windows (UIA). |
| `window_close(ctx: 'IdlocSession', sys_id: 'str') -> 'None'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Close target OS window via role=system (window) ID. |
| `window_key_of(ctx: 'IdlocSession', sys_id: 'str') -> 'str'` | `core` | `uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Return stable key of the OS window bound to sys_id (UIA). |
| `window_state(ctx: 'IdlocSession', sys_id: 'str') -> 'dict[str, Any]'` | `core` | `cdp+uia` | `-` | `UNKNOWN_ID, CONFIG_ERROR` | Read top-level window state via role=system (window) ID. |

## Tracing & Utilities (`util`)

| Function | Tier | Platforms | Gestures | Raises | Purpose |
|---|---|---|---|---|---|
| `arg_text(ctx: 'IdlocSession', value: 'Any') -> 'str'` | `core` | `cdp+uia` | `-` | `-` | Convert a task argument value cleanly to text without washing observed UI output. |
| `name_of(ctx: 'IdlocSession', target: 'str | Element') -> 'str'` | `core` | `cdp+uia` | `-` | `NOT_FOUND, AMBIGUOUS` | Return accessible visible name of target element. |
| `op_begin(ctx: 'IdlocSession', op_name: 'str') -> 'int'` | `core` | `cdp+uia` | `-` | `-` | Start a flat top-level action or `snapshot:<step_id>` span with monotonically increasing op_seq. |
