import copy
import unittest

import strategy_family_candidate_engine as engine


ARTIFACT = "a" * 64
CONTRACT = "b" * 64
FINGERPRINT = "c" * 64
TIMERANGE = "20250601-20260707"


def attempt(task_id, created_at, status="completed", **params):
    return {
        "task_id": task_id,
        "status": status,
        "created_at": created_at,
        "completed_at": created_at,
        "params": {
            "candidate_id": "candidate",
            "candidate_stage": "discovery",
            "strategy_file_sha256": ARTIFACT,
            "strategy_contract_sha256": CONTRACT,
            "timerange": TIMERANGE,
            **params,
        },
    }


def discovery_task(attempts):
    latest = copy.deepcopy(attempts[-1])
    latest["_attempt_rows"] = copy.deepcopy(attempts)
    latest["_attempt_count"] = len(attempts)
    return latest


def old_incomplete_evidence():
    return {
        "candidate_id": "candidate",
        "candidate_stage": "discovery",
        "strategy_artifact_sha256": ARTIFACT,
        "strategy_contract_sha256": CONTRACT,
        "timerange": TIMERANGE,
        "total_trades": 30,
        "net_pnl": 10.0,
        "profit_factor": 1.2,
        "max_drawdown": 0.02,
        "exit_reason_unknown_ratio": 0.0,
        "data_continuity_gate": {"passed": False},
    }


def completed_evidence():
    row = old_incomplete_evidence()
    row["data_continuity_gate"] = {"passed": True}
    return row


class PostContinuityRetrySemanticsTest(unittest.TestCase):
    def setUp(self):
        self.contract = {
            "candidate_id": "candidate",
            "generated_by": "strategy_family_proposer_v3",
            "loadable_contract": True,
            "artifact_sha256_actual": ARTIFACT,
            "contract_sha256_actual": CONTRACT,
            "stake_amount": 100,
            "slippage_assumption": 0.0005,
            "windows": {
                "discovery": TIMERANGE,
                "oos_validation": "20260712-20260812",
            },
            "gates": {
                "discovery": {
                    "minimum_trades": 20,
                    "minimum_profit_factor": 1.05,
                    "minimum_net_pnl": 0,
                    "minimum_slippage_stress_net": 0,
                    "maximum_drawdown": 0.15,
                    "maximum_unknown_exit_ratio": 0.05,
                }
            },
            "oos_seal": {
                "state": "SEALED_UNOBSERVED",
                "not_before": "20990101",
            },
        }
        self.pre_proof_attempts = [
            attempt("pre-1", "2026-07-14T04:00:00+00:00", status="failed"),
            attempt("pre-2", "2026-07-14T04:30:00+00:00", status="failed"),
            attempt("pre-3", "2026-07-14T05:19:00+00:00"),
        ]
        self.repair = {
            "task_id": "continuity",
            "status": "completed",
            "completed_at": "2026-07-15T14:32:10+00:00",
            "params": {
                "candidate_id": "candidate",
                "candidate_stage": "data_continuity_repair",
                "strategy_artifact_sha256": ARTIFACT,
                "strategy_contract_sha256": CONTRACT,
                "timerange": TIMERANGE,
            },
            "_attempt_count": 1,
            "_attempt_rows": [],
        }
        self.continuity = {
            "candidate_id": "candidate",
            "strategy_artifact_sha256": ARTIFACT,
            "strategy_contract_sha256": CONTRACT,
            "timerange": TIMERANGE,
            "continuity_gate_passed": True,
            "evidence_file_verified": True,
            "continuity_fingerprint": FINGERPRINT,
            "component_pass": {"ohlcv": True, "mark": True, "funding": True},
            "task_id": "continuity",
        }

    def state(self, attempts, evidence):
        tasks = {
            ("candidate", "discovery"): discovery_task(attempts),
            ("candidate", "data_continuity_repair"): self.repair,
        }
        return engine.stage_state(
            self.contract,
            tasks,
            {("candidate", "discovery"): evidence},
            [self.continuity],
        )

    def test_pre_continuity_attempts_do_not_consume_post_proof_retry(self):
        state = self.state(self.pre_proof_attempts, old_incomplete_evidence())
        self.assertEqual(state["stage"], "DISCOVERY_RETRY_READY_AFTER_CONTINUITY")
        self.assertTrue(state["dispatch_ready"])
        self.assertEqual(state["post_continuity_attempt_count"], 0)

    def test_explicit_post_continuity_attempt_waits_for_absorption(self):
        attempts = self.pre_proof_attempts + [
            attempt(
                "post-1",
                "2026-07-15T14:35:00+00:00",
                continuity_fingerprint=FINGERPRINT,
                post_continuity_rerun=True,
            )
        ]
        state = self.state(attempts, old_incomplete_evidence())
        self.assertEqual(state["stage"], "DISCOVERY_RETRY_AWAITING_EVIDENCE")
        self.assertFalse(state["dispatch_ready"])
        self.assertEqual(state["post_continuity_attempt_count"], 1)
        self.assertEqual(state["post_continuity_task_id"], "post-1")

    def test_completed_same_identity_evidence_exits_retry_wait(self):
        state = self.state(self.pre_proof_attempts, completed_evidence())
        self.assertEqual(state["stage"], "OOS_SEALED_WAIT_FOR_WINDOW")
        self.assertFalse(state["dispatch_ready"])

    def test_newer_other_identity_task_does_not_hide_current_identity(self):
        mismatched = attempt(
            "other-contract",
            "2026-07-16T00:00:00+00:00",
            strategy_contract_sha256="d" * 64,
        )
        state = self.state(
            self.pre_proof_attempts + [mismatched],
            old_incomplete_evidence(),
        )
        self.assertEqual(state["stage"], "DISCOVERY_RETRY_READY_AFTER_CONTINUITY")
        self.assertEqual(state["post_continuity_attempt_count"], 0)

    def test_newer_other_identity_evidence_does_not_hide_current_identity(self):
        current = completed_evidence()
        other = {
            **completed_evidence(),
            "strategy_contract_sha256": "d" * 64,
            "net_pnl": -100,
        }
        tasks = {
            ("candidate", "discovery"): discovery_task(self.pre_proof_attempts),
            ("candidate", "data_continuity_repair"): self.repair,
        }
        state = engine.stage_state(
            self.contract,
            tasks,
            {
                ("candidate", "discovery"): {
                    **other,
                    "_evidence_rows": [current, other],
                }
            },
            [self.continuity],
        )
        self.assertEqual(state["stage"], "OOS_SEALED_WAIT_FOR_WINDOW")

    def test_continuity_proof_is_selected_by_full_identity(self):
        other = {
            **self.continuity,
            "candidate_id": "other",
            "continuity_fingerprint": "d" * 64,
        }
        selected = engine.matching_continuity_state(
            [self.continuity, other],
            candidate_id="candidate",
            artifact_sha256=ARTIFACT,
            contract_sha256=CONTRACT,
            timerange=TIMERANGE,
        )
        self.assertEqual(selected["continuity_fingerprint"], FINGERPRINT)


if __name__ == "__main__":
    unittest.main()
