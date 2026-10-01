"""Offline, no-model tests for the finite negative-disposition chain."""
import ast
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "10_scripts"))
import research_development_supply as supply
import research_development_material_reopen as material
import research_proposal_abstention as abstention
import research_supply_versions as versions
from research_development_supply_contract import decision, encoded, sha
from research_proposal_rejection import COMPLETION, POLICY, PROFILE

NOW = datetime(2026, 9, 29, tzinfo=timezone.utc)
VERSION = "verified_null_execution_abstention_v1"


def policy(*, finite=True, cap=0, proposals=3):
    value = {
        "schema_version": "research_development_supply_v1", "enabled": True,
        "policy_id": "finite-test-01", "not_before": "2026-09-28T00:00:00+00:00",
        "expires_at": "2026-10-01T00:00:00+00:00",
        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
        "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
        "no_automatic_economic_retry": True, "mission_source": {"path": "authority"},
        "template": {"path": "template"}, "review_consumer": "human",
        "canonical_floor": 0, "budget": {
            "max_proposals": proposals, "max_economic_executions": cap,
            "max_model_seconds": 240, "max_task_seconds": 240,
            "max_concurrent_executions": 1}}
    if finite:
        value["finite_allocation"] = {"schema_version": "research_finite_allocation_v1",
                                      "decision_id": "d1", "resource_id": "r1"}
    return value


def observed(reference, *, status="HONEST_ABSTAIN"):
    return {"status": status, "reference": dict(reference, abstention_proof={
        "contract": VERSION, "economic_evidence": False, "retry_authorized": False,
        "refund_authorized": False}), "reopen_if": ["new verified input"],
        "reason": "verified_null_contract_abstention"}


