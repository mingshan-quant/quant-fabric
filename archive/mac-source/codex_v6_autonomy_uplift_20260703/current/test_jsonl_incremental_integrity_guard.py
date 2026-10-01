#!/usr/bin/env python3

import tempfile
import unittest
from pathlib import Path

from jsonl_incremental_integrity_guard import scan_file


class JsonlIncrementalIntegrityGuardTest(unittest.TestCase):
    def test_incremental_offset_does_not_skip_new_first_line(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = Path(temp_dir) / "ledger.jsonl"
            ledger.write_text('{"id": 1}\n', encoding="utf-8")
            first = scan_file(ledger, {})
            self.assertEqual("ok", first["status"])
            self.assertEqual(1, first["validated_lines"])

            with ledger.open("a", encoding="utf-8") as handle:
                handle.write('{"id": 2}\n')
            second = scan_file(ledger, first)
            self.assertEqual("ok", second["status"])
            self.assertEqual(1, second["validated_lines"])

    def test_partial_line_waits_for_completion(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = Path(temp_dir) / "ledger.jsonl"
            ledger.write_text('{"id": 1}\n{"id"', encoding="utf-8")
            first = scan_file(ledger, {})
            self.assertEqual("ok", first["status"])
            self.assertEqual(1, first["validated_lines"])
            self.assertLess(first["offset"], first["size_bytes"])

            with ledger.open("a", encoding="utf-8") as handle:
                handle.write(': 2}\n')
            second = scan_file(ledger, first)
            self.assertEqual("ok", second["status"])
            self.assertEqual(1, second["validated_lines"])


if __name__ == "__main__":
    unittest.main()
