# -*- coding: utf-8 -*-
r"""guest_client.py — Lightweight HTTP client for a user-supplied Forge VM transport endpoint.

Expected transport HTTP API (when driving a Forge VM over HTTP):
  POST /run?t=<sec>   body = raw shell command      -> {"ok","rc","out","err"}
  POST /put?path=ABS  body = raw bytes              -> {"ok","wrote","path"}
  GET  /get?path=ABS                                -> raw bytes (octet-stream)
  GET  /ping                                        -> {"ok":true}

Override the UI driver executable via MONTAGE_GUEST_DRIVER and temp directory via MONTAGE_GUEST_TMP.
"""
import asyncio, json, os, urllib.request, urllib.parse

DRV = os.environ.get("MONTAGE_GUEST_DRIVER", "ui-driver")
GTMP = os.environ.get("MONTAGE_GUEST_TMP", r"C:\Windows\Temp")


def _http(method, url, data=None, timeout=90):
    req = urllib.request.Request(url, data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


class _SB:
    """Minimal sandbox handle: write_file / read_file over the agent."""
    def __init__(self, base): self.base = base.rstrip("/")
    async def write_file(self, path, data: bytes):
        if isinstance(data, str): data = data.encode("utf-8")
        url = f"{self.base}/put?path=" + urllib.parse.quote(path)
        st, body = await asyncio.to_thread(_http, "POST", url, data, 120)
        if st != 200:
            raise RuntimeError(f"put {path} -> HTTP {st}: {body[:120]!r}")
        return json.loads(body)
    async def read_file(self, path) -> bytes:
        url = f"{self.base}/get?path=" + urllib.parse.quote(path)
        st, body = await asyncio.to_thread(_http, "GET", url, None, 120)
        if st != 200:
            raise RuntimeError(f"get {path} -> HTTP {st}")
        return body


class Cua:
    def __init__(self, endpoint: str):
        self.base = endpoint.rstrip("/")
        self.sb = _SB(self.base)

    async def sh(self, cmd: str, timeout: float = 60):
        url = f"{self.base}/run?t={int(timeout)}"
        st, body = await asyncio.to_thread(_http, "POST", url, cmd.encode("utf-8"), timeout + 15)
        if st != 200:
            return (-9, f"HTTP {st}")
        j = json.loads(body)
        return (j.get("rc", -1), ((j.get("out") or "") + (j.get("err") or "")).strip())

    async def call_raw(self, tool: str, payload: dict | None = None, timeout: float = 90):
        argf = GTMP + r"\_args.json"
        await self.sb.write_file(argf, json.dumps(payload or {}).encode("utf-8"))
        return await self.sh(rf'type {argf} | "{DRV}" call {tool}', timeout=timeout)

    async def call(self, tool: str, payload: dict | None = None, timeout: float = 90):
        rc, out = await self.call_raw(tool, payload, timeout)
        s = (out or "").strip()
        for lb, rb in (("{", "}"), ("[", "]")):
            i = s.find(lb)
            if i >= 0:
                try:
                    return json.loads(s[i:s.rfind(rb) + 1])
                except Exception:
                    pass
        return {"_raw": s, "_rc": rc}
