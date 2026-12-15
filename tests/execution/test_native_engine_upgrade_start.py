"""Native supervisor _start_upgrade_fixed with stand-in collaborators: the isolated history reference and its two
guards, the attempt record, one start command, the verify, and the final STARTING CAS, each refusal with its exact
reason and with nothing sent after it. No engine, venue or order."""
import fcntl
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import account_native_root as AR
from producer.contract_v1 import ContractError

PACKAGE = 'c' * 64


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / PACKAGE / 'control').mkdir(parents=True)
        self.db = self.root / 'consumer.sqlite3'
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, status TEXT)')
            c.execute("INSERT INTO runs VALUES(?, 'PREPARED')", (PACKAGE,))
        self.record = {'mode': 'DRYRUN', 'run_id': 'dry-' + '2' * 32, 'package_sha256': PACKAGE}
        self.plan = {'unit': 'qf-native-upgrade.service', 'plan_sha256': 'd' * 64, 'argv': ['FIXED_UPGRADE_START']}
        self.proof = {'schema': 'native_current_TEST_runtime_v1', 'value': 2}
        self.history = {'schema_version': 3, 'stream': 'fixture'}
        self.events = []
        self.active = {'ActiveState': 'active', 'LoadState': 'loaded'}
        self.rows = [None, self.active]
        self.s = SimpleNamespace(
            consumer=SimpleNamespace(directory=self.root, connect=lambda: sqlite3.connect(self.db)),
            limits=SimpleNamespace(uid=4242),
            _preflight=Mock(side_effect=lambda *a: self.events.append('preflight')),
            _inspect=Mock(side_effect=lambda unit: self.events.append(('inspect', unit)) or self.rows.pop(0)),
            _command=Mock(side_effect=lambda argv: self.events.append(('command', tuple(argv))) or SimpleNamespace(returncode=0)),
            _verify_unit=Mock(side_effect=lambda row, plan: self.events.append(('verify', row['ActiveState'])) or {'verified': True}))
        for name, value in (
                ('_isolated_reference', Mock(side_effect=lambda consumer, record: self.events.append('reference') or self.history)),
                ('_isolated_history_guard', Mock(side_effect=self.guard)),
                ('_isolated_stream_root', Mock(side_effect=lambda c, record, history: self.events.append(('stream', c.in_transaction))))):
            p = patch.object(AR, name, value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        p = patch.object(N, '_read', lambda path, **kwargs: Path(path).read_bytes())
        p.start()
        self.addCleanup(p.stop)

    def guard(self, consumer, record, c, history, *, stage, uid):
        self.events.append(('guard', stage, uid, c.in_transaction))

    def attempt(self):
        return self.root / PACKAGE / 'control' / 'native_engine_upgrade_start_attempt.json'

    def raw(self, **change):
        return N._json(dict({'schema_version': 1, 'reason': 'ENGINE_UPGRADE', 'run_id': self.record['run_id'],
                             'package_sha256': PACKAGE, 'plan_sha256': self.plan['plan_sha256'],
                             'preflight_sha256': N.sha256(N._json(self.proof))}, **change))

    def start(self):
        return N.NativeSupervisor._start_upgrade_fixed(self.s, self.record, self.plan, self.proof)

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
        return [e for e in self.events if e[0] == 'command']


class FreshStart(Upgrade):
    def test_one_start_between_the_two_guards_then_the_starting_cas(self):
        self.assertEqual(self.start(), {'verified': True})
        unit = self.plan['unit']
        self.assertEqual(self.events, [
            'reference', ('guard', 'native_slot', 4242, True), 'preflight', ('inspect', unit),
            ('command', ('FIXED_UPGRADE_START',)), ('inspect', unit), ('verify', 'active'),
            ('guard', 'after_start', 4242, True), ('stream', True)])
        self.assertEqual(self.attempt().read_bytes(), self.raw())
        self.assertEqual(self.attempt().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.status(), 'STARTING')
        self.s._preflight.assert_called_once_with(self.record, self.plan, self.proof)
        self.s._verify_unit.assert_called_once_with(self.active, self.plan)
        for call in self._isolated_history_guard.call_args_list:
            self.assertIs(call.args[0], self.s.consumer)
            self.assertIs(call.args[1], self.record)
            self.assertIs(call.args[3], self.history)
        self._isolated_reference.assert_called_once_with(self.s.consumer, self.record)
        self.assertIs(self._isolated_stream_root.call_args.args[1], self.record)
        self.assertIs(self._isolated_stream_root.call_args.args[2], self.history)

    def test_the_single_writer_lock_spans_the_send(self):
        held = []

        def probe():
            with open(self.root / 'single_bot.lock', 'a') as other:
                try:
                    fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
                else:
                    held.append(False)
                    fcntl.flock(other.fileno(), fcntl.LOCK_UN)
        self.s._command.side_effect = lambda argv: probe() or SimpleNamespace(returncode=0)
        self.start()
        probe()
        self.assertEqual(held, [True, False])

    def test_only_a_version_three_reference_may_upgrade(self):
        for history in (None, {'schema_version': 2}, {'schema_version': '3'}):
            with self.subTest(history=history):
                self.history = history
                self.events.clear()
                self.refused('engine_upgrade_reference3_required')
                self.assertEqual(self.events, ['reference'])

    def test_a_refused_slot_guard_or_preflight_writes_no_attempt(self):
        self._isolated_history_guard.side_effect = ContractError('isolated_history_changed')
        self.refused('isolated_history_changed')
        self.s._preflight.assert_not_called()
        self._isolated_history_guard.side_effect = self.guard
        self.s._preflight.side_effect = ContractError('native_preflight_hash_mismatch')
        self.refused('native_preflight_hash_mismatch')
        self.s._inspect.assert_not_called()
        self.assertFalse(self.attempt().exists())
        self.assertEqual(self.commands(), [])

    def test_an_earlier_attempt_without_a_unit_is_inspect_only(self):
        self.attempt().write_bytes(self.raw())
        self.refused('engine_upgrade_start_unknown_inspect_only')
        self.assertEqual(self.commands(), [])

    def test_a_failed_start_is_inspect_only(self):
        self.s._command.side_effect = lambda argv: self.events.append(('command',)) or SimpleNamespace(returncode=3)
        self.refused('engine_upgrade_start_unknown_inspect_only')
        self.assertEqual(self.s._inspect.call_count, 1)
        self.s._verify_unit.assert_not_called()
        self.assertEqual(self.status(), 'PREPARED')

    def test_a_refused_verify_or_after_start_guard_leaves_the_status(self):
        self.s._verify_unit.side_effect = ContractError('native_unit_identity')
        self.refused('native_unit_identity')
        self.assertNotIn(('guard', 'after_start', 4242, True), self.events)
        self.assertEqual(self.status(), 'PREPARED')

    def test_an_after_start_guard_refusal_skips_the_cas(self):
        def guard(consumer, record, c, history, *, stage, uid):
            if stage == 'after_start':
                raise ContractError('isolated_history_after_start')
        self._isolated_history_guard.side_effect = guard
        self.refused('isolated_history_after_start')
        self._isolated_stream_root.assert_not_called()
        self.assertEqual(self.status(), 'PREPARED')

    def test_the_starting_cas_accepts_only_open_statuses(self):
        for status, ok in (('PREPARED', True), ('STARTING', True), ('RUNNING', True),
                           ('UNVERIFIED', False), ('STOPPED', False)):
            with self.subTest(status=status):
                self.set_status(status)
                if self.attempt().exists():
                    self.attempt().unlink()
                self.rows = [None, self.active]
                if ok:
                    self.assertEqual(self.start(), {'verified': True})
                    self.assertEqual(self.status(), 'STARTING')
                else:
                    self.refused('engine_upgrade_starting_CAS_changed')
                    self.assertEqual(self.status(), status)


class ExistingUnit(Upgrade):
    def setUp(self):
        super().setUp()
        self.rows = [self.active]
        self.attempt().write_bytes(self.raw())

    def test_an_active_unit_with_the_same_attempt_is_verified_without_a_send(self):
        self.set_status('RUNNING')
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.commands(), [])
        self.assertEqual(self.s._inspect.call_count, 1)
        self.s._verify_unit.assert_called_once_with(self.active, self.plan)
        self.assertEqual(self.status(), 'STARTING')

    def test_an_inactive_unit_or_a_changed_attempt_is_refused(self):
        for state in ('failed', 'inactive', 'activating'):
            with self.subTest(state=state):
                self.rows = [{'ActiveState': state}]
                self.refused('engine_upgrade_existing_unit_or_attempt_changed')
        for change in ({'reason': 'CURRENT_TEST_PACKAGE'}, {'plan_sha256': '9' * 64},
                       {'preflight_sha256': '8' * 64}, {'run_id': 'dry-' + '3' * 32}):
            with self.subTest(change=change):
                self.attempt().write_bytes(self.raw(**change))
                self.rows = [self.active]
                self.refused('engine_upgrade_existing_unit_or_attempt_changed')
        self.assertEqual(self.commands(), [])
        self.s._verify_unit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
