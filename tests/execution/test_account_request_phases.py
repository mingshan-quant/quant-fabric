"""The account request ledger moves each native request through its phases.

A request that never reached the exchange may be aborted before create,
and only while the original daily intent proves no create. The single
create attempt needs an armed request with no order, the run's pair and
leverage, a positive notional inside the plan, the frozen order and
position plans and, for a live signed-net target, exactly the offered
order. Only then is the permit consumed and the phase moved; any refusal
leaves the ledger untouched. A returned order binds once, an unknown
create stays unknown, and a live no-order rejection needs a terminal
proof. Synthetic values only; no exchange, key or order.
"""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded

PAIR = 'ETH/USDT:USDT'
SINGLE = 'account_single_native_create_required'
BOUND = 'account_final_native_order_bound'
PLAN = 'account_final_frozen_plan_changed'
POSITION = 'account_final_frozen_position_changed'
DIRECTION = 'account_paper_order_direction_binding'
CHANGED = 'account_live_target_final_order_changed'
TRADE = 'account_live_target_original_trade_changed'


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,'
                      'phase TEXT NOT NULL,order_id TEXT UNIQUE,reason TEXT NOT NULL)')
            c.execute('CREATE TABLE daily_native_intents(request_id TEXT,state TEXT,original_order_id TEXT)')
            c.execute('CREATE TABLE live_wire_no_orders_v1(client_id TEXT PRIMARY KEY,proof TEXT)')
            c.execute('CREATE TABLE account_native_paper_permits(client_id TEXT PRIMARY KEY,'
                      'permit_sha256 TEXT NOT NULL,permit_body BLOB NOT NULL,consumed_at TEXT NOT NULL)')
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.environment = 'TEST'
        permit.binding = dict(mode='TEST')
        permit.cfg = dict()
        permit.retain_paper_permit = False
        permit.db = self.db
        permit._permit = MagicMock(return_value=(b'{"permit":1}', '2026-12-01T00:00:00Z'))
        permit._check_live_target_cursor = MagicMock()
        self.permit = permit
        self.body = dict(pair=PAIR, leverage='5', notional='100', position_plan=dict(side='long'))

    def live(self):
        self.permit.environment = 'LIVE'
        self.permit.binding = dict(mode='LIVE')

    def put(self, phase, order_id=None, client='C1', body=None, reason='SEEDED'):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_requests VALUES(?,?,?,?,?)',
                      (client, json.dumps(self.body if body is None else body), phase, order_id, reason))

    def state(self, client='C1'):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute('SELECT phase,order_id,reason FROM account_native_requests WHERE client_id=?',
                             (client,)).fetchone()

    def refused(self, why, call, *args, **kwargs):
        before = self.state()
        with self.assertRaises(Blocked) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), why)
        self.assertEqual(self.state(), before)


class Abort(Ledger):
    def original(self, state, order_id=None):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO daily_native_intents VALUES(?,?,?)', ('C1', state, order_id))

    def test_a_requested_or_armed_request_without_an_order_is_aborted_before_create(self):
        for phase in ('REQUESTED', 'ARMED'):
            with self.subTest(phase=phase):
                self.setUp()
                self.put(phase)
                self.assertIs(self.permit.abort_after_original_proof('C1'), True)
                self.assertEqual(self.state(), ('ABORTED_BEFORE_CREATE', None, 'ORIGINAL_DAILY_NO_CREATE_PROOF'))

    def test_a_request_holding_an_order_or_past_create_is_not_aborted(self):
        for phase, order_id in (('ARMED', 'dry_run_1'), ('REQUESTED', 'dry_run_1'),
                                ('CREATE_ATTEMPTED', None), ('ORDER_RETURNED', 'dry_run_1'), ('UNKNOWN', None)):
            with self.subTest(phase=phase, order_id=order_id):
                self.setUp()
                self.put(phase, order_id)
                self.assertIs(self.permit.abort_after_original_proof('C1'), False)
                self.assertEqual(self.state(), (phase, order_id, 'SEEDED'))

    def test_an_already_aborted_request_reports_aborted_and_keeps_its_reason(self):
        self.put('ABORTED_BEFORE_CREATE', reason='EARLIER')
        self.assertIs(self.permit.abort_after_original_proof('C1'), True)
        self.assertEqual(self.state(), ('ABORTED_BEFORE_CREATE', None, 'EARLIER'))

    def test_a_missing_request_is_not_aborted(self):
        self.assertIs(self.permit.abort_after_original_proof('C1'), False)

    def test_the_original_intent_must_prove_no_create(self):
        for state, order_id, ok in (('NO_CREATE', None, True), ('NO_CREATE', 'dry_run_1', False),
                                    ('DISPATCHED', None, False), ('ORDER_RETURNED', 'dry_run_1', False)):
            with self.subTest(state=state, order_id=order_id):
                self.setUp()
                self.put('ARMED')
                self.original(state, order_id)
                if ok:
                    self.assertIs(self.permit.abort_after_original_proof('C1'), True)
                else:
                    self.refused('account_original_no_create_required', self.permit.abort_after_original_proof, 'C1')


