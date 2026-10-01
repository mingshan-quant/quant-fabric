"""Real frozen input quality and history preservation, with cashflow calls blocked."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import revalidate_successor as successor

a = successor.assembly


class SuccessorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(successor.CORE, "calculate", side_effect=AssertionError("real PnL forbidden")), \
             patch.object(successor.CORE, "_leg", side_effect=AssertionError("real PnL forbidden")):
            cls.outputs = successor.make()
        cls.report = json.loads(cls.outputs["quality-successor-v2.json"])
        cls.handoff = json.loads(cls.outputs["GIBBS-HANDOFF-successor-v2.json"])

    def test_quality_only_81_regular_rows_and_73_events(self):
        self.assertTrue(self.report["core_quality"]["no_economic_results_computed"])
        self.assertEqual(self.report["core_quality"]["events"], 73)
        self.assertEqual(sum(i["rows"] for i in self.report["funding_inventory"]), 81)
        self.assertTrue(all(i["raw_rate_types"] == ["Regular"] for i in self.report["funding_inventory"]))

    def test_old_failure_is_preserved_and_current_quality_passes(self):
        raw = (a.HERE / "quality.json").read_bytes()
        self.assertEqual(a.sha(raw), self.report["supersedes"]["sha256"])
        self.assertEqual(json.loads(raw)["core_quality"]["code"], "schema_fields_mismatch")
        self.assertTrue(self.handoff["core_quality_pass"])
        self.assertIsNone(self.handoff["core_quality_failure"])

    def test_all_original_outputs_and_preimages_reproduced(self):
        receipt = json.loads(self.outputs["quality-successor-receipt-v2.json"])
        self.assertEqual(receipt["source_files_reverified"], 84)
        self.assertEqual(len(receipt["all_original_output_files_reproduced_unchanged"]), 8)
        for item in receipt["all_original_output_files_reproduced_unchanged"]:
            raw = (a.HERE / item["path"]).read_bytes()
            self.assertEqual(a.sha(raw), item["sha256"])
            self.assertEqual(len(raw), item["bytes"])

    def test_bundle_and_pins_unchanged(self):
        old = json.loads((a.HERE / "GIBBS-HANDOFF.json").read_bytes())
        for key in ("pins", "artifact_filename", "artifact_sha256", "artifact_bytes", "program_research_semantic_identity"):
            self.assertEqual(old[key], self.handoff[key])

    def test_cli_binding_and_pure_report_contract_explicit(self):
        self.assertIn("--execution-binding-sha256", self.handoff["cli_required_arguments"])
        self.assertEqual(self.handoff["pure_report_keys"], ["result", "result_sha256", "result_bytes"])
        self.assertEqual(self.handoff["outer_fields_to_validate_then_strip"], ["metering", "execution_binding_sha256"])

    def test_no_implicit_governance_or_task_creation(self):
        self.assertFalse(self.report["formal_acceptance"])
        self.assertEqual(self.report["owner_allocation"], "NOT_GRANTED")
        self.assertEqual(self.report["economic_admission"], "NOT_ADMITTED")
        self.assertEqual(self.handoff["reopen"], "NOT_GRANTED")
        self.assertFalse(self.handoff["task_or_claim_created"])

    def test_metadata_scope_gap_still_exposed(self):
        self.assertIn("METADATA_SCOPE_GAP", self.report["status"])
        self.assertTrue(all(not scope["current_exchange_metadata_verified"] for scope in self.report["market_metadata_scopes"]))

    def test_repeat_is_byte_identical_and_no_pnl(self):
        with patch.object(successor.CORE, "calculate", side_effect=AssertionError("real PnL forbidden")), \
             patch.object(successor.CORE, "_leg", side_effect=AssertionError("real PnL forbidden")):
            self.assertEqual(successor.make(), self.outputs)

    def test_wrong_current_core_hash_rejected(self):
        with patch.object(successor, "CORE_SHA", "0" * 64):
            with self.assertRaisesRegex(ValueError, "source_hash_mismatch:qf_paired_calibration"):
                successor.make()

    def test_wrong_history_receipt_hash_rejected(self):
        with patch.object(successor, "RECEIPT_SHA", "0" * 64):
            with self.assertRaisesRegex(ValueError, "source_hash_mismatch:assembly-receipt"):
                successor.make()

    def test_history_context_restored_on_failure(self):
        current = a.core, a.PAIRED
        with self.assertRaisesRegex(RuntimeError, "injected"):
            with successor.historical_assembler():
                self.assertIsNot(a.core, current[0])
                raise RuntimeError("injected")
        self.assertEqual((a.core, a.PAIRED), current)

    def test_successor_publish_is_immutable_and_readable(self):
        with tempfile.TemporaryDirectory(prefix="successor-test-", dir=a.HERE) as directory:
            with patch.object(a, "HERE", Path(directory)):
                a.publish(self.outputs)
                a.publish(self.outputs, verify=True)
                changed = dict(self.outputs)
                changed["quality-successor-v2.json"] += b" "
                with self.assertRaisesRegex(ValueError, "immutable_output_conflict"):
                    a.publish(changed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
