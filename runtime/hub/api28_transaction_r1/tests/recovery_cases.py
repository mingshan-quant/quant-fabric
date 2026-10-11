"""Isolated candidate tests: no SSH, systemctl, API imports, or production IO."""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'source/deploy_hub_api28_owner_r1.py'
SPEC = importlib.util.spec_from_file_location('guard_r3_candidate', SOURCE)
m = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = m
SPEC.loader.exec_module(m)


class Time:
    def __init__(self):
        self.value = 1800000000.0
        self.sleeps = []

    def clock(self):
        return self.value

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += seconds


class FakeHost:
    def __init__(self, fixture):
        self.f = fixture
        self.actions = []
        self.running = True
        self.starts = 0
        self.active_new = False
        self.busy = False
        self.race_claim = False
        self.fail_start_once = False
        self.fail_stop_once = False
        self.stale_new_heartbeat = False
        self.no_new_cron_ack = False
        self.bad_new_pid = False
        self.old_api_binding = False
        self.sample_calls = 0

    def unit(self, name):
        api = name in m.APIS
        pid = (100 + self.starts * 10 + m.APIS.index(name)) if api else (300 if name == m.DAEMON else 400)
        if api and not self.running:
            pid = 0
        owner = str(m.NEW_OWNER) if self.f.daemon.read_bytes() == self.f.payloads[self.f.daemon] else str(m.OLD_OWNER)
        owner_sha = m.NEW_OWNER_SHA if owner == str(m.NEW_OWNER) else m.OLD_OWNER_SHA
        start = str(m.LAUNCHERS[m.APIS.index(name)][0]) if api else str(m.BOOT) + ' --scope ' + str(m.SCOPE) + ' --scope-sha256 ' + m.SCOPE_SHA + ' --owner-scope ' + owner + ' --owner-scope-sha256 ' + owner_sha + ' --entry ' + str(m.ROOT / '10_scripts/self_operating_daemon.py')
        if api and self.running and self.active_new and self.bad_new_pid:
            self.sample_calls += 1
            pid += self.sample_calls
        return {'Id': name, 'LoadState': 'loaded', 'ActiveState': 'active' if pid else 'inactive',
                'SubState': 'running' if pid else 'dead', 'MainPID': str(pid), 'NRestarts': '0',
                'ExecMainStartTimestampMonotonic': str(pid * 10), 'InvocationID': str(pid),
                'ExecStart': start, 'NeedDaemonReload': 'no', 'ConsistsOf': '', 'BoundBy': '', 'PropagatesStopTo': ''}

    def action(self, action):
        self.actions.append(action)
        if action == 'stop':
            if self.fail_stop_once:
                self.fail_stop_once = False
                raise m.Refuse('simulated_stop_failure')
            self.running = False
        elif action == 'start':
            if self.fail_start_once:
                self.fail_start_once = False
                raise m.Refuse('simulated_start_failure')
            self.running = True
            self.starts += 1
            self.active_new = m.MAIN.read_bytes() == self.f.payloads[m.MAIN]
        else:
            assert action == 'daemon-reload'

    def proc_binding(self, unit):
        api = unit['Id'] in m.APIS
        new = api and self.active_new and not self.old_api_binding
        entry = (m.MAIN if unit['Id'] == m.APIS[0] else m.ROOT / '06_services/cloud-hub-api/venv/bin/uvicorn') if api else m.ROOT / '10_scripts/self_operating_daemon.py'
        if api:
            return m.api_binding(m.APIS.index(unit['Id']), new)
        return {'--scope': str(m.SCOPE), '--scope-sha256': m.SCOPE_SHA,
                '--owner-scope': str(m.DAEMON_LOADED_OWNER),
                '--owner-scope-sha256': m.DAEMON_LOADED_OWNER_SHA, '--entry': str(entry)}

    def workers(self, *, require_fresh=True):
        m.require(not self.busy, 'worker_current_task_or_claim')
        t = self.f.time.value - 1
        if self.active_new and self.stale_new_heartbeat:
            t = 1799999999
        return {'timestamp': datetime.fromtimestamp(t, timezone.utc).isoformat(),
                'worker_generation': 'observed-generation', 'runtime_pid': 4328,
                'canonical_authoritative': True, 'current_task': '', 'current_claim_id': ''}

    def recovery_exclusion(self):
        return self.workers(require_fresh=False)

    def no_window_claims(self, since):
        m.require(not self.race_claim, 'claim_during_maintenance_window')

    def cron_reload(self, since):
        return [] if self.active_new and self.no_new_cron_ack else [{'pid': '400'}]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=HERE))).resolve()
        self.root = self.temp / 'root'
        self.root.mkdir()
        self.main = self.root / 'main.py'
        self.daemon = self.root / 'daemon.conf'
        self.cron = self.root / 'observer.cron'
        launch_paths = [self.root / 'run.sh', self.root / 'run-tls.sh', self.cron, self.daemon]
        self.originals = {self.main: b'old-main', **{p: ('old-' + p.name).encode() for p in launch_paths}}
        self.payloads = {p: b'new-' + raw for p, raw in self.originals.items()}
        for p, raw in self.originals.items():
            p.write_bytes(raw)
            p.chmod(0o640)
        self.owner = self.root / 'old-owner.json'
        self.scope = self.root / 'scope.json'
        self.boot = self.root / 'bootstrap.py'
        self.loaded_owner = self.root / 'loaded-owner.json'
        self.loaded_owner.write_bytes(b'unchanged')
        self.new_owner = self.root / 'new-owner.json'
        for p in (self.owner, self.scope, self.boot, self.new_owner):
            p.write_bytes(b'unchanged')
        self.stack.enter_context(patch.multiple(m, ROOT=self.root, MAIN=self.main, OLD_OWNER=self.owner,
            SCOPE=self.scope, BOOT=self.boot, NEW_OWNER=self.new_owner, CRON=self.cron,
            DAEMON_LOADED_OWNER=self.loaded_owner, DAEMON_LOADED_OWNER_SHA=m.sha(b'unchanged'),
            API_SCOPE=self.root / 'api28.json', API_SCOPE_SHA='a' * 64,
            OLD_MAIN_SHA=m.sha(self.originals[self.main]), NEW_MAIN_SHA=m.sha(self.payloads[self.main]),
            NEW_OWNER_SHA=m.sha(b'unchanged'), OLD_OWNER_SHA=m.sha(b'unchanged'),
            LAUNCHERS=tuple((p, p.name, m.sha(self.originals[p]), m.sha(self.payloads[p])) for p in launch_paths)))
        self.time = Time()
        self.journal = m.Journal(self.temp / 'receipt')
        self.host = FakeHost(self)
        self.lock_events = []
        self.lock_busy = False
        fixture = self
        @contextmanager
        def lock(path):
            fixture.lock_events.append(('enter', path))
            if fixture.lock_busy:
                raise m.Refuse('lock_busy')
            try:
                yield
            finally:
                fixture.lock_events.append(('exit', path))
        class TestTransaction(m.Transaction):
            def closure(self, owner, main_sha):
                m.checked(m.MAIN, main_sha)
                for p in (m.OLD_OWNER, m.SCOPE, m.BOOT, m.NEW_OWNER):
                    m.require(p.read_bytes() == b'unchanged', 'unchanged_closure_drift')
        self.tx = TestTransaction(self.host, self.journal, {}, {}, self.payloads,
                                  lock=lock, sleep=self.time.sleep, clock=self.time.clock, wall=self.time.clock)

    def events(self):
        return [json.loads(p.read_text()) for p in sorted(self.journal.directory.glob('step-*.json'))]

    def assert_original(self):
        for p, raw in self.originals.items():
            self.assertEqual(p.read_bytes(), raw)

    def test_success_exact_five_targets_daemon_not_stopped(self):
        self.assertEqual(self.tx.run(), 'API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART')
        for p, raw in self.payloads.items():
            self.assertEqual(p.read_bytes(), raw)
            self.assertEqual(p.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.host.actions, ['stop', 'daemon-reload', 'start'])
        samples = [e for e in self.events() if e['event'] == 'stable_sample']
        self.assertGreaterEqual(len(samples), 3)
        self.assertTrue(all(s >= 5 for s in self.time.sleeps))
        self.assertTrue(samples[-1]['newer_heartbeat'])
        self.assertTrue(samples[-1]['cron_reload_acknowledged'])
        self.assertEqual(self.lock_events[0], ('enter', m.OBSERVER_LOCK))
        self.assertEqual(self.lock_events[-1], ('exit', m.OBSERVER_LOCK))

    def test_lock_busy_no_deployment_writes(self):
        self.lock_busy = True
        self.assertEqual(self.tx.run(), 'REFUSED_PREWRITE')
        self.assert_original()
        self.assertEqual(self.host.actions, [])

    def test_busy_worker_no_stop(self):
        self.host.busy = True
        self.assertEqual(self.tx.run(), 'REFUSED_PREWRITE')
        self.assertEqual(self.host.actions, [])
        self.assert_original()

    def test_original_preimage_tamper_refused(self):
        self.cron.write_bytes(b'external-write')
        self.assertEqual(self.tx.run(), 'REFUSED_PREWRITE')
        self.assertEqual(self.cron.read_bytes(), b'external-write')
        self.assertEqual(self.host.actions, [])

    def test_claim_between_precheck_and_stop_aborts(self):
        calls = [0]
        def claim_after_stop(since):
            calls[0] += 1
            m.require(calls[0] == 1, 'claim_during_maintenance_window')
        self.host.no_window_claims = claim_after_stop
        self.assertEqual(self.tx.run(), 'REFUSED_OR_FAILED_ORIGINAL_APIS_RESTORED')
        self.assert_original()

    def test_start_failure_restores_all_originals(self):
        self.host.fail_start_once = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_stop_failure_restores_service_without_file_writes(self):
        self.host.fail_stop_once = True
        self.assertEqual(self.tx.run(), 'REFUSED_OR_FAILED_ORIGINAL_APIS_RESTORED')
        self.assert_original()

    def test_old_heartbeat_does_not_qualify(self):
        self.host.stale_new_heartbeat = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_cron_disk_bytes_without_reload_ack_do_not_qualify(self):
        self.host.no_new_cron_ack = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_fresh_boot_without_historical_reload_can_qualify_new_ack(self):
        original = self.host.cron_reload
        self.host.cron_reload = lambda since: [] if self.host.starts == 0 else original(since)
        self.assertEqual(self.tx.run(), 'API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART')
        probes = [e for e in self.events() if e['event'] == 'cron_observation_channel_readable']
        self.assertEqual(probes[0]['historical_ack_count'], 0)
        self.assertTrue([e for e in self.events() if e['event'] == 'stable_sample'][-1]['cron_reload_acknowledged'])

    def test_no_history_and_no_new_ack_still_rolls_back(self):
        original = self.host.cron_reload
        self.host.cron_reload = lambda since: [] if self.host.starts == 0 else original(since)
        self.host.no_new_cron_ack = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_pid_instability_rolls_back(self):
        self.host.bad_new_pid = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_loaded_old_api_binding_rolls_back(self):
        self.host.old_api_binding = True
        self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_partial_install_fault_restores_written_prefix(self):
        real = m.cas_replace
        def fail_third(path, *args, **kwargs):
            if path == m.LAUNCHERS[1][0] and args[2] == 'install':
                raise m.Refuse('injected_partial_failure')
            return real(path, *args, **kwargs)
        with patch.object(m, 'cas_replace', side_effect=fail_third):
            self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_post_rename_receipt_fault_still_recovers_owned_image(self):
        event = self.journal.event
        once = [True]
        def fail_once(name, **fields):
            if name == 'replace_done' and once[0]:
                once[0] = False
                raise OSError('injected_receipt_failure')
            event(name, **fields)
        with patch.object(self.journal, 'event', side_effect=fail_once):
            self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_concurrent_writer_not_overwritten_on_rollback(self):
        observe = self.tx.observe
        def fail_new(new, since):
            if new:
                self.main.write_bytes(b'independent-new-write')
                raise m.Refuse('injected_validation_failure')
            return observe(new, since)
        with patch.object(self.tx, 'observe', side_effect=fail_new):
            self.assertEqual(self.tx.run(), 'FAILED_RECOVERY_REQUIRED_NO_FORCE')
        self.assertEqual(self.main.read_bytes(), b'independent-new-write')
        for p in self.originals:
            if p != self.main:
                self.assertEqual(p.read_bytes(), self.originals[p])

    def test_worker_becomes_busy_no_rollback_api_stop(self):
        def fail_new(new, since):
            self.host.busy = True
            raise m.Refuse('new_worker_task_in_progress')
        with patch.object(self.tx, 'observe', side_effect=fail_new):
            self.assertEqual(self.tx.run(), 'FAILED_RECOVERY_REQUIRED_NO_FORCE')
        self.assertEqual(self.host.actions, ['stop', 'daemon-reload', 'start'])

    def actual_ledger_reader(self):
        (self.root / '11_packages').mkdir()
        (self.root / '14_ledgers').mkdir()
        manifest = {'worker_version': '1.1.23.138', 'source_hash': 'a' * 64, 'package_hash': 'b' * 64}
        row = {**manifest, 'node_id': 'local-01', 'worker_generation': 'generation',
               'timestamp': datetime.fromtimestamp(self.time.value - 1, timezone.utc).isoformat(),
               'canonical_authoritative': True, 'current_task': '', 'current_claim_id': '',
               'manifest_identity_hash': m.sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())}
        (self.root / '11_packages/local-worker-client_windows_v1_manifest.json').write_bytes(m.encoded(manifest))
        def publish():
            (self.root / '14_ledgers/latest_node_state.json').write_bytes(m.encoded({'workers': {'local-01': row}}))
            (self.root / '14_ledgers/heartbeats.jsonl').write_text(json.dumps(row) + '\n')
        publish()
        reader = m.Host(None)
        self.host.workers = reader.workers
        self.host.recovery_exclusion = reader.recovery_exclusion
        return reader, row, publish

    def test_actual_host_expired_heartbeat_restores_bytes_without_false_pass(self):
        self.actual_ledger_reader()
        with patch.object(m.time, 'time', self.time.clock):
            result = self.tx.run()
        self.assertEqual(result, 'FAILED_RECOVERY_REQUIRED_NO_FORCE')
        self.assert_original()
        self.assertEqual(self.host.actions, ['stop', 'daemon-reload', 'start', 'stop', 'daemon-reload', 'start'])
        self.assertTrue(self.host.running)
        receipt = json.loads((self.journal.directory / 'result.json').read_text())
        self.assertEqual(receipt['recovery_state'], 'BASELINE_RESTARTED_VALIDATION_PENDING')
        self.assertFalse(receipt['apis_may_be_paused'])

    def test_actual_host_new_heartbeat_after_restore_can_verify_baseline(self):
        reader, row, publish = self.actual_ledger_reader()
        def workers(**kwargs):
            if self.host.starts >= 2:
                row['timestamp'] = datetime.fromtimestamp(self.time.value, timezone.utc).isoformat()
                publish()
            return reader.workers(**kwargs)
        self.host.workers = workers
        with patch.object(m.time, 'time', self.time.clock):
            self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_new_claim_during_rollback_drain_keeps_candidate_and_resumes_services(self):
        action = self.host.action
        stops = []
        def claim_on_second_stop(name):
            if name == 'stop':
                stops.append(name)
                if len(stops) == 2:
                    self.host.race_claim = True
            return action(name)
        self.host.action = claim_on_second_stop
        with patch.object(self.tx, 'observe', side_effect=m.Refuse('injected_observation_failure')):
            self.assertEqual(self.tx.run(), 'FAILED_RECOVERY_REQUIRED_NO_FORCE')
        self.assertTrue(self.host.race_claim)
        for p, raw in self.payloads.items():
            self.assertEqual(p.read_bytes(), raw)
        self.assertEqual(self.host.actions, ['stop', 'daemon-reload', 'start', 'stop', 'start'])
        self.assertTrue(self.host.running)
        self.assertEqual(self.tx.recovery_state, 'RETAINED_CANDIDATE_RESTARTED')

    def test_rollback_write_under_claim_lock_start_and_observe_outside(self):
        real_replace, action, observe = m.cas_replace, self.host.action, self.tx.observe
        def held():
            events = [kind for kind, p in self.lock_events if p == m.CLAIM_LOCK]
            return events.count('enter') != events.count('exit')
        def replace(path, expected, raw, label, journal, **kwargs):
            if label == 'restore':
                self.assertTrue(held())
            return real_replace(path, expected, raw, label, journal, **kwargs)
        def service(name):
            if name == 'start':
                self.assertFalse(held())
            return action(name)
        def observation(new, since):
            self.assertFalse(held())
            if new:
                raise m.Refuse('injected_observation_failure')
            return observe(new, since)
        self.host.action = service
        self.tx.observe = observation
        with patch.object(m, 'cas_replace', side_effect=replace):
            self.assertEqual(self.tx.run(), 'FAILED_ROLLED_BACK_VERIFIED')
        self.assert_original()

    def test_one_shot_no_overwrite_existing_receipts(self):
        with self.assertRaises(FileExistsError):
            m.Journal(self.journal.directory)

    def test_cas_rejects_inode_replacement_even_same_bytes(self):
        image = m.Image.capture(self.main)
        replacement = self.root / 'replacement'
        replacement.write_bytes(image.raw)
        replacement.replace(self.main)
        with self.assertRaisesRegex(m.Refuse, 'cas_precondition'):
            m.cas_replace(self.main, image, b'candidate', 'test', self.journal)

    def test_cas_rechecks_after_temp_and_receipt(self):
        image = m.Image.capture(self.main)
        event = self.journal.event
        def drift(name, **fields):
            event(name, **fields)
            if name == 'replace_intent':
                self.main.write_bytes(b'concurrent')
        with patch.object(self.journal, 'event', side_effect=drift):
            with self.assertRaisesRegex(m.Refuse, 'cas_concurrent_change'):
                m.cas_replace(self.main, image, b'candidate', 'test', self.journal)
        self.assertEqual(self.main.read_bytes(), b'concurrent')

    def test_symlink_rejected(self):
        link = self.root / 'link'
        link.symlink_to(self.main)
        with self.assertRaises(m.Refuse):
            m.read(link)

    def test_immutable_never_overwrites(self):
        with self.assertRaises(FileExistsError):
            m.immutable(self.main, b'replacement')
        self.assert_original()

    def test_actual_nonblocking_flock(self):
        lock = self.root / 'lock'
        lock.touch()
        with m.existing_lock(lock):
            with self.assertRaisesRegex(m.Refuse, 'lock_busy'):
                with m.existing_lock(lock):
                    self.fail('second lock acquired')


