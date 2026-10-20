"""Explicit offline metadata negatives; no repository business module imports."""
from datetime import datetime
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "entry_contract_under_test", ROOT / "tools/validate_current_entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


class EntryContract(unittest.TestCase):
    def dynamic(self, when, digest="a" * 64):
        return {"kind": "dynamic_projection", "authority_file_id": entry.CURRENT_ID,
                "source_sha256": digest, "source_observed_utc": when}

    def test_boundary_exactly_two_hours_is_not_over_two_hours(self):
        value = entry.projection_freshness(self.dynamic("2026-10-20T00:00:00Z"),
                                          self.dynamic("2026-10-20T02:00:00Z"))
        self.assertEqual(value["status"], "WITHIN_2H")

    def test_stale_dynamic_projection_is_actionable(self):
        value = entry.projection_freshness(self.dynamic("2026-10-20T00:00:00Z"),
                                          self.dynamic("2026-10-20T02:00:01Z", "b" * 64))
        self.assertEqual(value["status"], "ALERT_STALE_OVER_2H")

    def test_static_tag_does_not_age_against_current_clock(self):
        value = entry.projection_freshness(
            {"kind": "static_tag", "source_commit": entry.BASE}, {})
        self.assertEqual(value["status"], "STATIC_TAG_NOT_COMPARED_WITH_CURRENT_CLOCK")

    def test_static_commit_cannot_be_a_moving_branch(self):
        with self.assertRaises(ValueError):
            entry.projection_freshness({"kind": "static_tag", "source_commit": "main"}, {})

    def test_other_authority_cannot_refresh_projection(self):
        current = self.dynamic("2026-10-20T00:00:00Z")
        current["authority_file_id"] = "different-file"
        with self.assertRaises(ValueError):
            entry.projection_freshness(self.dynamic("2026-10-20T00:00:00Z"), current)

    def test_unknown_or_naive_time_cannot_look_fresh(self):
        for bad in (None, "UNKNOWN", "2026-10-20T00:00:00", "2026-10-20T08:00:00+08:00"):
            with self.subTest(bad=bad), self.assertRaises((ValueError, TypeError)):
                entry.projection_freshness(self.dynamic(bad), self.dynamic("2026-10-20T02:00:00Z"))

    def test_future_cut_cannot_look_fresh(self):
        with self.assertRaises(ValueError):
            entry.projection_freshness(self.dynamic("2026-10-20T02:00:01Z"),
                                      self.dynamic("2026-10-20T02:00:00Z"))

    def test_missing_digest_cannot_prove_source_identity(self):
        with self.assertRaises(ValueError):
            entry.projection_freshness(self.dynamic("2026-10-20T00:00:00Z", ""),
                                      self.dynamic("2026-10-20T02:00:00Z"))

    def test_projection_kind_requires_explicit_classification(self):
        with self.assertRaises(ValueError):
            entry.projection_freshness({}, {})

    def test_reader_rejects_traversal_symlink_and_oversize(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / "plain").write_bytes(b"public fixture")
            (root / "link").symlink_to(root / "plain")
            for name, cap in (("../outside", 100), ("link", 100), ("plain", 2)):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    entry.source_file(root, name, cap)


if __name__ == "__main__":
    unittest.main()