class Returned(Ledger):
    def test_a_create_attempt_binds_the_returned_order_once(self):
        self.put('CREATE_ATTEMPTED')
        self.permit.returned('C1', dict(id='dry_run_7'))
        self.assertEqual(self.state(), ('ORDER_RETURNED', 'dry_run_7', 'AWAIT_ROOT_RECONCILIATION'))
        self.permit.returned('C1', dict(id='dry_run_7'))
        self.assertEqual(self.state(), ('ORDER_RETURNED', 'dry_run_7', 'AWAIT_ROOT_RECONCILIATION'))
        self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='dry_run_8'))

    def test_a_create_attempt_already_naming_the_order_takes_only_that_order(self):
        self.put('CREATE_ATTEMPTED', 'dry_run_7')
        self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='dry_run_8'))
        self.permit.returned('C1', dict(id='dry_run_7'))
        self.assertEqual(self.state(), ('ORDER_RETURNED', 'dry_run_7', 'AWAIT_ROOT_RECONCILIATION'))

    def test_only_a_create_attempt_takes_a_returned_order(self):
        for phase in ('REQUESTED', 'ARMED', 'UNKNOWN', 'REJECTED_NO_ORDER', 'ABORTED_BEFORE_CREATE'):
            with self.subTest(phase=phase):
                self.setUp()
                self.put(phase)
                self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='dry_run_7'))
        self.setUp()
        self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='dry_run_7'))

    def test_a_recovered_live_order_may_bind_an_unknown_create(self):
        self.live()
        self.put('UNKNOWN')
        self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='42'))
        self.permit.returned('C1', dict(id='42'), recovered=True)
        self.assertEqual(self.state(), ('ORDER_RETURNED', '42', 'AWAIT_ROOT_RECONCILIATION'))

    def test_a_recovered_test_order_never_binds_an_unknown_create(self):
        self.put('UNKNOWN')
        self.refused('account_order_return_binding', self.permit.returned, 'C1', dict(id='dry_run_7'),
                     recovered=True)

    def test_the_order_id_must_fit_the_environment_and_length(self):
        self.put('CREATE_ATTEMPTED')
        for oid in ('42', 'dry_run_' + 'x' * 121, 7):
            with self.subTest(oid=oid):
                self.refused('account_original_order_environment_required', self.permit.returned, 'C1',
                             dict(id=oid))
        self.permit.returned('C1', dict(id='dry_run_' + 'x' * 120))
        self.assertEqual(self.state()[1], 'dry_run_' + 'x' * 120)

    def test_a_live_order_id_must_be_a_live_number(self):
        self.live()
        self.put('CREATE_ATTEMPTED')
        self.refused('account_original_order_environment_required', self.permit.returned, 'C1',
                     dict(id='dry_run_7'))
        self.permit.returned('C1', dict(id=42))
        self.assertEqual(self.state()[1], '42')


