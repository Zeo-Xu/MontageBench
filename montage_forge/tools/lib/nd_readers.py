#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os

TC_KEY = "nondeterministic_readers"
KINDS = ("index_lag", "async_refresh", "external", "other")
ASSERT_KINDS = ("value", "flip")


def path_root(a):
    return ((a or {}).get("path") or "<reach>").split("/")[0]


def reader_at(task, at):
    try:
        i = int(at)
    except (TypeError, ValueError):
        return None
    sp = (task or {}).get("step_pages") or []
    return sp[i - 1] if 1 <= i <= len(sp) else None


def _match_reader(page, declared):
    if not page or not declared:
        return False
    if page == declared:
        return True
    return "@" not in declared and page.split("@")[0] == declared


def load(app, tc):
    raw = (tc or {}).get(TC_KEY)
    if raw in (None, "", [], {}):
        return [], []
    errs, out = [], []
    if not isinstance(raw, list):
        return [], ["tier_config.%s 必须是数组(实际 %s)" % (TC_KEY, type(raw).__name__)]
    for i, e in enumerate(raw):
        tag = "%s[%d]" % (TC_KEY, i)
        if not isinstance(e, dict):
            errs.append("%s: 每一项必须是对象 {reader, kind, evidence, …}(实际 %s)" % (tag, type(e).__name__)); continue
        rd = (e.get("reader") or "").strip()
        ev = (e.get("evidence") or "").strip()
        kind = (e.get("kind") or "").strip()
        bad = []
        if not rd:
            bad.append("缺 reader(页名或 页@视图)")
        elif "*" in rd or "?" in rd:
            bad.append("reader 不许用通配 %r(逐个列出,通配会误伤确定性读端)" % rd)
        if kind not in KINDS:
            bad.append("kind=%r 不在 %s 里" % (kind or None, list(KINDS)))
        if not ev:
            bad.append("**缺 evidence** —— 没有落盘证据路径的登记项无效(不接受口头 / 终端读数)")
        else:
            p = ev if os.path.isabs(ev) else os.path.join(app or ".", ev)
            if not os.path.exists(p):
                bad.append("evidence 指的文件不存在:%s(写了路径却打不开 = 引用悬空)" % ev)
        pr = e.get("path_roots")
        if pr is not None:
            if not isinstance(pr, list) or not all(isinstance(x, str) and x and "*" not in x for x in pr):
                bad.append("path_roots 必须是非空字符串数组、不含通配(实际 %r)" % (pr,))
        if bad:
            errs.append("%s(reader=%s): %s" % (tag, rd or "?", ";".join(bad)))
            continue
        out.append({"reader": rd, "kind": kind, "evidence": ev,
                    "path_roots": list(pr) if pr else [], "note": e.get("note") or ""})
    return out, errs


def hits(task, entries):
    out = []
    if not entries:
        return out
    for t in (task or {}).get("tests") or []:
        for i, a in enumerate(t.get("logic") or []):
            if not isinstance(a, dict) or a.get("kind") not in ASSERT_KINDS:
                continue
            page = reader_at(task, a.get("at"))
            if not page:
                continue
            root = path_root(a)
            for e in entries:
                if not _match_reader(page, e["reader"]):
                    continue
                if e["path_roots"] and root not in e["path_roots"]:
                    continue
                out.append((t.get("id", "?"), i, page, a.get("path"), e))
                break
    return out


def reader_issues(task, entries):
    out = []
    for tid, i, page, path, e in hits(task, entries):
        out.append("%s/logic[%d]: 读端 %s 已登记为**非确定性**(%s,证据 %s)—— 断言 path=%s 在真站上不可复现,"
                   "**改用同等语义的确定性读端**(就地读端:列表 / 详情 / 索引对象),不要绕经全局搜索或任何异步索引;"
                   "确实只能经它观测的,按 standards/POLICY.md 整族报豁免(**只豁免读端、不豁免写端**)"
                   % (tid, i, page, e["kind"], e["evidence"], path))
    return out


def summary(entries):
    return "非确定读端登记 %d 条:%s" % (
        len(entries), ";".join("%s(%s,证据 %s)" % (e["reader"], e["kind"], e["evidence"]) for e in entries)) \
        if entries else "非确定读端登记 0 条(不拦任何断言)"
