# -*- coding: utf-8 -*-
"""kernel/locator_dsl.py — Pure-Python parser for `drive/ORIG_MAP.tsv`
`locator` and `state_rules` DSLs (STAGE5_SCHEMAS.md §1.2 & DRIVER_PROTOCOL.md §3).

100% generic, zero app-specific logic, stdlib-only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from idloc.errors import CONFIG_ERROR, IdlocError

_OPS = ("~=", "^=", "$=", "/=", "!=", "<=", ">=", "<", ">", "=")
_STATE_KINDS = ("checked", "selected", "expanded", "enabled", "enum")


def norm_ws(s: str | None) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        inner = s[1:-1]
        out: list[str] = []
        i = 0
        n = len(inner)
        while i < n:
            if inner[i] == "\\" and i + 1 < n and inner[i + 1] in ('"', "'", "\\"):
                out.append(inner[i + 1])
                i += 2
            else:
                out.append(inner[i])
                i += 1
        return "".join(out)
    return s


def split_quoted(s: str, sep: str) -> list[str]:
    """Split `s` by `sep` outside single/double quotes and balanced parentheses."""
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    depth = 0
    i = 0
    n = len(s)
    m = len(sep)
    while i < n:
        ch = s[i]
        if quote is not None:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                buf.append(s[i])
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in ("(", "["):
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in (")", "]") and depth > 0:
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0 and s[i:i + m] == sep:
            parts.append("".join(buf).strip())
            buf = []
            i += m
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf).strip())
    return parts


def match_op(op: str, want: str, got: str | None) -> bool:
    """Compare string `got` against `want` using standard locator operator."""
    g = norm_ws(got)
    w = norm_ws(want)
    if op == "=":
        return g == w
    if op == "!=":
        return g != w
    if op == "~=":
        return w in g
    if op == "^=":
        return g.startswith(w)
    if op == "$=":
        return g.endswith(w)
    if op == "/=":
        return bool(re.search(want, str(got or "")))
    raise IdlocError(CONFIG_ERROR, f"Unsupported locator match operator: {op!r}")


# ---------------------------------------------------------------------------
# Locator AST
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LocatorSegment:
    """One segment in a `>>`-chained locator."""
    kind: str  # "css" | "role" | "text_re" | "text_frag" | "uia"
    selector: str = ""
    role: str = ""
    role_name: str | None = None
    pattern: str = ""
    text_frag: str = ""
    uia_terms: tuple[tuple[str, str, str], ...] = ()
    text_filters: tuple[tuple[str, str], ...] = ()  # (op, val)
    nth: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "selector": self.selector,
            "role": self.role,
            "role_name": self.role_name,
            "pattern": self.pattern,
            "text_frag": self.text_frag,
            "uia_terms": [list(t) for t in self.uia_terms],
            "text_filters": [list(f) for f in self.text_filters],
            "nth": self.nth,
        }


@dataclass(frozen=True)
class ParsedLocator:
    raw: str
    transparent: bool = False
    is_kbd_echo: bool = False
    kbd_focus: "ParsedLocator | None" = None
    kbd_step_key: str = ""
    kbd_echo: "ParsedLocator | None" = None
    segments: tuple[LocatorSegment, ...] = ()


_TRANSPARENT_RE = re.compile(r"^\[transparent\s*=\s*true\]\s*", re.IGNORECASE)
_KBD_ECHO_RE = re.compile(r"^kbd_echo\((.+)\)$", re.DOTALL)
_ROLE_RE = re.compile(r'^role=([a-zA-Z0-9_-]+)(?:\[\s*name\s*=\s*("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')\s*\])?$')
_TEXT_FRAG_RE = re.compile(r'^@text\(\s*("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')\s*\)$')


def _parse_uia_terms(expr: str) -> tuple[tuple[str, str, str], ...]:
    key_map = {
        "controltype": "ControlType",
        "type": "ControlType",
        "name": "Name",
        "automationid": "AutomationId",
        "aid": "AutomationId",
        "id": "AutomationId",
        "classname": "ClassName",
        "class": "ClassName",
        "process": "Process",
        "proc": "Process",
    }
    amp_parts = split_quoted(expr, "&")
    raw_terms = amp_parts if len(amp_parts) > 1 else split_quoted(expr, ";")
    terms: list[tuple[str, str, str]] = []
    for raw in raw_terms:
        if not raw:
            continue
        matched = False
        for op in ("~=", "^=", "$=", "/=", "!=", "="):
            idx = raw.find(op)
            if idx > 0:
                k_raw = raw[:idx].strip().lower()
                val = unquote(raw[idx + len(op):].strip())
                if k_raw not in key_map:
                    raise IdlocError(CONFIG_ERROR, f"Unknown UIA locator key {k_raw!r} in {expr!r}")
                if op == "/=":
                    try:
                        re.compile(val)
                    except re.error as exc:
                        raise IdlocError(CONFIG_ERROR, f"Invalid regex in UIA locator {expr!r}: {exc}") from exc
                terms.append((key_map[k_raw], op, val))
                matched = True
                break
        if not matched:
            raise IdlocError(CONFIG_ERROR, f"Malformed UIA locator term {raw!r} in {expr!r}")
    if not terms:
        raise IdlocError(CONFIG_ERROR, f"Empty UIA locator expression: {expr!r}")
    return tuple(terms)


def _parse_inline_filters(seg_str: str) -> tuple[str, list[tuple[str, str]], int | None]:
    """Extract trailing `::text<op>val` and `::nth=k` filters from a segment."""
    parts = split_quoted(seg_str, "::")
    head = parts[0]
    text_filters: list[tuple[str, str]] = []
    nth: int | None = None
    for f in parts[1:]:
        if f.startswith("nth="):
            v = f[4:].strip()
            if not v.isdigit():
                raise IdlocError(CONFIG_ERROR, f"Invalid ::nth filter `{f}` (must be non-negative integer)")
            nth = int(v)
        elif f.startswith("text"):
            rest = f[4:]
            matched = False
            for op in ("~=", "^=", "$=", "/=", "="):
                if rest.startswith(op):
                    val = unquote(rest[len(op):].strip())
                    if op == "/=":
                        try:
                            re.compile(val)
                        except re.error as exc:
                            raise IdlocError(CONFIG_ERROR, f"Invalid regex in ::text filter `{f}`: {exc}") from exc
                    text_filters.append((op, val))
                    matched = True
                    break
            if not matched:
                raise IdlocError(CONFIG_ERROR, f"Invalid ::text filter `{f}`")
        else:
            # Preserve CSS pseudo-elements like `::before` or unknown tokens inside head
            head = f"{head}::{f}"
    return head.strip(), text_filters, nth


def _parse_single_segment(raw_seg: str, *, is_last: bool) -> LocatorSegment:
    head, text_filters, nth = _parse_inline_filters(raw_seg)
    if not head:
        raise IdlocError(CONFIG_ERROR, f"Empty locator segment in {raw_seg!r}")

    m_frag = _TEXT_FRAG_RE.fullmatch(head)
    if m_frag:
        if not is_last:
            raise IdlocError(CONFIG_ERROR, "@text(...) segment is only allowed as the final segment")
        frag = unquote(m_frag.group(1))
        if not frag:
            raise IdlocError(CONFIG_ERROR, "@text(...) requires non-empty substring")
        return LocatorSegment(kind="text_frag", text_frag=frag, text_filters=tuple(text_filters), nth=nth)

    if head.startswith("uia:"):
        terms = _parse_uia_terms(head[4:].strip())
        return LocatorSegment(kind="uia", uia_terms=terms, text_filters=tuple(text_filters), nth=nth)

    if head.startswith("css="):
        sel = head[4:].strip()
        if not sel:
            raise IdlocError(CONFIG_ERROR, "css= locator requires non-empty CSS selector")
        return LocatorSegment(kind="css", selector=sel, text_filters=tuple(text_filters), nth=nth)

    m_role = _ROLE_RE.fullmatch(head)
    if m_role:
        rname = unquote(m_role.group(2)) if m_role.group(2) is not None else None
        return LocatorSegment(
            kind="role",
            role=m_role.group(1).lower(),
            role_name=rname,
            text_filters=tuple(text_filters),
            nth=nth,
        )

    if head.startswith("text/="):
        pat = head[6:].strip()
        if len(pat) >= 2 and pat[0] == "/" and pat[-1] == "/":
            pat = pat[1:-1]
        if not pat:
            raise IdlocError(CONFIG_ERROR, "text/= locator requires non-empty regex")
        try:
            re.compile(pat)
        except re.error as exc:
            raise IdlocError(CONFIG_ERROR, f"Invalid regex in text/= locator `{pat}`: {exc}") from exc
        return LocatorSegment(kind="text_re", pattern=pat, text_filters=tuple(text_filters), nth=nth)

    # Shorthand CSS selector when no explicit prefix is given (convenient compatibility)
    return LocatorSegment(kind="css", selector=head, text_filters=tuple(text_filters), nth=nth)


def parse_locator(raw: str) -> ParsedLocator:
    """Parse an ORIG_MAP.tsv `locator` string into a structured `ParsedLocator`."""
    s = (raw or "").strip()
    if not s:
        raise IdlocError(CONFIG_ERROR, "Empty ORIG_MAP locator")

    transparent = False
    m_tr = _TRANSPARENT_RE.match(s)
    if m_tr:
        transparent = True
        s = s[m_tr.end():].strip()

    m_kbd = _KBD_ECHO_RE.fullmatch(s)
    if m_kbd:
        args = split_quoted(m_kbd.group(1), ",")
        kv: dict[str, str] = {}
        for item in args:
            if "=" not in item:
                raise IdlocError(CONFIG_ERROR, f"Malformed kbd_echo argument `{item}`")
            k, v = item.split("=", 1)
            kv[k.strip()] = v.strip()
        for req in ("focus", "step_key", "echo"):
            if req not in kv or not kv[req]:
                raise IdlocError(CONFIG_ERROR, f"kbd_echo requires `{req}=...`")
        return ParsedLocator(
            raw=raw,
            transparent=transparent,
            is_kbd_echo=True,
            kbd_focus=parse_locator(unquote(kv["focus"])),
            kbd_step_key=unquote(kv["step_key"]),
            kbd_echo=parse_locator(unquote(kv["echo"])),
        )

    raw_segs = split_quoted(s, ">>")
    if not raw_segs or any(not seg for seg in raw_segs):
        raise IdlocError(CONFIG_ERROR, f"Malformed `>>` chain in locator `{raw}`")
    segs = tuple(
        _parse_single_segment(seg, is_last=(i == len(raw_segs) - 1))
        for i, seg in enumerate(raw_segs)
    )
    return ParsedLocator(raw=raw, transparent=transparent, segments=segs)


# ---------------------------------------------------------------------------
# State Rules AST (`::checked=`, `::selected=`, `::expanded=`, `::enabled=`, `::enum=`)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StatePredicate:
    kind: str  # "class" | "attr" | "style" | "text" | "uia" | "native"
    neg: bool = False
    name: str = ""
    op: str = "="
    value: str = ""
    values: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "neg": self.neg,
            "name": self.name,
            "op": self.op,
            "value": self.value,
            "values": list(self.values),
        }


@dataclass(frozen=True)
class StateExpr:
    """Conjunction (`&`) of atomic StatePredicates."""
    predicates: tuple[StatePredicate, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"predicates": [p.to_dict() for p in self.predicates]}


@dataclass(frozen=True)
class EnumBranch:
    expr: StateExpr
    label: str

    def to_dict(self) -> dict[str, Any]:
        return {"expr": self.expr.to_dict(), "label": self.label}


@dataclass(frozen=True)
class ParsedStateRules:
    binary: dict[str, StateExpr] = field(default_factory=dict)  # checked|selected|expanded|enabled
    enum_branches: tuple[EnumBranch, ...] = ()


_CLASS_FN_RE = re.compile(r"^class\(\s*\.?([A-Za-z0-9_-]+)\s*\)$")
_CLASS_COLON_RE = re.compile(r"^class:([A-Za-z0-9_-]+)$")
_ATTR_FN_RE = re.compile(r'^attr\(\s*([A-Za-z_][\w\-:.]*)\s*(!?=|\^=|~=)\s*(.+?)\s*\)$')
_ATTR_COLON_RE = re.compile(r'^attr:([A-Za-z_][\w\-:.]*)(!?=|\^=|~=)(.+)$')
_STYLE_FN_RE = re.compile(r'^style\(\s*([a-zA-Z-]+)\s*(!?=|~=|<=|>=|<|>)\s*(.+?)\s*\)$')
_CSS_COLON_RE = re.compile(r'^css:([a-zA-Z-]+)(!?=|~=|<=|>=|<|>)(.+)$')
_TEXT_FN_RE = re.compile(r'^text\(\s*/(.+)/\s*\)$')
_TEXT_OP_RE = re.compile(r'^text(~=|\^=|\$=|/=|!=|=)(.+)$')
_UIA_FN_RE = re.compile(r'^uia\(\s*([A-Za-z0-9_]+)\s*(!?=)\s*(.+?)\s*\)$')
_ENUM_PART_RE = re.compile(r'^(.+?)\s*(?:→|->)\s*(\S.*)$')


def _parse_single_predicate(token: str) -> StatePredicate:
    s = token.strip()
    if not s:
        raise IdlocError(CONFIG_ERROR, "Empty state_rules predicate")
    neg = False
    while s.startswith("!"):
        neg = not neg
        s = s[1:].strip()

    if s == "native":
        return StatePredicate(kind="native", neg=neg)

    m = _CLASS_FN_RE.fullmatch(s) or _CLASS_COLON_RE.fullmatch(s)
    if m:
        return StatePredicate(kind="class", neg=neg, name=m.group(1))

    m = _ATTR_FN_RE.fullmatch(s) or _ATTR_COLON_RE.fullmatch(s)
    if m:
        aname, op, rhs = m.group(1), m.group(2), m.group(3).strip()
        if op == "!=":
            neg = not neg
            op = "="
        if op in ("^=", "~="):
            return StatePredicate(kind="attr", neg=neg, name=aname, op=op, value=unquote(rhs))
        vals = tuple(unquote(v) for v in split_quoted(rhs, ",") if v.strip())
        return StatePredicate(kind="attr", neg=neg, name=aname, op="=", value=vals[0] if vals else "", values=vals)

    m = _STYLE_FN_RE.fullmatch(s) or _CSS_COLON_RE.fullmatch(s)
    if m:
        prop, op, rhs = m.group(1).lower(), m.group(2), unquote(m.group(3).strip())
        if op == "!=":
            neg = not neg
            op = "="
        if op in ("<", "<=", ">", ">="):
            try:
                float(rhs)
            except ValueError as exc:
                raise IdlocError(CONFIG_ERROR, f"Numeric style predicate requires number, got {rhs!r}") from exc
        return StatePredicate(kind="style", neg=neg, name=prop, op=op, value=rhs)

    m = _TEXT_FN_RE.fullmatch(s)
    if m:
        pat = m.group(1)
        try:
            re.compile(pat)
        except re.error as exc:
            raise IdlocError(CONFIG_ERROR, f"Invalid regex in text(/.../) state predicate: {exc}") from exc
        return StatePredicate(kind="text", neg=neg, op="/=", value=pat)

    m = _TEXT_OP_RE.fullmatch(s)
    if m:
        op, rhs = m.group(1), unquote(m.group(2).strip())
        if op == "!=":
            neg = not neg
            op = "="
        if op == "/=":
            try:
                re.compile(rhs)
            except re.error as exc:
                raise IdlocError(CONFIG_ERROR, f"Invalid regex in text/= state predicate: {exc}") from exc
        return StatePredicate(kind="text", neg=neg, op=op, value=rhs)

    m = _UIA_FN_RE.fullmatch(s)
    if m:
        prop, op, rhs = m.group(1), m.group(2), unquote(m.group(3).strip())
        if op == "!=":
            neg = not neg
            op = "="
        return StatePredicate(kind="uia", neg=neg, name=prop, op="=", value=rhs)

    raise IdlocError(CONFIG_ERROR, f"Unsupported state_rules predicate: {token!r}")


def parse_state_expr(expr: str) -> StateExpr:
    parts = split_quoted(expr, "&")
    if not parts or any(not p for p in parts):
        raise IdlocError(CONFIG_ERROR, f"Malformed state_rules conjunction: {expr!r}")
    return StateExpr(predicates=tuple(_parse_single_predicate(p) for p in parts))


def parse_state_rules(raw: str) -> ParsedStateRules:
    """Parse ORIG_MAP.tsv `state_rules` cell (`;` separated clauses)."""
    s = (raw or "").strip()
    if not s:
        return ParsedStateRules()
    binary: dict[str, StateExpr] = {}
    enum_branches: list[EnumBranch] = []

    for clause in [c for c in split_quoted(s, ";") if c]:
        if not clause.startswith("::") or "=" not in clause:
            raise IdlocError(CONFIG_ERROR, f"state_rules clause must start with ::<kind>=..., got {clause!r}")
        head, rhs = clause[2:].split("=", 1)
        kind = head.strip()
        rhs = rhs.strip()
        if kind not in _STATE_KINDS:
            raise IdlocError(CONFIG_ERROR, f"Unknown state_rules kind {kind!r} (expected {_STATE_KINDS})")
        if kind == "enum":
            branches: list[EnumBranch] = []
            for part in split_quoted(rhs, "|"):
                m = _ENUM_PART_RE.fullmatch(part)
                if not m:
                    raise IdlocError(CONFIG_ERROR, f"Invalid ::enum branch `{part}` (expected <expr>→<val>)")
                branches.append(EnumBranch(expr=parse_state_expr(m.group(1)), label=unquote(m.group(2))))
            if len({b.label for b in branches}) < 2:
                raise IdlocError(CONFIG_ERROR, f"::enum requires at least 2 distinct labels, got {rhs!r}")
            enum_branches = branches
        else:
            binary[kind] = parse_state_expr(rhs)

    return ParsedStateRules(binary=binary, enum_branches=tuple(enum_branches))
