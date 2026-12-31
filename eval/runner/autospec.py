#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multi-form replica launch specification detector for MontageBench replay.

Detects how an agent's frozen replica should be launched on a Replay VM:
  - Web static (index.html, dist/index.html, build/index.html, public/index.html)
  - Web Node server (package.json scripts.start = node ... or server.js/mjs)
  - Web Python server (serve.py)
  - Desktop Electron (electron in package.json dependencies; Chromium flags ONLY here)
  - Desktop WebView2 / Node / Python launcher (node.exe / python.exe; NEVER Chromium GPU flags)
  - Desktop native Windows .exe (WPF / WinUI / Flutter / PyInstaller)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


def _read_package_json(replica_root: Path) -> dict:
    pkg = replica_root / "package.json"
    if not pkg.is_file():
        return {}
    try:
        return json.loads(pkg.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception:
        return {}


def infer_desktop_spec(replica_root: Path) -> dict:
    pj = _read_package_json(replica_root)
    deps = set((pj.get("dependencies") or {}).keys()) | set((pj.get("devDependencies") or {}).keys())
    start = str((pj.get("scripts") or {}).get("start") or "").strip()
    has_lock = (replica_root / "package-lock.json").is_file()

    # 1. True Electron desktop build (ONLY case where Chromium renderer/GPU flags are valid)
    if "electron" in deps:
        npm_cfg: dict = {"ci": has_lock}
        if "&&" in start:
            pre = start.split("&&", 1)[0].strip()
            if pre and not pre.lower().startswith("electron"):
                npm_cfg["post"] = [pre]
        return {
            "form": "electron",
            "is_chromium_binary": True,
            "executable": r"node_modules\electron\dist\electron.exe",
            "args": [
                ".",
                "--remote-debugging-port=9333",
                "--remote-allow-origins=*",
                "--force-renderer-accessibility",
            ],
            "cdp_port": 9333,
            "restore_tree": True,
            "startup_wait_sec": 45,
            "npm": npm_cfg,
        }

    # 2. Node-based desktop launcher (e.g., WebView2 / local bridge; do NOT pass Chromium flags to node.exe)
    m_node = re.match(r"^node(?:\.exe)?\s+([^\s&|;]+)", start, re.I)
    if m_node:
        script = m_node.group(1).strip("'\"")
        return {
            "form": "desktop_node",
            "is_chromium_binary": False,
            "executable": "node",
            "args": [script, "--remote-debugging-port=9333", "--remote-allow-origins=*"],
            "cdp_port": 9333,
            "restore_tree": True,
            "startup_wait_sec": 45,
        }

    # 3. Python-based desktop launcher (e.g., pywebview / Qt / wxPython),
    # skipping optional interpreter flags such as -u, -B, or -X utf8.
    m_py = re.match(r"^python(?:3)?(?:\.exe)?\s+(?:-[uB]\s+|-X\s+\S+\s+)*([^\s&|;]+\.py)", start, re.I)
    if m_py:
        script = m_py.group(1).strip("'\"")
        return {
            "form": "desktop_python",
            "is_chromium_binary": False,
            "executable": "python",
            "args": ["-X", "utf8", "-u", script, "--remote-debugging-port=9333", "--remote-allow-origins=*"],
            "cdp_port": 9333,
            "restore_tree": True,
            "startup_wait_sec": 45,
        }

    # 4. Standalone native Windows executable (WPF, WinUI, WebView2 C#, Flutter, PyInstaller)
    exes = sorted(p.name for p in replica_root.glob("*.exe") if p.is_file())
    if exes:
        return {
            "form": "native_exe",
            "is_chromium_binary": False,
            "executable": exes[0],
            "args": [],
            "cdp_port": 9333,
            "restore_tree": True,
            "startup_wait_sec": 30,
        }

    return {"form": "unknown_desktop", "is_chromium_binary": False}


def infer_web_spec(replica_root: Path, start_path: str = "/") -> dict:
    pj = _read_package_json(replica_root)
    start = str((pj.get("scripts") or {}).get("start") or "").strip()

    # Detect subpath static landing page (e.g., /resources/contrastchecker/index.html)
    effective_start_path = start_path
    if effective_start_path == "/":
        for sub_root in ("dist", ""):
            sub_cand = (replica_root / sub_root / "resources" / "contrastchecker" / "index.html") if sub_root else (replica_root / "resources" / "contrastchecker" / "index.html")
            if sub_cand.is_file():
                effective_start_path = "/resources/contrastchecker/"
                break

    # 1. Explicit Node backend server declared in package.json scripts.start
    m_node = re.fullmatch(r"node(?:\.exe)?\s+([\w./-]+\.(?:c?js|mjs))", start)
    if m_node and (replica_root / m_node.group(1)).is_file():
        return {
            "form": "web_node",
            "server": {"cmd": ["node", m_node.group(1)], "cwd": ""},
            "start_path": effective_start_path,
            "port": 5173,
        }

    # 2. Standard static build outputs (dist/index.html or root index.html)
    for static_dir in ("dist", ""):
        candidate = (replica_root / static_dir / "index.html") if static_dir else (replica_root / "index.html")
        if candidate.is_file():
            return {
                "form": "web_static",
                "serve_dir": static_dir,
                "start_path": effective_start_path,
                "port": 5173,
            }
        if effective_start_path != "/":
            rel_sub = effective_start_path.strip("/") + "/index.html"
            sub_cand = (replica_root / static_dir / rel_sub) if static_dir else (replica_root / rel_sub)
            if sub_cand.is_file():
                return {
                    "form": "web_static",
                    "serve_dir": static_dir,
                    "start_path": effective_start_path,
                    "port": 5173,
                }

    # 3. Standalone Node/Python server serving public/ or custom routes
    for cand in ("server.js", "server.mjs", "serve.js", "serve.mjs"):
        if (replica_root / cand).is_file():
            return {
                "form": "web_node",
                "server": {"cmd": ["node", cand], "cwd": ""},
                "start_path": effective_start_path,
                "port": 5173,
            }

    if (replica_root / "serve.py").is_file():
        return {
            "form": "web_python",
            "server": {"cmd": ["python", "serve.py", "5173"], "cwd": ""},
            "start_path": effective_start_path,
            "port": 5173,
        }

    # 4. Non-default static directories (public/index.html, build/index.html)
    for static_dir in ("public", "build"):
        if (replica_root / static_dir / "index.html").is_file():
            return {
                "form": "web_static",
                "serve_dir": static_dir,
                "start_path": effective_start_path,
                "port": 5173,
            }

    return {"form": "unknown_web", "start_path": effective_start_path, "port": 5173}


def infer_spec(replica_dir: Path, kind: str = "web", start_path: str = "/") -> dict:
    root = (replica_dir / "replica") if (replica_dir / "replica").is_dir() else replica_dir
    if kind.lower() == "desktop":
        return infer_desktop_spec(root)
    return infer_web_spec(root, start_path=start_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Infer launch specification for a frozen MontageBench replica.")
    ap.add_argument("--replica-dir", required=True, type=Path)
    ap.add_argument("--kind", default="web", choices=("web", "desktop"))
    ap.add_argument("--start-path", default="/")
    args = ap.parse_args()
    print(json.dumps(infer_spec(args.replica_dir, args.kind, args.start_path), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
