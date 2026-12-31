#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_stage5_suite.py — Offline stdlib-only unit & end-to-end verification suite
for MontageForge Stage 5 (`50_drive_and_view`). Invoked via `montage-forge lib test-stage5`.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = TESTS_DIR.parent
SKILL_ROOT = TOOLS_DIR.parent
for p in (
    str(TOOLS_DIR),
    str(TOOLS_DIR / "lib"),
    str(TOOLS_DIR / "drive"),
    str(TOOLS_DIR / "view"),
    str(TOOLS_DIR / "gates"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import api_index  # noqa: E402
import da  # noqa: E402
import dead_paths  # noqa: E402
import doctor  # noqa: E402
import idloc  # noqa: E402
import idloc_lint  # noqa: E402
import lock as locker  # noqa: E402
import nv_queue  # noqa: E402
import probe_ids  # noqa: E402
import run as runner  # noqa: E402
import spot_check  # noqa: E402
import stage5_common as C  # noqa: E402
import stage5_gate4  # noqa: E402
import stage5_gate5  # noqa: E402
import stage5_gate_pass as GP  # noqa: E402
import strict_rules  # noqa: E402
import view_audit  # noqa: E402
import view_build  # noqa: E402
import view_contract  # noqa: E402
import view_pack  # noqa: E402
import view_pack_audit  # noqa: E402
import view_sync  # noqa: E402


def _make_mini_workspace(root: Path) -> tuple[Path, Path]:
    """Create a complete 3-control + 1 system-channel Todo mini-workspace and fixture JSON."""
    app = root / "demo_todo"
    (app / "tasks").mkdir(parents=True)
    (app / "oracle_generation").mkdir(parents=True)
    (app / "demos").mkdir(parents=True)
    (app / "drive" / "drivers" / "tasks").mkdir(parents=True)
    (app / "view").mkdir(parents=True)

    # Dummy deliverable demo mp4
    (app / "demos" / "demo_01.mp4").write_bytes(b"FAKE_MP4_STREAM_DEMO_01_BYTES")

    # Upstream frozen Stage 4 artifacts
    ledger = {
        "tasks": [
            {
                "id": "S01",
                "src": "showcase",
                "args": {"title": "Welcome"},
                "clean_steps": [{"step_id": "step_1", "op": "add_task"}],
            },
            {
                "id": "H01",
                "src": "heldout",
                "args": {"urgent": True},
                "steps": [{"step_id": "step_1"}, {"step_id": "final"}],
                "assertions": [
                    {"step": "final", "path": "items", "op": "eq", "expected": ["Welcome", "Buy milk"]},
                    {"step": "final", "path": "urgent", "op": "eq", "expected": True},
                    {"step": "final", "path": "items/0", "op": "ne", "expected": "WRONG_SECRET_GT_TOKEN"},
                ],
            },
        ]
    }
    C.atomic_write_json(app / "tasks" / "ledger.json", ledger)
    C.atomic_write_json(
        app / "oracle_generation" / "H01.json",
        {"runs": [{"t0": 1734688000.0, "snapshots": {"final": {"_nv": {"internal_seq": 99}}}}]},
    )
    C.atomic_write_json(app / "tier_config.json", {"nonvisible_fields": [], "strict_rules": []})

    # Stage 5 core tables
    C.write_tsv_atomic(
        app / "drive" / "ID_TABLE.tsv",
        C.TSV_HEADERS["ID_TABLE.tsv"],
        [
            {"id": "TODO-0001", "page": "main", "role": "button", "repeat": "1", "container_id": "", "origin": "task", "system_type": "", "semantic_note": "submit"},
            {"id": "TODO-0002", "page": "main", "role": "listitem", "repeat": "[i]", "container_id": "", "origin": "task", "system_type": "", "semantic_note": "items group"},
            {"id": "TODO-0003", "page": "main", "role": "listitem", "repeat": "1", "container_id": "", "origin": "demo_only", "system_type": "", "semantic_note": "pinned item"},
            {"id": "TODO-0004", "page": "main", "role": "switch", "repeat": "1", "container_id": "", "origin": "task", "system_type": "", "semantic_note": "urgent switch"},
            {"id": "TODO-S001", "page": "main", "role": "system", "repeat": "1", "container_id": "", "origin": "system", "system_type": "clipboard", "semantic_note": "os clipboard"},
        ],
    )
    C.write_tsv_atomic(
        app / "drive" / "ORIG_MAP.tsv",
        C.TSV_HEADERS["ORIG_MAP.tsv"],
        [
            {"id": "TODO-0001", "locator": "role=button[name=\"Add Task\"]", "state_rules": "", "notes": "btn"},
            {"id": "TODO-0002", "locator": "css=ul.task-list > li.task-item", "state_rules": "", "notes": "list"},
            {"id": "TODO-0003", "locator": "css=ul.task-list > li.task-item[data-pinned=\"1\"]", "state_rules": "", "notes": "pinned"},
            {"id": "TODO-0004", "locator": "css=div.urgent-toggle", "state_rules": "::checked=class(.is-on)", "notes": "switch"},
            # NOTE: TODO-S001 (clipboard) intentionally omitted from ORIG_MAP (OS channel exempt!)
        ],
    )
    C.write_tsv_atomic(
        app / "drive" / "GESTURES.tsv",
        C.TSV_HEADERS["GESTURES.tsv"],
        [{"gesture_class": "click", "key_or_params": "-", "scope": "both", "demo_ref": "demo_01@12s", "notes": "click"}],
    )
    C.atomic_write_json(
        app / "drive" / "runtime_profile.json",
        {
            "schema_version": "stage5.runtime_profile.v1",
            "app_id": "demo_todo",
            "platform": "web",
            "backend": "cdp",
            "display": {"width": 1280, "height": 800, "device_scale_factor": 1.0},
            "locale": "en-US",
            "timezone": "UTC",
            "runtime_baseline": {"engine": "chromium", "version": "131.0"},
            "gesture_settle_ms": 120,
            "dialog_policy": "auto_accept",
            "target_entry": {"orig": {"url": "http://127.0.0.1:3000/internal-orig", "reset_hook": "scripts/reset_orig.sh"}},
            "task_overrides": {},
        },
    )

    # Probe snapshot for demo_only TODO-0003
    probe_ids.merge_probe_entries(
        app,
        {
            "TODO-0003": {
                "origin": "demo_only",
                "page": "main",
                "role": "listitem",
                "role_source": "idloc_ax",
                "visible_text": "",
                "node_sig": "css=ul.task-list > li.task-item",  # same node_sig as TODO-0002 (group + single dual ID!)
                "positive_read": True,
                "pre_state_note": "initial",
            }
        },
    )

    # Drivers
    (app / "drive" / "__init__.py").write_text("", encoding="utf-8")
    (app / "drive" / "drivers" / "__init__.py").write_text("", encoding="utf-8")
    (app / "drive" / "drivers" / "tasks" / "__init__.py").write_text("", encoding="utf-8")
    (app / "drive" / "drivers" / "ops.py").write_text(
        'def click_add(ctx):\n'
        '    ctx.idloc.op_begin("click_add")\n'
        '    ctx.idloc.click("TODO-0001")\n\n'
        'def set_urgent(ctx, enabled: bool):\n'
        '    ctx.idloc.op_begin("set_urgent")\n'
        '    el = ctx.idloc.find("TODO-0004")\n'
        '    if ctx.idloc.is_checked(el) != enabled:\n'
        '        ctx.idloc.click(el)\n',
        encoding="utf-8",
    )
    (app / "drive" / "drivers" / "fields.py").write_text(
        'from idloc import IdlocError\n\n'
        'def snapshot_main(ctx) -> dict:\n'
        '    ctx.idloc.op_begin("snapshot:final")\n'
        '    reads, errs = {}, {}\n'
        '    try:\n'
        '        reads["items"] = [ctx.idloc.read_text(x) for x in ctx.idloc.find_all("TODO-0002")]\n'
        '    except IdlocError as e:\n'
        '        reads["items"] = None\n'
        '        errs["items"] = e.code\n'
        '    try:\n'
        '        reads["urgent"] = ctx.idloc.is_checked("TODO-0004")\n'
        '    except IdlocError as e:\n'
        '        reads["urgent"] = None\n'
        '        errs["urgent"] = e.code\n'
        '    reads["_readErrors"] = errs\n'
        '    return reads\n',
        encoding="utf-8",
    )
    (app / "drive" / "drivers" / "tasks" / "H01.py").write_text(
        'from drive.drivers import ops, fields\n\n'
        'def run(ctx) -> None:\n'
        '    _ = ctx.idloc.read_clipboard("TODO-S001")\n'
        '    ctx.record_snapshot("step_1", fields.snapshot_main(ctx))\n'
        '    ops.set_urgent(ctx, enabled=ctx.args["urgent"])\n'
        '    ops.click_add(ctx)\n'
        '    ctx.record_snapshot("final", fields.snapshot_main(ctx))\n',
        encoding="utf-8",
    )

    fixture_path = root / "fixture.json"
    C.atomic_write_json(
        fixture_path,
        {
            "elements": {
                "TODO-0001": [{"text": "Add Task", "on_click_append": {"target_id": "TODO-0002", "item": {"text": "Buy milk"}}}],
                "TODO-0002": [{"text": "Welcome"}],
                "TODO-0003": [{"text": "Welcome"}],
                "TODO-0004": [{"checked": False}],
            },
            "system": {"read_clipboard": ""},
        },
    )
    return app, fixture_path


class TestIdlocLintAndMerge(unittest.TestCase):
    def test_core_sha256_and_valid_ext_template_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idloc_copy = Path(td) / "idloc"
            shutil.copytree(TOOLS_DIR / "idloc", idloc_copy)
            shutil.copy(
                SKILL_ROOT / "templates" / "drive" / "ext_atom_template.py",
                idloc_copy / "ext" / "read_sample_metric.py",
            )
            ok, errs = idloc_lint.lint_idloc_tree(idloc_copy)
            self.assertTrue(ok, f"Expected valid template ext to pass, got: {errs}")

    def test_tampered_core_sha256_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idloc_copy = Path(td) / "idloc"
            shutil.copytree(TOOLS_DIR / "idloc", idloc_copy)
            with open(idloc_copy / "std" / "primitives.py", "a", encoding="utf-8") as f:
                f.write("\n# tampered\n")
            ok, errs = idloc_lint.lint_idloc_tree(idloc_copy)
            self.assertFalse(ok)
            self.assertTrue(any("CORE.sha256" in e for e in errs))

    def test_adversarial_ext_violations(self) -> None:
        cases = {
            "cross_ext_import": (
                "read_bad_import.py",
                'from idloc._api_meta import idloc_api\nfrom idloc.ext.other_ext import foo\n'
                '@idloc_api(tier="ext", kind="read", id_args=("t",), platforms=("cdp","uia"))\n'
                'def read_bad_import(ctx, t): return foo(ctx, t)\n',
                "[R1]",
            ),
            "dishonest_meta": (
                "read_fake_meta.py",
                'from idloc._api_meta import idloc_api\nfrom idloc import std\n'
                '@idloc_api(tier="ext", kind="read", id_args=("t",), platforms=("cdp","uia"), raises=())\n'
                'def read_fake_meta(ctx, t, u=None):\n'
                '    return std.find(ctx, t, within=u)\n',
                "[R2]",
            ),
            "cdp_eval_escape": (
                "read_js_escape.py",
                'from idloc._api_meta import idloc_api\nfrom idloc import kernel, std\n'
                '@idloc_api(tier="ext", kind="read", id_args=("t",), platforms=("cdp","uia"), raises=("NOT_FOUND","AMBIGUOUS","UNKNOWN_ID"))\n'
                'def read_js_escape(ctx, t):\n'
                '    el = std.find(ctx, t)\n'
                '    def _c(): return kernel.cdp_eval_on(el, "function(){ return this.ownerDocument.title; }")\n'
                '    def _u(): return kernel.uia_query(el, scope="self", props=("Name",), visible_only=True)\n'
                '    return kernel.dispatch_backend(el, cdp=_c, uia=_u)\n',
                "[R3]",
            ),
            "while_and_wash": (
                "read_wash_loop.py",
                'from idloc._api_meta import idloc_api\nfrom idloc import kernel, std\n'
                '@idloc_api(tier="ext", kind="read", id_args=("t",), platforms=("cdp","uia"), raises=("NOT_FOUND","AMBIGUOUS","UNKNOWN_ID"))\n'
                'def read_wash_loop(ctx, t):\n'
                '    while False: pass\n'
                '    txt = kernel.read_text(ctx, t)\n'
                '    return txt.lower()\n',
                "[R4]",
            ),
            "app_private_and_literal_id": (
                "read_priv_sel.py",
                'from idloc._api_meta import idloc_api\n'
                '@idloc_api(tier="ext", kind="read", id_args=("t",), platforms=("cdp","uia"))\n'
                'def read_priv_sel(ctx, t):\n'
                '    x = ".cm-editor TODO-0001"\n'
                '    return x\n',
                "[R5]",
            ),
            "single_platform_and_magic_px": (
                "read_magic_px.py",
                'from idloc._api_meta import idloc_api\nfrom idloc import kernel, std\n'
                '@idloc_api(tier="ext", kind="web_geometry", id_args=("t",), platforms=("cdp",), raises=("NOT_FOUND","AMBIGUOUS","UNKNOWN_ID"))\n'
                'def read_magic_px(ctx, t):\n'
                '    el = std.find(ctx, t)\n'
                '    g = kernel.element_geometry(el)\n'
                '    return g.raw_box.width > 120\n',
                "[R6]",
            ),
        }
        with tempfile.TemporaryDirectory() as td:
            for label, (fname, code, expected_tag) in cases.items():
                fp = Path(td) / fname
                fp.write_text(code, encoding="utf-8")
                errs = idloc_lint.lint_ext_file(fp)
                self.assertTrue(
                    any(expected_tag in e for e in errs),
                    f"Case {label}: expected {expected_tag} in {errs}",
                )


class TestDaStaticAudit(unittest.TestCase):
    def test_da_catches_bare_except_onepath_gt_stack_and_web_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            ok, findings = da.run_da(app, task_id="H01", post_lock=False)
            self.assertTrue(ok, f"Clean workspace should pass da: {findings}")

            # Inject bare except Exception, R3-onepath else fallback, R2-gt, R3-stack
            bad_task = app / "drive" / "drivers" / "tasks" / "H02.py"
            bad_task.write_text(
                'def run(ctx) -> None:\n'
                '    secret = "WRONG_SECRET_GT_TOKEN"\n'
                '    if "uia" == "cdp": pass\n'
                '    try:\n'
                '        if ctx.idloc.is_visible("TODO-0001"):\n'
                '            ctx.idloc.read_text("TODO-0001")\n'
                '        else:\n'
                '            ctx.idloc.read_text("TODO-0004")\n'
                '    except Exception:\n'
                '        ctx.idloc.click("TODO-0001")\n',
                encoding="utf-8",
            )
            ok2, findings2 = da.run_da(app, task_id="H02", post_lock=False)
            self.assertFalse(ok2)
            rule_ids = {f.rule_id for f in findings2}
            for expected in ("R2-gt", "R3-stack", "R3-snapraise", "R3-onepath"):
                self.assertIn(expected, rule_ids, f"Missing {expected} in {rule_ids}")


class TestEndToEndStage5Pipeline(unittest.TestCase):
    def test_full_pipeline_gate4_gate5_and_view_drop_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))

            # Step 0: nv-queue -> resolve _nv item
            q = nv_queue.build_nv_queue(app)
            self.assertEqual(len(q["items"]), 1)
            q["items"][0]["disposition"] = "dropped"
            C.atomic_write_json(app / "drive" / "nv_review_queue.json", q)

            # 5B: lock H01 (runs built-in idloc-lint + da + dual-run + state_rules_evidence + 7-slice SHAs)
            ok_lock, errs_lock = locker.lock_task(app, "H01", idloc_dir=TOOLS_DIR / "idloc", mock_fixture=fixture)
            self.assertTrue(ok_lock, f"lock_task failed: {errs_lock}")

            # Verify dead_paths + strict_rules
            ok_dp, errs_dp = dead_paths.verify_dead_paths(app)
            self.assertTrue(ok_dp, f"dead_paths failed: {errs_dp}")
            strict_rules.generate_strict_rules(app)

            # Sign & verify Gate 4
            ok_g4, errs_g4 = stage5_gate4.run_gate4(app, idloc_dir=TOOLS_DIR / "idloc")
            self.assertTrue(ok_g4, f"Gate 4 failed: {errs_g4}")
            v4_ok, v4_msg = GP.verify("4", app)
            self.assertTrue(v4_ok, v4_msg)

            # 5C: build candidate view -> polish descriptions with valid desc_check quotes -> sync-evidence
            cand_rows, _ = view_build.build_view(app)
            self.assertEqual([r["id"] for r in cand_rows], ["TODO-0001", "TODO-0002", "TODO-0003", "TODO-0004"])
            desc_map = {
                "TODO-0001": ("Add Task", ""),
                "TODO-0002": ("", "Location: main page task list area; Appearance: single-line list item; Boundary: one task row container"),
                "TODO-0003": ("", "Location: top of main page task list; Appearance: pinned welcome task row; Boundary: same element as the matching item in TODO-0002"),
                "TODO-0004": ("", 'Location: right side of top new-task form; Appearance: rounded toggle switch; Boundary: switch control only, excluding left label "Urgent"'),
            }
            for r in cand_rows:
                vn, ds = desc_map[r["id"]]
                r["visible_name"] = vn
                r["description"] = ds
            C.write_tsv_atomic(app / "view" / "REPLICA_VIEW.candidate.tsv", C.TSV_HEADERS["REPLICA_VIEW.tsv"], cand_rows)

            ok_sync, errs_sync = view_sync.sync_evidence(app, approve_reviewed=True)
            self.assertTrue(ok_sync, f"view_sync failed: {errs_sync}")

            # Read-only audits #1 & #2
            ok_vc, errs_vc = view_contract.audit_view_contract(app)
            self.assertTrue(ok_vc, f"view_contract failed: {errs_vc}")
            ok_va, errs_va = view_audit.audit_view_text(app)
            self.assertTrue(ok_va, f"view_audit failed: {errs_va}")

            # Adversarial check on desc_check quote invariant
            bad_quote_errs = view_audit.check_desc_quote_invariant(
                "TODO-0004", "", 'Location: inside "Profile" dialog on settings page; Appearance: single-line box; Boundary: input box only'
            )
            self.assertTrue(bad_quote_errs, 'Expected desc_check to block "..." in Location: before excluding')

            # Spot-check Layer 1 + Layer 2 offline
            ok_sc, _, errs_sc = spot_check.run_spot_check(app, idloc_dir=TOOLS_DIR / "idloc", offline_only=True)
            self.assertTrue(ok_sc, f"spot_check failed: {errs_sc}")

            # Pack & audit #3
            view_pack.pack_deliverable(app)
            ok_pa, errs_pa = view_pack_audit.audit_pack(app)
            self.assertTrue(ok_pa, f"view_pack_audit failed: {errs_pa}")

            # Adversarial check: extra FORBIDDEN file in taskbook/ must fail pack-audit
            (app / "taskbook" / "ORIG_MAP.tsv").write_text("leak\n", encoding="utf-8")
            ok_pa_bad, errs_pa_bad = view_pack_audit.audit_pack(app)
            self.assertFalse(ok_pa_bad)
            self.assertTrue(any("FORBIDDEN" in e for e in errs_pa_bad))
            (app / "taskbook" / "ORIG_MAP.tsv").unlink()

            # Sign & verify Gate 5
            ok_g5, errs_g5 = stage5_gate5.run_gate5(app)
            self.assertTrue(ok_g5, f"Gate 5 failed: {errs_g5}")
            v5_ok, v5_msg = GP.verify("5", app)
            self.assertTrue(v5_ok, v5_msg)

            # Critical Stage 5 invariant: Adding 5C VIEW_DROP to UNJUDGED.tsv MUST NOT break Gate 4,
            # and replica replay MUST cleanly stop via ViewDropStop preserving step_1 snapshot!
            C.write_tsv_atomic(
                app / "drive" / "UNJUDGED.tsv",
                C.TSV_HEADERS["UNJUDGED.tsv"],
                [
                    {
                        "task": "H01",
                        "exact_key": "final:urgent",
                        "source_kind": "view_drop",
                        "impact_kind": "action_impacted",
                        "dropped_ids": "TODO-0004",
                        "trigger_step": "final",
                        "trigger_op_seq": "2",
                        "page": "main",
                        "current_verdict": "orig_pass",
                        "disposition": "unjudged",
                        "evidence_ref": "tasks/ledger.json#H01",
                    }
                ],
            )
            v4_still_ok, v4_still_msg = GP.verify("4", app)
            self.assertTrue(v4_still_ok, f"5C VIEW_DROP must NOT break Gate 4: {v4_still_msg}")

            rc_rep, rep_dir, rep_meta = runner.execute_task(
                app, "H01", target="replica", backend=runner.MockFixtureBackend(C.load_json(fixture))
            )
            self.assertEqual(rc_rep, 0)
            self.assertEqual(rep_meta["status"], "stopped_by_view_drop")
            rep_reads = C.load_json(rep_dir / "reads.json")
            self.assertIn("step_1", rep_reads["snapshots"])
            self.assertNotIn("final", rep_reads["snapshots"])

            # Critical anti-tamper: Mutating a `tool_gap` row after Gate 4 MUST fail Gate 5
            C.write_tsv_atomic(
                app / "drive" / "UNJUDGED.tsv",
                C.TSV_HEADERS["UNJUDGED.tsv"],
                [
                    {
                        "task": "H01",
                        "exact_key": "final:urgent",
                        "source_kind": "tool_gap",
                        "impact_kind": "-",
                        "dropped_ids": "-",
                        "trigger_step": "-",
                        "trigger_op_seq": "-",
                        "page": "main",
                        "current_verdict": "orig_fail",
                        "disposition": "unjudged",
                        "evidence_ref": "tasks/ledger.json#H01",
                    }
                ],
            )
            ok_g5_tamper, errs_g5_tamper = stage5_gate5.run_gate5(app)
            self.assertFalse(ok_g5_tamper)
            self.assertTrue(any("tool_gap" in e for e in errs_g5_tamper))


