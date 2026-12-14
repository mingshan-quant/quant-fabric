"""#1335 gap 1: replay of the hourly return rule is causal, non-overlapping and never fills gaps."""
import importlib.util
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('edge', ROOT / 'tools/rule_edge_after_cost.py')
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)

H = E.HOUR_MS
T0 = 1_768_435_200_000 - 1_768_435_200_000 % H
COST = 0.00066


def series(returns, start=100.0):
    out, price = [], start
    for i, r in enumerate(returns):
        price *= 1 + r
        out.append([T0 + i * H, price])
    return out


def run(candles, **kw):
    params = dict(lookback=3, delay=1, threshold=0.0, hold=4, cost=COST)
    params.update(kw)
    return E.replay(candles, **params)


class Replay(unittest.TestCase):
    def test_persistent_trend_clears_cost_and_random_walk_does_not(self):
        rng = random.Random(7)
        regime, trend = [], []
        for _ in range(60):          # alternating 30-hour up and down regimes
            regime.append(1 if len(regime) % 2 == 0 else -1)
        for sign in regime:
            trend += [sign * 0.003 + rng.gauss(0, 0.001) for _ in range(30)]
        noise = [rng.gauss(0, 0.004) for _ in range(1800)]
        up = run({'TREND': series(trend)})['pooled']
        flat = run({'NOISE': series(noise)})['pooled']
        self.assertGreater(up['signals']['mean_net'], 0)
        self.assertTrue(up['mean_gross_clears_cost_multiple']['2'])
        self.assertGreater(up['lift_over_drift'], 0)
        self.assertLess(abs(flat['signals']['mean_gross']), 4 * flat['signals']['stderr'])
        self.assertLess(flat['signals']['mean_net'], flat['signals']['mean_gross'])

    def test_trades_never_overlap_and_match_a_hand_count(self):
        # Constant rise: the rule fires whenever it is free, so trades are back to back.
        rows = series([0.001] * 40)
        got = run({'P': rows}, lookback=3, delay=1, hold=4)['pairs']['P']['signals']
        first = 4                    # needs closes at t-4 (start) .. t-1 (seen)
        last = 39 - 4                # needs close at t+4
        self.assertEqual(got['n'], len(range(first, last + 1, 4)))
        self.assertAlmostEqual(got['mean_gross'], 1.001 ** 4 - 1)

    def test_only_past_closes_decide_and_only_the_exit_close_prices(self):
        rng = random.Random(3)
        base = series([rng.gauss(0, 0.004) for _ in range(300)])
        before = run({'P': base})
        changed = [list(r) for r in base]
        changed[-1][1] *= 5          # the very last close: no decision can see it, one exit may
        after = run({'P': changed})
        self.assertEqual(before['pairs']['P']['signals']['n'], after['pairs']['P']['signals']['n'])
        changed = [list(r) for r in base] + [[base[-1][0] + H, base[-1][1] * 9]]
        extended = run({'P': changed})
        self.assertGreaterEqual(extended['pairs']['P']['signals']['n'], before['pairs']['P']['signals']['n'])

    def test_missing_hour_skips_the_trade_and_is_counted(self):
        rows = series([0.001] * 40)
        del rows[20]
        got = run({'P': rows})['pairs']['P']
        self.assertGreater(got['skipped_for_missing_hours'], 0)
        whole = run({'P': series([0.001] * 40)})['pairs']['P']['signals']['n']
        self.assertLess(got['signals']['n'], whole)
        self.assertAlmostEqual(got['signals']['mean_gross'], 1.001 ** 4 - 1)

    def test_no_signal_reports_none_not_zero(self):
        got = run({'P': series([-0.001] * 40)})['pooled']
        self.assertEqual(got['signals']['n'], 0)
        self.assertIsNone(got['signals']['mean_net'])
        self.assertEqual(set(got['mean_gross_clears_cost_multiple'].values()), {None})

    def test_bad_input_is_refused(self):
        good = series([0.001] * 10)
        bad_rows = {
            'candle_duplicate': good + [good[0]],
            'candle_value': [[T0 + 1, 100.0]],
            'candle_shape': [[T0, '100']],
        }
        for reason, rows in bad_rows.items():
            with self.subTest(reason), self.assertRaises(E.RuleError) as raised:
                run({'P': rows})
            self.assertEqual(str(raised.exception), reason)
        for kw, reason in (({'hold': 0}, 'param_hold'), ({'lookback': True}, 'param_lookback'),
                           ({'delay': -1}, 'param_delay'), ({'threshold': math.nan}, 'param_threshold'),
                           ({'cost': -0.1}, 'param_cost'), ({'cost': 1}, 'param_cost')):
            with self.subTest(reason), self.assertRaises(E.RuleError) as raised:
                run({'P': good}, **kw)
            self.assertEqual(str(raised.exception), reason)

    def test_command_line(self):
        rows = {'P': series([0.001] * 40)}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'c.json'
            path.write_text(json.dumps(rows))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/rule_edge_after_cost.py'), str(path),
                                  '--lookback', '3', '--delay', '1', '--threshold', '0', '--hold', '4',
                                  '--cost', str(COST)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(run(rows))))


if __name__ == '__main__':
    unittest.main()
