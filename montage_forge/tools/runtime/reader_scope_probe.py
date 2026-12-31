#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reader_scope_probe.py — 「读取范围一致性自检」第二层:**动态探针的检查脚本**(挂 stage 00)。

分工: 第一层静态 lint(`reader_scope_lint.py`)零依赖、适合日常开发；
这一层需要实时浏览器 / Forge VM 环境，用于 Stage 00 驱动读法验证。

怎么跑(两步，都在目标浏览器 / VM 上):
 1. 在浏览器里打开 `tools/runtime/reader_scope_fixture.html`(file:// 或本地起个静态服务都行)，**不要滚动**；
 2. 用该 app 自己的驱动读一次快照、把 JSON 存下来，然后:
 reader_scope_probe.py --snap <快照.json> [--vis-field _step_visible] [--mode report|blocking]
 驱动若把可见性放在别的键里，用 `--vis-field` 指定(缺省 `_step_visible`，与 SCHEMAS 一致)。

四条断言(与 fixture 里四个陷阱一一对应，**缺一不可**，「画面可见的都要读到、隐藏的不读」):
 ① 视口外但可见的内容**必须读到** —— 快照里要出现 OFFVIEW_OK
 ② `display:none` 的内容**必须读不到** —— 快照里不许出现 HIDDEN_MUST_NOT_READ
 ③ DOM 挂在模态之外、画面可见的浮层**必须读到** —— 快照里要出现 PORTAL_VISIBLE_OK
 ④ 有 v1/v2 回退的字段:读到的那一路**必须被标成可见** —— 读到 V2_FALLBACK_OK 时对应字段的可见标记不能是 False
另核一条基线:模态自身的文字 MODAL_OWN_TEXT_OK 要读到(读不到说明根本没读对页面,前面四条无从谈起)。

退出码:report 模式一律 0(缺省);blocking 模式有 FAIL → 2。库函数 `check(snap, vis_field=…)` → [结果行]。
"""
import argparse
import json
import os
import sys

MARKS = {
    "offview": "OFFVIEW_OK",
    "hidden": "HIDDEN_MUST_NOT_READ",
    "portal": "PORTAL_VISIBLE_OK",
    "v2": "V2_FALLBACK_OK",
    "own": "MODAL_OWN_TEXT_OK",
}
FIXTURE_MARK = "READER_SCOPE_FIXTURE_V1"


def _walk(v, path=""):
    """把快照里的所有字符串摊平成 [(路径, 文本)];路径第一段 = 字段名(用来定位 ④ 的可见标记)。"""
    if isinstance(v, str):
        yield path, v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _walk(x, "%s/%s" % (path, k) if path else str(k))
    elif isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            yield from _walk(x, "%s/%d" % (path, i) if path else str(i))


def _find(snap, mark, vis_field="_step_visible"):
    return [(p, t) for p, t in _walk({k: v for k, v in (snap or {}).items() if k != vis_field}) if mark in t]


def check(snap, vis_field="_step_visible"):
    """→ [{"id","ok","sev","why","where"}];ok=None = 判不了(算 FAIL 的前置缺失,单独报)"""
    out = []
    vis = (snap or {}).get(vis_field) or {}

    def add(i, ok, why, where=""):
        out.append({"id": i, "ok": ok, "why": why, "where": where})

    on_fixture = bool(_find(snap, FIXTURE_MARK, vis_field))
    add("0 基线:读的确实是 fixture 页", on_fixture, "快照里%s %s" % ("有" if on_fixture else "**没有**", FIXTURE_MARK))
    own = _find(snap, MARKS["own"], vis_field)
    add("0 基线:模态自身文字读到", bool(own), "MODAL_OWN_TEXT_OK %s" % ("读到" if own else "**没读到** —— 先确认读的是这一页、模态确实开着"),
        ";".join(p for p, _ in own[:3]))
    offv = _find(snap, MARKS["offview"], vis_field)
    add("① 视口外但可见 → 必须读到", bool(offv),
        "OFFVIEW_OK %s" % ("读到" if offv else "**没读到** —— 读法在按视口过滤(与 reach 读口径冲突)"),
        ";".join(p for p, _ in offv[:3]))
    hid = _find(snap, MARKS["hidden"], vis_field)
    add("② display:none → 必须读不到", not hid,
        "HIDDEN_MUST_NOT_READ %s" % ("没读到(对)" if not hid else "**被读进来了** —— 典型原因:克隆节点取 innerText,脱离页面的克隆不计 CSS"),
        ";".join(p for p, _ in hid[:3]))
    por = _find(snap, MARKS["portal"], vis_field)
    add("③ DOM 在模态外、画面可见的浮层 → 必须读到", bool(por),
        "PORTAL_VISIBLE_OK %s" % ("读到" if por else "**没读到** —— 读法以 DOM 归属为界(画面可见即须读到)"),
        ";".join(p for p, _ in por[:3]))
    v2 = _find(snap, MARKS["v2"], vis_field)
    if not v2:
        add("④ v1/v2 回退字段的可见标记跟随实际读到的那一路", False,
            "V2_FALLBACK_OK **没读到** —— 回退那一路根本没读(可见内容漏读)")
    else:
        bad = []
        for p, _ in v2:
            root = p.split("/")[0]
            for key in (root, root.replace("_v2", "").replace("_V2", "")):
                if key in vis and vis[key] is False:
                    bad.append("%s(读到值但 %s.%s=False)" % (p, vis_field, key))
        add("④ v1/v2 回退字段的可见标记跟随实际读到的那一路", not bad,
            "读到 V2_FALLBACK_OK 且可见标记一致" if not bad else "**可见内容被标成不可见**:" + ";".join(bad),
            ";".join(p for p, _ in v2[:3]))
    return out


def report(rows, mode="report"):
    bad = [r for r in rows if not r["ok"]]
    for r in rows:
        print("  %-4s %s —— %s%s" % ("ok" if r["ok"] else "FAIL", r["id"], r["why"], ("  @%s" % r["where"]) if r["where"] else ""))
    print("reader_scope_probe: %d/%d 通过;模式=%s%s" % (len(rows) - len(bad), len(rows), mode,
          "(report:只报告、退出码 0)" if mode == "report" else ""))
    return 2 if (bad and mode == "blocking") else 0


def main():
    ap = argparse.ArgumentParser(description="Dynamic reader-scope probe against reader_scope_fixture.html")
    ap.add_argument("--app", default=None, help="Optional app workspace directory (resolves relative --snap under --app)")
    ap.add_argument("--snap", required=True, help="Snapshot JSON captured by the app driver on reader_scope_fixture.html")
    ap.add_argument("--vis-field", default="_step_visible")
    ap.add_argument("--mode", default="report", choices=("report", "blocking"))
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    snap_path = a.snap
    if a.app and not os.path.isabs(snap_path):
        cand = os.path.join(os.path.abspath(a.app), snap_path)
        if os.path.isfile(cand):
            snap_path = cand
    snap = json.load(open(snap_path, encoding="utf-8"))
    if isinstance(snap, list):                     # Whole-run snapshots: take the last frame (fixture has 1 step)
        snap = snap[-1] if snap else {}
    rows = check(snap, a.vis_field)
    rc = report(rows, a.mode)
    if a.json:
        json.dump({"snap": snap_path, "mode": a.mode, "rc": rc, "rows": rows}, open(a.json, "w"), ensure_ascii=False, indent=1)
    sys.exit(rc)


if __name__ == "__main__":
    main()
