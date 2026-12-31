# MontageForge Quickstart Guide

This guide walks you from cloning **MontageForge** to running the full pipeline (setup `00_env` plus five core stages `10_explore` → `50_drive_and_view`), running Stage 50 standalone, evaluating a candidate replica, and adding optional `tools/idloc/ext/` primitives.

---

## 1. Install & Run Health Checks (Zero Mandatory Pip Packages)

Requirements: **Python 3.10+** and `bash`.

```bash
export MONTAGE_FORGE_ROOT="/path/to/montage_forge"
export PATH="$MONTAGE_FORGE_ROOT/tools/bin:$PATH"

montage-forge version
montage-forge env doctor
montage-forge drive doctor
```

Install optional extras when you want `websocket-client` acceleration, Windows UIA (`comtypes`), or video verification helpers:
```bash
pip install -r requirements.txt
```

Run both offline test suites (no VM or API key required):
```bash
montage-forge lib test           # Stages 00–40 unit & regression tests
montage-forge lib test-stage5    # Stage 50 + idloc + loopback CDP tests
```

---

## 2. Full End-to-End Walkthrough (Stages 00–50)

### Step A: Start Your Target App Environment
For a web app, start local Chrome/Chromium with CDP enabled (see [ENVIRONMENT.md](ENVIRONMENT.md) for Docker, Electron, and Windows Forge VM UIA options):

```bash
# Terminal 1: isolated browser with CDP enabled
google-chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/mf-chrome-profile \
  --window-size=1280,800 \
  --force-device-scale-factor=1 \
  "http://127.0.0.1:3000"

# Terminal 2: verify the live CDP endpoint
montage-forge env doctor --cdp http://127.0.0.1:9222
montage-forge drive doctor --cdp http://127.0.0.1:9222
```

### Step B: Initialize an App Workspace
Pick a `--form` value (`toolsite`, `single_webapp`, `web_local`, `saas`, `electron`, `native`, or `tool_hub`; see [profiles/README.md](../profiles/README.md)):

```bash
mkdir -p ./workspaces
montage-forge env init --app my_app --form single_webapp --root ./workspaces
cd ./workspaces/my_app
```

### Step C: Run with a Coding Agent (Recommended)
1. Mount `$MONTAGE_FORGE_ROOT` as a Skill (e.g., symlink into `~/.claude/skills/montage-forge` for Claude Code, or point Codex/Cursor/your agent at `$MONTAGE_FORGE_ROOT/SKILL.md`).
2. Launch the agent inside `./workspaces/my_app` with [templates/session/GOAL_full.md](../templates/session/GOAL_full.md) (`{APP}`, `{FORM}`, `{PREFIX}`, `{SKILL}` filled in).

The agent advances stage by stage behind deterministic HMAC gates:
- **00_env → Gate A**: `montage-forge env preflight --app . --stage explore --live`, `montage-forge env reader-lint --app .`
- **10_explore → Gate 1**: `montage-forge explore crawl-cell`, `saturation`, `cells`, `probe`, `montage-forge gates gate1 --app .`
- **20_deps → Gate 1b**: `montage-forge deps candidates`, `classes`, `sign`, `graph`, `montage-forge gates gate1b --app .`
- **30_showcase → Gate 2 & 3**: `montage-forge showcase sign`, `prune`, `montage-forge gates gate2 --app .`, `montage-forge showcase seal --app . --mech <mod:Cls> --endpoint <url>`, `montage-forge showcase demos export --app . --out ./demos`
- **40_heldout → Frozen Stage-4 Bundle**: `montage-forge heldout gen`, `montage-forge heldout sign`, `montage-forge heldout check`, `montage-forge heldout redteam`, `montage-forge heldout review`, `montage-forge gates gate2-heldout --app .`, `montage-forge heldout freeze-stamp --app . --out ./judge_version.json`, `montage-forge heldout preflight --app .`
- **50_drive_and_view → Gate 4 & Gate 5**:
  1. **Step 0**: `montage-forge drive doctor --app .`, `montage-forge drive nv-queue --app .`, `montage-forge drive api-index`
  2. **5A**: configure `drive/runtime_profile.json`, fill `drive/{ID_TABLE,ORIG_MAP,GESTURES}.tsv`, run `montage-forge drive probe-ids --app .`
  3. **5B**: write `drive/drivers/{ops,fields,tasks/<id>}.py` using `ctx.idloc.*` (check [standards/IDLOC_API.md](../standards/IDLOC_API.md) first), pass `montage-forge drive idloc-lint`, `montage-forge drive da --all`, `montage-forge drive lock --task <id>` for every planned task, `montage-forge drive dead-paths`, `montage-forge drive strict-rules`, then `montage-forge gates gate4 --app .`
  4. **5C**: `montage-forge view build --app .` → edit **only** `view/REPLICA_VIEW.candidate.tsv` → `montage-forge view sync-evidence --approve-reviewed --app .` → `montage-forge view contract` → `montage-forge view audit` → `montage-forge drive spot-check --app .` (Layer-1 offline SHA check; add `--live-rerun` for Layer-2 live sample reruns) → `montage-forge view pack --app .` → `montage-forge view pack-audit --app .` → `montage-forge gates gate5 --app .`

