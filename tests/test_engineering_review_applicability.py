import importlib.util
import json
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "tools/engineering_review_applicability.py"
SPEC = importlib.util.spec_from_file_location("applicability", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ApplicabilityTests(unittest.TestCase):
    def setUp(self):
        self.value = {
            "read_only": True, "observed_at_utc": "2026-10-04T19:03:56Z",
            "original_upper": {"exists": True, "sha256": MODULE.UPPER_SHA,
                               "selected": {"authorization": {"native_max_calls": 6},
                                            "expires_at": "2026-10-02T07:27:28Z"}},
            "receiver": {"selected": {"enabled": False}},
            "successor12": {"selected": {"expires_at": "2026-10-07T13:49:29Z"}},
        }

    def test_real_shape_separates_child_from_engineering(self):
        result = MODULE.classify(self.value)
        self.assertEqual(result["status"], "INCOMPATIBLE_FROZEN_RESOURCE_CONTRACT")
        self.assertEqual(len(result["reasons"]), 3)
        self.assertIs(result["research_child_in_date"], True)
        self.assertFalse(any(result["effects"].values()))

    def test_cost_field_does_not_override_expiry(self):
        self.value["original_upper"]["selected"]["authorization"]["native_review_cost_bound"] = {}
        self.assertIn("ORIGINAL_UPPER_ABSOLUTE_WINDOW_EXPIRED", MODULE.classify(self.value)["reasons"])

    def test_present_fields_never_grant(self):
        upper = self.value["original_upper"]["selected"]
        upper["authorization"]["native_review_cost_bound"] = {}
        upper["expires_at"] = "2026-10-08T00:00:00Z"
        self.value["receiver"]["selected"]["enabled"] = True
        result = MODULE.classify(self.value)
        self.assertEqual(result["status"], "OBSERVED_FIELDS_PRESENT_QUALIFICATION_STILL_UNPROVEN")
        self.assertIs(result["current_candidate_can_use_this_legacy_upper"], False)

    def test_null_cost_is_not_usable_permission(self):
        self.value["original_upper"]["selected"]["authorization"]["native_review_cost_bound"] = None
        result = MODULE.classify(self.value)
        self.assertIn("ORIGINAL_UPPER_COST_PERMISSION_NOT_OBJECT", result["reasons"])

    def test_identity_mutation_rejected(self):
        self.value["original_upper"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            MODULE.classify(self.value)

    def test_naive_time_rejected(self):
        self.value["observed_at_utc"] = "2026-10-04T19:03:56"
        with self.assertRaisesRegex(ValueError, "timezone_required"):
            MODULE.classify(self.value)

    def test_wrong_input_rejected(self):
        for value in [None, [], {}, {"read_only": 1}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                MODULE.classify(value)

    def test_missing_resource_not_owner_denial(self):
        self.value["successor12"] = {}
        result = MODULE.classify(self.value)
        self.assertIsNone(result["research_child_in_date"])
        self.assertEqual(result["ordinary_owner_delegation_missing"], "NOT_INFERRED")

    def test_duplicate_json_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            json.loads('{"read_only":true,"read_only":false}', object_pairs_hook=MODULE.object_pairs)


if __name__ == "__main__":
    unittest.main()
