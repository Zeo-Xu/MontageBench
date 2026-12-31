#!/usr/bin/env bash
# MontageBench one-command Build launcher template (POSIX wrapper).
# On Windows, invoke eval/runner/build_watchdog.py directly with Python 3.12.
#
# Usage:
#   ./run_build.template.sh <app_slug> <agent_slot> [effort_tier]
#
# Example:
#   ./run_build.template.sh webaim_contrast gpt61sol high
#
# Prerequisites:
#   1. Copy eval/.env.example to eval/.env and configure local paths.
#   2. Configure your target agent profile with your API endpoint and key.
#   3. Run inside an isolated Build VM (zero public internet egress).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EVAL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
RELEASE_ROOT="$(cd "${EVAL_DIR}/.." && pwd)"

if [[ -f "${EVAL_DIR}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${EVAL_DIR}/.env"
  set +a
fi

APP_SLUG="${1:?Usage: $0 <app_slug> <agent_slot> [effort_tier]}"
AGENT_SLOT="${2:?Usage: $0 <app_slug> <agent_slot> [effort_tier]}"
EFFORT_TIER="${3:-}"

CMD=(
  python3 "${SCRIPT_DIR}/build_watchdog.py"
  --app "${APP_SLUG}"
  --agent "${AGENT_SLOT}"
  --apps-root "${MONTAGE_APPS_ROOT:-${RELEASE_ROOT}/staging}"
  --replicas-root "${MONTAGE_REPLICAS_ROOT:-${RELEASE_ROOT}/replicas}"
  --timeout-sec "${MONTAGE_BUILD_TIMEOUT_SEC:-172800}"
)
if [[ -n "${EFFORT_TIER}" ]]; then
  CMD+=(--effort "${EFFORT_TIER}")
fi

exec "${CMD[@]}"
