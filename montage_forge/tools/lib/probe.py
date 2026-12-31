#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, hashlib, hmac, importlib, json, os, sys, time

GATES_DIR = os.path.dirname(os.path.abspath(__file__))
TRIED_METHODS = {"api_call", "dom_query", "diff_snapshot", "keyboard_probe", "menu_probe", "file_probe"}

SKILL_ROOT = os.path.dirname(os.path.dirname(GATES_DIR))
_CANON_SKILL = os.path.realpath(os.environ.get("MONTAGE_FORGE_ROOT") or SKILL_ROOT)
CANON_GATES = os.path.join(_CANON_SKILL, "tools", "lib")          # Canonical lib dir (.gate_secret generated on first run, gitignored)
def _secret():
    # Key = random seed ^ realpath(canonical lib dir): copying probe.py elsewhere invalidates forged receipts.
    here = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    try:
        import forge_paths as _FP
        here = _FP.canonical_dir(here)
    except ImportError:
        pass
    canon = os.path.realpath(os.path.join(os.path.realpath(os.environ.get("MONTAGE_FORGE_ROOT") or SKILL_ROOT), "tools", "lib"))
    if here != canon:
        print("[gates] 本脚本不在权威目录 %s(当前 %s)— 拒绝签名/校验" % (canon, here)); sys.exit(2)
    p = os.path.join(here, ".gate_secret")
    if not os.path.exists(p):
        with open(p, "wb") as f: f.write(os.urandom(32))
        try: os.chmod(p, 0o600)
        except OSError: pass
    return hashlib.sha256(open(p, "rb").read() + here.encode()).digest()

def sha_file(p):
    h = hashlib.sha256(); h.update(open(p, "rb").read()); return h.hexdigest()

def sign(rec):
    body = json.dumps({k: v for k, v in rec.items() if k != "sig"}, sort_keys=True, ensure_ascii=False).encode()
    return hmac.new(_secret(), body, hashlib.sha256).hexdigest()

def verify_receipt(rec):
    if not isinstance(rec, dict) or "sig" not in rec: return False, "无签名"
    if rec.get("probe_sha256") != sha_file(__file__): return False, "probe.py sha 不符(回执由旧/改过的 probe 产出)"
    if sign(rec) != rec["sig"]: return False, "签名不符(手写/篡改)"
    return True, "ok"

def _flat(d, pre=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items(): out.update(_flat(v, pre + "/" + str(k) if pre else str(k)))
    elif isinstance(d, list):
        for i, v in enumerate(d): out.update(_flat(v, pre + "/" + str(i)))
    else: out[pre] = d
    return out

def diff(s1, s2):
    a, b = _flat(s1), _flat(s2)
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))

def load_mech(spec, endpoint, app):
    sys.path.insert(0, app)
    mod, cls = spec.split(":"); m = importlib.import_module(mod); return getattr(m, cls)(endpoint)

def run_ops(mech, ops):
    for o in ops: mech.do(o["op"], o.get("args") or {})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="."); ap.add_argument("--hyp", required=True); ap.add_argument("--mech", required=True)
    ap.add_argument("--endpoint", required=True); ap.add_argument("--drive-a", default="[]"); ap.add_argument("--mutate-b", default="[]")
    ap.add_argument("--kind", choices=["verified", "deferred"], default="verified"); ap.add_argument("--tried", default="[]")
    a = ap.parse_args()
    mech = load_mech(a.mech, a.endpoint, a.app)
    rec = {"hyp_id": a.hyp, "kind": a.kind, "mech_class": a.mech, "endpoint": a.endpoint, "ts": time.time(),
           "probe_sha256": sha_file(__file__), "drive_a": json.loads(a.drive_a), "mutate_b": json.loads(a.mutate_b)}
    if a.kind == "verified":
        mech.reset(); run_ops(mech, rec["drive_a"]); s1 = mech.snapshot()
        run_ops(mech, rec["mutate_b"]); s2 = mech.snapshot()
        ch = diff(s1, s2)
        rec.update({"s1": s1, "s2": s2, "changed_fields": ch})
        direct_vals = {json.dumps(v, ensure_ascii=False) for o in rec["mutate_b"] for v in (o.get("args") or {}).values()}
        flat2 = _flat(s2)
        VOLATILE = ("menus", "modals", "title", "todayStr", "ts", "_")
        indirect = [k for k in ch if json.dumps(flat2.get(k), ensure_ascii=False) not in direct_vals and not k.split("/")[0].startswith(VOLATILE)]
        rec["indirect_changed"] = indirect
        rec["verdict"] = "verified" if (ch and indirect) else "no-propagation"
    else:
        tried = json.loads(a.tried); out = []
        for t in tried:
            m = t.get("method")
            if m not in TRIED_METHODS: print("[probe] tried.method 必须来自", sorted(TRIED_METHODS)); sys.exit(2)
            res = None
            try:
                if m == "api_call": res = mech.eval(t["expr"])
                elif m == "dom_query": res = mech.query(t["selector"])
                elif m == "diff_snapshot":
                    mech.reset(); run_ops(mech, t.get("ops", [])); x = mech.snapshot(); run_ops(mech, t.get("ops2", [])); res = diff(x, mech.snapshot())
                elif m == "keyboard_probe": mech.do("hotkey", {"keys": t["keys"]}); res = mech.snapshot()
                elif m == "menu_probe": res = mech.menu(t.get("path"))
                elif m == "file_probe": res = mech.files(t.get("glob"))
            except Exception as e: res = "EXC:" + repr(e)[:200]
            out.append({"method": m, "spec": {k: v for k, v in t.items() if k != "method"}, "observed": res})
        rec["tried"] = out; rec["verdict"] = "deferred" if len(out) >= 3 else "insufficient-tried"
    rec["sig"] = sign(rec)
    d = os.path.join(a.app, "exploration", "probe_log"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, a.hyp + ".json"); json.dump(rec, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[probe]", a.hyp, "verdict=", rec["verdict"], "changed=", rec.get("changed_fields", [])[:8], "→", p)

if __name__ == "__main__": main()
