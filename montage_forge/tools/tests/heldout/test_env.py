# -*- coding: utf-8 -*-
"""MontageForge held-out test bootstrap: adds tools/{lib,heldout,gates,runtime} to sys.path."""
import os, sys
sys.dont_write_bytecode = True
TESTS = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(TESTS))
LIB, HELDOUT, GATES, RUNTIME = (os.path.join(TOOLS, d) for d in ("lib", "heldout", "gates", "runtime"))
for _d in (RUNTIME, GATES, HELDOUT, LIB):
    if _d not in sys.path: sys.path.insert(0, _d)
FIX = os.path.join(TESTS, "fixtures")


def defaults(*vals):
    """Fill missing positional sys.argv entries with defaults."""
    a = sys.argv[1:]
    sys.argv[1:] = a + [str(v) for v in vals[len(a):]]
