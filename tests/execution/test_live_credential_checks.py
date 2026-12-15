"""Parsing and file checks of the runtime credential loader, with synthetic values.

live_credentials_v1.parse accepts one key and one secret from a small JSON or
shell-assignment file and refuses an oversize file, duplicate or extra fields,
a malformed assignment, a non-literal or repeated value, aliases that disagree
or are missing, and a value that is empty, long, non-ASCII, spaced or holds a
shell expansion. open_protected and load_protected refuse a relative or linked
path, a writable or non-root parent, a file that is not a private regular root
file of sane size, a file that changed since it was bound, and a read that
does not match its own size. Only the first and the parent check had a test.
Values here are placeholders; no real credential is read or written.
"""
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from executor import live_credentials_v1 as C

PAIR_ENV = b'BINANCE_KEY=k1\nBINANCE_SECRET=s1\n'


def refused(test, reason, raw):
    with test.subTest(raw=raw[:60]), test.assertRaisesRegex(ValueError, 'live_credential_' + reason):
        C.parse(raw)


class Parse(unittest.TestCase):
    def test_size(self):
        for raw in (b'', 'BINANCE_KEY=k\nBINANCE_SECRET=s\n', bytearray(PAIR_ENV), PAIR_ENV + b'#' * (16385 - len(PAIR_ENV))):
            with self.subTest(kind=type(raw).__name__, size=len(raw)), self.assertRaisesRegex(ValueError, 'live_credential_size'):
                C.parse(raw)
        self.assertEqual(C.parse(PAIR_ENV + b'#' * (16384 - len(PAIR_ENV))), {'key': 'k1', 'secret': 's1'})

    def test_json_fields(self):
        ok = {'key': 'k1', 'secret': 's1'}
        for obj in (ok, {'exchange': ok}, {'api_key': 'k1', 'secret': 's1'}, {'exchange': {'api_key': 'k1', 'secret': 's1'}}):
            with self.subTest(obj=obj):
                self.assertEqual(C.parse(b'  \n' + json.dumps(obj).encode()), ok)
        for obj in ({'key': 'k1'}, {'key': 'k1', 'secret': 's1', 'dry_run': False}, {'exchange': 'k1'},
                    {'exchange': ok, 'pairs': []}, {'api_key': 'k1', 'secret': 's1', 'key': 'k1'},
                    {'exchange': {'key': 'k1', 'secret': 's1', 'name': 'binance'}}, {}):
            refused(self, 'fields', json.dumps(obj).encode())
        refused(self, 'duplicate', b'{"exchange":{"key":"k1","secret":"s1","secret":"s2"}}')
        refused(self, 'duplicate', b'{"exchange":{"key":"k1","secret":"s1"},"exchange":{}}')

    def test_assignment_lines(self):
        accepted = (b'# comment\n\nexport   BINANCE_KEY=k1\n  BINANCE_SECRET = s1  \n',
                    b'BINANCE_KEY="k1"\nBINANCE_SECRET=\'s1\' # trailing note\nOTHER=a b $HOME\n',
                    b'FREQTRADE__EXCHANGE__KEY=k1\nBINANCE_API_KEY=k1\nBINANCE_API_SECRET=s1\n')
        for raw in accepted:
            with self.subTest(raw=raw[:40]):
                self.assertEqual(C.parse(raw), {'key': 'k1', 'secret': 's1'})
        for raw in (b'BINANCE_KEY k1\nBINANCE_SECRET=s1\n', b'binance_key=k1\nBINANCE_SECRET=s1\n',
                    b'1KEY=k1\nBINANCE_KEY=k1\nBINANCE_SECRET=s1\n', b'BINANCE-KEY=k1\n', b'=k1\n',
                    b'OTHER\nBINANCE_KEY=k1\nBINANCE_SECRET=s1\n', b'BINANCE_KEY\nBINANCE_SECRET=s1\n'):
            refused(self, 'assignment', raw)
        for raw in (b'BINANCE_KEY=k1 k2\nBINANCE_SECRET=s1\n', b'BINANCE_KEY=\nBINANCE_SECRET=s1\n',
                    b'BINANCE_KEY=k1\nBINANCE_KEY=k1\nBINANCE_SECRET=s1\n', b'BINANCE_KEY=# only a comment\n'):
            refused(self, 'duplicate_or_nonliteral', raw)
        for raw in (b'BINANCE_KEY=k1\n', b'BINANCE_SECRET=s1\n', b'BINANCE_KEY=k1\nBINANCE_API_KEY=k2\nBINANCE_SECRET=s1\n',
                    b'BINANCE_KEY=k1\nBINANCE_SECRET=s1\nFREQTRADE__EXCHANGE__SECRET=s2\n', b'# empty\n'):
            refused(self, 'missing_or_conflicting', raw)

    def test_values_must_be_plain_literals(self):
        for key in ('k$1', 'k 1', 'k\t1', 'ké', 'k\x001', '', 'k' * 4097, 7, None):
            refused(self, 'literal_required', json.dumps({'key': key, 'secret': 's1'}).encode())
        refused(self, 'literal_required', b'BINANCE_KEY="k 1"\nBINANCE_SECRET=s1\n')
        refused(self, 'literal_required', b'BINANCE_KEY=k1\nBINANCE_SECRET=s$1\n')
        self.assertEqual(C.parse(json.dumps({'key': 'k' * 4096, 'secret': 's'}).encode())['key'], 'k' * 4096)


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, name='creds.env', body=PAIR_ENV, mode=0o600):
        p = self.dir / name
        p.write_bytes(body)
        os.chmod(p, mode)
        return p

    def test_path_must_be_absolute_and_physical(self):
        p = self.write()
        for path in ('creds.env', self.dir / 'sub' / '..' / 'creds.env'):
            with self.subTest(path=str(path)[-20:]), self.assertRaisesRegex(ValueError, 'live_credential_physical_path'):
                C.open_protected(path)
        link = self.dir / 'link.env'
        link.symlink_to(p)
        with self.assertRaisesRegex(ValueError, 'live_credential_physical_path'):
            C.open_protected(link)

    def test_parent_must_be_root_owned_and_not_group_writable(self):
        # A temporary directory sits under a world-writable /tmp, or is not root's.
        with self.assertRaisesRegex(ValueError, 'live_credential_parent_permissions'):
            C.open_protected(self.write())

    def fd(self, body=PAIR_ENV):
        return os.open(self.write(body=body), os.O_RDONLY)

    def test_load_refuses_a_read_that_differs_from_the_file(self):
        with patch.object(C, 'open_protected', side_effect=lambda *a: self.fd()):
            self.assertEqual(C.load_protected('/x'), {'key': 'k1', 'secret': 's1'})
        fd = self.fd()
        with patch.object(C, 'open_protected', return_value=fd), patch.object(C.os, 'read', return_value=PAIR_ENV[:-1]):
            with self.assertRaisesRegex(ValueError, 'live_credential_changed'):
                C.load_protected('/x')
        real = os.fstat
        for field in ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns'):
            calls = []

            def fstat(fd):
                info = real(fd)
                values = {k: getattr(info, k) for k in ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
                calls.append(fd)
                if len(calls) == 2:
                    values[field] += 1
                return SimpleNamespace(**values)
            fd = self.fd()
            with self.subTest(field=field), patch.object(C, 'open_protected', return_value=fd):
                with patch.object(C.os, 'fstat', side_effect=fstat):
                    with self.assertRaisesRegex(ValueError, 'live_credential_changed'):
                        C.load_protected('/x')
                self.assertEqual(len(calls), 2)
                with self.assertRaises(OSError):
                    os.fstat(fd)

    def test_metadata_returns_presence_only(self):
        with patch.object(C, 'open_protected', side_effect=lambda *a: self.fd()):
            value = C.metadata('/x')
        self.assertEqual(value, {'protected_path': '/x', 'key_present': True, 'secret_present': True,
                                 'values_returned': False})
        self.assertNotIn('k1', json.dumps(value))


@unittest.skipUnless(hasattr(os, 'getuid') and os.getuid() == 0 and Path('/root').is_dir(),
                     'root-owned parents are only available to root')
class RootFiles(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir='/root')).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.chmod(self.dir, 0o700)
        if any(p.stat().st_uid != 0 or p.stat().st_mode & 0o022 for p in self.dir.parents):
            self.skipTest('parents of the root directory are not protected here')

    def write(self, name='creds.env', body=PAIR_ENV, mode=0o600):
        p = self.dir / name
        p.write_bytes(body)
        os.chmod(p, mode)
        return p

    def refused(self, reason, path, identity=None):
        with self.subTest(path=path.name, reason=reason), self.assertRaisesRegex(ValueError, 'live_credential_' + reason):
            C.open_protected(path, identity)

    def test_private_regular_root_file_of_sane_size(self):
        good = self.write()
        os.close(C.open_protected(good))
        self.assertEqual(C.load_protected(good), {'key': 'k1', 'secret': 's1'})
        for mode in (0o640, 0o400, 0o700, 0o604):
            self.refused('permissions', self.write('m%o' % mode, mode=mode))
        self.refused('permissions', self.write('empty', body=b''))
        self.refused('permissions', self.write('big', body=b'#' * 16385))
        os.close(C.open_protected(self.write('edge', body=b'#' * 16384)))
        linked = self.write('linked')
        os.link(linked, self.dir / 'second')
        self.refused('permissions', linked)
        other = self.write('other')
        os.chown(other, 1, -1)
        self.refused('permissions', other)
        (self.dir / 'folder').mkdir(mode=0o600)
        self.refused('permissions', self.dir / 'folder')

    def test_writable_parent_and_changed_identity(self):
        good = self.write()
        os.chmod(self.dir, 0o720)
        self.refused('parent_permissions', good)
        os.chmod(self.dir, 0o702)
        self.refused('parent_permissions', good)
        os.chmod(self.dir, 0o755)
        owned = self.dir / 'owned'
        owned.mkdir(mode=0o755)
        os.chown(owned, 1, -1)
        self.refused('parent_permissions', self.write('owned/creds.env'))
        bound = C.identity(os.stat(good))
        os.close(C.open_protected(good, bound))
        for key in bound:
            changed = dict(bound, **{key: bound[key] + 1 if type(bound[key]) is int else str(int(bound[key]) + 1)})
            self.refused('changed_requires_rebind', good, changed)
        good.write_bytes(b'BINANCE_KEY=k2\nBINANCE_SECRET=s2\n')
        self.refused('changed_requires_rebind', good, bound)


if __name__ == '__main__':
    unittest.main()
