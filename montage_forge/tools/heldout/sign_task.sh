#!/bin/bash
# sign_task.sh <app> <tid> <port> <mech> — Single-task real-machine held-out signing.
# Reads single-task ledger tasks/pipe/<tid>.json and runs:
#   probe_states x2 (run 2 clock-shifted) -> fill_gt -> robust --resolve -> split-struct
#   -> probe_logic plan/run/check -> judge_selfcheck -> mutant_check -> heldout_check post -> redteam.
# Writes logs/heldout/pipeline/sign/<tid>.result.json: {ok, stage, reason}; exit 0 = signed.
set -uo pipefail
APP=$1; T=$2; PORT=$3; MECH=$4
G="$(cd "$(dirname "$0")" && pwd)"; cd "$APP" || exit 2
F=tasks/pipe/$T.json; EP=http://127.0.0.1:$PORT; R=logs/heldout/pipeline/sign/$T.result.json
mkdir -p logs/heldout/pipeline/sign; rm -f "$R"
res() { python3 - "$R" "$1" "$2" "$3" <<'PY'
import json, sys
p, ok, stage, reason = sys.argv[1:5]
json.dump({"ok": ok == "1", "stage": stage, "reason": reason[:600]}, open(p, "w", encoding="utf-8"), ensure_ascii=False)
PY
}
fail() { res 0 "$1" "$2"; exit 1; }
python3 "$G/probe_states.py" --app . --ledger "$F" --mech "$MECH" --endpoint "$EP" --runs 2 --clock-shift-days 1 --lock "logs/record.$PORT.lock" --ids "$T" \
  || fail probe "probe_states exit code $?"
ERR=$(python3 - "$T" <<'PY'
import json, sys, os
p = "oracle_generation_probe/%s.json" % sys.argv[1]
o = json.load(open(p)) if os.path.exists(p) else {}
rs = o.get("runs") or []
bad = [(e, r.get("op_err_base")) for r in rs for e in (r.get("op_errors") or [])]
def base(e, rb): return e.get("i_base") if e.get("i_base") in (0, 1) else (rb if rb in (0, 1) else None)
known = bool(bad) and all(base(e, rb) is not None for e, rb in bad[:3])
def n1(e, rb): i = e.get("i"); return (i + 1 if base(e, rb) == 0 else i) if (known and isinstance(i, int)) else i
if not rs: print("no probe result")
elif all(r.get("op_errors") for r in rs): print("op_errors(both runs failed%s):" % (", 1-based step" if known else "") + "; ".join("%s %s %s" % (n1(e, rb), e.get("op"), str(e.get("err"))[:120]) for e, rb in bad[:3]))
PY
)
[ -n "$ERR" ] && fail probe "$ERR"
python3 "$G/fill_gt.py" --app . --mech "$MECH" --ledger "$F" --ids "$T" --apply || fail fill_gt "fill_gt exit code $?"
python3 "$G/gen_heldout.py" --app . robust --resolve --ledger-from "$F" || true
python3 "$G/gen_heldout.py" --app . split-struct --ledger-from "$F" --apply || fail split_struct "split-struct exit code $?"
python3 "$G/probe_logic.py" --app . plan --ledger "$F" || fail logic "probe_logic plan exit code $?"
python3 "$G/probe_logic.py" --app . run --mech "$MECH" --endpoint "$EP" --runs 2 --skip-fresh --only "$T" --lock "logs/record.$PORT.lock" || fail logic "probe_logic run exit code $?"
python3 "$G/probe_logic.py" --app . check --ledger "$F" --apply || fail logic "probe_logic check exit code $?"
python3 "$G/judge_selfcheck.py" --app . --ledger "$F" --states-dir oracle_generation_probe --only "$T" --apply || fail selfcheck "judge_selfcheck exit code $?"
python3 "$G/mutant_check.py" --app . --ledger "$F" --apply || fail mutant "mutant_check exit code $?"
python3 "$G/heldout_check.py" --app . --ledger "$F" --stage post --apply || true
RT_OUT=$(python3 "$G/redteam.py" --app . --ledger "$F" --write-back --min-valid 1 --twin-min-valid 1 2>&1); RT_RC=$?
# Classify unavailable stub/ops.json as infra ([infra:stub]) rather than task design failure.
if [ $RT_RC -ne 0 ] && printf '%s\n' "$RT_OUT" | grep -qE 'redteam: FAIL — (naive_stub 不存在|ops\.json 不存在|naive_stub 未通过健全性自检|stub 对声明 op 无实现)'; then
  res 0 vm "[infra:stub] redteam stub unavailable (run montage-forge heldout stub-gen check --app .):$(printf '%s\n' "$RT_OUT" | grep -E 'redteam: FAIL|^  -' | head -4 | tr '\n' ' ')"; exit 1
fi
OK=$(python3 - "$F" "$T" <<'PY'
import json, sys
L = json.load(open(sys.argv[1])); L = L.get("tasks") if isinstance(L, dict) else L
t = next((x for x in L if x.get("id") == sys.argv[2]), None)
if t is None: print("task dropped by signing gates (see logs/heldout_dropped.json / logs/heldout_check.json)")
elif not t.get("logic_points"): print("no live verified logic_points (probe_logic)")
elif not (t.get("rt_summary") or {}).get("valid"): print("redteam: no valid test")
elif t.get("audit_fail"): print("structural audit failed: %s" % t["audit_fail"][:2])
PY
)
[ -n "$OK" ] && fail gates "$OK"
res 1 done ""
exit 0
