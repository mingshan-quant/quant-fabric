"""Root books a strategy entry only against its own trade and order.

NativeAccountRoot.reconcile reads the native trade database on every poll.
It refuses a trade of another strategy, a short trade in a long-only test
scope, a trade with no entry order on its side, an entry order other than the
one the worker or its signal binding recorded, and an entry whose amount or
fill is not a quantity between zero and the amount, even where the native
collector has let the snapshot through.  A cancelled entry settles under the
zero-fill cancel label, and only while the pair holds no open trade or open
order and its own order is gone from the trade database.  Each case starts from
the shared synthetic bridge fixture and changes one row.  Synthetic SQLite
only; no key, network or order.
"""
from datetime import timedelta
import copy
from pathlib import Path
import sqlite3
import sys
from unittest import mock

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_cancel_terminal as cancel_base  # noqa: E402
import test_r40_ordinary_account_bridge as base  # noqa: E402
import executor.account_native_root as root_module  # noqa: E402
from executor.freqtrade_supervisor import collect_native, risk_control  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

PAIR = base.PAIR


class RootEntryIdentity(base.OrdinaryBridge):
    """Root's own checks, behind the native collector's.

    The collector already refuses most of these rows in the trade database,
    so each case edits only the copy of the collected snapshot that Root
    reads, after the collector and the risk view have accepted the real one.
    """
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    def setUp(self):
        super().setUp()
        self.filled()
        self.oid = self.local()[0][2]
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def poll_edited(self, edit):
        self.now += timedelta(seconds=1)
        snapshot = collect_native(self.state, self.record)
        view = risk_control(snapshot, self.quotes([PAIR]), self.record, self.last, now=self.now)
        edited = copy.deepcopy(snapshot)
        edit(edited)
        return self.peer.update(edited, view, self.quotes)

    def refused(self, why, edit):
        with self.assertRaisesRegex(ContractError, why):
            self.poll_edited(edit)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def entry(self, snapshot):
        (order,) = [o for o in snapshot['orders'] if str(o['order_id']) == self.oid]
        return order

    def test_unchanged_snapshot_keeps_the_entry_booked(self):
        self.poll_edited(lambda snapshot: None)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))

    def test_trade_of_another_strategy_is_refused(self):
        def edit(snapshot):
            snapshot['trades'][0]['strategy'] = 'OtherStrategy'
        self.refused('account_original_trade_order_identity', edit)

    def test_short_trade_in_a_long_only_test_scope_is_refused(self):
        # The entry order is on the short side too, so only the long-only rule refuses.
        def edit(snapshot):
            snapshot['trades'][0]['is_short'] = True
            self.entry(snapshot)['ft_order_side'] = 'sell'
        self.refused('account_original_trade_order_identity', edit)

    def test_trade_without_an_entry_order_on_its_side_is_refused(self):
        def edit(snapshot):
            self.entry(snapshot)['ft_order_side'] = 'sell'
        self.refused('account_original_trade_order_identity', edit)

    def test_entry_order_other_than_the_signal_binding_is_refused(self):
        # The worker lost its order id; the signal binding still names the
        # first order, which is now the trade's exit, and another order is
        # the trade's entry.
        with sqlite3.connect(self.guard.db) as c:
            c.execute("UPDATE account_native_requests SET phase='UNKNOWN',order_id=NULL")

        def edit(snapshot):
            entry = self.entry(snapshot)
            snapshot['orders'].append(dict(entry, order_id='dry_run_other_entry'))
            entry['ft_order_side'] = 'sell'
        self.refused('account_original_UUID_conflict', edit)

    def test_entry_order_other_than_the_worker_order_is_refused(self):
        # The same swap with the worker still holding its order id and no
        # signal binding left: the worker's own order id refuses the new entry.
        with sqlite3.connect(self.guard.db) as c:
            c.execute("DELETE FROM order_bindings WHERE kind='ENTRY'")
            self.assertEqual(
                c.execute('SELECT order_id FROM account_native_requests').fetchall(), [(self.oid,)])

        def edit(snapshot):
            entry = self.entry(snapshot)
            snapshot['orders'].append(dict(entry, order_id='dry_run_other_entry'))
            entry['ft_order_side'] = 'sell'
        self.refused('account_original_UUID_conflict', edit)

    def test_entry_amount_and_fill_must_be_a_quantity_up_to_the_amount(self):
        cases = {
            'zero amount': ('0', '0'),
            'fill above the amount': ('0.01', '0.011'),
            'fill below zero': ('0.01', '-0.001'),
        }
        for name, (amount, filled) in cases.items():
            with self.subTest(name):
                def edit(snapshot):
                    self.entry(snapshot).update(amount=amount, filled=filled)
                self.refused('account_entry_fill_quantity', edit)

    def test_entry_filled_up_to_its_amount_is_booked(self):
        def edit(snapshot):
            entry = self.entry(snapshot)
            entry['filled'] = entry['amount']
        self.poll_edited(edit)
        self.assertEqual(self.roots()[0], ('ORDER_KNOWN', self.oid))


