#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reader_scope_lint.py — Static reach-scope linter for driver SNAP_JS readers."""
import argparse
import ast
import json
import os
import re
import sys

MODES = ("report", "blocking", "off")
TC_KEY = "reader_scope_lint"
SPEC = "Read contract (read everything visible on screen; never read hidden elements)"


def js_blocks(path):
    try:
        src = open(path, encoding="utf-8").read()
    except OSError:
        return []
    out = []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        s = node.value
        if len(s) < 120:
            continue
        if not (("function" in s or "=>" in s) and ("document." in s or "querySelector" in s or "getComputedStyle" in s)):
            continue
        out.append((node.lineno, s))
    return out


def _lines(path):
    res = []
    for start, js in js_blocks(path):
        for k, ln in enumerate(js.split("\n")):
            code = re.sub(r"//.*$", "", ln)
            if not code.strip():
                continue
            res.append((start + k, code))
    return res


def _fn_body(lines, i, span=6):
    return " ".join(c for _, c in lines[i:i + span])


GATE = re.compile(r"\breturn\b|\bcontinue\b|\bbreak\b")
MODAL_SEL = re.compile(r"(?i)modal|dialog|popup|overlay|lightbox|drawer|sheet")
PORTAL_SCAN = re.compile(r"elementFromPoint|position\s*===?\s*['\"](fixed|absolute)|\.popper|portal")


def _if_body(code, pos):
    i = code.find("(", pos)
    if i < 0: return ""
    d = 0
    for j in range(i, len(code)):
        if code[j] == "(": d += 1
        elif code[j] == ")":
            d -= 1
            if d == 0: break
    else:
        return ""
    rest = code[j + 1:].lstrip()
    if rest.startswith("{"):
        d = 0
        for k, ch in enumerate(rest):
            if ch == "{": d += 1
            elif ch == "}":
                d -= 1
                if d == 0: return rest[1:k]
        return rest[1:]
    return rest.split(";")[0]


def r1_viewport(path, lines):
    hits = []
    for i, (ln, c) in enumerate(lines):
        has_iv = "inView(" in c
        has_rect = "getBoundingClientRect" in c
        if not (has_iv or has_rect): continue
        tag = "inView" if has_iv else "getBoundingClientRect"
        if ".filter(" in c and has_iv:
            hits.append((ln, "high", "%s 直接当收集过滤器(.filter)" % tag, c)); continue
        ivars = set(re.findall(r"var\s+(\w+)\s*=\s*[^;]*inView\(", c)) if has_iv else set()
        gate_hit = None
        for m in re.finditer(r"if\s*\(\s*!\s*([\w.$]+)", c):
            v = m.group(1)
            if not (("inView" in v) or (v in ivars)): continue
            body = _if_body(c, m.start())
            if GATE.search(body): gate_hit = ("high", "`if(!%s…)` 的 if 体里直接 return / continue —— 视口外的节点不收" % tag); break
            gate_hit = ("info", "`if(!%s…)` 但 if 体里没有 return —— 看起来只记 _offview、仍然收(已对冲)" % tag)
        if gate_hit:
            hits.append((ln, gate_hit[0], gate_hit[1], c)); continue
        if has_iv:
            body3 = _fn_body(lines, i, 3)
            if re.search(r"if\s*\(\s*inView", c) and "return true" in body3 and "return false" in body3:
                hits.append((ln, "high", "`if(inView…) return true` + 否则 return false —— 这个判定函数把视口外当「没看见」", c)); continue
        if has_rect and GATE.search(c) and re.search(r"width\s*<|height\s*<|bottom\s*<=|top\s*>=|right\s*<=|left\s*>=", c):
            hits.append((ln, "info", "`getBoundingClientRect` 参与收不收(几何判定)—— 若只判尺寸 / 遮挡属可见性读取口径,判视口位置则与 reach 读冲突", c))
    return [dict(rule="R1", name="视口过滤", spec=SPEC, rationale="Off-viewport visible elements must not be filtered out during state reads",
                 line=ln, sev=sev, why=why, code=code.strip()[:160], file=path) for ln, sev, why, code in hits]


