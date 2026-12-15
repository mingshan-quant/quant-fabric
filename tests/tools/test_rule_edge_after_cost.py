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
                                  '--cost', str(COST), '--trials-total', '1'],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(run(rows))))



class Receipt(unittest.TestCase):
    """What a recomputation on the research host must reproduce: pass, refuse, missing evidence."""

    def test_qualifying_run_is_reproducible_and_charged_twice(self):
        trend = series([0.002] * 40)
        first, again = run({'UP': trend}), run({'UP': [list(row) for row in trend]})
        self.assertEqual(first, again)
        self.assertEqual({k: first['evidence'][k] for k in ('status', 'signals', 'skipped_for_missing_hours')},
                         {'status': 'MEASURED', 'signals': first['pooled']['signals']['n'],
                          'skipped_for_missing_hours': 0})
        self.assertEqual(first['input_sha256'], E.input_sha256({'UP': trend}))
        self.assertEqual(first['tool_sha256'], __import__('hashlib').sha256(
            (ROOT / 'tools/rule_edge_after_cost.py').read_bytes()).hexdigest())
        single, double = first['pooled']['signals'], first['pooled']['double_cost']
        self.assertEqual((double['n'], double['mean_gross']), (single['n'], single['mean_gross']))
        self.assertAlmostEqual(double['mean_net'], single['mean_net'] - COST)
        self.assertEqual(first['trials']['rules'], 1)
        self.assertNotEqual(run({'UP': series([0.002] * 41)})['input_sha256'], first['input_sha256'])

    def test_refused_inputs_produce_no_result(self):
        for candles, reason in (({'X': [[T0, 1.0], [T0, 1.1]]}, 'candle_duplicate'),
                                ({'X': [[T0 + 1, 1.0]]}, 'candle_value'), ({}, 'candles_empty')):
            with self.subTest(reason=reason), self.assertRaisesRegex(E.RuleError, reason):
                run(candles)

    def test_missing_evidence_is_named_not_zero(self):
        quiet = run({'FLAT': series([0.0] * 40)}, threshold=0.01)
        self.assertEqual(quiet['evidence']['status'], 'NO_TRIGGER')
        self.assertIsNone(quiet['pooled']['double_cost']['mean_net'])
        gappy = series([0.002] * 40)
        del gappy[20]
        out = run({'UP': gappy})
        self.assertEqual(out['evidence']['status'], 'MEASURED_WITH_MISSING_HOURS')
        self.assertGreater(out['evidence']['skipped_for_missing_hours'], 0)


class ReviewReplay(unittest.TestCase):
    """The independent replay on #1335: missing data is not "did not fire", one window rule, one run binding."""

    GAP = [100, 102, 101, 104, 105, None, 108]

    def gap(self):
        return {'X': [[T0 + i * H, v] for i, v in enumerate(self.GAP) if v is not None]}

    def test_fired_signal_with_missing_exit_is_missing_evidence_not_no_trigger(self):
        out = run(self.gap(), lookback=3, delay=1, threshold=0.01, hold=1)
        ev = out['evidence']
        self.assertEqual(ev['status'], 'MISSING_EVIDENCE')
        self.assertEqual((ev['signals'], ev['untriggered'], ev['missing_hold_after_trigger']), (0, 0, 1))
        self.assertEqual(ev['fired_but_unmeasured'], 1)
        self.assertIsNone(out['pooled']['signals']['mean_gross'])
        quiet = run({'X': series([0.0] * 12)}, threshold=0.01)['evidence']
        self.assertEqual((quiet['status'], quiet['untriggered'], quiet['skipped_for_missing_hours']),
                         ('NO_TRIGGER', quiet['evaluated'], 0))
        self.assertGreater(quiet['evaluated'], 0)

    def test_signal_open_when_the_data_ends_is_counted_apart(self):
        rows = series([0.0] * 5 + [0.02, 0.0])
        out = run({'X': rows}, threshold=0.01, hold=4)
        ev = out['evidence']
        self.assertEqual((ev['signals'], ev['censored_at_end_after_trigger'], ev['status']),
                         (0, 1, 'MISSING_EVIDENCE'))
        trend = run({'X': series([0.002] * 40)})['evidence']
        self.assertEqual((trend['status'], trend['censored_at_end_after_trigger']), ('MEASURED', 1))

    def test_drift_and_trades_share_the_complete_window_rule(self):
        out = run(self.gap(), lookback=3, delay=1, threshold=0.01, hold=2)
        self.assertEqual(out['pooled']['drift']['n'], 3)    # (0,2) (1,3) (2,4); (4,6) crosses the gap
        full = {'X': [[T0 + i * H, v] for i, v in enumerate([100, 102, 101, 104, 105, 106, 108])]}
        self.assertEqual(run(full, hold=2)['pooled']['drift']['n'], 5)

    def test_duplicate_json_keys_are_refused_at_every_level(self):
        with tempfile.TemporaryDirectory() as folder:
            for text in ('{"X": [[%d, 1.0]], "X": [[%d, 2.0]]}' % (T0, T0),
                         '{"X": [[%d, 1.0]], "Y": {"a": 1, "a": 2}}' % T0):
                path = Path(folder) / 'c.json'
                path.write_text(text)
                with self.subTest(text=text), self.assertRaisesRegex(E.RuleError, 'json_duplicate_key'):
                    E.load_candles(path)
                cli = subprocess.run([sys.executable, str(ROOT / 'tools/rule_edge_after_cost.py'), str(path),
                                      '--lookback', '3', '--threshold', '0', '--hold', '1', '--cost', '0.001',
                                      '--trials-total', '1'], capture_output=True, text=True)
                self.assertNotEqual(cli.returncode, 0)
                self.assertIn('json_duplicate_key', cli.stderr)

    def test_one_run_binds_parameters_cost_sample_and_trial_count(self):
        rows = {'UP': series([0.002] * 40)}
        base = run(rows)
        self.assertEqual(base['params']['trials_total'], 1)
        self.assertEqual(base['sample'], dict(first_open_ms=T0, last_open_ms=T0 + 39 * H, pairs=1, candles=40))
        dearer = run(rows, cost=0.003)
        self.assertEqual((dearer['input_sha256'], dearer['tool_sha256']), (base['input_sha256'], base['tool_sha256']))
        self.assertNotEqual(dearer['run_sha256'], base['run_sha256'])
        self.assertEqual(dearer['cost_dependency']['breakeven_round_trip_cost'],
                         base['pooled']['signals']['mean_gross'])
        self.assertNotEqual(run(rows, trials_total=7)['run_sha256'], base['run_sha256'])
        self.assertEqual(run(rows, trials_total=7)['trials']['trials_total'], 7)
        self.assertEqual(run(rows)['run_sha256'], base['run_sha256'])
        for bad in (0, True, 1.0):
            with self.subTest(bad=bad), self.assertRaisesRegex(E.RuleError, 'param_trials_total'):
                run(rows, trials_total=bad)


