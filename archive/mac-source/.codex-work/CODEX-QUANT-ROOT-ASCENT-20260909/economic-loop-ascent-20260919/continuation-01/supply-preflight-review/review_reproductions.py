"""Concrete failure reproducers, NOT acceptance or economic observations."""
import ast
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import research_development_supply as supply
import research_development_supply_contract as contract
import research_development_publication as publication
from deterministic_hypothesis_dsl import validate_execution_contract
from test_contract import policy, proposal
import test_request_binding as fixtures

OBSERVATIONS = {}
C = Path(__file__).resolve().parent.parent


def v2_proposal():
    model = proposal()
    dsl = model["freqtrade_followup"]["execution_contract"]
    dsl["schema_version"] = "deterministic_hypothesis_dsl_v2"
    dsl["runtime_inputs"] = {"informative_pairs": [], "informative_columns": [], "sidecar_fields": [],
        "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                         "missing_value_policy": "propagate_missing_no_fill",
                         "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}}
    return model


class FollowupTransportTests(fixtures.RequestFixture):
    install_program = fixtures.ObservedBaselineTests.install_program
    def test_accepted_sub4200_response_blocks_next_request(self):
        model = v2_proposal()
        sentence = "A lagged return interaction distinguishes persistence from reversal without future observations. "
        model["hypothesis"] = (sentence * 20)[:1700]
        # Include all Worker protocol fields and full-sized digest/nonce.
        model.update(directional_bias="conditional", challenge_nonce="1" * 32,
                     input_request_sha256="2" * 64, non_fixture_guard=True,
                     evidence_used=["retained exposed archive"], data_limitations=["development only"])
        helper = C / "worker128-diagnostic/deepseek_harness_canary.py"
        definition = next(node for node in ast.parse(helper.read_bytes()).body
                          if isinstance(node, ast.FunctionDef) and node.name == "real_research_response_errors")
        namespace = {"json": json}
        exec(compile(ast.Module(body=[definition], type_ignores=[]), str(helper), "exec"), namespace)
        self.assertEqual(namespace["real_research_response_errors"](model), [])
        normalized = contract.normalize_proposal(model, prior_keys=set(), validate_dsl=validate_execution_contract)
        response_chars = len(json.dumps(model, separators=(",", ":")))
        self.assertLess(response_chars, 4200)
        dsl = normalized["execution_contract"]
        ref, evidence = self.install_program("completed-next", dsl, enabled=True)
        program = supply.load(self.root / ref["path"])
        trial = program["trials"][0]
        strategy = supply.load(self.root / trial["strategy_contract_path"])
        strategy.update(economic_mechanism=normalized["mechanism"], fresh_reason=normalized["fresh_reason"])
        strategy_ref = self.put(trial["strategy_contract_path"], strategy)
        trial["strategy_contract_sha256"] = strategy_ref["sha256"]
        rounds = [{"sequence": 1, "decision": {"status": "PROGRAM_PUBLISHED",
                    "hypothesis": normalized["hypothesis"], "execution_key": normalized["execution_key"]}}]
        context = supply.compact_context(program, {"status": "PROGRAM_COMPLETE"}, evidence, rounds, self.root)
        observations = json.loads((C / "supply-inputs/template.json").read_bytes())["model_observations"]
        p = json.loads((C / "supply-inputs/policy.json").read_bytes())
        self.assertEqual(contract.decision(self.policy, rounds, "PROGRAM_COMPLETE", datetime.now(timezone.utc))["status"],
                         "PREPARE_REQUEST")
        with self.assertRaisesRegex(ValueError, "worker_prompt_transport_budget") as error:
            contract.model_request(p, 2, context, observations)
        small = copy.deepcopy(context)
        small["previous_proposals"][0]["hypothesis"] = "Short feedback control."
        control = contract.model_request(p, 2, small, observations)
        artifact_chars = len(json.dumps(control["params"]["input_artifact"], separators=(",", ":")))
        control_chars = len(control["params"]["research_request"]) + artifact_chars
        attempted_chars = control_chars + len(normalized["hypothesis"]) - len("Short feedback control.")
        OBSERVATIONS["accepted_feedback_transport_overflow"] = {
            "response_chars": response_chars, "response_prompt_limit": 4200,
            "accepted_hypothesis_chars": len(normalized["hypothesis"]),
            "next_request_chars": attempted_chars, "limit": 6200,
            "short_feedback_control_chars": control_chars, "error": str(error.exception),
            "normalization": "PASS", "worker128_response_schema": "PASS", "next_decision": "PREPARE_REQUEST",
            "source": "Retained actual observation/template constraints, synthetic accepted model/result state"}


class PublicationDecisionRecoveryTests(fixtures.RequestFixture):
    install_program = fixtures.ObservedBaselineTests.install_program
    def test_published_then_interrupted_decision_is_misclassified_and_not_counted(self):
        model = v2_proposal()
        dsl = model["freqtrade_followup"]["execution_contract"]
        normalized = contract.normalize_proposal(model, prior_keys=set(), validate_dsl=validate_execution_contract)
        published_ref, published_evidence = self.install_program("published", dsl, enabled=True)
        registry = supply.load(self.root / supply.REGISTRY)
        old_ref = copy.deepcopy(registry["programs"][0])
        old_ref["enabled"] = False
        states = {"published": ({"status": "READY"}, {}), "old": ({"status": "PROGRAM_COMPLETE"}, {})}
        module = types.ModuleType("research_program_controller")
        module.program_runtime = lambda program, root: states[program["program_id"]]
        def response(ev):
            ev["model_response"] = {**model, "challenge_nonce": self.task["params"]["challenge_nonce"]}
        history = self.evidence(response)
        receipt = {"status": "PUBLISHED", "program": published_ref, "synthetic": True}
        def publish(*args):
            next_registry = copy.deepcopy(registry)
            next_registry["programs"] = [old_ref, published_ref]
            self.put(str(supply.REGISTRY), next_registry)
            supply.frozen(self.directory / "publication.json", contract.encoded(receipt))
            return receipt
        original_frozen = supply.frozen
        def fail_decision(path, raw):
            if path == self.directory / "decision.json":
                raise OSError("fixture_interrupt_after_successful_publication")
            return original_frozen(path, raw)
        with patch.dict(sys.modules, {"research_program_controller": module}), \
             patch.object(supply, "canonical_request", return_value=history), \
             patch.object(publication, "publish_program", side_effect=publish) as publisher:
            with patch.object(supply, "frozen", side_effect=fail_decision):
                with self.assertRaisesRegex(OSError, "fixture_interrupt"):
                    supply.observer_candidate(self.root)
            self.assertTrue((self.directory / "publication.json").exists())
            self.assertFalse((self.directory / "decision.json").exists())
            supply.observer_candidate(self.root)
            self.assertEqual(supply.load(self.root / supply.STATE)["status"], "WAIT_CURRENT_PROGRAM")
            states["published"] = ({"status": "PROGRAM_COMPLETE"}, published_evidence)
            supply.observer_candidate(self.root)
            self.assertEqual(publisher.call_count, 1, "Receipt recovery is never consulted")
        decision = supply.load(self.directory / "decision.json")
        self.assertEqual(decision["status"], "PROPOSAL_REJECTED")
        self.assertIn("duplicate_executable", decision["reason"])
        p = policy()
        p["budget"].update(max_proposals=5, max_economic_executions=4)
        rounds = [{"sequence": 1, "decision": decision}] + [
            {"sequence": i, "decision": {"status": "PROGRAM_PUBLISHED"}} for i in range(2, 5)]
        next_decision = contract.decision(p, rounds, "PROGRAM_COMPLETE", datetime.now(timezone.utc))
        self.assertEqual(next_decision["status"], "PREPARE_REQUEST")
        self.assertEqual(next_decision["sequence"], 5)
        OBSERVATIONS["publication_decision_restart_gap"] = {
            "failure_injected_at": "decision.json after publication receipt and active-pointer switch",
            "receipt_preserved": True, "completed_published_program": "synthetic observed execution",
            "recorded_decision": decision, "counted_publications": 3,
            "actual_publications_in_fixture": 4, "economic_limit": 4,
            "next_decision": next_decision, "execution_key": normalized["execution_key"],
            "caveat": "Local fake controller/publication boundary; actual observer, observed-key reader and budget functions"}


class FailedCallNoRetryTests(fixtures.RequestFixture):
    def test_execution_failure_is_settled_once_and_never_automatically_retried(self):
        def failed(ev):
            ev.update(status_ok=False, failure_reason="QF_TURN_NOT_COMPLETED", model_response=None)
            ev["usage"] = {"usage_records": 1, "output_tokens": 8192}
        history = self.evidence(failed)
        runtime = types.ModuleType("research_program_controller")
        runtime.program_runtime = lambda program, root: ({"status": "PROGRAM_COMPLETE"}, {})
        with patch.dict(sys.modules, {"research_program_controller": runtime}), \
             patch.object(supply, "canonical_request", return_value=history) as reader, \
             patch.object(publication, "publish_program") as publisher:
            supply.observer_candidate(self.root)
            before = (self.directory / "decision.json").read_bytes()
            for _ in range(10):
                supply.observer_candidate(self.root)
            self.assertEqual(reader.call_count, 1)
            self.assertFalse(publisher.called)
            self.assertEqual((self.directory / "decision.json").read_bytes(), before)
            self.assertEqual(len(supply.rounds_at(self.root, self.policy)), 1)
        decision = json.loads(before)
        state = supply.load(self.root / supply.STATE)
        self.assertEqual(decision["status"], "EXECUTION_FAILURE")
        self.assertEqual(state["status"], "WAIT_SAME_CONTRACT_REPAIR")
        self.assertEqual(decision["source_reference"]["usage"]["usage_records"], 1)
        OBSERVATIONS["failed_paid_call_no_automatic_retry"] = {
            "iterations": 11, "canonical_read_calls": 1, "publication_calls": 0,
            "requests_reserved": 1, "decision": decision["status"], "state": state["status"],
            "usage_preserved": decision["source_reference"]["usage"], "decision_unchanged": True,
            "scope": "Synthetic failure shaped like Main's report; not proof of actual model/provider cause",
            "repair2_budget_ceiling_if_no_other_consumption": {"proposals": 4, "economic_executions": 4,
                "reserved_worker_seconds": 8400, "expiry": "unchanged"}}
