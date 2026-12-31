# MontageForge

**MontageForge** is an open-source, end-to-end automated benchmark construction and evaluation skill for **MontageBench** (Stages `00_env` through `50_drive_and_view`).

Given any live interactive application — a web tool, SaaS web app, Electron app, or native Windows desktop app — MontageForge guides an AI coding agent (or human engineer) through environment setup (`00_env`) plus five core gated stages (`10_explore` through `50_drive_and_view`):
1. **Explore** the UI systematically and derive feature cells (`10_explore`).
2. **Discover** cross-view and persistence dependencies on the live app (`20_deps`).
3. **Record** minimal-cover showcase demonstration videos (`30_showcase`).
4. **Generate & freeze** held-out tasks, red-team checks, and dual-run ground truth (`40_heldout`).
5. **Drive & package** a single frozen ID-Locator driver (powered by the shared 93-API `idloc` library) plus an anti-leak, 7-column **Replica View** taskbook so candidate replicas can be evaluated with zero driver edits (`50_drive_and_view`).

Every stage ends with a deterministic, HMAC-signed gate (`Gate A`, `Gate 1`, `Gate 1b`, `Gate 2`, `Gate 3`, `Gate 4`, `Gate 5`).

---

## End-to-End Pipeline

```text
00_env             Environment & Driver    -> Gate A  (montage-forge env doctor, preflight, driver-lint, reader-lint)
10_explore         Crawl -> Cells -> Probe -> Gate 1  (gate_pass_1.json -> Feature Gaps F)
20_deps            Dependency Discovery    -> Gate 1b (gate_pass_1b.json -> Dependency Gaps D)
30_showcase        Showcase Design & Video -> Gate 2 + Gate 3 (gate_pass_2.json, gate_pass_3.json)
40_heldout         Held-Out & GT Freeze    -> Gate 2 Reseal + Preflight ①–⑮ -> Frozen Stage-4 Bundle
50_drive_and_view  Single ID-Locator Drive -> Gate 4  (gate_pass_4.json: idloc-lint, da, dual-run lock)
                   & Replica View Taskbook -> Gate 5  (gate_pass_5.json: 3 view audits, spot-check, pack)
```

---

## Why MontageForge Is Ready Out of the Box

- **Zero mandatory pip packages**: All core gates, comparators, offline test suites, and the Stage 50 `idloc` CDP engine (with built-in RFC 6455 WebSocket client) run on **Python 3.10+ standard library only**.
- **Single-machine & infrastructure-agnostic**: Works with a local Chrome/Chromium/Electron window (zero VMs), an isolated Docker container, or a Windows Forge VM (native UIA).
- **One frozen driver for original + replica**: Write task drivers once against logical IDs (`ctx.idloc.*`). `--target orig` maps IDs via `drive/ORIG_MAP.tsv`; `--target replica` resolves canonical `data-testid` / `AutomationId` attributes directly — no driver rewrites and no reliance on app-internal code.
- **Modular `idloc` library**: `tools/idloc/` ships 93 generic primitives across Web CDP and Windows UIA (`CORE.sha256` locked). Add missing generic primitives as single-file extensions under `tools/idloc/ext/` verified by `montage-forge drive idloc-lint`.
- **Two complete offline verification suites**: `montage-forge lib test` (Stages 00–40) and `montage-forge lib test-stage5` (Stage 50 + loopback CDP protocol test).

---

## Quickstart (5 Minutes)

### 1. Put `montage-forge` on `PATH` and Run Diagnostics
Requires **Python 3.10+** and `bash`:
```bash
export MONTAGE_FORGE_ROOT="$(pwd)"
export PATH="$MONTAGE_FORGE_ROOT/tools/bin:$PATH"

montage-forge version
montage-forge env doctor
montage-forge drive doctor
```

Install optional packages if you need `websocket-client` acceleration, Windows UIA (`comtypes`), or screen recording / frame verification helpers:
```bash
pip install -r requirements.txt
```

### 2. Run Both Offline Test Suites
```bash
montage-forge lib test           # Stages 00–40 unit & regression tests
montage-forge lib test-stage5    # Stage 50 + idloc + loopback CDP end-to-end tests
```

### 3. Start Building (Full Pipeline or Standalone Stage 50)
- **Full Stages 00–50**:
  ```bash
  montage-forge env init --app my_app --form single_webapp --root ./workspaces
  cd ./workspaces/my_app
  ```
  Then follow [docs/QUICKSTART.md](docs/QUICKSTART.md) with [templates/session/GOAL_full.md](templates/session/GOAL_full.md).
