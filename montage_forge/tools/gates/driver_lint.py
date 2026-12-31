#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, ast, collections, glob, hashlib, importlib.util, json, os, re, sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(TOOLS, "lib")
if LIB not in sys.path: sys.path.insert(0, LIB)

DECL = ("DRIVER_VERSION", "VIS_MAP", "OP_CONTROLS", "FIELD_READERS", "TIMED_WRITERS")
NOT_DRIVER = {"mech_base.py", "readkit.py", "readkit_js.py", "naive_stub.py", "__init__.py", "read_stable.py"}
FINALIZERS = ("finalize_snapshot", "mask_nonvisible")
BLOCK = {"no_vis_map", "snapshot_overridden", "nv_not_forced", "snapshot_no_nv", "nv_missing", "missing_driver_version", "missing_field_readers",
         "reader_modified_in_place", "reader_removed", "bad_field_readers", "dup_reader_version", "reader_missing", "bad_vis_map", "no_driver"}


# ============================================================================ AST
def _empty_literal(node):
    return isinstance(node, (ast.Dict, ast.List, ast.Tuple, ast.Set)) and not (getattr(node, "keys", None) or getattr(node, "elts", None))


def _assign_targets(stmts):
    out = {}
    for s in stmts:
        if isinstance(s, ast.Assign):
            for t in s.targets:
                if isinstance(t, ast.Name): out[t.id] = s.value
        elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.value is not None: out[s.target.id] = s.value
    return out


def _calls(node):
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            out.add(f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else ""))
    return out


def _writes_nv(node, src):
    seg = ast.get_source_segment(src, node) or ""
    return bool(re.search(r"""\[\s*["']_nv["']\s*\]\s*=|setdefault\(\s*["']_nv["']|["']_nv["']\s*:""", seg))


def analyze_source(src, path="<src>"):
    tree = ast.parse(src, filename=path)
    mod = _assign_targets(tree.body)
    standard = bool(re.search(r"montage-forge|MONTAGE_FORGE_ROOT", src)) and bool(re.search(r"from\s+mech_base\s+import|import\s+mech_base", src))
    classes = {}
    for c in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        attrs = _assign_targets(c.body); meths = {m.name: m for m in c.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
        bases = [ast.get_source_segment(src, b) or "" for b in c.bases]
        sn = meths.get("snapshot")
        classes[c.name] = {
            "bases": bases, "methods": sorted(meths), "lineno": c.lineno,
            "decl": {k: ("empty" if _empty_literal(attrs[k]) else "set") if k in attrs else None for k in DECL},
            "snapshot": None if sn is None else {"lineno": sn.lineno, "finalize": bool(_calls(sn) & set(FINALIZERS)), "writes_nv": _writes_nv(sn, src)},
            "replay": "replay" in meths, "read_raw": "read_raw" in meths,
            "driverish": bool({"do", "snapshot", "reset", "read_raw", "replay"} & set(meths)) or any("Mechanic" in b or "Mech" in b for b in bases)}
    return {"path": path, "standard": standard, "module_decl": {k: ("empty" if _empty_literal(mod[k]) else "set") if k in mod else None for k in DECL},
            "classes": classes, "module_writes_nv": bool(re.search(r"""\[\s*["']_nv["']\s*\]\s*=|setdefault\(\s*["']_nv["']""", src))}


def pick_class(info, want=None):
    cs = info["classes"]
    if want: return want if want in cs else None
    cand = [k for k, c in cs.items() if c["driverish"]]
    if not cand: return None
    cand.sort(key=lambda k: (bool(cs[k]["snapshot"] or cs[k]["read_raw"] or cs[k]["replay"]), cs[k]["lineno"]))
    return cand[-1]


def _imports(src):
    out = {}
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.ImportFrom) and n.module:
            for a in n.names: out[a.asname or a.name] = n.module
    return out


def resolve_chain(path, cls, depth=4):
    chain = []; seen = set()
    def go(p, c, d):
        if d < 0 or (p, c) in seen or not os.path.exists(p): return
        seen.add((p, c))
        src = open(p, encoding="utf-8", errors="ignore").read()
        try: info = analyze_source(src, p)
        except SyntaxError: return
        if c not in info["classes"]: return
        chain.append((p, c, info)); imp = _imports(src)
        for b in info["classes"][c]["bases"]:
            bn = b.split(".")[-1]
            if bn in info["classes"]: go(p, bn, d - 1)
            elif bn in imp and imp[bn].split(".")[-1] not in ("mech_base",):
                q = os.path.join(os.path.dirname(p), imp[bn].split(".")[-1] + ".py")
                go(q, bn, d - 1)
    go(path, cls, depth)
    return chain


