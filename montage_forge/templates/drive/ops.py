"""Shared UI action primitives for <app_id> (Stage 5B Single Frozen Driver).

Rules (DRIVER_PROTOCOL.md):
- Interact ONLY via `ctx.idloc.*` (never import raw CDP/UIA/playwright/pyautogui/tools.idloc).
- Call `ctx.idloc.op_begin("<op_name>")` once at each top-level action entry (not in inner helpers).
- Follow the One-Path Principle: no fallback branches on read results or inside `except`.
- Allowed controlled dynamics: (1) `@idloc_api(kind="reveal")`, (2) `except IdlocError` in snapshot reads,
  (3) at most 1 retry of the exact same gesture, (4) idempotent set-to-target-state checks.
"""


def click_primary_submit(ctx) -> None:
    ctx.idloc.op_begin("click_primary_submit")
    ctx.idloc.click("APP-0001")


def set_toggle(ctx, toggle_id: str, enabled: bool) -> None:
    ctx.idloc.op_begin("set_toggle")
    el = ctx.idloc.find(toggle_id)
    if ctx.idloc.is_checked(el) != enabled:
        ctx.idloc.click(el)
