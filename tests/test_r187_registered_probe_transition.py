"""Control-plane positive/negative cases. No credentials, network, or actuator."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from executor import account_native_client as account
from executor.account_gate_v1 import digest
from executor.freqtrade_consumer import Consumer
from executor.live_first_entry_v1 import PROBE, holdout_candidate_sha256
from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE, dynamic_policy, policy_for, validate_policy
from producer.contract_v1 import canonical, sha256
from tests.test_owner_target_policy_precheck import load
from tests.test_r55_ft10_execution import profile as engine_profile


class RegisteredRuleTransition(unittest.TestCase):
    def setUp(self):
        self.hub=load('R187_OWNER_HUB_COORDINATE')
        self.helper=load('R187_PREPARE_EXACT_CANDIDATE')
        self.pairs=sorted(s+'/USDT:USDT' for s in ('BTC','ETH','BNB','SOL'))
        fragment=dict(pairs=self.pairs,timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')
        self.files={'strategy.py':b'class Synthetic: pass','params.json':b'{}\n',
                    'config_fragment.json':canonical(fragment),'evidence.json':canonical(dict(freqtrade_version='2026.11'))}
        self.pin='e'*64
        self.old_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60)
        self.policy=dynamic_policy(algorithm=RULE_PROBE,rule_probe={'strategy_sha256':sha256(self.files['strategy.py']),
                                                                  'plan_sha256':self.pin})
        self.old=dict(environment='LIVE',exchange='binance',account_id='fixture',entry_sizing=MINIMUM_ENTRY_SIZING,
                      signal_ttl_seconds=60,credentials_file='fixture-reference',credentials_identity={'dev':1},
                      live_switch_file='fixture-switch-reference',account_policy=self.old_policy)
        self.target=dict(self.old,account_policy=self.policy,source_commit='b'*40,
                         execution_profile=engine_profile(account.OFFICIAL_FT11_ENGINE))
        self.plan=dict(schema='qf.live.cost-probe-plan.v2',engine='2026.11',entry_sizing=MINIMUM_ENTRY_SIZING,
                       purpose=PROBE,pairs=self.pairs,candidate_sha256=holdout_candidate_sha256(self.files))
        self.consumer=Mock(spec=Consumer)
        self.consumer._probe_originals.return_value=(self.plan,b'prereg',{'plan_sha256':self.pin})
        meta=dict(self.hub.FIXED,source_commit=self.target['source_commit'],receiver_source_commit='c'*40,
                  expected_probe_plan_sha256=self.pin,old_policy_hash=digest(self.old_policy),
                  required_execution_commission_pairs=self.pairs)
        self.p0=dict(m=meta,profile=self.target,oldscope=self.old,consumer=self.consumer,
                     D=dict(validate_policy=validate_policy,policy_for=policy_for,digest=digest),
                     manifest={'tag':meta['tag']})
        self.g=dict(verify_release=Mock(return_value=(self.p0['manifest'],copy.deepcopy(self.target))))

    def test_target_requires_independently_registered_exact_v2_pair_and_strategy(self):
        checked=self.hub.check_target(self.g,self.p0)
        self.assertEqual(checked['target_policy'],self.policy)
        self.consumer._probe_originals.assert_called_once()
        self.assertEqual(self.consumer._probe_originals.call_args.args[0],self.pin)
        self.assertIsNotNone(self.consumer._probe_originals.call_args.args[1].utcoffset())
        self.g['verify_release'].assert_called_once()
        changes=[
            ('no explicit transition',lambda p:p['m'].pop('expected_probe_plan_sha256')),
            ('uninitialized predecessor',lambda p:p['m'].update(uninitialized_predecessor={})),
            ('wrong old policy',lambda p:p['oldscope'].update(account_policy=dynamic_policy())),
            ('new account',lambda p:p['profile'].update(account_id='other')),
            ('not minimum',lambda p:p['profile'].update(entry_sizing='OTHER')),
            ('changed risk budget',lambda p:p['profile']['account_policy'].update(drawdown_fraction='0.3')),
            ('wrong engine',lambda p:p['profile'].update(execution_profile=engine_profile(account.OFFICIAL_FT10_ENGINE))),
            ('wrong strategy',lambda p:p['profile']['account_policy']['rule_probe'].update(strategy_sha256='7'*64)),
            ('wrong plan',lambda p:p['m'].update(expected_probe_plan_sha256='8'*64)),
            ('truncated pair set',lambda p:p['m'].update(required_execution_commission_pairs=self.pairs[:-1])),
        ]
        for label,change in changes:
            with self.subTest(label=label):
                p=copy.deepcopy(self.p0);change(p);g={'verify_release':Mock()}
                with self.assertRaises((ValueError,RuntimeError)):
                    self.hub.check_target(g,p)
                g['verify_release'].assert_not_called()
        for reason in ('live_probe_original_missing','live_probe_registration_window','live_probe_authority_scope'):
            with self.subTest(reason=reason):
                self.consumer._probe_originals.side_effect=ValueError(reason)
                self.g['verify_release'].reset_mock()
                with self.assertRaisesRegex(ValueError,reason):self.hub.check_target(self.g,self.p0)
                self.g['verify_release'].assert_not_called()

    def test_exact_prepare_rechecks_old_selection_then_consumes_original_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            cfg=root/'selected.json';before=b'previous exact configuration';cfg.write_bytes(before)
            profile=root/'profile.json';raw=canonical(self.target);profile.write_bytes(raw);profile.chmod(0o600)
            db=root/'consumer.sqlite3';self.consumer.db=db
            self.consumer.connect=lambda:sqlite3.connect(db)
            old=('prior','run','RUNNING',b'frozen')
            with self.consumer.connect() as con:
                con.execute('CREATE TABLE runs(digest TEXT, run_id TEXT, status TEXT, record BLOB)')
                con.execute('INSERT INTO runs VALUES(?,?,?,?)',old)
            receipt='9'*64
            rec={'native_profile_sha256':sha256(raw),'live_entry_admission':dict(kind=PROBE,receipt_sha256=receipt,original_sha256=self.pin)}
            self.consumer.publish_live_probe.return_value=receipt
            self.consumer.prepare.return_value=rec
            kw=dict(original_pin=self.pin,signed_files=self.files,required_pairs=self.pairs,expected_old=old,
                    config_path=cfg,config_bytes=before,profile_pin=sha256(raw),now=datetime.now(timezone.utc))
            def perform(**overrides):
                return self.helper.prepare_registered_probe(self.consumer,'target',profile,**dict(kw,**overrides))
            self.assertEqual(perform(),(receipt,rec))
            self.consumer.publish_live_probe.assert_called_once_with('target',profile,now=kw['now'],plan_sha256=self.pin)
            self.consumer.prepare.assert_called_once_with('target',now=kw['now'],native_profile=profile,execution_mode='LIVE')
            self.consumer.publish_live_probe.reset_mock();self.consumer.prepare.reset_mock()
            for changes in ({'profile_pin':'c'*64},{'original_pin':'9'*64},{'config_bytes':b'changed'},
                            {'signed_files':dict(self.files,**{'evidence.json':b'{"freqtrade_version":"2026.10"}'})},
                            {'expected_old':(*old[:2],'STOPPED',old[3])},{'required_pairs':self.pairs[:-1]}):
                with self.subTest(changes=list(changes)),self.assertRaises(RuntimeError):perform(**changes)
            self.consumer.publish_live_probe.assert_not_called()
            self.consumer.prepare.assert_not_called()
            self.assertEqual(cfg.read_bytes(),before)
            self.consumer.prepare.return_value=dict(rec,live_entry_admission=dict(rec['live_entry_admission'],kind='HOLDOUT'))
            with self.assertRaisesRegex(RuntimeError,'RECEIPT_CHANGED'):perform()
