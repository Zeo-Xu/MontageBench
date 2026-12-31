#!/usr/bin/env python3
import importlib.util
import json
import os
import sys

EXT_REL = os.path.join("app_tools", "ext")


def _ext(app, name):
    return os.path.join(app, EXT_REL, name)


def _load_module(path, modname):
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_readers(app, shared=None):
    p = _ext(app, "readers.py")
    if not os.path.isfile(p):
        return {}, []
    mod = _load_module(p, "app_ext_readers_%d" % (abs(hash(os.path.abspath(app))) % 10 ** 8))
    readers = dict(getattr(mod, "READERS", {}) or {})
    conflicts = sorted(set(readers) & set(shared or ()))
    for k in conflicts:
        readers.pop(k)
    return readers, conflicts


def load_design_hints(app, gap_type=None):
    out = []
    md = _ext(app, "design_hints.md")
    if os.path.isfile(md):
        with open(md, encoding="utf-8") as f:
            t = f.read().strip()
        if t:
            out.append(t)
    js = _ext(app, "design_hints.json")
    if os.path.isfile(js):
        with open(js, encoding="utf-8") as f:
            d = json.load(f)
        out += list(d.get("all") or [])
        if gap_type:
            out += list(d.get(gap_type) or [])
    return out


def run_extra_checks(app):
    p = _ext(app, "checks.py")
    if not os.path.isfile(p):
        return []
    res = []
    try:
        mod = _load_module(p, "app_ext_checks_%d" % (abs(hash(os.path.abspath(app))) % 10 ** 8))
    except Exception as e:
        return [{"check": "load", "item": "app_tools/ext/checks.py 加载失败: %r" % e}]
    for name in sorted(dir(mod)):
        fn = getattr(mod, name)
        if name.startswith("check_") and callable(fn):
            try:
                for it in fn(app) or []:
                    res.append({"check": name, "item": it})
            except Exception as e:  # noqa: BLE001
                res.append({"check": name, "item": "运行出错: %r" % e})
    return res


if __name__ == "__main__":
    app = sys.argv[1] if len(sys.argv) > 1 else "."
    r, c = load_readers(app)
    print(json.dumps({"readers": sorted(r), "reader_conflicts": c,
                      "design_hints": len(load_design_hints(app)),
                      "extra_checks": run_extra_checks(app)}, ensure_ascii=False, indent=1))
