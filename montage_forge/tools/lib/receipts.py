#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""receipts.py — HMAC-signed real-machine probe and signing receipt utilities."""
import hashlib, hmac, json, os, sys, time

RECEIPTS_VERSION = "1.0"
_SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _skill_tag():
    try:
        import forge_paths as FP
        return FP.skill_tag(_SKILL_ROOT)
    except Exception:
        return None


COMPONENTS = {
    "receipts": {"1.0": "accepted"},
    "mech_base": {"1.0": "accepted"},
    "probe": {"1.0": "accepted"},
    "probe_dep": {"1.0": "accepted"},
    "read_stable": {"1.0": "accepted"},
    "readkit": {"1.0": "accepted"},
    "ctl_probe": {"1.0": "accepted"},
}


def secret_key(secret_path, canon_dir):
    with open(secret_path, "rb") as f:
        raw = f.read()
    return hashlib.sha256(raw + os.path.realpath(canon_dir).encode()).digest()


def _body(rec):
    return json.dumps({k: v for k, v in rec.items() if k != "sig"}, sort_keys=True, ensure_ascii=False, default=str).encode()


def sign(rec, key):
    rec["sig"] = hmac.new(key, _body(rec), hashlib.sha256).hexdigest()
    return rec


def sha8_file(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:8]
    except OSError:
        return None


def _clean(v):
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0])) if not str(k).startswith("_")}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v


def norm_steps(steps):
    return [{"op": (s or {}).get("op"), "args": _clean((s or {}).get("args") or {})} for s in steps or []]


