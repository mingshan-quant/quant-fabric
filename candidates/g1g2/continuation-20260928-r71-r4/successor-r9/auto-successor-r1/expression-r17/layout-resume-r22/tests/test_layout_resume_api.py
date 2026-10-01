"""Isolated adapter tests. Qualification is mocked, never signed or published."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from test_layout_semantics import contract, layout, dsl

BASE = Path(__file__).resolve().parents[1]
SCRIPTS = BASE / "candidate/10_scripts"


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(encoded(value))


class TempRoot:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="layout-resume-sidecar-")
        self.root = Path(self.temp.name).resolve()
        self.policy = {"policy_id": "sidecar-layout", "canonical_floor": 0,
                       "expires_at": "2099-01-01T00:00:00+00:00",
                       "budget": {"max_proposals": 2, "max_economic_executions": 1}}
        self.policy_ref = self.put("09_configs/policy.json", self.policy)
        self.directory = self.root / "11_packages/research_supply/sidecar-layout/requests/002"
        self.request = {"schema_version": "research_development_supply_v1", "sequence": 2,
                        "policy_sha256": digest(self.policy), "context": {}, "context_sha256": digest({}),
                        "task": {"task_id": "sidecar-layout-idea-02", "params": {"challenge_nonce": "n"}},
                        "budget_reservation": "counts_even_if_never_executed"}
        self.request_ref = self.put(self.rel(self.directory / "request.json"), self.request, indent=True)
        self.source_ref = self.put("03_evidence/inbox/original.json", {"task_id": self.request["task"]["task_id"]})
        self.evidence_identity = dict(self.source_ref, task_id=self.request["task"]["task_id"],
                                      claim_id="claim-02", commit_seq=5, economic_evidence=False,
                                      usage={"usage_records": [{"model_requests": 1}]})
        self.received = {"status": "RECEIVED", "reference": self.evidence_identity,
                         "model": {"challenge_nonce": "n", "hypothesis": "original hypothesis",
                                   "freqtrade_followup": {"execution_contract": contract()}}}
        self.old_decision = {"status": "PROPOSAL_REJECTED", "reason": "features[2].feature_not_prior:mean",
                             "source_reference": copy.deepcopy(self.evidence_identity)}
        self.decision_ref = self.put(self.rel(self.directory / "decision.json"), self.old_decision)
        self.descriptor = {"schema_version": "proposal_layout_resume_v1", "policy": self.policy_ref,
                           "request": self.request_ref, "original_decision": self.decision_ref,
                           "source": self.source_ref, "raw_contract_sha256": digest(contract()),
                           "derived_contract_sha256": layout.derive(contract())[1]["derived_contract_sha256"],
                           "algorithm": "proposal_feature_layout_derivation_v1",
                           "expires_at": "2099-01-01T00:00:00+00:00"}
        self.pointer = {"enabled": True, **self.policy_ref}
        self.registry = {"development_supply": self.pointer, "programs": []}
        self.rows = [{"sequence": 2, "request": self.request, "directory": self.directory,
                      "decision": self.old_decision}]
        self.migration = types.ModuleType("research_supply_migration")
        self.migration.resolve = Mock(return_value=None)
        self.migration.reference = Mock(side_effect=self.reference)
        self.supply = types.ModuleType("research_development_supply")
        self.supply.REGISTRY = Path("09_configs/research_programs_v1.json")
        self.supply.load = lambda path: json.loads(Path(path).read_bytes())
        self.supply.checked = lambda root, ref: self.checked(ref)
        self.supply.frozen = self.frozen
        self.supply.canonical_request = Mock(return_value={"tasks": [], "evidence_index": []})
        self.supply.authenticate_archival_request = Mock()
        self.supply.received_proposal = Mock(side_effect=lambda *args: copy.deepcopy(self.received))
        self.supply.validate_request = Mock()
        self.supply.round_root = lambda root, policy: self.directory.parent
        self.supply.sha = sha; self.supply.digest = digest; self.supply.encoded = encoded
        self.flush_registry()

    def rel(self, path):
        return str(path.relative_to(self.root))

    def put(self, relative, value, indent=False):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(value, indent=2).encode() if indent else encoded(value))
        return {"path": relative, "sha256": sha(path.read_bytes())}

    def checked(self, ref):
        path = (self.root / ref["path"]).resolve(strict=True)
        path.relative_to(self.root)
        if sha(path.read_bytes()) != ref["sha256"]:
            raise ValueError("sidecar_reference_identity")
        return path

    def reference(self, root, ref):
        return json.loads(self.checked(ref).read_bytes())

    def frozen(self, path, raw):
        path = Path(path)
        path.relative_to(self.root)
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError("sidecar_immutable_conflict")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def snapshot(self):
        return {self.rel(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def flush_registry(self):
        self.put("09_configs/research_programs_v1.json", self.registry)

    def opt_in(self):
        ref = self.put("09_configs/layout-resume.json", self.descriptor)
        self.pointer["proposal_layout_resume"] = ref
        self.migration.resolve.return_value = {"proposal_layout_resume": ref, "policy": self.policy_ref}
        self.descriptor["effects"] = {"original_requests_and_decisions_unchanged": True,
            "old_proposal_debits_retained": True, "new_model_calls": 0, "new_allocation": False,
            "refund": False, "economic_retry": False, "permitted_change": "FEATURE_DECLARATION_ORDER_ONLY"}
        ref = self.put("09_configs/layout-resume.json", self.descriptor)
        self.pointer["proposal_layout_resume"] = ref
        self.migration.resolve.return_value["proposal_layout_resume"] = ref
        self.flush_registry()
        return ref


class AdapterTests(unittest.TestCase):
    def setUp(self):
        path = SCRIPTS / "research_proposal_layout_resume.py"
        if not path.is_file():
            self.skipTest("upcoming adapter API absent; planned assertion is not acceptance")
        self.f = TempRoot()
        self.addCleanup(self.f.temp.cleanup)
        contract_module = types.ModuleType("research_development_supply_contract")
        contract_module.encoded = encoded; contract_module.sha = sha; contract_module.digest = digest
        contract_module.timestamp = lambda v: __import__("datetime").datetime.fromisoformat(v.replace("Z", "+00:00"))
        derivation = types.ModuleType("research_proposal_layout_derivation")
        derivation.derive = layout.derive; derivation.digest = layout.digest; derivation.SCHEMA = layout.SCHEMA
        modules = {"research_supply_migration": self.f.migration, "research_development_supply": self.f.supply,
                   "research_development_supply_contract": contract_module,
                   "research_proposal_layout_derivation": derivation}
        modules["deterministic_hypothesis_dsl"] = dsl
        self.f.old_decision["reason"] = "feature_deviation.transform_0.feature_not_prior:mean"
        self.f.decision_ref = self.f.put(self.f.decision_ref["path"], self.f.old_decision)
        self.f.descriptor["original_decision"] = self.f.decision_ref
        self.f.received["reference"]["path"] = str(self.f.root / self.f.source_ref["path"])
        self.modules_patch = patch.dict(sys.modules, modules)
        self.modules_patch.start(); self.addCleanup(self.modules_patch.stop)
        spec = importlib.util.spec_from_file_location("sidecar_resume", path)
        self.adapter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.adapter)

    def project(self, prepare=False):
        return self.adapter.project_rounds(self.f.root, self.f.policy, self.f.rows, prepare=prepare)

    def test_opt_in_absent_always_untouched_no_files(self):
        before = self.f.snapshot(); original = copy.deepcopy(self.f.rows)
        for prepare in (False, True):
            self.assertEqual(self.project(prepare), original)
            self.assertEqual(self.f.snapshot(), before)

    def test_default_readonly_does_not_create_qualified_proxy(self):
        self.f.opt_in(); before = self.f.snapshot()
        self.assertEqual(self.project(), self.f.rows)
        self.assertEqual(self.f.snapshot(), before)

    def test_model_nonproxy_returns_original_without_writes(self):
        before = self.f.snapshot()
        out = self.adapter.model_for_round(self.f.root, self.f.policy, self.f.request,
                                           self.f.received, self.f.directory)
        self.assertEqual(out, self.f.received)
        self.assertEqual(self.f.snapshot(), before)

    def test_unqualified_pointer_cannot_create_proxy(self):
        self.f.opt_in(); self.f.migration.resolve.return_value = None
        before = self.f.snapshot()
        with self.assertRaises(ValueError):
            self.project(True)
        self.assertEqual(self.f.snapshot(), before)

    def test_mismatched_qualified_pointer_rejected(self):
        self.f.opt_in()
        self.f.migration.resolve.return_value["proposal_layout_resume"] = {"path": "other", "sha256": "0" * 64}
        before = self.f.snapshot()
        with self.assertRaises(ValueError):
            self.project(True)
        self.assertEqual(self.f.snapshot(), before)

    def test_source_annotations_never_opt_in_authority(self):
        self.f.received["reference"]["proposal_layout_resume"] = self.f.descriptor
        self.f.received["model"]["proposal_layout_resume"] = self.f.descriptor
        before = self.f.snapshot()
        self.assertEqual(self.project(True), self.f.rows)
        self.assertEqual(self.f.snapshot(), before)

    def test_prepare_same_bytes_sequence_and_reprojection_decision_retained(self):
        ref = self.f.opt_in()
        original = self.f.snapshot()
        rows = self.project(True)
        proxy = self.f.directory / "corrections/layout-v1" / ref["sha256"]
        self.assertEqual(len(rows), len(self.f.rows))
        self.assertEqual(rows[0]["sequence"], 2)
        self.assertEqual(rows[0]["directory"], proxy)
        self.assertEqual((proxy / "request.json").read_bytes(), (self.f.directory / "request.json").read_bytes())
        for name, raw in original.items():
            self.assertEqual((self.f.root / name).read_bytes(), raw)
        decision = {"status": "PROGRAM_PUBLISHED", "program": {"path": "already-published"}}
        self.f.put(self.f.rel(proxy / "decision.json"), decision)
        self.f.put(self.f.rel(proxy / "publication.json"), {"program": "already-published"})
        before = self.f.snapshot()
        for prepare in (False, True, False):
            replay = self.project(prepare)
            self.assertEqual(replay[0]["decision"], decision)
            self.assertEqual(self.f.snapshot(), before)

    def test_proxy_model_only_whole_declarations_and_trace_reference(self):
        self.f.opt_in()
        proxy = self.project(True)[0]["directory"]
        saved = copy.deepcopy(self.f.received)
        out = self.adapter.model_for_round(self.f.root, self.f.policy, self.f.request, self.f.received, proxy)
        self.assertEqual(self.f.received, saved)
        expected = copy.deepcopy(saved)
        expected["model"]["freqtrade_followup"]["execution_contract"] = layout.derive(contract())[0]
        expected["reference"]["layout_derivation"] = {"path": self.f.rel(proxy / "derivation.json"),
                                                    "sha256": sha((proxy / "derivation.json").read_bytes())}
        self.assertEqual(out, expected)

    def expired_proxy_fixture(self):
        self.f.policy["expires_at"] = "2000-01-01T00:00:00+00:00"
        self.f.policy_ref = self.f.put(self.f.policy_ref["path"], self.f.policy)
        self.f.pointer.update(self.f.policy_ref)
        self.f.request["policy_sha256"] = digest(self.f.policy)
        self.f.request_ref = self.f.put(self.f.request_ref["path"], self.f.request, indent=True)
        self.f.descriptor.update(policy=self.f.policy_ref, request=self.f.request_ref,
                                 expires_at=self.f.policy["expires_at"])
        ref = self.f.opt_in()
        request, old, received, derived, receipt, original = self.adapter.authenticated(self.f.root, self.f.policy, self.f.descriptor)
        proxy = original / "corrections/layout-v1" / ref["sha256"]
        self.f.put(self.f.rel(proxy / "derivation.json"), self.adapter.trace(ref, self.f.descriptor, request, received, receipt))
        proxy.joinpath("request.json").write_bytes((original / "request.json").read_bytes())
        return proxy

    def test_expired_unpublished_proxy_must_not_replay(self):
        self.expired_proxy_fixture()
        before = self.f.snapshot()
        with self.assertRaisesRegex(ValueError, "expired"):
            self.project(True)
        self.assertEqual(self.f.snapshot(), before)

    def test_expired_uncommitted_intent_rejected(self):
        proxy = self.expired_proxy_fixture()
        self.f.put(self.f.rel(proxy / "publication-intent.json"), {"pending": True})
        self.f.supply.visible_publication_for_recovery = Mock(return_value=False)
        self.assert_rejected_without_writes("original_allocation_expired")
        self.f.supply.visible_publication_for_recovery.assert_called_once_with(self.f.root, proxy, self.f.request)

    def test_expired_proven_visible_intent_can_recover_without_writes(self):
        proxy = self.expired_proxy_fixture()
        self.f.put(self.f.rel(proxy / "publication-intent.json"), {"pending": True})
        self.f.supply.visible_publication_for_recovery = Mock(return_value=True)
        before = self.f.snapshot()
        rows = self.project(True)
        self.assertEqual(rows[0]["directory"], proxy)
        self.assertEqual(self.f.snapshot(), before)
        self.f.supply.visible_publication_for_recovery.assert_called_once_with(self.f.root, proxy, self.f.request)

    def test_expired_visible_publication_without_decision_can_recover(self):
        proxy = self.expired_proxy_fixture()
        self.f.put(self.f.rel(proxy / "publication.json"), {"committed": True})
        self.f.supply.visible_publication_for_recovery = Mock(return_value=True)
        before = self.f.snapshot()
        rows = self.project(True)
        self.assertEqual(rows[0]["directory"], proxy)
        self.assertNotIn("decision", rows[0])
        self.f.supply.visible_publication_for_recovery.assert_called_once_with(self.f.root, proxy, self.f.request)
        self.assertEqual(self.f.snapshot(), before)

    def assert_rejected_without_writes(self, pattern=None):
        before = self.f.snapshot()
        manager = self.assertRaisesRegex(ValueError, pattern) if pattern else self.assertRaises(ValueError)
        with manager:
            self.project(True)
        self.assertEqual(self.f.snapshot(), before)

    def test_each_descriptor_reference_bad_sha_rejected(self):
        for key in ("policy", "request", "original_decision", "source"):
            original = copy.deepcopy(self.f.descriptor[key])
            self.f.descriptor[key]["sha256"] = "0" * 64
            self.f.opt_in()
            with self.subTest(key=key):
                self.assert_rejected_without_writes()
            self.f.descriptor[key] = original

    def test_bad_raw_and_derived_sha_rejected(self):
        for key in ("raw_contract_sha256", "derived_contract_sha256"):
            original = self.f.descriptor[key]
            self.f.descriptor[key] = "0" * 64
            self.f.opt_in()
            with self.subTest(key=key):
                self.assert_rejected_without_writes()
            self.f.descriptor[key] = original

    def test_bad_descriptor_hash_rejected(self):
        self.f.opt_in()
        self.f.pointer["proposal_layout_resume"]["sha256"] = "0" * 64
        self.f.flush_registry()
        self.assert_rejected_without_writes()

    def test_exact_effects_and_schema_not_silently_extended(self):
        self.f.opt_in()
        saved = copy.deepcopy(self.f.descriptor)
        for key, value in (("schema_version", "unknown"), ("algorithm", "unknown"),
                           ("expires_at", "2098-01-01T00:00:00+00:00"), ("extra_authority", True)):
            self.f.descriptor = copy.deepcopy(saved)
            self.f.descriptor[key] = value
            self.f.opt_in()
            with self.subTest(key=key):
                self.assert_rejected_without_writes()
        self.f.descriptor = saved
        self.f.opt_in()
        self.f.descriptor["effects"]["new_model_calls"] = 1
        ref = self.f.put("09_configs/layout-resume.json", self.f.descriptor)
        self.f.pointer["proposal_layout_resume"] = ref
        self.f.migration.resolve.return_value["proposal_layout_resume"] = ref
        self.f.flush_registry()
        self.assert_rejected_without_writes()

    def test_raw_request_tampering_rejected(self):
        self.f.opt_in()
        (self.f.directory / "request.json").write_bytes(b"{}")
        self.assert_rejected_without_writes()

    def test_other_original_decision_status_and_reason_rejected(self):
        saved = copy.deepcopy(self.f.old_decision)
        for key, value in (("status", "PROGRAM_PUBLISHED"), ("reason", "arbitrary_error")):
            self.f.old_decision.clear(); self.f.old_decision.update(copy.deepcopy(saved))
            self.f.old_decision[key] = value
            self.f.descriptor["original_decision"] = self.f.put(self.f.decision_ref["path"], self.f.old_decision)
            self.f.opt_in()
            with self.subTest(key=key):
                self.assert_rejected_without_writes()

    def test_task_and_profile_auth_failures_propagate_before_writes(self):
        self.f.opt_in()
        self.f.supply.authenticate_archival_request.side_effect = ValueError("supply_archival_executed_envelope:task_id")
        self.assert_rejected_without_writes("supply_archival")
        self.f.supply.authenticate_archival_request.side_effect = None
        self.f.supply.received_proposal.side_effect = ValueError("proposal_enforced_profile_proof")
        self.assert_rejected_without_writes("proposal_enforced_profile_proof")

    def test_wrong_received_source_and_status_rejected(self):
        self.f.opt_in()
        saved = copy.deepcopy(self.f.received)
        for mutation in ("path", "sha256", "status"):
            self.f.received = copy.deepcopy(saved)
            if mutation == "status":
                self.f.received["status"] = "EXECUTION_FAILURE"
            else:
                self.f.received["reference"][mutation] = "wrong"
            with self.subTest(mutation=mutation):
                self.assert_rejected_without_writes("authenticated_original_result")

    def test_used_cap_and_original_competing_publication_rejected(self):
        self.f.opt_in()
        self.f.rows.insert(0, {"sequence": 1, "request": {}, "directory": self.f.directory.parent / "001",
                               "decision": {"status": "PROGRAM_PUBLISHED"}})
        self.assert_rejected_without_writes("existing_economic_cap")
        self.f.rows.pop(0)
        self.f.put(self.f.rel(self.f.directory / "publication-intent.json"), {"status": "pending"})
        self.assert_rejected_without_writes("original_publication")

    def test_proxy_tampered_request_and_trace_rejected(self):
        self.f.opt_in(); proxy = self.project(True)[0]["directory"]
        raw = (proxy / "request.json").read_bytes()
        (proxy / "request.json").write_bytes(b"{}")
        self.assert_rejected_without_writes("proxy_custody")
        (proxy / "request.json").write_bytes(raw)
        (proxy / "derivation.json").write_bytes(b"{}")
        self.assert_rejected_without_writes("proxy_custody")

    def test_publication_requires_proxy_published_decision(self):
        self.f.opt_in(); proxy = self.project(True)[0]["directory"]
        self.f.put(self.f.rel(proxy / "publication.json"), {"program": "visible"})
        self.f.put(self.f.rel(proxy / "decision.json"), {"status": "PROPOSAL_REJECTED", "reason": "wrong-terminal"})
        self.assert_rejected_without_writes("proxy_publication_decision_binding")

    def test_model_rejects_changed_received_and_wrong_directory(self):
        self.f.opt_in(); proxy = self.project(True)[0]["directory"]
        changed = copy.deepcopy(self.f.received); changed["model"]["hypothesis"] = "forged"
        before = self.f.snapshot()
        with self.assertRaisesRegex(ValueError, "proxy_request_and_original_source"):
            self.adapter.model_for_round(self.f.root, self.f.policy, self.f.request, changed, proxy)
        self.assertEqual(self.f.snapshot(), before)

    def test_fresh_module_import_retains_terminal_decision_without_writes(self):
        self.f.opt_in(); proxy = self.project(True)[0]["directory"]
        decision = {"status": "PROPOSAL_REJECTED", "reason": "fresh_behavior_duplicate"}
        self.f.put(self.f.rel(proxy / "decision.json"), decision)
        before = self.f.snapshot()
        spec = importlib.util.spec_from_file_location("sidecar_resume_restart", SCRIPTS / "research_proposal_layout_resume.py")
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        rows = module.project_rounds(self.f.root, self.f.policy, self.f.rows, prepare=True)
        self.assertEqual(rows[0]["decision"], decision)
        self.assertEqual(self.f.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