### Step D: Verify All 6 Signed Gate Passes
```bash
for s in 1 1b 2 3 4 5; do
  montage-forge gates pass --verify "$s" --app .
done
```

---

## 3. Standalone Stage 50 Fast Path

Already have a frozen Stage-4 bundle — or want to build ID-Locator drivers and a Replica View on your own existing task suite? You can start directly at Stage 50.

Minimal workspace layout required:
```text
my_app/
├── tasks/ledger.json          # [{"id": "H01", "src": "heldout", "clean_steps": [...], "tests": [...]}]
├── demos/demo_01.mp4          # Deliverable demonstration video(s)
├── tier_config.json           # {"nonvisible_fields": [], "strict_rules": []}
└── oracle_generation/         # Optional per-task <id>.json if auditing Stage-4 _nv fields
```

Initialize Stage 50 files and run preflight:
```bash
mkdir -p drive/drivers/tasks view
touch drive/drivers/__init__.py
cp "$MONTAGE_FORGE_ROOT/templates/drive/runtime_profile.web.json" drive/runtime_profile.json
cp "$MONTAGE_FORGE_ROOT/templates/drive/ops.py" drive/drivers/ops.py
cp "$MONTAGE_FORGE_ROOT/templates/drive/fields.py" drive/drivers/fields.py
cp "$MONTAGE_FORGE_ROOT/templates/drive/task_template.py" drive/drivers/tasks/H01.py
# Edit drive/runtime_profile.json (set app_id, target_entry.orig.url, cdp_port, reset_hook)
montage-forge drive doctor --app . --cdp http://127.0.0.1:9222
montage-forge drive nv-queue --app .
```
Then launch your agent with [templates/session/GOAL_stage5.md](../templates/session/GOAL_stage5.md). When running standalone without upstream `gate_pass_{1,1b,2,3}.json`, pass `--standalone` to `montage-forge gates gate4 --app . --standalone`.

---

## 4. Evaluating a Candidate Replica After Gate 5

Once a replica builder receives `demos/*.mp4` + `taskbook/` and attaches the logical IDs from `taskbook/id_kit/REPLICA_VIEW.tsv` (`data-testid="<ID>"` on Web, `AutomationId="<ID>"` on Desktop):

```bash
# 1. Read-only ID smoke check (evaluator-only; NEVER shipped in taskbook/)
montage-forge drive idcheck --app . --target replica --cdp-port 9223

# 2. Run any frozen task driver unchanged against the replica
montage-forge drive run --app . --task H01 --target replica --cdp-port 9223
```

Because the driver uses only `ctx.idloc.*` logical IDs, zero lines of driver code change between `--target orig` and `--target replica`.

---

## 5. Adding Reusable `tools/idloc/ext/` Primitives

1. **Never modify `tools/idloc/kernel/` or `tools/idloc/std/`** (`CORE.sha256` enforces read-only integrity).
2. **Put app-specific workflows in `drive/drivers/local_*.py`** and **original-app selector quirks in `drive/ORIG_MAP.tsv`**.
3. **Only when a genuinely reusable UI primitive is missing** from [standards/IDLOC_API.md](../standards/IDLOC_API.md), add one standalone file `tools/idloc/ext/<verb>_<object>.py` starting from [templates/drive/ext_atom_template.py](../templates/drive/ext_atom_template.py), verify it with `montage-forge drive idloc-lint --app .`, and regenerate the API catalog via `montage-forge drive api-index`.
