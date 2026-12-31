#!/usr/bin/env python3
"""Unit tests for tools/runtime/env_doctor.py (`montage-forge env doctor`)."""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "runtime"))
import env_doctor as D

R = []


def ck(name, got, want):
    R.append((name, got == want, got, want))


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/ping":
            body = json.dumps({"ok": True, "agent": "guest-agent"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/json/version":
            body = json.dumps({"Browser": "Chrome/130.0", "Protocol-Version": "1.3"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


def main():
    # 1. Core offline checks pass on valid skill root + Python 3.10+
    rep = D.run_doctor()
    by_name = {c["name"]: c for c in rep["checks"]}
    ck("python check OK", by_name["python"]["status"], "OK")
    ck("skill_root check OK", by_name["skill_root"]["status"], "OK")
    ck("offline doctor summary FAIL == 0", rep["summary"]["FAIL"], 0)
    ck("offline doctor ok == True", rep["ok"], True)

    # 2. Live mock server for /ping and /json/version
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        rep2 = D.run_doctor(guests=[base], cdps=[base])
        b2 = {c["name"]: c for c in rep2["checks"]}
        ck("live guest ping OK", b2[f"guest:{base}"]["status"], "OK")
        ck("live cdp version OK", b2[f"cdp:{base}"]["status"], "OK")
    finally:
        srv.shutdown()
        srv.server_close()

    # 4. Unreachable endpoint produces FAIL and CLI exits 1
    rep_bad = D.run_doctor(guests=["http://127.0.0.1:1"])
    ck("unreachable guest FAIL", rep_bad["ok"], False)

    # 5. CLI via montage-forge env doctor --json
    cli = os.path.join(ROOT, "bin", "montage-forge")
    p = subprocess.run([cli, "env", "doctor", "--json"], capture_output=True, text=True, timeout=30)
    ck("montage-forge env doctor --json exit 0", p.returncode, 0)
    data = json.loads(p.stdout)
    ck("montage-forge env doctor --json valid ok", data["ok"], True)

    bad = sum(1 for x in R if not x[1])
    for n, ok, g, w in R:
        print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
    print("test_env_doctor: %d/%d ok" % (len(R) - bad, len(R)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
