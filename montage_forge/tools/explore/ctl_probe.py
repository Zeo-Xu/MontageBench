#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]
import argparse, hashlib, importlib, json, os, re, sys, time

import receipts as RC

VERSION = "ctl_probe/1.0"
COMP_VER = "1.0"
CONCLUSIONS = ("effect", "no_effect", "untestable", "exhausted")
UNTESTABLE_REASONS = {
    "security_review": "需安全审查(删除账号、支付、真实外发 …)",
    "doc_mismatch": "文档 / 爬虫记录对不上控件(找不到实体控件)",
    "crawl_frozen": "停爬冻结后放行、未进探针的格",
    "paid": "付费 / 会员功能",
    "external": "外部服务 / 第三方账号 / 公网 API",
    "destructive": "破坏性操作(清空账号数据、不可复位)",
    "native_dialog": "原生文件 / 打印对话框阻塞通道",
    "network": "依赖网络条件(离线 / 代理)",
    "session_destroy": "会销毁会话(登出、重置登录)",
}
TRIED_METHODS = {"api_call", "dom_query", "diff_snapshot", "keyboard_probe", "menu_probe", "file_probe"}
VOLATILE_PREFIX = ("menus", "modals", "title", "todayStr", "ts", "_")
EXHAUST_AFTER_H = 2.0
REGISTRY = dict(RC.COMPONENTS)
REGISTRY.setdefault("ctl_probe", {}).setdefault(COMP_VER, "accepted")
YELLOW_RATE = 0.05


def ctrl_id(cell):
    page, ck, vc = (list(cell) + ["-"])[:3]
    return "C" + hashlib.sha1(json.dumps([page, ck, vc], ensure_ascii=False).encode()).hexdigest()[:10]


def key():
    import probe as _lp
    return _lp._secret()


def receipt_path(app, cid): return os.path.join(app, "exploration", "probe_log", cid + ".json")


def write_receipt(app, rec):
    d = os.path.join(app, "exploration", "probe_log"); os.makedirs(d, exist_ok=True)
    with open(receipt_path(app, rec["ctrl_id"]), "w", encoding="utf-8") as f: json.dump(rec, f, ensure_ascii=False, indent=1)


def load_receipt(app, cid, k=None):
    p = receipt_path(app, cid)
    if not os.path.exists(p): return None, "无回执"
    try:
        with open(p, encoding="utf-8") as f: r = json.load(f)
    except Exception as e: return None, "回执不可解析 %s" % e
    need = ("components",) if r.get("auto") else ("components", "step_sig")
    ok, why = RC.verify(r, k if k is not None else key(), registry=REGISTRY, require=need)
    if not ok: return None, why
    if r.get("ctrl_id") != cid: return None, "回执 ctrl_id 不符"
    if r.get("verdict") not in CONCLUSIONS: return None, "verdict=%r 不是四类结论" % r.get("verdict")
    if r.get("verdict") == "untestable" and r.get("reason") not in UNTESTABLE_REASONS: return None, "untestable 原因 %r 不在枚举" % r.get("reason")
    if r.get("verdict") in ("effect", "no_effect") and setup_errored(r):
        return None, "stale:铺垫报错仍给了结论(过期回执),按 error 处理,需重探"
    return r, "ok"


def setup_errored(r):
    return any(isinstance(e, dict) and (e.get("part") == "setup" or e.get("i") == -1) for e in r.get("errs") or [])


