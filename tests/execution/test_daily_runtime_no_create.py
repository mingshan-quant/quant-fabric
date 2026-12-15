"""DailyNativeRuntime: proving and finalizing that an entry created nothing.

A no-create proof is written only for a known phase before the original
create, for an intent still DISPATCHED without an order id (or, at the
first authorization, no intent yet), and for the one cycle of that entry
that the original dispatch marked. It marks the intent NO_CREATE and
aborts the account permit in the same transaction. Finalizing rejects
the cycle only while the bot shows no trade of that entry, the intent is
still NO_CREATE (or a proved terminal zero fill), the cycle still waits
for its entry and every identity matches; it frees only this cycle's
reservation and keeps the schedule only while the command is enabled.
"""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import DailyNativeRuntime
from executor.daily_probe_ctl import Blocked, Controller, encoded

ENTRY = 'qf-dp-entry'
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)
CYCLE = dict(cycle='C1', entry_id=ENTRY, exit_id='qf-dp-exit', status='ENTRY_INTENT',
             entry_dispatched=True, config_sha256='CFG', slot='2026-12-01T01:00:00Z')
PHASES = ('BEFORE_NATIVE_AUTHORIZATION', 'FINAL_ENTRY_GATE_BEFORE_CREATE',
          'FINAL_NATIVE_VALIDATION_BEFORE_CREATE', 'FINAL_COMMAND_LOCK_BUSY_BEFORE_CREATE',
          'FINAL_SHARED_ACCOUNT_BEFORE_CREATE', 'ORIGINAL_ENTRY_RETURNED_FALSE_BEFORE_CREATE')


class FakeController:
    def __init__(self, db):
        self.db = db

    @contextmanager
    def locked(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            yield c

    def state(self, c):
        return Controller.state(self, c)

    save, save_cycle = staticmethod(Controller.save), staticmethod(Controller.save_cycle)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE daily_native_intents(request_id TEXT PRIMARY KEY, state TEXT, original_order_id TEXT)')
            c.execute('CREATE TABLE daily_probe_cycles(cycle TEXT PRIMARY KEY, body TEXT)')
            c.execute('CREATE TABLE daily_native_no_create(request_id TEXT PRIMARY KEY, body TEXT NOT NULL)')
            c.execute('CREATE TABLE daily_probe_state(id INTEGER PRIMARY KEY, body TEXT)')
            c.execute('CREATE TABLE executor_reservations(cycle TEXT, account TEXT, writer TEXT)')
            c.execute('INSERT INTO daily_probe_state VALUES(1,?)',
                      (encoded(dict(enabled=True, next_slot='2026-12-01T01:00:00Z')),))
        rt = DailyNativeRuntime.__new__(DailyNativeRuntime)
        rt.guard = Mock(db=self.db, state='STATE')
        rt.lease = Mock()
        rt.journal = Mock(config_sha256='CFG')
        rt.binding = dict(run_id='R1')
        rt.config = dict(account_id='A1', writer_id='W1', slot_jst='10:00')
        rt.clock = lambda: NOW
        rt.account = None
        rt.controller = FakeController(self.db)
        rt.command = Mock(return_value=dict(enabled=True))
        rt.writer = Mock()
        self.trades = []
        rt.writer.collect.side_effect = lambda state, binding: dict(trades=self.trades)
        self.rt = rt

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.db)) as c, c:
            return c.execute(query, args).fetchall()

    def cycle(self, **kw):
        body = dict(CYCLE, **kw)
        self.sql('INSERT OR REPLACE INTO daily_probe_cycles VALUES(?,?)', body['cycle'], json.dumps(body))
        return body

    def intent(self, state='DISPATCHED', oid=None, request=ENTRY):
        self.sql('INSERT OR REPLACE INTO daily_native_intents VALUES(?,?,?)', request, state, oid)

    def proofs(self):
        return [json.loads(r[0]) for r in self.sql('SELECT body FROM daily_native_no_create')]

    def state_of(self, request=ENTRY):
        return self.sql('SELECT state, original_order_id FROM daily_native_intents WHERE request_id=?', request)


