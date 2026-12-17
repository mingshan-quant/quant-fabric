"""The worker makes its one original create only on a current permit for that exact request.

WorkerPermit.before_create moves an ARMED request with no order to
CREATE_ATTEMPTED only when the final order keeps the request's pair, side,
leverage and notional, the frozen order plan and the frozen position plan,
and a permit from Root is on file that names this exact request, is
authorized, was written in the last 15 seconds, is still valid and expires
with the signal.  A reduce-only order outside a live target is not this
worker's create.  abort and abort_after_original_proof close a request only
before its create.  Each case changes one input while every other input
stays valid.  Synthetic SQLite and files only; no key, network or order.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_native_client import MINI_PAPER_PROFILE, WorkerPermit, h  # noqa: E402
from executor.daily_probe_ctl import Blocked, encoded, stamp  # noqa: E402
from executor.position_policy import dynamic_policy  # noqa: E402

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
RUN, PACKAGE, VERSION = 'run-writer', 'a' * 64, 'c' * 40
PAIR = 'ETH/USDT:USDT'


class WorkerCreate(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        (base / 'state').mkdir()
        (base / 'control').mkdir()
        self.db = base / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executescript('CREATE TABLE signals(x); CREATE TABLE order_bindings(x);'
                            'CREATE TABLE daily_native_intents(request_id TEXT, state TEXT, original_order_id TEXT);')
        self.now = NOW
        self.binding = dict(run_id=RUN, package_sha256=PACKAGE, mode='DRYRUN',
                            expires_at=stamp(NOW + timedelta(minutes=5)),
                            account_gate_scope=dict(environment='TEST', run_id=RUN, package_sha256=PACKAGE,
                                exchange='binance', account_id='fixture', account_policy=dynamic_policy(),
                                signal_ttl_seconds=60, entry_mode='STRATEGY',
                                adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2'))
        guard = SimpleNamespace(db=self.db, state=base / 'state', control=base / 'control' / 'entry_control.json')
        self.worker = WorkerPermit(self.binding, guard, control_owner=os.getuid(), clock=lambda: self.now)
        self.body = dict(intent_id='qf-1', client_order_id='qf-1', run_id=RUN, package_sha256=PACKAGE,
                         execution_version=VERSION, signal_at=stamp(NOW), pair=PAIR, notional='12', leverage='2',
                         position_plan=dict(amount='0.006', leverage='2', notional='12', margin='6', side='long'),
                         order_plan=dict(ordertype='limit', amount='0.006', price='2000', notional='12'))

    def put(self, phase='ARMED', order_id=None, body=None):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT OR REPLACE INTO account_native_requests VALUES (?,?,?,?,?)',
                      ('qf-1', encoded(body or self.body), phase, order_id, 'FIXTURE'))

    def permit(self, **change):
        value = dict(schema_version=1, scope=self.worker.scope, intent_sha256=h(self.body), intent_id='qf-1',
                     run_id=RUN, package_sha256=PACKAGE, execution_version=VERSION, state='AUTHORIZED',
                     observed_at=stamp(self.now), valid_until=stamp(self.now + timedelta(seconds=15)),
                     expires_at=stamp(NOW + timedelta(seconds=60)), risk_day=self.now.date().isoformat())
        value.update(change)
        self.worker.permit.write_text(encoded({k: v for k, v in value.items() if v is not ...}))
        self.worker.permit.chmod(0o600)

    def row(self):
        with closing(sqlite3.connect(self.db)) as c:
            return self.worker.row(c, 'qf-1')

    def kwargs(self, **change):
        return dict(dict(pair=PAIR, side='buy', ordertype='limit', amount='0.006', rate='2000', leverage='2',
                         initial_order=True), **change)

    def create(self, target_trade=None, **change):
        return self.worker.before_create('qf-1', self.kwargs(**change), target_trade=target_trade)

    def refused(self, why, call, *args, **kwargs):
        before = self.row()
        with self.assertRaisesRegex(Blocked, why):
            call(*args, **kwargs)
        after = self.row()
        self.assertEqual(None if after is None else (after['phase'], after['reason']),
                         None if before is None else (before['phase'], before['reason']))

    def assertCreated(self):
        self.assertEqual((self.row()['phase'], self.row()['reason']), ('CREATE_ATTEMPTED', 'BEFORE_ORIGINAL_CREATE'))


class BeforeCreateTest(WorkerCreate):
    def setUp(self):
        super().setUp()
        self.put()
        self.permit()

    def test_armed_request_with_a_current_permit_attempts_its_create(self):
        self.create()
        self.assertCreated()

    def test_reduce_only_order_outside_a_live_target_is_left_alone(self):
        self.put(phase='CREATE_ATTEMPTED', order_id='dry_run_1')
        self.assertIsNone(self.create(reduceOnly=True))
        self.assertIsNone(self.worker.before_create('qf-none', self.kwargs(reduceOnly=True)))
        self.assertEqual(self.row()['reason'], 'FIXTURE')

    def test_create_needs_an_armed_request_without_an_order(self):
        self.refused('account_single_native_create_required', self.worker.before_create, 'qf-none', self.kwargs())
        for phase, order in (('REQUESTED', None), ('CREATE_ATTEMPTED', None), ('ARMED', 'dry_run_1')):
            with self.subTest(phase=phase, order=order):
                self.put(phase=phase, order_id=order)
                self.refused('account_single_native_create_required', self.create)

    def test_final_order_must_keep_the_requests_side_pair_leverage_and_notional(self):
        cases = {
            'a held trade': dict(target_trade={'id': 7}),
            'not an initial order': dict(initial_order=False),
            'selling': dict(side='sell'),
            'other pair': dict(pair='BTC/USDT:USDT'),
            'other leverage': dict(leverage='3'),
            'zero amount': dict(amount='0'),
            'above the notional': dict(rate='2000.01'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                trade = change.pop('target_trade', None)
                self.refused('account_final_native_order_bound', self.create, trade, **change)

    def test_order_up_to_the_notional_without_a_plan_attempts_its_create(self):
        body = dict(self.body)
        body.pop('order_plan')
        self.body = body
        self.put(body=body)
        self.permit()
        self.create(amount='0.004', rate='3000', initial_order=None)
        self.assertCreated()

    def test_final_order_must_keep_the_frozen_order_plan(self):
        cases = {
            'other type': dict(ordertype='market'),
            'other amount': dict(amount='0.005'),
            'other limit price': dict(rate='1999'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.refused('account_final_frozen_plan_changed', self.create, **change)

    def test_market_plan_bounds_the_order_by_its_notional(self):
        self.body['order_plan'] = dict(ordertype='market', amount='0.006', price='2000', notional='11.99')
        self.put()
        self.permit()
        self.refused('account_final_frozen_plan_changed', self.create, ordertype='market')
        self.body['order_plan']['notional'] = '12'
        self.put()
        self.permit()
        self.create(ordertype='market', rate='2000')
        self.assertCreated()

    def test_final_order_must_keep_the_frozen_position(self):
        cases = {
            'other position amount': dict(amount='0.005'),
            'other position leverage': dict(leverage='3'),
            'position notional below the order': dict(notional='11.99'),
            'position margin below the order': dict(margin='5.99'),
        }
        original = self.body
        for name, change in cases.items():
            with self.subTest(name):
                self.body = dict(original, position_plan=dict(original['position_plan'], **change))
                self.put()
                self.permit()
                self.refused('account_final_frozen_position_changed', self.create)


class LiveTargetCreateTest(WorkerCreate):
    """A live-target request creates exactly the target's order on its own trade.

    The target checks run before the permit is read, so a request that keeps
    the target reaches the permit check and is refused there for a permit
    naming another intent, while a request that changes the target never gets
    that far.
    """
    REVISION = 'e' * 64
    TRADE = dict(id=7, pair=PAIR, is_short=False, leverage='2', entry_order_id='9001')

    def setUp(self):
        super().setUp()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE live_rule_cursor(run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,'
                      ' revision_sha256 TEXT NOT NULL)')
            c.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (RUN, 3, self.REVISION))
        self.target('OPEN')

    def target(self, action, **change):
        value = dict(action=action, side='buy', order_type='limit', amount='0.006', rate='2000', leverage='2',
                     revision_sha256=self.REVISION, position_quantity='0' if action == 'OPEN' else '0.01',
                     target_trade=None if action == 'OPEN' else dict(self.TRADE))
        value.update(change)
        self.body = dict(self.body, position_plan=dict(self.body['position_plan'], live_target_order=value))
        self.put()
        self.permit(intent_id='qf-other')

    def reaches_permit(self, trade=None, **change):
        self.refused('account_permit_binding', self.create, trade, **change)

    def changed(self, why, trade=None, **change):
        self.refused(why, self.create, trade, **change)

    def test_open_target_order_reaches_the_permit_check(self):
        self.reaches_permit(reduceOnly=False)

    def test_open_target_must_be_the_initial_order_and_not_reduce_only(self):
        self.changed('account_live_target_final_order_changed')
        self.changed('account_live_target_final_order_changed', reduceOnly=False, initial_order=False)
        self.changed('account_live_target_final_order_changed', reduceOnly=True, initial_order=True)

    def test_order_must_keep_each_target_field(self):
        cases = {
            'other side': dict(side='sell'),
            'other type': dict(ordertype='market'),
            'other amount': dict(amount='0.005'),
            'other rate': dict(rate='1999'),
            'other leverage': dict(leverage='3'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.changed('account_live_target_final_order_changed', reduceOnly=False, **change)

    def test_open_target_takes_no_held_trade(self):
        self.changed('account_live_target_original_trade_changed', dict(self.TRADE, position_quantity='0'),
                     reduceOnly=False)

    def test_add_target_needs_its_own_trade_at_the_held_quantity(self):
        self.target('ADD')
        held = dict(self.TRADE, position_quantity='0.010')
        self.reaches_permit(held, reduceOnly=False, initial_order=False)
        self.changed('account_live_target_final_order_changed', held, reduceOnly=False, initial_order=True)
        cases = {
            'no trade': None,
            'not a dict': [held],
            'no held quantity': dict(self.TRADE),
            'other trade': dict(held, id=8),
            'extra field': dict(held, note='x'),
            'other held quantity': dict(held, position_quantity='0.011'),
        }
        for name, trade in cases.items():
            with self.subTest(name):
                self.changed('account_live_target_original_trade_changed', trade,
                             reduceOnly=False, initial_order=False)

    def test_target_needs_the_current_rule_revision(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE live_rule_cursor SET revision_sha256=?', ('f' * 64,))
        self.changed('account_live_target_rule_cursor_changed', reduceOnly=False)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('DELETE FROM live_rule_cursor')
        self.changed('account_live_target_rule_cursor_changed', reduceOnly=False)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('DROP TABLE live_rule_cursor')
        self.changed('account_live_target_rule_cursor_changed', reduceOnly=False)

    def test_reduce_only_order_for_a_live_target_is_not_left_alone(self):
        self.changed('account_live_target_final_order_changed', reduceOnly=True)
        self.put(phase='CREATE_ATTEMPTED')
        self.changed('account_single_native_create_required', reduceOnly=True)


class MiniPaperCreateTest(WorkerCreate):
    """A mini-paper worker creates only in the direction its position plan names."""

    def setUp(self):
        super().setUp()
        self.worker.retain_paper_permit = True
        self.worker.binding['execution_profile'] = {'scope': MINI_PAPER_PROFILE}

    def side(self, side):
        self.body = dict(self.body, position_plan=dict(self.body['position_plan'], side=side))
        self.put()
        self.permit(intent_id='qf-other')

    def test_order_in_the_plans_direction_reaches_the_permit_check(self):
        for plan, order in (('long', 'buy'), ('short', 'sell')):
            with self.subTest(plan):
                self.side(plan)
                self.refused('account_permit_binding', self.create, side=order)

    def test_order_against_or_without_a_direction_is_refused(self):
        for plan, order in (('long', 'sell'), ('short', 'buy'), ('flat', 'buy'), (None, 'buy')):
            with self.subTest(plan=plan, order=order):
                self.side(plan)
                self.refused('account_paper_order_direction_binding', self.create, side=order)
        body = dict(self.body)
        body.pop('position_plan')
        self.body = body
        self.put()
        self.refused('account_paper_order_direction_binding', self.create)


class PermitTest(WorkerCreate):
    def setUp(self):
        super().setUp()
        self.put()

    def test_permit_must_name_this_request(self):
        cases = {
            'schema as text': dict(schema_version='1'),
            'schema as true': dict(schema_version=True),
            'other schema': dict(schema_version=2),
            'other scope': dict(scope='other'),
            'other request body': dict(intent_sha256='f' * 64),
            'other intent': dict(intent_id='qf-2'),
            'other run': dict(run_id='run-other'),
            'other package': dict(package_sha256='f' * 64),
            'other version': dict(execution_version='d' * 40),
            'schema missing': dict(schema_version=...),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.put()
                self.permit(**change)
                self.refused('account_permit_binding', self.create)

    def test_permit_must_carry_the_requests_commission_quote(self):
        self.permit(commission_quote={'pair': PAIR})
        self.refused('account_permit_commission_quote', self.create)

    def test_permit_must_be_authorized(self):
        self.permit(state='REJECTED', reason='RISK')
        self.refused('account_rejected:RISK', self.create)
        self.permit(state='REJECTED')
        self.refused('account_rejected:UNKNOWN', self.create)
        self.permit(state='PENDING')
        self.refused('account_wait_authorization', self.create)

    def test_permit_is_not_used_once_the_writer_has_expired(self):
        self.permit()
        self.now = NOW + timedelta(minutes=5)
        self.permit(observed_at=stamp(self.now), valid_until=stamp(self.now + timedelta(seconds=15)),
                    risk_day=self.now.date().isoformat())
        self.refused('account_original_writer_expired', self.create)

    def test_permit_may_be_written_up_to_14_seconds_ago_and_valid_beyond_now(self):
        at = self.now - timedelta(seconds=14)
        self.permit(observed_at=stamp(at), valid_until=stamp(at + timedelta(seconds=15)))
        self.create()
        self.assertCreated()

    def test_permit_that_is_stale_or_outlives_its_window_is_refused(self):
        cases = {
            'written 16 seconds ago': dict(observed_at=stamp(self.now - timedelta(seconds=16))),
            'written in the future': dict(observed_at=stamp(self.now + timedelta(seconds=1))),
            'valid only until now': dict(valid_until=stamp(self.now)),
            'valid longer than 15 seconds': dict(valid_until=stamp(self.now + timedelta(seconds=16))),
            'other signal expiry': dict(expires_at=stamp(NOW + timedelta(seconds=61))),
            'other risk day': dict(risk_day='2026-12-14'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.permit(**change)
                self.refused('account_permit_stale_or_expired', self.create)

    def test_permit_is_not_used_once_the_signal_has_expired(self):
        self.now = NOW + timedelta(seconds=60)
        self.permit()
        self.refused('account_permit_stale_or_expired', self.create)
        self.now = NOW + timedelta(seconds=59)
        self.permit()
        self.create()
        self.assertCreated()


class AbortTest(WorkerCreate):
    def abort(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            return self.worker.abort(c, 'qf-1', 'FIXTURE_ABORT')

    def test_abort_closes_a_request_before_its_create(self):
        for phase in ('REQUESTED', 'ARMED'):
            with self.subTest(phase=phase):
                self.put(phase=phase)
                self.assertTrue(self.abort())
                self.assertEqual((self.row()['phase'], self.row()['reason']),
                                 ('ABORTED_BEFORE_CREATE', 'FIXTURE_ABORT'))
                self.assertTrue(self.abort())

    def test_abort_leaves_a_created_or_ordered_request(self):
        self.assertFalse(self.abort())
        for phase, order in (('CREATE_ATTEMPTED', None), ('ARMED', 'dry_run_1'), ('UNKNOWN', None)):
            with self.subTest(phase=phase, order=order):
                self.put(phase=phase, order_id=order)
                self.assertFalse(self.abort())
                self.assertEqual(self.row()['phase'], phase)

    def original(self, state, order):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('DELETE FROM daily_native_intents')
            c.execute('INSERT INTO daily_native_intents VALUES (?,?,?)', ('qf-1', state, order))

    def test_abort_after_proof_needs_no_original_or_a_no_create_one(self):
        self.put()
        self.assertTrue(self.worker.abort_after_original_proof('qf-1'))
        self.assertEqual(self.row()['reason'], 'ORIGINAL_DAILY_NO_CREATE_PROOF')
        self.put()
        self.original('NO_CREATE', None)
        self.assertTrue(self.worker.abort_after_original_proof('qf-1'))

    def test_abort_after_proof_is_refused_for_a_created_original(self):
        self.put()
        for state, order in (('NO_CREATE', 'dry_run_1'), ('CREATED', None), ('SUBMITTED', 'dry_run_1')):
            with self.subTest(state=state, order=order):
                self.original(state, order)
                self.refused('account_original_no_create_required', self.worker.abort_after_original_proof, 'qf-1')
                self.assertEqual(self.row()['phase'], 'ARMED')


del WorkerCreate


if __name__ == '__main__':
    unittest.main()
