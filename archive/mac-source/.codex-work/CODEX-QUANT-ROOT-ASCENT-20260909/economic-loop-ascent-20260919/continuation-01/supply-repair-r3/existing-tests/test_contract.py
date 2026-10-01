"""Decision, finite budgets and executable-identity adversarial tests."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "supply"))
sys.path.insert(0, str(HERE.parent / "source/10_scripts"))
import research_development_supply_contract as contract
from deterministic_hypothesis_dsl import validate_execution_contract


def policy(now=None):
    now = now or datetime.now(timezone.utc)
    return {
        "schema_version": contract.SCHEMA, "enabled": True, "policy_id": "offline-fixture",
        "not_before": (now-timedelta(hours=1)).isoformat(), "expires_at": (now+timedelta(hours=1)).isoformat(),
        "sample_class": contract.SAMPLE, "research_only": True, "no_real_funds": True,
        "no_automatic_promotion": True, "no_automatic_economic_retry": True,
        "budget": {"max_proposals": 3, "max_economic_executions": 2,
                   "max_model_seconds": 120, "max_task_seconds": 600, "max_concurrent_executions": 1},
        "mission_source": {"path": "mission.md", "sha256": "1"*64},
        "sop_source": {"path": "sop.md", "sha256": "2"*64},
        "template": {"path": "template.json", "sha256": "3"*64},
        "review_consumer": "fixture-only-no-dispatch", "asset": "BTC/USDT:USDT",
        "worker_version": "fixture-0", "canonical_floor": 0,
    }


def proposal():
    return {
        "abstain": False, "mechanism_class": "fixture-only", "hypothesis": "Not an economic experiment.",
        "uncertainty": "SYNTHETIC_INPUT", "falsifiers": ["No claim about economic profitability."],
        "freqtrade_followup": {
            "experiment_kind": "MECHANISM", "fresh_reason": "Synthetic plumbing test, no admission permitted.",
            "information_source": "synthetic OHLCV", "mechanism_relation": "fixture",
            "execution_contract": {
                "schema_version": "deterministic_hypothesis_dsl_v1", "research_only": True,
                "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
                "timeframe": "1h", "startup_candle_count": 240, "can_short": True, "runtime_inputs": {},
                "features": [
                    {"name": "price", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
                     "transforms": [{"op": "pct_change", "periods": 12}]},
                    {"name": "prior_volume", "source": {"kind": "candle", "column": "volume", "lag_buckets": 1},
                     "transforms": [{"op": "rolling_mean", "window": 12, "min_periods": 12}]},
                ],
                "signals": {"enter_long": {"op": "all", "args": [
                    {"op": "gt", "feature": "price", "value": 0.01},
                    {"op": "gt", "feature": "prior_volume", "value": 5}]},
                    "exit_long": {"op": "lt", "feature": "price", "value": 0},
                    "enter_short": None, "exit_short": None},
                "risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.05}},
            },
        },
    }


def normalized(value=None, keys=()):
    return contract.normalize_proposal(value if value is not None else proposal(),
                                       prior_keys=set(keys), validate_dsl=validate_execution_contract)


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.policy = policy(self.now)

    def decide(self, rounds, status="PROGRAM_COMPLETE"):
        return contract.decision(self.policy, rounds, status, self.now)

    def test_ongoing_program_prevents_model_supply(self):
        for state in ("READY", "CLAIMED", "RUNNING", "WAIT_INPUT", "UNKNOWN"):
            with self.subTest(state=state):
                self.assertEqual(self.decide([], state)["status"], "WAIT_CURRENT_PROGRAM")

    def test_first_request_and_replay_use_same_reservation(self):
        self.assertEqual(self.decide([]), {"status": "PREPARE_REQUEST", "sequence": 1})
        self.assertEqual(self.decide([{"sequence": 1}]), {"status": "RECONCILE_REQUEST", "sequence": 1})
        ctx = {"parent_lineage": "synthetic", "parent_evidence_refs": []}
        a = contract.model_request(self.policy, 1, ctx, [])
        b = contract.model_request(self.policy, 1, copy.deepcopy(ctx), [])
        self.assertEqual(a, b)
        self.assertNotEqual(a["params"]["challenge_nonce"],
                            contract.model_request(self.policy, 2, ctx, [])["params"]["challenge_nonce"])
        self.assertTrue(a["params"]["trading_forbidden"])

    def test_model_request_survives_actual_frozen_context_key_order(self):
        context = {"predecessor_program": "fixture", "parent_trial": "trial", "parent_lineage": "lineage",
                   "development_results": [{"trial": "trial", "classification": "DEVELOPMENT_REJECT"}],
                   "previous_proposals": [], "no_protected_outcomes": True}
        frozen_context = json.loads(contract.encoded(context))
        before = contract.model_request(self.policy, 1, context, [])
        after = contract.model_request(self.policy, 1, frozen_context, [])
        self.assertEqual(before["params"]["challenge_nonce"], after["params"]["challenge_nonce"])
        self.assertEqual(before, after, "Frozen JSON key ordering must not invalidate a genuine request")

    def test_rejected_proposals_consume_budget_no_refund(self):
        rows = [{"sequence": i+1, "decision": {"status": "PROPOSAL_REJECTED"}} for i in range(3)]
        result = self.decide(rows)
        self.assertEqual(result["status"], "WAIT_BOUNDED_ALLOCATION_REVIEW")
        self.assertTrue(result["no_refund_or_automatic_budget_refill"])

    def test_economic_publication_budget_no_automatic_replenishment(self):
        rows = [{"sequence": i+1, "decision": {"status": "PROGRAM_PUBLISHED"}} for i in range(2)]
        self.assertEqual(self.decide(rows)["status"], "WAIT_BOUNDED_ALLOCATION_REVIEW")

    def test_abstain_and_execution_failure_have_consumer(self):
        row = {"sequence": 1, "decision": {"status": "HONEST_ABSTAIN", "reopen_if": ["new input"]}}
        result = self.decide([row])
        self.assertEqual(result["status"], "WAIT_MATERIAL_INPUT_OR_GOVERNANCE")
        self.assertEqual(result["next_consumer"], self.policy["review_consumer"])
        row["decision"] = {"status": "EXECUTION_FAILURE"}
        self.assertEqual(self.decide([row])["status"], "WAIT_SAME_CONTRACT_REPAIR")

    def test_round_gaps_and_duplicate_sequence_fail_closed(self):
        for seqs in ([2], [1, 1], [1, 3]):
            rows = [{"sequence": i, "decision": {"status": "PROPOSAL_REJECTED"}} for i in seqs]
            with self.subTest(seqs=seqs), self.assertRaises(ValueError):
                self.decide(rows)

    def test_budget_and_scope_malformed_values_rejected(self):
        original = copy.deepcopy(self.policy)
        for field in ("max_proposals", "max_economic_executions", "max_model_seconds", "max_task_seconds"):
            for value in (True, False, -1, 0, 999999, "1", None, 1.5):
                self.policy = copy.deepcopy(original)
                self.policy["budget"][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.decide([])
        for field in ("research_only", "no_real_funds", "no_automatic_promotion", "no_automatic_economic_retry"):
            self.policy = copy.deepcopy(original)
            self.policy[field] = 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.decide([])

    def test_expired_policy_never_reserves(self):
        self.policy["expires_at"] = self.now.isoformat()
        with self.assertRaisesRegex(ValueError, "outside_window"):
            self.decide([])

    def test_concurrency_slot_is_strict_integer_one(self):
        for value in (True, False, "1", 1.0, 0, 2, None):
            self.policy["budget"]["max_concurrent_executions"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.decide([])

    def test_prompt_overflow_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "transport_budget"):
            contract.model_request(self.policy, 1, {}, ["x"*7000])

    def test_unknown_decision_cannot_create_new_reservation(self):
        with self.assertRaises(ValueError):
            self.decide([{"sequence": 1, "decision": {"status": "CORRUPTED_UNKNOWN_STATUS"}}])


class ProposalTests(unittest.TestCase):
    def test_well_formed_proposal_never_claims_independent_evidence(self):
        p = normalized()
        self.assertFalse(p["independent_mechanism_increment"])
        self.assertEqual(p["sample_class"], contract.SAMPLE)

    def test_malformed_model_rejected_without_code_execution(self):
        bad = [None, [], "__import__('os')", 1, {}, {"abstain": "false"}, {"abstain": 0},
               {"abstain": True}, {"abstain": True, "data_limitations": [None]}]
        for value in bad:
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                contract.normalize_proposal(value, prior_keys=set(), validate_dsl=validate_execution_contract)

    def test_dsl_noncausal_or_missing_source_fails(self):
        for lag in (0, -1, None, True):
            p = proposal()
            p["freqtrade_followup"]["execution_contract"]["features"][0]["source"]["lag_buckets"] = lag
            with self.subTest(lag=lag), self.assertRaises(ValueError):
                normalized(p)

    def test_unknown_followup_and_unbound_replication_fail(self):
        p = proposal()
        p["freqtrade_followup"]["python_code"] = "must never execute"
        with self.assertRaisesRegex(ValueError, "unknown_followup"):
            normalized(p)
        p = proposal()
        p["freqtrade_followup"]["experiment_kind"] = "REPLICATION"
        with self.assertRaisesRegex(ValueError, "parent_lineage"):
            normalized(p)

    def test_name_only_changes_cannot_escape_dedup(self):
        key = normalized()["execution_key"]
        generator = random.Random(703)
        for i in range(30):
            names = {"price": "feature_"+str(generator.randrange(10**9)),
                     "prior_volume": "feature_"+str(generator.randrange(10**9))}
            def rename(value):
                if isinstance(value, list):
                    return [rename(v) for v in value]
                if isinstance(value, dict):
                    return {k: names.get(v, v) if k in {"name", "feature"} and isinstance(v, str)
                            else rename(v) for k,v in value.items()}
                return value
            p = rename(proposal())
            p["mechanism_class"] = "renamed_"+str(i)
            p["hypothesis"] = "Renamed fixture only"
            with self.subTest(i=i), self.assertRaisesRegex(ValueError, "duplicate_executable"):
                normalized(p, [key])

    def test_changed_math_is_not_false_positive_dedup(self):
        key = normalized()["execution_key"]
        p = proposal()
        p["freqtrade_followup"]["execution_contract"]["features"][0]["transforms"][0]["periods"] = 24
        self.assertNotEqual(normalized(p, [key])["execution_key"], key)

    def test_label_annotations_do_not_escape_dedup(self):
        key = normalized()["execution_key"]
        p = proposal()
        p["freqtrade_followup"]["execution_contract"]["features"][0]["description"] = "different label"
        with self.assertRaisesRegex(ValueError, "duplicate_executable"):
            normalized(p, [key])

    def test_independent_feature_order_does_not_escape_dedup(self):
        key = normalized()["execution_key"]
        p = proposal()
        p["freqtrade_followup"]["execution_contract"]["features"].reverse()
        # Both features read independent candle columns. Only declaration order
        # changed; all signal references, arithmetic and cost semantics are equal.
        validate_execution_contract(p["freqtrade_followup"]["execution_contract"])
        with self.assertRaisesRegex(ValueError, "duplicate_executable"):
            normalized(p, [key])

    def test_commutative_all_order_does_not_escape_dedup(self):
        key = normalized()["execution_key"]
        p = proposal()
        p["freqtrade_followup"]["execution_contract"]["signals"]["enter_long"]["args"].reverse()
        with self.assertRaisesRegex(ValueError, "duplicate_executable"):
            normalized(p, [key])

    def test_equivalent_integer_float_threshold_does_not_escape_dedup(self):
        key = normalized()["execution_key"]
        p = proposal()
        p["freqtrade_followup"]["execution_contract"]["signals"]["enter_long"]["args"][1]["value"] = 5.0
        p["freqtrade_followup"]["execution_contract"]["signals"]["exit_long"]["value"] = 0.0
        with self.assertRaisesRegex(ValueError, "duplicate_executable"):
            normalized(p, [key])

    def test_invalid_falsifiers_rejected_at_model_boundary(self):
        for falsifiers in ([None], [""], ["  "], [{}], [True]):
            p = proposal()
            p["falsifiers"] = falsifiers
            with self.subTest(falsifiers=falsifiers), self.assertRaises(ValueError):
                normalized(p)

    def test_dependent_feature_renames_and_permitted_order_are_equivalent(self):
        value = proposal()
        dsl = value["freqtrade_followup"]["execution_contract"]
        dsl["features"].append({"name": "product", "source": {"kind": "feature", "feature": "price"},
                                "transforms": [{"op": "multiply", "feature": "prior_volume"}]})
        dsl["signals"]["enter_long"] = {"op": "gt", "feature": "product", "value": 1}
        key = normalized(value)["execution_key"]
        changed = copy.deepcopy(value)
        c = changed["freqtrade_followup"]["execution_contract"]
        c["features"][:2] = list(reversed(c["features"][:2]))
        c["features"][-1]["name"] = "renamed_product"
        c["signals"]["enter_long"]["feature"] = "renamed_product"
        with self.assertRaisesRegex(ValueError, "duplicate_executable"):
            normalized(changed, [key])


if __name__ == "__main__":
    unittest.main(verbosity=2)
