#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, json, os, re, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CH = ("ls", "ss", "idb", "fs", "dom", "net")
VERSION = "tracer/1.0"


def enabled(params):
    return bool((params or {}).get("trace"))


def norm_url_path(u):
    try:
        p = urllib.parse.urlsplit(u if "://" in u else "http://" + u)
        path = re.sub(r"/[0-9a-f]{8,}(?=/|$)", "/#", p.path); path = re.sub(r"/\d+(?=/|$)", "/#", path)
        qk = ",".join(sorted(k for k, _ in urllib.parse.parse_qsl(p.query, keep_blank_values=True)))
        return p.netloc + path + (("?" + qk) if qk else "")
    except Exception:
        return str(u)[:200]


def norm(e, root_dir=None):
    ch, key = e.get("ch"), str(e.get("key") or "")
    if ch in ("fs", "app"):
        k = key.lower().replace("\\", "/"); v = (root_dir or "").lower().replace("\\", "/")
        if v and k.startswith(v): k = k[len(v):]
        elif v and k.rstrip("/") == v.rstrip("/"): k = "/"
        else: k = "abs:" + k
        if ch == "fs" and e.get("kind") in ("meta", "list"): return ("fsmeta", k)
        return ("fs", k)
    if ch == "net": return ("net", key.split(" ", 1)[-1])
    return (ch, key)


def split_rw(events, root_dir=None, channels=None):
    W, R = set(), set()
    for e in events or []:
        if e.get("ch") in ("mark", "sys"): continue
        k = norm(e, root_dir)
        if channels and k[0] not in channels and not (k[0] == "fsmeta" and "fs" in channels): continue
        (W if e.get("rw") == "w" else R if e.get("rw") == "r" else set()).add(k)
    return W, R


class CrawlRW:

    def __init__(self, tracer, channels=DEFAULT_CH + ("ck",), keep_vals=False):
        self.t = tracer; self.channels = channels; self.keep_vals = keep_vals; self._from = 0

    def mark(self, label):
        self._from = self.t.mark(label) + 1

    def collect(self):
        ev = self.t.dump(self._from)
        W, R = split_rw(ev, getattr(self.t, "root_dir", None), self.channels)
        out = {"W": sorted(map(list, W)), "R": sorted(map(list, R)), "n": len(ev)}
        if ev: self.t.trim(ev[-1].get("seq", self._from) + 1)
        return out


def _cell_page(fn):
    import sys as _s
    lib = os.path.join(os.path.dirname(os.path.dirname(HERE)), "lib")
    if lib not in _s.path: _s.path.insert(0, lib)
    import units as U
    return U.cell_page(fn)


def rw_log(app, write=True):
    rd = os.path.join(app, "exploration", "runs"); log = collections.defaultdict(lambda: {"W": set(), "R": set(), "n": 0})
    if os.path.isdir(rd):
        for fn in sorted(os.listdir(rd)):
            if not fn.endswith(".jsonl"): continue
            page = _cell_page(fn)
            with open(os.path.join(rd, fn), encoding="utf-8") as f:
                for line in f:
                    try: r = json.loads(line)
                    except Exception: continue
                    rw = r.get("rw")
                    if not isinstance(rw, dict) or not r.get("ctrl"): continue
                    e = log[(page, r["ctrl"])]
                    e["W"] |= {tuple(x) for x in rw.get("W") or []}; e["R"] |= {tuple(x) for x in rw.get("R") or []}; e["n"] += 1
    if write and log:
        p = os.path.join(app, "exploration", "rw_log.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "ctrls": [{"page": k[0], "ctrl": k[1], "W": sorted(map(list, v["W"])), "R": sorted(map(list, v["R"])), "n": v["n"]}
                                 for k, v in sorted(log.items())]}, f, ensure_ascii=False, indent=0)
    return dict(log)


def load_rw_log(app):
    p = os.path.join(app, "exploration", "rw_log.json")
    if not os.path.exists(p): return {}
    with open(p, encoding="utf-8") as f: d = json.load(f)
    return {(c["page"], c["ctrl"]): {"W": {tuple(x) for x in c["W"]}, "R": {tuple(x) for x in c["R"]}, "n": c.get("n", 0)} for c in d.get("ctrls") or []}


def hubs(log, hub=0.6, rhub=0.8):
    Wu = [k for k, v in log.items() if v["W"]]; Ru = [k for k, v in log.items() if v["R"]]
    wc = collections.Counter(x for k in Wu for x in log[k]["W"]); rc = collections.Counter(x for k in Ru for x in log[k]["R"])
    H = {x for x, n in wc.items() if Wu and len(Wu) >= 3 and n >= hub * len(Wu)} | {x for x, n in rc.items() if Ru and len(Ru) >= 3 and n >= rhub * len(Ru)}
    H |= {x for x in set(wc) | set(rc) if x[0] == "dom" and re.search(r"\[\d+\]$", x[1])}
    return H


def trace_pairs(log, hub=0.6, rhub=0.8, channels=DEFAULT_CH):
    H = hubs(log, hub, rhub)
    by_key_r = collections.defaultdict(set)
    for k, v in log.items():
        for x in v["R"]:
            if x[0] in channels and x not in H: by_key_r[x].add(k)
    out = collections.defaultdict(set)
    for wk, v in log.items():
        for x in v["W"]:
            if x[0] not in channels or x in H: continue
            for rk in by_key_r.get(x, ()):
                if rk != wk: out[(wk, rk)].add(x)
    return [{"writer": list(w), "reader": list(r), "keys": sorted(map(list, ks))} for (w, r), ks in sorted(out.items())]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="边爬边记读写:汇总 / 配对")
    ap.add_argument("cmd", choices=("rw-log", "pairs")); ap.add_argument("--app", default=".")
    ap.add_argument("--hub", type=float, default=0.6); ap.add_argument("--rhub", type=float, default=0.8)
    a = ap.parse_args(argv)
    log = rw_log(a.app, write=(a.cmd == "rw-log"))
    if a.cmd == "rw-log":
        print("rw-log: %d 个控件有读写记录(写 %d / 读 %d)→ exploration/rw_log.json" % (
            len(log), sum(1 for v in log.values() if v["W"]), sum(1 for v in log.values() if v["R"]))); return 0
    ps = trace_pairs(log, a.hub, a.rhub)
    print(json.dumps({"pairs": len(ps), "hub_keys": len(hubs(log, a.hub, a.rhub)), "sample": ps[:5]}, ensure_ascii=False, indent=1)); return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
