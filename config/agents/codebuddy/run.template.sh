#!/usr/bin/env bash
set -euo pipefail

CODEBUDDY_HOME="${CODEBUDDY_HOME:?Set CODEBUDDY_HOME}"
CODEBUDDY_BIN="${CODEBUDDY_BIN:?Set CODEBUDDY_BIN}"
WORK_DIR="${WORK_DIR:-$(pwd)}"
EFFORT="${CODEBUDDY_EFFORT:-high}"
PROMPT="${1:?Pass prompt as first argument}"

export HOME="$CODEBUDDY_HOME"
export CODEBUDDY_CONFIG_DIR="$CODEBUDDY_HOME/.codebuddy"
export CODEBUDDY_IS_SANDBOX="1"

eval "$(
  python3 - "$CODEBUDDY_CONFIG_DIR/settings.json" <<'PY'
import json, shlex, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
for k, v in (data.get("env") or {}).items():
    print(f"export {k}={shlex.quote(str(v))}")
PY
)"

cd "$WORK_DIR"
exec node "$CODEBUDDY_BIN" -p -y \
  --model "hy4" \
  --effort "$EFFORT" \
  --tools "Agent,Read,Write,Edit,Bash,Glob,Grep,NotebookEdit,TaskStop,TaskOutput,ViewImage" \
  --disallowedTools "WebFetch WebSearch Skill SendMessage SendUserMessage AskUserQuestion PowerShell TaskCreate TaskGet TaskUpdate TaskList EnterPlanMode ExitPlanMode Compact ToolSearch" \
  --output-format stream-json \
  --verbose \
  "$PROMPT"
