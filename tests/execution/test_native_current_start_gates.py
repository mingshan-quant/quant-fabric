"""Native supervisor _start_current_test branch by branch with stand-in collaborators: the maintenance fence, the
first start's reservation, the LIVE restart of an existing unit, and an already running unit, each with its exact
reason and with no command sent after a refusal. No engine, venue or order."""
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import account_native_root as AR, native_recovery_v1 as R
from producer.contract_v1 import ContractError

PACKAGE = 'a' * 64


class Start(unittest.TestCase):
    mode = 'DRYRUN'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.control = self.root / PACKAGE / 'control'
        self.control.mkdir(parents=True)
        self.db = self.root / 'consumer.sqlite3'
        self.record = dict(mode=self.mode, run_id=('live-' if self.mode == 'LIVE' else 'dry-') + '1' * 32,
                           package_sha256=PACKAGE)
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, status TEXT)')
            c.execute("INSERT INTO runs VALUES(?, 'PREPARED')", (PACKAGE,))
        self.plan = {'unit': 'qf-native-fixture.service', 'plan_sha256': 'b' * 64, 'argv': ['FIXED_START']}
        self.proof = {'schema': 'native_current_TEST_runtime_v1', 'value': 1}
        self.events = []
        self.s = SimpleNamespace(
            consumer=SimpleNamespace(directory=self.root, connect=lambda: sqlite3.connect(self.db)), net_worker=None,
            _preflight=Mock(side_effect=lambda *a: self.events.append('preflight')),
            _inspect=Mock(return_value=None),
            _command=Mock(side_effect=lambda argv: self.events.append(('command', tuple(argv))) or SimpleNamespace(returncode=0)),
            _live_firewall_for_quiet_start=Mock(side_effect=lambda base: self.events.append(('quiet_firewall', base))),
            _firewall=Mock(side_effect=lambda: self.events.append('firewall')),
            _existing_live_management=Mock(return_value=True),
            _wait_for_verified_unit=Mock(side_effect=lambda plan: self.events.append('verified') or {'verified': True}),
            _net_worker_directory=lambda record: self.root / PACKAGE / 'control' / 'live-net-worker-fixture')
        self.config = self.root / 'native_live_runtime.json'
        self.cfg = {'preflight': {'schema': 'native_current_LIVE_runtime_v1'}}
        for target, name, value in (
                (N, 'CONFIG', self.config), (N, '_configuration', lambda: self.cfg),
                (N, '_read', lambda path, **kwargs: Path(path).read_bytes()),
                (R, '_quiet', lambda supervisor, record: self.events.append('quiet')),
                (AR, 'ordinary_slot', lambda consumer, record, c: self.events.append('slot'))):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def attempt(self):
        return self.control / 'native_current_start_attempt.json'

    def raw(self, **change):
        return N._json(dict({'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE', 'run_id': self.record['run_id'],
                             'package_sha256': PACKAGE, 'plan_sha256': self.plan['plan_sha256'],
                             'preflight_sha256': N.sha256(N._json(self.proof))}, **change))

    def start(self):
        return N.NativeSupervisor._start_current_test(self.s, self.record, self.plan, self.proof)

    def refused(self, reason):
        with self.assertRaises(ContractError) as caught:
            self.start()
        self.assertEqual(str(caught.exception), reason)

    def status(self):
        with sqlite3.connect(self.db) as c:
            return c.execute('SELECT status FROM runs WHERE digest=?', (PACKAGE,)).fetchone()[0]

    def set_status(self, value):
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE runs SET status=?', (value,))

    def commands(self):
        return [e for e in self.events if isinstance(e, tuple) and e[0] == 'command']


