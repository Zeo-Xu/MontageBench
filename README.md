# MontageBench

**MontageBench** is an open-source benchmark for evaluating whether autonomous coding agents can infer the full interactive model of a closed-source software application solely from silent screen recordings and rebuild it as a runnable program (**Video2App**).

> **Links**: [Paper (arXiv)](https://arxiv.org/abs/2612.49163) · [Dataset — Public Split (34 Apps)](https://huggingface.co/datasets/Hsuchow/MontageBench-Public) · [Dataset — Research Split (23 Apps, Gated)](https://huggingface.co/datasets/Hsuchow/MontageBench-Research) · [Evaluation Guide](docs/EVALUATION.md)

---

## Overview

A single screen recording reveals only a slice of an application's behavior. **MontageBench** tests whether a coding agent can synthesize many silent demonstration recordings into one coherent, runnable application — covering **functions**, **persistent states**, and **cross-view data flows** — and evaluates the resulting rebuild deterministically on unrecorded **held-out tasks** using frozen **canonical-ID drivers** and exact comparators (with zero LLM-as-a-judge).

<p align="center">
  <img src="assets/pipeline.png" alt="MontageBench End-to-End Pipeline" width="100%">
</p>

### Repository Layout

```text
.
├── README.md                 # Project overview and quickstart
├── CODE_LICENSE              # MIT License (code, drivers, evaluation tools, configs)
├── DATA_LICENSE              # Non-Commercial Research & Evaluation Only, No AI Training
├── NOTICE                    # Trademark notice, takedown policy & contact
├── assets/
│   └── pipeline.png          # End-to-end MontageBench pipeline figure
├── docs/
│   ├── EVALUATION.md         # VM setup, agent alignment protocol, build & replay commands
│   └── DATA_USE_AGREEMENT.md # Dataset download guide (34 Public + 23 Gated) & DUA
├── config/                   # Native agent templates (6 harnesses / 7 models) & VM setup scripts
├── eval/                     # Deterministic comparators, offline scorer, leaderboard aggregator & build launcher
├── montage_forge/            # MontageForge agent skill & tooling for benchmark construction
└── staging/                  # Local download target for the Hugging Face dataset release
```

---

## Main Results (Leaderboard)

All seven frontier agents are evaluated inside their official native coding harnesses under a unified alignment protocol (48-hour wall-clock budget) using deterministic canonical-ID drivers and exact field-type comparators augmented by the closed 112-rule display-equivalence suite (`W1`–`W10`; zero LLM-as-a-judge).

- **`TaskPass`**: Macro-averaged strict end-to-end held-out task pass rate (%) with 95% BCa bootstrap confidence interval (`10,000` resamples, `seed=42`).
- **`FuncPass`**: Macro-averaged pass rate (%) over deduplicated distinct functional assertions with 95% BCa confidence interval.
- Platform and domain columns report macro-averaged `TaskPass` (%) within each stratum (**Plan.**: Planning, **Data**: Data/Tables, **Fin.**: Finance, **Cont.**: Content, **Dev.**: Dev. tools, **Calc.**: Calculators). **Bold** marks the best per column.

### Full Suite (57 Applications)

> **57 applications** (26 Web, 18 SaaS, 13 Windows Desktop) · **6,871 recordings** (139.84 h) · **11,946 held-out tasks** — matches Paper **Table 2** & **Table F2**.

| Rank | Model | Native Harness | TaskPass (%) [95% CI] | FuncPass (%) [95% CI] | Web (26) | SaaS (18) | Desktop (13) | Plan. (15) | Data (7) | Fin. (5) | Cont. (10) | Dev. (14) | Calc. (6) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | GPT-6.3 Astra | Codex CLI | **37.6** `[30.9, 44.5]` | **61.9** `[55.2, 67.7]` | **46.8** | **39.9** | **15.9** | **35.4** | **40.0** | **36.3** | **30.1** | **42.7** | 41.8 |
| 2 | Claude Opus 5.5 | Claude Code | 30.1 `[23.9, 37.2]` | 51.8 `[44.0, 59.0]` | 44.6 | 20.5 | 14.5 | 23.5 | 30.0 | 16.6 | 24.1 | 39.6 | **46.3** |
| 3 | GPT-6.1 Sol | Codex CLI | 22.8 `[18.0, 28.4]` | 48.6 `[42.1, 55.1]` | 30.0 | 19.7 | 12.6 | 23.7 | 26.6 | 13.3 | 14.4 | 27.4 | 27.4 |
| 4 | DeepSeek-V4.1-Flash-1214 | DeepSeek Harness | 9.7 `[6.8, 13.7]` | 32.0 `[26.0, 38.5]` | 15.7 | 6.2 | 2.4 | 7.7 | 8.5 | 9.7 | 5.6 | 14.5 | 11.2 |
| 5 | Muse Spark 1.3 | Muse Code | 7.1 `[4.5, 11.1]` | 21.8 `[16.5, 28.0]` | 12.6 | 3.2 | 1.7 | 4.1 | 6.0 | 3.0 | 4.2 | 7.6 | 23.4 |
| 6 | GLM-5.3 Flash | ZCode | 4.5 `[2.8, 7.2]` | 17.1 `[12.9, 22.7]` | 7.5 | 3.3 | 0.2 | 3.4 | 3.1 | 5.5 | 2.4 | 4.7 | 11.3 |
| 7 | Hy4 | CodeBuddy Code | 2.0 `[1.1, 3.6]` | 13.4 `[10.0, 17.8]` | 3.6 | 0.7 | 0.5 | 1.1 | 0.4 | 1.2 | 3.0 | 2.7 | 3.1 |

### Public Split (34 Applications)

> **34 applications** (`release_split=public` in [`staging/APP_INDEX.tsv`](staging/APP_INDEX.tsv): 22 Web, 5 SaaS, 7 Windows Desktop) · **3,665 recordings** · **6,976 held-out tasks** — macro-averaged over the exact per-application scores from Paper **Tables F3–F4** (rank order identical to the full suite, Kendall's $\tau = 1.000$).

| Rank | Model | Native Harness | TaskPass (%) [95% CI] | FuncPass (%) [95% CI] | Web (22) | SaaS (5) | Desktop (7) | Plan. (6) | Data (5) | Fin. (3) | Cont. (4) | Dev. (13) | Calc. (3) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | GPT-6.3 Astra | Codex CLI | **37.9** `[29.2, 47.3]` | **62.6** `[53.2, 70.4]` | **47.2** | 27.8 | **16.1** | **31.4** | 38.6 | **48.6** | **22.5** | **44.5** | 31.3 |
| 2 | Claude Opus 5.5 | Claude Code | 34.5 `[26.1, 43.6]` | 55.7 `[45.1, 65.4]` | 44.8 | 16.5 | 14.7 | 27.4 | **42.0** | 19.4 | 19.4 | 42.1 | **38.3** |
| 3 | GPT-6.1 Sol | Codex CLI | 27.5 `[20.5, 35.3]` | 53.9 `[44.3, 62.4]` | 30.5 | **30.6** | 16.0 | 31.1 | 35.9 | 19.9 | 17.4 | 28.7 | 22.7 |
| 4 | DeepSeek-V4.1-Flash-1214 | DeepSeek Harness | 11.3 `[7.5, 16.8]` | 36.0 `[28.0, 44.6]` | 15.7 | 3.8 | 3.1 | 5.1 | 11.9 | 14.9 | 10.5 | 15.5 | 2.5 |
| 5 | Muse Spark 1.3 | Muse Code | 7.9 `[4.4, 13.4]` | 24.3 `[16.7, 33.2]` | 10.7 | 2.4 | 3.1 | 4.8 | 8.5 | 3.7 | 8.1 | 8.2 | 16.3 |
| 6 | GLM-5.3 Flash | ZCode | 4.2 `[2.3, 7.1]` | 18.7 `[12.8, 26.1]` | 6.1 | 1.0 | 0.4 | 0.8 | 4.3 | 8.4 | 3.5 | 5.1 | 3.6 |
| 7 | Hy4 | CodeBuddy Code | 2.5 `[1.2, 5.0]` | 16.8 `[11.7, 23.3]` | 3.5 | 0.1 | 0.9 | 1.2 | 0.6 | 2.1 | 6.2 | 2.9 | 1.6 |

---

## Application Package Structure

Each released application package (`staging/<app>/`) is self-contained for both **autonomous building** and **deterministic replay evaluation**:

- `videos/` — Silent `1280 × 800` demonstration recordings with visible cursor (no narration or action logs).
- `brief/` — Autonomous rebuilding brief (`TASK.md`), withholding the original application name.
- `view/` — Canonical 7-column replica view (`REPLICA_VIEW.tsv`) specifying element identity anchors only (zero behavioral hints).
- `heldout/` & `gt/` — Unrecorded held-out tasks and frozen ground-truth answers captured twice on the original application.
- `driver/` — Frozen canonical-ID driver and `manifest.json` declaring its pinned `idloc` library version and SHA256 checksums.

> **Not Distributed**: Agent-generated application rebuilds, original third-party software installers/binaries, and internal execution trajectories are never redistributed.

---

## Evaluated Native Coding Agents

MontageBench evaluates each frontier LLM inside its **official native coding harness** under a unified alignment protocol: single-model lock, highest supported reasoning effort, native context compaction, maximum 8 concurrent subagents at nesting depth 1, offline isolation, and a 48-hour wall-clock budget. Sanitized configuration templates, exact harness settings, and launch scripts are provided in [`config/agents/`](config/agents/) and documented in [`docs/EVALUATION.md`](docs/EVALUATION.md).

---

## Quickstart

See **[`docs/EVALUATION.md`](docs/EVALUATION.md)** for full instructions.

1. **Prepare isolated Windows VMs** (`1280 × 800`, 100% DPI, pinned Edge):
   - **Build VM** ([`config/vm_build/`](config/vm_build/)): offline except model API & package mirrors; WebView2 CDP 9333 policy absent.
   - **Replay VM** ([`config/vm_replay/`](config/vm_replay/)): zero external network, zero LLM credentials; WebView2 CDP 9333 policy enabled.
2. **[Download the dataset](docs/DATA_USE_AGREEMENT.md#download)** from Hugging Face into `staging/` and mount **only** `videos/`, `brief/TASK.md`, and `view/REPLICA_VIEW.tsv` read-only on your Build VM.
3. **Run an agent build**: fill `<API-URL>` and `<API-KEY>` in [`config/agents/`](config/agents/) and launch via [`eval/runner/build_watchdog.py`](eval/runner/build_watchdog.py) (or [`config/agents/run_agent_guest.template.py`](config/agents/run_agent_guest.template.py)).
4. **Run deterministic replay & aggregate scores** on your Replay VM:
   ```bash
   python staging/_runtime/run_eval.py run \
     --app webaim_contrast \
     --model <slot> \
     --replica-dir ./replicas/webaim_contrast__<slot>/frozen/replica \
     --out ./results/webaim_contrast/<slot>

   python3 eval/scoring/aggregate_scores.py \
     --results-root ./results \
     --app-meta ./staging/APP_INDEX.tsv \
     --out-json ./results/leaderboard.json \
     --out-md ./results/LEADERBOARD.md
   ```

For authoring new benchmark apps and drivers, see [`montage_forge/README.md`](montage_forge/README.md).

---

## Dataset & Licensing

- **Dataset Access**: [MontageBench-Public (34 Apps)](https://huggingface.co/datasets/Hsuchow/MontageBench-Public) & [MontageBench-Research (23 Apps, Gated)](https://huggingface.co/datasets/Hsuchow/MontageBench-Research) — see [`docs/DATA_USE_AGREEMENT.md`](docs/DATA_USE_AGREEMENT.md) for download commands and Data Use Agreement.
- **Licensing**: Code under the **MIT License** ([`CODE_LICENSE`](CODE_LICENSE)); dataset under **Non-Commercial Research & Evaluation Only — No AI Model Training** ([`DATA_LICENSE`](DATA_LICENSE)). See [`NOTICE`](NOTICE) for trademark notice and contact information.

---

## Citation

```bibtex
@misc{xu2026montagebenchagentsrecreateapplications,
  title         = {MontageBench: Can Agents Recreate Applications from Screen Recordings Alone?},
  author        = {Zhou Xu and Hanlei Li and Bowen Zhou and Wanli Li and Hong Li and Yunyao Yu and Wei Chen and Haoyue Zhang and Jiahao Wang and Jingyu Xiao and Haoqian Wang},
  year          = {2026},
  eprint        = {2612.49163},
  archivePrefix = {arXiv},
  primaryClass  = {cs.SE},
  url           = {https://arxiv.org/abs/2612.49163}
}
```
