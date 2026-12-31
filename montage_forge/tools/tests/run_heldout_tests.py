#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_heldout_tests.py — MontageForge Stage 1 (00–40) unit & regression test runner.

Runs all self-contained synthetic tests for lib, gates, explore, deps, showcase, heldout, and runtime.
Usage: python3 tools/tests/run_heldout_tests.py [--only name1,name2] [--tmp DIR]
"""
import argparse, json, os, re, subprocess, sys, time

TESTS = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(TESTS)
H = os.path.join(TESTS, "heldout")
LIB, HELD = os.path.join(TOOLS, "lib"), os.path.join(TOOLS, "heldout")


def plan():
    t = lambda f: os.path.join(H, f)
    items = [
        ("units", [os.path.join(TESTS, "test_units.py")]),
        ("readkit_basic", [os.path.join(TESTS, "test_readkit_basic.py")]),
        ("wait_stable", [os.path.join(TESTS, "test_wait_stable.py")]),
        ("read_stable_js", [os.path.join(TESTS, "test_read_stable_js.py")]),
        ("mech_base", [os.path.join(TESTS, "test_mech_base.py")]),
        ("receipts", [os.path.join(TESTS, "test_receipts.py")]),
        ("driver_lint", [os.path.join(TESTS, "test_driver_lint.py")]),
        ("deploy_readkit", [os.path.join(TESTS, "test_deploy_readkit.py")]),
        ("overrides", [os.path.join(TESTS, "test_overrides.py")]),
        ("overrides_wiring", [os.path.join(TESTS, "test_overrides_wiring.py")]),
        ("side_channel_policy", [t("test_side_channel_policy.py")]),
        ("comparators_selftest", [os.path.join(LIB, "comparators.py"), "selftest"]),
        ("casefold_eq", [os.path.join(TESTS, "test_casefold_eq.py")]),
        ("separator_ws", [os.path.join(TESTS, "test_separator_ws.py")]),
        ("inline_reorder", [os.path.join(TESTS, "test_inline_reorder.py")]),
        ("reg_cmp_gates", [t("test_reg_cmp_gates.py")]),
        ("harness_rule_waiver", [os.path.join(TESTS, "showcase", "test_harness_rule_waiver.py")]),
        ("env_doctor", [os.path.join(TESTS, "runtime", "test_env_doctor.py")]),
        ("switch_unit", [t("test_switch_unit.py"), HELD]),
        ("oracle_selftest", [t("test_oracle_selftest.py"), LIB]),
        ("frames_typing", [os.path.join(TESTS, "showcase", "test_frames_typing.py")]),
        ("offline_rejudge", [os.path.join(TESTS, "showcase", "test_offline_rejudge.py")]),
        ("cdp_fast", [os.path.join(TESTS, "test_cdp_fast.py")]),
        ("effect_paths", [os.path.join(TESTS, "showcase", "test_effect_paths.py")]),
        ("workspace_deps", [t("test_workspace_deps.py")]),
        ("heldout_scope", [t("test_heldout_scope.py")]),
        ("review_override", [t("test_review_override.py")]),
        ("count_content", [t("test_count_content.py")]),
        ("goal_leak", [os.path.join(TESTS, "showcase", "test_goal_leak.py")]),
        ("read_fail_acct", [os.path.join(TESTS, "deps", "test_read_fail_acct.py")]),
        ("reload_waive", [os.path.join(TESTS, "deps", "test_reload_waive.py")]),
        ("location_toolhub", [os.path.join(TESTS, "deps", "test_location_toolhub.py")]),
        ("breaker_round", [os.path.join(TESTS, "deps", "test_breaker_round.py")]),
        ("tstate_receipt", [t("test_tstate_receipt.py")]),
        ("untestable_split", [t("test_untestable_split.py")]),
        ("skeleton_cap_inplace", [t("test_skeleton_cap_inplace.py")]),
        ("gate_pass_subset", [os.path.join(TESTS, "test_gate_pass_subset.py")]),
        ("xform_tolerance", [t("test_xform_tolerance.py")]),
        ("review_nonassert", [t("test_review_nonassert.py")]),
        ("reseed_policy", [os.path.join(TESTS, "showcase", "test_reseed_policy.py")]),
        ("selfcheck_override", [t("test_selfcheck_override.py")]),
        ("setting_readback_reopen", [t("test_setting_readback_reopen.py")]),
        ("frames_deadzone", [os.path.join(TESTS, "showcase", "test_frames_deadzone.py")]),
        ("frames_align", [os.path.join(TESTS, "showcase", "test_frames_align.py")]),
        ("reveal", [os.path.join(TESTS, "showcase", "test_reveal.py")]),
        ("probe_class", [t("test_probe_class.py")]),
        ("derived_writer", [os.path.join(TESTS, "deps", "test_derived_writer.py")]),
        ("receipt_remap", [t("test_receipt_remap.py")]),
        ("freeze_lint", [t("test_freeze_lint.py")]),
        ("display_rules", [t("test_display_rules.py")]),
        ("stub_gen", [t("test_stub_gen.py")]),
        ("clock_abs", [os.path.join(TESTS, "test_clock_abs.py")]),
        ("cdp_probe", [os.path.join(TESTS, "test_cdp_probe.py")]),
        ("judge_mask", [os.path.join(TESTS, "showcase", "test_judge_mask.py")]),
        ("review_redteam_void", [t("test_review_redteam_void.py")]),
        ("env_bound_time", [t("test_env_bound_time.py")]),
        ("positional_nth", [t("test_positional_nth.py")]),
        ("mech_assert_filter", [t("test_mech_assert_filter.py"), HELD]),
        ("cov_fix", [t("test_cov_fix.py"), LIB]),
        ("demos_prune", [os.path.join(TESTS, "showcase", "test_demos_prune.py")]),
        ("retired_denominator", [os.path.join(TESTS, "showcase", "test_retired_denominator.py")]),
        ("rec_ffmpeg", [os.path.join(TESTS, "showcase", "test_rec_ffmpeg.py")]),
    ]
    return [(n, argv) for n, argv in items if os.path.exists(argv[0])]


LINE = re.compile(r"^\s*(ok|PASS|FAIL)\s+(.*?)(?:\s+got=.*|\s{2,}.*)?$")


def outcomes(out):
    res = {}
    for l in out.splitlines():
        m = LINE.match(l)
        if m: res[m.group(2).strip()[:160]] = "ok" if m.group(1) in ("ok", "PASS") else "FAIL"
    return res


def run(argv, tmp):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               MONTAGE_TEST_TMP=os.path.join(tmp, "work"),
               MONTAGE_TEST_OUT=os.path.join(tmp, "out"))
    os.makedirs(env["MONTAGE_TEST_TMP"], exist_ok=True)
    os.makedirs(env["MONTAGE_TEST_OUT"], exist_ok=True)
    t0 = time.time()
    r = subprocess.run([sys.executable] + argv, capture_output=True, text=True, env=env, cwd=tmp, timeout=600)
    return r.returncode, r.stdout + r.stderr, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--tmp", default="/tmp/montage_forge_tests")
    a = ap.parse_args()
    os.makedirs(a.tmp, exist_ok=True)
    want = set(a.only.split(",")) if a.only else None
    rows, bad = [], 0
    for name, argv in plan():
        if want and name not in want: continue
        rc, out, dt = run(argv, a.tmp)
        o = outcomes(out)
        ok = (rc == 0)
        if not ok: bad += 1
        rows.append({"name": name, "rc": rc, "secs": round(dt, 1), "n": len(o), "ok": sum(1 for v in o.values() if v == "ok")})
        print(f"[{'PASS' if ok else 'FAIL'}] {name:28s} rc={rc} ({dt:.1f}s) {rows[-1]['ok']}/{rows[-1]['n']}", flush=True)
        if not ok:
            print("  --- output tail ---")
            for l in out.splitlines()[-25:]:
                print("  " + l)
    with open(os.path.join(a.tmp, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"\nTOTAL: {len(rows) - bad}/{len(rows)} suites passed.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
