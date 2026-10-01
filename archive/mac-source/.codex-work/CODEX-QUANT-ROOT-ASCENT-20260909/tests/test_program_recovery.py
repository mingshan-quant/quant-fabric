import copy
import json
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "candidate"))
import research_program_recovery as recovery
from test_research_program import c, fixture, task


def evidence():
    return {"status_ok": False, "external_fetch_allowed": False,
            "backtest_command": {"command": "not_executed input_preflight_blocked",
                                 "preflight_blocked": True,
                                 "preflight_reason": "research_input_artifact_invalid"},
            "research_input_artifact": {"ok": False, "requested": True,
                                        "errors": ["The read operation timed out"]},
            "data_prepare": {"source_mode": "hub_prepared_offline_invalid",
                             "artifact_errors": ["The read operation timed out"]},
            "structured_backtest_result": {"trade_cashflow_evidence": {"valid": False, "trades": [], "transactions": []}}}


class RecoveryTests(unittest.TestCase):
    def test_exact_preexecution_failure_only(self):
        self.assertTrue(recovery.pre_execution_transport_failure(evidence()))
        changes = [("status_ok", True), ("external_fetch_allowed", True),
                   ("backtest_result_file", "economic.zip")]
        for key, value in changes:
            p = evidence()
            p[key] = value
            self.assertFalse(recovery.pre_execution_transport_failure(p))

    def test_zero_trades_is_still_an_outcome_not_retry_permission(self):
        p = evidence()
        p["structured_backtest_result"]["total_trades"] = 0
        self.assertFalse(recovery.pre_execution_transport_failure(p))

    def test_conflicting_error_or_semantic_failure_not_transient(self):
        for errors in (["artifact_manifest_hash_mismatch"], ["read operation timed out"],
                       ["The read operation timed out", "artifact_source_identity_invalid"]):
            p = evidence()
            p["data_prepare"]["artifact_errors"] = errors
            p["research_input_artifact"]["errors"] = errors
            self.assertFalse(recovery.pre_execution_transport_failure(p))

    def test_new_structured_transport_observation(self):
        p = evidence()
        p["research_input_artifact"].update(errors=["artifact_transport_retry_exhausted"],
            transport_failure={"schema_version": "research_artifact_transport_failure_v1",
                               "retryable": True, "stage": "bundle_download",
                               "error_code": "read_timeout"})
        p["data_prepare"]["artifact_errors"] = ["artifact_transport_retry_exhausted"]
        self.assertTrue(recovery.pre_execution_transport_failure(p))
        p["research_input_artifact"]["transport_failure"]["stage"] = "manifest_validation"
        self.assertFalse(recovery.pre_execution_transport_failure(p))

    def test_retry_envelope_preserves_economic_identity(self):
        task = {"task_id": "one", "task_type": "freqtrade_min_backtest", "target_node": "local-01",
                "params": {"fee": .0005, "slippage_assumption": .0005, "strategy_file_content": "frozen",
                           "timerange": "20260401-20260701", "dedup_key": "one"}}
        result = recovery.retry_task(task, 1, "a" * 64)
        self.assertEqual(task["task_id"], "one")
        self.assertEqual(result["task_id"], "one-transport-retry-1")
        self.assertEqual(recovery.economic_execution_identity(task), recovery.economic_execution_identity(result))
        for key, value in (("fee", .0004), ("strategy_file_content", "tuned"), ("timerange", "new")):
            p = copy.deepcopy(result)
            p["params"][key] = value
            self.assertNotEqual(recovery.economic_execution_identity(task), recovery.economic_execution_identity(p))

    def test_bounded_attempts_and_hash(self):
        for attempt in (-1, 0, 3, True, "1"):
            with self.assertRaises(ValueError):
                recovery.retry_task({}, attempt, "a" * 64)
        with self.assertRaises(ValueError):
            recovery.retry_task({}, 1, "not-a-hash")

    def test_fresh_observed_failure_matches_without_economic_fields(self):
        path = BASE / "research/first_attempt_pre_execution_failure.json"
        if not path.exists():
            self.skipTest("deployment specimen unavailable")
        p = json.loads(path.read_text())
        self.assertTrue(recovery.pre_execution_transport_failure(p))

    def test_retry_requires_frozen_policy_custody_cooldown_and_budget(self):
        program = fixture()
        program['transport_retry_policy'] = {'schema_version': 'pre_execution_transport_retry_v1',
                                             'max_retries_per_trial': 1, 'cooldown_seconds': 600}
        previous = task(program, 'carry', 'failed')
        now = datetime(2026, 9, 9, tzinfo=timezone.utc)
        previous['timestamp'] = (now - timedelta(seconds=700)).isoformat()
        proof = {'carry': {'sha256': 'a' * 64}}
        result = c.select_trial(program, [previous], {}, now, proof)
        self.assertEqual(result['transport_retry_attempt'], 1)
        self.assertEqual(c.select_trial(program, [previous], {}, now)['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        previous['timestamp'] = (now - timedelta(seconds=100)).isoformat()
        self.assertEqual(c.select_trial(program, [previous], {}, now, proof)['status'], 'WAIT_TRANSPORT_RETRY_COOLDOWN')
        previous['timestamp'] = (now - timedelta(seconds=700)).isoformat()
        second = copy.deepcopy(previous)
        second['task_id'] = 'carry-transport-retry-1'
        proof[second['task_id']] = {'sha256': 'b' * 64}
        self.assertEqual(c.select_trial(program, [previous, second], {}, now, proof)['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')

    def test_recovery_does_not_duplicate_active_attempt(self):
        program = fixture()
        program['transport_retry_policy'] = {'schema_version': 'pre_execution_transport_retry_v1',
                                             'max_retries_per_trial': 1, 'cooldown_seconds': 600}
        failed = task(program, 'carry', 'failed')
        failed['timestamp'] = '2026-09-08T00:00:00Z'
        active = copy.deepcopy(failed)
        active.update(task_id='carry-transport-retry-1', status='claimed')
        result = c.select_trial(program, [failed, active], {}, datetime(2026, 9, 9, tzinfo=timezone.utc), {'carry': {'sha256': 'a' * 64}})
        self.assertEqual(result['status'], 'WAIT_IN_FLIGHT')


if __name__ == "__main__":
    unittest.main()
