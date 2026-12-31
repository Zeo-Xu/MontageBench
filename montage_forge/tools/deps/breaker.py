#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "deps")) if _p not in _mf_sys.path]
import argparse, collections, fcntl, json, os, re, sys, threading, time

VERSION = "deps_breaker/1.0 "
THRESH = {"rate": 0.20, "min_n": 10, "window": 20}
ERR_VERDICTS = ("probe_error", "precondition")
STATE = "sign_breaker.json"
LOG = "sign_breaker.jsonl"
EXIT_TRIPPED = 5

REASONS = [
    ("cdp_conn", "CDP / 连接断(VM、网络连接、调试端口)",
     r"ConnectionRefused|Connection refused|URLError|RemoteDisconnected|Connection reset|ConnectionReset|BrokenPipe|websocket|\bCDP\b|"
     r"tunnel|unreachable|EOF occurred|HTTP Error 5\d\d|Max retries|Name or service not known|No route to host"),
    ("timeout", "超时 / 没等到稳定", r"[Tt]ime ?out|timed out|did not settle|deadline|TimeoutError"),
    ("setup_incomplete", "铺垫对象不存在(铺垫自检)", r"setup_incomplete"),
    ("step_args", "步骤参数不符 / 占位没补(steps_todo)", r"argument mismatch|missing=\[|steps_todo|unknown op|has no attribute 'op_|KeyError"),
    ("read_fail", "读取失败(空值互转 / 读到空值 / 业务字段没读到)", r"read_fail|read_gap"),
    ("write_incomplete", "写步骤没写进去(只开了菜单 / 没给值)", r"write_incomplete"),
    ("unstable", "写趟不稳(基线读不了且两遍写趟不一致)", r"write pass unstable"),
    ("app_state", "应用状态残留(上一趟没复位干净)", r"requires idle|require actual idle|cannot preserve|restore actual|already|still open|not idle|stale"),
]
MISSING_RE = re.compile(r"missing|ambiguous|not found|not visible|no such|cannot find|could not find|absent|disabled|NoSuchElement|not present|0 match", re.I)
LABELS = dict((k, l) for k, l, _ in REASONS)
LABELS.update({"reset": "复位失败(reset 报错)", "setup_missing": "铺垫步骤失败(铺垫里找不到对象 / 控件)", "control_not_found": "控件 / 目标找不到",
               "snapshot": "快照失败", "read_error": "读步骤报错", "precondition": "precondition(基线读不了、写趟稳定)", "other": "其他"})
HINTS = {
    "cdp_conn": "VM / 网络连接 / 调试端口断了:先恢复 VM(不是签收逻辑问题),断线期间的条目修好后续签重跑",
    "timeout": "没等到稳定:查读前稳定等待(wait_stable)与驱动的 settle / deadline,必要时给该 op 登记 wait_stable",
    "setup_incomplete": "铺垫没建出写端 / 读端要用的对象:批量补铺垫(fill_driver_steps / 锚点对象),修完 --resume-after-fix",
    "step_args": "写 / 铺垫步骤参数和驱动 OP_SCHEMA 对不上或还是占位:批量补步骤(fill_driver_steps)",
    "read_fail": "读法没读到业务字段:先关弹层 / 等渲染、补读步骤,再重签",
    "write_incomplete": "选值类写端没给值:修写步骤",
    "unstable": "写趟两遍不一致且基线读不了:先单机复现读步骤",
    "app_state": "上一趟留下的应用状态(计时器、筛选、多选、弹窗)没复位:在驱动 reset / _pre_reset 里补还原",
    "reset": "reset 本身失败:先修复位清扫(残留对象、子窗口、主窗口丢失),否则该 VM 后续每条都会失败",
    "setup_missing": "铺垫步骤里找不到对象 / 控件:查铺垫顺序与锚点对象,批量修铺垫",
    "control_not_found": "驱动定位不到控件 / 列表项:批量修驱动定位(同一 op 成批失败时优先)",
    "snapshot": "快照失败:查读取库 / 主窗口状态",
    "read_error": "读步骤报错:查读步骤(导航、打开页面)",
    "precondition": "基线读不了而写趟稳定:多数是读视图需要写端先打开某个界面,确认读步骤是否漏了导航",
    "other": "看 top 报错文本逐条定位",
}


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _steps(r, part):
    v = r.get(part)
    if v is None: v = r.get(part + "_steps")
    return [s for s in (v or []) if isinstance(s, dict)]


