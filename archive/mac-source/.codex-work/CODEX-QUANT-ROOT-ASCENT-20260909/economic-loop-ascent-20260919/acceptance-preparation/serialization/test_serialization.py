"""Offline adapter tests. Never invoke either signer's main or use a real key."""
from __future__ import annotations

import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "preimage"))
FIELD = "judge_runtime_mutated_after_criteria_freeze"
INSERTION = '''    if controls["required"] is False and payload[
        "judge_runtime_mutated_after_criteria_freeze"
    ] is None:
        del payload["judge_runtime_mutated_after_criteria_freeze"]
'''


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def serialization_block(path):
    tree = ast.parse(path.read_text())
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    start = next(i for i, n in enumerate(main.body) if isinstance(n, ast.AnnAssign)
                 and isinstance(n.target, ast.Name) and n.target.id == "payload")
    stop = next(i for i in range(start + 1, len(main.body))
                if isinstance(main.body[i], ast.Assign)
                and isinstance(main.body[i].value, ast.Call))
    body = main.body[start:stop]
    assert isinstance(body[0], ast.AnnAssign)
    assert all(isinstance(n, ast.If) for n in body[1:])
    return compile(ast.Module(body=body, type_ignores=[]), str(path), "exec")


class SerializationTests(unittest.TestCase):
    def setUp(self):
        (BASE / ".tmp").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-", dir=BASE / ".tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.environment = patch.dict(os.environ, {
            "QF_ROOT": str(self.root), "QF_HUB_ACCEPTANCE_SIGNING_KEY": "",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.registry = load("fixture_registry", BASE / "preimage/canonical_delivery_registry.py")
        self.signer = load("fixture_adapter", BASE / "candidate/hub_canonical_accept.py")
        self.original = load("fixture_baseline", BASE / "preimage/hub_canonical_accept.py")
        for module in (self.signer, self.original):
            module.ROOT = self.root
            module.REPORTS = self.root / "04_reports"
            module.V9_R2_COMPATIBILITY_CONTRACT = self.root / "09_configs/compatibility.json"
        self.registry.V9_R2_COMPATIBILITY_CONTRACT = self.signer.V9_R2_COMPATIBILITY_CONTRACT
        self.key = "SYNTHETIC-OFFLINE-TEST-KEY-NOT-AUTHORITY-" * 3
        self.registry.ACCEPTANCE_SIGNING_KEY_FILE.parent.mkdir(parents=True)
        self.registry.ACCEPTANCE_SIGNING_KEY_FILE.write_text(self.key)
        self.registry.ACCEPTANCE_SIGNING_KEY_FILE.chmod(0o600)
        self.root_sha = hashlib.sha256(b"SYNTHETIC ROOT PACKAGE").hexdigest()
        self.manifest = self.signer.REPORTS / "synthetic-delivery-manifest.json"
        self.criteria = self.signer.REPORTS / "synthetic-criteria.json"
        self.attestation = self.signer.REPORTS / "synthetic-attestation.json"
        write_json(self.criteria, {
            "criteria_id": "SYNTHETIC-FIXTURE-NOT-REAL-CRITERIA",
            "active_root_sha256": self.root_sha, "frozen_at": "2026-01-01T00:00:00Z",
        })
        self.policy = {
            "active_root": {"sha256": self.root_sha},
            "acceptance_review": {"frozen_criteria_required": True,
                "criteria_id": "SYNTHETIC-FIXTURE-NOT-REAL-CRITERIA",
                "criteria_sha256": self.signer.sha256_file(self.criteria)},
        }
        write_json(self.signer.V9_R2_COMPATIBILITY_CONTRACT, self.policy)
        self.args = argparse.Namespace(criteria=str(self.criteria),
            judge_runtime_attestation=str(self.attestation), decision="ACCEPTED",
            notes=["SYNTHETIC FIXTURE ONLY; NOT A REVIEW OR REAL ACCEPTANCE"])

    def build(self, *, required=None, mutation=False, baseline=False, value_gate=False):
        manifest = {"manifest_id": "SYNTHETIC-DELIVERY-NOT-PRODUCTION",
            "active_root_sha256": self.root_sha,
            "construction_started_at": "2026-01-02T00:00:00Z",
            "engineering_value_gate_required": value_gate}
        if required is not None:
            manifest["frozen_review_criteria_required"] = required
        write_json(self.manifest, manifest)
        write_json(self.attestation, {"active_root_sha256": self.root_sha, FIELD: mutation})
        module = self.original if baseline else self.signer
        self.controls = module.review_controls(manifest, self.args, self.root_sha)
        self.identity = self.registry.manifest_identity(self.manifest)
        destinations = {layer: self.registry.ACCEPTANCE_SNAPSHOT_DIR / (layer + ".json")
                        for layer in ("p0", "p1", "p2")}
        for layer, path in destinations.items():
            write_json(path, {"fixture_only": True, "layer": layer})
        self.namespace = dict(vars(module), controls=self.controls, args=self.args,
            delivery_id=self.identity["delivery_id"], delivery_identity=self.identity["delivery_identity"],
            manifest=self.manifest, manifest_sha=self.identity["manifest_sha256"],
            root_sha=self.root_sha, destinations=destinations,
            assessment_path="", assessment_sha="")
        self.namespace["datetime"] = type("FixedClock", (), {
            "now": staticmethod(lambda tz: datetime(2026, 1, 3, tzinfo=timezone.utc))})
        self.namespace["uuid"] = type("FixedUUID", (), {
            "uuid4": staticmethod(lambda: argparse.Namespace(hex="synthetic-test-review"))})
        path = BASE / ("preimage" if baseline else "candidate") / "hub_canonical_accept.py"
        exec(serialization_block(path), self.namespace)
        return self.sign(self.namespace["payload"])

    def sign(self, payload):
        # Test-only HMAC creation, not the positive signer entry point.
        payload["signature"] = hmac.new(self.key.encode(),
            self.signer.signing_payload(payload), hashlib.sha256).hexdigest()
        return payload

    def controls_errors(self, payload):
        return self.registry.v9_r2_review_control_errors(
            payload, self.signer.read_object(self.manifest), self.identity)

    def consume(self, payload):
        write_json(self.registry.HUB_ACCEPTANCE_DIR / "synthetic-fixture.json", payload)
        changed = self.registry.consume_acceptances(set())
        self.assertEqual(changed, 1)
        return self.registry.read_jsonl(self.registry.LEDGER)[-1]

    def assert_rejected(self, payload, reason):
        row = self.consume(payload)
        self.assertEqual(row["event_type"], "ACCEPTANCE_CONTRACT_REJECTED")
        self.assertIs(row["canonical_accepted"], False)
        self.assertIn(reason, row["acceptance_contract_errors"])

    def test_01_only_four_line_serialization_delta(self):
        old = (BASE / "preimage/hub_canonical_accept.py").read_text()
        new = (BASE / "candidate/hub_canonical_accept.py").read_text()
        self.assertEqual(new.count(INSERTION), 1)
        self.assertEqual(new.replace(INSERTION, "", 1), old)
        self.assertLess(new.index(INSERTION), new.index('    payload["signature"] = hmac.new('))

    def test_02_frozen_verifier_and_sources_match_capture(self):
        receipt = json.loads((BASE / "source-capture.json").read_text())
        for name, entry in receipt["files"].items():
            self.assertEqual(hashlib.sha256((BASE / "preimage" / name).read_bytes()).hexdigest(),
                             entry["sha256"])

    def test_03_baseline_legacy_failure_exact(self):
        payload = self.build(baseline=True)
        self.assertIsNone(payload[FIELD])
        self.assertEqual(self.registry.acceptance_contract_errors(payload), [FIELD + "_type_invalid"])
        self.assert_rejected(payload, FIELD + "_type_invalid")

    def test_04_corrected_legacy_contract_and_consumer(self):
        payload = self.build()
        self.assertNotIn(FIELD, payload)
        self.assertEqual(self.registry.acceptance_contract_errors(payload), [])
        self.assertEqual(self.controls_errors(payload), [])
        row = self.consume(payload)
        self.assertEqual(row["event_type"], "CANONICAL_ACCEPTED")
        self.assertEqual(row["delivery_identity"], self.identity["delivery_identity"])
        self.assertEqual(self.registry.consume_acceptances({row["event_id"]}), 0)

    def test_05_legacy_explicit_false_omits(self):
        payload = self.build(required=False)
        self.assertNotIn(FIELD, payload)
        self.assertEqual(self.registry.acceptance_contract_errors(payload), [])

    def test_06_all_other_payload_fields_preserved(self):
        old = self.build(baseline=True)
        new = self.build()
        self.assertIsNone(old.pop(FIELD))
        old.pop("signature")
        new.pop("signature")
        self.assertEqual(old, new)

    def test_07_required_false_boolean_preserved(self):
        payload = self.build(required=True, mutation=False)
        self.assertIs(payload[FIELD], False)
        self.assertEqual(self.registry.acceptance_contract_errors(payload) + self.controls_errors(payload), [])
        self.assertEqual(self.consume(payload)["event_type"], "CANONICAL_ACCEPTED")

    def test_08_required_true_boolean_preserved(self):
        payload = self.build(required=True, mutation=True)
        self.assertIs(payload[FIELD], True)
        self.assertEqual(self.registry.acceptance_contract_errors(payload) + self.controls_errors(payload), [])

    def test_09_required_null_retained_and_rejected(self):
        payload = self.build(required=True, mutation=None)
        self.assertIn(FIELD, payload)
        self.assertIsNone(payload[FIELD])
        self.assert_rejected(payload, FIELD + "_type_invalid")

    def test_10_required_unknown_retained_and_rejected(self):
        for value in ("UNKNOWN", "NOT_APPLICABLE", 0, 1, [], {}):
            with self.subTest(value=value):
                payload = self.build(required=True, mutation=value)
                self.assertEqual(payload[FIELD], value)
                self.assertIn(FIELD + "_type_invalid", self.registry.acceptance_contract_errors(payload))

    def test_11_supplied_legacy_null_unknown_rejected(self):
        for value in (None, "UNKNOWN", "NOT_APPLICABLE", 0, 1):
            with self.subTest(value=value):
                payload = self.build()
                payload[FIELD] = value
                self.sign(payload)
                self.assertIn(FIELD + "_type_invalid", self.registry.acceptance_contract_errors(payload))

    def test_12_non_null_legacy_control_value_not_hidden(self):
        self.build()
        for value in ("UNKNOWN", "NOT_APPLICABLE", False, True, 0):
            with self.subTest(value=value):
                self.namespace["controls"][FIELD] = value
                exec(serialization_block(BASE / "candidate/hub_canonical_accept.py"), self.namespace)
                self.assertEqual(self.namespace["payload"][FIELD], value)

    def test_13_required_missing_attestation_rejected(self):
        self.build(required=True)
        self.attestation.unlink()
        with self.assertRaisesRegex(SystemExit, "judge_runtime_attestation_missing_or_outside_reports"):
            self.signer.review_controls(self.signer.read_object(self.manifest), self.args, self.root_sha)

    def test_14_required_missing_mutation_visibility_rejected(self):
        self.build(required=True)
        write_json(self.attestation, {"active_root_sha256": self.root_sha})
        with self.assertRaisesRegex(SystemExit, "judge_runtime_mutation_visibility_missing"):
            self.signer.review_controls(self.signer.read_object(self.manifest), self.args, self.root_sha)

    def test_15_required_missing_criteria_rejected(self):
        payload = self.build(required=True)
        self.criteria.unlink()
        with self.assertRaisesRegex(SystemExit, "criteria_missing_or_outside_reports"):
            self.signer.review_controls(self.signer.read_object(self.manifest), self.args, self.root_sha)
        self.assertIn("v9_r2_criteria_missing", self.controls_errors(payload))

    def test_16_required_changed_criteria_rejected(self):
        payload = self.build(required=True)
        criteria = self.signer.read_object(self.criteria)
        criteria["criteria_id"] = "ALTERED-SYNTHETIC-CRITERIA"
        write_json(self.criteria, criteria)
        with self.assertRaisesRegex(SystemExit, "criteria_sha256_not_preregistered"):
            self.signer.review_controls(self.signer.read_object(self.manifest), self.args, self.root_sha)
        self.assertIn("v9_r2_criteria_sha256_mismatch", self.controls_errors(payload))

    def test_17_required_construction_before_freeze_rejected(self):
        self.build(required=True)
        manifest = self.signer.read_object(self.manifest)
        manifest["construction_started_at"] = "2025-01-01T00:00:00Z"
        with self.assertRaisesRegex(SystemExit, "criteria_not_frozen_before_construction"):
            self.signer.review_controls(manifest, self.args, self.root_sha)

    def test_18_required_root_policy_mismatch_rejected(self):
        payload = self.build(required=True)
        self.policy["active_root"]["sha256"] = "b" * 64
        write_json(self.signer.V9_R2_COMPATIBILITY_CONTRACT, self.policy)
        with self.assertRaisesRegex(SystemExit, "compatibility_contract_root_mismatch"):
            self.signer.review_controls(self.signer.read_object(self.manifest), self.args, self.root_sha)
        self.assertIn("v9_r2_contract_root_mismatch", self.controls_errors(payload))

    def test_19_required_boolean_payload_omission_rejected(self):
        payload = self.build(required=True, mutation=False)
        del payload[FIELD]
        self.sign(payload)
        self.assert_rejected(payload, "v9_r2_judge_runtime_mutation_visibility_mismatch")

    def test_20_required_attestation_hash_binding_retained(self):
        payload = self.build(required=True)
        write_json(self.attestation, {"active_root_sha256": self.root_sha, FIELD: True})
        self.assert_rejected(payload, "v9_r2_judge_runtime_attestation_sha256_mismatch")

    def test_21_required_boolean_attestation_mismatch_rejected(self):
        payload = self.build(required=True, mutation=False)
        payload[FIELD] = True
        self.sign(payload)
        self.assert_rejected(payload, "v9_r2_judge_runtime_mutation_visibility_mismatch")

    def test_22_signature_tampering_rejected(self):
        payload = self.build()
        payload["notes"].append("tampered")
        self.assert_rejected(payload, "signature_mismatch")

    def test_23_missing_synthetic_key_rejected(self):
        payload = self.build()
        self.registry.ACCEPTANCE_SIGNING_KEY_FILE.unlink()
        self.assert_rejected(payload, "acceptance_signing_key_missing")

    def test_24_wrong_synthetic_key_rejected(self):
        payload = self.build()
        self.registry.ACCEPTANCE_SIGNING_KEY_FILE.write_text("WRONG-SYNTHETIC-KEY" * 8)
        self.assert_rejected(payload, "signature_mismatch")

    def test_25_identity_and_root_binding_retained(self):
        payload = self.build()
        payload["active_root_sha256"] = "b" * 64
        self.sign(payload)
        self.assert_rejected(payload, "delivery_identity_mismatch")

    def test_26_manifest_hash_binding_retained(self):
        payload = self.build()
        self.manifest.write_text(self.manifest.read_text() + "\n")
        self.assert_rejected(payload, "manifest_sha256_mismatch")

    def test_27_snapshot_hash_binding_retained(self):
        payload = self.build()
        Path(payload["p1_snapshot_path"]).write_text('{"fixture_only":"changed"}')
        self.assert_rejected(payload, "p1_snapshot_sha256_mismatch")

    def test_28_reviewer_allowlist_retained(self):
        payload = self.build()
        payload["reviewed_by"] = "SYNTHETIC UNAUTHORIZED REVIEWER"
        self.sign(payload)
        self.assert_rejected(payload, "reviewed_by_not_allowed")

    def test_29_unknown_payload_fields_rejected(self):
        payload = self.build()
        payload["waiver"] = True
        self.sign(payload)
        self.assert_rejected(payload, "unexpected_field:waiver")

    def test_30_engineering_value_required_retained(self):
        payload = self.build(value_gate=True)
        self.assert_rejected(payload, "engineering_value_assessment_missing")

    def value_assessment(self, payload, **changes):
        path = self.signer.REPORTS / "synthetic-value.json"
        write_json(path, {"status": "VALUE_PROVEN",
            "delivery_identity": self.identity["delivery_identity"],
            "manifest_sha256": self.identity["manifest_sha256"], **changes})
        payload["engineering_value_assessment_path"] = str(path)
        payload["engineering_value_assessment_sha256"] = self.signer.sha256_file(path)
        return self.sign(payload)

    def test_31_engineering_value_status_retained(self):
        payload = self.value_assessment(self.build(value_gate=True), status="UNKNOWN")
        self.assert_rejected(payload, "engineering_value_not_proven")

    def test_32_engineering_value_identity_retained(self):
        payload = self.value_assessment(self.build(value_gate=True), delivery_identity="b" * 64)
        self.assert_rejected(payload, "engineering_value_delivery_identity_mismatch")

    def test_33_engineering_value_manifest_retained(self):
        payload = self.value_assessment(self.build(value_gate=True), manifest_sha256="b" * 64)
        self.assert_rejected(payload, "engineering_value_manifest_sha256_mismatch")

    def test_34_engineering_value_hash_retained(self):
        payload = self.value_assessment(self.build(value_gate=True))
        payload["engineering_value_assessment_sha256"] = "b" * 64
        self.sign(payload)
        self.assert_rejected(payload, "engineering_value_assessment_sha256_mismatch")

    def test_35_both_required_gates_valid_fixture(self):
        payload = self.value_assessment(self.build(required=True, value_gate=True))
        self.assertEqual(self.registry.acceptance_contract_errors(payload) + self.controls_errors(payload), [])
        self.assertEqual(self.consume(payload)["event_type"], "CANONICAL_ACCEPTED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
