#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — Single-task driver runner (--target orig|replica) + --verify-branch helper
(DRIVER_PROTOCOL.md §2.2 & STAGE5_SCHEMAS.md §4).
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
from idloc.errors import NOT_FOUND, IdlocError, ViewDropStop  # noqa: E402
from idloc.kernel.backends import BackendAdapter, ElementGeometry, GeometryBox, IdlocSession  # noqa: E402
import stage5_common as C  # noqa: E402


class MockFixtureBackend(BackendAdapter):
    """Deterministic offline fixture backend for testing and CI without live browser/OS."""

    def __init__(self, fixture: dict[str, Any], backend_kind: str = "cdp"):
        self.backend_kind = backend_kind
        self.state: dict[str, Any] = json.loads(json.dumps(fixture))
        self.elements: dict[str, list[dict[str, Any]]] = self.state.get("elements") or {}

    def resolve_elements(self, target_id: str, *, within=None) -> list[Any]:
        items = self.elements.get(target_id, [])
        return [it for it in items if it.get("visible", True)]

    def geometry_native(self, native_ref: Any) -> ElementGeometry:
        vis = bool(native_ref.get("visible", True))
        box = GeometryBox(0.0, 0.0, 100.0, 30.0)
        return ElementGeometry(
            raw_box=box,
            visible_box=box if vis else GeometryBox(0.0, 0.0, 0.0, 0.0),
            clipped=False,
            occluded=not vis,
            visible_fraction=1.0 if vis else 0.0,
        )

    def dispatch_input(self, gesture_class: str, target, payload: dict[str, Any]) -> None:
        if target is None:
            return
        ref = target._native_ref
        if gesture_class == "click":
            if "checked" in ref:
                ref["checked"] = not bool(ref["checked"])
            on_click = ref.get("on_click_append")
            if isinstance(on_click, dict):
                dst_id = on_click["target_id"]
                self.elements.setdefault(dst_id, []).append(dict(on_click["item"]))
        elif gesture_class in ("type_text", "type_keys_text"):
            ref["value"] = str(payload.get("text", ""))

    def read_native(self, kind: str, target, payload: dict[str, Any]) -> Any:
        if kind == "settle":
            return None
        if target is None:
            raise IdlocError(NOT_FOUND, f"No element for read {kind}")
        ref = target._native_ref
        if kind == "read_text":
            return ref.get("text", "")
        if kind == "read_value":
            return ref.get("value", "")
        if kind == "is_checked":
            return ref.get("checked")
        if kind == "is_selected":
            return ref.get("selected")
        if kind == "is_expanded":
            return ref.get("expanded")
        if kind == "is_enabled":
            return ref.get("enabled", True)
        if kind == "read_enum":
            return ref.get("enum")
        if kind == "has_focus":
            return bool(ref.get("focus", False))
        return ref.get(kind)

    def system_call(self, op: str, sys_id: str, payload: dict[str, Any]) -> Any:
        return (self.state.get("system") or {}).get(op, "")


class DriverContext:
    """Public driver context injected into `def run(ctx) -> None:` (STAGE5_SCHEMAS.md §4)."""

    def __init__(
        self,
        *,
        task_id: str,
        session: IdlocSession,
        args: dict[str, Any],
        steps: list[dict[str, Any]],
        reads_path: Path,
    ):
        self.task_id = task_id
        self.idloc = session
        self.args = args
        self.steps = steps
        self._reads_path = reads_path
        self.snapshots: dict[str, dict[str, Any]] = {}
        self.stopped_by_view_drop: dict[str, Any] | None = None

    def record_snapshot(self, step_id: str, data: dict[str, Any]) -> None:
        self.snapshots[str(step_id)] = dict(data)
        self._flush_reads()

    def _flush_reads(self) -> None:
        payload = {
            "task": self.task_id,
            "snapshots": self.snapshots,
            "stopped_by_view_drop": self.stopped_by_view_drop,
        }
        C.atomic_write_json(self._reads_path, payload)