- **Standalone Stage 50 (already have a frozen Stage 4 bundle or custom task suite)**:
  Follow [docs/QUICKSTART.md §3](docs/QUICKSTART.md#3-standalone-stage-50-fast-path) with [templates/session/GOAL_stage5.md](templates/session/GOAL_stage5.md).

---

## Mounting MontageForge as an Agent Skill

MontageForge is a standard `SKILL.md`-rooted skill ready for Claude Code, Codex, Cursor, or any coding agent:

- **Claude Code**:
  ```bash
  mkdir -p ~/.claude/skills
  ln -s "$MONTAGE_FORGE_ROOT" ~/.claude/skills/montage-forge
  ```
  Open Claude Code inside your app workspace and give it:
  - [templates/session/GOAL_full.md](templates/session/GOAL_full.md) for the full run (`00_env` → `50_drive_and_view`), or
  - [templates/session/GOAL_stage5.md](templates/session/GOAL_stage5.md) for Stage `50_drive_and_view` standalone.
- **Codex / Cursor / Other Agents**:
  Point the agent to `$MONTAGE_FORGE_ROOT/SKILL.md`, export `MONTAGE_FORGE_ROOT` and `PATH="$MONTAGE_FORGE_ROOT/tools/bin:$PATH"`, and supply the chosen `GOAL_*.md` template.
- **LLM CLI for Stage 40**:
  Configure any stdin→stdout JSON LLM CLI wrapper via `MONTAGE_LLM_CMD`:
  ```bash
  export MONTAGE_LLM_CMD="python3 /path/to/your_llm_cli.py"
  ```

---

## Directory Layout

| Path | Purpose |
|---|---|
| [SKILL.md](SKILL.md) | Primary agent entry manual and stage routing table (`00_env`–`50_drive_and_view`) |
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | End-to-end walkthrough, standalone Stage 50 path, replica evaluation, and `idloc/ext/` workflow |
| [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | Local Chrome/Electron CDP, Docker, Windows Forge VM (UIA), `reset_hook`, and env vars |
| [stages/](stages/) | Stage playbooks (`STAGE.md`) for `00_env`, `10_explore`, `20_deps`, `30_showcase`, `40_heldout`, and `50_drive_and_view` |
| [standards/](standards/) | Normative specs for Stages 00–40 (`GATES`, `JUDGING`, `POLICY`, `SCHEMAS`, `TIER_CONFIG`, `DEP_PATTERNS`) and Stage 50 (`STAGE5_GATES`, `IDLOC_STANDARD`, `IDLOC_API`, `DRIVER_PROTOCOL`, `REPLICA_VIEW`, `STAGE5_SCHEMAS`) |
| [profiles/](profiles/) | Consolidated app-form guide ([README.md](profiles/README.md)) and machine-readable parameters ([forms.json](profiles/forms.json)) |
| [tools/](tools/) | Unified CLI (`bin/montage-forge`), shared judging & Stage 5 libraries (`lib/`), 93-API public `idloc` library (`idloc/`), stage tools (`explore/`, `deps/`, `showcase/`, `heldout/`, `drive/`, `view/`, `gates/`, `runtime/`), and test suites (`tests/`) |
| [templates/](templates/) | Driver templates (`driver/`), Stage 5 configs & `ext/` atom template (`drive/`), held-out templates (`heldout/`), and agent goal prompts (`session/`) |

---

## Unified CLI Overview (`montage-forge`)

Run `montage-forge help` or `montage-forge <stage> help` for the full command list.

| Namespace | Key Commands |
|---|---|
| `env` | `doctor`, `init`, `preflight`, `reader-lint`, `reader-probe` |
| `explore` | `crawl-cell`, `saturation`, `scope`, `rw-log`, `cells`, `fallback`, `probe`, `conclude`, `reveal` |
| `deps` | `views`, `candidates`, `classes`, `budget`, `reload-dedup`, `sign`, `graph`, `patterns`, `factorize`, `breaker`, `statemodel`, `canon` |
| `showcase` | `sign`, `demos`, `prune`, `seal`, `manifest`, `judge-mask`, `hints` |
| `heldout` | `sign`, `gapbook`, `gen`, `check`, `count-content`, `probe-logic`, `probe-states`, `fill-gt`, `mutant`, `selfcheck`, `redteam`, `review`, `preflight`, `acceptance`, `freeze-stamp` |
| `drive` | `doctor`, `nv-queue`, `api-index`, `idloc-lint`, `probe-ids`, `da`, `run`, `lock`, `dead-paths`, `strict-rules`, `spot-check`, `idcheck` |
| `view` | `build`, `sync-evidence`, `contract`, `audit`, `pack`, `pack-audit` |
| `gates` | `gate1`, `gate1b`, `gate2`, `gate2-heldout`, `gate4`, `gate5`, `pass --verify <1\|1b\|2\|3\|4\|5>`, `driver-lint` |
| `review` / `lib` | `review override`, `lib overrides`, `lib comparators`, `lib test`, `lib test-stage5` |

---

## Final Deliverable Boundary (After Gate 5)

Only these files ever go to a replica builder (`taskbook/` is checked by a strict whitelist + cross-dictionary anti-leak scanner):
- `demos/*.mp4` — showcase demonstration videos (never held-out videos)
- `taskbook/GIVEN_TASK.md` — concise 6-item non-sensitive baseline instructions
- `taskbook/id_kit/REPLICA_VIEW.tsv` — 7-column visible control catalog (`id`, `role`, `visible_name`, `description`, `repeat`, `container_id`, `demo_ref`)
- `taskbook/id_kit/SHA256SUMS` — integrity checksum for `REPLICA_VIEW.tsv`

Evaluator-only artifacts (`drive/ORIG_MAP.tsv`, `drive/drivers/`, `tasks/ledger.json`, `drive/LOCKED.tsv`, `tools/drive/idcheck.py`) stay strictly outside `taskbook/`.

---

## License

Released under the [MIT License](LICENSE).
