#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""idloc_lint.py — Automated 6-rule mechanical AST & CORE.sha256 linter for
tools/idloc/ext/*.py (IDLOC_STANDARD.md §6).

Rules enforced:
  Rule 1: CORE.sha256 byte-for-byte zero modification + star single-file ext/<verb>_<object>.py
          (>=2 words, 1 file == 1 matching @idloc_api fn, no ext/_*.py, no cross-ext imports) +
          strictly sandboxed imports (pure-compute stdlib + idloc.{kernel,std,_api_meta,errors});
          forbids time/os/sys/subprocess/pathlib/socket/open/eval/exec/global/nonlocal/lru_cache
          and private `._*` attribute access.
  Rule 2: @idloc_api honesty AST reverse-check (tier=="ext", id_args/sys_args/text_args match fn
          params & cover forwarded args to std/kernel, raises & gesture_classes are supersets of
          called std/kernel APIs, locate/read cannot call gesture/control/reveal).
  Rule 3: ID-scoped visibility (`id_args` non-empty) + controlled entries only; `cdp_eval_on`
          requires static sync literal `fn_js` + full escape/mutation/async lexical blacklist;
          `uia_query` requires `visible_only=True`.
  Rule 4: One-path + no formatting: forbids `while`, forbids gesture/control/reveal/wait in plain
          `for`, forbids locate/read/gesture/control/reveal calls inside `except`, forbids
          .lower/.upper/.replace/re.sub on visible text, runs R2-gt if `--app` has ledger.
  Rule 5: Zero app-private selectors/URLs/framework classes (.cm-, .el-, .ant-, .mui-,
          http://, https://) or literal logical IDs.
  Rule 6: `kind` strictly in {"locate","reveal","gesture","control","read","wait"},
          `platforms` MUST be ("cdp", "uia") (100% dual-platform); calling `cdp_eval_on` or
          `uia_query` MUST go through `kernel.dispatch_backend(el, cdp=..., uia=...)` with two
          non-empty, non-stub branches; forbids magic pixel thresholds on `element_geometry`.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
from idloc.kernel.backends import validate_cdp_eval_js  # noqa: E402
import stage5_common as C  # noqa: E402

ALLOWED_STDLIB_IMPORTS: frozenset[str] = frozenset({
    "__future__", "math", "re", "dataclasses", "typing", "collections", "itertools",
})
ALLOWED_IDLOC_MODULES: frozenset[str] = frozenset({
    "idloc", "idloc.kernel", "idloc.std", "idloc._api_meta", "idloc.errors",
})
FORBIDDEN_BUILTINS: frozenset[str] = frozenset({
    "open", "eval", "exec", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals",
})
FORBIDDEN_WASH_METHODS: frozenset[str] = frozenset({
    "lower", "upper", "replace", "casefold", "title", "capitalize",
})
PRIVATE_SELECTOR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\.cm-"),
    re.compile(r"\.el-"),
    re.compile(r"\.ant-"),
    re.compile(r"\.mui-"),
    re.compile(r"https?://"),
)
LITERAL_ID_RE = re.compile(r"\b[A-Z]{2,}[A-Z0-9_]*-(?:\d{4}|S\d{3})\b")
GEOM_PIXEL_ATTRS: frozenset[str] = frozenset({"width", "height", "x", "y"})


def _literal_value(node: ast.AST) -> tuple[bool, Any]:
    try:
        return True, ast.literal_eval(node)
    except Exception:
        return False, None


def _call_name(node: ast.Call) -> tuple[str | None, str | None]:
    """Return (qualifier, func_name) for `qual.fn(...)` or `(None, fn)`."""
    if isinstance(node.func, ast.Name):
        return None, node.func.id
    if isinstance(node.func, ast.Attribute):
        if isinstance(node.func.value, ast.Name):
            return node.func.value.id, node.func.attr
        if isinstance(node.func.value, ast.Attribute):
            return node.func.value.attr, node.func.attr
    return None, None


def _is_stub_callable(fn_node: ast.AST, local_defs: dict[str, ast.FunctionDef]) -> bool:
    """Return True if a callback is empty, `pass`, `return None`, or a pure `raise` stub."""
    if isinstance(fn_node, ast.Name) and fn_node.id in local_defs:
        body = [
            s for s in local_defs[fn_node.id].body
            if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str))
        ]
        if not body:
            return True
        if all(isinstance(s, (ast.Pass, ast.Raise)) for s in body):
            return True
        if len(body) == 1 and isinstance(body[0], ast.Return):
            if body[0].value is None or (isinstance(body[0].value, ast.Constant) and body[0].value.value is None):
                return True
        return False
    if isinstance(fn_node, ast.Lambda):
        if isinstance(fn_node.body, ast.Constant) and fn_node.body.value is None:
            return True
        return False
    return True


def _extract_gt_strings(app_dir: Path | None) -> set[str]:
    """Extract non-trivial GT expectation strings from tasks/ledger.json for R2-gt check."""
    if app_dir is None:
        return set()
    tasks = C.load_ledger_tasks(app_dir)
    inputs: set[str] = set()
    gt_vals: set[str] = set()
    trivial = {"true", "false", "none", "null", "0", "1", "ok", "yes", "no", "ascending", "descending"}

    def _collect_inputs(obj: Any) -> None:
        if isinstance(obj, str) and len(obj) >= 4:
            inputs.add(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                _collect_inputs(v)
        elif isinstance(obj, list):
            for v in obj:
                _collect_inputs(v)

    for t in tasks:
        if not C.is_heldout_task(t):
            continue
        _collect_inputs(t.get("args") or {})
        for st in (t.get("steps") or t.get("clean_steps") or []):
            if isinstance(st, dict):
                _collect_inputs(st.get("args") or {})
        for a in C.iter_task_assertions(t):
            exp = a.get("expected")
            if isinstance(exp, str) and len(exp) >= 6 and exp.lower() not in trivial:
                gt_vals.add(exp)
    return gt_vals - inputs


def lint_ext_file(py_path: Path, *, gt_strings: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    stem = py_path.stem

    # Rule 1: naming & star single-file
    if py_path.name.startswith("_"):
        errors.append(f"[R1] {py_path.name}: helper modules `ext/_*.py` are forbidden")
        return errors
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", stem):
        errors.append(f"[R1] {py_path.name}: filename must follow `<verb>_<object>[_<qualifier>].py` (>=2 words)")

    try:
        src = py_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_path))
    except SyntaxError as exc:
        return [f"[R1] {py_path.name}: syntax error: {exc}"]

    # Rule 1: sandboxed imports & module-level mutable state
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if alias.name.startswith("idloc.ext") or top == "ext":
                    errors.append(f"[R1] {py_path.name}:{node.lineno}: cross-ext import `{alias.name}` is forbidden")
                elif alias.name in ALLOWED_IDLOC_MODULES or top in ALLOWED_STDLIB_IMPORTS:
                    continue
                else:
                    errors.append(f"[R1] {py_path.name}:{node.lineno}: forbidden import `{alias.name}`")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level and node.level > 0:
                errors.append(f"[R1] {py_path.name}:{node.lineno}: relative imports are forbidden in ext/")
            elif mod.startswith("idloc.ext") or mod == "ext":
                errors.append(f"[R1] {py_path.name}:{node.lineno}: cross-ext import from `{mod}` is forbidden")
            elif mod in ALLOWED_IDLOC_MODULES or mod.split(".")[0] in ALLOWED_STDLIB_IMPORTS:
                for alias in node.names:
                    if alias.name == "ext" or alias.name.startswith("_") and mod != "idloc._api_meta":
                        errors.append(f"[R1] {py_path.name}:{node.lineno}: forbidden symbol `{alias.name}` from `{mod}`")
            else:
                errors.append(f"[R1] {py_path.name}:{node.lineno}: forbidden import from `{mod}`")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            errors.append(f"[R1] {py_path.name}:{node.lineno}: `global`/`nonlocal` state is forbidden")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            errors.append(f"[R1] {py_path.name}:{node.lineno}: private attribute access `.{node.attr}` is forbidden")
        elif isinstance(node, ast.Name) and node.id == "lru_cache":
            errors.append(f"[R1] {py_path.name}:{node.lineno}: `lru_cache` module-level cache is forbidden")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_BUILTINS:
            errors.append(f"[R1] {py_path.name}:{node.lineno}: forbidden builtin `{node.func.id}()`")

    # Module-level top-level public functions & @idloc_api discovery
    decorated_fns: list[tuple[ast.FunctionDef, ast.Call]] = []
    public_top_fns: list[ast.FunctionDef] = []
    for stmt in tree.body:
        if isinstance(stmt, ast.FunctionDef):
            if not stmt.name.startswith("_"):
                public_top_fns.append(stmt)
            for dec in stmt.decorator_list:
                if isinstance(dec, ast.Call):
                    _, dname = _call_name(dec)
                    if dname == "idloc_api":
                        decorated_fns.append((stmt, dec))

    if len(decorated_fns) != 1:
        errors.append(f"[R1] {py_path.name}: must define exactly 1 @idloc_api function, found {len(decorated_fns)}")
        return errors
    if len(public_top_fns) != 1 or public_top_fns[0].name != stem:
        errors.append(f"[R1] {py_path.name}: must export exactly 1 public function named `{stem}`")
        return errors

    fn_node, dec_call = decorated_fns[0]
    if fn_node.name != stem:
        errors.append(f"[R1] {py_path.name}: @idloc_api function `{fn_node.name}` must match filename `{stem}`")

    # Parse @idloc_api keyword metadata statically
    dec_meta: dict[str, Any] = {}
    for kw in dec_call.keywords:
        if kw.arg is None:
            errors.append(f"[R2] {py_path.name}:{dec_call.lineno}: **kwargs in @idloc_api is forbidden")
            continue
        ok_lit, val = _literal_value(kw.value)
        if not ok_lit:
            errors.append(f"[R2] {py_path.name}:{dec_call.lineno}: @idloc_api({kw.arg}=...) must be a static literal")
        else:
            dec_meta[kw.arg] = val

    tier = dec_meta.get("tier")
    kind = dec_meta.get("kind")
    id_args = tuple(dec_meta.get("id_args") or ())
    sys_args = tuple(dec_meta.get("sys_args") or ())
    text_args = tuple(dec_meta.get("text_args") or ())
    gesture_classes = tuple(dec_meta.get("gesture_classes") or ())
    platforms = tuple(dec_meta.get("platforms") or ())
    raises = tuple(dec_meta.get("raises") or ())

    # Rule 2 & Rule 6: tier, kind, platforms, signature match
    if tier != "ext":
        errors.append(f"[R2] {py_path.name}: @idloc_api tier must be 'ext', got {tier!r}")
    if kind not in C.EXT_ALLOWED_KINDS:
        errors.append(f"[R6] {py_path.name}: ext kind {kind!r} not in allowed set {sorted(C.EXT_ALLOWED_KINDS)}")
    if set(platforms) != {"cdp", "uia"} or len(platforms) != 2:
        errors.append(f"[R6] {py_path.name}: ext must declare dual platforms=('cdp', 'uia'), got {platforms!r}")
    if not id_args:
        errors.append(f"[R3] {py_path.name}: ext must bind at least one logical ID in id_args")

    fn_params = [a.arg for a in fn_node.args.args] + [a.arg for a in fn_node.args.kwonlyargs]
    fn_param_set = set(fn_params)
    for group_name, group_vals in (("id_args", id_args), ("sys_args", sys_args), ("text_args", text_args)):
        for p in group_vals:
            if p not in fn_param_set:
                errors.append(f"[R2] {py_path.name}: @idloc_api {group_name} references unknown param `{p}`")

    # Collect all helper function defs (nested AND module-level `_helper`) for stub & rule checking
    local_defs: dict[str, ast.FunctionDef] = {
        n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n is not fn_node
    }

    # Walk the ENTIRE module AST (including module-level `_helper` functions) for Rules 2, 3, 4, 5, 6
    called_cdp_or_uia = False
    has_valid_dispatch_backend = False
    geom_vars: set[str] = set()
    text_vars: set[str] = set()

    # Track calls inside `for` and `except` across the entire module
    for node in ast.walk(tree):
        # Rule 4: forbid `while`
        if isinstance(node, ast.While):
            errors.append(f"[R4] {py_path.name}:{node.lineno}: `while` loop is forbidden (use kernel.bounded_iterate)")

        # Track element_geometry & read_text/read_value variable bindings
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            q, cname = _call_name(node.value)
            if cname == "element_geometry":
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        geom_vars.add(t.id)
            if cname in ("read_text", "read_value", "read_visible_document", "read_leaves"):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        text_vars.add(t.id)

        # Rule 4: forbid UI calls inside plain `for`
        if isinstance(node, ast.For):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call):
                    _, icname = _call_name(inner)
                    imeta = idloc.API_META.get(icname or "")
                    if imeta and imeta.kind in ("gesture", "control", "reveal", "wait"):
                        errors.append(
                            f"[R4] {py_path.name}:{inner.lineno}: calling `{icname}` (kind={imeta.kind}) "
                            f"inside plain `for` is forbidden (use kernel.bounded_iterate)"
                        )

        # Rule 4: forbid fallback calls inside `except`
        if isinstance(node, ast.ExceptHandler):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call):
                    _, icname = _call_name(inner)
                    imeta = idloc.API_META.get(icname or "")
                    if imeta and imeta.kind in ("locate", "read", "gesture", "control", "reveal"):
                        errors.append(
                            f"[R4] {py_path.name}:{inner.lineno}: fallback UI call `{icname}` inside `except` is forbidden"
                        )

        # Rule 4: forbid text washing (.lower/.upper/.replace/re.sub)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in FORBIDDEN_WASH_METHODS:
                # Ban unconditionally on read_text/read_value expressions or tracked text vars
                val = node.func.value
                is_direct_read = isinstance(val, ast.Call) and (_call_name(val)[1] in ("read_text", "read_value"))
                is_text_var = isinstance(val, ast.Name) and val.id in text_vars
                if is_direct_read or is_text_var or kind == "read":
                    errors.append(
                        f"[R4] {py_path.name}:{node.lineno}: text formatting/washing `.{node.func.attr}()` is forbidden in ext/"
                    )
            if isinstance(node.func.value, ast.Name) and node.func.value.id == "re" and node.func.attr == "sub":
                errors.append(f"[R4] {py_path.name}:{node.lineno}: `re.sub()` text washing is forbidden in ext/")

        # Rule 5 & R2-gt: inspect string constants
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            for pat in PRIVATE_SELECTOR_PATTERNS:
                if pat.search(s):
                    errors.append(f"[R5] {py_path.name}:{node.lineno}: app-private selector/URL pattern `{pat.pattern}` in literal")
            if LITERAL_ID_RE.search(s):
                errors.append(f"[R5] {py_path.name}:{node.lineno}: hardcoded logical ID literal `{s}` is forbidden in ext/")
            if gt_strings:
                for gt in gt_strings:
                    if gt in s:
                        errors.append(f"[R4/R2-gt] {py_path.name}:{node.lineno}: hardcoded GT string detected in ext/")
                        break

        # Rule 6: forbid magic pixel threshold comparisons on element_geometry results
        if isinstance(node, ast.Compare):
            parts = [node.left, *node.comparators]
            has_geom_dim = False
            has_magic_num = False
            for part in parts:
                if isinstance(part, ast.Attribute) and part.attr in GEOM_PIXEL_ATTRS:
                    root = part.value
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if isinstance(root, ast.Name) and root.id in geom_vars:
                        has_geom_dim = True
                if isinstance(part, ast.Constant) and isinstance(part.value, (int, float)):
                    if float(part.value) not in (0.0, 1.0):
                        has_magic_num = True
            if has_geom_dim and has_magic_num:
                errors.append(
                    f"[R6] {py_path.name}:{node.lineno}: comparing element_geometry pixel dimensions "
                    f"against magic constant is forbidden (use relative [0.0, 1.0] ratios)"
                )

        # Rules 2, 3, 6: inspect Call nodes
        if isinstance(node, ast.Call):
            qual, cname = _call_name(node)
            if not cname:
                continue

            # Rule 3: cdp_eval_on static sync literal + escape blacklist
            if cname == "cdp_eval_on":
                called_cdp_or_uia = True
                fn_js_arg: ast.AST | None = node.args[1] if len(node.args) >= 2 else None
                if fn_js_arg is None:
                    for kw in node.keywords:
                        if kw.arg == "fn_js":
                            fn_js_arg = kw.value
                            break
                if fn_js_arg is None:
                    errors.append(f"[R3] {py_path.name}:{node.lineno}: cdp_eval_on requires (el, fn_js_literal)")
                elif not (isinstance(fn_js_arg, ast.Constant) and isinstance(fn_js_arg.value, str)):
                    errors.append(f"[R3] {py_path.name}:{node.lineno}: cdp_eval_on fn_js must be a static string literal")
                else:
                    for js_err in validate_cdp_eval_js(fn_js_arg.value):
                        errors.append(f"[R3] {py_path.name}:{node.lineno}: {js_err}")

            # Rule 3: uia_query visible_only=True enforcement
            if cname == "uia_query":
                called_cdp_or_uia = True
                for kw in node.keywords:
                    if kw.arg == "visible_only":
                        ok_v, val_v = _literal_value(kw.value)
                        if not ok_v or val_v is not True:
                            errors.append(f"[R3] {py_path.name}:{node.lineno}: uia_query must keep visible_only=True")

            # Rule 6: dispatch_backend dual non-stub branch check
            if cname == "dispatch_backend":
                kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg}
                cdp_cb = kw_map.get("cdp")
                uia_cb = kw_map.get("uia")
                if cdp_cb is None or uia_cb is None:
                    errors.append(f"[R6] {py_path.name}:{node.lineno}: dispatch_backend requires both cdp= and uia= callbacks")
                elif _is_stub_callable(cdp_cb, local_defs) or _is_stub_callable(uia_cb, local_defs):
                    errors.append(f"[R6] {py_path.name}:{node.lineno}: dispatch_backend cdp/uia callbacks must be non-stub")
                else:
                    has_valid_dispatch_backend = True

            # Rule 2: honesty reverse-check against std/kernel API_META (regardless of import alias or ctx.idloc.*)
            callee_meta = idloc.API_META.get(cname)
            if callee_meta is not None and cname != stem:
                # Kind restriction: locate/read cannot call gesture/control/reveal
                if kind in ("locate", "read") and callee_meta.kind in ("gesture", "control", "reveal"):
                    errors.append(
                        f"[R2] {py_path.name}:{node.lineno}: kind={kind!r} cannot invoke `{cname}` (kind={callee_meta.kind!r})"
                    )
                # Raises & gesture_classes superset check
                missing_raises = set(callee_meta.raises) - set(raises)
                if missing_raises:
                    errors.append(
                        f"[R2] {py_path.name}:{node.lineno}: @idloc_api raises missing {sorted(missing_raises)} from `{cname}`"
                    )
                missing_gestures = set(callee_meta.gesture_classes) - set(gesture_classes)
                if missing_gestures:
                    errors.append(
                        f"[R2] {py_path.name}:{node.lineno}: @idloc_api gesture_classes missing {sorted(missing_gestures)} from `{cname}`"
                    )
                # Forwarded param honesty check
                callee_fn = idloc.API_FUNCS.get(cname)
                if callee_fn is not None:
                    import inspect

                    cparams = list(inspect.signature(callee_fn).parameters.keys())
                    bound_arg_names: dict[str, ast.AST] = {}
                    for idx, a_node in enumerate(node.args):
                        if idx < len(cparams):
                            bound_arg_names[cparams[idx]] = a_node
                    for kw in node.keywords:
                        if kw.arg:
                            bound_arg_names[kw.arg] = kw.value

                    for p_key, caller_group, caller_tuple in (
                        ("id_args", "id_args", id_args),
                        ("sys_args", "sys_args", sys_args),
                        ("text_args", "text_args", text_args),
                    ):
                        for expected_param in getattr(callee_meta, p_key):
                            arg_expr = bound_arg_names.get(expected_param)
                            if isinstance(arg_expr, ast.Name) and arg_expr.id in fn_param_set:
                                if arg_expr.id not in caller_tuple:
                                    errors.append(
                                        f"[R2] {py_path.name}:{node.lineno}: param `{arg_expr.id}` forwarded to "
                                        f"`{cname}.{expected_param}` must be declared in @idloc_api({caller_group}=...)"
                                    )

    if called_cdp_or_uia and not has_valid_dispatch_backend:
        errors.append(
            f"[R6] {py_path.name}: calls cdp_eval_on/uia_query without routing through non-stub kernel.dispatch_backend(el, cdp=..., uia=...)"
        )

    return errors


def lint_idloc_tree(idloc_dir: Path, *, app_dir: Path | None = None) -> tuple[bool, list[str]]:
    errors: list[str] = []
    # Rule 1: CORE.sha256 byte-for-byte zero modification
    core_ok, core_errs = C.verify_core_sha256(idloc_dir)
    if not core_ok:
        errors.extend(f"[R1/CORE.sha256] {e}" for e in core_errs)

    gt_strings = _extract_gt_strings(app_dir)
    ext_dir = idloc_dir / "ext"
    if ext_dir.is_dir():
        for py in sorted(ext_dir.glob("*.py")):
            errors.extend(lint_ext_file(py, gt_strings=gt_strings))
    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5B/Gate 4 automated linter for tools/idloc/ext/*.py & CORE.sha256")
    ap.add_argument("--idloc-dir", default=str(TOOLS_DIR / "idloc"), help="Path to tools/idloc directory")
    ap.add_argument("--app", default=None, help="Optional app workspace for R2-gt check against tasks/ledger.json")
    ap.add_argument("--file", default=None, help="Optional single ext/*.py file to lint (still checks CORE.sha256)")
    args = ap.parse_args(argv)

    idloc_dir = Path(args.idloc_dir).resolve()
    app_dir = Path(args.app).resolve() if args.app else None
    if args.file:
        core_ok, core_errs = C.verify_core_sha256(idloc_dir)
        errs = [f"[R1/CORE.sha256] {e}" for e in core_errs]
        errs.extend(lint_ext_file(Path(args.file).resolve(), gt_strings=_extract_gt_strings(app_dir)))
        ok = len(errs) == 0
    else:
        ok, errs = lint_idloc_tree(idloc_dir, app_dir=app_dir)

    if ok:
        print(f"[idloc-lint] PASS ({idloc_dir})")
        return 0
    for e in errs:
        print(f"[idloc-lint] FAIL: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
