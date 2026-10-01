"""Fixed-hook regression tests. Keep the original R1 evidence untouched.

All acceptance data is synthetic, with the public test key from the R1 harness.
The canonical validator/consumer and Main hook remain unmodified and unmocked.
"""
import json
import unittest
from unittest.mock import patch

import test_review_hook as r1

REVIEWED_INTERFACE_SHA = "0270f8fe848d1b2ea7d78477d37196d70874471b3f55db87851dc17da5c1231c"


class FixedQualificationHookReview(r1.QualificationHookReview):
    def setUp(self):
        guard = patch.object(r1, "REVIEWED_INTERFACE_SHA", REVIEWED_INTERFACE_SHA)
        guard.start()
        self.addCleanup(guard.stop)
        super().setUp()

    def adapter_check(self):
        bindings = {k: self.expected[k] for k in
                    ("decision", "receiving", "predecessor_policy", "material")}
        bindings["qualification_reference"] = self.qref
        return r1.R.qualification(self.root, bindings,
            {"proposal_interface": self.expected["proposal_interface"]}, live=False)

    def write_events(self, *events):
        # JSONL framing, not the pretty-printed artifact encoding.
        raw = b"".join((json.dumps(event, sort_keys=True) + "\n").encode()
                       for event in events)
        r1.C.LEDGER.write_bytes(raw)

    def assert_both_reject(self, reason):
        for consumer in (self.check, self.adapter_check):
            with self.subTest(consumer=consumer.__name__):
                with self.assertRaisesRegex(ValueError, reason):
                    consumer()

    def test_real_contract_consumer_and_exact_row_positive(self):
        super().test_real_contract_consumer_and_exact_row_positive()
        self.assertEqual(self.adapter_check(), self.expected["source_pins"])

    def test_defect_fabricated_six_field_row_without_registry_consumption(self):
        r1.C.LEDGER.unlink()
        minimal = {k: self.row[k] for k in ("manifest_sha256", "canonical_accepted",
            "canonical_revalidation_required", "canonical_decision",
            "acceptance_evidence_path", "acceptance_evidence_sha256")}
        self.bind_row(minimal)
        self.assert_both_reject("registry_identity_mismatch")

    def test_defect_conflicting_registry_identity_is_not_rejected(self):
        corrupted = dict(self.row, delivery_identity="0" * 64, delivery_id="wrong-delivery",
            manifest_path=str(self.root / "04_reports/wrong-manifest.json"), active_root_sha256="0" * 64,
            p0_snapshot_sha256="0" * 64, reviewed_by="Builder", event_type="DISCOVERED",
            status="NEW_UNREVIEWED", schema_version="not-a-registry-row", source="invented")
        self.bind_row(corrupted)
        self.assert_both_reject("registry_identity_mismatch")

    def test_complete_readback_without_authoritative_ledger_rejected(self):
        r1.C.LEDGER.unlink()
        self.assert_both_reject("registry_authority_missing")

    def test_empty_authoritative_ledger_rejected(self):
        self.write_events()
        self.assert_both_reject("registry_consumption_not_found")

    def test_authoritative_wrong_event_id_rejected(self):
        self.write_events(dict(self.row, event_id="wrong-authoritative-event"))
        self.assert_both_reject("registry_consumption_not_found")

    def test_frozen_wrong_event_id_rejected(self):
        self.bind_row(dict(self.row, event_id="wrong-frozen-event"))
        self.assert_both_reject("registry_consumption_not_found")

    def test_authoritative_same_event_id_different_full_row_rejected(self):
        for key, value in (("recorded_at", "different"), ("schema_version", "different"),
                           ("extra_custody_field", "not-in-frozen-row")):
            self.write_events(dict(self.row, **{key: value}))
            with self.subTest(field=key):
                self.assert_both_reject("registry_custody_mismatch")

    def test_frozen_same_event_id_different_full_row_rejected(self):
        self.bind_row(dict(self.row, extra_custody_field="not-in-authoritative-row"))
        self.assert_both_reject("registry_custody_mismatch")

    def test_each_registry_identity_field_rejected(self):
        changes = {"delivery_identity": "0" * 64, "delivery_id": "wrong-delivery",
            "manifest_path": str(self.root / "04_reports/wrong.json"),
            "active_root_sha256": "0" * 64}
        for key, value in changes.items():
            self.bind_row(dict(self.row, **{key: value}))
            with self.subTest(field=key):
                self.assert_both_reject("registry_identity_mismatch")

    def test_signature_and_row_agreement_cannot_replace_manifest_identity(self):
        self.signature["delivery_identity"] = "0" * 64
        self.resign_fixture()
        self.assertEqual(r1.C.acceptance_contract_errors(self.signature), [])
        self.bind_row(dict(self.row, delivery_identity="0" * 64,
            acceptance_evidence_sha256=self.sig_ref["sha256"]))
        self.assert_both_reject("registry_identity_mismatch")

    def test_each_event_contract_field_rejected(self):
        changes = {"event_type": "DISCOVERED", "status": "NEW_UNREVIEWED",
            "source": "invented", "reviewed_by": "Builder", "reviewed_at": "different",
            "p0_snapshot_sha256": "0" * 64, "p1_snapshot_sha256": "0" * 64,
            "p2_snapshot_sha256": "0" * 64}
        for key, value in changes.items():
            self.bind_row(dict(self.row, **{key: value}))
            with self.subTest(field=key):
                self.assert_both_reject("registry_event_contract")

    def test_symlink_authority_rejected(self):
        target = self.root / "14_ledgers/copied-ledger.jsonl"
        r1.C.LEDGER.rename(target)
        r1.C.LEDGER.symlink_to(target)
        self.assert_both_reject("registry_authority_missing")

    def test_missing_or_nonstring_event_id_rejected(self):
        without_id = {k: v for k, v in self.row.items() if k != "event_id"}
        for row in (without_id, dict(self.row, event_id=None), dict(self.row, event_id=123)):
            self.bind_row(row)
            self.assert_both_reject("registry_authority_missing")

    def test_stream_skips_other_events_and_stops_at_exact_match(self):
        self.write_events({"event_id": "unrelated"}, self.row)
        r1.C.LEDGER.write_bytes(b"\n \t\n" + r1.C.LEDGER.read_bytes()
                               + b"invalid-json-tail-must-not-be-read\n")
        self.assertEqual(self.check(), self.expected)
        self.assertEqual(self.adapter_check(), self.expected["source_pins"])

    def test_oversized_line_before_match_rejected(self):
        raw = r1.C.LEDGER.read_bytes()
        r1.C.LEDGER.write_bytes(b" " * 262144 + b"\n" + raw)
        self.assert_both_reject("registry_bounded_lookup_exceeded")

    def test_malformed_json_before_match_rejected(self):
        raw = r1.C.LEDGER.read_bytes()
        r1.C.LEDGER.write_bytes(b"not-json\n" + raw)
        for consumer in (self.check, self.adapter_check):
            with self.subTest(consumer=consumer.__name__):
                with self.assertRaises(json.JSONDecodeError):
                    consumer()


if __name__ == "__main__":
    unittest.main(verbosity=2)
