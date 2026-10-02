"""Temporary local keys only: no SSH authentication, UI, or remote operations."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'deploy/hub_github/prepare_identity.py'
SPEC = importlib.util.spec_from_file_location('hub_github_identity', SOURCE)
IDENTITY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(IDENTITY)
PIN_HOST, PIN_TYPE, PIN_KEY = IDENTITY.HOST_KEY.split()


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed_temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.seed_temp.cleanup)
        cls.seed = Path(cls.seed_temp.name).resolve() / 'seed'
        IDENTITY.prepare(cls.seed)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.directory = self.base / 'identity'
        shutil.copytree(self.seed, self.directory)
        self.key = self.directory / 'quant-fabric-ed25519'
        self.public = self.key.with_suffix('.pub')
        self.known = self.directory / 'github_known_hosts'
        self.key_digest = self.digest(self.key)

    @staticmethod
    def digest(path):
        # Assertions compare digests, never private key bytes.
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def entry(self, hosts, key_type=PIN_TYPE, key_value=PIN_KEY):
        return f'{hosts} {key_type} {key_value}\n'

    def assert_secure(self):
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        for path in (self.key, self.public, self.known):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(self.digest(self.key), self.key_digest)

    def test_fresh_identity_and_rerun_preserve_private_key(self):
        fresh = self.base / 'fresh'
        first = IDENTITY.prepare(fresh)
        key = Path(first['key_path'])
        digest = self.digest(key)
        with patch.object(IDENTITY.subprocess, 'run', wraps=subprocess.run) as run:
            second = IDENTITY.prepare(fresh)
        self.assertTrue(all('-N' not in call.args[0] for call in run.call_args_list))
        self.assertEqual(first, second)
        self.assertEqual(self.digest(key), digest)
        self.assertFalse(second['private_bytes_disclosed'])
        self.assertFalse(second['github_enrolled'])

    def test_ip_alias_is_idempotent_and_repairs_permissions(self):
        content = IDENTITY.HOST_KEY + self.entry('[140.82.112.36]:443')
        self.known.write_text(content)
        os.chmod(self.directory, 0o755)
        for path in (self.key, self.public, self.known):
            os.chmod(path, 0o644)
        with patch.object(IDENTITY.subprocess, 'run', wraps=subprocess.run) as run:
            first = IDENTITY.prepare(self.directory)
            second = IDENTITY.prepare(self.directory)
        self.assertTrue(all('-N' not in call.args[0] for call in run.call_args_list))
        self.assertEqual(first, second)
        self.assertEqual(self.known.read_text(), content)
        self.assert_secure()

    def test_combined_hosts_comments_duplicates_and_hashed_alias(self):
        salt = base64.b64encode(b's' * 20).decode()
        hashed = base64.b64encode(b'h' * 20).decode()
        contents = (
            self.entry(f'{PIN_HOST},[140.82.112.36]:443'),
            '# local fixture\n\n' + IDENTITY.HOST_KEY + IDENTITY.HOST_KEY,
            IDENTITY.HOST_KEY + self.entry(f'|1|{salt}|{hashed}'),
            IDENTITY.HOST_KEY.rstrip() + ' fixture comment\n' + self.entry('2001:db8::1'),
        )
        for content in contents:
            with self.subTest(content=content):
                self.known.write_text(content)
                IDENTITY.prepare(self.directory)
                self.assertEqual(self.known.read_text(), content)
                self.assert_secure()

    def test_alias_only_adds_pin_once(self):
        alias = self.entry('[140.82.112.36]:443').rstrip('\n')
        self.known.write_text(alias)
        IDENTITY.prepare(self.directory)
        self.assertEqual(self.known.read_text(), alias + '\n' + IDENTITY.HOST_KEY)
        IDENTITY.prepare(self.directory)
        self.assertEqual(self.known.read_text(), alias + '\n' + IDENTITY.HOST_KEY)
        self.assert_secure()

    def test_other_keys_and_markers_rejected_without_rewriting(self):
        entries = (
            self.entry('[140.82.112.36]:443', key_value=PIN_KEY[:-1] + 'A'),
            self.entry('github.com', key_type='ssh-rsa'),
            '@cert-authority ' + IDENTITY.HOST_KEY,
            '@revoked ' + IDENTITY.HOST_KEY,
        )
        for entry in entries:
            content = IDENTITY.HOST_KEY + entry
            with self.subTest(entry=entry):
                self.known.write_text(content)
                with self.assertRaisesRegex(ValueError, 'HOST_KEY_FILE_CONFLICT'):
                    IDENTITY.prepare(self.directory)
                self.assertEqual(self.known.read_text(), content)
                self.assertEqual(self.digest(self.key), self.key_digest)

    def test_malformed_and_empty_host_files_rejected(self):
        contents = ['', '# comment only\n', 'not a host key\n',
                    self.entry(PIN_HOST, key_value='%%%'),
                    self.entry(',github.com'), self.entry('github.com,'),
                    self.entry('[github.com]:0'), self.entry('[github.com]:65536'),
                    self.entry('[github.com]:bad'), self.entry('!github.com'),
                    self.entry('*'), self.entry('|1|bad|bad'),
                    self.entry('|2|c2FsdA==|aGFzaA=='),
                    self.entry('github\x00.com'), '\ufffd\n',
                    self.entry('github.com:::bad'), self.entry('[999.999.999.999]:443'),
                    self.entry('github..com'), self.entry('-github.com'),
                    self.entry('github.com..'),
                    self.entry('|1|' + base64.b64encode(b's' * 20).decode() + '|' +
                               base64.b64encode(b'h' * 20).decode() + ',github.com'),
                    IDENTITY.HOST_KEY.replace(' ssh-ed25519 ', '\vssh-ed25519 ')]
        for content in contents:
            with self.subTest(content=content):
                self.known.write_text(content)
                with self.assertRaisesRegex(ValueError, 'HOST_KEY_FILE_CONFLICT'):
                    IDENTITY.prepare(self.directory)
                self.assertEqual(self.digest(self.key), self.key_digest)

    def test_existing_and_dangling_file_symlinks_rejected_before_subprocess(self):
        for name, error in (('quant-fabric-ed25519', 'INVALID_KEY_FILE'),
                            ('quant-fabric-ed25519.pub', 'INVALID_PUBLIC_KEY_FILE'),
                            ('github_known_hosts', 'INVALID_HOST_KEY_FILE')):
            for dangling in (False, True):
                with self.subTest(name=name, dangling=dangling):
                    directory = self.base / f'{name}-{dangling}'
                    shutil.copytree(self.seed, directory)
                    path = directory / name
                    outside = self.base / f'outside-{name}-{dangling}'
                    if not dangling:
                        shutil.copyfile(path, outside)
                        os.chmod(outside, 0o640)
                        digest = self.digest(outside)
                    path.unlink()
                    path.symlink_to(outside)
                    with patch.object(IDENTITY.subprocess, 'run') as run, \
                            patch.object(IDENTITY.subprocess, 'check_output') as output:
                        with self.assertRaisesRegex(ValueError, error):
                            IDENTITY.prepare(directory)
                        run.assert_not_called()
                        output.assert_not_called()
                    if dangling:
                        self.assertFalse(outside.exists())
                    else:
                        self.assertEqual(self.digest(outside), digest)
                        self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o640)

    def test_symlink_directory_and_parent_rejected(self):
        alias = self.base / 'alias'
        alias.symlink_to(self.directory, target_is_directory=True)
        for directory in (alias, alias / 'child'):
            with self.subTest(directory=str(directory)):
                with self.assertRaisesRegex(ValueError, 'SYMLINK_PATH'):
                    IDENTITY.prepare(directory)
        self.assertFalse((self.directory / 'child').exists())

    def test_nonregular_files_rejected_without_blocking(self):
        for name, error in (('quant-fabric-ed25519', 'INVALID_KEY_FILE'),
                            ('quant-fabric-ed25519.pub', 'INVALID_PUBLIC_KEY_FILE'),
                            ('github_known_hosts', 'INVALID_HOST_KEY_FILE')):
            for kind in ('directory', 'fifo'):
                with self.subTest(name=name, kind=kind):
                    directory = self.base / f'{name}-{kind}'
                    shutil.copytree(self.seed, directory)
                    path = directory / name
                    path.unlink()
                    if kind == 'directory':
                        path.mkdir()
                    else:
                        os.mkfifo(path)
                    with self.assertRaisesRegex(ValueError, error):
                        IDENTITY.prepare(directory)

    def test_missing_public_and_host_files_rebuilt_without_key_rotation(self):
        self.public.unlink()
        self.known.unlink()
        IDENTITY.prepare(self.directory)
        self.assertEqual(self.known.read_text(), IDENTITY.HOST_KEY)
        self.assert_secure()

    def test_mismatched_public_key_rejected(self):
        self.public.write_text('ssh-ed25519 invalid-fixture\n')
        with self.assertRaisesRegex(ValueError, 'KEY_PAIR_MISMATCH'):
            IDENTITY.prepare(self.directory)
        self.assertEqual(self.digest(self.key), self.key_digest)

    def test_orphan_public_key_rejected_without_generation(self):
        self.key.unlink()
        with patch.object(IDENTITY.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'ORPHAN_PUBLIC_KEY'):
                IDENTITY.prepare(self.directory)
            run.assert_not_called()

    def test_conflicting_hosts_rejected_before_fresh_key_generation(self):
        directory = self.base / 'fresh-invalid'
        directory.mkdir()
        (directory / 'github_known_hosts').write_text(self.entry(PIN_HOST, key_value='bad'))
        with patch.object(IDENTITY.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'HOST_KEY_FILE_CONFLICT'):
                IDENTITY.prepare(directory)
            run.assert_not_called()
        self.assertFalse((directory / 'quant-fabric-ed25519').exists())

    def test_invalid_private_key_is_not_replaced(self):
        self.key.write_text('invalid synthetic fixture\n')
        digest = self.digest(self.key)
        with self.assertRaises(subprocess.CalledProcessError):
            IDENTITY.prepare(self.directory)
        self.assertEqual(self.digest(self.key), digest)

    def test_cli_outputs_only_public_identity(self):
        result = subprocess.run([sys.executable, '-I', '-B', str(SOURCE), '--directory',
                                 str(self.directory)], capture_output=True, text=True,
                                check=True, timeout=15)
        output = json.loads(result.stdout)
        self.assertTrue(output['public_key'].startswith('ssh-ed25519 '))
        self.assertFalse(output['private_bytes_disclosed'])
        self.assertFalse(output['github_enrolled'])
        self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)
        self.assertEqual(result.stderr, '')
        self.assert_secure()


if __name__ == '__main__':
    unittest.main()
