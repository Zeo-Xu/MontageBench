#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, shutil, sys, time

VERSION = "sm_merge/1.0 "
POS = ("dep", "precondition")


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _jsonl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try: out.append(json.loads(line))
                    except Exception: pass
    return out


def froot(f):
    f = str(f).split(".")[0].split("/")[0]
    return f[:-3] if f.endswith("Str") else f


def _key():
    import deps_gate1b as G
    return G._key()


def _sm_reader(r):
    if not r: return None
    r = str(r)
    return r if (r.startswith("statemodel:") or "::" in r) else "statemodel:" + r


def plan(app, src, app_name=None, prefix=None, cands_path=None, verify=True, merge_no_dep=True):
    app = os.path.abspath(app); src = os.path.abspath(src)
    app_name = app_name or os.path.basename(app)
    rows = [r for r in _jsonl(cands_path or os.path.join(src, "candidates_trial.jsonl"))
            if (r.get("app") in (None, app_name)) and (not prefix or str(r.get("cid") or "").startswith(prefix))]
    ws_c = {c["cid"]: c for c in _jsonl(os.path.join(app, "deps", "candidates.jsonl")) if c.get("cid")}
    ws_v = ((_load(os.path.join(app, "deps", "verdicts.json"), {}) or {}).get("candidates")) or {}
    key = None; out = []
    import receipts as RC
    for r in rows:
        cid = r["cid"]
        rp = os.path.join(src, app_name, "sign_log", cid + ".json")
        rec = _load(rp)
        e = {"cid": cid, "hid": r.get("hid"), "types": r.get("types"), "writer": r.get("writer"), "reader_view": r.get("reader_view"),
             "target_fields": r.get("target_fields") or r.get("proj_fields"), "receipt": os.path.relpath(rp, src) if rec else None}
        if rec is None: e.update(act="skip", why="没有回执"); out.append(e); continue
        v = str(rec.get("verdict") or "")
        e["verdict"] = v; e["diff"] = rec.get("diff") or []
        if v not in POS + ("no_dep",): e.update(act="skip", why="回执结论 %s(出错的不并)" % (v or "空")); out.append(e); continue
        if v == "dep":
            hit = sorted({froot(f) for f in e["target_fields"] or []} & {froot(f) for f in e["diff"]})
            e["target_hit"] = hit
            if not hit: e.update(act="skip", why="%s 但假设的目标字段没变(diff %s)" % (v, e["diff"][:4])); out.append(e); continue
        if v == "no_dep" and not merge_no_dep: e.update(act="skip", why="no_dep(--no-dep-skip)"); out.append(e); continue
        if verify:
            try:
                key = key or _key()
                ok, why = RC.verify(rec, key, require=("components", "step_sig"))
            except Exception as ex:
                ok, why = False, "校验失败:%r" % ex
            if not ok: e.update(act="skip", why="回执签名无效:%s" % why); out.append(e); continue
        if cid in ws_c or cid in ws_v:
            same = (ws_v.get(cid) or {}).get("verdict") == v
            e.update(act="exists" if same else "skip", why="工作区已有同 cid(%s)" % ("结论相同,不重复并" if same else "结论不同:%s,不并" % (ws_v.get(cid) or {}).get("verdict")))
            out.append(e); continue
        tier = "probe" if (r.get("types") or ["a"])[0] == "e" else "direct"
        cand = {"cid": cid, "writer": r["writer"], "reader_view": r["reader_view"], "reader": _sm_reader(r.get("reader")), "proj_fields": r.get("proj_fields") or [],
                "distance": r.get("distance"), "sources": list(r.get("sources") or ["statemodel:%s" % t for t in r.get("types") or ["a"]]),
                "evidence": {"statemodel": dict(r.get("evidence") or {}, trial="external_sign", hid=r.get("hid"), target_fields=e["target_fields"])},
                "setup_steps": r.get("setup_steps") or [], "write_steps": r.get("write_steps") or [], "read_steps": r.get("read_steps") or [],
                "steps_todo": False, "statemodel_tier": tier, "sm_group": "trial:%s" % (r.get("hid") or cid), "target_fields": e["target_fields"]}
        e.update(act="merge", candidate=cand, baseline=rec.get("baseline_ref"), runs=rec.get("runs"))
        out.append(e)
    st = collections.Counter(x["act"] for x in out)
    return {"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "app": app, "src": src, "app_name": app_name, "rows": out,
            "counts": dict(st), "merge_by_verdict": dict(collections.Counter(x["verdict"] for x in out if x["act"] == "merge"))}


