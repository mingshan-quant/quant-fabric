"""Root reads the worker's journal and the collected snapshot before booking.

NativeAccountRoot.reconcile refuses to book an ordinary entry when the
worker's journal lacks its tables (and reads it even when only those two
are left), the worker's request no longer equals
Root's intent, two entry bindings share one signal, the worker and the
signal binding name different orders, two orders carry the entry's id on
its pair, or two trades carry the entry order's trade id.  Each case starts
from a filled entry in the shared synthetic bridge fixture, already booked
as ORDER_KNOWN, changes one thing, and checks Root keeps the booking as it
was.  Synthetic SQLite only; no key, network or order.
"""
import copy
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import sys

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_ordinary_account_bridge as base  # noqa: E402
from executor.freqtrade_supervisor import collect_native, risk_control  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

PAIR = base.PAIR


class RootWorkerJournal(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    def setUp(self):
        super().setUp()
        self.filled()
        self.oid = self.local()[0][2]
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def poll_edited(self, edit=None, after_collect=None):
        self.now += timedelta(seconds=1)
        snapshot = collect_native(self.state, self.record)
        view = risk_control(snapshot, self.quotes([PAIR]), self.record, self.last, now=self.now)
        edited = copy.deepcopy(snapshot)
        if edit is not None:
            edit(edited)
        if after_collect is not None:
            after_collect()
        return self.peer.update(edited, view, self.quotes)

    def refused(self, why, edit=None, after_collect=None):
        with self.assertRaisesRegex(ContractError, why):
            self.poll_edited(edit, after_collect)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def journal(self, sql, *args):
        with sqlite3.connect(self.guard.db) as c:
            return c.execute(sql, args).fetchall()

    def entry(self, snapshot):
        (order,) = [o for o in snapshot['orders'] if str(o['order_id']) == self.oid]
        return order

    def test_unchanged_journal_keeps_the_entry_booked(self):
        self.poll_edited()
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def test_journal_without_either_worker_table_is_refused(self):
        # The collector reads the bindings too, so the table goes after it
        # has collected and before Root reads the journal.
        for table in ('account_native_requests', 'order_bindings'):
            with self.subTest(table):
                try:
                    self.refused('account_worker_journal_schema_missing', after_collect=lambda: self.journal(
                        f'ALTER TABLE {table} RENAME TO {table}_gone'))
                finally:
                    self.journal(f'ALTER TABLE {table}_gone RENAME TO {table}')
        self.poll_edited()
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def keep_two(self):
        for table in ('signals', 'account_native_cancel_terminal'):
            self.journal(f'DROP TABLE {table}')
        self.assertEqual(
            {r[0] for r in self.journal("SELECT name FROM sqlite_schema WHERE type='table'")},
            {'account_native_requests', 'order_bindings'})

    def test_journal_with_only_the_two_worker_tables_is_read(self):
        self.poll_edited(after_collect=self.keep_two)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def test_journal_with_only_the_two_worker_tables_is_still_checked(self):
        # With exactly the two tables Root still reads the worker's order:
        # a changed order id under the same signal binding is refused.
        self.journal("UPDATE account_native_requests SET order_id='dry_run_worker_other'")
        self.refused('account_ordinary_return_UUID_conflict', after_collect=self.keep_two)

    def test_entry_order_missing_from_the_snapshot_makes_the_entry_unknown(self):
        def edit(snapshot):
            snapshot['orders'].remove(self.entry(snapshot))
        self.poll_edited(edit)
        self.assertEqual(self.roots()[0][0], 'UNKNOWN')

    def test_worker_request_other_than_the_root_intent_is_refused(self):
        (raw,) = self.journal('SELECT body FROM account_native_requests')[0]
        body = json.loads(raw)
        self.assertEqual(body['notional'], '50')
        self.journal('UPDATE account_native_requests SET body=?',
                     json.dumps(dict(body, notional='49'), sort_keys=True, separators=(',', ':')))
        self.refused('account_local_intent_conflict')

    def test_second_entry_binding_for_the_signal_is_refused(self):
        ((pair, signal_at, at),) = self.journal(
            "SELECT pair,signal_at,at FROM order_bindings WHERE kind='ENTRY'")
        self.assertEqual(pair, PAIR)
        # An exit binding at the same signal is not an entry binding.
        self.journal('INSERT INTO order_bindings VALUES(?,?,?,?,?)',
                     PAIR, 'dry_run_exit_twin', signal_at, 'EXIT', at)
        self.poll_edited()
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))
        self.journal('INSERT INTO order_bindings VALUES(?,?,?,?,?)',
                     PAIR, 'dry_run_entry_twin', signal_at, 'ENTRY', at)
        self.refused('account_original_signal_order_ambiguous')

    def test_worker_order_other_than_the_signal_binding_is_refused(self):
        self.journal("UPDATE account_native_requests SET order_id='dry_run_worker_other'")
        self.refused('account_ordinary_return_UUID_conflict')

    def test_worker_order_without_a_binding_is_still_booked(self):
        self.journal("DELETE FROM order_bindings WHERE kind='ENTRY'")
        self.poll_edited()
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def test_two_orders_with_the_entry_id_on_its_pair_are_refused(self):
        def edit(snapshot):
            snapshot['orders'].append(dict(self.entry(snapshot)))
        self.refused('account_original_order_UUID_ambiguous', edit)

    def test_order_with_the_entry_id_on_another_pair_is_not_the_entry(self):
        def edit(snapshot):
            snapshot['orders'].append(dict(self.entry(snapshot), ft_pair='BTC/USDT:USDT', ft_trade_id=999))
        self.poll_edited(edit)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def test_two_trades_with_the_entry_trade_id_are_refused(self):
        def edit(snapshot):
            snapshot['trades'].append(dict(snapshot['trades'][0]))
        self.refused('account_native_client_trade_ambiguous', edit)