def phase_of(rec, op):
    if op in (None, "", "?"): return "other"
    if op == "reset": return "reset"
    if op == "snapshot": return "read"
    if op == "setup": return "setup"
    for part, name in (("write", "write"), ("setup", "setup"), ("read", "read")):
        if op in {s.get("op") for s in _steps(rec, part)}: return name
    return "other"


def classify(rec, verdict=None):
    rec = rec or {}
    verdict = verdict or rec.get("verdict")
    errs = [e for e in (rec.get("errs") or []) if isinstance(e, dict)]
    if verdict == "precondition":
        be = [e for e in (rec.get("base_errs") or []) if isinstance(e, dict)]
        return "precondition", phase_of(rec, (be or [{}])[0].get("op")) if be else "read", str((be or [{}])[0].get("err") or "")[:200]
    if not errs: return "other", "other", ""
    e0 = errs[0]; op = e0.get("op"); msg = str(e0.get("err") or "")
    ph = phase_of(rec, op)
    for k, _l, rx in REASONS:
        if re.search(rx, msg): return k, ph, msg[:200]
    if ph == "reset": return "reset", ph, msg[:200]
    if MISSING_RE.search(msg): return ("setup_missing" if ph == "setup" else "control_not_found"), ph, msg[:200]
    if op == "snapshot": return "snapshot", ph, msg[:200]
    if ph == "read": return "read_error", ph, msg[:200]
    return "other", ph, msg[:200]


def entry_of(cid, verdict, rec=None, session=None, ts=None):
    rec = rec or {}
    err = verdict in ERR_VERDICTS
    e = {"ts": ts if ts is not None else (rec.get("ts") or time.time()), "cid": cid, "verdict": verdict, "err": err,
         "writer": rec.get("writer"), "reader_view": rec.get("reader_view"), "session": session or rec.get("session")}
    if err:
        k, ph, msg = classify(rec, verdict)
        e.update(reason=k, phase=ph, msg=msg)
    return e


def _norm_msg(m):
    m = re.sub(r"\b[A-Za-z]\w*?_[A-Za-z]*\d\w*", "<obj>", str(m or ""))
    m = re.sub(r"\d+", "N", m)
    return m[:120] or "(无报错文本)"


def summarize(entries):
    n = len(entries); errs = [e for e in entries if e.get("err")]
    npe = sum(1 for e in errs if e.get("verdict") == "probe_error"); npc = len(errs) - npe
    by_r = collections.Counter(e.get("reason") for e in errs)
    out = {"n": n, "n_err": len(errs), "n_probe_error": npe, "n_precondition": npc, "rate": round(len(errs) / n, 3) if n else None,
           "by_reason": [{"reason": k, "label": LABELS.get(k, k), "n": v, "hint": HINTS.get(k)} for k, v in by_r.most_common()],
           "by_phase": dict(collections.Counter(e.get("phase") for e in errs).most_common()),
           "top_writers": [[w, v] for w, v in collections.Counter(e.get("writer") for e in errs).most_common(8)],
           "top_msgs": [[m, v] for m, v in collections.Counter(_norm_msg(e.get("msg")) for e in errs).most_common(8)],
           "err_cids": [e.get("cid") for e in errs][:60]}
    return out


def round_report(entries):
    n = len(entries); errs = [e for e in entries if e.get("err")]
    return {"n": n, "n_signed": n - len(errs), "n_no_result": len(errs),
            "by_reason": dict(collections.Counter(e.get("reason") or "other" for e in errs).most_common())}


ROUNDS_KEEP = 200


def record_round(app, report, session=None, source="sign", tripped=False):
    with _Lock(app):
        st = state(app)
        row = dict(report, ts=time.time(), at=time.strftime("%Y-%m-%d %H:%M:%S"), session=session, source=source, tripped=bool(tripped))
        st.setdefault("rounds", []).append(row); st["rounds"] = st["rounds"][-ROUNDS_KEEP:]
        _write_state(app, st)
        return row


