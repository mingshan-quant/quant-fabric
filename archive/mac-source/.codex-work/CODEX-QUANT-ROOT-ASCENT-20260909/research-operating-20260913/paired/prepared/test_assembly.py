"""Frozen real-input quality and custody only; economic entry points are blocked."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import assemble as assembly


class AssemblyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(assembly.core, "calculate", side_effect=AssertionError("real PnL forbidden")), \
             patch.object(assembly.core, "_leg", side_effect=AssertionError("real leg computation forbidden")):
            cls.outputs = assembly.make()
        cls.handoff = json.loads(cls.outputs["GIBBS-HANDOFF.json"])
        cls.bundle_raw = cls.outputs[cls.handoff["artifact_filename"]]
        cls.bundle = json.loads(cls.bundle_raw)

    def test_all_84_frozen_manifest_objects_reverified(self):
        receipt = json.loads(self.outputs["assembly-receipt.json"])
        self.assertEqual(receipt["source_files_verified"], 84)
        self.assertEqual(receipt["source_manifest_sha256"], assembly.MANIFEST_SHA)

    def test_exact_spec_schedule_cost_bytes_preserved(self):
        for key, relative in (("spec", "frozen/research-spec.json"), ("schedule", "frozen/schedule.json"),
                              ("cost_spec", "cashflow-contract.json")):
            original = (assembly.SOURCE / relative).read_bytes()
            self.assertEqual(self.bundle[key]["content"].encode(), original)
            self.assertEqual(self.bundle[key]["sha256"], assembly.sha(original))

    def test_all_nine_raw_component_bytes_preserved(self):
        prepared = json.loads((assembly.SOURCE / "PREPARED-INPUT.json").read_bytes())
        for component in prepared["components"]:
            bound = next(c for c in self.bundle["inputs"] if c["kind"] == component["component"] and c["symbol"] == component["symbol"])
            self.assertEqual(bound["artifact"]["content"].encode(), (assembly.SOURCE / component["path"]).read_bytes())
            self.assertEqual(bound["artifact"]["sha256"], component["sha256"])

    def test_all_73_events_and_25_adjacent_baskets_preserved(self):
        events = json.loads(self.bundle["schedule"]["content"])["events"]
        self.assertEqual(len(events), 73)
        self.assertEqual(sum(a["exit_ms"] == b["entry_ms"] for a, b in zip(events, events[1:])), 25)
        for e in events:
            self.assertEqual(e["entry_ms"], e["event_timestamp_ms"] + 2 * assembly.HOUR)
            self.assertEqual(e["exit_ms"], e["event_timestamp_ms"] + 3 * assembly.HOUR)

    def test_full_raw_rate_type_and_offset_inventory_preserved(self):
        offsets = set()
        count = 0
        for component in self.bundle["inputs"]:
            if component["kind"] != "funding":
                continue
            rows = json.loads(component["artifact"]["content"])
            self.assertEqual([r["fundingTime"] for r in rows], component["coverage"]["funding_times_ms"])
            self.assertEqual({r["rateType"] for r in rows}, {"Regular"})
            offsets.update(r["fundingTime"] % assembly.HOUR for r in rows)
            count += len(rows)
        self.assertEqual(count, 81)
        self.assertTrue(any(v > 0 for v in offsets))

    def test_task_bound_pins_complete_and_content_bound(self):
        pins = json.loads(self.outputs["task-bound-pins.json"])
        self.assertEqual(set(pins), set("bundle_sha256 spec_sha256 schedule_sha256 cost_spec_sha256 research_id semantic_sha256 lineage_sha256 consumer_node".split()))
        self.assertEqual(pins, self.handoff["pins"])
        self.assertEqual(pins["bundle_sha256"], assembly.sha(self.bundle_raw))
        self.assertEqual(pins["semantic_sha256"], assembly.SEMANTIC_SHA)
        self.assertEqual(pins["consumer_node"], "local-01")
        self.assertEqual(pins["lineage_sha256"], json.loads(self.bundle["spec"]["content"])["parent"]["old_precommit_sha256"])

    def test_semantic_object_matches_controller_hash(self):
        self.assertEqual(assembly.sha(assembly.dump(self.handoff["program_research_semantic_identity"])),
                         self.handoff["program_research_semantic_sha256"])

    def test_old_costs_never_changed_to_pass(self):
        self.assertEqual([self.bundle["execution"][k] for k in ("fee_rate", "base_slippage", "stress_slippage")],
                         ["0.0005", "0.0005", "0.001"])
        self.assertEqual(self.bundle["execution"]["leg_weights"], dict(zip(assembly.PAIRS, ("100", "-50", "-50"))))

    def test_new_semantics_is_governance_candidate_only(self):
        adapter = json.loads(self.outputs["execution-semantics-adapter-v1.json"])
        self.assertEqual(adapter["status"], "GOVERNANCE_CANDIDATE_NOT_ADMITTED")
        self.assertEqual(adapter["proposed_execution"]["funding_boundary"], "(entry_ms,exit_ms]")
        self.assertIsNone(adapter["governance_reopen_receipt"])
        self.assertEqual(adapter["owner_allocation"], "NOT_GRANTED")

    def test_metadata_unknowns_not_fabricated(self):
        projection = json.loads(self.outputs["market-identity-projection-v1.json"])
        for contract in self.bundle["market"]["contracts"]:
            if contract["base"] in ("BTC", "ETH"):
                self.assertIsNone(contract["quantity_step"])
                self.assertIsNone(contract["min_quantity"])
                self.assertIsNone(contract["min_notional"])
        self.assertTrue(all(not scope["current_exchange_metadata_verified"] for scope in projection["scopes"]))
        self.assertEqual(self.bundle["market"]["metadata_source_sha256"],
                         assembly.sha(self.outputs["market-identity-projection-v1.json"]))

    def test_failure_is_not_wrapped_as_quality_pass(self):
        quality = json.loads(self.outputs["quality.json"])
        self.assertEqual(quality["status"], "CORE_QUALITY_FAIL_CLOSED")
        self.assertEqual(quality["core_quality"]["code"], "schema_fields_mismatch")
        self.assertEqual(quality["core_quality"]["field"], "funding")
        self.assertFalse(self.handoff["core_quality_pass"])

    def test_source_and_acquisition_receipt_bound(self):
        for component in self.bundle["inputs"]:
            self.assertEqual(component["source"]["provenance_sha256"], assembly.GUARD_SHA)
            self.assertEqual(component["coverage"]["receipt_sha256"], assembly.GUARD_SHA)
            self.assertGreaterEqual(component["source"]["acquired_at_ms"], self.bundle["window"]["end_ms"])
        provenance = json.loads(self.outputs["provenance.json"])
        self.assertEqual(provenance["guard_receipt"]["sha256"], assembly.GUARD_SHA)
        self.assertIn("null body_sha256", provenance["guard_event_body_hash_limitation"])

    def test_repeated_assembly_is_byte_identical_no_pnl(self):
        with patch.object(assembly.core, "calculate", side_effect=AssertionError("real PnL forbidden")), \
             patch.object(assembly.core, "_leg", side_effect=AssertionError("real leg computation forbidden")):
            self.assertEqual(assembly.make(), self.outputs)

    def test_preimage_mutation_rejected(self):
        original = assembly.read
        def altered(path, expected=None, limit=2 * 1024 * 1024):
            if path.name == "successor-manifest.json":
                raise ValueError("source_hash_mismatch:successor-manifest.json")
            return original(path, expected, limit)
        with patch.object(assembly, "read", altered):
            with self.assertRaisesRegex(ValueError, "source_hash_mismatch"):
                assembly.make()

    def test_write_then_readback_immutable(self):
        with tempfile.TemporaryDirectory(prefix="assembly-custody-", dir=assembly.HERE) as directory:
            with patch.object(assembly, "HERE", Path(directory)):
                assembly.publish(self.outputs)
                assembly.publish(self.outputs, verify=True)
                damaged = dict(self.outputs)
                damaged["task-bound-pins.json"] += b" "
                with self.assertRaisesRegex(ValueError, "immutable_output_conflict"):
                    assembly.publish(damaged)


if __name__ == "__main__":
    unittest.main(verbosity=2)
