#!/usr/bin/env python3
"""overrides.py — Shared-tool local override registry and bundle provenance stamping."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
MANIFEST = os.path.join(HERE, "tool_classes.json")
APP_TOOLS = "app_tools"
EXT_DIR = "ext"
LOG_REL = os.path.join("logs", "local_overrides.json")
JUDGE_GROUPS = ("judge", "score", "units", "readkit")

EXIT_OK, EXIT_BLOCK = 0, 3


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def sha256_file(path, n=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    d = h.hexdigest()
    return d[:n] if n else d


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jdump(obj, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def skill_tag(root=SKILL_ROOT):
    try:
        import forge_paths as FP
        return FP.skill_tag(root)
    except Exception:
        return None


def skill_commit(root=SKILL_ROOT):
    try:
        out = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        c = out.stdout.strip()
        if out.returncode == 0 and c:
            dirty = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True, timeout=10).stdout.strip()
            return c + ("+dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        pass
    ver_file = os.path.join(root, "tools", "idloc", "VERSION")
    if os.path.isfile(ver_file):
        return "release-v" + open(ver_file, encoding="utf-8").read().strip()
    return "release"


def load_manifest(path=MANIFEST):
    m = jload(path)
    if not m or "tools" not in m:
        raise SystemExit("tool_classes.json 读不到或格式不对: %s" % path)
    return m


def shared_path(entry, manifest, skill_root=SKILL_ROOT):
    roots = dict(manifest.get("roots") or {})
    roots["$TOOLS"] = os.path.join(skill_root, "tools")
    src = entry["src"]
    for k, v in roots.items():
        if src.startswith(k + "/"):
            return os.path.join(v, src[len(k) + 1:])
    return src if os.path.isabs(src) else os.path.join(skill_root, "tools", src)


def resolve(name, app=None, manifest=None):
    manifest = manifest or load_manifest()
    if app:
        p = os.path.join(app, APP_TOOLS, name)
        if os.path.isfile(p):
            return p, True
    e = manifest["tools"].get(name)
    if not e:
        raise KeyError("未登记的共享工具: %s" % name)
    return shared_path(e, manifest), False


def approvals_dir():
    return os.environ.get("MONTAGE_OVERRIDE_APPROVALS") or ""


def approvals_path(app):
    ext = approvals_dir()
    if ext:
        return os.path.join(ext, os.path.basename(os.path.abspath(app).rstrip("/")) + ".json")
    return os.path.join(os.path.abspath(app), "logs", "override_approvals.json")


def _approved(app):
    return jload(approvals_path(app), {}) or {}


def scan(app, manifest=None, skill_root=SKILL_ROOT, write=True):
    manifest = manifest or load_manifest()
    app = os.path.abspath(app)
    prev = jload(os.path.join(app, LOG_REL), {}) or {}
    prev_items = {x["name"]: x for x in prev.get("overrides", [])}
    approved = _approved(app)
    tdir = os.path.join(app, APP_TOOLS)
    overrides, unregistered, ext = [], [], []
    if os.path.isdir(tdir):
        for dirpath, dirnames, files in os.walk(tdir):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            rel_dir = os.path.relpath(dirpath, tdir)
            for fn in sorted(files):
                if fn.endswith((".pyc", ".bak")) or fn.startswith("."):
                    continue
                lp = os.path.join(dirpath, fn)
                rel = os.path.normpath(os.path.join(rel_dir, fn))
                lsha = sha256_file(lp)
                if rel_dir.split(os.sep)[0] == EXT_DIR:
                    ext.append({"path": rel, "local_sha": lsha[:12]})
                    continue
                key = fn if rel_dir == "." else rel
                e = manifest["tools"].get(key)
                if not e:
                    unregistered.append({"path": rel, "local_sha": lsha[:12]})
                    continue
                sp = shared_path(e, manifest, skill_root)
                ssha = sha256_file(sp) if os.path.isfile(sp) else None
                ap = approved.get(key) or {}
                ok = bool(ap) and ap.get("local_sha") == lsha
                old = prev_items.get(key) or {}
                overrides.append({
                    "name": key, "class": e["class"], "group": e.get("group"),
                    "local_path": os.path.join(APP_TOOLS, rel), "local_sha": lsha[:12],
                    "shared_path": sp, "shared_sha": ssha[:12] if ssha else None,
                    "same_as_shared": ssha == lsha,
                    "approved": ok if e["class"] == "must" else None,
                    "approval": ap if ok else None,
                    "first_seen": old.get("first_seen") if old.get("local_sha") == lsha[:12] else now(),
                    "last_seen": now(),
                })
    must = [o for o in overrides if o["class"] == "must" and not o["same_as_shared"]]
    ref = [o for o in overrides if o["class"] == "ref" and not o["same_as_shared"]]
    rep = {
        "kind": "local_overrides", "version": 1, "ts": now(), "app": app,
        "skill_commit": skill_commit(skill_root), "skill_tag": skill_tag(skill_root), "approvals": approvals_path(app),
        "manifest_sha": sha256_file(manifest.get("_path", MANIFEST), 12) if os.path.isfile(manifest.get("_path", MANIFEST)) else None,
        "overrides": overrides, "unregistered": unregistered, "ext": ext,
        "summary": {
            "must_local": len(must),
            "must_unapproved": sum(1 for o in must if not o["approved"]),
            "ref_local": len(ref),
            "unregistered": len(unregistered),
            "ext": len(ext),
        },
    }
    if write:
        jdump(rep, os.path.join(app, LOG_REL))
    return rep


def banner(rep):
    s = rep["summary"]
    line = "必须用类有 %d 处本地修改(未经人工复核批准 %d)" % (s["must_local"], s["must_unapproved"])
    line += ";参考类本地修改 %d、未登记 %d、扩展 %d" % (s["ref_local"], s["unregistered"], s["ext"])
    if s["must_unapproved"]:
        names = [o["name"] for o in rep["overrides"] if o["class"] == "must" and not o["same_as_shared"] and not o["approved"]]
        line += " —— 未批准:" + "、".join(names)
    return line


def preflight_issues(rep):
    return [{"check": "local_override_must", "name": o["name"], "local_sha": o["local_sha"], "shared_sha": o["shared_sha"],
             "why": "必须用类工具有本地修改且未经人工复核批准"}
            for o in rep["overrides"] if o["class"] == "must" and not o["same_as_shared"] and not o["approved"]]


def approve(app, name, by, reason):
    lp = os.path.join(app, APP_TOOLS, name)
    if not os.path.isfile(lp):
        raise SystemExit("没有本地覆盖文件: %s" % lp)
    if not reason or len(reason) < 8:
        raise SystemExit("--reason 至少 8 个字")
    path = approvals_path(app)
    d = _approved(app)
    d[name] = {"local_sha": sha256_file(lp), "by": by, "reason": reason, "ts": now()}
    jdump(d, path)
    return d[name]


def judge_stamp(manifest=None, skill_root=SKILL_ROOT, app=None):
    manifest = manifest or load_manifest()
    files = {}
    for n, e in sorted(manifest["tools"].items()):
        if e["class"] != "must" or e.get("group") not in JUDGE_GROUPS:
            continue
        p, local = resolve(n, app, manifest)
        files[n] = {"sha": sha256_file(p)[:12] if os.path.isfile(p) else None, "path": p, "local": local}
    return {"kind": "judge_version", "ts": now(), "skill_commit": skill_commit(skill_root), "skill_tag": skill_tag(skill_root), "files": files}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["scan", "check", "banner", "approve", "stamp"])
    ap.add_argument("--app")
    ap.add_argument("--name")
    ap.add_argument("--by")
    ap.add_argument("--reason")
    ap.add_argument("--out")
    ap.add_argument("--manifest", default=MANIFEST)
    a = ap.parse_args(argv)
    m = load_manifest(a.manifest)
    m["_path"] = a.manifest
    if a.cmd == "stamp":
        st = judge_stamp(m, app=a.app)
        if a.out:
            jdump(st, a.out)
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return EXIT_OK
    if not a.app:
        ap.error("--app 必填")
    if a.cmd == "approve":
        if not (a.name and a.by):
            ap.error("approve 需要 --name --by --reason")
        print(json.dumps(approve(a.app, a.name, a.by, a.reason), ensure_ascii=False))
        return EXIT_OK
    if a.cmd == "banner":
        rep = jload(os.path.join(a.app, LOG_REL)) or scan(a.app, m)
        print(banner(rep))
        return EXIT_OK
    rep = scan(a.app, m)
    print(banner(rep))
    if a.cmd == "check" and preflight_issues(rep):
        return EXIT_BLOCK
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
