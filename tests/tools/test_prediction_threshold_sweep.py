"""#1335 gap 2: calibrated thresholds are fitted on earlier rows only and judged on later ones."""
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('sweep', ROOT / 'tools/prediction_threshold_sweep.py')
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

COST = 0.00066
T0 = 1_768_435_200_000


def rows(n=2000, *, scale=4.0, seed=11, slope_sign=1):
    """An overconfident model: pred = scale * true edge; realized = true edge + noise."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        true = rng.gauss(0, 0.0006)
        out.append(dict(t_ms=T0 + i * 60_000, pair='ETH/USDT:USDT', pred=slope_sign * scale * true,
                        realized=true + rng.gauss(0, 0.0015)))
    return out


def sweep(data, **kw):
    """Minute rows whose realized return is known one minute later."""
    kw.setdefault('horizon_ms', 60_000)
    return S.sweep(data, **kw)


class Sweep(unittest.TestCase):
    def test_raw_breakeven_loses_and_a_calibrated_threshold_does_better(self):
        got = sweep(rows(), cost=COST)
        self.assertEqual(got['calibration']['status'], 'FITTED')
        self.assertAlmostEqual(got['calibration']['b'], 0.25, delta=0.06)
        raw, two = got['raw_breakeven'], got['calibrated']['2']
        self.assertLess(raw['mean_net'], 0)
        self.assertGreater(raw['n'], two['n'])
        self.assertGreater(two['mean_net'], raw['mean_net'])
        self.assertEqual(got['fit_rows'] + got['test_rows'], 2000)

    def test_later_rows_never_move_the_fit(self):
        base = rows()
        changed = [dict(r) for r in base]
        for r in changed[1500:]:
            r['realized'] = -r['realized']
        a, b = sweep(base, cost=COST)['calibration'], sweep(changed, cost=COST)['calibration']
        self.assertEqual((a['a'], a['b']), (b['a'], b['b']))

    def test_inverted_model_gets_no_calibrated_trade(self):
        got = sweep(rows(slope_sign=-1), cost=COST)
        self.assertEqual(got['calibration']['status'], 'SLOPE_NOT_POSITIVE_NO_CALIBRATED_TRADE')
        self.assertEqual({arm['n'] for arm in got['calibrated'].values()}, {0})
        self.assertIsNone(got['calibrated']['1']['mean_net'])

    def test_too_few_fit_rows_is_unavailable_not_zero(self):
        got = sweep(rows(40), cost=COST)
        self.assertEqual(got['calibration']['status'], 'UNAVAILABLE')
        self.assertEqual(got['calibrated'], {})

    def test_bad_input_is_refused(self):
        cases = {
            'row_duplicate': lambda r: r.append(dict(r[0])),
            'row_pred': lambda r: r[0].update(pred=float('nan')),
            'row_realized': lambda r: r[0].update(realized=True),
            'row_ids': lambda r: r[0].update(t_ms='1'),
            'row_fields': lambda r: r[0].pop('pred'),
        }
        for reason, change in cases.items():
            data = rows(100)
            change(data)
            with self.subTest(reason), self.assertRaises(S.SweepError) as raised:
                sweep(data, cost=COST)
            self.assertEqual(str(raised.exception), reason)
        for kw, reason in (({'cost': -1}, 'param_cost'), ({'split': 1}, 'param_split')):
            with self.subTest(reason), self.assertRaises(S.SweepError) as raised:
                sweep(rows(100), **dict(dict(cost=COST), **kw))
            self.assertEqual(str(raised.exception), reason)
        with self.assertRaises(S.SweepError):
            sweep([rows(1)[0]], cost=COST)

    def test_command_line(self):
        data = rows(300)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'r.json'
            path.write_text(json.dumps(data))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/prediction_threshold_sweep.py'), str(path),
                                  '--cost', str(COST), '--horizon-ms', '60000', '--trials-total', '1'],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(sweep(data, cost=COST))))



class Receipt(unittest.TestCase):
    """What a recomputation on the research host must reproduce: pass, refuse, missing evidence."""

    def test_qualifying_run_is_reproducible_and_charged_twice(self):
        base = rows()
        got, again = sweep(base, cost=COST), sweep([dict(r) for r in base], cost=COST)
        self.assertEqual(got, again)
        self.assertEqual(got['input_sha256'], S.input_sha256(base))
        self.assertEqual(got['tool_sha256'], __import__('hashlib').sha256(
            (ROOT / 'tools/prediction_threshold_sweep.py').read_bytes()).hexdigest())
        self.assertEqual(got['trials']['arms_judged_on_test'], 5)
        self.assertEqual(got['evidence'], {'status': 'MEASURED', 'untriggered_arms': [], 'calibration': 'FITTED'})
        for arm in [got['raw_breakeven'], *got['calibrated'].values()]:
            self.assertAlmostEqual(arm['mean_net_at_double_cost'], arm['mean_net'] - COST)
        changed = [dict(r) for r in base]
        changed[0]['realized'] += 1e-9
        self.assertNotEqual(sweep(changed, cost=COST)['input_sha256'], got['input_sha256'])

    def test_refused_inputs_produce_no_result(self):
        dup = rows(10) + rows(10)[:1]
        for bad, reason in ((dup, 'row_duplicate'), ([], 'rows_empty'),
                            ([dict(t_ms=T0, pair='X', pred='nan', realized=0.0)], 'row_pred')):
            with self.subTest(reason=reason), self.assertRaisesRegex(S.SweepError, reason):
                sweep(bad, cost=COST)

    def test_missing_evidence_is_named_not_zero(self):
        inverted = sweep(rows(slope_sign=-1), cost=COST)
        self.assertEqual(inverted['evidence']['untriggered_arms'], ['calibrated_1', 'calibrated_1.5',
                                                                    'calibrated_2', 'calibrated_3'])
        quiet = sweep([dict(r, pred=0.0) for r in rows(40)], cost=COST)
        self.assertEqual(quiet['evidence']['status'], 'NO_TRIGGER')
        self.assertEqual(quiet['evidence']['untriggered_arms'], ['raw_breakeven'])
        self.assertIsNone(quiet['raw_breakeven']['mean_net_at_double_cost'])


HOUR = 3_600_000


def hourly(n=80, seed=5):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        pred = rng.gauss(0, 0.002)
        out.append(dict(t_ms=T0 + i * HOUR, pair='BTC/USDT:USDT', pred=pred, realized=0.4 * pred + rng.gauss(0, 0.0004)))
    return out


class ReviewCalibration(unittest.TestCase):
    """The independent replay on #1335: a label that matures after the cut is not visible to the fit."""

    def run4h(self, data, **kw):
        return S.sweep(data, cost=COST, horizon_ms=4 * HOUR, **kw)

    def test_labels_maturing_after_the_cut_never_move_the_fit(self):
        base = hourly()
        got = self.run4h(base)
        self.assertEqual(got['split_at_ms'], T0 + 40 * HOUR)
        self.assertEqual((got['fit_rows'], got['embargoed_rows'], got['test_rows']), (37, 3, 40))
        self.assertEqual(got['sample']['fit_last_label_matured_ms'], got['split_at_ms'])
        self.assertGreater(got['calibration']['b'], 0)
        late = [dict(r) for r in base]
        for r in late[37:40]:
            r['realized'] = -0.05 * (1 if r['pred'] > 0 else -1)
        moved = self.run4h(late)
        for key in ('calibration', 'raw_breakeven', 'calibrated', 'fit_rows', 'test_rows'):
            self.assertEqual(moved[key], got[key], key)
        self.assertNotEqual(moved['input_sha256'], got['input_sha256'])

    def test_the_last_visible_label_still_counts(self):
        base = hourly()
        edge = [dict(r) for r in base]
        edge[36]['realized'] += 0.05
        self.assertNotEqual(self.run4h(edge)['calibration'], self.run4h(base)['calibration'])

    def test_duplicate_json_keys_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'r.json'
            path.write_text('[{"t_ms": %d, "pair": "X", "pred": 0.1, "pred": 0.2, "realized": 0.0}]' % T0)
            with self.assertRaisesRegex(S.SweepError, 'json_duplicate_key'):
                S.load_rows(path)
            cli = subprocess.run([sys.executable, str(ROOT / 'tools/prediction_threshold_sweep.py'), str(path),
                                  '--cost', '0.001', '--horizon-ms', '60000', '--trials-total', '1'],
                                 capture_output=True, text=True)
            self.assertNotEqual(cli.returncode, 0)
            self.assertIn('json_duplicate_key', cli.stderr)

    def test_one_run_binds_parameters_cost_sample_and_trial_count(self):
        data = hourly()
        base = self.run4h(data)
        self.assertEqual(base['params'], dict(cost=COST, split=0.5, horizon_ms=4 * HOUR,
                                              multiples=['1', '1.5', '2', '3'], trials_total=1))
        self.assertEqual((base['sample']['first_ms'], base['sample']['last_ms']), (T0, T0 + 79 * HOUR))
        dearer = S.sweep(data, cost=3 * COST, horizon_ms=4 * HOUR)
        self.assertEqual((dearer['input_sha256'], dearer['tool_sha256']), (base['input_sha256'], base['tool_sha256']))
        self.assertNotEqual(dearer['run_sha256'], base['run_sha256'])
        for kw in (dict(horizon_ms=5 * HOUR), dict(trials_total=9)):
            other = S.sweep(data, **dict(dict(cost=COST, horizon_ms=4 * HOUR), **kw))
            self.assertNotEqual(other['run_sha256'], base['run_sha256'], kw)
        self.assertEqual(self.run4h(data)['run_sha256'], base['run_sha256'])
        for kw, reason in ((dict(horizon_ms=0), 'param_horizon'), (dict(horizon_ms=1.0), 'param_horizon'),
                           (dict(trials_total=0), 'param_trials_total'), (dict(trials_total=True), 'param_trials_total')):
            with self.subTest(kw), self.assertRaisesRegex(S.SweepError, reason):
                S.sweep(data, **dict(dict(cost=COST, horizon_ms=4 * HOUR), **kw))


