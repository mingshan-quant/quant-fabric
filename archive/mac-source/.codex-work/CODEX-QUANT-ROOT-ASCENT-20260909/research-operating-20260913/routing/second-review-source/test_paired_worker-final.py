"""Synthetic receipt/timeout/replay attack tests; no economic or Hub writes."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "continuation-20260913/publication113/worker-v113"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "paired"))
import qf_paired_worker as W
from test_paired_calibration import bundle, pack


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.engine = self.root / "qf_paired_calibration.py"
        self.engine.write_bytes((HERE.parent / "paired/qf_paired_calibration.py").read_bytes())
        (self.root / "qf_research_cashflow.py").write_bytes(
            (HERE.parents[1] / "continuation-20260913/publication113/worker-v113/qf_research_cashflow.py").read_bytes())
        self.patch_file = patch.object(W, "__file__", str(self.root / "qf_paired_worker.py"))
        self.patch_file.start()
        self.addCleanup(self.patch_file.stop)
        self.addCleanup(self.tmp.cleanup)
        fixture = bundle()
        fixture["consumer_node"] = "local-01"
        self.raw, pins = pack(fixture)
        self.input_hash = hashlib.sha256(self.raw).hexdigest()
        h = "a" * 64
        self.task = {"task_id": "synthetic-one", "target_node": "local-01", "task_type": W.TASK_TYPE,
            "claim_id": "claim-one", "lease_token": "synthetic-lease", "worker_generation": "generation-one",
            "require_worker_version": "V1.1.23.114", "required_capabilities": [W.CAPABILITY],
            "params": {"research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
                "candidate_stage": "discovery", "independent_mechanism_increment": False,
                "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
                "research_program_id": "synthetic-program", "research_program_trial_id": "trial",
                "research_program_sha256": h, "research_semantic_sha256": pins["semantic_sha256"], "timeout_seconds": 60,
                "paired_input": {"url": "https://synthetic.invalid/api/research-artifact/qf_research_artifact_test.json",
                    "bytes": len(self.raw), "sha256": self.input_hash,
                    "pins": pins},
                "paired_execution_contract": {"schema": W.SCHEMA, "engine_sha256": W.sha(self.engine.read_bytes()),
                    "allocation_id": "synthetic-allocation", "allocation_sha256": h, "reopen_sha256": h,
                    "max_executions": 1, "max_seconds": 60, "concurrency": 1, "model_calls": 0,
                    "external_paid": 0, "automatic_retry": False},
                "require_cashflow_worker_identity": {"version": "1.1.23.114", "package_hash": h,
                    "source_hash": h, "manifest_identity_hash": h}}}
        self.identity = {"identity_proven": True, "worker_version": "1.1.23.114", "package_hash": h,
                         "runtime_source_hash": h, "manifest_identity_hash": h}
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.root / "work",
            config={"current_task": "synthetic-one"}, _runtime_instance_id="generation-one",
            _current_claim_context={k: self.task[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")},
            _local_package_identity=lambda force: self.identity,
            _research_artifact_url_allowed=lambda u: u.startswith("https://synthetic.invalid/api/research-artifact/"),
            client=SimpleNamespace(ca_file=None), upload_evidence=self.upload,
            _upload_evidence_once=self.upload)
        self.engine_calls = self.download_calls = self.upload_calls = 0
        self.upload_response = {"status": "stored", "file_id": "synthetic-evidence"}
        self.download_patch = patch.object(W, "download_atomic", self.download)
        self.download_patch.start()
        self.addCleanup(self.download_patch.stop)

    def download(self, url, destination, expected, **kwargs):
        self.download_calls += 1
        self.assertEqual(expected, self.input_hash)
        destination.write_bytes(self.raw)
        return {"ok": True, "network": "synthetic_no_network"}

    def upload(self, tid, path, kind):
        self.upload_calls += 1
        self.assertNotIn("synthetic-lease", Path(path).read_text())
        result = dict(self.upload_response)
        if result.get("status") == "stored":
            raw = Path(path).read_bytes()
            result.update(content_sha256=W.sha(raw), size_bytes=len(raw))
        return result

    def process(self, command, **kwargs):
        self.engine_calls += 1
        self.assertEqual(command[0], sys.executable)
        self.assertNotIn("PATH", kwargs["env"])
        self.assertGreater(kwargs["timeout"], 0)
        return W.process_once(command, **kwargs)

    def execute(self):
        return W.execute(self.worker, self.task, _process=self.process)

    def test_success_and_same_claim_replay(self):
        result = self.execute()
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.execute(), result)
        self.assertEqual((self.engine_calls, self.download_calls, self.upload_calls), (1, 1, 1))

    def test_partial_upload_resumes_original_only(self):
        self.upload_response = {"status": "error"}
        self.assertEqual(self.execute()["status"], "partial")
        self.upload_response = {"status": "stored", "file_id": "synthetic-evidence"}
        self.assertEqual(self.execute()["status"], "success")
        self.assertEqual((self.engine_calls, self.download_calls, self.upload_calls), (1, 1, 2))

    def test_duplicate_local_is_not_hub_receipt(self):
        self.upload_response = {"status": "skipped_duplicate", "evidence_id": "duplicate_local"}
        self.assertEqual(self.execute()["status"], "partial")
        self.assertEqual(len(list(self.root.rglob("delivery.json"))), 0)

    def test_new_claim_cannot_repeat_allocation(self):
        self.execute()
        self.task["claim_id"] = self.worker._current_claim_context["claim_id"] = "claim-two"
        self.assertEqual(self.execute()["summary"], "allocation_already_bound_to_another_execution")
        self.assertEqual(self.engine_calls, 1)

    def test_timeout_settled_no_retry(self):
        def timeout(command, **kwargs):
            self.engine_calls += 1
            error = subprocess.TimeoutExpired(command, 60)
            error.started_pid = 123
            raise error
        first = W.execute(self.worker, self.task, _process=timeout)
        self.assertEqual(first["details"]["failure_reason"], "paired_execution_timeout_no_retry")
        self.assertEqual(W.execute(self.worker, self.task, _process=timeout), first)
        self.assertEqual(self.engine_calls, 1)

    def test_original_atomic_result_recovered_without_reexecution(self):
        original = self.execute()
        for name in ("evidence.json", "delivery.json"):
            next(self.root.rglob(name)).unlink()
        recovered = self.execute()
        self.assertEqual(recovered["details"]["paired_result"], original["details"]["paired_result"])
        self.assertEqual(recovered["details"]["recovery"], "original_atomic_result_only_no_reexecution")
        self.assertEqual(self.engine_calls, 1)

    def test_crash_without_output_never_reruns(self):
        self.execute()
        for name in ("evidence.json", "delivery.json", "engine-output.json"):
            next(self.root.rglob(name)).unlink()
        self.assertIn("interrupted", self.execute()["summary"])
        self.assertEqual(self.engine_calls, 1)

    def test_invalid_contract_families(self):
        mutations = [
            lambda: self.worker._current_claim_context.update(lease_token="different"),
            lambda: setattr(self.worker, "_runtime_instance_id", "stale"),
            lambda: self.identity.update(identity_proven=False),
            lambda: self.task["params"].update(research_only=False),
            lambda: self.task["params"]["paired_input"].update(url="https://binance.invalid/live"),
            lambda: self.task["params"]["paired_execution_contract"].update(automatic_retry=True),
            lambda: self.task["params"]["paired_execution_contract"].update(model_calls=1),
            lambda: self.task["params"]["paired_execution_contract"].update(max_executions=2),
            lambda: self.task["params"]["paired_execution_contract"].update(engine_sha256="b" * 64),
            lambda: self.task["params"]["paired_input"]["pins"].update(consumer_node="local-02"),
            lambda: self.task["params"].update(research_semantic_sha256="b" * 64),
        ]
        for mutate in mutations:
            task, context, identity, generation = (copy.deepcopy(self.task), copy.deepcopy(self.worker._current_claim_context),
                copy.deepcopy(self.identity), self.worker._runtime_instance_id)
            mutate()
            self.assertEqual(self.execute()["evidence_count"], 0)
            self.task, self.worker._current_claim_context, self.identity = task, context, identity
            self.worker._runtime_instance_id = generation
        self.assertEqual((self.engine_calls, self.download_calls), (0, 0))

    def test_real_cli_synthetic_cashflows_and_replay(self):
        fixture = bundle()
        fixture["consumer_node"] = "local-01"
        self.raw, pins = pack(fixture)
        self.input_hash = hashlib.sha256(self.raw).hexdigest()
        self.task["params"]["paired_input"].update(sha256=self.input_hash, bytes=len(self.raw), pins=pins)
        self.engine.write_bytes((HERE.parent / "paired/qf_paired_calibration.py").read_bytes())
        (self.root / "qf_research_cashflow.py").write_bytes(
            (HERE.parents[1] / "continuation-20260913/publication113/worker-v113/qf_research_cashflow.py").read_bytes())
        self.task["params"]["paired_execution_contract"]["engine_sha256"] = W.sha(self.engine.read_bytes())
        result = W.execute(self.worker, self.task)
        self.assertEqual(result["status"], "success", result)
        evidence = result["details"]
        self.assertEqual(evidence["paired_result"]["result"]["schema"], "qf_paired_calibration_result_v1")
        self.assertEqual(len(evidence["paired_result"]["result"]["cases"]["base"]["events"]), 2)
        self.assertFalse(evidence["paired_result"]["result"]["native_freqtrade_export"])
        self.assertEqual(W.execute(self.worker, self.task), result)
        self.assertEqual(self.download_calls, 1)

    def test_same_allocation_new_matching_semantics_still_refused(self):
        self.execute()
        self.task["params"]["research_semantic_sha256"] = "b" * 64
        self.task["params"]["paired_input"]["pins"]["semantic_sha256"] = "b" * 64
        self.assertEqual(self.execute()["summary"], "allocation_already_bound_to_another_execution")
        self.assertEqual(self.engine_calls, 1)

    def test_output_empty_json_rejected(self):
        def broken(command, **kwargs):
            Path(command[command.index("--output") + 1]).write_bytes(b"{}")
            return SimpleNamespace(returncode=0, started_pid=123)
        result = W.execute(self.worker, self.task, _process=broken)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["details"]["status_ok"])

    def test_error_id_is_never_confirmed_receipt(self):
        self.upload_response = {"status": "error", "file_id": "stale"}
        self.assertEqual(self.execute()["status"], "partial")
        self.assertFalse(list(self.root.rglob("delivery.json")))

    def test_torn_derived_receipts_recover_preserving_original(self):
        original = self.execute()
        for name in ("evidence.json", "delivery.json"):
            path = next(self.root.rglob(name))
            path.write_bytes(b'{"torn":')
        recovered = self.execute()
        self.assertEqual(recovered["status"], "success")
        self.assertEqual(recovered["details"]["paired_result"], original["details"]["paired_result"])
        self.assertEqual(self.engine_calls, 1)
        quarantines = list(self.root.rglob("*.quarantine-*"))
        self.assertEqual(len(quarantines), 2)
        self.assertTrue(all(p.read_bytes() == b'{"torn":' for p in quarantines))

    def recovery_task(self):
        original = {k: copy.deepcopy(self.task[k]) for k in (
            "task_id", "task_type", "target_node", "params", "require_worker_version",
            "required_capabilities", "claim_id", "worker_generation")}
        task = copy.deepcopy(self.task)
        task.update(task_id="synthetic-recovery", task_type=W.RECOVERY_TYPE,
                    claim_id="recovery-claim", worker_generation="generation-two")
        task["params"] = {"original_task": original,
            "paired_recovery_program_id": "synthetic-program", "paired_recovery_program_sha256": "a" * 64,
            "require_cashflow_worker_identity": copy.deepcopy(original["params"]["require_cashflow_worker_identity"]),
            "research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
            "external_fetch_forbidden": True, "economic_execution_forbidden": True,
            "candidate_stage": "discovery", "independent_mechanism_increment": False,
            "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
            "automatic_retry": False, "max_recoveries": 1, "timeout_seconds": 180}
        self.worker.config["current_task"] = task["task_id"]
        self.worker._runtime_instance_id = task["worker_generation"]
        self.worker._current_claim_context = {k: task[k] for k in
            ("task_id", "claim_id", "lease_token", "worker_generation")}
        return task

    def test_new_generation_readonly_recovery_and_replay(self):
        original = self.execute()
        task = self.recovery_task()
        for name in ("evidence.json", "delivery.json"):
            next(self.root.rglob(name)).unlink()
        recovered = W.recover(self.worker, task)
        self.assertEqual(recovered["status"], "success", recovered)
        self.assertEqual(recovered["details"]["paired_result"], original["details"]["paired_result"])
        self.assertFalse(recovered["details"]["economic_execution_performed"])
        self.assertEqual(recovered["details"]["original_execution_binding"]["claim"]["worker_generation"], "generation-one")
        self.assertEqual(recovered["details"]["recovery_claim"]["worker_generation"], "generation-two")
        self.assertEqual(W.recover(self.worker, task), recovered)
        self.assertEqual((self.engine_calls, self.download_calls), (1, 1))

    def test_recovery_missing_or_wrong_origin_never_executes(self):
        self.execute()
        task = self.recovery_task()
        task["params"]["original_task"]["claim_id"] = "wrong"
        self.assertEqual(W.recover(self.worker, task)["status"], "failed")
        task["params"]["original_task"]["claim_id"] = "claim-one"
        next(self.root.rglob("engine-output.json")).unlink()
        self.assertEqual(W.recover(self.worker, task)["status"], "failed")
        self.assertEqual((self.engine_calls, self.download_calls), (1, 1))

    def test_copied_output_binding_is_rejected(self):
        self.execute()
        for name in ("evidence.json", "delivery.json"):
            next(self.root.rglob(name)).unlink()
        path = next(self.root.rglob("engine-output.json"))
        report = json.loads(path.read_bytes())
        report["execution_binding_sha256"] = "f" * 64
        path.write_bytes(W.canonical_bytes(report))
        result = self.execute()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.engine_calls, 1)

    def test_spawn_failure_is_charged_not_proven_execution(self):
        def no_spawn(command, **kwargs):
            raise OSError("synthetic spawn failure")
        result = W.execute(self.worker, self.task, _process=no_spawn)
        self.assertTrue(result["details"]["reservation_created"])
        self.assertFalse(result["details"]["engine_started"])
        self.assertEqual(result["details"]["metering"]["execution_attempts"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
