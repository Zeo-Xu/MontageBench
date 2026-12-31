#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage5_gate_pass.py — Stage 5 HMAC gate_pass_{4,5}.json writer & verifier,
strictly compatible with tools/gates/gate_pass.py envelope.

  Verify: stage5_gate_pass.py --verify <1|1b|2|3|4|5> --app <app_dir>
  Write:  NO CLI write entry. Only known Stage 5 gate writers (`stage5_gate4.py`,
          `stage5_gate5.py`) inside `tools/gates/` may call `write_pass` in-process.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import inspect
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

GATES_DIR = Path(__file__).resolve().parent
TOOLS_DIR = GATES_DIR.parent
SKILL_ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR / "lib") not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR / "lib"))

import stage5_common as C  # noqa: E402

STAGE_WRITERS: dict[str, str] = {
    "4": "stage5_gate4.py",
    "5": "stage5_gate5.py",
}

REQUIRED_INPUTS: dict[str, tuple[str, ...]] = {
    "4": (
        "drive/ID_TABLE.tsv",
        "drive/ORIG_MAP.tsv",
        "drive/GESTURES.tsv",
        "drive/LOCKED.tsv",
        "drive/STRICT_RULES.tsv",
        "drive/runtime_profile.json",
        "drive/nv_review_queue.json",
        "tasks/ledger.json",
    ),
    "5": (
        "gate_pass_4.json",
        "drive/LOCKED.tsv",
        "drive/spot_check_report.json",
        "view/VIEW_EVIDENCE.json",
        "taskbook/GIVEN_TASK.md",
        "taskbook/id_kit/REPLICA_VIEW.tsv",
        "taskbook/id_kit/SHA256SUMS",
        "FREEZE.md",
        "MANIFEST.sha256",
    ),
}


def _assert_canonical_gates_dir() -> None:
    forge_root = os.environ.get("MONTAGE_FORGE_ROOT")
    if forge_root:
        expected = os.path.realpath(str(Path(forge_root) / "tools" / "gates"))
        here = os.path.realpath(str(GATES_DIR))
        if here != expected:
            print(
                f"[stage5_gate_pass] REFUSED: non-canonical gates dir {here} != {expected}",
                file=sys.stderr,
            )
            sys.exit(2)


def _secret() -> bytes:
    _assert_canonical_gates_dir()
    here = os.path.realpath(str(GATES_DIR))
    sec_path = Path(here) / ".gate_secret"
    if not sec_path.exists():
        sec_path.write_bytes(os.urandom(32))
        try:
            os.chmod(sec_path, 0o600)
        except OSError:
            pass
    return hashlib.sha256(sec_path.read_bytes() + here.encode("utf-8")).digest()


def _nonce(writer_sha: str, inputs_sha: dict[str, str], ts: float, extra: dict[str, Any] | None = None) -> str:
    msg = json.dumps(
        {"w": writer_sha, "i": inputs_sha, "t": ts, "e": C.canonical_json_sha256(extra or {})},
        sort_keys=True,
    ).encode("utf-8")
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()


def pass_path(app: str | Path, stage: str | int) -> Path:
    return Path(app).resolve() / f"gate_pass_{stage}.json"


def write_pass(
    stage: str | int,
    app: str | Path,
    result: str,
    input_rels: list[str],
    extra: dict[str, Any] | None = None,
) -> Path:
    st = str(stage)
    if st not in STAGE_WRITERS:
        print(f"[stage5_gate_pass] unsupported stage {st!r}", file=sys.stderr)
        sys.exit(2)

    caller_abs = os.path.realpath(os.path.abspath(inspect.stack()[1].filename))
    expected_writer = os.path.realpath(str(GATES_DIR / STAGE_WRITERS[st]))
    if caller_abs != expected_writer:
        print(
            f"[stage5_gate_pass] REFUSED write_pass: caller {caller_abs} != {expected_writer}",
            file=sys.stderr,
        )
        sys.exit(2)

    app_dir = Path(app).resolve()
    writer_sha = C.sha256_file(caller_abs)
    gp_sha = C.sha256_file(__file__)
    inputs_rec: dict[str, dict[str, Any]] = {}
    for rel in sorted(set(input_rels)):
        fp = app_dir / rel
        if not fp.is_file():
            print(f"[stage5_gate_pass] missing input artifact: {fp}", file=sys.stderr)
            sys.exit(2)
        inputs_rec[rel] = {
            "sha256": C.sha256_file(fp),
            "mtime": os.path.getmtime(fp),
        }

    ts = time.time() if result == "PASS" else 0.0
    inputs_sha = {k: v["sha256"] for k, v in inputs_rec.items()}
    extra_obj = extra or {}
    rec = {
        "stage": st,
        "result": result,
        "ts": ts,
        "writer": f"tools/gates/{STAGE_WRITERS[st]}",
        "writer_sha256": writer_sha,
        "gate_pass_sha256": gp_sha,
        "inputs": inputs_rec,
        "extra": extra_obj,
        "nonce": _nonce(writer_sha, inputs_sha, ts, extra_obj),
    }
    out = pass_path(app_dir, st)
    C.atomic_write_json(out, rec)
    print(f"[stage5_gate_pass] wrote {out} result={result}")
    return out


