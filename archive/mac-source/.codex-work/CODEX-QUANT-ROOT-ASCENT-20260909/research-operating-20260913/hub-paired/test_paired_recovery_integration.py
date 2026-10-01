"""Controlled local CLI crash -> new-generation custody -> real Hub consumer.

Synthetic market, grant, authenticated transport and SQLite root only. The actual
Worker wrapper and CLI run; recovery must never run that CLI again. This is a
Builder fixture, not a claim of a real Windows restart or independent acceptance.
"""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_hub_paired import Fixture, N, gate, controller, recovery
import tempfile


class CrashBeforeWrapperReturn(BaseException):
    pass


class ControlledRecoveryIntegration(unittest.TestCase):
    def test_actual_cli_then_crash_new_generation_recovery_and_consumer(self):
        with tempfile.TemporaryDirectory(prefix="qf-controlled-recovery-") as directory:
            f = Fixture(Path(directory))
            self.addCleanup(f.db.close)
            spec = importlib.util.spec_from_file_location("controlled_paired_worker", N / "worker/qf_paired_worker.py")
            worker_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(worker_module)
            self.assertTrue(callable(getattr(worker_module, "recover", None)), "Worker recover must exist; no simulated PASS")
            f.write("10_scripts/qf_research_cashflow.py",
                    (N.parent / "continuation-20260913/publication113/worker-v113/qf_research_cashflow.py").read_bytes())
            original, original_claim = f.history("claimed")
            task = dict(original, lease_token="SYNTHETIC-NOT-A-CREDENTIAL")
            local_identity = lambda value: {"identity_proven": True, "worker_version": value["version"],
                "runtime_source_hash": value["source_hash"], "package_hash": value["package_hash"],
                "manifest_identity_hash": value["manifest_identity_hash"]}
            worker = SimpleNamespace(node_id="local-01", work_dir=f.root / "worker-custody",
                config={"current_task": task["task_id"]}, _runtime_instance_id=task["worker_generation"],
                _current_claim_context={k: task[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")},
                _local_package_identity=lambda force: local_identity(f.identity),
                _research_artifact_url_allowed=lambda url: url == task["params"]["paired_input"]["url"],
                client=SimpleNamespace(ca_file=None))
            counters = {"engine": 0, "download": 0, "upload": 0}
            def download(url, destination, expected, **kwargs):
                counters["download"] += 1
                self.assertEqual(expected, gate.sha(f.bundle))
                destination.write_bytes(f.bundle)
                return {"fixture": "NO_NETWORK"}
            def process(command, **kwargs):
                counters["engine"] += 1
                result = worker_module.process_once(command, **kwargs)
                self.assertEqual(result.returncode, 0)
                raise CrashBeforeWrapperReturn()
            def forbid_upload(*args, **kwargs):
                self.fail("Wrapper must crash before any upload")
            worker.upload_evidence = worker._upload_evidence_once = forbid_upload
            with patch.object(worker_module, "__file__", str(f.root / "10_scripts/qf_paired_worker.py")), \
                    patch.object(worker_module, "download_atomic", download):
                with self.assertRaises(CrashBeforeWrapperReturn):
                    worker_module.execute(worker, task, _process=process)
                output = next(worker.work_dir.rglob("engine-output.json"))
                original_output = output.read_bytes()
                self.assertFalse(list(worker.work_dir.rglob("evidence.json")))
                original["status"] = "expired"
                f.append("tasks.jsonl", original)
                state, _ = controller.program_runtime(f.program, f.root)
                self.assertEqual(state["status"], "RESULT_RECOVERY_READY")
                maintenance = recovery.build_recovery(f.program, original, original_claim, f.root)
                controller.validate_registered_task(maintenance, f.root)
                f.append("tasks.jsonl", dict(maintenance, status="pending"))
                receipt = dict(maintenance, status="claimed", claim_id="RECOVERY-CLAIM", worker_generation="AFTER-RESTART",
                               timestamp=f.now.isoformat())
                f.append("tasks.jsonl", receipt)
                maintenance = dict(receipt, lease_token="SYNTHETIC-NEW-LEASE")
                worker.config["current_task"] = maintenance["task_id"]
                worker._runtime_instance_id = maintenance["worker_generation"]
                worker._current_claim_context = {k: maintenance[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}
                worker._local_package_identity = lambda force: local_identity(maintenance["params"]["require_cashflow_worker_identity"])
                def upload(task_id, path, kind):
                    counters["upload"] += 1
                    self.assertEqual(task_id, maintenance["task_id"])
                    self.assertEqual(kind, gate.RECOVERY_TYPE)
                    data = Path(path).read_bytes()
                    self.assertNotIn(b"SYNTHETIC-NEW-LEASE", data)
                    ev = gate.parse(data)
                    f.receive(ev, maintenance, receipt, "controlled-recovery-receipt.json")
                    return {"status": "stored", "file_id": "SYNTHETIC-AUTHENTICATED-RECEIPT",
                            "content_sha256": gate.sha(data), "size_bytes": len(data)}
                worker.upload_evidence = worker._upload_evidence_once = upload
                with patch.object(worker_module, "process_once", side_effect=AssertionError("Recovery may not spawn")), \
                        patch.object(worker_module.subprocess, "Popen", side_effect=AssertionError("Recovery may not spawn")), \
                        patch.object(worker_module, "download_atomic", side_effect=AssertionError("Recovery may not fetch")):
                    response = worker_module.recover(worker, maintenance)
                self.assertEqual(response["status"], "success", response)
                self.assertEqual(output.read_bytes(), original_output)
                selection, refs = controller.program_runtime(f.program, f.root)
                self.assertEqual(selection["status"], "BUDGET_COMPLETE")
                self.assertEqual(selection["charged_attempts"], 1)
                self.assertEqual(refs["paired"]["task_id"], original["task_id"])
                self.assertEqual(refs["paired"]["receipt_task_id"], maintenance["task_id"])
                self.assertFalse(refs["paired"]["development_interpretation"]["formal_acceptance"])
                self.assertEqual(counters, {"engine": 1, "download": 1, "upload": 1})
                with patch.object(worker_module.subprocess, "Popen", side_effect=AssertionError("Replay may not spawn")), \
                        patch.object(worker_module, "download_atomic", side_effect=AssertionError("Replay may not fetch")):
                    replayed = worker_module.recover(worker, maintenance)
                self.assertEqual(replayed["status"], "success", replayed)
                self.assertEqual(controller.program_runtime(f.program, f.root), (selection, refs))
                self.assertEqual(counters, {"engine": 1, "download": 1, "upload": 2})


if __name__ == "__main__":
    unittest.main(verbosity=2)
