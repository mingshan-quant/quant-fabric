"""The account permit checks a live signed-net target offer before using it.

Only the live original-strategy writer of a dynamic STRATEGY scope may
consume a target. The current entry control must be this run's, fresh,
open for new entries and free of any retirement or maintenance marker.
The body must carry exactly the offered target of this run, package,
revision, client id, pair and signal, inside the earliest of the
target's validity, the net entry deadline and the signal lifetime. The
order must open or add toward the target without passing it, match the
order plan, and for an ADD name the live trade it grows. A malformed
offer is an invalid order, never an escaped error. The rule cursor must
still be the target's revision. Synthetic values only; no exchange, key
or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import copy
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, stamp

PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 1, 1, 0, 0, tzinfo=timezone.utc)
REV, DECISION, PACKAGE = 'a' * 64, 'b' * 64, 'c' * 64

OFFER = 'account_live_target_offer_changed'
EXPIRED = 'account_live_target_offer_expired'
INVALID = 'account_live_target_order_invalid'
TRADE = 'account_live_target_original_trade_changed'
CLOSED = 'account_current_entry_control_closed'
WRITER = 'account_live_target_writer_required'
STALE = 'account_current_entry_control_stale_or_unbound'


class Offer(unittest.TestCase):
    def setUp(self):
        self.deadline = NOW + timedelta(seconds=120)
        patcher = patch.object(client, 'net_entry_deadline', side_effect=lambda *a: self.deadline)
        self.net = patcher.start()
        self.addCleanup(patcher.stop)
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.environment = 'LIVE'
        permit.cfg = dict(account_policy=dict(schema_version=2), entry_mode='STRATEGY', signal_ttl_seconds=30)
        permit.binding = dict(run_id='R1', package_sha256=PACKAGE, account_execution_role='ORIGINAL_STRATEGY')
        permit.guard = type('Guard', (), dict(control='/control/entry_gate.json'))()
        permit.owner = 7
        self.permit = permit
        self.target = dict(run_id='R1', writer_package_sha256=PACKAGE, revision_sha256=REV,
                           decision_sha256=DECISION, client_order_id='qf-target-1', pair=PAIR,
                           signal_at=stamp(NOW - timedelta(seconds=5)),
                           valid_until=stamp(NOW + timedelta(seconds=60)), action='OPEN', side='buy',
                           order_type='market', amount='0.2', rate='100', leverage='5',
                           position_quantity='0', target_quantity='0.2', reduce_only=False,
                           in_flight_quantity='0', limit_price=None, target_trade=None, trade_id=None)
        self.control = dict(run_id='R1', package_sha256=PACKAGE, observed_at=stamp(NOW - timedelta(seconds=10)),
                            valid_until=stamp(NOW + timedelta(seconds=60)),
                            live_rule_execution='SIGNED_NET_TARGET_V1', reconciliation='PASS',
                            new_entries_allowed=True, live_rule_revision_sha256=REV)
        self.body = dict(run_id='R1', package_sha256=PACKAGE, client_order_id='qf-target-1', pair=PAIR,
                         signal_at=self.target['signal_at'], leverage='5', position_plan=dict(side='long'),
                         order_plan=dict(ordertype='market', amount='0.2', price='100'))
        self.now = NOW

    def adding(self, side='buy'):
        """An ADD of 0.2 to a held 0.1 toward 0.3 (or the short mirror)."""
        sign = '' if side == 'buy' else '-'
        self.target.update(action='ADD', side=side, position_quantity=sign + '0.1', target_quantity=sign + '0.3',
                           trade_id=7, target_trade=dict(id=7, pair=PAIR, is_short=side == 'sell', leverage='5',
                                                         entry_order_id='12345'))
        self.body['position_plan']['side'] = 'long' if side == 'buy' else 'short'

    def check(self):
        control = dict(self.control, live_target_order=copy.deepcopy(self.target))
        return self.permit._check_live_target_control(self.body, self.target, control, now=self.now)

    def refused(self, why):
        with self.assertRaisesRegex(Blocked, '^' + why + '$'):
            self.check()

    def each(self, cases, why, prepare=None):
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                if prepare:
                    prepare()
                change(self)
                self.refused(why)


class Passing(Offer):
    def test_open_offer_passes(self):
        self.assertIsNone(self.check())
        self.net.assert_called_once()
        args = self.net.call_args.args
        self.assertEqual((args[0], args[2], args[3]), (self.permit.binding, '/control/entry_gate.json', 7))
        self.assertEqual(args[1]['live_target_order'], self.target)

    def test_add_offers_pass_both_ways(self):
        for side in ('buy', 'sell'):
            with self.subTest(side):
                self.setUp()
                self.adding(side)
                self.assertIsNone(self.check())

    def test_limit_order_at_its_own_price_passes(self):
        self.target.update(order_type='limit', limit_price='100.0')
        self.body['order_plan']['ordertype'] = 'limit'
        self.assertIsNone(self.check())

    def test_order_may_stop_short_of_the_target(self):
        self.target['target_quantity'] = '0.5'
        self.assertIsNone(self.check())


class Writer(Offer):
    def test_only_the_live_original_strategy_writer(self):
        self.each(dict(
            test=lambda s: setattr(s.permit, 'environment', 'TEST'),
            legacy=lambda s: s.permit.cfg.update(account_policy=dict(schema_version=1)),
            other_mode=lambda s: s.permit.cfg.update(entry_mode='DAILY'),
            other_role=lambda s: s.permit.binding.update(account_execution_role='ORIGINAL_DAILY'),
            no_role=lambda s: s.permit.binding.pop('account_execution_role')), WRITER)

    def test_entry_control_must_be_current(self):
        self.each(dict(
            other_run=lambda s: s.control.update(run_id='R2'),
            old=lambda s: s.control.update(observed_at=stamp(NOW - timedelta(seconds=21)))), STALE)

    def test_entry_control_must_be_open(self):
        self.each(dict(
            other_execution=lambda s: s.control.update(live_rule_execution='SIGNED_TARGET_V1'),
            not_reconciled=lambda s: s.control.update(reconciliation='FAIL'),
            entries_closed=lambda s: s.control.update(new_entries_allowed=False),
            entries_truthy=lambda s: s.control.update(new_entries_allowed=1),
            retirement=lambda s: s.control.update(live_retirement=True),
            retirement_hold=lambda s: s.control.update(live_retirement_hold='x'),
            retirement_error=lambda s: s.control.update(live_retirement_error='x'),
            maintenance=lambda s: s.control.update(live_maintenance_sha256='d' * 64)), CLOSED)

    def test_empty_retirement_markers_are_not_markers(self):
        self.control.update(live_retirement=False, live_retirement_hold=None, live_retirement_error='',
                            live_maintenance_sha256=None)
        self.assertIsNone(self.check())


class Binding(Offer):
    def test_body_must_carry_exactly_the_offered_target(self):
        def published(s):
            s.check = lambda: s.permit._check_live_target_control(
                s.body, s.target, dict(s.control, live_target_order=dict(s.target, amount='0.3')), now=s.now)
        self.each(dict(published=published), OFFER)
        self.setUp()
        with self.assertRaisesRegex(Blocked, '^' + OFFER + '$'):
            self.permit._check_live_target_control(self.body, self.target, dict(self.control), now=NOW)

    def test_offer_belongs_to_this_run_package_and_revision(self):
        def both(key, value):
            return lambda s: (s.target.update({key: value}))
        self.each(dict(
            body_run=lambda s: s.body.update(run_id='R2'),
            target_run=both('run_id', 'R2'),
            binding_run=lambda s: (s.body.update(run_id='R2'), s.target.update(run_id='R2')),
            body_package=lambda s: s.body.update(package_sha256='d' * 64),
            target_package=both('writer_package_sha256', 'd' * 64),
            binding_package=lambda s: (s.body.update(package_sha256='d' * 64),
                                       s.target.update(writer_package_sha256='d' * 64)),
            revision=both('revision_sha256', 'e' * 64),
            control_revision=lambda s: s.control.update(live_rule_revision_sha256='e' * 64),
            client=lambda s: s.body.update(client_order_id='qf-target-2'),
            pair=lambda s: s.body.update(pair='BNB/USDT:USDT'),
            signal=lambda s: s.body.update(signal_at=stamp(NOW - timedelta(seconds=4)))), OFFER)

    def test_revision_and_decision_are_lower_hex_digests(self):
        def rev(value):
            return lambda s: (s.target.update(revision_sha256=value), s.control.update(live_rule_revision_sha256=value))
        self.each(dict(
            revision_upper=rev('A' * 64), revision_short=rev('a' * 63),
            decision_upper=lambda s: s.target.update(decision_sha256='B' * 64),
            decision_long=lambda s: s.target.update(decision_sha256='b' * 65)), OFFER)
        self.each(dict(decision_none=lambda s: s.target.update(decision_sha256=None)), OFFER)


class Lifetime(Offer):
    def test_signal_must_have_come(self):
        self.now = NOW - timedelta(seconds=5)
        self.assertIsNone(self.check())
        self.now = NOW - timedelta(seconds=5, microseconds=1)
        self.refused(EXPIRED)

    def test_offer_ends_at_the_earliest_limit(self):
        cases = dict(
            target=lambda s: s.target.update(valid_until=stamp(NOW)),
            net_deadline=lambda s: setattr(s, 'deadline', NOW),
            signal_lifetime=lambda s: s.permit.cfg.update(signal_ttl_seconds=5))
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change(self)
                self.now = NOW - timedelta(microseconds=1)
                self.assertIsNone(self.check())
                self.now = NOW
                self.refused(EXPIRED)


class Order(Offer):
    def test_order_must_move_toward_the_target(self):
        self.each(dict(
            close=lambda s: s.target.update(action='CLOSE'),
            reduce=lambda s: s.target.update(action='REDUCE'),
            side=lambda s: s.target.update(side='long'),
            ordertype=lambda s: (s.target.update(order_type='stop'), s.body['order_plan'].update(ordertype='stop')),
            reduce_only=lambda s: s.target.update(reduce_only=None),
            in_flight=lambda s: s.target.update(in_flight_quantity='0.1'),
            zero=lambda s: (s.target.update(amount='0'), s.body['order_plan'].update(amount='0')),
            # A negative sell would move toward a long target; only the amount rule refuses it.
            negative_sell=lambda s: (s.target.update(amount='-0.2', side='sell'),
                                     s.body['order_plan'].update(amount='-0.2'),
                                     s.body['position_plan'].update(side='short')),
            zero_rate=lambda s: (s.target.update(rate='0'), s.body['order_plan'].update(price='0')),
            low_leverage=lambda s: (s.target.update(leverage='0.5'), s.body.update(leverage='0.5')),
            at_target=lambda s: s.target.update(target_quantity='0'),
            away=lambda s: s.target.update(target_quantity='-0.2'),
            past_target=lambda s: s.target.update(target_quantity='0.1'),
            market_with_price=lambda s: s.target.update(limit_price='100'),
            limit_other_price=lambda s: (s.target.update(order_type='limit', limit_price='101'),
                                         s.body['order_plan'].update(ordertype='limit')),
            plan_type=lambda s: s.body['order_plan'].update(ordertype='limit'),
            plan_amount=lambda s: s.body['order_plan'].update(amount='0.3'),
            plan_price=lambda s: s.body['order_plan'].update(price='101'),
            body_leverage=lambda s: s.body.update(leverage='4'),
            position_side=lambda s: s.body['position_plan'].update(side='short'),
            # The direction product of two tiny quantities underflows to zero.
            underflow=lambda s: (s.target.update(amount='1E-600000', target_quantity='1E-600000'),
                                 s.body['order_plan'].update(amount='1E-600000'))), INVALID)

    def test_leverage_of_one_is_allowed(self):
        self.target['leverage'] = '1'
        self.body['leverage'] = '1.0'
        self.assertIsNone(self.check())

    def test_short_open_sells(self):
        self.target.update(side='sell', target_quantity='-0.2')
        self.body['position_plan']['side'] = 'short'
        self.assertIsNone(self.check())
        self.body['position_plan']['side'] = 'long'
        self.refused(INVALID)

    def test_malformed_offer_is_an_invalid_order(self):
        self.each(dict(
            bad_amount=lambda s: s.target.update(amount='x'),
            missing_side=lambda s: s.target.pop('side'),
            plan_missing=lambda s: s.body.pop('order_plan'),
            no_position_plan=lambda s: s.body.update(position_plan=None),
            bad_signal=lambda s: (s.body.update(signal_at='later'), s.target.update(signal_at='later'))), INVALID)


class OriginalTrade(Offer):
    def test_open_has_no_trade(self):
        self.each(dict(
            held=lambda s: s.target.update(position_quantity='0.1', target_quantity='0.3'),
            trade_id=lambda s: s.target.update(trade_id=7),
            trade=lambda s: s.target.update(target_trade=dict(id=7))), TRADE)

    def test_add_names_the_live_trade_it_grows(self):
        def trade(**change):
            return lambda s: s.target['target_trade'].update(change)
        self.each(dict(
            nothing_held=lambda s: s.target.update(position_quantity='0', target_quantity='0.2'),
            held_other_way=lambda s: s.target.update(position_quantity='-0.1'),
            no_trade=lambda s: s.target.update(target_trade=None),
            trade_id_text=lambda s: s.target.update(trade_id='7'),
            trade_id_other=lambda s: s.target.update(trade_id=8),
            original_id_text=trade(id='7'),
            trade_id_float=lambda s: s.target.update(trade_id=7.0),
            original_id_float=trade(id=7.0),
            zero_id=lambda s: (s.target.update(trade_id=0), s.target['target_trade'].update(id=0)),
            other_pair=trade(pair='BNB/USDT:USDT'),
            short_flag=trade(is_short=True),
            short_flag_truthy=lambda s: s.target['target_trade'].update(is_short=0),
            leverage=trade(leverage='4'),
            order_id=trade(entry_order_id='dry_run_1'),
            order_id_zero=trade(entry_order_id='0123')), TRADE, prepare=self.adding)

    def test_short_add_names_a_short_trade(self):
        self.adding('sell')
        self.target['target_trade']['is_short'] = False
        self.refused(TRADE)


class Cursor(unittest.TestCase):
    def setUp(self):
        self.permit = WorkerPermit.__new__(WorkerPermit)
        self.permit.binding = dict(run_id='R1')
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)

    def cursor(self):
        return self.permit._check_live_target_cursor(self.c, dict(revision_sha256=REV))

    def test_cursor_must_be_the_target_s_revision(self):
        self.c.execute('CREATE TABLE live_rule_cursor(run_id TEXT PRIMARY KEY, revision_sha256 TEXT)')
        self.c.execute('INSERT INTO live_rule_cursor VALUES(?,?)', ('R1', REV))
        self.c.execute('INSERT INTO live_rule_cursor VALUES(?,?)', ('R2', 'e' * 64))
        self.assertIsNone(self.cursor())
        self.c.execute('UPDATE live_rule_cursor SET revision_sha256=? WHERE run_id=?', ('e' * 64, 'R1'))
        with self.assertRaisesRegex(Blocked, '^account_live_target_rule_cursor_changed$'):
            self.cursor()
        self.c.execute('DELETE FROM live_rule_cursor WHERE run_id=?', ('R1',))
        with self.assertRaisesRegex(Blocked, '^account_live_target_rule_cursor_changed$'):
            self.cursor()

    def test_missing_cursor_table_is_a_changed_cursor(self):
        with self.assertRaisesRegex(Blocked, '^account_live_target_rule_cursor_changed$') as caught:
            self.cursor()
        self.assertIsInstance(caught.exception.__cause__, sqlite3.OperationalError)


if __name__ == '__main__':
    unittest.main()