def states_files(app, pattern=None, limit=5):
    pats = [pattern] if pattern else ["oracle_generation/*.json", "oracle_generation_probe/*.json", "tasks/pipe_probe/*.json"]
    out = []
    for pt in pats:
        fs = sorted(glob.glob(os.path.join(app, pt) if not os.path.isabs(pt) else pt))
        out += [f for f in fs if re.search(r"/[A-Z]+\d+[^/]*\.json$", f) or pattern]
        if out and not pattern: break
    if limit and len(out) > limit:
        step = len(out) / float(limit); out = [out[int(i * step)] for i in range(limit)]
    return out


def check_states(files):
    import readkit as RK
    n_files = n_steps = n_miss = 0; ex = None
    for f in files:
        try: og = json.load(open(f, encoding="utf-8"))
        except Exception: continue
        runs = RK.iter_og_states(og) if isinstance(og, dict) else []
        if not runs: continue
        n_files += 1
        for r in runs:
            for i, s in enumerate(r or []):
                if not isinstance(s, dict): continue
                n_steps += 1
                if "_nv" not in s:
                    n_miss += 1
                    if ex is None: ex = "%s step %d" % (os.path.relpath(f), i)
    return {"files": n_files, "steps": n_steps, "missing_nv": n_miss, "example": ex}