def r2_clone_text(path, lines):
    hits = []
    for i, (ln, c) in enumerate(lines):
        if "cloneNode" not in c:
            continue
        body = _fn_body(lines, i, 8)
        if not re.search(r"innerText|textContent", body):
            continue
        mitigated = bool(re.search(r"getComputedStyle|hideStyle|display\s*===?\s*['\"]none", body) and re.search(r"\.remove\(|removeChild", body))
        hits.append((ln, "info" if mitigated else "high",
                     "`cloneNode` + `innerText`/`textContent`" + ("(本函数已按 CSS 把隐藏节点从克隆里删掉 —— 已对冲)" if mitigated
                      else " —— **脱离页面的克隆不计 CSS**,`display:none` 的内容会被读进 GT"), c))
    return [dict(rule="R2", name="克隆取文本", spec=SPEC + " / 隐藏内容不得进读值",
                 rationale="Detached DOM clones ignore CSS display:none and leak hidden content into state snapshots",
                 line=ln, sev=sev, why=why, code=code.strip()[:160], file=path) for ln, sev, why, code in hits]


def r3_vis_single_source(path, lines):
    hits = []
    for start, js in js_blocks(path):
        assigned = set(re.findall(r"out\.([A-Za-z_][\w]*)\s*=", js))
        for k, ln in enumerate(js.split("\n")):
            code = re.sub(r"//.*$", "", ln)
            for m in re.finditer(r"vis\.([A-Za-z_][\w]*)\s*=\s*([^;]+)", code):
                f, expr = m.group(1), m.group(2)
                alts = sorted(a for a in assigned if a != f and re.match(re.escape(f) + r"(_v\d|_?v\d|_alt|_fallback|x)$", a))
                if not alts:
                    continue
                if any(a in expr for a in alts):
                    continue
                hits.append((start + k, "high",
                             "`vis.%s` 只从 `out.%s` 推导,但本文件另有回退读法 %s —— 回退读到的可见内容会被标成**不可见**"
                             % (f, f, "/".join("out." + a for a in alts)), code))
    return [dict(rule="R3", name="可见性标记只看单一来源", spec=SPEC + " / _step_visible 必须跟随实际读到的那一路",
                 rationale="回退路径读值(`vis.main=!!out.main`,`out.main_v2` 读到的可见内容被标成不可见)",
                 line=ln, sev=sev, why=why, code=code.strip()[:160], file=path) for ln, sev, why, code in hits]


def r4_container_only(path, lines):
    joined = " ".join(c for _, c in lines)
    portal = bool(PORTAL_SCAN.search(joined))
    hits = []
    modal_vars = set()
    for _, c in lines:
        for m in re.finditer(r"var\s+(\w+)\s*=\s*[^;]*querySelector(All)?\(([^)]*)\)", c):
            if MODAL_SEL.search(m.group(3) or ""):
                modal_vars.add(m.group(1))
    for ln, c in lines:
        for v in sorted(modal_vars):
            whole = re.search(r"\b%s\s*\.\s*(innerText|textContent)\b" % re.escape(v), c) or re.search(r"\b(own|txt|clean)\(\s*%s\s*\)" % re.escape(v), c)
            if whole:
                hits.append((ln, "info" if portal else "high",
                             "模态 / 容器 `%s` 的整块文本当读值" % v + ("(本文件另有 DOM 外浮层扫描 —— 已对冲)" if portal
                              else " —— **DOM 上挂在容器外、画面却可见的浮层读不到**(没有 elementFromPoint / position 浮层扫描)"), c))
    return [dict(rule="R4", name="只读容器内文本", spec=SPEC + "(画面可见即须读到,不以 DOM 归属为界)",
                 rationale="画面可见的浮层菜单挂在模态 DOM 外时,仅读 dialog 容器文本会遗漏",
                 line=ln, sev=sev, why=why, code=code.strip()[:160], file=path) for ln, sev, why, code in hits]


IMPL_ATTR = re.compile(r"\.className|getAttribute\(\s*['\"]data-|classList")


