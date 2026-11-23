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