class Prove(Base):
    def test_dispatched_intent_without_order_becomes_no_create_with_a_proof(self):
        for phase in PHASES:
            with self.subTest(phase):
                self.setUp()
                self.cycle(); self.intent()
                self.rt.account = Mock()
                self.assertIs(self.rt.prove_no_create(ENTRY, phase), True)
                self.assertEqual(self.proofs(), [dict(request_id=ENTRY, cycle_id='C1', phase=phase,
                                                      config_sha256='CFG', run_id='R1', at='2026-12-01T01:00:30Z')])
                self.assertEqual(self.state_of(), [('NO_CREATE', None)])
                self.rt.lease.verify.assert_called_once_with()
                c, request, reason = self.rt.account.abort.call_args.args
                self.assertIsInstance(c, sqlite3.Connection)
                self.assertEqual((request, reason), (ENTRY, 'ORIGINAL_DAILY_NO_CREATE:' + phase))

    def test_unknown_phase_is_refused(self):
        self.cycle(); self.intent()
        with self.assertRaisesRegex(Blocked, '^known_no_create_phase_required$'):
            self.rt.prove_no_create(ENTRY, 'AFTER_CREATE')
        self.assertEqual((self.proofs(), self.state_of()), ([], [('DISPATCHED', None)]))

    def test_intent_past_dispatch_is_never_reset(self):
        for state, oid in (('DISPATCHED', 'o1'), ('CREATE_ATTEMPTED', None), ('BOUND', 'o1'),
                           ('NO_CREATE', None)):
            with self.subTest(state=state, oid=oid):
                self.setUp()
                self.cycle(); self.intent(state, oid)
                self.rt.account = Mock()
                self.assertIs(self.rt.prove_no_create(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE'), False)
                self.assertEqual((self.proofs(), self.state_of()), ([], [(state, oid)]))
                self.rt.account.abort.assert_not_called()

    def test_missing_intent_is_proved_only_at_the_first_authorization(self):
        self.cycle()
        self.assertIs(self.rt.prove_no_create(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE'), False)
        self.assertEqual(self.proofs(), [])
        self.assertIs(self.rt.prove_no_create(ENTRY, 'BEFORE_NATIVE_AUTHORIZATION'), True)
        self.assertEqual([p['phase'] for p in self.proofs()], ['BEFORE_NATIVE_AUTHORIZATION'])
        self.assertEqual(self.state_of(), [])

    def test_exactly_one_marked_cycle_is_required(self):
        cases = dict(
            no_cycle=(None, 'no_create_exact_cycle_required'),
            two_cycles=('two', 'no_create_exact_cycle_required'),
            not_waiting=(dict(status='ENTRY_PENDING'), 'no_create_original_dispatch_required'),
            not_dispatched=(dict(entry_dispatched=False), 'no_create_original_dispatch_required'),
            dispatched_as_one=(dict(entry_dispatched=1), 'no_create_original_dispatch_required'),
            other_config=(dict(config_sha256='OLD'), 'no_create_original_dispatch_required'))
        for name, (change, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.intent()
                self.rt.account = Mock()
                if change == 'two':
                    self.cycle(); self.cycle(cycle='C2')
                elif change is not None:
                    self.cycle(**change)
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.rt.prove_no_create(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE')
                self.assertEqual((self.proofs(), self.state_of()), ([], [('DISPATCHED', None)]))
                self.rt.account.abort.assert_not_called()

    def test_first_proof_is_kept(self):
        self.cycle(); self.intent()
        self.sql('INSERT INTO daily_native_no_create VALUES(?,?)', ENTRY, json.dumps(dict(phase='EARLIER')))
        self.assertIs(self.rt.prove_no_create(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE'), True)
        self.assertEqual(self.proofs(), [dict(phase='EARLIER')])
        self.assertEqual(self.state_of(), [('NO_CREATE', None)])

    def test_failed_account_abort_rolls_the_proof_back(self):
        self.cycle(); self.intent()
        self.rt.account = Mock()
        self.rt.account.abort.side_effect = RuntimeError('permit')
        with self.assertRaises(RuntimeError):
            self.rt.prove_no_create(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE')
        self.assertEqual((self.proofs(), self.state_of()), ([], [('DISPATCHED', None)]))


class Finalize(Base):
    def prove(self, phase='FINAL_ENTRY_GATE_BEFORE_CREATE', **kw):
        body = dict(request_id=ENTRY, cycle_id='C1', phase=phase, config_sha256='CFG', run_id='R1')
        body.update(kw)
        self.sql('INSERT OR REPLACE INTO daily_native_no_create VALUES(?,?)', ENTRY, json.dumps(body))

    def ready(self):
        self.cycle(); self.intent('NO_CREATE'); self.prove()
        self.sql('INSERT INTO executor_reservations VALUES(?,?,?)', 'C1', 'A1', 'W1')
        self.sql('INSERT INTO executor_reservations VALUES(?,?,?)', 'C1', 'A1', 'W2')
        self.sql('INSERT INTO executor_reservations VALUES(?,?,?)', 'C1', 'A2', 'W1')
        self.sql('INSERT INTO executor_reservations VALUES(?,?,?)', 'C0', 'A1', 'W1')

    def stored(self):
        return json.loads(self.sql('SELECT body FROM daily_probe_cycles WHERE cycle=?', 'C1')[0][0])

    def state(self):
        return json.loads(self.sql('SELECT body FROM daily_probe_state')[0][0])

    def finalize(self):
        return self.rt.finalize_no_create(dict(entry_id=ENTRY, status='ENTRY_INTENT'))

    def test_proved_no_create_rejects_the_cycle_and_frees_its_reservation(self):
        self.ready()
        self.trades.append(dict(enter_tag='ordinary'))
        result = self.finalize()
        expected = dict(CYCLE, status='REJECTED', reason='CONFIRMED_NO_CREATE:FINAL_ENTRY_GATE_BEFORE_CREATE',
                        diagnostic_cycles=0)
        self.assertEqual(result, expected)
        self.assertEqual(self.stored(), expected)
        self.assertEqual(sorted(self.sql('SELECT * FROM executor_reservations')),
                         [('C0', 'A1', 'W1'), ('C1', 'A1', 'W2'), ('C1', 'A2', 'W1')])
        self.assertEqual(self.state(), dict(enabled=True, next_slot='2026-12-02T01:00:00Z'))
        self.rt.lease.verify.assert_called_once_with()
        self.rt.writer.collect.assert_called_once_with('STATE', self.rt.binding)

    def test_missing_intent_is_also_finalized(self):
        self.cycle(); self.prove(phase='BEFORE_NATIVE_AUTHORIZATION')
        self.assertEqual(self.finalize()['status'], 'REJECTED')

    def test_schedule_stops_when_the_command_is_disabled_or_unreadable(self):
        for command in (dict(enabled=False), dict(enabled=1), RuntimeError('gone')):
            with self.subTest(command=command):
                self.setUp(); self.ready()
                if isinstance(command, Exception):
                    self.rt.command.side_effect = command
                else:
                    self.rt.command.return_value = command
                self.assertEqual(self.finalize()['status'], 'REJECTED')
                self.assertEqual(self.state(), dict(enabled=False, next_slot=None))
        self.setUp(); self.ready()
        self.sql('UPDATE daily_probe_state SET body=?', encoded(dict(enabled=False, next_slot=None)))
        self.finalize()
        self.assertEqual(self.state(), dict(enabled=False, next_slot=None))

    def test_terminal_zero_fill_records_its_order(self):
        self.cycle(); self.intent('NO_FILL', 'o1')
        self.prove(phase='LIVE_VENUE_TERMINAL_ZERO_FILL', original_order_id='o1')
        result = self.finalize()
        self.assertEqual((result['status'], result['reason'], result['entry_order_id']),
                         ('REJECTED', 'LIVE_VENUE_TERMINAL_ZERO_FILL', 'o1'))

    def test_nothing_changes_unless_every_condition_holds(self):
        def other_order():
            self.intent('NO_FILL', 'o2')
        cases = dict(
            no_entry=lambda: None,
            no_proof=lambda: self.sql('DELETE FROM daily_native_no_create'),
            trade_of_entry=lambda: self.trades.append(dict(enter_tag=ENTRY)),
            no_cycle=lambda: self.sql('DELETE FROM daily_probe_cycles'),
            intent_bound=lambda: self.intent('BOUND', 'o1'),
            intent_dispatched=lambda: self.intent('DISPATCHED'),
            no_create_with_order=lambda: self.intent('NO_CREATE', 'o1'),
            no_fill_without_its_phase=lambda: self.intent('NO_FILL', None),
            zero_fill_other_order=lambda: (self.prove(phase='LIVE_VENUE_TERMINAL_ZERO_FILL',
                                                      original_order_id='o1'), other_order()),
            cycle_moved_on=lambda: self.cycle(status='ENTRY_PENDING'))
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp(); self.ready()
                self.trades.append(dict(enter_tag='other'))
                change()
                before = (self.sql('SELECT * FROM daily_probe_cycles'), self.state(),
                          sorted(self.sql('SELECT * FROM executor_reservations')))
                given = dict(entry_id=ENTRY, status='ENTRY_INTENT') if name != 'no_entry' else dict(status='IDLE')
                self.assertIs(self.rt.finalize_no_create(given), given)
                self.assertEqual((self.sql('SELECT * FROM daily_probe_cycles'), self.state(),
                                  sorted(self.sql('SELECT * FROM executor_reservations'))), before)

    def test_changed_identity_is_refused(self):
        cases = dict(
            cycle_entry=lambda: self.cycle(entry_id='other'),
            proof_config=lambda: self.prove(config_sha256='OLD'),
            cycle_config=lambda: self.cycle(config_sha256='OLD'),
            journal_config=lambda: setattr(self.rt.journal, 'config_sha256', 'NEW'),
            run=lambda: self.prove(run_id='R0'))
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp(); self.ready()
                change()
                with self.assertRaisesRegex(Blocked, '^no_create_identity_changed$'):
                    self.finalize()
                self.assertEqual(self.stored()['status'], 'ENTRY_INTENT')
                self.assertEqual(len(self.sql('SELECT * FROM executor_reservations')), 4)


if __name__ == '__main__':
    unittest.main()