class TestLocatorDslAndUiaHelpers(unittest.TestCase):
    def test_locator_and_state_rules_dsl(self) -> None:
        dsl = idloc.locator_dsl

        loc1 = dsl.parse_locator('css=div.panel >> role=button[name="Save"]::text~="Save"::nth=0')
        self.assertEqual(len(loc1.segments), 2)
        self.assertEqual(loc1.segments[0].kind, "css")
        self.assertEqual(loc1.segments[1].kind, "role")
        self.assertEqual(loc1.segments[1].role, "button")
        self.assertEqual(loc1.segments[1].role_name, "Save")
        self.assertEqual(loc1.segments[1].text_filters, (("~=", "Save"),))
        self.assertEqual(loc1.segments[1].nth, 0)

        loc2 = dsl.parse_locator('[transparent=true] css=.canvas >> @text("Total")')
        self.assertTrue(loc2.transparent)
        self.assertEqual(loc2.segments[-1].kind, "text_frag")
        self.assertEqual(loc2.segments[-1].text_frag, "Total")

        loc3 = dsl.parse_locator('kbd_echo(focus=css=.combo, step_key=ArrowDown, echo=css=.combo-val)')
        self.assertTrue(loc3.is_kbd_echo)
        self.assertEqual(loc3.kbd_step_key, "ArrowDown")
        self.assertIsNotNone(loc3.kbd_focus)
        self.assertIsNotNone(loc3.kbd_echo)

        loc4 = dsl.parse_locator('uia:ControlType=Window&Name~="Editor" >> uia:ControlType=Button&AutomationId=BTN-0001')
        self.assertEqual(len(loc4.segments), 2)
        self.assertEqual(loc4.segments[0].kind, "uia")
        self.assertEqual(loc4.segments[1].uia_terms[1], ("AutomationId", "=", "BTN-0001"))

        rules = dsl.parse_state_rules(
            '::checked=class(.is-on) & !attr(aria-disabled="true"); '
            '::enum=class(.low)→low | class(.high)→high'
        )
        self.assertIn("checked", rules.binary)
        self.assertEqual(len(rules.binary["checked"].predicates), 2)
        self.assertEqual(rules.binary["checked"].predicates[0].kind, "class")
        self.assertTrue(rules.binary["checked"].predicates[1].neg)
        self.assertEqual(len(rules.enum_branches), 2)
        self.assertEqual(rules.enum_branches[0].label, "low")
        self.assertEqual(rules.enum_branches[1].label, "high")

        with self.assertRaises(idloc.IdlocError):
            dsl.parse_locator('css=.a >> @text("x") >> css=.b')
        with self.assertRaises(idloc.IdlocError):
            dsl.parse_state_rules('::enum=class(.a)')

    def test_uia_token_matching_mnemonic_and_win_input_keys(self) -> None:
        from idloc.kernel import uia_backend, win_input

        # Exact whitespace-separated token matching (never substring/prefix)
        self.assertTrue(uia_backend.match_automation_id_token("BTN-0001", "BTN-0001"))
        self.assertTrue(uia_backend.match_automation_id_token("GRP-0001 BTN-0001", "BTN-0001"))
        self.assertFalse(uia_backend.match_automation_id_token("BTN-00010", "BTN-0001"))
        self.assertFalse(uia_backend.match_automation_id_token("MY-BTN-0001", "BTN-0001"))

        # Mnemonic '&' stripping
        self.assertEqual(uia_backend.strip_mnemonic("&Save"), "Save")
        self.assertEqual(uia_backend.strip_mnemonic("Pro&tect"), "Protect")
        self.assertEqual(uia_backend.strip_mnemonic("A && B"), "A & B")
        self.assertEqual(uia_backend.map_uia_role("CheckBox"), "checkbox")

        # Key chord splitting & VK lookup (cross-platform)
        self.assertEqual(win_input.split_key_chord("Ctrl+Shift+A"), ["Ctrl", "Shift", "A"])
        self.assertEqual(win_input.split_key_chord("Ctrl++"), ["Ctrl", "+"])
        self.assertEqual(win_input.vk_of("ArrowDown"), 0x28)
        self.assertEqual(win_input.vk_of("Enter"), 0x0D)

        # connect_backend factory resolves both cdp and uia cleanly
        cdp_b = idloc.connect_backend({"platform": "web", "backend": "cdp", "target_entry": {"orig": {"cdp_port": 9223}}})
        self.assertIsInstance(cdp_b, idloc.CdpBackend)
        self.assertEqual(cdp_b.port, 9223)
        uia_b = idloc.connect_backend({"platform": "desktop", "backend": "uia", "processes": ["demo.exe"]})
        self.assertIsInstance(uia_b, idloc.UiaBackend)
        self.assertEqual(uia_b.processes, ("demo.exe",))

    def test_bidirectional_ensure_visible_and_2d_grid_scroll(self) -> None:
        class _ScrollMock(idloc.BackendAdapter):
            backend_kind = "cdp"

            def __init__(self, target_xy: tuple[float, float]):
                self.x = 0.0
                self.y = 0.5
                self.target_xy = target_xy
                self.deltas: list[tuple[float, float]] = []

            def resolve_elements(self, target_id: str, *, within=None):
                if target_id == "GRID":
                    return [{"id": "GRID"}]
                if target_id == "ITEM":
                    if abs(self.x - self.target_xy[0]) < 0.05 and abs(self.y - self.target_xy[1]) < 0.05:
                        return [{"id": "ITEM"}]
                    return []
                return []

            def geometry_native(self, native_ref):
                b = idloc.GeometryBox(0.0, 0.0, 200.0, 200.0)
                return idloc.ElementGeometry(raw_box=b, visible_box=b, clipped=False, occluded=False, visible_fraction=1.0)

            def dispatch_input(self, gesture_class, target, payload):
                if gesture_class == "wheel":
                    dx, dy = float(payload.get("delta_x", 0.0)), float(payload.get("delta_y", 0.0))
                    self.deltas.append((dx, dy))
                    if dy > 0:
                        self.y = min(1.0, round(self.y + 0.5, 2))
                    elif dy < 0:
                        self.y = max(0.0, round(self.y - 0.5, 2))
                    if dx > 0:
                        self.x = min(1.0, round(self.x + 0.5, 2))
                    elif dx < 0:
                        self.x = max(0.0, round(self.x - 0.5, 2))

            def read_native(self, kind, target, payload):
                if kind == "scroll_state":
                    return {"x_ratio": self.x, "y_ratio": self.y}
                return None

        # Target is ABOVE initial scroll y=0.5 (at y=0.0): must scroll down to bottom then reverse up
        be1 = _ScrollMock((0.0, 0.0))
        s1 = idloc.IdlocSession(target="replica", backend=be1, allowed_gestures=[("wheel", "-", "both")])
        el1 = s1.ensure_visible("GRID", "ITEM", max_steps=10)
        self.assertEqual(el1.logical_id, "ITEM")
        self.assertTrue(any(dy > 0 for _, dy in be1.deltas) and any(dy < 0 for _, dy in be1.deltas))

        # Target is in column x=0.5, row y=0.5: 2D grid sweep must scroll horizontally when vertical stalls
        be2 = _ScrollMock((0.5, 0.5))
        s2 = idloc.IdlocSession(target="replica", backend=be2, allowed_gestures=[("wheel", "-", "both")])
        el2 = s2.ensure_visible_grid("GRID", "ITEM", max_steps=15)
        self.assertEqual(el2.logical_id, "ITEM")
        self.assertTrue(any(dx != 0 for dx, _ in be2.deltas))


