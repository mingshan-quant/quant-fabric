"""The account client writes a durable model proof before the original delete.

Only a TEST dry-run with the v2 model delete may write it, and only for
an unreplaced, unchanged, unposted model of the cancelled entry order,
a clean cancel pair and the run's pinned SDK. The order must belong to
exactly one returned or unknown request of this run, package and pair,
and be the only entry bound to its signal. An existing proof of the same
order is kept byte for byte when it names the same request and run;
anything else conflicts. The proof is bounded. A refusal writes nothing.
Synthetic values only; no exchange, key or order.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import copy
import json
import sqlite3
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded, stamp

PAIR = 'ETH/USDT:USDT'
OID = 'dry_run_5'
SIGNAL = '2026-12-01T00:00:00Z'
NOW = datetime(2026, 12, 1, 0, 5, tzinfo=timezone.utc)
PACKAGE = 'c' * 64
REQUIRED = 'account_original_model_delete_required'
CLIENT = 'account_model_original_client_required'
BINDING = 'account_model_original_binding'
CONFLICT = 'account_model_proof_conflict'


class Terminal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,'
                      'phase TEXT NOT NULL,order_id TEXT UNIQUE,reason TEXT NOT NULL)')
            c.execute('CREATE TABLE order_bindings(pair TEXT,signal_at TEXT,kind TEXT,order_id TEXT)')
            c.execute('CREATE TABLE account_native_cancel_terminal(order_id TEXT PRIMARY KEY,'
                      'client_id TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.cfg = dict(terminal_model_delete_v2=True, environment='TEST')
        permit.binding = dict(mode='DRYRUN', run_id='R1', package_sha256=PACKAGE)
        permit.db = self.db
        permit.scope = encoded(['TEST', 'binance', 'acct'])
        permit.clock = lambda: NOW
        self.permit = permit
        self.body = dict(pair=PAIR, run_id='R1', package_sha256=PACKAGE, execution_version='v1', signal_at=SIGNAL)
        self.model = dict(trade_id=3, pair=PAIR, is_open=True, is_short=False, amount='0', realized_profit='0',
                          fee_open_cost=None, fee_close_cost=None, successful_entries=0, order_id=OID,
                          order_trade_id=3, order_pair=PAIR, order_side='buy', order_filled='0',
                          order_is_open=True, order_status='open')
        before = dict(id=OID, symbol=PAIR, side='buy', status='open', amount='1', filled='0', remaining='1')
        self.context = dict(model_before=copy.deepcopy(self.model), order_id=OID, pair=PAIR, replacing=False,
                            cancel=dict(before=before, after=dict(before, status='canceled')))
        self.pins = client.model_sdk_files(permit.binding)

    def seed(self, phase='ORDER_RETURNED', body=None, bindings=((PAIR, SIGNAL, 'ENTRY', OID),)):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_requests VALUES(?,?,?,?,?)',
                      ('C1', json.dumps(self.body if body is None else body), phase, OID, 'R'))
            c.executemany('INSERT INTO order_bindings VALUES(?,?,?,?)', bindings)

    def proofs(self):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute('SELECT * FROM account_native_cancel_terminal').fetchall()

    def write(self, current=None, pins=None):
        return self.permit.model_delete_terminal(self.context, self.model if current is None else current,
                                                 self.pins if pins is None else pins)

    def refused(self, why, **kwargs):
        before = self.proofs()
        with self.assertRaises(Blocked) as caught:
            self.write(**kwargs)
        self.assertEqual(str(caught.exception), why)
        self.assertEqual(self.proofs(), before)


class Writes(Terminal):
    def test_an_unposted_cancelled_entry_gets_one_bound_model_proof(self):
        self.seed()
        self.assertIs(self.write(), True)
        [(order_id, client_id, raw)] = self.proofs()
        self.assertEqual((order_id, client_id), (OID, 'C1'))
        proof = json.loads(raw)
        cancel = self.context['cancel']
        self.assertEqual(proof, dict(
            schema_version=2, source='ORIGINAL_TEST_MODEL_DELETE', scope=self.permit.scope, client_order_id='C1',
            order_id=OID, run_id='R1', package_sha256=PACKAGE, execution_version='v1', signal_at=SIGNAL,
            pair=PAIR, side='buy', observed_at=stamp(NOW), before=cancel['before'], after=cancel['after'],
            before_sha256=client.h(cancel['before']), after_sha256=client.h(cancel['after']),
            model_before=self.model, model_delete=self.model, model_sha256=client.h(self.model),
            sdk_sha256=self.pins, delete_route='FreqtradeBot.handle_cancel_enter/Trade.delete',
            phase='BEFORE_ORIGINAL_DELETE'))
        self.assertEqual(raw, encoded(proof))

    def test_the_model_digest_is_taken_from_the_model_at_delete(self):
        self.seed()
        current = dict(self.model, successful_entries=False)
        self.assertEqual(current, self.context['model_before'])
        self.assertNotEqual(client.h(current), client.h(self.model))
        self.assertIs(self.write(current=current), True)
        proof = json.loads(self.proofs()[0][2])
        self.assertEqual(proof['model_sha256'], client.h(current))
        self.assertIs(proof['model_delete']['successful_entries'], False)
        self.assertIs(type(proof['model_before']['successful_entries']), int)

    def test_an_unknown_request_may_also_be_proven(self):
        self.seed('UNKNOWN')
        self.assertIs(self.write(), True)
        self.assertEqual(len(self.proofs()), 1)

    def test_an_exit_binding_of_the_same_signal_does_not_count(self):
        self.seed(bindings=((PAIR, SIGNAL, 'ENTRY', OID), (PAIR, SIGNAL, 'EXIT', 'dry_run_9')))
        self.assertIs(self.write(), True)

    def test_a_closed_partly_filled_cancel_source_is_accepted(self):
        self.context['cancel']['before'].update(status='closed', filled='0.4', remaining='0.6')
        self.seed()
        self.assertIs(self.write(), True)

    def test_the_proof_is_bounded_at_fourteen_thousand_bytes(self):
        self.context['cancel']['before']['info'] = ''
        self.seed()
        self.write()
        room = 14000 - len(self.proofs()[0][2].encode())
        for extra, ok in ((room, True), (room + 1, False)):
            with self.subTest(extra=extra):
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute('DELETE FROM account_native_cancel_terminal')
                self.context['cancel']['before']['info'] = 'x' * extra
                if ok:
                    self.assertIs(self.write(), True)
                    self.assertEqual(len(self.proofs()[0][2].encode()), 14000)
                else:
                    self.refused('account_model_proof_bound')


class Preconditions(Terminal):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_only_a_test_dry_run_with_the_v2_delete_may_write(self):
        for target, key, value in ((self.permit.cfg, 'terminal_model_delete_v2', 'true'),
                                   (self.permit.cfg, 'terminal_model_delete_v2', None),
                                   (self.permit.cfg, 'environment', 'LIVE'),
                                   (self.permit.binding, 'mode', 'TEST'),
                                   (self.permit.binding, 'mode', 'LIVE')):
            with self.subTest(key=key, value=value):
                saved = target[key]
                target[key] = value
                self.refused(REQUIRED)
                target[key] = saved
        self.assertIs(self.write(), True)

    def test_a_replacement_or_a_changed_model_is_refused(self):
        for replacing in (True, None):
            with self.subTest(replacing=replacing):
                self.context['replacing'] = replacing
                self.refused(REQUIRED)
        self.context['replacing'] = False
        self.refused(REQUIRED, current=dict(self.model, amount='0.0', trade_id=4, order_trade_id=4))

    def test_a_posted_model_is_refused_even_unchanged(self):
        for change in (dict(order_status='closed'), dict(successful_entries=1), dict(order_filled='0.1'),
                       dict(is_short=True), dict(order_id='dry_run_6')):
            with self.subTest(change=change):
                model = dict(self.model, **change)
                self.context['model_before'] = model
                self.refused(REQUIRED, current=copy.deepcopy(model))

    def test_the_cancel_must_be_a_clean_pair_of_this_order(self):
        good = copy.deepcopy(self.context['cancel'])
        bad = [None, dict(good, after=dict(good['after'], status='open')),
               dict(good, after=dict(good['after'], filled='0.1', remaining='0.9')),
               dict(good, before=dict(good['before'], id='dry_run_6'), after=dict(good['after'], id='dry_run_6'))]
        for cancel in bad:
            with self.subTest(cancel=cancel):
                self.context['cancel'] = cancel
                self.refused(REQUIRED)

    def test_the_sdk_must_match_the_run_pins(self):
        pins = dict(self.pins)
        pins['worker.py'] = '0' * 64
        self.refused(REQUIRED, pins=pins)
        self.refused(REQUIRED, pins=client.MINI_TEST_FT10_ENGINE['sdk_sha256'])


class Binding(Terminal):
    def test_the_order_needs_one_request(self):
        self.refused(CLIENT)

    def test_the_request_must_be_returned_or_unknown(self):
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'REJECTED_NO_ORDER'):
            with self.subTest(phase=phase):
                self.setUp()
                self.seed(phase)
                self.refused(BINDING)

    def test_the_order_must_be_the_only_entry_of_its_signal(self):
        for bindings in ((), ((PAIR, SIGNAL, 'ENTRY', 'dry_run_6'),),
                         ((PAIR, SIGNAL, 'ENTRY', OID), (PAIR, SIGNAL, 'ENTRY', 'dry_run_6')),
                         ((PAIR, '2026-12-02T00:00:00Z', 'ENTRY', OID),), (('BTC/USDT:USDT', SIGNAL, 'ENTRY', OID),),
                         ((PAIR, SIGNAL, 'EXIT', OID),)):
            with self.subTest(bindings=bindings):
                self.setUp()
                self.seed(bindings=bindings)
                self.refused(BINDING)

    def test_the_request_names_this_pair_run_and_package(self):
        for change in (dict(run_id='R2'), dict(package_sha256='d' * 64)):
            with self.subTest(change=change):
                self.setUp()
                self.seed(body=dict(self.body, **change))
                self.refused(BINDING)
        self.setUp()
        body = dict(self.body, pair='BTC/USDT:USDT')
        self.seed(body=body, bindings=(('BTC/USDT:USDT', SIGNAL, 'ENTRY', OID),))
        self.refused(BINDING)


class Replay(Terminal):
    def existing(self, client_id='C1', **change):
        proof = dict(schema_version=1, order_id=OID, client_order_id='C1', run_id='R1',
                     package_sha256=PACKAGE, kept='original bytes')
        proof.update(change)
        raw = encoded(proof)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_cancel_terminal VALUES(?,?,?)', (OID, client_id, raw))
        return (OID, client_id, raw)

    def test_a_proof_of_the_same_request_and_run_is_kept_byte_for_byte(self):
        self.seed()
        row = self.existing()
        self.assertIs(self.write(), True)
        self.assertEqual(self.proofs(), [row])

    def test_a_proof_of_another_request_or_run_conflicts(self):
        for client_id, change in (('C2', dict()), ('C1', dict(order_id='dry_run_6')),
                                  ('C1', dict(client_order_id='C2')), ('C1', dict(run_id='R2')),
                                  ('C1', dict(package_sha256='d' * 64))):
            with self.subTest(client_id=client_id, change=change):
                self.setUp()
                self.seed()
                self.existing(client_id, **change)
                self.refused(CONFLICT)

    def test_a_proof_of_another_order_of_the_same_request_is_never_overwritten(self):
        self.seed()
        raw = encoded(dict(schema_version=1, order_id='dry_run_6', client_order_id='C1'))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_cancel_terminal VALUES(?,?,?)', ('dry_run_6', 'C1', raw))
        with self.assertRaises(sqlite3.IntegrityError):
            self.write()
        self.assertEqual(self.proofs(), [('dry_run_6', 'C1', raw)])


if __name__ == '__main__':
    unittest.main()
