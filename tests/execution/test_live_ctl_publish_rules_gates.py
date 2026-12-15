"""qf-live publish_rules: every refusal before the Root book is touched, and the order of the publishing steps."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

from executor import live_ctl as L

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
PACKAGE = '1' * 64
RUN = 'live-' + 'a' * 32
COMMIT = 'c' * 40


class Publish(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = L.Controller(self.root, clock=lambda: NOW, run=None, reader_factory=object)
        self.ledger = self.root / '14_ledgers'
        self.live = self.ledger / 'research_live_consumer_v1'
        self.base = self.live / PACKAGE
        (self.base / 'control').mkdir(parents=True)
        (self.base / 'state').mkdir()
        (self.ledger / 'research_intake_v1').mkdir(parents=True)
        self.c.cfg.mkdir(parents=True)
        self.databases = [self.live / 'consumer.sqlite3', self.ledger / 'research_intake_v1/intake.sqlite3']
        for path in self.databases + [self.live / 'single_bot.lock']:
            path.write_bytes(b'')
            os.chmod(path, 0o644)
        self.runs = self.root / 'runs.sqlite3'
        self.writer = {'run_id': RUN, 'package_sha256': PACKAGE, 'execution_commission_read': None,
                       'account_gate_scope': {'source_commit': COMMIT, 'entry_sizing': L.MINIMUM_ENTRY_SIZING}}
        with closing(sqlite3.connect(self.runs)) as c, c:
            c.execute('CREATE TABLE runs(digest TEXT, run_id TEXT, status TEXT, record TEXT)')
            c.execute('INSERT INTO runs VALUES(?,?,?,?)', (PACKAGE, RUN, 'RUNNING', json.dumps(self.writer)))
        self.switch = {'schema_version': 1, 'enabled': True, 'manage_existing': True, 'phase': 'ON', 'run_id': RUN,
                       'package_sha256': PACKAGE, 'source_commit': COMMIT}
        self.runtime = {'selected_package_sha256': PACKAGE, 'limits': {'uid': 65532},
                        'preflight': {'package_sha256': PACKAGE, 'run_id': RUN, 'schema': 'native_current_LIVE_runtime_v1',
                                      'live_net_worker_sha256': 'n' * 64}}
        self.loaded = {'live_rule_input_reader_v1': True, 'live_rule_native_validation_v1': True,
                       'live_target_native_permit_v1': True}
        self.gate = {'reconciliation': 'PASS', 'new_entries_allowed': True}
        self.steps = []
        self.patches()

    def patches(self):
        files = {self.c.switch: lambda: self.switch, self.c.cfg / 'native_live_runtime.json': lambda: self.runtime,
                 self.base / 'state/loaded_runtime.json': lambda: self.loaded,
                 self.base / 'control/entry_gate.json': lambda: self.gate}
        self.c.switch.write_text('{}')

        def read(path, owner, limit=None):
            path = Path(path)
            self.steps.append(('read', path.name, owner))
            return json.loads(json.dumps(files[path]()))

        real_lstat, real_fstat = Path.lstat, os.fstat

        def as_owner(st, uid):
            values = list(st)
            values[4] = uid
            return os.stat_result(values + [st.st_atime, st.st_mtime, st.st_ctime])
        self.root_paths = set(self.databases)

        def lstat(path):
            st = real_lstat(path)
            return as_owner(st, 0 if path in self.root_paths else 1000)
        self.lock_root = True

        def fstat(fd):
            st = real_fstat(fd)
            try:
                name = os.readlink('/proc/self/fd/%d' % fd)
            except OSError:
                return st
            if name != str(self.live / 'single_bot.lock'):
                return st
            return as_owner(st, 0 if self.lock_root else 1000)

        test = self

        class Consumer:
            def __init__(self, intake, directory):
                test.steps.append(('consumer', Path(directory)))

            def connect(self):
                return sqlite3.connect(test.runs)

            def _authoritative(self, record):
                return record

        self.supervisor = Mock()
        self.supervisor.limits.uid = 65532
        self.supervisor.plan.return_value = {'unit': 'qf-live.service'}
        self.supervisor.check_loaded_process.side_effect = lambda *a: self.steps.append(('loaded_check',))
        self.root_book = Mock()
        self.root_book.stage_rule_revision.side_effect = lambda *a, **k: self.steps.append(('stage', a, k)) or {
            'writer_run_id': RUN, 'writer_package_sha256': PACKAGE, 'revision': 3, 'revision_sha256': 'r' * 64, 'rules': []}
        self.root_book.publish_rule_inputs.side_effect = lambda gate, revision: self.steps.append(('publish', gate['reconciliation']))
        self.atomics = []

        @contextmanager
        def nothing(*a, **k):
            yield
        for target, kwargs in ((L, dict(read_fixed=Mock(side_effect=read), selection_lock=nothing, Consumer=Consumer,
                                         Intake=Mock(), NativeLimits=lambda **kw: kw, is_dynamic=lambda scope: True,
                                         NativeSupervisor=Mock(return_value=self.supervisor))),):
            for name, value in kwargs.items():
                p = patch.object(target, name, value)
                p.start()
                self.addCleanup(p.stop)
        for name, value in (('executor.account_native_client.check_entry_control', lambda writer, gate, now: self.steps.append(('gate_check',))),
                            ('executor.live_account_v1.LiveAccountRoot', Mock(return_value=self.root_book)),
                            ('executor.freqtrade_supervisor._atomic', lambda path, body: self.atomics.append((Path(path).name, body)))):
            p = patch(name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(L.Controller, 'lock', nothing)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(Path, 'lstat', lstat)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(L.os, 'fstat', fstat)
        p.start()
        self.addCleanup(p.stop)

    def publish(self, *, run=RUN, previous=None, **kwargs):
        return self.c.publish_rules(run, previous, ['p'], **kwargs)

    def refused(self, reason, **kwargs):
        self.root_book.reset_mock()
        self.atomics.clear()
        with self.assertRaises(ValueError) as caught:
            self.publish(**kwargs)
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.root_book.publish_rule_inputs.assert_not_called()
        self.assertEqual(self.atomics, [])

    def test_a_plain_publish_reports_the_revision(self):
        got = self.publish(previous='9' * 64)
        self.assertEqual(got, {'writer_run_id': RUN, 'writer_package_sha256': PACKAGE, 'revision': 3, 'revision_sha256': 'r' * 64})
        kinds = [s[0] for s in self.steps if s[0] != 'read']
        self.assertEqual(kinds, ['consumer', 'loaded_check', 'gate_check', 'stage', 'loaded_check', 'gate_check', 'publish'])
        self.assertEqual(self.steps[[s[0] for s in self.steps].index('stage')][2],
                         {'expected_previous': '9' * 64, 'validation_method': None})
        self.assertEqual(self.atomics, [])
        owners = {(s[1], s[2]) for s in self.steps if s[0] == 'read'}
        self.assertEqual(owners, {('live_switch.json', 0), ('native_live_runtime.json', 0), ('loaded_runtime.json', 65532),
                                  ('entry_gate.json', 0)})
        self.supervisor._verify_unit.assert_called_once_with(self.supervisor._inspect.return_value, {'unit': 'qf-live.service'})
        self.supervisor._inspect.assert_called_once_with('qf-live.service')
        L.NativeSupervisor.assert_called_once()
        self.assertEqual(L.NativeSupervisor.call_args.kwargs, {'net_worker': 'n' * 64})

    def test_the_caller_names_the_writer_and_the_previous_revision(self):
        for run in ('live-' + 'a' * 31, 'live-' + 'A' * 32, 'dry-' + 'a' * 32, 'live-' + 'a' * 32 + 'x'):
            with self.subTest(run=run):
                self.refused('rule_writer_identity', run=run)
        for previous in ('9' * 63, '9' * 65, 'G' * 64, ''):
            with self.subTest(previous=previous):
                self.refused('rule_previous_identity', previous=previous)

    def test_the_switch_must_be_the_on_live_writer(self):
        for change in (dict(enabled=False), dict(manage_existing=False), dict(phase='OFF_MANAGING'),
                       dict(run_id='live-' + 'b' * 32), dict(package_sha256='Z' * 64)):
            self.switch.update(change)
            with self.subTest(change=change):
                self.refused('rule_original_live_writer_required')
            self.setUp()

    def test_the_runtime_must_be_the_ordinary_live_runtime_for_this_writer(self):
        for change in (dict(selected_package_sha256='2' * 64), dict(preflight=dict(self.runtime['preflight'], package_sha256='2' * 64)),
                       dict(preflight=dict(self.runtime['preflight'], run_id='live-' + 'b' * 32)),
                       dict(preflight=dict(self.runtime['preflight'], schema='native_live_maintenance_ft11_v1'))):
            self.runtime.update(change)
            with self.subTest(change=change):
                self.refused('rule_original_ordinary_runtime_required')
            self.setUp()

    def test_both_databases_must_be_protected_plain_files(self):
        for database in self.databases:
            self.root_paths.discard(database)
            with self.subTest(database=database.name, case='owner'):
                self.refused('rule_original_database_required')
            self.root_paths.add(database)
            os.chmod(database, 0o664)
            with self.subTest(database=database.name, case='mode'):
                self.refused('rule_original_database_required')
            os.chmod(database, 0o646)
            with self.subTest(database=database.name, case='other'):
                self.refused('rule_original_database_required')
            os.chmod(database, 0o644)
            os.link(database, self.root / 'extra')
            with self.subTest(database=database.name, case='links'):
                self.refused('rule_original_database_required')
            os.unlink(self.root / 'extra')
        moved = self.root / 'real.sqlite3'
        os.replace(self.databases[0], moved)
        os.symlink(moved, self.databases[0])
        self.root_paths.add(self.databases[0])
        self.refused('rule_original_database_required')
        self.setUp()
        intake = self.ledger / 'research_intake_v1'
        os.replace(intake, self.root / 'intake_elsewhere')
        os.symlink(self.root / 'intake_elsewhere', intake)
        self.refused('rule_original_database_required')

    def test_the_single_bot_lock_is_protected_and_free(self):
        lock = self.live / 'single_bot.lock'
        self.lock_root = False
        self.refused('rule_original_single_bot_lock')
        self.lock_root = True
        os.chmod(lock, 0o664)
        self.refused('rule_original_single_bot_lock')
        os.chmod(lock, 0o644)
        os.link(lock, self.root / 'extra')
        self.refused('rule_original_single_bot_lock')
        os.unlink(self.root / 'extra')
        import fcntl
        with open(lock, 'rb') as held:
            fcntl.flock(held.fileno(), fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.publish()
        self.root_book.stage_rule_revision.assert_not_called()

    def test_the_writer_must_be_running_on_the_switch_source(self):
        for status in ('PREPARED', 'STOPPED'):
            with closing(sqlite3.connect(self.runs)) as c, c:
                c.execute('UPDATE runs SET status=?', (status,))
            with self.subTest(status=status):
                self.refused('rule_original_live_writer_required')
        with closing(sqlite3.connect(self.runs)) as c, c:
            c.execute("UPDATE runs SET status='RUNNING', run_id='other'")
        self.refused('rule_original_live_writer_required')
        self.setUp()
        self.switch['source_commit'] = 'd' * 40
        self.refused('rule_original_source_changed')

    def test_the_worker_must_read_rule_inputs(self):
        for value in (False, None, 1):
            self.loaded['live_rule_input_reader_v1'] = value
            with self.subTest(value=value):
                self.refused('rule_live_worker_reader_unavailable')
        self.root_book.stage_rule_revision.assert_not_called()

    def test_net_publishing_needs_the_net_consumer_and_policy(self):
        for kwargs in (dict(activate_net=True), dict(validation_method='METHOD')):
            for field in ('live_rule_native_validation_v1', 'live_target_native_permit_v1'):
                self.setUp()
                self.loaded[field] = None
                with self.subTest(kwargs=kwargs, field=field):
                    self.refused('rule_live_worker_net_consumer_unavailable', **kwargs)
            for change in (dict(entry_sizing='OTHER'), dict(dynamic=False)):
                self.setUp()
                if 'dynamic' in change:
                    L.is_dynamic = lambda scope: False
                else:
                    self.writer['account_gate_scope'].update(change)
                    self.rewrite()
                with self.subTest(kwargs=kwargs, change=change):
                    self.refused('rule_live_net_entry_policy_unavailable', **kwargs)
            self.setUp()
            self.writer['execution_commission_read'] = {'x': 1}
            self.rewrite()
            self.refused('rule_live_net_entry_policy_unavailable', **kwargs)
        self.setUp()
        self.loaded['live_rule_native_validation_v1'] = None
        self.assertEqual(self.publish()['revision'], 3)

    def rewrite(self):
        with closing(sqlite3.connect(self.runs)) as c, c:
            c.execute('UPDATE runs SET record=?', (json.dumps(self.writer),))

    def test_each_gate_must_pass_without_retirement(self):
        for change in (dict(reconciliation='UNVERIFIED'), dict(live_retirement={'a': 1}), dict(live_retirement_hold=True),
                       dict(live_retirement_error='x')):
            self.setUp()
            self.gate.update(change)
            with self.subTest(change=change):
                self.refused('rule_signed_retirement_or_reconciliation')
                self.root_book.stage_rule_revision.assert_not_called()
        self.setUp()
        self.gate.update(live_retirement=None, live_retirement_hold=False, live_retirement_error='')
        self.publish()
        self.setUp()
        original = self.root_book.stage_rule_revision.side_effect
        def stage_then_fail(*a, **k):
            self.gate['reconciliation'] = 'UNVERIFIED'
            return original(*a, **k)
        self.root_book.stage_rule_revision.side_effect = stage_then_fail
        self.refused('rule_signed_retirement_or_reconciliation')

    def test_validation_without_activation_needs_an_active_net_gate(self):
        self.refused('rule_live_net_activation_required', validation_method='METHOD')
        self.setUp()
        self.gate['live_rule_execution'] = 'SIGNED_NET_TARGET_V1'
        self.publish(validation_method='METHOD')
        stage = [s for s in self.steps if s[0] == 'stage'][0]
        self.assertEqual(stage[2]['validation_method'], 'METHOD')
        self.setUp()
        self.assertEqual(self.publish(activate_net=True, validation_method='METHOD')['revision'], 3)
        self.assertEqual([name for name, _ in self.atomics], ['live_rule_net_activation.json', 'entry_gate.json'])

    def test_activation_writes_the_activation_then_closes_entries_once(self):
        got = self.publish(activate_net=True)
        self.assertEqual(got['revision'], 3)
        self.assertEqual([name for name, _ in self.atomics], ['live_rule_net_activation.json', 'entry_gate.json'])
        self.assertEqual(self.atomics[0][1], {'schema_version': 1, 'run_id': RUN, 'package_sha256': PACKAGE, 'source_commit': COMMIT})
        self.assertEqual(self.atomics[1][1], dict(self.gate, live_rule_execution='SIGNED_NET_TARGET_V1', new_entries_allowed=False))
        self.assertEqual([s[0] for s in self.steps].count('gate_check'), 3)
        self.setUp()
        self.gate['live_rule_execution'] = 'SIGNED_NET_TARGET_V1'
        self.publish(activate_net=True)
        self.assertEqual([name for name, _ in self.atomics], ['live_rule_net_activation.json'])


if __name__ == '__main__':
    unittest.main()
