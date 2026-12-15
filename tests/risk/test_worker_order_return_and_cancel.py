"""The worker's request ledger records an order, a no-order and a cancel only for its own request.

WorkerPermit.returned records one venue order id of this environment's form
and at most 128 characters on a request whose create was attempted (or, in
live recovery, is unknown) and never changes it; unknown marks only an
attempted create; rejected marks a live request that holds no order only
when a terminal no-order proof is on file; and cancel_return writes one
durable cancel receipt only for an untouched open order of this run and
package that came back cancelled, keeping the first receipt on replay.
Each case changes one input while every other input stays valid.
Synthetic SQLite only; no key, network or order.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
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


class WorkerLedger(unittest.TestCase):
    environment = 'TEST'

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        (base / 'state').mkdir()
        (base / 'control').mkdir()
        self.db = base / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executescript('CREATE TABLE signals(x); CREATE TABLE order_bindings(x);'
                            'CREATE TABLE live_wire_no_orders_v1(client_id TEXT PRIMARY KEY, proof TEXT);')
        self.now = NOW
        self.worker = self.permit(self.environment)

    def permit(self, environment):
        live = environment == 'LIVE'
        scope = dict(environment=environment, run_id=RUN, package_sha256=PACKAGE, exchange='binance',
                     account_id='fixture', account_policy=dynamic_policy(), signal_ttl_seconds=60,
                     entry_mode='STRATEGY',
                     adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1' if live else 'TEST_NATIVE_SHARED_BRIDGE_V2')
        if live:
            scope['live_enabled'] = True
        binding = dict(run_id=RUN, package_sha256=PACKAGE, mode='LIVE' if live else 'DRYRUN',
                       account_gate_scope=scope)
        guard = SimpleNamespace(db=self.db, state=self.db.parent / 'state',
                                control=self.db.parent / 'control' / 'entry_control.json')
        return WorkerPermit(binding, guard, clock=lambda: self.now)

    def put(self, client='qf-1', phase='CREATE_ATTEMPTED', order_id=None, **body):
        body = dict(dict(intent_id=client, client_order_id=client, run_id=RUN, package_sha256=PACKAGE,
                         execution_version=VERSION, signal_at=stamp(NOW), pair=PAIR), **body)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_requests VALUES (?,?,?,?,?)',
                      (client, encoded(body), phase, order_id, 'FIXTURE'))

    def row(self, client='qf-1'):
        with closing(sqlite3.connect(self.db)) as c:
            return self.worker.row(c, client)

    def set_row(self, client='qf-1', **columns):
        with closing(sqlite3.connect(self.db)) as c, c:
            for name, value in columns.items():
                c.execute(f'UPDATE account_native_requests SET {name}=? WHERE client_id=?', (value, client))

    def refused(self, why, call, *args, **kwargs):
        with self.assertRaisesRegex(Blocked, why):
            call(*args, **kwargs)


class ReturnedUnknownTest(WorkerLedger):
    def test_attempted_create_records_its_order(self):
        self.put()
        self.worker.returned('qf-1', {'id': 'dry_run_1'})
        row = self.row()
        self.assertEqual((row['phase'], row['order_id'], row['reason']),
                         ('ORDER_RETURNED', 'dry_run_1', 'AWAIT_ROOT_RECONCILIATION'))

    def test_order_id_may_be_128_characters_but_no_longer(self):
        self.put()
        self.refused('account_original_order_environment_required', self.worker.returned, 'qf-1',
                     {'id': 'dry_run_' + 'x' * 121})
        self.worker.returned('qf-1', {'id': 'dry_run_' + 'x' * 120})
        self.assertEqual(len(self.row()['order_id']), 128)

    def test_order_id_must_be_of_this_environment(self):
        self.put()
        for order in ('12345', 'dry_run_', 'live_1'):
            with self.subTest(order=order):
                self.refused('account_original_order_environment_required', self.worker.returned, 'qf-1',
                             {'id': order})
        self.assertEqual(self.row()['phase'], 'CREATE_ATTEMPTED')

    def test_returned_order_repeats_but_never_changes(self):
        self.put()
        self.worker.returned('qf-1', {'id': 'dry_run_1'})
        self.worker.returned('qf-1', {'id': 'dry_run_1'})
        self.refused('account_order_return_binding', self.worker.returned, 'qf-1', {'id': 'dry_run_2'})
        self.assertEqual(self.row()['order_id'], 'dry_run_1')

    def test_order_needs_an_attempted_create_of_this_request(self):
        self.refused('account_order_return_binding', self.worker.returned, 'qf-none', {'id': 'dry_run_1'})
        self.put(order_id='dry_run_9')
        self.refused('account_order_return_binding', self.worker.returned, 'qf-1', {'id': 'dry_run_1'})
        for phase in ('UNKNOWN', 'PERMITTED', 'REJECTED_NO_ORDER'):
            with self.subTest(phase=phase):
                self.set_row(phase=phase, order_id=None)
                self.refused('account_order_return_binding', self.worker.returned, 'qf-1', {'id': 'dry_run_1'})

    def test_recovery_outside_live_still_needs_an_attempted_create(self):
        self.put(phase='UNKNOWN')
        self.refused('account_order_return_binding', self.worker.returned, 'qf-1', {'id': 'dry_run_1'},
                     recovered=True)

    def test_unknown_marks_only_an_attempted_create(self):
        self.put('qf-1')
        self.put('qf-2', phase='ORDER_RETURNED', order_id='dry_run_2')
        self.worker.unknown('qf-1')
        self.worker.unknown('qf-2')
        self.assertEqual((self.row('qf-1')['phase'], self.row('qf-1')['reason']),
                         ('UNKNOWN', 'ORIGINAL_ORDER_UNKNOWN_NO_RESUBMIT'))
        self.assertEqual(self.row('qf-2')['phase'], 'ORDER_RETURNED')

    def test_unknown_leaves_another_attempted_create_alone(self):
        self.put('qf-1')
        self.put('qf-2')
        self.worker.unknown('qf-1')
        self.assertEqual(self.row('qf-1')['phase'], 'UNKNOWN')
        self.assertEqual((self.row('qf-2')['phase'], self.row('qf-2')['reason']), ('CREATE_ATTEMPTED', 'FIXTURE'))

    def test_no_order_is_a_live_only_record(self):
        self.put()
        self.refused('live_no_order_scope', self.worker.rejected, 'qf-1')


class LiveReturnedAndRejectedTest(WorkerLedger):
    environment = 'LIVE'

    def proof(self, client='qf-1', **body):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT OR REPLACE INTO live_wire_no_orders_v1 VALUES (?,?)',
                      (client, json.dumps(dict(dict(terminal=True), **body))))

    def test_live_order_id_is_a_venue_number(self):
        self.put()
        self.refused('account_original_order_environment_required', self.worker.returned, 'qf-1',
                     {'id': 'dry_run_1'})
        self.worker.returned('qf-1', {'id': 8389765})
        self.assertEqual(self.row()['order_id'], '8389765')

    def test_live_recovery_may_record_an_order_for_an_unknown_create(self):
        self.put(phase='UNKNOWN')
        self.refused('account_order_return_binding', self.worker.returned, 'qf-1', {'id': '101'})
        self.worker.returned('qf-1', {'id': '101'}, recovered=True)
        self.assertEqual(self.row()['phase'], 'ORDER_RETURNED')

    def test_no_order_needs_a_terminal_proof_on_file(self):
        self.put()
        self.refused('live_no_order_proof_missing', self.worker.rejected, 'qf-1')
        for terminal in (False, 'true', 1, None):
            with self.subTest(terminal=terminal):
                self.proof(terminal=terminal)
                self.refused('live_no_order_proof_missing', self.worker.rejected, 'qf-1')
        self.assertEqual(self.row()['phase'], 'CREATE_ATTEMPTED')

    def test_no_order_is_recorded_for_each_orderless_phase(self):
        self.proof()
        self.put()
        for phase in ('CREATE_ATTEMPTED', 'UNKNOWN', 'REJECTED_NO_ORDER'):
            with self.subTest(phase=phase):
                self.set_row(phase=phase)
                self.worker.rejected('qf-1')
                self.assertEqual((self.row()['phase'], self.row()['reason']),
                                 ('REJECTED_NO_ORDER', 'WAIT_ROOT_INDEPENDENT_NO_ORDER_RECONCILIATION'))

    def test_no_order_needs_an_orderless_request(self):
        self.proof('qf-none')
        self.refused('live_no_order_phase', self.worker.rejected, 'qf-none')
        self.proof()
        self.put(phase='UNKNOWN', order_id='101')
        self.refused('live_no_order_phase', self.worker.rejected, 'qf-1')
        self.set_row(order_id=None, phase='ORDER_RETURNED')
        self.refused('live_no_order_phase', self.worker.rejected, 'qf-1')


class CancelReturnTest(WorkerLedger):
    ORDER = 'dry_run_1'

    def order(self, **change):
        return dict(dict(id=self.ORDER, symbol=PAIR, side='buy', status='open', amount='0.01', filled='0',
                         remaining='0.01'), **change)

    def cancel(self, before=None, after=None):
        return self.worker.cancel_return(self.ORDER, PAIR, before or self.order(),
                                         after or self.order(status='canceled'))

    def receipts(self):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute('SELECT order_id,client_id,body FROM account_native_cancel_terminal '
                             'ORDER BY order_id,client_id').fetchall()

    def receipt_bytes(self, order, client):
        # One receipt per client (the stored key may carry a venue prefix);
        # SQLite gives no row order otherwise.
        with closing(sqlite3.connect(self.db)) as c:
            [(raw,)] = c.execute('SELECT body FROM account_native_cancel_terminal WHERE client_id=?',
                                 (client,)).fetchall()
        self.assertEqual(json.loads(raw)['order_id'], order)
        return len(raw.encode())

    def test_cancel_of_this_untouched_order_writes_one_receipt(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        before, after = self.order(), self.order(status='canceled')
        self.assertTrue(self.cancel(before, after))
        [(key, client, raw)] = self.receipts()
        self.assertEqual((key, client), (self.ORDER, 'qf-1'))
        self.assertEqual(json.loads(raw), dict(schema_version=1, source='ORIGINAL_TEST_CANCEL_WITH_PRE_FETCH',
            scope=self.worker.scope, client_order_id='qf-1', order_id=self.ORDER, run_id=RUN,
            package_sha256=PACKAGE, execution_version=VERSION, signal_at=stamp(NOW), pair=PAIR, side='buy',
            observed_at=stamp(NOW), before=before, after=after, before_sha256=h(before), after_sha256=h(after)))

    def test_unknown_request_may_be_cancelled_too(self):
        self.put(phase='UNKNOWN', order_id=self.ORDER)
        self.assertTrue(self.cancel())

    def test_replay_keeps_the_first_receipt(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        self.assertTrue(self.cancel())
        first = self.receipts()
        self.now += timedelta(seconds=30)
        self.assertTrue(self.cancel())
        self.assertEqual(self.receipts(), first)

    def test_replay_that_disagrees_with_the_first_receipt_is_refused(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        self.assertTrue(self.cancel())
        [(key, client, raw)] = self.receipts()
        for field, value in (('signal_at', stamp(NOW - timedelta(seconds=1))), ('execution_version', 'd' * 40),
                             ('scope', 'other'), ('side', 'sell')):
            with self.subTest(field=field):
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute('UPDATE account_native_cancel_terminal SET body=?',
                              (encoded(dict(json.loads(raw), **{field: value})),))
                self.refused('account_cancel_receipt_conflict', self.cancel)
        stored = json.loads(raw)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE account_native_cancel_terminal SET body=?',
                      (encoded(dict(stored, before=dict(stored['before'], filled='0.001'))),))
        self.refused('account_cancel_receipt_conflict', self.cancel)

    def test_cancel_that_is_not_an_untouched_open_order_writes_nothing(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        cases = {
            'part filled before': (self.order(filled='0.001', remaining='0.009'), None),
            'not open before': (self.order(status='closed'), None),
            'not cancelled after': (None, self.order(status='open')),
            'before not a record': ('open', None),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.assertFalse(self.cancel(before, after))
        self.assertEqual(self.receipts(), [])

    def test_order_of_no_request_here_writes_nothing(self):
        self.put(phase='ORDER_RETURNED', order_id='dry_run_2')
        self.assertFalse(self.cancel())
        self.put('qf-3', phase='ORDER_RETURNED', order_id=self.ORDER, pair='BTC/USDT:USDT')
        self.assertFalse(self.cancel())
        self.assertEqual(self.receipts(), [])

    def test_sell_cancel_outside_mini_paper_writes_nothing(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        self.assertFalse(self.cancel(self.order(side='sell'), self.order(side='sell', status='canceled')))
        self.assertEqual(self.receipts(), [])

    def test_cancel_needs_a_returned_request_of_this_run_and_package(self):
        cases = {'attempted only': dict(phase='CREATE_ATTEMPTED'),
                 'other run': dict(body=dict(run_id='run-other')),
                 'other package': dict(body=dict(package_sha256='f' * 64))}
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                self.put(phase=change.get('phase', 'ORDER_RETURNED'), order_id=self.ORDER,
                         **change.get('body', {}))
                self.refused('account_cancel_original_identity', self.cancel)
                self.assertEqual(self.receipts(), [])

    def test_cancel_receipt_is_bounded(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        info = 'x' * 7100
        self.refused('account_cancel_receipt_bound', self.cancel, self.order(info=info),
                     self.order(status='canceled', info=info))
        self.assertEqual(self.receipts(), [])
        info = 'x' * 6500
        self.assertTrue(self.cancel(self.order(info=info), self.order(status='canceled', info=info)))


    def other_order(self, n):
        return self.ORDER[:-1] + str(n)

    def test_receipt_may_be_exactly_14000_bytes(self):
        sizes = []
        for n, extra in ((2, 0), (3, None), (4, None)):
            order = self.other_order(n)
            self.put(f'qf-{n}', phase='ORDER_RETURNED', order_id=order)
            if extra is None:
                extra = 14000 - sizes[0] + (n == 4)
            before = dict(self.order(id=order), info='x' * extra)
            after = self.order(id=order, status='canceled')
            if n == 4:
                self.refused('account_cancel_receipt_bound', self.worker.cancel_return, order, PAIR, before, after)
                continue
            self.assertTrue(self.worker.cancel_return(order, PAIR, before, after))
            sizes.append(self.receipt_bytes(order, f'qf-{n}'))
        self.assertEqual(sizes[1], 14000)

    def paper(self):
        self.worker.retain_paper_permit = True
        self.worker.binding['execution_profile'] = {'scope': MINI_PAPER_PROFILE}

    def sell(self):
        return self.cancel(self.order(side='sell'), self.order(side='sell', status='canceled'))

    def test_mini_paper_sell_cancel_needs_a_short_entry(self):
        self.paper()
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER, position_plan=dict(side='short'))
        self.assertTrue(self.sell())
        self.assertEqual(json.loads(self.receipts()[0][2])['side'], 'sell')

    def test_mini_paper_sell_cancel_of_a_long_entry_or_no_entry_writes_nothing(self):
        self.paper()
        self.assertFalse(self.sell())
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER, position_plan=dict(side='long'))
        self.assertFalse(self.sell())
        self.assertEqual(self.receipts(), [])

    def test_mini_paper_buy_cancel_of_a_short_entry_writes_nothing(self):
        self.paper()
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER, position_plan=dict(side='short'))
        self.assertFalse(self.cancel())
        self.assertEqual(self.receipts(), [])

    def model(self, order=None, pair=PAIR, cancel=None):
        active = dict(order_id=order or self.ORDER, pair=pair, cancel=cancel)
        self.worker._model_delete_context = SimpleNamespace(get=lambda: active)
        return active

    def test_model_delete_context_keeps_a_copy_of_its_own_cancel(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        active = self.model()
        before, after = self.order(), self.order(status='canceled')
        self.assertTrue(self.cancel(before, after))
        self.assertEqual(active['cancel'], {'before': before, 'after': after})
        self.assertIsNot(active['cancel']['before'], before)
        self.assertIsNot(active['cancel']['after'], after)
        before['status'] = after['status'] = 'changed later'
        self.assertEqual(active['cancel']['before']['status'], 'open')
        self.assertEqual(active['cancel']['after']['status'], 'canceled')

    def test_model_delete_context_ignores_another_order_or_pair(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        for active in (self.model(order=self.other_order(9)), self.model(pair='BTC/USDT:USDT')):
            with self.subTest(active=active):
                self.cancel()
                self.assertIsNone(active['cancel'])

    def test_model_delete_context_takes_one_bounded_cancel(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        self.model(cancel={'before': {}, 'after': {}})
        self.refused('account_model_cancel_ambiguous', self.cancel)
        self.model()
        self.refused('account_cancel_order_bound', self.cancel, dict(self.order(), info='x' * 6000))
        self.assertEqual(self.receipts(), [])


class LiveCancelReturnTest(CancelReturnTest):
    environment = 'LIVE'
    ORDER = '8389765'

    def test_cancel_of_this_untouched_order_writes_one_receipt(self):
        self.put(phase='ORDER_RETURNED', order_id=self.ORDER)
        self.assertTrue(self.cancel())
        [(key, client, raw)] = self.receipts()
        self.assertEqual((key, client), ('ETHUSDT:' + self.ORDER, 'qf-1'))


del WorkerLedger


if __name__ == '__main__':
    unittest.main()
