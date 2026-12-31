#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""acceptance.py — Held-out acceptance summary report generator."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gapbook as GB  # noqa: E402

ACCEPTANCE_LINES = [
    ("GT 错误(盲审 30 题)", "< 5%(30 题允许错 1 题)"),
    ("GT 可疑", "< 5%"),
    ("判卷误判(占挂题)", "< 2%"),
    ("没有实质断言的有效 test", "< 5%"),
    ("浅题占比", "< 15%"),
    ("测到(严口径)", "≥ 85%，分母先扣凭证据豁免的测不了；原始测到率照报"),
    ("用到", "100%(凭证据豁免)"),
    ("深依赖", "100%(凭证据豁免)"),
    ("单个功能单位占比", "≤ max(40%, 2/单位数)"),
    ("题面泄露控件 id / 模板句", "0"),
]


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def blind(app):
    p = os.path.join(app, "logs", "heldout", "accept", "blind30_review.jsonl")
    if not os.path.exists(p):
        return None
    recs = {}
    for l in open(p, encoding="utf-8"):
        try:
            r = json.loads(l)
        except Exception:
            continue
        if r.get("id") and "gt_ok" in r:
            recs[r["id"]] = r
    n = len(recs)
    w = sum(1 for r in recs.values() if r.get("gt_ok") == "wrong")
    s = sum(1 for r in recs.values() if r.get("gt_ok") == "suspicious")
    return {"n": n, "wrong": w, "suspicious": s, "file": os.path.relpath(p, app)}


def build(app, misjudge=None, shallow=None, leak=None, G=None):
    tc = jload(os.path.join(app, "tier_config.json"), {}) or {}
    if G is None:
        G = jload(os.path.join(app, tc.get("heldout_ledger") or "logs/heldout_ledger.json"), {}) or {}
    Q = G.get("quality") or {}
    T = G.get("tested") or {}
    TQ = Q.get("tested") or {}
    U = G.get("used") or {}
    D = G.get("deps") or {}
    b = blind(app)
    rows = []

    def frac(s):
        try:
            k, n = [int(x) for x in str(s).split("/")]
            return k / n if n else None
        except Exception:
            return None

    rows.append(("GT 错误(盲审 30 题)", "< 5%", ("%d/%d" % (b["wrong"], b["n"])) if b else "待填(logs/heldout/accept/blind30_review.jsonl)", (b["wrong"] / b["n"] < 0.05) if b and b["n"] else None))
    rows.append(("GT 可疑", "< 5%", ("%d/%d" % (b["suspicious"], b["n"])) if b else "待填", (b["suspicious"] / b["n"] < 0.05) if b and b["n"] else None))
    rows.append(("判卷误判(占挂题)", "< 2%", misjudge or "待填(评测侧复核)", (frac(misjudge) < 0.02) if frac(misjudge) is not None else None))
    per = G.get("per_task") or {}
    nosub = [t for t, p in per.items() if p.get("has_subst") is False]
    rows.append(("没有实质断言的有效 test", "< 5%", "%d/%d 题(机检代理；盲审口径另报)" % (len(nosub), len(per)), (len(nosub) / max(1, len(per))) < 0.05 if per else None))
    rows.append(("浅题占比", "< 15%", shallow or "待填(1 页 / 1 签收点 / 1 test 且新输入未触发规则)", (frac(shallow) < 0.15) if frac(shallow) is not None else None))
    dr = TQ.get("deducted_rate", T.get("rate"))
    ex = TQ.get("exempt_with_evidence") or {}
    rows.append((
        "测到(严口径)", "≥ 85%(分母扣凭证据豁免的测不了)",
        "%s = %s；原始(不扣豁免) %s = %s；扣除 %d 项%s" % (
            TQ.get("deducted", "%s/%s" % (T.get("units_tested"), T.get("units_live"))), dr,
            TQ.get("raw", "?"), TQ.get("raw_rate"), len(ex),
            ("；豁免缺证据不扣 %d 项" % len(TQ.get("exempt_without_evidence") or {})) if TQ.get("exempt_without_evidence") else "",
        ),
        (dr is not None and dr >= 0.85),
    ))
    um = len(U.get("pages_missing") or []) + len(U.get("cells_missing") or []) + len(U.get("merged_groups_missing") or []) + len(U.get("lifecycle_missing") or [])
    rows.append((
        "用到", "100%(凭证据豁免)",
        "页 %s 缺 %d、格 %s 缺 %d、合并缺 %d、生命周期缺 %d；已用豁免 %s" % (
            U.get("pages"), len(U.get("pages_missing") or []), U.get("cells"), len(U.get("cells_missing") or []),
            len(U.get("merged_groups_missing") or []), len(U.get("lifecycle_missing") or []), (G.get("waivers") or {}).get("consumed"),
        ),
        um == 0,
    ))
    rows.append(("深依赖", "100%(凭证据豁免)", "%s/%s(严口径: T 题有跨视图实质断言)" % (D.get("covered_strict"), D.get("total")), not D.get("missing")))
    rows.append(("单个功能单位占比", "≤ max(40%%, 2/单位数) = %s" % T.get("evenness_cap"), json.dumps(T.get("evenness_hot") or "无超限", ensure_ascii=False), not T.get("evenness_hot")))
    rows.append(("题面泄露控件 id / 模板句", "0", leak if leak is not None else "待填(audit_contract_leak / precheck 模板句)", (str(leak) == "0") if leak is not None else None))
    extra = {
        "weak_ratio": Q.get("weak_all"),
        "H1_missing": (Q.get("H1") or {}).get("missing"),
        "H1_gap": (Q.get("H1") or {}).get("gap"),
        "stub_calib": ((Q.get("stub_calib") or {}).get("summary") or {}).get("pass_rate"),
        "stub_rejected": len((Q.get("stub_calib") or {}).get("blocked") or []),
        "H4_report": (Q.get("report_codes") or {}).get("H4_side_effect"),
        "gate_fails": G.get("fails"),
        "gapbook": GB.Book(app).counts() if os.path.exists(os.path.join(app, GB.BOOK)) else None,
        "untestable_waived": G.get("untestable_waived"),
        "no_change_share": (G.get("no_change_share") or {}).get("share", (G.get("untestable") or {}).get("share")),
    }
    return rows, extra