def tripped_on(entries, window=None, rate=None, min_n=None):
    window = window or THRESH["window"]; rate = THRESH["rate"] if rate is None else rate; min_n = min_n or THRESH["min_n"]
    if len(entries) >= min_n:
        r = sum(1 for e in entries if e.get("err")) / len(entries)
        if r > rate: return True, "round", entries
    w = entries[-window:]
    if len(w) >= min_n and sum(1 for e in w if e.get("err")) / len(w) > rate: return True, "window", w
    return False, None, None


def replay(entries, **kw):
    for i in range(1, len(entries) + 1):
        t, scope, seg = tripped_on(entries[:i], **kw)
        if t: return {"tripped": True, "at": i, "scope": scope, "at_cid": entries[i - 1].get("cid"), "at_segment": summarize(seg), "whole": summarize(entries)}
    return {"tripped": False, "at": None, "whole": summarize(entries)}


def _dd(app): return os.path.join(os.path.abspath(app), "deps")


def enabled(app):
    tc = _load(os.path.join(os.path.abspath(app), "tier_config.json"), {}) or {}
    return (((tc.get("deps_cfg") or {}).get("breaker")) or {}).get("enabled", True) is not False


def state(app):
    return _load(os.path.join(_dd(app), STATE), {}) or {}


def _write_state(app, st):
    os.makedirs(_dd(app), exist_ok=True)
    p = os.path.join(_dd(app), STATE); tmp = p + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f: json.dump(st, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, p)


class _Lock:
    def __init__(self, app): self.p = os.path.join(_dd(app), "sign_breaker.lock")
    def __enter__(self):
        os.makedirs(os.path.dirname(self.p), exist_ok=True)
        self.f = open(self.p, "a"); fcntl.flock(self.f, fcntl.LOCK_EX); return self
    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN); self.f.close()


def _tail_log(app, since=0.0, n=None):
    p = os.path.join(_dd(app), LOG); out = []
    if not os.path.exists(p): return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            try: e = json.loads(line)
            except Exception: continue
            if float(e.get("ts") or 0) >= since: out.append(e)
    return out[-n:] if n else out


def record_trip(app, scope, seg_summary, round_summary=None, source="sign", session=None, extra=None):
    with _Lock(app):
        st = state(app)
        if st.get("status") == "tripped": return st
        trip = {"ts": time.time(), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "scope": scope, "source": source, "session": session,
                "segment": seg_summary, "round": round_summary, "thresholds": dict(THRESH)}
        if extra: trip.update(extra)
        st.update(status="tripped", trip=trip, version=VERSION)
        st.setdefault("history", []).append({"event": "trip", "ts": trip["ts"], "at": trip["at"], "scope": scope, "source": source,
                                             "n": seg_summary.get("n"), "n_err": seg_summary.get("n_err"), "rate": seg_summary.get("rate")})
        _write_state(app, st)
        return st


def resume(app, note=None, by=None):
    with _Lock(app):
        st = state(app); now = time.time()
        was = st.get("status")
        st.update(status="resumed", epoch=now, version=VERSION)
        st.setdefault("history", []).append({"event": "resume", "ts": now, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note, "by": by, "was": was})
        _write_state(app, st)
        return st


class BreakerTripped(Exception):
    def __init__(self, msg, st=None):
        super().__init__(msg); self.state = st or {}


class Breaker:

    def __init__(self, app=None, session=None, shared=True):
        self.app = os.path.abspath(app) if app else None; self.session = session; self.shared = bool(app) and shared
        self.mine = []; self.mu = threading.Lock()
        self.on = enabled(app) if app else True
        self._epoch = float((state(app).get("epoch") if app else 0) or 0)

    def check(self):
        if not (self.on and self.app): return
        st = state(self.app)
        if st.get("status") == "tripped": raise BreakerTripped(render_state(st), st)

    def note(self, cid, verdict, rec=None):
        if not self.on: return
        e = entry_of(cid, verdict, rec, self.session)
        with self.mu:
            self.mine.append(e)
            if self.shared:
                with _Lock(self.app):
                    with open(os.path.join(_dd(self.app), LOG), "a", encoding="utf-8") as f: f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
                win = _tail_log(self.app, self._epoch, THRESH["window"])
            else: win = self.mine[-THRESH["window"]:]
            t, scope, seg = tripped_on(self.mine)
            if not t:
                t, scope, seg = tripped_on(win, window=THRESH["window"])
                scope = "window" if t else None
            if not t: return
            if self.app:
                st = record_trip(self.app, scope, summarize(seg), summarize(self.mine), "sign", self.session)
            else: st = {"status": "tripped", "trip": {"scope": scope, "segment": summarize(seg), "round": summarize(self.mine)}}
            raise BreakerTripped(render_state(st), st)


    def close_round(self, source="sign", tripped=False):
        with self.mu: rep = round_report(self.mine)
        if self.app and self.on and rep["n"]: record_round(self.app, rep, self.session, source, tripped)
        return rep


