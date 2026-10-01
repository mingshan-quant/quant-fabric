"""Builder-side tests only; synthetic records never enter production ledgers."""
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

SOURCE = Path(os.environ.get("QF_TEST_SOURCE", Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, "/opt/quant-fabric/10_scripts")
spec = importlib.util.spec_from_file_location("candidate_controller", SOURCE / "v81_information_gain_controller.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def rows(hours=110):
    result = []
    start = 1704067200000
    for hour in range(hours):
        for index, pair in enumerate(c.PAIRS):
            for metric, values in (
                ("basis", {"basisRate": math.sin(hour * .47 + index) * .01,
                           "futuresPrice": 100 + hour * .03 + math.sin(hour + index)}),
                ("open_interest", {"sumOpenInterest": 1000 + 90 * math.cos(hour * .7 + index)}),
                ("taker_buy_sell", {"buySellRatio": 1.5 + math.sin(hour * .9 + index)}),
            ):
                result.append({"pair": pair, "metric": metric,
                               "timestamp_ms": start + hour * c.HOUR_MS, "values": values})
    return result


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dataset = self.root / "data.jsonl"
        self.ledgers = self.root / "14_ledgers"
        self.ledgers.mkdir()
        (self.ledgers / "tasks.jsonl").write_text("")
        self.patches = [patch.object(c, "DATASET", self.dataset),
                        patch.object(c, "LEDGERS", self.ledgers),
                        patch.object(c, "STATE", self.ledgers / "state.json"),
                        patch.object(c, "LATEST_REPORT", self.root / "report.json"),
                        patch.object(c, "EVENTS", self.root / "events.jsonl")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def write_rows(self, records):
        self.dataset.write_text("".join(json.dumps(row) + "\n" for row in records))

    def test_new_worker_uses_existing_authority_gate(self):
        for version in ("1.1.23.81", "1.1.23.102", "1.1.24.1"):
            gate = {"dispatch_eligible": True, "decision": "ALLOW",
                    "canonical_identity": {"worker_version": version}, "blockers": []}
            with patch.object(c, "evaluate_worker_dispatch", return_value=gate) as evaluate:
                self.assertTrue(c.worker_ready()[0])
                args = evaluate.call_args.kwargs
                self.assertEqual(args["required_version"], "1.1.23.81")
                self.assertEqual(args["task_risk_class"], "RESEARCH_EXECUTION")
                self.assertTrue(args["require_idle"])
                self.assertEqual(len(args["required_capabilities"]), 4)

    def test_authority_denial_cannot_be_overridden(self):
        for blocker in ("canonical_runtime_stale", "worker_busy", "desired_package_hash_mismatch",
                        "missing_capabilities:x", "administrator_recovery_required",
                        "untrusted_runtime_identity_conflict"):
            with patch.object(c, "evaluate_worker_dispatch", return_value={
                "dispatch_eligible": False, "decision": "DENY", "blockers": [blocker]}):
                ready, proof = c.worker_ready()
                self.assertFalse(ready)
                self.assertIn(blocker, proof["blockers"])

    def test_complete_hours_and_identical_duplicate(self):
        data = rows()
        self.write_rows(data)
        original = c.load_panel()
        self.assertEqual(len(original), 109)
        self.write_rows(data + [data[0]])
        self.assertEqual(c.load_panel(), original)
        self.assertEqual(c.DATASET_READ_DIAGNOSTICS["duplicate_rows_removed"], 1)

    def test_conflicting_duplicate_fails_closed(self):
        data = rows()
        data.append({**data[0], "values": {**data[0]["values"], "futuresPrice": 999}})
        self.write_rows(data)
        with self.assertRaisesRegex(RuntimeError, "conflicting_observation"):
            c.load_panel()

    def test_partial_hour_does_not_advance_any_asset(self):
        data = rows()
        missing = data[9 * 20 + 8]
        self.write_rows([row for row in data if row is not missing])
        panel = c.load_panel()
        timestamps = {row["timestamp_ms"] for row in panel}
        self.assertNotIn(missing["timestamp_ms"], timestamps)
        self.assertNotIn(missing["timestamp_ms"] + c.HOUR_MS, timestamps)
        self.assertIn(missing["timestamp_ms"] + 2 * c.HOUR_MS, timestamps)

    def test_absent_hour_cannot_be_compressed(self):
        data = rows()
        gap = data[9 * 20]["timestamp_ms"]
        self.write_rows([row for row in data if row["timestamp_ms"] != gap])
        panel = c.load_panel()
        self.assertNotIn(gap + c.HOUR_MS, {row["timestamp_ms"] for row in panel})

    def test_wrong_cadence_and_future_hour_fail(self):
        for delta, message in ((1, "not_utc_hour"), (100000 * c.HOUR_MS, "future_hour")):
            data = rows()
            data[0]["timestamp_ms"] += delta
            self.write_rows(data)
            with self.assertRaisesRegex(RuntimeError, message):
                c.load_panel()

    def test_invalid_timestamp_cannot_be_silently_dropped_or_rounded(self):
        for timestamp in (True, None, 'bad', 1704067200000.25):
            data = rows()
            data[0]['timestamp_ms'] = timestamp
            self.write_rows(data)
            with self.assertRaisesRegex(RuntimeError, 'invalid_timestamp_identity'):
                c.load_panel()

    def test_windows_do_not_cross_gaps_and_replay_is_stable(self):
        data = rows(250)
        gap = data[9 * 120]["timestamp_ms"]
        self.write_rows([row for row in data if row["timestamp_ms"] != gap])
        first = c.build_precommit()
        self.assertEqual(first, c.build_precommit())
        visible, escrow, metadata = first
        self.assertTrue(metadata["excluded_window_timestamps_ms"])
        for event in escrow["records"]:
            ts = event["timestamp_ms"]
            self.assertFalse(ts - c.ROLLING_WINDOW * c.HOUR_MS <= gap <= ts + max(c.HORIZONS) * c.HOUR_MS)
        self.assertNotIn("relative_returns", json.dumps(visible))
        self.assertEqual(visible["data_time_policy"], c.DATA_TIME_POLICY)

    def pending(self):
        candidate = {"task_id": "synthetic-pending", "candidate_id": "synthetic",
                     "task_params": {"sealed_input": "original"}}
        return {"phase": "HYPOTHESIS_PENDING", "task_id": candidate["task_id"],
                "pending_candidate": candidate, "pending_candidate_sha256": c.sha(candidate)}

    def test_unadmitted_proposal_replays_same_identity_after_restart(self):
        state = self.pending()
        c.write_json(c.STATE, state)
        with patch.object(c, "find_evidence", return_value=(None, "")), \
             patch.object(c, "worker_ready", return_value=(True, {})), \
             patch.object(c, "build_precommit", side_effect=AssertionError("must not rebuild")):
            first = c.refresh()
            self.dataset.write_text("new source must not mutate pending proposal")
            second = c.refresh()
        self.assertEqual(first["candidate"], second["candidate"])
        self.assertEqual(json.loads(c.STATE.read_text()), state)

    def test_admitted_claimed_and_terminal_wait_for_original_evidence(self):
        state = self.pending()
        for status in ("pending", "claimed", "running", "success", "failed"):
            (self.ledgers / "tasks.jsonl").write_text(json.dumps({"task_id": state["task_id"], "status": status}) + "\n")
            self.assertIsNone(c.pending_handoff(state)["candidate"])

    def test_pending_mutation_and_legacy_without_payload_fail_closed(self):
        state = self.pending()
        state["pending_candidate"]["task_params"]["sealed_input"] = "changed"
        self.assertEqual(c.pending_handoff(state)["status"], "PENDING_HANDOFF_IDENTITY_RECHECK_REQUIRED")
        self.assertIsNone(c.pending_handoff({"task_id": "legacy"})["candidate"])

    def test_missing_evidence_does_not_override_worker_offline(self):
        with patch.object(c, "worker_ready", return_value=(False, {"decision": "DENY"})):
            result = c.pending_handoff(self.pending())
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["status"], "WAIT_WORKER_V81_CAPABILITY")

    def test_fresh_frontier_cannot_reuse_old_ready_or_completed_operator(self):
        ids = c.operator_ids()
        state = {"phase": "ORTHOGONAL_REFORMULATION", "family_trials": [
            {"operator_id": ids[0], "task_id": "old-1"},
            {"operator_id": ids[1], "task_id": "old-2"}],
            "orthogonal_frontier": {"ready_operator_ids": ids}}
        c.write_json(c.STATE, state)
        metadata = {"sample_count_basis": {"schema_version": c.COUNT_BASIS_SCHEMA,
                    "effective_observed_counts": {name: 59 for name in ids}}}
        with patch.object(c, "worker_ready", return_value=(True, {})), \
             patch.object(c, "build_precommit", return_value=({"source_artifact_sha256": "a" * 64}, {}, metadata)):
            result = c.refresh()
        self.assertEqual(result["status"], "ORTHOGONAL_SAMPLE_WAIT")
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["state"]["orthogonal_frontier"]["remaining_operator_ids"], [ids[2]])

    def test_shared_gate_real_snapshots_preserve_all_identity_denials(self):
        from worker_dispatch_gate import evaluate_worker_dispatch
        from copy import deepcopy
        now = datetime.now(timezone.utc)
        caps = ["dsh_research"]
        base = {"latest_node_state": {"workers": {"local-01": {
            "canonical_authoritative": True, "worker_version": "1.1.23.102",
            "package_hash": "package", "runtime_source_hash": "source",
            "capabilities": caps, "startup_owner": "task_scheduler_worker_host",
            "canonical_runtime_observed_at": now.isoformat()}}},
            "manifest": {"worker_version": "1.1.23.102", "package_hash": "package",
                         "source_hash": "source", "capabilities": caps},
            "topology": {"retired_worker_nodes": ["local-02"]}}
        def evaluate(snapshot):
            return evaluate_worker_dispatch("local-01", root=self.root, snapshots=snapshot,
                    observed_at=now, required_version="1.1.23.81", require_idle=True,
                    required_capabilities=caps, task_risk_class="RESEARCH_EXECUTION",
                    task_type="deepseek_harness_blind_hypothesis")
        self.assertTrue(evaluate(base)["dispatch_eligible"])
        for key, value in (("package_hash", "wrong"), ("runtime_source_hash", "wrong"),
                           ("worker_version", "1.1.23.80"), ("canonical_authoritative", False),
                           ("startup_owner", "user_session"), ("capabilities", []),
                           ("canonical_runtime_observed_at", "2020-01-01T00:00:00Z"),
                           ("current_task", "busy")):
            snapshot = deepcopy(base)
            snapshot["latest_node_state"]["workers"]["local-01"][key] = value
            self.assertFalse(evaluate(snapshot)["dispatch_eligible"], key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