class FiniteChain(unittest.TestCase):
    def setUp(self):
        # These planning tests double canonical authority. Complete immutable
        # request authentication is tested independently and on the real Hub.
        gate=patch.object(supply,'authenticate_archival_request')
        self.authenticator=gate.start();self.addCleanup(gate.stop)
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / "11_packages/research_supply/finite-test-01/requests/001"
        self.directory.mkdir(parents=True)
        self.request = {"sequence": 1, "task": {"task_id": "finite-test-01-idea-01"}}
        self.reference = {"task_id": "finite-test-01-idea-01", "sha256": "e" * 64,
                          "economic_evidence": False}
        self.original = {"status": "EXECUTION_FAILURE", "source_reference": self.reference,
                         "reason": "real_research_contract_failed"}
        (self.directory / "decision.json").write_bytes(encoded(self.original))
        self.row = {"sequence": 1, "directory": self.directory, "request": self.request,
                    "decision": self.original}
        self.proof = {"descriptor": {"schema_version": material.CORRECTED_SCHEMA,
                                    "source_sequence": 1, "target_sequence": 2,
                                    "prior_decision": {"sha256": sha(encoded(self.original))}},
                      "prior_request": self.request, "prior_decision": self.original,
                      "context": {"descriptor_reference": {"sha256": "a" * 64},
                                  "material_fingerprint": "new"}, "projection": {}}
        self.registry = {"development_supply": {"material_reopen": {"path": "unused"}}}

    def test_planning_authenticates_before_interpreting_model(self):
        self.authenticator.side_effect=ValueError('canonical context changed')
        with self.assertRaisesRegex(ValueError,'canonical context changed'):
            self.project()

    def project(self, pol=None, result=None):
        with patch.object(supply, "canonical_request", return_value={}), patch.object(
                supply, "received_proposal", return_value=result or observed(self.reference)):
            return supply.planning_rounds(self.root, pol or policy(), [self.row])

    def test_finite_project_and_decision_then_material_eligible(self):
        rows = self.project()
        effective = rows[0]["decision"]
        self.assertEqual(effective["status"], "HONEST_ABSTAIN")
        self.assertEqual(effective["planning_disposition"]["version"], VERSION)
        self.assertEqual(effective["planning_disposition"]["original_decision_sha256"],
                         sha((self.directory / "decision.json").read_bytes()))
        self.assertIs(effective["planning_disposition"]["history_unchanged"], True)
        self.assertIs(effective["planning_disposition"]["reservation_refunded"], False)
        self.assertEqual(json.loads((self.directory / "decision.json").read_bytes()), self.original)
        choice = decision(policy(), rows, "PROGRAM_COMPLETE", NOW)
        self.assertEqual(choice["status"], "WAIT_MATERIAL_INPUT_OR_GOVERNANCE")
        with patch.object(material, "resolve", return_value=self.proof), patch.object(
                supply, "canonical_request", return_value={}), patch.object(
                supply, "received_proposal", return_value=observed(self.reference)):
            self.assertIs(material.eligible(self.root, policy(), self.registry, rows, choice, NOW), self.proof)
            supply.verify_material_predecessor(self.root, policy(), self.proof)
        self.assertEqual(json.loads((self.directory / "decision.json").read_bytes()), self.original)

    def test_hash_and_original_evidence_mismatch_fail_closed(self):
        wrong = copy.deepcopy(self.row)
        wrong["decision"] = dict(self.original, reason="rewritten")
        with patch.object(supply, "canonical_request", return_value={}):
            with self.assertRaisesRegex(ValueError, "original_decision_changed"):
                supply.planning_rounds(self.root, policy(), [wrong])
        forged = observed(dict(self.reference, sha256="f" * 64))
        with self.assertRaisesRegex(ValueError, "original_evidence_identity"):
            self.project(result=forged)
        wrong_contract = observed(self.reference)
        wrong_contract["reference"]["abstention_proof"]["contract"] = "verified_null_execution_abstention_v2"
        with self.assertRaisesRegex(ValueError, "original_evidence_identity"):
            self.project(result=wrong_contract)
        invalid = copy.deepcopy(self.proof)
        invalid["descriptor"]["prior_decision"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "original_decision_identity"):
            supply.verify_material_predecessor(self.root, policy(), invalid)

    def test_permission_and_real_failure_keep_old_semantics(self):
        no_proof = {"status": "EXECUTION_FAILURE", "reference": self.reference}
        self.assertEqual(self.project(result=no_proof)[0]["decision"], self.original)
        self.assertEqual(self.project(result=observed(self.reference), pol=policy(finite=False))[0]["decision"],
                         self.original)
        mixed = policy()
        mixed["delegated_allocation"] = {"parent_resource_allocation": {"path": "forbidden"}}
        self.assertEqual(self.project(pol=mixed)[0]["decision"], self.original)
        wrong = policy()
        wrong["finite_allocation"]["schema_version"] = "research_finite_allocation_v2"
        self.assertEqual(self.project(pol=wrong)[0]["decision"], self.original)
        self.assertEqual(decision(policy(), [self.row], "PROGRAM_COMPLETE", NOW)["status"],
                         "WAIT_SAME_CONTRACT_REPAIR")
        delegated = policy(finite=False, cap=1)
        delegated["delegated_allocation"] = {"parent_resource_allocation": {"path": "legacy"}}
        legacy_result = {"status": "PROPOSAL_REJECTED", "reference": self.reference,
                         "reason": "verified_model_format_rejection"}
        self.assertEqual(self.project(pol=delegated, result=legacy_result)[0]["decision"]["status"],
                         "PROPOSAL_REJECTED")
        with patch.object(material, "resolve", return_value=self.proof):
            with self.assertRaisesRegex(ValueError, "budget_consumed"):
                material.eligible(self.root, policy(finite=False, cap=0), self.registry,
                                  self.project(), {"status": "WAIT_MATERIAL_INPUT_OR_GOVERNANCE"}, NOW)
            with self.assertRaisesRegex(ValueError, "budget_consumed"):
                material.eligible(self.root, mixed, self.registry, self.project(),
                                  {"status": "WAIT_MATERIAL_INPUT_OR_GOVERNANCE"}, NOW)

    def test_restart_duplicate_and_budget_boundary(self):
        first = self.project()
        self.assertEqual(first, self.project())
        disposition = {k: first[0]["decision"][k] for k in
                       ("status", "reason", "reopen_if", "planning_disposition")}
        path = self.directory / "planning-abstention-disposition.json"
        supply.frozen(path, encoded(disposition))
        supply.frozen(path, encoded(disposition))
        with self.assertRaisesRegex(ValueError, "immutable_conflict"):
            supply.frozen(path, encoded(dict(disposition, reason="changed")))
        choice = {"status": "WAIT_MATERIAL_INPUT_OR_GOVERNANCE"}
        with patch.object(material, "resolve", return_value=self.proof), patch.object(
                supply, "canonical_request", return_value={}), patch.object(
                supply, "received_proposal", return_value=observed(self.reference)):
            self.assertIsNone(material.eligible(self.root, policy(), self.registry, first,
                                                {"status": "WAIT_SAME_CONTRACT_REPAIR"}, NOW))
            changed = copy.deepcopy(self.proof)
            changed["descriptor"]["target_sequence"] = 3
            with patch.object(material, "resolve", return_value=changed):
                self.assertIsNone(material.eligible(self.root, policy(), self.registry,
                                                    first, choice, NOW))
            used = copy.deepcopy(first)
            used[0]["request"]["context"] = {"material_reopen": {"material_fingerprint": "new"}}
            duplicate_proof = copy.deepcopy(self.proof)
            duplicate_proof["prior_request"] = used[0]["request"]
            with patch.object(material, "resolve", return_value=duplicate_proof):
                with self.assertRaisesRegex(ValueError, "material_already_reserved"):
                    material.eligible(self.root, policy(), self.registry, used, choice, NOW)
        self.assertEqual(decision(policy(proposals=1), first, "PROGRAM_COMPLETE", NOW)["status"],
                         "WAIT_BOUNDED_ALLOCATION_REVIEW")

    def test_received_proposal_authentication_before_projection(self):
        profile = {"contract": PROFILE, "policy": POLICY, "completion_policy": COMPLETION,
                   "completion_policy_sha256": sha(json.dumps(COMPLETION, separators=(",", ":")).encode()),
                   "route_selection_basis": "CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN"}
        worker = {"version": "1.1.23.132", "source_hash": "a" * 64,
                  "package_hash": "b" * 64, "manifest_identity_hash": "c" * 64}
        params = {"input_artifact": {"source_artifact_sha256": "d" * 64},
                  "challenge_nonce": "nonce", "research_request": "research",
                  "require_research_profile": profile, "require_research_worker_identity": worker}
        task = {"task_id": self.reference["task_id"], "params": params,
                "require_worker_version": "1.1.23.132"}
        request = {"task": task}
        inbox = self.root / "03_evidence/inbox"
        inbox.mkdir(parents=True)
        ev = {"task_id": task["task_id"], "node_id": "local-01",
              "input_artifact": params["input_artifact"], "status_ok": False}
        raw = encoded(ev)
        (inbox / "result.json").write_bytes(raw)
        index = {"evidence_type": "deepseek_harness_real_research",
                 "content_sha256": sha(raw), "stored_as": "result.json", "_v8_commit_seq": 2,
                 "producer_attestation": {"attestation_status": "VERIFIED",
                     "runtime_identity_match": True, "authenticated_scope": "node_bound",
                     "lineage": {"claim_id": "claim-1", "task_id": task["task_id"]},
                     "runtime_identity": dict(worker, worker_version=worker["version"])}}
        claim = {"claim_id": "claim-1", "_v8_commit_seq": 1}
        latest = {"claim_id": "claim-1", "status": "failed", "params": params}
        history = {"tasks": [claim, latest], "evidence_index": [index]}
        classified = dict(observed(self.reference)["reference"]["abstention_proof"],
                          reopen_if=["new verified input"])
        with patch.object(abstention, "verified_null_execution_abstention", return_value=classified):
            self.assertEqual(supply.received_proposal(self.root, request, history)["status"], "HONEST_ABSTAIN")
            for changed in ("content_sha256", "claim_id", "worker_version",
                            "task_id", "challenge_nonce"):
                bad = copy.deepcopy(history)
                if changed == "content_sha256":
                    bad["evidence_index"][0][changed] = "0" * 64
                elif changed == "claim_id":
                    bad["evidence_index"][0]["producer_attestation"]["lineage"][changed] = "other"
                elif changed == "worker_version":
                    bad["evidence_index"][0]["producer_attestation"]["runtime_identity"][changed] = "1.1.23.131"
                elif changed == "task_id":
                    bad["evidence_index"][0]["producer_attestation"]["lineage"][changed] = "other"
                else:
                    bad["tasks"][-1]["params"][changed] = "other"
                if changed == "worker_version":
                    self.assertEqual(supply.received_proposal(self.root, request, bad)["status"],
                                     "EXECUTION_FAILURE")
                else:
                    with self.assertRaises(ValueError):
                        supply.received_proposal(self.root, request, bad)

    def test_null_parent_shape_is_narrow(self):
        source = (HERE / "10_scripts/research_proposal_abstention.py").read_text()
        function = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                        and n.name == "_classify")
        body = function.body
        start = next(i for i, n in enumerate(body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "strings" for t in n.targets))
        end = next(i for i, n in enumerate(body) if isinstance(n, ast.Expr)
                   and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
                   and n.value.func.id == "_same" and
                   ast.unparse(n.value.args[0]) == "a['parsed_response']")
        block = compile(ast.Module(body=body[start:end], type_ignores=[]), "<actual-shape>", "exec")
        def valid(kind, parent, contract=None):
            model = {k: "x" for k in ("mechanism_class", "hypothesis", "directional_bias",
                                     "uncertainty", "challenge_nonce", "input_request_sha256")}
            model.update(evidence_used=[], falsifiers=[], data_limitations=["unverified"],
                         abstain=True, non_fixture_guard=True,
                         freqtrade_followup={"execution_contract": contract,
                                             "experiment_kind": kind, "parent_lineage": parent})
            try:
                exec(block, {"model": model, "_require": lambda ok: ok or
                             (_ for _ in ()).throw(ValueError("shape"))})
                return True
            except (ValueError, TypeError):
                return False
        self.assertTrue(valid("MECHANISM", None))
        self.assertTrue(valid("MECHANISM", "old-string"))
        for kind in ("REPLICATION", "MECHANISM_IMPROVEMENT", "UNKNOWN", None):
            self.assertFalse(valid(kind, None))
        for parent in (False, 0, [], {}):
            self.assertFalse(valid("MECHANISM", parent))
        self.assertFalse(valid("MECHANISM", None, {}))
        self.assertFalse(abstention.verified_null_execution_abstention({}, {}))

    def test_versioned_signing_pins_cover_classifier(self):
        self.assertEqual(versions.VERSION, "r9-material-terminal07-finite-migration-r5")
        self.assertTrue({"research_development_supply.py",
                         "research_development_material_reopen.py",
                         "research_proposal_abstention.py",
                         "research_proposal_rejection.py"} <= set(versions.CURRENT_SOURCES))
        self.assertNotIn("research_proposal_abstention.py", versions.OLD_SOURCES)
        source = (HERE / "10_scripts/research_development_finite_allocation.py").read_text()
        self.assertIn("frozenset(versions.CURRENT_SOURCES)", source)
        self.assertIn("set(pins) == historical_sources", source)
        self.assertIn("set(pins) == REQUIRED_SOURCES", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
