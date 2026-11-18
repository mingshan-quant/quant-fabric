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
from executor.account_native_client import atomic,entry_publication_path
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
        self.old_costs=copy.deepcopy(self.strategy.commission_observations)
        self.old_limits=copy.deepcopy(self.strategy.model_valid_until)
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
        self.assertEqual(self.strategy.commission_observations,self.old_costs)
        self.assertEqual(self.strategy.model_valid_until,self.old_limits)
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
        path=entry_publication_path(self.w.control,self.w.identity)
        atomic(path,changed,mode=0o444)
        result=self.populate();self.assertEqual(int(result['enter_long'].sum()),0)
        self.assertFalse(self.w.guard.allow(now=self.w.now)[0])
        self.assertIs(self.strategy.custom_exit.__func__,self.old_exit)
        atomic(path,self.w.material,mode=0o444)
        self.strategy.model_exports=copy.deepcopy(self.old_models)
        self.strategy.model_exports[self.w.pair]['coefficients'][0][0]+=.1
        self.assertEqual(int(self.populate()['enter_long'].sum()),0)

    def test_without_active_refresh_original_callback_and_gate_remain_compatible(self):
        entry_publication_path(self.w.control,self.w.identity).unlink()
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

    def early(self,*,subset=False):
        # A separate real signed case BEFORE the original fee/manifest expiry.
        with patch.object(StrategyEntryData,'control',lambda _case:None):
            case=StrategyEntryData('runTest');case.setUp()
        self.addCleanup(case.doCleanups)
        raw=case.w.f.package('early',pairs=[case.w.pair] if subset else None)
        case.w.candidate=case.w.f.prepare(raw,at=wire.NOW+timedelta(seconds=30))
        case.w.now=wire.NOW+timedelta(seconds=61)
        case.w.material=publish_entry_data(case.w.consumer,case.w.record,
            case.w.candidate['package_sha256'],now=case.w.now)
        case.w.identity=case.w.material['identity']
        return case

    def legacy_control(self):
        snapshot=collect_native(self.w.state,self.w.record)
        quotes={p:dict(mark='100',observed_at=wire.stamp(self.w.now))for p in self.w.record['pairs']}
        control=risk_control(snapshot,quotes,self.w.record,now=self.w.now)
        atomic(self.w.control/'entry_gate.json',control,mode=0o444)
        self.assertTrue(self.w.guard.allow(now=self.w.now)[0])
        return snapshot,quotes,control

    def test_unselected_staged_material_does_not_change_original_signals(self):
        case=self.early();case.legacy_control();case.install()
        for second in (61,120):
            case.w.now=wire.NOW+timedelta(seconds=second);case.legacy_control()
            result=case.populate(case.frame(wire.NOW+timedelta(seconds=60 if second==61 else 120)))
            self.assertEqual(int(result['enter_long'].sum()),1)
            self.assertEqual(result.iloc[-1]['qf_entry_version_json'],'')

    def test_staging_another_candidate_preserves_current_active_material(self):
        case=self.early();case.w.now=wire.NOW+timedelta(seconds=120);case.control();case.install()
        active=case.populate().iloc[-1]['qf_entry_version_json']
        following=case.w.f.prepare(case.w.f.package('following'),at=case.w.now)
        case.w.now+=timedelta(seconds=1)
        pending=publish_entry_data(case.w.consumer,case.w.record,following['package_sha256'],now=case.w.now)
        self.assertNotEqual(pending['identity']['candidate_package_sha256'],case.w.identity['candidate_package_sha256'])
        self.assertGreater(pending['identity']['effective_after'],wire.stamp(case.w.now))
        result=case.populate(case.frame(wire.NOW+timedelta(seconds=120)))
        self.assertEqual(result.iloc[-1]['qf_entry_version_json'],active)
        self.assertEqual(int(result['enter_long'].sum()),1)

    def test_subset_entry_callback_preserves_other_pairs_absolute_model_expiry(self):
        case=self.early(subset=True);case.w.now=wire.NOW+timedelta(seconds=120);case.control();case.install()
        case.populate()
        self.assertEqual(case.strategy.model_valid_until,case.old_limits)
        other=next(p for p in case.old_limits if p!=case.w.pair)
        end=pd.Timestamp(case.old_limits[other])
        bars=pd.DataFrame(dict(date=pd.date_range(end=end-pd.Timedelta(minutes=1),periods=61,freq='min'),
            open=100.,close=100.,high=101.,low=99.,volume=10.))
        self.assertEqual(case.strategy.populate_indicators(bars,{'pair':other}).iloc[-1]['do_predict'],0)

    def test_reverting_active_control_cannot_use_an_already_armed_candidate_permit(self):
        case=self.early();case.w.now=wire.NOW+timedelta(seconds=120)
        case.w.args.update(slot=wire.stamp(case.w.now),entry_version=case.w.identity)
        case.control();case.install();self.assertFalse(case.w.request());case.w.poll();self.assertTrue(case.w.request())
        case.legacy_control()
        kwargs=dict(pair=case.w.pair,side='buy',amount='0.2',rate='100',leverage='2',ordertype='limit',initial_order=True)
        self.assertTrue(case.w.guard.validate_order(kwargs,now=case.w.now)[0])
        with self.assertRaisesRegex(Blocked,'active_entry_version_changed'):
            case.w.worker.before_create(case.w.args['client_id'],kwargs)
        self.assertEqual(case.w.row()['phase'],'ARMED')

    def test_activating_candidate_cannot_upgrade_an_armed_original_unversioned_request(self):
        case=self.early();case.w.now=wire.NOW+timedelta(seconds=120)
        case.w.args.update(slot=wire.stamp(case.w.now),entry_version=None)
        snapshot,quotes,control=case.legacy_control()
        self.assertFalse(case.w.request())
        account=case.w.root.update(snapshot,control,lambda pairs:quotes)
        atomic(case.w.control/'entry_gate.json',dict(control,account_gate=account),mode=0o444)
        self.assertTrue(case.w.request())
        case.w.now+=timedelta(seconds=1);case.control()
        with self.assertRaisesRegex(Blocked,'active_entry_version_changed'):
            case.w.worker.before_create(case.w.args['client_id'],dict(pair=case.w.pair,side='buy',
                amount='0.2',rate='100',leverage='2',ordertype='limit'))
        self.assertEqual(case.w.row()['phase'],'ARMED')

    def test_withdrawal_during_projection_read_is_seen_by_final_control_read(self):
        from executor import account_native_client as client
        case=self.early();case.w.now=wire.NOW+timedelta(seconds=120)
        case.w.args.update(slot=wire.stamp(case.w.now),entry_version=case.w.identity)
        case.control();self.assertFalse(case.w.request());case.w.poll();self.assertTrue(case.w.request())
        original=client.read_entry_publication
        def withdraw(*args,**kwargs):
            material=original(*args,**kwargs)
            case.legacy_control()  # Root changes only the active gate during I/O.
            return material
        with patch.object(client,'read_entry_publication',side_effect=withdraw):
            with self.assertRaisesRegex(Blocked,'active_entry_version_changed'):
                case.w.worker.before_create(case.w.args['client_id'],dict(pair=case.w.pair,side='buy',
                    amount='0.2',rate='100',leverage='2',ordertype='limit'))
        self.assertEqual(case.w.row()['phase'],'ARMED')


if __name__=='__main__':unittest.main()
