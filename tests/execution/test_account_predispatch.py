"""The account permit records and arms one request before a daily dispatch.

A new request is written once, under a bound on local pending requests,
with its entry source when a TEST writer's source spans the slot. A retry
may differ only in price, fee or frozen plan, and then keeps the first
body; a live target keeps those too. Only a request still REQUESTED, in
time, first in line and with no other request in flight hands its body
to Root and consumes the permit; a missing or not-yet-valid permit only
waits. A live target is checked against the current control and rule
cursor first. A dynamic request keeps its bounded peer observation with
the body it belongs to. Synthetic values only; no exchange, key or order.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import sqlite3
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded, stamp

PAIR = 'ETH/USDT:USDT'
SLOT_AT = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
SLOT = stamp(SLOT_AT)
FROZEN = 'account_frozen_intent_changed'
CONSUMED = 'account_dispatch_already_consumed_no_retry'
REQUEST = Path('/state/account_request.json')
SOFT = ('account_wait_authorization', 'account_permit_binding', 'account_permit_stale_or_expired',
        'account_current_entry_control_closed', 'account_current_entry_control_stale_or_unbound')


def fake_expected(client_id, slot, pair, *, notional=None, fee_rate=None, order_plan=None, position_plan=None,
                  commission_quote=None):
    body = dict(intent_id=client_id, pair=pair, signal_at=slot, notional=notional or '50')
    for key, value in (('fee_rate', fee_rate), ('order_plan', order_plan)):
        if value is not None:
            body[key] = value
    if position_plan is not None:
        body['position_plan'] = {k: v for k, v in position_plan.items() if k != 'nr_peer_input'}
    return body


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.execute('CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,'
                       'phase TEXT NOT NULL,order_id TEXT UNIQUE,reason TEXT NOT NULL)')
        self.c.execute('CREATE TABLE account_native_peer_inputs(client_id TEXT PRIMARY KEY,'
                       'body_sha256 TEXT NOT NULL,observation TEXT NOT NULL)')
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.environment = 'TEST'
        permit.binding = dict(run_id='R1')
        permit.cfg = dict(signal_ttl_seconds=30)
        permit.request = REQUEST
        permit.guard = type('Guard', (), dict(control='/state/control/entry_gate.json'))()
        permit.owner = 7
        self.now = SLOT_AT + timedelta(seconds=5)
        permit.clock = lambda: self.now
        permit.expected = fake_expected
        permit._permit = MagicMock()
        permit._check_live_target_control = MagicMock()
        permit._check_live_target_cursor = MagicMock()
        self.permit = permit
        patcher = patch.object(client, 'atomic')
        self.atomic = patcher.start()
        self.addCleanup(patcher.stop)

    def put(self, client_id, phase, body=None, order_id=None):
        body = fake_expected(client_id, SLOT, PAIR) if body is None else body
        self.c.execute('INSERT INTO account_native_requests VALUES(?,?,?,?,?)',
                       (client_id, encoded(body), phase, order_id, 'SEEDED'))

    def state(self, client_id='qf-1'):
        return self.c.execute('SELECT phase,reason,body FROM account_native_requests WHERE client_id=?',
                              (client_id,)).fetchone()

    def dispatch(self, client_id='qf-1', **kwargs):
        return self.permit.predispatch(self.c, client_id=client_id, slot=SLOT, pair=PAIR, **kwargs)

    def refused(self, why, **kwargs):
        with self.assertRaises(Blocked) as caught:
            self.dispatch(**kwargs)
        self.assertEqual(str(caught.exception), why)


class NewRequest(Dispatch):
    def test_a_new_request_is_recorded_handed_to_root_and_armed(self):
        self.assertIs(self.dispatch(notional='20'), True)
        body = fake_expected('qf-1', SLOT, PAIR, notional='20')
        self.assertEqual(self.state(), ('ARMED', 'ROOT_PERMIT_CONSUMED_BEFORE_DAILY_DISPATCH', encoded(body)))
        self.atomic.assert_called_once_with(REQUEST, dict(schema_version=1, intent=body))
        self.permit._permit.assert_called_once_with(body)

    def test_a_missing_permit_leaves_the_request_waiting(self):
        self.permit._permit.side_effect = FileNotFoundError
        self.assertIs(self.dispatch(), False)
        self.assertEqual(self.state()[:2], ('REQUESTED', 'WAIT_ROOT'))
        self.atomic.assert_called_once()

    def test_a_permit_that_is_not_yet_valid_records_why_and_waits(self):
        for reason in SOFT:
            with self.subTest(reason=reason):
                self.setUp()
                self.permit._permit.side_effect = Blocked(reason)
                self.assertIs(self.dispatch(), False)
                self.assertEqual(self.state()[:2], ('REQUESTED', reason))

    def test_any_other_permit_refusal_stops_the_dispatch(self):
        for reason in ('account_rejected:LIMIT', 'account_original_writer_expired'):
            with self.subTest(reason=reason):
                self.setUp()
                self.permit._permit.side_effect = Blocked(reason)
                self.refused(reason)
                self.assertEqual(self.state()[:2], ('REQUESTED', 'WAIT_ROOT'))

    def test_local_pending_requests_are_bounded_at_128(self):
        for i in range(127):
            self.put('qf-p%d' % i, ('REQUESTED', 'ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN')[i % 4])
        self.put('qf-done', 'ORDER_RETURNED')
        self.assertIs(self.dispatch(), False)
        self.assertEqual(self.state()[0], 'REQUESTED')
        self.refused('account_local_pending_bound', client_id='qf-2')
        self.assertIsNone(self.state('qf-2'))

    def test_a_body_that_does_not_survive_its_record_unchanged_is_refused(self):
        self.refused(FROZEN, position_plan=dict(side='long', levels=('1', '2')))
        self.atomic.assert_not_called()
        self.permit._permit.assert_not_called()

    def test_an_expired_signal_is_aborted_before_dispatch(self):
        self.now = SLOT_AT + timedelta(seconds=30)
        self.refused('account_signal_expired')
        self.assertEqual(self.state()[:2], ('ABORTED_BEFORE_CREATE', 'SIGNAL_EXPIRED_BEFORE_DISPATCH'))
        self.atomic.assert_not_called()
        self.permit._permit.assert_not_called()

    def test_a_signal_just_inside_its_lifetime_is_dispatched(self):
        self.now = SLOT_AT + timedelta(seconds=30) - timedelta(microseconds=1)
        self.assertIs(self.dispatch(), True)


class Queue(Dispatch):
    def test_another_request_in_flight_holds_this_one(self):
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN'):
            with self.subTest(phase=phase):
                self.setUp()
                self.put('qf-0', phase)
                self.assertIs(self.dispatch(), False)
                self.assertEqual(self.state()[:2], ('REQUESTED', 'WAIT_ROOT'))
                self.atomic.assert_not_called()
                self.permit._permit.assert_not_called()

    def test_finished_requests_do_not_hold_it(self):
        for phase in ('ORDER_RETURNED', 'REJECTED_NO_ORDER', 'ABORTED_BEFORE_CREATE'):
            with self.subTest(phase=phase):
                self.setUp()
                self.put('qf-0', phase)
                self.assertIs(self.dispatch(), True)

    def test_an_earlier_waiting_request_goes_first(self):
        self.put('qf-0', 'REQUESTED')
        self.assertIs(self.dispatch(), False)
        self.atomic.assert_not_called()
        self.assertIs(self.dispatch(client_id='qf-0'), True)

    def test_a_request_written_later_does_not_hold_this_one(self):
        self.put('qf-1', 'REQUESTED')
        self.put('qf-0', 'REQUESTED')
        self.assertIs(self.dispatch(), True)
        self.assertEqual(self.state('qf-0')[0], 'REQUESTED')


class Retry(Dispatch):
    def test_a_retry_keeps_the_first_body_through_price_changes(self):
        first = fake_expected('qf-1', SLOT, PAIR, notional='20', fee_rate='0.0005',
                              order_plan=dict(amount='0.2', price='100'))
        self.put('qf-1', 'REQUESTED', first)
        self.assertIs(self.dispatch(notional='21', fee_rate='0.0004', order_plan=dict(amount='0.21', price='100')),
                      True)
        self.assertEqual(json.loads(self.state()[2]), first)
        self.permit._permit.assert_called_once_with(first)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone(), (1,))

    def test_a_retry_may_not_change_anything_else(self):
        self.put('qf-1', 'REQUESTED', dict(fake_expected('qf-1', SLOT, PAIR), pair='SOL/USDT:USDT'))
        self.refused(FROZEN)
        self.permit._permit.assert_not_called()

    def test_a_retry_ignores_only_signal_context_bodies(self):
        plan = dict(side='long', signal_inputs=dict(a=dict(price='1', signal_context_json='{}',
                                                           signal_context_status='OK')))
        stored = fake_expected('qf-1', SLOT, PAIR, position_plan=plan)
        self.put('qf-1', 'REQUESTED', stored)
        retry = dict(side='long', signal_inputs=dict(a=dict(price='1', signal_context_status='UNKNOWN_MESSAGE_BUDGET')))
        self.assertIs(self.dispatch(position_plan=retry), True)
        self.permit._permit.assert_called_once_with(stored)
        changed = dict(side='long', signal_inputs=dict(a=dict(price='2')))
        self.setUp()
        self.put('qf-1', 'REQUESTED', stored)
        self.refused(FROZEN, position_plan=changed)

    def test_a_consumed_request_is_never_dispatched_again(self):
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'ORDER_RETURNED', 'ABORTED_BEFORE_CREATE'):
            with self.subTest(phase=phase):
                self.setUp()
                self.put('qf-1', phase)
                self.refused(CONSUMED)
                self.atomic.assert_not_called()


class EntrySource(Dispatch):
    def source(self, **change):
        value = dict(writer_run_id='R1', selected_at=SLOT, expires_at=stamp(SLOT_AT + timedelta(microseconds=1)))
        value.update(change)
        return value

    def test_a_test_writer_s_source_spanning_the_slot_joins_a_new_body(self):
        source = self.source()
        self.assertIs(self.dispatch(entry_source=source), True)
        self.assertEqual(json.loads(self.state()[2])['entry_source'], source)

    def test_a_source_of_another_writer_or_outside_the_slot_is_refused(self):
        for source in (self.source(writer_run_id='R2'),
                       self.source(selected_at=stamp(SLOT_AT + timedelta(microseconds=1)),
                                   expires_at=stamp(SLOT_AT + timedelta(seconds=1))),
                       self.source(expires_at=SLOT)):
            with self.subTest(source=source):
                self.refused('account_entry_source_signal_window', entry_source=source)
                self.assertIsNone(self.state())

    def test_a_live_writer_takes_no_entry_source(self):
        self.permit.environment = 'LIVE'
        self.refused('account_entry_source_signal_window', entry_source=self.source())

    def test_a_retry_keeps_its_first_body_without_the_source(self):
        self.put('qf-1', 'REQUESTED')
        self.assertIs(self.dispatch(entry_source=self.source(writer_run_id='R2')), True)
        self.assertNotIn('entry_source', json.loads(self.state()[2]))


class LiveTarget(Dispatch):
    def setUp(self):
        super().setUp()
        self.permit.environment = 'LIVE'
        self.target = dict(action='OPEN', amount='0.2')
        self.plan = dict(side='long', live_target_order=self.target)
        self.control = dict(live_target_order=self.target)
        patcher = patch.object(client, 'read_fixed', side_effect=lambda *a: self.control)
        self.read = patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_target_is_checked_against_the_control_and_cursor_first(self):
        self.assertIs(self.dispatch(position_plan=self.plan), True)
        self.read.assert_called_once_with('/state/control/entry_gate.json', 7, 50_000)
        body = fake_expected('qf-1', SLOT, PAIR, position_plan=self.plan)
        self.permit._check_live_target_control.assert_called_once_with(body, self.target, self.control,
                                                                       now=self.now)
        self.permit._check_live_target_cursor.assert_called_once_with(self.c, self.target)

    def test_a_missing_control_waits_without_recording(self):
        self.read.side_effect = FileNotFoundError
        self.assertIs(self.dispatch(position_plan=self.plan), False)
        self.assertIsNone(self.state())

    def test_a_refused_target_records_nothing(self):
        self.permit._check_live_target_cursor.side_effect = Blocked('account_live_target_revision_changed')
        with self.assertRaises(Blocked):
            self.dispatch(position_plan=self.plan)
        self.assertIsNone(self.state())

    def test_a_consumed_target_request_never_reads_the_control(self):
        self.put('qf-1', 'ARMED', fake_expected('qf-1', SLOT, PAIR, position_plan=self.plan))
        self.refused(CONSUMED, position_plan=self.plan)
        self.read.assert_not_called()

    def test_a_target_retry_keeps_its_price_fee_and_plan_too(self):
        stored = fake_expected('qf-1', SLOT, PAIR, notional='20', position_plan=self.plan)
        self.put('qf-1', 'REQUESTED', stored)
        self.refused(FROZEN, notional='21', position_plan=self.plan)
        self.assertIs(self.dispatch(notional='20', position_plan=self.plan), True)


class PeerInput(Dispatch):
    def setUp(self):
        super().setUp()
        self.permit.cfg['account_policy'] = dict(schema_version=2)

    def plan(self, **peer):
        return dict(side='long', leverage='3', nr_peer_input=peer)

    def peers(self):
        return self.c.execute('SELECT * FROM account_native_peer_inputs').fetchall()

    def test_a_bounded_peer_observation_is_kept_with_its_body(self):
        peer = dict(analysis_json='a' * 4096, source='peer')
        self.assertIs(self.dispatch(position_plan=self.plan(**peer)), True)
        original = encoded(fake_expected('qf-1', SLOT, PAIR, position_plan=self.plan()))
        self.assertEqual(self.peers(), [('qf-1', hashlib.sha256(original.encode()).hexdigest(), encoded(peer))])

    def test_an_observation_of_exactly_one_message_is_kept(self):
        room = client.MAX_MESSAGE_BYTES - len(encoded(dict(analysis_json='a', note='')))
        peer = dict(analysis_json='a', note='n' * room)
        self.assertIs(self.dispatch(position_plan=self.plan(**peer)), True)
        self.assertEqual(len(self.peers()[0][2]), client.MAX_MESSAGE_BYTES)
        self.setUp()
        peer['note'] += 'n'
        self.assertIs(self.dispatch(position_plan=self.plan(**peer)), True)
        self.assertEqual(self.peers(), [])

    def test_an_observation_that_does_not_fit_is_dropped_but_the_request_stands(self):
        for peer in (dict(analysis_json='a' * 4097), dict(analysis_json='é' * 2049),
                     dict(analysis_json='a', note='n' * client.MAX_MESSAGE_BYTES),
                     dict(analysis_json='a', bad=float('nan')), dict(analysis_json=7), dict(other='x')):
            with self.subTest(peer=sorted(peer)):
                self.setUp()
                self.assertIs(self.dispatch(position_plan=self.plan(**peer)), True)
                self.assertEqual(self.peers(), [])
                self.assertEqual(self.state()[0], 'ARMED')

    def test_a_legacy_request_keeps_no_peer_observation(self):
        del self.permit.cfg['account_policy']
        self.assertIs(self.dispatch(position_plan=self.plan(analysis_json='a')), True)
        self.assertEqual(self.peers(), [])

    def test_a_retry_adds_no_second_observation(self):
        self.put('qf-1', 'REQUESTED', fake_expected('qf-1', SLOT, PAIR, position_plan=self.plan()))
        self.assertIs(self.dispatch(position_plan=self.plan(analysis_json='a')), True)
        self.assertEqual(self.peers(), [])


if __name__ == '__main__':
    unittest.main()
