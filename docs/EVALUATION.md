# MontageBench Evaluation Guide

This guide covers environment setup, agent alignment, running autonomous builds, and deterministic replay scoring.

> [!CAUTION]
> The agent templates under [`../config/agents/`](../config/agents/) enable non-interactive autonomous execution (`bypassPermissions`, `approval_policy = "never"`, `--yolo`). Use them **only inside an offline, isolated Build VM**.

---

## 1. Windows VM Roles & Requirements

All VM roles run **Windows 10/11 x64** (English locale, UTF-8), **1280 × 800 at 100% DPI scaling**, an unlocked interactive desktop session, pinned **Microsoft Edge** (auto-update disabled), and **Python 3.12**.

| Role | Directory | Purpose | Isolation & Policy |
|---|---|---|---|
| **Forge VM** | [`../config/vm_forge/`](../config/vm_forge/) | Benchmark authoring (`MontageForge`) | Controlled access to target app during authoring (`preflight_forge_vm.template.py`) |
| **Build VM** | [`../config/vm_build/`](../config/vm_build/) | Run evaluated coding agent (48 h cap) to build `C:\rebuild\replica` | **No public internet** (allowlist model API & package mirrors only); **WebView2 CDP 9333 HKLM policy MUST be absent**; never copy `heldout/`, `gt/`, or `driver/` |
| **Replay VM** | [`../config/vm_replay/`](../config/vm_replay/) | Launch frozen replicas and execute frozen `idloc` drivers | **Zero external network, zero LLM keys, zero agent CLIs**; **WebView2 CDP 9333 HKLM policy REQUIRED** |

Setup & verification (run in Administrator PowerShell on each VM):

```powershell
# Build VM
powershell -ExecutionPolicy Bypass -File config\vm_build\setup_build_vm.template.ps1
C:\Python312\python.exe config\vm_build\verify_build_vm.template.py

# Replay VM
powershell -ExecutionPolicy Bypass -File config\vm_replay\setup_replay_vm.template.ps1
C:\Python312\python.exe config\vm_replay\replay_smoke.template.py
```

---

## 2. Evaluated Agents & Alignment Protocol

Replace the placeholder fields (such as `<API-URL>`, `<API-KEY>`, and `<PROVIDER-*>`) in the matching template under [`../config/agents/`](../config/agents/) before running on a Build VM.

| Slot | Model | Native Harness (Locked Version) | Templates |
|---|---|---|---|
| `opus55` | `claude-opus-5-5` | `Claude Code 2.1.330` | [`../config/agents/claude-code/`](../config/agents/claude-code/) |
| `gpt61sol` | `gpt-6.1-sol` | `Codex CLI 0.171.0` | [`../config/agents/codex/`](../config/agents/codex/) |
| `gpt63astra` | `gpt-6.3-astra` | `Codex CLI 0.171.0` | [`../config/agents/codex/`](../config/agents/codex/) |
| `dsv41f` | `DeepSeek-V4.1-Flash-1214` | `DeepSeek Harness (dsh) 0.2.2-rc.5` | [`../config/agents/dsh/`](../config/agents/dsh/) |
| `muse13` | `muse-spark-1.3` | `Muse Code 1.4.25` | [`../config/agents/muse-code/`](../config/agents/muse-code/) |
| `glm53f` | `glm-5.3-flash` | `ZCode 3.19.1 / CLI 0.18.0` | [`../config/agents/zcode/`](../config/agents/zcode/) |
| `hy4` | `Hy4` | `CodeBuddy Code 2.185.0` | [`../config/agents/codebuddy/`](../config/agents/codebuddy/) |

**Unified alignment rules (`A1`–`A10`)**:
- **Single-model lock (`A1`)** and **highest reasoning effort (`A2`)** across main agent, subagents, and compaction.
- **Native context compaction (`A3`)** and **subagent cap (`A4`)**: max 8 concurrent subagents, nesting depth = 1.
- **Autonomous & clean sandbox (`A5`–`A8`)**: non-interactive execution; web tools, external skills, MCP servers, cross-session memory, telemetry, and auto-updaters disabled.
- **Self-testing & budget**: local Edge/Electron CDP (`127.0.0.1:9333`) + optional `cua-driver` CLI on `PATH` (pass `-WithoutSelfTest` to `setup_build_vm.template.ps1` for the without-self-test ablation); 48-hour wall-clock cap per app.

