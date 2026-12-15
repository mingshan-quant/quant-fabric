"""qf-live off() and the checks on() makes before it touches any ledger."""
from contextlib import contextmanager
import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from executor import live_ctl as L

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
PACKAGE = '1' * 64
RUN = 'live-' + 'a' * 32
COMMIT = 'c' * 40


class Stop(Exception):
    pass


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.now = NOW
        self.log = []
        self.reader = Reader(self)
        self.c = L.Controller(self.root, clock=lambda: self.now, run=lambda argv: self.log.append(('run', tuple(argv))),
                              reader_factory=self.reader.make)
        self.c.cfg.mkdir(parents=True)
        self.gate_path = self.root / '14_ledgers/research_live_consumer_v1' / PACKAGE / 'control/entry_gate.json'
        self.worker = self.gate_path.with_name('owner_live_switch.json')
        self.deploy = {'source_commit': COMMIT, 'credentials_file': '/cred', 'credentials_identity': 'ident'}
        self.generation = None

        def read(path, owner, limit=None):
            self.log.append(('read', Path(path).name, owner, limit))
            return json.loads(Path(path).read_text())

        def atomic(path, value, mode=None):
            self.log.append(('atomic', Path(path).name, copy.deepcopy(value), mode))
            Path(path).write_text(json.dumps(value))

        def raw(path, value):
            self.log.append(('gate', Path(path).name, copy.deepcopy(value)))

        @contextmanager
        def lock(controller, blocking=True):
            self.log.append('lock')
            try:
                yield
            finally:
                self.log.append('unlock')

        def consumer(*a, **k):
            self.log.append('consumer')
            raise Stop()
        for name, value in (('read_fixed', read), ('atomic', atomic), ('Consumer', consumer)):
            p = patch.object(L, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (('lock', lock), ('status', lambda controller: 'STATUS'),
                            ('deployment', lambda controller: self.log.append('deployment') or dict(self.deploy)),
                            ('intake_ready', lambda controller, commit: self.log.append(('intake', commit))),
                            ('maintenance_generation', lambda controller, value: self.generation)):
            p = patch.object(L.Controller, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch('executor.freqtrade_supervisor._atomic', raw)
        p.start()
        self.addCleanup(p.stop)

    def switch(self, **fields):
        body = {'schema_version': 1, 'enabled': False, 'manage_existing': False, 'phase': 'OFF'}
        body.update(fields)
        self.c.switch.write_text(json.dumps(body))
        return body

    def writes(self):
        return [entry for entry in self.log if type(entry) is tuple and entry[0] in ('atomic', 'gate', 'run')]


class Reader:
    def __init__(self, test):
        self.test = test
        self.venue = {'observed_at': '2026-12-16T02:59:50Z', 'modes_ok': True, 'positions': [], 'open_orders': []}
        self.perms = {'futures': True, 'read': True}

    def make(self, credentials, *, credential_identity):
        self.test.log.append(('reader', credentials, credential_identity))
        return self

    def require_no_conditional_orders(self):
        self.test.log.append('conditional')

    def snapshot(self):
        self.test.log.append('snapshot')
        return copy.deepcopy(self.venue)

    def permissions(self):
        return dict(self.perms)


class Off(Base):
    def test_off_ends_new_entries_but_keeps_managing(self):
        self.switch(enabled=True, manage_existing=True, phase='ON', run_id=RUN, package_sha256=PACKAGE, source_commit=COMMIT)
        self.gate_path.parent.mkdir(parents=True)
        self.gate_path.write_text(json.dumps({'new_entries_allowed': True, 'reconciliation': 'PASS'}))
        self.assertEqual(self.c.off(), 'STATUS')
        expected = {'schema_version': 1, 'enabled': False, 'manage_existing': True, 'phase': 'OFF_MANAGING', 'run_id': RUN,
                    'package_sha256': PACKAGE, 'source_commit': COMMIT, 'at': NOW.isoformat()}
        self.assertEqual(self.writes(), [
            ('atomic', 'live_switch.json', expected, None),
            ('atomic', 'owner_live_switch.json', {k: expected[k] for k in ('schema_version', 'enabled', 'source_commit',
                                                                           'run_id', 'package_sha256')}, 0o444),
            ('gate', 'entry_gate.json', {'new_entries_allowed': False, 'reconciliation': 'PASS'})])
        self.assertEqual(self.log[0], 'lock')
        self.assertEqual(self.log[-1], 'unlock')
        self.assertIn(('read', 'entry_gate.json', 0, 50000), self.log)
        self.assertIn(('read', 'live_switch.json', 0, None), self.log)

    def test_off_without_managed_positions_is_plain_off(self):
        self.switch(enabled=True, manage_existing=False, phase='ON')
        self.c.off()
        self.assertEqual(self.writes(), [('atomic', 'live_switch.json', {'schema_version': 1, 'enabled': False,
                         'manage_existing': False, 'phase': 'OFF', 'at': NOW.isoformat()}, None)])

    def test_off_with_a_package_but_no_gate_writes_only_the_switches(self):
        self.switch(enabled=True, manage_existing=False, phase='ON', run_id=RUN, package_sha256=PACKAGE, source_commit=COMMIT)
        self.worker.parent.mkdir(parents=True)
        self.c.off()
        self.assertEqual([entry[1] for entry in self.writes()], ['live_switch.json', 'owner_live_switch.json'])
        self.assertEqual(self.writes()[0][2]['phase'], 'OFF')

    def test_off_with_no_switch_file_still_records_off(self):
        self.c.off()
        self.assertEqual(self.writes(), [('atomic', 'live_switch.json', {'schema_version': 1, 'enabled': False,
                         'manage_existing': False, 'phase': 'OFF', 'at': NOW.isoformat()}, None)])


class OnManaged(Base):
    def setUp(self):
        super().setUp()
        self.body = self.switch(enabled=False, manage_existing=True, phase='OFF_MANAGING', run_id=RUN,
                                package_sha256=PACKAGE, source_commit=COMMIT)
        self.worker.parent.mkdir(parents=True)

    def refused(self, reason):
        with self.assertRaises(ValueError) as caught:
            self.c.on()
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.log[-1], 'unlock')

    def test_resume_reloads_then_turns_on_then_starts_the_parent(self):
        self.assertEqual(self.c.on(), 'STATUS')
        on = dict(self.body, enabled=True, phase='ON', at=NOW.isoformat())
        self.assertEqual(self.writes(), [
            ('run', ('/usr/bin/systemctl', 'daemon-reload')),
            ('atomic', 'live_switch.json', on, None),
            ('atomic', 'owner_live_switch.json', {k: on[k] for k in ('schema_version', 'enabled', 'source_commit', 'run_id',
                                                                     'package_sha256')}, 0o444),
            ('run', ('/usr/bin/systemctl', 'start', L.PARENT))])
        self.assertNotIn('consumer', self.log)
        self.assertEqual(self.log[0], 'lock')

    def test_resume_from_on_is_allowed(self):
        self.switch(**dict(self.body, enabled=True, phase='ON'))
        self.c.on()
        self.assertEqual(self.writes()[1][2]['phase'], 'ON')

    def test_resume_refuses_a_new_release_or_an_interrupted_transition(self):
        self.deploy['source_commit'] = 'd' * 40
        self.refused('active_release_migration_required')
        self.deploy['source_commit'] = COMMIT
        for phase in ('OFF', 'STOP_TEST_INTENT', None):
            self.setUp()
            self.switch(**dict(self.body, phase=phase))
            with self.subTest(phase=phase):
                self.refused('interrupted_transition_inspect')

    def test_resume_without_a_source_commit_is_a_migration(self):
        body = dict(self.body)
        del body['source_commit']
        self.switch(**body)
        self.refused('active_release_migration_required')

    def test_the_morning_window_and_maintenance_block_any_start(self):
        for minutes in (0, 30, 59):
            self.now = datetime(2026, 12, 15, 21, 30, tzinfo=timezone.utc) + timedelta(minutes=minutes)
            with self.subTest(minutes=minutes):
                self.refused('WAIT_0630_0730_JST')
                self.assertNotIn('deployment', self.log)
        self.now = datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc)
        self.c.on()
        self.setUp()
        self.now = datetime(2026, 12, 15, 21, 29, 59, tzinfo=timezone.utc)
        self.c.on()
        self.setUp()
        self.generation = 'f' * 64
        self.refused('maintenance_exit_only')
        self.assertNotIn('deployment', self.log)


