"""Actual TEST-signed prepare/Root/Gate/Worker SQLite, never venue orders.

Synthetic model provenance/GET bytes only. Strategy callback, LIVE venue,
publisher opt-in generation and production adoption are separate coverage.
"""
import ast
import base64
import copy
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import pandas as pd

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor.account_native_client import WorkerPermit, atomic
from executor.account_native_root import NativeAccountRoot
from executor.current_commission import quotes, check_quote, base_quote
from executor.daily_probe_ctl import Blocked
from executor.freqtrade_bootstrap import EntryGuard
from executor.freqtrade_consumer import Consumer
from executor.freqtrade_supervisor import collect_native, risk_control
from executor.intake_v1 import Intake, unpack
from executor.position_policy import dynamic_policy, native_plan
from producer import contract_v1 as contract
from producer.contract_v1 import canonical, ContractError
from producer.freqai_frozen_strategy import render
from producer.package_v1 import build
from tests.test_freqai_frozen_strategy import exports
from tests.test_r55_ft10_execution import profile
from tools.build_input_support import build as build_support

NOW = datetime(2026,11,19,tzinfo=timezone.utc)
stamp = lambda t: t.isoformat().replace('+00:00','Z')
PRODUCER = 'TEST-runtime-commission'
ROOT = Path(__file__).resolve().parents[1]


class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return NOW if tz else NOW.replace(tzinfo=None)


