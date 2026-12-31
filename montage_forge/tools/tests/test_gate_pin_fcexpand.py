#!/usr/bin/env python3
import hashlib, json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.dirname(HERE); SKILL = os.path.dirname(T)
sys.path[:0] = [os.path.join(T, d) for d in ("lib", "gates")]; sys.dont_write_bytecode = True
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

ga = tempfile.mkdtemp(prefix="mf_ga_"); os.environ["MONTAGE_GATE_APPROVALS"] = ga
import gate_pass as G
import field_class_expand as FX
DEC = "standards/POLICY.md"
cur_sha = G.sha(os.path.join(G.GATES_DIR, "showcase_gate2.py"))
# Build a self-contained temp git repo so the test does not depend on external git history
git_dir = os.path.join(ga, "skill_git")
os.makedirs(os.path.join(git_dir, "tools", "gates"))
os.makedirs(os.path.join(git_dir, "standards"))
open(os.path.join(git_dir, "standards", "POLICY.md"), "w").write("# rulings\n")
old_bytes = b"# historical gate script snapshot\n"
open(os.path.join(git_dir, "tools", "gates", "showcase_gate2.py"), "wb").write(old_bytes)
old_sha = hashlib.sha256(old_bytes).hexdigest()
subprocess.run(["git", "-C", git_dir, "init", "-q"], check=True)
subprocess.run(["git", "-C", git_dir, "config", "user.email", "t@t"], check=True)
subprocess.run(["git", "-C", git_dir, "config", "user.name", "t"], check=True)
subprocess.run(["git", "-C", git_dir, "add", "."], check=True)
subprocess.run(["git", "-C", git_dir, "commit", "-qm", "init"], check=True)
old = subprocess.run(["git", "-C", git_dir, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
orig_skill_root = G.SKILL_ROOT
G.SKILL_ROOT = git_dir
try:
    app = os.path.join(ga, "work", "pinapp"); os.makedirs(app)
    ok, pin = G.accepted_shas(app, "showcase_gate2.py")
    ck("没有 gate_pin:只认当前门脚本", ok == {cur_sha} and pin is None and old_sha not in ok)
    json.dump({"gate_pin": {"commit": old, "decision": "standards/不存在.md"}}, open(os.path.join(ga, "pinapp.json"), "w"))
    ck("decision 文件不存在 → gate_pin 不生效", G.pin_of(app) is None)
    json.dump({"gate_pin": {"commit": old, "decision": DEC, "writers": {"deps_gate1b.py": "ab" * 32}}}, open(os.path.join(ga, "pinapp.json"), "w"))
    ok, pin = G.accepted_shas(app, "showcase_gate2.py")
    ck("有效 gate_pin:钉住 commit 里的门脚本 sha 也认", old_sha in ok and cur_sha in ok and pin["commit"] == old, sorted(ok))
    ck("writers 登记的 sha 也认", "ab" * 32 in G.accepted_shas(app, "deps_gate1b.py")[0])
    os.makedirs(os.path.join(app, "x")); json.dump({"gate_pin": {"commit": old, "decision": DEC}}, open(os.path.join(app, "gate_approvals_sample.json"), "w"))
    app2 = os.path.join(ga, "work", "other"); os.makedirs(app2)
    ck("app 目录里自写的不认(只读 ctl 目录 <app>.json)", G.pin_of(app2) is None)
    d = tempfile.mkdtemp(prefix="mf_fcx_")
    try:
        os.makedirs(os.path.join(d, "tasks")); os.makedirs(os.path.join(d, "oracle_generation"))
        json.dump({"form": "tool_hub", "field_class": {"heading": "presentation", "in__*": "logic", "in__deco*": "presentation", "out__*": "logic"}},
                  open(os.path.join(d, "tier_config.json"), "w"))
        json.dump([{"id": "S1", "tests": [{"id": "t", "logic": [{"path": "in__a", "op": "eq"}, {"path": "res__x", "op": "eq"}]}]}], open(os.path.join(d, "tasks", "ledger.json"), "w"))
        json.dump({"runs": [{"states": [{"heading": "h", "in__a": 1, "out__y": 2, "in__decoBar": 3, "_nv": []}]}]}, open(os.path.join(d, "oracle_generation", "S1.json"), "w"))
        add, miss, hit = FX.expand(json.load(open(os.path.join(d, "tier_config.json")))["field_class"], FX.observed_fields(d))
        ck("展开:in__a / out__y → logic;更具体的 in__deco* → presentation;精确键不动;没匹配的列出", add == {"in__a": "logic", "out__y": "logic", "in__decoBar": "presentation"}
           and miss == ["res__x"], (add, miss))
        FX.main(["--app", d, "--write"])
        fc = json.load(open(os.path.join(d, "tier_config.json")))["field_class"]
        ck("--write:写回精确键,通配键保留,有备份", fc.get("in__a") == "logic" and "in__*" in fc and any(f.startswith("tier_config.json.bak_fcexpand_") for f in os.listdir(d)))
        sys.path.insert(0, os.path.join(T, "lib")); import rules as RL
        ck("rules.field_class(只认精确键)现在能分类展开出的字段", RL.field_class({"field_class": fc}, "out__y") == "logic")
    finally:
        shutil.rmtree(d)
finally:
    G.SKILL_ROOT = orig_skill_root
    shutil.rmtree(ga)
for n, ok_, info in R: print(("ok   " if ok_ else "FAIL ") + n + ("" if ok_ else "  " + str(info)[:300]))
bad = [x for x in R if not x[1]]; print("test_gate_pin_fcexpand: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
