#!/usr/bin/env python3
import os, sys, tempfile, shutil
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "runtime"))
sys.dont_write_bytecode = True
import init_app as IA
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
root = Path(tempfile.mkdtemp()); old = root / "old"; ws_root = root / "work"
(old / "exploration" / "parallel" / "sub").mkdir(parents=True); (old / "exploration" / "runs").mkdir(parents=True); (old / "mech").mkdir()
(old / "exploration" / "parallel" / "a__E1_P0.meta.json").write_text('{"x":1}')
(old / "exploration" / "parallel" / "sub" / "f.txt").write_text("d")
(old / "exploration" / "runs" / "local.json").write_text("{}")
os.symlink("../parallel/a__E1_P0.meta.json", old / "exploration" / "runs" / "a__E1_P0.meta.json")
os.symlink("../parallel/sub", old / "exploration" / "runs" / "subdir")
os.symlink("local.json", old / "exploration" / "runs" / "alias.json")
(old / "mech" / "d.py").write_text("x=1"); (old / "tier_config.json").write_text("{}")
ws, ops = IA.init("app1", "native", root=ws_root, src=old)
r = ws / "exploration" / "runs"
f = r / "a__E1_P0.meta.json"
ck("子树外文件链接 → 复制实体", f.exists() and not f.is_symlink() and f.read_text() == '{"x":1}', (f.exists(), f.is_symlink()))
d = r / "subdir"
ck("子树外目录链接 → 绝对链接到旧目录实体", d.is_symlink() and os.path.isabs(os.readlink(d)) and (d / "f.txt").exists(), os.readlink(d) if d.is_symlink() else None)
a = r / "alias.json"
ck("子树内相对链接保留", a.is_symlink() and os.readlink(a) == "local.json" and a.exists())
ck("工作区无断链", IA.check_links(ws) == [])
old2 = root / "old2"; shutil.copytree(old, old2, symlinks=True)
os.symlink("../parallel/missing.json", old2 / "exploration" / "runs" / "gone.json")
try:
    IA.init("app2", "native", root=ws_root, src=old2); raised = False
except SystemExit as e: raised = ("broken" in str(e).lower() or "断链" in str(e))
ck("旧目录里本来就断的链 → init 报错", raised)
shutil.rmtree(root)
for n, ok, info in R: print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(info)))
bad = [x for x in R if not x[1]]; print("test_init_links: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
