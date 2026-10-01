"""Synthetic selector identity and behavior rollback; no economic execution."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
M = HERE.parents[2]
sys.path.insert(0, str(M / "support-integration/stage/10_scripts"))


def load(name):
    path = HERE / name / "observer_knowledge_projection.py"
    spec = importlib.util.spec_from_file_location("observer_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


old, new = load("preimage"), load("candidate")
NOW = datetime(2026, 9, 13, 15, 31, tzinfo=timezone.utc)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="synthetic-", dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory_id = "root-ascent-paired-620b42b9e73a15f4-w116"
        self.program = {"program_id": self.directory_id + "-proposal", "owner_contract": new.MISSION,
                        "schema_version": "governed_research_program_v1",
                        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
                        "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
                        "expires_at": (NOW + timedelta(days=1)).isoformat()}
        self.status = "WAIT_RESULT_CUSTODY_OR_REPAIR"
        self.save()

    def put(self, name, obj):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(new.json_bytes(obj))
        return path

    def save(self):
        rel = "11_packages/research_programs/" + self.directory_id + "/program.json"
        path = self.put(rel, self.program)
        self.registry = {"schema_version": "governed_research_program_registry_v1", "programs": [
            {"enabled": True, "path": rel, "sha256": new.digest(path.read_bytes())}]}
        self.put(new.REGISTRY_REL, self.registry)
        self.state = {"schema_version": "governed_research_program_v1", "task_owner": "observer_candidate_bridge",
                      "generated_at": NOW.isoformat(), "programs": [{"program_id": self.program["program_id"],
                      "status": self.status, "evidence": {}}]}
        self.put(new.STATE_REL, self.state)
        self.put(new.RELEASE_REL, {"worker_version": "1.1.23.117", "package_hash": "a" * 64, "source_hash": "b" * 64})

    def project(self, module=new):
        return module._project_selector_status(self.root, NOW)

    def test_reproduce_actual_id_family_old_fails_new_passes(self):
        with self.assertRaisesRegex(old.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
            self.project(old)
        out = self.project()["payload"]
        self.assertEqual(out["program_id"], self.program["program_id"])
        self.assertEqual(out["program_state_status"], self.status)
        self.assertEqual(out["economic_acceptance"], "NOT_ASSERTED")

    def test_equal_legacy_ids_unchanged(self):
        self.program["program_id"] = self.directory_id
        self.save()
        self.assertEqual(self.project(old), self.project(new))

    def test_nonpaired_identity_is_generic(self):
        self.directory_id = "different-storage-v2"
        self.program["program_id"] = "separate-declared-research"
        self.save()
        self.assertEqual(self.project()["payload"]["program_id"], "separate-declared-research")

    def test_cache_uses_logical_id_not_directory(self):
        self.state["programs"].append({"program_id": self.directory_id, "status": "SUCCESS", "evidence": {"x": 1}})
        self.put(new.STATE_REL, self.state)
        out = self.project()["payload"]
        self.assertEqual(out["program_state_status"], self.status)
        self.assertEqual(out["evidence_reference_count"], 0)

    def test_wrong_cache_id_remains_wait(self):
        self.state["programs"][0]["program_id"] = self.directory_id
        self.put(new.STATE_REL, self.state)
        self.assertEqual(self.project()["payload"]["program_state_status"], "WAIT_FOR_MATCHING_PROGRAM_STATE")

    def test_bad_declared_ids_reject(self):
        for value in [None, "", "../escape", "UPPER", "a" * 97, 123]:
            with self.subTest(value=value):
                self.program["program_id"] = value
                self.save()
                with self.assertRaisesRegex(new.ContractError, "PROGRAM_ID_INVALID"):
                    self.project()

    def test_wrong_owner_rejects(self):
        self.program["owner_contract"] = "other-owner"
        self.save()
        with self.assertRaisesRegex(new.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
            self.project()

    def test_wrong_schema_rejects(self):
        self.program["schema_version"] = "unrecognized"
        self.save()
        with self.assertRaisesRegex(new.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
            self.project()

    def test_wrong_sample_class_rejects(self):
        self.program["sample_class"] = "INDEPENDENT"
        self.save()
        with self.assertRaisesRegex(new.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
            self.project()

    def test_each_safety_boundary_stays_strict(self):
        for field in ("research_only", "no_real_funds", "no_automatic_promotion"):
            for value in (False, 1, None):
                with self.subTest(field=field, value=value):
                    self.program[field] = value
                    self.save()
                    with self.assertRaisesRegex(new.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
                        self.project()
                    self.program[field] = True

    def test_hash_mutation_rejects(self):
        self.program["program_id"] = "mutated-logical-id"
        self.put(self.registry["programs"][0]["path"], self.program)
        with self.assertRaisesRegex(new.ContractError, "PROGRAM_SPEC_HASH_MISMATCH"):
            self.project()

    def test_path_scope_rejects(self):
        self.registry["programs"][0]["path"] = "11_packages/research_programs/../escape/program.json"
        self.put(new.REGISTRY_REL, self.registry)
        with self.assertRaisesRegex(new.ContractError, "PROGRAM_REFERENCE_SCOPE"):
            self.project()

    def test_two_active_reject(self):
        self.registry["programs"].append(copy.deepcopy(self.registry["programs"][0]))
        self.put(new.REGISTRY_REL, self.registry)
        with self.assertRaisesRegex(new.ContractError, "EXACTLY_ONE_ACTIVE_PROGRAM_REQUIRED"):
            self.project()

    def test_disabled_no_active(self):
        self.registry["programs"][0]["enabled"] = False
        self.put(new.REGISTRY_REL, self.registry)
        self.assertEqual(self.project()["payload"]["program_registration_status"], "NO_ACTIVE_PROGRAM")

    def test_expiry_never_creates_readiness(self):
        self.program["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
        self.save()
        self.assertEqual(self.project()["payload"]["program_expiry_status"], "EXPIRED")

    def test_unknown_state_is_not_healthy(self):
        self.status = "RESULT_RECOVERY_EXHAUSTED"
        self.save()
        self.assertEqual(self.project()["payload"]["program_state_status"], "UNKNOWN_CACHED_SELECTOR_STATE")

    def test_restart_replay_is_deterministic(self):
        self.assertEqual(self.project(), self.project(load("candidate")))

    def test_isolated_behavior_rollback(self):
        self.project(new)
        restored = load("preimage")
        with self.assertRaisesRegex(restored.ContractError, "PROGRAM_OWNER_OR_BOUNDARY"):
            self.project(restored)
        self.program["program_id"] = self.directory_id
        self.save()
        self.assertEqual(self.project(restored), self.project(new))

    def test_projection_does_not_write_inputs(self):
        before = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        self.project()
        self.assertEqual(before, {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()})


if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    record = {"at": datetime.now(timezone.utc).isoformat(), "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "success": result.wasSuccessful(),
              "candidate_sha256": new.digest((HERE/'candidate/observer_knowledge_projection.py').read_bytes()),
              "preimage_sha256": old.digest((HERE/'preimage/observer_knowledge_projection.py').read_bytes()),
              "Hub_writes": 0, "economic_calculations": 0, "synthetic_only": True, "log": stream.getvalue()}
    raw = new.json_bytes(record)
    path = HERE / ("test-result-" + new.digest(raw) + ".json")
    with path.open("xb") as out: out.write(raw)
    print(stream.getvalue())
    print(json.dumps({k:v for k,v in record.items() if k!='log'}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
