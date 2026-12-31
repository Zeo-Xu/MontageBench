# MontageForge Construction Policy (`POLICY.md`)

Universal benchmark-construction rules governing waivers, visibility, masking, overrides, and determinism across Stages `00_env` through `50_drive_and_view`. Normative gate thresholds live in [GATES.md](GATES.md) and [STAGE5_GATES.md](STAGE5_GATES.md); scoring semantics live in [JUDGING.md](JUDGING.md).

| Rule ID | Scope |
|---|---|
| [P1](#1-waivers-retirement-and-attempt-counting) | Waivers, retirement, and attempt counting |
| [P2](#2-visibility-non-visible-markers-_nv-and-channels) | Visibility, non-visible markers (`_nv`), and channels |
| [P3](#3-recording-hygiene-secrets-and-determinism) | Recording hygiene, secrets, and determinism |
| [P4](#4-review-overrides--stage-5-human-checkpoints) | Review overrides and Stage 5 human checkpoints |

---

## 1. Waivers, Retirement, and Attempt Counting

- **Valid waiver grounds**: A gap may be waived only when (a) the original application genuinely cannot perform or expose the behavior (`site_cannot`, `paid`, `external`, `destructive`, or evidence-backed `untestable`), or (b) an append-only driver extension still cannot execute or observe it on the live application.
- **Invalid waiver grounds**: Driver locator bugs, missing readers, or time pressure never qualify for a waiver. Fix the driver, mark the failure `driver_issue` (uncounted), and reopen the gap.
- **`harness_rule` vs. `site_cannot`**: Never mislabel a harness constraint (e.g., showcase tasks forbid direct URL jumps) as `site_cannot`. `harness_rule` waivers require structured evidence (`site_ok` proof + named conflicting rule IDs) and must be disclosed explicitly in gate reports.
- **`retire` vs. `waive`**:
  - **`retire`**: The unit does not exist (phantom or duplicate alias) — removed from active denominators.
  - **`waive`**: The unit exists on the application but cannot be tested — retained in the ledger, excluded from coverage denominators, and disclosed in the summary.
- **Attempt counting**: A gap enters `waiver_proposed` only after **two real-device signing attempts** fail to close it. Design rejections, empty generator output, offline lint rejections, and transient environment/transport failures do **not** count toward attempts.
- **Human reviewer approval**: Automated author sessions may mark `waiver_proposed` but never self-approve waivers (`approved_by` must be filled by a human reviewer in `gate_approvals.json`). Review `fix` / `delete` verdicts never take waivers.

---

## 2. Visibility, Non-Visible Markers (`_nv`), and Channels

- **User-visible ground truth only**: Scored assertions must read user-visible rendered outputs (not hidden DOM attributes, `aria-label`-only metadata, or background internal storage).
- **Mandatory `_nv` tagging**: Drivers must emit `_nv` on every step listing any non-visible fields; preflight blocks assertions targeting `_nv` fields.
- **OS side-channel exemptions**: Explicit clipboard (`C`) and download (`D`) channel checks are exempt from on-screen `_nv` rejection when explicitly declared.
- **Substantive vs. `aux` fields**: Any visible count, size, unit, or date that changes as a result of the task's own operations is substantive — never downgrade it to `aux`.
- **Untestable controls**: Controls whose outcomes cannot be asserted deterministically (raw canvas charts, live external FX feeds, unseeded randomness, wall-clock timers without deterministic readback) require a structured `untestable` receipt with the attempted verification method.

---

## 3. Recording Hygiene, Secrets, and Determinism

- **Credential & PII masking**: Mask any API keys, tokens, or account identifiers before showcase recording and verify zero credential hits in extracted frames.
- **Dedicated synthetic test data**: Use isolated synthetic test accounts and clean-slate profiles (`reset()` restores initial layout and account preferences before every task). Never share a browser profile between showcase recording and held-out probing.
- **Immutable showcase trunk**: Once Stage 3 Gate 3 passes, frozen showcase recordings and `demo_manifest.json` define the exact testable boundary for Stage 4 held-out tasks. Original-site bugs not demonstrated in showcase videos are never tested.
- **No free variables & non-empty checks**: Assertions must bind concrete expected values (no unbound variables). Tasks left with zero scored assertions after stripping are excluded rather than auto-passed.
- **Presentation normalization (`present_norm`)**: Relax formatting differences narrowly per field (`separator_ws_insensitive`, explicit numeric/color/unit comparators) — never relax semantic equivalence.
- **Clock anchoring (`<now>`)**: Relative time normalization must be source-based; pin clocks in a non-colliding window for date-sensitive applications.

---

## 4. Review Overrides & Stage 5 Human Checkpoints

- **Evidence-backed review overrides**: When an automated LLM review or self-check verdict contradicts verified live-app behavior, record an audited override via `montage-forge review override add` citing concrete receipt/task evidence rather than weakening the driver or gate.
- **Stage 5 fixed HITL checkpoints**:
  - **`[HITL STOP #1]`** (before Gate 4): Triggered only if `GT_FIX.tsv`, `DROPPED.tsv` (`A1`/`POLICY_EXCLUDE`), or `DA_WAIVERS.tsv` has `pending_approval`, or if Stage 5B `anomaly_rate > 15%`.
  - **`[HITL STOP #2]`** (before Gate 5): Triggered only if Stage 5C `VIEW_DROP` pushes total `anomaly_rate > 15%`.