class UnknownAndRejected(Ledger):
    def proof(self, value):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO live_wire_no_orders_v1 VALUES(?,?)', ('C1', json.dumps(value)))

    def test_only_a_create_attempt_becomes_unknown(self):
        for phase, after in (('CREATE_ATTEMPTED', 'UNKNOWN'), ('ARMED', 'ARMED'), ('ORDER_RETURNED', 'ORDER_RETURNED')):
            with self.subTest(phase=phase):
                self.setUp()
                self.put(phase)
                self.permit.unknown('C1')
                self.assertEqual(self.state()[0], after)
        self.assertEqual(self.state()[2], 'SEEDED')
        self.setUp()
        self.put('CREATE_ATTEMPTED')
        self.permit.unknown('C1')
        self.assertEqual(self.state(), ('UNKNOWN', None, 'ORIGINAL_ORDER_UNKNOWN_NO_RESUBMIT'))

    def test_a_no_order_rejection_is_live_only(self):
        self.put('CREATE_ATTEMPTED')
        self.proof(dict(terminal=True))
        self.refused('live_no_order_scope', self.permit.rejected, 'C1')

    def test_a_no_order_rejection_needs_a_terminal_proof(self):
        self.live()
        self.put('CREATE_ATTEMPTED')
        self.refused('live_no_order_proof_missing', self.permit.rejected, 'C1')
        for value in (dict(terminal=False), dict(terminal='true'), dict(terminal=1), dict()):
            with self.subTest(value=value):
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute('DELETE FROM live_wire_no_orders_v1')
                self.proof(value)
                self.refused('live_no_order_proof_missing', self.permit.rejected, 'C1')

    def test_a_no_order_rejection_takes_only_an_orderless_attempt(self):
        for phase, order_id, ok in (('CREATE_ATTEMPTED', None, True), ('UNKNOWN', None, True),
                                    ('REJECTED_NO_ORDER', None, True), ('ARMED', None, False),
                                    ('ORDER_RETURNED', '42', False), ('UNKNOWN', '42', False)):
            with self.subTest(phase=phase, order_id=order_id):
                self.setUp()
                self.live()
                self.put(phase, order_id)
                self.proof(dict(terminal=True))
                if ok:
                    self.permit.rejected('C1')
                    self.assertEqual(self.state(), ('REJECTED_NO_ORDER', None,
                                                    'WAIT_ROOT_INDEPENDENT_NO_ORDER_RECONCILIATION'))
                else:
                    self.refused('live_no_order_phase', self.permit.rejected, 'C1')
        self.setUp()
        self.live()
        self.proof(dict(terminal=True))
        self.refused('live_no_order_phase', self.permit.rejected, 'C1')


