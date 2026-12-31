# Goal: Execute MontageForge Stage 5 (`50_drive_and_view` — Drive & View) for `{APP}`

> Standalone MontageForge Stage 5 session prompt. Run inside a Frozen Stage-4 Bundle app workspace (`00_env` -> `40_heldout` complete) or a standalone Stage 5 workspace. Replace `{APP}`, `{PREFIX}`, and `{SKILL}` before launching your agent.

## Context
- **Target app**: `{APP}` (ID prefix: `{PREFIX}`)
- **Skill root**: `{SKILL}` (`export MONTAGE_FORGE_ROOT="{SKILL}"`, `export PATH="{SKILL}/tools/bin:$PATH"`)
- **Workspace**: current directory (contains upstream read-only Stage 0–4 outputs: `tasks/ledger.json`, `oracle_generation/`, `demos/*.mp4`, `gate_pass_{1,1b,2,3}.json`, `judge_version.json`)
- **Entry manual**: read `{SKILL}/SKILL.md` first, then `{SKILL}/stages/50_drive_and_view/STAGE.md`, consulting `{SKILL}/standards/*.md` as normative ground truth.

## Stage Sequence
1. **Step 0 (Upstream Verification)**: run `montage-forge drive doctor --app .`, verify `gate_pass_{1,1b,2,3}.json` via `montage-forge gates pass --verify` (if present), verify flat `demos/*.mp4`, run `montage-forge drive nv-queue` and `montage-forge drive api-index`.
2. **Stage 5A (Inventory & Pre-Probe)**: inventory held-out + in-scope showcase controls with distinguishing params; initialize `drive/runtime_profile.json`; populate `drive/{ID_TABLE,ORIG_MAP,GESTURES}.tsv`; run `montage-forge drive probe-ids` into `view/inventory_probe.json`. Never skip ID creation or pre-drop controls on 5A absence warnings.
3. **Stage 5B (Single Frozen Driver, `idloc` & Lock)**:
   - Look up `standards/IDLOC_API.md` first. App workflows go to `drive/drivers/local_*.py`; original quirks go to `drive/ORIG_MAP.tsv`; genuine missing generic primitives go to standalone `tools/idloc/ext/<verb>_<object>.py` gated by `montage-forge drive idloc-lint` (`CORE.sha256` read-only).
   - Build `drive/drivers/{__init__.py, ops.py, fields.py, tasks/<id>.py}`, pass `montage-forge drive da --all`, lock every planned held-out task via `montage-forge drive lock --task <id>`, run `montage-forge drive dead-paths` and `montage-forge drive strict-rules`.
   - If any `pending_approval` exists or 5B `anomaly_rate > 15%`, **pause at `[HITL STOP #1]`** and present the structured approval summary; otherwise run `montage-forge gates gate4 --app .` (add `--standalone` if running without upstream `gate_pass_{1,1b,2,3}.json`).
4. **Stage 5C (Replica View, Audits, Spot-Check & Freeze)**:
   - Follow the single-direction flow: `montage-forge view build` -> edit ONLY `view/REPLICA_VIEW.candidate.tsv` (and record confirmed absences in `drive/UNJUDGED.tsv` then re-run `build`) -> `montage-forge view sync-evidence --approve-reviewed` -> `montage-forge view contract` -> `montage-forge view audit` -> `montage-forge drive spot-check --app .` (add `--live-rerun` for Layer-2 live sample reruns) -> `montage-forge view pack` -> `montage-forge view pack-audit`.
   - If 5C `VIEW_DROP` pushes `anomaly_rate > 15%`, **pause at `[HITL STOP #2]`**; otherwise run `montage-forge gates gate5`.

## Done Criteria
- `montage-forge gates pass --verify 4` and `montage-forge gates pass --verify 5` both exit `0`.
- `taskbook/{GIVEN_TASK.md, id_kit/{REPLICA_VIEW.tsv, SHA256SUMS}}` passes strict whitelist & anti-leak `montage-forge view pack-audit` (`rc=0`).
- `drive/spot_check_report.json` shows `all_passed: true` matching the frozen `drive/LOCKED.tsv`.
