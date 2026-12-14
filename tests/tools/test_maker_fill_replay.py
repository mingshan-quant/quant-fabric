"""#1335 gap 3: post-only fills need price to trade through, and carry the move that filled them."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('makerfill', ROOT / 'tools/maker_fill_replay.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
MIN = M.MINUTE_MS


def bars(closes, lows=None, highs=None):
    lows = lows or closes
    highs = highs or closes
    return [[k * MIN, c, max(c, highs[k]), min(c, lows[k]), c] for k, c in enumerate(closes)]


class Replay(unittest.TestCase):
    def run_one(self, candles, **kw):
        kw = dict(dict(hold=3, wait=1, every=10, maker_fee=0.0002, taker_fee=0.0005), **kw)
        return M.replay(candles, **kw)

    def test_dip_through_fills_and_keeps_the_offset(self):
        got = self.run_one({'A': bars([100, 100, 101, 102], lows=[100, 99.8, 101, 102])}, offset_bp=10)
        self.assertEqual(got['decisions'], 1)
        self.assertEqual(got['fill_rate_strict'], 1)
        self.assertAlmostEqual(got['taker_net_per_decision'], 0.02 - 0.001)
        self.assertAlmostEqual(got['maker_net_per_fill_strict'], 102 / 99.9 - 1 - 0.0007)
        self.assertGreater(got['maker_net_per_decision_strict'], got['taker_net_per_decision'])

    def test_touch_alone_is_only_the_optimistic_bound(self):
        got = self.run_one({'A': bars([100, 100, 101, 102], lows=[100, 99.9, 101, 102])}, offset_bp=10)
        self.assertEqual(got['fill_rate_strict'], 0)
        self.assertEqual(got['fill_rate_touch'], 1)
        self.assertEqual(got['maker_net_per_decision_strict'], 0)
        self.assertGreater(got['maker_net_per_decision_touch'], 0)

    def test_fills_come_from_the_falling_pair(self):
        candles = {'Down': bars([100, 99.5, 99, 98]), 'Up': bars([100, 100.5, 101, 102])}
        got = self.run_one(candles)
        self.assertEqual(got['fill_rate_strict'], 0.5)
        self.assertAlmostEqual(got['adverse_selection_strict'], -0.02)
        self.assertLess(got['maker_net_per_decision_strict'], got['taker_net_per_decision'])

    def test_short_side_mirrors_long(self):
        got = self.run_one({'A': bars([100, 100, 99, 98], highs=[100, 100.2, 99, 98])}, side='short', offset_bp=10)
        self.assertEqual(got['fill_rate_strict'], 1)
        self.assertAlmostEqual(got['taker_net_per_decision'], 0.02 - 0.001)
        self.assertAlmostEqual(got['maker_net_per_fill_strict'], -(98 / 100.1 - 1) - 0.0007)

    def test_missing_minute_skips_the_decision(self):
        rows = bars([100, 100, 101, 102])
        del rows[2]
        with self.assertRaises(M.ReplayError) as caught:
            self.run_one({'A': rows})
        self.assertEqual(str(caught.exception), 'no_complete_window')
        rows = bars([100, 100, 101, 102] + [102] * 10 + [100, 101, 102, 103])
        del rows[2]
        got = self.run_one({'A': rows}, every=1)
        self.assertGreater(got['skipped_for_missing_minutes'], 0)

    def test_bad_input_is_refused(self):
        good = bars([100, 100, 101, 102])
        for candles, kw, reason in (({}, {}, 'candles_empty'),
                                    ({'A': good + [good[0]]}, {}, 'candle_duplicate'),
                                    ({'A': [[0, 100, 99, 100, 100]]}, {}, 'candle_value'),
                                    ({'A': [[0, 100, 101, 99]]}, {}, 'candle_shape'),
                                    ({'A': good}, dict(hold=1), 'param_hold_not_after_wait'),
                                    ({'A': good}, dict(side='flat'), 'param_side'),
                                    ({'A': good}, dict(offset_bp=True), 'param_offset_bp')):
            with self.assertRaises(M.ReplayError) as caught:
                self.run_one(candles, **kw)
            self.assertEqual(str(caught.exception), reason)

    def test_cli_prints_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'c.json'
            path.write_text(json.dumps({'A': bars([100, 100, 101, 102], lows=[100, 99.8, 101, 102])}))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/maker_fill_replay.py'), str(path),
                                  '--hold', '3', '--offset-bp', '10'], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out)['fill_rate_strict'], 1)


if __name__ == '__main__':
    unittest.main()
