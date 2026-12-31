#!/usr/bin/env python3
import copy, itertools, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake as F                                   # noqa: F401  (sys.path)
import sign as S
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))


class Sim:
    DRIVER_VERSION = "sim-1"
    _tick = itertools.count()
    @classmethod
    def driver_sig(cls, fields=None): return "ds:sim"
    def __init__(self): self.reset()
    def reset(self):
        self.st = {"tasks": [], "done": [], "sel": None, "popup": False, "tags": None, "page": "main"}
        self.persist = None
    def do(self, op, args):
        s = self.st
        if op == "add": s["tasks"].append(args["title"])
        elif op == "complete":
            t = args["title"]; s["tasks"].remove(t); s["done"].append(t)
        elif op == "popup": s["popup"] = True
        elif op == "tag": s["tags"] = (s["tags"] or []) + [args["name"]]
        elif op == "nav":
            if args["v"] == "tags" and s["tags"] is None: raise RuntimeError("tags view not reachable")
            s["page"] = args["v"]
            if args["v"] == "detail" and s["tasks"]: s["sel"] = s["tasks"][0]
        elif op == "reload": s["popup"] = False; s["page"] = s.get("page")
        else: raise RuntimeError("unknown op " + op)
    def snapshot(self):
        s = self.st
        return {"page": s["page"], "titles": list(s["tasks"]), "sel": s["sel"], "done": list(s["done"]), "popup": s["popup"],
                "tags": list(s["tags"] or []), "clock": next(self._tick)}


def cand(cid, writer, wsteps, view, fields, read, dist="other_view", setup=None):
    return {"cid": cid, "writer": "main::" + writer, "reader_view": view, "reader": None, "proj_fields": fields, "distance": dist,
            "setup_steps": setup if setup is not None else [{"op": "add", "args": {"title": "a"}}, {"op": "add", "args": {"title": "b"}}],
            "write_steps": wsteps, "read_steps": read, "sources": ["combo"]}

CW = [{"op": "complete", "args": {"title": "a"}}]
PW = [{"op": "popup", "args": {}}]
TW = [{"op": "tag", "args": {"name": "x"}}]
C = {}
for c in [cand("c_main", "complete", CW, "main", ["titles", "sel"], [{"op": "nav", "args": {"v": "main"}}], "same_page"),
          cand("c_done", "complete", CW, "completed", ["done"], [{"op": "nav", "args": {"v": "completed"}}]),
          cand("c_detail", "complete", CW, "detail", ["sel"], [{"op": "nav", "args": {"v": "detail"}}]),
          cand("c_reload", "complete", CW, "main@reload", ["titles"], [{"op": "nav", "args": {"v": "main"}}, {"op": "reload", "args": {}}], "reload"),
          cand("c_tags", "complete", CW, "tags", ["tags"], [{"op": "nav", "args": {"v": "tags"}}]),
          cand("p_main", "popup", PW, "main", ["popup"], [{"op": "nav", "args": {"v": "main"}}], "same_page"),
          cand("p_done", "popup", PW, "completed", ["done"], [{"op": "nav", "args": {"v": "completed"}}]),
          cand("p_reload", "popup", PW, "main@reload", ["popup"], [{"op": "nav", "args": {"v": "main"}}, {"op": "reload", "args": {}}], "reload"),
          cand("t_tags", "tag", TW, "tags", ["tags"], [{"op": "nav", "args": {"v": "tags"}}], setup=[]),
          cand("t_main", "tag", TW, "main", ["titles"], [{"op": "nav", "args": {"v": "main"}}], "same_page", setup=[]),
          cand("t_clock", "tag", TW, "clock", ["clock"], [{"op": "nav", "args": {"v": "main"}}], setup=[]),
          cand("solo", "complete", CW, "completed", ["done"], [{"op": "nav", "args": {"v": "completed"}}], setup=[{"op": "add", "args": {"title": "a"}}])]:
    C[c["cid"]] = c

def signer(): return S.Signer(S.MechRunner(Sim()))