def apply(P):
    app, src = P["app"], P["src"]; dd = os.path.join(app, "deps")
    ts = time.strftime("%Y%m%d_%H%M%S")
    todo = [x for x in P["rows"] if x["act"] == "merge"]
    if not todo: return {"applied": 0}
    for fn in ("candidates.jsonl", "verdicts.json"):
        if os.path.exists(os.path.join(dd, fn)): shutil.copy2(os.path.join(dd, fn), os.path.join(dd, "%s.pre_smmerge_%s%s" % (fn.rsplit(".", 1)[0], ts, "." + fn.rsplit(".", 1)[1])))
    with open(os.path.join(dd, "candidates.jsonl"), "a", encoding="utf-8") as f:
        for x in todo: f.write(json.dumps(x["candidate"], ensure_ascii=False) + "\n")
    os.makedirs(os.path.join(dd, "sign_log"), exist_ok=True); os.makedirs(os.path.join(dd, "baselines"), exist_ok=True)
    copied_b = []
    for x in todo:
        shutil.copy2(os.path.join(src, x["receipt"]), os.path.join(dd, "sign_log", x["cid"] + ".json"))
        b = x.get("baseline")
        if b:
            sp = os.path.join(src, P["app_name"], b.replace("deps/", "", 1)); dp = os.path.join(app, b)
            if os.path.exists(sp) and not os.path.exists(dp): shutil.copy2(sp, dp); copied_b.append(b)
    vp = os.path.join(dd, "verdicts.json")
    V = _load(vp, {}) or {}
    V.setdefault("candidates", {}); V.setdefault("classes", {})
    for x in todo:
        V["candidates"][x["cid"]] = {"verdict": x["verdict"], "runs": x.get("runs") or 0, "receipts": ["deps/sign_log/%s.json" % x["cid"]], "class_id": None,
                                     "src": "sm_merge"}
    V.setdefault("_meta", {}).setdefault("sm_merge", []).append({"ts": P["ts"], "n": len(todo), "src": P["src"]})
    with open(vp, "w", encoding="utf-8") as f: json.dump(V, f, ensure_ascii=False, indent=1)
    log = dict(P, applied=len(todo), baselines_copied=copied_b, backup_suffix="pre_smmerge_" + ts)
    with open(os.path.join(dd, "sm_merge_%s.json" % ts), "w", encoding="utf-8") as f: json.dump(log, f, ensure_ascii=False, indent=1, default=str)
    return {"applied": len(todo), "baselines_copied": len(copied_b), "log": "deps/sm_merge_%s.json" % ts}


def render(P):
    L = ["sm_merge %s:%s ← %s(%s)" % ("计划" if not P.get("applied") else "已并入", P["app"], P["src"], P["app_name"]),
         "  合计 %d 条:%s;并入的结论 %s" % (len(P["rows"]), json.dumps(P["counts"], ensure_ascii=False), json.dumps(P["merge_by_verdict"], ensure_ascii=False))]
    for x in P["rows"]:
        L.append("  %-8s %-10s %-34s → %-34s %-13s %s" % (x["act"], x["cid"], str(x.get("writer"))[:34], str(x.get("reader_view"))[:34], x.get("verdict") or "-",
                                                     x.get("why") or ("目标字段 %s" % x.get("target_hit") if x.get("target_hit") else "")))
    L.append("  下一步(工作区会话执行):montage-forge deps classes → montage-forge deps factorize → montage-forge deps graph → montage-forge gates gate1b")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="外部试签的状态模型候选 + 回执并入工作区(缺省 dry-run)")
    ap.add_argument("--app", required=True); ap.add_argument("--src", required=True)
    ap.add_argument("--app-name"); ap.add_argument("--prefix"); ap.add_argument("--cands")
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--out", help="dry-run 报告写到这个目录(缺省只打印)")
    ap.add_argument("--no-verify", action="store_true", help="不校验回执签名(只给离线测试用)"); ap.add_argument("--no-dep-skip", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    P = plan(a.app, a.src, a.app_name, a.prefix, a.cands, verify=not a.no_verify, merge_no_dep=not a.no_dep_skip)
    if a.apply:
        r = apply(P); P.update(r)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "sm_merge_plan.json"), "w", encoding="utf-8") as f: json.dump(P, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(P, ensure_ascii=False, indent=1, default=str) if a.json else render(P))
    return 0


if __name__ == "__main__":
    sys.exit(main())