class WorkerIdentity(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=HERE))).resolve()
        (self.root / '11_packages').mkdir()
        (self.root / '14_ledgers').mkdir()
        self.stack.enter_context(patch.object(m, 'ROOT', self.root))
        self.host = m.Host(None)
        self.manifest = {'worker_version': '1.1.23.138', 'source_hash': 'a' * 64, 'package_hash': 'b' * 64}
        self.row = {'node_id': 'local-01', 'timestamp': m.now(), 'worker_version': '1.1.23.138',
                    'worker_generation': 'actual-138-generation', 'source_hash': 'a' * 64,
                    'package_hash': 'b' * 64, 'canonical_authoritative': True,
                    'current_task': '', 'current_claim_id': '', 'runtime_pid': 9876}
        self.publish()

    def publish(self):
        self.row['manifest_identity_hash'] = m.sha(json.dumps(self.manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
        (self.root / '11_packages/local-worker-client_windows_v1_manifest.json').write_bytes(m.encoded(self.manifest))
        (self.root / '14_ledgers/latest_node_state.json').write_bytes(m.encoded({'workers': {'local-01': self.row}}))
        (self.root / '14_ledgers/heartbeats.jsonl').write_text(json.dumps(self.row) + '\n')

    def test_current138_accepted_without_fixed136_constants(self):
        result = self.host.workers()
        self.assertEqual(result['worker_generation'], 'actual-138-generation')
        self.assertEqual(result['worker_version'], '1.1.23.138')

    def test_pending_native_activation_rejected(self):
        self.row['worker_version'] = '1.1.23.136'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'worker_not_at_current_manifest'):
            self.host.workers()

    def test_current_canary_rejected(self):
        self.row['current_task'] = 'authorized-180s-canary'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'worker_current_task_or_claim'):
            self.host.workers()

    def test_current_claim_without_task_rejected(self):
        self.row['current_claim_id'] = 'in-flight-update-claim'
        self.publish()
        with self.assertRaises(m.Refuse):
            self.host.workers()

    def test_stale_heartbeat_rejected(self):
        self.row['timestamp'] = '2020-01-01T00:00:00+00:00'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'heartbeat_stale'):
            self.host.workers()

    def test_new_generation_mid_transaction_rejected(self):
        self.host.workers()
        self.row['worker_generation'] = 'later-generation'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'changed_during_transaction'):
            self.host.workers()

    def test_new_valid_manifest_mid_transaction_rejected(self):
        self.host.workers()
        self.manifest['worker_version'] = self.row['worker_version'] = '1.1.23.139'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'changed_during_transaction'):
            self.host.workers()

    def test_wrong_source_rejected(self):
        self.row['source_hash'] = 'c' * 64
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'worker_not_at_current_manifest'):
            self.host.workers()

    def test_not_authoritative_rejected(self):
        self.row['canonical_authoritative'] = False
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'not_idle_authoritative'):
            self.host.workers()

    def test_recovery_requires_previously_qualified_baseline(self):
        with self.assertRaisesRegex(m.Refuse, 'baseline_missing'):
            self.host.recovery_exclusion()

    def test_recovery_ignores_age_only_not_generation(self):
        self.host.workers()
        self.row['timestamp'] = '2020-01-01T00:00:00+00:00'
        self.publish()
        self.host.recovery_exclusion()
        self.row['worker_generation'] = 'unrelated-new-generation'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'changed_during_transaction'):
            self.host.recovery_exclusion()

    def test_recovery_still_rejects_busy_worker(self):
        self.host.workers()
        self.row['timestamp'] = '2020-01-01T00:00:00+00:00'
        self.row['current_task'] = 'real-new-active-claim'
        self.publish()
        with self.assertRaisesRegex(m.Refuse, 'worker_current_task_or_claim'):
            self.host.recovery_exclusion()


