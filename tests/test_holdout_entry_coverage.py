import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from tools.holdout_entry_coverage import check_entry_coverage


class HoldoutEntryCoverageTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "observations.jsonl.gz"

    def write_observation(self, *rows, include_end=True):
        header = dict(kind="HEADER", schema_version=1, engine="2026.10",
                      start="2023-11-02T00:00:00+00:00", end="2023-11-03T00:00:00+00:00")
        raw = b"".join((json.dumps(row) + "\n").encode() for row in (header, *rows))
        if include_end:
            end = dict(kind="END", records=len(rows) + 1, sha256=sha256(raw).hexdigest())
            raw += (json.dumps(end) + "\n").encode()
        compressed = gzip.compress(raw, mtime=0)
        self.path.write_bytes(compressed)
        return sha256(compressed).hexdigest()

    def test_part_fill_and_missing_disposition_do_not_look_like_zero_cost(self):
        pair = "BTC/USDT:USDT"
        first = dict(order_id="1", pair=pair, amount="0.5", filled="0.2", ft_is_entry=True)
        second = dict(first, order_id="2", filled="0")
        outcome = dict(kind="OUTCOME", pair=pair, new_order_ids=[[1, 1], [2, 2]],
                       changed_orders=[dict(trade_id=1, native_order=first),
                                       dict(trade_id=2, native_order=second)],
                       entry_events=[dict(branch="ENTRY_CALL_RETURNED", trade_id=1),
                                     dict(branch="ENTRY_CALL_RETURNED", trade_id=2)])
        disposition = dict(kind="POINT", entry_order_terminations=[dict(
            reason="NATIVE_ENTRY_TIMEOUT", pair=pair, trade_id=1,
            native_order_id=1, native_order=first)])
        report = check_entry_coverage(self.path, self.write_observation(outcome, disposition))
        self.assertEqual(report["unvalued_base_by_pair"], {pair: "0.3"})
        self.assertEqual(report["counts"]["submitted_entry_orders"], 2)
        self.assertEqual(report["counts"]["unobserved_terminations"], 1)
        self.assertEqual(report["counts"]["orders_needing_unfilled_reference"], 1)
        self.assertEqual(report["complete_execution_costs"], "NOT_ESTABLISHED")

    def test_pinned_but_incomplete_observation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "stream integrity failed"):
            check_entry_coverage(self.path, self.write_observation(include_end=False))
