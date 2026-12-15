"""#1335 gap 2: calibrated thresholds are fitted on earlier rows only and judged on later ones."""
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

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


class Sweep(unittest.TestCase):
    def test_raw_breakeven_loses_and_a_calibrated_threshold_does_better(self):
        got = S.sweep(rows(), cost=COST)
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
        a, b = S.sweep(base, cost=COST)['calibration'], S.sweep(changed, cost=COST)['calibration']
        self.assertEqual((a['a'], a['b']), (b['a'], b['b']))

    def test_inverted_model_gets_no_calibrated_trade(self):
        got = S.sweep(rows(slope_sign=-1), cost=COST)
        self.assertEqual(got['calibration']['status'], 'SLOPE_NOT_POSITIVE_NO_CALIBRATED_TRADE')
        self.assertEqual({arm['n'] for arm in got['calibrated'].values()}, {0})
        self.assertIsNone(got['calibrated']['1']['mean_net'])

    def test_too_few_fit_rows_is_unavailable_not_zero(self):
        got = S.sweep(rows(40), cost=COST)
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
                S.sweep(data, cost=COST)
            self.assertEqual(str(raised.exception), reason)
        for kw, reason in (({'cost': -1}, 'param_cost'), ({'split': 1}, 'param_split')):
            with self.subTest(reason), self.assertRaises(S.SweepError) as raised:
                S.sweep(rows(100), **dict(dict(cost=COST), **kw))
            self.assertEqual(str(raised.exception), reason)
        with self.assertRaises(S.SweepError):
            S.sweep([rows(1)[0]], cost=COST)

    def test_command_line(self):
        data = rows(300)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'r.json'
            path.write_text(json.dumps(data))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/prediction_threshold_sweep.py'), str(path),
                                  '--cost', str(COST)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(S.sweep(data, cost=COST))))



class Receipt(unittest.TestCase):
    """What a recomputation on the research host must reproduce: pass, refuse, missing evidence."""

    def test_qualifying_run_is_reproducible_and_charged_twice(self):
        base = rows()
        got, again = S.sweep(base, cost=COST), S.sweep([dict(r) for r in base], cost=COST)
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
        self.assertNotEqual(S.sweep(changed, cost=COST)['input_sha256'], got['input_sha256'])

    def test_refused_inputs_produce_no_result(self):
        dup = rows(10) + rows(10)[:1]
        for bad, reason in ((dup, 'row_duplicate'), ([], 'rows_empty'),
                            ([dict(t_ms=T0, pair='X', pred='nan', realized=0.0)], 'row_pred')):
            with self.subTest(reason=reason), self.assertRaisesRegex(S.SweepError, reason):
                S.sweep(bad, cost=COST)

    def test_missing_evidence_is_named_not_zero(self):
        inverted = S.sweep(rows(slope_sign=-1), cost=COST)
        self.assertEqual(inverted['evidence']['untriggered_arms'], ['calibrated_1', 'calibrated_1.5',
                                                                    'calibrated_2', 'calibrated_3'])
        quiet = S.sweep([dict(r, pred=0.0) for r in rows(40)], cost=COST)
        self.assertEqual(quiet['evidence']['status'], 'NO_TRIGGER')
        self.assertEqual(quiet['evidence']['untriggered_arms'], ['raw_breakeven'])
        self.assertIsNone(quiet['raw_breakeven']['mean_net_at_double_cost'])

if __name__ == '__main__':
    unittest.main()
