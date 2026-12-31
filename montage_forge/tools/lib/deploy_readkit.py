#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deploy_readkit.py — Deploy shared readkit modules to a local directory or guest endpoint."""
import argparse, hashlib, json, os, subprocess, sys, time, urllib.parse, urllib.request

LIB = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(LIB))
FILES = ("readkit.py", "readkit_js.py", "read_stable.py", "mech_base.py")
OPTIONAL_FILES = ("rec_ffmpeg.py",)
LOCAL = set()


def _git(*args):
    try: return subprocess.run(["git", "-C", SKILL] + list(args), capture_output=True, timeout=30).stdout
    except Exception: return b""


def head_commit():
    c = _git("rev-parse", "HEAD").decode().strip()
    if c:
        return c
    ver_file = os.path.join(SKILL, "tools", "idloc", "VERSION")
    if os.path.isfile(ver_file):
        return "release-v" + open(ver_file, encoding="utf-8").read().strip()
    return "release"


def is_dirty(files=FILES):
    out = _git("status", "--porcelain", "--", *["tools/lib/" + f for f in files]).decode().strip()
    return bool(out)


def read_files(commit=None, files=FILES, app=None):
    """{name: bytes}; commit=None reads current workspace; if app has app_tools/<name>, uses local override."""
    LOCAL.clear()
    out = {}
    for f in files:
        lp = os.path.join(app, "app_tools", f) if app and not commit else None
        if lp and os.path.isfile(lp):
            with open(lp, "rb") as fh: out[f] = fh.read()
            LOCAL.add(f); continue
        if commit:
            b = _git("show", "%s:tools/lib/%s" % (commit, f))
            if not b: raise SystemExit("commit %s 里没有 tools/lib/%s" % (commit, f))
            out[f] = b
        else:
            with open(os.path.join(LIB, f), "rb") as fh: out[f] = fh.read()
    return out


def _versions():
    v = {}
    try:
        sys.path.insert(0, LIB); import receipts as R, mech_base as MB
        v = {"readkit": sorted(R.COMPONENTS.get("readkit") or {})[-1], "read_stable": sorted(R.COMPONENTS.get("read_stable") or {})[-1],
             "mech_base": MB.MB_VERSION, "receipts": R.RECEIPTS_VERSION}
    except Exception as e: v = {"err": repr(e)[:120]}
    return v


def manifest(blobs, commit=None, dest=None):
    c = commit or head_commit()
    return {"skill": "montage-forge", "commit": c, "dirty": (False if commit else is_dirty()), "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "dest": dest, "files": {f: {"sha8": hashlib.sha256(b).hexdigest()[:8], "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)} for f, b in blobs.items()},
            "versions": _versions(), "local_overrides": sorted(f for f in blobs if f in LOCAL)}


def deploy_local(dest, commit=None, files=FILES, app=None):
    blobs = read_files(commit, files, app); os.makedirs(dest, exist_ok=True)
    for f, b in blobs.items():
        with open(os.path.join(dest, f), "wb") as fh: fh.write(b)
    m = manifest(blobs, commit, os.path.abspath(dest))
    with open(os.path.join(dest, "rk_manifest.json"), "w", encoding="utf-8") as fh: json.dump(m, fh, ensure_ascii=False, indent=1)
    return m


def _http(method, url, data=None, timeout=60):
    req = urllib.request.Request(url, data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, r.read()


def guest_path(guest_dir, name):
    sep = "\\" if ("\\" in guest_dir or ":" in guest_dir[:3]) else "/"
    return guest_dir.rstrip("\\/") + sep + name


def deploy_endpoint(endpoint, guest_dir, commit=None, push=False, files=FILES, http=_http, app=None):
    blobs = read_files(commit, files, app); base = endpoint.rstrip("/")
    m = manifest(blobs, commit, "%s %s" % (base, guest_dir))
    blobs["rk_manifest.json"] = json.dumps(m, ensure_ascii=False, indent=1).encode("utf-8")
    plan = [{"file": f, "path": guest_path(guest_dir, f), "url": base + "/put?path=" + urllib.parse.quote(guest_path(guest_dir, f)), "bytes": len(b)} for f, b in blobs.items()]
    if not push: return {"dry_run": True, "plan": plan, "manifest": m}
    res = []
    for p in plan:
        b = blobs[p["file"]]
        st, body = http("POST", p["url"], b)
        if st != 200: raise RuntimeError("put %s -> HTTP %s: %r" % (p["path"], st, body[:120]))
        st2, back = http("GET", base + "/get?path=" + urllib.parse.quote(p["path"]))
        ok = st2 == 200 and hashlib.sha256(back).hexdigest() == hashlib.sha256(b).hexdigest()
        res.append({"file": p["file"], "path": p["path"], "verified": ok})
        if not ok: raise RuntimeError("读回不一致:%s" % p["path"])
    return {"dry_run": False, "pushed": res, "manifest": m}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dest"); ap.add_argument("--endpoint"); ap.add_argument("--guest-dir", default="C:\\readkit")
    ap.add_argument("--commit", help="可选:取某个 commit 的版本(缺省最新)"); ap.add_argument("--app", help="app 目录:用 app_tools/ 下的本地覆盖")
    ap.add_argument("--push", action="store_true"); ap.add_argument("--manifest-only", action="store_true")
    ap.add_argument("--files", help="逗号分隔,只部署这些文件(缺省 = 读取库四件;可点名 %s)" % ",".join(OPTIONAL_FILES))
    a = ap.parse_args()
    files = FILES
    if a.files:
        files = tuple(x.strip() for x in a.files.split(",") if x.strip())
        bad = [f for f in files if f not in FILES + OPTIONAL_FILES]
        if bad: ap.error("不认识的文件 %s(可选 %s)" % (bad, ",".join(FILES + OPTIONAL_FILES)))
    if a.manifest_only: out = manifest(read_files(a.commit, files, app=a.app), a.commit)
    elif a.dest: out = deploy_local(a.dest, a.commit, files, app=a.app)
    elif a.endpoint: out = deploy_endpoint(a.endpoint, a.guest_dir, a.commit, a.push, files, app=a.app)
    else: ap.error("要 --dest / --endpoint / --manifest-only 之一")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__": main()
