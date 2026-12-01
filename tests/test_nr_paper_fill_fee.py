"""Synthetic research tariffs, real Binance DRY_RUN fills and the native trades database."""
from contextlib import closing
import json
import os
from pathlib import Path
import platform
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_nr_paper_process as arm


@unittest.skipUnless(platform.system() == 'Linux' and platform.machine() == 'aarch64' and
                     os.environ.get('QF_TEST_FEE_PUBLISH') and os.environ.get('QF_TEST_FEE_READONLY'),
                     'fixed Mini SDK and separate RW/RO views of the synthetic tariff volume')
class PaperFillFee(unittest.TestCase):
    def setUp(self):
        from executor.account_native_client import h
        from executor.freqtrade_consumer import _json
        from producer.nr_paper_fees import PaperFees

        f = self.f = arm.PaperProcess('test_reference_fee_native_eth')
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.publisher = f.fee_publish
        self.assertTrue(os.statvfs(f.fee_spec['directory']).f_flag & os.ST_RDONLY)
        self.first = self.publish([('.0004','.0008'),('.0002','.0006')])
        self.receipt = f.stage()
        folder = Path(self.receipt['input_dir'])
        policy = json.loads((folder/'public_config.json').read_bytes())['execution_commission_read']
        self.assertEqual(policy['account_scope'][:2], ['LIVE','binance'])
        self.bot = f.make_bot(self.receipt)
        gate = f.gate(self.receipt, register=True)
        self.binding = dict(f.registered_binding, expires_at=self.receipt['expires_at'],
                            paper_stage_sha256=h(self.receipt), paper_commission=f.fee_spec)
        self.assertEqual(self.binding['account_gate_scope']['environment'],'TEST')
        # Enroll the complete component-fixture binding before the first SDK order.
        raw = _json(self.binding)
        arm.P.S.exclusive(folder/'binding.json',raw)
        with closing(sqlite3.connect(gate.path)) as db, db:
            self.assertEqual(db.execute('UPDATE runs SET record=? WHERE digest=? AND run_id=?',
                                        (raw,f.digest,f.run_id)).rowcount,1)
        PaperFees(self.binding,self.receipt).install(self.bot)

    def publish(self, rates):
        digest = self.f.publish_fees(*rates)
        raw = (self.publisher/'CURRENT.json').read_bytes()
        self.assertEqual(arm.P.S.digest(raw),digest)
        return raw

    def enter(self, bot, pair, stake, *, ordertype):
        from freqtrade.persistence import Trade
        self.assertTrue(bot.execute_entry(pair, stake,100.,ordertype=ordertype,enter_tag='SYNTHETIC_FEE_COMPONENT'))
        Trade.commit()
        trade, = Trade.get_open_trades()
        return trade

    def close(self, bot, trade):
        from freqtrade.enums import ExitCheckTuple, ExitType
        from freqtrade.persistence import Trade
        pair = trade.pair
        self.f.rates[pair] = 103.
        self.assertTrue(bot.execute_trade_exit(trade,103.,ExitCheckTuple(ExitType.CUSTOM_EXIT,'synthetic_fee_test')))
        Trade.commit()
        self.assertFalse(trade.is_open)

    def read(self, pair, oid):
        from producer.nr_paper_fees import read_paper_fill_fee
        return read_paper_fill_fee(self.f.state_root,self.binding,pair=pair,order_id=oid)

    def test_market_cost_uses_average_and_retains_each_leg_source(self):
        eth,sol = self.f.pairs
        with patch.object(self.bot.exchange,'fetch_l2_order_book',return_value={'asks':[[101.,1.],[102.,3.]],'bids':[[100.,4.]]}):
            trade = self.enter(self.bot,eth,200.,ordertype='market')
        entry, = trade.orders
        self.assertEqual((entry.price,entry.average,entry.cost,entry.filled),(100.,101.5,203.,2.))
        self.assertEqual(trade.fee_open_cost,203.*.0008)
        second = self.publish([('.0001','.0003'),('.00025','.00065')])
        self.close(self.bot,trade)
        buy,sell = trade.orders
        for order,raw,expected in [(buy,self.first,.0008),(sell,second,.0003)]:
            original = self.read(eth,order.order_id)
            self.assertEqual(original['source_raw'].encode(),raw)
            fill = original['fill']
            self.assertEqual((fill['role'],fill['source_sha256']),('taker',arm.P.S.digest(raw)))
            self.assertEqual(fill['order']['fee'],dict(currency='USDT',rate=expected,cost=order.cost*expected))
        with self.assertRaises((KeyError,ValueError)):
            self.read(sol,buy.order_id)
        path = self.f.db.parent/'paper_fill_fees'/(arm.P.S.digest(buy.order_id.encode())+'.json')
        bad = json.loads(path.read_bytes())
        bad['order']['fee']['cost'] /= 2
        path.write_bytes(arm.P.S.canonical(bad))
        with self.assertRaises(ValueError):
            self.read(eth,buy.order_id)

    def test_resting_limit_reopens_and_settles_at_fill_time(self):
        from freqtrade.persistence import Trade
        from producer.nr_paper_fees import PaperFees
        sol = self.f.pairs[1]
        with patch.object(self.bot.exchange,'fetch_l2_order_book',return_value={'asks':[[101.,2.]],'bids':[[99.,2.]]}):
            trade = self.enter(self.bot,sol,20.,ordertype='limit')
        entry, = trade.orders
        oid = entry.order_id
        self.assertEqual((entry.status,entry.filled),('open',0.0))
        second = self.publish([('.0001','.0003'),('.00025','.00065')])
        Trade.session.remove()
        cold = self.f.make_bot(self.receipt)
        PaperFees(self.binding,self.receipt).install(cold)
        self.assertNotIn(oid,cold.exchange._dry_run_open_orders)
        trade, = Trade.get_open_trades()
        cold.update_trade_state(trade,oid,send_msg=False)
        self.assertEqual((trade.fee_open_currency,trade.fee_open_cost),('USDT',20.*.00025))
        self.assertEqual(cold.exchange.fetch_dry_run_order(oid)['fee']['rate'],.00025)
        self.close(cold,trade)
        recovered = self.read(sol,oid)
        self.assertEqual((recovered['fill']['role'],recovered['source_raw'].encode()),('maker',second))
        del cold.exchange._dry_run_open_orders[oid]
        self.assertIsNone(cold.exchange.fetch_dry_run_order(oid)['fee'])
        self.assertEqual(self.read(sol,oid),recovered)
        # Repeat the SDK callback after the source has advanced, as can happen
        # if the process died between the fee receipt and the ORM commit.
        self.publish([('.00013','.00031'),('.00032','.00068')])
        duplicate = dict(recovered['fill']['order'], fee=None)
        self.assertEqual(cold.exchange.add_dry_order_fee(sol, duplicate, 'maker')['fee']['rate'], .00025)
        self.assertEqual(self.read(sol,oid), recovered)
        cold.exchange.add_dry_order_fee(sol, dict(duplicate,fee=None), 'taker')
        with self.assertRaisesRegex(ValueError,'conflicting_fills'):
            self.read(sol,oid)

    def test_missing_exit_tariff_allows_reduction_and_has_no_verified_receipt(self):
        eth = self.f.pairs[0]
        trade = self.enter(self.bot,eth,20.,ordertype='market')
        (self.publisher/'CURRENT.json').unlink()
        self.close(self.bot,trade)
        buy,sell = trade.orders
        self.assertGreater(trade.fee_close_cost,0)
        self.assertEqual(self.read(eth,buy.order_id)['source_raw'].encode(),self.first)
        with self.assertRaises((FileNotFoundError,ValueError)):
            self.read(eth,sell.order_id)


