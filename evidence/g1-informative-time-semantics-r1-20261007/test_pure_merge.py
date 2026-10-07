"""Narrow timestamp/merge counterexamples, never market/backtest data."""
import tempfile
from pathlib import Path
import unittest
import pandas as pd

import pure_merge_probe as p


class PureMerge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.ns,cls.methods,cls.obj,cls.method_pin=p.load()

    def test_original_decorator_defaults_and_exact_same_bar(self):
        base,mark=p.fixtures();before=mark.copy(deep=True)
        merged,calls=p.original_merge(self.ns,base,mark)
        pd.testing.assert_frame_equal(mark,before)
        self.assertEqual(calls,[('BTC/USDT:USDT','1h','mark')])
        self.assertEqual(merged['date'].tolist(),base['date'].tolist())
        self.assertEqual(merged['mark_date'].tolist(),mark['date'].tolist())
        self.assertEqual(merged['mark_close'].tolist(),mark['close'].tolist())
        inf=self.ns['populate_informative_0']._ft_informative[0]
        self.assertEqual((inf.timeframe,inf.fmt,inf.ffill,inf.cache),('1h','mark_{column}',True,True))

    def test_original_six_methods_equal_direct_parity_on_complete_grid(self):
        base,mark=p.fixtures();merged,_=p.original_merge(self.ns,base,mark)
        direct=base.copy();direct['mark_close']=mark['close']
        a=self.methods['evaluate'](self.obj,merged);b=self.methods['evaluate'](self.obj,direct)
        for name in [f['name'] for f in self.obj.DSL_CONTRACT['features']]+['enter_long','enter_short','exit_long','exit_short']:
            pd.testing.assert_series_equal(a[name],b[name])
        self.assertEqual(a['mark_lag1'].iloc[1:].tolist(),mark['close'].iloc[:-1].tolist())

    def test_future_mark_change_cannot_change_earlier_or_same_row_features(self):
        base,mark=p.fixtures();merged,_=p.original_merge(self.ns,base,mark)
        altered=mark.copy();altered.loc[6,'close']=9999.
        other,_=p.original_merge(self.ns,base,altered)
        a=self.methods['evaluate'](self.obj,merged);b=self.methods['evaluate'](self.obj,other)
        for name in [f['name'] for f in self.obj.DSL_CONTRACT['features']]+['enter_long','enter_short','exit_long','exit_short']:
            pd.testing.assert_series_equal(a[name].iloc[:7],b[name].iloc[:7])
        self.assertNotEqual(a['mark_lag1'].iloc[7],b['mark_lag1'].iloc[7])

    def test_current_volume_gate_is_close_time_information(self):
        base,mark=p.fixtures();merged,_=p.original_merge(self.ns,base,mark)
        baseline=self.methods['evaluate'](self.obj,merged)
        active=baseline.index[baseline['enter_long']==1];self.assertTrue(len(active)>0)
        target=active[0];altered=merged.copy();altered.loc[target,'volume']=0.
        changed=self.methods['evaluate'](self.obj,altered)
        for f in self.obj.DSL_CONTRACT['features']:
            pd.testing.assert_series_equal(baseline[f['name']],changed[f['name']])
        self.assertEqual(baseline.loc[target,'enter_long'],1);self.assertEqual(changed.loc[target,'enter_long'],0)
        # Feature lag1 does not make the current row's volume known at its OPEN.

    def test_missing_mark_row_is_filled_from_past_not_future_and_differs(self):
        base,mark=p.fixtures();gapped=mark.drop(index=3).reset_index(drop=True)
        merged,_=p.original_merge(self.ns,base,gapped)
        self.assertEqual(len(merged),len(base))
        self.assertEqual(merged.loc[3,'mark_date'],base.loc[2,'date'])
        self.assertEqual(merged.loc[3,'mark_close'],mark.loc[2,'close'])
        self.assertTrue((merged['mark_date']<=merged['date']).all())
        complete,_=p.original_merge(self.ns,base,mark)
        a=self.methods['evaluate'](self.obj,merged);b=self.methods['evaluate'](self.obj,complete)
        self.assertNotEqual(a.loc[4,'mark_lag1'],b.loc[4,'mark_lag1'])

    def test_manual_one_bar_forward_shift_would_change_frozen_meaning(self):
        base,mark=p.fixtures();shifted=mark.copy();shifted['date']+=pd.Timedelta(hours=1)
        merged,_=p.original_merge(self.ns,base,shifted)
        self.assertTrue(pd.isna(merged.loc[0,'mark_close']))
        self.assertEqual(merged.loc[1,'mark_close'],mark.loc[0,'close'])
        self.assertNotEqual(merged.loc[1,'mark_close'],mark.loc[1,'close'])
        # Do not add an extra shift to the real one-hour/one-hour merge.

    def test_fresh_dictionary_cache_and_same_input_hit_match_uncached(self):
        base,mark=p.fixtures();cache={}
        a,_=p.original_merge(self.ns,base,mark,cache);b,_=p.original_merge(self.ns,base,mark,cache)
        fresh,_=p.original_merge(self.ns,base,mark)
        self.assertEqual(len(cache),1)
        pd.testing.assert_frame_equal(a,b);pd.testing.assert_frame_equal(a,fresh)
        # Dict is a synthetic cache double; real TLRU TTL/installed cache not run.

    def test_history_revision_with_same_last_row_can_leave_cached_past_stale(self):
        base,mark=p.fixtures();cache={};old,_=p.original_merge(self.ns,base,mark,cache)
        revised=mark.copy();revised.loc[2,'close']+=100.
        reused,_=p.original_merge(self.ns,base,revised,cache)
        fresh,_=p.original_merge(self.ns,base,revised)
        self.assertEqual(reused.loc[2,'mark_close'],old.loc[2,'mark_close'])
        self.assertNotEqual(reused.loc[2,'mark_close'],fresh.loc[2,'mark_close'])
        # Proven upstream fingerprint limitation on synthetic input; not a claim
        # that this happened onsite. Fixed immutable archive remains unchanged.

    def test_duplicate_timestamps_expand_native_merge_not_valid_fixed_profile(self):
        base,mark=p.fixtures();duplicate=pd.concat([mark,mark.iloc[[2]]],ignore_index=True)
        merged,_=p.original_merge(self.ns,base,duplicate)
        self.assertGreater(len(merged),len(base))
        # Original material validator rejects duplicates BEFORE this pipeline.

    def test_dependency_double_and_source_pin_cannot_be_broadened(self):
        with self.assertRaisesRegex(ValueError,'one_hour_only'):p.one_hour_minutes('5m')
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'source.py';f.write_text('raise RuntimeError("must not execute")\n')
            with self.assertRaisesRegex(ValueError,'source_pin'):p.checked(f,p.PINS['upstream/strategy_helper.py'])


if __name__=='__main__':unittest.main(verbosity=2)
