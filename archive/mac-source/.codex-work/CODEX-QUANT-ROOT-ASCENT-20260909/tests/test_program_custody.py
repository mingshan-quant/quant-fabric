import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_research_program import c, fixture, task
from cashflow_fixture import cashflow_structured


class CustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.p = fixture()
        self.claim = task(self.p, "carry", "claimed")
        self.claim.update(claim_id="claim-one", _v8_commit_seq=2)
        params = self.claim["params"]
        params.update(strategy_class="Strategy",
                      require_cashflow_worker_identity={"version": "1.1.23.103", "package_hash": "p", "source_hash": "s", "manifest_identity_hash": "m"},
                      research_input_artifact={"research_identity": {"candidate_id": "synthetic"}, "artifact_id": "input", "artifact_version": "v1", "bundle_sha256": "b", "manifest_sha256": "m"},
                      execution_contract_sha256="execution", timerange="20260401-20260701")
        self.done = copy.deepcopy(self.claim)
        self.done.update(status="completed", _v8_commit_seq=4)
        self.ev = {"task_id": "carry", "node_id": "local-01", "status_ok": True, "evidence_id": "native-worker-evidence",
                   "structured_backtest_result": cashflow_structured(),
                   "research_input_artifact": {"ok": True, **params["research_input_artifact"]},
                   "deterministic_validator_metadata": {"runtime_audit_valid": True, "execution_contract_sha256": "execution"},
                   "timerange": params["timerange"], "external_fetch_allowed": False}
        self.path = self.root / "03_evidence/inbox/owned.json"
        self.path.parent.mkdir(parents=True)
        self.index = {"task_id": "carry", "evidence_type": "freqtrade_min_backtest", "stored_as": "owned.json", "kernel_commit_seq": 3,
                      "producer_attestation": {"attestation_status": "VERIFIED", "runtime_identity_match": True,
                                               "authenticated_scope": "node_bound", "conflicts": [],
                                               "lineage": {"task_id": "carry", "claim_id": "claim-one"},
                                               "runtime_identity": {"worker_version": "1.1.23.103", "package_hash": "p", "source_hash": "s", "manifest_identity_hash": "m"}}}

    def run_state(self):
        self.path.write_text(json.dumps(self.ev))
        self.index["content_sha256"] = c.file_sha(self.path)
        with patch.object(c, "canonical_program_rows", return_value=([self.claim, self.done], [self.index])):
            return c.program_runtime(self.p, self.root)

    def test_custodied_report_advances_even_if_terminal_commit_is_later(self):
        selection, evidence = self.run_state()
        self.assertEqual(selection["trial"]["trial_id"], "baseline")
        self.assertEqual(evidence["carry"]["kernel_commit_seq"], 3)
        self.assertEqual(evidence["carry"]["evidence_id"], "native-worker-evidence")
        interpretation = evidence["carry"]["development_interpretation"]
        self.assertFalse(interpretation["independent_economic_evidence"])
        self.assertFalse(interpretation["formal_acceptance"])
        self.assertEqual(interpretation["cashflow"]["totals"],
                         self.ev["structured_backtest_result"]["trade_cashflow_evidence"]["totals"])

    def test_mutation_families_fail_closed(self):
        changes = [
            (("task_id",), "other"), (("node_id",), "other"),
            (("research_input_artifact", "artifact_version"), "v2"),
            (("research_input_artifact", "bundle_sha256"), "wrong"),
            (("research_input_artifact", "research_identity"), {"candidate_id": "other"}),
            (("deterministic_validator_metadata", "runtime_audit_valid"), False),
            (("deterministic_validator_metadata", "execution_contract_sha256"), "other"),
            (("timerange",), "other"), (("external_fetch_allowed",), True),
            (("structured_backtest_result", "trade_cashflow_evidence", "strategy"), "other"),
        ]
        original = copy.deepcopy(self.ev)
        for path, value in changes:
            with self.subTest(path=path):
                self.ev = copy.deepcopy(original)
                target = self.ev
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    self.run_state()

    def test_unauthenticated_and_stale_runtime_rejected(self):
        for key, value in (("authenticated_scope", None), ("runtime_identity_match", False), ("attestation_status", "DECLARED"), ("conflicts", ["mismatch"])):
            with self.subTest(key=key):
                old = self.index["producer_attestation"][key]
                self.index["producer_attestation"][key] = value
                with self.assertRaisesRegex(ValueError, "authenticated_claim_binding"):
                    self.run_state()
                self.index["producer_attestation"][key] = old
        self.index["producer_attestation"]["runtime_identity"]["source_hash"] = "old"
        with self.assertRaisesRegex(ValueError, "worker_identity_mismatch"):
            self.run_state()

    def test_preclaim_evidence_rejected(self):
        self.index["kernel_commit_seq"] = 1
        with self.assertRaisesRegex(ValueError, "precedes_execution"):
            self.run_state()

    def test_missing_claim_rejected(self):
        self.index["producer_attestation"]["lineage"]["claim_id"] = "other"
        with self.assertRaisesRegex(ValueError, "authenticated_claim_binding"):
            self.run_state()

    def test_inbox_escape_rejected(self):
        self.index["stored_as"] = "../../other.json"
        with self.assertRaisesRegex(ValueError, "path_scope"):
            self.run_state()

    def test_replay_is_identical(self):
        self.assertEqual(self.run_state(), self.run_state())


if __name__ == "__main__":
    unittest.main()