class OnFresh(Base):
    def setUp(self):
        super().setUp()
        self.switch()

    def refused(self, reason):
        with self.assertRaises(ValueError) as caught:
            self.c.on()
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.assertEqual(self.writes(), [])
        self.assertNotIn('consumer', self.log)

    def test_a_clean_account_reaches_the_ledgers(self):
        with self.assertRaises(Stop):
            self.c.on()
        steps = [entry if type(entry) is str else entry[0] for entry in self.log]
        self.assertEqual(steps, ['lock', 'read', 'deployment', 'intake', 'reader', 'conditional', 'snapshot', 'consumer', 'unlock'])
        self.assertIn(('intake', COMMIT), self.log)
        self.assertIn(('reader', '/cred', 'ident'), self.log)
        self.assertEqual(self.writes(), [])

    def test_only_a_plain_off_switch_may_start_fresh(self):
        for phase in ('OFF_MANAGING', 'ON', 'STOP_TEST_INTENT'):
            self.setUp()
            self.switch(phase=phase)
            with self.subTest(phase=phase):
                self.refused('interrupted_transition_inspect')
                self.assertNotIn('intake', [e[0] for e in self.log if type(e) is tuple])

    def test_the_exchange_observation_must_be_fresh(self):
        for observed, ok in (('2026-12-16T03:00:00Z', True), ('2026-12-16T02:59:40Z', True), ('2026-12-16T02:59:39Z', False),
                             ('2026-12-16T03:00:01Z', False), ('2026-12-16T02:59:59+00:00', True)):
            self.setUp()
            self.reader.venue['observed_at'] = observed
            with self.subTest(observed=observed):
                if ok:
                    with self.assertRaises(Stop):
                        self.c.on()
                else:
                    self.refused('exchange_observation_stale')

    def test_every_permission_and_both_modes_are_required(self):
        self.reader.perms['read'] = False
        self.refused('exchange_permissions_or_modes')
        self.setUp()
        self.reader.venue['modes_ok'] = False
        self.refused('exchange_permissions_or_modes')

    def test_the_account_must_hold_nothing_unmanaged(self):
        self.reader.venue['positions'] = [{'symbol': 'BTCUSDT'}]
        self.refused('unmanaged_exchange_exposure')
        self.setUp()
        self.reader.venue['open_orders'] = [{'id': 1}]
        self.refused('unmanaged_exchange_exposure')

    def test_conditional_orders_stop_before_the_snapshot(self):
        def refuse():
            self.log.append('conditional')
            raise ValueError('conditional_orders_present')
        self.reader.require_no_conditional_orders = refuse
        with self.assertRaises(ValueError):
            self.c.on()
        self.assertNotIn('snapshot', self.log)


if __name__ == '__main__':
    unittest.main()
