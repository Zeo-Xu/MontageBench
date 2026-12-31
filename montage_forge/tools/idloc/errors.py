# -*- coding: utf-8 -*-
"""Error and control-flow signal definitions for tools/idloc (IDLOC_STANDARD.md §3.2)."""
from __future__ import annotations

NOT_FOUND = "NOT_FOUND"
AMBIGUOUS = "AMBIGUOUS"
GESTURE_NOT_ALLOWED = "GESTURE_NOT_ALLOWED"
TIMEOUT = "TIMEOUT"
UNKNOWN_ID = "UNKNOWN_ID"
CONFIG_ERROR = "CONFIG_ERROR"
INPUT_ERROR = "INPUT_ERROR"
KERNEL_MUTATION_VIOLATION = "KERNEL_MUTATION_VIOLATION"

ALL_ERROR_CODES: frozenset[str] = frozenset({
    NOT_FOUND,
    AMBIGUOUS,
    GESTURE_NOT_ALLOWED,
    TIMEOUT,
    UNKNOWN_ID,
    CONFIG_ERROR,
    INPUT_ERROR,
    KERNEL_MUTATION_VIOLATION,
})


class IdlocError(Exception):
    """Recoverable locator/read error intended for `_readErrors` isolation."""

    def __init__(self, code: str, message: str = "", *, target_id: str | None = None):
        if code not in ALL_ERROR_CODES:
            raise ValueError(f"Unknown IdlocError code: {code!r}")
        self.code = code
        self.message = message or code
        self.target_id = target_id
        super().__init__(f"[{code}] {self.message}")


class ViewDropStop(BaseException):
    """Non-IdlocError deterministic prefix-truncation signal for 5C action VIEW_DROP.

    Inherits from BaseException (NOT Exception / IdlocError) so snapshot `except IdlocError`
    blocks can never swallow it, and `da.py` (`R3-snapraise`) independently forbids bare
    `except:` / `except Exception:` / catching `ViewDropStop`.
    """

    def __init__(self, dropped_id: str, trigger_op_seq: int, message: str = ""):
        self.dropped_id = dropped_id
        self.trigger_op_seq = trigger_op_seq
        self.message = message or f"ViewDropStop at op_seq={trigger_op_seq} on dropped id={dropped_id}"
        super().__init__(self.message)
