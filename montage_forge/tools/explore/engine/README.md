# `engine/` — Application-Agnostic State-Graph Crawler

`tools/explore/engine/` implements the Stage 1 interactive UI crawler shared across browser (CDP), native desktop (UIA), and offline simulation backends.

## Module Overview

```text
matrix.py             Entry (E1–E12) × Precondition (P0–P5) matrix; SHAPE_MATRIX expansion by app shape;
                      structural_na (e.g., row entries at P0 with no objects); MIN_ACTIONS / MUST_HAVE_NEW
engine.py             Engine(backend, profile, out_dir).run_cell(surface, E, P, seed, prev_inventory) / run_matrix()
                      Loop: enum -> select_targets(E) -> before fine -> act -> settle -> kill_dialogs ->
                            after fine -> fine_delta -> feed newly discovered elements back into inventory (closure)
                      - Controls revealed on hover are immediately clicked and their menus enumerated
                      - Transient overlays are dismissed with Escape
                      - E6 (shortcuts) focuses an anchor row before sending keys, skips danger_keys, and sets budget >= |shortcuts|
                      - Convergence: re-run with a new seed; newly discovered de-datafied keys over union
                        (stripping user-data names on row/nav/rowmenu) is < 2% (`thr`)
backend_base.py       Backend contract: enum / fine / coarse / act / reset / goto / screenshot (+ optional kill_dialogs), fine_delta()
backend_cdp.py        Web & Electron: read-only ENUM_JS / FINE_JS / COARSE_JS; actions via real guest input
                      (click / dblclick / rclick / glideto / hotkey / drag)
backend_uia.py        Native desktop: get_window_state().elements -> same contract; prefers do_action(invoke), falls back to guest input coordinates
backend_sim.py        Offline simulator (object-style app: sidebar, rows, context menu, hover buttons, shortcuts,
                      quick-add syntax, settings page) used as a regression fixture for the engine
```

## Outputs and Completion

- Each crawled `(surface, E, P)` cell writes:
  - `exploration/runs/<surface>__<E>_<P>.jsonl` — one JSON record per action (`before`/`after` coarse state, `ctrl`, `action`, `arg`, `fine_delta`, `new_elements`, `shot`).
  - `exploration/runs/<surface>__<E>_<P>.meta.json` — summary metadata (`rounds`, `inventory`, `converged`, `budget_exhausted`).
- Do **not** treat `meta.converged` alone as stage completion. Stage 1 stop-crawl convergence and closure are verified deterministically by `montage-forge explore saturation` (`tools/explore/saturation.py`) and **Gate 1** (`montage-forge gates gate1`, `tools/gates/explore_gate1.py`).

## Integrating a New Application

Only a `profile.json` and a `Backend` instance are required:

1. **Write `profile.json`**: Define `shape`, `roles` (`nav_item`, `object_row`, `quick_add`, `settings_tab`, `toolbar_btn`, `opener` for `E2`/`E8`, `data_roles`), `vocab` (`shortcuts` and `quickadd_tokens` from official docs, plus `danger_keys`), and `precond_recipes` (operation sequences for `P1..P5` executed by `backend.op_fn`).
2. **Instantiate a backend**:
   - **CDP**: `CDPBackend(evaljs, input_fn, offy=0, reset_fn=None, goto_fn=None, shot_fn=None, op_fn=None)` — override `enum()` if needed to attach app-specific semantic roles.
   - **UIA**: `UIABackend(get_state, input_fn, do_action, ...)`
3. **Run exploration**: Execute `Engine(backend, profile, "exploration").run_matrix()` (or via `montage-forge explore crawl-cell`), then run `montage-forge explore saturation` and `montage-forge gates gate1`.

## Engine Hardening & Lessons Learned

The following edge cases observed on real web applications are built directly into the engine and CDP backend:

- **Hover-only row menus**: Some apps expose no right-click menu and instead reveal a row handle only on hover. The engine's hover closure immediately clicks revealed handles and enumerates their menus.
- **Click-expanded submenus (2nd-level closure)**: Inside an opened row menu, items ending with `…` / `...` (or matching `profile.roles.submenu_opener`) are clicked and enumerated recursively (e.g., `Convert to…` / formatting submenus). These are recorded with `action = "click(submenu)"` and `via = ("hover>click>submenu", parent)` so they are not missed outside accidental drag/drop paths.
- **Intermediate opener menus**: `_open_entry` records controls visible along multi-level opener paths (e.g., `⋮ → Settings`, where the `⋮` menu itself holds Undo, Redo, Help, etc.) into the cell inventory with `via = ("opener", step)` so intermediate entries remain in the denominator.
- **Empty-node deletion fallback**: Empty-title rows may omit *Delete* from the row menu; use shortcut or API fallbacks in `reset()`.
- **Shortcut safety and focus**: Single-key actions do not parse chorded shortcuts — use `hotkey`. Editing shortcuts require row focus. Destructive or blocking chords (e.g., native print/open/save dialogs `Ctrl+P`/`O`/`S` that block the CDP renderer thread) are guarded via `danger_keys`, `kill_dialogs`, and `reset()`.
- **De-datafied convergence keys**: Changing seeds selects different rows, changing user-data titles in inventory keys. Comparing de-datafied keys prevents false non-convergence.
- **Shortcut budget floor**: If the E6 action budget is smaller than the shortcut table length, every round discovers new shortcuts and never converges; keep `budget >= len(shortcuts)`.
- **Icon-only button alignment (`backend_cdp.FINE_JS`)**: Icon-only buttons (`<button><svg class="fa-house">`) previously produced empty-text `button|#N` keys in `FINE_JS` while `ENUM_JS` labeled them `icon|fa-house`, creating spurious unclosed elements. `FINE_JS` now extracts inner `fa-*` icon names with `role = "icon"` to match `ENUM_JS`.
