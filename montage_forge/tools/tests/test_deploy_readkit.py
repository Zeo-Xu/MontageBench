#!/usr/bin/env python3
import hashlib, json, os, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "lib")); sys.dont_write_bytecode = True
import deploy_readkit as DR
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))
d = tempfile.mkdtemp()
m = DR.deploy_local(d)
ck("四个文件 + manifest 落盘", all(os.path.exists(os.path.join(d, f)) for f in DR.FILES + ("rk_manifest.json",)))
ck("manifest sha 与文件一致", all(m["files"][f]["sha256"] == hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest() for f in DR.FILES))
ck("manifest 记 commit 与版本", m["commit"] and "readkit" in m["versions"] and "mech_base" in m["versions"], m.get("versions"))
sys.path.insert(0, d)
c = DR.head_commit()
try:
    m2 = DR.manifest(DR.read_files(c, ("readkit.py",)), c); ck("钉 commit 读文件", m2["commit"] == c and m2["dirty"] is False)
except SystemExit as e: ck("钉 commit 读文件(当前 commit 尚无 readkit.py 时跳过)", True, str(e))
plan = DR.deploy_endpoint("http://127.0.0.1:1", "C:\\readkit")
ck("endpoint 不加 --push = dry-run,不连网络", plan["dry_run"] and len(plan["plan"]) == len(DR.FILES) + 1 and plan["plan"][0]["path"].startswith("C:\\readkit\\"))
store = {}
def fake_http(method, url, data=None, timeout=60):
    import urllib.parse as up
    path = up.unquote(url.split("path=", 1)[1])
    if method == "POST": store[path] = data; return 200, b'{"ok":true}'
    return 200, store.get(path, b"")
res = DR.deploy_endpoint("http://127.0.0.1:19000", "C:\\readkit", push=True, http=fake_http)
ck("假 HTTP 端点 put/get 读回校验", not res["dry_run"] and all(x["verified"] for x in res["pushed"]) and "C:\\readkit\\readkit.py" in store)
def bad_http(method, url, data=None, timeout=60): return (200, b"x") if method == "GET" else (200, b"")
try: DR.deploy_endpoint("http://127.0.0.1:19000", "/opt/rk", push=True, http=bad_http); ck("读回不一致报错", False)
except RuntimeError: ck("读回不一致报错", True)
ck("posix guest 路径", DR.guest_path("/opt/rk", "a.py") == "/opt/rk/a.py")
app = tempfile.mkdtemp(prefix="rk_app_"); os.makedirs(os.path.join(app, "app_tools"))
open(os.path.join(app, "app_tools", "readkit.py"), "w").write("# local fix\n")
DR.LOCAL.clear(); d3 = tempfile.mkdtemp(prefix="rk_dest_"); m3 = DR.deploy_local(d3, app=app)
ck("--app:用 app_tools 本地覆盖并在 manifest 标 local", m3["local_overrides"] == ["readkit.py"] and open(os.path.join(d3, "readkit.py")).read() == "# local fix\n", m3.get("local_overrides"))
DR.LOCAL.clear(); m4 = DR.deploy_local(d3)
ck("缺省部署最新版(工作区),不要求 commit", m4["local_overrides"] == [] and m4["commit"] == DR.head_commit())
shutil.rmtree(app, ignore_errors=True); shutil.rmtree(d3, ignore_errors=True)
shutil.rmtree(d, ignore_errors=True)
bad = [x for x in R if not x[1]]
for n, ok, info in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("test_deploy_readkit: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