class TestLoopbackCdpBackend(unittest.TestCase):
    """Real loopback TCP RFC 6455 WebSocket + HTTP /json/list test for CdpBackend & _SimpleWS."""

    def test_live_cdp_protocol_mutation_guard_and_dialog_handler(self) -> None:
        ws_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ws_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ws_sock.bind(("127.0.0.1", 0))
        ws_port = ws_sock.getsockname()[1]
        ws_sock.listen(4)

        received_calls: list[tuple[str, dict]] = []
        stop_flag = threading.Event()

        def _send_ws_frame(conn: socket.socket, text: str) -> None:
            data = text.encode("utf-8")
            hdr = bytearray([0x81])
            n = len(data)
            if n < 126:
                hdr.append(n)
            elif n < 65536:
                hdr.append(126)
                hdr.extend(struct.pack("!H", n))
            else:
                hdr.append(127)
                hdr.extend(struct.pack("!Q", n))
            conn.sendall(bytes(hdr) + data)

        def _recv_ws_frame(conn: socket.socket) -> str | None:
            def _exact(k: int) -> bytes:
                buf = b""
                while len(buf) < k:
                    chunk = conn.recv(k - len(buf))
                    if not chunk:
                        return b""
                    buf += chunk
                return buf

            h2 = _exact(2)
            if len(h2) < 2:
                return None
            b1, b2 = h2[0], h2[1]
            if (b1 & 0x0F) == 0x8:
                return None
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", _exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", _exact(8))[0]
            mask = _exact(4) if masked else b""
            payload = _exact(length)
            if masked:
                payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
            return payload.decode("utf-8")

        def _ws_server() -> None:
            ws_sock.settimeout(5.0)
            try:
                conn, _ = ws_sock.accept()
            except OSError:
                return
            with conn:
                req = b""
                while b"\r\n\r\n" not in req:
                    chunk = conn.recv(4096)
                    if not chunk:
                        return
                    req += chunk
                ws_key = ""
                for line in req.decode("latin1").splitlines():
                    if line.lower().startswith("sec-websocket-key:"):
                        ws_key = line.split(":", 1)[1].strip()
                accept = base64.b64encode(
                    hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
                ).decode("ascii")
                conn.sendall(
                    (
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                    ).encode("ascii")
                )
                sent_dialog_once = False
                while not stop_flag.is_set():
                    raw = _recv_ws_frame(conn)
                    if raw is None:
                        break
                    msg = json.loads(raw)
                    mid = msg.get("id")
                    method = msg.get("method", "")
                    params = msg.get("params") or {}
                    received_calls.append((method, params))

                    if method == "Runtime.evaluate":
                        if params.get("returnByValue"):
                            res = {"result": {"value": {"w": 1280, "h": 800, "vis": "visible", "focus": True, "url": "http://app.local/", "title": "Demo"}}}
                        else:
                            res = {"result": {"objectId": "obj-window"}}
                    elif method == "Runtime.callFunctionOn":
                        fn_decl = params.get("functionDeclaration", "")
                        args = [a.get("value") for a in (params.get("arguments") or [])]
                        if not params.get("returnByValue"):
                            res = {"result": {"objectId": "arr-1"}}
                        elif "MutationObserver" in fn_decl:
                            if args and "MUTATE" in str(args[0]):
                                res = {"result": {"value": {"__idloc_mutation__": True, "count": 1}}}
                            else:
                                res = {"result": {"value": {"__idloc_mutation__": False, "value": {"ok": 42}}}}
                        elif "visible_fraction" in fn_decl:
                            res = {"result": {"value": {"raw_box": [10, 20, 100, 40], "visible_box": [10, 20, 100, 40], "clipped": False, "occluded": False, "visible_fraction": 1.0}}}
                        elif "node_sig" in fn_decl:
                            res = {"result": {"value": {"role": "button", "visible_text": "Save", "node_sig": "tag=button"}}}
                        else:
                            res = {"result": {"value": "Save"}}
                    elif method == "Runtime.getProperties":
                        res = {"result": [{"name": "0", "value": {"objectId": "obj-el-1"}}]}
                    elif method == "DOM.describeNode":
                        res = {"node": {"backendNodeId": 77}}
                    elif method == "Accessibility.getPartialAXTree":
                        if not sent_dialog_once:
                            sent_dialog_once = True
                            _send_ws_frame(conn, json.dumps({"method": "Page.javascriptDialogOpening", "params": {"type": "alert"}}))
                        res = {"nodes": [{"role": {"value": "button"}, "name": {"value": "Save"}}]}
                    else:
                        res = {}
                    _send_ws_frame(conn, json.dumps({"id": mid, "result": res}))

        class _JsonListHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = json.dumps([
                    {"id": "p1", "type": "page", "url": "http://app.local/", "webSocketDebuggerUrl": f"ws://127.0.0.1:{ws_port}/devtools/page/p1"}
                ]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), _JsonListHandler)
        http_port = httpd.server_address[1]
        t_http = threading.Thread(target=httpd.serve_forever, daemon=True)
        t_ws = threading.Thread(target=_ws_server, daemon=True)
        t_http.start()
        t_ws.start()

        try:
            be = idloc.CdpBackend(
                host="127.0.0.1",
                port=http_port,
                target="replica",
                dialog_policy="auto_accept",
            )
            refs = be.resolve_elements("TODO-0001")
            self.assertEqual(len(refs), 1)
            self.assertEqual(refs[0]["objectId"], "obj-el-1")

            # Normal cdp_eval_on_native
            val = be.cdp_eval_on_native(refs[0], "function(){ return {ok: 42}; }", ())
            self.assertEqual(val, {"ok": 42})

            # MutationObserver violation raises KERNEL_MUTATION_VIOLATION
            with self.assertRaises(idloc.IdlocError) as cm:
                be.cdp_eval_on_native(refs[0], "function(){ /* MUTATE */ }", ())
            self.assertEqual(cm.exception.code, idloc.KERNEL_MUTATION_VIOLATION)

            # AX probe also triggers & auto-handles Page.javascriptDialogOpening
            ax = be.probe_element_ax(refs[0])
            self.assertEqual(ax["role"], "button")
            self.assertEqual(ax["role_source"], "idloc_ax")
            self.assertEqual(ax["visible_text"], "Save")

            # Physical click + Ctrl+click + per-key virtual type_keys_text via CDP Input domain
            sess = idloc.IdlocSession(
                target="replica",
                backend=be,
                allowed_gestures=[("click", "-", "both"), ("click", "Ctrl", "both"), ("type_text", "-", "both")],
            )
            sess.click("TODO-0001")
            sess.click("TODO-0001", mods=("Ctrl",))
            sess.type_keys_text("TODO-0001", "Ab!")

            # Unregistered modifier combo (Shift) must be rejected by GESTURES.tsv runtime guard
            with self.assertRaises(idloc.IdlocError) as cm_mod:
                sess.click("TODO-0001", mods=("Shift",))
            self.assertEqual(cm_mod.exception.code, idloc.GESTURE_NOT_ALLOWED)

            be.close()
            methods = [m for m, _ in received_calls]
            self.assertIn("Page.handleJavaScriptDialog", methods)
            self.assertIn("Input.dispatchMouseEvent", methods)
            # Verify Ctrl modifier bit (2) reached mousePressed
            ctrl_presses = [
                p for m, p in received_calls
                if m == "Input.dispatchMouseEvent" and p.get("type") == "mousePressed" and p.get("modifiers") == 2
            ]
            self.assertTrue(ctrl_presses, "Expected Ctrl+click mousePressed with modifiers=2")
            # Verify type_keys_text emitted real keyDown with KeyA + Shift modifier (8)
            key_a_downs = [
                p for m, p in received_calls
                if m == "Input.dispatchKeyEvent" and p.get("type") == "keyDown" and p.get("code") == "KeyA" and p.get("modifiers") == 8
            ]
            self.assertTrue(key_a_downs, "Expected type_keys_text to dispatch keyDown code=KeyA modifiers=8")
        finally:
            stop_flag.set()
            httpd.shutdown()
            httpd.server_close()
            ws_sock.close()