---

## 3. Running Build, Replay, and Scoring

### Step 1 — Run Autonomous Build (Build VM)

Stage **only** read-only inputs into `C:\rebuild\`:
- `<dataset>/<app>/videos/` → `C:\rebuild\videos\`
- `<dataset>/<app>/brief/TASK.md` → `C:\rebuild\TASK.md`
- `<dataset>/<app>/view/REPLICA_VIEW.tsv` → `C:\rebuild\id_kit\REPLICA_VIEW.tsv`

Launch with [`../eval/runner/build_watchdog.py`](../eval/runner/build_watchdog.py) (wraps [`../config/agents/run_agent_guest.template.py`](../config/agents/run_agent_guest.template.py) with session resume, 48 h wall-clock cap, and SHA256 freezing into `frozen/replica/`):

```powershell
C:\Python312\python.exe -X utf8 eval\runner\build_watchdog.py `
  --app webaim_contrast `
  --agent <slot> `
  --skip-stage `
  --work-dir C:\rebuild `
  --frozen-dir replicas\webaim_contrast__<slot>\frozen
```

*(POSIX wrapper: [`../eval/runner/run_build.template.sh`](../eval/runner/run_build.template.sh). Single round: `config\agents\run_agent_guest.template.py <slot> C:\rebuild`.)*

### Step 2 — Deterministic Replay & Scoring (Replay VM)

Copy the frozen replica onto your Replay VM and run the dataset runtime CLI (`staging/_runtime/run_eval.py`):

```bash
# Single app (auto-launches replica, executes frozen drivers, and writes eval_score.json)
python staging/_runtime/run_eval.py run \
  --app webaim_contrast \
  --model <slot> \
  --replica-dir ./replicas/webaim_contrast__<slot>/frozen/replica \
  --out ./results/webaim_contrast/<slot>

# Batch all available rebuilds under a root directory
python staging/_runtime/run_eval.py run \
  --app all \
  --model <slot> \
  --replica-root ./my_rebuilds \
  --out ./results
```

See `staging/_runtime/README.md` and `staging/_judging/JUDGING_GUIDE.md` in the downloaded dataset for `inspect`, `materialize`, `--cdp-port 9333` (already-running web rebuilds), and `TaskPass` / `FuncPass` scoring definitions.

### Step 3 — Offline Re-Scoring & Leaderboard Aggregation

```bash
# Re-score existing runs/<task_id>/ outputs offline (no browser or desktop needed)
python3 eval/scoring/score_cell.py \
  --app webaim_contrast \
  --agent <slot> \
  --app-dir staging/webaim_contrast \
  --runs-dir results/webaim_contrast/<slot>/runs \
  --out-dir results/webaim_contrast/<slot>

# Aggregate macro TaskPass, FuncPass, pooled TaskPass, and 95% BCa CIs across apps
python3 eval/scoring/aggregate_scores.py \
  --results-root results \
  --app-meta staging/APP_INDEX.tsv \
  --out-json results/leaderboard.json \
  --out-md results/LEADERBOARD.md
```

---

## 4. Evaluating Your Own Model or Agent

- **New LLM on an official harness**: copy a template under [`../config/agents/`](../config/agents/), set `<API-URL>`, `<API-KEY>`, and your model ID while keeping alignment rules `A1`–`A8` intact.
- **Custom coding agent**: mount only `TASK.md`, `videos/`, and `id_kit/REPLICA_VIEW.tsv` read-only in `C:\rebuild\`; have the agent write its runnable rebuild under `C:\rebuild\replica\` and create `C:\rebuild\DONE` when finished; then score `replica/` with Step 2–3 above.
