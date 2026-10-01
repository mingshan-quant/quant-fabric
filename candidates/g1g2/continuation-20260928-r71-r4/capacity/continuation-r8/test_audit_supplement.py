import copy
import json
import unittest

import audit_supplement as a

ENGINE = (a.HERE.parents[2] / "continuation-20260928-r71-r3" / "consumer-proof" / "semantic_edges.py").read_bytes()


class SupplementalTests(unittest.TestCase):
    def inspect(self, raw, **kwargs):
        return a.diagnostic_json(raw, ENGINE, **kwargs)

    def row(self, path="/fixture/cache-a/file"):
        return {"path": path, "dev": 1, "ino": 2, "nlink": 2, "blocks": 8, "size": 4096,
                "ctime_ns": 100, "mtime_ns": 99, "sha256": "a" * 64,
                "regular_file": True, "protected": False, "read_required": False}

    def test_high_cardinality_complete_but_original_veto_still_blocks(self):
        raw = json.dumps({"records": [0] * 200001}).encode()
        result = self.inspect(raw)
        self.assertTrue(result["complete_diagnostic"])
        self.assertEqual(result["production_veto"], "audit_json_node_budget")
        self.assertFalse(result["audit_only_qualified"])
        self.assertEqual(result["qualified_edges"], [])

    def test_tail_recovery_and_execution_markers_never_sampled_away(self):
        for tail in ({"restore": "/fixture/preimage"}, {"note": "run next job"}, {"source": "/x/a.py"}):
            result = self.inspect(json.dumps([0] * 200001 + [tail]).encode())
            self.assertGreater(result["marker_count"], 0)
            self.assertTrue(result["complete_diagnostic"])

    def test_budget_is_unknown(self):
        self.assertEqual(self.inspect(b"[1,2]", max_nodes=2)["status"], "UNKNOWN_NODE_OR_DEPTH_BUDGET")
        self.assertEqual(self.inspect(b" " * (32 * 1024 * 1024 + 1))["status"], "UNKNOWN_BYTE_BUDGET")

    def test_invalid_utf8_exact_identity_and_offset(self):
        raw = b'{"x":"\xff"}'
        result = self.inspect(raw)
        self.assertEqual(result["status"], "INVALID_UTF8")
        self.assertEqual(result["byte_offset"], 6)
        locator = a.history_locator("/fixture/historical.json", a.projector.sha(raw), raw)
        self.assertEqual(locator["status"], "SUPPLIED_BYTES_MATCH_HISTORICAL_PIN")
        self.assertFalse(locator["original_path_opened"])
        self.assertFalse(locator["restore_qualified"])
        self.assertEqual(a.history_locator("/fixture/historical.json", "0" * 64, raw)["status"], "HASH_MISMATCH")

    def test_duplicate_nonfinite_truncated_depth(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{', b'{"x":1e999}'):
            self.assertIn("REJECTED", self.inspect(raw)["status"])
        self.assertIn("BUDGET", self.inspect(b"[" * 130 + b"0" + b"]" * 130)["status"])

    def test_escaped_pointer_and_literal_are_not_reader_proof(self):
        result = self.inspect(b'{"a/b~c":"/fixture/old"}', children=("/fixture/old",))
        self.assertEqual(result["mentions"][0]["pointer"], "/a~1b~0c")
        self.assertFalse(result["audit_only_qualified"])

    def test_output_location_bound_never_claims_complete_locations(self):
        result = self.inspect(json.dumps([{"restore": 0}] * 40).encode())
        self.assertEqual(result["marker_count"], 40)
        self.assertEqual(len(result["markers"]), 32)
        self.assertFalse(result["locations_complete"])

    def test_engine_drift_rejected(self):
        with self.assertRaisesRegex(ValueError, "pin_mismatch"):
            a.diagnostic_json(b"{}", ENGINE + b"\n")

    def test_outside_hardlink_credits_zero(self):
        result = a.link_accounting([self.row()])
        self.assertEqual(result["potential_allocated_bytes"], 0)

    def test_cross_target_inode_deduplicated_and_never_actual_release(self):
        result = a.link_accounting([self.row(), self.row("/fixture/cache-b/file")])
        self.assertEqual(result["potential_allocated_bytes"], 4096)
        self.assertIsNone(result["actual_released_bytes"])
        self.assertFalse(result["deletion_authorized"])

    def test_retained_read_required_strong_in_both_orders(self):
        for field in ("protected", "read_required"):
            first, second = self.row(), self.row("/fixture/cache-b/file")
            second[field] = True
            for rows in ([first, second], [second, first]):
                self.assertEqual(a.link_accounting(rows)["potential_allocated_bytes"], 0)

    def test_link_drift_duplicate_name_and_unknown_protection_rejected(self):
        for field in ("nlink", "ctime_ns", "blocks", "mtime_ns", "size", "sha256"):
            other = self.row("/fixture/cache-b/file")
            other[field] = "b" * 64 if field == "sha256" else other[field] + 1
            with self.assertRaises(ValueError):
                a.link_accounting([self.row(), other])
        with self.assertRaises(ValueError):
            a.link_accounting([self.row(), self.row()])
        unknown = copy.deepcopy(self.row())
        del unknown["protected"]
        with self.assertRaises(ValueError):
            a.link_accounting([unknown])

    def test_current_retained_capacity_and_two_cache_gap(self):
        with self.assertRaises(ValueError):
            a.capacity_gap(0, 0, 0)
        result = a.capacity_gap(31924109312, 8022142976, 1695825920)
        self.assertEqual(result["gap_bytes"], 1964420096)
        self.assertEqual(result["remaining_even_at_upper_estimate"], 268594176)
        self.assertFalse(result["target_met_observed"])
        self.assertEqual(a.capacity_gap(31924109312, 8022142976, 654610432)["remaining_even_at_upper_estimate"], 1309809664)


if __name__ == "__main__":
    unittest.main()
