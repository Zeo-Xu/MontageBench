---
name: montage-forge
description: >-
  MontageForge: end-to-end automated benchmark construction and evaluation skill for real-world
  interactive applications (environment setup 00_env plus five core gated stages 10_explore–50_drive_and_view).
  Covers environment & driver setup (00_env),
  systematic UI exploration & feature-cell derivation (10_explore), real-machine dependency
  discovery (20_deps), showcase task signing & synchronized screen recording (30_showcase),
  held-out task generation, red-teaming, LLM review & dual-run ground-truth freezing (40_heldout),
  and unified ID-Locator driving, shared idloc library maintenance & Replica View packaging
  (50_drive_and_view). Every stage ends with a deterministic HMAC-signed gate (Gates A, 1, 1b, 2,
  3, 4, and 5).
---

# MontageForge Skill

**One-line summary**: Turn any live web, Electron, SaaS, or native desktop application into a verified MontageBench benchmark — demonstration videos, held-out tasks with dual-run ground truth, a single frozen ID-Locator driver, and an anti-leak Replica View taskbook — across setup (`00_env`) plus five core gated stages (`10_explore` through `50_drive_and_view`).

## End-to-End Pipeline

```text
00_env             Environment & Driver     -> Gate A  (montage-forge env doctor, preflight, driver-lint, reader-lint)
10_explore         Crawl -> Cells -> Probes -> Gate 1  (gate_pass_1.json -> Feature Gaps F)
20_deps            Dependency Discovery     -> Gate 1b (gate_pass_1b.json -> Dependency Gaps D)
30_showcase        Showcase Design & Video  -> Gate 2 + Gate 3 (gate_pass_2.json, gate_pass_3.json)
40_heldout         Held-Out & GT Freeze     -> Gate 2 Reseal + Preflight ①–⑮ -> Frozen Stage-4 Bundle
50_drive_and_view  Unified ID-Locator Drive -> Gate 4 (gate_pass_4.json: frozen single driver + idloc-lint)
                   & Replica View Taskbook  -> Gate 5 (gate_pass_5.json: 3 view audits + spot-check + pack)
```

- **Hard stage gates**: A stage only begins after the previous stage's HMAC-signed `gate_pass_*.json` passes (`montage-forge gates pass --verify <1|1b|2|3|4|5> --app .`).
- **One frozen driver for both apps (Stage 5)**: In Stage 5, you write **one** task driver using `ctx.idloc.*` logical IDs. Against the original app (`--target orig`), `idloc` resolves IDs through `drive/ORIG_MAP.tsv`. Against a candidate replica (`--target replica`), the **exact same frozen driver** resolves IDs strictly via `data-testid` (Web) or `AutomationId` (Desktop) — zero app-internal coupling and zero driver edits.
- **Public `idloc` library**: `tools/idloc/` ships 93 reusable primitives (`kernel/` + `std/`, hash-locked by `CORE.sha256`). When a genuinely generic UI primitive is missing, add a single standalone file under `tools/idloc/ext/<verb>_<object>.py` gated by `montage-forge drive idloc-lint`.

## How an Agent Uses This Skill

1. **Inspect the workspace first**: Check which `gate_pass_*.json` files exist and read `logs/PROGRESS.md` to see which stage is active.
2. **Read only the active stage's guide**: Open `stages/<active_stage>/STAGE.md`.
3. **Check `standards/` for exact rules and schemas**:
   - Stages 00–40 gates & rules: [standards/GATES.md](standards/GATES.md), [standards/JUDGING.md](standards/JUDGING.md), [standards/POLICY.md](standards/POLICY.md), [standards/SCHEMAS.md](standards/SCHEMAS.md), [standards/TIER_CONFIG.md](standards/TIER_CONFIG.md), [standards/DEP_PATTERNS.md](standards/DEP_PATTERNS.md)
   - Stage 50 gates & rules: [standards/STAGE5_GATES.md](standards/STAGE5_GATES.md), [standards/IDLOC_STANDARD.md](standards/IDLOC_STANDARD.md), [standards/IDLOC_API.md](standards/IDLOC_API.md), [standards/DRIVER_PROTOCOL.md](standards/DRIVER_PROTOCOL.md), [standards/REPLICA_VIEW.md](standards/REPLICA_VIEW.md), [standards/STAGE5_SCHEMAS.md](standards/STAGE5_SCHEMAS.md)
4. **Match the app form**: Consult [profiles/README.md](profiles/README.md) and [profiles/forms.json](profiles/forms.json).
5. **Know when to proceed vs. pause for human approval**:
   - **Stages 00–40**: Follow [standards/POLICY.md](standards/POLICY.md). Mark unresolvable items as `waiver_proposed` with real-device receipts and pause for human approval in `<app>/gate_approvals.json`; never self-approve waivers.
   - **Stage 50**: Two fixed human-in-the-loop checkpoints:
     - **`[HITL STOP #1]`** (before Gate 4): required only if `GT_FIX.tsv`, `DROPPED.tsv` (`A1`/`POLICY_EXCLUDE`), or `DA_WAIVERS.tsv` has `pending_approval`, or if 5B `anomaly_rate > 15%`.
     - **`[HITL STOP #2]`** (before Gate 5): required only if 5C `VIEW_DROP` pushes total `anomaly_rate > 15%`.
     - Never self-fill `approved_by` on human-approval records.

## Stage Routing Table

