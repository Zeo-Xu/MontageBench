# Goal: Build Complete End-to-End MontageForge Benchmark & Taskbook (`00_env` -> `50_drive_and_view`) for `{APP}`

> Full end-to-end MontageForge session prompt covering setup (`00_env`) plus five core stages (`10_explore` -> `20_deps` -> `30_showcase` -> `40_heldout` -> `50_drive_and_view`). Replace `{APP}`, `{FORM}`, `{PREFIX}`, and `{SKILL}` before starting your agent.

## Context
- **Target app**: `{APP}` (`form`: `{FORM}`, Stage 5 ID prefix: `{PREFIX}`)
- **Skill root**: `{SKILL}` (`export MONTAGE_FORGE_ROOT="{SKILL}"`, `export PATH="{SKILL}/tools/bin:$PATH"`)
- **Workspace**: current directory (`montage-forge env init --app {APP} --form {FORM}` if not yet initialized)
- **Entry manual**: Read `{SKILL}/SKILL.md` first, then read only the active stage's `STAGE.md` (consulting `{SKILL}/standards/*.md` for rules and schemas).

## Stage Sequence
1. **Stage 00 (`00_env`)**: Bring up the target environment, write the app driver in `mech/` from `templates/driver/`, and pass `montage-forge env preflight --app . --stage explore --live` plus `montage-forge env reader-lint --app .` (Gate A).
2. **Stage 10 (`10_explore`)**: Crawl until saturation (`montage-forge explore saturation`), derive feature cells (`montage-forge explore cells`), probe controls (`montage-forge explore probe` / `conclude`), and pass `montage-forge gates gate1` (`gate_pass_1.json`).
3. **Stage 20 (`20_deps`)**: Build dependency candidates, merge equivalence classes, sign on the live app (`montage-forge deps sign`), build the labeled dependency graph (`montage-forge deps graph`), and pass `montage-forge gates gate1b` (`gate_pass_1b.json`).
4. **Stage 30 (`30_showcase`)**: Design, sign, and screen-record showcase tasks (`montage-forge showcase sign`), prune to a minimal cover (`montage-forge showcase prune`), pass `montage-forge gates gate2` (`gate_pass_2.json`) and `montage-forge showcase seal` (`gate_pass_3.json`), export `logs/showcase/demo_manifest.json` (`montage-forge showcase manifest`), and export flat videos (`montage-forge showcase demos export --app . --out ./demos`).
5. **Stage 40 (`40_heldout`)**: Build the held-out catalog and gap ledger (`montage-forge heldout gen`, `montage-forge heldout gapbook`), sign tasks on the live app (`montage-forge heldout sign`), pass mutant/selfcheck/redteam/LLM review checks, reseal with `montage-forge gates gate2-heldout --app .`, stamp `judge_version.json` (`montage-forge heldout freeze-stamp --app . --out ./judge_version.json`), and pass `montage-forge heldout preflight` (`exit 0`).
6. **Stage 50 (`50_drive_and_view`)**:
   - **Step 0**: Run `montage-forge drive doctor --app .`, `montage-forge drive nv-queue --app .`, and `montage-forge drive api-index`.
   - **5A (Inventory & Probe)**: Initialize `drive/runtime_profile.json`, fill `drive/{ID_TABLE,ORIG_MAP,GESTURES}.tsv`, and run `montage-forge drive probe-ids --app .`.
   - **5B (Single Frozen Driver & Gate 4)**: Build `drive/drivers/{ops,fields,tasks/<id>}.py` using `ctx.idloc.*` (check `standards/IDLOC_API.md` first; add missing generic primitives only as standalone files under `tools/idloc/ext/` gated by `montage-forge drive idloc-lint`), pass `montage-forge drive da --all`, lock every planned held-out task via `montage-forge drive lock --task <id>`, run `montage-forge drive dead-paths` and `montage-forge drive strict-rules`, pause at `[HITL STOP #1]` if triggered, then pass `montage-forge gates gate4 --app .` (`gate_pass_4.json`).
   - **5C (Replica View, Audits & Gate 5)**: Run `montage-forge view build --app .`, edit **only** `view/REPLICA_VIEW.candidate.tsv`, run `montage-forge view sync-evidence --approve-reviewed --app .`, pass `montage-forge view contract`, `montage-forge view audit`, `montage-forge drive spot-check --app .` (add `--live-rerun` for Layer-2 live sample reruns), `montage-forge view pack`, and `montage-forge view pack-audit`, pause at `[HITL STOP #2]` if triggered, then pass `montage-forge gates gate5 --app .` (`gate_pass_5.json`).

## Done Criteria
- `montage-forge gates pass --verify <stage> --app .` exits `0` for every stage: `1`, `1b`, `2`, `3`, `4`, and `5`.
- `montage-forge heldout preflight --app .` exits `0`.
- `taskbook/{GIVEN_TASK.md, id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}}` passes strict whitelist & anti-leak `montage-forge view pack-audit --app .` (`exit 0`).
- `drive/spot_check_report.json` reports `all_passed: true` matching the frozen `drive/LOCKED.tsv`.
