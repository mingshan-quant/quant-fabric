"""Offline adversarial checks against the current candidate, not acceptance.

All state is synthetic and confined beneath this directory. Candidate files
are imported directly, never copied or edited. No controllers contact a node.
"""
import copy
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / "supply"
sys.path.insert(0, str(CANDIDATE))
import research_development_publication as publication
import research_development_supply as supply
from research_development_supply_contract import encoded, sha


class SimulatedPowerLoss(BaseException):
    pass


class PublicationFixture(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="publication-", dir=HERE)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / "request"
        self.materialized = self.directory / "materialized"
        self.reg = self.root / supply.REGISTRY
        self.proof_calls = []
        old = {"program_id": "old", "trials": []}
        oldref = self.put(self.root, "11_packages/old.json", old)
        oldref["enabled"] = True
        self.request = {"task": {"task_id": "fixture-idea-01"},
                        "policy_sha256": "1" * 64, "predecessor_program": oldref}
        self.put(self.root, str(supply.REGISTRY), {
            "schema_version": "governed_research_program_registry_v1", "programs": [oldref]})
        self.before = self.reg.read_bytes()
        draft = self.put(self.materialized, "11_packages/new/program.json",
                         {"program_id": "new", "trials": [], "enabled": False})
        raw = self.put(self.materialized, "11_packages/new/raw.json", {"metadata": "fixture"})
        bundle = self.put(self.materialized, "11_packages/fixture-bundle.json", {"bundle": "fixture"})
        entry = {"candidate_id": "fixture-only", "raw_artifact_path": raw["path"],
                 "raw_artifact_sha256": raw["sha256"], "execution_contract": {
                     "bundle_filename": "fixture-bundle.json", "bundle_sha256": bundle["sha256"]}}
        metadata = {"schema_version": "fixture-registry-v1", "contract_hash_algorithm": "fixture-sha",
                    "entries": [entry]}
        metaref = self.put(self.materialized, "11_packages/new/metadata.json", metadata)
        self.metapath = self.root / "09_configs/metadata.json"
        self.put(self.root, "09_configs/metadata.json", {**metadata, "entries": []})
        self.package = {"program": draft, "metadata_registry": metaref,
                        "manifest_sha256": "2" * 64, "files": [draft, raw, bundle, metaref]}
        self.controller = types.SimpleNamespace(
            load=lambda p: json.loads(Path(p).read_bytes()),
            validate_program=lambda program, now: program,
            program_runtime=lambda program, root: ({"status": "PROGRAM_COMPLETE"}, {}))
        self.producer = types.SimpleNamespace(
            CONTRACT_REGISTRY_SCHEMA="fixture-registry-v1", CONTRACT_HASH_ALGORITHM="fixture-sha",
            CONTRACT_REGISTRY=self.metapath, LOCK_PATH=self.root / "metadata.lock",
            contract_matches=lambda row, contract: row["execution_contract"] == contract)

    def put(self, base, path, value):
        file = base / path
        file.parent.mkdir(parents=True, exist_ok=True)
        raw = encoded(value)
        file.write_bytes(raw)
        return {"path": path, "sha256": sha(raw)}

    def validate(self, root, active, controller):
        self.proof_calls.append(active["program_id"])
        self.assertEqual(self.reg.read_bytes(), self.before, "Validation must precede the registry CAS")
        current = controller.load(self.reg)
        self.assertEqual(sum(bool(r["enabled"]) for r in current["programs"]), 1)
        enabled = next(r for r in current["programs"] if r["enabled"])
        self.assertEqual(enabled["path"], "11_packages/new/active-program.json")
        return {"semantic_admission": "PASS", "first_task_id": "fixture-not-dispatched", "canonical_write": False}

    def publish(self, validate=None):
        return publication.publish_transaction(self.root, self.directory, self.request,
                                               self.package, self.controller, self.producer,
                                               validate=validate or self.validate)

    def crash_after_pointer(self):
        original = publication.replace_checked

        def replace(path, before, after):
            original(path, before, after)
            if path == self.reg:
                raise SimulatedPowerLoss("pointer persisted; receipt not yet written")

        with patch.object(publication, "replace_checked", replace):
            with self.assertRaises(SimulatedPowerLoss):
                self.publish()
        self.assertNotEqual(self.before, self.reg.read_bytes())
        self.assertFalse((self.directory / "publication.json").exists())
        self.assertEqual(self.proof_calls, ["new"])
        self.assertTrue((self.directory / "prepublication-validation.json").exists())


