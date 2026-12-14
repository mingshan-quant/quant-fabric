"""#1335 gap 7: trades that fire together and move together count as fewer bets."""
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('concurrency', ROOT / 'tools/signal_concurrency.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
H = C.HOUR_MS


def basket(common_weight, hours=300, size=5, seed=7):
    rng = random.Random(seed)
    rows = []
    for h in range(hours):
        market = rng.gauss(0, 1)
        for k in range(size):
            own = rng.gauss(0, 1)
            ret = 0.01 * (common_weight * market + (1 - common_weight ** 2) ** 0.5 * own)
            rows.append(dict(pair=f'P{k}', entry_ms=h * 10 * H, exit_ms=h * 10 * H + 4 * H, ret=ret))
    return rows


class Measure(unittest.TestCase):
    def test_same_move_baskets_count_as_about_one_bet_each(self):
        got = C.measure(basket(0.95))
        self.assertGreater(got['within_hour_correlation'], 0.8)
        self.assertLess(got['effective_bets'], 300 * 1.3)
        self.assertGreater(got['largest_hour_vol_multiple'], 1.9)
        self.assertEqual(got['share_in_simultaneous'], 1)

    def test_independent_signals_keep_their_count(self):
        got = C.measure(basket(0.0))
        self.assertLess(abs(got['within_hour_correlation']), 0.1)
        self.assertGreater(got['effective_bets'], 1500 * 0.8)

    def test_one_trade_per_hour_has_nothing_to_correlate(self):
        rows = [dict(pair='A', entry_ms=h * H, exit_ms=h * H + H, ret=0.001 * (h % 3 - 1)) for h in range(10)]
        got = C.measure(rows)
        self.assertEqual(got['status'], 'NO_SIMULTANEOUS_TRADES')
        self.assertIsNone(got['effective_bets'])
        self.assertEqual(got['max_open_at_once'], 1)  # exit at t sorts before the next entry at t

    def test_overlap_counted_across_entry_hours(self):
        rows = [dict(pair='A', entry_ms=0, exit_ms=5 * H, ret=0.01),
                dict(pair='B', entry_ms=H, exit_ms=6 * H, ret=0.02),
                dict(pair='C', entry_ms=2 * H, exit_ms=3 * H, ret=-0.01)]
        self.assertEqual(C.measure(rows)['max_open_at_once'], 3)

    def test_bad_input_is_refused(self):
        good = dict(pair='A', entry_ms=0, exit_ms=H, ret=0.01)
        for rows, reason in (([], 'trades_empty'),
                             ([good, dict(good)], 'trade_duplicate'),
                             ([dict(good, exit_ms=0)], 'trade_times'),
                             ([dict(good, ret=True)], 'trade_ret'),
                             ([dict(good, ret=float('nan'))], 'trade_ret'),
                             ([{'pair': 'A'}], 'trade_shape')):
            with self.assertRaises(C.ConcurrencyError) as caught:
                C.measure(rows)
            self.assertEqual(str(caught.exception), reason)

    def test_cli_prints_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'trades.json'
            path.write_text(json.dumps(basket(0.5, hours=40)))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/signal_concurrency.py'), str(path)],
                                 capture_output=True, text=True, check=True).stdout
        got = json.loads(out)
        self.assertEqual(got['schema'], C.SCHEMA)
        self.assertEqual(got['trades'], 200)


if __name__ == '__main__':
    unittest.main()
