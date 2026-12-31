"""Thin task driver template for `drive/drivers/tasks/<task_id>.py`.

Contract (STAGE5_SCHEMAS.md §4):
- Must expose a single entry point: `def run(ctx) -> None:`
- Read task inputs ONLY from `ctx.args` / `ctx.steps[i]["args"]` (never hardcode GT values).
- Record checkpoint snapshots via `ctx.record_snapshot(step_id, data)`.
"""
from drive.drivers import fields, ops


def run(ctx) -> None:
    ops.set_toggle(ctx, "APP-0004", enabled=bool(ctx.args.get("urgent", False)))
    ops.click_primary_submit(ctx)
    ctx.record_snapshot("final", fields.snapshot_main(ctx, step_id="final"))
