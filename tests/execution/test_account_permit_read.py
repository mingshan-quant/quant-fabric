"""The account permit reads Root's authorization for exactly one intent.

The permit must be schema 1 of this account scope and bind the intent's
hash, id, run, package, source and commission quote. Only AUTHORIZED
lets the request go on; REJECTED says why. A TEST writer stops at its
own expiry unless the intent came from an entry source. A source-bound,
commission-bound or target-bound intent also rereads the current entry
control: it must be open, still select the same source, still carry the
same base quote, and still offer the same target. The permit must be
fresh (observed within 15 seconds, valid for at most 15), expire with
the signal and belong to today's risk day. Synthetic values only; no
exchange, key or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import copy
import sys
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
import executor.current_commission as commission
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, stamp

PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 1, 0, 0, 30, tzinfo=timezone.utc)
SIGNAL = NOW - timedelta(seconds=20)
PACKAGE = 'c' * 64
BINDING = 'account_permit_binding'
STALE = 'account_permit_stale_or_expired'
SOURCE = 'account_entry_source_not_current'
PERMIT_PATH = Path('/state/control/account_permit.json')
CONTROL_PATH = '/state/control/entry_gate.json'


class Permit(unittest.TestCase):
    def setUp(self):
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.environment = 'TEST'
        permit.binding = dict(run_id='R1', package_sha256=PACKAGE)
        permit.cfg = dict(signal_ttl_seconds=30)
        permit.scope = '["TEST","binance","acct"]'
        permit.permit = PERMIT_PATH
        permit.guard = type('Guard', (), dict(control=CONTROL_PATH))()
        permit.owner = 7
        permit.clock = lambda: NOW
        self.permit = permit
        self.body = dict(intent_id='qf-1', run_id='R1', package_sha256=PACKAGE, execution_version='abc',
                         pair=PAIR, signal_at=stamp(SIGNAL))
        self.control = dict(reconciliation='PASS', new_entries_allowed=True)
        self.reads = []
        for name, kwargs in (('read_fixed', dict(side_effect=self.read)),
                             ('check_entry_control', dict())):
            patcher = patch.object(client, name, **kwargs)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def value(self, **change):
        value = dict(schema_version=1, scope=self.permit.scope, intent_sha256=client.h(self.body),
                     intent_id='qf-1', run_id='R1', package_sha256=PACKAGE, execution_version='abc',
                     state='AUTHORIZED', observed_at=stamp(NOW - timedelta(seconds=2)),
                     valid_until=stamp(NOW + timedelta(seconds=10)),
                     expires_at=stamp(SIGNAL + timedelta(seconds=30)), risk_day='2026-12-01')
        if 'commission_quote' in self.body:
            value['commission_quote'] = copy.deepcopy(self.body['commission_quote'])
        value.update(change)
        return value

    def read(self, path, owner, *limit):
        self.reads.append((path, owner) + limit)
        if path == PERMIT_PATH:
            return self.current
        self.assertEqual((path, owner, limit), (CONTROL_PATH, 7, (50_000,)))
        return copy.deepcopy(self.control)

    def check(self, **change):
        self.current = self.value(**change)
        return self.permit._permit(self.body)

    def refused(self, why, **change):
        with self.assertRaises(Blocked) as caught:
            self.check(**change)
        self.assertEqual(str(caught.exception), why)


class Binding(Permit):
    def test_an_authorized_permit_of_this_intent_is_returned(self):
        self.assertEqual(self.check(), self.value())
        self.assertEqual(self.reads, [(PERMIT_PATH, 7)])
        self.check_entry_control.assert_not_called()

    def test_every_binding_field_must_match(self):
        for change in (dict(schema_version=2), dict(schema_version=True), dict(schema_version='1'),
                       dict(schema_version=None), dict(scope='["LIVE","binance","acct"]'),
                       dict(intent_sha256='0' * 64), dict(intent_id='qf-2'), dict(run_id='R2'),
                       dict(package_sha256='d' * 64), dict(execution_version='abd')):
            with self.subTest(change=change):
                self.refused(BINDING, **change)

    def test_the_permit_carries_the_same_commission_quote(self):
        self.refused('account_permit_commission_quote', commission_quote=dict(maker='0.0002'))

    def test_a_rejection_says_why_and_anything_else_waits(self):
        self.refused('account_rejected:LIMIT', state='REJECTED', reason='LIMIT')
        self.refused('account_rejected:UNKNOWN', state='REJECTED')
        for state in ('PENDING', None, 'authorized'):
            with self.subTest(state=state):
                self.refused('account_wait_authorization', state=state)

    def test_the_kept_original_returns_the_exact_bytes_read(self):
        raw = b'{"permit":"bytes"}'
        with patch.object(client, 'read_fixed_bytes', return_value=raw) as reader, \
                patch.object(client, '_protected_document', return_value=self.value()) as document:
            self.assertEqual(self.permit._permit(self.body, retain_original=True), (raw, stamp(NOW)))
        reader.assert_called_once_with(PERMIT_PATH, 7)
        document.assert_called_once_with(raw)
        self.assertEqual(self.reads, [])


class Freshness(Permit):
    def test_the_permit_was_observed_within_fifteen_seconds(self):
        self.check(observed_at=stamp(NOW - timedelta(seconds=14.5)), valid_until=stamp(NOW + timedelta(seconds=0.5)))
        self.check(observed_at=stamp(NOW), valid_until=stamp(NOW + timedelta(seconds=15)))
        self.refused(STALE, observed_at=stamp(NOW - timedelta(seconds=15, microseconds=1)),
                     valid_until=stamp(NOW + timedelta(seconds=0.5)))
        self.refused(STALE, observed_at=stamp(NOW + timedelta(microseconds=1)),
                     valid_until=stamp(NOW + timedelta(seconds=10)))

    def test_the_permit_is_still_valid_for_at_most_fifteen_seconds(self):
        at = NOW - timedelta(seconds=2)
        self.check(valid_until=stamp(at + timedelta(seconds=15)))
        self.refused(STALE, valid_until=stamp(at + timedelta(seconds=15, microseconds=1)))
        self.refused(STALE, valid_until=stamp(NOW))

    def test_the_permit_expires_with_the_signal(self):
        self.refused(STALE, expires_at=stamp(SIGNAL + timedelta(seconds=31)))
        self.permit.cfg['signal_ttl_seconds'] = 20
        self.refused(STALE, expires_at=stamp(SIGNAL + timedelta(seconds=20)))
        self.permit.cfg['signal_ttl_seconds'] = 21
        self.check(expires_at=stamp(SIGNAL + timedelta(seconds=21)), valid_until=stamp(NOW + timedelta(seconds=1)))

    def test_the_permit_belongs_to_today_s_risk_day(self):
        self.refused(STALE, risk_day='2026-11-30')


class WriterExpiry(Permit):
    def test_a_test_writer_stops_at_its_own_expiry(self):
        self.permit.binding['expires_at'] = stamp(NOW + timedelta(microseconds=1))
        self.check()
        self.permit.binding['expires_at'] = stamp(NOW)
        self.refused('account_original_writer_expired')

    def test_a_live_writer_or_an_absent_expiry_does_not_apply(self):
        self.permit.binding['expires_at'] = ''
        self.check()
        self.permit.binding['expires_at'] = stamp(NOW)
        self.permit.environment = 'LIVE'
        self.check()


class EntrySource(Permit):
    def setUp(self):
        super().setUp()
        self.source = dict(writer_run_id='R1', selected_at=stamp(SIGNAL - timedelta(seconds=5)),
                           expires_at=stamp(NOW + timedelta(seconds=60)))
        self.body['entry_source'] = copy.deepcopy(self.source)
        self.control.update(account_gate=dict(entry_source=copy.deepcopy(self.source)),
                            entry_authority=copy.deepcopy(self.source))
        self.permit.binding['expires_at'] = stamp(NOW - timedelta(seconds=1))

    def test_a_source_bound_intent_rereads_the_open_control(self):
        self.check()
        self.assertEqual(self.reads, [(PERMIT_PATH, 7), (CONTROL_PATH, 7, 50_000)])
        self.check_entry_control.assert_called_once_with(self.permit.binding, self.control, now=NOW)
        for change in (dict(reconciliation='FAIL'), dict(new_entries_allowed=1), dict(new_entries_allowed=None)):
            with self.subTest(change=change):
                saved = dict(self.control)
                self.control.update(change)
                self.refused('account_current_entry_control_closed')
                self.control = saved

    def test_a_stale_control_stops_the_source(self):
        self.check_entry_control.side_effect = Blocked('account_current_entry_control_stale_or_unbound')
        self.refused('account_current_entry_control_stale_or_unbound')

    def test_the_control_must_still_select_the_same_source(self):
        cases = [lambda: self.control['account_gate'].update(entry_source=dict(self.source, writer_run_id='R2')),
                 lambda: self.control.update(account_gate=None),
                 lambda: self.control.update(entry_authority=dict(self.source, selected_at=stamp(SIGNAL))),
                 lambda: self.body.update(entry_source=None)]
        for case in cases:
            with self.subTest():
                self.setUp()
                case()
                self.refused(SOURCE)

    def test_an_unannounced_authority_holds_only_until_the_writer_expires(self):
        self.control['entry_authority'] = None
        self.refused(SOURCE)
        self.permit.binding['expires_at'] = stamp(NOW + timedelta(microseconds=1))
        self.check()
        self.permit.binding['expires_at'] = stamp(NOW)
        self.refused(SOURCE)

    def test_the_source_is_this_writer_s_and_spans_the_signal_until_now(self):
        cases = [dict(writer_run_id='R2'), dict(selected_at=stamp(SIGNAL + timedelta(microseconds=1))),
                 dict(expires_at=stamp(NOW))]
        for change in cases:
            with self.subTest(change=change):
                self.setUp()
                source = dict(self.source, **change)
                self.body['entry_source'] = source
                self.control.update(account_gate=dict(entry_source=source), entry_authority=source)
                self.refused(SOURCE)
        self.setUp()
        source = dict(self.source, selected_at=stamp(SIGNAL), expires_at=stamp(NOW + timedelta(microseconds=1)))
        self.body['entry_source'] = source
        self.control.update(account_gate=dict(entry_source=source), entry_authority=source)
        self.check()

    def test_a_signal_at_this_very_moment_is_inside_the_source(self):
        self.body['signal_at'] = stamp(NOW)
        self.check(expires_at=stamp(NOW + timedelta(seconds=30)))

    def test_a_signal_after_now_is_outside_the_source(self):
        self.body['signal_at'] = stamp(NOW + timedelta(microseconds=1))
        self.refused(SOURCE, expires_at=stamp(NOW + timedelta(seconds=30, microseconds=1)))

    def test_a_live_body_with_a_source_is_not_source_bound(self):
        self.permit.environment = 'LIVE'
        self.control['account_gate'] = None
        self.check()
        self.assertEqual(self.reads, [(PERMIT_PATH, 7)])


class Commission(Permit):
    QUOTE = dict(maker='0.0002', taker='0.0005', decided_at='2026-12-01T00:00:00Z')

    def setUp(self):
        super().setUp()
        self.body.update(commission_quote=copy.deepcopy(self.QUOTE), fee_rate='0.0005')
        self.control['commission_quotes'] = {PAIR: dict(maker='0.0002', taker='0.0005')}
        patcher = patch.object(commission, 'check_quote')
        self.quote = patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_quote_is_rechecked_against_the_current_control(self):
        self.check()
        self.quote.assert_called_once_with(self.permit.binding, self.QUOTE, PAIR, stamp(SIGNAL), now=NOW,
                                           fee_rate='0.0005')
        self.assertEqual(self.reads[1], (CONTROL_PATH, 7, 50_000))

    def test_a_changed_or_missing_current_quote_is_refused(self):
        for quotes in ({PAIR: dict(maker='0.0003', taker='0.0005')}, {}, {'SOL/USDT:USDT': self.QUOTE}):
            with self.subTest(quotes=quotes):
                self.control['commission_quotes'] = quotes
                self.refused('account_current_commission_quote_changed')
        del self.control['commission_quotes']
        self.refused('account_current_commission_quote_changed')

    def test_a_refused_quote_stops_the_permit(self):
        self.quote.side_effect = Blocked('commission_quote_stale')
        self.refused('commission_quote_stale')

    def test_a_commission_read_run_without_a_quote_is_refused_by_the_quote_check(self):
        del self.body['commission_quote']
        self.permit.binding['execution_commission_read'] = dict(source='x')
        self.quote.side_effect = Blocked('commission_quote_required')
        self.refused('commission_quote_required')
        self.quote.assert_called_once_with(self.permit.binding, None, PAIR, stamp(SIGNAL), now=NOW,
                                           fee_rate='0.0005')


class Target(Permit):
    def test_a_target_is_checked_against_the_current_control(self):
        target = dict(action='OPEN')
        self.body['position_plan'] = dict(side='long', live_target_order=target)
        with patch.object(WorkerPermit, '_check_live_target_control') as offer:
            self.check()
        offer.assert_called_once_with(self.body, target, self.control, now=NOW)
        self.check_entry_control.assert_called_once()

    def test_a_refused_target_stops_the_permit(self):
        self.body['position_plan'] = dict(side='long', live_target_order=dict(action='OPEN'))
        with patch.object(WorkerPermit, '_check_live_target_control',
                          side_effect=Blocked('account_live_target_offer_changed')):
            self.refused('account_live_target_offer_changed')


if __name__ == '__main__':
    unittest.main()
