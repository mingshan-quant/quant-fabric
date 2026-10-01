import copy
import json
from pathlib import Path
import unittest

import pandas as pd
import recompute as r

HERE = Path(__file__).resolve().parent


class ZeroSignalAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads((HERE / 'inputs.json').read_text())

    def test_exact_input_funnel_decimal_startup_and_all_weekly_prefixes(self):
        out = r.audit(self.snapshot)
        self.assertEqual(out['funnel']['weekly_decisions'], 13)
        self.assertEqual(out['funnel']['entry_signals'], 0)
        self.assertEqual(out['funnel']['research_valid_funding_hours'], 2184)

    def test_hub_and_local_decisions_equal(self):
        hub = json.loads((HERE / 'hub-check.json').read_text())
        local = json.loads((HERE / 'recompute-local.json').read_text())
        for k in ('funnel', 'weekly_decisions', 'fixed_gate', 'verification'):
            self.assertEqual(hub['recompute'][k], local[k])
        self.assertEqual(hub['entry_signals'], 0)

    def test_strategy_hash_change_rejected(self):
        with self.assertRaises(AssertionError):
            r.frozen_instance(self.snapshot['executed_strategy_source'] + '\n', r.frame(self.snapshot['rows']['funding']))

    def test_missing_or_duplicate_input_rejected(self):
        for key in ('funding', 'ohlcv', 'mark'):
            for duplicate in (False, True):
                with self.subTest(component=key, duplicate=duplicate):
                    s = copy.deepcopy(self.snapshot)
                    if duplicate:
                        s['rows'][key][10] = s['rows'][key][9]
                    else:
                        s['rows'][key].pop(10)
                    with self.assertRaises(AssertionError):
                        r.audit(s)

    def test_synthetic_positive_control_unchanged_strategy_is_not_always_zero(self):
        funding = r.frame(self.snapshot['rows']['funding'])
        funding['open'] = .0001
        out = r.indicators(self.snapshot['executed_strategy_source'], r.frame(self.snapshot['rows']['ohlcv']), funding)
        window = out[(out.date >= '2026-04-01') & (out.date < '2026-07-01')]
        self.assertEqual(int(window.enter_short.eq(1).sum()), 13)
        self.assertEqual(int(window.enter_long.eq(1).sum()), 0)

    def test_millisecond_microsecond_nanosecond_equivalence(self):
        price, funding = r.frame(self.snapshot['rows']['ohlcv']), r.frame(self.snapshot['rows']['funding'])
        expected = r.indicators(self.snapshot['executed_strategy_source'], price, funding)
        for left, right in (('ms', 'us'), ('us', 'ns'), ('ns', 'ms')):
            a, b = price.copy(), funding.copy()
            a['date'] = a.date.astype('datetime64[' + left + ', UTC]')
            b['date'] = b.date.astype('datetime64[' + right + ', UTC]')
            pd.testing.assert_frame_equal(expected, r.indicators(self.snapshot['executed_strategy_source'], a, b))

    def test_synthetic_event_does_not_leak_before_one_hour_availability(self):
        price, funding = r.frame(self.snapshot['rows']['ohlcv']), r.frame(self.snapshot['rows']['funding'])
        original = r.indicators(self.snapshot['executed_strategy_source'], price, funding)
        funding.loc[funding.date == '2026-04-06 08:00:00+00:00', 'open'] = .001
        changed = r.indicators(self.snapshot['executed_strategy_source'], price, funding)
        cutoff = original.date < '2026-04-06 09:00:00+00:00'
        pd.testing.assert_frame_equal(original[cutoff], changed[cutoff])
        self.assertNotEqual(original.loc[original.date == '2026-04-06 09:00:00+00:00', 'carry_rate'].item(),
                            changed.loc[changed.date == '2026-04-06 09:00:00+00:00', 'carry_rate'].item())


if __name__ == '__main__':
    unittest.main(verbosity=2)