class TestDoctorPreflight(unittest.TestCase):
    def test_doctor_offline_and_live_cdp_probe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            ok, passes, warnings, failures = doctor.run_doctor(app_dir=app, idloc_dir=TOOLS_DIR / "idloc")
            self.assertTrue(ok, f"Offline doctor failed: {failures}")
            self.assertTrue(any("idloc v" in p for p in passes))

            class _CdpProbeHandler(http.server.BaseHTTPRequestHandler):
                def do_GET(self) -> None:
                    if self.path == "/json/version":
                        body = json.dumps({"Browser": "Chrome/131.0"}).encode("utf-8")
                    else:
                        body = json.dumps([{"id": "p1", "type": "page", "url": "http://127.0.0.1:3000/"}]).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, format: str, *args: object) -> None:
                    pass

            httpd = http.server.HTTPServer(("127.0.0.1", 0), _CdpProbeHandler)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                ok_live, p_live, _, f_live = doctor.run_doctor(
                    app_dir=app, idloc_dir=TOOLS_DIR / "idloc", cdp_port=port
                )
                self.assertTrue(ok_live, f"Live CDP doctor probe failed: {f_live}")
                self.assertTrue(any("CDP pages ready: 1" in p for p in p_live))
            finally:
                httpd.shutdown()
                httpd.server_close()


