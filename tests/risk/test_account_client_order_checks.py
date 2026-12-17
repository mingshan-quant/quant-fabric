"""The account client's small order checks accept only the exact shapes they name.

check_entry_control takes a control for this run and package that was
observed at most 20 seconds ago and is still valid now.  net_entry_deadline
uses the signed-net entry window only when the protected activation file
names this run, package and source commit, and then only for a live signed
net control with a pinned revision.  cancel_entry_side picks the side a
cancel may touch.  cancel_pair accepts a before/after pair of venue rows only
for an untouched open order that was cancelled; cancel_model_pair also
accepts an order that was partly or wholly filled before the cancel, as long
as the cancelled row shows nothing filled.  bounded_order_copy keeps an order
copy within 6000 bytes of its ASCII-escaped encoding.  Each case changes
one input while every other input stays valid.  No key, network or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_native_client import (MINI_PAPER_PROFILE, bounded_order_copy,  # noqa: E402
                                            cancel_entry_side, cancel_model_pair, cancel_pair,
                                            check_entry_control, net_entry_deadline)
from executor.daily_probe_ctl import Blocked, encoded, stamp  # noqa: E402

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
RUN, PACKAGE, COMMIT = 'live-' + 'a' * 32, 'b' * 64, 'c' * 40
PAIR, ORDER = 'ETH/USDT:USDT', '8389765'


class EntryControl(unittest.TestCase):
    binding = dict(run_id=RUN, package_sha256=PACKAGE)

    def control(self, **change):
        return dict(dict(run_id=RUN, package_sha256=PACKAGE, observed_at=stamp(NOW),
                         valid_until=stamp(NOW + timedelta(seconds=60))), **change)

    def check(self, control, now=NOW):
        return check_entry_control(self.binding, control, now=stamp(now))

    def assertStale(self, control, now=NOW):
        with self.assertRaisesRegex(Blocked, 'account_current_entry_control_stale_or_unbound'):
            self.check(control, now)

    def test_current_control_for_this_run_is_accepted(self):
        self.assertIsNone(self.check(self.control()))

    def test_control_may_be_twenty_seconds_old_but_no_older(self):
        self.assertIsNone(self.check(self.control(), NOW + timedelta(seconds=20)))
        self.assertStale(self.control(), NOW + timedelta(seconds=21))

    def test_control_from_the_future_is_refused(self):
        self.assertStale(self.control(observed_at=stamp(NOW + timedelta(seconds=1))))

    def test_control_is_valid_until_but_not_at_its_end(self):
        end = NOW + timedelta(seconds=10)
        self.assertIsNone(self.check(self.control(valid_until=stamp(end)), end - timedelta(milliseconds=1)))
        self.assertStale(self.control(valid_until=stamp(end)), end)

    def test_control_for_another_run_or_package_or_not_a_record_is_refused(self):
        for name, control in {'other run': self.control(run_id='live-' + 'f' * 32),
                              'other package': self.control(package_sha256='f' * 64),
                              'not a record': list(self.control().items())}.items():
            with self.subTest(name):
                self.assertStale(control)


class NetEntryDeadline(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.control_path = Path(directory.name).resolve() / 'control.json'
        self.activation = self.control_path.with_name('live_rule_net_activation.json')
        self.owner = os.getuid()
        self.binding = dict(run_id=RUN, package_sha256=PACKAGE, mode='LIVE',
                            expires_at=stamp(NOW + timedelta(hours=2)),
                            account_gate_scope=dict(source_commit=COMMIT))
        self.until = stamp(NOW + timedelta(minutes=30))
        self.control = dict(live_rule_revision_sha256='e' * 64, live_rule_execution='SIGNED_NET_TARGET_V1',
                            live_rule_entry_until=self.until)

    def activate(self, **change):
        self.activation.write_text(encoded(dict(dict(schema_version=1, run_id=RUN, package_sha256=PACKAGE,
                                                     source_commit=COMMIT), **change)))
        self.activation.chmod(0o600)

    def deadline(self, control=None, binding=None):
        return net_entry_deadline(binding or self.binding, self.control if control is None else control,
                                  self.control_path, self.owner)

    def test_without_activation_the_package_entry_life_applies(self):
        self.assertEqual(self.deadline(control={}), NOW + timedelta(hours=2))

    def test_activated_signed_net_control_sets_the_deadline(self):
        self.activate()
        self.assertEqual(self.deadline(), NOW + timedelta(minutes=30))

    def test_activation_for_another_run_package_or_commit_is_refused(self):
        for change in (dict(run_id='live-' + 'f' * 32), dict(package_sha256='f' * 64),
                       dict(source_commit='f' * 40), dict(schema_version=2)):
            with self.subTest(**change):
                self.activate(**change)
                with self.assertRaisesRegex(Blocked, 'live_net_activation_binding'):
                    self.deadline()

    def test_activated_control_must_be_live_signed_net_with_a_pinned_revision(self):
        self.activate()
        cases = {
            'not live': (self.control, dict(self.binding, mode='DRYRUN')),
            'other execution': (dict(self.control, live_rule_execution='ORDINARY'), None),
            'revision missing': ({k: v for k, v in self.control.items() if k != 'live_rule_revision_sha256'}, None),
            'revision not a digest': (dict(self.control, live_rule_revision_sha256='E' * 64), None),
            'revision too short': (dict(self.control, live_rule_revision_sha256='e' * 63), None),
            'entry window not text': (dict(self.control, live_rule_entry_until=None), None),
        }
        for name, (control, binding) in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(Blocked, 'account_live_net_entry_authority_unavailable'):
                    self.deadline(control, binding)


class CancelSide(unittest.TestCase):
    def test_outside_mini_paper_only_the_buy_side_is_cancelled(self):
        for binding in ({}, dict(execution_profile='x'), dict(execution_profile=dict(scope='OTHER'))):
            with self.subTest(binding=binding):
                self.assertEqual(cancel_entry_side(binding, dict(position_plan=dict(side='short'))), 'buy')

    def test_mini_paper_follows_the_position_side(self):
        binding = dict(execution_profile=dict(scope=MINI_PAPER_PROFILE))
        cases = [(dict(side='long'), 'buy'), (dict(side='short'), 'sell'), (dict(side='flat'), None),
                 ('long', None), (None, None)]
        for plan, side in cases:
            with self.subTest(plan=plan):
                self.assertEqual(cancel_entry_side(binding, dict(position_plan=plan)), side)


class CancelPair(unittest.TestCase):
    def row(self, side='buy', **change):
        return dict(dict(id=ORDER, symbol=PAIR, side=side, filled='0', amount='0.01', remaining='0.01',
                         status='open'), **change)

    def test_untouched_open_order_that_was_cancelled_is_a_cancel(self):
        for side in ('buy', 'sell'):
            with self.subTest(side=side):
                self.assertTrue(cancel_pair(self.row(side), self.row(side, status='canceled'), ORDER, PAIR,
                                            side=side))

    def test_only_the_buy_and_sell_sides_are_known(self):
        self.assertFalse(cancel_pair(self.row('BUY'), self.row('BUY', status='canceled'), ORDER, PAIR, side='BUY'))

    def test_each_row_must_be_this_untouched_order(self):
        changes = {
            'other order': dict(id='1'),
            'other pair': dict(symbol='BTC/USDT:USDT'),
            'other side': dict(side='sell'),
            'part filled': dict(filled='0.001', remaining='0.009'),
            'filled while remaining stays whole': dict(filled='0.001'),
            'zero amount': dict(amount='0', remaining='0'),
            'remaining differs': dict(remaining='0.009'),
            'not a number': dict(filled='x'),
        }
        for which in ('before', 'after'):
            for name, change in changes.items():
                with self.subTest(which=which, change=name):
                    before, after = self.row(), self.row(status='canceled')
                    if which == 'before':
                        before.update(change)
                    else:
                        after.update(change)
                    self.assertFalse(cancel_pair(before, after, ORDER, PAIR))
            for field in ('filled', 'amount', 'remaining'):
                with self.subTest(which=which, missing=field):
                    before, after = self.row(), self.row(status='canceled')
                    (before if which == 'before' else after).pop(field)
                    self.assertFalse(cancel_pair(before, after, ORDER, PAIR))
            with self.subTest(which=which, change='not a record'):
                rows = [self.row(), self.row(status='canceled')]
                rows[which == 'after'] = list(rows[which == 'after'].items())
                self.assertFalse(cancel_pair(*rows, ORDER, PAIR))

    def test_status_must_go_from_open_to_canceled(self):
        for before, after in (('closed', 'canceled'), ('open', 'open'), ('open', 'expired')):
            with self.subTest(before=before, after=after):
                self.assertFalse(cancel_pair(self.row(status=before), self.row(status=after), ORDER, PAIR))

    def test_order_of_zero_amount_on_both_sides_is_not_a_cancel(self):
        self.assertFalse(cancel_pair(self.row(amount='0', remaining='0'),
                                     self.row(status='canceled', amount='0', remaining='0'), ORDER, PAIR))

    def test_amount_must_not_change_across_the_cancel(self):
        self.assertFalse(cancel_pair(self.row(), self.row(status='canceled', amount='0.02', remaining='0.02'),
                                     ORDER, PAIR))


class CancelModelPair(unittest.TestCase):
    def before(self, **change):
        return dict(dict(id=ORDER, symbol=PAIR, side='buy', status='open', amount='0.01', filled='0',
                         remaining='0.01'), **change)

    def after(self, **change):
        return dict(dict(id=ORDER, symbol=PAIR, side='buy', status='canceled', amount='0.01', filled='0',
                         remaining='0.01'), **change)

    def test_open_or_part_filled_order_then_cancelled_is_a_cancel(self):
        cases = {'open': self.before(), 'closed': self.before(status='closed'),
                 'part filled': self.before(filled='0.004', remaining='0.006'),
                 'wholly filled': self.before(filled='0.01', remaining='0')}
        for name, before in cases.items():
            with self.subTest(name):
                self.assertTrue(cancel_model_pair(before, self.after(), ORDER, PAIR))

    def test_each_mismatch_is_not_a_cancel(self):
        cases = {
            'before not a record': (list(self.before().items()), self.after()),
            'after not a record': (self.before(), list(self.after().items())),
            'before other order': (self.before(id='1'), self.after()),
            'after other order': (self.before(), self.after(id='1')),
            'before other pair': (self.before(symbol='BTC/USDT:USDT'), self.after()),
            'after other pair': (self.before(), self.after(symbol='BTC/USDT:USDT')),
            'before selling': (self.before(side='sell'), self.after()),
            'after selling': (self.before(), self.after(side='sell')),
            'before already cancelled': (self.before(status='canceled'), self.after()),
            'after not cancelled': (self.before(), self.after(status='closed')),
            'amount changed': (self.before(), self.after(amount='0.02', remaining='0.02')),
            'zero amount': (self.before(amount='0', remaining='0'), self.after(amount='0', remaining='0')),
            'filled below zero': (self.before(filled='-0.001', remaining='0.011'), self.after()),
            'filled above the amount': (self.before(filled='0.011', remaining='-0.001'), self.after()),
            'before parts do not add up': (self.before(remaining='0.009'), self.after()),
            'after filled': (self.before(), self.after(filled='0.001', remaining='0.009')),
            'after filled only': (self.before(), self.after(filled='0.001')),
            'after remaining short': (self.before(), self.after(remaining='0.009')),
            'field missing': (self.before(), {k: v for k, v in self.after().items() if k != 'remaining'}),
            'not a number': (self.before(filled='x'), self.after()),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.assertFalse(cancel_model_pair(before, after, ORDER, PAIR))


class BoundedOrderCopy(unittest.TestCase):
    def value(self, size):
        base = len(encoded({'x': ''}))
        return {'x': 'a' * (size - base)}

    def test_copy_up_to_6000_bytes_is_kept_as_a_separate_equal_value(self):
        value = self.value(6000)
        self.assertEqual(len(encoded(value).encode()), 6000)
        copy = bounded_order_copy(value)
        self.assertEqual(copy, value)
        self.assertIsNot(copy, value)

    def test_copy_over_6000_bytes_is_refused(self):
        with self.assertRaisesRegex(Blocked, 'account_cancel_order_bound'):
            bounded_order_copy(self.value(6001))

    def accented(self, size):
        # Each non-ASCII character is written as a six-byte escape.
        base = len(encoded({'x': ''}))
        count, rest = divmod(size - base, 6)
        return {'x': '\u00e9' * count + 'a' * rest}

    def test_non_ascii_text_counts_by_its_escaped_size(self):
        value = self.accented(6000)
        self.assertEqual(len(encoded(value).encode()), 6000)
        self.assertLess(len(value['x'].encode()), 3000)
        self.assertEqual(bounded_order_copy(value), value)
        with self.assertRaisesRegex(Blocked, 'account_cancel_order_bound'):
            bounded_order_copy(self.accented(6001))


if __name__ == '__main__':
    unittest.main()
