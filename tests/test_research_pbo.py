import importlib.util
from pathlib import Path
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


if __name__ == '__main__':
    unittest.main()