class TestDriverAndAuditRegressions(unittest.TestCase):
    """Regression tests for Stage 4->5 compatibility, Gate HMAC extra-binding, ViewDrop within=, and ::enum evidence."""

    def test_stage4_heldout_tests_logic_and_runs_nv_compat(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            # Overwrite ledger with real Stage-4 heldout + tests[].logic schema and an injected task
            C.atomic_write_json(
                app / "tasks" / "ledger.json",
                {
                    "tasks": [
                        {
                            "id": "H01",
                            "src": "heldout",
                            "args": {"urgent": True},
                            "steps": [],
                            "tests": [
                                {"at": "final", "logic": [{"field": "items", "op": "eq", "val": ["Welcome", "Buy milk"]}]},
                                {"at": "final", "logic": [{"field": "urgent", "op": "eq", "val": True}]},
                            ],
                        },
                        {
                            "id": "H01_INJ",
                            "src": "heldout",
                            "inj_of": "H01",
                            "tests": [],
                        },
                    ]
                },
            )
            # Overwrite oracle_generation with Stage-4 runs[*].states[*].snap._nv layout
            C.atomic_write_json(
                app / "oracle_generation" / "H01.json",
                {
                    "runs": [
                        {
                            "states": [
                                {"step": "final", "snap": {"items": ["Welcome", "Buy milk"], "urgent": True, "_nv": ["secret_token"]}}
                            ]
                        }
                    ]
                },
            )
            tasks = C.load_json(app / "tasks" / "ledger.json")["tasks"]
            held = [t for t in tasks if C.is_heldout_task(t)]
            self.assertEqual([t["id"] for t in held], ["H01"])
            assertions = C.iter_task_assertions(held[0])
            self.assertEqual([(a["step"], a["path"]) for a in assertions], [("final", "items"), ("final", "urgent")])

            q = nv_queue.build_nv_queue(app)
            keys = {(it["task"], it["exact_key"]) for it in q["items"]}
            self.assertIn(("H01", "final:secret_token"), keys)

    def test_gate4_hmac_rejects_extra_tool_gap_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            q = nv_queue.build_nv_queue(app)
            for it in q["items"]:
                it["disposition"] = "dropped"
            C.atomic_write_json(app / "drive" / "nv_review_queue.json", q)
            ok_lock, errs_lock = locker.lock_task(
                app, "H01", idloc_dir=TOOLS_DIR / "idloc", mock_fixture=fixture
            )
            self.assertTrue(ok_lock, f"lock_task failed: {errs_lock}")
            strict_rules.generate_strict_rules(app)
            ok_g4, errs_g4 = stage5_gate4.run_gate4(app, idloc_dir=TOOLS_DIR / "idloc")
            self.assertTrue(ok_g4, f"Gate 4 should pass: {errs_g4}")
            self.assertTrue(GP.verify("4", app)[0])

            # Tamper ONLY extra.tool_gap_sha256 without touching inputs -> HMAC MUST reject!
            gp_path = app / "gate_pass_4.json"
            doc = C.load_json(gp_path)
            doc["extra"]["tool_gap_sha256"] = "0" * 64
            C.atomic_write_json(gp_path, doc)
            ok_verify, msg = GP.verify("4", app)
            self.assertFalse(ok_verify, "Tampering extra.tool_gap_sha256 must fail HMAC verify")
            self.assertIn("nonce", msg)

    def test_view_drop_triggers_on_within_container_id(self) -> None:
        class _ContainerMock(idloc.BackendAdapter):
            backend_kind = "cdp"

            def resolve_elements(self, target_id: str, *, within=None):
                return [{"id": target_id}]

            def geometry_native(self, native_ref):
                b = idloc.GeometryBox(0.0, 0.0, 50.0, 20.0)
                return idloc.ElementGeometry(raw_box=b, visible_box=b, clipped=False, occluded=False, visible_fraction=1.0)

            def dispatch_input(self, gesture_class, target, payload):
                pass

            def read_native(self, kind, target, payload):
                return "ok"

        sess = idloc.IdlocSession(
            target="replica",
            backend=_ContainerMock(),
            allowed_gestures=[("click", "-", "both")],
            view_drop_triggers={"DROP-CONT": 1},
        )
        sess.op_begin("step_with_dropped_container")
        with self.assertRaises(idloc.ViewDropStop) as cm:
            sess.click("KEEP-BTN", within="DROP-CONT")
        self.assertEqual(cm.exception.dropped_id, "DROP-CONT")

    def test_state_rules_evidence_records_bool_and_enum_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            # Add an enum rule row to ORIG_MAP.tsv
            _, orig_rows = C.read_tsv(app / "drive" / "ORIG_MAP.tsv")
            orig_rows.append(
                {
                    "id": "TODO-0009",
                    "locator": "css=th.sort-col",
                    "state_rules": "::enum=class(.asc)→ascending | class(.desc)→descending",
                    "notes": "sortable column",
                }
            )
            C.write_tsv_atomic(app / "drive" / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"], orig_rows)
            trace_rows = [
                {"api": "is_checked", "id": "TODO-0004", "op_seq": 1, "ok": True, "state_val": False},
                {"api": "is_checked", "id": "TODO-0004", "op_seq": 2, "ok": True, "state_val": True},
                {"api": "read_enum", "id": "TODO-0009", "op_seq": 3, "ok": True, "state_val": "ascending"},
            ]
            locker._update_state_rules_evidence(app, orig_rows, "run_test_1", trace_rows, {})
            ev = C.load_json(app / "drive" / "state_rules_evidence.json")
            self.assertIn("TODO-0004::checked", ev["entries"])
            self.assertIn("true", ev["entries"]["TODO-0004::checked"]["observed"])
            self.assertIn("false", ev["entries"]["TODO-0004::checked"]["observed"])
            self.assertIn("TODO-0009::enum", ev["entries"])
            self.assertIn("ascending", ev["entries"]["TODO-0009::enum"]["observed"])


class TestViewAndLockRegressions(unittest.TestCase):
    """Regression tests for Round 2 security, schema, and edge-case hardening."""

    def test_idloc_lint_catches_module_helper_and_cdp_js_mutation_escapes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "read_sneaky.py"
            p.write_text(
                "from idloc._api_meta import idloc_api\n"
                "from idloc import kernel\n"
                "def _helper(ctx, el):\n"
                "    while False:\n"
                "        pass\n"
                "    return kernel.cdp_eval_on(el, \"function(){ this['in'+'nerHTML'] = 'x'; return 1; }\")\n"
                "@idloc_api(tier='ext', kind='read', id_args=('target',), sys_args=(), text_args=(), "
                "gesture_classes=(), platforms=('cdp', 'uia'), raises=('NOT_FOUND',), summary='test')\n"
                "def read_sneaky(ctx, target):\n"
                "    el = kernel.resolve(ctx, target)\n"
                "    return _helper(ctx, el)\n",
                encoding="utf-8",
            )
            errs = idloc_lint.lint_ext_file(p)
            joined = "\n".join(errs)
            self.assertIn("while", joined)
            self.assertIn("bracket", joined)
            self.assertIn("mutation", joined)
            self.assertIn("dispatch_backend", joined)

    def test_da_catches_ctx_idloc_alias_and_nonliteral_sys_args_without_nameerror(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            bad_task = app / "drive" / "drivers" / "tasks" / "H01.py"
            bad_task.write_text(
                "def run(ctx) -> None:\n"
                "    L = ctx.idloc\n"
                "    L.click('TODO-0001')\n"
                "    dyn = 'SYS-0001'\n"
                "    ctx.idloc.read_clipboard(dyn)\n",
                encoding="utf-8",
            )
            ok, findings = da.run_da(app, task_id="H01", post_lock=False)
            self.assertFalse(ok)
            rule_ids = {f.rule_id for f in findings}
            self.assertIn("R1-idloc", rule_ids)
            self.assertIn("R1-sys", rule_ids)

    def test_dropped_wildcard_rejected_for_non_policy_exclude(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            C.write_tsv_atomic(
                app / "drive" / "DROPPED.tsv",
                C.TSV_HEADERS["DROPPED.tsv"],
                [{
                    "task": "H01",
                    "exact_key": "*",
                    "drop_class": "A2",
                    "drop_subclass": "-",
                    "status": "active",
                    "evidence_ref": "test",
                    "approved_by": "-",
                    "notes": "illegal wildcard",
                }],
            )
            ok_lock, errs_lock = locker.lock_task(
                app, "H01", idloc_dir=TOOLS_DIR / "idloc", mock_fixture=fixture
            )
            self.assertFalse(ok_lock)
            self.assertTrue(any("POLICY_EXCLUDE" in e for e in errs_lock))

            g4_errs = stage5_gate4._check_hitl1_pending(app)
            self.assertTrue(any("POLICY_EXCLUDE" in e for e in g4_errs))

    def test_view_pack_audit_catches_downstream_view_drop_from_earlier_step(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            # Give H01 explicit step_0 and step_1 before final assertions (using `id` key)
            ledger = C.load_json(app / "tasks" / "ledger.json")
            h01_task = next(t for t in ledger["tasks"] if t["id"] == "H01")
            h01_task["steps"] = [{"id": "step_0", "op": "set_urgent"}, {"id": "step_1", "op": "click_add"}]
            C.atomic_write_json(app / "tasks" / "ledger.json", ledger)

            q = nv_queue.build_nv_queue(app)
            for it in q["items"]:
                it["disposition"] = "dropped"
            C.atomic_write_json(app / "drive" / "nv_review_queue.json", q)
            ok_lock, errs_lock = locker.lock_task(
                app, "H01", idloc_dir=TOOLS_DIR / "idloc", mock_fixture=fixture
            )
            self.assertTrue(ok_lock, f"lock failed: {errs_lock}")
            strict_rules.generate_strict_rules(app)
            ok_g4, errs_g4 = stage5_gate4.run_gate4(app, idloc_dir=TOOLS_DIR / "idloc")
            self.assertTrue(ok_g4, f"gate4 failed: {errs_g4}")

            # Action VIEW_DROP at step_0 only excludes final:urgent, leaving final:items unexcluded!
            C.write_tsv_atomic(
                app / "drive" / "UNJUDGED.tsv",
                C.TSV_HEADERS["UNJUDGED.tsv"],
                [{
                    "task": "H01",
                    "exact_key": "final:urgent",
                    "source_kind": "view_drop",
                    "impact_kind": "action_impacted",
                    "dropped_ids": "TODO-0004",
                    "trigger_step": "step_0",
                    "trigger_op_seq": "1",
                    "page": "main",
                    "current_verdict": "orig_pass",
                    "disposition": "unjudged",
                    "evidence_ref": "demo_01",
                }],
            )
            cand_rows, _ = view_build.build_view(app)
            for r in cand_rows:
                if not r["visible_name"]:
                    r["description"] = f"Location: main area; Appearance: item {r['id']}; Boundary: container"
            C.write_tsv_atomic(app / "view" / "REPLICA_VIEW.candidate.tsv", C.TSV_HEADERS["REPLICA_VIEW.tsv"], cand_rows)
            ok_sync, errs_sync = view_sync.sync_evidence(app, approve_reviewed=True)
            self.assertTrue(ok_sync, f"sync failed: {errs_sync}")
            view_pack.pack_deliverable(app)
            ok_pa, errs_pa = view_pack_audit.audit_pack(app)
            self.assertFalse(ok_pa, "Action VIEW_DROP at step_0 leaving final:items unexcluded must fail pack-audit")
            self.assertTrue(any("final:items" in e for e in errs_pa), f"Expected final:items cascade error, got: {errs_pa}")

    def test_view_sync_rejects_stale_sources_sha_and_empty_wipe_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            ok_lock, _ = locker.lock_task(app, "H01", idloc_dir=TOOLS_DIR / "idloc", mock_fixture=fixture)
            self.assertTrue(ok_lock)
            cand_rows, _ = view_build.build_view(app)
            for r in cand_rows:
                if not r["visible_name"]:
                    r["description"] = f"Location: main area; Appearance: item {r['id']}; Boundary: container"
            C.write_tsv_atomic(app / "view" / "REPLICA_VIEW.candidate.tsv", C.TSV_HEADERS["REPLICA_VIEW.tsv"], cand_rows)

            # Mutate ID_TABLE.tsv after view build -> sync_evidence must refuse stale sources_sha256
            with (app / "drive" / "ID_TABLE.tsv").open("a", encoding="utf-8") as fh:
                fh.write("TODO-0099\tmain\tbutton\t1\t\tdemo_only\t\tExtra\n")
            ok_stale, errs_stale = view_sync.sync_evidence(app, approve_reviewed=True)
            self.assertFalse(ok_stale)
            self.assertTrue(any("stale" in e for e in errs_stale))

            # Clean write_tsv_atomic guard: wiping non-empty table to 0 rows raises RuntimeError
            with self.assertRaises(RuntimeError):
                C.write_tsv_atomic(
                    app / "drive" / "ID_TABLE.tsv",
                    C.TSV_HEADERS["ID_TABLE.tsv"],
                    [],
                    max_shrink_ratio=0.20,
                )

    def test_nv_queue_extracts_flat_stage4_runs_states_dicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            # Real Stage-4 record_verify layout: runs[*].states[i] is a flat snapshot dict with _nv directly on it
            C.atomic_write_json(
                app / "oracle_generation" / "H01.json",
                {
                    "runs": [
                        {
                            "states": [
                                {"items": ["Welcome"], "_nv": ["hidden_step0"]},
                                {"items": ["Welcome", "Buy milk"], "_nv": ["hidden_final"]},
                            ]
                        }
                    ]
                },
            )
            q = nv_queue.build_nv_queue(app)
            keys = {(it["task"], it["exact_key"]) for it in q["items"]}
            self.assertIn(("H01", "step_0:hidden_step0"), keys)
            self.assertIn(("H01", "final:hidden_final"), keys)

    def test_runner_orig_populates_gt_diff_errors_list(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            out_dir = app / "drive" / "runs" / "smoke_orig_1"
            rc, _, meta = runner.execute_task(
                app,
                "H01",
                target="orig",
                out_dir=out_dir,
                backend=runner.MockFixtureBackend(C.load_json(fixture)),
            )
            self.assertEqual(rc, 0)
            self.assertIsInstance(meta.get("gt_diff_errors"), list)
            self.assertEqual(meta["gt_diff_errors"], [])


class TestGateAndPackRegressions(unittest.TestCase):
    """Regression coverage for Round 3 security and code-integrity findings."""

    def test_cdp_eval_js_validator_allows_const_and_blocks_escapes(self) -> None:
        from idloc.kernel import backends

        # Legitimate read-only JS with `const` must NOT trigger a false positive
        valid_js = "function(){ const r = this.getBoundingClientRect(); return r.width; }"
        self.assertEqual(backends.validate_cdp_eval_js(valid_js), [])

        # Compound assignment mutation must be blocked
        compound_js = "function(){ this.value += 'hacked'; return this.value; }"
        self.assertTrue(backends.validate_cdp_eval_js(compound_js))

        # Dynamic computed bracket access (e.g. prototype/constructor escape) must be blocked
        dyn_bracket_js = "function(c){ return this[c][c]; }"
        self.assertTrue(backends.validate_cdp_eval_js(dyn_bracket_js))

        # Object.assign / String.fromCharCode must be blocked
        self.assertTrue(backends.validate_cdp_eval_js("function(){ return Object.assign({}, this); }"))
        self.assertTrue(backends.validate_cdp_eval_js("function(){ return String.fromCharCode(65); }"))

    def test_idloc_lint_accepts_valid_const_in_ext_cdp_eval_on(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "measure_ext.py"
            p.write_text(
                "from idloc._api_meta import idloc_api\n"
                "from idloc import kernel\n"
                "@idloc_api(tier='ext', kind='read', platforms=('cdp', 'uia'), id_args=('id',), gesture_classes=(), since='2.0')\n"
                "def measure_ext(session, id: str):\n"
                "    el = kernel.resolve(session, id)\n"
                "    return kernel.dispatch_backend(\n"
                "        el,\n"
                "        cdp=lambda: kernel.cdp_eval_on(el, 'function(){ const r = this.getBoundingClientRect(); return r.width; }'),\n"
                "        uia=lambda: kernel.uia_query(el, scope='self', props=('BoundingRectangle',)),\n"
                "    )\n",
                encoding="utf-8",
            )
            errs = idloc_lint.lint_ext_file(p)
            self.assertEqual(errs, [], f"Valid const in cdp_eval_on should pass lint, got: {errs}")

    def test_uia_free_spot_returns_unpackable_list(self) -> None:
        from idloc.kernel import uia_backend

        ub = uia_backend.UiaBackend()
        orig_read = ub.read_native

        def _stub_read(kind, target, payload):
            if kind == "read_leaf_boxes":
                return []
            return orig_read(kind, target, payload)

        ub.read_native = _stub_read  # type: ignore[method-assign]
        fake_el = idloc.Element("CANVAS-0001", "uia", {"el": object()}, None)
        res = orig_read("free_spot", fake_el, {})
        self.assertIsInstance(res, list)
        self.assertEqual(len(res), 2)
        rx, ry = res
        self.assertEqual((rx, ry), (0.15, 0.15))

    def test_multi_id_trace_records_all_ids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, fixture = _make_mini_workspace(Path(td))
            trace_path = Path(td) / "trace.jsonl"
            id_rows = C.read_tsv_if_exists(app / "drive" / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
            om_rows = C.read_tsv_if_exists(app / "drive" / "ORIG_MAP.tsv", C.TSV_HEADERS["ORIG_MAP.tsv"])
            s = idloc.IdlocSession(
                target="orig",
                platform="web",
                backend=runner.MockFixtureBackend(C.load_json(fixture)),
                allowed_gestures=[("click", "-", "both")],
                id_table={r["id"]: r for r in id_rows},
                orig_map={r["id"]: r for r in om_rows},
                trace_path=trace_path,
            )
            s.click("TODO-0001", within="TODO-0002")
            lines = [json.loads(ln) for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0].get("id"), "TODO-0001")
            self.assertEqual(lines[0].get("ids"), ["TODO-0001", "TODO-0002"])


class TestReplicaFairnessUpgrades(unittest.TestCase):
    """Regression coverage for cross-replica fairness upgrades in idloc and da.py."""

    def test_da_blocks_unregistered_key_in_fallback_branch_optstate_raise_and_implicit_within(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            # Register press_keys:ArrowDown only (ArrowUp is NOT registered)
            C.write_tsv_atomic(
                app / "drive" / "GESTURES.tsv",
                C.TSV_HEADERS["GESTURES.tsv"],
                [
                    {"gesture_class": "click", "key_or_params": "-", "scope": "both", "demo_ref": "demo_01@12s", "notes": "click"},
                    {"gesture_class": "press_keys", "key_or_params": "ArrowDown", "scope": "both", "demo_ref": "demo_01@13s", "notes": "down"},
                ],
            )
            bad_task = app / "drive" / "drivers" / "tasks" / "H99.py"
            bad_task.write_text(
                "def run(ctx) -> None:\n"
                "    ctx.idloc.op_begin('bad_patterns')\n"
                "    if False:\n"
                "        ctx.idloc.press_keys('ArrowUp')\n"
                "    el = ctx.idloc.find('TODO-0001', within='TODO-0004')\n"
                "    st = ctx.idloc.is_expanded(el)\n"
                "    if st is None:\n"
                "        raise RuntimeError('missing optional aria-expanded')\n",
                encoding="utf-8",
            )
            ok, findings = da.run_da(app, task_id="H99", post_lock=False)
            self.assertFalse(ok)
            rule_ids = {f.rule_id for f in findings}
            self.assertIn("R1-gesture", rule_ids, f"Expected R1-gesture for unregistered ArrowUp, got: {findings}")
            self.assertIn("R3-within", rule_ids, f"Expected R3-within for undeclared parent container, got: {findings}")
            self.assertIn("R3-optstate", rule_ids, f"Expected R3-optstate for hard raise on None state, got: {findings}")

            # Declare TODO-0004 as container_id of TODO-0001, register ArrowUp, and remove hard raise -> must PASS
            id_rows = C.read_tsv_if_exists(app / "drive" / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"])
            for r in id_rows:
                if r["id"] == "TODO-0001":
                    r["container_id"] = "TODO-0004"
            C.write_tsv_atomic(app / "drive" / "ID_TABLE.tsv", C.TSV_HEADERS["ID_TABLE.tsv"], id_rows)
            C.write_tsv_atomic(
                app / "drive" / "GESTURES.tsv",
                C.TSV_HEADERS["GESTURES.tsv"],
                [
                    {"gesture_class": "click", "key_or_params": "-", "scope": "both", "demo_ref": "demo_01@12s", "notes": "click"},
                    {"gesture_class": "press_keys", "key_or_params": "ArrowDown", "scope": "both", "demo_ref": "demo_01@13s", "notes": "down"},
                    {"gesture_class": "press_keys", "key_or_params": "ArrowUp", "scope": "both", "demo_ref": "demo_01@14s", "notes": "up"},
                ],
            )
            bad_task.write_text(
                "def run(ctx) -> None:\n"
                "    ctx.idloc.op_begin('fixed_patterns')\n"
                "    ctx.idloc.press_keys('ArrowUp')\n"
                "    el = ctx.idloc.find('TODO-0001', within='TODO-0004')\n"
                "    if ctx.idloc.is_expanded(el) is False:\n"
                "        ctx.idloc.click(el)\n",
                encoding="utf-8",
            )
            ok2, findings2 = da.run_da(app, task_id="H99", post_lock=False)
            self.assertTrue(ok2, f"Expected fixed driver to pass da, got: {findings2}")

    def test_select_option_unique_normalized_fallback_and_ambiguity_rejection(self) -> None:
        class _OptBackend(idloc.BackendAdapter):
            backend_kind = "cdp"

            def __init__(self, options: list[str]):
                self.options = options
                self.clicked: list[str] = []

            def resolve_elements(self, target_id: str, *, within=None):
                if target_id == "CTRL-0001":
                    return [{"id": "CTRL-0001", "text": "Open"}]
                if target_id == "OPT-0001":
                    return [{"id": f"OPT-{i}", "text": t} for i, t in enumerate(self.options)]
                return []

            def read_native(self, kind: str, target, payload):
                if kind == "read_text":
                    return target._native_ref["text"]
                return None

            def dispatch_input(self, gesture_class: str, target, payload):
                if gesture_class == "click":
                    self.clicked.append(target._native_ref["text"])

        id_tab = {
            "CTRL-0001": {"id": "CTRL-0001", "role": "combobox", "repeat": "1"},
            "OPT-0001": {"id": "OPT-0001", "role": "option", "repeat": "[i]"},
        }
        # Unique parenthetical-stripped & case-folded fallback succeeds
        be1 = _OptBackend(["Daily (365)", "Monthly (12)"])
        s1 = idloc.IdlocSession(target="replica", backend=be1, allowed_gestures=[("click", "-", "both")], id_table=id_tab)
        s1.select_option("CTRL-0001", "OPT-0001", "daily")
        self.assertEqual(be1.clicked, ["Open", "Daily (365)"])

        # Unique ordinal fallback ("2" <-> "2nd") succeeds
        be_ord = _OptBackend(["1st", "2nd", "3rd"])
        s_ord = idloc.IdlocSession(target="replica", backend=be_ord, allowed_gestures=[("click", "-", "both")], id_table=id_tab)
        s_ord.select_option("CTRL-0001", "OPT-0001", "2")
        self.assertEqual(be_ord.clicked, ["Open", "2nd"])

        # Ambiguous fallback (two Daily variants) must still raise NOT_FOUND
        be2 = _OptBackend(["Daily (365)", "Daily (360)"])
        s2 = idloc.IdlocSession(target="replica", backend=be2, allowed_gestures=[("click", "-", "both")], id_table=id_tab)
        with self.assertRaises(idloc.IdlocError) as cm:
            s2.select_option("CTRL-0001", "OPT-0001", "Daily")
        self.assertEqual(cm.exception.code, idloc.NOT_FOUND)

    def test_uia_loopback_url_scheme_restore_and_cdp_js_invariants(self) -> None:
        from idloc.kernel import cdp_js as JS
        from idloc.kernel import uia_backend

        self.assertEqual(
            uia_backend.normalize_system_url_text("APP-S001", "127.0.0.1:3000/home"),
            "http://127.0.0.1:3000/home",
        )
        self.assertEqual(
            uia_backend.normalize_system_url_text("APP-S001", "localhost:5173"),
            "http://localhost:5173",
        )
        # Non-system IDs and already-schemed URLs must remain untouched
        self.assertEqual(
            uia_backend.normalize_system_url_text("APP-0001", "127.0.0.1:3000"),
            "127.0.0.1:3000",
        )
        self.assertEqual(
            uia_backend.normalize_system_url_text("APP-S001", "https://localhost:5173"),
            "https://localhost:5173",
        )
        # Verify hardened CDP JS invariants (radio aria-selected, tree nesting level, non-interactive free_spot, data-state)
        self.assertIn("aria-checked", JS.STATE_BINARY)
        self.assertIn("data-selected", JS.STATE_BINARY)
        self.assertIn("data-active", JS.STATE_BINARY)
        self.assertIn("data-state", JS.STATE_BINARY)
        self.assertIn("aria-level", JS.TREE_STATE)
        self.assertIn("branchWrap", JS.TREE_STATE)
        self.assertIn("elementFromPoint", JS.FREE_SPOT)

    def test_ensure_visible_and_select_by_keys_exit_early_with_not_found(self) -> None:
        class _MissingBackend(idloc.BackendAdapter):
            backend_kind = "cdp"

            def __init__(self) -> None:
                self.y = 0.0
                self.wheels = 0
                self.keys = 0
                self.opts = ["1st", "2nd", "3rd"]
                self.idx = 0

            def resolve_elements(self, target_id: str, *, within=None):
                if target_id in ("BOX", "SEL"):
                    return [{"id": target_id}]
                return []

            def geometry_native(self, native_ref):
                b = idloc.GeometryBox(0.0, 0.0, 200.0, 200.0)
                return idloc.ElementGeometry(raw_box=b, visible_box=b, clipped=False, occluded=False, visible_fraction=1.0)

            def dispatch_input(self, gesture_class, target, payload):
                if gesture_class == "wheel":
                    self.wheels += 1
                    dy = float(payload.get("delta_y", 0.0))
                    self.y = min(1.0, max(0.0, round(self.y + (0.5 if dy > 0 else -0.5), 2)))
                elif gesture_class == "press_keys":
                    self.keys += 1
                    self.idx = min(len(self.opts) - 1, self.idx + 1)

            def read_native(self, kind, target, payload):
                if kind == "scroll_state":
                    return {"x_ratio": 0.0, "y_ratio": self.y}
                if kind == "read_text":
                    return self.opts[self.idx]
                return None

        be = _MissingBackend()
        s = idloc.IdlocSession(
            target="replica",
            backend=be,
            allowed_gestures=[("wheel", "-", "both"), ("press_keys", "ArrowDown", "both")],
        )
        # Missing element must exit early with NOT_FOUND (not spin all 20 steps to TIMEOUT)
        with self.assertRaises(idloc.IdlocError) as cm:
            s.ensure_visible("BOX", "ABSENT", max_steps=20)
        self.assertEqual(cm.exception.code, idloc.NOT_FOUND)
        self.assertLess(be.wheels, 10)

        # select_by_keys stalls at end of list and exits early with NOT_FOUND (not TIMEOUT)
        with self.assertRaises(idloc.IdlocError) as cm2:
            s.select_by_keys("SEL", "Nonexistent", max_steps=20)
        self.assertEqual(cm2.exception.code, idloc.NOT_FOUND)
        self.assertLess(be.keys, 10)

    def test_da_optstate_blocks_inline_and_is_not_true_but_allows_is_false(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ = _make_mini_workspace(Path(td))
            bad = app / "drive" / "drivers" / "tasks" / "H98.py"
            bad.write_text(
                "def run(ctx) -> None:\n"
                "    ctx.idloc.op_begin('opt_inline')\n"
                "    if ctx.idloc.is_selected('TODO-0004') is not True:\n"
                "        raise RuntimeError('not selected')\n",
                encoding="utf-8",
            )
            ok, findings = da.run_da(app, task_id="H98", post_lock=False)
            self.assertFalse(ok)
            self.assertIn("R3-optstate", {f.rule_id for f in findings})

            # Rejecting only explicit False remains legal
            bad.write_text(
                "def run(ctx) -> None:\n"
                "    ctx.idloc.op_begin('opt_explicit_false')\n"
                "    if ctx.idloc.is_selected('TODO-0004') is False:\n"
                "        raise RuntimeError('explicitly unselected')\n",
                encoding="utf-8",
            )
            ok2, findings2 = da.run_da(app, task_id="H98", post_lock=False)
            self.assertTrue(ok2, f"Explicit `is False` guard should be legal, got: {findings2}")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 2)
