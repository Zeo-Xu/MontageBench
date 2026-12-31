"""Shared visible-state snapshot readers for <app_id> (Stage 5B Single Frozen Driver).

Rules (DRIVER_PROTOCOL.md & STAGE5_SCHEMAS.md):
- Call `ctx.idloc.op_begin("snapshot:<step_id>")` at snapshot entry.
- Wrap every readable `ctx.idloc.*` call in `try / except IdlocError as e:` and set the failed
  field to `None` while recording `errs[field] = e.code`.
- NEVER use bare `except:` or `except Exception:` (would silently swallow `ViewDropStop`).
- Return raw on-screen text/state only; do NOT wash/reformat text (`R3-readfmt`).
"""
from idloc import IdlocError


def snapshot_main(ctx, step_id: str = "final") -> dict:
    ctx.idloc.op_begin(f"snapshot:{step_id}")
    reads: dict = {}
    errs: dict = {}

    try:
        reads["items"] = [ctx.idloc.read_text(x) for x in ctx.idloc.find_all("APP-0002")]
    except IdlocError as e:
        reads["items"] = None
        errs["items"] = e.code

    try:
        reads["urgent"] = ctx.idloc.is_checked("APP-0004")
    except IdlocError as e:
        reads["urgent"] = None
        errs["urgent"] = e.code

    reads["_readErrors"] = errs
    return reads
