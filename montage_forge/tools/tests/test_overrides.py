#!/usr/bin/env python3
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import app_ext  # noqa: E402
import overrides as O  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.shared = os.path.join(self.tmp, "shared")
        os.makedirs(self.shared)
        for n, body in (("comparators.py", "A = 1\n"), ("derive_cells.py", "B = 1\n")):
            with open(os.path.join(self.shared, n), "w") as f:
                f.write(body)
        self.manifest = {"version": 1, "roots": {"$S": self.shared}, "tools": {
            "comparators.py": {"class": "must", "group": "judge", "src": "$S/comparators.py"},
            "derive_cells.py": {"class": "ref", "group": "explore", "src": "$S/derive_cells.py"}}}
        self.mpath = os.path.join(self.tmp, "m.json")
        with open(self.mpath, "w") as f:
            json.dump(self.manifest, f)
        self.manifest["_path"] = self.mpath
        self.app = os.path.join(self.tmp, "app")
        os.makedirs(os.path.join(self.app, "app_tools"))
        self._env = os.environ.get("MONTAGE_OVERRIDE_APPROVALS")
        os.environ["MONTAGE_OVERRIDE_APPROVALS"] = os.path.join(self.tmp, "ctl", "override_approvals")

    def tearDown(self):
        if self._env is None: os.environ.pop("MONTAGE_OVERRIDE_APPROVALS", None)
        else: os.environ["MONTAGE_OVERRIDE_APPROVALS"] = self._env
        shutil.rmtree(self.tmp)

    def put(self, rel, body):
        p = os.path.join(self.app, "app_tools", rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(body)
        return p


class TestOverrides(Base):
    def test_clean(self):
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_local"], 0)
        self.assertEqual(O.preflight_issues(rep), [])
        self.assertTrue(os.path.isfile(os.path.join(self.app, O.LOG_REL)))

    def test_identical_copy_not_counted(self):
        self.put("comparators.py", "A = 1\n")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_local"], 0)
        self.assertTrue(rep["overrides"][0]["same_as_shared"])

    def test_must_override_blocks_until_approved(self):
        self.put("comparators.py", "A = 2\n")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_unapproved"], 1)
        self.assertEqual(len(O.preflight_issues(rep)), 1)
        self.assertIn("必须用类有 1 处本地修改", O.banner(rep))
        O.approve(self.app, "comparators.py", "维护者", "临时修空值崩溃,出分前合回共享版")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_unapproved"], 0)
        self.assertEqual(O.preflight_issues(rep), [])
        self.put("comparators.py", "A = 3\n")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_unapproved"], 1)

    def test_approval_lives_in_ctl_dir_not_app(self):
        self.put("comparators.py", "A = 2\n")
        O.approve(self.app, "comparators.py", "维护者", "临时修空值崩溃,出分前合回共享版")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "ctl", "override_approvals", "app.json")))
        self.assertFalse(os.path.exists(os.path.join(self.app, "logs", "local_overrides_approved.json")))
        os.remove(os.path.join(self.tmp, "ctl", "override_approvals", "app.json"))
        os.makedirs(os.path.join(self.app, "logs"), exist_ok=True)
        with open(os.path.join(self.app, "logs", "local_overrides_approved.json"), "w") as f:
            json.dump({"comparators.py": {"local_sha": O.sha256_file(os.path.join(self.app, "app_tools", "comparators.py")), "by": "会话"}}, f)
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["must_unapproved"], 1)

    def test_ref_override_only_logged(self):
        self.put("derive_cells.py", "B = 2\n")
        self.put("my_crawler.py", "x = 1\n")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["ref_local"], 1)
        self.assertEqual(rep["summary"]["unregistered"], 1)
        self.assertEqual(O.preflight_issues(rep), [])

    def test_resolve_prefers_local(self):
        p, local = O.resolve("comparators.py", self.app, self.manifest)
        self.assertFalse(local)
        self.put("comparators.py", "A = 9\n")
        p, local = O.resolve("comparators.py", self.app, self.manifest)
        self.assertTrue(local)

    def test_cli_check_exit(self):
        self.put("comparators.py", "A = 2\n")
        rc = O.main(["check", "--app", self.app, "--manifest", self.mpath])
        self.assertEqual(rc, O.EXIT_BLOCK)

    def test_ext_logged_not_blocking(self):
        self.put("ext/readers.py", "READERS = {'x': lambda s: 1, 'dup': lambda s: 2}\n")
        rep = O.scan(self.app, self.manifest)
        self.assertEqual(rep["summary"]["ext"], 1)
        self.assertEqual(O.preflight_issues(rep), [])

    def test_judge_stamp(self):
        st = O.judge_stamp(self.manifest, app=self.app)
        self.assertIn("comparators.py", st["files"])
        self.assertNotIn("derive_cells.py", st["files"])

    def test_real_manifest_paths_exist(self):
        m = O.load_manifest()
        missing = [n for n, e in m["tools"].items() if not os.path.isfile(O.shared_path(e, m))]
        self.assertEqual(missing, [], "tool_classes.json 里登记的共享版路径不存在")


class TestExt(Base):
    def test_readers_conflict(self):
        self.put("ext/readers.py", "READERS = {'x': lambda s: 1, 'dup': lambda s: 2}\n")
        r, c = app_ext.load_readers(self.app, shared={"dup"})
        self.assertEqual(sorted(r), ["x"])
        self.assertEqual(c, ["dup"])

    def test_hints(self):
        self.put("ext/design_hints.md", "别用 check the result")
        self.put("ext/design_hints.json", json.dumps({"all": ["a"], "dep": ["b"]}))
        self.assertEqual(app_ext.load_design_hints(self.app, "dep"), ["别用 check the result", "a", "b"])

    def test_checks(self):
        self.put("ext/checks.py", "def check_ok(app):\n    return []\ndef check_bad(app):\n    return ['x']\ndef check_err(app):\n    raise ValueError(1)\n")
        res = app_ext.run_extra_checks(self.app)
        self.assertEqual([r["check"] for r in res], ["check_bad", "check_err"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
