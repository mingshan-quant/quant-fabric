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
import test_r40_ordinary_account_bridge as bridge
from executor.account_native_client import MINI_PAPER_PROFILE, Blocked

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
        (_, raw), = self.proof()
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

    def stored(self):
        oid = self.pending_entry()
        self.exchange.cancel_order(oid, PAIR)
        (_, raw), = self.proof()
        return oid, json.loads(raw)

    def clear(self):
        with sqlite3.connect(self.guard.db) as c:
            c.execute('DELETE FROM account_native_cancel_terminal')

    def request(self, **changes):
        with sqlite3.connect(self.guard.db) as c:
            client, raw = c.execute('SELECT client_id,body FROM account_native_requests').fetchone()
            body = json.loads(raw)
            phase = changes.pop('phase', None)
            body.update(changes)
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (json.dumps(body), client))
            if phase:
                c.execute('UPDATE account_native_requests SET phase=? WHERE client_id=?', (phase, client))

    def test_a_paper_sell_over_a_long_entry_is_answered_without_waiting_for_the_ledger(self):
        oid = self.pending_entry()
        self.paper('long')
        before = copy.deepcopy(self.exchange.cache[oid])
        before['side'] = 'sell'
        after = dict(copy.deepcopy(before), status='canceled')
        holder = sqlite3.connect(self.guard.db, timeout=0)
        self.addCleanup(holder.close)
        holder.execute('BEGIN IMMEDIATE')
        self.assertFalse(self.ordinary.account.cancel_return(oid, PAIR, before, after))
        holder.rollback()
        self.assertEqual(self.proof(), [])

    def refused_identity(self, **changes):
        oid, stored = self.stored()
        self.clear()
        self.request(**changes)
        with self.assertRaisesRegex(Blocked, 'account_cancel_original_identity'):
            self.ordinary.account.cancel_return(oid, PAIR, stored['before'], stored['after'])
        self.assertEqual(self.proof(), [])

    def test_a_request_that_never_returned_an_order_gets_no_receipt(self):
        self.refused_identity(phase='CREATE_ATTEMPTED')

    def test_a_rejected_request_gets_no_receipt(self):
        self.refused_identity(phase='REJECTED_NO_ORDER')

    def test_another_run_gets_no_receipt(self):
        self.refused_identity(run_id='live-' + 'f' * 32)

    def test_another_package_gets_no_receipt(self):
        self.refused_identity(package_sha256='e' * 64)

    def test_an_unknown_original_still_gets_a_receipt(self):
        oid, stored = self.stored()
        self.clear()
        self.request(phase='UNKNOWN')
        self.assertTrue(self.ordinary.account.cancel_return(oid, PAIR, stored['before'], stored['after']))
        self.assertEqual(len(self.proof()), 1)

    def test_the_receipt_is_bounded_at_14000_bytes(self):
        oid, stored = self.stored()
        before, after = copy.deepcopy(stored['before']), copy.deepcopy(stored['after'])
        before['info'] = dict(before.get('info') or {}, pad='')
        self.clear()
        self.assertTrue(self.ordinary.account.cancel_return(oid, PAIR, before, after))
        (_, raw), = self.proof()
        room = 14000 - len(raw.encode())
        self.assertGreater(room, 0)
        for extra, ok in ((room, True), (room + 1, False)):
            with self.subTest(extra=extra):
                self.clear()
                before['info']['pad'] = 'a' * extra
                if ok:
                    self.assertTrue(self.ordinary.account.cancel_return(oid, PAIR, before, after))
                    (_, raw), = self.proof()
                    self.assertEqual(len(raw.encode()), 14000)
                else:
                    with self.assertRaisesRegex(Blocked, 'account_cancel_receipt_bound'):
                        self.ordinary.account.cancel_return(oid, PAIR, before, after)
                    self.assertEqual(self.proof(), [])
