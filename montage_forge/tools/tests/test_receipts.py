#!/usr/bin/env python3
import copy, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "lib")); sys.dont_write_bytecode = True
import mech_base as MB, receipts as RC
R = []
def ck(n, c, info=""): R.append((n, bool(c), info))

class D(MB.Mechanic):
    DRIVER_VERSION = "1"; VIS_MAP = MB.ALL_VISIBLE; OP_CONTROLS = {"inc": {"control": "button|inc"}}; TIMED_WRITERS = []
    FIELD_READERS = {"a": [{"v": 1, "reader": "rd_a1"}], "b": [{"v": 1, "reader": "rd_b1"}]}
    def rd_a1(self): return 1
    def rd_b1(self): return 2

d = tempfile.mkdtemp(); sp = os.path.join(d, ".gate_secret"); open(sp, "wb").write(os.urandom(32))
key = RC.secret_key(sp, d); key2 = RC.secret_key(sp, d + "/x")
ck("密钥绑定目录(同 probe 密钥方案)", key != key2)
steps = [{"op": "inc", "args": {"k": 1, "_meta": 9}}, {"op": "inc", "args": {"k": 2}}]
states = [{"a": 0, "_nv": []}, {"a": 1, "_nv": []}, {"a": 3, "_nv": ["b"]}]
rec = RC.stamp({"dep_id": "D1", "verdict": "signed"}, key, mech=D, steps=steps, states=states, op_errors=[{"i": 1, "err": "x"}],
               fields=["a"], components={"probe_dep": "1.0"}, tool_files={"receipts": RC.__file__})
ok, why = RC.verify(rec, key); ck("新回执校验通过", ok, why)
ck("签名键齐", all(k in rec for k in ("driver_sig", "step_sig", "steps", "field_reads", "components", "tool_sha")))
ck("field_reads 只含读到的字段", rec["field_reads"] == {"a": 1}, rec["field_reads"])
ck("逐步状态", rec["steps"][1]["ok"] is False and rec["steps"][1]["nv"] == ["b"] and rec["steps"][0]["state_ref"].startswith("st:"))
ck("step_sig 忽略 _ 元数据参数", RC.step_sig(steps) == RC.step_sig([{"op": "inc", "args": {"k": 1}}, {"op": "inc", "args": {"k": 2}}]))
ck("step_sig 区分参数", RC.step_sig(steps) != RC.step_sig([{"op": "inc", "args": {"k": 2}}]))
t = copy.deepcopy(rec); t["verdict"] = "no_dependency"; ck("篡改 → 拒", not RC.verify(t, key)[0])
ck("换密钥 → 拒", not RC.verify(rec, key2)[0])
legacy = {k: v for k, v in rec.items() if k not in ("components",)}; RC.sign(legacy, key)
ck("缺签名字段 → 拒", not RC.verify(legacy, key)[0])
reg = copy.deepcopy(RC.COMPONENTS)
reg["probe_dep"]["1.1"] = "accepted"
ck("组件升版本、旧版本仍 accepted → 旧回执有效", RC.verify(rec, key, reg)[0])
reg["probe_dep"]["1.0"] = "revoked"
ck("旧版本 revoked → 旧回执失效", not RC.verify(rec, key, reg)[0])
r2 = RC.stamp({"x": 1}, key, mech=D, steps=steps, components={"probe_dep": "zz-9"})
ck("未登记的组件版本 → 拒", not RC.verify(r2, key)[0])
ck("tool_sha 不参与有效性(改了文件 sha 仍有效)", RC.verify(dict(RC.sign(dict(rec, tool_sha={"receipts": "deadbeef"}), key)), key)[0])
rb = RC.stamp({"x": 2}, key, mech=D, steps=steps, fields=["b"])
class D2(D):
    FIELD_READERS = dict(D.FIELD_READERS, b=[{"v": 1, "reader": "rd_b1"}, {"v": 2, "reader": "rd_b2"}])
    def rd_b2(self): return 3
ck("stale_receipts 只挑读 b 的回执", RC.stale_receipts({"ra": rec, "rb": rb}, D2) == ["rb"], RC.stale_receipts({"ra": rec, "rb": rb}, D2))
fj, iss = RC.register_readers({}, D, ts="t")
ck("登记读法(只增)", not iss and fj["fields"]["a"]["versions"][0]["src_sha"])
ck("回执与 fields.json 对照通过", RC.check_against_fields(rec, fj, D) == [], RC.check_against_fields(rec, fj, D))
class Dm(D):
    def rd_a1(self): return 100
_, iss = RC.register_readers(copy.deepcopy(fj), Dm)
ck("原地修改 → reader_modified_in_place", any(c == "reader_modified_in_place" for _, c, _ in iss), iss)
ck("对照也能查出原地修改", any(c == "reader_modified_in_place" for _, c, _ in RC.check_against_fields(rec, fj, Dm)))
class Dr(D): FIELD_READERS = {"a": D.FIELD_READERS["a"]}
_, iss = RC.register_readers(copy.deepcopy(fj), Dr)
ck("删旧读法 → reader_removed", any(c == "reader_removed" for _, c, _ in iss), iss)
fj2, iss = RC.register_readers(copy.deepcopy(fj), D2)
ck("加新版本 → 追加不报错", not iss and [v["v"] for v in fj2["fields"]["b"]["versions"]] == [1, 2])
ck("未登记版本 → block", any(c == "unknown_version" for _, c, _ in RC.check_against_fields(dict(rec, field_reads={"a": 7}), fj)))
fj3 = dict(fj, op_controls={"other": {}})
ck("op 不在 op_controls → warn", any(c == "op_not_in_op_controls" and lv == "warn" for lv, c, _ in RC.check_against_fields(rec, fj3)))
bad = [x for x in R if not x[1]]
for n, ok, info in R: print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  %r" % (info,)))
print("test_receipts: %d/%d ok" % (len(R) - len(bad), len(R))); sys.exit(1 if bad else 0)
