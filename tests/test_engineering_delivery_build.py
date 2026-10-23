"""Provenance and size boundaries of the nonsecret fixed client build."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_delivery", ROOT / "tools/build_engineering_delivery.py")
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve(); self.repo = self.root / "repo"; self.repo.mkdir()
        self.git("init", "-q"); self.git("config", "user.name", "Synthetic")
        self.git("config", "user.email", "synthetic@example.invalid")
        for name in module.CLIENT_FILES:
            p = self.repo / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("# SYNTHETIC\n")
        p = self.repo / "producer/source_file_policy.template.json"
        p.write_text(json.dumps({"source_commit": "BUILD", "policy_state": "AWAITING_INVENTORY"}))
        self.git("add", "."); self.git("commit", "-qm", "SYNTHETIC")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.compat = b'{"schema_version":1,"no_order_sent":true}'

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True)

    def build(self, name="out"):
        return module.build(self.repo, self.root / name, self.commit, self.compat)

    def test_reproducible_exact_commit_not_dirty_worktree(self):
        a = self.build("a")
        (self.repo / module.CLIENT_FILES[1]).write_text("different uncommitted bytes")
        b = self.build("b"); self.assertEqual(a, b)
        self.assertEqual((self.root / "a/engineering_client_v1.zip").read_bytes(),
                         (self.root / "b/engineering_client_v1.zip").read_bytes())
        with zipfile.ZipFile(self.root / "b/engineering_client_v1.zip") as z:
            self.assertEqual(z.read(module.CLIENT_FILES[1]), b"# SYNTHETIC\n")
            m = json.loads(z.read("CLIENT_MANIFEST.json")); self.assertEqual(m["source_commit"], self.commit)
            self.assertEqual(set(m["files"]), set(module.CLIENT_FILES))
        self.assertEqual(json.loads((self.root / "a/source_file_policy.json").read_bytes())["source_commit"], self.commit)

    def test_create_only_no_overwrite(self):
        self.build()
        with self.assertRaisesRegex(ValueError, "create_only"):
            self.build()

    def test_floating_or_unknown_commit_refused(self):
        with self.assertRaisesRegex(ValueError, "fixed_commit"):
            module.build(self.repo, self.root / "out", "main", self.compat)
        with self.assertRaises(subprocess.CalledProcessError):
            module.build(self.repo, self.root / "out", "a" * 40, self.compat)
        self.assertFalse((self.root / "out").exists())

    def test_unverified_or_ordering_compatibility_refused(self):
        for body in (b'{}', b'{"schema_version":1,"no_order_sent":false}'):
            with self.assertRaisesRegex(ValueError, "compatibility"):
                module.build(self.repo, self.root / "out", self.commit, body)

    def test_per_artifact_limit_refuses_complete_build(self):
        (self.repo / module.CLIENT_FILES[1]).write_bytes(b"x" * 50001)
        self.git("add", "."); self.git("commit", "-qm", "oversized")
        with self.assertRaisesRegex(ValueError, "byte_limit"):
            module.build(self.repo, self.root / "out", self.git("rev-parse", "HEAD").strip(), self.compat)
        self.assertFalse((self.root / "out").exists())


if __name__ == "__main__": unittest.main()