class RuntimeCommissionPermit(unittest.TestCase):
    def setUp(self):
        p=patch.object(contract,'datetime',Clock);p.start();self.addCleanup(p.stop)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.now=NOW
        self.key=Ed25519PrivateKey.generate()
        self.intake=Intake(self.path/'intake');self.consumer=Consumer(self.intake,self.path/'consumer')
        models=exports();self.pairs=list(models);self.pair=self.pairs[0]
        scope=['TEST','binance','SYNTHETIC_RUNTIME_FEES']
        self.policy=dict(schema_version=1,mode='ROOT_CURRENT_V1',producer_id=PRODUCER,
            account_scope=scope,reader_source_commit='a'*40,
            model_valid_until={p:stamp(NOW+timedelta(seconds=7200))for p in self.pairs})
        support=self.path/'support'
        cfg=dict(schema_version=1,environment='TEST',exchange='binance',account_id=scope[-1],
            source_commit='a'*40,signal_ttl_seconds=60,daily_diagnostic=False,legacy_run_ids=[],
            support_directory=str(support),support_sha256=build_support(ROOT,support,current_commission=True),execution_profile=profile(),
            account_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60),
            simulation_wallet='2500')
        self.profile=self.path/'profile.json';self.profile.write_bytes(canonical(cfg));self.profile.chmod(0o444)
        costs={p:{'60':dict(complete=True,source_ref='SYNTHETIC_INITIAL_FEES',observed_at=stamp(NOW),
            valid_until=stamp(NOW+timedelta(seconds=600)),**{s:dict(entry_fee_rate=.0005,
                exit_fee_rate=.0005,funding_cost_rate=None)for s in('long','short')})}for p in models}
        source=render(models,costs,valid_until=self.policy['model_valid_until'],
                      execution_commission_read=self.policy).encode()
        self.evidence=dict(data_interval='SYNTHETIC_TEST_ONLY',data_sha256='0'*64,freqtrade_version='2026.10',
            fee_basis='TEST_ESTIMATE',funding_basis='TEST_UNKNOWN',trade_count='UNKNOWN',profit=0,
            max_drawdown=0,walk_forward='UNKNOWN',double_cost='UNKNOWN',lookahead='UNKNOWN',recursive='UNKNOWN',
            decision='TEST',generated_at=stamp(NOW),execution_commission_read=self.policy)
        self.files={'strategy.py':source,'params.json':canonical({}),
            'config_fragment.json':canonical(dict(pairs=self.pairs,timeframe='1m',trading_mode='futures',
                margin_mode='isolated',leverage_max='EXCHANGE')),'evidence.json':canonical(self.evidence)}
        raw=self.package('fee-model-lifetimes')
        manifest,_=unpack(raw)
        self.intake.register(PRODUCER,self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),
            manifest,trusted_receipt_sha256=hashlib.sha256(b'EPHEMERAL_TEST_REGISTRATION').hexdigest(),receiver='Main')
        self.record=self.prepare(raw)
        with self.consumer.connect()as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.record['package_sha256'],))
        self.base=self.consumer.directory/self.record['package_sha256']
        self.state=self.base/'state';self.control=self.base/'control';self.control.mkdir(mode=0o700)
        with sqlite3.connect(self.state/'trades.dryrun.sqlite')as c:
            c.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY,strategy TEXT,pair TEXT,is_open INTEGER)')
            c.execute('CREATE TABLE orders(order_id TEXT PRIMARY KEY,ft_trade_id INTEGER,ft_pair TEXT)')
        self.guard=EntryGuard(self.record,self.control/'entry_gate.json',self.state)
        self.guard.control_owner=os.getuid()
        self.worker=WorkerPermit(self.record,self.guard,control_owner=os.getuid(),clock=lambda:self.now)
        self.root=NativeAccountRoot(self.consumer,self.record,worker_uid=os.getuid(),clock=lambda:self.now)
        self.source_dir=self.consumer.directory/'live_sources';self.source_dir.mkdir(mode=0o700)
        self.refresh()
        self.plan=dict(policy=self.record['account_gate_scope']['account_policy'],leverage='2',notional='20',
            margin='10',price='100',stop_price='90',liquidation_price='50',side='long',amount='0.2')

    def package(self,label,files=None,*,expiry_seconds=7200):
        folder=self.path/label;folder.mkdir()
        for name,raw in (files or self.files).items():(folder/name).write_bytes(raw)
        return build(folder,dict(schema_version=1,producer_id=PRODUCER,package_version=label,test=True,
            strategy_class='QFThinNRFrozenRidge',generated_at=stamp(NOW),
            expires_at=stamp(NOW+timedelta(seconds=expiry_seconds))),self.key)

    def prepare(self,raw):
        rec=self.intake.package(raw)
        return self.consumer._authoritative(self.consumer.prepare(rec['manifest_sha256'],now=NOW,native_profile=self.profile))

    def refresh(self,rate='.0005',*,mutate=None):
        refs=[]
        for pair in self.pairs:
            body=json.dumps(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='.0002',
                                 takerCommissionRate=rate)).encode()
            refs.append(dict(endpoint='/fapi/v1/commissionRate',http_status=200,received_at=stamp(self.now),
                bytes=len(body),sha256=hashlib.sha256(body).hexdigest(),body_base64=base64.b64encode(body).decode()))
        doc=dict(schema_version=1,producer_id=PRODUCER,account_scope=self.policy['account_scope'],
            reader_source_commit='a'*40,valid_until=stamp(self.now+timedelta(seconds=600)),original_sources=refs)
        if mutate:mutate(doc)
        self.raw=canonical(doc);atomic(self.source_dir/'COMMISSION_CURRENT.json',doc,mode=0o444)

    def poll(self):
        snapshot=collect_native(self.state,self.record)
        prices=lambda pairs:{p:dict(mark='100',observed_at=stamp(self.now))for p in pairs}
        self.view=risk_control(snapshot,prices(self.pairs),self.record,now=self.now)
        self.account=self.root.update(snapshot,self.view,prices)
        atomic(self.control/'entry_gate.json',dict(self.view,account_gate=self.account),mode=0o444)
        return self.account

    def args(self,**updates):
        quote=dict(quotes(self.raw,self.policy,at=stamp(self.now))[self.pair],decided_at=stamp(self.now))
        result=dict(client_id='qf-runtime-fee',slot=stamp(self.now),pair=self.pair,notional='20',
            fee_rate=quote['fee_rate'],position_plan=self.plan,
            order_plan=dict(amount='0.2',price='100',notional='20',fee_rate=quote['fee_rate'],ordertype='limit'),
            commission_quote=quote)
        result.update(updates);return result

    def request(self,args):
        with sqlite3.connect(self.worker.db)as c:return self.worker.predispatch(c,**args)

    def row(self):
        with sqlite3.connect(self.worker.db)as c:return self.worker.row(c,'qf-runtime-fee')

    def test_actual_signed_optin_root_permit_and_worker_preserve_used_original(self):
        self.assertEqual(self.record['execution_commission_read'],self.policy)
        args=self.args();self.assertFalse(self.request(args))
        self.assertEqual(self.poll()['permit_state'],'AUTHORIZED')
        quote=args['commission_quote']
        with self.consumer.connect()as c:
            self.assertEqual(c.execute('SELECT body FROM account_gate_commission_originals WHERE source_sha256=?',
                (quote['source_sha256'],)).fetchone()[0],self.raw)
        self.assertTrue(self.request(args))
        self.worker.before_create(args['client_id'],dict(pair=self.pair,side='buy',amount='0.2',rate='100',
            leverage='2',ordertype='limit',initial_order=True))
        self.assertEqual(self.row()['phase'],'CREATE_ATTEMPTED')
        with self.consumer.connect()as c:
            body=json.loads(c.execute('SELECT body FROM account_gate_intents').fetchone()[0])
        self.assertEqual(body['commission_quote'],quote)

    def test_callback_fee_A_request_fee_B_rejects_before_request_commit(self):
        args=self.args(fee_rate='.0009');args['order_plan']['fee_rate']='.0009'
        with self.assertRaisesRegex(ValueError,'commission_quote_rate'):self.request(args)
        self.assertIsNone(self.row())

    def test_forged_packet_identity_rejected_by_root_without_demoting_writer(self):
        args=self.args();args['commission_quote']['source_sha256']='f'*64
        self.assertFalse(self.request(args));self.assertEqual(self.poll()['permit_state'],'REJECTED')
        self.assertEqual(self.row()['phase'],'REQUESTED')
        with self.consumer.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs').fetchone()[0],'RUNNING')

    def test_current_rotation_does_not_rewrite_original_request_or_create(self):
        args=self.args();self.assertFalse(self.request(args));self.poll()
        original=copy.deepcopy(self.row()['body']);self.now+=timedelta(seconds=1);self.refresh('.0008');self.poll()
        self.assertEqual(self.row()['body'],original)
        with self.assertRaises(Blocked):self.request(args)
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_expired_quote_and_model_deadline_never_gain_new_permission(self):
        args=self.args();self.now=NOW+timedelta(seconds=600)
        with self.assertRaisesRegex(ValueError,'commission_quote_expired'):self.request(args)
        self.now=NOW+timedelta(seconds=7200);self.refresh();args=self.args()
        with self.assertRaisesRegex(ValueError,'commission_quote_expired'):self.request(args)

    def test_optional_context_trimming_never_removes_quote_identity(self):
        args=self.args();args['position_plan']=copy.deepcopy(self.plan)
        args['position_plan']['signal_inputs']={self.pair:dict(signal_context_json='x'*18000)}
        body=self.worker.expected(**args)
        self.assertEqual(body['commission_quote'],args['commission_quote'])
        self.assertNotIn('signal_context_json',body['position_plan']['signal_inputs'][self.pair])

    def test_peer_callback_is_retained_with_the_original_request_without_changing_its_order(self):
        from tests.test_dynamic_position_policy import ForecastPlanContract

        self.poll()
        strategy = self.strategy()
        bot, _, control, frame = ForecastPlanContract().fixture()
        bot.strategy = strategy
        market = next(iter(bot.exchange.markets.values()))
        bot.exchange.markets = {pair:copy.deepcopy(market) for pair in self.pairs}
        frame['date'] = pd.date_range(end=self.now-timedelta(minutes=1), periods=len(frame), freq='min')
        peer = self.pairs[1]
        frames = {}
        for pair, prediction in ((self.pair, .003), (peer, .0001)):
            inputs = frame.copy()
            for column in strategy.model_exports[pair]['features']:
                inputs[column] = 0.
            inputs['&-return_60m'] = prediction
            inputs['qf_frozen_model_version'] = strategy.model_exports[pair]['model_version']
            frames[pair] = strategy.populate_entry_trend(inputs, {'pair':pair})
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frames[pair], None)
        row = frames[peer].iloc[-1]
        context = json.loads(row['qf_frozen_signal_context'])
        self.assertIsNone(context['entry_side'])
        quote = self.args()['commission_quote']

        def evaluate():
            return native_plan(bot, self.record, control, self.pair, '100', 'long', 'limit', fee_rate=quote['fee_rate'])

        order, plan = evaluate()
        observation = plan['nr_peer_input']
        self.assertEqual(observation['pair'], peer)
        self.assertEqual(observation['flags'], [0, 0])
        self.assertEqual(observation['analysis_json'], row['qf_frozen_signal_context'])
        self.assertEqual(observation['analysis_sha256'],hashlib.sha256(observation['analysis_json'].encode()).hexdigest())
        self.assertEqual(observation['quote_body']['commission_quote'], json.loads(row['qf_commission_quote_json']))
        args = self.args(position_plan=plan,order_plan=order,notional=order['notional'])
        self.assertFalse(self.request(args))
        original = self.row()['body']
        self.assertNotIn('nr_peer_input', original['position_plan'])
        with closing(sqlite3.connect(self.worker.db)) as connection:
            raw_body, = connection.execute('SELECT body FROM account_native_requests').fetchone()
            pin, raw_peer = connection.execute('SELECT body_sha256,observation FROM account_native_peer_inputs').fetchone()
        self.assertEqual(pin, hashlib.sha256(raw_body.encode()).hexdigest())
        self.assertEqual(json.loads(raw_peer), observation)
        self.assertEqual(json.loads(self.worker.request.read_bytes())['intent'], original)
        oversized = copy.deepcopy(plan)
        oversized['nr_peer_input']['analysis_json'] = 'x' * 17000
        without_optional = self.worker.expected(**dict(args, position_plan=oversized))
        self.assertEqual(without_optional, original)
        complete = frames[peer]
        frames[peer] = complete.copy()
        frames[peer]['qf_commission_quote_json'] = frames[self.pair]['qf_commission_quote_json']
        other_quote_order, other_quote_plan = evaluate()
        self.assertEqual(other_quote_order, order)
        self.assertNotIn('nr_peer_input', other_quote_plan)
        # A later missing or stale observation cannot rewrite a committed request.
        frames[peer] = complete.iloc[:-1]
        later_order, later_plan = evaluate()
        self.assertNotIn('nr_peer_input', later_plan)
        self.assertEqual(later_order, order)
        self.assertEqual(later_plan['excluded_signals'][peer]['reason'], 'NOT_SAME_CURRENT_SIGNAL_CANDLE')
        self.assertFalse(self.request(dict(args, position_plan=without_optional['position_plan'])))
        self.assertEqual(self.row()['body'], original)
        with closing(sqlite3.connect(self.worker.db)) as connection:
            self.assertEqual(connection.execute('SELECT body_sha256,observation FROM account_native_peer_inputs').fetchall(),
                             [(pin, raw_peer)])
        bot.exchange.create_order.assert_not_called()

    def test_unbound_optin_is_rejected_before_creating_candidate_directory(self):
        files=dict(self.files);e=copy.deepcopy(self.evidence)
        e['execution_commission_read']['model_valid_until'][self.pair]=stamp(NOW+timedelta(seconds=60))
        files['evidence.json']=canonical(e);raw=self.package('wrong-policy',files)
        digest=self.intake.package(raw)['manifest_sha256']
        with self.assertRaisesRegex(ContractError,'native_current_commission_policy_binding'):
            self.consumer.prepare(digest,now=NOW,native_profile=self.profile)
        self.assertFalse((self.consumer.directory/digest).exists())

    def strategy(self):
        from tests.test_freqai_frozen_strategy import load_logic
        from executor import freqtrade_bootstrap as boot
        owner=self
        class DecisionClock(datetime):
            @classmethod
            def now(cls,tz=None):return owner.now if tz else owner.now.replace(tzinfo=None)
        scope=load_logic(self.files['strategy.py'].decode());scope['datetime']=DecisionClock
        p=patch.object(boot,'datetime',DecisionClock);p.start();self.addCleanup(p.stop)
        cls=scope['QFThinNRFrozenRidge'];strategy=cls.__new__(cls)
        strategy.dp=SimpleNamespace(funding_rate=lambda pair:dict(
            fundingTimestamp=int((self.now+timedelta(hours=2)).timestamp()*1000)))
        self.assertTrue(boot.install_current_commission_reader(strategy,self.guard,clock=lambda:self.now))
        return strategy

    def frame(self,strategy):
        row=dict(date=pd.Timestamp(self.now)-pd.Timedelta(minutes=1),do_predict=1,
            **{'&-return_60m':.01},qf_frozen_model_version=strategy.model_exports[self.pair]['model_version'])
        row.update({name:0. for name in strategy.model_exports[self.pair]['features']})
        return pd.DataFrame([row])

    def candle_analysis(self):
        self.poll()
        strategy=self.strategy()
        if not hasattr(strategy,'_analyze_ticker_internal'):
            self.skipTest('Official Freqtrade candle cache required')
        strategy.config={}
        strategy.disable_dataframe_checks=False
        strategy._IStrategy__last_candle_seen_per_pair={}
        strategy.analyze_ticker=Mock(side_effect=strategy.populate_entry_trend)
        strategy.dp._set_cached_df=Mock()
        strategy.dp._emit_df=Mock()
        frame=self.frame(strategy)
        frame['close']=100.
        return strategy,frame

    def test_original_sdk_reanalyzes_one_missing_quote_candle_after_gate_opens(self):
        strategy,frame=self.candle_analysis()
        self.view['commission_quotes'].pop(self.pair)
        atomic(self.guard.control,dict(self.view,account_gate=self.account),mode=0o444)
        metadata={'pair':self.pair}
        first=strategy._analyze_ticker_internal(frame.copy(),metadata).iloc[-1]
        self.assertEqual((first['enter_long'],first['enter_short']),(0,0))

        self.now+=timedelta(seconds=6);self.refresh();self.poll()
        atomic(self.guard.control,dict(self.view,account_gate=self.account,new_entries_allowed=False),mode=0o444)
        strategy._analyze_ticker_internal(frame.copy(),metadata)
        self.assertEqual(strategy.analyze_ticker.call_count,1)

        self.poll()
        recovered=strategy._analyze_ticker_internal(frame.copy(),metadata).iloc[-1]
        self.assertEqual((recovered['enter_long'],recovered['enter_short']),(1,0))
        self.assertEqual(first['qf_commission_quote_status'],'commission_quote_missing')
        quote=self.guard.commission_quote_for(self.pair,stamp(NOW),recovered['qf_commission_quote_json'])
        self.assertEqual(quote['pair'],self.pair)
        self.assertTrue(strategy.process_only_new_candles)
        strategy._analyze_ticker_internal(frame.copy(),metadata)
        self.assertEqual(strategy.analyze_ticker.call_count,2)
        self.assertEqual(strategy.dp._set_cached_df.call_count,2)
        self.assertIsNone(self.row())

    def test_original_sdk_does_not_retry_an_expired_candle(self):
        strategy,frame=self.candle_analysis()
        self.view['commission_quotes'].pop(self.pair)
        atomic(self.guard.control,dict(self.view,account_gate=self.account),mode=0o444)
        metadata={'pair':self.pair}
        strategy._analyze_ticker_internal(frame.copy(),metadata)

        self.now+=timedelta(minutes=1);self.refresh();self.poll()
        strategy._analyze_ticker_internal(frame.copy(),metadata)
        self.assertEqual(strategy.analyze_ticker.call_count,1)
        following=frame.assign(date=frame['date']+pd.Timedelta(minutes=1))
        row=strategy._analyze_ticker_internal(following,metadata).iloc[-1]
        self.assertEqual((row['enter_long'],row['enter_short']),(1,0))
        self.assertEqual(strategy.analyze_ticker.call_count,2)
        self.assertTrue(strategy.process_only_new_candles)

    def test_original_sdk_does_not_retry_a_malformed_quote(self):
        strategy,frame=self.candle_analysis()
        self.view['commission_quotes'][self.pair]['policy_sha256']='0'*64
        atomic(self.guard.control,dict(self.view,account_gate=self.account),mode=0o444)
        metadata={'pair':self.pair}
        first=strategy._analyze_ticker_internal(frame.copy(),metadata).iloc[-1]
        self.assertEqual((first['enter_long'],first['enter_short']),(0,0))
        self.assertNotEqual(first['qf_commission_quote_status'],'commission_quote_missing')
        self.now+=timedelta(seconds=6);self.refresh();self.poll()
        strategy._analyze_ticker_internal(frame.copy(),metadata)
        self.assertEqual(strategy.analyze_ticker.call_count,1)

    def test_actual_callback_crosses_two_fee_expiries_then_preserves_model_exit_cutoff(self):
        self.poll();strategy=self.strategy();old=copy.deepcopy(strategy.commission_observations)
        models=copy.deepcopy(strategy.model_exports);limits=copy.deepcopy(strategy.model_valid_until)
        exit_fn=strategy.custom_exit.__func__;identities=[]
        for n,rate in [(0,'.0005'),(601,'.0007'),(1202,'.0009')]:
            self.now=NOW+timedelta(seconds=n);self.refresh(rate);self.poll()
            result=strategy.populate_entry_trend(self.frame(strategy),{'pair':self.pair})
            self.assertEqual(int(result.iloc[-1]['enter_long']),1)
            marker=result.iloc[-1]['qf_commission_quote_json']
            quote=self.guard.commission_quote_for(self.pair,stamp(self.now),marker)
            self.assertEqual(quote['fee_rate'],str(float(rate)))
            identities.append(quote['source_sha256'])
            self.assertEqual(strategy.commission_observations,old)
        self.assertEqual(len(set(identities)),3)
        self.assertEqual(strategy.model_exports,models);self.assertEqual(strategy.model_valid_until,limits)
        self.assertIs(strategy.custom_exit.__func__,exit_fn)
        self.now=NOW+timedelta(seconds=7200);self.refresh();self.poll()
        result=strategy.populate_entry_trend(self.frame(strategy),{'pair':self.pair})
        self.assertEqual(int(result[['enter_long','enter_short']].to_numpy().sum()),0)
        trade=SimpleNamespace(enter_tag='freqai_frozen_60m',open_date_utc=NOW)
        self.assertEqual(strategy.custom_exit(self.pair,trade,self.now,100,0),'freqai_horizon_due')
        with self.consumer.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM runs').fetchone()[0],1)

    def test_real_cached_callback_A_cannot_borrow_current_B_quote(self):
        self.poll();strategy=self.strategy()
        marker=strategy.populate_entry_trend(self.frame(strategy),{'pair':self.pair}).iloc[-1]['qf_commission_quote_json']
        self.now+=timedelta(seconds=1);self.refresh('.0008');self.poll()
        with self.assertRaisesRegex(Blocked,'cached_signal_commission_changed'):
            self.guard.commission_quote_for(self.pair,stamp(NOW),marker)

    def test_current_quote_is_kept_with_evaluated_no_signal_only(self):
        self.poll()
        strategy = self.strategy()
        frame = self.frame(strategy)
        frame['&-return_60m'] = .0001
        row = strategy.populate_entry_trend(frame, {'pair':self.pair}).iloc[-1]
        self.assertEqual((row['enter_long'], row['enter_short']), (0, 0))
        context = json.loads(row['qf_frozen_signal_context'])
        self.assertIsNone(context['entry_side'])
        quote = self.guard.commission_quote_for(self.pair, stamp(self.now), row['qf_commission_quote_json'])
        self.assertEqual(context['commission_funding_observation']['source_ref'],
                         'CURRENT_ACCOUNT_COMMISSION#' + quote['source_sha256'])
        self.assertIsNone(self.row())
        frame['do_predict'] = 0
        row = strategy.populate_entry_trend(frame, {'pair':self.pair}).iloc[-1]
        self.assertEqual(row['qf_frozen_signal_context'], '')
        self.assertEqual(row['qf_commission_quote_json'], '')

    def test_archive_write_failure_denies_only_request_and_keeps_real_writer(self):
        args=self.args();self.assertFalse(self.request(args))
        with self.consumer.connect()as c:
            c.execute('CREATE TABLE account_gate_commission_originals(source_sha256 TEXT PRIMARY KEY,body BLOB NOT NULL)')
            c.execute("CREATE TRIGGER synthetic_source_write_failure BEFORE INSERT ON account_gate_commission_originals "
                      "BEGIN SELECT RAISE(FAIL,'SYNTHETIC_SOURCE_WRITE_FAILURE'); END")
        self.assertEqual(self.poll()['permit_state'],'REJECTED')
        self.assertEqual(self.row()['phase'],'REQUESTED')
        with self.consumer.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs').fetchone()[0],'RUNNING')

    def test_unknown_request_does_not_resubmit_after_fee_refresh(self):
        args=self.args();self.assertFalse(self.request(args));self.poll();self.assertTrue(self.request(args))
        kwargs=dict(pair=self.pair,side='buy',amount='.2',rate='100',leverage='2',ordertype='limit',initial_order=True)
        self.worker.before_create(args['client_id'],kwargs);self.worker.unknown(args['client_id'])
        original=copy.deepcopy(self.row());self.now+=timedelta(seconds=1);self.refresh('.0008');self.poll()
        with self.assertRaises(Blocked):self.worker.before_create(args['client_id'],kwargs)
        self.assertEqual(self.row(),original)

    def test_original_archive_IO_crossing_deadline_cannot_authorize(self):
        self.now=NOW+timedelta(seconds=599)
        args=self.args();self.assertFalse(self.request(args));original=self.root._retain_commission_original
        def delayed(*a,**kw):
            result=original(*a,**kw);self.now=NOW+timedelta(seconds=600)
            return result
        with patch.object(self.root,'_retain_commission_original',side_effect=delayed):
            self.assertEqual(self.poll()['permit_state'],'REJECTED')
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_partial_provider_costs_do_not_block_other_legal_pair(self):
        self.refresh(mutate=lambda d:d['original_sources'].pop())
        self.poll();self.assertIn(self.pair,self.view['commission_quotes'])
        self.assertNotIn(self.pairs[1],self.view['commission_quotes'])
        strategy=self.strategy()
        result=strategy.populate_entry_trend(self.frame(strategy),{'pair':self.pair})
        self.assertEqual(int(result.iloc[-1]['enter_long']),1)

    def test_signed_legal_subset_may_keep_unused_export_deadlines(self):
        value=copy.deepcopy(self.policy);value['model_valid_until']={self.pair:value['model_valid_until'][self.pair]}
        files=dict(self.files);e=copy.deepcopy(self.evidence);e['execution_commission_read']=value
        files['evidence.json']=canonical(e)
        fragment=json.loads(files['config_fragment.json']);fragment['pairs']=[self.pair]
        files['config_fragment.json']=canonical(fragment)
        s=files['strategy.py'];node=next(n for n in ast.parse(s).body if isinstance(n,ast.Assign)
            and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='EXECUTION_COMMISSION_READ')
        lines=s.splitlines(keepends=True)
        files['strategy.py']=b''.join(lines[:node.lineno-1])+('EXECUTION_COMMISSION_READ = '+repr(value)+'\n').encode()+b''.join(lines[node.end_lineno:])
        record=self.prepare(self.package('signed-subset',files))
        self.assertEqual(record['pairs'],[self.pair]);self.assertEqual(record['execution_commission_read'],value)

    def test_root_requires_fee_rate_even_for_matching_worker_journal(self):
        args=self.args();self.assertFalse(self.request(args))
        body=self.row()['body'];body.pop('fee_rate');body.pop('order_plan')
        with sqlite3.connect(self.worker.db)as c:
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?',
                      (json.dumps(body),args['client_id']))
        atomic(self.state/'account_request.json',dict(schema_version=1,intent=body))
        self.assertEqual(self.poll()['permit_state'],'REJECTED')

    def test_expiry_after_gate_grant_is_local_not_observer_exception(self):
        self.now=NOW+timedelta(seconds=599)
        args=self.args();self.assertFalse(self.request(args))
        original=self.root.gate.revalidate_unconsumed_permit
        def cross(*a,**kw):
            result=original(*a,**kw);self.now=NOW+timedelta(seconds=600);return result
        with patch.object(self.root.gate,'revalidate_unconsumed_permit',side_effect=cross):
            self.assertNotEqual(self.poll()['permit_state'],'AUTHORIZED')
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_original_quote_survives_existing_SQLite_backup_primitive(self):
        args=self.args();self.assertFalse(self.request(args));self.poll()
        restored=self.path/'restored-consumer.sqlite3'
        with sqlite3.connect(self.consumer.db)as source,sqlite3.connect(restored)as target:
            source.backup(target)
        quote=args['commission_quote']
        with sqlite3.connect(restored)as c:
            original=c.execute('SELECT body FROM account_gate_commission_originals WHERE source_sha256=?',
                               (quote['source_sha256'],)).fetchone()[0]
            intent=json.loads(c.execute('SELECT body FROM account_gate_intents').fetchone()[0])
        self.assertEqual(original,self.raw)
        self.assertEqual(hashlib.sha256(original).hexdigest(),intent['commission_quote']['source_sha256'])

    def test_static_profile_cannot_opt_in_to_uninstalled_planner_branch(self):
        cfg=json.loads(self.profile.read_bytes());cfg.pop('account_policy');cfg.pop('simulation_wallet')
        target=self.path/'static-profile.json';target.write_bytes(canonical(cfg));target.chmod(0o444)
        raw=self.package('static-current-cost');digest=self.intake.package(raw)['manifest_sha256']
        with self.assertRaisesRegex(ContractError,'native_current_commission_dynamic_required'):
            self.consumer.prepare(digest,now=NOW,native_profile=target)
        self.assertFalse((self.consumer.directory/digest).exists())

    def legacy_files(self):
        values={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(self.files['strategy.py']).body
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
            and n.targets[0].id in ('FROZEN_EXPORTS','COMMISSION_OBSERVATIONS','MODEL_VALID_UNTIL')}
        files=dict(self.files);evidence=copy.deepcopy(self.evidence);evidence.pop('execution_commission_read')
        files['evidence.json']=canonical(evidence)
        files['strategy.py']=render(values['FROZEN_EXPORTS'],values['COMMISSION_OBSERVATIONS'],
            valid_until=values['MODEL_VALID_UNTIL']).encode()
        return files

    def test_shared_current_profile_preserves_unmarked_prepared_support(self):
        before=self.profile.read_bytes();helper='executor/current_commission.py'
        record=self.prepare(self.package('legacy-shared-profile',self.legacy_files()))
        self.assertNotIn('execution_commission_read',record)
        self.assertNotIn(helper,record['daily_support_sha256'])
        self.assertIn(helper,json.loads(before)['support_sha256'])
        inp=self.consumer.directory/record['package_sha256']/'input'
        self.assertFalse((inp/'qf_daily_support'/helper).exists())
        self.assertEqual(record['native_profile_sha256'],hashlib.sha256(before).hexdigest())
        self.assertEqual(self.profile.read_bytes(),before)
        self.consumer._check_prepared(record)

    def test_unused_current_helper_still_requires_known_hash_and_physical_file(self):
        cfg=json.loads(self.profile.read_bytes());helper='executor/current_commission.py'
        for label,edit,reason in [('bad-extra-hash',lambda x:x['support_sha256'].update({helper:'0'*64}),
                                   'daily_support_hash_mismatch'),
                                  ('unknown-extra',lambda x:x['support_sha256'].update({'executor/unknown.py':'0'*64}),
                                   'daily_fixed_support_manifest_required')]:
            changed=copy.deepcopy(cfg);edit(changed)
            target=self.path/(label+'.json');target.write_bytes(canonical(changed));target.chmod(0o444)
            raw=self.package(label,self.legacy_files());digest=self.intake.package(raw)['manifest_sha256']
            with self.assertRaisesRegex(ContractError,reason):
                self.consumer.prepare(digest,now=NOW,native_profile=target)
            self.assertFalse((self.consumer.directory/digest).exists())

    def test_shared_profile_daily_branch_keeps_exact_legacy_prepared_subset(self):
        from executor.daily_probe_ctl import WINDOW
        cfg=json.loads(self.profile.read_bytes())
        cfg.update(daily_diagnostic=True,daily_window=dict(WINDOW,first_date_jst='2026-11-19',
            last_date_jst='2026-11-19',valid_from=stamp(NOW),valid_until=stamp(NOW+timedelta(days=1))))
        target=self.path/'legacy-daily-profile.json';target.write_bytes(canonical(cfg));target.chmod(0o444)
        raw=self.package('legacy-shared-daily',self.legacy_files(),expiry_seconds=172800)
        digest=self.intake.package(raw)['manifest_sha256']
        record=self.consumer._authoritative(self.consumer.prepare(digest,now=NOW,native_profile=target))
        self.assertIn('daily_config_sha256',record)
        self.assertNotIn('executor/current_commission.py',record['daily_support_sha256'])
        self.consumer._check_prepared(record)