def _uw_text(uw):
    if not isinstance(uw, dict):
        return "n/a(需重跑门生成)"
    return "%s 条 /(测到单位 %s + %s)= %s%s(上限 %s；其中临时界面 %s 条)" % (
        uw.get("n"), uw.get("units"), uw.get("n"), uw.get("share"),
        " **超**" if uw.get("over") else "", uw.get("max"), uw.get("n_ui_transient"),
    )


def render(rows, extra):
    L = ["## 验收线(acceptance.py 生成，机检项来自 logs/heldout_ledger.json)", "", "| 指标 | 线 | 值 | 达标 |", "|---|---|---|---|"]
    for name, line, val, ok in rows:
        L.append("| %s | %s | %s | %s |" % (name, line, val, "是" if ok else ("**否**" if ok is False else "待填")))
    L += [
        "", "另报(非阻断验收线):", "",
        "- 弱断言占比(门 ≤20%%): %s" % json.dumps(extra["weak_ratio"], ensure_ascii=False),
        "- H1 字段族: 缺 %s；展示题 − held-out 占比差 %s" % (extra["H1_missing"], json.dumps(extra["H1_gap"], ensure_ascii=False)),
        "- 空壳校准: 通过率 %s；不合格 %s 题" % (json.dumps(extra["stub_calib"], ensure_ascii=False)[:300], extra["stub_rejected"]),
        "- H4 副作用未断言(报告): %s 题；held-out 门 fails: %s" % (extra["H4_report"], extra["gate_fails"]),
        "- 缺口账本: %s" % json.dumps(extra["gapbook"], ensure_ascii=False),
        "- 测不了(两种口径，只报告): 凭证据 heldout.untestable_waived %s；自动无稳定变化 heldout.no_change_share %s" % (
            _uw_text(extra.get("untestable_waived")), extra.get("no_change_share")),
    ]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=".")
    ap.add_argument("--out", default="logs/heldout/ACCEPTANCE_lines.md")
    ap.add_argument("--misjudge")
    ap.add_argument("--shallow")
    ap.add_argument("--leak")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    app = os.path.abspath(a.app)
    rows, extra = build(app, a.misjudge, a.shallow, a.leak)
    if a.json:
        print(json.dumps({"rows": rows, "extra": extra}, ensure_ascii=False, indent=1))
        return
    md = render(rows, extra)
    out = os.path.join(app, a.out)
    if os.path.basename(out) == "ACCEPTANCE.md" and os.path.exists(out):
        raise SystemExit("不覆盖 ACCEPTANCE.md 本体；用 --out 另写")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write(md)
    print(md)


if __name__ == "__main__":
    main()