class BeforeCreate(Ledger):
    def kwargs(self, **change):
        value = dict(pair=PAIR, side='buy', ordertype='market', amount='0.2', rate='100', leverage='5',
                     reduceOnly=False)
        value.update(change)
        return value

    def attempt(self, kwargs, target_trade=None):
        self.permit.before_create('C1', kwargs, target_trade=target_trade)
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', None, 'BEFORE_ORIGINAL_CREATE'))

    def blocked(self, why, kwargs, target_trade=None):
        self.permit._permit.reset_mock()
        self.refused(why, self.permit.before_create, 'C1', kwargs, target_trade=target_trade)
        self.permit._permit.assert_not_called()

    def test_an_armed_request_consumes_its_permit_and_records_the_attempt(self):
        self.put('ARMED')
        self.attempt(self.kwargs())
        self.permit._permit.assert_called_once_with(self.body)

    def test_a_refused_permit_leaves_the_request_armed(self):
        self.put('ARMED')
        self.permit._permit.side_effect = Blocked('account_wait_authorization')
        self.refused('account_wait_authorization', self.permit.before_create, 'C1', self.kwargs())

    def test_a_plain_reduce_only_order_needs_no_account_request(self):
        self.permit.before_create('C1', self.kwargs(reduceOnly=True))
        self.put('REQUESTED')
        self.permit.before_create('C1', self.kwargs(reduceOnly=True))
        self.assertEqual(self.state(), ('REQUESTED', None, 'SEEDED'))
        self.permit._permit.assert_not_called()

    def test_a_reduce_only_order_on_a_trade_still_needs_an_armed_request(self):
        self.put('REQUESTED')
        self.blocked(SINGLE, self.kwargs(reduceOnly=True), target_trade=dict(id=1))

    def test_only_an_armed_request_without_an_order_creates(self):
        for phase, order_id in (('REQUESTED', None), ('ARMED', 'dry_run_1'), ('CREATE_ATTEMPTED', None),
                                ('ABORTED_BEFORE_CREATE', None)):
            with self.subTest(phase=phase, order_id=order_id):
                self.setUp()
                self.put(phase, order_id)
                self.blocked(SINGLE, self.kwargs())
        self.setUp()
        self.blocked(SINGLE, self.kwargs())

    def test_an_untargeted_create_is_an_initial_order_on_no_trade(self):
        self.put('ARMED')
        self.blocked(BOUND, self.kwargs(), target_trade=dict(id=1))
        self.blocked(BOUND, self.kwargs(initial_order=False))
        self.attempt(self.kwargs(initial_order=True))

    def test_a_test_writer_only_buys_and_a_live_writer_buys_or_sells(self):
        self.put('ARMED')
        for side in ('sell', None, 'BUY'):
            with self.subTest(side=side):
                self.blocked(BOUND, self.kwargs(side=side))
        self.live()
        for side in (None, 'hold'):
            with self.subTest(live_side=side):
                self.blocked(BOUND, self.kwargs(side=side))
        self.attempt(self.kwargs(side='sell'))

    def test_the_order_keeps_the_request_pair_leverage_and_notional(self):
        self.put('ARMED')
        for change in (dict(pair='BTC/USDT:USDT'), dict(leverage='4'), dict(amount='1.01'),
                       dict(amount='0'), dict(amount='-0.2'), dict(rate='0')):
            with self.subTest(change=change):
                self.blocked(BOUND, self.kwargs(**change))
        self.attempt(self.kwargs(amount='1', leverage='5.0'))

    def test_a_limit_plan_freezes_type_amount_and_price(self):
        self.body['order_plan'] = dict(ordertype='limit', amount='0.2', price='100', notional='20')
        self.put('ARMED')
        for change in (dict(ordertype='market'), dict(amount='0.3'), dict(rate='99')):
            with self.subTest(change=change):
                self.blocked(PLAN, self.kwargs(**dict(dict(ordertype='limit'), **change)))
        self.attempt(self.kwargs(ordertype='limit', amount='0.20', rate='100.0'))

    def test_a_market_plan_freezes_type_amount_and_its_notional(self):
        self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='20')
        self.put('ARMED')
        for change in (dict(ordertype='limit'), dict(amount='0.3'), dict(rate='100.01')):
            with self.subTest(change=change):
                self.blocked(PLAN, self.kwargs(**change))
        self.attempt(self.kwargs(rate='100'))

    def test_a_dynamic_request_keeps_its_position_amount_leverage_notional_and_margin(self):
        sized = dict(side='long', amount='0.2', leverage='5', notional='20', margin='4')
        for change in (dict(amount='0.3'), dict(amount='0.1'), dict(leverage='4'), dict(leverage='6'),
                       dict(notional='19.99')):
            with self.subTest(change=change):
                self.setUp()
                self.permit.cfg = dict(account_policy=dict(schema_version=2))
                self.body['position_plan'] = dict(sized, **change)
                self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='30')
                self.put('ARMED')
                self.blocked(POSITION, self.kwargs())
        self.setUp()
        self.permit.cfg = dict(account_policy=dict(schema_version=2))
        self.body['position_plan'] = dict(sized, amount='0.20', leverage='5.0', notional='20.0')
        self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='30')
        self.put('ARMED')
        self.attempt(self.kwargs())

    def test_a_dynamic_request_holds_the_order_inside_its_margin(self):
        self.permit.cfg = dict(account_policy=dict(schema_version=2))
        self.body['position_plan'] = dict(side='long', amount='0.2', leverage='5', notional='20', margin='3.99')
        self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='30')
        self.put('ARMED')
        self.blocked(POSITION, self.kwargs())
        self.setUp()
        self.permit.cfg = dict(account_policy=dict(schema_version=2))
        self.body['position_plan'] = dict(side='long', amount='0.2', leverage='5', notional='20', margin='4')
        self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='30')
        self.put('ARMED')
        self.attempt(self.kwargs())

    def test_a_legacy_request_ignores_the_position_plan_sizes(self):
        self.body['position_plan'] = dict(side='long', amount='9', leverage='1', notional='1', margin='1')
        self.body['order_plan'] = dict(ordertype='market', amount='0.2', price='100', notional='30')
        self.put('ARMED')
        self.attempt(self.kwargs())

    def test_a_paper_writer_trades_the_position_side_and_keeps_the_checked_permit(self):
        self.permit.retain_paper_permit = True
        for plan_side, side in (('long', 'buy'), ('short', 'sell')):
            with self.subTest(plan_side=plan_side):
                self.setUp()
                self.permit.retain_paper_permit = True
                self.body['position_plan'] = dict(side=plan_side)
                self.put('ARMED')
                other = 'sell' if side == 'buy' else 'buy'
                self.blocked(DIRECTION, self.kwargs(side=other))
                self.attempt(self.kwargs(side=side))
                self.permit._permit.assert_called_once_with(self.body, retain_original=True)
                with closing(sqlite3.connect(self.db)) as c:
                    row = c.execute('SELECT * FROM account_native_paper_permits').fetchone()
                raw = b'{"permit":1}'
                self.assertEqual(row, ('C1', hashlib.sha256(raw).hexdigest(), raw, '2026-12-01T00:00:00Z'))

    def test_a_paper_writer_needs_a_known_position_side(self):
        for plan in (dict(side='flat'), dict(), 'long', None):
            with self.subTest(plan=plan):
                self.setUp()
                self.permit.retain_paper_permit = True
                self.body['position_plan'] = plan
                self.put('ARMED')
                self.blocked(DIRECTION, self.kwargs(side='buy'))
                with closing(sqlite3.connect(self.db)) as c:
                    self.assertIsNone(c.execute('SELECT * FROM account_native_paper_permits').fetchone())