class RegisteredPaperTariff(unittest.TestCase):
    """Use the same four hourly decision frames and a public-HTTP-shaped fee packet."""

    def setUp(self):
        import base64
        from hashlib import sha256
        from executor.account_native_client import MINI_PAPER_ENGINES, MINI_PAPER_PROFILE, h, paper_run_id
        from executor.current_commission import quotes
        from tests.test_registered_rule_position_policy import RegisteredRulePlanning

        f = self.f = RegisteredRulePlanning('test_keyless_rule_can_plan_with_paper_tariff_but_cannot_supply_live_authority')
        f.setUp()
        package = 'f'*64
        run = paper_run_id(package, '2026.11')
        profile = dict(engine=MINI_PAPER_ENGINES['2026.11'], scope=MINI_PAPER_PROFILE)
        f.binding.pop('live_entry_admission')
        f.binding.pop('execution_commission_read')
        f.binding.update(mode='DRYRUN', execution_profile=profile, execution_profile_sha256=h(profile),
                         freqtrade_version_required='2026.11', run_id=run, package_sha256=package,
                         account_execution_role='ORIGINAL_STRATEGY', paper_rule_commission=f.fees,
                         paper_rule=dict(registered_rule=f.proof['registered_rule'], plan_sha256=f.pins['plan_sha256'],
                                         prereg_sha256='a'*64, replay_sha256='b'*64))
        f.scope.update(environment='TEST', live_enabled=False, run_id=run, package_sha256=package,
                       execution_profile_sha256=h(profile), entry_mode='STRATEGY', legacy_run_ids=[])
        at = f.hour.isoformat().replace('+00:00', 'Z')
        sources = []
        for i, pair in enumerate(f.fees['pairs']):
            body = json.dumps(dict(symbol=pair.split('/')[0]+'USDT', makerCommissionRate='.0001',
                                   takerCommissionRate=str((i+1)/1000))).encode()
            sources.append(dict(endpoint='/fapi/v1/commissionRate', http_status=200, received_at=at, bytes=len(body),
                                sha256=sha256(body).hexdigest(), body_base64=base64.b64encode(body).decode()))
        self.raw = json.dumps(dict(schema_version=1, producer_id=f.fees['producer_id'], reader_source_commit=f.fees['reader_source_commit'],
                                  account_scope=f.fees['account_scope'], valid_until=f.fees['plan_valid_until'],
                                  original_sources=sources)).encode()
        rates = quotes(self.raw,f.fees,at=at)
        self.frames = {}
        for pair in f.fees['pairs']:
            frame = f.frame.copy()
            frame['qf_commission_quote_json'] = ''
            frame.at[frame.index[-1],'qf_commission_quote_json'] = json.dumps(dict(rates[pair],decided_at=at))
            self.frames[pair] = frame
        f.bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (self.frames[pair], None)

    def capture(self):
        from producer.nr_paper_fees import registered_rule_contexts
        f = self.f
        return registered_rule_contexts(f.bot, f.binding, self.raw, f.fees, f.now)

    def test_hourly_quote_and_native_planning_use_same_four_frames(self):
        from producer.nr_paper_fees import decision_rows
        from tests.test_registered_rule_position_policy import PAIR
        f = self.f
        flat = f.fees['pairs'][0]
        self.assertNotEqual(flat, PAIR)
        self.frames[flat]['close'] = 100.
        self.frames[flat]['closed_return'] = 0.
        self.frames[flat]['enter_long'] = 0
        opportunities, flags = self.capture()
        actual = decision_rows(self.raw, f.fees, opportunities, flags, binding=f.binding)
        self.assertEqual(set(actual), set(f.fees['pairs']))
        self.assertEqual(flags[flat],[0,0])
        self.assertEqual(actual[PAIR]['signal_at'],f.hour.isoformat().replace('+00:00','Z'))
        self.assertEqual(len({v['quote']['fee_rate'] for v in actual.values()}),4)
        self.assertEqual({len(json.loads(v)['decision_closes']) for v in opportunities.values()}, {673})
        self.assertTrue(all('prediction' not in v and 'model_version' not in v for v in opportunities.values()))
        from datetime import datetime as clock_type
        from executor import position_policy
        with patch.object(position_policy,'datetime',wraps=clock_type) as clock:
            clock.now.return_value = f.now
            _, native = position_policy.native_plan(f.bot,f.binding,f.control,PAIR,100.,'long','limit',fee_rate=actual[PAIR]['quote']['fee_rate'])
        self.assertEqual(native['signal_inputs'][PAIR],json.loads(opportunities[PAIR])['observation'])
        f.bot.exchange.create_order.assert_not_called()
        substituted = dict(opportunities)
        altered = json.loads(substituted[PAIR])
        altered['quote']['source_sha256'] = 'f'*64
        substituted[PAIR] = json.dumps(altered)
        with self.assertRaisesRegex(ValueError,'paper_rule_fee_decision'):
            decision_rows(self.raw,f.fees,substituted,flags,binding=f.binding)

    def test_wrong_peer_frame_clock_or_readback_source_is_rejected(self):
        from datetime import timedelta
        f = self.f
        first = f.fees['pairs'][0]
        self.frames[first]['date'] -= timedelta(hours=1)
        with self.assertRaisesRegex(ValueError,'commission_quote_expired|frame_clocks'):
            self.capture()
        self.frames[first]['date'] += timedelta(hours=1)
        frame = self.frames[first]
        quote = json.loads(frame.iloc[-1]['qf_commission_quote_json'])
        quote['source_sha256'] = 'd'*64
        frame.at[frame.index[-1],'qf_commission_quote_json'] = json.dumps(quote)
        with self.assertRaisesRegex(ValueError,'paper_rule_fee_changed'):
            self.capture()