def compute_normalized_path_sig(
    trace_records: list[dict[str, Any]],
    *,
    prefix_before_op_seq: int | None = None,
) -> str:
    """Compute normalized path_sig SHA256 (DRIVER_PROTOCOL.md §2.2, normalization rules)."""
    norm: list[tuple[Any, ...]] = []
    last_gesture: tuple[Any, ...] | None = None
    state_reads: set[tuple[int, Any]] = set()
    _STATE_READ_APIS = {"is_checked", "is_selected", "is_expanded"}
    _TOGGLE_APIS = {"click", "press_keys"}
    for rec in trace_records:
        op_seq = int(rec.get("op_seq", 0))
        if prefix_before_op_seq is not None and op_seq >= prefix_before_op_seq:
            break
        api = str(rec.get("api") or "")
        if api == "op_begin":
            continue
        lid = rec.get("id")
        gests = tuple(rec.get("gesture_classes") or ())
        if api in _STATE_READ_APIS and lid is not None:
            state_reads.add((op_seq, lid))
        # Rule 1: reveal folded_span normalized to single node
        # Rule 2: collapse consecutive duplicate identical gesture retries (even across intervening verify reads)
        # Rule 3: set-to-target-state (state read followed by 0 or 1 toggle gesture on the same id in the same op_seq)
        if gests and api in _TOGGLE_APIS and (op_seq, lid) in state_reads:
            state_reads.discard((op_seq, lid))
            continue
        sig_item = (op_seq, api, lid, gests)
        if gests:
            if last_gesture == sig_item:
                continue
            last_gesture = sig_item
        norm.append(sig_item)
    return C.canonical_json_sha256(norm)


def _load_view_drop_triggers(app_dir: Path, task_id: str) -> dict[str, int]:
    rows = C.read_tsv_if_exists(app_dir / "drive" / "UNJUDGED.tsv", C.TSV_HEADERS["UNJUDGED.tsv"])
    triggers: dict[str, int] = {}
    for r in rows:
        if r.get("task") != task_id:
            continue
        if r.get("source_kind") != "view_drop" or r.get("impact_kind") != "action_impacted":
            continue
        try:
            op_seq = int(r["trigger_op_seq"])
        except ValueError:
            continue
        for did in [x.strip() for x in r.get("dropped_ids", "").split(",") if x.strip() and x.strip() != "-"]:
            if did not in triggers or op_seq < triggers[did]:
                triggers[did] = op_seq
    return triggers


