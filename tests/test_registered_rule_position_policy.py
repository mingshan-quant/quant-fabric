"""Planning-only tests for the admitted four-pair delayed-return cost probe."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from decimal import Decimal
from types import SimpleNamespace
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from contextvars import ContextVar
from contextlib import closing
from unittest.mock import Mock, patch

import pandas as pd

from executor import position_policy as P
from executor.freqtrade_consumer import _policy_strategy
from executor.current_commission import base_quote, digest, REGISTERED_RULE_FEES
from executor.account_native_root import NativeAccountRoot
from executor.daily_native_bridge import DailyNativeRuntime, NativeWriter, registered_daily_entry
from executor.daily_native_ctl import command
from executor.daily_probe_ctl import Blocked, WINDOW, business_day, encoded
from executor.live_first_entry_v1 import PROBE, protected_first_entry, _registered_return_rule
from producer.contract_v1 import ContractError
from test_dynamic_position_policy import native_fixture, PAIR as FIXTURE_PAIR

PAIR = 'ETH/USDT:USDT'
MARKETS = frozenset((PAIR, 'BTC/USDT:USDT', 'SOL/USDT:USDT', 'BNB/USDT:USDT'))
CLASS = 'QFFrozenReturnCostProbe'


class QFFrozenReturnCostProbe:
    timeframe, lookback_hours, hold_hours, startup_candle_count = '1h', 672, 96, 674
    threshold, can_short, stoploss, signal_kind = .15, False, -.99, 'past_return'
    _pairs = MARKETS


class RegisteredRulePlanning(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 1, 0, 4, tzinfo=timezone.utc)
        self.hour = self.now.replace(second=0)
        self.bot, self.binding, self.control = native_fixture()
        self.bot.strategy = QFFrozenReturnCostProbe()
        self.bot.strategy._start = self.hour - timedelta(days=1)
        self.bot.strategy.end = self.bot.strategy._sample_end = self.now + timedelta(days=10)
        self.settings = {key: getattr(self.bot.strategy, key) for key in ('timeframe', 'lookback_hours',
                         'hold_hours', 'startup_candle_count', 'threshold', 'can_short', 'stoploss', 'signal_kind')}
        def stamp(value):
            return value.isoformat().replace('+00:00', 'Z')
        self.identity = dict(experiment_id='isolated', origin_trial_record_id='2'*64, prereg_sha256='1'*64,
                             parents={p: dict(trial=p, candidate=p, plan_sha256='5'*64, candidate_sha256='6'*64)
                                      for p in MARKETS}, paper_freeze_sha256='7'*64, paper_strategy_sha256='8'*64,
                             start=stamp(self.bot.strategy._start), sample_end=stamp(self.bot.strategy._sample_end),
                             paper_end=stamp(self.bot.strategy.end))
        self.source = self.render(self.identity, self.settings)
        self.pins = dict(strategy_sha256=sha256(self.source).hexdigest(), plan_sha256='3' * 64)
        self.policy = P.dynamic_policy(algorithm=P.RULE_PROBE, rule_probe=self.pins)
        self.scope = dict(account_policy=self.policy, entry_sizing='VENUE_MINIMUM', environment='LIVE', exchange='binance',
                          account_id='isolated', signal_ttl_seconds=60)
        self.proof = dict(kind=PROBE, receipt_sha256='4' * 64, original_sha256=self.pins['plan_sha256'],
                          registered_rule=dict(start=self.identity['start'], end=self.identity['sample_end'],
                                               settings=dict(self.settings, threshold=str(self.settings['threshold']),
                                                             stoploss=str(self.settings['stoploss'])), delay_hours=1, pairs=sorted(MARKETS),
                                               source_start=self.identity['start'], sample_end=self.identity['sample_end'],
                                               paper_end=self.identity['paper_end']),
                          valid_until=stamp(self.bot.strategy.end), probe_binding=dict(
                              plan_sha256=self.pins['plan_sha256'], registered_at=self.bot.strategy._start.isoformat(),
                              registration_sha256='a'*64, authority_sha256='b'*64))
        self.fees = dict(schema_version=2, mode=REGISTERED_RULE_FEES, producer_id='fixture',
                         account_scope=['LIVE','binance','isolated'], reader_source_commit='a'*40, pairs=sorted(MARKETS),
                         plan_sha256=self.pins['plan_sha256'], plan_valid_until=self.proof['registered_rule']['end'])
        self.binding.update(execution_commission_read=self.fees, producer_id='fixture', mode='LIVE', account_gate_scope=self.scope, pairs=sorted(MARKETS),
                            strategy_class=CLASS, strategy_sha256=self.pins['strategy_sha256'],
                            expires_at=stamp(self.bot.strategy.end), live_entry_admission=self.proof)
        self.bot.exchange.markets[PAIR] = self.bot.exchange.markets.pop(FIXTURE_PAIR)
        self.bot.exchange.markets[PAIR]['info'] = {'filters': [
            {'filterType': 'LOT_SIZE', 'minQty': '.001', 'maxQty': '10', 'stepSize': '.001'},
            {'filterType': 'MIN_NOTIONAL', 'notional': '5'}]}
        self.frame = pd.DataFrame(dict(date=pd.date_range(end=self.hour-timedelta(hours=1), periods=674, freq='h'),
                                       close=100., enter_long=0, closed_return=0.))
        self.frame.loc[672:, 'close'] = 120.
        self.frame.loc[673, 'closed_return'] = 120. / 100. - 1
        self.frame.loc[673, 'enter_long'] = 1
        self.bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, tf: (self.mark(self.frame, pair), None)

    def mark(self, frame, pair):
        frame = frame.copy()
        at = self.hour.isoformat().replace('+00:00', 'Z')
        frame['qf_commission_quote_json'] = json.dumps(dict(schema_version=1, policy_sha256=digest(self.fees),
            source_sha256='b'*64,pair=pair,observed_at=at,decided_at=at,valid_until=self.fees['plan_valid_until'],
            fee_rate='.002'))
        return frame

    def daily_case(self, directory):
        slot = self.hour.isoformat().replace('+00:00', 'Z')
        window = dict(WINDOW, first_date_jst='2026-12-01', last_date_jst='2026-12-02',
                      slot_jst='10:00', slot_utc='01:00', valid_from=slot,
                      valid_until='2026-12-03T01:00:00Z')
        config = dict(schema_version=1, mode='LIVE', pair=PAIR, direction='long', slot_jst='10:00',
                      capital_usdt='ACCOUNT', leverage='DYNAMIC', account_policy=self.policy,
                      entry_window_s=120, max_hold_s=120, account_id='isolated', writer_id='writer',
                      native_run_id='live-daily-fixture', window=window, default_enabled=False)
        control = command(config,True,self.hour-timedelta(minutes=3))
        self.binding.update(run_id=config['native_run_id'], daily_execution_role='OWNER_DAILY_DIAGNOSTIC',
                            daily_config_sha256=control['config_sha256'])
        for folder in ('input','control','state'):
            (directory/folder).mkdir()
        (directory/'input/daily_config.json').write_text(encoded(config))
        (directory/'control/daily_enable.json').write_text(encoded(control))
        db=directory/'state/entry_attempts.sqlite3'
        with closing(sqlite3.connect(db)) as c,c:
            c.execute("CREATE TABLE daily_probe_cycles(body TEXT)")
        client='qf-dp-'+sha256(('LIVE:isolated:'+business_day(self.hour)+':1').encode()).hexdigest()[:24]
        return config,control,slot,client,db

    def test_diagnostic_reaches_bound_venue_minimum_and_fee_without_a_strategy_signal(self):
        with TemporaryDirectory() as directory:
            config,change,slot,client,db=self.daily_case(Path(directory))
            quote=json.loads(self.mark(self.frame,PAIR).iloc[-1]['qf_commission_quote_json'])
            self.control['commission_quotes']={PAIR:base_quote(quote)}
            self.bot.exchange.markets[PAIR]['info']['filters'].append(
                {'filterType':'MARKET_LOT_SIZE','minQty':'.001','maxQty':'10','stepSize':'.001'})
            self.bot.exchange.fetch_funding_rate=Mock(return_value=dict(symbol=PAIR,
                timestamp=int(time.time()*1000),info={'markPrice':'100'}))
            account=SimpleNamespace(row=Mock(return_value=None),predispatch=Mock(return_value=False))
            runtime=SimpleNamespace(binding=self.binding,config=config,clock=lambda:self.now,
                command=lambda:change,authorize_entry=Mock(),read_entry_gate=lambda:self.control,
                account=account,guard=SimpleNamespace(db=db))
            writer=NativeWriter(runtime,self.bot,collect=None,quotes=None,trade_get=None,commit=None,exit_check=None)
            writer.entry_client_id=client
            self.bot.dataprovider.get_analyzed_dataframe.reset_mock()
            with patch.object(P,'datetime',wraps=datetime) as clock:
                clock.now.return_value=self.now
                result=writer._minimum(PAIR,Decimal('100'),Decimal('100'))
            self.assertEqual(Decimal(result['amount']),Decimal('.05'))
            self.assertEqual(result['position_plan']['daily_diagnostic']['slot'],slot)
            self.assertEqual(base_quote(result['commission_quote']),base_quote(quote))
            self.bot.dataprovider.get_analyzed_dataframe.assert_not_called()
            cycle=dict(entry_id=client,slot=slot,status='PLANNED',pair=PAIR)
            with closing(sqlite3.connect(db)) as c,c:
                c.execute("INSERT INTO daily_probe_cycles VALUES(?)",(encoded(cycle),))
                self.assertFalse(writer.prepare_account(c,cycle,result,dict(ask='100',pair=PAIR)))
            supplied=account.predispatch.call_args.kwargs
            self.assertEqual(supplied['commission_quote'],result['commission_quote'])
            self.assertEqual(Decimal(supplied['fee_rate']),Decimal('.002'))
            account.predispatch.side_effect=ValueError('commission_quote_expired')
            with closing(sqlite3.connect(db)) as c:
                with self.assertRaisesRegex(Blocked,'commission_quote_expired'):
                    writer.prepare_account(c,cycle,result,dict(ask='100',pair=PAIR))
            root=SimpleNamespace(base=Path(directory),owner=os.getuid(),uid=os.getuid())
            body=dict(client_order_id=client,intent_id=client,signal_at=slot,pair=PAIR,
                      leverage='1',position_plan=supplied['position_plan'],order_plan=supplied['order_plan'])
            NativeAccountRoot._check_registered_daily(root,self.binding,body,self.now)
            for change in (dict(leverage='5',side='short'),dict(exposure_basis='OTHER')):
                with self.assertRaisesRegex(ValueError,'account_registered_daily_plan'):
                    wrong=dict(body,position_plan=dict(body['position_plan'],**change))
                    NativeAccountRoot._check_registered_daily(root,self.binding,wrong,self.now)
            with self.assertRaisesRegex(ValueError,'unbound_registered_daily_entry'):
                NativeAccountRoot._check_registered_daily(root,self.binding,dict(body,pair='BNB/USDT:USDT'),self.now)
            with closing(sqlite3.connect(db)) as c,c:
                c.execute('DELETE FROM daily_probe_cycles')
            with self.assertRaisesRegex(ValueError,'account_registered_daily_cycle_required'):
                NativeAccountRoot._check_registered_daily(root,self.binding,body,self.now)
            self.bot.exchange.create_order.assert_not_called()
            self.frame.iloc[-2:, self.frame.columns.get_loc('close')]=100.
            self.frame.loc[673,['closed_return','enter_long']]=[0.,0]
            with self.assertRaisesRegex(ValueError,'dynamic_rule_signal_absent'):
                self.plan()

    def test_daily_rejects_disabled_expired_or_wrong_identity_and_preserves_ordinary_callback(self):
        with TemporaryDirectory() as directory:
            config,active,slot,client,_=self.daily_case(Path(directory))
            proof=registered_daily_entry(self.binding,config,active,client_id=client,pair=PAIR,slot=slot,now=self.now)
            for value,identity,now in ((command(config,False,self.hour),client,self.now),
                (active,client,self.hour+timedelta(seconds=61)),(active,'qf-dp-other',self.now)):
                with self.assertRaisesRegex(ValueError,'unbound_registered_daily_entry'):
                    registered_daily_entry(self.binding,config,value,client_id=identity,pair=PAIR,slot=slot,now=now)
            journal=SimpleNamespace(context=ContextVar('daily_test_request',default=None),
                                    lookup=Mock(return_value={'state':'DISPATCHED'}))
            worker=SimpleNamespace(journal=journal,guard=SimpleNamespace(context=ContextVar('entry_test',default=None)),
                authorize_entry=Mock(),clock=lambda:self.now,binding=self.binding,config=config,command=lambda:active,
                writer=SimpleNamespace(_cycle=Mock(return_value=dict(status='ENTRY_INTENT',slot=slot,pair=PAIR))))
            original=Mock(return_value=False)
            args=dict(pair=PAIR,side='long',order_type='market',entry_tag=client,amount=5./100.,rate=100.)
            self.assertFalse(DailyNativeRuntime.confirm_registered_entry(worker,original,**args))
            original.assert_called_once_with(**args)
            journal.context.set(client)
            worker.guard.context.set(dict(kind='ENTRY',daily_request_id=client,client_id=client,signal_at=slot,
                position_plan=dict(amount='.05',leverage='1',daily_diagnostic=proof),
                order_plan=dict(amount='.05',notional='5',ordertype='market')))
            self.assertTrue(DailyNativeRuntime.confirm_registered_entry(worker,original,**args))
            self.assertFalse(DailyNativeRuntime.confirm_registered_entry(worker,original,**dict(args,amount=.06)))
            self.assertFalse(DailyNativeRuntime.confirm_registered_entry(worker,original,**dict(args,rate=101.)))
            from freqtrade.enums import TradingMode
            from freqtrade.freqtradebot import FreqtradeBot
            from freqtrade.wallets import Wallets
            rate=99.1
            stake=float(Decimal('.05')*Decimal(str(rate)))
            wallet=SimpleNamespace(get_available_stake_amount=Mock(return_value=100.),_local_log=Mock())
            wallet.validate_stake_amount=lambda **kw: Wallets.validate_stake_amount(wallet,**kw)
            sdk=SimpleNamespace(strategy=SimpleNamespace(order_time_in_force={'entry':'GTC'},stoploss=-.99,
                custom_entry_price=lambda **kw:kw['proposed_rate'],
                custom_stake_amount=lambda **kw:P.frozen_stake(worker.guard.context,kw['proposed_stake'])),
                exchange=SimpleNamespace(create_order=Mock(side_effect=RuntimeError('isolated_wire_boundary')),
                    get_max_leverage=lambda *_:10.,get_min_pair_stake_amount=lambda *_:4.9,
                    get_max_pair_stake_amount=lambda *_:100.),
                wallets=wallet,trading_mode=TradingMode.FUTURES,get_valid_price=lambda custom,requested:custom)
            sdk.get_valid_enter_price_and_stake=lambda *a:FreqtradeBot.get_valid_enter_price_and_stake(sdk,*a)
            worker.guard.context.get()['position_plan']['margin']='5'
            sdk.strategy.confirm_trade_entry=lambda **kw:DailyNativeRuntime.confirm_registered_entry(worker,original,**kw)
            with self.assertRaisesRegex(RuntimeError,'isolated_wire_boundary'):
                FreqtradeBot.execute_entry(sdk,PAIR,stake,rate,ordertype='market',enter_tag=client,leverage_=1.0)
            self.assertEqual(sdk.exchange.create_order.call_args.kwargs['amount'],stake/rate)
            sdk.exchange.create_order.reset_mock()
            wallet.get_available_stake_amount.return_value=4.
            self.assertFalse(FreqtradeBot.execute_entry(sdk,PAIR,stake,rate,ordertype='market',enter_tag=client,leverage_=1.0))
            sdk.exchange.create_order.assert_not_called()
            wallet.get_available_stake_amount.return_value=100.
            worker.writer._cycle.side_effect=sqlite3.OperationalError
            self.assertFalse(DailyNativeRuntime.confirm_registered_entry(worker,original,**args))
            self.assertFalse(FreqtradeBot.execute_entry(sdk,PAIR,stake,rate,ordertype='market',enter_tag=client,leverage_=1.0))
            sdk.exchange.create_order.assert_not_called()
            original.assert_called_once_with(**args)

    @staticmethod
    def render(identity, settings):
        attrs = ''.join(f'    {key} = {val!r}\n' for key, val in settings.items())
        return f'FROZEN_RULE_BINDING = {identity!r}\nclass {CLASS}:\n{attrs}'.encode()

    def plan(self):
        with patch.object(P, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.now
            return P.native_plan(self.bot, self.binding, self.control, PAIR, '100', 'long', 'limit', fee_rate='.002')

    def test_keyless_rule_can_plan_with_paper_tariff_but_cannot_supply_live_authority(self):
        from executor.account_native_client import MINI_PAPER_ENGINES, MINI_PAPER_PROFILE, h, paper_run_id
        from executor.current_commission import check_quote

        _, live = self.plan()
        package = 'f'*64
        run = paper_run_id(package, '2026.11')
        profile = dict(engine=MINI_PAPER_ENGINES['2026.11'], scope=MINI_PAPER_PROFILE)
        self.binding.pop('live_entry_admission')
        self.binding.pop('execution_commission_read')
        self.binding.update(mode='DRYRUN', execution_profile=profile, execution_profile_sha256=h(profile),
                            freqtrade_version_required='2026.11', run_id=run, package_sha256=package,
                            account_execution_role='ORIGINAL_STRATEGY', paper_rule_commission=self.fees,
                            paper_rule=dict(registered_rule=self.proof['registered_rule'],
                                plan_sha256=self.pins['plan_sha256'], prereg_sha256='a'*64, replay_sha256='b'*64))
        self.scope.update(environment='TEST', live_enabled=False, run_id=run, package_sha256=package,
                          execution_profile_sha256=h(profile), entry_mode='STRATEGY', legacy_run_ids=[])
        _, simulated = self.plan()
        self.assertEqual((simulated['weights'], simulated['signal_inputs']),
                         (live['weights'], live['signal_inputs']))
        marker = json.loads(self.mark(self.frame, PAIR).iloc[-1]['qf_commission_quote_json'])
        with self.assertRaises(ValueError):
            check_quote(self.binding, marker, PAIR, marker['decided_at'], now=self.now)
        with patch.dict(self.binding['paper_rule'], plan_sha256='0'*64):
            with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_binding'):
                self.plan()
        self.scope.update(environment='LIVE', live_enabled=True)
        self.binding['mode'] = 'LIVE'
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_binding'):
            self.plan()

    def test_flat_or_moving_last_hour_preserves_the_same_rule_signal_risk_and_minimum(self):
        first_order, first_plan = self.plan()
        self.frame.loc[673, 'close'] = 121.
        order, plan = self.plan()
        self.assertEqual((first_order, first_plan), (order, plan))
        self.assertEqual(plan['algorithm'], P.RULE_PROBE)
        self.assertEqual(plan['capital_stop_ratio'], '0.99')
        inputs = plan['signal_inputs'][PAIR]
        self.assertEqual(inputs['sample_count'], 577)
        self.assertEqual(float(inputs['strength']), 120. / 100. - 1)
        measured = self.frame['close'].iloc[:-1].pct_change(96, fill_method=None).dropna().std()
        self.assertEqual(float(plan['allocation_risk_distance']), measured)
        self.assertNotEqual(plan['allocation_risk_distance'], plan['capital_stop_ratio'])
        self.assertGreater(float(plan['original_allocation_notional']), 0)
        self.bot.exchange.create_order.assert_not_called()

    def test_incomplete_flat_risk_or_inconsistent_delayed_signal_refuse(self):
        original = self.frame.copy()
        self.frame.loc[100, 'date'] = self.frame.loc[99, 'date']
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_history_clock'):
            self.plan()
        self.frame = original.copy()
        self.frame.loc[673, 'closed_return'] = .3
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_signal_changed'):
            self.plan()
        self.frame = original.copy()
        self.frame.loc[672, 'close'] = 100.
        self.frame.loc[673, ['closed_return', 'enter_long']] = [0., 0]
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_signal_absent'):
            self.plan()
        self.frame = original.copy()
        self.frame['close'] = [2. ** (index // 96) for index in range(674)]
        self.frame.loc[673, 'closed_return'] = self.frame.loc[672, 'close'] / self.frame.loc[0, 'close'] - 1
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_holding_risk_unknown'):
            self.plan()

    def test_wrong_proof_scope_and_expired_request_refuse(self):
        for doc, key, value in ((self.proof, 'kind', 'HOLDOUT'), (self.proof, 'original_sha256', '8' * 64),
                                (self.binding, 'strategy_sha256', '9' * 64), (self.binding, 'pairs', [PAIR]),
                                (self.scope, 'entry_sizing', None), (self.scope, 'environment', 'TEST')):
            with self.subTest(key=key), patch.dict(doc, {key: value}):
                with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_binding'):
                    self.plan()
        with patch.dict(self.proof, {'valid_until': self.now.isoformat()}):
            with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_window'):
                self.plan()
        with patch.dict(self.proof['registered_rule'], {'start': (self.hour + timedelta(seconds=1)).isoformat()}):
            with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_window'):
                self.plan()
        self.now += timedelta(minutes=2)
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_window'):
            self.plan()

    def test_real_cash_and_liquidation_refusals_survive_the_new_algorithm(self):
        self.control['account_gate']['unreflected_reservations'] = '100'
        with self.assertRaisesRegex(ValueError, 'dynamic_no_available_balance'):
            self.plan()
        self.control['account_gate']['unreflected_reservations'] = '0'
        self.bot.exchange.dry_run_liquidation_price.return_value = 100.
        self.bot.exchange.dry_run_liquidation_price.side_effect = None
        with self.assertRaises(P.LiquidationStopRefusal):
            self.plan()
        self.bot.exchange.create_order.assert_not_called()

    def test_native_stake_floor_and_liquidation_use_the_actual_engine_formulas(self):
        from freqtrade.enums import MarginMode, TradingMode
        from freqtrade.exchange.binance import Binance

        # Synthetic instrument with genuine Binance SDK floors and isolated liquidation.
        market = self.bot.exchange.markets[PAIR]
        market['limits'] = {'cost': {'min': 5.0}, 'amount': {'min': .001}}
        native = SimpleNamespace(_config={}, markets={PAIR: market}, trading_mode=TradingMode.FUTURES,
                                 margin_mode=MarginMode.ISOLATED,
                                 get_maintenance_ratio_and_amt=lambda pair, margin: (.004, 0.0))
        for name in ('_get_stake_amount_limit', '_contracts_to_amount', 'get_contract_size',
                     '_get_stake_amount_considering_leverage'):
            setattr(native, name, getattr(Binance, name).__get__(native))
        self.bot.exchange.get_min_pair_stake_amount.side_effect = Binance.get_min_pair_stake_amount.__get__(native)
        self.bot.exchange.dry_run_liquidation_price.side_effect = Binance.dry_run_liquidation_price.__get__(native)
        order, plan = self.plan()
        leverage = Decimal(plan['leverage'])
        self.assertEqual(leverage, 2)
        floor = Decimal(str(self.bot.exchange.get_min_pair_stake_amount(PAIR, 100., -.99, float(leverage))))
        self.assertEqual(floor, Decimal('3.75'))
        self.assertEqual(Decimal(order['amount']), Decimal('.075'))
        self.assertLess(Decimal('.074') * 100 / leverage, floor)
        self.assertGreaterEqual(Decimal('.079') * 100 / leverage, floor)
        self.assertTrue(all(x['reason'] == 'dynamic_liquidation_not_outside_stop'
                            for x in plan['leverage_attempts'][:-1]))
        self.assertGreater(len(plan['leverage_attempts']), 1)
        self.assertLess(Decimal(plan['liquidation_price']), Decimal(plan['stop_price']))
        last = plan['leverage_attempts'][-1]
        self.assertEqual(Decimal(last['liquidation_wallet_balance']),
                         Decimal(last['margin']) - Decimal(order['notional']) * Decimal(order['fee_rate']))
        self.bot.exchange.create_order.assert_not_called()

    def test_missing_peer_is_excluded_but_target_gaps_and_future_data_refuse(self):
        bad_pair = next(p for p in MARKETS if p != PAIR)
        peer = self.frame.drop(300)
        self.bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, tf: (
            self.mark(peer if pair == bad_pair else self.frame, pair), None)
        order, plan = self.plan()
        self.assertEqual(plan['excluded_signals'][bad_pair], {'reason': 'dynamic_rule_history_incomplete'})
        self.assertNotIn(bad_pair, plan['weights'])
        self.assertGreater(Decimal(order['amount']), 0)
        self.bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, tf: (
            self.mark(peer if pair == PAIR else self.frame, pair), None)
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_history_incomplete'):
            self.plan()
        peer = self.frame.tail(2).copy()
        peer['date'] += timedelta(hours=1)
        self.bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, tf: (
            self.mark(peer if pair == bad_pair else self.frame, pair), None)
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_future_candle'):
            self.plan()

    def test_registered_planner_rejects_missing_wrong_symbol_and_changed_scalar_fee(self):
        for change in ('missing', 'pair', 'rate'):
            def analyzed(pair, timeframe):
                frame = self.mark(self.frame, pair)
                if pair == PAIR:
                    quote = json.loads(frame.iloc[-1]['qf_commission_quote_json'])
                    if change == 'pair':
                        quote['pair'] = 'SOL/USDT:USDT'
                    if change == 'rate':
                        quote['fee_rate'] = '.004'
                    frame['qf_commission_quote_json'] = '' if change == 'missing' else json.dumps(quote)
                return frame, None
            self.bot.dataprovider.get_analyzed_dataframe.side_effect = analyzed
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'dynamic_rule_pair_commission_unavailable'):
                self.plan()
        self.bot.exchange.create_order.assert_not_called()

    def test_rule_quote_is_limited_by_the_protected_plan_without_changing_original_packet(self):
        import base64
        from executor.current_commission import quotes
        stamp = lambda dt: dt.isoformat().replace('+00:00','Z')
        end = self.now + timedelta(seconds=10)
        self.fees['plan_valid_until'] = stamp(end)
        body = json.dumps(dict(symbol='ETHUSDT', makerCommissionRate='.001', takerCommissionRate='.002')).encode()
        packet = json.dumps(dict(schema_version=1, producer_id=self.fees['producer_id'],
            reader_source_commit=self.fees['reader_source_commit'], account_scope=self.fees['account_scope'],
            valid_until=stamp(end+timedelta(minutes=5)), original_sources=[dict(endpoint='/fapi/v1/commissionRate',
                http_status=200, received_at=stamp(self.now), bytes=len(body), sha256=sha256(body).hexdigest(),
                body_base64=base64.b64encode(body).decode())])).encode()
        result = quotes(packet, self.fees, at=stamp(self.now))
        self.assertEqual(set(result), {PAIR})
        self.assertEqual((result[PAIR]['valid_until'], result[PAIR]['source_sha256'], result[PAIR]['fee_rate']),
                         (stamp(end), sha256(packet).hexdigest(), '0.002'))
        with self.assertRaisesRegex(ValueError,'commission_rule_plan_expired'):
            quotes(packet, self.fees, at=stamp(end))

    def test_registration_compares_original_source_plan_fragment_and_parent_members(self):
        from copy import deepcopy
        pairs = ['ADA/USDT:USDT', PAIR]
        parents = {p: dict(parent_trial_id=p, candidate_id=p, parent_plan={'sha256':'5'*64},
                           parent_candidate={'sha256':'6'*64}) for p in pairs}
        trial = dict(family='GENERATED_PAST_RETURN_1H', pairs=pairs,
                     rule=dict(direction='long', timeframe='1h', lookback_hours=120, hold_hours=16,
                               threshold_strict_gt='0.12', decision_delay_hours=1),
                     execution_cost_sampling=dict(start=self.identity['start'], end=self.identity['sample_end']),
                     parent_paper=dict(schema='generated_return_forward/v2', parent_plans=parents,
                                       freeze_sha256='7'*64, strategy_sha256='8'*64))
        settings = dict(self.settings, lookback_hours=120, hold_hours=16, threshold=.12, stoploss=-.8,
                        startup_candle_count=122)
        ident = dict(self.identity, parents={p: dict(trial=p, candidate=p, plan_sha256='5'*64,
                                                     candidate_sha256='6'*64) for p in pairs})
        plan = dict(pairs=pairs, start=ident['start'], end=ident['sample_end'],
                    **{k: ident[k] for k in ('origin_trial_record_id', 'experiment_id', 'prereg_sha256')})
        def project(row, scoped, source):
            files = {'strategy.py': source, 'evidence.json': json.dumps({'execution_commission_read':{'plan_valid_until':scoped['end']}}).encode(), 'config_fragment.json': json.dumps(dict(pairs=pairs,timeframe='1h')).encode()}
            return _registered_return_rule(files, CLASS, scoped, json.dumps(dict(result=row)).encode())
        raw = self.render(ident, settings)
        proof = project(trial, plan, raw)
        self.assertEqual((proof['pairs'], proof['settings'], proof['delay_hours']), (pairs, dict(settings, threshold='0.12', stoploss='-0.8'), 1))
        for schema in (None, 'generated_return_forward/v1', 'unrecognized'):
            with self.subTest(parent_schema=schema):
                incompatible = deepcopy(trial)
                if schema is None:
                    del incompatible['parent_paper']['schema']
                else:
                    incompatible['parent_paper']['schema'] = schema
                with self.assertRaisesRegex(ContractError, 'live_registered_return_rule_paper_schema'):
                    project(incompatible, plan, raw)
        bad = deepcopy(trial)
        bad['parent_paper']['parent_plans'][PAIR]['parent_candidate']['sha256'] = '3'*64
        for row, scoped, src in ((bad, plan, raw), (trial, dict(plan,pairs=pairs[:1]),raw),
                                 (trial, plan, self.render(ident,dict(settings, threshold=.13))),
                                 (trial, plan, self.render(ident,dict(settings, startup_candle_count=121)))):
            with self.assertRaisesRegex(ContractError, 'live_registered_return_rule_binding'):
                project(row, scoped, src)
        self.proof['registered_rule']['settings'] = dict(self.settings, threshold=.12)
        with self.assertRaisesRegex(ValueError, 'dynamic_rule_probe_binding'):
            self.plan()

        for key, value in settings.items():
            setattr(self.bot.strategy, key, value)
        self.bot.strategy._pairs = frozenset(pairs)
        self.binding.update(pairs=pairs, strategy_sha256=sha256(raw).hexdigest())
        self.fees['pairs'] = pairs
        self.policy['rule_probe']['strategy_sha256'] = self.binding['strategy_sha256']
        self.proof['registered_rule'] = proof
        self.frame = self.frame.tail(settings['startup_candle_count']).copy()
        _, changed = self.plan()
        self.assertEqual(set(changed['weights']), set(pairs))
        self.assertEqual(changed['signal_inputs'][PAIR]['sample_count'], 105)
        self.assertEqual(changed['capital_stop_ratio'], '0.8')

    def test_pinned_profile_still_requires_a_matching_root_receipt_and_its_originals(self):
        signed = dict(qualification=PROBE, formal_qualification='NOT_GRANTED', experiment_id='registration-test')
        evidence = json.dumps(signed).encode()
        files = {'evidence.json': evidence, 'strategy.py': self.source}
        record = dict(self.binding, package_sha256='a' * 64, native_profile_sha256='b' * 64,
                      expires_at=self.binding['expires_at'].replace('+00:00', 'Z'))
        receipt = dict(schema_version=1, kind=PROBE, package_sha256=record['package_sha256'],
                       profile_sha256=record['native_profile_sha256'], evidence_sha256=sha256(evidence).hexdigest(),
                       original_sha256=self.pins['plan_sha256'], valid_until=record['expires_at'],
                       decision={'experiment_id': signed['experiment_id']})
        for change, error in (({'original_sha256': 'c' * 64}, 'live_rule_probe_plan_binding'),
                              ({'kind': 'HOLDOUT'}, 'live_rule_probe_plan_binding'),
                              ({}, 'live_probe_original_missing')):
            with self.subTest(change=change), self.assertRaisesRegex(ContractError, error):
                protected_first_entry(json.dumps(receipt | change).encode(), record, files, self.now)

    def test_preparation_requires_exact_reviewed_source_and_signed_scope(self):
        fragment = dict(pairs=sorted(MARKETS), timeframe='1h', leverage_max='EXCHANGE')
        evidence = dict(qualification=PROBE, formal_qualification='NOT_GRANTED',
                        execution_probe=dict(experiment_id='isolated', origin_trial_record_id='2'*64),
                        forward_refs=dict(prereg_ref=dict(sha256='1'*64)))
        _policy_strategy(self.source, CLASS, self.scope, fragment=fragment, evidence=evidence)
        for data, config, signed in ((self.source+b' ', fragment, evidence),
                                     (self.source, dict(fragment, pairs=[PAIR]), evidence),
                                     (self.source, dict(fragment, timeframe='1m'), evidence),
                                     (self.source, fragment, dict(evidence, qualification='HOLDOUT')),
                                     (self.source, fragment, dict(evidence, execution_probe=dict(
                                         experiment_id='other', origin_trial_record_id='2'*64)))):
            with self.subTest(config=config, signed=signed), self.assertRaises(ContractError):
                _policy_strategy(data, CLASS, self.scope, fragment=config, evidence=signed)
