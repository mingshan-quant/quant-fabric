"""Pure local request/evidence custody and observer replay tests."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "supply"))
import research_development_supply as supply
import research_development_supply_contract as contract
from test_contract import policy, proposal


class RequestFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="request-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = policy()
        self.policy["mission_source"] = self.put("mission.md", {"fixture": "not authority"})
        self.policy["sop_source"] = self.put("sop.md", {"fixture": "not a production SOP"})
        self.policy["template"] = self.put("template.json", {"model_observations": []})
        policyref = self.put("policy.json", self.policy)
        taskref = self.put("parent-task.json", {"params": {"parent_lineage": "fixture-parent"}})
        program = {"program_id": "old", "trials": [{"trial_id": "parent", "task_payload_path": taskref["path"],
                                                      "task_payload_sha256": taskref["sha256"]}]}
        self.old = self.put("old-program.json", program)
        self.old["enabled"] = True
        self.put(str(supply.REGISTRY), {"schema_version": "governed_research_program_registry_v1",
            "programs": [self.old], "development_supply": {**policyref, "enabled": True}})
        self.context = {"parent_lineage": "fixture-parent", "parent_trial": "parent", "parent_evidence_refs": []}
        self.task = contract.model_request(self.policy, 1, self.context, [])
        self.request = {"schema_version": contract.SCHEMA, "policy_sha256": contract.digest(self.policy),
            "sequence": 1, "task": self.task, "context": self.context, "context_sha256": contract.digest(self.context),
            "predecessor_program": self.old, "created_at": datetime.now(timezone.utc).isoformat()}
        self.directory = supply.round_root(self.root, self.policy) / "001"
        self.directory.mkdir(parents=True)
        self.save_request()

    def put(self, path, value):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        raw = contract.encoded(value)
        file.write_bytes(raw)
        return {"path": path, "sha256": contract.sha(raw)}

    def save_request(self):
        (self.directory / "request.json").write_bytes(contract.encoded(self.request))

    def evidence(self, mutate=None):
        ev = {"task_id": self.task["task_id"], "node_id": "local-01",
              "input_artifact": copy.deepcopy(self.task["params"]["input_artifact"]),
              "status_ok": True, "model_response": {**proposal(), "challenge_nonce": self.task["params"]["challenge_nonce"]},
              "model_usage_observable": True, "usage": {"usage_records": [{"input_tokens": 1, "output_tokens": 1}]}}
        if mutate:
            mutate(ev)
        ref = self.put("03_evidence/inbox/fixture.json", {"evidence": ev})
        rows = [{**copy.deepcopy(self.task), "status": "claimed", "claim_id": "claim-A", "_v8_commit_seq": 10},
                {**copy.deepcopy(self.task), "status": "completed", "claim_id": "claim-A", "_v8_commit_seq": 30}]
        index = {"task_id": self.task["task_id"], "evidence_type": "deepseek_harness_real_research",
                 "content_sha256": ref["sha256"], "stored_as": "fixture.json", "_v8_commit_seq": 20,
                 "producer_attestation": {"attestation_status": "VERIFIED", "runtime_identity_match": True,
                    "authenticated_scope": "node_bound", "conflicts": [],
                    "lineage": {"task_id": self.task["task_id"], "claim_id": "claim-A"}}}
        return {"tasks": rows, "evidence_index": [index]}


class RequestBindingTests(RequestFixture):
    def test_original_request_and_allowed_annotations_are_valid(self):
        supply.validate_request(self.task, self.root)
        value = copy.deepcopy(self.task)
        value["params"]["estimated_cpu"] = 1
        supply.validate_request(value, self.root)

    def test_mutated_nonce_input_budget_or_envelope_rejected(self):
        changes = [("challenge_nonce", "foreign"), ("timeout_seconds", 9999),
                   ("input_artifact", {}), ("research_request", "injected"), ("live_forbidden", False)]
        for key, val in changes:
            task = copy.deepcopy(self.task)
            task["params"][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                supply.validate_request(task, self.root)
        task = copy.deepcopy(self.task)
        task["target_node"] = "foreign"
        with self.assertRaises(ValueError):
            supply.validate_request(task, self.root)

    def test_unknown_extra_producer_parameter_rejected(self):
        task = copy.deepcopy(self.task)
        task["params"]["retry_budget"] = 9000
        with self.assertRaisesRegex(ValueError, "extra_params"):
            supply.validate_request(task, self.root)

    def test_resolved_request_cannot_be_admitted_again(self):
        (self.directory / "decision.json").write_bytes(contract.encoded({"status": "PROPOSAL_REJECTED"}))
        with self.assertRaisesRegex(ValueError, "already_resolved"):
            supply.validate_request(self.task, self.root)

    def test_policy_ref_or_mission_bytes_mutation_fail_closed(self):
        (self.root / "mission.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "reference_identity"):
            supply.validate_request(self.task, self.root)

    def test_references_cannot_escape_root(self):
        other = self.root / "outside"
        other.write_bytes(b"outside")
        bounded = self.root / "bounded"
        bounded.mkdir()
        (bounded / "alias").symlink_to(other)
        for path in ("../outside", "alias", str(other)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                supply.checked(bounded, {"path": path, "sha256": contract.sha(b"outside")})

    def test_request_missing_policy_binding_cannot_bypass_its_supply_identity(self):
        task = copy.deepcopy(self.task)
        del task["params"]["supply_policy_sha256"]
        task["params"]["timeout_seconds"] = 9999
        with self.assertRaises(ValueError):
            supply.validate_request(task, self.root)

    def test_removing_supply_markers_cannot_bypass_frozen_task_identity(self):
        variants = ("source_only", "source_and_policy", "all_optional_markers")
        for variant in variants:
            task = copy.deepcopy(self.task)
            task.pop("source_metric", None)
            if variant != "source_only":
                task["params"].pop("supply_policy_sha256", None)
            if variant == "all_optional_markers":
                task["params"].pop("supply_sequence", None)
                task["params"].pop("dedup_key", None)
            task["params"]["timeout_seconds"] = 9999
            # The immutable registry-backed task_id still names this exact
            # supply reservation. Removing annotations cannot declassify it.
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                supply.validate_request(task, self.root)

    def test_unrelated_non_supply_task_not_misclassified(self):
        task = {"task_id": "unrelated-fixture-task", "task_type": "unrelated-diagnostic",
                "source_metric": "unrelated", "params": {}}
        supply.validate_request(task, self.root)

    def test_frozen_request_context_mutation_is_detected(self):
        self.request["context"]["parent_lineage"] = "foreign-parent"
        self.save_request()
        with self.assertRaises(ValueError):
            supply.validate_request(self.task, self.root)

    def test_verified_bound_proposal_is_received_not_economic_evidence(self):
        result = supply.received_proposal(self.root, self.request, self.evidence())
        self.assertEqual(result["status"], "RECEIVED")
        self.assertFalse(result["reference"]["economic_evidence"])

    def test_duplicate_evidence_same_hash_stable(self):
        history = self.evidence()
        expected = supply.received_proposal(self.root, self.request, history)
        history["evidence_index"].append(copy.deepcopy(history["evidence_index"][0]))
        self.assertEqual(expected, supply.received_proposal(self.root, self.request, history))

    def test_conflicting_evidence_rejected(self):
        history = self.evidence()
        history["evidence_index"].append({**history["evidence_index"][0], "content_sha256": "f"*64})
        with self.assertRaisesRegex(ValueError, "conflicting_proposal"):
            supply.received_proposal(self.root, self.request, history)

    def test_evidence_bytes_mutation_rejected(self):
        history = self.evidence()
        (self.root / "03_evidence/inbox/fixture.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "evidence_hash"):
            supply.received_proposal(self.root, self.request, history)

    def test_evidence_path_escape_rejected(self):
        history = self.evidence()
        history["evidence_index"][0]["stored_as"] = "../fixture.json"
        with self.assertRaisesRegex(ValueError, "evidence_path"):
            supply.received_proposal(self.root, self.request, history)

    def test_auth_or_claim_or_commit_mismatch_rejected(self):
        changes = [("attestation_status", "DECLARED"), ("runtime_identity_match", False),
                   ("authenticated_scope", "anonymous"), ("conflicts", ["mismatch"])]
        for key, val in changes:
            history = self.evidence()
            history["evidence_index"][0]["producer_attestation"][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                supply.received_proposal(self.root, self.request, history)
        history = self.evidence()
        history["evidence_index"][0]["_v8_commit_seq"] = 9
        with self.assertRaises(ValueError):
            supply.received_proposal(self.root, self.request, history)

    def test_model_nonce_source_and_usage_mismatch_rejected(self):
        def bad_nonce(ev): ev["model_response"]["challenge_nonce"] = "foreign"
        def bad_source(ev): ev["input_artifact"] = {}
        def no_usage(ev): ev["usage"] = {}
        for mutate in (bad_nonce, bad_source, no_usage):
            with self.subTest(mutate=mutate.__name__), self.assertRaises(ValueError):
                supply.received_proposal(self.root, self.request, self.evidence(mutate))

    def test_failed_model_execution_settles_as_failure(self):
        def failed(ev):
            ev.update(status_ok=False, failure_reason="fixture-timeout", model_response=None)
        result = supply.received_proposal(self.root, self.request, self.evidence(failed))
        self.assertEqual(result["status"], "EXECUTION_FAILURE")
        self.assertFalse(result["reference"]["economic_evidence"])

    def test_historical_claim_cannot_satisfy_different_terminal_claim(self):
        history = self.evidence()
        history["tasks"].insert(1, {**copy.deepcopy(self.task), "status": "claimed",
                                    "claim_id": "claim-B", "_v8_commit_seq": 21})
        history["tasks"][-1]["claim_id"] = "claim-B"
        with self.assertRaisesRegex(ValueError, "claim_binding"):
            supply.received_proposal(self.root, self.request, history)

    def test_evidence_bound_to_current_claim_b_is_received(self):
        history = self.evidence()
        history["tasks"].insert(1, {**copy.deepcopy(self.task), "status": "claimed",
                                    "claim_id": "claim-B", "_v8_commit_seq": 21})
        history["tasks"][-1]["claim_id"] = "claim-B"
        index = history["evidence_index"][0]
        index["producer_attestation"]["lineage"]["claim_id"] = "claim-B"
        index["_v8_commit_seq"] = 25
        result = supply.received_proposal(self.root, self.request, history)
        self.assertEqual(result["status"], "RECEIVED")
        self.assertEqual(result["reference"]["claim_id"], "claim-B")

    def test_canonical_reader_filters_task_path_floor_and_replay(self):
        path = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        path.parent.mkdir(exist_ok=True)
        with sqlite3.connect(path) as connection:
            connection.execute("CREATE TABLE outbox (payload_json TEXT,commit_seq INTEGER,ledger_path TEXT,ordinal INTEGER)")
            for task_id, seq, ledger in ((self.task["task_id"], 10, "tasks"), (self.task["task_id"], 5, "tasks"),
                                         ("foreign", 12, "tasks"), (self.task["task_id"], 11, "evidence_index")):
                connection.execute("INSERT INTO outbox VALUES (?,?,?,0)",
                    (json.dumps({"task_id": task_id}), seq, str(self.root / f"14_ledgers/{ledger}.jsonl")))
        before = path.read_bytes()
        a = supply.canonical_request(self.root, self.task["task_id"], 9)
        b = supply.canonical_request(self.root, self.task["task_id"], 9)
        self.assertEqual(a, b)
        self.assertEqual([r["_v8_commit_seq"] for r in a["tasks"]], [10])
        self.assertEqual([r["_v8_commit_seq"] for r in a["evidence_index"]], [11])
        self.assertEqual(path.read_bytes(), before)


class ObserverTests(RequestFixture):
    def fake_runtime(self):
        module = types.ModuleType("research_program_controller")
        module.program_runtime = lambda program, root: ({"status": "PROGRAM_COMPLETE"}, {})
        return patch.dict(sys.modules, {"research_program_controller": module})

    def test_pending_request_replay_returns_same_task_no_new_reservation(self):
        history = {"tasks": [], "evidence_index": []}
        with self.fake_runtime(), patch.object(supply, "canonical_request", return_value=history):
            a = supply.observer_candidate(self.root)
            b = supply.observer_candidate(self.root)
        self.assertEqual(a, b)
        self.assertEqual(len(supply.rounds_at(self.root, self.policy)), 1)
        self.assertFalse((self.directory / "decision.json").exists())

    def test_inflight_never_proposes_duplicate(self):
        history = self.evidence()
        history["tasks"][-1]["status"] = "running"
        with self.fake_runtime(), patch.object(supply, "canonical_request", return_value=history):
            self.assertIsNone(supply.observer_candidate(self.root))
        state = json.loads((self.root / supply.STATE).read_bytes())
        self.assertEqual(state["status"], "IN_FLIGHT")

    def test_malformed_typed_proposal_is_durable_rejection_not_publication(self):
        def bad(ev): ev["model_response"]["abstain"] = "false"
        history = self.evidence(bad)
        with self.fake_runtime(), patch.object(supply, "canonical_request", return_value=history):
            self.assertIsNone(supply.observer_candidate(self.root))
        decision = json.loads((self.directory / "decision.json").read_bytes())
        self.assertEqual(decision["status"], "PROPOSAL_REJECTED")
        self.assertFalse((self.directory / "publication.json").exists())

    def test_falsifier_malformed_does_not_stall_at_publisher(self):
        def bad(ev): ev["model_response"]["falsifiers"] = [None]
        history = self.evidence(bad)
        def materializer_reject(*args):
            raise ValueError("falsifiers_required")
        with self.fake_runtime(), patch.object(supply, "canonical_request", return_value=history), \
             patch("research_development_publication.publish_program", side_effect=materializer_reject) as publish:
            supply.observer_candidate(self.root)
            self.assertFalse(publish.called, "Malformed model should settle before publication")
        self.assertEqual(json.loads((self.directory / "decision.json").read_bytes())["status"], "PROPOSAL_REJECTED")

    def test_abstain_replay_has_no_second_model_request(self):
        def abstain(ev): ev["model_response"].update(abstain=True, data_limitations=["fresh independent data"])
        history = self.evidence(abstain)
        with self.fake_runtime(), patch.object(supply, "canonical_request", return_value=history) as canonical:
            self.assertIsNone(supply.observer_candidate(self.root))
            self.assertIsNone(supply.observer_candidate(self.root))
            self.assertEqual(canonical.call_count, 1)
        self.assertEqual(len(supply.rounds_at(self.root, self.policy)), 1)
        self.assertEqual(json.loads((self.root / supply.STATE).read_bytes())["status"], "WAIT_MATERIAL_INPUT_OR_GOVERNANCE")


class ObservedBaselineTests(RequestFixture):
    """Program contracts are frozen fixtures; no historical result is queried.

    Every parent task and strategy contract binds the DSL used by that trial.
    A fake controller distinguishes actual observed trials from mere files.
    """
    def install_program(self, name, dsl, enabled=False, observed=True):
        payload = {"params": {"parent_lineage": "fixture-parent", "execution_contract": dsl}}
        payloadref = self.put(f"11_packages/{name}/task.json", payload)
        contractref = self.put(f"11_packages/{name}/contract.json", {
            "schema_version": "hypothesis_execution_contract_v1", "execution_contract": dsl})
        row = {"program_id": name, "trials": [{"trial_id": "parent", "task_payload_path": payloadref["path"],
            "task_payload_sha256": payloadref["sha256"], "strategy_contract_path": contractref["path"],
            "strategy_contract_sha256": contractref["sha256"]}]}
        ref = self.put(f"11_packages/{name}/program.json", row)
        ref["enabled"] = enabled
        proofref = self.put(f"03_evidence/{name}-fixture.json", {"synthetic": True, "not_economic_evidence": True})
        evidence = {"parent": {**proofref, "development_interpretation": {"classification": "DEVELOPMENT_REJECT"}}} if observed else {}
        return ref, evidence

    def run_with_baselines(self, candidate=None, current_dsl=None, historical_dsl=None, historical_observed=True):
        candidate = candidate or proposal()
        original_dsl = proposal()["freqtrade_followup"]["execution_contract"]
        current_dsl = current_dsl or copy.deepcopy(original_dsl)
        currentref, currentevidence = self.install_program("current-baseline", current_dsl, enabled=True)
        registry = json.loads((self.root / supply.REGISTRY).read_bytes())
        registry["programs"] = [currentref]
        evidence_by_program = {"current-baseline": currentevidence}
        if historical_dsl is not None:
            oldref, oldevidence = self.install_program("historical-baseline", historical_dsl, observed=historical_observed)
            registry["programs"].insert(0, oldref)
            evidence_by_program["historical-baseline"] = oldevidence
        self.put(str(supply.REGISTRY), registry)
        # Generate the first reservation through the actual observer, so any
        # frozen observed-key context is exercised rather than hand-invented.
        (self.directory / "request.json").unlink()
        self.directory.rmdir()
        def output(ev):
            ev["model_response"] = {**candidate, "challenge_nonce": self.task["params"]["challenge_nonce"]}
        module = types.ModuleType("research_program_controller")
        module.program_runtime = lambda program, root: ({"status": "PROGRAM_COMPLETE"}, evidence_by_program[program["program_id"]])
        with patch.dict(sys.modules, {"research_program_controller": module}), \
             patch.object(supply, "canonical_request", return_value={"tasks": [], "evidence_index": []}) as canonical, \
             patch("research_development_publication.publish_program", return_value={"status": "PUBLISHED", "fixture": True}) as publish:
            planned = supply.observer_candidate(self.root)
            self.assertIsNotNone(planned)
            self.task = planned["planned_task"]
            self.request = json.loads((self.directory / "request.json").read_bytes())
            canonical.return_value = self.evidence(output)
            supply.observer_candidate(self.root)
            calls = publish.call_count
        return json.loads((self.directory / "decision.json").read_bytes()), calls

    def test_first_round_cannot_repeat_observed_current_parent_dsl(self):
        decision, calls = self.run_with_baselines()
        self.assertEqual(calls, 0, "Empty supply-round history does not erase observed parent execution")
        self.assertEqual(decision["status"], "PROPOSAL_REJECTED")
        self.assertIn("duplicate", decision["reason"])

    def test_observed_disabled_program_dsl_still_prevents_duplicate(self):
        old = proposal()["freqtrade_followup"]["execution_contract"]
        current = copy.deepcopy(old)
        current["features"][0]["transforms"][0]["periods"] = 24
        decision, calls = self.run_with_baselines(current_dsl=current, historical_dsl=old)
        self.assertEqual(calls, 0, "Prior observed programs remain dedup memory across supply rounds")
        self.assertEqual(decision["status"], "PROPOSAL_REJECTED")

    def test_true_changed_math_not_blanket_suppressed_by_parent_failure(self):
        candidate = proposal()
        candidate["freqtrade_followup"]["execution_contract"]["features"][0]["transforms"][0]["periods"] = 24
        decision, calls = self.run_with_baselines(candidate=candidate)
        self.assertEqual(calls, 1)
        self.assertEqual(decision["status"], "PROGRAM_PUBLISHED")

    def test_unobserved_archived_dsl_is_not_an_observed_negative(self):
        old = proposal()["freqtrade_followup"]["execution_contract"]
        current = copy.deepcopy(old)
        current["features"][0]["transforms"][0]["periods"] = 24
        decision, calls = self.run_with_baselines(current_dsl=current, historical_dsl=old, historical_observed=False)
        self.assertEqual(calls, 1)
        self.assertEqual(decision["status"], "PROGRAM_PUBLISHED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
