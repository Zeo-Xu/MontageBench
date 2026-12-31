#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gate_pass.py — HMAC-signed stage gate pass writer and verifier."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, hashlib, hmac, inspect, json, os, subprocess, sys, time

GATES_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(os.path.dirname(GATES_DIR))
STAGE_WRITERS = {1: "explore_gate1.py", "1b": "deps_gate1b.py", 2: ("showcase_gate2.py", "check_done_deps.py"), 3: "record_verify.py"}
STAGE_INPUTS = {
    1: ["exploration/saturation.json", "exploration/cells_a3.json", "exploration/controls.json", "exploration/gaps_F.json"],
    "1b": ["deps/candidates.jsonl", "deps/np_removed.jsonl", "deps/classes.json", "deps/verdicts.json", "deps/dep_graph.json",
           "deps/patterns_check.json", "deps/gaps_D.json"],
    2: ["exploration/hypotheses.jsonl", "exploration/dependency_inventory.jsonl", "tasks/ledger.json"],
    3: ["tasks/ledger.json#showcase", "tasks/manifest.json"],
}
WRITER_INPUTS = {
    "showcase_gate2.py": ["exploration/gaps_F.json", "deps/gaps_D.json", "logs/showcase/gaps.json", "tasks/ledger.json#showcase"],
    "check_done_deps.py": ["tasks/ledger.json"],
}
SHOWCASE_SRC = "showcase"


def is_virtual(rel):
    return "#" in str(rel)


