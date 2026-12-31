"""Template for a single-file star-topology extension in `tools/idloc/ext/<verb>_<object>.py`.

Rules enforced mechanically by `montage-forge drive idloc-lint` (IDLOC_STANDARD.md §6):
1. File name MUST match the single exported `@idloc_api` function name (`<verb>_<object>[_<qualifier>]`, >= 2 words).
2. `tier="ext"`, `kind` MUST be in {"locate", "reveal", "gesture", "control", "read", "wait"},
   `platforms=("cdp", "uia")` is 100% mandatory.
3. Import ONLY pure-compute stdlib (`math`, `re`, `dataclasses`, `typing`, `collections`, `itertools`)
   plus `idloc.kernel`, `idloc.std`, `idloc._api_meta`, `idloc.errors`. NEVER import other `ext/*` files.
4. No `while`, no UI calls in plain `for` (use `kernel.bounded_iterate`), no fallback calls inside `except`,
   no `.lower()`/`.upper()`/`.replace()`/`re.sub()` on visible text, no app-private selectors or literal IDs.
5. If calling `kernel.cdp_eval_on` or `kernel.uia_query`, MUST route through `kernel.dispatch_backend(el, cdp=..., uia=...)`
   with two non-empty, non-stub branches; `fn_js` MUST be a static sync string literal with no escape tokens.
"""
from idloc._api_meta import idloc_api
from idloc import kernel, std


@idloc_api(
    tier="ext",
    kind="read",
    id_args=("target", "within"),
    sys_args=(),
    text_args=(),
    gesture_classes=(),
    platforms=("cdp", "uia"),
    raises=("NOT_FOUND", "AMBIGUOUS", "UNKNOWN_ID"),
)
def read_sample_metric(ctx, target, within=None):
    """Read a generic, cross-platform visible metric from an ID-scoped element."""
    el = std.find(ctx, target, within=within)

    def _cdp():
        return kernel.cdp_eval_on(
            el,
            "function() { return this.getAttribute('aria-valuenow') || ''; }",
        )

    def _uia():
        rows = kernel.uia_query(el, scope="self", props=("Value",), visible_only=True)
        return rows[0].get("Value", "") if rows else ""

    return kernel.dispatch_backend(el, cdp=_cdp, uia=_uia)