| Stage | Guide | Entry Gate | Exit Gate | Key Outputs |
|---|---|---|---|---|
| `00_env` Environment & Driver | [stages/00_env/STAGE.md](stages/00_env/STAGE.md) | App URL / installer + target env | Gate A (`montage-forge env preflight`, `montage-forge env reader-lint`) | `mech/`, `tier_config.json`, `fields.json` |
| `10_explore` Exploration | [stages/10_explore/STAGE.md](stages/10_explore/STAGE.md) | Gate A | Gate 1 (`gate_pass_1.json`) | `exploration/cells_a3.json`, `controls.json`, `gaps_F.json`, `rw_log.json` |
| `20_deps` Dependencies | [stages/20_deps/STAGE.md](stages/20_deps/STAGE.md) | Gate 1 | Gate 1b (`gate_pass_1b.json`) | `deps/dep_graph.json`, `verdicts.json`, `gaps_D.json` |
| `30_showcase` Showcase | [stages/30_showcase/STAGE.md](stages/30_showcase/STAGE.md) | Gate 1b | Gate 2 + Gate 3 (`gate_pass_2.json`, `gate_pass_3.json`) | Frozen showcase tasks, `demos/final/*.mp4`, `logs/showcase/demo_manifest.json` |
| `40_heldout` Held-Out | [stages/40_heldout/STAGE.md](stages/40_heldout/STAGE.md) | Gate 2 + Gate 3 (F/D closed or waived) | `gate2-heldout`, `montage-forge heldout preflight` (`exit 0`) | `tasks/ledger.json`, `oracle_generation/`, `demos/*.mp4`, `judge_version.json` |
| `50_drive_and_view` Drive & View | [stages/50_drive_and_view/STAGE.md](stages/50_drive_and_view/STAGE.md) | Gates 1, 1b, 2, 3 + `montage-forge drive doctor` | Gate 4 (`gate_pass_4.json`) + Gate 5 (`gate_pass_5.json`) | Frozen `drive/drivers/`, `drive/LOCKED.tsv`, `taskbook/{GIVEN_TASK.md,id_kit/{REPLICA_VIEW.tsv,SHA256SUMS}}`, `FREEZE.md` |

## Quick Reference Map

| Path | What It Covers |
|---|---|
| [README.md](README.md) | Overview, installation, Agent Skill mounting, and full CLI summary |
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | Step-by-step walkthrough (full Stages 00–50, standalone Stage 50, replica evaluation, `idloc/ext/`) |
| [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | Local Chrome/Electron CDP, Docker, Windows Forge VM (UIA), `reset_hook`, and env vars |
| [standards/GATES.md](standards/GATES.md) | Normative definitions of Gates A, 1, 1b, 2, 3, and Held-Out preflight |
| [standards/STAGE5_GATES.md](standards/STAGE5_GATES.md) | Normative definitions of Stage 50 Gate 4 & Gate 5, split `UNJUDGED.tsv` anchoring, and HITL stops |
| [standards/POLICY.md](standards/POLICY.md) | Waivers, visibility (`_nv`), secret masking, review overrides, and HITL rules |
| [standards/IDLOC_STANDARD.md](standards/IDLOC_STANDARD.md) | `idloc` 3-layer design (`kernel`/`std`/`ext`), `CORE.sha256`, 6 lint rules, locator & `state_rules` DSL |
| [standards/IDLOC_API.md](standards/IDLOC_API.md) | Auto-generated catalog of all 93 public `idloc` primitives (regenerate via `montage-forge drive api-index`) |
| [standards/DRIVER_PROTOCOL.md](standards/DRIVER_PROTOCOL.md) | Single frozen driver layout, `da` static audit, dual-run `lock`, `DEAD_PATHS`, and `spot-check` |
| [standards/REPLICA_VIEW.md](standards/REPLICA_VIEW.md) | 7-column `REPLICA_VIEW.tsv` rules, `desc_check` quote rule, `VIEW_DROP`, strict whitelist, and anti-leak checks |
| [standards/STAGE5_SCHEMAS.md](standards/STAGE5_SCHEMAS.md) | Exact TSV headers, JSON schemas, closed vocabularies, and worked 3-control Stage 5 example |
| [tools/README.md](tools/README.md) | Complete tool inventory, `must` vs. `ref` classes (`tool_classes.json`), and test runners |

## CLI & Safety Rules

- Always call tools via `<SKILL_ROOT>/tools/bin/montage-forge` from the app workspace root. `montage-forge` exports `MONTAGE_FORGE_ROOT` automatically.
- **Shared tools (`tools/lib/tool_classes.json`)**:
  - **`must`** tools (gates, comparators, judging core, readkit, Stage 5 linters/auditors): never copy or edit silently inside an app workspace.
  - **`ref`** tools (crawlers, designers, templates, runtime helpers): freely customizable per app under `app_tools/`.
- **`idloc` core protection**: Never edit `tools/idloc/kernel/` or `tools/idloc/std/` during app work (`CORE.sha256` blocks tampering). Put reusable new primitives in `tools/idloc/ext/<verb>_<object>.py` and run `montage-forge drive idloc-lint`.
- **No leaked secrets or internal data**: Keep test accounts in a gitignored local config file, mask secrets before recording ([POLICY.md](standards/POLICY.md)), and never put `ORIG_MAP.tsv`, `idcheck.py`, or held-out tasks inside `taskbook/`.