class PublicationTests(PublicationFixture):
    def test_publish_replay_has_one_owner_one_metadata_row_no_dispatch(self):
        first = self.publish()
        active = self.reg.read_bytes()
        second = self.publish()
        self.assertEqual(first, second)
        self.assertEqual(active, self.reg.read_bytes())
        self.assertEqual(self.proof_calls, ["new"])
        self.assertFalse(first["task_write"])
        self.assertFalse(first["economic_acceptance"])
        self.assertEqual(len(json.loads(self.metapath.read_bytes())["entries"]), 1)

    def test_failed_validation_rolls_back_and_retry_is_idempotent(self):
        def reject(*args):
            raise ValueError("fake_semantic_gate_rejection")
        with self.assertRaisesRegex(ValueError, "fake_semantic"):
            self.publish(reject)
        self.assertEqual(self.reg.read_bytes(), self.before)
        self.assertFalse((self.directory / "publication.json").exists())
        receipt = self.publish()
        self.assertEqual(receipt["status"], "PUBLISHED")
        self.assertEqual(len(json.loads(self.metapath.read_bytes())["entries"]), 1)

    def test_foreign_registry_on_recovery_is_preserved(self):
        self.crash_after_pointer()
        foreign = encoded({"schema_version": "foreign-fixture", "programs": []})
        self.reg.write_bytes(foreign)
        with self.assertRaisesRegex(ValueError, "foreign_registry"):
            self.publish()
        self.assertEqual(self.reg.read_bytes(), foreign)

    def test_rollback_never_overwrites_foreign_cas(self):
        foreign = encoded({"fixture": "concurrent-owner"})
        def reject_after_foreign(*args):
            self.reg.write_bytes(foreign)
            raise ValueError("fake_rejection_after_external_write")
        with self.assertRaisesRegex(ValueError, "fake_rejection_after_external_write|cas_conflict"):
            self.publish(reject_after_foreign)
        self.assertEqual(self.reg.read_bytes(), foreign)
        self.assertFalse((self.directory / "publication.json").exists())

    def test_mutated_package_bytes_fail_before_pointer(self):
        (self.materialized / self.package["program"]["path"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "reference_identity"):
            self.publish()
        self.assertEqual(self.reg.read_bytes(), self.before)

    def test_mutated_published_program_fails_on_replay(self):
        receipt = self.publish()
        (self.root / receipt["program"]["path"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "reference_identity"):
            self.publish()

    def test_foreign_predecessor_no_registry_change(self):
        value = json.loads(self.before)
        value["programs"][0]["sha256"] = "f" * 64
        self.reg.write_bytes(encoded(value))
        before = self.reg.read_bytes()
        with self.assertRaisesRegex(ValueError, "previous_owner_changed"):
            self.publish()
        self.assertEqual(self.reg.read_bytes(), before)

    def test_metadata_conflict_does_not_publish(self):
        incoming = json.loads((self.materialized / self.package["metadata_registry"]["path"]).read_bytes())
        incoming["entries"][0]["raw_artifact_sha256"] = "f" * 64
        self.metapath.write_bytes(encoded(incoming))
        with self.assertRaisesRegex(ValueError, "metadata_conflict"):
            self.publish()
        self.assertEqual(self.reg.read_bytes(), self.before)

    def test_pointer_crash_recovery_uses_prior_proof_without_readmission(self):
        self.crash_after_pointer()
        def forbid_readmission(*args):
            raise AssertionError("Already visible/in-flight program must not need READY again")
        self.controller.program_runtime = lambda *args: ({"status": "IN_FLIGHT"}, {})
        receipt = self.publish(forbid_readmission)
        self.assertEqual(self.proof_calls, ["new"],
                         "Recovery reuses the verified before-CAS proof, without second admission")
        self.assertEqual(receipt["admission_preview"]["semantic_admission"], "PASS")

    def test_pointer_crash_recovery_must_not_publish_without_proof(self):
        self.crash_after_pointer()
        (self.directory / "prepublication-validation.json").unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.publish()
        self.assertFalse((self.directory / "publication.json").exists())

    def test_pointer_crash_recovery_verifies_durable_preimage_hash(self):
        self.crash_after_pointer()
        (self.directory / "program-registry.preimage.json").write_bytes(encoded({"foreign": "preimage"}))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_verifies_successor_hash(self):
        self.crash_after_pointer()
        (self.directory / "program-registry.successor.json").write_bytes(encoded({"foreign": "successor"}))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_different_program_proof_fails(self):
        self.crash_after_pointer()
        proofpath = self.directory / "prepublication-validation.json"
        proof = json.loads(proofpath.read_bytes())
        proof["program"]["sha256"] = "f" * 64
        proofpath.write_bytes(encoded(proof))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_corrupt_proof_json_fails(self):
        self.crash_after_pointer()
        (self.directory / "prepublication-validation.json").write_bytes(b"invalid-json")
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_wrong_package_proof_fails(self):
        self.crash_after_pointer()
        proofpath = self.directory / "prepublication-validation.json"
        proof = json.loads(proofpath.read_bytes())
        proof["package_manifest_sha256"] = "f" * 64
        proofpath.write_bytes(encoded(proof))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_wrong_successor_proof_fails(self):
        self.crash_after_pointer()
        proofpath = self.directory / "prepublication-validation.json"
        proof = json.loads(proofpath.read_bytes())
        proof["registry_after_sha256"] = "f" * 64
        proofpath.write_bytes(encoded(proof))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_failed_admission_proof_cannot_publish(self):
        self.crash_after_pointer()
        proofpath = self.directory / "prepublication-validation.json"
        proof = json.loads(proofpath.read_bytes())
        proof["admission_preview"]["semantic_admission"] = "FAIL"
        proofpath.write_bytes(encoded(proof))
        with self.assertRaises(ValueError):
            self.publish()

    def test_pointer_crash_recovery_mutated_deployed_dependency_fails(self):
        self.crash_after_pointer()
        (self.root / "11_packages/new/raw.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.publish()

    def test_receipt_write_failure_restores_pointer_without_losing_proof(self):
        original = publication.frozen
        def fail_receipt(path, raw):
            if path == self.directory / "publication.json":
                raise OSError("fixture disk-write failure")
            return original(path, raw)
        with patch.object(publication, "frozen", fail_receipt), self.assertRaises(OSError):
            self.publish()
        self.assertEqual(self.reg.read_bytes(), self.before)
        self.assertFalse((self.directory / "publication.json").exists())
        self.assertEqual(self.publish()["status"], "PUBLISHED")

    def test_controller_local_registry_override_is_restored_on_failure(self):
        original = self.controller.load
        def reject(*args):
            raise ValueError("fixture validation failed")
        with self.assertRaises(ValueError):
            self.publish(reject)
        self.assertIs(self.controller.load, original)
        self.assertEqual(self.reg.read_bytes(), self.before)

    def test_separate_process_restart_and_replay_never_readmits(self):
        self.crash_after_pointer()
        self.put(self.root, "child-fixture.json", {"request": self.request, "package": self.package})
        before = self.reg.read_bytes()
        first = subprocess.run([sys.executable, "-B", str(HERE / "replay_child.py"), str(self.root)],
                               capture_output=True, text=True, timeout=10, check=True)
        second = subprocess.run([sys.executable, "-B", str(HERE / "replay_child.py"), str(self.root)],
                                capture_output=True, text=True, timeout=10, check=True)
        self.assertEqual(json.loads(first.stdout), json.loads(second.stdout))
        self.assertEqual(self.reg.read_bytes(), before)
        self.assertFalse(json.loads(second.stdout)["economic_acceptance"])

    def test_receipt_replay_does_not_accept_failed_proof(self):
        self.publish()
        proofpath = self.directory / "prepublication-validation.json"
        proof = json.loads(proofpath.read_bytes())
        proof["admission_preview"]["semantic_admission"] = "FAIL"
        proofpath.write_bytes(encoded(proof))
        with self.assertRaises(ValueError):
            self.publish()


if __name__ == "__main__":
    unittest.main(verbosity=2)
