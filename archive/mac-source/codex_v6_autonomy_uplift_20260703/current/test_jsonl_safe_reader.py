#!/usr/bin/env python3

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from jsonl_safe_reader import read_jsonl_tail


class JsonlSafeReaderTest(unittest.TestCase):
    def test_known_corruption_is_quarantined_and_optionally_recovered(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = Path(temp_dir) / "sample.jsonl"
            bad = b'{"valid": false, {"recovered": true}'
            ledger.write_bytes(b'{"id": 1}\n' + bad + b"\n" + b'{"id": 2}\n')
            digest = hashlib.sha256(bad).hexdigest()
            index = {
                "quarantined_lines": [
                    {
                        "line_number": 2,
                        "line_sha256": digest,
                        "recovered_object_classification": "COLD_TEST",
                        "recovered_valid_object": {"recovered": True},
                    }
                ]
            }
            ledger.with_name("sample_quarantine_index.json").write_text(
                json.dumps(index), encoding="utf-8"
            )

            skipped = read_jsonl_tail(ledger)
            self.assertEqual([{"id": 1}, {"id": 2}], skipped["records"])
            self.assertEqual([], skipped["errors"])
            self.assertEqual(1, len(skipped["quarantined"]))

            recovered = read_jsonl_tail(ledger, include_recovered=True)
            self.assertIn({"recovered": True}, recovered["records"])

    def test_unknown_corruption_remains_visible(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = Path(temp_dir) / "sample.jsonl"
            ledger.write_text('{"id": 1}\nnot-json\n', encoding="utf-8")
            result = read_jsonl_tail(ledger)
            self.assertEqual([{"id": 1}], result["records"])
            self.assertEqual(1, len(result["errors"]))
            self.assertEqual([], result["quarantined"])


if __name__ == "__main__":
    unittest.main()
