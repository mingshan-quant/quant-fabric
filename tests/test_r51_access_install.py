"""Real temporary filesystem; host account/service calls are explicit fixtures."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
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
            return subprocess.CompletedProcess(argv, 1, '', 'User qfmain is not allowed to run sudo')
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
        second = self.instance.apply('0' * 64)
        self.assertEqual(second['status'], 'ALREADY_INSTALLED_NO_MUTATION')
        self.assertEqual((self.host.creates, self.host.enables, len(self.host.signals)), (1, 1, 2))
        self.assertEqual(self.files.read('/var/lib/unchanged-business.sqlite')[0], b'BUSINESS_IS_UNTOUCHED')

    def test_stale_preflight_rejects_before_creating_account_or_key(self):
        expected = self.preflight_sha()
        self.host.revision += 1
        with self.assertRaisesRegex(ValueError, 'preflight_changed'):
            self.instance.apply(expected)
        self.assertEqual(self.host.creates, 0)
        self.assertIsNone(self.files.read(install.KEYS, optional=True))
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)

    def test_policy_rejection_restores_files_and_preserves_expired_account(self):
        self.host.fail = 'validation'
        with self.assertRaisesRegex(ValueError, 'INJECTED_POLICY_REJECTION'):
            self.instance.apply(self.preflight_sha())
        self.assertTrue(self.host.expired)
        self.assertEqual(self.host.signals, [])
        self.assertEqual(self.files.read(install.CONFIG)[0], self.original)
        for path, name, mode in install.SOURCES:
            self.assertIsNone(self.files.read(path, optional=True))
        receipt = self.instance.receipt()
        self.assertEqual(receipt['phase'], 'FAILED_EXPIRED_FILES_RESTORED')
        self.assertEqual(receipt['rollback_errors'], [])

    def test_explicit_failed_receipt_recovery_then_retry_reuses_own_account(self):
        self.host.fail = 'validation'
        with self.assertRaises(ValueError):
            self.instance.apply(self.preflight_sha())
        failed = self.files.read(install.RECEIPT)[0]
        recovered = self.instance.recover(install.digest(failed))
        self.assertEqual(recovered['phase'], 'RECOVERED_EXPIRED_READY_FOR_RETRY')
        self.assertTrue(self.host.expired)
        self.host.fail = None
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


if __name__ == '__main__':
    unittest.main()
