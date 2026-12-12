import copy
from types import SimpleNamespace
import unittest

import pandas as pd
from producer import expression_closed_comparison_research_v1 as C


class ClosedComparisonTest(unittest.TestCase):
    def setUp(self):
        self.pairs = tuple(f'p{i}' for i in range(30))
        self.spec = SimpleNamespace(pairs=self.pairs)
        self.clock = 3600000
        self.point = {'decision_candle_open_ms': self.clock, 'executable_open_ms': 2*self.clock,
                      'rebalance': True, 'long': [], 'short': [], 'scores': {p: 1.0 for p in self.pairs},
                      'eligible': list(self.pairs), 'unavailable': {}, 'status': 'READY'}

    def test_equal_and_actual_score_difference(self):
        self.assertTrue(C.compare_points(self.spec, self.point, self.point, self.clock)['observed_equal'])
        changed = copy.deepcopy(self.point)
        changed['scores'][self.pairs[0]] = 2.0
        result = C.compare_points(self.spec, self.point, changed, self.clock)
        self.assertFalse(result['observed_equal'])
        self.assertEqual(result['mismatch_fields'], ['scores'])

    def test_both_missing_and_nonfinite_are_rejected(self):
        for value in ('missing', float('nan')):
            changed = copy.deepcopy(self.point)
            if value == 'missing': del changed['scores'][self.pairs[0]]
            else: changed['scores'][self.pairs[0]] = value
            with self.assertRaisesRegex(ValueError, 'SCORE_UNAVAILABLE'):
                C.compare_points(self.spec, changed, changed, self.clock)

    def test_closed_clock_and_missing_hour(self):
        frames = {p: pd.DataFrame({'date': pd.to_datetime([0, self.clock, 2*self.clock], unit='ms', utc=True)}) for p in self.pairs}
        seen = []
        def evaluator(spec, data, clocks):
            seen.append(max(x['date'].iloc[-1] for x in data.values()))
            return [copy.deepcopy(self.point)]
        self.assertTrue(C.compare(self.spec, frames, self.clock, evaluator)['observed_equal'])
        self.assertEqual(seen[1], pd.Timestamp(self.clock, unit='ms', tz='UTC'))
        frames[self.pairs[0]] = frames[self.pairs[0]].iloc[:1]
        with self.assertRaisesRegex(ValueError, 'CLOSED_BAR_MISSING'):
            C.compare(self.spec, frames, self.clock, evaluator)

    def test_required_field_and_wrong_clock_are_rejected(self):
        changed = copy.deepcopy(self.point)
        del changed['eligible']
        with self.assertRaisesRegex(ValueError, 'POINT_FIELD_MISSING'):
            C.compare_points(self.spec, changed, changed, self.clock)
        changed = copy.deepcopy(self.point)
        changed['executable_open_ms'] += self.clock
        with self.assertRaisesRegex(ValueError, 'POINT_CLOCK'):
            C.compare_points(self.spec, changed, changed, self.clock)

if __name__ == '__main__': unittest.main()
