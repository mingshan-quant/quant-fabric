"""Read-only Main-hook review; fixture writes remain under adapter/tests.

Uses the unmodified canonical validator and registry consumer with a public,
synthetic HMAC key in an isolated root. No real secret, signer, acceptance or
production registry is accessed. Expected failures are reproducible findings,
not passing security checks. No acceptance validation function is mocked.
"""
import copy
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ADAPTER = HERE.parent
D = ADAPTER.parents[1]
B = D.parent
TOP = B.parent
sys.path[:0] = [str(ADAPTER), str(D / "successor-r8/interface"),
    str(B / "research/candidate"), str(B / "fresh-source/10_scripts"),
    str(B / "continuation-20260927-r71/hub-governance/10_scripts"),
    str(TOP / "paired-readiness-20260913/hub/live/10_scripts")]
import research_proposal_interface as I
import research_development_successor07 as R
import canonical_delivery_registry as C
from research_development_supply_contract import encoded, sha

FIXTURE_KEY = "PUBLIC_TEST_ONLY_NOT_A_HUB_CREDENTIAL_" * 3
REVIEWED_INTERFACE_SHA = "f6ea0508d8ef5e68afca24d8f693a9ea494e6f0b36caeb0f9f22646e39a1fcd0"
REGISTRY_SHA = "e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff"


