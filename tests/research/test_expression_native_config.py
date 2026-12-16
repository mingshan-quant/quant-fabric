"""Synthetic native economics projection, never a registered input version."""
import copy,hashlib,json,unittest
from unittest.mock import patch
from producer import runtime_context_v1 as R
from producer import expression_reference_runner_v1 as B
from qf.runtime.mini import node_runtime_v1 as N

def enc(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()
def sha(b):return hashlib.sha256(b).hexdigest()

class NativeExpressionConfig(unittest.TestCase):
 def setUp(self):
  self.source=b'class QFExpressionPanel:\n    pass\n';self.pit=b'synthetic pit'
  self.packet=enc({'source_fee_per_side':0.0035,'rebalance_points':[{'decision_candle_open_ms':3600000,'executable_open_ms':7200000,'long':['BTCUSDT'],'short':['ETHUSDT']}]})
  price={'order_book_top':1,'price_side':'same','use_order_book':True}
  self.cfg={'dry_run':True,'trading_mode':'futures','margin_mode':'isolated','timeframe':'1h','stake_currency':'USDT','max_open_trades':12,'dry_run_wallet':600.0,'available_capital':600.0,'stake_amount':40.0,'fee':0.007,'tradable_balance_ratio':1.0,'exchange':{'name':'binance','pair_whitelist':['BTC/USDT:USDT'],'skip_pair_validation':True},'entry_pricing':price,'exit_pricing':price,'pairlists':[{'method':'StaticPairList'}],'unfilledtimeout':{'entry':10,'exit':10},'datadir':'/synthetic','strategy':'QFHistoricalPanel','qf_panel_history':{'frozen_book':{'points':[]}}}
  self.config=enc(self.cfg)
  self.body={'schema':'qf.expression-profile-inputs.v1','engine':'2026.11','pins':{'original_source':sha(self.source),'execution_config':sha(self.config),'packet':sha(self.packet),'pit':sha(self.pit)},'state':'PREPARED_UNREGISTERED','economic_qualification':'NOT_GRANTED'}
  self.profile=dict(self.body,profile_id=sha(enc(self.body)))
  for obj,name,val in ((B,'ORIGINAL_B_SHA256',sha(self.source)),(B,'ORIGINAL_CONFIG_SHA256',sha(self.config)),(R,'_EXPRESSION_B_PACKET_SHA256',sha(self.packet)),(R,'_EXPRESSION_B_PIT_SHA256',sha(self.pit))):
   p=patch.object(obj,name,val);p.start();self.addCleanup(p.stop)
 def derive(self):return R._expression_isolated_native_config(self.profile,self.packet,self.pit,self.source,self.config)
 def test_original_rejected_and_derived_actual_node_fee(self):
  with self.assertRaisesRegex(ValueError,'local_config_unknown_nonempty'):R.execution_config(self.cfg)
  result=self.derive();derived=result['config'];base=N.local_backtest_config({'config':derived});doubled=N.local_backtest_config({'config':derived},cost2x=True)
  self.assertEqual(base['fee'],0.0035);self.assertEqual(doubled['fee'],0.007)
  self.assertEqual(base['stake_amount'],40.);self.assertEqual(base['available_capital'],600.);self.assertEqual(base['max_open_trades'],12)
  self.assertNotIn('qf_panel_history',derived);self.assertNotIn('strategy',derived);self.assertEqual(result['state'],'ISOLATED_NOT_REGISTERED')
 def test_altered_original_or_unrecognized_historical_strategy_rejected(self):
  changed=copy.deepcopy(self.cfg);changed['strategy']='WrongStrategy';raw=enc(changed)
  with patch.object(B,'ORIGINAL_CONFIG_SHA256',sha(raw)):
   p=copy.deepcopy(self.profile);p['pins']['execution_config']=sha(raw);body={k:v for k,v in p.items() if k!='profile_id'};p['profile_id']=sha(enc(body))
   with self.assertRaises(ValueError):R._expression_isolated_native_config(p,self.packet,self.pit,self.source,raw)
  with self.assertRaises(ValueError):R._expression_isolated_native_config(self.profile,self.packet,self.pit,self.source,self.config+b' ')
