"""qf-live on() from a plain OFF switch: profile, candidate, runtime, stopping the test writer and the switch to live."""
from contextlib import contextmanager
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from executor import live_ctl as L
from producer.contract_v1 import canonical, sha256

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
COMMIT = 'c' * 40
OLD = '0' * 64
OLDRUN = 'test-' + 'b' * 32
NEW = '1' * 64
RUN = 'live-' + 'a' * 32
SUPPORT = ('a.py', 'executor/b.py')


@dataclass(frozen=True)
class Limits:
    uid: int
    release_root: str = ''
    collector_source_sha256: str = ''
    local_preflight_sha256: str = ''


class Switchover(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.log = []
        self.c = L.Controller(self.root, clock=lambda: NOW, run=lambda argv: self.log.append(('run', tuple(argv))),
                              reader_factory=lambda *a, **k: Reader(), systemd_directory=self.root / 'systemd')
        self.c.cfg.mkdir(parents=True)
        (self.root / 'systemd').mkdir()
        self.c.switch.write_text(json.dumps({'schema_version': 1, 'enabled': False, 'manage_existing': False, 'phase': 'OFF'}))
        (self.c.cfg / 'native_runtime.json').write_text(json.dumps({'selected_package_sha256': OLD}))
        self.release = self.root / 'release'
        (self.release / 'executor').mkdir(parents=True)
        (self.release / 'executor/freqtrade_supervisor.py').write_bytes(b'collector')
        self.oldbase = self.root / '14_ledgers/research_consumer_v1' / OLD
        (self.oldbase / 'control').mkdir(parents=True)
        (self.oldbase / 'control/entry_gate.json').write_text(json.dumps({'new_entries_allowed': True, 'reconciliation': 'PASS'}))
        (self.root / '14_ledgers/research_live_consumer_v1' / NEW / 'control').mkdir(parents=True)
        self.profile = self.release / 'live-profile.json'
        self.deploy = {'source_commit': COMMIT, 'release_root': str(self.release), 'credentials_file': '/cred',
                       'credentials_identity': 'ident', 'limits': {'uid': 65532}}
        self.snaps = [{'trades': [], 'orders': []}, {'trades': [], 'orders': []}]
        self.selected = {'package_sha256': NEW, 'run_id': RUN, 'new_entries_allowed': True}
        test = self

        class Consumer:
            def __init__(self, intake, directory):
                self.intake, self.directory = intake, Path(directory)
                test.log.append(('consumer', self.directory.name))

            def prepare(self, digest):
                test.log.append(('prepare', digest))
                return {'package_sha256': digest, 'run_id': OLDRUN, 'execution_profile': {'name': 'fixed'}}

            def _authoritative(self, record):
                return dict(record, authoritative=self.directory.name)

            def check_live_selection(self, digest, *, now):
                test.log.append(('check_live_selection', digest, now))

        class Supervisor:
            def __init__(self, consumer, limits):
                test.log.append(('supervisor', consumer.directory.name, limits))

            def plan(self, record):
                return {'unit': 'qf-native-' + record['run_id'] + '.service'}

        def read(path, owner, limit=None):
            test.log.append(('read', Path(path).name, owner, limit))
            return json.loads(Path(path).read_text())

        def atomic(path, value, mode=None):
            test.log.append(('atomic', Path(path).name, copy.deepcopy(value)))
            Path(path).write_text(json.dumps(value))

        def raw_atomic(path, value):
            test.log.append(('gate', str(Path(path).relative_to(test.root)), copy.deepcopy(value)))

        def build(release, support, live):
            test.log.append(('build', Path(release), Path(support), live))
            for name in SUPPORT:
                (support / name).parent.mkdir(parents=True, exist_ok=True)
                (support / name).write_bytes(name.encode())

        def collect(directory, record):
            test.log.append(('collect', Path(directory).parent.name, record['run_id'], record.get('authoritative')))
            return test.snaps.pop(0)

        def candidate(consumer, profile, now, rejected, *, execution_mode):
            test.log.append(('candidate', consumer.directory.name, Path(profile).name, now, rejected, execution_mode))
            return copy.deepcopy(test.selected)

        @contextmanager
        def selection(root):
            test.log.append('selection_lock')
            try:
                yield
            finally:
                test.log.append('selection_unlock')

        @contextmanager
        def lock(controller, blocking=True):
            yield
        replacements = dict(
            read_fixed=read, atomic=atomic, _atomic=raw_atomic, Consumer=Consumer, Intake=lambda path: ('intake', Path(path).name),
            collect_native=collect, build=build, LIVE_SUPPORT=SUPPORT, _candidate=candidate, NativeLimits=Limits,
            NativeSupervisor=Supervisor, _prepare_state=lambda supervisor, record: test.log.append(('prepare_state', record['run_id'], record.get('authoritative'))),
            runtime_configuration=lambda record, plan, limits: {'proof': plan['unit'], 'collector': limits.collector_source_sha256},
            selection_lock=selection, _quiet=lambda supervisor, record: test.log.append(('quiet', record['run_id'])),
            publish=lambda path, raw, mode: test.log.append(('publish', Path(path), raw, mode)),
            is_dynamic=lambda saved: 'account_policy' in saved,
            validate_policy=lambda policy: test.log.append(('validate_policy', policy)),
            dynamic_policy=lambda: {'policy': 'dynamic'}, MINIMUM_ENTRY_SIZING='MIN')
        for name, value in replacements.items():
            p = patch.object(L, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (('lock', lock), ('status', lambda controller: 'STATUS'),
                            ('deployment', lambda controller: dict(test.deploy)),
                            ('intake_ready', lambda controller, commit: None)):
            p = patch.object(L.Controller, name, value)
            p.start()
            self.addCleanup(p.stop)

    def body(self, **extra):
        support = self.release / 'live-input-support'
        body = {'schema_version': 1, 'environment': 'LIVE', 'exchange': 'binance', 'account_id': 'owner-binance-usdm',
                'source_commit': COMMIT, 'signal_ttl_seconds': 60, 'daily_diagnostic': True, 'legacy_run_ids': [],
                'support_directory': str(support), 'support_sha256': {name: sha256(name.encode()) for name in SUPPORT},
                'execution_profile': {'name': 'fixed'}, 'credentials_file': '/cred', 'credentials_identity': 'ident',
                'live_switch_file': str(self.c.switch)}
        body.update(extra)
        return body

    def writes(self):
        return [entry for entry in self.log if type(entry) is tuple and entry[0] in ('atomic', 'gate', 'run', 'publish', 'quiet')]

    def refused(self, reason):
        with self.assertRaises(ValueError) as caught:
            self.c.on()
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.assertEqual([entry for entry in self.writes() if entry[1] != 'live-profile.json'], [])

    def test_a_clean_switchover_follows_the_fixed_order(self):
        self.addCleanup(os.umask, os.umask(0o022))
        self.assertEqual(self.c.on(), 'STATUS')
        record = dict(self.selected, authoritative='research_live_consumer_v1')
        limits = Limits(uid=65532, release_root=str(self.release), collector_source_sha256=sha256(b'collector'))
        proof = {'proof': 'qf-native-' + RUN + '.service', 'collector': sha256(b'collector')}
        limits = Limits(uid=65532, release_root=str(self.release), collector_source_sha256=sha256(b'collector'),
                        local_preflight_sha256=sha256(canonical(proof)))
        event = {'schema_version': 1, 'enabled': False, 'manage_existing': False, 'phase': 'STOP_TEST_INTENT',
                 'source_commit': COMMIT, 'run_id': RUN, 'package_sha256': NEW, 'at': NOW.isoformat()}
        live = dict(event, enabled=True, manage_existing=True, phase='ON')
        text = ('[Service]\nEnvironment=QF_EXECUTION_ENVIRONMENT=LIVE\nEnvironment=PYTHONPATH=' + str(self.release)
                + '\nExecStart=\nExecStart=' + str(self.root / '06_services/cloud-hub-api/venv/bin/python')
                + ' -s -B -m executor.freqtrade_native_supervisor --supervise-fixed\n')
        self.assertEqual(self.writes(), [
            ('atomic', 'live-profile.json', self.body(account_policy={'policy': 'dynamic'}, entry_sizing='MIN')),
            ('atomic', 'native_live_runtime.json', {'selected_package_sha256': NEW, 'limits': {
                'uid': 65532, 'release_root': str(self.release), 'collector_source_sha256': sha256(b'collector'),
                'local_preflight_sha256': sha256(canonical(proof))}, 'preflight': proof}),
            ('atomic', 'live_switch.json', event),
            ('run', ('/usr/bin/systemctl', 'stop', L.PARENT)),
            ('gate', '14_ledgers/research_consumer_v1/' + OLD + '/control/entry_gate.json', {'new_entries_allowed': False, 'reconciliation': 'PASS'}),
            ('run', ('/usr/bin/systemctl', 'stop', 'qf-native-' + OLDRUN + '.service')),
            ('quiet', RUN),
            ('publish', self.root / 'systemd' / (L.PARENT + '.d') / 'live.conf', text.encode(), 0o644),
            ('run', ('/usr/bin/systemctl', 'daemon-reload')),
            ('atomic', 'live_switch.json', live),
            ('atomic', 'owner_live_switch.json', {k: live[k] for k in ('schema_version', 'enabled', 'source_commit', 'run_id',
                                                                       'package_sha256')}),
            ('run', ('/usr/bin/systemctl', 'start', L.PARENT))])
        self.assertEqual((self.root / 'systemd' / (L.PARENT + '.d')).stat().st_mode & 0o777, 0o755)
        steps = [entry if type(entry) is str else entry[0] for entry in self.log]
        lock = steps.index('selection_lock')
        self.assertEqual(steps[lock:lock + 4], ['selection_lock', 'check_live_selection', 'atomic', 'selection_unlock'])
        self.assertIn(('check_live_selection', NEW, NOW), self.log)
        self.assertIn(('candidate', 'research_live_consumer_v1', 'live-profile.json', NOW, {}, 'LIVE'), self.log)
        self.assertIn(('prepare', OLD), self.log)
        self.assertIn(('read', 'native_runtime.json', 0, 50000), self.log)
        self.assertIn(('read', 'entry_gate.json', 0, 50000), self.log)
        self.assertIn(('prepare_state', RUN, 'research_live_consumer_v1'), self.log)
        self.assertIn(('build', self.release, self.release / 'live-input-support', True), self.log)
        self.assertEqual([e for e in self.log if e[0] == 'collect'],
                         [('collect', OLD, OLDRUN, 'research_consumer_v1'), ('collect', OLD, OLDRUN, 'research_consumer_v1')])
        supervisor = [e for e in self.log if e[0] == 'supervisor']
        self.assertEqual(supervisor, [('supervisor', 'research_live_consumer_v1', Limits(
            uid=65532, release_root=str(self.release), collector_source_sha256=sha256(b'collector')))])
        self.assertEqual([e[1] for e in self.log if e[0] == 'consumer'], ['research_consumer_v1', 'research_live_consumer_v1'])

    def test_the_test_writer_must_be_flat_first(self):
        for snap in ({'trades': [{'is_open': True}], 'orders': []}, {'trades': [], 'orders': [{'ft_is_open': True}]}):
            self.setUp()
            self.snaps[0] = snap
            with self.subTest(snap=snap):
                self.refused('WAIT_TEST_FLAT')
                self.assertFalse(self.profile.exists())
        self.setUp()
        self.snaps[0] = {'trades': [{'is_open': False}], 'orders': [{'ft_is_open': False}]}
        self.c.on()

    def test_existing_support_is_reused(self):
        support = self.release / 'live-input-support'
        for name in SUPPORT:
            (support / name).parent.mkdir(parents=True, exist_ok=True)
            (support / name).write_bytes(name.encode())
        self.c.on()
        self.assertNotIn('build', [e[0] for e in self.log])

    def test_a_saved_profile_must_match_what_would_be_written(self):
        saved = self.body(account_policy={'policy': 'saved'}, entry_sizing='SAVED')
        self.profile.write_text(json.dumps(saved))
        self.c.on()
        self.assertNotIn('live-profile.json', [e[1] for e in self.writes()])
        self.assertIn(('validate_policy', {'policy': 'saved'}), self.log)
        self.setUp()
        self.profile.write_text(json.dumps(self.body(account_policy={'policy': 'saved'})))
        self.c.on()
        self.setUp()
        self.profile.write_text(json.dumps(self.body()))
        self.c.on()
        self.assertNotIn('validate_policy', [e[0] for e in self.log])
        for change in (dict(source_commit='d' * 40), dict(execution_profile={'name': 'other'}),
                       dict(support_sha256={}), dict(extra=1)):
            self.setUp()
            self.profile.write_text(json.dumps(self.body(**change)))
            with self.subTest(change=change):
                self.refused('prepared_profile_changed')

    def test_a_verified_unexpired_candidate_is_required(self):
        self.selected = None
        self.refused('no_eligible_verified_candidate')
        self.setUp()
        self.selected['new_entries_allowed'] = False
        self.refused('candidate_expired')

    def test_a_fill_after_the_stop_resumes_the_test_writer(self):
        self.snaps[1] = {'trades': [], 'orders': [{'ft_is_open': True}]}
        with self.assertRaises(ValueError) as caught:
            self.c.on()
        self.assertEqual(str(caught.exception), 'qf_live_TEST_RACING_FILL_RESUMED')
        self.assertEqual(self.writes()[-3:], [
            ('atomic', 'live_switch.json', {'schema_version': 1, 'enabled': False, 'manage_existing': False, 'phase': 'OFF'}),
            ('run', ('/usr/bin/systemctl', 'start', 'qf-native-' + OLDRUN + '.service')),
            ('run', ('/usr/bin/systemctl', 'start', L.PARENT))])
        self.assertNotIn('quiet', [e[0] for e in self.log])
        self.assertNotIn('publish', [e[0] for e in self.log])
        self.setUp()
        self.snaps[1] = {'trades': [{'is_open': True}], 'orders': []}
        with self.assertRaises(ValueError):
            self.c.on()


class Reader:
    def require_no_conditional_orders(self):
        pass

    def snapshot(self):
        return {'observed_at': '2026-12-16T02:59:55Z', 'modes_ok': True, 'positions': [], 'open_orders': []}

    def permissions(self):
        return {'read': True}


if __name__ == '__main__':
    unittest.main()
