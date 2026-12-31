#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout")) if _p not in _mf_sys.path]
import copy, json, os, re, sys

import heldout_common as HC

VERSION = "heldout_receipt/1.0"
DATA_KINDS = ("free", "name", "object")
STEP_RX = re.compile(r"(?:^|[:;]\s*)(\d+) ([A-Za-z_][\w]*) ")


def _j(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def receipt_of(d):
    if not d or not (d.get("write_steps") or []): return None
    cp = lambda xs: [{"op": s.get("op"), "args": copy.deepcopy(s.get("args") or {})} for s in xs or [] if isinstance(s, dict) and s.get("op")]
    r = {"setup": cp(d.get("setup_steps")), "write": cp(d.get("write_steps")), "read": cp(d.get("read_steps"))}
    return r if r["write"] else None


class Kinds:
    def __init__(self, cat=None, tc=None):
        self.tc = tc or {}; self.k = {}
        for pg in ((cat or {}).get("pages") or {}).values():
            for op, o in ((pg or {}).get("ops") or {}).items():
                for key, ak in ((o or {}).get("args") or {}).items():
                    if not isinstance(ak, dict) or key.startswith("value@"): continue
                    x = self.k.setdefault((op, key), {"kinds": set(), "seen": set(), "unseen": False})
                    x["kinds"].add(ak.get("kind"))
                    seen = ak.get("seen")
                    if seen is None: x["unseen"] = True
                    for v in seen or []: x["seen"].add(_j(v))
        self.locked = {op: set(v or []) for op, v in (self.tc.get("heldout_tstate_locked_args") or {}).items()} if isinstance(self.tc.get("heldout_tstate_locked_args"), dict) else {}
        self.data = {op: set(v or []) for op, v in (self.tc.get("heldout_tstate_data_args") or {}).items()} if isinstance(self.tc.get("heldout_tstate_data_args"), dict) else {}

    def is_data(self, op, key, val=None):
        if key in self.locked.get(op, ()): return False
        if key in self.data.get(op, ()): return True
        x = self.k.get((op, key))
        if x is None:
            try: return HC.arg_kind(op, key, val, self.tc) in DATA_KINDS
            except Exception: return False
        if not (x["kinds"] & set(DATA_KINDS)) or (x["kinds"] - set(DATA_KINDS) - {None}): return False
        return x["unseen"] or len(x["seen"]) != 1

    def data_keys(self, st):
        return {k for k, v in (st.get("args") or {}).items() if self.is_data(st.get("op"), k, v)}

    def sig(self, st):
        a = st.get("args") or {}; dk = self.data_keys(st)
        return (st.get("op"), tuple(sorted(a)), tuple(sorted((k, _j(v)) for k, v in a.items() if k not in dk)))

    def is_content(self, st):
        a = st.get("args") or {}
        return bool(a) and all(self.is_data(st.get("op"), k, v) for k, v in a.items())


def _leave_ops(tc):
    return set(HC.nav_set(tc)) | set(HC.life_set(tc)) | {"navigate"}


def pre_tail(steps, kinds, tc):
    lv = _leave_ops(tc); last = -1
    for i, s in enumerate(steps or []):
        if s.get("op") in lv: last = i
    return [s for s in (steps or [])[last + 1:] if not kinds.is_content(s)]


def _seg_start(steps, p, tc, page=None):
    lv = _leave_ops(tc)
    for k in range(p - 1, -1, -1):
        s = steps[k]
        if s.get("op") in lv or (page is not None and s.get("page") not in (None, page)): return k + 1
    return 0


def _graft(rs, st, kinds, page):
    a = copy.deepcopy(rs.get("args") or {})
    if st is not None and st.get("op") == rs.get("op"):
        sa = st.get("args") or {}
        for k in kinds.data_keys(rs):
            if k in sa: a[k] = copy.deepcopy(sa[k])
    out = {"page": page, "op": rs["op"], "args": a}
    if st is not None and "check" in st: out["check"] = st["check"]
    return out


def _ensure_before(steps, p, tail, kinds, tc, page):
    if not tail: return p, []
    s0 = _seg_start(steps, p, tc, page)
    sigs = [kinds.sig(t) for t in tail]; got = {}
    for k in range(s0, p):
        sg = kinds.sig(steps[k])
        if sg in sigs and sg not in got: got[sg] = k
    if [kinds.sig(x) for x in steps[p - len(tail):p]] == sigs and p - len(tail) >= s0: return p, []
    keep = [steps[got[sg]] if sg in got else None for sg in sigs]
    for k in sorted(got.values(), reverse=True): steps.pop(k); p -= 1
    ins = [_graft(t, None, kinds, page) if keep[n] is None else dict(keep[n], page=keep[n].get("page") or page) for n, t in enumerate(tail)]
    for x in ins: x.pop("check", None)
    steps[p:p] = ins
    miss = [t for n, t in enumerate(tail) if keep[n] is None]
    return p + len(ins), (["补前置 %s" % ",".join("%s %s" % (t["op"], _j(t.get("args"))[:60]) for t in miss)] if miss else ["前置挪到写步前"])


def write_positions(steps, rec, kinds, wop, wpg):
    same = [i for i, s in enumerate(steps) if s.get("op") == wop and s.get("page") in (wpg, None)]
    rw = [x for x in rec["write"] if x["op"] == wop]
    if not same or not rw: return []
    wsig = {kinds.sig(x) for x in rw}
    hit = [i for i in same if kinds.sig(steps[i]) in wsig]
    if hit: return hit
    def overlap(st):
        a = st.get("args") or {}
        return sum(1 for x in rw for k, v in (x.get("args") or {}).items() if k not in kinds.data_keys(x) and k in a and _j(a[k]) == _j(v))
    hit = [i for i in same if overlap(steps[i]) > 0]
    if hit: return hit
    return same if len(same) == 1 else []


def conform(sc, d, cat=None, tc=None, kinds=None):
    tc = tc or {}; rec = receipt_of(d)
    if rec is None: return sc, ["no_receipt"]
    kinds = kinds or Kinds(cat, tc)
    sc = copy.deepcopy(sc); steps = sc.get("steps") or []; notes = []
    for k, s in enumerate(steps):
        if isinstance(s, dict): s["_oi"] = k
    n_orig = len(steps)
    cur = None
    for s in steps:
        cur = s.get("page") or cur
        s.setdefault("page", cur)
    nav = set(HC.nav_set(tc)) | {"navigate"}
    if any(s.get("op") in nav for s in steps):
        notes.append("去掉导航步 %d 个(按 page 自动插)" % sum(1 for s in steps if s.get("op") in nav)); steps = [s for s in steps if s.get("op") not in nav]
    wpg, rpg = d.get("writer_page"), d.get("reader_page")
    wop = d.get("writer_op") or rec["write"][0]["op"]
    lv = _leave_ops(tc)
    wsig = {kinds.sig(x) for x in rec["write"]}
    pos = write_positions(steps, rec, kinds, wop, wpg)
    if not pos: return None, "no_write_step:%s" % wop
    tail = [x for x in pre_tail(rec["setup"], kinds, tc) if kinds.sig(x) not in wsig]
    for i in reversed(pos):
        st = steps[i]
        new = [_graft(rw, st if rw["op"] == st.get("op") else None, kinds, st.get("page") or wpg) for rw in rec["write"]]
        if "check" in st: new[-1]["check"] = st["check"]
        _inherit(new, st)
        if [kinds.sig(x) for x in new] != [kinds.sig(st)]: notes.append("写步 %d 改成回执结构 %s" % (i + 1, "; ".join("%s %s" % (x["op"], _j(x["args"])[:80]) for x in new)))
        steps[i:i + 1] = new
        _, nn = _ensure_before(steps, i, tail, kinds, tc, st.get("page") or wpg); notes += nn
    rnon = [x for x in rec["read"] if x.get("op") not in lv]
    if rnon:
        last_w = max(i for i, s in enumerate(steps) if kinds.sig(s) in wsig)
        rsig = [kinds.sig(x) for x in rnon]
        after = [kinds.sig(s) for s in steps[last_w + 1:]]
        it = iter(after)
        if not all(any(a == sg for a in it) for sg in rsig):
            j = next((k for k in range(last_w + 1, len(steps)) if steps[k].get("page") in (rpg, None) and steps[k].get("op") == rnon[-1]["op"]), None)
            if j is not None:
                st = steps[j]; new = [_graft(x, st if x["op"] == st.get("op") else None, kinds, rpg) for x in rnon]
                new[-1]["check"] = True; _inherit(new, st); steps[j:j + 1] = new; notes.append("读步 %d 改成回执结构" % (j + 1))
            else:
                j = next((k for k in range(last_w + 1, len(steps)) if steps[k].get("page") in (rpg,) and steps[k].get("check")), len(steps))
                new = [_graft(x, None, kinds, rpg) for x in rnon]; new[-1]["check"] = True
                steps[j:j] = new; notes.append("补回执读步 %s" % ",".join(x["op"] for x in rnon))
    rm = remap_logic_spec(sc, steps, n_orig)
    if rm: notes.append("logic_spec 下标重映射 %s" % rm)
    for s in steps:
        if isinstance(s, dict): s.pop("_oi", None)
    sc["steps"] = steps
    sc["_receipt"] = {"rep_edge": d.get("rep_edge"), "dep_id": d.get("dep_id"), "conformed": notes, "v": VERSION}
    return sc, notes


def _inherit(new, st):
    if not new or not isinstance(st, dict) or "_oi" not in st: return
    k = max([n for n, x in enumerate(new) if x.get("op") == st.get("op")] or [len(new) - 1])
    new[k]["_oi"] = st["_oi"]


def remap_logic_spec(sc, steps, n_orig):
    pos = {s["_oi"]: n for n, s in enumerate(steps) if isinstance(s, dict) and "_oi" in s}
    if not pos: return {}
    keep = sorted(pos)
    def m(i):
        if not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= n_orig: return i
        if i in pos: return pos[i]
        nxt = [k for k in keep if k > i]
        return pos[nxt[0]] if nxt else pos[keep[-1]]
    ch = {}
    def mm(i):
        j = m(i)
        if j != i: ch[str(i)] = j
        return j
    for ls in sc.get("logic_spec") or []:
        if not isinstance(ls, dict): continue
        for k in ("step", "target"):
            if k in ls: ls[k] = mm(ls[k])
        for k in ("steps", "drop"):
            if isinstance(ls.get(k), list): ls[k] = [mm(x) for x in ls[k]]
        if isinstance(ls.get("blocks"), list):
            ls["blocks"] = [[mm(x) for x in b] if isinstance(b, list) else b for b in ls["blocks"]]
    return ch


def receipt_prompt(d, kinds):
    rec = receipt_of(d)
    if rec is None: return ""
    def fmt(xs):
        return "\n".join("    %s %s%s" % (x["op"], _j(x.get("args")), ("   (data args you may change: %s)" % ",".join(sorted(kinds.data_keys(x))) if kinds.data_keys(x) else "")) for x in xs) or "    (none)"
    return ("\nVERIFIED STEPS (this exact sequence was signed on the real app — copy its structure: same ops, same argument keys, same control "
            "identifiers / selectors / labels / menu items, and keep every preceding menu-opening / option-revealing / copy step right before the write; "
            "only the data args listed may change (new object / new input). Do not invent selectors or controls that are not listed here or in the catalog; "
            "navigation steps are inserted automatically — "
            "do not write them, use the step's page instead):\n  setup:\n%s\n  write:\n%s\n  read:\n%s\n"
            % (fmt(rec["setup"]), fmt(rec["write"]), fmt(rec["read"])))


BASE_MARK = re.compile(r"步号\s*([01])\s*起")


def reason_base(reason, base=None):
    m = BASE_MARK.search(str(reason or ""))
    if m: return int(m.group(1))
    return base if base in (0, 1) else 1


def probe_base(app, tid, probe_dir="oracle_generation_probe"):
    try:
        o = json.load(open(os.path.join(app, probe_dir, "%s.json" % tid), encoding="utf-8"))
    except Exception:
        return None
    bs = set()
    for r in o.get("runs") or []:
        if r.get("op_err_base") in (0, 1): bs.add(r["op_err_base"])
        bs |= {e.get("i_base") for e in r.get("op_errors") or [] if isinstance(e, dict) and e.get("i_base") in (0, 1)}
    return bs.pop() if len(bs) == 1 else None


def failing_steps(reason, base=None):
    r = str(reason or "")
    if "op_errors" not in r: return []
    off = 1 - reason_base(r, base)
    out = []
    for n, op in STEP_RX.findall(r):
        x = (int(n) + off, op)
        if x not in out: out.append(x)
    return out


def opfail_design(task, reason, deps, kinds, tc=None, base=None):
    tc = tc or {}
    fs = failing_steps(reason, base)
    if not fs: return False, ""
    recs = [r for r in (receipt_of(deps.get(x)) for x in (task or {}).get("heldout_dep_ids") or []) if r]
    if not recs: return False, "依赖无回执"
    steps = (task or {}).get("clean_steps") or []
    allsig = {}
    lv = _leave_ops(tc)
    for r in recs:
        for k, x in enumerate(r["setup"]): allsig.setdefault(kinds.sig(x), []).append(pre_tail(r["setup"][:k], kinds, tc))
        tail = pre_tail(r["setup"], kinds, tc)
        for x in r["write"]: allsig.setdefault(kinds.sig(x), []).append(tail)
        for k, x in enumerate(r["read"]): allsig.setdefault(kinds.sig(x), []).append(pre_tail(r["read"][:k], kinds, tc))
    bad, judged = [], 0
    for n, op in fs:
        i = n - 1
        if not (0 <= i < len(steps)) or steps[i].get("op") != op: continue
        judged += 1
        sg = kinds.sig(steps[i])
        if sg not in allsig:
            bad.append("#%d %s %s 不是回执里的步骤(或参数结构不符)" % (n, op, _j(steps[i].get("args"))[:80])); continue
        s0 = _seg_start(steps, i, tc)
        have = {kinds.sig(s) for s in steps[s0:i]}
        if all(any(kinds.sig(y) not in have for y in pre) for pre in allsig[sg]):
            pre = min(allsig[sg], key=lambda p_: sum(1 for y in p_ if kinds.sig(y) not in have))
            bad.append("#%d %s 漏了回执前置步 %s" % (n, op, "、".join("%s %s" % (y["op"], _j(y.get("args"))[:50]) for y in pre if kinds.sig(y) not in have)))
    if not judged: return False, "失败步号对不上题步"
    if not bad: return False, "失败步都在回执里"
    return True, "失败步与签收回执不符(设计失败,不计次):" + "; ".join(bad)[:400]


def check_book(app, apply=False, include_withdrawn=True):
    import gapbook as GB
    tc = HC.norm_tc(json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8")))
    cat = HC.load_catalog(app, tc) or {}
    deps = {d.get("dep_id"): d for d in cat.get("deps") or []}; K = Kinds(cat, tc)
    rows = []
    def task(tid):
        p = os.path.join(app, "tasks", "pipe", "%s.json" % tid)
        if not os.path.exists(p): return None
        x = json.load(open(p, encoding="utf-8")); return x[0] if isinstance(x, list) else x
    with GB.locked(app):
        B = GB.Book(app); mx = int(B.d.get("max_attempts") or GB.MAX_ATTEMPTS); touched = set()
        for gid, g in B.gaps.items():
            for a in g.get("attempts") or []:
                if a.get("stage") not in ("sign", "sign_fail") or "op_errors" not in str(a.get("reason") or ""): continue
                if not include_withdrawn and not a.get("counted"): continue
                for tid in a.get("tasks") or []:
                    t = task(tid)
                    if t is None: rows.append((gid, tid, a.get("dispatch"), a.get("counted"), None, "题文件缺失")); continue
                    ok, why = opfail_design(t, a.get("reason"), deps, K, tc, base=probe_base(app, tid))
                    rows.append((gid, tid, a.get("dispatch"), a.get("counted"), ok, why))
                    if ok and apply and a.get("counted"):
                        a["counted"] = False; a["withdrawn"] = "%s 撤回:%s" % (GB.now(), why[:200]); touched.add(gid)
        for gid in touched:
            g = B.gaps[gid]; g["n_attempts"] = sum(1 for x in g["attempts"] if x.get("counted"))
            if g["status"] == "waiver_proposed" and g["n_attempts"] < mx:
                B.set_status(g, "open", "撤回与回执不符的签收计次后 %d 次 < %d,回 open" % (g["n_attempts"], mx)); g.pop("waiver_evidence", None)
            B.route_agent(gid, "签收失败步与回执不符(设计失败)")
            g["log"].append([GB.now(), "withdraw_opfail_receipt", "撤回与回执不符的签收计次,现计 %d 次,改派 agent" % g["n_attempts"]])
        if apply and touched: B.save()
    return rows, sorted(touched)


def main():
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["opfail"]); ap.add_argument("--app", default=".")
    ap.add_argument("--apply", action="store_true", help="撤回判为设计失败且仍计次的尝试(缺省只打印)")
    a = ap.parse_args(); app = os.path.abspath(a.app)
    rows, touched = check_book(app, a.apply)
    for r in rows: print("%s %s %s counted=%s design=%s %s" % (r[0], r[1], r[2], r[3], r[4], str(r[5])[:240]))
    n = sum(1 for r in rows if r[4]); print("op_errors 签收记录 %d 条:判设计失败 %d、照常计次 %d;%s %d 个缺口" % (len(rows), n, len(rows) - n, "已撤回" if a.apply else "可撤回(加 --apply)", len(touched) if a.apply else len({r[0] for r in rows if r[4] and r[3]})))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