class FirstStart(Start):
    def test_a_prepared_run_is_reserved_then_started_once(self):
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.events, ['preflight', 'quiet', 'slot', ('command', ('FIXED_START',)), 'verified', 'slot'])
        self.assertEqual(self.attempt().read_bytes(), self.raw())
        self.assertEqual(self.attempt().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.status(), 'STARTING')
        self.s._preflight.assert_called_once_with(self.record, self.plan, self.proof)
        self.s._inspect.assert_called_once_with(self.plan['unit'])
        self.s._live_firewall_for_quiet_start.assert_not_called()
        self.assertTrue((self.root / 'single_bot.lock').exists())

    def test_the_single_writer_lock_is_held_through_the_gates(self):
        held = []

        def probe(*a):
            with open(self.root / 'single_bot.lock', 'a') as other:
                try:
                    fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
                else:
                    held.append(False)
                    fcntl.flock(other.fileno(), fcntl.LOCK_UN)
        self.s._preflight.side_effect = probe
        self.s._wait_for_verified_unit.side_effect = lambda plan: probe() or {'verified': True}
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(held, [True, True])
        probe()
        self.assertEqual(held, [True, True, False])

    def test_a_refused_preflight_sends_nothing(self):
        self.s._preflight.side_effect = ContractError('native_preflight_hash_mismatch')
        self.refused('native_preflight_hash_mismatch')
        self.assertFalse(self.attempt().exists())
        self.s._inspect.assert_not_called()

    def test_only_a_prepared_test_run_may_be_reserved(self):
        for status in ('STARTING', 'RUNNING', 'UNVERIFIED', 'STOPPED'):
            with self.subTest(status=status):
                self.set_status(status)
                self.events.clear()
                self.refused('native_current_start_reservation_CAS')
                self.assertEqual(self.commands(), [])
                self.attempt().unlink()

    def test_an_earlier_test_attempt_is_inspect_only(self):
        self.attempt().write_bytes(self.raw())
        self.refused('native_current_start_unknown_inspect_only')
        self.assertEqual(self.events, ['preflight'])

    def test_an_engine_upgrade_attempt_needs_its_own_recovery(self):
        (self.control / 'native_engine_upgrade_start_attempt.json').write_text('{}')
        self.refused('native_current_old_start_requires_same_run_recovery')
        self.assertEqual(self.events, ['preflight'])

    def test_a_failed_launch_is_inspect_only(self):
        self.s._command.side_effect = lambda argv: self.events.append(('command', tuple(argv))) or SimpleNamespace(returncode=1)
        self.refused('native_current_start_unknown_inspect_only')
        self.assertEqual(len(self.commands()), 1)
        self.s._wait_for_verified_unit.assert_not_called()

    def test_a_refused_quiet_or_slot_check_writes_no_attempt(self):
        for target, name in ((R, '_quiet'), (AR, 'ordinary_slot')):
            with self.subTest(name=name), patch.object(target, name, side_effect=ContractError(name)):
                self.refused(name)
                self.assertFalse(self.attempt().exists())
                self.assertEqual(self.status(), 'PREPARED')
                self.assertEqual(self.commands(), [])


class LiveFirstStart(Start):
    mode = 'LIVE'

    def test_live_reserves_from_any_open_status_and_restores_the_firewall_first(self):
        for status in ('PREPARED', 'STARTING', 'RUNNING', 'UNVERIFIED'):
            with self.subTest(status=status):
                self.set_status(status)
                self.events.clear()
                self.assertEqual(self.start(), {'verified': True})
                self.assertEqual(self.events, ['preflight', 'quiet', 'slot', ('quiet_firewall', self.root / PACKAGE),
                                               ('command', ('FIXED_START',)), 'verified', 'slot'])
                self.assertEqual(self.status(), 'STARTING')
        self.set_status('STOPPED')
        self.refused('native_current_start_reservation_CAS')

    def test_live_may_repeat_only_the_same_attempt(self):
        self.attempt().write_bytes(self.raw())
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.attempt().read_bytes(), self.raw())
        self.attempt().write_bytes(self.raw(plan_sha256='9' * 64))
        self.events.clear()
        self.refused('native_live_same_start_binding')
        self.assertEqual(self.commands(), [])

    def test_a_live_maintenance_selection_fences_the_ordinary_start(self):
        self.config.write_text('{}')
        for schema in N.LIVE_GENERATION_SCHEMAS:
            with self.subTest(schema=schema):
                self.cfg = {'preflight': {'schema': schema}}
                self.refused('native_live_maintenance_predecessor_fenced')
                self.assertEqual(self.events, [])
        self.cfg = {'preflight': {'schema': 'native_current_LIVE_runtime_v1'}}
        self.assertEqual(self.start(), {'verified': True})

    def test_a_net_worker_reserves_in_its_own_generation(self):
        self.s.net_worker = 'e' * 64
        directory = self.s._net_worker_directory(self.record)
        directory.mkdir()
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual((directory / 'start.json').read_bytes(), self.raw())
        self.assertFalse(self.attempt().exists())