class RootCancelFlatPair(cancel_base.Cancel):
    locals().update({n: None for n in dir(cancel_base.Cancel) if n.startswith('test')})

    def other_trade(self, pair, order_open):
        # A closed trade on the pair (order rows: filled, amount). With order_open its only order is an
        # unfilled open entry; otherwise a filled entry and a filled exit.
        rows = ([('dry_run_other', 9, pair, 'buy', '0', '.01', 'open', 1, self.now.isoformat())] if order_open else
                [('dry_run_other', 9, pair, 'buy', '.01', '.01', 'closed', 0, self.now.isoformat()),
                 ('dry_run_other_exit', 9, pair, 'sell', '.01', '.01', 'closed', 0, self.now.isoformat())])
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO trades(id,strategy,pair,is_open,is_short,amount,open_rate,stake_amount,open_date,'
                      'close_date) VALUES(9,?,?,0,0,?,?,?,?,?)',
                      (self.record['strategy_class'], pair, '.01', '2400', '24', self.now.isoformat(),
                       self.now.isoformat()))
            c.executemany('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)', rows)

    def test_closed_trade_and_order_on_the_pair_do_not_hold_the_release(self):
        oid, _ = self.cancel_delete()
        self.other_trade(PAIR, False)
        self.now += timedelta(seconds=1)
        self.poll()
        self.assertEqual(self.roots()[0], ('SETTLED', oid))

    def test_cancelled_entry_settles_under_the_cancel_label(self):
        # A cancelled ordinary entry is not a test-model delete, so the
        # settlement digest names the zero-fill cancel.
        oid, _ = self.cancel_delete()
        self.now += timedelta(seconds=1)
        with mock.patch.object(root_module, 'digest', wraps=root_module.digest) as seen:
            self.poll()
        self.assertEqual(self.roots()[0], ('SETTLED', oid))
        kinds = [c.args[0]['kind'] for c in seen.call_args_list
                 if isinstance(c.args[0], dict) and 'cancel_proof' in c.args[0]]
        self.assertEqual(kinds, ['CANCELED_ZERO_FILL_RECONCILIATION'])

    def test_open_order_on_the_pair_holds_the_release(self):
        oid, _ = self.cancel_delete()
        self.other_trade(PAIR, True)
        self.now += timedelta(seconds=1)
        self.poll()
        self.assertEqual(self.roots()[0], ('UNKNOWN', oid))

    def test_cancelled_order_still_in_the_trade_database_holds_the_release(self):
        # The collector refuses an order without its trade, so only the copy
        # of the snapshot that Root reads keeps the cancelled order.
        oid, _ = self.cancel_delete()
        self.now += timedelta(seconds=1)
        snapshot = collect_native(self.state, self.record)
        view = risk_control(snapshot, self.quotes([PAIR]), self.record, self.last, now=self.now)
        edited = copy.deepcopy(snapshot)
        edited['orders'].append(dict(order_id=oid, ft_trade_id=99, ft_pair=PAIR, ft_order_side='buy',
                                     filled='0', amount='.01', status='canceled', ft_is_open=False))
        with self.assertRaisesRegex(ContractError, 'account_cancel_order_still_present'):
            self.peer.update(edited, view, self.quotes)
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')


if __name__ == '__main__':
    import unittest
    unittest.main()
