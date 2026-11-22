import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / 'tools/r51_access_package.py'
SPEC = importlib.util.spec_from_file_location('r51_access_package', SOURCE)
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)
READER = SOURCE.with_name('r51_custody_reader.py').read_bytes()


class AccessPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.destination = self.root / 'candidate'

    def tearDown(self):
        self.temp.cleanup()

    def files(self):
        return package.artifacts(READER, package.PUBLIC_KEY)

    def test_checkout_cli_rebuilds_the_same_six_sources_from_any_cwd(self):
        result = subprocess.run([sys.executable, '-I', '-B', str(SOURCE),
            '--stage', str(self.destination)], cwd=str(self.root),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        spec = importlib.util.spec_from_file_location('installer_pins', SOURCE.with_name('r51_access_install.py'))
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        files = json.loads(result.stdout)['files']
        self.assertEqual({name:files[name] for name in installer.PACKAGE_HASHES}, installer.PACKAGE_HASHES)
        self.assertEqual(hashlib.sha256((self.destination / 'r51_access_dispatcher.py').read_bytes()).hexdigest(),
                         installer.PACKAGE_HASHES['r51_access_dispatcher.py'])
        plan = json.loads((self.destination / 'INSTALL_PLAN.json').read_bytes())
        self.assertFalse(plan['main_claim'])
        self.assertEqual(plan['main_preconditions'], 'NOT_CREATED_BY_INSTALLER')

    def test_checkout_cli_rejects_other_cas_hash_or_changed_cas_before_staging(self):
        changed = self.root / 'changed-cas.py'
        changed.write_bytes(SOURCE.with_name('r51_main_cas.py').read_bytes() + b'\n# fixture tamper\n')
        for arguments in (['--expected-cas-sha256', '0' * 64], ['--cas', str(changed)]):
            result = subprocess.run([sys.executable, '-I', '-B', str(SOURCE),
                '--stage', str(self.destination)] + arguments, cwd=str(self.root),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.destination.exists())

    def test_fixed_hash_and_exact_engineering_key_required(self):
        with self.assertRaisesRegex(ValueError, 'reader_hash_mismatch'):
            package.artifacts(READER + b'\n', package.PUBLIC_KEY)
        with self.assertRaisesRegex(ValueError, 'engineering_public_key_mismatch'):
            package.artifacts(READER, package.PUBLIC_KEY.replace(b'engineering', b'other'))

    def test_exact_readonly_commands_and_no_unverified_install_claim(self):
        files = self.files()
        self.assertIn(b'-I ', files['sshd-qfmain.conf.candidate'])
        self.assertIn(b'DisableForwarding yes', files['sshd-qfmain.conf.candidate'])
        self.assertIn(b'PermitUserRC no', files['sshd-qfmain.conf.candidate'])
        self.assertIn(b'AuthorizedKeysCommand none', files['sshd-qfmain.conf.candidate'])
        self.assertEqual(files['qfmain_authorized_keys.candidate'].count(package.PUBLIC_KEY), 1)
        sudoers = files['sudoers-qfmain.candidate'].decode()
        self.assertIn('NOPASSWD: ' + package.ROOT_COMMAND + '\n', sudoers)
        self.assertNotIn('*', sudoers)
        self.assertNotIn('SETENV:', sudoers)
        plan = json.loads(files['INSTALL_PLAN.json'])
        self.assertEqual(plan['status'], 'STAGED_CANDIDATE_NOT_INSTALLED')
        self.assertFalse(plan['main_claim'])
        self.assertFalse(plan['business_deployment'])
        self.assertEqual(plan['sshd_process_and_reload_target'],
                         ['sshd.service:22', 'quant-fabric-sshd-443.service:443'])
        self.assertIn('RECHECK_', plan['runtime_preflight'])

    def test_stage_is_idempotent_and_does_not_overwrite_changes(self):
        first = package.stage(self.destination, self.files())
        original = {path.name: (path.stat().st_ino, path.stat().st_mtime_ns)
                    for path in self.destination.iterdir()}
        self.assertEqual(package.stage(self.destination, self.files()), first)
        self.assertEqual({path.name: (path.stat().st_ino, path.stat().st_mtime_ns)
                          for path in self.destination.iterdir()}, original)
        protected = self.destination / 'r51_custody_reader.py'
        protected.write_bytes(b'UNCHANGED_UNRELATED_CONTENT')
        with self.assertRaisesRegex(ValueError, 'existing_stage_content_differs'):
            package.stage(self.destination, self.files())
        self.assertEqual(protected.read_bytes(), b'UNCHANGED_UNRELATED_CONTENT')

    def test_linked_stage_and_hardlinked_file_are_denied(self):
        real = self.root / 'real'
        real.mkdir(mode=0o700)
        self.destination.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'unsafe_stage_directory'):
            package.stage(self.destination, self.files())
        self.destination.unlink()
        package.stage(self.destination, self.files())
        os.link(self.destination / 'r51_custody_reader.py', self.root / 'outside-copy')
        with self.assertRaisesRegex(ValueError, 'unsafe_existing_stage_file'):
            package.stage(self.destination, self.files())

    def test_linked_parent_and_path_name_escape_are_denied(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'unsafe_stage_parent'):
            package.stage(alias / 'candidate', self.files())
        with self.assertRaisesRegex(ValueError, 'stage_name'):
            package.stage(self.destination, {'../outside': b'x'})
        self.assertFalse((self.root / 'outside').exists())

    def test_cas_binding_requires_explicit_hash_and_one_fixed_sudo_command(self):
        cas = b'# FIXTURE_CAS_SOURCE_ONLY\n'
        with self.assertRaisesRegex(ValueError, 'reviewed_cas_hash_mismatch'):
            package.artifacts(READER, package.PUBLIC_KEY, cas, '0' * 64)
        files = package.artifacts(READER, package.PUBLIC_KEY, cas, package.digest(cas))
        plan = json.loads(files['INSTALL_PLAN.json'])
        self.assertFalse(plan['main_claim'])
        self.assertEqual(plan['main_preconditions'], 'NOT_CREATED_BY_INSTALLER')
        self.assertIn('/dispatcher-', plan['root_command'])
        self.assertEqual(files['sudoers-qfmain.candidate'].decode().count('NOPASSWD:'), 1)
        self.assertNotIn('--restore-original-231', files['sudoers-qfmain.candidate'].decode())

    def test_dispatcher_routes_only_exact_engineering_commands_without_a_shell(self):
        class Executed(Exception):
            pass

        source, cas_path = package.dispatcher('a' * 64)
        namespace = {'__name__': 'dispatcher_fixture', '__file__': '/fixed/dispatcher.py'}
        exec(compile(source, '<dispatcher-fixture>', 'exec'), namespace)
        checked = []

        def check(path, expected):
            checked.append((path, expected))

        def execute(path, argv, environment):
            self.assertEqual(path, '/usr/libexec/platform-python3.6')
            self.assertEqual(argv, [path, '-I', checked[-1][0], '--serve'])
            self.assertEqual(set(environment), {'PATH', 'SUDO_USER', 'SSH_ORIGINAL_COMMAND'})
            raise Executed()

        task = 'r51-main-20261029-r1'
        commands = ['engineering ledger-read', 'engineering ledger-status ' + task,
                    'engineering ledger-claim ' + task, 'read ledger231',
                    'engineering ledger-claim ' + task + ';id', '--restore-original-231']
        expected = [cas_path, cas_path, cas_path, package.INSTALLED_READER,
                    package.INSTALLED_READER, package.INSTALLED_READER]
        for command, target in zip(commands, expected):
            with self.subTest(command=command), \
                 mock.patch.object(namespace['os'], 'geteuid', return_value=0), \
                 mock.patch.object(namespace['os'], 'execve', side_effect=execute), \
                 mock.patch.object(namespace['Path'], 'lstat', return_value=SimpleNamespace(st_uid=0,st_mode=0o100600)), \
                 mock.patch.dict(namespace['os'].environ, {'SUDO_USER':'qfmain','SSH_ORIGINAL_COMMAND':command}, clear=True), \
                 mock.patch.object(namespace['sys'], 'argv', ['fixture','--serve']):
                namespace['checked_source'] = check
                with self.assertRaises(Executed):
                    namespace['main']()
                self.assertEqual(checked[-1][0], target)


if __name__ == '__main__':
    unittest.main()
