"""Derived closed-day source preserves the sealed source and cutoff semantics."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'core/producer'), str(ROOT)]
import closed_day_source as C


class ClosedDaySourceTest(unittest.TestCase):
    def test_cutoff_excludes_future_prices_and_funding(self):
        hour = 3_600_000
        start = C.P.clock('2026-12-05T00:00:00Z')
        cutoff = start + 23 * hour
        ms = np.arange(start, start + 24 * hour, hour)
        series = np.arange(24, dtype=float).reshape(24, 1) + 1
        events = [(np.array([cutoff - 1, cutoff, cutoff + 1]),
                   np.array([.01, .02, .03]), np.array([1., 2., 3.]))]
        data = (ms, series.copy(), series.copy(), series.copy(), events,
                np.ones((24, 1), dtype=bool),
                {'settlement_mark': {'exact': 3}, 'kept': ['BTCUSDT']})
        doc = {'symbols': ['BTCUSDT'], 'start': '2026-12-05', 'end': '2026-12-06',
               'source_root': '/source'}
        with patch.object(C, 'validate'), patch.object(C, 'exact_index', return_value=b'index'), \
             patch('panel_from_pit.load_closed_days', return_value=data):
            def load():
                return C.load(doc, '/runtime', start='2026-12-05T00:00:00Z',
                              end='2026-12-05T23:00:00Z', symbols=['BTCUSDT'],
                              reserved=[], exact_settlements=b'index')
            result = load()
            self.assertEqual(len(result[0]), 23)
            self.assertEqual(result[4][0][0].tolist(), [cutoff - 1])
            before = result[1].copy()
            data[1][-1, 0] = 999
            data[4][0][1][-1] = 999
            np.testing.assert_array_equal(load()[1], before)
            data[1][0, 0] = 999
            self.assertNotEqual(load()[1][0, 0], before[0, 0])
            with self.assertRaisesRegex(ValueError, 'closed_day_source_binding'):
                C.load(doc, '/runtime', start='2026-12-05T00:00:00Z',
                       end='2026-12-05T23:00:00Z', symbols=['BTCUSDT'],
                       reserved=[], exact_settlements=b'changed')

    def test_source_identity_and_restart_rejects_changed_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / 'source.json'
            raw = json.dumps({'source_root': str(root)}).encode()
            path.write_bytes(raw)
            ref = {'sha256': hashlib.sha256(raw).hexdigest()}
            C.store(root, raw)
            with patch.object(C, 'validate'):
                self.assertEqual(C.resolve(ref, root, root, root)['source_root'], str(root))
                self.assertEqual(C.resolve(ref, root, root, root)['source_root'], str(root))
                C.store(root, raw)
                (root / 'closed-day-sources' / (ref['sha256'] + '.json')).write_bytes(raw + b' ')
                with self.assertRaisesRegex(ValueError, 'closed_day_source_changed'):
                    C.resolve(ref, root, root, root)


if __name__ == '__main__':
    unittest.main()
