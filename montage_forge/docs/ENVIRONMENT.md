# Execution Environment Guide

MontageForge keeps **benchmark logic** (this repository) completely separate from **where the target app runs** (your local browser, Docker container, or Windows Forge VM).

You do **not** need a VM cluster, Selenium, or Playwright to get started:
- **Core gates, offline tests, and Stage 50 Web/Electron `idloc` CDP**: **Python 3.10+ standard library only** (`tools/idloc/kernel/cdp_backend.py` includes a built-in RFC 6455 WebSocket client; if `websocket-client` is installed, it is used automatically).
- **Native Windows Desktop (UIA + Win32 `SendInput`)**: Windows 10/11 + Python 3.10+ + `comtypes` (optional `psutil` for process filtering).

Check your environment anytime with:
```bash
montage-forge env doctor
montage-forge drive doctor
montage-forge env doctor --cdp http://127.0.0.1:9222
montage-forge drive doctor --app . --cdp http://127.0.0.1:9222
```

---

## 1. Choose Your Setup

### Option A — Local Browser (Zero-VM, Fastest for Web / Toolsite / SaaS)

Launch an isolated Chrome, Chromium, or Edge profile with remote debugging enabled on `127.0.0.1:9222`:

```bash
# Linux / macOS
google-chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/mf-chrome-profile \
  --window-size=1280,800 \
  --force-device-scale-factor=1 \
  "http://127.0.0.1:3000"
```

```powershell
# Windows (PowerShell)
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --remote-debugging-port=9222 `
  --user-data-dir="$env:TEMP\mf-chrome-profile" `
  --window-size=1280,800 `
  --force-device-scale-factor=1 `
  "http://127.0.0.1:3000"
```

- **If running Stage 50 (`50_drive_and_view`) directly**: That single browser window is all you need! Verify with:
  ```bash
  montage-forge drive doctor --cdp http://127.0.0.1:9222
  ```
- **If running Stages 00–40 (`00_env` → `40_heldout`)**: Connect your app driver directly over CDP (or provide your own local Forge VM command/file transport endpoint via `--endpoint <url>` if driving an isolated Forge VM) and verify with:
  ```bash
  montage-forge env doctor --cdp http://127.0.0.1:9222
  ```

> **Security**: Always bind `--remote-debugging-port` (and any local Forge VM transport endpoint) to `127.0.0.1` or an isolated private network — never expose them publicly.

---

### Option B — Electron Apps (CDP)

Electron apps expose the exact same Chrome DevTools Protocol:
```bash
/path/to/your-electron-app --remote-debugging-port=9222 --user-data-dir=/tmp/mf-electron-profile
montage-forge drive doctor --cdp http://127.0.0.1:9222
```
In Stage 50 `drive/runtime_profile.json`, set `"platform": "web"` and `"backend": "cdp"`. If the app opens multiple windows (for example, a splash screen plus main window), set `target_entry.orig.url` (or pass `--page-url <substring>`) to match the main window URL.

---

### Option C — Isolated Docker Container (Recommended for Clean Reproducible Runs)

To keep browser state, locale, timezone, and screen geometry fixed across runs (ideal for Stage 30 recording, Stage 50 `montage-forge drive lock`, and `montage-forge drive spot-check --live-rerun`):
1. Run Chromium/Electron + `python3` + `ffmpeg` + `Xvfb` (`DISPLAY=:99 Xvfb :99 -screen 0 1280x800x24`, `LANG=en_US.UTF-8`, `TZ=UTC`).
2. Start Chromium with `--remote-debugging-address=0.0.0.0 --remote-debugging-port=9222` and publish only to host loopback: `-p 127.0.0.1:9222:9222`.
3. Verify from the host:
   ```bash
   montage-forge env doctor --cdp http://127.0.0.1:9222
   montage-forge drive doctor --cdp http://127.0.0.1:9222
   ```

---

### Option D — Native Windows Desktop Apps (Forge VM with UIA + Win32 `SendInput`)

1. Install the optional Windows packages:
   ```powershell
   pip install comtypes psutil
   ```
2. Keep display & focus deterministic:
   - Set Windows display scaling to **100%** (`device_scale_factor: 1.0`) and a fixed resolution (e.g., `1280x800` or `1920x1080`).
   - Keep the Windows desktop session unlocked (`SendInput` and `ElementFromPoint` require an active interactive desktop).
   - Disable screen savers and toast notifications during recording/locking.
3. For Stage 50, start `drive/runtime_profile.json` from [templates/drive/runtime_profile.desktop.json](../templates/drive/runtime_profile.desktop.json) with `"platform": "desktop"`, `"backend": "uia"`, and `"processes": ["your_app.exe"]`, then run `montage-forge drive doctor --app .`.

---

## 2. Optional Forge VM HTTP Transport Contract (Stages 00–40)

If your Stage 00–40 driver runs inside a separate Forge VM and uses `tools/lib/guest_client.py` (or `--endpoint <url>`), supply your own isolated local transport implementing these four HTTP endpoints:

