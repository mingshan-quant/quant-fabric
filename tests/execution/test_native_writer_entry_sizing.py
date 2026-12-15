"""NativeWriter pair choice, minimum order and the one entry dispatch.

A fixed-pair run sizes the smallest order the market filters and the
engine's own minimum allow, refuses markets it cannot size (inactive,
non-linear, contract unit not one, unknown metadata) and keeps a worst
fill within the owner cap. Pair choice skips occupied, unsigned and
incompatible pairs, but not one that only lacks funds. The entry is
dispatched once, through the journal, at the size the observation
allows or the frozen plan of a retry. Each case changes one input
against doubles for the bot, journal and account.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Blocked, Incompatible, stamp

PAIR, OTHER = 'ETH/USDT:USDT', 'BNB/USDT:USDT'
ENTRY = 'qf-dp-entry'
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)
LOT = dict(filterType='LOT_SIZE', stepSize='0.001', minQty='0.001', maxQty='1000')
MARKET_LOT = dict(filterType='MARKET_LOT_SIZE', stepSize='0.001', minQty='0.001', maxQty='1000')


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE daily_probe_cycles(body TEXT)')
            c.execute('INSERT INTO daily_probe_cycles VALUES(?)',
                      (json.dumps(dict(cycle='C1', entry_id=ENTRY, exit_id='qf-dp-exit')),))
            c.commit()
        self.binding = dict(run_id='R1', pairs=[PAIR, OTHER], mode='LIVE')
        self.runtime = Mock(binding=self.binding, account=None, config=dict(capital_usdt='105'))
        self.runtime.guard.db = self.db
        self.runtime.clock.side_effect = lambda: NOW
        self.markets = {PAIR: self.market(), OTHER: self.market()}
        self.bot = Mock()
        self.bot.exchange.markets = self.markets
        self.bot.exchange.get_min_pair_stake_amount.return_value = 10
        self.bot.exchange.amount_to_precision.side_effect = lambda pair, amount: amount
        self.bot.strategy.stoploss = -0.2
        self.quote = dict(observed_at=stamp(NOW - timedelta(seconds=5)), mark='100', raw_sha256='Q1')
        self.quotes = Mock(side_effect=lambda pairs: {p: self.quote for p in pairs})
        self.bot.exchange.get_rate.return_value = 100
        self.bot.wallets.get_available_stake_amount.return_value = 50
        self.writer = NativeWriter(self.runtime, self.bot, collect=None, quotes=self.quotes,
                                   trade_get=None, commit=None, exit_check=None)

    @staticmethod
    def market(**kw):
        m = dict(active=True, linear=True, contractSize=1, info=dict(filters=[dict(LOT), dict(MARKET_LOT)]))
        m.update(kw)
        return m


class Minimum(Base):
    def minimum(self, available='50', rate='100'):
        from decimal import Decimal
        return self.writer._minimum(PAIR, Decimal(rate), available)

    def test_smallest_order_meets_the_filters_and_the_engine_minimum(self):
        self.assertEqual(self.minimum(), dict(amount='0.1', notional='10.0', margin='10.0'))
        self.bot.exchange.get_min_pair_stake_amount.assert_called_once_with(PAIR, 100.0, -0.2, 1.0)
        self.bot.exchange.amount_to_precision.assert_called_once_with(PAIR, 0.1)

    def test_worst_fill_stays_within_a_tenth_of_capital(self):
        # 10 * 1.05 equals a tenth of 105; 10.1 * 1.05 is above it.
        self.assertEqual(self.minimum()['notional'], '10.0')
        self.bot.exchange.get_min_pair_stake_amount.return_value = 10.1
        with self.assertRaises(Incompatible) as caught:
            self.minimum()
        self.assertEqual(str(caught.exception), 'native_dry_market_worst_fill_exceeds_cap')

    def test_available_margin_must_cover_the_order(self):
        self.assertEqual(self.minimum(available='10')['margin'], '10.0')
        with self.assertRaisesRegex(Blocked, '^native_available_funds_insufficient$'):
            self.minimum(available='9.99')

    def test_engine_precision_must_keep_the_amount(self):
        self.bot.exchange.amount_to_precision.side_effect = lambda pair, amount: amount + 0.001
        with self.assertRaisesRegex(Blocked, '^native_amount_precision_mismatch$'):
            self.minimum()

    def test_unknown_market_facts_are_blocked(self):
        cases = dict(
            no_market=(None, 'native_market_metadata_unknown'),
            active_not_bool=(dict(active=1), 'native_market_metadata_unknown'),
            linear_missing=('drop_linear', 'native_market_metadata_unknown'),
            no_contract_size=(dict(contractSize=None), 'native_contract_unit_unknown'),
            zero_contract_size=(dict(contractSize=0), 'native_contract_unit_unknown'),
            filters_not_list=(dict(info=dict(filters='x')), 'native_filters_unknown'),
            no_filters=(dict(info=dict()), 'native_filters_unknown'))
        for name, (change, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                if change is None:
                    del self.markets[PAIR]
                elif change == 'drop_linear':
                    del self.markets[PAIR]['linear']
                else:
                    self.markets[PAIR].update(change)
                with self.assertRaises(Blocked) as caught:
                    self.minimum()
                self.assertNotIsInstance(caught.exception, Incompatible)
                self.assertEqual(str(caught.exception), reason)

    def test_filter_list_is_bounded_at_64(self):
        filters = self.markets[PAIR]['info']['filters']
        filters += [dict(filterType='PRICE_FILTER')] * 62
        self.assertEqual(self.minimum()['amount'], '0.1')
        filters.append(dict(filterType='PRICE_FILTER'))
        with self.assertRaisesRegex(Blocked, '^native_filters_unknown$'):
            self.minimum()

    def test_engine_minimum_must_be_known_and_positive(self):
        for value in (None, 0):
            with self.subTest(value=value):
                self.bot.exchange.get_min_pair_stake_amount.return_value = value
                with self.assertRaisesRegex(Blocked, '^native_minimum_unknown$'):
                    self.minimum()

    def test_markets_that_cannot_be_sized_are_incompatible(self):
        cases = dict(
            inactive=(dict(active=False), 'native_market_not_active_linear'),
            inverse=(dict(linear=False), 'native_market_not_active_linear'),
            contract_unit=(dict(contractSize=10), 'native_contract_unit_not_one'),
            above_lot_max=(dict(info=dict(filters=[dict(LOT, maxQty='0.05'), dict(MARKET_LOT)])),
                           'minimum_quantity_exceeds_filter'),
            above_owner_cap=('engine_min_60', 'minimum_exceeds_owner_or_balance_cap'))
        for name, (change, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                if change == 'engine_min_60':
                    self.bot.exchange.get_min_pair_stake_amount.return_value = 60
                else:
                    self.markets[PAIR].update(change)
                with self.assertRaises(Incompatible) as caught:
                    self.minimum()
                self.assertEqual(str(caught.exception), reason)

    def test_other_filter_failures_stay_blocked(self):
        self.markets[PAIR]['info']['filters'] = [dict(filterType='PRICE_FILTER')]
        with self.assertRaises(Blocked) as caught:
            self.minimum()
        self.assertNotIsInstance(caught.exception, Incompatible)
        self.assertEqual(str(caught.exception), 'market_step_missing_or_excess_precision')

    def test_minimum_order_uses_only_the_last_observation(self):
        snapshot = dict(pair=PAIR, ask='100', available_usdt='50')
        with self.assertRaisesRegex(Blocked, '^original_native_observation_required$'):
            self.writer.minimum_order(dict(snapshot))
        self.writer.last = snapshot
        self.assertEqual(self.writer.minimum_order(snapshot)['amount'], '0.1')


class FrozenDynamicMinimum(Base):
    def test_retry_of_a_dynamic_entry_reprices_the_frozen_plan_of_its_pair(self):
        from decimal import Decimal
        self.binding['account_policy'] = dict(schema_version=2)
        self.runtime.account = Mock()
        self.runtime.account.row.return_value = dict(body=dict(
            pair=PAIR, leverage='4', position_plan=dict(kind='frozen'),
            order_plan=dict(amount='2', notional='200')))
        self.writer.entry_client_id = ENTRY
        self.assertEqual(self.writer._minimum(PAIR, Decimal('101'), '0'), dict(
            amount='2', notional='202', margin='50.5', leverage='4', position_plan=dict(kind='frozen')))
        self.assertEqual(self.runtime.account.row.call_args.args[1], ENTRY)
        with self.assertRaisesRegex(Blocked, '^daily_frozen_pair_changed$'):
            self.writer._minimum(OTHER, Decimal('101'), '0')


class ChoosePair(Base):
    def choose(self, exclude=frozenset()):
        return self.writer._choose_pair(exclude=set(exclude))

    def test_first_signed_compatible_pair_is_chosen(self):
        self.writer._minimum = Mock(return_value=dict(amount='1'))
        self.assertEqual(self.choose(), PAIR)
        self.writer._minimum.assert_called_once()
        self.assertEqual(self.writer._minimum.call_args.args[:2], (PAIR, 100))

    def test_occupied_unsigned_and_incompatible_pairs_are_skipped(self):
        self.writer._minimum = Mock(side_effect=[Incompatible('native_contract_unit_not_one'), dict()])
        self.assertEqual(self.choose(), OTHER)
        self.setUp()
        self.writer._minimum = Mock(return_value=dict())
        self.assertEqual(self.choose(exclude={PAIR}), OTHER)
        self.setUp()
        self.binding['pairs'] = [OTHER]
        self.writer._minimum = Mock(return_value=dict())
        self.assertEqual(self.choose(), OTHER)
        self.assertEqual(self.writer._minimum.call_args.args[0], OTHER)

    def test_no_compatible_pair_names_each_failure(self):
        self.binding['pairs'] = [PAIR, OTHER]
        self.writer._minimum = Mock(side_effect=Incompatible('native_market_not_active_linear'))
        with self.assertRaises(Incompatible) as caught:
            self.choose()
        self.assertEqual(str(caught.exception), 'no_signed_compatible_pair:'
                         + PAIR + ':native_market_not_active_linear;'
                         + OTHER + ':native_market_not_active_linear')
        self.setUp()
        self.binding['pairs'] = [PAIR, 'XRP/USDT:USDT']
        self.writer._minimum = Mock(side_effect=Incompatible('x'))
        with self.assertRaises(Incompatible) as caught:
            self.choose()
        self.assertEqual(str(caught.exception), 'no_signed_compatible_pair:%s:x;%s:NOT_SIGNED' % (PAIR, OTHER))

    def test_all_signed_pairs_occupied_is_a_block(self):
        with self.assertRaisesRegex(Blocked, '^daily_pairs_temporarily_occupied$'):
            self.choose(exclude={PAIR, OTHER})
        self.binding['pairs'] = [PAIR]
        with self.assertRaisesRegex(Blocked, '^daily_pairs_temporarily_occupied$'):
            self.choose(exclude={PAIR})
        self.binding['pairs'] = [PAIR, OTHER]
        self.writer._minimum = Mock(return_value=dict())
        self.assertEqual(self.choose(exclude={PAIR}), OTHER)

    def test_lacking_funds_still_chooses_the_pair_and_other_blocks_escape(self):
        self.writer._minimum = Mock(side_effect=Blocked('native_available_funds_insufficient'))
        self.assertEqual(self.choose(), PAIR)
        self.writer._minimum = Mock(side_effect=Blocked('native_minimum_unknown'))
        with self.assertRaisesRegex(Blocked, '^native_minimum_unknown$'):
            self.choose()

    def test_stale_or_divergent_quote_is_not_a_fallback(self):
        self.writer._minimum = Mock(return_value=dict())
        cases = dict(old=dict(age=16), future=dict(age=-1), low=dict(rate=98.99), high=dict(rate=101.01))
        for name, case in cases.items():
            with self.subTest(name):
                self.quote['observed_at'] = stamp(NOW - timedelta(seconds=case.get('age', 5)))
                self.bot.exchange.get_rate.return_value = case.get('rate', 100)
                with self.assertRaisesRegex(Blocked, '^native_quote_stale_or_divergent$'):
                    self.choose()
        for name, case in dict(age0=dict(age=0), age15=dict(age=15), low=dict(rate=99), high=dict(rate=101)).items():
            with self.subTest(name):
                self.quote['observed_at'] = stamp(NOW - timedelta(seconds=case.get('age', 5)))
                self.bot.exchange.get_rate.return_value = case.get('rate', 100)
                self.assertEqual(self.choose(), PAIR)

    def test_dynamic_retry_keeps_the_frozen_pair(self):
        self.binding['account_policy'] = dict(schema_version=2)
        self.runtime.account = Mock()
        self.runtime.account.row.return_value = dict(body=dict(pair=OTHER))
        self.writer.entry_client_id = ENTRY
        self.assertEqual(self.choose(exclude={OTHER}), OTHER)
        self.runtime.account.row.return_value = None
        self.writer._minimum = Mock(return_value=dict())
        self.assertEqual(self.choose(), PAIR)

    def test_fixed_run_ignores_a_stored_account_row(self):
        self.runtime.account = Mock()
        self.runtime.account.row.return_value = dict(body=dict(pair=OTHER))
        self.writer.entry_client_id = ENTRY
        self.writer._minimum = Mock(return_value=dict())
        self.assertEqual(self.choose(), PAIR)
        self.runtime.account.row.assert_not_called()


class EnterOnce(Base):
    def setUp(self):
        super().setUp()
        self.writer.last = dict(pair=PAIR, ask='100', available_usdt='50')
        self.writer._minimum = Mock(return_value=dict(amount='0.1', notional='10', margin='10'))
        self.journal = self.runtime.journal
        self.journal.dispatch_once.side_effect = lambda **k: k['call_native']()
        self.bot.execute_entry.return_value = 'ENTERED'

    def enter(self, **kw):
        args = dict(client_id=ENTRY, pair=PAIR, amount='0.1', max_notional='10', leverage=1, direction='long')
        args.update(kw)
        return self.writer.enter_once(**args)

    def test_entry_is_dispatched_once_at_the_observed_minimum(self):
        self.assertEqual(self.enter(), 'ENTERED')
        kwargs = self.journal.dispatch_once.call_args.kwargs
        self.assertEqual({k: v for k, v in kwargs.items() if k != 'call_native'}, dict(
            request_id=ENTRY, cycle_id='C1', kind='ENTRY', pair=PAIR,
            params={'amount': '0.1', 'max_notional': '10'}, entry_authorized=True))
        self.bot.execute_entry.assert_called_once_with(
            PAIR, 10.0, 100.0, is_short=False, ordertype='market', enter_tag=ENTRY, leverage_=1.0)
        self.runtime.lease.verify.assert_called_once_with()
        self.runtime.authorize_entry.assert_called_once_with()
        self.writer._minimum.assert_called_once()

    def test_authorization_failure_proves_no_create(self):
        self.runtime.authorize_entry.side_effect = Blocked('held')
        with self.assertRaisesRegex(Blocked, '^held$'):
            self.enter()
        self.runtime.prove_no_create.assert_called_once_with(ENTRY, 'BEFORE_NATIVE_AUTHORIZATION')
        self.journal.dispatch_once.assert_not_called()

    def test_entry_binding_refusals(self):
        cases = dict(leverage=dict(leverage=2), short=dict(direction='short'), pair=dict(pair=OTHER),
                     no_observation='last')
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                if kw == 'last':
                    self.writer.last = None
                    kw = {}
                with self.assertRaisesRegex(Blocked, '^native_entry_binding$'):
                    self.enter(**kw)
                self.journal.dispatch_once.assert_not_called()

    def test_dynamic_entry_may_use_leverage(self):
        self.binding['account_policy'] = dict(schema_version=2)
        self.writer._minimum.return_value = dict(amount='0.1', notional='10', margin='5')
        self.assertEqual(self.enter(leverage=2), 'ENTERED')
        self.assertEqual(self.bot.execute_entry.call_args.args[1], 5.0)
        self.assertEqual(self.bot.execute_entry.call_args.kwargs['leverage_'], 2.0)

    def test_size_must_match_the_observed_minimum(self):
        for kw in (dict(amount='0.2'), dict(max_notional='11')):
            with self.subTest(**kw):
                with self.assertRaisesRegex(Blocked, '^native_minimum_changed$'):
                    self.enter(**kw)
                self.journal.dispatch_once.assert_not_called()

    def test_returned_false_before_create_is_proved_no_create(self):
        self.bot.execute_entry.return_value = False
        for prior, proved in ((dict(state='DISPATCHED', original_order_id=None), True),
                              (dict(state='DISPATCHED', original_order_id='o1'), False),
                              (dict(state='BOUND', original_order_id=None), False),
                              (None, False)):
            with self.subTest(prior=prior):
                self.runtime.prove_no_create.reset_mock()
                self.journal.lookup.return_value = prior
                self.assertIs(self.enter(), False)
                if proved:
                    self.runtime.prove_no_create.assert_called_once_with(
                        ENTRY, 'ORIGINAL_ENTRY_RETURNED_FALSE_BEFORE_CREATE')
                else:
                    self.runtime.prove_no_create.assert_not_called()

    def frozen(self, **plan):
        self.runtime.account = Mock()
        self.runtime.account.row.return_value = dict(body=dict(
            leverage='1', order_plan=dict(dict(amount='0.2', notional='20', ordertype='market'), **plan)))

    def test_retry_dispatches_the_frozen_amount_at_the_current_ask(self):
        self.frozen()
        self.assertEqual(self.enter(amount='0.2', max_notional='20'), 'ENTERED')
        self.assertEqual(self.runtime.account.row.call_args.args[1], ENTRY)
        self.writer._minimum.return_value = dict(amount='0.2', notional='20', margin='20')
        self.assertEqual(self.enter(amount='0.2', max_notional='20'), 'ENTERED')

    def test_retry_refusals(self):
        cases = dict(
            leverage=(dict(), dict(leverage=2), 'daily_frozen_leverage_changed', None),
            limit_plan=(dict(ordertype='limit'), dict(), 'daily_frozen_market_cost_changed', None),
            minimum_grew=(dict(), dict(), 'daily_frozen_market_cost_changed', '0.21'),
            ask_rose=(dict(notional='19.99'), dict(), 'daily_frozen_market_cost_changed', None))
        for name, (plan, kw, reason, fresh) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.binding['account_policy'] = dict(schema_version=2)
                self.frozen(**plan)
                if fresh:
                    self.writer._minimum.return_value = dict(amount=fresh, notional='21', margin='21')
                args = dict(amount='0.2', max_notional='20')
                args.update(kw)
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.enter(**args)
                self.journal.dispatch_once.assert_not_called()


if __name__ == '__main__':
    unittest.main()
