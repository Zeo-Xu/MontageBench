#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, shutil, time

ROOT = "demos"
FINAL, ATTEMPTS, REJECTED, PRUNED = "final", "attempts", "rejected", "pruned"
SUBDIRS = (FINAL, ATTEMPTS, REJECTED, PRUNED)


def root(app): return os.path.join(app, ROOT)
def final_path(app, tid): return os.path.join(app, ROOT, FINAL, tid + ".mp4")
def legacy_path(app, tid): return os.path.join(app, ROOT, tid + ".mp4")
def pruned_path(app, tid): return os.path.join(app, ROOT, PRUNED, tid + ".mp4")


def _stamp(): return time.strftime("%Y%m%d_%H%M%S")


def attempt_path(app, tid, attempt=0, stamp=None):
    return os.path.join(app, ROOT, ATTEMPTS, tid, "%s_%s_a%d.mp4" % (tid, stamp or _stamp(), int(attempt)))


def rejected_path(app, tid, attempt=0, stamp=None):
    return os.path.join(app, ROOT, REJECTED, "%s_%s_a%d.mp4" % (tid, stamp or _stamp(), int(attempt)))


def ensure_dir(p):
    os.makedirs(os.path.dirname(p), exist_ok=True); return p


def rel(app, p): return os.path.relpath(p, app) if p else None


def find(app, tid):
    for p in (final_path(app, tid), legacy_path(app, tid)):
        if os.path.isfile(p): return p
    return None


def _link_or_copy(src, dst):
    ensure_dir(dst)
    tmp = dst + ".tmp_promote"
    if os.path.lexists(tmp): os.remove(tmp)
    try: os.link(src, tmp)
    except OSError: shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def promote(app, tid, src):
    if not src or not os.path.isfile(src): return None
    dst = final_path(app, tid)
    try:
        if os.path.exists(dst) and os.path.samefile(src, dst): return dst
    except OSError: pass
    _link_or_copy(src, dst); return dst


def promote_from_og(app, tid, og=None):
    if og is None:
        import json
        try:
            with open(os.path.join(app, "oracle_generation", tid + ".json"), encoding="utf-8") as f: og = json.load(f)
        except Exception: og = None
    v = (og or {}).get("video")
    if not v: return find(app, tid)
    src = v if os.path.isabs(v) else os.path.join(app, v)
    if os.path.abspath(src) in (os.path.abspath(final_path(app, tid)), os.path.abspath(legacy_path(app, tid))):
        return src if os.path.isfile(src) else None
    return promote(app, tid, src) or find(app, tid)


def reject(app, src, tid, attempt=0):
    if not src or not os.path.isfile(src): return None
    dst = ensure_dir(rejected_path(app, tid, attempt)); os.replace(src, dst); return dst


def prune_move(app, tid):
    src = find(app, tid)
    if not src: return None
    dst = ensure_dir(pruned_path(app, tid)); os.replace(src, dst); return src, dst


def final_ids(app):
    out = set()
    fd = os.path.join(app, ROOT, FINAL)
    if os.path.isdir(fd): out |= {f[:-4] for f in os.listdir(fd) if f.endswith(".mp4")}
    rd = root(app)
    if os.path.isdir(rd): out |= {f[:-4] for f in os.listdir(rd) if f.endswith(".mp4") and os.path.isfile(os.path.join(rd, f))}
    return out


def layout(app):
    if os.path.isdir(os.path.join(app, ROOT, FINAL)): return "split"
    rd = root(app)
    if os.path.isdir(rd) and any(f.endswith(".mp4") for f in os.listdir(rd)): return "legacy"
    return "empty"


def is_attempt(app, p):
    if not p: return False
    a = os.path.abspath(os.path.join(app, ROOT, ATTEMPTS)) + os.sep
    return os.path.abspath(p).startswith(a)


def same_file(a, b):
    try: return bool(a and b) and os.path.samefile(a, b)
    except OSError: return False


def export_flat(app, dst_dir, ids):
    done, miss = [], []
    os.makedirs(dst_dir, exist_ok=True)
    for tid in ids:
        src = find(app, tid)
        if not src: miss.append(tid); continue
        shutil.copy2(src, os.path.join(dst_dir, tid + ".mp4")); done.append(tid)
    return done, miss


def summary(app):
    out = {"layout": layout(app), "root_legacy": 0}
    rd = root(app)
    if os.path.isdir(rd): out["root_legacy"] = sum(1 for f in os.listdir(rd) if f.endswith(".mp4") and os.path.isfile(os.path.join(rd, f)))
    for sd in SUBDIRS:
        d = os.path.join(rd, sd); n = 0
        if os.path.isdir(d):
            for _r, _ds, fs in os.walk(d): n += sum(1 for f in fs if f.endswith(".mp4"))
        out[sd] = n
    return out


def _main(argv=None):
    import argparse, json
    ap = argparse.ArgumentParser(description="展示层录像目录:status / export")
    ap.add_argument("cmd", choices=["status", "export"]); ap.add_argument("--app", default=".")
    ap.add_argument("--out", default=None, help="export:冻结包的 demos/ 目录(平铺)")
    ap.add_argument("--ids", default=None, help="export:题号文件(一行一个)或逗号列表;缺省 = tasks/manifest.json 里的展示题(src=showcase)")
    a = ap.parse_args(argv); app = os.path.abspath(a.app)
    if a.cmd == "status":
        print(json.dumps(summary(app), ensure_ascii=False)); return 0
    if not a.out: print("export 要 --out <包>/demos"); return 2
    if a.ids:
        ids = [l.strip() for l in open(a.ids, encoding="utf-8") if l.strip()] if os.path.isfile(a.ids) else [x for x in a.ids.split(",") if x]
    else:
        try:
            man = json.load(open(os.path.join(app, "tasks", "manifest.json"), encoding="utf-8"))
            L = json.load(open(os.path.join(app, "tasks", "ledger.json"), encoding="utf-8")); L = L["tasks"] if isinstance(L, dict) else L
        except Exception as e:
            print("export:读不到 tasks/manifest.json / ledger.json:%r" % (e,)); return 2
        src = {t.get("id"): t.get("src") for t in L if isinstance(t, dict)}
        ids = [m["id"] for m in man.get("tasks") or [] if src.get(m.get("id")) == "showcase"]
    done, miss = export_flat(app, os.path.abspath(a.out), ids)
    print("export:%d 段平铺到 %s;没找到录像 %d 题%s" % (len(done), a.out, len(miss), (":" + ",".join(miss[:10])) if miss else ""))
    return 1 if miss else 0


if __name__ == "__main__":
    import sys
    sys.exit(_main())