class ReviewDenominator(unittest.TestCase):
    """Second replay on #1335: one arm per distinct multiple, and the calibrator itself is bound."""

    def test_a_repeated_multiple_is_refused_not_counted_as_another_arm(self):
        data = hourly()
        got = S.sweep(data, cost=COST, horizon_ms=4 * HOUR, multiples=(1, 1.5, 2.0))
        self.assertEqual(list(got['calibrated']), ['1', '1.5', '2'])
        self.assertEqual(got['trials']['arms_judged_on_test'], 4)
        for multiples in ((1, 1), (1, 1.0), (2.0, 2)):
            with self.subTest(multiples=multiples), self.assertRaisesRegex(S.SweepError, 'param_multiples_duplicate'):
                S.sweep(data, cost=COST, horizon_ms=4 * HOUR, multiples=multiples)
        for multiples in ((), (0,), (True,), (float('nan'),), (-1,), '12'):
            with self.subTest(multiples=multiples), self.assertRaisesRegex(S.SweepError, 'param_multiples$'):
                S.sweep(data, cost=COST, horizon_ms=4 * HOUR, multiples=multiples)

    def test_the_calibrator_and_its_sample_floor_are_bound_to_the_run(self):
        data = hourly()
        base = S.sweep(data, cost=COST, horizon_ms=4 * HOUR)
        dep = base['calibration_dependency']
        self.assertEqual(dep['min_calibration_samples'], 30)
        self.assertEqual(dep['net_edge_sha256'], __import__('hashlib').sha256(
            (ROOT / dep['module']).read_bytes()).hexdigest())
        with mock.patch.object(S.N, 'MIN_CALIBRATION_SAMPLES', 38):
            higher = S.sweep(data, cost=COST, horizon_ms=4 * HOUR)
        self.assertEqual(higher['calibration']['status'], 'UNAVAILABLE')
        self.assertEqual(higher['calibration_dependency']['min_calibration_samples'], 38)
        self.assertEqual((higher['input_sha256'], higher['tool_sha256']), (base['input_sha256'], base['tool_sha256']))
        self.assertNotEqual(higher['run_sha256'], base['run_sha256'])


if __name__ == '__main__':
    unittest.main()
