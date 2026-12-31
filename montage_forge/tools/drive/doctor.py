#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doctor.py — Stage 5 environment & workspace preflight checker (`montage-forge drive doctor`).

Verifies Python version, `idloc` core integrity (`CORE.sha256` + `idloc-lint`),
workspace files (`tasks/ledger.json`, `demos/`, `drive/runtime_profile.json`),
and optionally probes a live CDP endpoint (`/json/version`, `/json/list`) or
Windows UIA dependencies (`comtypes`, `psutil`).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
for p in (str(TOOLS_DIR), str(TOOLS_DIR / "lib"), str(TOOLS_DIR / "drive")):
    if p not in sys.path:
        sys.path.insert(0, p)

import idloc  # noqa: E402
import idloc_lint  # noqa: E402
import stage5_common as C  # noqa: E402


def _probe_cdp(cdp_base: str) -> tuple[bool, list[str], list[str]]:
    base = cdp_base.rstrip("/")
    if not base.startswith("http://") and not base.startswith("https://"):
        base = f"http://{base}"
    notes: list[str] = []
    errors: list[str] = []
    try:
        with urllib.request.urlopen(f"{base}/json/version", timeout=5) as resp:
            ver = json.loads(resp.read().decode("utf-8"))
        notes.append(f"CDP version: {ver.get('Browser', 'unknown')} ({base})")
    except Exception as exc:
        errors.append(
            f"CDP endpoint {base}/json/version unreachable: {exc}. "
            "Launch Chrome/Chromium/Edge/Electron with `--remote-debugging-port=9222`."
        )
        return False, notes, errors

    try:
        with urllib.request.urlopen(f"{base}/json/list", timeout=5) as resp:
            pages = json.loads(resp.read().decode("utf-8"))
        usable = [
            p for p in pages
            if p.get("type") == "page"
            and not str(p.get("url", "")).startswith(("devtools://", "chrome://", "edge://", "chrome-extension://"))
        ]
        if not usable:
            errors.append(f"CDP {base}/json/list returned 0 usable page targets (open your target app tab).")
            return False, notes, errors
        sample_urls = [str(p.get("url", ""))[:80] for p in usable[:3]]
        notes.append(f"CDP pages ready: {len(usable)} (e.g. {sample_urls})")
    except Exception as exc:
        errors.append(f"CDP {base}/json/list failed: {exc}")
        return False, notes, errors

    return True, notes, errors


