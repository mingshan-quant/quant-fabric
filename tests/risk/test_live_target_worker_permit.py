"""Exercise the original Worker permit journal using protected fixture files."""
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


class LiveTargetWorkerPermit(unittest.TestCase):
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
                            expires_at=stamp(NOW+timedelta(minutes=5)))
        self.scope = dict(environment='LIVE', exchange='binance', account_id='FIXTURE_TARGETS',
                          run_id=self.binding['run_id'], package_sha256=self.binding['package_sha256'],
                          adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1', entry_mode='STRATEGY',
                          live_enabled=True, source_commit='c'*40, signal_ttl_seconds=60,
                          account_policy=dynamic_policy())
        self.binding['account_gate_scope'] = self.scope
        self.worker = self.reopen()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('INSERT INTO live_rule_cursor VALUES (?, ?, ?)', (self.binding['run_id'], 1, REVISION))

    def reopen(self):
        return WorkerPermit(self.binding, self.guard, control_owner=os.getuid(), clock=lambda:self.now)

    def offer(self, action='ADD', ordertype='market', **overrides):
        adding = action == 'ADD'
        original = dict(id=7, pair=PAIR, open_date='2026-12-03T23:00:00+00:00',
                        is_short=True, entry_order_id='1034', strategy='FixedWriter',
                        exchange='binance', leverage='2') if adding else None
        return dict(dict(action=action, pair=PAIR, run_id=self.binding['run_id'],
                         writer_package_sha256=self.binding['package_sha256'],
                         trade_id=7 if adding else None, target_trade=original,
                         side='sell' if adding else 'buy', order_type=ordertype, reduce_only=False,
                         position_quantity='-0.02' if adding else '0', in_flight_quantity='0',
                         target_quantity='-0.03' if adding else '0.01', amount='0.01',
                         rate='1000', leverage='2', limit_price='1000' if ordertype=='limit' else None,
                         client_order_id=CLIENT, signal_at=stamp(NOW),
                         valid_until=stamp(NOW+timedelta(seconds=12)),
                         revision_sha256=REVISION, decision_sha256='d'*64), **overrides)

    def publish(self, target, **values):
        atomic(self.control, dict(dict(
            run_id=self.binding['run_id'], package_sha256=self.binding['package_sha256'],
            observed_at=stamp(self.now), valid_until=stamp(self.now+timedelta(seconds=15)),
            reconciliation='PASS', new_entries_allowed=True,
            live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=REVISION, live_target_order=target,
        ), **values), mode=0o444)

    def request(self, target, *, side=None):
        position = dict(amount='0.01', price='1000', notional='10', margin='5', leverage='2',
                        side=side or ('short' if target and target['side']=='sell' else 'long'),
                        policy=self.scope['account_policy'])
        if target is not None:
            position['live_target_order'] = target
        plan = dict(amount='0.01', price='1000', notional='10', fee_rate='0.001',
                    ordertype=target['order_type'] if target else 'market')
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return self.worker.predispatch(db, client_id=CLIENT, slot=stamp(NOW), pair=PAIR,
                                           notional='10', fee_rate='0.001', order_plan=plan,
                                           position_plan=position)

    def row(self):
        with closing(sqlite3.connect(self.guard.db)) as db:
            return self.worker.row(db, CLIENT)

    def grant(self):
        body = self.row()['body']
        atomic(self.worker.permit, dict(schema_version=1, state='AUTHORIZED', scope=self.worker.scope,
            intent_sha256=h(body), intent_id=CLIENT, run_id=body['run_id'],
            package_sha256=body['package_sha256'], execution_version=body['execution_version'],
            observed_at=stamp(NOW), valid_until=stamp(NOW+timedelta(seconds=15)),
            expires_at=stamp(NOW+timedelta(seconds=60)), risk_day=NOW.date().isoformat()), mode=0o444)

    def arm(self, offer):
        self.publish(offer)
        self.assertFalse(self.request(offer))
        self.assertEqual(self.row()['phase'], 'REQUESTED')
        self.grant()
        self.assertTrue(self.request(offer))
        self.assertEqual(self.row()['phase'], 'ARMED')

    def native(self, offer):
        return dict(pair=PAIR, side=offer['side'], ordertype=offer['order_type'],
                    initial_order=offer['action']=='OPEN', reduceOnly=False,
                    amount=0.01, rate=1000.0, leverage=2.0)

    def trade(self, offer):
        return dict(offer['target_trade'], position_quantity=offer['position_quantity'])

    def test_add_recovers_same_original_worker_intent_without_another_create(self):
        offer = self.offer()
        self.publish(offer)
        self.assertFalse(self.request(offer))
        original = self.row()['body']
        self.grant()
        self.worker = self.reopen()
        self.assertTrue(self.request(offer))
        self.assertEqual(self.row()['body'], original)
        self.worker.before_create(CLIENT, self.native(offer), target_trade=self.trade(offer))
        self.worker.unknown(CLIENT)

        self.worker = self.reopen()
        with self.assertRaisesRegex(Blocked, 'already_consumed_no_retry'):
            self.request(offer)
        with self.assertRaisesRegex(Blocked, 'single_native_create_required'):
            self.worker.before_create(CLIENT, self.native(offer), target_trade=self.trade(offer))
        self.worker.returned(CLIENT, {'id':'1041'}, recovered=True)
        self.assertEqual((self.row()['body'], self.row()['phase'], self.row()['order_id']),
                         (original, 'ORDER_RETURNED', '1041'))

    def test_open_uses_the_exact_limit_and_has_no_original_trade(self):
        offer = self.offer('OPEN', 'limit')
        self.arm(offer)
        with self.assertRaisesRegex(Blocked, 'original_trade_changed'):
            self.worker.before_create(CLIENT, self.native(offer), target_trade={'id':7})
        self.worker.before_create(CLIENT, self.native(offer))
        self.assertEqual(self.row()['phase'], 'CREATE_ATTEMPTED')

    def test_offer_and_cursor_must_match_before_local_request(self):
        offer = self.offer()
        self.publish(dict(offer, rate='999'))
        with self.assertRaisesRegex(Blocked, 'live_target_offer_changed'):
            self.request(offer)
        self.assertIsNone(self.row())
        self.assertFalse(self.worker.request.exists())

        self.publish(offer)
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            db.execute('UPDATE live_rule_cursor SET revision_sha256=?', ('e'*64,))
        with self.assertRaisesRegex(Blocked, 'rule_cursor_changed'):
            self.request(offer)
        self.assertIsNone(self.row())

    def test_current_offer_and_writer_deadline_are_rechecked_at_create(self):
        offer = self.offer()
        self.binding['live_entry_admission'] = {'valid_until':stamp(NOW+timedelta(seconds=6))}
        self.worker = self.reopen()
        self.arm(offer)
        self.publish(dict(offer, decision_sha256='f'*64))
        with self.assertRaisesRegex(Blocked, 'live_target_offer_changed'):
            self.worker.before_create(CLIENT, self.native(offer), target_trade=self.trade(offer))
        self.now = NOW+timedelta(seconds=6)
        self.publish(offer)
        with self.assertRaisesRegex(Blocked, 'live_target_offer_expired'):
            self.worker.before_create(CLIENT, self.native(offer), target_trade=self.trade(offer))
        self.binding.pop('live_entry_admission')
        self.worker = self.reopen()
        self.now = NOW+timedelta(seconds=12)
        self.publish(offer)
        with self.assertRaisesRegex(Blocked, 'live_target_offer_expired'):
            self.worker.before_create(CLIENT, self.native(offer), target_trade=self.trade(offer))
        self.assertEqual(self.row()['phase'], 'ARMED')

    def test_fixed_writer_uses_current_signed_revision_after_its_initial_package_expires(self):
        from executor.freqtrade_bootstrap import EntryGuard

        offer = self.offer('OPEN', 'limit')
        self.binding['expires_at'] = stamp(NOW-timedelta(seconds=1))
        self.worker = self.reopen()
        guard = EntryGuard(self.binding,self.control,self.guard.state)
        guard.control_owner = self.worker.owner
        deadline = stamp(NOW+timedelta(seconds=8))
        risk = dict(equity='100',day_start_equity='100',peak_equity='100')
        self.publish(offer, live_rule_entry_until=deadline, **risk)
        self.assertFalse(guard.allow(now=self.now,target=offer)[0])
        with self.assertRaisesRegex(Blocked, 'live_target_offer_expired'):
            self.request(offer)
        marker = self.control.with_name('live_rule_net_activation.json')
        atomic(marker,dict(schema_version=1,run_id=self.binding['run_id'],
              package_sha256=self.binding['package_sha256'],source_commit=self.scope['source_commit']))
        self.assertFalse(guard.allow(now=self.now)[0])
        self.assertTrue(guard.allow(now=self.now,target=offer)[0])
        self.assertFalse(self.request(offer))
        self.grant()
        self.assertTrue(self.request(offer))
        self.now += timedelta(seconds=8)
        self.publish(offer, live_rule_entry_until=deadline, **risk)
        self.assertFalse(guard.allow(now=self.now,target=offer)[0])
        with self.assertRaisesRegex(Blocked, 'live_target_offer_expired'):
            self.worker.before_create(CLIENT,self.native(offer))
        self.assertEqual(self.row()['phase'],'ARMED')

    def test_add_refuses_native_field_or_original_trade_changes(self):
        offer = self.offer()
        self.arm(offer)
        order, original = self.native(offer), self.trade(offer)
        for key, value in (('initial_order', True), ('reduceOnly', True), ('side', 'buy'),
                           ('ordertype', 'limit'), ('amount', 0.009), ('rate', 999.0), ('leverage', 3.0)):
            with self.subTest(key=key), self.assertRaisesRegex(Blocked, 'final_order_changed'):
                self.worker.before_create(CLIENT, dict(order, **{key:value}), target_trade=original)
        for key, value in (('id', 17), ('entry_order_id', '1035'), ('position_quantity', '-0.019')):
            with self.subTest(key=key), self.assertRaisesRegex(Blocked, 'original_trade_changed'):
                self.worker.before_create(CLIENT, order, target_trade=dict(original, **{key:value}))
        with self.assertRaisesRegex(Blocked, 'original_trade_changed'):
            self.worker.before_create(CLIENT, order)
        self.assertEqual(self.row()['phase'], 'ARMED')

    def test_ordinary_entries_still_cannot_add_to_an_existing_trade(self):
        self.arm(None)
        order = self.native(self.offer('OPEN'))
        with self.assertRaisesRegex(Blocked, 'account_final_native_order_bound'):
            self.worker.before_create(CLIENT, dict(order, initial_order=False))
        self.assertEqual(self.row()['phase'], 'ARMED')
        self.worker.before_create(CLIENT, order)
        self.assertEqual(self.row()['phase'], 'CREATE_ATTEMPTED')


if __name__ == '__main__':
    unittest.main()
