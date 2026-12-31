# Application Form Profiles (`profiles/`)

Machine-readable defaults for all seven application forms live in [forms.json](forms.json) (selected via `tier_config.json["form"]` and overridable per app in `tier_config.crawl_saturation` / `tier_config.deps_cfg`). This guide summarizes the form-specific differences only; general stage rules live in `stages/` and `standards/`.

---

## 1. Form Parameter Summary (`forms.json`)

| Form | Primary Channel | Crawl Rounds (`min / cap`) | Right-Click Probe | Dep Candidate Sources | Class Merge | State Model (`statemodel`) | Feature-Cell Hard Cap |
|---|---|---|---|---|---|---|---|
| `toolsite` / `single_webapp` | Browser CDP | `2 / 3` | Off | Footprint + Trace + Combo (`cap=3`) | On | Off | `300` (`target=270`) |
| `tool_hub` | Browser CDP | `2 / 3` | Off | Footprint + Trace (`deps_scope=tool_hub`) | On (`op`) | Off | `300` (`target=270`) |
| `web_local` | Browser CDP | `2 / 3` | Off | Footprint + Trace + Combo | On | On | `300` (`target=270`) |
| `electron` | Electron CDP (UIA fallback) | `2 / 4` | Off | Footprint + Trace + Combo | On | On | `300` (`target=270`) |
| `saas` | Browser CDP | `3 / 5` | Off | Footprint + Reload | Off | Off | `300` (`500` w/ approval) |
| `native` | Windows UIA + Win32 `SendInput` | `2 / 4` | On | Footprint + Combo | On | On | `300` (`500` w/ approval) |

Convergence threshold is unified at `thr = 0.02` (< 2% new units in a round). Full crawl runs whenever pre-crawl estimated cells `< 400`.

---

## 2. Form-Specific Playbooks

### `toolsite` & `single_webapp`
- **Topology**: Identify single-screen tools, multi-page directories (one drill-down level), and rich-editor apps (cover `contenteditable`, `[role="textbox"]`, CodeMirror/Monaco).
- **Candidate cap (`combo_view_cap = 3`)**: Retains the top-3 overlapping read views per writer plus reload views and at least 1 candidate per read view to avoid combinatorial blow-up across multi-format outputs.
- **Key hygiene**: Scope result containers (`RK.resultScope`) so adjacent recommendation cards never leak into snapshots; merge homogeneous selectors (units, currencies, countries) after stripping page prefixes; let readkit filter live-clock fields automatically.

### `tool_hub`
- **Scope**: Multi-tool hubs hosting many parallel tool templates. Use `montage-forge explore scope` to select representative pages (`one_per_template: true`) up to the 270 target / 300 hard cap.
- **Dependencies (`deps_scope = "tool_hub"`)**: Discover intra-tool dependencies (same-page + reload) and shared site-wide state (theme/locale/cookie traces) without generating cross-tool combinatorial pairs.

### `saas`
- **State & accounts**: Use dedicated synthetic test accounts and build setup/assertions exclusively around driver-created objects. Restore sidebar layout and baseline account preferences inside `reset()` (`ACCOUNT_PREFS_BASELINE`).
- **Paging & persistence**: Split stateful views by precondition (`main`, `main@selected`, `main@opened`) and map them in `fields.json` (`page_alias`). Always wait for server save confirmation before triggering a reload.
- **Crawl & deps**: `new_view_as_page = true` registers newly uncovered views as explicit precondition pages. Dataflow tracing is off; complete `op_controls` mapping before dependency discovery. Out of scope: multi-user real-time collaboration and third-party external integrations.

### `electron` & `web_local`
- **Channel**: Attach via `--remote-debugging-port`; if disabled by an Electron fuse, fall back to UIA with `--force-renderer-accessibility`.
- **Editors & persistence**: For custom-caret canvas/contenteditable editors, route data writes through the app's scripting API if synthetic typing is dropped, and UI controls through real mouse input. Verify genuine reload persistence via a changed `performance.timeOrigin` or process PID (excluding `bfcache`). Ensure `reset()` clears local storage, IndexedDB, local files, and Trash.

### `native` (Windows Desktop)
- **Channel**: Windows UIA (`comtypes`) + Win32 `SendInput` inside an unlocked interactive desktop session at fixed `1280 × 800`, 100% DPI scaling.
- **Right-click & menus**: `rightclick = true` enables context-menu probing; exclude native OS Print/Open/Save dialogs via the danger wordlist and dismiss transient dialogs after every step. Use `tools/lib/rec_ffmpeg.py` for synchronized CFR screen recording when heavy UIA trees slow capture.
- **Factorized signing**: Stateful entity-centric desktop and Electron/local-persistence apps enable `deps/statemodel.json` by default; automatic holdout validation (`deps/deps_mode_auto.json`, >= 94% agreement across >= 60 predictable samples) governs whether factorized two-stage signing activates.