def guard(app, resume_after_fix=False, note=None):
    if not enabled(app): return True, "熔断已关(deps_cfg.breaker.enabled=false)"
    st = state(app)
    if st.get("status") != "tripped":
        if resume_after_fix: return True, "没有熔断记录,--resume-after-fix 不需要"
        return True, None
    if not resume_after_fix:
        return False, render_state(st) + "\n  → 修完驱动 / 铺垫后用 montage-forge deps sign --resume-after-fix … 续签(或 montage-forge deps breaker resume --note \"修了什么\")"
    resume(app, note or "montage-forge deps sign --resume-after-fix")
    return True, "熔断已解除(--resume-after-fix,窗口重新计数)"


def parse_ts(s):
    if s in (None, ""): return None
    if isinstance(s, (int, float)): return float(s)
    s = str(s).strip()
    try: return float(s)
    except ValueError: pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try: return time.mktime(time.strptime(s, fmt))
        except ValueError: continue
    raise ValueError("看不懂的时间:%r(用 YYYY-mm-dd HH:MM:SS 或 epoch)" % s)


def receipt_entries(app, since=None, until=None, cids=None, sessions=None):
    d = os.path.join(_dd(app), "sign_log"); out = []
    if not os.path.isdir(d): return out
    want = set(cids) if cids else None
    for fn in os.listdir(d):
        if not fn.endswith(".json"): continue
        cid = fn[:-5]
        if want is not None and cid not in want: continue
        r = _load(os.path.join(d, fn))
        if not isinstance(r, dict) or not r.get("verdict"): continue
        ts = float(r.get("ts") or 0)
        if since is not None and ts < since: continue
        if until is not None and ts >= until: continue
        if sessions and not any(str(r.get("session") or "").startswith(s) for s in sessions): continue
        out.append(entry_of(r.get("cid") or cid, r.get("verdict"), r, ts=ts))
    out.sort(key=lambda e: (e["ts"], e["cid"]))
    return out


def scan(app, since=None, until=None, cids=None, sessions=None, write=False, source="scan"):
    ep = float(state(app).get("epoch") or 0)
    since = max(since or 0, ep) if ep else since
    ents = receipt_entries(app, since, until, cids, sessions)
    res = replay(ents)
    res.update(since=since, n_receipts=len(ents), round=round_report(ents))
    if write and ents and enabled(app): record_round(app, res["round"], source=source, tripped=res["tripped"])
    if write and res["tripped"] and enabled(app):
        st = record_trip(app, res["scope"], res["at_segment"], res["whole"], source, extra={"since": since, "at_cid": res["at_cid"], "at_index": res["at"]})
        res["state"] = st.get("status")
    return res


def render_summary(s, title="出错统计"):
    if not s or not s.get("n"): return "  %s:无样本" % title
    L = ["  %s:%d 条,出错 %d(probe_error %d、precondition %d)= %.0f%%" % (title, s["n"], s["n_err"], s["n_probe_error"], s["n_precondition"], 100 * (s["rate"] or 0))]
    for r in s["by_reason"]: L.append("    - %s %d 条 → %s" % (r["label"], r["n"], r["hint"]))
    if s.get("by_phase"): L.append("    按阶段:%s" % json.dumps(s["by_phase"], ensure_ascii=False))
    if s.get("top_writers"): L.append("    top 写端:%s" % "; ".join("%s ×%d" % (w, n) for w, n in s["top_writers"][:6]))
    if s.get("top_msgs"): L.append("    top 报错:%s" % " | ".join("%s ×%d" % (m, n) for m, n in s["top_msgs"][:5]))
    return "\n".join(L)


