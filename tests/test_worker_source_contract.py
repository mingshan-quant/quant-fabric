"""Pure layout/inventory fixtures; never import Worker, Hub or trading modules."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import tempfile
import unittest

PATH = Path(__file__).resolve().parents[1] / "tools/validate_worker_source_candidate.py"
SPEC = importlib.util.spec_from_file_location("worker_source_contract", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SourceMapping(unittest.TestCase):
    def setUp(self):
        self.original = [{"path": "fixture.py", "size_bytes": 8, "sha256": "a" * 64}]
        self.row = {"source": "fixture.py", "target": "runtime/worker/fixture.py",
                    "disposition": "ADD", "bytes": 8, "sha256": "a" * 64}

    def test_canonical_positive(self):
        self.assertEqual(MODULE.check_mapping([self.row], self.original), 1)

    def test_empty_original_initializer_is_valid_Source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "__init__.py").write_bytes(b"")
            self.assertEqual(MODULE.checked(root, "__init__.py"), b"")

    def test_identity_mismatch_refuses_instead_of_repinning(self):
        for field, value in (("bytes", 9), ("sha256", "b" * 64)):
            changed = dict(self.row, **{field: value})
            with self.assertRaises(ValueError):
                MODULE.check_mapping([changed], self.original)

    def test_missing_and_duplicate_coverage_refused(self):
        for rows in ([], [self.row, deepcopy(self.row)]):
            with self.assertRaises(ValueError):
                MODULE.check_mapping(rows, self.original)

    def test_shadow_tree_and_escaped_target_refused(self):
        for target in ("runtime/worker/versions/207/fixture.py", "../fixture.py",
                       "/tmp/fixture.py", "runtime/worker/../fixture.py"):
            with self.assertRaises(ValueError):
                MODULE.check_mapping([dict(self.row, target=target)], self.original)

    def test_binary_and_machine_config_cannot_be_Source(self):
        for source in ("source.zip", "tzdata.whl", "cloud_hub_worker_ca.pem", "D_readonly_binding.local-01.json",
                       "worker_config.local-01.example.json"):
            original = [dict(self.original[0], path=source)]
            row = dict(self.row, source=source, target="runtime/worker/" + source)
            with self.assertRaises(ValueError):
                MODULE.check_mapping([row], original)

    def test_exclusion_still_requires_original_identity_and_no_target(self):
        row = {"source": "fixture.py", "disposition": "EXCLUDED_FROM_CANDIDATE_COPY",
               "reason": "external_input", "source_bytes": 8, "source_sha256": "a" * 64}
        self.assertEqual(MODULE.check_mapping([row], self.original), 0)
        for extra in ({"target": "runtime/worker/fixture.py"}, {"source_bytes": 9}):
            with self.assertRaises(ValueError):
                MODULE.check_mapping([dict(row, **extra)], self.original)


if __name__ == "__main__":
    unittest.main()
