"""Binding tests for LiveAccountRoot._external_flows' window and record checks.

The drawdown stop subtracts deposits and withdrawals. These pin when a cycle
reads nothing, which records are malformed, and where the settling band and
the read window begin and end.
"""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import FLOW_LATE_MS, FLOW_SETTLE_MS, stamp  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

T0 = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
AT = int(T0.timestamp() * 1000)
START = AT - 3_600_000
LOW0 = START - FLOW_LATE_MS


class Reader:
    def __init__(self, records):
        self.records = records
        self.sources = []
        self.calls = []

    def read(self, endpoint, params):
        self.calls.append((endpoint, dict(params)))
        self.sources.append({'endpoint': endpoint})
        return list(self.records) if len(self.calls) == 1 else []


def flow(time, **over):
    row = {'tranId': 1, 'time': time, 'incomeType': 'TRANSFER', 'income': '10', 'asset': 'USDT'}
    row.update(over)
    return row


class ExternalFlowWindow(unittest.TestCase):
    def run_flows(self, records, *, start=START, at=AT):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.gate = SimpleNamespace(flow_cursor=lambda: start, flow_seed_ms=lambda: None)
        reader = Reader(records)
        observed = stamp(datetime.fromtimestamp(at / 1000, timezone.utc))
        return L.LiveAccountRoot._external_flows(root, reader, {'observed_at': observed}), reader

    def test_cursor_at_settled_edge_reads_nothing(self):
        out, reader = self.run_flows([flow(AT - 60_000)], start=AT - FLOW_SETTLE_MS)
        self.assertEqual(reader.calls, [])
        self.assertEqual(out, {'through_ms': AT - FLOW_SETTLE_MS, 'records': [], 'sources': []})

    def test_cursor_one_ms_before_settled_edge_reads(self):
        out, reader = self.run_flows([flow(AT - 60_000)], start=AT - FLOW_SETTLE_MS - 1)
        self.assertEqual(len(reader.calls), 1)
        self.assertEqual(len(out['records']), 1)

    def test_malformed_records_are_binding_errors(self):
        cases = {'list row': ['x'], 'none row': [None], 'type number': [flow(AT - 60_000, incomeType=5)],
                 'type missing': [{'time': AT - 60_000, 'asset': 'USDT'}]}
        for name, records in cases.items():
            with self.subTest(name):
                with self.assertRaises(ReadError) as caught:
                    self.run_flows(records)
                self.assertEqual(caught.exception.args[0], 'live_flow_binding')

    def test_window_start_is_exclusive(self):
        with self.assertRaises(ReadError) as caught:
            self.run_flows([flow(LOW0)])
        self.assertEqual(caught.exception.args[0], 'live_flow_binding')
        out, _ = self.run_flows([flow(LOW0 + 1)])
        self.assertEqual([r['time'] for r in out['records']], [LOW0 + 1])

    def test_window_end_is_inclusive_and_then_settling(self):
        with self.assertRaises(ReadError) as caught:
            self.run_flows([flow(AT + FLOW_SETTLE_MS)])
        self.assertEqual(caught.exception.args[0], 'live_flow_settling')
        with self.assertRaises(ReadError) as caught:
            self.run_flows([flow(AT + FLOW_SETTLE_MS + 1)])
        self.assertEqual(caught.exception.args[0], 'live_flow_binding')

    def test_settling_band_edges(self):
        for time in (AT - FLOW_SETTLE_MS, AT, AT + 1):
            with self.subTest(time=time - AT):
                with self.assertRaises(ReadError) as caught:
                    self.run_flows([flow(time)])
                self.assertEqual(caught.exception.args[0], 'live_flow_settling')
        out, _ = self.run_flows([flow(AT - FLOW_SETTLE_MS - 1)])
        self.assertEqual([r['time'] for r in out['records']], [AT - FLOW_SETTLE_MS - 1])

    def test_out_of_window_non_flow_rows_are_skipped_first(self):
        out, _ = self.run_flows([flow(LOW0 - 5, incomeType='FUNDING_FEE'), flow(AT, asset='BNB'),
                                 flow(AT - 60_000)])
        self.assertEqual([r['time'] for r in out['records']], [AT - 60_000])
        self.assertEqual(out['through_ms'], AT - FLOW_SETTLE_MS)


if __name__ == '__main__':
    unittest.main()
