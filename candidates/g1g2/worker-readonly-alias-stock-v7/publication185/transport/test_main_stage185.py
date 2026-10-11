"""Scratch-only tests: no SSH, service, network, or production target."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("stager", HERE / "main_stage185.py")
stager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stager)
ROOT = next(p for p in HERE.parents if p.name == "g1g2-ascent-20260926")
OLD = ROOT / "factory-governance-sop219-20261009/budget100-continuation/adoption-handoff-20261010/stage_files.py"
PREFLIGHT = ROOT / "r10-r2-business-continuation-20261010/windows-adoption/stage174-minimal-r2/stage174.py"


class Stage(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.target = self.base / "nested" / "target"
        code = stager.build_remote(OLD.read_bytes(), PREFLIGHT.read_bytes())
        self.assertEqual(code.count("TARGET=" + repr(stager.TARGET)), 1)
        self.code = code.replace("TARGET=" + repr(stager.TARGET), "TARGET=" + repr(str(self.target)))

    def row(self, name="a/file", raw=b"fixed source\n"):
        return {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "base64": base64.b64encode(raw).decode()}

    def run_rows(self, rows):
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", self.code],
                              input=json.dumps(rows).encode(), capture_output=True, timeout=5)

    def test_exact_repeat(self):
        for _ in range(2):
            self.assertEqual(self.run_rows([self.row()]).returncode, 0)
        self.assertEqual((self.target / "a/file").read_bytes(), b"fixed source\n")

    def test_bad_hash_no_root(self):
        row = self.row(); row["sha256"] = "0" * 64
        self.assertNotEqual(self.run_rows([row]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_traversal_no_root(self):
        self.assertNotEqual(self.run_rows([self.row("../escape")]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_duplicate_no_root(self):
        self.assertNotEqual(self.run_rows([self.row(), self.row()]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_symlink_parent_no_write(self):
        outside = self.base / "outside"; outside.mkdir()
        (self.base / "nested").symlink_to(outside, target_is_directory=True)
        self.assertNotEqual(self.run_rows([self.row()]).returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def test_foreign_content_preserved(self):
        self.target.mkdir(parents=True, mode=0o700)
        (self.target / "x").write_bytes(b"old")
        self.assertNotEqual(self.run_rows([self.row("x")]).returncode, 0)
        self.assertEqual((self.target / "x").read_bytes(), b"old")

    def test_old_writer_pin(self):
        with self.assertRaises(ValueError):
            stager.build_remote(OLD.read_bytes() + b"\n", PREFLIGHT.read_bytes())


if __name__ == "__main__":
    unittest.main()
