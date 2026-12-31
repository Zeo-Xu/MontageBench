#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""da.py — Stage 5B Driver Static AST Audit (R1 / R2-gt / R3) +
Two-phase DEPENDENCY_CHECK (DRIVER_PROTOCOL.md §5.1).
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import stage5_common as C  # noqa: E402

ALLOWED_DRIVER_STDLIB: frozenset[str] = frozenset({
    "__future__", "re", "math", "dataclasses", "typing", "collections",
    "itertools", "json", "functools", "enum", "decimal", "datetime",
})
FORBIDDEN_DYN_BUILTINS: frozenset[str] = frozenset({
    "eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "delattr",
})
WASH_METHODS: frozenset[str] = frozenset({"lower", "upper", "replace", "casefold", "title"})
DOMAIN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://"),
)
STACK_STRINGS: frozenset[str] = frozenset({"cdp", "uia"})
STATE_RULE_HEAD_RE = re.compile(r"^::(checked|selected|expanded|enabled|enum)=(.+)$")
LOCATE_RETURN_APIS: frozenset[str] = frozenset({
    "find", "find_all", "pick", "find_text", "find_named_member",
    "find_sys", "related", "related_row", "related_host", "containing_cell",
})
OPT_STATE_APIS: frozenset[str] = frozenset({
    "is_checked", "is_selected", "is_expanded", "read_enum",
})


def _container_ancestors(id_table_by_id: dict[str, dict[str, str]], lid: str) -> set[str]:
    """Walk `container_id` links in ID_TABLE.tsv and return all declared ancestor IDs (cycle-safe)."""
    anc: set[str] = set()
    cur = lid
    while cur:
        row = id_table_by_id.get(cur)
        if not row:
            break
        parent = (row.get("container_id") or "").strip()
        if not parent or parent in anc or parent == lid:
            break
        anc.add(parent)
        cur = parent
    return anc


def _resolve_static_str_set(node: ast.AST, mod_consts: dict[str, set[str]]) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.Name) and node.id in mod_consts:
        return set(mod_consts[node.id])
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in mod_consts:
        return set(mod_consts[node.value.id])
    return set()


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule_id: str
    message: str