@unittest.skipUnless(os.environ.get('QF_TEST_FEE_PUBLISH') and os.environ.get('QF_TEST_FEE_READONLY')
                     and os.geteuid() == 0, 'requires isolated synthetic fee volume and two mount views')
class RegisteredPaperSDK(unittest.TestCase):
    def test_hourly_rule_entry_and_two_fills_read_distinct_tariffs(self):
        import base64
        import hashlib
        import tempfile
        from datetime import datetime, timedelta, timezone
        from freqtrade import __version__
        from producer import nr_paper_fees as fee, nr_paper_process as paper, nr_paper_runtime as runtime
        from tests.test_registered_return_paper_custody import RegisteredPaper

        if __version__ != '2026.11':
            self.skipTest('registered return SDK fixture uses 2026.11')
        f = RegisteredPaper()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.now = datetime.now(timezone.utc)
        self.digest,self.pairs,self.state_root = f.digest,f.pairs,f.state
        self.position_policy=lambda: f.account
        receipt = paper.stage(f.prepared,paper.core.file_hash(f.prepared),f.unsigned,f.digest,pairs=f.pairs,
                state_root=f.state,run_id=f.run,account_policy=f.account,entry_sizing='VENUE_MINIMUM',
                simulation_wallet='500',paper_engine='2026.11',generated_return_replay=f.replay)
        folder=Path(receipt['input_dir'])
        self.files={'strategy.py':(folder/'strategies/strategy.py').read_bytes()}
        pub=Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['QF_TEST_FEE_PUBLISH'])))
        self.fee_spec=dict(directory=str(Path(os.environ['QF_TEST_FEE_READONLY'])/pub.name),owner_uid=os.getuid())
        _, binding = runtime.prepare_native(receipt,account_policy=f.account,simulation_wallet='500',source_commit='8'*40,
                worker_uid=1000,worker_gid=1000,paper_commission=self.fee_spec,entry_sizing='VENUE_MINIMUM')
        def stamp(dt):
            return dt.isoformat().replace('+00:00','Z')
        hour=self.now.replace(minute=0,second=0,microsecond=0)
        policy=binding['paper_rule_commission']
        def publish(taker):
            src=[]
            for pair in self.pairs:
                body=json.dumps(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='.0001',
                                      takerCommissionRate=taker)).encode()
                src.append(dict(endpoint='/fapi/v1/commissionRate',http_status=200,received_at=stamp(hour),
                    bytes=len(body),sha256=hashlib.sha256(body).hexdigest(),body_base64=base64.b64encode(body).decode()))
            raw=paper.core.canonical(dict(schema_version=1,producer_id=policy['producer_id'],
                reader_source_commit=policy['reader_source_commit'],account_scope=policy['account_scope'],
                valid_until=policy['plan_valid_until'],original_sources=src))
            (pub/'CURRENT.json').write_bytes(raw)
            return raw
        first=publish('.0008')
        with patch('socket.socket.connect',side_effect=AssertionError('NETWORK_FORBIDDEN')):
            bot=arm.PaperProcess.make_bot(self,receipt)
            self.assertEqual(bot.strategy.timeframe,'1h')
            fee.PaperFees(binding,receipt).install(bot)
            import pandas as pd
            n=bot.strategy.startup_candle_count
            dates=pd.date_range(end=hour-timedelta(hours=1),periods=n,freq='h')
            bars=pd.DataFrame(dict(date=dates,close=[100.]*(n-2)+[140.,140.],volume=1.))
            frames={}
            marker_at=hour+timedelta(seconds=3)
            with patch.object(fee,'_now',return_value=stamp(marker_at)):
                for pair in self.pairs:
                    meta={'pair':pair}
                    indicator=bot.strategy.advise_indicators(bars.copy(),meta)
                    fr=bot.strategy.advise_entry(indicator,meta)
                    self.assertEqual((int(fr.iloc[-1]['enter_long']), fr.iloc[-1]['qf_commission_quote_status']),(1,''))
                    self.assertEqual(json.loads(fr.iloc[-1]['qf_commission_quote_json'])['source_sha256'],paper.core.digest(first))
                    frames[pair]=fr
                with patch.object(bot.dataprovider,'get_analyzed_dataframe',side_effect=lambda p,tf:(frames[p],self.now)):
                    opportunities, flags=fee.registered_rule_contexts(bot,binding,first,policy,marker_at)
                    self.assertEqual(set(fee.decision_rows(first,policy,opportunities,flags,binding=binding)),set(self.pairs))
            # Exercise fees through the official SDK. These two dry fills are controlled component inputs.
            from freqtrade.enums import ExitCheckTuple, ExitType
            from freqtrade.persistence import Trade
            pair=self.pairs[0]
            with patch.object(bot.dataprovider,'get_analyzed_dataframe',side_effect=lambda p,tf:(frames[p],self.now)):
                trade=PaperFillFee.enter(self,bot,pair,20.,ordertype='market')
                second=publish('.0003')
                self.rates[pair]=103.
                self.assertTrue(bot.execute_trade_exit(trade,103.,ExitCheckTuple(ExitType.CUSTOM_EXIT,'synthetic_rule_cost_test')))
                Trade.commit()
                self.assertFalse(trade.is_open)
            for order,source,rate in zip(trade.orders,(first,second),(.0008,.0003),strict=True):
                recovered=fee.read_paper_fill_fee(f.state,binding,pair=pair,order_id=order.order_id)
                self.assertEqual(recovered['source_raw'].encode(),source)
                self.assertEqual(recovered['fill']['order']['fee']['cost'],order.cost*rate)
