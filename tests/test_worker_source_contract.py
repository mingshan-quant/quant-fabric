"""Pure layout/inventory fixtures; never import Worker, Hub or trading modules."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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


class Frozen213Closure(unittest.TestCase):
    """Mutate only the validator's read view; production modules never execute."""
    root = PATH.parents[1]

    def reject_provenance_change(self, change):
        checked = MODULE.checked
        provenance = json.loads(checked(self.root, MODULE.PROVENANCE, 262144))
        change(provenance)

        def reader(root, name, bound=2 * 1024 * 1024):
            if name == MODULE.PROVENANCE:
                return json.dumps(provenance).encode()
            return checked(root, name, bound)

        with patch.object(MODULE, "checked", side_effect=reader):
            with self.assertRaises(ValueError):
                MODULE.validate(self.root)

    def test_actual_frozen_Source_closure(self):
        result = MODULE.validate(self.root)
        self.assertEqual(result["mapped_Worker_Source"], 358)
        self.assertEqual(result["Hub_consumers"], 101)
        self.assertEqual(result["native10_deduplicated"], 10)
        self.assertFalse(result["complete_rebuild_or_adoption_proven"])

    def test_duplicate_native_role_cannot_hide_missing_input(self):
        self.reject_provenance_change(lambda d: d["native10_same_Source_refs"].__setitem__(
            0, deepcopy(d["native10_same_Source_refs"][1])))

    def test_Root_source_cannot_be_mapped_to_shadow_tree(self):
        self.reject_provenance_change(lambda d: d["Hub_pair"][0].__setitem__(
            "target", "runtime/hub/shadow/active_root_contract.py"))

    def test_support_cannot_substitute_unpinned_profile(self):
        self.reject_provenance_change(lambda d: d["support"][2].__setitem__(
            "sha256", "0" * 64))

    def test_Source_receipt_cannot_claim_runtime_adoption(self):
        self.reject_provenance_change(lambda d: d.__setitem__("runtime_loaded_version_proven", True))

    def test_original_fact_receipt_pin_cannot_be_relabelled(self):
        self.reject_provenance_change(lambda d: d["original_manifests"][-1].__setitem__(
            "sha256", "0" * 64))


if __name__ == "__main__":
    unittest.main()
