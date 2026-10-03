import importlib.util
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "loader_stage", Path(__file__).resolve().parents[1] / "tools/stage_versioned_loader_candidate.py")
STAGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STAGE)


class CandidateCustodyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()

    def test_exact_replay_does_not_rewrite(self):
        path = self.root / "candidate.py"
        self.assertTrue(STAGE.append_exact(path, b"immutable\n"))
        before = path.stat()
        self.assertFalse(STAGE.append_exact(path, b"immutable\n"))
        after = path.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))

    def test_conflicting_revision_keeps_original(self):
        path = self.root / "candidate.py"
        STAGE.append_exact(path, b"first\n")
        with self.assertRaisesRegex(ValueError, "candidate_conflict"):
            STAGE.append_exact(path, b"second\n")
        self.assertEqual(path.read_bytes(), b"first\n")

    def test_symlink_is_not_a_candidate(self):
        original = self.root / "original.py"
        original.write_bytes(b"original")
        alias = self.root / "alias.py"
        alias.symlink_to(original)
        with self.assertRaisesRegex(ValueError, "physical_source"):
            STAGE.read(alias)
        with self.assertRaisesRegex(ValueError, "physical_source"):
            STAGE.append_exact(alias, b"overwrite")
        self.assertEqual(original.read_bytes(), b"original")

    def test_dangling_symlink_is_not_followed(self):
        target = self.root / "missing.py"
        alias = self.root / "alias.py"
        alias.symlink_to(target)
        with self.assertRaises(FileExistsError):
            STAGE.append_exact(alias, b"overwrite")
        self.assertFalse(target.exists())

    def test_oversized_source_rejected(self):
        path = self.root / "large.json"
        path.write_bytes(b"x" * 33)
        with self.assertRaisesRegex(ValueError, "physical_source"):
            STAGE.read(path, limit=32)

    def test_partial_previous_write_fails_closed(self):
        path = self.root / "candidate.py"
        path.write_bytes(b"part")
        with self.assertRaisesRegex(ValueError, "candidate_conflict"):
            STAGE.append_exact(path, b"partial-complete\n")
        self.assertEqual(path.read_bytes(), b"part")


if __name__ == "__main__":
    unittest.main()
