"""Explicit offline metadata negatives; no repository business module imports."""
from datetime import datetime
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "entry_contract_under_test", ROOT / "tools/validate_current_entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


class EntryContract(unittest.TestCase):
    def history_fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        index = json.loads((ROOT / "docs/ENTRY_SOURCE_INDEX.json").read_bytes())
        archive = index["historical_document_archive"]
        for row in [*archive["frozen_entries"], archive["prior_author_validation"]]:
            destination = root / row["archive_path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / row["archive_path"], destination)
        return root, index

    def test_history_exact_eleven_originals_and_old_author_record(self):
        root, index = self.history_fixture()
        pins = entry.historical_sources(root, index)
        self.assertEqual(len(pins), 12)
        self.assertEqual(len(index["historical_document_archive"]["frozen_entries"]), 11)
        for row in pins:
            self.assertEqual(hashlib.sha256((root / row["path"]).read_bytes()).hexdigest(), row["sha256"])

    def test_history_manifest_cannot_omit_duplicate_relabel_or_change_original_hash(self):
        root, index = self.history_fixture()
        for operation in ("omit", "duplicate", "relabel", "hash", "base"):
            changed = copy.deepcopy(index)
            archive = changed["historical_document_archive"]
            rows = archive["frozen_entries"]
            if operation == "omit": rows.pop()
            elif operation == "duplicate": rows.append(copy.deepcopy(rows[0]))
            elif operation == "relabel": rows[0]["archive_path"] = "docs/OTHER.md"
            elif operation == "hash": rows[0]["sha256"] = "0" * 64
            else: archive["source_base_commit"] = "0" * 40
            with self.subTest(operation=operation), self.assertRaisesRegex(ValueError, "manifest_identity"):
                entry.historical_sources(root, changed)

    def test_history_missing_changed_or_symlink_original_rejected(self):
        for operation in ("missing", "changed", "symlink"):
            root, index = self.history_fixture()
            row = index["historical_document_archive"]["frozen_entries"][0]
            path = root / row["archive_path"]
            original = path.read_bytes()
            if operation == "missing": path.unlink()
            elif operation == "changed": path.write_bytes(original + b"\n")
            else:
                other = path.with_suffix(".physical")
                other.write_bytes(original)
                path.unlink(); path.symlink_to(other)
            with self.subTest(operation=operation), self.assertRaises((ValueError, OSError)):
                entry.historical_sources(root, index)

    def test_history_old_root_stub_or_alias_is_not_silently_kept(self):
        root, index = self.history_fixture()
        row = index["historical_document_archive"]["frozen_entries"][0]
        original = root / row["old_path"]
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"redirect stub")
        with self.assertRaisesRegex(ValueError, "still_at_current_root"):
            entry.historical_sources(root, index)
        original.unlink(); original.symlink_to(root / "missing")
        with self.assertRaisesRegex(ValueError, "still_at_current_root"):
            entry.historical_sources(root, index)

    def test_history_old_author_record_keeps_its_original_identity(self):
        root, index = self.history_fixture()
        old = index["historical_document_archive"]["prior_author_validation"]
        path = root / old["archive_path"]
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "historical_author_record_identity"):
            entry.historical_sources(root, index)

    def test_current_navigation_still_checks_active_links_and_keeps_legacy_acceptance_frozen(self):
        result = entry.validate(ROOT)
        self.assertTrue(result["ok"], result["issues"])
        self.assertTrue(result["historical_test_bytes_unchanged"])
        self.assertFalse(result["historical_tests_reclassified_as_current_acceptance"])
        self.assertEqual(result["cold_reads_accepted"], 0)
        self.assertEqual(result["scope"], "offline_navigation_and_candidate_only")
        self.assertNotIn("docs/K_PUBLISHED_SOURCE_CANDIDATE.md", entry.ACTIVE_DOCS)
        self.assertIn("docs/HISTORY.md", entry.ACTIVE_DOCS)

    def test_docs_root_exact_twelve_and_original_budget_cap_stays_twelve(self):
        current = list((ROOT / "docs").glob("*.md"))
        self.assertEqual(len(current), 12)
        policy = json.loads((ROOT / "governance/git-file-policy.json").read_bytes())
        self.assertEqual(policy["max_root_navigation"], 12)
        self.assertEqual(len({p.name.casefold() for p in current}), 12)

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
