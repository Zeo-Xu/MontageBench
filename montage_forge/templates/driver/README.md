# `templates/driver/`: App Driver Templates

| File | Target Forms | Base Class |
|---|---|---|
| [web_cdp_driver.py](web_cdp_driver.py) | Tool sites / Single web apps / SaaS / Electron (CDP) | `tools/lib/mech_base.py` (`CDPMechanic`) |
| [uia_driver.py](uia_driver.py) | Native desktop apps (UIA) | `tools/lib/mech_base.py` (`UIAMechanic`) |

## Usage

Copy the matching template to `<workspace>/mech/<app>_driver.py` and fill in every app-specific section marked in the template. **Never copy readkit modules** (`readkit.py`, `readkit_js.py`, `read_stable.py`, `mech_base.py`) into the app workspace: the host imports them directly from `tools/lib/`, and the Forge VM receives them at runtime via `tools/lib/deploy_readkit.py`.

## Mandatory Declarations (Enforced by Gate A: `tools/gates/driver_lint.py`)

- `DRIVER_VERSION`: semantic version string for the driver.
- `VIS_MAP`: visibility map for snapshot fields (set to `ALL_VISIBLE` if every field is unconditionally visible — never omit it).
- `FIELD_READERS`: mapping from each field name to its append-only list of reader versions.
- **Implement `read_raw()` only — never override `snapshot()`**: the base-class template method uniformly performs canonicalization → masking → `readkit.finalize_snapshot` → per-step `_nv` emission (emitting `[]` when no fields are hidden).

## Recommended Declarations (Warning Level)

- `OP_CONTROLS`: mapping from each operation to its primary control identifier (aligned with `op_controls` in `fields.json`).
- `TIMED_WRITERS`: list of timed write operations (set to `[]` if none).

## Append-Only Reader Upgrades

To fix a field reader, add a new method (e.g., `rd_<field>_v2`) and append `{"v": 2, ...}` to `FIELD_READERS[field]`, **leaving all prior versions untouched** so frozen bundles reproduce deterministically under their pinned reader version. `receipts.register_readers` stores each version's `src_sha` in `fields.json`; `driver_lint.py` rejects any in-place edit to an already-registered reader version.

## Account-Preference Baseline (SaaS & Account-Based Apps)

For SaaS and logged-in applications, declare `ACCOUNT_PREFS_BASELINE = {<pref>: <known_value>}` covering account-level toggles that survive `reset()` and may be mutated during probing or signing (e.g., card label visibility, colorblind mode, keyboard shortcuts, pinned sidebar/switcher, theme, language, date format):

1. Implement `read_account_prefs()` and `set_account_pref(pref, value)` (writing via genuine native UI input).
2. Call `self.ensure_account_prefs()` at the end of `reset()`: it reads current values, resets any drifted preferences, re-reads to verify, and raises an error (voiding the run) if any preference cannot be restored.
3. The template method logs the verified baseline into step 0's snapshot under `_env.account_prefs`, which preflight check ⑬ verifies for completeness and consistency across runs.
4. Set `ACCOUNT_PREFS_BASELINE = None` for account-free tool sites or desktop apps whose full data directory is restored on reset. When undeclared, runtime behavior, snapshot schema, and `driver_sig` remain unchanged (the baseline enters `driver_sig` only when declared).

## Stepwise Checkpoint Reading

`replay_stepwise(task)` captures a snapshot after every `do()` step (performing full reads on checkpoint steps), and `read_checkpoints(states, task)` indexes into the step matching each test's `at` specification rather than inspecting only the final state.

## CDP Accelerators and Desktop Self-Recording

- **CDP accelerators** (enabled by default in `web_cdp_driver.py`, powered by `tools/lib/cdp_fast.py`):
  - Single-roundtrip in-page stability wait (`wait_ready_inpage`, configured via `READY_SIG_JS`).
  - Fast write path (`try_fast`, configured via `FAST_OPS`).
  - Pre-recording scroll to result container (`preroll`, configured via `PREROLL_SELECTOR`).
  - None of these alter field-reading semantics, and any failure falls back automatically to the standard implementation. Set `MONTAGE_FAST_OPS=0` to disable fast write ops.
- **UIA desktop apps**: CDP accelerators do not apply (no CDP roundtrip). Heavy UIA tree reads can cause standard screen recorders to drop frames and compress video duration; `uia_driver.py` therefore includes a `rec_ffmpeg.HostRecorder` integration (`tools/lib/rec_ffmpeg.py`):
  - Implement only `_rec_call` and `_guest_get` in the driver, and forward `rec_start` / `rec_stop` in the Forge VM worker to `rec_ffmpeg.dispatch`.
  - Set `REC_CLOCK = "guest"` when snapshot `_t` timestamps originate from the Forge VM clock.
  - `web_cdp_driver.py` continues to use the standard Forge VM screen recorder.
