#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""forge_paths.py — MontageForge tools directory layout and skill root resolution.

Tools are organized by stage under tools/{lib,heldout,gates,runtime,explore,deps,showcase,drive,view}.
Shared comparators and judging primitives live in LIB (tools/lib).
"""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
SKILL = os.path.dirname(TOOLS)
SKILL_ROOT = SKILL
CANON_SKILL = os.path.realpath(os.environ.get("MONTAGE_FORGE_ROOT") or SKILL_ROOT)
LIB = os.path.join(TOOLS, "lib")
HELDOUT = os.path.join(TOOLS, "heldout")
GATES = os.path.join(TOOLS, "gates")
RUNTIME = os.path.join(TOOLS, "runtime")
SEARCH = (LIB, HELDOUT, GATES, RUNTIME)
GATES_DIR = LIB


def find(name, required=True):
    """Resolve script/module filename -> absolute path (lib -> heldout -> gates -> runtime)."""
    for d in SEARCH:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    if required:
        raise FileNotFoundError("montage-forge tools cannot find %s" % name)
    return None


def gates_dir(arg=None):
    """Return the comparator/judging registry directory (defaults to tools/lib)."""
    return os.path.abspath(arg) if arg else LIB


def canonical_dir(here, root=None, canon=None):
    """Return the resolved realpath of a tool directory."""
    return os.path.realpath(here)


def canon_skill():
    """Return the canonical MontageForge skill root directory."""
    return CANON_SKILL


def skill_commit():
    """Return current skill git commit SHA (None if not a git checkout)."""
    try:
        r = subprocess.run(["git", "-C", SKILL, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except Exception:
        return None


def skill_tag(root=None):
    """Return exact git tag at HEAD if the skill root is a tagged checkout, else None."""
    r = os.path.realpath(root or SKILL_ROOT)
    try:
        p = subprocess.run(
            ["git", "-C", r, "describe", "--tags", "--exact-match", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        t = p.stdout.strip()
        if p.returncode == 0 and t:
            return t
    except Exception:
        pass
    return None


def pin_judging_registry(gates, names=("comparators", "judge"), strict=True):
    """Pin `comparators` and `judge` imports to the specified registry directory (or LIB)."""
    import sys
    cand = [d for d in (gates, LIB) if d and os.path.isfile(os.path.join(d, "comparators.py"))]
    if not cand:
        raise RuntimeError("Neither %r nor LIB %r contains comparators.py" % (gates, LIB))
    gates = cand[0]
    g = os.path.realpath(gates)
    while gates in sys.path:
        sys.path.remove(gates)
    while g in sys.path:
        sys.path.remove(g)
    sys.path.insert(0, gates)
    out = {"gates": g, "modules": {}, "evicted": [], "mismatch": []}
    for nm in names:
        m = sys.modules.get(nm)
        f = getattr(m, "__file__", None) if m is not None else None
        if m is not None and (not f or os.path.realpath(os.path.dirname(f)) != g):
            del sys.modules[nm]
            out["evicted"].append({"module": nm, "was": os.path.realpath(f) if f else None})
    for nm in names:
        try:
            m = __import__(nm)
        except Exception as e:
            out["mismatch"].append("%s import 失败: %r" % (nm, e))
            continue
        f = getattr(m, "__file__", None)
        out["modules"][nm] = os.path.realpath(f) if f else None
        if not f or os.path.realpath(os.path.dirname(f)) != g:
            out["mismatch"].append("%s 来自 %s，不是注册表目录 %s" % (nm, out["modules"][nm], g))
    if out["mismatch"] and strict:
        raise RuntimeError("判卷注册表错位(fail loud，禁止静默继续): %s；请核对入口 / --gates / PYTHONPATH" % "；".join(out["mismatch"]))
    return out