class FenceOnlyForLive(Start):
    def test_a_test_start_ignores_a_live_maintenance_selection(self):
        self.config.write_text('{}')
        self.cfg = {'preflight': {'schema': N.LIVE_MAINTENANCE_SCHEMA}}
        self.assertEqual(self.start(), {'verified': True})


class LiveRestart(Start):
    mode = 'LIVE'

    def setUp(self):
        super().setUp()
        self.s._inspect.return_value = {'ActiveState': 'failed', 'LoadState': 'loaded'}
        self.attempt().write_bytes(self.raw())
        self.set_status('RUNNING')

    def test_the_same_unit_is_reset_and_started_after_quiet_and_firewall_checks(self):
        self.assertEqual(self.start(), {'verified': True})
        unit = self.plan['unit']
        self.assertEqual(self.events, ['preflight', 'quiet', 'firewall',
                                       ('command', ('/usr/bin/systemctl', 'reset-failed', unit)),
                                       ('command', ('/usr/bin/systemctl', 'start', unit)), 'verified', 'slot'])
        self.s._existing_live_management.assert_not_called()
        self.assertEqual(self.status(), 'RUNNING')

    def test_a_restart_needs_the_same_attempt(self):
        self.attempt().write_bytes(self.raw(preflight_sha256='9' * 64))
        self.refused('native_live_same_start_binding')
        self.assertEqual(self.events, ['preflight'])

    def test_a_failed_systemctl_start_is_inspect_only(self):
        self.s._command.side_effect = lambda argv: self.events.append(('command', tuple(argv))) or SimpleNamespace(
            returncode=1 if argv[1] == 'start' else 0)
        self.refused('native_live_restart_unknown_inspect')
        self.s._wait_for_verified_unit.assert_not_called()

    def test_a_management_restart_is_checked_again_under_the_lock(self):
        fault = self.control / 'native_supervisor_fault.json'
        fault.write_text(json.dumps({'existing_management_restart': True}))
        self.assertEqual(self.start(), {'verified': True})
        self.s._existing_live_management.assert_called_once_with(self.record, self.s._inspect.return_value, self.proof)
        self.s._existing_live_management.return_value = False
        self.events.clear()
        self.refused('native_management_duty_changed')
        self.assertEqual(self.commands(), [])
        for value in ({'existing_management_restart': 1}, {'existing_management_restart': False}, {}):
            with self.subTest(fault=value):
                fault.write_text(json.dumps(value))
                self.s._existing_live_management.reset_mock()
                self.assertEqual(self.start(), {'verified': True})
                self.s._existing_live_management.assert_not_called()


class Running(Start):
    def setUp(self):
        super().setUp()
        self.s._inspect.return_value = {'ActiveState': 'active'}
        self.attempt().write_bytes(self.raw())

    def test_an_active_unit_with_the_same_attempt_is_only_verified(self):
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.events, ['preflight', 'verified', 'slot'])

    def test_an_inactive_test_unit_or_a_changed_attempt_is_refused(self):
        self.attempt().write_bytes(self.raw(run_id='dry-' + '9' * 32))
        self.refused('native_current_existing_unit_or_attempt_changed')
        self.attempt().write_bytes(self.raw())
        for state in ('failed', 'inactive', 'activating'):
            with self.subTest(state=state):
                self.s._inspect.return_value = {'ActiveState': state}
                self.refused('native_current_existing_unit_or_attempt_changed')
        self.assertEqual(self.commands(), [])


if __name__ == '__main__':
    unittest.main()
