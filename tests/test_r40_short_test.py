from datetime import datetime,timedelta,timezone
import inspect,sys,types,unittest
from unittest.mock import patch
import pandas as pd
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from producer.eth_test_short_v3 import payload,archive,CLASS
from producer.contract_v1 import sign,verify,validate_manifest
from executor.intake_v1 import unpack,validate_contents
from executor.freqtrade_consumer import parameter_mode

NOW=datetime(2026,10,24,0,0,tzinfo=timezone.utc)
START=NOW+timedelta(minutes=10)
PAIR='ETH/USDT:USDT'

class ShortTest(unittest.TestCase):
    def setUp(self):
        self.manifest,self.files=payload(NOW,START)
        module=types.ModuleType('freqtrade.strategy');module.IStrategy=type('IStrategy',(),{})
        with patch.dict(sys.modules,{'freqtrade':types.ModuleType('freqtrade'),'freqtrade.strategy':module}):
            scope={};exec(compile(self.files['strategy.py'],'TEST_strategy.py','exec'),scope)
        self.strategy=scope[CLASS]();self.strategy.config={'dry_run':True}
    def test_signed_contract_DEFAULTS_both_sides_synthetic_key(self):
        key=Ed25519PrivateKey.generate();m=sign(self.manifest,key)
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
        m,files=unpack(archive(m,self.files));validate_manifest(m,now=NOW);verify(m,public)
        self.assertEqual(validate_contents(m,files)['config'],'PASS')
        self.assertEqual(parameter_mode(files['params.json'],CLASS,files['strategy.py']),'DEFAULTS')
        self.assertTrue(m['test']);self.assertEqual(self.manifest['expires_at'],'2026-11-01T00:00:00Z')
    def test_24_real_candle_opportunities_with_warmup_no_outside_or_zero_volume(self):
        frame=pd.DataFrame({'date':pd.date_range(START-timedelta(minutes=60),periods=190,freq='min'), 'volume':1})
        out=self.strategy.populate_entry_trend(frame,{'pair':PAIR})
        self.assertEqual(int(out.enter_long.sum()),24)
        self.assertTrue((out[out.enter_long==1].date>=START).all())
        out.loc[:,'volume']=0;self.assertEqual(int(self.strategy.populate_entry_trend(out,{'pair':PAIR}).enter_long.sum()),0)
    def test_confirm_current_slot_no_catchup_live_wrongpair_or_cap(self):
        s=self.strategy
        call=lambda **kw:s.confirm_trade_entry(pair=kw.get('pair',PAIR),order_type='market',amount=kw.get('amount',.01),rate=2400,
            time_in_force='GTC',current_time=kw.get('time',START+timedelta(minutes=1)),entry_tag='r40_short_test_v3',side='long')
        self.assertTrue(call());self.assertFalse(call(time=START+timedelta(minutes=2)))
        self.assertFalse(call(pair='BNB/USDT:USDT'));self.assertFalse(call(amount=1))
        s.config['dry_run']=False;self.assertFalse(call())
    def test_exit_120_seconds_with_original_callback_keywords_and_cooldown(self):
        trade=types.SimpleNamespace(open_date_utc=START)
        args=dict(pair=PAIR,trade=trade,current_time=START+timedelta(seconds=119),current_rate=2400,current_profit=-.001)
        self.assertIsNone(self.strategy.custom_exit(**args))
        args['current_time']+=timedelta(seconds=1)
        self.assertEqual(self.strategy.custom_exit(**args),'r40_short_max_hold')
        self.assertEqual(self.strategy.protections,[{'method':'CooldownPeriod','stop_duration_candles':2}])
    def test_past_unaligned_or_too_few_slots_refused(self):
        for start,slots in [(NOW,24),(START+timedelta(seconds=1),24),(START,10)]:
            with self.assertRaises(ValueError):payload(NOW,start,slots=slots)
    def test_wrong_market_no_signal_and_entry_exit_data_separate(self):
        frame=pd.DataFrame({'date':pd.date_range(START,periods=5,freq='min'),'volume':1})
        out=self.strategy.populate_entry_trend(frame,{'pair':'BTC/USDT:USDT'})
        self.assertEqual(out.enter_long.sum(),0)
        self.assertEqual(self.strategy.populate_exit_trend(out,{'pair':PAIR}).exit_long.sum(),0)

if __name__=='__main__':unittest.main()