def run_doctor(
    *,
    app_dir: Path | None = None,
    idloc_dir: Path | None = None,
    cdp: str | None = None,
    cdp_port: int | None = None,
    probe_live: bool = False,
) -> tuple[bool, list[str], list[str], list[str]]:
    """Return `(ok, passes, warnings, failures)`."""
    passes: list[str] = []
    warnings: list[str] = []
    failures: list[str] = []

    # 1. Python version
    vi = sys.version_info
    if (vi.major, vi.minor) >= (3, 10):
        passes.append(f"Python {vi.major}.{vi.minor}.{vi.micro} (>= 3.10)")
    else:
        failures.append(f"Python {vi.major}.{vi.minor}.{vi.micro} is too old; Stage 5 requires Python >= 3.10")

    # 2. idloc core & lint
    idir = (idloc_dir or (TOOLS_DIR / "idloc")).resolve()
    lint_ok, lint_errs = idloc_lint.lint_idloc_tree(idir, app_dir=app_dir)
    if lint_ok:
        passes.append(
            f"idloc v{idloc.VERSION} healthy (CORE.sha256 verified, {len(idloc.API_META)} APIs, "
            f"{len(idloc.LOADED_EXTENSIONS)} ext)"
        )
    else:
        for e in lint_errs:
            failures.append(f"idloc-lint: {e}")

    # 3. Transport capabilities
    has_ws = importlib.util.find_spec("websocket") is not None
    passes.append(
        "CDP WebSocket transport: websocket-client installed"
        if has_ws
        else "CDP WebSocket transport: built-in stdlib _SimpleWS (zero third-party deps)"
    )

    if sys.platform == "win32":
        for pkg in ("comtypes", "psutil"):
            if importlib.util.find_spec(pkg) is not None:
                passes.append(f"Windows UIA dependency `{pkg}` installed")
            else:
                warnings.append(f"Windows UIA optional dependency `{pkg}` not installed (run `pip install {pkg}` for native desktop apps)")
    else:
        passes.append(f"Host OS: {sys.platform} (Web/CDP + all offline gates supported natively; Windows UIA lazy-disabled)")

    # 4. Workspace inspection (optional)
    profile: dict[str, Any] | None = None
    if app_dir is not None:
        ad = app_dir.resolve()
        if not ad.is_dir():
            failures.append(f"Workspace directory does not exist: {ad}")
        else:
            ledger_p = ad / "tasks" / "ledger.json"
            if ledger_p.is_file():
                tasks = C.load_ledger_tasks(ad)
                passes.append(f"Workspace tasks/ledger.json found ({len(tasks)} tasks)")
            else:
                warnings.append(f"Missing {ledger_p} (required before running Step 0 / 5A / 5B)")

            demos_dir = ad / "demos"
            mp4s = list(demos_dir.glob("*.mp4")) if demos_dir.is_dir() else []
            final_mp4s = list((demos_dir / "final").glob("*.mp4")) if (demos_dir / "final").is_dir() else []
            if mp4s:
                passes.append(f"Workspace demos/ found ({len(mp4s)} flat mp4 files)")
            elif final_mp4s:
                warnings.append(
                    f"Found {len(final_mp4s)} mp4 files in demos/final/ but none in flat demos/ — "
                    "run `montage-forge showcase demos export --app . --out ./demos` before Stage 5C pack"
                )
            else:
                warnings.append(f"No demos/*.mp4 found under {demos_dir} (required before 5C view pack)")

            up_gates = [g for g in ("1", "1b", "2", "3") if (ad / f"gate_pass_{g}.json").is_file()]
            if len(up_gates) == 4:
                passes.append("Upstream Stage 1–3 gate_pass_{1,1b,2,3}.json all present")
            elif up_gates:
                warnings.append(f"Partial upstream gate_pass files present: {up_gates}")
            else:
                warnings.append("No upstream gate_pass_{1,1b,2,3}.json found (OK if running Stage 5 standalone)")

            prof_p = ad / "drive" / "runtime_profile.json"
            if prof_p.is_file():
                try:
                    profile = C.load_json(prof_p)
                    plat = profile.get("platform", "?")
                    be = profile.get("backend", "?")
                    passes.append(f"drive/runtime_profile.json loaded (platform={plat}, backend={be})")
                    orig_entry = (profile.get("target_entry") or {}).get("orig") or {}
                    if not orig_entry.get("reset_hook"):
                        warnings.append("drive/runtime_profile.json has no target_entry.orig.reset_hook (recommended for clean dual-run locking)")
                except Exception as exc:
                    failures.append(f"drive/runtime_profile.json invalid JSON: {exc}")
            else:
                warnings.append(
                    f"Missing {prof_p} — copy templates/drive/runtime_profile.web.json "
                    "or runtime_profile.desktop.json to drive/runtime_profile.json"
                )

    # 5. Live CDP / UIA endpoint probe
    target_cdp: str | None = cdp
    if target_cdp is None and cdp_port is not None:
        target_cdp = f"http://127.0.0.1:{int(cdp_port)}"
    if target_cdp is None and probe_live and isinstance(profile, dict):
        be = str(profile.get("backend") or ("cdp" if profile.get("platform") == "web" else "uia")).lower()
        if be == "cdp":
            orig = (profile.get("target_entry") or {}).get("orig") or {}
            host = orig.get("cdp_host") or profile.get("cdp_host") or "127.0.0.1"
            port = orig.get("cdp_port") or profile.get("cdp_port") or 9222
            target_cdp = f"http://{host}:{port}"
        elif be == "uia" and sys.platform != "win32":
            failures.append("runtime_profile.json requests backend='uia' but host OS is not Windows")

    if target_cdp:
        ok_cdp, cdp_notes, cdp_errs = _probe_cdp(target_cdp)
        passes.extend(cdp_notes)
        failures.extend(cdp_errs)

    return (len(failures) == 0), passes, warnings, failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 5 environment & workspace preflight checker")
    ap.add_argument("--app", default=None, help="Optional app workspace directory to inspect")
    ap.add_argument("--idloc-dir", default=str(TOOLS_DIR / "idloc"), help="Path to tools/idloc")
    ap.add_argument("--cdp", default=None, help="Probe live CDP endpoint (e.g. http://127.0.0.1:9222)")
    ap.add_argument("--cdp-port", type=int, default=None, help="Probe live localhost CDP port (e.g. 9222)")
    ap.add_argument("--probe-live", action="store_true", help="Auto-probe live endpoint configured in drive/runtime_profile.json")
    args = ap.parse_args(argv)

    ok, passes, warnings, failures = run_doctor(
        app_dir=Path(args.app).resolve() if args.app else None,
        idloc_dir=Path(args.idloc_dir).resolve(),
        cdp=args.cdp,
        cdp_port=args.cdp_port,
        probe_live=args.probe_live,
    )
    for m in passes:
        print(f"[PASS] {m}")
    for m in warnings:
        print(f"[WARN] {m}")
    for m in failures:
        print(f"[FAIL] {m}", file=sys.stderr)
    print(f"[doctor] {'PASS' if ok else 'FAIL'} (pass={len(passes)}, warn={len(warnings)}, fail={len(failures)})")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