def execute_task(
    app_dir: Path,
    task_id: str,
    *,
    target: str = "orig",
    out_dir: Path | None = None,
    backend: BackendAdapter | None = None,
    target_config: dict[str, Any] | None = None,
    cdp_host: str | None = None,
    cdp_port: int | None = None,
    page_url: str | None = None,
    clock_shift_sec: int = 0,
    verify_branch: str | None = None,
) -> tuple[int, Path, dict[str, Any]]:
    drive_dir = app_dir / "drive"
    profile = C.load_json(drive_dir / "runtime_profile.json")
    _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
    _, orig_rows = C.read_tsv(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
    _, gest_rows = C.read_tsv(drive_dir / "GESTURES.tsv", C.TSV_HEADERS["GESTURES.tsv"])

    orig_map_by_id = {r["id"]: r for r in orig_rows}
    owned_backend = False
    if backend is None:
        backend = idloc.connect_backend(
            profile,
            target=target,
            orig_map=orig_map_by_id,
            target_config=target_config,
            cdp_host=cdp_host,
            cdp_port=cdp_port,
            page_url=page_url,
            task_id=task_id,
        )
        owned_backend = True

    task_obj = next((t for t in C.load_ledger_tasks(app_dir) if str(t.get("id")) == task_id), {})
    run_id = f"run_{target}_{task_id}_{uuid.uuid4().hex[:8]}"
    run_dir = out_dir if out_dir is not None else (drive_dir / "runs" / run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    trace_path = run_dir / "idloc_trace.jsonl"
    if trace_path.exists():
        trace_path.unlink()

    task_override = (profile.get("task_overrides") or {}).get(task_id) or {}
    settle_ms = int(task_override.get("gesture_settle_ms", profile.get("gesture_settle_ms", 120)))
    view_drop_triggers = _load_view_drop_triggers(app_dir, task_id) if target == "replica" else {}
    session = IdlocSession(
        target=target,
        platform=str(profile.get("platform", "web")),
        backend=backend,
        allowed_gestures=[(r["gesture_class"], r["key_or_params"], r["scope"]) for r in gest_rows],
        id_table={r["id"]: r for r in id_rows},
        orig_map=orig_map_by_id,
        view_drop_triggers=view_drop_triggers,
        gesture_settle_ms=settle_ms,
        trace_path=trace_path,
    )
    ctx = DriverContext(
        task_id=task_id,
        session=session,
        args=dict(task_obj.get("args") or {}),
        steps=list(task_obj.get("steps") or task_obj.get("clean_steps") or []),
        reads_path=run_dir / "reads.json",
    )

    # Ensure app_dir & tools_dir are on sys.path for `from drive.drivers import ...`
    for p in (str(app_dir), str(TOOLS_DIR)):
        if p not in sys.path:
            sys.path.insert(0, p)

    task_file = drive_dir / "drivers" / "tasks" / f"{task_id}.py"
    spec = importlib.util.spec_from_file_location(f"stage5_task_{task_id}_{uuid.uuid4().hex[:6]}", task_file)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load task script {task_file}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    status = "ok"
    err_msg = ""
    try:
        mod.run(ctx)
    except ViewDropStop as vds:
        status = "stopped_by_view_drop"
        ctx.stopped_by_view_drop = {
            "dropped_id": vds.dropped_id,
            "trigger_op_seq": vds.trigger_op_seq,
        }
    except Exception as exc:
        status = "error"
        err_msg = f"{type(exc).__name__}: {exc}"
    finally:
        if owned_backend and hasattr(backend, "close"):
            try:
                backend.close()  # type: ignore[attr-defined]
            except Exception:
                pass

    ctx._flush_reads()
    prefix_cut = ctx.stopped_by_view_drop["trigger_op_seq"] if ctx.stopped_by_view_drop else None
    path_sig = compute_normalized_path_sig(session.trace_records, prefix_before_op_seq=prefix_cut)
    C.atomic_write_text(run_dir / "path_sig.txt", path_sig + "\n")

    gt_diff: list[str] | None = None
    if target == "orig" and status == "ok":
        import lock as locker

        _, gt_errs = locker._check_assertions_and_ne(app_dir, task_id, C.load_json(run_dir / "reads.json"))
        gt_diff = gt_errs

    meta = {
        "run_id": run_dir.name,
        "task": task_id,
        "target": target,
        "status": status,
        "error": err_msg,
        "clock_shift_sec": clock_shift_sec,
        "path_sig": path_sig,
        "stopped_by_view_drop": ctx.stopped_by_view_drop,
        "verified_branch": verify_branch,
        "gt_diff_errors": gt_diff,
        "finished_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    C.atomic_write_json(run_dir / "meta.json", meta)
    return (0 if status in ("ok", "stopped_by_view_drop") else 2), run_dir, meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5 single-task driver runner (--target orig|replica)")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--task", required=True, help="Task ID")
    ap.add_argument("--target", choices=("orig", "replica"), default="orig")
    ap.add_argument("--target-config", default=None, help="Replica entry JSON for --target replica")
    ap.add_argument("--cdp-host", default=None, help="Override CDP host (default from runtime_profile.json / 127.0.0.1)")
    ap.add_argument("--cdp-port", type=int, default=None, help="Override CDP remote debugging port")
    ap.add_argument("--page-url", default=None, help="Optional URL substring filter for CDP page selection")
    ap.add_argument("--out", default=None, help="Optional run output directory")
    ap.add_argument("--mock-fixture", default=None, help="Offline JSON fixture backend for deterministic testing")
    ap.add_argument("--verify-branch", default=None, help="Stateless DEAD_PATHS(c) branch proof (<file:line>)")
    args = ap.parse_args(argv)

    app_dir = Path(args.app).resolve()
    backend: BackendAdapter | None = None
    if args.mock_fixture:
        backend = MockFixtureBackend(C.load_json(Path(args.mock_fixture)))
    target_cfg = C.load_json(Path(args.target_config)) if args.target_config else None
    out_dir = Path(args.out).resolve() if args.out else None

    rc, run_dir, meta = execute_task(
        app_dir,
        args.task,
        target=args.target,
        out_dir=out_dir,
        backend=backend,
        target_config=target_cfg,
        cdp_host=args.cdp_host,
        cdp_port=args.cdp_port,
        page_url=args.page_url,
        verify_branch=args.verify_branch,
    )
    print(f"[run] task={args.task} target={args.target} status={meta['status']} dir={run_dir} path_sig={meta['path_sig'][:12]}")
    if meta.get("error"):
        print(f"[run] error: {meta['error']}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
