import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


STAGING = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGING / "10_scripts"))

from active_root_contract import load_active_root, sha256_file
from v8_canonical_kernel import project_pending, status, submit_command
from worker_dispatch_gate import classify_task_risk, evaluate_worker_dispatch


class CanonicalKernelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "14_ledgers").mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_batch_commit_is_idempotent_and_recoverable(self):
        tasks = self.root / "14_ledgers" / "tasks.jsonl"
        results = self.root / "14_ledgers" / "results.jsonl"
        projections = [
            (tasks, {"task_id": "t-1", "status": "running"}),
            (results, {"task_id": "t-1", "status": "success"}),
        ]
        first = submit_command(
            "test-command-1",
            "test_batch",
            projections,
            root=self.root,
        )
        second = submit_command(
            "test-command-1",
            "test_batch",
            projections,
            root=self.root,
        )
        self.assertFalse(first["idempotent"])
        self.assertTrue(second["idempotent"])
        self.assertEqual(1, len(tasks.read_text().splitlines()))
        self.assertEqual(1, len(results.read_text().splitlines()))

        task_row = json.loads(tasks.read_text().splitlines()[0])
        self.assertEqual("test-command-1", task_row["_v8_command_id"])
        self.assertEqual(first["commit_seq"], task_row["_v8_commit_seq"])

        db_path = self.root / "14_ledgers" / "v8_canonical_core.sqlite3"
        conn = sqlite3.connect(db_path)
        conn.execute("UPDATE outbox SET projected_at=NULL WHERE ordinal=0")
        conn.execute("UPDATE commands SET status='accepted', projected_at=NULL")
        conn.commit()
        conn.close()
        recovered = project_pending(root=self.root)
        self.assertEqual(1, recovered["recovered"])
        self.assertEqual(1, len(tasks.read_text().splitlines()))
        self.assertEqual(0, status(self.root)["counts"]["pending_outbox"])

    def test_same_identity_with_different_payload_is_rejected(self):
        tasks = self.root / "14_ledgers" / "tasks.jsonl"
        submit_command(
            "test-command-2",
            "test",
            [(tasks, {"task_id": "t-2", "status": "pending"})],
            root=self.root,
        )
        with self.assertRaisesRegex(ValueError, "command_identity_conflict"):
            submit_command(
                "test-command-2",
                "test",
                [(tasks, {"task_id": "t-2", "status": "running"})],
                root=self.root,
            )

    def test_projection_outside_core_ledger_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "projection_path_not_allowed"):
            submit_command(
                "test-command-3",
                "test",
                [(self.root / "03_evidence" / "bad.jsonl", {"value": 1})],
                root=self.root,
            )


class WorkerRiskGateTest(unittest.TestCase):
    def snapshots(self, intervention_status=""):
        now = datetime.now(timezone.utc).isoformat()
        worker = {
            "canonical_authoritative": True,
            "worker_version": "1.1.23.59",
            "package_hash": "p" * 64,
            "runtime_source_hash": "s" * 64,
            "runtime_instance_id": "runtime-1",
            "startup_owner": "task_scheduler_worker_host",
            "canonical_runtime_observed_at": now,
            "capabilities": ["worker_system_observability_v1123_48"],
            "current_task": "",
        }
        return {
            "latest_node_state": {"workers": {"local-01": worker}},
            "intervention": {
                "nodes": {
                    "local-01": {"status": intervention_status}
                }
            },
            "durable": {
                "status": "SUPERVISOR_PROOF_PENDING",
                "workers": {"local-01": {"blockers": []}},
            },
            "manifest": {
                "worker_version": "1.1.23.59",
                "package_hash": "p" * 64,
                "source_hash": "s" * 64,
                "capabilities": ["worker_system_observability_v1123_48"],
            },
            "topology": {
                "active_worker_nodes": ["local-01"],
                "retired_worker_nodes": ["local-02"],
            },
        }

    def test_safe_risk_is_allowed_while_live_stays_blocked(self):
        safe = evaluate_worker_dispatch(
            "local-01",
            snapshots=self.snapshots(),
            task_risk_class="OBSERVABILITY_READ_ONLY",
        )
        live = evaluate_worker_dispatch(
            "local-01",
            snapshots=self.snapshots(),
            task_risk_class="LIVE_TRADING",
        )
        unknown = evaluate_worker_dispatch(
            "local-01",
            snapshots=self.snapshots(),
            task_risk_class="UNKNOWN",
        )
        self.assertEqual("ALLOW", safe["decision"])
        self.assertIn("durable_autonomy_not_proven", safe["durable_autonomy_advisories"][0])
        self.assertEqual("DEFER_EXTERNAL_BLOCKER", live["decision"])
        self.assertEqual("DEFER_EXTERNAL_BLOCKER", unknown["decision"])

    def test_read_only_and_recovery_are_allowed_during_intervention(self):
        snapshots = self.snapshots("ADMIN_RECOVERY_REQUIRED")
        for risk_class in (
            "OBSERVABILITY_READ_ONLY",
            "RECOVERY_SAFE",
            "PACKAGE_ATTESTATION",
        ):
            result = evaluate_worker_dispatch(
                "local-01",
                snapshots=snapshots,
                task_risk_class=risk_class,
            )
            self.assertEqual("ALLOW", result["decision"])
        research = evaluate_worker_dispatch(
            "local-01",
            snapshots=snapshots,
            task_risk_class="RESEARCH_EXECUTION",
        )
        self.assertEqual("DEFER_EXTERNAL_BLOCKER", research["decision"])

    def test_observability_aliases_and_unknown_fail_closed(self):
        self.assertEqual(
            "OBSERVABILITY_READ_ONLY",
            classify_task_risk("worker_system_observability"),
        )
        self.assertEqual(
            "OBSERVABILITY_READ_ONLY",
            classify_task_risk("worker_evidence_freshness_probe"),
        )
        self.assertEqual("RECOVERY_SAFE", classify_task_risk("worker_self_update"))
        self.assertEqual("UNKNOWN", classify_task_risk("new_unreviewed_task"))


class ActiveRootContractTest(unittest.TestCase):
    def test_pointer_path_and_hash_are_both_enforced(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seed = root / "00_root_seed"
            seed.mkdir()
            active = seed / "distributed_quant_self_operating_root_v8.txt"
            active.write_text("version=V8.0\n", encoding="utf-8")
            pointer = {
                "path": str(active),
                "sha256": sha256_file(active),
                "current_root_package_version": "V8.0",
                "review_revision": "V8.0-20260820",
            }
            pointer_path = seed / "current_root_package.json"
            pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
            identity = load_active_root(root)
            self.assertEqual("V8.0", identity["version"])
            self.assertEqual(str(active.resolve()), identity["path"])
            active.write_text("version=CORRUPTED\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "active_root_sha256_mismatch"):
                load_active_root(root)


if __name__ == "__main__":
    unittest.main()