class ReviewEvaluable(unittest.TestCase):
    """Second replay on #1335: too little history is not silence, and a mixed run names each pair's reason."""

    SHORT = {'A': [[T0 + i * H, v] for i, v in enumerate([100, 102, 101, 104])]}

    def test_too_little_history_is_not_evaluable_not_no_trigger(self):
        out = run(self.SHORT, lookback=3, delay=1, threshold=0.01, hold=1, cost=0.00066)
        ev = out['evidence']
        self.assertEqual((ev['status'], ev['evaluated'], ev['untriggered'], ev['insufficient_history']),
                         ('NOT_EVALUABLE', 0, 0, 4))
        self.assertEqual(ev['pairs_by_status'], {'NOT_EVALUABLE': ['A']})

    def test_a_mixed_run_names_each_pair_and_is_not_silence(self):
        quiet = series([0.0] * 12)
        mixed = run(dict(self.SHORT, B=quiet), lookback=3, delay=1, threshold=0.01, hold=1)
        self.assertEqual(mixed['evidence']['status'], 'MISSING_EVIDENCE')
        self.assertEqual(mixed['evidence']['pairs_by_status'], {'NOT_EVALUABLE': ['A'], 'NO_TRIGGER': ['B']})
        self.assertEqual((mixed['pairs']['A']['status'], mixed['pairs']['B']['status']), ('NOT_EVALUABLE', 'NO_TRIGGER'))
        silent = run({'B': quiet, 'C': [list(r) for r in quiet]}, threshold=0.01)['evidence']
        self.assertEqual((silent['status'], silent['pairs_by_status']), ('NO_TRIGGER', {'NO_TRIGGER': ['B', 'C']}))

    def test_signals_beside_an_unevaluable_pair_are_partial(self):
        out = run(dict(self.SHORT, UP=series([0.002] * 40)), lookback=3, delay=1, threshold=0.0, hold=4)
        self.assertGreater(out['evidence']['signals'], 0)
        self.assertEqual(out['evidence']['status'], 'MEASURED_PARTIAL')
        self.assertEqual(out['pairs']['UP']['status'], 'MEASURED')

    def test_cost_multiples_have_one_key_each_and_no_repeats(self):
        rows = {'UP': series([0.002] * 40)}
        self.assertEqual(list(run(rows, multiples=(1, 1.5, 2.0))['pooled']['mean_gross_clears_cost_multiple']),
                         ['1', '1.5', '2'])
        for multiples in ((1, 1), (1, 1.0), (2, 2.00)):
            with self.subTest(multiples=multiples), self.assertRaisesRegex(E.RuleError, 'param_multiples_duplicate'):
                run(rows, multiples=multiples)
        for multiples in ((), (0,), (True,), (math.nan,), (-1,), '12'):
            with self.subTest(multiples=multiples), self.assertRaisesRegex(E.RuleError, 'param_multiples$'):
                run(rows, multiples=multiples)


if __name__ == '__main__':
    unittest.main()
