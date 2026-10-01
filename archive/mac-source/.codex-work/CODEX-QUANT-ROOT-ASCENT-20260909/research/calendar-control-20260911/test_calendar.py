"""Signal-only safety checks; not Freqtrade execution or economic evidence."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
import pandas as pd

D = Path(__file__).resolve().parent
PROPOSAL = D.parents[1] / 'continuation-20260910-045339/economic-audit/next_comparison.json'
P = json.loads(PROPOSAL.read_text())
SOURCE = (D/'snapshot/QFCarryCalendarLockedLong.py').read_text()
stub = types.ModuleType('freqtrade.strategy')
stub.IStrategy = object
sys.modules['freqtrade'] = types.ModuleType('freqtrade')
sys.modules['freqtrade.strategy'] = stub
space = {}
exec(compile(SOURCE, 'frozen_calendar_source', 'exec'), space)
C = space['QFCarryCalendarLockedLong']


class Calendar(unittest.TestCase):
    def frame(self):
        dates = pd.date_range('2026-04-01', '2026-07-01', freq='1h', inclusive='left', tz='UTC')
        return pd.DataFrame({'date':dates, 'volume':1, 'carry_rate':float('nan')})

    def test_exact_seven_next_open_slots(self):
        f = C().populate_entry_trend(self.frame(), {})
        actual = ((f.loc[f.enter_long.eq(1),'date']+pd.Timedelta(hours=1)).astype('int64')//10**6).tolist()
        self.assertEqual(actual, [s['open_timestamp'] for s in P['proposed_arm']['allowed_entry_schedule']])

    def test_no_replacement_when_slot_missing_or_zero_volume(self):
        f = self.frame()
        signal = pd.to_datetime(P['proposed_arm']['allowed_entry_schedule'][0]['open_timestamp']-3600000,unit='ms',utc=True)
        f.loc[f.date.eq(signal),'volume'] = 0
        self.assertEqual(C().populate_entry_trend(f,{}).enter_long.eq(1).sum(), 6)
        f = self.frame().loc[lambda x:~x.date.eq(signal)].copy()
        self.assertEqual(C().populate_entry_trend(f,{}).enter_long.eq(1).sum(), 6)

    def test_replay_and_row_index_independent(self):
        a=self.frame(); b=a.copy(); b.index=range(1000,1000+len(b))
        self.assertEqual(C().populate_entry_trend(a,{}).enter_long.fillna(0).tolist(),
                         C().populate_entry_trend(b,{}).enter_long.fillna(0).tolist())

    def test_other_methods_unchanged(self):
        old=ast.parse((D/'snapshot/QFCarryDevelopmentDirectionControl.py').read_text())
        new=ast.parse(SOURCE)
        a=next(n for n in old.body if isinstance(n,ast.ClassDef))
        b=next(n for n in new.body if isinstance(n,ast.ClassDef))
        def rest(c):return [ast.dump(n) for n in c.body if not isinstance(n,ast.FunctionDef) or n.name!='populate_entry_trend']
        self.assertEqual(rest(a),rest(b))
        self.assertEqual(C.HOLD_HOURS,168);self.assertEqual(C.stoploss,-0.10)


if __name__=='__main__':
    unittest.main()