def load_class(path, cls):
    spec = importlib.util.spec_from_file_location("_dl_%s" % hashlib.md5(path.encode()).hexdigest()[:8], path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return getattr(m, cls)


def standard_checks(path, cls, fields_json):
    import receipts as R
    C = load_class(path, cls); out = [(lv, code, msg) for lv, code, msg in C.declaration_issues()]
    fj = json.loads(json.dumps(fields_json or {}))
    if fields_json is not None:
        _, iss = R.register_readers(fj, C, ts="lint")
        out += iss
        reg = {f for f, e in ((fields_json or {}).get("fields") or {}).items() if any((v or {}).get("src_sha") for v in e.get("versions") or [])}
        unreg = sorted(set(C.FIELD_READERS or {}) - reg)
        if unreg: out.append(("warn", "fields_unregistered", "FIELD_READERS 里 %d 个字段没在 fields.json 登记读法 hash:%s(先 receipts.register_readers)" % (len(unreg), unreg[:6])))
        oc = (fields_json or {}).get("op_controls")
        if isinstance(oc, dict) and isinstance(C.OP_CONTROLS, dict):
            miss = sorted(set(C.OP_CONTROLS) - set(oc))
            if miss: out.append(("warn", "op_controls_mismatch", "OP_CONTROLS 的 op 不在 fields.json op_controls:%s" % miss[:8]))
    return out, C


INPUT_TEXT = re.compile(r"""[\[(]\s*['"]text['"]\s*,""")
PASTE_HINT = re.compile(r"(?i)paste|ctrl\+v|clipboard\.read|readText")


def clipboard_typing_issue(src):
    if INPUT_TEXT.search(src) and PASTE_HINT.search(src):
        return ("warn", "type_via_clipboard_risk",
                "键入走 guest input [\"text\", …](一次落字，可能经剪贴板)，且驱动有粘贴 / 读剪贴板功能: 造题趟键入的文字会成为剪贴板残留，"
                "期望值里混进残留就成了 oracle 缺陷。键入改逐字 SendInput"
                "(readkit.type_plan 的 chars → KEYEVENTF_UNICODE),或每次键入后重写剪贴板哨兵;冻结前 preflight ⑫ 会拦残留期望值")
    return None


def lint_driver(path, cls=None, fields_json=None, states=None):
    res = {"driver": path, "class": None, "issues": [], "states": None, "standard": False}
    add = lambda lv, code, msg: res["issues"].append((lv, code, msg))
    try: src = open(path, encoding="utf-8", errors="ignore").read(); info = analyze_source(src, path)
    except SyntaxError as e:
        add("block", "no_driver", "语法错:%s" % e); return res
    ci = clipboard_typing_issue(src)
    if ci: add(*ci)
    c = pick_class(info, cls); res["class"] = c; res["standard"] = info["standard"]
    if c is None:
        fw = _follow_reexport(path, src, cls)
        if fw: 
            r2 = lint_driver(fw[0], fw[1], fields_json, states); r2["reexport_from"] = path; return r2
        add("block", "no_driver", "文件里找不到驱动类"); return res
    if info["standard"]:
        try:
            iss, C = standard_checks(path, c, fields_json)
            for lv, code, msg in iss: add(lv, code, msg)
        except Exception as e:
            add("block", "no_driver", "驱动 import 失败:%r" % (e,))
        if states is not None: _states_issue(res, states)
        return res
    chain = resolve_chain(path, c)
    decl = {k: None for k in DECL}
    for p, cn, inf in chain:
        for k in DECL:
            if decl[k] is None: decl[k] = inf["classes"][cn]["decl"][k]
    for p, cn, inf in chain:
        for k in DECL:
            if decl[k] is None: decl[k] = inf["module_decl"][k]
    if decl["VIS_MAP"] is None: add("block", "no_vis_map", "没声明 VIS_MAP")
    elif decl["VIS_MAP"] == "empty": add("block", "no_vis_map", "VIS_MAP 是空 dict(模板默认值,等于没声明;全可见写 ALL_VISIBLE)")
    if decl["DRIVER_VERSION"] is None: add("block", "missing_driver_version", "没声明 DRIVER_VERSION")
    if decl["FIELD_READERS"] in (None, "empty"): add("block", "missing_field_readers", "没声明 FIELD_READERS(字段读法与版本)")
    if decl["OP_CONTROLS"] in (None, "empty"): add("warn", "missing_op_controls", "没声明 OP_CONTROLS(op → 主控件)")
    if decl["TIMED_WRITERS"] is None: add("warn", "missing_timed_writers", "没声明 TIMED_WRITERS(没有定时写端写 [])")
    sn = next(((p, cn, inf["classes"][cn]["snapshot"]) for p, cn, inf in chain if inf["classes"][cn]["snapshot"]), None)
    rp = any(inf["classes"][cn]["replay"] for p, cn, inf in chain)
    guest_nv = _guest_writes_nv(os.path.dirname(os.path.dirname(os.path.abspath(path))))
    if sn is None:
        if rp and guest_nv: add("warn", "nv_guest_only", "snapshot 在 guest 批量播放器里做,guest 侧有写 _nv 的痕迹(静态无法确认每步都写,看动态检查)")
        elif rp: add("block", "snapshot_no_nv", "快照由 replay(guest 批量)产出,宿主侧没有 snapshot,guest 侧也找不到写 _nv 的代码")
        else: add("warn", "snapshot_unresolved", "继承链里找不到 snapshot 定义(可能在别的目录);看动态检查")
    else:
        p, cn, s = sn
        if s["writes_nv"]: pass
        elif guest_nv and not s["finalize"]: add("warn", "nv_guest_only", "%s.snapshot 本身不写 _nv,guest 侧代码有写 _nv 的痕迹(静态无法确认每步都写,看动态检查)" % cn)
        elif s["finalize"]: add("block", "nv_not_forced", "%s.snapshot 只经 finalize_snapshot / mask_nonvisible,没有不可见字段的步不写 _nv 键" % cn)
        else: add("block", "snapshot_no_nv", "%s.snapshot(%s:%d)既不走 finalize 也不写 _nv" % (cn, os.path.basename(p), s["lineno"]))
    if states is not None: _states_issue(res, states)
    return res


def _follow_reexport(path, src, want=None, depth=3):
    if depth <= 0: return None
    here = os.path.dirname(os.path.abspath(path)); app = os.path.dirname(here)
    for name, mod in _imports(src).items():
        if want and name != want: continue
        if not re.search(r"Mech|Driver", name): continue
        rel = mod.replace(".", os.sep) + ".py"
        for base in (here, app):
            q = os.path.join(base, rel if base == app else rel.split(os.sep)[-1])
            if os.path.exists(q) and os.path.abspath(q) != os.path.abspath(path):
                try: inf = analyze_source(open(q, encoding="utf-8", errors="ignore").read(), q)
                except SyntaxError: continue
                if name in inf["classes"]: return q, name
    return None


def _states_issue(res, files):
    st = check_states(files); res["states"] = st
    if st["steps"] and st["missing_nv"]:
        res["issues"].append(("block", "nv_missing", "快照 %d/%d 步缺 _nv 键(抽 %d 个文件;例 %s)" % (st["missing_nv"], st["steps"], st["files"], st["example"])))
    elif st["steps"]:
        res["issues"] = [("warn", c, m + "(动态抽样 %d 步全有 _nv,降为提示)" % st["steps"]) if c in ("nv_not_forced", "snapshot_no_nv") else (lv, c, m)
                         for lv, c, m in res["issues"]]


def _guest_writes_nv(app):
    for f in glob.glob(os.path.join(app, "guest", "*.py")):
        try:
            if re.search(r"""\[\s*["']_nv["']\s*\]\s*=|setdefault\(\s*["']_nv["']""", open(f, encoding="utf-8", errors="ignore").read()): return True
        except OSError: pass
    return False


def pick_driver(app):
    md = os.path.join(app, "mech")
    if not os.path.isdir(md): return None, None
    refs = collections.Counter()
    for f in (os.path.join(app, "logs", "PROGRESS.md"),):
        try: refs.update(re.findall(r"mech\.([A-Za-z0-9_]+):([A-Za-z_][A-Za-z0-9_]*)", open(f, encoding="utf-8", errors="ignore").read()))
        except OSError: pass
    for (m, c), _ in refs.most_common():
        p = os.path.join(md, m + ".py")
        if os.path.exists(p): return p, c
    fs = sorted(f for f in glob.glob(os.path.join(md, "*.py")) if os.path.basename(f) not in NOT_DRIVER)
    name = os.path.basename(os.path.abspath(app))
    order = ([f for f in fs if f.endswith("_mech.py")] + [f for f in fs if os.path.basename(f) in ("app_mech.py", name + ".py")] + fs)
    for f in dict.fromkeys(order):
        try: info = analyze_source(open(f, encoding="utf-8", errors="ignore").read(), f)
        except SyntaxError: continue
        if pick_class(info): return f, None
    return (order[0], None) if order else (None, None)


def lint_app(app, driver=None, cls=None, fields=None, states_pat=None, max_states=5, dynamic=True):
    app = os.path.abspath(app)
    if driver is None: driver, c2 = pick_driver(app); cls = cls or c2
    elif not os.path.isabs(driver): driver = os.path.join(app, driver)
    fj = None
    fp = fields or os.path.join(app, "fields.json")
    if os.path.exists(fp):
        try: fj = json.load(open(fp, encoding="utf-8"))
        except Exception: fj = None
    if driver is None:
        return {"app": app, "driver": None, "class": None, "issues": [("block", "no_driver", "mech/ 下没有驱动")], "states": None}
    sts = states_files(app, states_pat, max_states) if dynamic else None
    r = lint_driver(driver, cls, fj, sts if sts else None)
    r["app"] = app
    return r


def verdict(res):
    return "BLOCK" if any(lv == "block" for lv, _, _ in res["issues"]) else "PASS"


def fmt(res):
    lines = ["[driver_lint] %s  %s  %s:%s" % (verdict(res), os.path.basename(res.get("app") or "") or "-", os.path.relpath(res["driver"]) if res.get("driver") else "-", res.get("class"))]
    for lv, code, msg in res["issues"]: lines.append("  %-5s %-26s %s" % (lv, code, msg))
    return "\n".join(lines)


def scan(roots, out=None, max_states=3, dynamic=True):
    rows = []
    for root in roots:
        for app in sorted(glob.glob(os.path.join(root, "*"))):
            if not os.path.isdir(os.path.join(app, "mech")): continue
            try: r = lint_app(app, max_states=max_states, dynamic=dynamic)
            except Exception as e: r = {"app": app, "driver": None, "class": None, "issues": [("block", "lint_error", repr(e)[:200])], "states": None}
            r["verdict"] = verdict(r); rows.append(r)
    summ = {"apps": len(rows), "pass": sum(r["verdict"] == "PASS" for r in rows), "block": sum(r["verdict"] == "BLOCK" for r in rows),
            "by_code_apps": dict(collections.Counter(code for r in rows for code in {c for _, c, _ in r["issues"]}).most_common()),
            "states_checked_apps": sum(1 for r in rows if (r.get("states") or {}).get("steps")),
            "states_steps": sum((r.get("states") or {}).get("steps", 0) for r in rows),
            "states_missing_nv": sum((r.get("states") or {}).get("missing_nv", 0) for r in rows)}
    if out:
        os.makedirs(out, exist_ok=True)
        json.dump({"summary": summ, "rows": rows}, open(os.path.join(out, "scan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        open(os.path.join(out, "scan.txt"), "w", encoding="utf-8").write("\n".join(fmt(r) for r in rows) + "\n\n" + json.dumps(summ, ensure_ascii=False, indent=1))
    return summ, rows


def main():
    ap = argparse.ArgumentParser(description="门A 驱动检查(只读)")
    ap.add_argument("--app"); ap.add_argument("--driver"); ap.add_argument("--class", dest="cls"); ap.add_argument("--fields")
    ap.add_argument("--states"); ap.add_argument("--max-states", type=int, default=5); ap.add_argument("--no-dynamic", action="store_true")
    ap.add_argument("--scan", nargs="+"); ap.add_argument("--out"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        if a.scan:
            summ, rows = scan(a.scan, a.out, a.max_states, not a.no_dynamic)
            print(json.dumps(summ, ensure_ascii=False, indent=1)); return 0
        if a.app: r = lint_app(a.app, a.driver, a.cls, a.fields, a.states, a.max_states, not a.no_dynamic)
        elif a.driver:
            fj = json.load(open(a.fields, encoding="utf-8")) if a.fields else None
            r = lint_driver(os.path.abspath(a.driver), a.cls, fj, sorted(glob.glob(a.states)) if a.states else None)
        else: ap.error("要 --app / --driver / --scan 之一")
    except SystemExit: raise
    except Exception as e:
        print("[driver_lint] ERROR %r" % (e,)); return 2
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str) if a.json else fmt(r))
    return 3 if verdict(r) == "BLOCK" else 0


if __name__ == "__main__": sys.exit(main())
