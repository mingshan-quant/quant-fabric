"""An entry is admitted only for the current run and, in TEST, its selected source.

AccountGate._entry_reason first hands an incident gate's entries to the
incident, then requires the writer's run to be the RUNNING run of its package
and its record to name the same run, package, strategy, mode and pair. A TEST
entry source chosen for the writer must be carried unchanged by every entry
signalled at or after its selection, and once the writer's run has expired an
entry continues only under authority version 1 with a held position observed.
Each case breaks one input while every other input stays valid.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import AccountGate, GateError, digest, encoded, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY  # noqa: E402

PAIR = 'ETH/USDT:USDT'
WRITER, WRITER_PACKAGE = 'run-writer', 'a' * 64
CHOSEN, CHOSEN_PACKAGE = 'run-chosen', 'b' * 64
VERSION = 'c' * 40
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


class EntryRunAndSource(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        self.now = NOW
        self.writer = dict(run_id=WRITER, package_sha256=WRITER_PACKAGE, strategy_class='Fixture', mode='DRYRUN',
                           pairs=[PAIR], expires_at=stamp(NOW + timedelta(minutes=2)))
        self.chosen = dict(run_id=CHOSEN, package_sha256=CHOSEN_PACKAGE, mode='DRYRUN',
                           expires_at=stamp(NOW + timedelta(minutes=10)))
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.put_run(WRITER_PACKAGE, WRITER, 'RUNNING', self.writer)
        self.put_run(CHOSEN_PACKAGE, CHOSEN, 'PREPARED', self.chosen)
        self.choice = dict(writer_run_id=WRITER, run_id=CHOSEN, package_sha256=CHOSEN_PACKAGE,
                           prepared_sha256=digest(self.chosen), expires_at=self.chosen['expires_at'],
                           selected_at=stamp(NOW - timedelta(seconds=30)), entry_authority_version=1)
        self.gate = self.make_gate()
        self.serial = 0

    def make_gate(self, incident=None):
        return AccountGate(self.path, environment='TEST', exchange='binance', account_id='fixture',
                           policy=dict(LEGACY_POLICY), clock=lambda: self.now, incident=incident)

    def put_run(self, package, run_id, status, record):
        with sqlite3.connect(self.path) as c:
            c.execute('DELETE FROM runs WHERE digest=?', (package,))
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (package, run_id, status, encoded(record)))

    def observe(self, margin='0'):
        self.gate.observe_account(dict(environment='TEST', exchange='binance', account_id='fixture',
            source_kind='SIMULATOR_ALL_RUNS', source_sha256='d' * 64, observed_at=stamp(self.now),
            equity='500', position_margin=margin, pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION))

    def select(self, choice):
        with self.gate.tx() as c:
            state = self.gate._state(c)
            state['entry_source'] = choice
            self.gate._save(c, state)

    def entry(self, *, signal_at=None, source='choice', **change):
        self.serial += 1
        body = dict(intent_id=f'intent-{self.serial}', client_order_id=f'qf-{self.serial}',
                    signal_id=f'signal-{self.serial}', signal_at=stamp(signal_at or self.now), run_id=WRITER,
                    package_sha256=WRITER_PACKAGE, execution_version=VERSION, strategy_id='Fixture', pair=PAIR,
                    notional='10', leverage='1')
        if source == 'choice':
            body['entry_source'] = dict(self.choice)
        elif source is not None:
            body['entry_source'] = source
        body.update(change)
        return self.gate.reserve_intent(body)

    def reason(self, **kwargs):
        return self.entry(**kwargs).get('reason')

    def assertReserved(self, **kwargs):
        result = self.entry(**kwargs)
        self.assertEqual((result['state'], result.get('reason')), ('RESERVED', 'PASS'))

    # --- the selected TEST entry source -----------------------------------

    def test_selected_source_reserves(self):
        self.observe()
        self.select(self.choice)
        self.assertReserved()

    def test_writer_without_a_selection_needs_no_source(self):
        self.observe()
        self.assertReserved(source=None)

    def test_writer_with_a_selection_must_carry_it(self):
        self.observe()
        self.select(self.choice)
        self.assertEqual(self.reason(source=None), 'ENTRY_SOURCE_NOT_SELECTED')
        self.assertEqual(self.reason(source=dict(self.choice, selected_at=stamp(NOW - timedelta(seconds=29)))),
                         'ENTRY_SOURCE_NOT_SELECTED')

    def test_a_selection_for_another_writer_is_not_this_entrys(self):
        self.observe()
        other = dict(self.choice, writer_run_id='run-other')
        self.select(other)
        self.assertEqual(self.reason(source=other), 'ENTRY_SOURCE_NOT_SELECTED')
        self.assertReserved(source=None)

    def test_signal_may_not_predate_the_selection(self):
        self.observe()
        self.select(self.choice)
        selected = NOW - timedelta(seconds=30)
        self.assertEqual(self.reason(signal_at=selected - timedelta(seconds=1)), 'ENTRY_SOURCE_NOT_SELECTED')
        self.assertReserved(signal_at=selected)

    def test_expired_writer_continues_only_under_version_one_with_a_held_position(self):
        self.now = NOW + timedelta(minutes=2)  # exactly the writer run's expiry
        self.select(self.choice)
        self.observe()
        self.assertEqual(self.reason(), 'HELD_TEST_POSITION_NOT_OBSERVED')
        self.now += timedelta(seconds=1)
        self.observe(margin='5')
        self.assertReserved()

    def test_expired_writer_under_another_authority_version_is_refused(self):
        self.now = NOW + timedelta(minutes=2)
        changed = dict(self.choice, entry_authority_version=2)
        self.select(changed)
        self.observe(margin='5')
        self.assertEqual(self.reason(source=changed), 'RUN_BINDING_OR_EXPIRY_CHANGED')

    def test_writer_run_just_before_expiry_needs_no_held_position(self):
        self.now = NOW + timedelta(minutes=2) - timedelta(milliseconds=1)
        self.select(dict(self.choice, entry_authority_version=2))
        self.observe()
        self.assertReserved(source=dict(self.choice, entry_authority_version=2))

    def test_expired_writer_without_a_selection_is_refused_even_for_a_net_target(self):
        # Only a LIVE net target may outlive its run; a TEST one with a checker installed may not.
        self.now = NOW + timedelta(minutes=2)
        self.gate = AccountGate(self.path, environment='TEST', exchange='binance', account_id='fixture',
                                policy=dict(LEGACY_POLICY), clock=lambda: self.now,
                                live_target_order_check=lambda *args: self.fail('no net target check in TEST'))
        self.observe()
        self.assertEqual(self.reason(source=None), 'RUN_BINDING_OR_EXPIRY_CHANGED')
        plan = {'live_target_order': {'action': 'OPEN'}}
        self.assertEqual(self.reason(source=None, position_plan=plan), 'RUN_BINDING_OR_EXPIRY_CHANGED')

    # --- the writer's current run -----------------------------------------

    def test_package_must_map_to_this_running_writer_run(self):
        self.observe()
        self.assertEqual(self.reason(source=None, package_sha256='e' * 64), 'RUN_NOT_CURRENT_AUTHORITATIVE')
        self.put_run(WRITER_PACKAGE, 'run-elsewhere', 'RUNNING', self.writer)
        self.assertEqual(self.reason(source=None), 'RUN_NOT_CURRENT_AUTHORITATIVE')
        self.put_run(WRITER_PACKAGE, WRITER, 'STOPPED', self.writer)
        self.assertEqual(self.reason(source=None), 'RUN_NOT_CURRENT_AUTHORITATIVE')

    def test_run_record_must_name_this_run_package_strategy_mode_and_pair(self):
        self.observe()
        for change in (dict(run_id='run-elsewhere'), dict(package_sha256='e' * 64), dict(strategy_class='Other'),
                       dict(mode='LIVE'), dict(pairs=['BTC/USDT:USDT'])):
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                self.put_run(WRITER_PACKAGE, WRITER, 'RUNNING', dict(self.writer, **change))
                self.assertEqual(self.reason(source=None), 'RUN_BINDING_OR_EXPIRY_CHANGED')
        self.put_run(WRITER_PACKAGE, WRITER, 'RUNNING', self.writer)
        self.assertReserved(source=None)

    # --- an incident gate ---------------------------------------------------

    def test_incident_gate_judges_reserves_at_the_reserve_checkpoint(self):
        calls = []

        def entry_reason(gate, c, body, notional, leverage, executing, checkpoint):
            calls.append((body['intent_id'], executing, checkpoint))
            return 'INCIDENT_FIXTURE'

        self.gate = self.make_gate(SimpleNamespace(entry_reason=entry_reason))
        self.observe()
        self.assertEqual(self.reason(source=None), 'INCIDENT_FIXTURE')
        self.assertEqual(calls, [('intent-1', False, 'reserve')])
        with self.assertRaises(GateError):
            self.entry()


if __name__ == '__main__':
    unittest.main()
