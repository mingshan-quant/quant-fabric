"""Real temporary filesystem; host account/service calls are explicit fixtures."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import multiprocessing
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('r51_access_install', BASE / 'tools/r51_access_install.py')
install = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(install)


class FixtureHost:
    def __init__(self, files):
        self.files = files
        self.current = None
        self.expired = True
        self.creates = 0
        self.enables = 0
        self.signals = []
        self.commands = []
        self.fail = None
        self.revision = 1

    def account(self):
        return self.current

    def is_expired(self):
        return self.expired

    def password_locked(self):
        return True

    def controller(self, unit):
        return {'unit': unit, 'pid': 100 if unit == install.UNITS[0] else 200,
                'starttime': str(self.revision), 'argv': ['/usr/sbin/sshd', '-D'],
                'raw_argv_sha256': 'fixture'}

    def effective(self, controller, config):
        return {'usepam': 'yes', 'permituserenvironment': 'no'}

    def run(self, argv, allow_failure=False):
        self.commands.append(argv)
        if argv[:5] == ['/usr/bin/sudo', '-n', '-l', '-U', 'qfmain']:
            return subprocess.CompletedProcess(argv, 0,
                'User qfmain is not allowed to run sudo on cloud-hub-01.\n', '')
        return subprocess.CompletedProcess(argv, 0, '', '')

    def create_expired_account(self):
        self.creates += 1
        self.current = {'uid': 999, 'gid': 999, 'home': install.HOME,
                        'shell': '/bin/sh', 'groups': [999]}
        self.expired = True

    def check_policy(self, controller, config):
        data = Path(config).read_bytes()
        assert install.BEGIN in data
        assert b'AuthorizedKeysCommand none' in data
        if self.fail == 'validation':
            raise ValueError('INJECTED_POLICY_REJECTION')
        if self.fail == 'foreign-change' and config == str(self.files.path(install.CONFIG)):
            self.files.path(install.CONFIG).write_bytes(b'UNRELATED_NEW_OPERATOR_BYTES')
            raise ValueError('INJECTED_CONCURRENT_OPERATOR')
        return {'values': {'authorizedkeyscommand': 'none'}, 'text': 'fixture effective policy\n',
                'sha256': install.digest(b'fixture effective policy\n')}

    def sudo_readback(self):
        return {'stdout': '(root) NOPASSWD: ' + install.ROOT_COMMAND,
                'stderr': '', 'sha256': 'fixture'}

    def reload(self, controller):
        assert self.expired, 'ACCOUNT_ENABLED_BEFORE_BOTH_SSH_MASTERS'
        if self.fail == 'identity':
            raise ValueError('sshd_identity_changed_before_signal')
        self.signals.append(controller['unit'])
        if self.fail == 'signal-unknown':
            raise TimeoutError('INJECTED_UNKNOWN_SIGNAL_RESULT')

    def unexpire(self):
        assert self.signals == list(install.UNITS)
        self.enables += 1
        self.expired = False

    def expire(self):
        self.expired = True


class InstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package_temp = tempfile.TemporaryDirectory(dir=str(Path.home()))
        cls.package_path = Path(cls.package_temp.name) / 'fixed-package'
        source = BASE / 'tools/r51_access_package.py'
        spec = importlib.util.spec_from_file_location('r51_access_package_for_install', source)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        builder.stage(cls.package_path, builder.artifacts(
            (BASE / 'tools/r51_custody_reader.py').read_bytes(), builder.PUBLIC_KEY,
            (BASE / 'tools/r51_main_cas.py').read_bytes(), builder.CAS_SHA256))

    @classmethod
    def tearDownClass(cls):
        cls.package_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=str(Path.home()))
        self.root = Path(self.temp.name).resolve()
        self.files = install.Files(self.root, os.geteuid())
        self.original = (b'# ORIGINAL BYTES\nAuthorizedKeysCommand /usr/bin/ecs_config_instance_connect --uid %U\n'
                         b'Match User qfl01repair\n ForceCommand /fixed/existing/python3.11-wrapper\nMatch all\n')
        self.write(install.CONFIG, self.original, 0o644)
        self.write('/etc/sudoers', b'root ALL=(ALL) ALL\n#includedir /etc/sudoers.d\n', 0o440)
        self.files.path('/etc/sudoers.d').mkdir(mode=0o750)
        self.write('/var/lib/unchanged-business.sqlite', b'BUSINESS_IS_UNTOUCHED', 0o600)
        for binary in (install.PYTHON, install.SSHD, '/usr/sbin/useradd', '/usr/sbin/visudo',
                       '/usr/bin/sudo', '/usr/bin/systemctl', '/usr/bin/chage', '/usr/bin/passwd'):
            self.write(binary, ('FIXTURE_BINARY:' + binary).encode(), 0o755)
        self.patch = mock.patch.object(install, 'ORIGINAL_CONFIG_SHA', install.digest(self.original))
        self.patch.start()
        self.host = FixtureHost(self.files)
        self.instance = install.Installer(self.files, self.host, self.package_path)

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def write(self, absolute, data, mode):
        path = self.files.path(absolute)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)

    def preflight_sha(self):
        snapshot = self.instance.preflight()
        return install.digest(json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode())

    def test_real_file_install_preserves_legacy_bytes_and_is_idempotent(self):
        result = self.instance.apply(self.preflight_sha())
        self.assertEqual(result['phase'], 'ACTIVATION_SENT_REQUIRES_MINI_READBACK')
        self.assertEqual(result['preflight']['config_mode'], 0o644)
        self.assertEqual(self.host.creates, 1)
        self.assertEqual(self.host.signals, list(install.UNITS))
        self.assertFalse(self.host.expired)
        self.assertEqual(self.files.read(install.BACKUP), (self.original, 0o600))
        self.assertTrue(self.files.read(install.CONFIG)[0].startswith(self.original + install.BEGIN))
        self.assertEqual(self.files.read(install.READER)[1], 0o600)
        self.assertEqual(self.files.read(install.SUDOERS)[1], 0o440)
        self.assertEqual(self.files.path(install.AUDIT_DIR).stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.files.path(install.ENGINEERING).stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.files.path(install.ENGINEERING) / 'OPERATING_LEDGER.json').exists())
        self.assertFalse((self.files.path(install.ENGINEERING) / 'PRECLAIM_REVIEW.json').exists())
        self.assertFalse(result['root_seed_executed'])
        self.assertFalse(result['preclaim_receipt_created'])
        self.assertEqual(set(result['installed_sshd_effective']),set(install.UNITS))
        self.assertIn('sudo_policy_readback',result)
        second = self.instance.apply('0' * 64)
        self.assertEqual(second['status'], 'ALREADY_INSTALLED_NO_MUTATION')
        self.assertEqual((self.host.creates, self.host.enables, len(self.host.signals)), (1, 1, 2))
        self.assertEqual(self.files.read('/var/lib/unchanged-business.sqlite')[0], b'BUSINESS_IS_UNTOUCHED')

    def assert_native_sudo_denial_allows_install(self, returncode):
        original = self.host.run
        observed = []
        def native(argv, allow_failure=False):
            if argv == ['/usr/bin/sudo', '-n', '-l', '-U', 'qfmain']:
                self.assertTrue(allow_failure)
                observed.append(returncode)
                return subprocess.CompletedProcess(argv, returncode,
                    'User qfmain is not allowed to run sudo on cloud-hub-01.\n', '')
            return original(argv, allow_failure)
        self.host.run = native
        result = self.instance.apply(self.preflight_sha())
        self.assertEqual(observed, [returncode])
        self.assertEqual(result['phase'], 'ACTIVATION_SENT_REQUIRES_MINI_READBACK')
        self.assertEqual(self.host.signals, list(install.UNITS))
        self.assertEqual(self.host.enables, 1)
        self.assertEqual(self.files.read(install.SUDOERS)[1], 0o440)
        self.assertFalse(result['root_seed_executed'])
        self.assertFalse(result['preclaim_receipt_created'])

    def test_native_sudo_denial_exact_stdout_rc0_allows_fixed_install(self):
        self.assert_native_sudo_denial_allows_install(0)

    def test_native_sudo_denial_exact_stdout_rc1_allows_fixed_install(self):
        self.assert_native_sudo_denial_allows_install(1)

    def test_noncanonical_or_authorized_sudo_baseline_rejects_before_live_install(self):
        denied = 'User qfmain is not allowed to run sudo on cloud-hub-01.\n'
        allowed = ('User qfmain may run the following commands on cloud-hub-01:\n'
                   '    (ALL) ALL\n')
        cases = [
            ('allowed-command', 0, allowed, ''),
            ('denial-plus-allowed-command', 1, denied + allowed, ''),
            ('allowed-plus-denial', 0, allowed + denied, ''),
            ('stdout-and-stderr-denial', 1, denied, denied),
            ('stderr-only-denial', 1, '', denied),
            ('stderr-warning', 0, denied, 'sudo: warning: unexpected policy state\n'),
            ('stdout-warning', 0, 'sudo: warning: unexpected policy state\n' + denied, ''),
            ('wrong-user', 0, denied.replace('qfmain', 'somebody'), ''),
            ('wrong-host', 1, denied.replace('cloud-hub-01', 'other-hub'), ''),
            ('substring-host', 0, denied.replace('cloud-hub-01', 'cloud-hub-01.evil'), ''),
            ('leading-blank', 0, '\n' + denied, ''),
            ('trailing-blank', 1, denied + '\n', ''),
            ('missing-newline', 0, denied.rstrip('\n'), ''),
            ('truncated-legacy-substring', 1, 'User qfmain is not allowed to run sudo', ''),
            ('duplicate-denial', 0, denied + denied, ''),
            ('unknown-rc2', 2, denied, ''),
            ('unknown-rc127', 127, denied, ''),
            ('signal-returncode', -9, denied, ''),
        ]
        original = self.host.run
        for label, returncode, stdout, stderr in cases:
            with self.subTest(label=label):
                def response(argv, allow_failure=False):
                    if argv == ['/usr/bin/sudo', '-n', '-l', '-U', 'qfmain']:
                        self.assertTrue(allow_failure)
                        return subprocess.CompletedProcess(argv, returncode, stdout, stderr)
                    return original(argv, allow_failure)
                self.host.run = response
                with self.assertRaisesRegex(ValueError, 'preexisting_sudo_authority'):
                    self.instance.apply(self.preflight_sha())
                self.assertEqual(self.host.signals, [])
                self.assertEqual(self.host.enables, 0)
                self.assertTrue(self.host.expired)
                self.assertEqual(self.files.read(install.CONFIG)[0], self.original)
                for path, name, mode in install.SOURCES:
                    self.assertIsNone(self.files.read(path, optional=True))
                receipt = self.instance.receipt()
                self.assertEqual(receipt['phase'], 'FAILED_EXPIRED_FILES_RESTORED')
                self.assertEqual(receipt['rollback_errors'], [])
                self.assertFalse(receipt['guard_signal_unknown'])
                self.assertFalse(receipt['account_enable_completion_unconfirmed'])
                raw = self.files.read(install.RECEIPT)[0]
                self.instance.recover(install.digest(raw))
        self.assertEqual(self.host.creates, 1)
        self.assertEqual(self.files.read('/var/lib/unchanged-business.sqlite')[0], b'BUSINESS_IS_UNTOUCHED')

    def test_stale_preflight_rejects_before_creating_account_or_key(self):
        expected = self.preflight_sha()
        self.host.revision += 1
        with self.assertRaisesRegex(ValueError, 'preflight_changed'):
            self.instance.apply(expected)
        self.assertEqual(self.host.creates, 0)
        self.assertIsNone(self.files.read(install.KEYS, optional=True))
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)

    def test_policy_rejection_happens_before_account_or_live_sudoers(self):
        self.host.fail = 'validation'
        with self.assertRaisesRegex(ValueError, 'INJECTED_POLICY_REJECTION'):
            self.instance.apply(self.preflight_sha())
        self.assertTrue(self.host.expired)
        self.assertEqual(self.host.creates, 0)
        self.assertEqual(self.host.signals, [])
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)
        for path, name, mode in install.SOURCES:
            self.assertIsNone(self.files.read(path, optional=True))
        receipt = self.instance.receipt()
        self.assertEqual(receipt['phase'], 'FAILED_NO_ACCOUNT_CREATED_FILES_RESTORED')
        self.assertEqual(receipt['rollback_errors'], [])

    def test_temporary_sudoers_parse_failure_precedes_account_and_live_policy(self):
        original=self.host.run
        def reject(argv,allow_failure=False):
            if argv[:2]==['/usr/sbin/visudo','-cf']:
                self.assertIsNone(self.files.read(install.SUDOERS,optional=True))
                raise ValueError('SYNTHETIC temporary visudo refusal')
            return original(argv,allow_failure)
        self.host.run=reject
        with self.assertRaisesRegex(ValueError,'temporary visudo refusal'):
            self.instance.apply(self.preflight_sha())
        self.assertEqual(self.host.creates,0)
        self.assertIsNone(self.files.read(install.SUDOERS,optional=True))

    def test_explicit_failed_receipt_recovery_then_retry_reuses_own_account(self):
        self.host.fail = 'signal-unknown'
        with self.assertRaises(TimeoutError):
            self.instance.apply(self.preflight_sha())
        failed = self.files.read(install.RECEIPT)[0]
        recovered = self.instance.recover(install.digest(failed))
        self.assertEqual(recovered['phase'], 'RECOVERED_EXPIRED_READY_FOR_RETRY')
        self.assertTrue(self.host.expired)
        self.host.fail = None
        self.host.signals = []
        self.instance.apply(self.preflight_sha())
        self.assertEqual(self.host.creates, 1)
        self.assertEqual(self.host.enables, 1)
        self.assertTrue(self.files.path(install.STATE,).exists())

    def test_unknown_signal_result_never_sends_a_second_signal_or_enables_account(self):
        self.host.fail = 'signal-unknown'
        with self.assertRaises(TimeoutError):
            self.instance.apply(self.preflight_sha())
        self.assertEqual(self.host.signals, [install.UNITS[0]])
        self.assertEqual(self.host.enables, 0)
        self.assertTrue(self.host.expired)
        self.assertEqual(self.instance.receipt()['phase'], 'FAILED_EXPIRED_REQUIRES_SSH_MASTER_READBACK')

    def test_unrelated_concurrent_bytes_survive_failed_restore(self):
        self.host.fail = 'foreign-change'
        with self.assertRaises(ValueError):
            self.instance.apply(self.preflight_sha())
        self.assertEqual(self.files.read(install.CONFIG)[0], b'UNRELATED_NEW_OPERATOR_BYTES')
        self.assertTrue(any(install.CONFIG in x for x in self.instance.receipt()['rollback_errors']))
        self.assertTrue(self.host.expired)

    def test_unknown_existing_account_is_never_adopted(self):
        self.host.create_expired_account()
        with self.assertRaisesRegex(ValueError, 'existing_qfmain_requires_receipt_inspection'):
            self.instance.preflight()
        self.assertEqual(self.host.signals, [])

    def test_nofollow_and_compare_reject_without_overwriting(self):
        alias = self.files.path('/etc/ssh/alias')
        alias.symlink_to(self.files.path(install.CONFIG))
        with self.assertRaises(OSError):
            self.files.read('/etc/ssh/alias')
        with self.assertRaisesRegex(ValueError, 'file_compare_failed'):
            self.files.replace(install.CONFIG, b'NO', '0' * 64, 0o644)
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)

    def test_other_process_install_lock_refuses_without_waiting_or_creating_account(self):
        self.files.directory(install.STATE, 0o700)
        lock = self.files.path(install.STATE + '/.access-install.lock')
        lock.write_bytes(b'')
        lock.chmod(0o600)
        code = ('import fcntl,sys; f=open(sys.argv[1],"r+"); '
                'fcntl.flock(f,fcntl.LOCK_EX); print("LOCKED",flush=True); sys.stdin.readline()')
        child = subprocess.Popen([sys.executable,'-I','-B','-c',code,str(lock)],
                                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE,universal_newlines=True)
        try:
            ready,_,_=select.select([child.stdout],[],[],3)
            self.assertTrue(ready)
            self.assertEqual(child.stdout.readline().strip(),'LOCKED')
            with self.assertRaisesRegex(ValueError,'access_install_busy'):
                self.instance.apply('0'*64)
            self.assertEqual(self.host.creates,0)
            self.assertEqual(self.host.signals,[])
        finally:
            child.communicate(input='RELEASE\n',timeout=3)


class ReloadObservationTests(unittest.TestCase):
    def setUp(self):
        self.host = install.Host()
        self.before = {'unit': install.UNITS[0], 'pid': 974, 'starttime': 'fixed',
                       'argv': ['/usr/sbin/sshd','-D'], 'raw_argv_sha256': 'original',
                       'listen_inodes': ['100','101']}

    def test_same_master_new_listeners_prove_reload_without_second_signal(self):
        after=dict(self.before,listen_inodes=['200','201'],raw_argv_sha256='new-title')
        with mock.patch.object(self.host,'controller',side_effect=[self.before,self.before,after]), \
             mock.patch.object(self.host,'run') as run, \
             mock.patch.object(install.time,'monotonic',side_effect=[0,0,0.1]), \
             mock.patch.object(install.time,'sleep'):
            self.assertEqual(self.host.reload(self.before),after)
            run.assert_called_once_with(['/usr/bin/systemctl','kill','--kill-who=main',
                                         '--signal=HUP',install.UNITS[0]])

    def test_hup_delivery_without_new_listeners_never_counts_as_reload(self):
        with mock.patch.object(self.host,'controller',return_value=self.before), \
             mock.patch.object(self.host,'run') as run, \
             mock.patch.object(install.time,'monotonic',side_effect=[0,0,6]), \
             mock.patch.object(install.time,'sleep'):
            with self.assertRaisesRegex(ValueError,'reload_not_observed'):
                self.host.reload(self.before)
            self.assertEqual(run.call_count,1)


class PersistentFixtureHost(FixtureHost):
    """Disk-backed account double only, so real killed installers can be inspected."""
    def __init__(self, files):
        super().__init__(files)
        self.state = files.path('/fixture-host.json')
        if self.state.exists():
            self.sync()
        else:
            self.save()

    def sync(self):
        value = json.loads(self.state.read_text())
        for key in ('current', 'expired', 'creates', 'enables', 'signals'):
            setattr(self, key, value[key])

    def save(self):
        self.state.write_text(json.dumps({key:getattr(self,key) for key in
            ('current','expired','creates','enables','signals')}))
        self.state.chmod(0o600)

    def account(self):
        self.sync()
        return self.current

    def is_expired(self):
        self.sync()
        return self.expired

    def create_expired_account(self):
        self.sync();super().create_expired_account();self.save()

    def expire(self):
        self.sync();super().expire();self.save()

    def unexpire(self):
        self.sync();super().unexpire();self.save()

    def reload(self, controller):
        self.sync()
        try:super().reload(controller)
        finally:self.save()


class InterruptedRecoveryTests(unittest.TestCase):
    setUp = InstallTests.setUp
    tearDown = InstallTests.tearDown
    write = InstallTests.write
    preflight_sha = InstallTests.preflight_sha

    @classmethod
    def setUpClass(cls):
        InstallTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        InstallTests.tearDownClass.__func__(cls)

    def persistent(self):
        self.host = PersistentFixtureHost(self.files)
        self.instance = install.Installer(self.files, self.host, self.package_path)

    def reset_signal_fixture(self):
        self.host.sync();self.host.signals=[];self.host.save()

    def assert_recovered(self, raw):
        before = list(self.host.signals)
        result = self.instance.recover(install.digest(raw))
        self.assertEqual(result['phase'], 'RECOVERED_EXPIRED_READY_FOR_RETRY')
        if result['account_created'] is not None:
            self.assertTrue(self.host.is_expired())
            self.assertTrue(self.host.password_locked())
        self.assertEqual(self.host.signals, before, 'recovery must send no HUP')
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)
        for path, name, mode in install.SOURCES:
            self.assertIsNone(self.files.read(path, optional=True))
        self.instance.preflight()

    def fresh_persistent_fixture(self):
        # Each interrupted phase is a new synthetic machine, never a receipt
        # flag/phase edit pretending an unsafe production run was reconciled.
        self.tearDown();self.setUp();self.persistent()

    def assert_recovery_policy(self, raw):
        value=json.loads(raw)
        if value.get('account_enable_completion_unconfirmed') or value.get('guard_signal_unknown'):
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):
                self.instance.recover(install.digest(raw))
            self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
            for path,name,mode in install.SOURCES:
                self.assertEqual(self.files.read(path),(self.instance.package[name],mode))
        else:self.assert_recovered(raw)

    def test_keyboard_interrupt_matrix_recovers_safe_phases_and_retains_enable_unknown(self):
        self.persistent()
        early = ['PREPARED', 'CANDIDATES_VALIDATED_ACCOUNT_DISABLED']
        phases = early + sorted(install.RECOVERABLE_PHASES - set(early)) + ['ACTIVATION_SENT_REQUIRES_MINI_READBACK']
        for phase in phases:
            with self.subTest(phase=phase):
                self.fresh_persistent_fixture()
                self.reset_signal_fixture();record=self.instance.record;fired=[False]
                self.host.fail='signal-unknown' if phase=='ROLLBACK_PENDING' else None
                def interrupt(value):
                    record(value)
                    if value['phase']==phase and not fired[0]:
                        fired[0]=True;raise KeyboardInterrupt('SYNTHETIC interrupted durable phase')
                self.instance.record=interrupt
                try:
                    with self.assertRaises(KeyboardInterrupt):self.instance.apply(self.preflight_sha())
                finally:self.instance.record=record
                self.assertTrue(fired[0])
                self.assert_recovery_policy(self.files.read(install.RECEIPT)[0])

    def kill_at(self, phase):
        self.reset_signal_fixture();parent,child=multiprocessing.Pipe()
        def run():
            host=PersistentFixtureHost(self.files)
            if phase=='ROLLBACK_PENDING':host.fail='signal-unknown'
            instance=install.Installer(self.files,host,self.package_path)
            original=instance.record
            def pause(value):
                original(value)
                if phase=='ROLLBACK_PENDING_AFTER_TERMINAL' and value['phase']=='ACTIVATION_SENT_REQUIRES_MINI_READBACK':
                    raise KeyboardInterrupt('SYNTHETIC acknowledgement interruption')
                if phase=='ROLLBACK_PENDING_AFTER_TERMINAL' and value['phase']=='ROLLBACK_PENDING':
                    child.send('DURABLE');child.recv()
                if value['phase']==phase:
                    child.send('DURABLE');child.recv()
            instance.record=pause
            if phase in ('AFTER_UNEXPIRE','ACCOUNT_CREATED_BEFORE_IDENTITY_RECORDED'):
                name='unexpire' if phase=='AFTER_UNEXPIRE' else 'create_expired_account'
                action=getattr(host,name)
                def pending():action();child.send('SIDE_EFFECT_COMPLETE');child.recv()
                setattr(host,name,pending)
            instance.apply(self.preflight_sha())
        worker=multiprocessing.get_context('fork').Process(target=run)
        worker.start();child.close()
        try:
            self.assertTrue(parent.poll(5), 'fixture installer failed to reach phase '+phase)
            self.assertIn(parent.recv(),('DURABLE','SIDE_EFFECT_COMPLETE'))
            raw=self.files.read(install.RECEIPT)[0]
            with self.assertRaisesRegex(ValueError,'access_install_busy'):
                self.instance.recover(install.digest(raw))
            os.kill(worker.pid,signal.SIGKILL);worker.join(3)
            self.assertEqual(worker.exitcode,-signal.SIGKILL)
            self.host.sync()
            return raw
        finally:
            if worker.is_alive():os.kill(worker.pid,signal.SIGKILL);worker.join(3)
            parent.close()

    def test_real_SIGKILL_matrix_releases_lock_but_enable_unknown_still_refuses_recovery(self):
        self.persistent()
        early = ['PREPARED', 'CANDIDATES_VALIDATED_ACCOUNT_DISABLED']
        for phase in early + sorted(install.RECOVERABLE_PHASES - set(early)):
            with self.subTest(phase=phase):
                self.fresh_persistent_fixture();self.assert_recovery_policy(self.kill_at(phase))
        self.fresh_persistent_fixture()
        raw=self.kill_at('AFTER_UNEXPIRE')
        self.assertFalse(self.host.is_expired())
        self.assert_recovery_policy(raw)

    def test_SIGKILL_unrecorded_new_identity_is_refused_without_adoption(self):
        self.persistent();raw=self.kill_at('ACCOUNT_CREATED_BEFORE_IDENTITY_RECORDED')
        self.assertIsNone(json.loads(raw)['account_created'])
        known=self.host.account()
        with self.assertRaisesRegex(ValueError,'unknown_account_outcome'):
            self.instance.recover(install.digest(raw))
        self.assertEqual(self.host.account(),known)
        self.assertEqual(self.files.read(install.RECEIPT)[0],raw)

    def test_SIGKILL_after_terminal_receipt_is_idempotent_and_not_faked_as_failure(self):
        self.persistent();raw=self.kill_at('ACTIVATION_SENT_REQUIRES_MINI_READBACK')
        with self.assertRaisesRegex(ValueError,'not_a_recoverable_bootstrap'):
            self.instance.recover(install.digest(raw))
        self.assertEqual(self.instance.installed()['status'],'ALREADY_INSTALLED_NO_MUTATION')
        self.assertEqual(self.files.read(install.RECEIPT)[0],raw)

    def test_SIGKILL_during_rollback_after_terminal_write_preserves_recovery_intent(self):
        self.persistent();raw=self.kill_at('ROLLBACK_PENDING_AFTER_TERMINAL')
        self.assertEqual(json.loads(raw)['phase'],'ROLLBACK_PENDING')
        self.assertFalse(self.host.is_expired())
        self.assert_recovered(raw)

    def test_umask077_new_directories_are_exact_without_chmod_existing_ones(self):
        previous=os.umask(0o077)
        try:result=self.instance.apply(self.preflight_sha())
        finally:os.umask(previous)
        for path,mode in ((install.HOME,0o755),(install.AUDIT_DIR,0o700),(install.ENGINEERING,0o700),
                          (str(Path(install.READER).parent),0o755)):
            self.assertEqual(self.files.directory_info(path)['mode'],mode)
        self.assertEqual(result['phase'],'ACTIVATION_SENT_REQUIRES_MINI_READBACK')

    def test_only_fixed_system_binaries_allow_hardlinks_and_source_still_denies(self):
        binary=self.files.path(install.PYTHON);os.link(binary,self.files.path('/python-binary-alias'))
        snapshot=self.instance.preflight()
        self.assertEqual(snapshot['binaries_sha256'][install.PYTHON],install.digest(binary.read_bytes()))
        with self.assertRaisesRegex(ValueError,'unsafe_links_or_size'):self.files.read(install.PYTHON)
        with self.assertRaisesRegex(ValueError,'not_a_fixed_system_binary'):
            self.files.read(install.CONFIG,system_binary=True)
        self.instance.apply(self.preflight_sha())
        os.link(self.files.path(install.READER),self.files.path('/reader-alias'))
        with self.assertRaisesRegex(ValueError,'unsafe_links_or_size'):self.instance.installed()

    def test_SIGKILL_parent_does_not_release_lock_while_guarded_host_command_lives(self):
        ready=self.root/'command-ready';release=self.root/'command-release';done=self.root/'command-done'
        code=('import os,sys,time;from pathlib import Path;os.closerange(3,256);'
              'ready,release,done=map(Path,sys.argv[1:]);ready.write_text("READY");'
              'deadline=time.monotonic()+5\n'
              'while not release.exists() and time.monotonic()<deadline:time.sleep(.02)\n'
              'done.write_text("DONE")')
        def execute():
            host=install.Host();instance=install.Installer(self.files,host,self.package_path)
            with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock():
                host.run([sys.executable,'-I','-c',code,str(ready),str(release),str(done)])
        worker=multiprocessing.get_context('fork').Process(target=execute);worker.start()
        try:
            deadline=time.monotonic()+5
            while not ready.exists() and time.monotonic()<deadline:time.sleep(.02)
            self.assertTrue(ready.exists())
            os.kill(worker.pid,signal.SIGKILL);worker.join(3)
            self.assertEqual(worker.exitcode,-signal.SIGKILL)
            with self.assertRaisesRegex(ValueError,'access_install_busy'):
                with self.instance.install_lock():self.fail('orphan command lost installer mutex')
            release.write_text('RELEASE');deadline=time.monotonic()+5;available=False
            while time.monotonic()<deadline:
                try:
                    with self.instance.install_lock():available=True
                    break
                except ValueError:time.sleep(.02)
            self.assertTrue(done.exists());self.assertTrue(available)
        finally:
            release.write_text('RELEASE')
            if worker.is_alive():os.kill(worker.pid,signal.SIGKILL);worker.join(3)


class SudoPolicyReadbackTests(unittest.TestCase):
    def test_full_sshd_effective_text_is_retained_including_unchecked_fields(self):
        host=install.Host()
        values={'authenticationmethods':'publickey','pubkeyauthentication':'yes',
            'passwordauthentication':'no','kbdinteractiveauthentication':'no',
            'authorizedkeyscommand':'none','authorizedkeysfile':install.KEYS,
            'forcecommand':'/usr/bin/sudo -n '+install.ROOT_COMMAND,'disableforwarding':'yes',
            'permittty':'no','permituserrc':'no','permituserenvironment':'no','usepam':'yes',
            'trustedusercakeys':'none','pubkeyacceptedkeytypes':'ssh-ed25519',
            'chrootdirectory':'none','permittunnel':'no'}
        text=''.join(key+' '+value+'\n' for key,value in sorted(values.items()))
        with mock.patch.object(host,'run',return_value=subprocess.CompletedProcess([],0,text,'')):
            evidence=host.check_policy({'argv':[install.SSHD,'-D']},'/controlled/config')
        self.assertEqual(evidence,{'text':text,'values':values,'sha256':install.digest(text.encode())})

    def test_exact_fixed_command_is_recorded_with_full_policy_hash(self):
        host=install.Host();text='Matching Defaults entries for qfmain on hub:\n env_reset\n\nUser qfmain may run the following commands on hub:\n    (root) NOPASSWD: '+install.ROOT_COMMAND+'\n'
        with mock.patch.object(host,'run',return_value=subprocess.CompletedProcess([],0,text,'')):
            evidence=host.sudo_readback()
        self.assertEqual(evidence['sha256'],install.digest(text.encode()))
        self.assertEqual(evidence['stdout'],text)

    def test_extra_or_missing_permission_is_not_accepted_as_exact(self):
        host=install.Host()
        for text in ('User qfmain may run the following commands on hub:\n (root) NOPASSWD: '+install.ROOT_COMMAND+'\n (ALL) ALL\n','UNRECOGNIZED FORMAT'):
            with mock.patch.object(host,'run',return_value=subprocess.CompletedProcess([],0,text,'')),self.assertRaises(ValueError):
                host.sudo_readback()


if __name__ == '__main__':
    unittest.main()
