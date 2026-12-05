"""Instance-local synthetic provider tests; no job, order or live scheduler."""
import numpy as np
import pandas as pd
from producer import expression_research_provider_v1 as P
from tests.test_expression_snapshot_v1 import ProviderTests

class ResearchProvider(ProviderTests):
 def provider(self, source=None, clock=7200000):return P.ClosedResearchProvider(self.snapshot,source or self.dp,clock)
 def test_real_dataprovider_and_original_fields(self):
  wrapped=self.provider();result=wrapped.get_pair_dataframe(self.pair,'1h','')
  self.assertEqual(result['count'].tolist(),[2.,2.]);self.assertEqual(result['quote_volume'].tolist(),[20.,20.])
  result.loc[result.index[0],'close']=1234
  self.assertNotEqual(wrapped.get_pair_dataframe(self.pair,'1h','').iloc[0]['close'],1234)
 def test_original_provider_cutoff_and_future_rejection(self):
  from datetime import datetime,timezone
  wrapped=self.provider(clock=3600000)
  with self.assertRaises(P.ProviderError):wrapped.get_pair_dataframe(self.pair,'1h','')
  self.dp._set_dataframe_max_date(datetime.fromtimestamp(3600,timezone.utc))
  frame=wrapped.get_pair_dataframe(self.pair,'1h','');self.assertEqual(len(frame),1)
 def test_bad_requests_and_clock_reject(self):
  for c in (None,True,-1,3600001):
   with self.subTest(c=c),self.assertRaises(P.ProviderError):self.provider(clock=c)
  w=self.provider()
  for args in (('BAD','1h',''),(self.pair,'5m',''),(self.pair,'1h','mark')):
   with self.subTest(args=args),self.assertRaises(P.ProviderError):w.get_pair_dataframe(*args)
 def test_tamper_missing_gap_and_duplicates(self):
  real=self.dp
  class Modified:
   def __init__(self,mode):self.mode=mode
   def get_pair_dataframe(inner,pair,timeframe,candle_type):
    f=real.get_pair_dataframe(pair=pair,timeframe=timeframe,candle_type=candle_type)
    if inner.mode=='empty':return f.iloc[:0]
    if inner.mode=='duplicate':return pd.concat([f,f.iloc[:1]])
    if inner.mode=='missing':return f.iloc[1:]
    if inner.mode=='gap':f.loc[f.index[-1],'date']+=pd.Timedelta(hours=1)
    if inner.mode=='ulp':f.loc[f.index[0],'close']=np.nextafter(float(f.iloc[0]['close']),float('inf'))
    return f
  for mode in ('empty','duplicate','ulp'):
   with self.subTest(mode=mode),self.assertRaises(P.ProviderError):self.provider(Modified(mode)).get_pair_dataframe(self.pair,'1h','')
  with self.assertRaisesRegex(P.ProviderError,'gap'):self.provider(Modified('gap'),clock=10800000).get_pair_dataframe(self.pair,'1h','')
  # A legitimate upstream slice may omit earlier history; the mapping must preserve it.
  frame=self.provider(Modified('missing')).get_pair_dataframe(self.pair,'1h','');self.assertEqual(len(frame),1)
 def test_stale_last_hour_is_rejected(self):
  real=self.dp
  class Stale:
   def get_pair_dataframe(inner,pair,timeframe,candle_type):
    return real.get_pair_dataframe(pair=pair,timeframe=timeframe,candle_type=candle_type).iloc[:-1]
  with self.assertRaisesRegex(P.ProviderError,'stale'):self.provider(Stale()).get_pair_dataframe(self.pair,'1h','')
 def test_fixed_b_rejects_short_history_and_changed_source(self):
  from unittest.mock import patch
  from producer import expression_reference_runner_v1 as R
  with patch.object(R,'ORIGINAL_B_SHA256',self.snapshot._pins['original_source']):
   b=P.FixedBResearchProvider(self.snapshot,self.dp,7200000,self.base.source)
   with self.assertRaisesRegex(P.ProviderError,'insufficient_history'):b.get_pair_dataframe(self.pair,'1h','')
   with self.assertRaisesRegex(P.ProviderError,'source'):P.FixedBResearchProvider(self.snapshot,self.dp,7200000,self.base.source+b'x')