s1 = signer(); single = {k: s1.sign_candidate(C[k]) for k in sorted(C)}
ck("单签:c_done dep / p_done no_dep / p_main dep / p_reload no_dep", single["c_done"] == "dep" and single["p_done"] == "no_dep" and single["p_main"] == "dep" and single["p_reload"] == "no_dep", single)
ck("单签:t_tags precondition、t_clock random", single["t_tags"] == "precondition" and single["t_clock"] == "random", single)

s2 = signer(); multi = s2.sign_cids(sorted(C), C, multi_read=True)
ck("一写多读结论与单签逐条一致", multi == single, {k: (single[k], multi.get(k)) for k in C if single[k] != multi.get(k)})
ck("一写多读真机趟数更少", s2.runs_total < s1.runs_total, (s2.runs_total, s1.runs_total))
rc = s2.receipts["c_done"]
ck("回执记组号 / 趟号 / 读取位置", rc.get("multi_read", {}).get("group", "").startswith("M") and rc["multi_read"]["read_at"]["with_a"] == rc["multi_read"]["pos"]
   and rc["multi_read"]["trips"]["with_a"].endswith(":w1") and "mr_with_a" in rc["modes"], rc.get("multi_read"))
order = rc["multi_read"]["order"]
ck("固定顺序:刷新类读视图排在最后", order.index("c_reload") == len([x for x in order]) - 1 or order[-1] == "c_reload", order)
ck("护栏:顺序依赖的位置(c_main)退回单签", "multi_read" not in s2.receipts["c_main"] and s2.mr_stats["fallback_order"] >= 1, (s2.mr_stats, s2.receipts["c_main"].get("modes")))
ck("护栏:被退回的位置结论仍与单签一致", multi["c_main"] == single["c_main"])
ck("对照趟扣掉翻页副作用(c_detail 与单签一致)", multi["c_detail"] == single["c_detail"], (multi["c_detail"], single["c_detail"]))
ck("基线读报错 → precondition(一写多读也能判)", multi["t_tags"] == "precondition")
ck("单条写端组走单签", "multi_read" not in s2.receipts["solo"])
s3 = signer(); s3.cand["c_done"] = {"verdict": "dep"}; out3 = s3.sign_cids(["c_done", "c_main"], C, multi_read=True)
ck("已签候选不重签", "c_done" not in out3 and "c_main" in out3, out3)
cls = {"EC1": {"order": ["c_done", "c_main"], "members": ["c_done", "c_main"], "rep": "c_done", "mode": "rep_review", "review": "c_main"},
       "EC2": {"order": ["p_done"], "members": ["p_done"], "rep": "p_done"}, "EC3": {"order": ["p_reload", "p_main"], "members": ["p_reload", "p_main"], "rep": "p_reload"}, "_meta": {}}
sa = signer(); ra = sa.sign_all(cls, C)
sb = signer(); sb.prefetch_classes(cls, C); rb = sb.sign_all(cls, C)
ck("类入口:一写多读预取后类结论与单签一致", {k: v["verdict"] for k, v in ra["classes"].items()} == {k: v["verdict"] for k, v in rb["classes"].items()}, (ra["classes"], rb["classes"]))
ck("verdicts._meta.multi_read 统计", (rb["_meta"].get("multi_read") or {}).get("groups", 0) >= 1, rb["_meta"])
class Bad(Sim):
    def do(self, op, args):
        if op == "complete": raise RuntimeError("boom")
        return Sim.do(self, op, args)
sbad = S.Signer(S.MechRunner(Bad())); ob = sbad.sign_cids(["c_done", "c_main"], C, multi_read=True)
ck("写报错 → 整组退回单签(probe_error)", set(ob.values()) == {"probe_error"} and sbad.mr_stats["fallback_write_err"] == 2, (ob, sbad.mr_stats))
with tempfile.TemporaryDirectory() as d:
    s4 = S.Signer(S.MechRunner(Sim()), out=d); s4.sign_cids(["c_done", "c_main", "c_detail"], C, multi_read=True)
    ck("回执落盘", os.path.exists(os.path.join(d, "sign_log", "c_done.json")))

bad = [r for r in R if not r[1]]
for n, ok, info in R: print("%s %s%s" % ("PASS" if ok else "FAIL", n, "" if ok else "  " + str(info)[:600]))
print("test_sign_multi: %d/%d" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