class LiveTarget(Ledger):
    def setUp(self):
        super().setUp()
        self.live()
        self.target = dict(action='OPEN', side='buy', order_type='market', amount='0.2', rate='100',
                           leverage='5', position_quantity='0', target_trade=None)
        self.body['position_plan'] = dict(side='long', live_target_order=self.target)

    def kwargs(self, **change):
        value = dict(pair=PAIR, side='buy', ordertype='market', amount='0.2', rate='100', leverage='5',
                     reduceOnly=False, initial_order=True)
        value.update(change)
        return value

    def adding(self):
        self.target.update(action='ADD', position_quantity='0.1',
                           target_trade=dict(id=7, pair=PAIR, is_short=False))

    def blocked(self, why, kwargs, target_trade=None):
        self.permit._permit.reset_mock()
        self.refused(why, self.permit.before_create, 'C1', kwargs, target_trade=target_trade)
        self.permit._permit.assert_not_called()

    def test_an_open_target_creates_exactly_the_offered_initial_order(self):
        self.put('ARMED')
        for change in (dict(initial_order=False), dict(initial_order=None), dict(reduceOnly=True),
                       dict(reduceOnly=None), dict(side='sell'), dict(ordertype='limit'), dict(amount='0.21'),
                       dict(rate='101'), dict(leverage='4')):
            with self.subTest(change=change):
                self.blocked(CHANGED, self.kwargs(**change))
        self.blocked(TRADE, self.kwargs(), target_trade=dict(id=7))
        self.permit._check_live_target_cursor.reset_mock()
        self.permit.before_create('C1', self.kwargs(amount='0.20', rate='100.0'))
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', None, 'BEFORE_ORIGINAL_CREATE'))
        self.permit._check_live_target_cursor.assert_called_once()
        self.assertEqual(self.permit._check_live_target_cursor.call_args.args[1], self.target)

    def test_a_reduce_only_order_with_a_target_is_still_checked(self):
        self.put('ARMED')
        self.blocked(CHANGED, self.kwargs(reduceOnly=True))

    def test_a_stale_rule_cursor_stops_the_target(self):
        self.put('ARMED')
        self.permit._check_live_target_cursor.side_effect = Blocked('account_live_target_revision_changed')
        self.blocked('account_live_target_revision_changed', self.kwargs())

    def test_an_add_target_names_the_held_trade_and_its_quantity(self):
        self.adding()
        self.put('ARMED')
        held = dict(id=7, pair=PAIR, is_short=False, position_quantity='0.1')
        self.blocked(CHANGED, self.kwargs(), target_trade=held)
        for trade in (None, [held], dict(id=7, pair=PAIR, is_short=False), dict(held, position_quantity='0.2'),
                      dict(held, id=8), dict(held, extra=1)):
            with self.subTest(trade=trade):
                self.blocked(TRADE, self.kwargs(initial_order=False), target_trade=trade)
        self.permit.before_create('C1', self.kwargs(initial_order=False),
                                  target_trade=dict(held, position_quantity='0.10'))
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', None, 'BEFORE_ORIGINAL_CREATE'))

    def test_a_target_order_still_keeps_the_request_bounds(self):
        self.put('ARMED')
        self.body['notional'] = '19.99'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE account_native_requests SET body=?', (json.dumps(self.body),))
        self.blocked(BOUND, self.kwargs())


if __name__ == '__main__':
    unittest.main()
