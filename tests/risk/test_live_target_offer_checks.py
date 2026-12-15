"""Every clause of the Worker's check of a signed live net-target offer, and the
local request queue around it (cursor, consumed rows, signal expiry, pending bound,
permit binding and freshness). Protected fixture files in a throwaway directory;
no engine, account or order.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from executor.account_native_client import WorkerPermit, atomic, h
from executor.daily_probe_ctl import Blocked, stamp
from executor.position_policy import dynamic_policy

PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
CLIENT = 'qf-one-protected-target'
REVISION = 'b' * 64


class Fixture(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        path = root / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript('''
                CREATE TABLE signals(key TEXT PRIMARY KEY, at TEXT);
                CREATE TABLE order_bindings(pair TEXT, order_id TEXT, signal_at TEXT, kind TEXT, at TEXT);
                CREATE TABLE live_rule_cursor(run_id TEXT PRIMARY KEY, revision INTEGER, revision_sha256 TEXT);
            ''')
        self.control = root / 'entry_gate.json'
        self.guard = SimpleNamespace(db=path, state=root, control=self.control)
        self.now = NOW
        self.binding = dict(mode='LIVE', run_id='live-' + 'a' * 32, package_sha256='a' * 64,
                            pairs=[PAIR], strategy_class='FixedWriter', account_execution_role='ORIGINAL_STRATEGY',
                            expires_at=stamp(NOW + timedelta(minutes=5)))
        self.scope = dict(environment='LIVE', exchange='binance', account_id='FIXTURE_TARGETS',
                          run_id=self.binding['run_id'], package_sha256=self.binding['package_sha256'],
                          adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1', entry_mode='STRATEGY',
                          live_enabled=True, source_commit='c' * 40, signal_ttl_seconds=60,
                          account_policy=dynamic_policy())
        self.binding['account_gate_scope'] = self.scope
        self.worker = WorkerPermit(self.binding, self.guard, control_owner=os.getuid(), clock=lambda: self.now)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('INSERT INTO live_rule_cursor VALUES (?, ?, ?)', (self.binding['run_id'], 1, REVISION))

    def offer(self, action='ADD', ordertype='market', **overrides):
        adding = action == 'ADD'
        original = dict(id=7, pair=PAIR, open_date='2026-12-03T23:00:00+00:00', is_short=True,
                        entry_order_id='1034', strategy='FixedWriter', exchange='binance',
                        leverage='2') if adding else None
        value = dict(action=action, pair=PAIR, run_id=self.binding['run_id'],
                     writer_package_sha256=self.binding['package_sha256'], trade_id=7 if adding else None,
                     target_trade=original, side='sell' if adding else 'buy', order_type=ordertype,
                     reduce_only=False, position_quantity='-0.02' if adding else '0', in_flight_quantity='0',
                     target_quantity='-0.03' if adding else '0.01', amount='0.01', rate='1000', leverage='2',
                     limit_price='1000' if ordertype == 'limit' else None, client_order_id=CLIENT,
                     signal_at=stamp(NOW), valid_until=stamp(NOW + timedelta(seconds=12)),
                     revision_sha256=REVISION, decision_sha256='d' * 64)
        value.update(overrides)
        return value

    def control_for(self, target, at=None, **values):
        at = at or self.now
        value = dict(run_id=self.binding['run_id'], package_sha256=self.binding['package_sha256'],
                     observed_at=stamp(at), valid_until=stamp(at + timedelta(seconds=15)),
                     reconciliation='PASS', new_entries_allowed=True, live_rule_execution='SIGNED_NET_TARGET_V1',
                     live_rule_revision_sha256=REVISION, live_target_order=target)
        value.update(values)
        return value

    def publish(self, target, **values):
        atomic(self.control, self.control_for(target, **values), mode=0o444)

    def plans(self, target, side=None, ordertype=None, amount='0.01', price='1000'):
        position = dict(amount=amount, price=price, notional='10', margin='5', leverage='2',
                        side=side or ('short' if target and target['side'] == 'sell' else 'long'),
                        policy=self.scope['account_policy'])
        if target is not None:
            position['live_target_order'] = target
        order = dict(amount=amount, price=price, notional='10', fee_rate='0.001',
                     ordertype=ordertype or (target['order_type'] if target else 'market'))
        return order, position

    def body(self, target, **plan):
        order, position = self.plans(target, **plan)
        return self.worker.expected(CLIENT, target['signal_at'] if target else stamp(NOW), PAIR, notional='10',
                                    fee_rate='0.001', order_plan=order, position_plan=position)

    def check(self, target, body=None, control=None, now=None):
        self.worker._check_live_target_control(body or self.body(target), target,
                                              control or self.control_for(target), now=now or self.now)


class Writer(Fixture):
    def test_only_the_live_dynamic_original_strategy_writer_checks_offers(self):
        offer = self.offer()
        body = self.body(offer)
        self.check(offer, body)
        for change in (lambda w: setattr(w, 'environment', 'TEST'),
                       lambda w: setattr(w, 'cfg', {k: v for k, v in w.cfg.items() if k != 'account_policy'}),
                       lambda w: setattr(w, 'cfg', dict(w.cfg, entry_mode='DAILY')),
                       lambda w: setattr(w, 'binding', dict(w.binding, account_execution_role='SHADOW'))):
            saved = (self.worker.environment, self.worker.cfg, self.worker.binding)
            change(self.worker)
            with self.subTest(), self.assertRaisesRegex(Blocked, 'account_live_target_writer_required'):
                self.check(offer, body)
            self.worker.environment, self.worker.cfg, self.worker.binding = saved


class Control(Fixture):
    def test_control_must_be_open_current_and_signed_net(self):
        offer = self.offer()
        body = self.body(offer)
        for values in (dict(live_rule_execution='LEGACY'), dict(reconciliation='FAIL'),
                       dict(new_entries_allowed=1), dict(new_entries_allowed=None), dict(live_retirement={'a': 1}),
                       dict(live_retirement_hold=True), dict(live_retirement_error='x'),
                       dict(live_maintenance_sha256='e' * 64)):
            with self.subTest(values=values), self.assertRaisesRegex(Blocked, 'account_current_entry_control_closed'):
                self.check(offer, body, self.control_for(offer, **values))
        self.check(offer, body, self.control_for(offer, live_retirement=None, live_retirement_hold=False,
                                                 live_retirement_error='', live_maintenance_sha256={}))
        for values in (dict(run_id='live-' + 'c' * 32), dict(observed_at=stamp(NOW + timedelta(seconds=1)))):
            with self.subTest(values=values), self.assertRaisesRegex(Blocked, 'stale_or_unbound'):
                self.check(offer, body, self.control_for(offer, **values))


class Offer(Fixture):
    def test_offer_must_be_the_published_one_for_this_run_package_and_revision(self):
        offer = self.offer()
        body = self.body(offer)
        cases = [(dict(body, run_id='live-' + 'c' * 32), offer, None),
                 (body, offer, self.control_for(dict(offer, rate='999'))),
                 (body, offer, self.control_for(offer, live_rule_revision_sha256='e' * 64)),
                 (dict(body, package_sha256='e' * 64), offer, None),
                 (dict(body, client_order_id='qf-other'), offer, None),
                 (dict(body, pair='BTC/USDT:USDT'), offer, None),
                 (dict(body, signal_at=stamp(NOW + timedelta(seconds=1))), offer, None)]
        for field, value in (('run_id', 'live-' + 'c' * 32), ('writer_package_sha256', 'e' * 64),
                             ('decision_sha256', 'D' * 64),
                             ('decision_sha256', 'd' * 63), ('revision_sha256', None)):
            changed = dict(offer, **{field: value})
            control = self.control_for(changed, live_rule_revision_sha256=changed['revision_sha256'])
            cases.append((body, changed, control))
        for case_body, target, control in cases:
            with self.subTest(), self.assertRaisesRegex(Blocked, 'account_live_target_offer_changed'):
                self.check(target, case_body, control)

    def test_offer_window_is_signal_to_the_earliest_of_its_limits(self):
        offer = self.offer()
        body = self.body(offer)
        self.check(offer, body, now=NOW)
        self.check(offer, body, now=NOW + timedelta(seconds=11, microseconds=999999))
        for now in (NOW - timedelta(microseconds=1), NOW + timedelta(seconds=12)):
            with self.subTest(now=now), self.assertRaisesRegex(Blocked, 'account_live_target_offer_expired'):
                self.check(offer, body, self.control_for(offer, at=now), now=now)
        long = self.offer(valid_until=stamp(NOW + timedelta(minutes=10)))
        long_body = self.body(long)
        self.check(long, long_body, self.control_for(long, at=NOW + timedelta(seconds=59)),
                   now=NOW + timedelta(seconds=59))
        late = NOW + timedelta(seconds=60)
        with self.assertRaisesRegex(Blocked, 'account_live_target_offer_expired'):
            self.check(long, long_body, self.control_for(long, at=late), now=late)
        self.binding['expires_at'] = stamp(NOW + timedelta(seconds=5))
        self.worker.binding = dict(self.binding)
        with self.assertRaisesRegex(Blocked, 'account_live_target_offer_expired'):
            self.check(long, long_body, self.control_for(long, at=NOW + timedelta(seconds=5)),
                       now=NOW + timedelta(seconds=5))


class Order(Fixture):
    def refused(self, target, reason='account_live_target_order_invalid'):
        ordertype = target['order_type'] if target['order_type'] in ('market', 'limit') else 'market'
        body = self.body(self.offer(target['action'], ordertype))
        body = dict(body, position_plan=dict(body['position_plan'], live_target_order=target))
        with self.assertRaisesRegex(Blocked, reason):
            self.check(target, body)

    def test_action_side_type_and_quantities(self):
        for change in (dict(action='REDUCE'), dict(action='add'), dict(side='SELL'), dict(order_type='stop'),
                       dict(reduce_only=None), dict(reduce_only=0), dict(in_flight_quantity='0.001'),
                       dict(in_flight_quantity='-0.001'), dict(leverage='0.99'), dict(leverage='x'),
                       dict(target_quantity='-0.02'), dict(target_quantity='-0.01'),
                       dict(target_quantity='-0.025'), dict(limit_price='1000')):
            with self.subTest(change=change):
                self.refused(self.offer(**change))
        for change in (dict(amount='0', target_quantity='-0.02'), dict(rate='0'), dict(amount='-0.01'),
                       dict(rate='-1000')):
            with self.subTest(change=change):
                self.refused(self.offer(**change))
        with self.assertRaisesRegex(Blocked, 'nonfinite'):
            self.check(self.offer(amount='NaN'), self.body(self.offer()))

    def test_exact_gap_leverage_one_and_limit_at_rate_are_accepted(self):
        exact = self.offer(target_quantity='-0.03')
        self.check(exact)
        one = self.offer(leverage='1', target_trade=dict(self.offer()['target_trade'], leverage='1'))
        body = self.body(one)
        self.check(one, dict(body, leverage='1'))
        limit = self.offer('OPEN', 'limit')
        self.check(limit)

    def test_open_long_gap_must_be_positive(self):
        for change in (dict(target_quantity='0'), dict(target_quantity='-0.01'), dict(target_quantity='0.005')):
            with self.subTest(change=change):
                self.refused(self.offer('OPEN', **change))

    def test_limit_needs_the_rate_and_order_plan_must_match(self):
        self.refused(self.offer('OPEN', 'limit', limit_price='999'))
        self.refused(self.offer('OPEN', 'limit', limit_price=None))
        offer = self.offer()
        body = self.body(offer)
        for order in (dict(ordertype='limit'), dict(amount='0.02'), dict(price='999')):
            with self.subTest(order=order), self.assertRaisesRegex(Blocked, 'account_live_target_order_invalid'):
                self.check(offer, dict(body, order_plan=dict(body['order_plan'], **order)))
        for change in (dict(leverage='3'), dict(position_plan=dict(body['position_plan'], side='long'))):
            with self.subTest(change=list(change)), self.assertRaisesRegex(Blocked, 'account_live_target_order_invalid'):
                self.check(offer, dict(body, **change))
        missing = {k: v for k, v in offer.items() if k != 'in_flight_quantity'}
        with self.assertRaisesRegex(Blocked, 'account_live_target_order_invalid'):
            self.check(missing, dict(body, position_plan=dict(body['position_plan'], live_target_order=missing)))


class Original(Fixture):
    def test_open_has_no_holding_or_original_trade(self):
        base = self.offer('OPEN')
        body = self.body(base)
        for change in (dict(trade_id=7), dict(target_trade={'id': 7}), dict(position_quantity='-0.01',
                                                                            target_quantity='0')):
            target = dict(base, **change)
            with self.subTest(change=change), \
                    self.assertRaisesRegex(Blocked, 'account_live_target_original_trade_changed'):
                self.check(target, body)

    def test_add_binds_the_held_original_trade(self):
        base = self.offer()
        body = self.body(base)
        original = base['target_trade']
        cases = [dict(position_quantity='0.02', target_quantity='0.01'), dict(target_trade=None),
                 dict(trade_id='7'), dict(target_trade=dict(original, id='7')), dict(trade_id=8),
                 dict(trade_id=0, target_trade=dict(original, id=0)), dict(trade_id=-7, target_trade=dict(original, id=-7)),
                 dict(target_trade=dict(original, pair='BTC/USDT:USDT')),
                 dict(target_trade=dict(original, is_short=False)), dict(target_trade=dict(original, is_short=1)),
                 dict(target_trade=dict(original, leverage='3')), dict(target_trade=dict(original, entry_order_id='0')),
                 dict(target_trade=dict(original, entry_order_id='dry_run_1')),
                 dict(target_trade=dict(original, entry_order_id=1034)),
                 dict(position_quantity='0', target_quantity='-0.01')]
        for change in cases:
            target = dict(base, **change)
            with self.subTest(change=change), \
                    self.assertRaisesRegex(Blocked, 'account_live_target_original_trade_changed|order_invalid'):
                self.check(target, body)
        self.check(dict(base, position_quantity='0.02', target_quantity='0.03', side='buy',
                        target_trade=dict(original, is_short=False)),
                   dict(body, position_plan=dict(body['position_plan'], side='long')))


class Cursor(Fixture):
    def cursor(self, sql=None, args=()):
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            if sql:
                db.execute(sql, args)
            return lambda target: self.worker._check_live_target_cursor(db, target)

    def test_cursor_must_hold_the_offer_revision_for_this_run(self):
        offer = self.offer()
        with closing(sqlite3.connect(self.guard.db)) as db:
            self.worker._check_live_target_cursor(db, offer)
            for target in (dict(offer, revision_sha256='e' * 64),):
                with self.assertRaisesRegex(Blocked, 'account_live_target_rule_cursor_changed'):
                    self.worker._check_live_target_cursor(db, target)
            db.execute('UPDATE live_rule_cursor SET run_id=?', ('live-' + 'c' * 32,))
            with self.assertRaisesRegex(Blocked, 'account_live_target_rule_cursor_changed'):
                self.worker._check_live_target_cursor(db, offer)
            db.execute('DROP TABLE live_rule_cursor')
            with self.assertRaisesRegex(Blocked, 'account_live_target_rule_cursor_changed'):
                self.worker._check_live_target_cursor(db, offer)


class Queue(Fixture):
    def request(self, target, client=CLIENT, slot=None, **plan):
        order, position = self.plans(target, **plan)
        # As the caller does: a refusal's abort commits with the same transaction.
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            try:
                return self.worker.predispatch(db, client_id=client, slot=slot or stamp(NOW), pair=PAIR,
                                               notional='10', fee_rate='0.001', order_plan=order,
                                               position_plan=position)
            except Blocked as error:
                refused = error
        raise refused

    def rows(self):
        with closing(sqlite3.connect(self.guard.db)) as db:
            return db.execute('SELECT client_id,phase,reason FROM account_native_requests ORDER BY rowid').fetchall()

    def set_phase(self, phase, client=CLIENT):
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            db.execute('UPDATE account_native_requests SET phase=? WHERE client_id=?', (phase, client))

    def grant(self, client=CLIENT, **values):
        with closing(sqlite3.connect(self.guard.db)) as db:
            body = self.worker.row(db, client)['body']
        value = dict(schema_version=1, state='AUTHORIZED', scope=self.worker.scope, intent_sha256=h(body),
                     intent_id=client, run_id=body['run_id'], package_sha256=body['package_sha256'],
                     execution_version=body['execution_version'], observed_at=stamp(NOW),
                     valid_until=stamp(NOW + timedelta(seconds=15)), expires_at=stamp(NOW + timedelta(seconds=60)),
                     risk_day=NOW.date().isoformat())
        value.update(values)
        atomic(self.worker.permit, value, mode=0o444)

    def test_target_without_control_file_waits_and_writes_nothing(self):
        self.assertFalse(self.request(self.offer()))
        self.assertEqual(self.rows(), [])

    def test_consumed_target_and_ordinary_rows_are_not_retried(self):
        offer = self.offer()
        self.publish(offer)
        self.assertFalse(self.request(offer))
        self.assertFalse(self.request(offer))
        self.assertEqual(self.rows(), [(CLIENT, 'REQUESTED', 'WAIT_ROOT')])
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN', 'ORDER_RETURNED'):
            self.set_phase(phase)
            with self.subTest(phase=phase), self.assertRaisesRegex(Blocked, 'account_dispatch_already_consumed_no_retry'):
                self.request(offer)
        ordinary = 'qf-ordinary'
        self.assertFalse(self.request(None, client=ordinary))
        self.set_phase('ARMED', ordinary)
        with self.assertRaisesRegex(Blocked, 'account_dispatch_already_consumed_no_retry'):
            self.request(None, client=ordinary)

    def test_ordinary_signal_expires_at_its_ttl(self):
        self.now = NOW + timedelta(seconds=59)
        self.assertFalse(self.request(None, client='qf-in-time'))
        self.now = NOW + timedelta(seconds=60)
        with self.assertRaisesRegex(Blocked, 'account_signal_expired'):
            self.request(None, client='qf-late')
        self.assertEqual(self.rows()[-1][1:], ('ABORTED_BEFORE_CREATE', 'SIGNAL_EXPIRED_BEFORE_DISPATCH'))

    def test_only_the_first_waiting_request_and_no_busy_row_proceed(self):
        self.assertFalse(self.request(None, client='qf-first'))
        self.assertFalse(self.request(None, client='qf-second'))
        self.grant('qf-second')
        self.assertFalse(self.request(None, client='qf-second'))
        self.grant('qf-first')
        self.assertTrue(self.request(None, client='qf-first'))
        self.grant('qf-second')
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN'):
            self.set_phase(phase, 'qf-first')
            with self.subTest(phase=phase):
                self.assertFalse(self.request(None, client='qf-second'))
        self.set_phase('ORDER_RETURNED', 'qf-first')
        self.assertTrue(self.request(None, client='qf-second'))

    def test_a_published_target_with_a_permit_is_armed(self):
        offer = self.offer()
        self.publish(offer)
        self.assertFalse(self.request(offer))
        self.grant()
        self.assertTrue(self.request(offer))
        self.assertEqual(self.rows(), [(CLIENT, 'ARMED', 'ROOT_PERMIT_CONSUMED_BEFORE_DAILY_DISPATCH')])

    def test_peer_observation_is_kept_beside_the_request_within_its_bound(self):
        import hashlib, json
        def peer_rows(client, analysis):
            order, position = self.plans(None)
            position['nr_peer_input'] = dict(analysis_json=analysis, source='peer')
            with closing(sqlite3.connect(self.guard.db)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                self.worker.predispatch(db, client_id=client, slot=stamp(NOW), pair=PAIR, notional='10',
                                        fee_rate='0.001', order_plan=order, position_plan=position)
                body = db.execute('SELECT body FROM account_native_requests WHERE client_id=?', (client,)).fetchone()[0]
                self.assertNotIn('nr_peer_input', json.loads(body)['position_plan'])
                return body, db.execute('SELECT body_sha256,observation FROM account_native_peer_inputs '
                                        'WHERE client_id=?', (client,)).fetchall()
        body, rows = peer_rows('qf-peer-fits', 'x' * 4096)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(json.loads(rows[0][1])['analysis_json'], 'x' * 4096)
        for client, analysis in (('qf-peer-long', 'x' * 4097), ('qf-peer-bytes', '\u00e9' * 2049),
                                 ('qf-peer-type', ['x'])):
            with self.subTest(client=client):
                self.assertEqual(peer_rows(client, analysis)[1], [])

    def test_pending_requests_are_bounded(self):
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            for n, phase in zip(range(127), ['REQUESTED', 'ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN'] * 32):
                db.execute("INSERT INTO account_native_requests VALUES(?,?,?,NULL,'x')",
                           ('qf-p%d' % n, '{"pair":"P%d"}' % n, phase))
            db.execute("INSERT INTO account_native_requests VALUES('qf-done','{}','ORDER_RETURNED',NULL,'x')")
        self.assertFalse(self.request(None, client='qf-fits'))
        with self.assertRaisesRegex(Blocked, 'account_local_pending_bound'):
            self.request(None, client='qf-over')

    def test_permit_must_bind_this_intent_and_be_fresh(self):
        self.assertFalse(self.request(None))
        for values in (dict(schema_version=2), dict(schema_version='1'), dict(schema_version=True),
                       dict(scope='other'), dict(intent_sha256='e' * 64), dict(intent_id='qf-other'),
                       dict(run_id='live-' + 'c' * 32), dict(package_sha256='e' * 64),
                       dict(execution_version='d' * 40), dict(state='PENDING'),
                       dict(observed_at=stamp(NOW + timedelta(seconds=1))),
                       dict(observed_at=stamp(NOW - timedelta(seconds=16))),
                       dict(valid_until=stamp(NOW)), dict(valid_until=stamp(NOW + timedelta(seconds=16))),
                       dict(expires_at=stamp(NOW + timedelta(seconds=59))), dict(risk_day='2026-12-03')):
            self.grant(**values)
            with self.subTest(values=values):
                self.assertFalse(self.request(None))
                self.assertIn(self.rows()[0][2], ('account_permit_binding', 'account_wait_authorization',
                                                  'account_permit_stale_or_expired'))
                self.assertEqual(self.rows()[0][1], 'REQUESTED')
        self.grant(state='REJECTED', reason='ROOT_SAID_NO')
        with self.assertRaisesRegex(Blocked, 'account_rejected:ROOT_SAID_NO'):
            self.request(None)
        self.grant(observed_at=stamp(NOW - timedelta(seconds=14)), valid_until=stamp(NOW + timedelta(seconds=1)))
        self.assertTrue(self.request(None))


if __name__ == '__main__':
    unittest.main()
