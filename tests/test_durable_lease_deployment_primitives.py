"""Exercise isolated physical custody and recovery, never production signing."""
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "tools/deploy_durable_lease_scope.py"
SPEC = importlib.util.spec_from_file_location("lease_deployment", SOURCE)
DEPLOY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DEPLOY)


class DeploymentPrimitives(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.target = self.root / "monitor.py"
        self.target.write_bytes(b"original\n")

    def tearDown(self):
        self.directory.cleanup()

    def test_regular_custody(self):
        self.assertEqual(DEPLOY.physical(self.target, self.root), b"original\n")

    def test_symlink_fails_closed(self):
        link = self.root / "alias.py"
        link.symlink_to(self.target)
        with self.assertRaisesRegex(ValueError, "physical_scope"):
            DEPLOY.physical(link, self.root)

    def test_outside_scope_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "physical_scope"):
            DEPLOY.physical(self.target, self.root / "other")

    def test_directory_fails_closed(self):
        directory = self.root / "directory"
        directory.mkdir()
        with self.assertRaisesRegex(ValueError, "physical_file_limit"):
            DEPLOY.physical(directory, self.root)

    def test_limit_checked_before_read(self):
        with patch.object(Path, "read_bytes", side_effect=AssertionError("must not read")):
            with self.assertRaisesRegex(ValueError, "physical_file_limit"):
                DEPLOY.physical(self.target, self.root, limit=2)

    def test_replacement_failure_keeps_original_and_cleans_temporary(self):
        with patch.object(os, "replace", side_effect=OSError("injected replace failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                DEPLOY.atomic(self.target, b"candidate\n", 0o640)
        self.assertEqual(self.target.read_bytes(), b"original\n")
        self.assertEqual(list(self.root.glob(".lease-scope-*")), [])

    def test_recovery_restores_original_behavior_not_only_hash(self):
        original = b"def select():\n    return 'original'\n"
        candidate = b"def select():\n    return 'candidate'\n"
        backup = self.root / "preimage.py"
        DEPLOY.atomic(backup, original, 0o600)
        DEPLOY.atomic(self.target, candidate, 0o640)
        namespace = {}
        exec(self.target.read_bytes(), namespace)
        self.assertEqual(namespace["select"](), "candidate")
        DEPLOY.atomic(self.target, DEPLOY.physical(backup, self.root), 0o640)
        namespace = {}
        exec(self.target.read_bytes(), namespace)
        self.assertEqual(namespace["select"](), "original")
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(list(self.root.glob(".lease-scope-*")), [])


if __name__ == "__main__":
    unittest.main()
