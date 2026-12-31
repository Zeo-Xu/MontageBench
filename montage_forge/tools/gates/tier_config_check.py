#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tier_config_check.py — app 级配置完整性检查(见 standards/TIER_CONFIG.md)。离线,只读。
skill 是通用的,每个 app 的具体取值放在 <app>/tier_config.json。
有几项漏填不会报错、只会悄悄产出不公平的题(不可见字段被当结果字段、缩进被空白归一吃掉、刷新类深依赖一条都出不来),所以这里要求:
 每个关键项 **要么填了(非空),要么在 tier_config.config_na 里写明"本 app 不适用"的理由**(≥8 字)。
 另查:reload_op / lifecycle_ops 里的 op 必须在 mech/ops.json 里实现。
关键项见 REQUIRED(含义与怎么定见 standards/TIER_CONFIG.md)。
谁调用:check_done_deps(--heldout 或 --tier3-dep-coverage 时,缺项 = gate2 FAIL)· 也可单独跑。
扩展配置键(field_class / frame_fields / field_visibility / rule_points / today_field …,见 standards/TIER_CONFIG.md)
 由 rules.config_issues 查(失败串以 "rules: " 开头,check_done_deps 在 --heldout 时直接调 rules.gate2_issues);本脚本负责基础必填键,
 --with-rules 时把 rules 的问题一并列出。
用法: tier_config_check.py --app . → 有缺项 exit 2
"""
import argparse, json, os, sys

REQUIRED = {
    "reader_ops": "tier3 读接口 op → 投影字段(依赖候选的唯一人工点)",
    "basic_writer_ops": "不算状态写者的 op(建对象 / 内容输入 / 导航)",
    "nonvisible_fields": "用户看不见、复刻件无从对齐的字段(随视口变的行数、DOM 结构计数、内部标志)",
    "field_cmp": "缩进 / 换行 / 分隔符有语义的字段怎么比(exact|text|ws|num)",
    "reload_op": "刷新 op {op,args}(mech 要实现;没有就出不了'刷新后仍生效'类深依赖与 E 类生命周期演示)",
    "lifecycle_ops": "撤销 / 重做 / 刷新在本 app 的 op 写法(E 类逻辑点与覆盖账本的生命周期格)",
}

def gaps(app, tc=None):
    tcp = os.path.join(app, "tier_config.json")
    if tc is None: tc = json.load(open(tcp, encoding="utf-8")) if os.path.exists(tcp) else {}
    na = tc.get("config_na") or {}; out = []
    for k, why in REQUIRED.items():
        if tc.get(k) not in (None, "", [], {}): continue
        r = na.get(k)
        if isinstance(r, str) and len(r.strip()) >= 8: continue
        out.append("%s 未填,也没在 config_na 写不适用理由 —— %s" % (k, why))
    mp = os.path.join(app, "mech", "ops.json")
    if os.path.exists(mp):
        try:
            ops = set(json.load(open(mp, encoding="utf-8")))
            want = []
            r = tc.get("reload_op")
            if r: want.append(("reload_op", r.get("op") if isinstance(r, dict) else r))
            lraw = tc.get("lifecycle_ops")
            if isinstance(lraw, dict):
                for name, specs in lraw.items():
                    for s in (specs if isinstance(specs, list) else [specs]):
                        if isinstance(s, dict) and s.get("op"): want.append(("lifecycle_ops." + name, s["op"]))
                        elif isinstance(s, str) and s: want.append(("lifecycle_ops." + name, s))
            elif isinstance(lraw, list):
                for s in lraw:
                    if isinstance(s, str) and s: want.append(("lifecycle_ops", s))
            elif isinstance(lraw, str) and lraw:
                want.append(("lifecycle_ops", lraw))
            out += ["%s 的 op %r 不在 mech/ops.json(Mechanic 里实现它)" % (k, op) for k, op in want if op not in ops]
        except Exception as e: out.append("mech/ops.json 读不了: %s" % e)
    return out

def gaps_with_rules(app, tc=None):
    """gaps + rules.gate2_issues(后者每条以 "rules: " 开头);rules 出错转成一条失败串,不抛"""
    out = gaps(app, tc)
    try:
        lib_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
        if lib_dir not in sys.path:
            sys.path.insert(0, lib_dir)
        import rules
        out += rules.gate2_issues(app, tc)
    except Exception as e:
        out.append("rules: 内部错误 %s: %s" % (type(e).__name__, e))
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--app", default="."); ap.add_argument("--with-rules", action="store_true"); a = ap.parse_args()
    g = (gaps_with_rules if a.with_rules else gaps)(os.path.abspath(a.app))
    if not g: print("tier_config_check: OK(关键项都已填或写明不适用)"); return
    print("tier_config_check: %d 项未定" % len(g)); [print("  -", x) for x in g]
    print("  填法见 standards/TIER_CONFIG.md;确实不适用的写进 tier_config.config_na {键: 理由}")
    sys.exit(2)
if __name__ == "__main__": main()
