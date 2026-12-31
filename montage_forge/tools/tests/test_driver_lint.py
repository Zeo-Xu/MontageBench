#!/usr/bin/env python3
import json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "lib")); sys.path.insert(0, os.path.join(ROOT, "tools", "gates")); sys.dont_write_bytecode = True
import driver_lint as DL, receipts as RC
os.environ["MONTAGE_FORGE_ROOT"] = ROOT
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
def codes(r, lv="block"): return {c for l, c, _ in r["issues"] if l == lv}
LINT = os.path.join(ROOT, "tools", "gates", "driver_lint.py")
def run(*a): return subprocess.run([sys.executable, LINT] + list(a), capture_output=True, text=True).returncode

for f in ("web_cdp_driver.py", "uia_driver.py"):
    p = os.path.join(ROOT, "templates", "driver", f)
    r = DL.lint_driver(p); ck("模板 %s 通过" % f, DL.verdict(r) == "PASS" and r["standard"], r["issues"])
ck("CLI 模板 exit 0", run("--driver", os.path.join(ROOT, "templates", "driver", "web_cdp_driver.py")) == 0)

app = os.path.join(HERE, "fixtures", "driver_lint", "minimal_app")
r = DL.lint_app(app, max_states=5)
ck("极简驱动:空 VIS_MAP → no_vis_map", "no_vis_map" in codes(r), r["issues"])
ck("极简驱动:只经 finalize → nv_not_forced 或动态 nv_missing", {"nv_not_forced", "nv_missing"} & codes(r), r["issues"])
ck("动态:2 个快照文件 1 步缺 _nv", r["states"] == {"files": 2, "steps": 4, "missing_nv": 1, "example": r["states"]["example"]}, r["states"])
ck("CLI 极简驱动 exit 3", run("--app", app) == 3)

d = tempfile.mkdtemp()
src = open(os.path.join(ROOT, "templates", "driver", "web_cdp_driver.py"), encoding="utf-8").read()
src = re.sub(r"_SKILL\s*=\s*\(.*?\n\)", '_SKILL = %r  # MONTAGE_FORGE_ROOT' % ROOT, src, count=1, flags=re.S)
def write(name, s): p = os.path.join(d, name); open(p, "w", encoding="utf-8").write(s); return p
p1 = write("nv_none.py", re.sub(r"    VIS_MAP\s*=\s*\{.*?\n    \}\n", "", src, count=1, flags=re.S))
ck("驱动缺 VIS_MAP → block", "missing_vis_map" in codes(DL.lint_driver(p1)), DL.lint_driver(p1)["issues"])
p2 = write("over.py", src + "\n\nclass Driver2(Driver):\n    def snapshot(self): return {}\n")
ck("覆盖 snapshot → block", "snapshot_overridden" in codes(DL.lint_driver(p2, "Driver2")))
p3 = write("drv.py", src)
C = DL.load_class(p3, "Driver"); fj, iss = RC.register_readers({}, C, ts="t")
r = DL.lint_driver(p3, None, fj); ck("登记后未改 → PASS", DL.verdict(r) == "PASS", r["issues"])
write("drv.py", src.replace('def rd_result_v1(self): return self._raw.get("result")', 'def rd_result_v1(self): return (self._raw.get("result") or [])[:3]'))
r = DL.lint_driver(p3, None, fj); ck("读法原地修改 → reader_modified_in_place", "reader_modified_in_place" in codes(r), r["issues"])
write("drv.py", src.replace('    def rd_result_v1(self): return self._raw.get("result")',
                             '    def rd_result_v1(self): return self._raw.get("result")\n    def rd_result_v2(self): return (self._raw.get("result") or [])[:3]')
                     .replace('"result": [{"v": 1, "reader": "rd_result_v1", "container": ".result", "class": "logic"}]',
                              '"result": [{"v": 1, "reader": "rd_result_v1", "container": ".result", "class": "logic"}, {"v": 2, "reader": "rd_result_v2"}]'))
r = DL.lint_driver(p3, None, fj); ck("新增读法版本 → 不拦(只提示未登记)", DL.verdict(r) == "PASS", r["issues"])
r = DL.lint_driver(p3, None, None); ck("无 fields.json → 不做 ③,其余照查", DL.verdict(r) == "PASS")
og = os.path.join(d, "T001.json"); json.dump({"runs": [{"states": [{"a": 1}]}]}, open(og, "w"))
r = DL.lint_driver(p3, None, fj, [og]); ck("动态缺 _nv → nv_missing", "nv_missing" in codes(r))
shutil.rmtree(d, ignore_errors=True)
bad = [x for x in R if not x[1]]
for n, ok, info in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("test_driver_lint: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
