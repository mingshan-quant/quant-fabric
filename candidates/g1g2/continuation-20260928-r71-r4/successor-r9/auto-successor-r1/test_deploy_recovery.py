"""Standalone: python3 -B -m unittest -v test_deploy_recovery.

Exercise deploy.apply/rollback/replace with an in-memory OS boundary. No real
target, host lock, temporary file, subprocess, network call or deletion is used.
"""
import contextlib
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import deploy as D


class MemoryStream(io.BytesIO):
    def __init__(self, case, fd, path):
        super().__init__()
        self.case, self.fd, self.path = case, fd, path

    def fileno(self):
        return self.fd

    def flush(self):
        self.case.fs[self.path] = self.getvalue()

    def close(self):
        self.flush()
        super().close()


class DeploymentRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('/opt/quant-fabric')
        self.base = self.root / D.TARGET
        self.original_observer = b'# original observer fixture\n'
        self.seed()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)

        def patch(obj, name, value):
            stack.enter_context(mock.patch.object(obj, name, value))

        patch(D, 'OLD', D.R.sha(self.original_observer))
        patch(D.R, 'raw', self.raw)
        patch(D.R, 'freeze', self.freeze)
        patch(D.R, 'locked', self.locked)
        patch(D.R, 'now', lambda: '2026-09-29T00:00:00+00:00')
        patch(Path, 'exists', lambda p: p in self.fs)
        patch(Path, 'is_symlink', lambda p: False)
        patch(Path, 'resolve', lambda p, **kw: p)
        patch(Path, 'mkdir', lambda p, **kw: None)
        patch(Path, 'stat', lambda p: SimpleNamespace(st_mode=0o644, st_size=len(self.raw(p))))
        patch(Path, 'unlink', lambda p, missing_ok=False: self.unlink(p, missing_ok))
        patch(Path, 'glob', lambda p, pattern: self.glob(p, pattern))
        patch(Path, 'open', mock.Mock(side_effect=AssertionError('real_file_open')))
        patch(D.tempfile, 'mkstemp', self.mkstemp)
        patch(D.os, 'fdopen', lambda fd, mode: MemoryStream(self, fd, self.fds[fd][1]))
        patch(D.os, 'chmod', lambda p, mode: None)
        patch(D.os, 'replace', self.rename)
        patch(D.os, 'open', self.open_dir)
        patch(D.os, 'fsync', self.fsync)
        patch(D.os, 'close', self.close_dir)
        patch(D.os, 'system', mock.Mock(side_effect=AssertionError('real_shell')))
        stack.enter_context(mock.patch('subprocess.Popen', side_effect=AssertionError('real_process')))
        stack.enter_context(mock.patch('socket.socket.connect', side_effect=AssertionError('real_network')))
        stack.enter_context(mock.patch('socket.create_connection', side_effect=AssertionError('real_network')))
        real_sync = D.sync_parent

        def sync(path):
            self.sync_target = path
            real_sync(path)

        patch(D, 'sync_parent', sync)
        real_validate = D.R.validate_config

        def validate(root, config, policy):
            self.events.append(('validate', None))
            for target in (D.RELAY, D.RUNNER, D.ADAPTER):
                self.assertEqual(self.raw(root / target), self.code[D.SOURCES[target]])
            self.assertEqual(self.raw(root / D.R.CONFIG), D.R.encoded(config))
            self.assertEqual(self.raw(root / D.OBSERVER), self.original_observer)
            real_validate(root, config, policy)

        patch(D.R, 'validate_config', validate)

    def seed(self, absent=()):
        self.fs, self.fds, self.hooks = {}, {}, {}
        self.events, self.writes, self.globs = [], [], []
        self.sequence = 100
        self.sync_target = None
        self.code = {name: ('# verified candidate ' + name + '\n').encode() for name in D.SOURCES.values()}
        for name, data in self.code.items():
            self.fs[self.base / name] = data
        self.fs[self.base / 'package-manifest.json'] = D.R.encoded(
            {'files': {name: D.R.sha(data) for name, data in self.code.items()}})
        self.before = {name: (None if name in absent else ('# original ' + name + '\n').encode())
                       for name in D.INSTALL_ORDER}
        self.before[D.OBSERVER] = self.original_observer
        for name, data in self.before.items():
            if data is not None:
                self.fs[self.root / name] = data
        self.fs[self.root / D.HUB / 'installed-finite-intake-r1/intake.json'] = D.R.encoded({'evidence': []})
        self.fs[self.root / '09_configs/research_programs_v1.json'] = D.R.encoded({'development_supply': {
            'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-08/policy.json',
            'sha256': '54946bf5cee42543d93c1f71ae20a359c6e8c0ef4d7d9608a876e5ed2a7b3809'}})
        for path in ('RECEIVED.md', 'RESEARCH_FEEDBACK.md'):
            self.fs[self.base / path] = ('fixture ' + path).encode()
        for path in ('allocation-integration-r1/prepare_native_intake.py',
                     'allocation-integration-r1/intake-release.json',
                     'installed-finite-intake-r1/invocation.json',
                     'deploy-versioned-r1/qualification-integration-r1/r6-invocation.json',
                     'deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json'):
            self.fs[self.root / D.HUB / path] = b'{}\n'

    def trip(self, event, path):
        hook = self.hooks.pop((event, path), None)
        if hook:
            hook()

    def fail(self, event, path, error=None):
        def fail():
            raise error if error is not None else OSError('INJECTED_' + event)
        self.hooks[event, path] = fail

    def raw(self, path, limit=2097152):
        if path not in self.fs:
            raise FileNotFoundError(str(path))
        data = self.fs[path]
        D.R.require(len(data) <= limit, 'fixture_read_bound')
        return data

    def freeze(self, path, value):
        self.trip('freeze', path)
        data = value if isinstance(value, bytes) else D.R.encoded(value)
        if path in self.fs:
            D.R.require(self.fs[path] == data, 'immutable_conflict:' + str(path))
        else:
            self.fs[path] = data
            self.events.append(('freeze', path))
        self.trip('frozen', path)

    @contextlib.contextmanager
    def locked(self, path):
        self.assertEqual(path, Path('/run/lock/quant-fabric-research-observer.lock'))
        self.events.append(('lock', path))
        yield

    def glob(self, path, pattern):
        self.globs.append((path, pattern))
        self.assertEqual((path, pattern), (self.root / D.R.STATE, '*/launch-intent.json'))
        return [p for p in self.fs if p.parent.parent == path and p.name == 'launch-intent.json']

    def mkstemp(self, prefix, dir):
        self.sequence += 1
        target = dir / prefix.removesuffix('.settlement-new-')
        path = dir / (prefix + str(self.sequence))
        self.fs[path] = b''
        self.fds[self.sequence] = ('file', path, target)
        return self.sequence, str(path)

    def rename(self, source, target):
        self.trip('rename', target)
        self.fs[target] = self.fs.pop(source)
        self.writes.append((target, self.fs[target]))
        self.events.append(('write', target))
        self.trip('renamed', target)

    def unlink(self, path, missing_ok=False):
        self.trip('unlink', path)
        if path not in self.fs and not missing_ok:
            raise FileNotFoundError(str(path))
        existed = path in self.fs
        self.fs.pop(path, None)
        if existed and path in {self.root / p for p in D.INSTALL_ORDER}:
            self.writes.append((path, None))
            self.events.append(('write', path))
        self.trip('unlinked', path)

    def open_dir(self, path, flags):
        self.assertEqual(path, self.sync_target.parent)
        self.trip('dir_open', self.sync_target)
        self.sequence += 1
        self.fds[self.sequence] = ('dir', path, self.sync_target)
        return self.sequence

    def fsync(self, fd):
        kind, path, target = self.fds[fd]
        self.trip(kind + '_fsync', target)

    def close_dir(self, fd):
        kind, path, target = self.fds[fd]
        self.assertEqual(kind, 'dir')
        self.trip('dir_close', target)

    def journal(self, phase, name, state):
        return self.base / 'transaction' / phase / (Path(name).name + '.' + state + '.json')

    def assert_restored(self):
        for name, data in self.before.items():
            self.assertEqual(self.fs.get(self.root / name), data, name)

    def assert_no_writes(self):
        self.assertFalse(self.writes)
        self.assertFalse([event for event in self.events if event[0] == 'freeze'])

    def deployed(self, absent=()):
        self.seed(absent)
        D.apply(self.root, self.base)
        self.writes.clear()
        self.events.clear()

    def test_five_target_install_pins_and_switch_order(self):
        receipt = D.apply(self.root, self.base)
        self.assertEqual(receipt['status'], 'DEPLOYED_NOT_ACCEPTED')
        self.assertEqual([p for p, _ in self.writes], [self.root / p for p in D.INSTALL_ORDER])
        config = D.R.decode(self.raw(self.root / D.R.CONFIG))
        for key, target in (('runner', D.RUNNER), ('qualification_adapter', D.ADAPTER)):
            self.assertEqual(config[key], {'path': target, 'sha256': D.R.sha(self.code[D.SOURCES[target]])})
            self.assertIn(config[key], config['pinned_inputs'])
        self.assertLess(self.events.index(('write', self.root / D.R.CONFIG)), self.events.index(('validate', None)))
        self.assertLess(self.events.index(('validate', None)), self.events.index(('write', self.root / D.OBSERVER)))
        self.assertEqual(config['max_events'], 3)
        self.assertEqual(config['authorization']['native_max_calls'], 6)
        self.assertEqual(config['authorization']['automatic_paid_retries'], 0)
        self.assertEqual(config['authorization']['per_native_seconds'], 240)
        self.assertEqual(config['authorization']['parallel'], 1)
        inventory = D.R.decode(self.raw(self.base / 'change-inventory.json'))
        self.assertEqual(set(inventory), set(D.INSTALL_ORDER))
        for name in D.INSTALL_ORDER:
            self.assertIn(self.journal('apply', name, 'intent'), self.fs)
            self.assertIn(self.journal('apply', name, 'installed'), self.fs)

    def test_protected_refs_need_not_exist_before_install(self):
        self.seed(absent=(D.RELAY, D.RUNNER, D.ADAPTER, D.R.CONFIG))
        D.apply(self.root, self.base)
        D.rollback(self.root, self.base)
        self.assert_restored()

    def test_invalid_package_hash_missing_code_or_syntax_never_writes(self):
        for defect in ('hash', 'missing', 'syntax'):
            with self.subTest(defect=defect):
                self.seed()
                path = self.base / 'package-manifest.json'
                manifest = D.R.decode(self.raw(path))
                if defect == 'missing':
                    del manifest['files'][D.SOURCES[D.RUNNER]]
                else:
                    self.fs[self.base / D.SOURCES[D.RUNNER]] = b'def : invalid\n'
                    if defect == 'syntax':
                        manifest['files'][D.SOURCES[D.RUNNER]] = D.R.sha(b'def : invalid\n')
                self.fs[path] = D.R.encoded(manifest)
                with self.assertRaises((ValueError, SyntaxError)):
                    D.apply(self.root, self.base)
                self.assert_restored()
                self.assert_no_writes()

    def test_package_drift_after_verification_never_installs_unverified_bytes(self):
        path = self.base / D.SOURCES[D.RUNNER]
        self.hooks['frozen', self.base / 'evidence-index.json'] = lambda: self.fs.__setitem__(path, b'# drift\n')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            D.apply(self.root, self.base)
        installed = [data for p, data in self.writes if p == self.root / D.RUNNER]
        self.assertEqual(installed[0], self.code[D.SOURCES[D.RUNNER]])
        self.assertFalse([p for p, _ in self.writes if p == self.root / D.OBSERVER])
        self.assert_restored()

    def test_failed_post_install_pin_check_compensates_before_observer_switch(self):
        with mock.patch.object(D.R, 'validate_config', side_effect=ValueError('bad_pin')):
            with self.assertRaisesRegex(ValueError, 'bad_pin'):
                D.apply(self.root, self.base)
        self.assert_restored()
        self.assertNotIn(self.root / D.OBSERVER, [p for p, _ in self.writes])

    def test_ir05_real_replace_postrename_failure_compensates_each_attempted_target(self):
        for event in ('dir_open', 'dir_fsync', 'dir_close'):
            for name in D.INSTALL_ORDER:
                with self.subTest(event=event, name=name):
                    self.seed(absent=(D.RUNNER, D.ADAPTER))
                    self.fail(event, self.root / name)
                    with self.assertRaisesRegex(OSError, 'INJECTED_' + event):
                        D.apply(self.root, self.base)
                    self.assert_restored()
                    self.assertIn(self.journal('apply', name, 'intent'), self.fs)
                    self.assertNotIn(self.journal('apply', name, 'installed'), self.fs)
                    self.assertIn(self.journal('compensate', name, 'restored'), self.fs)
                    self.assertNotIn(self.base / 'deployment.json', self.fs)

    def test_pre_rename_failure_and_interrupt_compensate(self):
        for event, error in (('file_fsync', OSError('pre_rename')),
                             ('rename', OSError('pre_rename')),
                             ('renamed', KeyboardInterrupt())):
            with self.subTest(event=event):
                self.seed()
                self.fail(event, self.root / D.OBSERVER, error)
                with self.assertRaises(type(error)):
                    D.apply(self.root, self.base)
                self.assert_restored()

    def test_compensation_preserves_unexpected_bytes_and_restores_other_targets(self):
        target = self.root / D.OBSERVER

        def drift():
            self.fs[target] = b'concurrent observer'
            raise OSError('postrename_drift')

        self.hooks['dir_fsync', target] = drift
        with self.assertRaisesRegex(RuntimeError, 'compensation_current_drift') as failure:
            D.apply(self.root, self.base)
        self.assertIsInstance(failure.exception.__cause__, OSError)
        self.assertEqual(self.fs[target], b'concurrent observer')
        for name in D.INSTALL_ORDER[:-1]:
            self.assertEqual(self.fs.get(self.root / name), self.before[name])

    def test_compensation_error_does_not_stop_other_restores_and_rollback_can_resume(self):
        def interrupt():
            self.fail('rename', self.root / D.R.CONFIG)
            raise OSError('observer_postrename')

        self.hooks['dir_fsync', self.root / D.OBSERVER] = interrupt
        with self.assertRaisesRegex(RuntimeError, 'deployment_compensation_incomplete'):
            D.apply(self.root, self.base)
        self.assertNotEqual(self.fs[self.root / D.R.CONFIG], self.before[D.R.CONFIG])
        for name in D.INSTALL_ORDER:
            if name != D.R.CONFIG:
                self.assertEqual(self.fs.get(self.root / name), self.before[name])
        D.rollback(self.root, self.base)
        self.assert_restored()

    def test_compensation_cas_rejects_drift_after_classification(self):
        target = self.root / D.R.CONFIG
        self.fail('dir_fsync', self.root / D.OBSERVER)
        self.hooks['frozen', self.journal('compensate', D.R.CONFIG, 'intent')] = (
            lambda: self.fs.__setitem__(target, b'concurrent config'))
        with self.assertRaisesRegex(RuntimeError, 'deployment_cas:'):
            D.apply(self.root, self.base)
        self.assertEqual(self.fs[target], b'concurrent config')
        self.assertEqual(self.fs[self.root / D.RELAY], self.before[D.RELAY])

    def test_replace_rechecks_cas_after_temp_file_fsync(self):
        target = self.root / D.RUNNER
        self.hooks['file_fsync', target] = lambda: self.fs.__setitem__(target, b'concurrent runner')
        with self.assertRaisesRegex(RuntimeError, 'compensation_current_drift'):
            D.apply(self.root, self.base)
        self.assertEqual(self.fs[target], b'concurrent runner')
        self.assertNotIn(target, [p for p, _ in self.writes])

    def test_apply_progress_failures_also_compensate(self):
        for event, state in (('freeze', 'intent'), ('frozen', 'intent'), ('frozen', 'installed')):
            with self.subTest(event=event, state=state):
                self.seed()
                self.fail(event, self.journal('apply', D.ADAPTER, state))
                with self.assertRaisesRegex(OSError, 'INJECTED_'):
                    D.apply(self.root, self.base)
                self.assert_restored()

    def test_failed_apply_retry_reuses_frozen_config_inventory_and_expiry(self):
        for name in D.INSTALL_ORDER:
            with self.subTest(name=name):
                self.seed(absent=(D.RUNNER, D.ADAPTER, D.R.CONFIG))
                started = datetime(2026, 9, 29, tzinfo=timezone.utc)
                with mock.patch.object(D, 'datetime', wraps=datetime) as clock:
                    clock.now.return_value = started
                    self.fail('dir_fsync', self.root / name)
                    with self.assertRaisesRegex(OSError, 'INJECTED_dir_fsync'):
                        D.apply(self.root, self.base)
                    self.assert_restored()
                    prepared = self.raw(self.base / 'deployment-config.json')
                    inventory = self.raw(self.base / 'change-inventory.json')
                    record = D.R.decode(prepared)
                    self.assertEqual(record['package_sha256'], D.R.sha(self.raw(self.base / 'package-manifest.json')))
                    self.assertEqual(record['config']['expires_at'], (started + timedelta(hours=72)).isoformat())
                    clock.now.return_value = started + timedelta(hours=1)
                    D.apply(self.root, self.base)
                self.assertEqual(self.raw(self.base / 'deployment-config.json'), prepared)
                self.assertEqual(self.raw(self.base / 'change-inventory.json'), inventory)
                self.assertEqual(self.raw(self.root / D.R.CONFIG), D.R.encoded(record['config']))

    def test_prepared_config_postcommit_failure_reuses_same_record_on_retry(self):
        path = self.base / 'deployment-config.json'
        self.fail('frozen', path)
        with self.assertRaisesRegex(OSError, 'INJECTED_frozen'):
            D.apply(self.root, self.base)
        prepared = self.raw(path)
        self.assert_restored()
        self.assertFalse(self.writes)
        D.apply(self.root, self.base)
        self.assertEqual(self.raw(path), prepared)

    def test_retry_revalidates_current08_package_and_expiry_without_renewal(self):
        for defect in ('predecessor', 'package', 'expiry'):
            with self.subTest(defect=defect):
                self.seed()
                self.fail('dir_fsync', self.root / D.OBSERVER)
                with self.assertRaises(OSError):
                    D.apply(self.root, self.base)
                prepared = self.raw(self.base / 'deployment-config.json')
                if defect == 'predecessor':
                    self.fs[self.root / '09_configs/research_programs_v1.json'] = D.R.encoded(
                        {'development_supply': {'path': 'other-policy', 'sha256': '0' * 64}})
                elif defect == 'package':
                    path = self.base / 'package-manifest.json'
                    value = D.R.decode(self.raw(path))
                    value['different_package'] = True
                    self.fs[path] = D.R.encoded(value)
                expires = datetime.fromisoformat(D.R.decode(prepared)['config']['expires_at'])
                self.writes.clear()
                self.events.clear()
                with mock.patch.object(D, 'datetime', wraps=datetime) as clock:
                    clock.now.return_value = expires if defect == 'expiry' else expires - timedelta(hours=1)
                    message = {'predecessor': 'initial_predecessor_changed', 'package': 'deployment_package_changed',
                               'expiry': 'receiver_resource_window'}[defect]
                    with self.assertRaisesRegex(ValueError, message):
                        D.apply(self.root, self.base)
                self.assert_restored()
                self.assert_no_writes()
                self.assertEqual(self.raw(self.base / 'deployment-config.json'), prepared)

    def test_ir06_partial_rollback_resumes_all_positions_including_absent_prior(self):
        for absent in ((), (D.RELAY, D.RUNNER, D.ADAPTER, D.R.CONFIG)):
            for stage in ('before', 'after'):
                for name in reversed(D.INSTALL_ORDER):
                    with self.subTest(absent=bool(absent), stage=stage, name=name):
                        self.deployed(absent)
                        event = 'dir_fsync' if stage == 'after' else ('unlink' if name in absent else 'rename')
                        self.fail(event, self.root / name)
                        with self.assertRaisesRegex(OSError, 'INJECTED_'):
                            D.rollback(self.root, self.base)
                        self.assertIn(self.journal('rollback', name, 'intent'), self.fs)
                        if stage == 'after':
                            self.assertEqual(self.fs.get(self.root / name), self.before[name])
                        receipt = D.rollback(self.root, self.base)
                        self.assert_restored()
                        for restored in D.INSTALL_ORDER:
                            self.assertIn(self.journal('rollback', restored, 'restored'), self.fs)
                        self.writes.clear()
                        self.assertEqual(D.rollback(self.root, self.base), receipt)
                        self.assertFalse(self.writes)

    def test_all_preimages_validated_before_any_rollback_writes(self):
        for defect in ('corrupt', 'missing'):
            for name in D.INSTALL_ORDER:
                with self.subTest(defect=defect, name=name):
                    self.deployed()
                    path = self.base / 'preimage' / name
                    if defect == 'corrupt':
                        self.fs[path] = b'wrong preimage'
                    else:
                        self.fs.pop(path)
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        D.rollback(self.root, self.base)
                    self.assert_no_writes()

    def test_all_current_states_validated_before_any_rollback_writes(self):
        for defect in ('drift', 'missing'):
            for name in D.INSTALL_ORDER:
                with self.subTest(defect=defect, name=name):
                    self.deployed()
                    path = self.root / name
                    if defect == 'drift':
                        self.fs[path] = b'unrelated drift'
                    else:
                        self.fs.pop(path)
                    with self.assertRaisesRegex(ValueError, 'rollback_current_drift'):
                        D.rollback(self.root, self.base)
                    self.assertEqual(self.fs.get(path), b'unrelated drift' if defect == 'drift' else None)
                    self.assert_no_writes()

    def test_invalid_inventory_fails_before_writes(self):
        for defect in ('missing_target', 'extra_target', 'absence_mismatch', 'invalid_after'):
            with self.subTest(defect=defect):
                self.deployed()
                path = self.base / 'change-inventory.json'
                inventory = D.R.decode(self.fs[path])
                if defect == 'missing_target':
                    del inventory[D.RUNNER]
                elif defect == 'extra_target':
                    inventory['outside'] = inventory[D.RUNNER]
                elif defect == 'absence_mismatch':
                    inventory[D.RUNNER]['before_absent'] = True
                else:
                    inventory[D.RUNNER]['after_sha256'] = 'invalid'
                self.fs[path] = D.R.encoded(inventory)
                with self.assertRaisesRegex(ValueError, 'rollback_inventory_'):
                    D.rollback(self.root, self.base)
                self.assert_no_writes()

    def test_rollback_cas_uses_preflight_snapshot_not_fresh_drift(self):
        self.deployed()
        target = self.root / D.R.CONFIG
        self.hooks['frozen', self.journal('rollback', D.OBSERVER, 'restored')] = (
            lambda: self.fs.__setitem__(target, b'unrelated drift'))
        with self.assertRaisesRegex(ValueError, 'deployment_cas:'):
            D.rollback(self.root, self.base)
        self.assertEqual(self.fs[target], b'unrelated drift')
        self.assertEqual(self.fs[self.root / D.OBSERVER], self.before[D.OBSERVER])
        self.assertNotIn(target, [p for p, _ in self.writes])
        self.writes.clear()
        self.events.clear()
        with self.assertRaisesRegex(ValueError, 'rollback_current_drift'):
            D.rollback(self.root, self.base)
        self.assert_no_writes()

    def test_already_restored_target_is_rechecked_after_preflight(self):
        self.deployed()
        target = self.root / D.OBSERVER
        self.fs[target] = self.before[D.OBSERVER]
        self.hooks['frozen', self.journal('rollback', D.OBSERVER, 'intent')] = (
            lambda: self.fs.__setitem__(target, b'late observer drift'))
        with self.assertRaisesRegex(ValueError, 'rollback_current_drift'):
            D.rollback(self.root, self.base)
        self.assertEqual(self.fs[target], b'late observer drift')
        self.assertFalse(self.writes)

    def test_rollback_progress_and_receipt_failures_resume(self):
        for phase in ('intent', 'restored', 'receipt'):
            with self.subTest(phase=phase):
                self.deployed(absent=(D.RUNNER, D.ADAPTER, D.R.CONFIG))
                path = (self.base / 'rollback.json' if phase == 'receipt'
                        else self.journal('rollback', D.ADAPTER, phase))
                self.fail('frozen', path)
                with self.assertRaisesRegex(OSError, 'INJECTED_frozen'):
                    D.rollback(self.root, self.base)
                D.rollback(self.root, self.base)
                self.assert_restored()

    def test_rollback_rechecks_all_targets_before_success_receipt(self):
        self.deployed()
        observer = self.root / D.OBSERVER
        self.hooks['frozen', self.journal('rollback', D.RELAY, 'restored')] = (
            lambda: self.fs.__setitem__(observer, b'late observer drift'))
        with self.assertRaisesRegex(ValueError, 'rollback_readback'):
            D.rollback(self.root, self.base)
        self.assertNotIn(self.base / 'rollback.json', self.fs)
        self.assertEqual(self.fs[observer], b'late observer drift')

    def test_receiver_drain_gate_uses_current_protected_state(self):
        self.deployed()
        directory = self.root / D.R.STATE / ('a' * 64)
        self.fs[directory / 'launch-intent.json'] = b'{}'
        with self.assertRaisesRegex(ValueError, 'inflight_receiver_drain_required'):
            D.rollback(self.root, self.base)
        self.assert_no_writes()
        self.fs[directory / 'completion.json'] = b'{}'
        D.rollback(self.root, self.base)
        self.assert_restored()


if __name__ == '__main__':
    unittest.main()
