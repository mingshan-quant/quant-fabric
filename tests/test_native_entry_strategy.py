"""Actual signed numerical strategy/callback with synthetic forecasts and clock.

No trading process, venue, profitability, current-fee provenance or deployment
claim. Reuses the same original signing/Root/worker fixture and publication.
"""
from datetime import datetime,timedelta,timezone
import copy,json,os
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import pandas as pd

from executor import freqtrade_bootstrap as boot
from executor.account_native_client import atomic
from executor.daily_probe_ctl import Blocked
from executor.freqtrade_supervisor import collect_native,risk_control
from executor.native_entry_version import publish_entry_data
from tests import test_native_entry_permit as wire
from tests.test_freqai_frozen_strategy import load_logic


class StrategyEntryData(unittest.TestCase):
    def setUp(self):
        self.w=wire.EntryPermit('runTest');self.w.setUp();self.addCleanup(self.w.doCleanups)
        self.w.guard.control_owner=os.getuid()
        source=self.w.base/'input/strategies/strategy.py'
        self.source_before=source.read_bytes();self.source=source
        scope=load_logic(self.source_before.decode());owner=self
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return owner.w.now if tz else owner.w.now.replace(tzinfo=None)
        scope['datetime']=Clock
        clock_patch=patch.object(boot,'datetime',Clock);clock_patch.start();self.addCleanup(clock_patch.stop)
        cls=scope['QFThinNRFrozenRidge'];self.strategy=cls.__new__(cls)
        self.strategy.config={'dry_run':True}
        self.strategy.dp=SimpleNamespace(funding_rate=lambda pair:dict(
            fundingTimestamp=int((self.w.now+timedelta(hours=2)).timestamp()*1000)))
        self.old_exit=self.strategy.custom_exit.__func__
        self.old_models=copy.deepcopy(self.strategy.model_exports)
        self.control()

    def control(self):
        account=self.w.poll()
        atomic(self.w.control/'entry_gate.json',dict(self.w.view,account_gate=account),mode=0o444)

    def frame(self,closed=None):
        # Deliberately synthetic forecast, not a new fit or market observation.
        row=dict(date=pd.Timestamp(closed or self.w.now)-pd.Timedelta(minutes=1),
                 do_predict=1,**{'&-return_60m':.01})
        model=self.strategy.model_exports[self.w.pair]
        row.update({name:0.0 for name in model['features']})
        row['qf_frozen_model_version']=model['model_version']
        return pd.DataFrame([row])

    def install(self):
        self.assertTrue(boot.install_entry_data_reader(self.strategy,self.w.guard,clock=lambda:self.w.now))

    def populate(self,frame=None):
        return self.strategy.populate_entry_trend(self.frame() if frame is None else frame,
                                                   {'pair':self.w.pair})

    def test_actual_callback_uses_new_fee_and_binds_candle_without_changing_exit_or_writer(self):
        self.assertEqual(int(self.populate()['enter_long'].sum()),0)  # Old fee expired.
        self.install();result=self.populate()
        self.assertEqual(int(result['enter_long'].sum()),1)
        marker=result.iloc[-1]['qf_entry_version_json']
        self.assertEqual(json.loads(marker),self.w.identity)
        identity=self.w.guard.entry_version_for(self.w.pair,wire.stamp(self.w.now),marker)
        self.assertEqual(identity,self.w.identity)
        self.assertTrue(self.w.guard.allow(now=self.w.now)[0])  # Original manifest is expired.
        self.assertEqual(self.strategy.commission_observations,self.w.material['data']['COMMISSION_OBSERVATIONS'])
        context=json.loads(result.iloc[-1]['qf_frozen_signal_context'])
        self.assertEqual(context['commission_funding_observation']['source_ref'],'EPHEMERAL_TEST_FEES')
        self.assertEqual(self.strategy.model_exports,self.old_models)
        self.assertIs(self.strategy.custom_exit.__func__,self.old_exit)
        trade=SimpleNamespace(enter_tag='freqai_frozen_60m',open_date_utc=self.w.now-timedelta(minutes=60))
        self.assertEqual(self.strategy.custom_exit(self.w.pair,trade,self.w.now,100,0),'freqai_horizon_due')
        self.assertEqual(self.source.read_bytes(),self.source_before)
        self.assertFalse(self.w.request(entry_version=identity));self.w.poll()
        self.assertTrue(self.w.request(entry_version=identity))

    def test_pre_activation_cached_candle_and_unmarked_signal_are_rejected(self):
        self.install();result=self.populate(self.frame(wire.NOW+timedelta(seconds=600)))
        self.assertEqual(int(result[['enter_long','enter_short']].to_numpy().sum()),0)
        self.assertEqual(result.iloc[-1]['qf_entry_version_json'],'')
        with self.assertRaisesRegex(Blocked,'cached_signal_entry_version_changed'):
            self.w.guard.entry_version_for(self.w.pair,wire.stamp(self.w.now),'')

    def test_new_candidate_does_not_relabel_an_old_cached_decision(self):
        self.install();old=self.populate().iloc[-1]['qf_entry_version_json']
        candidate=self.w.f.prepare(self.w.f.package('next-fees',fee_mutation=lambda rows:
            [rows[p]['60'].update(source_ref='NEXT_TEST_FEES') for p in rows]))
        self.w.material=publish_entry_data(self.w.consumer,self.w.record,candidate['package_sha256'],
                                            now=self.w.now+timedelta(seconds=1))
        self.w.identity=self.w.material['identity'];self.w.now=wire.NOW+timedelta(seconds=720)
        self.control()
        with self.assertRaisesRegex(Blocked,'cached_signal_entry_version_changed'):
            self.w.guard.entry_version_for(self.w.pair,wire.stamp(self.w.now),old)
        fresh=self.populate();self.assertEqual(json.loads(fresh.iloc[-1]['qf_entry_version_json']),self.w.identity)

    def test_tampered_publication_or_runtime_weights_close_only_new_entries(self):
        self.install()
        changed=copy.deepcopy(self.w.material)
        changed['data']['COMMISSION_OBSERVATIONS'][self.w.pair]['60']['source_ref']='TAMPER'
        atomic(self.w.control/'entry_version.json',changed,mode=0o444)
        result=self.populate();self.assertEqual(int(result['enter_long'].sum()),0)
        self.assertFalse(self.w.guard.allow(now=self.w.now)[0])
        self.assertIs(self.strategy.custom_exit.__func__,self.old_exit)
        atomic(self.w.control/'entry_version.json',self.w.material,mode=0o444)
        self.strategy.model_exports=copy.deepcopy(self.old_models)
        self.strategy.model_exports[self.w.pair]['coefficients'][0][0]+=.1
        self.assertEqual(int(self.populate()['enter_long'].sum()),0)

    def test_without_active_refresh_original_callback_and_gate_remain_compatible(self):
        (self.w.control/'entry_version.json').unlink()
        self.w.now=wire.NOW+timedelta(seconds=60)
        snapshot=collect_native(self.w.state,self.w.record)
        quotes={p:dict(mark='100',observed_at=wire.stamp(self.w.now))for p in self.w.record['pairs']}
        control=risk_control(snapshot,quotes,self.w.record,now=self.w.now)
        atomic(self.w.control/'entry_gate.json',control,mode=0o444)
        self.install();result=self.populate()
        self.assertEqual(int(result['enter_long'].sum()),1)
        self.assertEqual(result.iloc[-1]['qf_entry_version_json'],'')
        self.assertIsNone(self.w.guard.entry_version_for(self.w.pair,wire.stamp(self.w.now),''))
        self.assertTrue(self.w.guard.allow(now=self.w.now)[0])


if __name__=='__main__':unittest.main()