class QualificationHookReview(unittest.TestCase):
    def setUp(self):
        self.assertEqual(sha(Path(I.__file__).read_bytes()), REVIEWED_INTERFACE_SHA,
                         "Main source changed: rerun review against the new hash")
        self.assertEqual(sha(Path(C.__file__).read_bytes()), REGISTRY_SHA)
        scratch = HERE / "hook-review-runs"
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        paths = {
            "ROOT": self.root, "REPORTS": self.root / "04_reports",
            "HUB_ACCEPTANCE_DIR": self.root / "15_hub_acceptance",
            "ACCEPTANCE_SNAPSHOT_DIR": self.root / "15_hub_acceptance/review_snapshots",
            "ACCEPTANCE_SIGNING_KEY_FILE": self.root / "09_configs/absent-fixture.key",
            "LEDGER": self.root / "14_ledgers/canonical_delivery_registry.jsonl",
            "V9_R2_COMPATIBILITY_CONTRACT": self.root / "09_configs/v9_r2_compatibility_contract.json",
        }
        for name, value in paths.items():
            guard = patch.object(C, name, value)
            guard.start(); self.addCleanup(guard.stop)
        guard = patch.dict(os.environ, {C.ACCEPTANCE_SIGNING_KEY_ENV: FIXTURE_KEY})
        guard.start(); self.addCleanup(guard.stop)
        pins = {name: sha(("fixture:" + name).encode()) for name in R.REQUIRED_SOURCES}
        self.expected = dict(schema_version=R.QUALIFICATION_SCHEMA, policy_id=R.POLICY_ID,
            decision=self.put("04_reports/fixture/decision.json", {"fixture": "decision"}),
            receiving=self.put("04_reports/fixture/receiving.json", {"fixture": "receiving"}),
            predecessor_policy=self.put("04_reports/fixture/policy06.json", {"fixture": "policy06"}),
            material={"qualification_references": [], "fixture_only": True},
            proposal_interface=self.put("04_reports/fixture/interface.json", {"fixture_only": True}),
            source_pins=pins,
            a1_qualification=self.put("04_reports/fixture/a1.json", {
                "status": "QUALIFIED", "economic_execution": False,
                "source_pins": pins, "fixture_only": True}))
        self.manifest = dict(delivery_id="fixture-only-successor07-review",
            active_root_sha256="a" * 64, registry_role="CURRENT_FROZEN_DELIVERY",
            qualification_bindings={k: copy.deepcopy(self.expected[k]) for k in
                ("decision", "receiving", "predecessor_policy", "material",
                 "proposal_interface", "source_pins", "a1_qualification")})
        mref = self.put("04_reports/fixture/frozen-manifest.json", self.manifest)
        identity = C.manifest_identity(self.root / mref["path"])
        self.signature = dict(schema_version=C.ACCEPTANCE_SCHEMA_VERSION,
            decision="ACCEPTED_WITH_NOTES", **identity,
            reviewed_at="2026-09-28T15:00:00+00:00", reviewed_by="cloud-hub-01 / Hermes",
            signature_algorithm="HMAC-SHA256", notes=["SYNTHETIC FIXTURE, NOT ACCEPTANCE"])
        for layer in ("p0", "p1", "p2"):
            ref = self.put("15_hub_acceptance/review_snapshots/fixture." + layer + ".json",
                           {"layer": layer, "fixture_only": True})
            self.signature[layer + "_snapshot_path"] = str(self.root / ref["path"])
            self.signature[layer + "_snapshot_sha256"] = ref["sha256"]
        self.resign_fixture()
        self.assertEqual(C.acceptance_contract_errors(self.signature), [])
        self.assertEqual(C.consume_acceptances(set()), 1)
        rows = C.read_jsonl(C.LEDGER)
        self.assertEqual(len(rows), 1)
        self.row = rows[0]
        self.assertTrue(self.row["canonical_accepted"])
        self.bind_row(self.row)

    def put(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = encoded(value)
        target.write_bytes(raw)
        return {"path": path, "sha256": sha(raw)}

    def resign_fixture(self):
        # Only synthetic data + the public test key; never call the Hub signer.
        self.signature["signature"] = hmac.new(FIXTURE_KEY.encode(),
            C.acceptance_signing_payload(self.signature), hashlib.sha256).hexdigest()
        self.sig_ref = self.put("15_hub_acceptance/fixture-only.json", self.signature)

    def bind_row(self, row):
        self.row_ref = self.put("04_reports/fixture/frozen-registry-row.json", row)
        self.expected["adapter_qualification"] = self.put("04_reports/fixture/adapter.json", {
            "schema_version": "proposal_interface_scoped_acceptance_v1",
            "signature": self.sig_ref, "registry_readback": self.row_ref})
        self.qref = self.put("04_reports/fixture/qualification.json", self.expected)

    def check(self):
        return I.verify_registration_qualification(self.root, self.qref, expected=self.expected)

    def test_real_contract_consumer_and_exact_row_positive(self):
        self.assertEqual(self.check(), self.expected)
        self.assertEqual(C.acceptance_contract_errors(self.signature), [])

    def test_fixture_files_not_mutated_by_hook(self):
        before = {str(p): sha(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}
        self.check()
        self.assertEqual(before, {str(p): sha(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()})

    def test_shadow_only_not_qualification(self):
        self.expected["adapter_qualification"] = self.expected["a1_qualification"]
        self.qref = self.put(self.qref["path"], self.expected)
        with self.assertRaisesRegex(ValueError, "acceptance_receipt_schema"):
            self.check()

    def test_signature_tamper_even_with_fresh_outer_hashes_rejected(self):
        self.signature["signature"] = "0" * 64
        self.sig_ref = self.put(self.sig_ref["path"], self.signature)
        self.bind_row(self.row)
        with self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
            self.check()

    def test_missing_key_fails_closed_without_production_key_read(self):
        with patch.dict(os.environ, {C.ACCEPTANCE_SIGNING_KEY_ENV: ""}):
            self.assertIn("acceptance_signing_key_missing", C.acceptance_contract_errors(self.signature))
            with self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
                self.check()

    def test_snapshot_tamper_or_missing_rejected(self):
        for layer in ("p0", "p1", "p2"):
            path = Path(self.signature[layer + "_snapshot_path"])
            raw = path.read_bytes()
            with self.subTest(layer=layer):
                path.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
                    self.check()
                path.unlink()
                with self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
                    self.check()
                path.write_bytes(raw)

    def test_builder_actor_and_nonacceptance_decision_rejected(self):
        original = copy.deepcopy(self.signature)
        for key, value in (("reviewed_by", "Builder"), ("decision", "PARTIAL")):
            self.signature = dict(original, **{key: value})
            self.resign_fixture()
            self.bind_row(self.row)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
                self.check()

    def test_signature_authority_path_enforced(self):
        self.sig_ref = self.put("04_reports/fixture/copied-signature.json", self.signature)
        self.bind_row(self.row)
        with self.assertRaisesRegex(ValueError, "signature_authority_path"):
            self.check()

    def test_a1_bad_status_economic_flag_or_source_pins_rejected(self):
        ref = self.expected["a1_qualification"]
        original = json.loads((self.root / ref["path"]).read_bytes())
        for key, value in (("status", "PENDING"), ("economic_execution", True), ("source_pins", {})):
            proof = dict(original, **{key: value})
            self.expected["a1_qualification"] = self.put(ref["path"], proof)
            self.qref = self.put(self.qref["path"], self.expected)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "a1_source_qualification"):
                self.check()

    def test_signed_scope_rebinding_rejected(self):
        original = copy.deepcopy(self.expected)
        for key in ("decision", "receiving", "predecessor_policy", "material", "proposal_interface"):
            self.expected = copy.deepcopy(original)
            self.expected[key] = self.put("04_reports/fixture/rebound.json", {"different": key})
            self.qref = self.put(self.qref["path"], self.expected)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "signed_scope_mismatch"):
                self.check()

    def test_exact_qualification_and_manifest_hash_enforced(self):
        changed = dict(self.expected, policy_id="another-policy")
        with self.assertRaisesRegex(ValueError, "qualification_exact_binding"):
            I.verify_registration_qualification(self.root, self.qref, expected=changed)
        path = Path(self.signature["manifest_path"])
        path.write_bytes(encoded(dict(self.manifest, unsigned_extra=True)))
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.check()

    def test_checked_registry_fields_rejected(self):
        changes = {"manifest_sha256": "0" * 64, "canonical_accepted": False,
            "canonical_revalidation_required": True, "canonical_decision": "PARTIAL",
            "acceptance_evidence_path": "/wrong/path", "acceptance_evidence_sha256": "0" * 64}
        for key, value in changes.items():
            self.bind_row(dict(self.row, **{key: value}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "registry_consumption_mismatch"):
                self.check()

    def test_historical_replay_ignores_current_pointer_and_sources(self):
        self.put("09_configs/research_programs_v1.json", {"development_supply": {"enabled": False}})
        self.put("10_scripts/research_development_supply.py", {"later_source": True})
        self.assertEqual(self.check(), self.expected)

    @unittest.expectedFailure
    def test_defect_fabricated_six_field_row_without_registry_consumption(self):
        # Existing signature remains unmodified. Only caller-owned outer refs change.
        C.LEDGER.unlink()
        minimal = {k: self.row[k] for k in ("manifest_sha256", "canonical_accepted",
            "canonical_revalidation_required", "canonical_decision",
            "acceptance_evidence_path", "acceptance_evidence_sha256")}
        self.bind_row(minimal)
        self.assertFalse(C.LEDGER.exists())
        # The real adapter gate also currently accepts these invented readback bytes.
        bindings = {k: self.expected[k] for k in ("decision", "receiving", "predecessor_policy", "material")}
        bindings["qualification_reference"] = self.qref
        R.qualification(self.root, bindings, {"proposal_interface": self.expected["proposal_interface"]})
        with self.assertRaisesRegex(ValueError, "registry"):
            self.check()

    @unittest.expectedFailure
    def test_defect_conflicting_registry_identity_is_not_rejected(self):
        corrupted = dict(self.row, delivery_identity="0" * 64, delivery_id="wrong-delivery",
            manifest_path=str(self.root / "04_reports/wrong-manifest.json"), active_root_sha256="0" * 64,
            p0_snapshot_sha256="0" * 64, reviewed_by="Builder", event_type="DISCOVERED",
            status="NEW_UNREVIEWED", schema_version="not-a-registry-row", source="invented")
        self.bind_row(corrupted)
        with self.assertRaisesRegex(ValueError, "registry"):
            self.check()


if __name__ == "__main__":
    unittest.main(verbosity=2)
