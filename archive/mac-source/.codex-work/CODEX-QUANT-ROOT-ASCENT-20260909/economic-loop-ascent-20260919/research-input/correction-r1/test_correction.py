"""Actual identity/gate/controller/ingestion functions; local policy/ledger fixtures."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

from build_correction import HERE, OLD, REL, load, sha, write


def source_module(name, root, extras=None):
    """Keep source functions unchanged; omit external imports with I/O dependencies."""
    path = HERE / "snapshot/10_scripts" / (name + ".py")
    tree = ast.parse(path.read_text())
    standard = set(sys.stdlib_module_names) | {"__future__"}
    tree.body = [node for node in tree.body if not isinstance(node, ast.If)
                 and not (isinstance(node, ast.ImportFrom) and node.module.split(".")[0] not in standard)
                 and not (isinstance(node, ast.Import) and any(n.name.split(".")[0] not in standard for n in node.names))]
    module = types.ModuleType(name)
    module.__dict__.update(extras or {})
    module.__file__ = str(path)
    with patch.dict(os.environ, QF_ROOT=str(root)):
        exec(compile(tree, str(path), "exec"), module.__dict__)
    return module


class IdentityCorrection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix=".fixture-", dir=HERE)
        cls.root = Path(cls.temp.name)
        shutil.copytree(HERE / "package", cls.root, dirs_exist_ok=True)
        (cls.root / "14_ledgers").mkdir()
        (cls.root / "09_configs").mkdir()
        cls.program = load(HERE / "program.fragment.json")
        cls.program["expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        cls.program_path = cls.root / REL / "fixture-program.json"
        cls.identity = source_module("research_identity_v7", cls.root)
        cls.gate = source_module("hypothesis_execution_gate", cls.root,
            {"attach_research_identity": cls.identity.attach_research_identity})
        cls.ingestion = source_module("safe_task_ingestion", cls.root,
            {"active_worker_nodes": lambda root: ["local-01"],
             "attach_research_identity": cls.identity.attach_research_identity})
        sys.path.insert(0, str(OLD / "snapshot/10_scripts"))
        path = HERE / "snapshot/10_scripts/research_program_controller.py"
        spec = importlib.util.spec_from_file_location("research_program_controller", path)
        cls.controller = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.controller)
        cls.module_patch = patch.dict(sys.modules, {
            "research_program_controller": cls.controller, "hypothesis_execution_gate": cls.gate,
            "research_identity_v7": cls.identity, "safe_task_ingestion": cls.ingestion,
            "capacity_guard": types.SimpleNamespace(current_policy=lambda *a, **k: {"admission_allowed": True})})
        cls.module_patch.start()
        cls.ingestion.classify_task_risk = lambda *a: "research"
        cls.ingestion.active_hot_lane = lambda: {}
        cls.ingestion.evaluate_worker_dispatch = lambda *a, **k: {"dispatch_eligible": True, "blockers": []}
        cls.ingestion.stale_bootstrap_bridge_allowed = lambda *a: False
        cls.ingestion.latest_status_by_id = lambda: {}
        cls.ingestion.VALIDATOR_METADATA_REGISTRY = cls.root / "11_packages/deterministic_validator_metadata_contract_registry_v1.json"
        cls.ingestion.VALIDATOR_METADATA_REGISTRY.write_bytes((OLD / "metadata-registry-entries.json").read_bytes())
        artifacts = []
        for trial in cls.program["trials"]:
            contract_path = cls.root / trial["strategy_contract_path"]
            contract = load(contract_path)
            source_path = contract_path.parent / contract["artifact_file"]
            assert sha(source_path.read_bytes()) == contract["artifact_sha256"]
            assert cls.gate.class_exists(source_path, contract["strategy_class"])
            artifacts.append({"strategy_class": contract["strategy_class"], "candidate_id": contract["candidate_id"],
                "contract_sha256": sha(contract_path.read_bytes()), "contract_path": str(contract_path),
                "loadable_contract": True, "sha256": contract["artifact_sha256"],
                "artifact_id": cls.gate.stable_id("strategy", {"strategy_class": contract["strategy_class"],
                    "source_path": str(source_path), "sha256": contract["artifact_sha256"]})})
        cls.gate.load_or_refresh = lambda: ({"artifacts": artifacts}, {"lineages": []})

    @classmethod
    def tearDownClass(cls):
        cls.module_patch.stop()
        cls.temp.cleanup()

    def setup_trial(self, tid="throttle12", old=False):
        program = copy.deepcopy(self.program)
        for trial in program["trials"]:
            original_path = trial["task_payload_path"].replace(".identity-r1.task.json", ".task.json")
            original_task = load(OLD / "package" / original_path)
            corrected_task = load(HERE / "package" / trial["task_payload_path"])
            trial["task_payload_sha256"] = write(self.root / trial["task_payload_path"], original_task if old else corrected_task)
        psha = write(self.program_path, program)
        write(self.root / "09_configs/research_programs_v1.json", {"schema_version": "governed_research_program_registry_v1",
            "programs": [{"enabled": True, "path": str(self.program_path.relative_to(self.root)), "sha256": psha}]})
        trial = next(t for t in program["trials"] if t["trial_id"] == tid)
        selection = {"status": "READY", "trial": trial,
                     "research_semantic_sha256": self.controller.digest(trial["research_identity"])}
        self.controller.program_runtime = lambda *a, **k: (selection, {})
        return self.controller.build_task(program, selection, self.root)

    def annotate(self, task):
        result = self.gate.annotate_task(task)
        self.assertEqual(result["status"], "PASS", result)
        return task

    def test_original_failure_reproduced_in_real_controller_and_ingestion(self):
        task = self.setup_trial(old=True)
        original_lineage = task["params"]["mechanism_lineage_id"]
        self.annotate(task)
        self.assertNotEqual(task["params"]["mechanism_lineage_id"], original_lineage)
        self.assertEqual(task["params"]["research_identity_v7"]["mechanism_identity_source"], "derived_legacy_descriptor")
        with self.assertRaisesRegex(ValueError, "program_task_parameter_mutation:mechanism_lineage_id"):
            self.controller.validate_registered_task(task, self.root)
        result = self.ingestion.ingest_tasks([task], dry_run=True, write_evidence=False)
        self.assertEqual(result["manifest"]["errors"][0]["error"], "program_task_parameter_mutation:mechanism_lineage_id")

    def test_three_corrected_trials_real_annotation_controller_ingestion(self):
        identities = []
        for tid in ("throttle12", "hold6", "trend24"):
            task = self.setup_trial(tid)
            self.annotate(task)
            first = copy.deepcopy(task["params"]["research_identity_v7"])
            self.annotate(task)
            self.assertEqual(task["params"]["research_identity_v7"], first)
            self.assertEqual(first["mechanism_identity_source"], "validated_semantic_lineage_sha256")
            self.assertEqual(first["mechanism_lineage_id"], "mechanism_c455219decb555dbfe27")
            self.assertFalse(first["independent_mechanism_increment"])
            self.assertEqual(first["experiment_type"], "PARAMETER")
            self.controller.validate_registered_task(task, self.root)
            result = self.ingestion.ingest_tasks([task], source="observer_candidate_bridge_v2", dry_run=True, write_evidence=False)
            self.assertEqual(result["manifest"]["errors"], [], result)
            self.assertEqual(len(result["manifest"]["ingested"]), 1, result)
            self.assertIsNone(result["manifest"]["canonical_transaction"])
            identities.append(first["experiment_id"])
        self.assertEqual(len(set(identities)), 3)

    def test_semantic_hash_mutation_still_rejected(self):
        task = self.annotate(self.setup_trial())
        task["params"]["semantic_lineage_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "program_task_parameter_mutation:semantic_lineage_sha256"):
            self.controller.validate_registered_task(task, self.root)

    def test_cost_mutation_still_rejected(self):
        task = self.annotate(self.setup_trial())
        task["params"]["fee"] = 0.0001
        result = self.ingestion.ingest_tasks([task], dry_run=True, write_evidence=False)
        self.assertEqual(result["manifest"]["errors"][0]["error"], "program_task_parameter_mutation:fee")

    def test_mismatched_declared_hash_is_not_trusted(self):
        task = self.setup_trial()
        task["params"]["semantic_lineage_sha256"] = "f" * 64
        identity = self.identity.attach_research_identity(task)
        self.assertEqual(identity["mechanism_identity_source"], "derived_legacy_descriptor")
        self.assertNotEqual(identity["mechanism_lineage_id"], "mechanism_c455219decb555dbfe27")

    def test_original_18_bytes_untouched_and_only_three_task_fields_added(self):
        for row in load(OLD / "package-manifest.json"):
            self.assertEqual(sha((OLD / "package" / row["path"]).read_bytes()), row["sha256"])
        for tid in ("throttle12", "hold6", "trend24"):
            old = load(OLD / "package" / REL / (tid + ".task.json"))
            new = load(HERE / "package" / REL / (tid + ".identity-r1.task.json"))
            new["params"].pop("semantic_lineage_sha256")
            self.assertEqual(old, new)


if __name__ == "__main__":
    start = time.monotonic()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IdentityCorrection))
    write(HERE / "test-results.json", {"tests": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "wall_seconds": round(time.monotonic()-start, 3),
        "scope": "REAL_FETCHED_FUNCTIONS_WITH_LOCAL_REGISTRY_AND_POLICY_FIXTURES",
        "functions": ["research_identity_v7.attach_research_identity", "hypothesis_execution_gate.annotate_task",
            "research_program_controller.validate_registered_task", "safe_task_ingestion.ingest_tasks"],
        "fixtures": ["local registry derived from unchanged source hashes/class AST", "selected-trial runtime state",
            "available Worker policy", "available capacity policy", "empty prior task state"],
        "live_admission": False, "remote_writes": False, "dispatched": False})
    sys.exit(not result.wasSuccessful())
