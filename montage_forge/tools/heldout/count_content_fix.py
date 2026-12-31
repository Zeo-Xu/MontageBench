#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""count_content_fix.py — Count-assertion content-pairing checker and offline fixer.

 check: reports tasks that assert counts without a matching content assertion (per tier_config.count_content_scope, default task).
 Exit codes: 0 clean or report-only (frozen bundle); 3 hits found in enforce mode.
 fix: adds an eq content assertion from verified 2-run states without adding steps or re-signing.
 Default is dry-run; --apply backs up tasks/ledger.json under logs/count_content/backup_<ts>/ and emits a review subset.
Usage:
  count_content_fix.py check --app . [--src heldout|showcase|all] [--scope task|read|strict] [--json out.json]
  count_content_fix.py fix --app . [--apply] [--allow-frozen] [--only id,…] [--src …] [--out report.json]
"""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, json, os, shutil, sys, time
import count_content as CC


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d


def _dump(o, p):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    tmp = "%s.tmp%d" % (p, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, p)


def ts(): return time.strftime("%Y-%m-%d %H:%M:%S")


def load_ledger(app, rel):
    raw = _load(os.path.join(app, rel), [])
    L = raw.get("tasks") if isinstance(raw, dict) else raw
    return raw, [t for t in (L or []) if isinstance(t, dict)]


def pick(L, src, only):
    want = set(x for x in (only or "").split(",") if x)
    out = []
    for t in L:
        if t.get("inj_of"): continue
        if src == "heldout" and t.get("src") != "heldout": continue
        if src == "showcase" and t.get("src") != "showcase": continue
        if want and t.get("id") not in want: continue
        out.append(t)
    return out


def _oc(app):
    try:
        import oracle_contract as OC
        OC.use_app(app); return OC
    except Exception:
        return None


def cmd_check(a):
    app = os.path.abspath(a.app); tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    raw, L = load_ledger(app, a.ledger); T = pick(L, a.src, a.only)
    m, why = CC.mode(app, tc)
    if m == "off": print("count_content: %s，不查" % why); return 0
    runs = CC.runs_of_dirs(app)
    r = CC.scan(T, tc, (lambda tid: (runs(tid)[1] or [None])[0]), app, scope=a.scope)
    blk, rep = (list(r["items"]), []) if m == "enforce" else ([], list(r["items"]))
    print("count_content[%s] %s 题;计数字段 %s(%s);口径 scope=%s;mode=%s(%s)" % (a.src, len(T), r["pairs"], r["pairs_src"], r["scope"], m, why))
    if r["dropped"]: print("  presentation / 界面计数不计分、不查:%s" % r["dropped"])
    print("  有计数断言的题 %d;只断言计数、没配内容 %d 题 / %d 条 %s" % (r["n_tasks_with_count"], r["n_tasks"], r["n"], r["by_field_tasks"]))
    print("  拦 %d 条(%d 题);只报告 %d 条(%d 题)" % (len(blk), len({x["task"] for x in blk}), len(rep), len({x["task"] for x in rep})))
    for tid, ls in list(CC.task_lines(blk or rep).items())[:20]: print("   -", tid, ls[0][:200])
    if a.json: _dump(dict(r, mode=m, mode_why=why, blocked=blk, reported=rep), a.json)
    return 3 if blk else 0


def eval_check_fn(app, OC, tc):
    """补出的断言:① 各趟读值上用 oracle_contract 自判必过;② 加到题副本上跑 heldout/judge_selfcheck.scan(held-out 同口径,不写盘),
    新断言有问题(env_bound / 日期不可平移 / _nv / 整值过大 …)→ 不补"""
    import copy
    try:
        import judge_selfcheck as JS
    except Exception:
        JS = None
    def f(t, new, runs, test_id):
        if OC is not None:
            try:
                if hasattr(OC, "set_task"): OC.set_task(t)
                k = int(new["at"])
                for i, r in enumerate(runs):
                    before = {"snap": r[k - 1] if k >= 1 else {}, "show": set()}; after = {"snap": r[k], "show": set()}
                    if not OC.eval_assert(new, before, after): return False, "补出的断言在签收读值上自判不过(第 %d 趟)" % (i + 1)
            except Exception as e:
                return False, "补出的断言自判没跑成 %s: %s" % (type(e).__name__, e)
        if JS is not None:
            try:
                c = copy.deepcopy(t); idx = None
                for tt in c.get("tests") or []:
                    if tt.get("id") == test_id: tt.setdefault("logic", []).append(dict(new)); idx = len(tt["logic"]) - 1; break
                why = sorted({w for i in JS.scan(app, [c], tc=tc)["items"] if i["test"] == test_id and int(i["idx"]) == idx and i.get("kind", "logic") == "logic"
                              for w in i.get("why") or []})
                if why: return False, "补出的断言判卷自检不过(%s)" % ",".join(why)
            except Exception as e:
                return False, "补出的断言判卷自检没跑成 %s: %s" % (type(e).__name__, e)
        return True, ""
    return f


def cmd_fix(a):
    app = os.path.abspath(a.app); tc = _load(os.path.join(app, "tier_config.json"), {}) or {}
    if a.apply and CC.frozen(app) and not a.allow_frozen:
        print("count_content fix:%s 是冻结包(有 FREEZE_NOTE.md);--apply 会改包内题目与 hash。只在整棵复制的副本上用,并加 --allow-frozen" % app, file=sys.stderr); return 2
    raw, L = load_ledger(app, a.ledger); T = pick(L, a.src, a.only)
    runs = CC.runs_of_dirs(app); OC = _oc(app)
    r = CC.scan(T, tc, (lambda tid: (runs(tid)[1] or [None])[0]), app, scope=a.scope)
    fp = CC.fix_plan(T, tc, runs, app, items=r["items"], eval_check=eval_check_fn(app, OC, tc), scope=r["scope"])
    fx, mn, cv = fp["fixable"], fp["manual"], fp["covered"]
    ft, mt = {x["task"] for x in fx}, {x["task"] for x in mn}
    print("count_content fix[%s] %s:命中 %d 题 / %d 条(scope=%s,计数字段来源 %s)" % ("apply" if a.apply else "dry-run", app, r["n_tasks"], r["n"], r["scope"], r["pairs_src"]))
    print("  能自动补 %d 条(同一读点 %d、同题其它读点 %d),补上后同题同类计数断言随之配上 %d 条;补不了 %d 条" % (
        len(fx), sum(1 for x in fx if x["read"] == "same"), sum(1 for x in fx if x["read"] == "other"), len(cv), len(mn)))
    print("  题:全部能补 %d、部分能补 %d、只能人工 %d" % (len(ft - mt), len(ft & mt), len(mt - ft)))
    why = collections.Counter(_reason_kind(x["reason"]) for x in mn)
    if mn:
        print("  补不了的原因:%s" % dict(why))
        for x in mn[:30]: print("   - %s %s %s@%s(%s):%s" % (x["task"], x["test"], x["path"], x["at"], "、".join(x["what"]), x["reason"][:220]))
    for x in fx[:a.show]: print("   + %s %s %s@%s → %s@%s eq %s" % (x["task"], x["test"], x["path"], x["at"], x["add"]["path"], x["add"]["at"], json.dumps(x["add"]["value"], ensure_ascii=False)[:100]))
    rep = {"version": CC.VERSION, "ts": ts(), "app": app, "apply": bool(a.apply), "scope": r["scope"], "pairs_src": r["pairs_src"], "pairs": r["pairs"],
           "hits_tasks": r["n_tasks"], "hits": r["n"], "by_field_tasks": r["by_field_tasks"], "fixable": fx, "covered": cv, "manual": mn,
           "manual_reasons": dict(why), "tasks_fixable": sorted(ft - mt), "tasks_partial": sorted(ft & mt), "tasks_manual": sorted(mt - ft)}
    if a.apply and fx:
        stamp = time.strftime("%Y%m%d_%H%M%S"); d = os.path.join(app, "logs", "count_content")
        bk = os.path.join(d, "backup_%s" % stamp, os.path.dirname(a.ledger)); os.makedirs(bk, exist_ok=True)
        shutil.copy2(os.path.join(app, a.ledger), os.path.join(bk, os.path.basename(a.ledger)))
        by = {t.get("id"): t for t in L}; per = collections.defaultdict(list)
        for x in fx: per[x["task"]].append(x)
        changed = []
        for tid, xs in per.items():
            t = by[tid]; s0 = OC.task_sha(t) if OC else None
            n = CC.apply_fix(t, xs)
            t["count_content_fix"] = {"ts": ts(), "version": CC.VERSION, "added": n, "fields": sorted({x["add"]["path"] for x in xs})}
            s1 = OC.task_sha(t) if OC else None
            changed.append({"task": tid, "added": n, "task_sha_old": s0, "task_sha_new": s1, "review_sha": (t.get("llm_review") or {}).get("task_sha")})
        _dump(raw, os.path.join(app, a.ledger))
        sub = os.path.join(d, "review_subset_%s.json" % stamp); _dump([by[c["task"]] for c in changed], sub)
        rep.update({"changed": changed, "backup": os.path.relpath(bk, app), "review_subset": os.path.relpath(sub, app)})
        _dump(rep, os.path.join(d, "FIX_%s.json" % stamp))
        print("  已写 %s(%d 题加 %d 条断言);备份 %s;报告 logs/count_content/FIX_%s.json" % (a.ledger, len(changed), sum(c["added"] for c in changed), rep["backup"], stamp))
        print("  task_sha 变了 %d 题 → 要重新审题(子集账本): montage-forge heldout review --app . --ledger %s" % (
            sum(1 for c in changed if c["task_sha_old"] != c["task_sha_new"]), rep["review_subset"]))
        print("  og results 的逐断言明细不含新断言(没重签);判卷按题目 tests 重新求值,不读 results")
    if a.out: _dump(rep, a.out); print("  报告 → %s" % a.out)
    return 5 if mn else 0


def _reason_kind(s):
    if "没有签收读值" in s: return "没有签收读值"
    if "只有 1 趟" in s: return "只有 1 趟读值"
    if "自判不过" in s: return "补出的断言自判不过"
    if "判卷自检不过" in s: return "补出的断言判卷自检不过"
    if "不可见" in s: return "同一读点内容不可见(_nv)"
    if "两趟不一致" in s: return "两趟不一致"
    if "不是同一个" in s: return "内容视图对象与计数对象不同"
    if "为空" in s: return "内容为空"
    if "整值" in s: return "内容项数过多(要拆)"
    return "其它"


def main(argv=None):
    ap = argparse.ArgumentParser(description="计数断言配内容断言(A4):check 只报告 / fix 离线补断言")
    ap.add_argument("cmd", choices=["check", "fix"]); ap.add_argument("--app", default="."); ap.add_argument("--ledger", default="tasks/ledger.json")
    ap.add_argument("--src", default="heldout", choices=["heldout", "showcase", "all"]); ap.add_argument("--only", default="")
    ap.add_argument("--scope", default=None, choices=list(CC.SCOPES), help="缺省 tier_config.count_content_scope,再缺省 task")
    ap.add_argument("--json"); ap.add_argument("--out"); ap.add_argument("--apply", action="store_true"); ap.add_argument("--allow-frozen", action="store_true")
    ap.add_argument("--show", type=int, default=5, help="fix:打印前 N 条补出的断言")
    a = ap.parse_args(argv)
    if not os.path.exists(os.path.join(os.path.abspath(a.app), a.ledger)): print("没有 %s" % a.ledger, file=sys.stderr); return 2
    return cmd_check(a) if a.cmd == "check" else cmd_fix(a)


if __name__ == "__main__":
    sys.exit(main())
