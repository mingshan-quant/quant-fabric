import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1] / "runtime/hub"
sys.path.insert(0, str(RUNTIME))
SPEC = importlib.util.spec_from_file_location("durable_scope_test", RUNTIME / "durable_worker_autonomy_monitor.py")
monitor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(monitor)


class DurableLeaseScopeTests(unittest.TestCase):
    def task(self, task_id="durable", **changes):
        row = dict(task_id=task_id, target_node="local-01", task_type="worker_lease_continuity_canary",
            task_layer="engineering_runtime_canary", dispatch_policy="durable_autonomy_cross_node_sequence",
            params={"generated_by": "durable_worker_autonomy_orchestrator"}, status="completed",
            claim_id="claim", claimed_at="2026-10-03T00:00:00+00:00",
            completed_at="2026-10-03T00:03:00+00:00", lease_renewed_at="2026-10-03T00:02:00+00:00",
            result_fence_status="lease_fence_match")
        row.update(changes)
        return row

    def proof(self, tasks, **changes):
        payload = dict(runtime_source_hashes=["source"], runtime_instance_ids=["generation"],
            runtime_pids=[1], checkpoint_count=18, status_ok=True, current_task_consistent=True)
        payload.update(changes)
        index = [{"task_id": t["task_id"], "evidence_type": "worker_lease_continuity"} for t in tasks]
        with patch.object(monitor, "read_evidence", return_value=payload):
            return monitor.lease_canary_proof("local-01", tasks, [], index, {"source_hash": "source"})

    def test_newer_transport_smoke_does_not_shadow_durable_proof(self):
        smoke = self.task("smoke", task_layer=None, dispatch_policy=None, params={},
                          completed_at="2026-10-03T01:00:00+00:00", result_fence_status=None)
        result = self.proof([self.task(), smoke])
        self.assertEqual(result["task_id"], "durable")
        self.assertIs(result["pass"], True)

    def test_newer_in_scope_failure_is_not_hidden(self):
        failed = self.task("failed", status="failed", completed_at="2026-10-03T01:00:00+00:00")
        result = self.proof([self.task(), failed])
        self.assertEqual(result["task_id"], "failed")
        self.assertIs(result["pass"], False)

    def test_only_smoke_is_not_durable_proof(self):
        self.assertIs(self.proof([self.task(params={})])["pass"], False)

    def test_wrong_source_fails(self):
        self.assertIs(self.proof([self.task()], runtime_source_hashes=["foreign"])["pass"], False)

    def test_missing_fence_still_fails(self):
        self.assertIs(self.proof([self.task(result_fence_status=None)])["pass"], False)

    def test_inconsistent_current_task_still_fails(self):
        self.assertIs(self.proof([self.task()], current_task_consistent=False)["pass"], False)

    def test_missing_renewal_still_fails(self):
        self.assertIs(self.proof([self.task(lease_renewed_at=None)])["pass"], False)

    def test_all_scope_markers_required(self):
        for field, value in (("task_layer", "other"), ("dispatch_policy", "other"), ("params", None)):
            with self.subTest(field=field):
                self.assertIs(self.proof([self.task(**{field: value})])["pass"], False)

    def test_replay_order_same_selection(self):
        first, second = self.task(), self.task("new", completed_at="2026-10-03T01:00:00+00:00")
        self.assertEqual(self.proof([first, second]), self.proof([second, first]))

    def test_generation_and_pid_ambiguity_fail(self):
        self.assertIs(self.proof([self.task()], runtime_instance_ids=["a", "b"])["pass"], False)
        self.assertIs(self.proof([self.task()], runtime_pids=[1, 2])["pass"], False)


if __name__ == "__main__":
    unittest.main()