def render_round(r, title="本轮签收"):
    if not r: return "%s:无记录" % title
    return "%s %s 条:有结论 %s / 无结论 %s %s%s" % (title, r.get("n"), r.get("n_signed"), r.get("n_no_result"),
                                                json.dumps(r.get("by_reason") or {}, ensure_ascii=False), "(熔断停签)" if r.get("tripped") else "")


def render_state(st):
    if not st or st.get("status") != "tripped": return "签收熔断:未触发(%s)" % ((st or {}).get("status") or "无记录")
    t = st.get("trip") or {}
    L = ["签收熔断【已触发】%s(%s,来源 %s):出错率超过 %.0f%%(样本 ≥ %d,%s)—— 后续签收暂停,先批量修驱动 / 铺垫" % (
        t.get("at"), {"round": "一轮", "window": "滚动窗口最近 %d 条" % THRESH["window"]}.get(t.get("scope"), t.get("scope")), t.get("source"),
        100 * THRESH["rate"], THRESH["min_n"], "本段 %s/%s" % ((t.get("segment") or {}).get("n_err"), (t.get("segment") or {}).get("n")))]
    L.append(render_summary(t.get("segment"), "触发段"))
    if t.get("round") and (t.get("round") or {}).get("n") != (t.get("segment") or {}).get("n"): L.append(render_summary(t.get("round"), "本轮累计"))
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="依赖签收出错率熔断:status / scan / resume")
    ap.add_argument("cmd", choices=("status", "scan", "resume"))
    ap.add_argument("--app", default=".")
    ap.add_argument("--since", default=None, help="scan:只看这个时刻之后的回执(本轮开始时刻)")
    ap.add_argument("--until", default=None)
    ap.add_argument("--cids", default=None, help="scan:只看这些候选(逗号分隔,或 @文件 每行一个)")
    ap.add_argument("--session", action="append", default=None, help="scan:回执 session 前缀(可多次)")
    ap.add_argument("--write", action="store_true", help="scan:超线就记熔断(签收入口随之拒签,直到 --resume-after-fix)")
    ap.add_argument("--note", default=None, help="resume:修了什么")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    app = os.path.abspath(a.app)
    if a.cmd == "status":
        st = state(app)
        print(json.dumps(st, ensure_ascii=False, indent=1, default=str) if a.json else render_state(st))
        if not a.json and st.get("rounds"): print(render_round(st["rounds"][-1], "最近一轮"))
        return EXIT_TRIPPED if st.get("status") == "tripped" else 0
    if a.cmd == "resume":
        st = resume(app, a.note); print("签收熔断:已续签(窗口起点 %s)" % time.strftime("%F %T", time.localtime(st["epoch"]))); return 0
    cids = None
    if a.cids:
        cids = [x.strip() for x in (open(a.cids[1:]).read().split() if a.cids.startswith("@") else a.cids.split(",")) if x.strip()]
    res = scan(app, parse_ts(a.since), parse_ts(a.until), cids, a.session, write=a.write)
    if a.json: print(json.dumps(res, ensure_ascii=False, indent=1, default=str)); return EXIT_TRIPPED if res["tripped"] else 0
    print("签收熔断 scan:回执 %d 条(since %s)" % (res["n_receipts"], time.strftime("%F %T", time.localtime(res["since"])) if res.get("since") else "-"))
    if res["tripped"]:
        print("  → 会在第 %d 条(%s)熔断(%s)" % (res["at"], res["at_cid"], {"round": "一轮", "window": "滚动窗口"}[res["scope"]]))
        print(render_summary(res["at_segment"], "触发时的段"))
    else: print("  → 不熔断")
    print(render_summary(res["whole"], "整段"))
    if res.get("state"): print("  已记熔断(deps/sign_breaker.json);修完后 montage-forge deps sign --resume-after-fix 续签")
    return EXIT_TRIPPED if res["tripped"] else 0


if __name__ == "__main__":
    sys.exit(main())
