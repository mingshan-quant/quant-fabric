import hashlib,json,unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from freqtrade.enums import CandleType
from producer import expression_reference_runner_v1 as R
from tests import test_expression_snapshot_v1 as F

SOURCE=b'''import sys
sys.modules['_qf_expression_f2d9661a9e0be0d6']=object()
class QFExpressionPanel:
 def __init__(self,config): self.config=config
 def populate_indicators(self,frame,meta):
  frame["panel_execution_ms"]=[int(x.value//1000000)+3600000 for x in frame["date"]]; return frame
 def populate_entry_trend(self,frame,meta):
  frame["enter_long"]=[0,1];frame["enter_short"]=[0,0];return frame
 def populate_exit_trend(self,frame,meta):return frame
 def confirm_trade_entry(self,pair,order_type,amount,rate,time_in_force,current_time,entry_tag,side):
  frame,_=self.dp.get_analyzed_dataframe(pair,"1h");return bool(frame.iloc[-1]["enter_"+side])
'''
def sha(x):return hashlib.sha256(x).hexdigest()
class ReferenceIdentity(unittest.TestCase):
 def test_wrong_source_and_non_snapshot_never_execute(self):
  for source,config in ((b'wrong',b'wrong'),(b'',b'')):
   with self.subTest(source=source):
    with self.assertRaisesRegex(ValueError,'reference_original_identity_changed'):
     R.FrozenOriginalConfirmation(object(),source,config)
 def test_internal_reference_with_real_dataprovider_fixture(self):
  f=F.ProviderTests('test_actual_freqtrade_provider_and_deterministic_restart');f.setUp();self.addCleanup(f.doCleanups)
  cfg=json.dumps({'dry_run':True,'timeframe':'1h','exchange':{'pair_whitelist':list(f.snapshot._original)}},sort_keys=True).encode()
  f.snapshot._pins['original_source']=sha(SOURCE);f.snapshot._pins['execution_config']=sha(cfg)
  with patch.object(R,'ORIGINAL_B_SHA256',sha(SOURCE)),patch.object(R,'ORIGINAL_CONFIG_SHA256',sha(cfg)):
   checker=R.FrozenOriginalConfirmation(f.snapshot,SOURCE,cfg)
   analyzed=f.target.copy();analyzed['enter_long']=[0,1];analyzed['enter_short']=[0,0];analyzed['panel_execution_ms']=[3600000,7200000]
   f.dp._set_cached_df(f.pair,'1h',analyzed,CandleType.FUTURES);f.dp._set_dataframe_max_index(f.pair,2)
   now=datetime.fromtimestamp(7200,timezone.utc);kw=dict(target_pair=f.pair,target_frame=f.target,decision_ms=7200000,current_time=now,order_type='limit',amount=1.,rate=1.,time_in_force='GTC',entry_tag=None)
   sentinel=object()
   with patch.dict(__import__('sys').modules,{R._CORE_MODULE:sentinel}):
    self.assertTrue(checker.confirm(f.dp,side='long',**kw));self.assertIs(__import__('sys').modules[R._CORE_MODULE],sentinel)
   self.assertFalse(checker.confirm(f.dp,side='invalid',**kw))
   wrong=dict(kw,current_time=now+timedelta(hours=1));self.assertFalse(checker.confirm(f.dp,side='long',**wrong))
   forged=analyzed.copy();forged.loc[1,'enter_short']=1;f.dp._set_cached_df(f.pair,'1h',forged,CandleType.FUTURES)
   self.assertFalse(checker.confirm(f.dp,side='short',**kw))
   with self.assertRaisesRegex(ValueError,'reference_original_identity_changed'):R.FrozenOriginalConfirmation(f.snapshot,SOURCE+b'\n#shift(-1)',cfg)
   with self.assertRaisesRegex(ValueError,'reference_original_identity_changed'):R.FrozenOriginalConfirmation(f.snapshot,SOURCE,cfg+b' ')
if __name__=='__main__':unittest.main()
