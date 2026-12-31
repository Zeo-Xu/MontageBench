#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preflight.py — Held-out pre-freeze checklist and audit runner."""
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import argparse, collections, contextlib, fcntl, json, os, re, subprocess, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PASS, WARN, BLOCK, SKIP, ERR = "通过", "提示", "拦截", "跳过", "出错"


def jload(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def short(v, n=120):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


@contextlib.contextmanager
def flock(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def get_path(st, path):
    cur = st
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try:
                cur = cur[int(k)]
            except Exception:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return None
    return cur


def leaves(v, out=None):
    out = [] if out is None else out
    if isinstance(v, dict):
        for x in v.values():
            leaves(x, out)
    elif isinstance(v, list):
        for x in v:
            leaves(x, out)
    else:
        out.append(v)
    return out


class Pre:
    def __init__(self, app, gates):
        self.app = os.path.abspath(app)
        self.gates = gates
        sys.path.insert(0, gates)
        os.environ.setdefault("JUDGING_COMPARATORS_DIR", gates)
        import heldout_gate as HG, comparators as CM
        self.HG, self.CM = HG, CM
        self.tc = jload(os.path.join(self.app, "tier_config.json"), {}) or {}
        raw = jload(os.path.join(self.app, "tasks", "ledger.json"), []) or []
        self.L = raw.get("tasks") if isinstance(raw, dict) else raw
        self.H = [t for t in self.L if isinstance(t, dict) and t.get("src") == "heldout" and not t.get("inj_of")]
        OC = HG._oc()
        if hasattr(OC, "use_app"):
            OC.use_app(self.app)
        self.OC = OC
        self.ctx = HG.AppCtx(self.app, self.tc, ledger=self.L)
        self.decls = CM.FieldDecls(self.tc, app=self.app)
        self.rows = []
        self.detail = collections.OrderedDict()
        self.G = None
        self.gate_fails = []

    def row(self, name, status, n, note):
        self.rows.append({"check": name, "status": status, "n": n, "note": note})

    def valid_asserts(self, t):
        for tt in t.get("tests") or []:
            if tt.get("rt") in ("setup", "void"):
                continue
            for i, x in enumerate(tt.get("logic") or []):
                if x.get("kind") in (None, "value") and x.get("path"):
                    yield tt, i, x

    def hcheck(self):
        hc = os.path.join(self.app, "logs", "heldout_check.preflight.json")
        r = subprocess.run(
            [sys.executable, __import__("forge_paths").find("heldout_check.py"), "--app", self.app, "--ledger", "tasks/ledger.json", "--stage", "pre",
             "--out", os.path.relpath(hc, self.app)],
            cwd=self.app, capture_output=True, text=True, timeout=3600,
        )
        rep = (jload(hc, {}) or {}).get("tasks") or {}
        byid = {t["id"]: t for t in self.H}
        blk = [{"task": tid, "errors": x["errors"][:4]} for tid, x in rep.items() if x.get("errors") and tid in byid]
        self.detail["① 签收前机检(heldout_check pre)"] = {"blocked": blk, "rc": r.returncode, "stderr": r.stderr[-400:] if r.returncode else ""}
        self.row("① 签收前机检(heldout_check pre)", BLOCK if blk else PASS, len(blk), "%d 道 held-out 题被拦" % len(blk))

    def gate(self):
        HG = self.HG
        fails, G = HG.heldout_gate(self.app, self.L, self.tc, write_ledger=False)
        self.G = G
        self.gate_fails = fails
        Q = G.get("quality") or {}
        cats = collections.Counter(re.sub(r"^[^:]*: ", "", f).split("]")[0].strip("[") if "[" in f else f.split(":")[0][:20] for f in fails)
        self.detail["② held-out 质量门(heldout_gate)"] = {
            "fails": fails[:120], "n_fails": len(fails), "by_code": dict(cats),
            "blocking": Q.get("blocking_codes"), "report": Q.get("report_codes"),
            "tested": G.get("tested", {}).get("rate"), "tested_detail": (Q.get("tested") or {}),
        }
        non_sc = [f for f in fails if "stub_calib" not in f and "H1_family" not in f]
        self.row("② held-out 门(覆盖 / D5 / lint / H2 / 结构拆分 …)", BLOCK if non_sc else PASS, len(non_sc), "门 fails %d(按类 %s)" % (len(non_sc), dict(list(cats.most_common(6)))))
        sc = Q.get("stub_calib") or {}
        sb = [f for f in fails if "stub_calib" in f]
        self.detail["② 空壳校准(stub_calib)"] = {"summary": sc.get("summary"), "blocked": sc.get("blocked"), "error": sc.get("error")}
        pr = (sc.get("summary") or {}).get("pass_rate")
        self.row("② 空壳校准(stub_calib，0 容忍)", BLOCK if sb else (ERR if sc.get("error") else PASS), len(sb),
                 "不合格 %d 题；两个 stub 题集通过率 %s(目标 ≤5%%)" % (len(sc.get("blocked") or []), short(pr, 80)))
        h1 = Q.get("H1") or {}
        sf = h1.get("shortfall") or {}
        hb = [f for f in fails if "H1_family" in f]
        self.row(
            "H1 字段族配比(held-out ≥ shown 占比 × %.2f)" % (h1.get("min_ratio") or 1 / 3),
            BLOCK if hb else (WARN if h1.get("missing") else PASS), len(h1.get("missing") or []),
            "；".join("%s 展示 %.1f%% / held-out %.1f%% / 还差 %s 条" % (f, 100 * x["shown_share"], 100 * x["heldout_share"], x["need_more"]) for f, x in sf.items()) or "没有占比 ≥5% 的渲染族",
        )
        h4 = Q.get("report_codes") or {}
        self.row(
            "H4 副作用 / 存储侧断言(只报告)", WARN if (h4.get("H4_side_effect") or h4.get("H4_storage")) else PASS,
            (h4.get("H4_side_effect") or 0) + (h4.get("H4_storage") or 0),
            "副作用步无断言 %s 题；改了存储侧却只断言渲染 %s 题" % (h4.get("H4_side_effect") or 0, h4.get("H4_storage") or 0),
        )

    def shallow(self):
        per = (self.G or {}).get("per_task") or {}
        sc = ((self.G or {}).get("quality") or {}).get("stub_calib") or {}
        stub_ns = {x["task"] for x in (sc.get("blocked") or []) if x.get("type") == "no_substantive"}
        src = collections.defaultdict(list)
        for t in self.H:
            tid = t["id"]
            p = per.get(tid) or {}
            if p.get("has_subst") is False:
                src[tid].append("没有实质断言(held-out 门)")
            for m in (p.get("quality") or {}).get("report") or []:
                if "H2_shallow_after_void" in m:
                    src[tid].append("H2 void 后浅题")
                if "setting_only" in m:
                    src[tid].append("只有设置读回")
            for m in p.get("issues") or []:
                if "H2_shallow_after_void" in m and "H2 void 后浅题" not in src[tid]:
                    src[tid].append("H2 void 后浅题")
                if "setting_only" in m and "只有设置读回" not in src[tid]:
                    src[tid].append("只有设置读回")
            if tid in stub_ns:
                src[tid].append("空壳校准 no_substantive")
            pages = {x for x in (t.get("step_pages") or []) if x}
            signed = sum(1 for sp in t.get("logic_spec") or [] if sp.get("signed"))
            valid = sum(1 for tt in t.get("tests") or [] if tt.get("rt") not in ("void", "setup"))
            trig = ((t.get("scenario") or {}).get("_meta") or {}).get("trigger_ok")
            if len(pages) <= 1 and signed <= 1 and valid <= 1 and trig is not True:
                src[tid].append("验收口径(1 页 / 1 签收点 / 1 test，新输入未触发规则)")
        rows = [{"task": tid, "sources": v} for tid, v in sorted(src.items()) if v]
        self.shallow_n = len(rows)
        blk = [r for r in rows if any(s != "验收口径(1 页 / 1 签收点 / 1 test，新输入未触发规则)" for s in r["sources"])]
        share = len(rows) / max(1, len(self.H))
        self.detail["③ 浅题(多源检测汇总)"] = {"n": len(rows), "share": round(share, 4), "by_source": dict(collections.Counter(s for r in rows for s in r["sources"])), "tasks": rows[:200]}
        self.row("③ 浅题(实质断言 / H2 / 空壳 no_substantive / 验收口径)", BLOCK if blk else (WARN if share >= 0.15 or rows else PASS), len(rows),
                 "%d/%d = %.1f%%(验收线 <15%%)；机检判浅 %d 道(已由 ② 拦)" % (len(rows), len(self.H), 100 * share, len(blk)))

    NUM_FMT = re.compile(r"^[-+−]?\s*(?:[$€£¥]\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)?\.\d+\s*%?$|^[-+−]?\s*[$€£¥]\s*[\d,.]+$|^[-+−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
    SUP = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉]")
    POW = re.compile(r"(?:\d|\))[⁰¹²³⁴⁵⁶⁷⁸⁹]+|×\s*10[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+")

    def setting_regs(self):
        tc = self.tc
        out = {}
        for f in tc.get("heldout_setting_fields") or []:
            out[f] = "heldout_setting_fields"
        for f in tc.get("struct_split_dict_paths") or []:
            out[f] = "struct_split_dict_paths"
        for f, d in (tc.get("field_decl") or {}).items():
            if isinstance(d, dict) and d.get("setting_like"):
                out[f] = "field_decl.setting_like"
        return out

    def fields(self):
        agg = collections.defaultdict(lambda: collections.Counter())
        ex = {}
        setting_ops = set(self.tc.get("setting_ops") or []) | {"select", "check"}
        regs = self.setting_regs()
        res_new_keys = collections.Counter()
        for t in self.H:
            runs = self.ctx.runs(t["id"])
            if not runs:
                continue
            steps = t.get("clean_steps") or []
            for tt, i, x in self.valid_asserts(t):
                p = x["path"]
                r = p.split("/")[0]
                at = int(x.get("at") or 1)
                d = self.decls.lookup(p)
                op = x.get("op") or "eq"
                vals = [get_path(S[at], p) for S in runs if at < len(S)]
                key = r
                if d.get("cmp") not in ("num", "exact", "json") and op in ("eq", "in", "ne"):
                    lv = [v for v in vals for v in leaves(v) if isinstance(v, str)]
                    if lv and any(self.NUM_FMT.match(v.strip()) for v in lv if v.strip()):
                        agg[("num_hint", key)][t["id"]] += 1
                        ex.setdefault(("num_hint", key), [v for v in lv if self.NUM_FMT.match(v.strip())][:2])
                if op in ("set_eq", "multiset", "set") and not d.get("list_ordered"):
                    ls = [v for v in vals if isinstance(v, list)]
                    if len(ls) >= 2 and len(ls[0]) > 1:
                        same_ord = all(json.dumps(v, ensure_ascii=False, sort_keys=True) == json.dumps(ls[0], ensure_ascii=False, sort_keys=True) for v in ls)
                        agg[("order_" + ("same" if same_ord else "diff"), key)][t["id"]] += 1
                if d.get("cmp") == "ws":
                    if any(isinstance(v, str) and len([l for l in v.split("\n") if l.strip()]) >= 2 for v in vals for v in leaves(v)):
                        agg[("ws_multiline", key)][t["id"]] += 1
                if d.get("unit_label"):
                    hit = [v for v in vals for v in leaves(v) if isinstance(v, str) and self.POW.search(v)]
                    if hit:
                        agg[("unit_label_pow", key)][t["id"]] += 1
                        ex.setdefault(("unit_label_pow", key), hit[:2])
            for f in regs:
                S = runs[0]
                for k in range(1, min(len(steps), len(S) - 1) + 1):
                    a, b = get_path(S[k - 1], f), get_path(S[k], f)
                    st = steps[k - 1]
                    if isinstance(a, dict) and isinstance(b, dict) and set(b) - set(a) and st.get("op") not in setting_ops and not self.ctx.is_input(st) \
                            and st.get("op") not in self.ctx.entry and not self.ctx.is_leave(st):
                        res_new_keys[f] += 1
                        ex.setdefault(("h3_result", f), ["%s 第 %d 步 %s 后新增键 %s" % (t["id"], k, st.get("op"), sorted(set(b) - set(a))[:3])])
        items = []
        for (kind, f), c in sorted(agg.items()):
            if kind == "order_diff":
                continue
            if kind == "order_same" and agg.get(("order_diff", f)):
                continue
            lvl = BLOCK if kind == "order_same" else WARN
            why = {
                "num_hint": "原站值像格式化数字(千分位 / 货币 / 小数)，字段未登记 num(W7)",
                "order_same": "原站两趟顺序一致，却用了 multiset / set / set_eq — 改有序比较或登 list_ordered",
                "ws_multiline": "多行输出登了 ws(行内空白 / 缩进会被折叠) — 改 text(必要时登 indent_tab_width)",
                "unit_label_pow": "原站值里的上标是指数 / 幂，不是单位标签，却登了 unit_label(W5 越界)",
            }[kind]
            items.append({"kind": kind, "field": f, "level": lvl, "tasks": len(c), "asserts": sum(c.values()), "why": why, "example": ex.get((kind, f))})
        for f, n in res_new_keys.items():
            items.append({
                "kind": "h3_result", "field": f, "level": BLOCK, "tasks": n, "asserts": n,
                "why": "登记为设置类(%s，H3 只比改动键)，原站却在非设置步之后多出新键 — 是结果类字段，H3 不适用" % regs[f],
                "example": ex.get(("h3_result", f)),
            })
        nb = sum(1 for x in items if x["level"] == BLOCK)
        nw = len(items) - nb
        self.detail["④ 字段登记检查"] = {"items": items}
        self.row("④ 字段登记检查(原站两趟真实值)", BLOCK if nb else (WARN if nw else PASS), len(items),
                 "拦 %d 项(无序比较用在有序列表 / 设置类登记落在结果字段)；提示 %d 项(num / ws 多行 / unit_label)" % (nb, nw))

    BUTTON = re.compile(r"^(?:copy|clear|reset|calculate|download|share|print|edit|save|submit|close|cancel|ok|×|✕|copied!?|show more|show less|expand|collapse)$", re.I)
    CAMEL = re.compile(r"(?<![A-Za-z])[A-Z][a-z]{2,}[A-Z][a-z]{2,}(?![A-Za-z])")

    def fidelity(self):
        roots = set()
        for t in self.H[:50]:
            for d in ("oracle_generation", "oracle_generation_probe"):
                o = jload(os.path.join(self.app, d, t["id"] + ".json"))
                if o:
                    for r in o.get("runs") or []:
                        roots |= set((r.get("field_sources") or {}).get("result_roots") or [])
                    break
        asserted = collections.Counter(x["path"].split("/")[0] for t in self.H for _, _, x in self.valid_asserts(t))
        res = roots or {f for f in asserted if self.ctx.assertable(f) and not self.ctx.is_aux(f)}
        hits = collections.defaultdict(lambda: collections.Counter())
        ex = {}
        for t in self.H:
            runs = self.ctx.runs(t["id"])
            if not runs:
                continue
            S = runs[0]
            R2 = runs[1] if len(runs) > 1 else None
            for k, st in enumerate(S):
                if not isinstance(st, dict):
                    continue
                for f in res:
                    v = st.get(f)
                    if v is None:
                        continue
                    ls = [x for x in leaves(v) if isinstance(x, str)]
                    if any(self.SUP.search(x) for x in ls):
                        hits[("supsub", f)][t["id"]] += 1
                        ex.setdefault(("supsub", f), [x for x in ls if self.SUP.search(x)][:1])
                    if any(self.BUTTON.match(x.strip()) for x in ls):
                        hits[("button", f)][t["id"]] += 1
                        ex.setdefault(("button", f), [x for x in ls if self.BUTTON.match(x.strip())][:2])
                    cm = [j for x in ls if len(x) <= 200 and " " in x and not re.search(r"[{}\[\]<>=\"]", x) for j in [self.CAMEL.findall(x)] if len(j) >= 2]
                    if cm:
                        hits[("joined", f)][t["id"]] += 1
                        ex.setdefault(("joined", f), cm[:2])
                    if R2 is not None and k < len(R2) and isinstance(R2[k], dict):
                        v2 = R2[k].get(f)
                        a, b = json.dumps(v, ensure_ascii=False, sort_keys=True), json.dumps(v2, ensure_ascii=False, sort_keys=True)
                        if a != b and re.sub(r"\s+", "", a) == re.sub(r"\s+", "", b):
                            hits[("softwrap", f)][t["id"]] += 1
                            ex.setdefault(("softwrap", f), [short(v, 80), short(v2, 80)])
        src = ""
        mech_dir = os.path.join(self.app, "mech")
        for p in [os.path.join(mech_dir, x) for x in (os.listdir(mech_dir) if os.path.isdir(mech_dir) else [])]:
            if p.endswith((".py", ".js", ".mjs")):
                try:
                    src += open(p, encoding="utf-8", errors="ignore").read()
                except Exception:
                    pass
        code = {
            "textContent": bool(re.search(r"textContent", src)), "innerText": bool(re.search(r"innerText", src)),
            "pseudo": bool(re.search(r"::before|::after|getComputedStyle\([^)]*,\s*['\"]::", src)),
            "sup": bool(re.search(r"['\"]sup['\"]|<sup|SUP\b|querySelectorAll\(['\"][^'\"]*sup", src)),
            "hidden_filter": bool(re.search(r"offsetParent|checkVisibility|display\s*[!=]==?\s*['\"]none|visibility", src)),
        }
        WHY = {
            "supsub": "结果里有上下标字符(原站 <sup>/<sub>): 确认两侧读取层同样转写，幂 / 指数不能登 unit_label",
            "button": "结果容器里读进了按钮文字(Copy / Clear …): 收窄读取区域，或把它登 icon_glyphs",
            "joined": "相邻元素文字被拼在一起(如 'TabAValue'): 读取时缺分隔，可能混入了选项卡 / 按钮",
            "softwrap": "两趟只差换行 / 空白位置: 软换行(随窗口宽度变)，读取层应接回逻辑行",
        }
        items = [{"kind": k, "field": f, "tasks": len(c), "states": sum(c.values()), "why": WHY[k], "example": ex.get((k, f))} for (k, f), c in sorted(hits.items())]
        if code["textContent"] and not code["hidden_filter"]:
            items.append({"kind": "hidden", "field": "(mech)", "tasks": None, "why": "读取代码用 textContent 且没有可见性过滤: 会读到隐藏元素", "example": None})
        if not code["pseudo"]:
            items.append({"kind": "pseudo", "field": "(mech)", "tasks": None, "why": "读取代码不读伪元素(::before / ::after)文字: 原站用 CSS content 画的字(引号、序号、单位)读不到 — 请抽检结果区样式", "example": None})
        self.detail["⑤ 原站读取保真"] = {"result_fields": sorted(res), "reader_code": code, "items": items}
        self.row("⑤ 原站读取保真(上下标 / 隐藏 / 伪元素 / 软换行 / 按钮文字)", WARN if items else PASS, len(items),
                 "；".join(sorted({"%s:%s" % (x["kind"], x["field"]) for x in items}))[:300] or "未发现")

    def auxlabel(self):
        import aux_mislabel as AM
        r = AM.scan(self.app, tc=self.tc, ledger=self.L, ctx=self.ctx)
        F = r["fields"]
        items = [
            {k: F[f][k] for k in ("field", "labels", "level", "why", "write_changes", "tasks_changed", "heldout_tasks_changed", "shown_asserts", "heldout_asserts",
                                  "heldout_assert_tasks", "render_family", "examples", "justification", "justification_status")}
            for f in r["mislabeled"] + r["pending_review"] + r["approved"]
        ]
        ok = {f: "%s:%s" % (F[f]["verdict"], F[f]["why"][:90]) for f in r["aux_fields"] if F[f]["level"] == "ok"}
        self.detail["⑧ aux 误标"] = {
            "rule": r["rule"], "mislabeled": r["mislabeled"], "pending_review": r["pending_review"],
            "approved": r["approved"], "items": items, "not_flagged": ok,
            "how_to_fix": "把误标字段从 heldout_aux_fields 和 field_class(aux / presentation)里去掉(按计分字段算；纯界面外壳如按钮文字 / 光标可改登 "
                          "heldout_shell_fields)；确需保留 aux 的，在 tier_config.aux_justification 写 {字段: {\"why\": 理由, \"status\": \"待人工复核\"}}，"
                          "复核批准后 status 改 \"人工复核已批\"。可临时设环境变量 FORGE_AUX_MISLABEL=report 只报告不拦",
        }
        report_only = (os.environ.get("FORGE_AUX_MISLABEL") or "").lower() == "report" or not self.tc.get("aux_mislabel_block", False)
        blk = r["mislabeled"] if (self.H and not report_only) else []
        st = BLOCK if blk else (WARN if (r["mislabeled"] or r["pending_review"]) else PASS)
        note = "误标 %d 个字段%s；待人工复核 %d 个；已批 %d 个" % (
            len(r["mislabeled"]), ("(" + ",".join(r["mislabeled"][:8]) + ")") if r["mislabeled"] else "",
            len(r["pending_review"]), len(r["approved"]),
        )
        note += "；held-out %d 道 → %s" % (len(self.H), "拦截，要求改标" if blk else (("FORGE_AUX_MISLABEL=report，只报告" if report_only else "只报告") if r["mislabeled"] else "—"))
        self.row("⑧ aux 误标(本题操作改变、视频可见的计数 / 大小不得标 aux)", st, len(r["mislabeled"]) + len(r["pending_review"]), note)

    def vis(self):
        import oracle_selftest as OS
        r = OS.gt_visibility(self.H, [t for t in self.L if isinstance(t, dict) and t.get("src") != "heldout" and not t.get("inj_of")], self.ctx.runs, self.tc)
        it = r["items"]
        hard = OS.HIDDEN_KINDS + OS.PSEUDO_KINDS
        rep = (os.environ.get("FORGE_VIS") or "").lower() == "report"
        blk = [x for x in it if x["kind"] in hard] if not rep else []
        rp = [x for x in it if x not in blk and x["kind"] not in OS.WARN_KINDS]
        ref = [x for x in it if x["kind"] in OS.WARN_KINDS]
        self.detail["⑨ GT 可见性"] = {
            "by_kind": r["by_kind"], "masking": r["masking"], "secrets": r["secrets"],
            "blocked": blk[:120], "n_blocked": len(blk), "report_only": rp[:120], "n_report_only": len(rp),
            "storage_only_ref": ref[:60], "n_storage_only_ref": len(ref),
            "how_to_fix": "期望值不能用屏上看不到的内容: 隐藏 / 伪元素 → 改读取(mech 使用 readkit 可见性读取，伪元素文字并进结果)后重生成 GT；"
                          "掩码密文 / 只在存储 → 改断言(断言屏上可见的掩码样式或本题自己输入的值)，或删掉这条断言",
        }
        bk = collections.Counter(x["kind"] for x in blk)
        self.row("⑨ GT 可见性(隐藏元素 / 伪元素 / 掩码密文)", BLOCK if blk else (WARN if rp else PASS), len(blk) + len(rp),
                 "拦 %d 条 %s；提示 %d 条 %s；只在存储(参考，不计) %d 条%s" % (
                     len(blk), dict(bk) if bk else "", len(rp),
                     dict(collections.Counter(x["kind"] for x in rp)) if rp else "", len(ref),
                     "；FORGE_VIS=report" if rep else "",
                 ))

    def xform(self):
        import oracle_selftest as OS
        r = OS.transform_selftest(self.H, self.decls, self.CM)
        rep = (os.environ.get("FORGE_SELFTEST") or "").lower() == "report"
        blk = list(r["violations"]) if not rep else []
        self.detail["⑩ 等价变换自测"] = {
            "checked": r["checked"], "field_op_keys": r["keys"], "violations": r["violations"], "hints": r["hints"],
            "registered_cmp_gates": r.get("gated") or [],
            "how_to_fix": "违反 = 比较规则问题: 改字段登记(tier_config.field_decl / field_cmp: num / ws / list_ordered / keep_trailing_ws / zero_width_semantic / "
                          "indent_tab_width / css_color …)或断言 op；改完重跑本检查。"
                          "transform=registered_cmp_gate 表示登记制比较器(如 casefold_eq)的两道闸未过: "
                          "闸① field_decl 里补依据(casefold_why)、闸② 该字段要有一条跑通的红队反例(放宽类别以外的差异必须判不等)",
        }
        self.row("⑩ 等价变换自测(看起来一样必须判等 / 看起来不同必须判不等)", BLOCK if blk else (WARN if (r["violations"] or r["hints"]) else PASS), len(r["violations"]),
                 "变换 %d 次 · 字段×op %d 组；违反 %d 组%s；提示 %d 组" % (
                     r["checked"], r["keys"], len(r["violations"]), ", FORGE_SELFTEST=report" if rep else "", len(r["hints"]),
                 ))

    def prerun(self):
        pj = os.path.join(self.app, "logs", "heldout", "prerun", "PRERUN.json")
        R = jload(pj)
        mode = (os.environ.get("FORGE_PRERUN") or "optional").lower()
        enforce = (mode == "enforce")
        name = "⑪ 复刻件预跑诊断(可选；默认跳过以保证冻结前不依赖任何复刻件)"
        if R is None:
            self.detail[name] = {"file": pj, "status": "skipped", "mode": mode}
            if enforce and self.H:
                self.row(name, BLOCK, 0, "FORGE_PRERUN=enforce 且缺少 logs/heldout/prerun/PRERUN.json；held-out %d 道" % len(self.H))
            else:
                self.row(name, SKIP, 0, "可选诊断(Stage 1 冻结不依赖复刻件；设 FORGE_PRERUN=enforce 可强制要求)")
            return
        st = R.get("status")
        op = R.get("open_judging") or []
        pend = R.get("pending") or []
        stale = os.path.getmtime(os.path.join(self.app, "tasks", "ledger.json")) > os.path.getmtime(pj)
        self.detail[name] = {
            "file": pj, "status": st, "replica": R.get("replica"), "n_tasks": R.get("n_tasks"),
            "open_judging": op, "pending": pend[:40], "clusters": R.get("n_clusters"),
            "ledger_newer_than_prerun": stale, "note": R.get("note"),
        }
        if st == "skipped":
            self.row(name, SKIP, 0, "没有复刻件: %s(报告注明)" % (R.get("note") or ""))
            return
        if st == "pass":
            self.row(name, WARN if stale else PASS, 0, "复刻件 %s · %s 题 · 簇 %s 个，判卷问题全部修完并扫过全集%s" % (
                R.get("replica"), R.get("n_tasks"), R.get("n_clusters"),
                "；账本在预跑后改过，确认是否要补跑" if stale else "",
            ))
            return
        lvl = BLOCK if (self.H and enforce) else WARN
        self.row(name, lvl, len(op) + len(pend),
                 "复刻件 %s · %s 题: 判卷问题未修完 / 未扫全集 %d 簇，未归因 %d 簇 — 修完、扫全集后重跑 montage-forge heldout prerun judge%s" % (
                     R.get("replica"), R.get("n_tasks"), len(op), len(pend),
                     "；FORGE_PRERUN=%s" % mode if not enforce else "",
                 ))

    def count_content(self, states_of=None):
        name = "⑭ 计数断言配内容断言(A4)"
        try:
            import count_content as CC
            m, why = CC.mode(self.app, self.tc)
            if m == "off":
                self.row(name, SKIP, 0, why)
                return
            st = (lambda tid: (states_of(tid) if states_of else None))
            r = CC.scan(self.H, self.tc, st, self.app)
            rep = (os.environ.get("FORGE_COUNT_CONTENT") or "").lower() == "report" or m != "enforce"
            blk = [] if rep else list(r["items"])
            self.detail[name] = {
                "version": r["version"], "mode": m, "mode_why": why, "scope": r["scope"],
                "pairs_src": r["pairs_src"], "pairs": r["pairs"], "dropped_presentation": r["dropped"],
                "by_field_tasks": r["by_field_tasks"], "tasks": r["tasks"][:120], "items": r["items"][:200],
                "n_blocked": len(blk), "blocked_tasks": sorted({x["task"] for x in blk}),
                "how_to_fix": "montage-forge heldout count-content fix --app .(dry-run 看能补几条)→ --apply(先备份；不加步骤、不重签)→ 改过的题按子集账本重新审题；"
                              "补不了的改题: 在计数读步前后加一条内容断言，或换成断言内容",
            }
            self.row(name, BLOCK if blk else (WARN if r["n"] else PASS), len(blk) or r["n"],
                     "held-out 有计数断言 %d 题；只断言计数、没配内容 %d 题 / %d 条 %s；%s；计数字段来源 %s" % (
                         r["n_tasks_with_count"], r["n_tasks"], r["n"], r["by_field_tasks"] or "",
                         ("拦 %d 题" % len({x["task"] for x in blk})) if blk else ("只报告(%s)" % ("FORGE_COUNT_CONTENT=report" if m == "enforce" and rep else why)),
                         r["pairs_src"],
                     ))
        except Exception as e:
            self.row(name, ERR, 0, "%s: %s" % (type(e).__name__, e))

    def freeze_lint(self):
        import freeze_lint as FL
        st = lambda tid: ((self.ctx.runs(tid) or [None])[0]) or FL.og_states_of(self.app)(tid)
        rh = FL.lint(self.H, self.tc, st)
        self.count_content(st)
        rs = FL.lint([t for t in self.L if isinstance(t, dict) and t.get("src") != "heldout" and not t.get("inj_of")], self.tc, st)
        rep = (os.environ.get("FORGE_FREEZE_LINT") or "").lower() == "report"
        nb = rh["n_shell"] + rh["n_clip"]
        name = "⑫ 冻结前出题 lint(壳字段断言 / 期望值依赖剪贴板残留)"
        self.detail[name] = {
            "shell_fields": rh["shell_fields"], "shell_src": rh["shell_src"], "heldout_shell": rh["shell_asserts"][:120],
            "heldout_clip": rh["clip_tasks"], "heldout_clip_items": rh["clipboard_residual"][:60],
            "showcase_shell": rs["n_shell"], "showcase_clip": rs["clip_tasks"],
            "how_to_fix": "壳字段断言删掉或改断言本题写步的实质结果；剪贴板残留: 题里先复制再粘贴(或改断言不依赖剪贴板)，造题驱动 type 不要经剪贴板",
        }
        bf = collections.Counter(x["field"] for x in rh["shell_asserts"])
        self.row(name, (WARN if rep else BLOCK) if nb else (WARN if (rs["n_shell"] or rs["n_clip"]) else PASS), nb,
                 "held-out 壳字段断言 %d 条 %s、剪贴板残留 %d 条(%d 题 %s)；展示题只提示: 壳字段 %d 条、剪贴板残留 %d 题%s" % (
                     rh["n_shell"], dict(bf) if bf else "", rh["n_clip"], len(rh["clip_tasks"]), rh["clip_tasks"][:6],
                     rs["n_shell"], len(rs["clip_tasks"]), "；FORGE_FREEZE_LINT=report" if rep else "",
                 ))

    def display_rules(self):
        import display_rules as DR
        c = DR.cfg(self.tc)
        name = "⑬ 未演示的显示规则(日期写法 / 列表顺序与插入位置 / 数字格式)"
        if not c["enable"]:
            self.row(name, SKIP, 0, "tier_config.heldout_display_rules.enable = false")
            return
        shown = [t for t in self.L if isinstance(t, dict) and t.get("src") != "heldout" and not t.get("inj_of")]
        r = DR.check(self.H, shown, self.ctx.runs, self.tc)
        blk = [x for x in r["items"] if c.get("block")]
        apc = DR.prefs_consistency(self.H + shown, self.ctx.runs)
        self.detail[name] = {
            "version": r.get("version"), "account_prefs": apc, "cfg": r.get("cfg"), "by_kind": r["by_kind"],
            "by_field": r.get("by_field"), "tasks": r["tasks"][:80], "items": r["items"][:120], "n_blocked": len(blk),
            "how_to_fix": "要么补一段展示题让视频里出现同类取值(跨年日期 / ≥2 项列表及新项位置 / 同样的数字格式)，要么改断言不依赖这条规则"
                          "(只断言视频演示过的写法，或改成无序 / 计数断言)；确属复刻方可推知的，在 tier_config.heldout_display_rules.ignore_fields 登记并写理由",
        }
        apw = bool(apc["not_ok"] or apc["values_differ"] or apc["without"])
        self.row(name, BLOCK if blk else (WARN if (r["n"] or apw) else PASS), r["n"],
                 "held-out %d 条断言 / %d 题依赖展示题未演示过的显示规则 %s；账号偏好基线留痕 %d / %d 趟%s%s" % (
                     r["n"], len(r["tasks"]), r["by_kind"] or "", apc["with"], apc["n_runs"],
                     "(未设回 %d 趟、取值不一 %d 组、缺留痕 %d 趟)" % (len(apc["not_ok"]), len(apc["values_differ"]), len(apc["without"])) if apw else "",
                     "；block 开: 拦 %d 条" % len(blk) if c.get("block") else "；缺省只提示(tier_config.heldout_display_rules.block = true 才拦)",
                 ))

    def present_norm(self):
        import present_norm as PN
        name = "⑮ 呈现归一档位(分隔符两侧空白 / 全空白 / 大小写)"
        reg = PN.load(self.app, self.tc)
        cand, risky = PN.missing_tiers(self.L, reg)
        self.detail[name] = {
            "declared": reg.table, "sources": reg.sources, "errors": reg.errors,
            "candidates": cand[:80], "risky": risky[:40], "enforce": reg.enforce,
            "how_to_fix": "给这些字段在 `fields.json` 的 `present_norm` 里显式填档位(不放宽就写 \"none\")；"
                          "含分隔符的拼接型字段优先 `separator_ws_insensitive` 并逐个列 `separators` — "
                          "`ws_insensitive`(去掉全部空白)会让 `New York` 与 `NewYork` 等价，"
                          "要用必须逐字段核过并写 why + attest(见 standards/POLICY.md)",
        }
        n = len(reg.errors) + len(cand) + len(risky)
        self.row(name, WARN if n else PASS, n,
                 "登记 %d 个字段(%s)；登记错误 %d；含分隔符却未声明 %d 个字段%s；ws_insensitive 风险 %d%s" % (
                     len(reg.table), reg.summary()[:80], len(reg.errors), len(cand),
                     "(%s)" % ",".join(x["field"] for x in cand[:6]) if cand else "",
                     len(risky), "(%s)" % ",".join(x["field"] for x in risky[:4]) if risky else "",
                 ))

    def overrides(self):
        import overrides as OV
        r = OV.scan(self.app)
        iss = OV.preflight_issues(r)
        self.ov_banner = OV.banner(r)
        self.detail["⓪ 共享工具本地修改"] = {"banner": self.ov_banner, "skill_commit": r.get("skill_commit"), "approvals": r.get("approvals"), "must_unapproved": iss}
        self.row("⓪ 共享工具本地修改(必须用类须人工复核批准)", BLOCK if iss else (WARN if r["summary"]["must_local"] or r["summary"]["ref_local"] else PASS), len(iss), self.ov_banner)

    def acceptance(self):
        import acceptance as ACC
        rows, extra = ACC.build(self.app, None, "%d/%d" % (self.shallow_n, len(self.H)) if getattr(self, "shallow_n", None) is not None else None, None, G=self.G)
        self.acc = ACC.render(rows, extra)


def main():
    ap = argparse.ArgumentParser(description="held-out 冻结前预检")
    ap.add_argument("--app", default=".")
    ap.add_argument("--out", default="logs/heldout/PREFLIGHT.md")
    ap.add_argument("--gates", default=None)
    ap.add_argument("--skip", default="", help="逗号分隔: overrides,hcheck,gate,fields,auxlabel,fidelity,vis,xform,prerun,freeze_lint,display_rules,present_norm,acceptance")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    gates = __import__("forge_paths").gates_dir(a.gates)
    app = os.path.abspath(a.app)
    if not os.path.exists(os.path.join(app, "tasks", "ledger.json")):
        print("没有 tasks/ledger.json: %s" % app, file=sys.stderr)
        sys.exit(2)
    t0 = time.time()
    P = Pre(app, gates)
    skip = set(x for x in a.skip.split(",") if x)
    if not P.HG.on(P.tc):
        print("tier_config.heldout_enabled = false", file=sys.stderr)
        sys.exit(2)
    for name, fn in (
        ("overrides", P.overrides), ("hcheck", P.hcheck), ("gate", P.gate), ("shallow", P.shallow),
        ("fields", P.fields), ("auxlabel", P.auxlabel), ("fidelity", P.fidelity), ("vis", P.vis),
        ("xform", P.xform), ("prerun", P.prerun), ("freeze_lint", P.freeze_lint),
        ("display_rules", P.display_rules), ("present_norm", P.present_norm), ("acceptance", P.acceptance),
    ):
        if name in skip or (name in ("shallow", "acceptance") and P.G is None and "gate" in skip):
            P.row(name, SKIP, 0, "--skip")
            continue
        try:
            fn()
        except Exception as e:
            P.row(name, ERR, 0, "%s: %s" % (type(e).__name__, e))
            P.detail["出错 " + name] = traceback.format_exc()[-1500:]
    nb = sum(1 for r in P.rows if r["status"] == BLOCK)
    ne = sum(1 for r in P.rows if r["status"] == ERR)
    verdict = "不能冻结: %d 项拦截" % nb if nb else ("有 %d 项出错，修好重跑" % ne if ne else "可以冻结(提示项请过目)")
    L = [
        "# Held-out 冻结前检查 PREFLIGHT(%s)" % time.strftime("%Y-%m-%d %H:%M:%S"), "",
        "app: `%s` · held-out %d 题 · 用时 %.0f 秒 · 注册表 `%s` · 比较器 %s" % (app, len(P.H), time.time() - t0, gates, P.CM.VERSION), "",
        "**结论: %s**" % verdict, "", "共享工具: %s" % (getattr(P, "ov_banner", None) or "未检查"), "",
        "| 检查 | 状态 | 条数 | 说明 |", "|---|---|---|---|",
    ]
    for r in P.rows:
        L.append("| %s | %s | %s | %s |" % (r["check"], "**%s**" % r["status"] if r["status"] in (BLOCK, ERR) else r["status"], r["n"], str(r["note"]).replace("|", "/")))
    if getattr(P, "acc", None):
        L += ["", P.acc]
    L += ["", "## 明细", ""]
    for k, v in P.detail.items():
        L += ["### " + k, "", "```", json.dumps(v, ensure_ascii=False, indent=1, default=str)[:12000], "```", ""]
    out = os.path.join(app, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump({"rows": P.rows, "detail": P.detail, "verdict": verdict, "blocked": nb, "errors": ne}, open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    if not nb and not ne:
        import overrides as OV
        st = OV.judge_stamp(app=app)
        st["by"] = "preflight"
        OV.jdump(st, os.path.join(app, "logs", "heldout", "judge_version.json"))
    if a.json:
        print(json.dumps({"rows": P.rows, "verdict": verdict}, ensure_ascii=False, indent=1))
    else:
        print("\n".join(L[:12 + len(P.rows)]))
    print("写出 %s" % out)
    sys.exit(3 if nb else (2 if ne else 0))


if __name__ == "__main__":
    main()