def r5_impl_detail(path, lines):
    hits = []
    for ln, c in lines:
        if not IMPL_ATTR.search(c):
            continue
        gate = re.search(r"(if\s*\(|\.filter\(|\.some\(|\.every\(|return\s+/)", c)
        value = re.search(r"(out\.\w+\s*=|^\s*\w+\s*:|[,{]\s*\w+\s*:)", c)
        if value and not gate:
            hits.append((ln, "high", "`className` / `data-*` 当读值(进 out / 对象字面量)—— 实现细节进 GT,站方换 class 就全挂", c))
        elif value and gate:
            hits.append((ln, "info", "`className` / `data-*` 既在判定里又出现在读值位置 —— 看是否只用于判定(需人工确认)", c))
    return [dict(rule="R5", name="实现细节属性进读值", spec="State reads must capture on-screen visible text/state rather than DOM implementation details",
                 rationale="Avoid capturing CSS class names or data-* attributes as expected values",
                 line=ln, sev=sev, why=why, code=code.strip()[:160], file=path) for ln, sev, why, code in hits]


RULES = (r1_viewport, r2_clone_text, r3_vis_single_source, r4_container_only, r5_impl_detail)


def lint_files(paths):
    out = []
    for p in paths:
        lines = _lines(p)
        if not lines:
            continue
        for fn in RULES:
            out += fn(p, lines)
    return sorted(out, key=lambda h: (h["file"], h["line"], h["rule"]))


def reader_files(app):
    md = os.path.join(app, "mech")
    if not os.path.isdir(md):
        return []
    out = []
    for f in sorted(os.listdir(md)):
        if not f.endswith(".py"):
            continue
        p = os.path.join(md, f)
        if "snap" in f.lower():
            out.append(p); continue
        try:
            if "SNAP_JS" in open(p, encoding="utf-8").read():
                out.append(p)
        except OSError:
            pass
    return out


def mode_of(app, override=None):
    if override:
        return override if override in MODES else "report"
    try:
        tc = json.load(open(os.path.join(app, "tier_config.json"), encoding="utf-8"))
    except Exception:
        tc = {}
    m = tc.get(TC_KEY)
    return m if m in MODES else "report"


def lint_app(app, mode=None, files=None):
    m = mode_of(app, mode)
    if m == "off":
        return [], m, 0
    hits = lint_files(files or reader_files(app))
    high = [h for h in hits if h["sev"] == "high"]
    return hits, m, (2 if (m == "blocking" and high) else 0)


def report(hits, mode, app=None, quiet=False):
    high = [h for h in hits if h["sev"] == "high"]
    by = {}
    for h in hits:
        by.setdefault(h["rule"], []).append(h)
    print("reader_scope_lint: %s模式=%s;命中 %d(high %d / info %d)" % (
        ("app=%s " % os.path.basename(os.path.abspath(app))) if app else "", mode, len(hits), len(high), len(hits) - len(high)), flush=True)
    for r in sorted(by):
        hs = by[r]
        print("  %s %s:%d 条(high %d)—— %s" % (r, hs[0]["name"], len(hs), sum(1 for h in hs if h["sev"] == "high"), hs[0]["spec"]))
        print("      原因: %s" % hs[0]["rationale"])
        if quiet:
            continue
        for h in hs:
            print("      [%s] %s:%d %s" % (h["sev"], os.path.basename(h["file"]), h["line"], h["why"]))
            print("            %s" % h["code"])
    if mode == "report":
        print("  (report 模式:只报告、退出码 0 —— 不拦门)")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", default=".")
    ap.add_argument("--files", nargs="*", default=None, help="直接指定要查的文件(不传则自动找 mech/*snap*.py 与带 SNAP_JS 的驱动)")
    ap.add_argument("--mode", default=None, choices=list(MODES), help="覆盖 tier_config.reader_scope_lint(缺省 report)")
    ap.add_argument("--json", default=None)
    ap.add_argument("--quiet", action="store_true", help="只打印每类的条数,不逐条打印")
    a = ap.parse_args()
    app = os.path.abspath(a.app)
    hits, mode, rc = lint_app(app, a.mode, a.files)
    report(hits, mode, app, a.quiet)
    if a.json:
        json.dump({"app": app, "mode": mode, "rc": rc, "hits": hits}, open(a.json, "w"), ensure_ascii=False, indent=1)
        print("  → %s" % a.json)
    sys.exit(rc)


if __name__ == "__main__":
    main()