def _delegate_v1_verify(stage: str, app_dir: Path) -> tuple[bool, str]:
    cand = GATES_DIR / "gate_pass.py"
    if cand.is_file():
        env = dict(os.environ)
        env["MONTAGE_FORGE_ROOT"] = str(cand.parents[2])
        proc = subprocess.run(
            [sys.executable, str(cand), "--verify", stage, "--app", str(app_dir)],
            capture_output=True,
            text=True,
            env=env,
        )
        msg = (proc.stdout + proc.stderr).strip()
        return (proc.returncode == 0), msg
    return False, f"gate_pass.py not found to verify stage `{stage}`"


def verify(stage: str | int, app: str | Path) -> tuple[bool, str]:
    st = str(stage)
    app_dir = Path(app).resolve()
    if st in ("1", "1b", "2", "3"):
        return _delegate_v1_verify(st, app_dir)
    if st not in STAGE_WRITERS:
        return False, f"Unknown stage `{st}` (expected 1|1b|2|3|4|5)"

    p = pass_path(app_dir, st)
    if not p.is_file():
        return False, f"gate_pass_{st}.json does not exist — Stage {st} gate not passed"
    try:
        rec = C.load_json(p)
    except Exception as exc:
        return False, f"gate_pass_{st}.json unreadable: {exc}"

    if rec.get("result") != "PASS":
        return False, f"gate_pass_{st}.json result={rec.get('result')!r} != 'PASS'"

    expected_writer_rel = f"tools/gates/{STAGE_WRITERS[st]}"
    writer_path = GATES_DIR / STAGE_WRITERS[st]
    if rec.get("writer") != expected_writer_rel or not writer_path.is_file():
        return False, f"gate_pass_{st}.json writer={rec.get('writer')!r} != {expected_writer_rel!r}"
    if rec.get("writer_sha256") != C.sha256_file(writer_path):
        return False, f"Gate writer `{STAGE_WRITERS[st]}` was modified after signing — re-run Gate {st}"
    if rec.get("gate_pass_sha256") != C.sha256_file(__file__):
        return False, "stage5_gate_pass.py was modified after signing — re-run Gate"

    inputs_map = rec.get("inputs") or {}
    missing_req = [req for req in REQUIRED_INPUTS.get(st, ()) if req not in inputs_map]
    if missing_req:
        return False, f"gate_pass_{st}.json missing mandatory locked inputs: {missing_req}"

    inputs_sha: dict[str, str] = {}
    for rel, meta in inputs_map.items():
        fp = app_dir / rel
        if not fp.is_file():
            return False, f"Locked input artifact disappeared: `{rel}`"
        cur_sha = C.sha256_file(fp)
        inputs_sha[rel] = cur_sha
        if cur_sha != meta.get("sha256"):
            return False, f"Locked input artifact `{rel}` was modified after Gate {st} (sha256 mismatch)"
        if os.path.getmtime(fp) > float(rec.get("ts", 0.0)) + 1e-6:
            return False, f"Locked input artifact `{rel}` mtime is newer than Gate {st} pass"

    extra_obj = rec.get("extra") or {}
    for opt_rel in extra_obj.get("absent_optional_inputs") or ():
        if (app_dir / opt_rel).exists():
            return False, (
                f"Optional artifact `{opt_rel}` was absent at Gate {st} signing but now exists — re-run Gate {st}"
            )

    if rec.get("nonce") != _nonce(rec["writer_sha256"], inputs_sha, float(rec.get("ts", 0.0)), extra_obj):
        return False, f"gate_pass_{st}.json HMAC nonce verification failed (forged/tampered/copied)"

    return True, f"gate_pass_{st} OK (writer={expected_writer_rel}, {len(inputs_sha)} inputs verified)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify HMAC-signed gate_pass_<stage>.json (--verify 1|1b|2|3|4|5)")
    ap.add_argument("--verify", required=True, help="Single stage value: 1 / 1b / 2 / 3 / 4 / 5")
    ap.add_argument("--app", default=".", help="App workspace directory")
    args = ap.parse_args(argv)
    ok, msg = verify(args.verify, args.app)
    print(f"[gate_pass] {msg}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
