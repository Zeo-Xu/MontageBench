# Stage 0: Environment & Driver (`00_env`)

> Gate conditions: [GATES.md — Gate A](../../standards/GATES.md) · Policy: [POLICY.md](../../standards/POLICY.md).

## Pre-Work Checks (Mandatory)

Before crawling, confirm and record one line for each in `logs/PROGRESS.md`:
1. **Admission Hygiene**: Confirm the target app's core flow is accessible on the test account/build without CAPTCHA/anti-bot walls and complies with applicable Terms of Service / EULA for automated single-account testing.
2. **CLI Check**: Run `montage-forge version` and `montage-forge env doctor` to confirm the active MontageForge root and runtime dependencies.

## Inputs
- Target app installer or URL.
- Dedicated synthetic test account (for login-required apps, stored in a local gitignored config file).
- Initial application form classification (see [profiles/README.md](../../profiles/README.md)).

## Steps

1. **Initialize the workspace**:
   Run `montage-forge env init --app <name> --form <form>` to scaffold `tier_config.json`, `fields.json`, and `skill_version.json` (see [SCHEMAS.md](../../standards/SCHEMAS.md)).
2. **Provision the target environment**:
   Follow [docs/ENVIRONMENT.md](../../docs/ENVIRONMENT.md) to set up a local Chrome/Electron CDP instance, isolated Docker container, or Windows Forge VM.
3. **Determine application form and automation channel**:
   Classify the app form (`toolsite`, `single_webapp`, `saas`, `web_local`, `electron`, `native`, `tool_hub`). Use CDP for Web / SaaS / Electron and Windows UIA for native desktop; if UIA shows a single opaque pane on Electron/Chromium, relaunch with `--force-renderer-accessibility`. Record channel probe outcomes in `exploration/substrate_probe.md`.
4. **Implement the Mechanic driver (`mech/`, `guest/`)**:
   - **Contract**: Implement `reset`, `do`, `snapshot`, `showing` (and optionally `start_recording`, `stop_recording`, `health`, `prepare`, `replay`, `input_health`). See [templates/driver/README.md](../../templates/driver/README.md).
   - **Deploy shared readkit at runtime**: Do not copy readkit into the app workspace — deploy via `montage-forge lib deploy-readkit` (`RK2_JS` / `uia_visible2`). Pre-read stability waiting is handled automatically.
   - **Stepwise snapshotting**: Drivers must snapshot step-by-step. Register timed writers (auto-lock, clipboard auto-clear, auto-save) in `tier_config.wait_stable.timed_writers`.
   - **Read Contract**: bounded result container (`RK.resultScope`), rendered display text only, emit `_nv` on every step, type-and-verify readback (never via system clipboard when Paste ops exist), `$CLIP` via `resolve_clip`, entity lookup by ID with `_dup` on collisions, `_env` in `states[0]`, and clean-slate `reset()` (including sidebar layout and `ACCOUNT_PREFS_BASELINE` for SaaS).
   - **Primary control binding**: Declare each op's primary control in `fields.json` (`op_controls`) and include a `reload` op in `mech/ops.json`.
5. **Configure `tier_config.json` and `fields.json`**:
   Keep template defaults intact and fill in explicit declarations (see [TIER_CONFIG.md](../../standards/TIER_CONFIG.md)):
   - `showcase.writer_alt_cross_page_guard: true` (do not disable).
   - `reader_scope_lint: "blocking"` — Do not delete or change to `"report"` or `"off"`; run `montage-forge env reader-lint --app .` and fix all `high` findings.
   - **Dynamic reach-scope probe**: Open `tools/runtime/reader_scope_fixture.html` in the target browser without scrolling, capture one snapshot JSON, and run `montage-forge env reader-probe --app . --snap <json> --mode blocking`.
   - `nondeterministic_readers: []` — declare any site-side reader with index lag or external non-determinism with a persisted evidence path.
   - `present_norm: {}` (in `fields.json`) + `present_norm_enforce: true` — declare the presentation-normalization tier per scored field (`"none"`, `"separator_ws_insensitive"` with explicit `separators`, etc.; avoid `"ws_insensitive"` shortcuts).
6. **Pass Gate A**: Run `montage-forge env preflight --stage explore --live` and `montage-forge gates driver-lint --app .`.

## Commands

| Action | Command |
|---|---|
| Check local & live environment | `montage-forge env doctor [--guest <url>] [--cdp <url>]` |
| Initialize app workspace | `montage-forge env init --app <name> --form <form>` |
| Check CLI version & root | `montage-forge version` |
| Driver static lint | `montage-forge gates driver-lint --app .` |
| Gate A preflight | `montage-forge env preflight --stage {explore\|deps\|showcase\|heldout} [--live]` |
| Static reach-scope lint | `montage-forge env reader-lint --app .` |
| Dynamic reach-scope probe | `montage-forge env reader-probe --app . --snap <snap.json> --mode blocking` |
| Deploy shared readkit | `montage-forge lib deploy-readkit --endpoint <url>` (or `--dest <path>`) |

## Exit Gate & Handoff to Stage 1
- **Exit Gate**: [GATES.md — Gate A](../../standards/GATES.md) (re-verified before every subsequent stage).
- **Handoff**: `mech/` + `guest/` driver and `mech/ops.json` (with `reload`), `tier_config.json`, `fields.json`, `exploration/substrate_probe.md`, and `skill_version.json`.
