import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import deploy_hub_delta as D


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.stage = self.root / "stage"
        for name in ("stage", "00_root_seed", "10_scripts", "locks"):
            (self.root / name).mkdir()
        (self.root / "00_root_seed/current_root_package.json").write_bytes(b"fixed root")
        lock = self.root / "locks/existing"
        lock.touch()
        (self.root / "10_scripts/current.py").write_bytes(b"VALUE = 1\n")
        (self.stage / "current.py").write_bytes(b"VALUE = 2\n")
        (self.stage / "helper.py").write_bytes(b"VALUE = 3\n")
        self.plan = {"batch": "synthetic", "root_pointer_sha256": D.sha(b"fixed root"),
            "existing_locks": [str(lock)], "files": [
                {"target": "10_scripts/helper.py", "source": "helper.py",
                 "before_sha256": None, "after_sha256": D.sha(b"VALUE = 3\n")},
                {"target": "10_scripts/current.py", "source": "current.py",
                 "before_sha256": D.sha(b"VALUE = 1\n"), "after_sha256": D.sha(b"VALUE = 2\n")}]}

    def test_apply_and_functional_restore(self):
        D.apply(self.root, self.stage, self.plan, "dry-run")
        self.assertFalse((self.root / "10_scripts/helper.py").exists())
        D.apply(self.root, self.stage, self.plan, "apply")
        namespace = {}
        exec((self.root / "10_scripts/current.py").read_bytes(), namespace)
        self.assertEqual(namespace["VALUE"], 2)
        D.apply(self.root, self.stage, self.plan, "restore-before-first-new-seal")
        exec((self.root / "10_scripts/current.py").read_bytes(), namespace)
        self.assertEqual(namespace["VALUE"], 1)
        self.assertFalse((self.root / "10_scripts/helper.py").exists())

    def test_source_cas_and_foreign_file(self):
        (self.root / "10_scripts/current.py").write_bytes(b"USER_CHANGE = True\n")
        with self.assertRaisesRegex(AssertionError, "CAS"):
            D.apply(self.root, self.stage, self.plan, "apply")
        self.assertFalse((self.root / "10_scripts/helper.py").exists())

    def test_partial_failure_restores_completed_writes(self):
        original = D.atomic
        calls = []
        def fault(path, raw, mode):
            calls.append(path.name)
            if len(calls) == 2:
                raise OSError("synthetic write failure")
            return original(path, raw, mode)
        with patch.object(D, "atomic", fault), self.assertRaises(OSError):
            D.apply(self.root, self.stage, self.plan, "apply")
        self.assertFalse((self.root / "10_scripts/helper.py").exists())
        self.assertEqual((self.root / "10_scripts/current.py").read_bytes(), b"VALUE = 1\n")

    def test_no_full_old_renderer_after_new_seal(self):
        self.plan["files"][1]["target"] = "10_scripts/operating_report.py"
        (self.root / "10_scripts/current.py").rename(self.root / "10_scripts/operating_report.py")
        D.apply(self.root, self.stage, self.plan, "apply")
        revision = self.root / "04_reports/operating_daily/day/revisions/0001.json"
        revision.parent.mkdir(parents=True)
        revision.write_text(json.dumps({"seven_dimensions": {"schema": "operating_dimensions_v1"}}))
        with self.assertRaisesRegex(AssertionError, "collector-only"):
            D.apply(self.root, self.stage, self.plan, "restore-before-first-new-seal")

    def test_root_pin_and_symlink(self):
        bad = copy.deepcopy(self.plan)
        bad["root_pointer_sha256"] = "0" * 64
        with self.assertRaises(AssertionError):
            D.apply(self.root, self.stage, bad, "apply")
        (self.stage / "helper.py").unlink()
        (self.stage / "helper.py").symlink_to(self.stage / "current.py")
        with self.assertRaises(AssertionError):
            D.apply(self.root, self.stage, self.plan, "apply")

    def test_completed_operation_requires_reconciliation(self):
        D.apply(self.root, self.stage, self.plan, "apply")
        with self.assertRaisesRegex(AssertionError, "reconcile"):
            D.apply(self.root, self.stage, self.plan, "apply")


if __name__ == "__main__":
    unittest.main(verbosity=2)
