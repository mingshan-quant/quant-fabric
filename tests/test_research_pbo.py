import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('pbo', Path(__file__).resolve().parents[1] / 'tools/research_pbo.py')
pbo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pbo)


class CSCVTests(unittest.TestCase):
    def test_known_stable_and_reversed_rankings(self):
        stable = pbo.cscv([[2, -1]] * 8)
        self.assertEqual(stable['combinations'], 70)
        self.assertEqual(stable['pbo_at_or_below_median'], 0)
        reversed_ = pbo.cscv([[2, -1], [-1, 2]], partitions=2)
        self.assertEqual(reversed_['pbo_below_median'], 1)
        self.assertEqual(reversed_['selected_oos_loss_fraction'], 1)

    def test_zero_trials_and_all_calendar_rows_are_retained(self):
        result = pbo.cscv([[0, 0, 0]] * 8)
        self.assertEqual((result['trials'], result['observations']), (3, 8))
        self.assertEqual(result['pbo_below_median'], 0)
        self.assertEqual(result['median_tie_fraction'], 1)
        self.assertEqual(result['pbo_at_or_below_median'], 1)
        self.assertEqual(result['selection_counts'], [70, 0, 0])

    def test_missing_trial_and_remainder_are_not_silently_dropped(self):
        for rows in ([[1, -1]] * 9, [[1, None]] * 8,
                     [[1, float('nan')]] * 8, [[1, -1]] * 7 + [[1]], [[1]] * 8):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    pbo.cscv(rows)

    def test_column_permutation_and_positive_scale_preserve_untied_pbo(self):
        rows = [[4, -2, 0], [-3, 2, 0], [2, 1, 0], [-1, 3, 0]] * 2
        original = pbo.cscv(rows)
        transformed = pbo.cscv([[x * 100 for x in reversed(row)] for row in rows])
        self.assertEqual(original['pbo_below_median'], transformed['pbo_below_median'])
        self.assertEqual(original['median_tie_fraction'], transformed['median_tie_fraction'])

    def test_same_cli_runs_known_accounting_answers_and_marks_draft_unapplied(self):
        from tests.test_research_evaluation import document, fill, funding, mark
        from copy import deepcopy
        entry, exit_ = fill('entry', 1, 'BUY', '1', '100', '.1'), fill('exit', 5, 'SELL', '1', '100', '.1')
        future = deepcopy(entry)
        future['decision'] = dict(at='2026-01-01T00:00:00Z', inputs=[dict(
            available_at='2026-01-01T00:00:01Z', source_ref='SYNTHETIC/future')])
        cases = [
            ('flat', document([entry, exit_]), 0, '-0.2'),
            ('settlement', document([entry, funding('settled', 3), exit_, funding('flat', 7)]), 0, '-1.20'),
            ('future', document([future, mark(10)]), 2, None),
            ('retry', document([entry, exit_, deepcopy(entry), deepcopy(exit_)]), 0, '-0.2'),
            ('gapped_calendar', document([entry, exit_], valuation_grid=dict(
                start='2026-01-01T00:00:00Z', end='2026-01-01T00:10:00Z', step_seconds=60)), 0, '-0.2'),
        ]
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'events.json'
            for label, data, code, expected in cases:
                with self.subTest(label=label):
                    path.write_text(json.dumps(data), encoding='utf-8')
                    run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                        str(path), '--mode', 'execution-events', '--comparison-config',
                        str(root / 'producer/node_research_current.json')], capture_output=True, text=True)
                    self.assertEqual(run.returncode, code, run.stderr)
                    result = json.loads(run.stdout)
                    self.assertFalse(result['ranking_allowed'])
                    if expected is None:
                        self.assertEqual(result['error'], 'decision_input_from_future')
                        self.assertEqual(result['status'], 'UNKNOWN')
                    else:
                        self.assertEqual(result['net_pnl_usdt'], expected)
                        self.assertFalse(result['comparison_config']['applied'])
                        self.assertEqual(result['comparison_config']['protocol']['state'], 'DRAFT_NOT_FROZEN')
                        self.assertIn('CANDIDATE_SHARPE_LOWER_BOUND_NOT_VERIFIED', result['missing'])
                        if label == 'gapped_calendar':
                            self.assertEqual(len(result['equity_path']), 11)
                            self.assertEqual(result['equity_path'][2]['equity_usdt'], 'UNKNOWN')
                            self.assertEqual(result['equity_path'][5]['return_on_previous_equity'], 'UNKNOWN')
                            self.assertEqual(result['equity_path'][6]['return_on_previous_equity'], '0')

    def test_conflicting_original_fee_keys_are_unknown_not_last_wins_zero(self):
        from tests.test_research_evaluation import document, fill
        root = Path(__file__).resolve().parents[1]
        data = document([fill('entry', 1, 'BUY', '1', '100', '100'),
                         fill('exit', 2, 'SELL', '1', '100', '100')])
        raw = json.dumps(data).replace('"fee_usdt": "100"', '"fee_usdt": "100", "fee_usdt": "0"')
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'original.json'
            path.write_text(raw, encoding='utf-8')
            run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                str(path), '--mode', 'execution-events'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual((result['status'], result['error']), ('UNKNOWN', 'duplicate_json_key'))
        self.assertFalse(result['ranking_allowed'])

    def test_calendar_statistics_use_existing_cli_and_declared_draft_sampling(self):
        from tests.test_research_evaluation import document, fill, event
        from datetime import datetime, timedelta, timezone
        from decimal import Decimal, localcontext
        from math import sqrt
        root = Path(__file__).resolve().parents[1]
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        events = [fill('entry', 0, 'BUY', '1', '100', '1')]
        with localcontext() as context:
            context.prec = 50
            equity = Decimal('1000')
            for i in range(1, 49):
                equity *= Decimal('1.1') if i % 2 else Decimal('.95')
                row = event('MARK', 'mark-'+str(i), 0, symbol='ETHUSDT',
                    price=str(Decimal('101')+equity-Decimal('1000')), source_ref='SYNTHETIC/oracle')
                row['at'] = (start+timedelta(hours=i)).isoformat()
                events.append(row)
        end = (start+timedelta(hours=48)).isoformat()
        data = document(events, valuation_grid=dict(start=start.isoformat(), end=end, step_seconds=3600))
        data['as_of'] = end
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'synthetic.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                str(path), '--mode', 'execution-events', '--comparison-config',
                str(root / 'producer/node_research_current.json')], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout); stats = result['path_statistics']
        self.assertEqual((stats['status'], stats['observations']), ('SUPPLIED_PATH_STATISTICS_ONLY', 48))
        expected = .025 / (.075*sqrt(48/47)) * sqrt(8760)
        self.assertAlmostEqual(stats['point_sharpe'], expected, places=12)
        self.assertAlmostEqual(stats['sharpe_lower_5pct'], expected, places=12)
        self.assertAlmostEqual(stats['max_drawdown_on_grid'], .05, places=12)
        self.assertFalse(result['ranking_allowed'])
        self.assertFalse(result['comparison_config']['applied'])


if __name__ == '__main__':
    unittest.main()