def _rel_path(app_dir: Path, p: Path) -> str:
    try:
        return p.resolve().relative_to(app_dir.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _line_code_sha(src_lines: list[str], lineno: int) -> str:
    text = src_lines[lineno - 1].strip() if 1 <= lineno <= len(src_lines) else ""
    return C.sha256_text(text)[:16]


def _load_waivers(app_dir: Path) -> dict[tuple[str, int, str], dict[str, str]]:
    rows = C.read_tsv_if_exists(app_dir / "drive" / "DA_WAIVERS.tsv", C.TSV_HEADERS["DA_WAIVERS.tsv"])
    out: dict[tuple[str, int, str], dict[str, str]] = {}
    for r in rows:
        try:
            ln = int(r["line"])
        except ValueError:
            continue
        out[(r["file"], ln, r["rule_id"])] = r
    return out


def _validate_state_rules_syntax(orig_rows: list[dict[str, str]]) -> list[Finding]:
    findings: list[Finding] = []
    for idx, r in enumerate(orig_rows, start=2):
        loc = r.get("locator", "").strip()
        if loc:
            try:
                idloc.locator_dsl.parse_locator(loc)
            except idloc.IdlocError as exc:
                findings.append(Finding("drive/ORIG_MAP.tsv", idx, "R1-tables", f"Invalid locator `{loc}`: {exc.message}"))
        sr = r.get("state_rules", "").strip()
        if not sr:
            continue
        try:
            idloc.locator_dsl.parse_state_rules(sr)
        except idloc.IdlocError as exc:
            findings.append(Finding("drive/ORIG_MAP.tsv", idx, "R1-tables", f"Invalid state_rules `{sr}`: {exc.message}"))
    return findings


def _extract_gt_strings(app_dir: Path) -> set[str]:
    tasks = C.load_ledger_tasks(app_dir)
    inputs: set[str] = set()
    gt_vals: set[str] = set()
    trivial = {"true", "false", "none", "null", "0", "1", "ok", "yes", "no", "ascending", "descending"}

    def _walk_in(obj: Any) -> None:
        if isinstance(obj, str) and len(obj) >= 4:
            inputs.add(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk_in(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk_in(v)

    for t in tasks:
        if not C.is_heldout_task(t):
            continue
        _walk_in(t.get("args") or {})
        for st in (t.get("steps") or t.get("clean_steps") or []):
            if isinstance(st, dict):
                _walk_in(st.get("args") or {})
        for a in C.iter_task_assertions(t):
            exp = a.get("expected")
            if isinstance(exp, str) and len(exp) >= 6 and exp.lower() not in trivial:
                gt_vals.add(exp)
    return gt_vals - inputs


def _collect_module_const_strings(tree: ast.Module) -> dict[str, set[str]]:
    consts: dict[str, set[str]] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
            try:
                val = ast.literal_eval(stmt.value)
            except Exception:
                continue
            strings: set[str] = set()
            if isinstance(val, str):
                strings.add(val)
            elif isinstance(val, (list, tuple, set)):
                strings.update(x for x in val if isinstance(x, str))
            elif isinstance(val, dict):
                strings.update(v for v in val.values() if isinstance(v, str))
            if strings:
                consts[name] = strings
    return consts


def _is_ctx_idloc_call(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Attribute):
        if isinstance(node.func.value.value, ast.Name) and node.func.value.value.id == "ctx" and node.func.value.attr == "idloc":
            return node.func.attr
    return None


def compute_task_deps_closure(app_dir: Path, task_file: Path) -> tuple[list[Path], list[Finding]]:
    """Compute sorted static import closure under `drive/drivers/` for task_file."""
    visited: set[Path] = set()
    findings: list[Finding] = []
    queue: list[Path] = [task_file.resolve()]

    while queue:
        cur = queue.pop(0)
        if cur in visited:
            continue
        visited.add(cur)
        if not cur.is_file():
            findings.append(Finding(_rel_path(app_dir, cur), 1, "DEPENDENCY_CHECK", f"Imported driver module missing: {cur}"))
            continue
        try:
            tree = ast.parse(cur.read_text(encoding="utf-8"), filename=str(cur))
        except SyntaxError as exc:
            findings.append(Finding(_rel_path(app_dir, cur), exc.lineno or 1, "R1-import", f"Syntax error: {exc}"))
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    # Resolve relative imports within drive/drivers/
                    base_dir = cur.parent
                    for _ in range(node.level - 1):
                        base_dir = base_dir.parent
                    if node.module:
                        cand = base_dir / (node.module.replace(".", "/") + ".py")
                        if cand.is_file():
                            queue.append(cand.resolve())
                        else:
                            findings.append(Finding(_rel_path(app_dir, cur), node.lineno, "DEPENDENCY_CHECK", f"Unresolved relative import `{'.' * node.level}{node.module}`"))
                    else:
                        for alias in node.names:
                            cand = base_dir / f"{alias.name}.py"
                            if cand.is_file():
                                queue.append(cand.resolve())
                            else:
                                findings.append(Finding(_rel_path(app_dir, cur), node.lineno, "DEPENDENCY_CHECK", f"Unresolved relative import `{'.' * node.level}{alias.name}`"))
                elif node.module == "drive.drivers":
                    for alias in node.names:
                        cand = app_dir / "drive" / "drivers" / f"{alias.name}.py"
                        if cand.is_file():
                            queue.append(cand.resolve())
                        else:
                            findings.append(Finding(_rel_path(app_dir, cur), node.lineno, "DEPENDENCY_CHECK", f"Unresolved local import `drive.drivers.{alias.name}`"))
                elif node.module and node.module.startswith("drive.drivers."):
                    rel_mod = node.module.replace(".", "/") + ".py"
                    cand = app_dir / rel_mod
                    if cand.is_file():
                        queue.append(cand.resolve())
                    else:
                        findings.append(Finding(_rel_path(app_dir, cur), node.lineno, "DEPENDENCY_CHECK", f"Unresolved local import `{node.module}`"))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("drive.drivers."):
                        cand = app_dir / (alias.name.replace(".", "/") + ".py")
                        if cand.is_file():
                            queue.append(cand.resolve())
                        else:
                            findings.append(Finding(_rel_path(app_dir, cur), node.lineno, "DEPENDENCY_CHECK", f"Unresolved local import `{alias.name}`"))

    deps = sorted(p for p in visited if p != task_file.resolve())
    return deps, findings


def compute_deps_sha(app_dir: Path, dep_files: list[Path]) -> str:
    payload = {_rel_path(app_dir, p): C.sha256_file(p) for p in sorted(dep_files)}
    return C.canonical_json_sha256(payload)


def audit_driver_file(
    app_dir: Path,
    py_path: Path,
    *,
    id_table_by_id: dict[str, dict[str, str]],
    orig_map_by_id: dict[str, dict[str, str]],
    gesture_classes_allowed: set[str],
    platform: str,
    gt_strings: set[str],
    is_task_entry: bool,
    allowed_gesture_pairs: set[tuple[str, str]] | None = None,
) -> tuple[list[Finding], set[str], set[str], set[str]]:
    """Audit one driver python file. Returns (findings, static_ids, static_gestures, called_ext_apis)."""
    findings: list[Finding] = []
    static_ids: set[str] = set()
    static_gestures: set[str] = set()
    called_ext_apis: set[str] = set()
    rel = _rel_path(app_dir, py_path)

    src = py_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src, filename=str(py_path))
    except SyntaxError as exc:
        return [Finding(rel, exc.lineno or 1, "R1-import", f"Syntax error: {exc}")], static_ids, static_gestures, called_ext_apis

    if is_task_entry:
        run_fns = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name == "run"]
        if len(run_fns) != 1 or len(run_fns[0].args.args) != 1:
            findings.append(Finding(rel, 1, "R1-idloc", "Task driver must expose unique `def run(ctx) -> None:` entry point"))

    mod_consts = _collect_module_const_strings(tree)

    # Build parent map to forbid aliasing or passing `ctx.idloc` as a value (prevents `L = ctx.idloc` bypass)
    parent_map: dict[int, ast.AST] = {}
    for pnode in ast.walk(tree):
        for child in ast.iter_child_nodes(pnode):
            parent_map[id(child)] = pnode

    # Imports & top-level security checks (R1)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "idloc"
            and isinstance(node.value, ast.Name)
            and node.value.id == "ctx"
        ):
            par = parent_map.get(id(node))
            gpar = parent_map.get(id(par)) if par is not None else None
            is_direct_call = isinstance(par, ast.Attribute) and isinstance(gpar, ast.Call) and gpar.func is par
            if not is_direct_call:
                findings.append(
                    Finding(
                        rel,
                        node.lineno,
                        "R1-idloc",
                        "Aliasing or passing `ctx.idloc` as a value is forbidden; call `ctx.idloc.<api>(...)` directly",
                    )
                )
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if alias.name.startswith("drive.drivers"):
                    continue
                if alias.name == "idloc" or alias.name.startswith("tools.idloc"):
                    findings.append(Finding(rel, node.lineno, "R1-idloc", f"Direct import `{alias.name}` is forbidden; use `ctx.idloc.*` or `from idloc import IdlocError`"))
                elif top in ALLOWED_DRIVER_STDLIB:
                    continue
                else:
                    findings.append(Finding(rel, node.lineno, "R1-import", f"Forbidden import `{alias.name}`"))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "idloc":
                bad = [a.name for a in node.names if a.name != "IdlocError"]
                if bad:
                    findings.append(Finding(rel, node.lineno, "R1-idloc", f"Only `from idloc import IdlocError` is permitted, got {bad}"))
            elif mod.startswith("tools.idloc") or mod.startswith("idloc."):
                findings.append(Finding(rel, node.lineno, "R1-idloc", f"Direct import from `{mod}` is forbidden; use `ctx.idloc.*`"))
            elif mod == "drive.drivers" or mod.startswith("drive.drivers."):
                continue
            elif mod.split(".")[0] in ALLOWED_DRIVER_STDLIB:
                continue
            else:
                findings.append(Finding(rel, node.lineno, "R1-import", f"Forbidden import from `{mod}`"))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_DYN_BUILTINS:
            findings.append(Finding(rel, node.lineno, "R1-dyn", f"Forbidden dynamic/file builtin `{node.func.id}()`"))
        elif isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            if node.attr not in ("_readErrors",):
                if node.attr in ("_kind", "_backend_kind", "_native_ref", "_cdp", "_uia"):
                    findings.append(Finding(rel, node.lineno, "R3-stack", f"Forbidden private backend attribute `.{node.attr}`"))
                else:
                    findings.append(Finding(rel, node.lineno, "R1-idloc", f"Forbidden private attribute access `.{node.attr}`"))
        elif isinstance(node, ast.While):
            findings.append(Finding(rel, node.lineno, "R3-onepath", "`while` loop is forbidden in drivers (use @idloc_api kind='reveal')"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            for pat in DOMAIN_PATTERNS:
                if pat.search(s):
                    findings.append(Finding(rel, node.lineno, "R3-domain", f"Forbidden origin URL/route pattern `{pat.pattern}` in literal"))
            for gt in gt_strings:
                if gt in s:
                    findings.append(Finding(rel, node.lineno, "R2-gt", f"Hardcoded GT string literal detected in driver"))
                    break
        elif isinstance(node, ast.Compare):
            # R3-stack: detect comparisons against "cdp" / "uia"
            for part in (node.left, *node.comparators):
                if isinstance(part, ast.Constant) and isinstance(part.value, str) and part.value.lower() in STACK_STRINGS:
                    findings.append(Finding(rel, node.lineno, "R3-stack", f"Backend branching on {part.value!r} is forbidden"))

    # Per-function deep AST checks (R1-id/sys/orig/gesture/textarg, R3-snapraise, R3-onepath, R3-readfmt, R3-findrep)
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        is_snapshot_fn = fn.name.startswith("snapshot")
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and _is_ctx_idloc_call(sub) == "op_begin":
                if sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                    if sub.args[0].value.startswith("snapshot:"):
                        is_snapshot_fn = True

        # Track Element local variables bound from locate APIs, text vars from read APIs, and optional state vars
        elem_vars: set[str] = set()
        read_text_vars: set[str] = set()
        opt_state_vars: set[str] = set()
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
                api = _is_ctx_idloc_call(sub.value)
                if api in LOCATE_RETURN_APIS:
                    for t in sub.targets:
                        if isinstance(t, ast.Name):
                            elem_vars.add(t.id)
                if api in ("read_text", "read_value", "read_visible_document"):
                    for t in sub.targets:
                        if isinstance(t, ast.Name):
                            read_text_vars.add(t.id)
                if api in OPT_STATE_APIS:
                    for t in sub.targets:
                        if isinstance(t, ast.Name):
                            opt_state_vars.add(t.id)
            elif isinstance(sub, ast.For) and isinstance(sub.iter, ast.Call):
                if _is_ctx_idloc_call(sub.iter) == "find_all" and isinstance(sub.target, ast.Name):
                    elem_vars.add(sub.target.id)
            elif isinstance(sub, ast.comprehension) and isinstance(sub.iter, ast.Call):
                if _is_ctx_idloc_call(sub.iter) == "find_all" and isinstance(sub.target, ast.Name):
                    elem_vars.add(sub.target.id)

        # R3-snapraise: forbid bare `except:`, `except Exception:`, `except BaseException:`, catching `ViewDropStop`
        # R3-onepath: forbid UI/read/gesture fallback calls inside `except`
        protected_call_ids: set[int] = set()
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Try):
                has_idloc_handler = False
                for h in sub.handlers:
                    if h.type is None:
                        findings.append(Finding(rel, h.lineno, "R3-snapraise", "Bare `except:` is forbidden (may swallow ViewDropStop); use `except IdlocError`"))
                    elif isinstance(h.type, ast.Name):
                        if h.type.id in ("Exception", "BaseException", "ViewDropStop"):
                            findings.append(Finding(rel, h.lineno, "R3-snapraise", f"`except {h.type.id}` is forbidden (may swallow ViewDropStop); use `except IdlocError`"))
                        elif h.type.id == "IdlocError":
                            has_idloc_handler = True
                    elif isinstance(h.type, ast.Tuple):
                        names = [e.id for e in h.type.elts if isinstance(e, ast.Name)]
                        for nm in names:
                            if nm in ("Exception", "BaseException", "ViewDropStop"):
                                findings.append(Finding(rel, h.lineno, "R3-snapraise", f"Catching `{nm}` is forbidden; use `except IdlocError`"))
                        if "IdlocError" in names:
                            has_idloc_handler = True

                    for inner in ast.walk(h):
                        if isinstance(inner, ast.Call):
                            iapi = _is_ctx_idloc_call(inner)
                            if iapi:
                                findings.append(Finding(rel, inner.lineno, "R3-onepath", f"Fallback `ctx.idloc.{iapi}()` inside `except` violates One-Path Principle"))

                if has_idloc_handler:
                    for stmt in sub.body:
                        for inner in ast.walk(stmt):
                            if isinstance(inner, ast.Call) and _is_ctx_idloc_call(inner):
                                protected_call_ids.add(id(inner))

        # R3-onepath: detect `if ctx.idloc.is_visible(A): ... else: ... ctx.idloc.read_*(B)` dual-source fallback
        # R3-optstate: detect hard `raise` when optional ARIA/UIA state (`is_checked`/`is_selected`/`is_expanded`/`read_enum`) returns None
        for sub in ast.walk(fn):
            if isinstance(sub, ast.If):
                if sub.orelse:
                    test_calls = [
                        _is_ctx_idloc_call(c) for c in ast.walk(sub.test)
                        if isinstance(c, ast.Call) and _is_ctx_idloc_call(c)
                    ]
                    if "is_visible" in test_calls:
                        else_idloc_calls = [
                            _is_ctx_idloc_call(c) for st in sub.orelse for c in ast.walk(st)
                            if isinstance(c, ast.Call) and _is_ctx_idloc_call(c)
                        ]
                        if else_idloc_calls:
                            findings.append(
                                Finding(rel, sub.lineno, "R3-onepath", f"`if is_visible(...) ... else: ctx.idloc.{else_idloc_calls[0]}` dual-source fallback is forbidden")
                            )
                has_direct_raise = any(isinstance(st, ast.Raise) for st in sub.body)
                if has_direct_raise:
                    def _is_opt_state_expr(expr: ast.AST) -> str | None:
                        if isinstance(expr, ast.Name) and expr.id in opt_state_vars:
                            return expr.id
                        if isinstance(expr, ast.Call):
                            capi = _is_ctx_idloc_call(expr)
                            if capi in OPT_STATE_APIS:
                                return f"ctx.idloc.{capi}(...)"
                        return None

                    bad_opt_label: str | None = None
                    for n in ast.walk(sub.test):
                        if isinstance(n, ast.Compare) and len(n.ops) == 1 and len(n.comparators) == 1:
                            op = n.ops[0]
                            lhs, rhs = n.left, n.comparators[0]
                            opt_name = _is_opt_state_expr(lhs) or _is_opt_state_expr(rhs)
                            other = rhs if _is_opt_state_expr(lhs) else lhs
                            if opt_name:
                                # Raising on `state is None` / `state == None` / `state is not True` / `state != True`
                                # (Note: `state is False` / `state == False` remains legal!)
                                if isinstance(other, ast.Constant) and other.value is None and isinstance(op, (ast.Is, ast.Eq)):
                                    bad_opt_label = opt_name
                                    break
                                if isinstance(other, ast.Constant) and other.value is True and isinstance(op, (ast.IsNot, ast.NotEq)):
                                    bad_opt_label = opt_name
                                    break
                            # `type(state) is not bool` / `type(state) != bool`
                            if isinstance(op, (ast.IsNot, ast.NotEq)):
                                for side, peer in ((lhs, rhs), (rhs, lhs)):
                                    if (
                                        isinstance(side, ast.Call)
                                        and isinstance(side.func, ast.Name)
                                        and side.func.id == "type"
                                        and side.args
                                        and _is_opt_state_expr(side.args[0])
                                        and isinstance(peer, ast.Name)
                                        and peer.id == "bool"
                                    ):
                                        bad_opt_label = _is_opt_state_expr(side.args[0])
                                        break
                                if bad_opt_label:
                                    break
                        elif (
                            isinstance(n, ast.UnaryOp)
                            and isinstance(n.op, ast.Not)
                            and isinstance(n.operand, ast.Call)
                            and isinstance(n.operand.func, ast.Name)
                            and n.operand.func.id == "isinstance"
                            and len(n.operand.args) >= 2
                            and _is_opt_state_expr(n.operand.args[0])
                            and isinstance(n.operand.args[1], ast.Name)
                            and n.operand.args[1].id == "bool"
                        ):
                            bad_opt_label = _is_opt_state_expr(n.operand.args[0])
                            break
                    if bad_opt_label:
                        findings.append(
                            Finding(
                                rel,
                                sub.lineno,
                                "R3-optstate",
                                f"Raising when optional state `{bad_opt_label}` is None/non-True fails replicas without mandatory ARIA state; "
                                "reject only explicit False (`is False`), use an observable black-box check, or waive if REPLICA_VIEW mandates the attribute",
                            )
                        )

        # R3-readfmt: forbid text washing on read_text/read_value results
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                if sub.func.attr in WASH_METHODS:
                    val = sub.func.value
                    is_direct = isinstance(val, ast.Call) and (_is_ctx_idloc_call(val) in ("read_text", "read_value"))
                    is_var = isinstance(val, ast.Name) and val.id in read_text_vars
                    if is_direct or is_var:
                        findings.append(Finding(rel, sub.lineno, "R3-readfmt", f"Formatting/washing observed UI text via `.{sub.func.attr}()` is forbidden"))
                if isinstance(sub.func.value, ast.Name) and sub.func.value.id == "re" and sub.func.attr == "sub":
                    findings.append(Finding(rel, sub.lineno, "R3-readfmt", "`re.sub()` text washing on observed UI text is forbidden"))

        # Check all `ctx.idloc.<api>(...)` calls
        fn_param_names = {a.arg for a in fn.args.args} | {a.arg for a in fn.args.kwonlyargs}
        for sub in ast.walk(fn):
            if not isinstance(sub, ast.Call):
                continue
            api = _is_ctx_idloc_call(sub)
            if not api:
                continue
            meta = idloc.API_META.get(api)
            if meta is None:
                findings.append(Finding(rel, sub.lineno, "R1-idloc", f"Unknown `ctx.idloc.{api}` API (not registered in idloc.API_META)"))
                continue
            if meta.tier == "ext":
                called_ext_apis.add(api)

            # Platform check for web_geometry
            if meta.kind == "web_geometry" and platform != "web":
                findings.append(Finding(rel, sub.lineno, "R3-webgeom", f"`{api}` (kind=web_geometry) is only allowed when runtime_profile.platform=='web'"))

            # R3-snapraise: snapshot calls with raises must be wrapped in `except IdlocError`
            if is_snapshot_fn and meta.raises and id(sub) not in protected_call_ids:
                findings.append(Finding(rel, sub.lineno, "R3-snapraise", f"Snapshot call `ctx.idloc.{api}` (raises={meta.raises}) must be wrapped in `try / except IdlocError`"))

            # Bind positional/keyword arguments to signature parameter names (skipping `ctx`)
            fn_obj = idloc.API_FUNCS.get(api)
            bound_nodes: dict[str, ast.AST] = {}
            if fn_obj is not None:
                import inspect

                params = [p for p in inspect.signature(fn_obj).parameters.keys() if p != "ctx"]
                for i, a_node in enumerate(sub.args):
                    if i < len(params):
                        bound_nodes[params[i]] = a_node
                for kw in sub.keywords:
                    if kw.arg:
                        bound_nodes[kw.arg] = kw.value

            # Gesture checks (including full-branch key whitelist verification against GESTURES.tsv)
            for gc in meta.gesture_classes:
                static_gestures.add(gc)
                if gc not in gesture_classes_allowed:
                    findings.append(Finding(rel, sub.lineno, "R1-gesture", f"Gesture class `{gc}` used by `{api}` is missing from drive/GESTURES.tsv"))
            if allowed_gesture_pairs is not None and ("press_keys", "*") not in allowed_gesture_pairs:
                from idloc.kernel import backends as _be

                key_candidates: set[str] = set()
                if api == "press_keys" and "keys" in bound_nodes:
                    key_candidates = _resolve_static_str_set(bound_nodes["keys"], mod_consts)
                elif api == "select_by_keys":
                    if "step_key" in bound_nodes:
                        key_candidates = _resolve_static_str_set(bound_nodes["step_key"], mod_consts)
                    else:
                        key_candidates = {"ArrowDown"}
                for kc in sorted(key_candidates):
                    nk = _be._normalize_gesture_key(kc)
                    if ("press_keys", nk) not in allowed_gesture_pairs:
                        findings.append(
                            Finding(
                                rel,
                                sub.lineno,
                                "R1-gesture",
                                f"Key chord `{kc}` (normalized `{nk}`) in `{api}()` is not registered in drive/GESTURES.tsv (scope=both/replica)",
                            )
                        )
            if api == "canvas_op":
                op_node = bound_nodes.get("op_name")
                if isinstance(op_node, ast.Constant) and isinstance(op_node.value, str):
                    cgc = f"canvas_op:{op_node.value}"
                    static_gestures.add(cgc)
                    if cgc not in gesture_classes_allowed:
                        findings.append(Finding(rel, sub.lineno, "R1-gesture", f"Canvas op `{cgc}` is missing from drive/GESTURES.tsv"))

            # R3-within: prevent undeclared implicit parent-container contracts on singleton (`repeat=1`) IDs
            if "within" in bound_nodes and "target" in bound_nodes:
                within_ids = _resolve_static_str_set(bound_nodes["within"], mod_consts)
                target_ids = _resolve_static_str_set(bound_nodes["target"], mod_consts)
                for tid_s in sorted(target_ids):
                    trow = id_table_by_id.get(tid_s)
                    if not trow or trow.get("repeat") != "1":
                        continue
                    anc = _container_ancestors(id_table_by_id, tid_s)
                    for wid_s in sorted(within_ids):
                        if wid_s in id_table_by_id and wid_s not in anc:
                            findings.append(
                                Finding(
                                    rel,
                                    sub.lineno,
                                    "R3-within",
                                    f"Implicit parent-container contract: `{api}('{tid_s}', within='{wid_s}')` requires `{wid_s}` "
                                    f"in `{tid_s}`'s `container_id` ancestor chain in drive/ID_TABLE.tsv (so REPLICA_VIEW discloses it), "
                                    "or remove `within=` if nesting is not required",
                                )
                            )

            # Text arg non-empty check (R1-textarg)
            for ta in meta.text_args:
                tn = bound_nodes.get(ta)
                if isinstance(tn, ast.Constant) and isinstance(tn.value, str) and tn.value == "":
                    findings.append(Finding(rel, sub.lineno, "R1-textarg", f"`ctx.idloc.{api}({ta}='')`: empty text argument is forbidden"))

            # ID arg checks (R1-id, R1-idlit, R1-orig, R3-findrep)
            for ia in meta.id_args:
                anode = bound_nodes.get(ia)
                if anode is None:
                    continue
                if isinstance(anode, ast.Constant) and anode.value is None:
                    continue
                resolved_ids: set[str] | None = None
                if isinstance(anode, ast.Constant) and isinstance(anode.value, str):
                    resolved_ids = {anode.value}
                elif isinstance(anode, ast.Name):
                    if anode.id in elem_vars or anode.id in fn_param_names:
                        resolved_ids = set()
                    elif anode.id in mod_consts:
                        resolved_ids = mod_consts[anode.id]
                    else:
                        findings.append(Finding(rel, sub.lineno, "R1-idlit", f"`ctx.idloc.{api}({ia}={anode.id})`: dynamic non-literal ID variable is forbidden"))
                elif isinstance(anode, ast.Subscript) and isinstance(anode.value, ast.Name) and anode.value.id in mod_consts:
                    resolved_ids = mod_consts[anode.value.id]
                else:
                    findings.append(Finding(rel, sub.lineno, "R1-idlit", f"`ctx.idloc.{api}({ia}=...)`: ID argument must be a static literal, module-const map, or Element binding"))

                if resolved_ids:
                    for lid in resolved_ids:
                        static_ids.add(lid)
                        row = id_table_by_id.get(lid)
                        if row is None:
                            findings.append(Finding(rel, sub.lineno, "R1-id", f"Logical ID `{lid}` is missing from drive/ID_TABLE.tsv"))
                        else:
                            if row.get("role") == "system":
                                findings.append(Finding(rel, sub.lineno, "R1-sys", f"System ID `{lid}` passed to visible id_arg `{ia}` of `{api}`"))
                            elif lid not in orig_map_by_id:
                                findings.append(Finding(rel, sub.lineno, "R1-orig", f"Visible ID `{lid}` is missing from drive/ORIG_MAP.tsv"))
                            # R3-findrep: [i] group ID cannot be passed directly to find without within=
                            if api == "find" and ia == "target" and row.get("repeat") == "[i]":
                                has_within = "within" in bound_nodes and not (
                                    isinstance(bound_nodes["within"], ast.Constant) and bound_nodes["within"].value is None
                                )
                                if not has_within:
                                    findings.append(Finding(rel, sub.lineno, "R3-findrep", f"[i] group ID `{lid}` cannot be passed directly to `find()` without `within=`"))

            # System ID arg checks (R1-sys, OS channels exempt from ORIG_MAP)
            for sa in meta.sys_args:
                anode = bound_nodes.get(sa)
                if anode is None:
                    continue
                sys_candidates: set[str] = set()
                if isinstance(anode, ast.Constant) and isinstance(anode.value, str):
                    sys_candidates.add(anode.value)
                elif isinstance(anode, ast.Name) and anode.id in mod_consts:
                    sys_candidates.update(mod_consts[anode.id])
                else:
                    findings.append(Finding(rel, sub.lineno, "R1-sys", f"System ID arg `{sa}` in `{api}()` must be a literal or module constant string"))
                    continue
                for sid in sorted(sys_candidates):
                    static_ids.add(sid)
                    row = id_table_by_id.get(sid)
                    if row is None:
                        findings.append(Finding(rel, sub.lineno, "R1-sys", f"System ID `{sid}` missing from drive/ID_TABLE.tsv"))
                    elif row.get("role") != "system" or row.get("system_type") not in C.SYSTEM_TYPES:
                        findings.append(Finding(rel, sub.lineno, "R1-sys", f"ID `{sid}` must have role=system and valid system_type"))
                    elif row.get("system_type") not in C.OS_EXEMPT_SYSTEM_TYPES and sid not in orig_map_by_id:
                        findings.append(Finding(rel, sub.lineno, "R1-orig", f"Node-backed system ID `{sid}` ({row.get('system_type')}) missing from drive/ORIG_MAP.tsv"))

    return findings, static_ids, static_gestures, called_ext_apis


def run_da(app_dir: Path, *, task_id: str | None = None, post_lock: bool = False) -> tuple[bool, list[Finding]]:
    findings: list[Finding] = []
    drive_dir = app_dir / "drive"

    # Load core tables
    for fname in ("ID_TABLE.tsv", "ORIG_MAP.tsv", "GESTURES.tsv"):
        if not (drive_dir / fname).is_file():
            findings.append(Finding(f"drive/{fname}", 1, "R1-tables", f"Required core table missing: drive/{fname}"))
    if findings:
        return False, findings

    try:
        _, id_rows = C.read_tsv(drive_dir / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
        _, orig_rows = C.read_tsv(drive_dir / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
        _, gest_rows = C.read_tsv(drive_dir / "GESTURES.tsv", C.TSV_HEADERS["GESTURES.tsv"])
    except Exception as exc:
        return False, [Finding("drive/", 1, "R1-tables", f"TSV parse error: {exc}")]

    findings.extend(_validate_state_rules_syntax(orig_rows))

    id_table_by_id = {r["id"]: r for r in id_rows}
    orig_map_by_id = {r["id"]: r for r in orig_rows}
    from idloc.kernel import backends as _be

    gesture_classes_allowed = {
        r["gesture_class"] for r in gest_rows if r.get("scope", "both") != "orig_only"
    }
    allowed_gesture_pairs = {
        (r["gesture_class"], _be._normalize_gesture_key(r.get("key_or_params", "-")))
        for r in gest_rows
        if r.get("scope", "both") != "orig_only"
    }

    profile_path = drive_dir / "runtime_profile.json"
    platform = "web"
    if profile_path.is_file():
        prof = C.load_json(profile_path)
        platform = str(prof.get("platform", "web"))
    else:
        findings.append(Finding("drive/runtime_profile.json", 1, "R1-tables", "Missing drive/runtime_profile.json"))

    gt_strings = _extract_gt_strings(app_dir)
    tasks_dir = drive_dir / "drivers" / "tasks"
    if task_id:
        task_files = [tasks_dir / f"{task_id}.py"]
    else:
        task_files = sorted(p for p in tasks_dir.glob("*.py") if not p.name.startswith("_")) if tasks_dir.is_dir() else []

    locked_rows = {
        r["task"]: r
        for r in C.read_tsv_if_exists(drive_dir / "LOCKED.tsv", C.TSV_HEADERS["LOCKED.tsv"])
    }

    audited_deps: set[Path] = set()
    for tf in task_files:
        if not tf.is_file():
            findings.append(Finding(_rel_path(app_dir, tf), 1, "DEPENDENCY_CHECK", f"Task driver missing: {tf.name}"))
            continue
        deps, dep_findings = compute_task_deps_closure(app_dir, tf)
        findings.extend(dep_findings)

        f_task, _, _, _ = audit_driver_file(
            app_dir, tf,
            id_table_by_id=id_table_by_id,
            orig_map_by_id=orig_map_by_id,
            gesture_classes_allowed=gesture_classes_allowed,
            platform=platform,
            gt_strings=gt_strings,
            is_task_entry=True,
            allowed_gesture_pairs=allowed_gesture_pairs,
        )
        findings.extend(f_task)

        for dep in deps:
            if dep in audited_deps:
                continue
            audited_deps.add(dep)
            f_dep, _, _, _ = audit_driver_file(
                app_dir, dep,
                id_table_by_id=id_table_by_id,
                orig_map_by_id=orig_map_by_id,
                gesture_classes_allowed=gesture_classes_allowed,
                platform=platform,
                gt_strings=gt_strings,
                is_task_entry=False,
                allowed_gesture_pairs=allowed_gesture_pairs,
            )
            findings.extend(f_dep)

        # Post-lock DEPENDENCY_CHECK: match LOCKED.tsv deps_sha
        tid = tf.stem
        if tid in locked_rows and (post_lock or locked_rows[tid].get("deps_sha")):
            actual_deps_sha = compute_deps_sha(app_dir, deps)
            if actual_deps_sha != locked_rows[tid]["deps_sha"]:
                findings.append(
                    Finding(
                        _rel_path(app_dir, tf), 1, "DEPENDENCY_CHECK",
                        f"Post-lock deps_sha mismatch for task `{tid}`: locked={locked_rows[tid]['deps_sha'][:12]}, actual={actual_deps_sha[:12]}",
                    )
                )

    # Apply narrow line + code_sha waivers from DA_WAIVERS.tsv
    waivers = _load_waivers(app_dir)
    if waivers:
        active_findings: list[Finding] = []
        file_lines_cache: dict[str, list[str]] = {}
        for f in findings:
            w = waivers.get((f.file, f.line, f.rule_id))
            if w:
                if f.file not in file_lines_cache:
                    fp = app_dir / f.file
                    file_lines_cache[f.file] = fp.read_text(encoding="utf-8").splitlines() if fp.is_file() else []
                actual_sha = _line_code_sha(file_lines_cache[f.file], f.line)
                if w.get("code_sha") == actual_sha:
                    continue
            active_findings.append(f)
        findings = active_findings

    return (len(findings) == 0), findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5B Driver Static AST Audit (R1/R2-gt/R3 + DEPENDENCY_CHECK)")
    ap.add_argument("--app", default=".", help="App workspace directory")
    ap.add_argument("--task", default=None, help="Audit a single task id")
    ap.add_argument("--all", action="store_true", help="Audit all tasks in drive/drivers/tasks/")
    ap.add_argument("--post-lock", action="store_true", help="Enforce post-lock LOCKED.tsv deps_sha check")
    args = ap.parse_args(argv)

    ok, findings = run_da(Path(args.app).resolve(), task_id=args.task, post_lock=args.post_lock)
    if ok:
        print(f"[da] PASS ({args.task or 'all'})")
        return 0
    for f in findings:
        print(f"[da] FAIL [{f.rule_id}] {f.file}:{f.line}: {f.message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