def subset_sha(app, rel):
    path, _, sel = str(rel).partition("#")
    fp = os.path.join(app, path)
    if not os.path.exists(fp):
        return None, 0
    try:
        L = json.load(open(fp, encoding="utf-8"))
    except Exception:
        return None, 0
    L = L.get("tasks") if isinstance(L, dict) else L
    T = sorted((t for t in L or [] if isinstance(t, dict) and t.get("src") == sel), key=lambda t: str(t.get("id")))
    body = json.dumps(T, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(body).hexdigest(), len(T)


def input_sha(app, rel):
    if is_virtual(rel):
        return subset_sha(app, rel)[0]
    fp = os.path.join(app, rel)
    return sha(fp) if os.path.exists(fp) else None


def writers(n):
    w = STAGE_WRITERS.get(norm_stage(n))
    return (w,) if isinstance(w, str) else tuple(w or ())


def inputs_for(n, writer):
    return WRITER_INPUTS.get(writer) or STAGE_INPUTS[norm_stage(n)]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_CANON_SKILL = os.path.realpath(os.environ.get("MONTAGE_FORGE_ROOT") or SKILL_ROOT)
CANON_GATES = os.path.join(_CANON_SKILL, "tools", "gates")


def _secret():
    # Key = random seed ^ realpath(canonical gates dir): copying gates/ elsewhere invalidates forged passes.
    here = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    try:
        import forge_paths as _FP
        here = _FP.canonical_dir(here)
    except ImportError:
        pass
    canon = os.path.realpath(os.path.join(os.path.realpath(os.environ.get("MONTAGE_FORGE_ROOT") or SKILL_ROOT), "tools", "gates"))
    if here != canon:
        print("[gates] 本脚本不在权威目录 %s(当前 %s) — 拒绝签名/校验" % (canon, here))
        sys.exit(2)
    p = os.path.join(here, ".gate_secret")
    if not os.path.exists(p):
        with open(p, "wb") as f:
            f.write(os.urandom(32))
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    return hashlib.sha256(open(p, "rb").read() + here.encode()).digest()


def _nonce(writer_sha, inputs, ts):
    msg = json.dumps({"w": writer_sha, "i": inputs, "t": ts}, sort_keys=True).encode()
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()


def norm_stage(n):
    return int(n) if str(n).isdigit() else str(n)


def pass_path(app, n):
    return os.path.join(app, "gate_pass_%s.json" % norm_stage(n))


def write_pass(n, app, result, extra=None):
    n = norm_stage(n)
    caller = inspect.stack()[1].filename
    caller_abs = os.path.abspath(caller)
    hit = [w for w in writers(n) if os.path.realpath(caller_abs) == os.path.realpath(os.path.join(GATES_DIR, w))]
    if not hit:
        print("[gate_pass] 拒绝写 pass: 调用者 %s 不是阶段 %s 的合法门脚本 %s" % (caller_abs, n, [os.path.join(GATES_DIR, w) for w in writers(n)]))
        sys.exit(2)
    writer_sha = sha(caller_abs)
    rec = {
        "stage": n, "result": result, "ts": time.time(), "writer": hit[0], "writer_sha256": writer_sha,
        "gate_pass_sha256": sha(__file__), "inputs": {}, "extra": extra or {},
    }
    try:
        import forge_paths as _FP
        rec["skill_tag"] = _FP.skill_tag(SKILL_ROOT)
    except Exception:
        rec["skill_tag"] = None
    for rel in inputs_for(n, hit[0]):
        p = os.path.join(app, rel.partition("#")[0])
        if not os.path.exists(p):
            print("[gate_pass] 输入产物不存在，不能写 pass:", p)
            sys.exit(2)
        if is_virtual(rel):
            h_, k_ = subset_sha(app, rel)
            rec["inputs"][rel] = {"sha256": h_, "mtime": os.path.getmtime(p), "virtual": True, "n_tasks": k_}
        else:
            rec["inputs"][rel] = {"sha256": sha(p), "mtime": os.path.getmtime(p)}
    if result != "PASS":
        rec["ts"] = 0
    rec["nonce"] = _nonce(writer_sha, {k: v["sha256"] for k, v in rec["inputs"].items()}, rec["ts"])
    with open(pass_path(app, n), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
    print("[gate_pass] wrote", pass_path(app, n), "result=", result)


def _git_sha(commit, rel):
    try:
        p = subprocess.run(["git", "-C", SKILL_ROOT, "show", "%s:%s" % (commit, rel)], capture_output=True, timeout=20)
        return hashlib.sha256(p.stdout).hexdigest() if p.returncode == 0 else None
    except Exception:
        return None


def pin_of(app):
    try:
        import gate_approvals as GA
        e = (GA.load(app) or {}).get("gate_pin")
        if isinstance(e, dict) and e.get("commit") and GA.decision_ok(e)[0]:
            return e
    except Exception:
        pass
    return None


def accepted_shas(app, fname):
    cur = os.path.join(GATES_DIR, fname)
    ok = {sha(cur)} if os.path.exists(cur) else set()
    pin = pin_of(app)
    if pin:
        x = _git_sha(pin["commit"], "tools/gates/" + fname)
        if x:
            ok.add(x)
        w = (pin.get("writers") or {}).get(fname)
        if w:
            ok.add(w)
    return ok, pin


def verify(n, app):
    n = norm_stage(n)
    p = pass_path(app, n)
    if not os.path.exists(p):
        return False, "gate_pass_%s.json 不存在 — 阶段 %s 未过门" % (n, n)
    try:
        rec = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        return False, "gate_pass_%s.json 不可解析: %s" % (n, e)
    if rec.get("result") != "PASS":
        return False, "gate_pass_%s result=%s ≠ PASS" % (n, rec.get("result"))
    w = rec.get("writer")
    wp = os.path.join(GATES_DIR, w or "")
    if w not in writers(n) or not os.path.exists(wp):
        return False, "pass 的 writer=%r 不是阶段 %s 的合法门脚本" % (w, n)
    okw, pin = accepted_shas(app, w)
    if rec.get("writer_sha256") not in okw:
        return False, "门脚本 %s 在写 pass 后被修改(sha256 不符%s) — 恢复门脚本后重新过门，或登记 gate_pin 钉版本" % (
            w, "；gate_pin %s 也不符" % pin["commit"] if pin else "")
    if rec.get("gate_pass_sha256") not in accepted_shas(app, "gate_pass.py")[0]:
        return False, "gate_pass.py 自身被修改 — 全部 pass 失效"
    inputs_sha = {}
    for rel, meta in rec.get("inputs", {}).items():
        fp = os.path.join(app, rel.partition("#")[0])
        if not os.path.exists(fp):
            return False, "输入产物已消失: %s" % rel
        cur = input_sha(app, rel)
        inputs_sha[rel] = cur
        if cur != meta["sha256"]:
            return False, "输入产物 %s 在过门后被修改(sha256 不符) — 必须重跑阶段 %s 门脚本" % (rel, n)
        if not is_virtual(rel) and os.path.getmtime(fp) > rec["ts"] + 1e-6:
            return False, "输入产物 %s mtime 晚于 pass — 拒绝" % rel
    want = set(inputs_for(n, w))
    if set(inputs_sha) != want:
        return False, "pass 记录的输入集合与阶段 %s(writer %s)要求不符" % (n, w)
    if rec.get("nonce") != _nonce(rec.get("writer_sha256"), inputs_sha, rec["ts"]):
        return False, "pass nonce 校验失败(手写/篡改/从别处复制的 pass)"
    how = "" if rec.get("writer_sha256") == sha(wp) else (";按 gate_pin %s 核对门脚本" % pin["commit"] if pin else "")
    if any(is_virtual(r) for r in inputs_sha):
        how += ";展示题子集绑定"
    return True, "gate_pass_%s OK (writer=%s, %d 个输入哈希匹配%s)" % (n, w, len(inputs_sha), how)


def require(n, app="."):
    ok, msg = verify(n, app)
    print("[gate_pass]", msg)
    if not ok:
        sys.exit(2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", required=True, help="1 / 1b / 2 / 3")
    ap.add_argument("--app", default=".")
    a = ap.parse_args()
    ok, msg = verify(a.verify, a.app)
    print("[gate_pass]", msg)
    sys.exit(0 if ok else 2)