# ============================================================================ diff
def _flat(d, pre=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items(): out.update(_flat(v, pre + "/" + str(k) if pre else str(k)))
    elif isinstance(d, list):
        for i, v in enumerate(d): out.update(_flat(v, pre + "/" + str(i)))
    else: out[pre] = d
    return out


INPUT_ECHO_RE = re.compile(r"(^in__|^input|_input(s)?$|input_|draft|query|editor|composer|textbox|text_box|search_box|_field$|_value$)", re.I)


def effect_fields(s1, s2, act_ops, volatile=()):
    a, b = _flat(s1), _flat(s2)
    ch = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    direct = {json.dumps(v, ensure_ascii=False) for o in act_ops or [] for v in (o.get("args") or {}).values()}
    vol = tuple(VOLATILE_PREFIX) + tuple(volatile or ())
    own = {str(v).lower() for o in act_ops or [] for kk, v in (o.get("args") or {}).items() if kk in ("id", "field", "name", "key") and isinstance(v, str)}
    ind = []
    for k in ch:
        if k.split("/")[0].startswith(vol): continue
        root = k.split("/")[0]
        if json.dumps(b.get(k), ensure_ascii=False) in direct and (INPUT_ECHO_RE.search(root) or root.lower() in own):
            continue
        ind.append(k)
    return ch, ind


def classify(s1, s2, act_ops, volatile=()):
    ch, ind = effect_fields(s1, s2, act_ops, volatile)
    return ("effect" if ind else "no_effect"), ch, ind


# ============================================================================ run / untestable
def load_mech(spec, endpoint, app):
    sys.path.insert(0, app)
    mod, cls = spec.split(":"); return getattr(importlib.import_module(mod), cls)(endpoint)


def _tc(app):
    try:
        with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: return json.load(f)
    except Exception: return {}


def run_probe(app, cid, mech, setup, act, crawl_cell=None, components=None, reveal=False):
    rec = _run_probe(app, cid, mech, setup, act, crawl_cell, components)
    if reveal and rec.get("verdict") == "error":
        import reveal as RV
        ident = U_ident(act)
        if RV.supported(mech) and ident is not None:
            found, tele = RV.find_setup(mech, ident, setup)
            if found:
                rec2 = _run_probe(app, cid, mech, list(setup or []) + found, act, crawl_cell, components, extra={"reveal_setup": found, "reveal_tele": tele})
                return rec2
            print("[ctl_probe] reveal 没找到让 %s 出现的铺垫:%s" % (ident, tele), file=sys.stderr)
    return rec


def U_ident(act):
    try:
        import units as U
        st = (act or [None])[0]
        return U.ident((st or {}).get("args") or {}, op=(st or {}).get("op")) if st else None
    except Exception:
        return None


def _run_probe(app, cid, mech, setup, act, crawl_cell=None, components=None, extra=None):
    import read_stable as RS
    m = RS.wrap(mech, app, tool="ctl_probe")
    tc = _tc(app); vol = list(tc.get("volatile_fields") or []) + [tc.get("page_field") or "page"]
    t0 = time.time(); errs = []
    m.reset()
    ns = len(setup or [])
    for j, o in enumerate(setup or []):
        try: m.do(o["op"], o.get("args") or {})
        except Exception as e: errs.append({"part": "setup", "i": j, "si": j, "op": o.get("op"), "err": repr(e)[:200]})
    s1 = m.snapshot(); ta = time.time()
    for i, o in enumerate(act or []):
        try: m.do(o["op"], o.get("args") or {})
        except Exception as e: errs.append({"part": "act", "i": i, "si": ns + i, "op": o.get("op"), "err": repr(e)[:200]})
    s2 = m.snapshot()
    verdict, ch, ind = classify(s1, s2, act, vol)
    r2 = None
    if verdict == "no_effect":
        try:
            rules = RS.timed_rules(m, act or [])
            if rules:
                RS.sleep_timed(m, rules, since_s=time.time() - ta); s2 = m.snapshot(); r2 = [r.get("op") if isinstance(r, dict) else str(r) for r in rules]
                verdict, ch, ind = classify(s1, s2, act, vol)
        except Exception as e: errs.append({"part": "timed_reread", "i": -2, "op": "timed_reread", "err": repr(e)[:200]})
    rec = {"ctrl_id": cid, "crawl_cell": crawl_cell, "kind": "ctl_probe", "verdict": verdict, "setup": setup or [], "act": act or [],
           "s1": s1, "s2": s2, "changed_fields": ch, "effect_fields": ind, "errs": errs, "timed_reread": r2,
           "mech_class": "%s.%s" % (type(mech).__module__, type(mech).__name__), "ts": time.time(), "secs": round(time.time() - t0, 2),
           "ws": (m._ws.take() if getattr(m, "_ws", None) is not None and hasattr(m._ws, "take") else None)}
    if extra: rec.update(extra)
    if any(e.get("part") == "setup" for e in errs):
        rec["verdict_note"] = "铺垫步报错(%s):控件可能没到达,不给结论;修铺垫后重探" % ",".join(str(e.get("op")) for e in errs if e.get("part") == "setup")
        rec["verdict"] = "error"
    elif any(e.get("part") == "act" for e in errs) and verdict == "no_effect":
        rec["verdict_note"] = "act 步报错:不能当 no_effect;需重探或判 untestable"; rec["verdict"] = "error"
    comps = {"ctl_probe": COMP_VER, "read_stable": "1.0"}; comps.update(components or {})
    RC.stamp(rec, key(), mech=mech, steps=list(setup or []) + list(act or []), states=None,
             op_errors=[{"i": e["si"], "op": e.get("op"), "err": e.get("err")} for e in errs if "si" in e], components=comps,
             tool_files={"ctl_probe": os.path.abspath(__file__)})
    return rec


def run_untestable(app, cid, reason, tried, mech=None, crawl_cell=None):
    if reason not in UNTESTABLE_REASONS: raise ValueError("原因 %r 不在枚举 %s" % (reason, sorted(UNTESTABLE_REASONS)))
    out = []
    for t in tried or []:
        mth = t.get("method")
        if mth not in TRIED_METHODS: raise ValueError("tried.method 必须来自 %s" % sorted(TRIED_METHODS))
        res = None
        if mech is not None:
            try:
                if mth == "api_call": res = mech.eval(t["expr"])
                elif mth == "dom_query": res = mech.query(t["selector"])
                elif mth == "diff_snapshot":
                    mech.reset(); [mech.do(o["op"], o.get("args") or {}) for o in t.get("ops", [])]; x = mech.snapshot()
                    [mech.do(o["op"], o.get("args") or {}) for o in t.get("ops2", [])]; res = effect_fields(x, mech.snapshot(), t.get("ops2"))[0]
                elif mth == "keyboard_probe": mech.do("hotkey", {"keys": t["keys"]}); res = mech.snapshot()
                elif mth == "menu_probe": res = mech.menu(t.get("path"))
                elif mth == "file_probe": res = mech.files(t.get("glob"))
            except Exception as e: res = "EXC:" + repr(e)[:200]
        out.append({"method": mth, "spec": {k: v for k, v in t.items() if k != "method"}, "observed": res})
    rec = {"ctrl_id": cid, "crawl_cell": crawl_cell, "kind": "ctl_probe", "verdict": "untestable", "reason": reason, "tried": out, "ts": time.time()}
    if reason != "crawl_frozen" and not any(x["observed"] not in (None, "", [], {}) for x in out):
        raise ValueError("untestable 需要至少 1 条有观测结果的机检尝试(crawl_frozen 除外)")
    RC.stamp(rec, key(), mech=mech, steps=[], components={"ctl_probe": COMP_VER}, tool_files={"ctl_probe": os.path.abspath(__file__)})
    return rec


# ============================================================================ conclude
def in_scope_cells(app):
    p = os.path.join(app, "exploration", "cells_a3.json")
    with open(p, encoding="utf-8") as f: C = json.load(f)
    units = C.get("units") or {}
    out_pages = set(((C.get("capped") or {}).get("out_pages")) or [])
    fj = None
    try:
        with open(os.path.join(app, "fields.json"), encoding="utf-8") as f: fj = json.load(f)
    except Exception: pass
    import units as U
    rows = []
    for c in C.get("cells") or []:
        if c[0] in out_pages: continue
        u = U.ctrl_units(c[0], c[1], c[2] if len(c) > 2 else "-", fj) if fj else []
        if not u: u = units.get(json.dumps(list(c), ensure_ascii=False)) or []
        rows.append((ctrl_id(c), list(c), list(u)))
    return rows, C


def region_saturated_ts(app):
    rp = os.path.join(app, "exploration", "regions.json")
    if os.path.exists(rp):
        with open(rp, encoding="utf-8") as f: return json.load(f), None
    sp = os.path.join(app, "exploration", "saturation.json")
    if os.path.exists(sp):
        with open(sp, encoding="utf-8") as f: s = json.load(f)
        if s.get("verdict") in ("saturated", "unsaturated"): return {}, os.path.getmtime(sp)
    return {}, None


def conclude(app, exhaust_after_h=EXHAUST_AFTER_H, now=None, write=True):
    now = now or time.time(); k = key()
    rows, C = in_scope_cells(app)
    reg, glob_ts = region_saturated_ts(app)
    out = {}; stats = {c: 0 for c in CONCLUSIONS}; stats["pending"] = 0; bad = []; stale = []
    for cid, cell, units in rows:
        r, why = load_receipt(app, cid, k)
        if r is None and why != "无回执" and not str(why).startswith("stale:"): bad.append((cid, why))
        if r is None and str(why).startswith("stale:"): stale.append(cid)
        sat_ts = reg.get(cell[0], reg.get("*", glob_ts))
        if r is None and sat_ts and now - sat_ts >= exhaust_after_h * 3600:
            r = {"ctrl_id": cid, "crawl_cell": cell, "kind": "ctl_probe", "verdict": "exhausted", "auto": True,
                 "region": cell[0], "region_saturated_ts": sat_ts, "exhaust_after_h": exhaust_after_h, "ts": now}
            RC.stamp(r, k, components={"ctl_probe": COMP_VER})
            if write: write_receipt(app, r)
        concl = r["verdict"] if r is not None and r.get("verdict") in CONCLUSIONS else "pending"
        stats[concl] += 1
        out[cid] = {"unit": units[0] if units else None, "units": units, "crawl_cell": cell, "conclusion": concl,
                    "reason": (r or {}).get("reason"), "effect_fields": (r or {}).get("effect_fields") or [],
                    "receipt": os.path.relpath(receipt_path(app, cid), app) if r is not None else None,
                    "region": cell[0], "region_saturated_ts": sat_ts}
    n = len(rows)
    stats["n"] = n; stats["exhausted_rate"] = round(stats["exhausted"] / n, 4) if n else 0.0
    stats["yellow"] = stats["exhausted_rate"] > YELLOW_RATE; stats["bad_receipts"] = bad[:50]; stats["n_bad"] = len(bad)
    stats["setup_error_stale"] = stale[:50]; stats["n_setup_error_stale"] = len(stale)
    if write:
        with open(os.path.join(app, "exploration", "controls.json"), "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "stats": stats, "controls": out}, f, ensure_ascii=False, indent=1)
    return out, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description="A6 控件探针")
    ap.add_argument("cmd", choices=("run", "untestable", "conclude", "verify"))
    ap.add_argument("--app", default="."); ap.add_argument("--ctrl"); ap.add_argument("--cell", default=None, help="json [页, ctrl_key, 取值类](代替 --ctrl)")
    ap.add_argument("--mech"); ap.add_argument("--endpoint"); ap.add_argument("--setup", default="[]"); ap.add_argument("--act", default="[]")
    ap.add_argument("--reason"); ap.add_argument("--tried", default="[]")
    ap.add_argument("--reveal", action="store_true", help="act 定位失败时先找让隐藏控件出现的铺垫(驱动要有 is_visible / reveal_candidates;tools/explore/reveal.py)")
    ap.add_argument("--exhaust-after-h", type=float, default=EXHAUST_AFTER_H); ap.add_argument("--now", type=float, default=None)
    a = ap.parse_args(argv)
    try:
        if a.cmd in ("run", "untestable"):
            cell = json.loads(a.cell) if a.cell else None
            cid = a.ctrl or (ctrl_id(cell) if cell else None)
            if not cid: ap.error("--ctrl 或 --cell 必填")
            mech = load_mech(a.mech, a.endpoint, a.app) if a.mech else None
            if a.cmd == "run":
                if mech is None: ap.error("run 需要 --mech / --endpoint")
                rec = run_probe(a.app, cid, mech, json.loads(a.setup), json.loads(a.act), cell, reveal=a.reveal)
            else:
                rec = run_untestable(a.app, cid, a.reason, json.loads(a.tried), mech, cell)
            write_receipt(a.app, rec)
            print("[ctl_probe] %s verdict=%s effect=%s → %s" % (cid, rec["verdict"], rec.get("effect_fields", [])[:6], receipt_path(a.app, cid)))
            return 0
        if a.cmd == "conclude":
            _, st = conclude(a.app, a.exhaust_after_h, a.now)
            print("[ctl_probe] conclude:%s" % json.dumps({k: v for k, v in st.items() if k != "bad_receipts"}, ensure_ascii=False))
            if st["yellow"]: print(" 探针用尽 %.1f%% > 5%% → 标黄交人工复核" % (100 * st["exhausted_rate"]))
            return 3 if st["pending"] else 0
        rows, _ = in_scope_cells(a.app); k = key(); bad = 0
        for cid, cell, _u in rows:
            r, why = load_receipt(a.app, cid, k)
            if r is None and why != "无回执": bad += 1; print("  %s %s: %s" % (cid, cell, why))
        print("[ctl_probe] verify: %d 个控件,非法回执 %d" % (len(rows), bad)); return 2 if bad else 0
    except (ValueError, KeyError, FileNotFoundError) as e:
        print("[ctl_probe] 出错: %s" % e, file=sys.stderr); return 2


if __name__ == "__main__":
    sys.exit(main())