class RealBundle(unittest.TestCase):
    def test_r2_bundle_cannot_qualify_pending_r3(self):
        with patch.object(m, 'BINDING_REVIEW_SHA', None):
            with self.assertRaisesRegex(m.Refuse, 'r3_final_api_owner_binding_pending'):
                m.validate_bundle(HERE, HERE / 'deploy_api_guard_binding_r2.py')

    def test_apply_refuses_pending_binding_before_any_attempt_creation(self):
        with patch.object(sys, 'argv', ['deploy_api_guard_binding_r3.py', '--apply-reviewed']), patch.object(m, 'Journal') as journal, patch.object(m, 'BINDING_REVIEW_SHA', None):
            with self.assertRaisesRegex(m.Refuse, 'r3_final_api_owner_binding_pending'):
                m.main()
            journal.assert_not_called()

    @unittest.skipUnless(os.environ.get('QF_R3_FROZEN_DIR'),
                         'Exact historical bundle remains in Hub custody; set QF_R3_FROZEN_DIR')
    def test_missing_or_wrong_candidate_main_fails_closed(self):
        frozen = Path(os.environ['QF_R3_FROZEN_DIR'])
        with self.assertRaises(m.Refuse):
            m.validate_bundle(frozen, frozen / 'build_api_guard_binding.py')

    def test_no_apply_without_explicit_flag(self):
        with patch.object(sys, 'argv', ['deploy_api_guard_binding_r3.py']):
            with self.assertRaisesRegex(m.Refuse, 'explicit_apply_required'):
                m.main()

    def test_source_contains_no_daemon_restart_or_shell_execution(self):
        source = (SOURCE).read_text()
        self.assertNotIn("shell=True", source)
        self.assertNotIn("['systemctl', 'restart'", source)
        self.assertNotIn('from main import', source)
        self.assertNotIn('import self_operating_daemon', source)


if __name__ == '__main__':
    unittest.main()