| Method & Path | Request | Response |
|---|---|---|
| `GET /ping` | — | `200 OK`, `{"ok": true}` |
| `POST /run?t=<sec>` | Raw UTF-8 command in body | `200 OK`, `{"ok": true, "rc": 0, "out": "...", "err": "..."}` |
| `POST /put?path=<ABS>` | Raw file bytes in body | `200 OK`, `{"ok": true, "wrote": <bytes>, "path": "<ABS>"}` |
| `GET /get?path=<ABS>` | — | `200 OK`, raw file bytes (`application/octet-stream`) |

Stage 50 (`50_drive_and_view`) does **not** require any HTTP transport endpoint; it connects directly over CDP WebSocket or local Windows UIA.

---

## 3. Writing `orig.reset_hook` for Stage 50 Dual-Run Locking (`montage-forge drive lock`)

`montage-forge drive lock` runs every held-out task **twice** against the original app:
- **Run 1**: runs `target_entry.orig.reset_hook` with `STAGE5_CLOCK_SHIFT_SEC=0`.
- **Run 2**: runs `target_entry.orig.reset_hook` with `STAGE5_CLOCK_SHIFT_SEC=86400` (+24h clock shift to catch date/time-dependent flakiness).

Common `reset_hook` patterns:

1. **Web SPA (localStorage / IndexedDB)**:
   ```bash
   #!/usr/bin/env bash
   # scripts/reset_orig.sh — wipe browser profile storage and reload clean state
   rm -rf /tmp/mf-chrome-profile/Default/Local\ Storage/*
   # (or restart Chrome / hit your local app's ?reset=1 endpoint)
   ```
2. **Self-hosted Docker Web App**:
   ```bash
   #!/usr/bin/env bash
   docker compose -f docker-compose.orig.yml down -v
   docker compose -f docker-compose.orig.yml up -d --wait
   ```
3. **Local Windows Desktop App**:
   ```powershell
   Stop-Process -Name "my_app" -ErrorAction SilentlyContinue
   Remove-Item -Recurse -Force "$env:APPDATA\MyApp\data"
   Copy-Item -Recurse "$PSScriptRoot\seed_data" "$env:APPDATA\MyApp\data"
   Start-Process "C:\Program Files\MyApp\my_app.exe"
   ```

> If your test app cannot shift the OS/container clock during early development, `reset_hook` can ignore `STAGE5_CLOCK_SHIFT_SEC` initially, or use `faketime` / container clock offsets when verifying time-sensitive tasks.

---

## 4. OS Channels (`clipboard`, `download`) & Optional Backends

- **Clipboard (`read_clipboard` / `clear_clipboard`)**:
  - Windows: native Win32 `CF_UNICODETEXT` via `ctypes` (no extra tools).
  - Linux: install `wl-clipboard` (`wl-paste`/`wl-copy`), `xclip`, or `xsel`.
  - macOS: built-in `pbpaste`/`pbcopy`.
- **Downloads (`read_download`)**: checks `target_entry.<target>.download_dir`, `runtime_profile.download_dir`, `$STAGE5_DOWNLOAD_DIR`, or `~/Downloads`.
- **Stage 30 Screen Recording & Video Verification**: requires `ffmpeg`/`ffprobe`, `Pillow`, and `numpy` (`frames_check.py`).
- **Stage 40 LLM Backend**: configure `MONTAGE_LLM_CMD="python3 /path/to/my_llm_cli.py"` (any executable that reads a UTF-8 prompt from `stdin` and writes JSON to `stdout`).

---

## 5. Environment Variables Reference

| Variable | Default | Purpose |
|---|---|---|
| `MONTAGE_FORGE_ROOT` | Auto-resolved by `tools/bin/montage-forge` | Skill root directory |
| `MONTAGE_WORK_ROOT` | Current directory | Default workspace root for `montage-forge env init` |
| `MONTAGE_GATE_APPROVALS` | `<app>/gate_approvals.json` | Human-approved Stage 00–40 gate waiver file or directory |
| `MONTAGE_OVERRIDE_APPROVALS` | `<app>/logs/override_approvals.json` | Optional external approval directory for `must`-tool local overrides |
| `MONTAGE_LLM_CMD` | *(required for Stage 40 LLM steps)* | Executable stdin→stdout JSON LLM CLI for Stage 40 generation & review |
| `MONTAGE_GUEST_TMP` | `C:\Windows\Temp` | Temporary staging directory inside a Windows Forge VM |
| `STAGE5_CLOCK_SHIFT_SEC` | Set by `montage-forge drive lock` (`0` or `86400`) | Clock offset passed to `orig.reset_hook` during dual-run locking |
| `STAGE5_DOWNLOAD_DIR` | *(profile / `~/Downloads`)* | Override directory for `idloc.read_download` |
| `PYTHON` | `python3` | Python 3.10+ interpreter used by `tools/bin/montage-forge` |

---

## 6. Test Accounts & Credential Hygiene

For login-gated SaaS apps:
- Use a dedicated test account separate from personal or production data so repeated resets stay clean.
- Keep credentials in a local, gitignored config file — never print them to logs or commit them.
- Mask any API-key or token regions in the UI before recording showcase videos ([POLICY.md](../standards/POLICY.md)).
