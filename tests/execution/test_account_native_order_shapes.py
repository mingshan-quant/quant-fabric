"""Account client checks on entry control, cancel pairs and the unposted model.

The signed-net entry lasts until its protected publication only when net
activation is on; otherwise the package's own entry deadline holds. An
entry control is current only for this run and package and at most 20
seconds old inside its valid window. A cancel pair is one untouched open
order and its cancelled copy; the model cancel also allows a partly
filled or closed original whose parts add up. An unposted model is one
open buy that has not filled or booked anything. A cancelled order copy
is at most 6000 encoded bytes. Pure functions on synthetic values; no
exchange, key or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import (bounded_order_copy, cancel_model_pair, cancel_pair,
                                            check_entry_control, net_entry_deadline, unposted_model)
from executor.daily_probe_ctl import Blocked, stamp

PAIR, OTHER = 'ETH/USDT:USDT', 'BNB/USDT:USDT'
NOW = datetime(2026, 12, 1, 1, 0, 0, tzinfo=timezone.utc)
PIN = 'a' * 64


class NetEntryDeadline(unittest.TestCase):
    def setUp(self):
        self.binding = dict(run_id='R1', package_sha256='p' * 64, mode='LIVE',
                            expires_at='2026-12-03T00:00:00Z')
        self.control = dict(live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=PIN,
                            live_rule_entry_until='2026-12-01T05:00:00Z')
        self.enabled = patch.object(client, 'net_activation_enabled', return_value=True)
        self.activation = self.enabled.start()
        self.addCleanup(self.enabled.stop)

    def deadline(self):
        return net_entry_deadline(self.binding, self.control, '/control/x.json', 7)

    def test_active_net_entry_lasts_until_its_publication(self):
        self.assertEqual(self.deadline(), datetime(2026, 12, 1, 5, tzinfo=timezone.utc))
        self.activation.assert_called_once_with('/control/x.json', 7, self.binding)

    def test_without_activation_the_package_deadline_holds(self):
        self.activation.return_value = False
        self.control = dict()
        self.assertEqual(self.deadline(), datetime(2026, 12, 3, tzinfo=timezone.utc))

    def test_active_net_entry_needs_its_publication(self):
        cases = dict(
            not_live=('binding', dict(mode='DRYRUN')),
            other_execution=('control', dict(live_rule_execution='SIGNED_TARGET_V1')),
            no_execution=('control', dict(live_rule_execution=None)),
            pin_upper=('control', dict(live_rule_revision_sha256='A' * 64)),
            pin_short=('control', dict(live_rule_revision_sha256='a' * 63)),
            pin_long=('control', dict(live_rule_revision_sha256='a' * 65)),
            pin_not_text=('control', dict(live_rule_revision_sha256=None)),
            until_not_text=('control', dict(live_rule_entry_until=None)))
        for name, (target, change) in cases.items():
            with self.subTest(name):
                self.setUp()
                getattr(self, target).update(change)
                with self.assertRaisesRegex(Blocked, '^account_live_net_entry_authority_unavailable$'):
                    self.deadline()


class EntryControl(unittest.TestCase):
    def setUp(self):
        self.binding = dict(run_id='R1', package_sha256='p' * 64)
        self.control = dict(run_id='R1', package_sha256='p' * 64, observed_at=stamp(NOW),
                            valid_until=stamp(NOW + timedelta(seconds=60)))

    def check(self, now):
        return check_entry_control(self.binding, self.control, now=now)

    def refused(self, now):
        with self.assertRaisesRegex(Blocked, '^account_current_entry_control_stale_or_unbound$'):
            self.check(now)

    def test_current_control_of_this_run_passes(self):
        for seconds in (0, 20):
            with self.subTest(seconds):
                self.assertIsNone(self.check(NOW + timedelta(seconds=seconds)))

    def test_control_older_than_twenty_seconds_is_stale(self):
        self.refused(NOW + timedelta(seconds=20, microseconds=1))

    def test_control_is_current_only_inside_its_window(self):
        self.refused(NOW - timedelta(microseconds=1))
        self.control['valid_until'] = stamp(NOW + timedelta(seconds=10))
        self.assertIsNone(self.check(NOW + timedelta(seconds=9)))
        self.refused(NOW + timedelta(seconds=10))

    def test_control_must_be_this_run_s(self):
        for name, change in dict(run=dict(run_id='R2'), package=dict(package_sha256='q' * 64),
                                 no_run=dict(run_id=None)).items():
            with self.subTest(name):
                self.setUp()
                self.control.update(change)
                self.refused(NOW)
        for value in (None, [], 'x'):
            with self.subTest(type(value).__name__):
                self.control = value
                self.refused(NOW)


def order(**kw):
    return dict(dict(id='9001', symbol=PAIR, side='buy', status='open', amount='0.2', filled='0',
                     remaining='0.2'), **kw)


class CancelPair(unittest.TestCase):
    def pair(self, before=None, after=None, side='buy', oid='9001'):
        before = order() if before is None else before
        after = order(status='canceled') if after is None else after
        return cancel_pair(before, after, oid, PAIR, side=side)

    def test_untouched_open_order_and_its_cancelled_copy(self):
        self.assertIs(self.pair(), True)
        self.assertIs(cancel_pair(order(), order(status='canceled'), '9001', PAIR), True)
        sell = dict(side='sell')
        self.assertIs(self.pair(order(**sell), order(status='canceled', **sell), side='sell'), True)

    def test_only_buy_or_sell(self):
        for side in ('BUY', 'short', None):
            with self.subTest(side):
                self.assertIs(self.pair(order(side=side), order(status='canceled', side=side), side=side), False)

    def test_side_must_be_the_one_asked(self):
        self.assertIs(self.pair(side='sell'), False)

    def test_each_copy_must_be_this_untouched_order(self):
        cases = dict(
            other_id=dict(id='9002'), other_pair=dict(symbol=OTHER), other_side=dict(side='sell'),
            filled=dict(filled='0.1', remaining='0.1'), zero_amount=dict(amount='0', remaining='0'),
            negative_amount=dict(amount='-0.2', remaining='-0.2'), remaining_short=dict(remaining='0.1'),
            bad_number=dict(filled='x'), none_amount=dict(amount=None))
        for name, change in cases.items():
            for which in ('before', 'after'):
                with self.subTest(name, which=which):
                    before, after = order(), order(status='canceled')
                    (before if which == 'before' else after).update(change)
                    self.assertIs(self.pair(before, after), False)
        for key in ('filled', 'amount', 'remaining'):
            for which in ('before', 'after'):
                with self.subTest('missing ' + key, which=which):
                    before, after = order(), order(status='canceled')
                    (before if which == 'before' else after).pop(key)
                    self.assertIs(self.pair(before, after), False)
        for amount in ('0', '-0.2'):
            with self.subTest('both copies of amount ' + amount):
                # The same amount on both copies, so only the positive-amount rule refuses.
                self.assertIs(self.pair(order(amount=amount, remaining=amount),
                                        order(status='canceled', amount=amount, remaining=amount)), False)
        self.assertIs(self.pair(oid='9002'), False)
        self.assertIs(self.pair(before=['9001']), False)
        self.assertIs(self.pair(after=order(id=None, status='canceled')), False)

    def test_states_are_open_then_cancelled_with_the_same_amount(self):
        cases = dict(
            before_closed=(order(status='closed'), order(status='canceled')),
            after_open=(order(), order()),
            after_expired=(order(), order(status='expired')),
            amount_changed=(order(), order(status='canceled', amount='0.3', remaining='0.3')))
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.assertIs(self.pair(before, after), False)
        # Equal decimals in different text still match.
        self.assertIs(self.pair(order(), order(status='canceled', amount='0.20', remaining='0.200')), True)


class CancelModelPair(unittest.TestCase):
    def pair(self, before=None, after=None, oid='9001', pair=PAIR):
        before = order() if before is None else before
        after = order(status='canceled') if after is None else after
        return cancel_model_pair(before, after, oid, pair)

    def test_open_or_closed_original_and_its_unfilled_cancel(self):
        self.assertIs(self.pair(), True)
        self.assertIs(self.pair(order(status='closed', filled='0.2', remaining='0')), True)
        self.assertIs(self.pair(order(filled='0.05', remaining='0.15')), True)

    def test_original_parts_must_add_up_within_its_amount(self):
        cases = dict(
            overfilled=order(filled='0.3', remaining='-0.1'),
            negative_fill=order(filled='-0.1', remaining='0.3'),
            parts_short=order(filled='0.05', remaining='0.1'),
            parts_long=order(filled='0.05', remaining='0.2'))
        for name, before in cases.items():
            with self.subTest(name):
                self.assertIs(self.pair(before), False)

    def test_cancel_is_unfilled_and_keeps_the_amount(self):
        cases = dict(
            filled=order(status='canceled', filled='0.1', remaining='0.1'),
            remaining_short=order(status='canceled', remaining='0.1'),
            amount_changed=order(status='canceled', amount='0.3', remaining='0.3'),
            open=order(), expired=order(status='expired'))
        for name, after in cases.items():
            with self.subTest(name):
                self.assertIs(self.pair(after=after), False)

    def test_both_copies_are_this_buy(self):
        cases = dict(other_id=dict(id='9002'), other_pair=dict(symbol=OTHER), sell=dict(side='sell'))
        for name, change in cases.items():
            for which in ('before', 'after'):
                with self.subTest(name, which=which):
                    before, after = order(), order(status='canceled')
                    (before if which == 'before' else after).update(change)
                    self.assertIs(self.pair(before, after), False)
        self.assertIs(self.pair(oid='9002'), False)
        self.assertIs(self.pair(pair=OTHER), False)

    def test_original_status_and_amount(self):
        cases = dict(
            canceled=order(status='canceled'), expired=order(status='expired'),
            zero=order(amount='0', remaining='0'))
        for name, before in cases.items():
            with self.subTest(name):
                after = order(status='canceled', amount=before['amount'], remaining=before['remaining'])
                self.assertIs(self.pair(before, after), False)

    def test_malformed_values_are_not_a_pair(self):
        for name, (before, after) in dict(
                not_dicts=(['x'], order(status='canceled')), after_not_dict=(order(), None),
                missing_id=({k: v for k, v in order().items() if k != 'id'}, order(status='canceled')),
                bad_number=(order(filled='x'), order(status='canceled'))).items():
            with self.subTest(name):
                self.assertIs(cancel_model_pair(before, after, '9001', PAIR), False)


def model(**kw):
    return dict(dict(trade_id=4, pair=PAIR, is_open=True, is_short=False, amount='0', realized_profit='0',
                     fee_open_cost=None, fee_close_cost=None, successful_entries=0, order_id='9001',
                     order_trade_id=4, order_pair=PAIR, order_side='buy', order_filled='0',
                     order_is_open=True, order_status='open'), **kw)


class UnpostedModel(unittest.TestCase):
    def test_open_unfilled_buy_is_unposted(self):
        self.assertIs(unposted_model(model(), '9001', PAIR), True)
        self.assertIs(unposted_model(model(amount='0.000', realized_profit=0), '9001', PAIR), True)

    def test_every_fact_must_be_unposted(self):
        cases = dict(
            other_order=dict(order_id='9002'), other_pair=dict(pair=OTHER), other_order_pair=dict(order_pair=OTHER),
            trade_text=dict(trade_id='4'), order_trade_text=dict(order_trade_id='4'), trade_zero=dict(trade_id=0, order_trade_id=0),
            other_trade=dict(order_trade_id=5), closed=dict(is_open=False), open_one=dict(is_open=1),
            short=dict(is_short=True), short_zero=dict(is_short=0), sell=dict(order_side='sell'),
            order_closed=dict(order_is_open=False), order_open_one=dict(order_is_open=1),
            status_closed=dict(order_status='closed'), entries_text=dict(successful_entries='0'),
            entries_one=dict(successful_entries=1), amount=dict(amount='0.1'), filled=dict(order_filled='0.1'),
            profit=dict(realized_profit='0.5'), fee_open=dict(fee_open_cost='0'), fee_close=dict(fee_close_cost='0'),
            bad_amount=dict(amount='x'))
        for name, change in cases.items():
            with self.subTest(name):
                self.assertIs(unposted_model(model(**change), '9001', PAIR), False)

    def test_exact_fields(self):
        extra = dict(model(), note='x')
        missing = {k: v for k, v in model().items() if k != 'order_status'}
        for name, value in dict(extra=extra, missing=missing, not_dict=list(model().items())).items():
            with self.subTest(name):
                self.assertIs(unposted_model(value, '9001', PAIR), False)
        self.assertIs(unposted_model(model(), '9002', PAIR), False)
        self.assertIs(unposted_model(model(), '9001', OTHER), False)


class BoundedOrderCopy(unittest.TestCase):
    def test_copy_up_to_six_thousand_bytes(self):
        value = dict(id='9001', info=dict(raw='x' * 10))
        copy = bounded_order_copy(value)
        self.assertEqual(copy, value)
        self.assertIsNot(copy, value)
        self.assertIsNot(copy['info'], value['info'])
        base = len(client.encoded(dict(pad='')).encode())
        fits = dict(pad='x' * (6000 - base))
        self.assertEqual(len(client.encoded(fits).encode()), 6000)
        self.assertEqual(bounded_order_copy(fits), fits)
        with self.assertRaisesRegex(Blocked, '^account_cancel_order_bound$'):
            bounded_order_copy(dict(pad='x' * (6001 - base)))

    def test_copy_is_plain_json(self):
        with self.assertRaises(ValueError):
            bounded_order_copy(dict(value=float('nan')))
        self.assertEqual(bounded_order_copy(dict(b=1, a=(1, 2))), dict(a=[1, 2], b=1))


if __name__ == '__main__':
    unittest.main()
