"""Branches of the cancel proof writer (account_native_client.cancel_return) no test ran.

A cancel receipt can release an entry reservation, so the writer must refuse a
cancel whose side differs from the original entry, must ignore a paper sell when
no paper permit is retained, and on a replay must keep the original receipt
bytes or stop on any change. Synthetic engine and exchange, real SQLite.
"""
from datetime import timedelta
from pathlib import Path
import copy
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_r40_ordinary_account_bridge as bridge  # noqa: E402
from executor.account_native_client import MINI_PAPER_PROFILE, Blocked  # noqa: E402

PAIR = bridge.PAIR


class CancelReturnBranches(bridge.OrdinaryBridge):
    # Only the shared fixture's helpers are wanted here, not its own tests.
    locals().update({n: None for n in dir(bridge.OrdinaryBridge) if n.startswith('test')})

    def pending_entry(self):
        self.exchange.fill = 0
        self.exchange.pending = True
        self.filled()
        return self.local()[0][2]

    def proof(self):
        with sqlite3.connect(self.guard.db) as c:
            return c.execute('SELECT client_id,body FROM account_native_cancel_terminal').fetchall()

    def paper(self, entry_side, retain=True):
        worker = self.ordinary.account
        worker.retain_paper_permit = retain
        self.record['execution_profile'] = {'scope': MINI_PAPER_PROFILE}
        worker.binding['execution_profile'] = self.record['execution_profile']
        with sqlite3.connect(self.guard.db) as c:
            client, raw = c.execute('SELECT client_id,body FROM account_native_requests').fetchone()
            body = json.loads(raw)
            body['position_plan'] = {'side': entry_side}
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (json.dumps(body), client))

    def test_replayed_cancel_keeps_the_original_receipt_bytes(self):
        oid = self.pending_entry()
        self.exchange.cancel_order(oid, PAIR)
        first = self.proof()
        self.assertEqual(len(first), 1)
        stored = json.loads(first[0][1])
        self.now += timedelta(minutes=5)
        self.assertTrue(self.ordinary.account.cancel_return(oid, PAIR, stored['before'], stored['after']))
        self.assertEqual(self.proof(), first)

    def test_replay_over_a_changed_receipt_stops(self):
        oid = self.pending_entry()
        self.exchange.cancel_order(oid, PAIR)
        (key, raw), = self.proof()
        stored = json.loads(raw)
        for field, value in (('signal_at', '2026-10-24T00:00:59Z'), ('package_sha256', 'f' * 64)):
            with self.subTest(field=field):
                changed = dict(stored, **{field: value})
                with sqlite3.connect(self.guard.db) as c:
                    c.execute('UPDATE account_native_cancel_terminal SET body=?', (json.dumps(changed),))
                with self.assertRaisesRegex(Blocked, 'account_cancel_receipt_conflict'):
                    self.ordinary.account.cancel_return(oid, PAIR, stored['before'], stored['after'])
        # A stored pair that is no longer a clean cancel is also a conflict.
        broken = copy.deepcopy(stored)
        broken['after']['status'] = 'open'
        with sqlite3.connect(self.guard.db) as c:
            c.execute('UPDATE account_native_cancel_terminal SET body=?', (json.dumps(broken),))
        with self.assertRaisesRegex(Blocked, 'account_cancel_receipt_conflict'):
            self.ordinary.account.cancel_return(oid, PAIR, stored['before'], stored['after'])

    def test_sell_cancel_without_a_retained_paper_permit_writes_no_receipt(self):
        # The exchange hook already drops sells without the permit; the writer
        # refuses them too, even for a matching paper short entry.
        oid = self.pending_entry()
        self.paper('short', retain=False)
        before = copy.deepcopy(self.exchange.cache[oid])
        before['side'] = 'sell'
        self.exchange.cache[oid]['side'] = 'sell'
        after = copy.deepcopy(self.exchange.cancel_order(oid, PAIR))
        self.assertEqual(self.proof(), [])
        self.assertFalse(self.ordinary.account.cancel_return(oid, PAIR, before, after))
        self.assertEqual(self.proof(), [])
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')
        # The same pair with the permit retained is a real receipt, so the refusal above is the permit's.
        self.ordinary.account.retain_paper_permit = True
        self.assertTrue(self.ordinary.account.cancel_return(oid, PAIR, before, after))
        self.assertEqual(len(self.proof()), 1)

    def test_paper_sell_cancel_cannot_release_a_long_entry(self):
        oid = self.pending_entry()
        self.paper('long')
        self.exchange.cache[oid]['side'] = 'sell'
        self.assertEqual(self.exchange.cancel_order(oid, PAIR)['status'], 'canceled')
        self.assertEqual(self.proof(), [])
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')

    def test_buy_cancel_cannot_release_a_paper_short_entry(self):
        oid = self.pending_entry()
        self.paper('short')
        self.assertEqual(self.exchange.cache[oid]['side'], 'buy')
        self.exchange.cancel_order(oid, PAIR)
        self.assertEqual(self.proof(), [])
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')