def step_sig(steps):
    return "ss1:" + hashlib.sha256(json.dumps(norm_steps(steps), sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:32]


def state_digest(state):
    if state is None:
        return None
    return "st:" + hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def step_records(steps, states=None, op_errors=None, times=None):
    err = {e.get("i"): e.get("err") for e in op_errors or [] if isinstance(e, dict)}
    out = []
    for i, s in enumerate(norm_steps(steps)):
        st = states[i + 1] if states and i + 1 < len(states) else None
        out.append({
            "i": i, "op": s["op"], "args": s["args"], "ok": i not in err, "err": err.get(i),
            "t": (times[i] if times and i < len(times) else None),
            "state_ref": state_digest(st),
            "nv": (st or {}).get("_nv") if isinstance(st, dict) else None,
        })
    return out


def stamp(rec, key, *, mech=None, steps=None, states=None, op_errors=None, times=None, fields=None, components=None, tool_files=None,
          setup_template=None, baseline_ref=None):
    cls = mech if isinstance(mech, type) else (type(mech) if mech is not None else None)
    if cls is not None and hasattr(cls, "driver_sig"):
        rec["driver_sig"] = cls.driver_sig(fields=fields)
        inst = mech if not isinstance(mech, type) else None
        if inst is not None and hasattr(inst, "field_reads"):
            rec["field_reads"] = inst.field_reads(fields)
        else:
            rd = {}
            for f, vs in (cls.FIELD_READERS or {}).items():
                if fields is not None and f not in fields:
                    continue
                live = [v for v in vs if isinstance(v, dict) and not v.get("retired")] or [v for v in vs if isinstance(v, dict)]
                if live:
                    rd[f] = max(v.get("v", 0) for v in live)
            rec["field_reads"] = rd
        comps = {"mech_base": getattr(sys.modules.get(cls.__mro__[-2].__module__), "MB_VERSION", None)}
    else:
        comps = {}
    if steps is not None:
        rec["step_sig"] = step_sig(steps)
        rec["steps"] = step_records(steps, states, op_errors, times)
    comps.update({"receipts": RECEIPTS_VERSION})
    comps.update(components or {})
    rec["components"] = {k: v for k, v in comps.items() if v is not None}
    if tool_files:
        rec["tool_sha"] = {k: sha8_file(p) for k, p in tool_files.items()}
    if setup_template is not None:
        rec["setup_template"] = setup_template
    if baseline_ref is not None:
        rec["baseline_ref"] = baseline_ref
    rec.setdefault("skill_tag", _skill_tag())
    rec.setdefault("ts", time.time())
    return sign(rec, key)


def verify(rec, key, registry=None, require=("driver_sig", "step_sig", "field_reads", "components")):
    reg = registry if registry is not None else COMPONENTS
    if not isinstance(rec, dict) or "sig" not in rec:
        return False, "无签名"
    if not hmac.compare_digest(hmac.new(key, _body(rec), hashlib.sha256).hexdigest(), str(rec["sig"])):
        return False, "签名不符(手写 / 篡改 / 换了密钥)"
    miss = [k for k in require if k not in rec]
    if miss:
        return False, "缺签名字段 %s" % miss
    for comp, ver in (rec.get("components") or {}).items():
        st = (reg.get(comp) or {}).get(str(ver))
        if st is None:
            return False, "组件 %s 版本 %s 不在登记表(先在 receipts.COMPONENTS 追加)" % (comp, ver)
        if st == "revoked":
            return False, "组件 %s 版本 %s 已 revoked(语义变化，需重签)" % (comp, ver)
    return True, "ok"


def stale(rec, mech):
    cls = mech if isinstance(mech, type) else type(mech)
    fields = list((rec.get("field_reads") or {}).keys())
    now = cls.driver_sig(fields=fields)
    if rec.get("driver_sig") == now:
        return False, "driver_sig 未变"
    return True, "driver_sig %s → %s(字段 %s)" % (rec.get("driver_sig"), now, fields[:6])


def stale_receipts(recs, mech):
    return sorted(k for k, r in (recs or {}).items() if stale(r, mech)[0])


def fields_versions(fields_json):
    out = {}
    for f, ent in ((fields_json or {}).get("fields") or {}).items():
        for v in (ent or {}).get("versions") or []:
            if isinstance(v, dict) and isinstance(v.get("v"), int):
                out.setdefault(f, {})[v["v"]] = v
    return out


def check_against_fields(rec, fields_json, mech=None):
    out = []
    fv = fields_versions(fields_json)
    src = (mech if isinstance(mech, type) else type(mech)).reader_sources() if mech is not None else {}
    for f, v in (rec.get("field_reads") or {}).items():
        if f not in fv:
            out.append(("block", "unknown_field", "字段 %s 未在 fields.json fields 里登记" % f))
            continue
        ent = fv[f].get(v)
        if ent is None:
            out.append(("block", "unknown_version", "字段 %s 读法版本 %s 未在 fields.json 登记" % (f, v)))
            continue
        if ent.get("retired"):
            out.append(("warn", "retired_version", "字段 %s 读法 v%s 已 retired" % (f, v)))
        if src and ent.get("src_sha") and (src.get(f) or {}).get(v) and src[f][v] != ent["src_sha"]:
            out.append(("block", "reader_modified_in_place", "字段 %s 读法 v%s 源码 hash 与 fields.json 不符(读法只增不改: 改读法要新增版本)" % (f, v)))
    oc = (fields_json or {}).get("op_controls")
    if isinstance(oc, dict):
        for s in rec.get("steps") or []:
            if s.get("op") and s["op"] not in oc:
                out.append(("warn", "op_not_in_op_controls", "op %s 不在 fields.json op_controls" % s["op"]))
                break
    return out


def register_readers(fields_json, mech, ts=None):
    cls = mech if isinstance(mech, type) else type(mech)
    fj = fields_json if isinstance(fields_json, dict) else {}
    F = fj.setdefault("fields", {})
    issues = []
    src = cls.reader_sources()
    for f, vs in (cls.FIELD_READERS or {}).items():
        ent = F.setdefault(f, {"versions": []})
        have = {v.get("v"): v for v in ent.get("versions") or [] if isinstance(v, dict)}
        for v in vs:
            sh = (src.get(f) or {}).get(v["v"])
            if v["v"] in have:
                if have[v["v"]].get("src_sha") and sh and have[v["v"]]["src_sha"] != sh:
                    issues.append(("block", "reader_modified_in_place", "字段 %s v%d: 读法 %s 源码与 fields.json 登记不符" % (f, v["v"], v.get("reader"))))
                elif v.get("retired") and not have[v["v"]].get("retired"):
                    have[v["v"]]["retired"] = True
                continue
            ent["versions"].append({
                "v": v["v"], "reader": v["reader"], "src_sha": sh, "retired": bool(v.get("retired")),
                **{k: v[k] for k in ("container", "cmp", "class", "attrs", "known_issue") if k in v},
                "registered": ts or time.strftime("%Y-%m-%d %H:%M:%S"),
                "driver_version": cls.DRIVER_VERSION,
            })
    for f, ent in F.items():
        dv = {v.get("v") for v in (cls.FIELD_READERS or {}).get(f) or [] if isinstance(v, dict)}
        for v in ent.get("versions") or []:
            if isinstance(v, dict) and v.get("v") not in dv and v.get("driver_version"):
                issues.append(("block", "reader_removed", "字段 %s v%s 已在 fields.json 登记，但驱动里已缺失(旧读法须保留)" % (f, v.get("v"))))
    return fj, issues
