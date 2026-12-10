import copy,gzip,hashlib,json,tempfile,unittest
from pathlib import Path
import numpy as np
import pandas as pd
from freqtrade.data.dataprovider import DataProvider
from freqtrade.enums import CandleType, RunMode
from producer import expression_snapshot_v1 as X
from tests.test_expression_inputs_v1 import ExpressionInputs,encode,sha

class ProviderTests(unittest.TestCase):
 def setUp(self):
  self.base=ExpressionInputs('test_positive_and_restart');self.base.setUp()
  self.pit=gzip.compress(encode(self.base.pit),mtime=0)
  pins={'manifest':'a'*64,'packet':sha(self.base.packet),'pit':sha(self.pit),'original_source':sha(self.base.source),'variant_source':'b'*64,'variant_suffix':'c'*64,'settlement_index':'d'*64,'execution_config':'e'*64}
  self.profile={'schema':'qf.expression-profile-inputs.v1','engine':'2026.11','pins':pins,'pit_lineage_sha256':'f'*64,'settlement_events_sha256':'0'*64,'source_relation':{'original_sha256':pins['original_source'],'variant_sha256':pins['variant_source'],'suffix_sha256':pins['variant_suffix']},'state':'PREPARED_UNREGISTERED','manifest_authority':'UNVERIFIED','input_fingerprint_authority':'UNVERIFIED','settlement_authority':'UNVERIFIED','variant_semantics':'UNVERIFIED','original_writer':'NOT_CONNECTED','diagnostic_receipts':'NOT_EXECUTED','economic_qualification':'NOT_GRANTED'}
  self.profile['profile_id']=sha(encode(self.profile));self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name);(root/'futures').mkdir()
  for name,raw in self.base.futures.items():(root/'futures'/name).write_bytes(raw)
  self.dp=DataProvider({'timeframe':'1h','dataformat_ohlcv':'json','datadir':root,'candle_type_def':CandleType.FUTURES,'runmode':RunMode.BACKTEST,'startup_candle_count':0},None)
  self.snapshot=X.ClosedPeerSnapshot(self.profile,self.base.packet,self.base.futures,self.pit,self.base.source)
  self.pair=next(iter(self.base.rows));self.target=self.dp.get_pair_dataframe(pair=self.pair,timeframe='1h',candle_type='')
 def snap(self,target=None,provider=None,decision=7200000):return self.snapshot.snapshot(provider or self.dp,target_pair=self.pair,target_frame=self.target if target is None else target,decision_ms=decision)
 def test_actual_freqtrade_provider_and_deterministic_restart(self):
  result=self.snap();self.assertEqual(len(result),30)
  for pair,frame in result.items():
   self.assertEqual(len(frame),2);self.assertEqual(frame['count'].tolist(),[2.,2.]);self.assertEqual(frame['quote_volume'].tolist(),[20.,20.])
  again=X.ClosedPeerSnapshot(self.profile,self.base.packet,self.base.futures,self.pit,self.base.source).snapshot(self.dp,target_pair=self.pair,target_frame=self.target,decision_ms=7200000)
  for pair in result:pd.testing.assert_frame_equal(result[pair],again[pair])
 def test_explicit_cutoff_excludes_future_rows(self):
  target=self.target.iloc[:1].copy();result=self.snap(target=target,decision=3600000)
  self.assertTrue(all(len(frame)==1 and int(frame['date'].iloc[-1].value//1000000)==0 for frame in result.values()))
  with self.assertRaisesRegex(X.SnapshotError,'target_not_closed'):self.snap(target=self.target,decision=3600000)
 def test_unknown_peer_gap_duplicate_and_ulp_rejected(self):
  original=self.dp
  class Wrapped:
   def __init__(self,mode):self.mode=mode
   def get_pair_dataframe(inner,pair,timeframe,candle_type):
    if inner.mode=='missing':return pd.DataFrame()
    frame=original.get_pair_dataframe(pair=pair,timeframe=timeframe,candle_type=candle_type)
    if inner.mode=='duplicate':return pd.concat([frame,frame.iloc[:1]],ignore_index=True)
    if inner.mode=='gap':return frame.iloc[:1]
    if inner.mode=='ulp':frame.loc[frame.index[0],'open']=np.nextafter(float(frame.iloc[0]['open']),float('inf'))
    return frame
  for mode in ('missing','duplicate','gap','ulp'):
   with self.subTest(mode=mode):
    with self.assertRaises(X.SnapshotError):self.snap(provider=Wrapped(mode))
  with self.assertRaisesRegex(X.SnapshotError,'target_or_provider_invalid'):self.snapshot.snapshot(self.dp,target_pair='NOT/USDT:USDT',target_frame=self.target,decision_ms=7200000)
 def test_untrusted_extra_columns_are_not_returned(self):
  original=self.dp
  class Extra:
   def get_pair_dataframe(inner,pair,timeframe,candle_type):
    frame=original.get_pair_dataframe(pair=pair,timeframe=timeframe,candle_type=candle_type);frame['future_price']=123
    return frame
  self.assertTrue(all('future_price' not in f for f in self.snap(provider=Extra()).values()))
 def test_signed_zero_bit_mismatch_rejected(self):
  frame=pd.DataFrame({'open':[1.0],'high':[1.0],'low':[1.0],'close':[1.0],'volume':[0.0]})
  changed=frame.copy();changed.loc[0,'volume']=-0.0
  with self.assertRaisesRegex(X.SnapshotError,'original_mismatch'):X._compare(changed,frame,'test')
 def test_profile_and_raw_activity_tamper_rejected(self):
  p=copy.deepcopy(self.profile);p['pins']['pit']='0'*64
  with self.assertRaisesRegex(X.SnapshotError,'profile_invalid'):X.ClosedPeerSnapshot(p,self.base.packet,self.base.futures,self.pit,self.base.source)
  broken=self.pit[:-1]+bytes([self.pit[-1]^1])
  with self.assertRaises(ValueError):X.ClosedPeerSnapshot(self.profile,self.base.packet,self.base.futures,broken,self.base.source)
 def test_bound_provider_never_falls_back_or_shares_mutable_data(self):
  provider=X.BoundPeerProvider(self.snap());a=provider.get_pair_dataframe(self.pair,'1h');a.loc[0,'close']=12345
  self.assertNotEqual(provider.get_pair_dataframe(self.pair,'1h').loc[0,'close'],12345)
  for args in (('unknown','1h',''),(self.pair,'5m',''),(self.pair,'1h','mark')):
   with self.assertRaisesRegex(X.SnapshotError,'request_invalid'):provider.get_pair_dataframe(*args)
 def test_actual_analyzed_cache_requires_matching_closed_clock(self):
  frames=self.snap();analyzed=self.target.copy();analyzed['enter_long']=[0,1];analyzed['enter_short']=[0,0];analyzed['panel_execution_ms']=[3600000,7200000]
  bound=X.BoundPeerProvider(frames,analyzed_provider=self.dp,target_pair=self.pair,decision_ms=7200000,reference_analyzed=analyzed)
  self.dp._set_cached_df(self.pair,'1h',analyzed,CandleType.FUTURES)
  with self.assertRaises(X.SnapshotError):bound.get_analyzed_dataframe(self.pair,'1h')
  self.dp._set_dataframe_max_index(self.pair,2);frame,_=bound.get_analyzed_dataframe(self.pair,'1h');self.assertEqual(len(frame),2)
  older=analyzed.iloc[:1].copy();older['date']=older['date']-pd.Timedelta(hours=1);long_cache=pd.concat([older,analyzed],ignore_index=True)
  self.dp._set_cached_df(self.pair,'1h',long_cache,CandleType.FUTURES);self.dp._set_dataframe_max_index(self.pair,3)
  frame,_=bound.get_analyzed_dataframe(self.pair,'1h');self.assertEqual(len(frame),2)
  self.dp._set_cached_df(self.pair,'1h',analyzed,CandleType.FUTURES);self.dp._set_dataframe_max_index(self.pair,2)
  with self.assertRaisesRegex(X.SnapshotError,'request_invalid'):bound.get_analyzed_dataframe('WRONG/USDT:USDT','1h')
  forged=analyzed.copy();forged.loc[1,'enter_short']=1;self.dp._set_cached_df(self.pair,'1h',forged,CandleType.FUTURES)
  with self.assertRaisesRegex(X.SnapshotError,'signal_changed'):bound.get_analyzed_dataframe(self.pair,'1h')
  self.dp._set_cached_df(self.pair,'1h',analyzed,CandleType.FUTURES)
  self.dp._set_dataframe_max_index(self.pair,1)
  with self.assertRaisesRegex(X.SnapshotError,'clock_invalid'):bound.get_analyzed_dataframe(self.pair,'1h')
  future=X.BoundPeerProvider(self.snap(target=self.target.iloc[:1],decision=3600000),analyzed_provider=self.dp,target_pair=self.pair,decision_ms=3600000,reference_analyzed=analyzed.iloc[:1])
  self.dp._set_dataframe_max_index(self.pair,2)
  with self.assertRaisesRegex(X.SnapshotError,'clock_invalid'):future.get_analyzed_dataframe(self.pair,'1h')
  changed=analyzed.copy();changed.loc[1,'close']=np.nextafter(float(changed.loc[1,'close']),float('inf'));self.dp._set_cached_df(self.pair,'1h',changed,CandleType.FUTURES)
  with self.assertRaisesRegex(X.SnapshotError,'original_mismatch'):bound.get_analyzed_dataframe(self.pair,'1h')
 def test_caller_forged_reference_is_not_authenticated(self):
  # This is a documented limitation, not a scientific admission test.
  frames=self.snap();fake=self.target.copy();fake['enter_long']=[0,1];fake['enter_short']=[0,1];fake['panel_execution_ms']=[3600000,7200000]
  self.dp._set_cached_df(self.pair,'1h',fake,CandleType.FUTURES);self.dp._set_dataframe_max_index(self.pair,2)
  bound=X.BoundPeerProvider(frames,analyzed_provider=self.dp,target_pair=self.pair,decision_ms=7200000,reference_analyzed=fake)
  accepted,_=bound.get_analyzed_dataframe(self.pair,'1h');self.assertEqual(accepted['enter_short'].iloc[-1],1)
 def test_official_provider_own_cutoff_is_preserved(self):
  from datetime import datetime,timezone
  self.dp._set_dataframe_max_date(datetime.fromtimestamp(3600,timezone.utc))
  result=self.snap(target=self.target.iloc[:1].copy(),decision=3600000)
  self.assertTrue(all(len(frame)==1 for frame in result.values()))
 def test_invalid_clock_rejected(self):
  for clock in (None,True,-1,7200001):
   with self.subTest(clock=clock):
    with self.assertRaises(X.SnapshotError):self.snap(decision=clock)
if __name__=='__main__':unittest.main()
