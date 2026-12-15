"""qf-live deployment(): the fixed release must match its manifest; lock(): the transition lock is root-only and exclusive."""
import copy
import errno
import fcntl
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from executor import live_ctl as L
from producer.contract_v1 import sha256

COMMIT = 'c' * 40


class Deployment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = L.Controller(self.root, reader_factory=object)
        self.c.cfg.mkdir(parents=True)
        self.releases = self.root / '06_services/research-executor-v1/releases'
        self.release = self.releases / COMMIT
        (self.release / 'executor').mkdir(parents=True)
        (self.release / 'executor/a.py').write_bytes(b'a')
        (self.release / 'b.txt').write_bytes(b'b')
        self.doc = {'schema_version': 1, 'source_commit': COMMIT, 'release_root': str(self.release),
                    'credentials_file': '/x', 'credentials_identity': 'i', 'limits': {}}
        self.manifest = {'source_commit': COMMIT, 'files': {'executor/a.py': {'sha256': sha256(b'a')}, 'b.txt': sha256(b'b')}}
        self.reads = []

        def read(path, owner, limit=None):
            path = Path(path)
            self.reads.append((path.name, owner, limit))
            return copy.deepcopy(self.doc if path.name == 'live_deployment.json' else self.manifest)
        p = patch.object(L, 'read_fixed', read)
        p.start()
        self.addCleanup(p.stop)

    def refused(self, reason):
        with self.assertRaises(ValueError) as caught:
            self.c.deployment()
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)

    def test_a_matching_release_returns_the_deployment(self):
        self.assertEqual(self.c.deployment(), self.doc)
        self.assertEqual(self.reads, [('live_deployment.json', 0, None), ('SOURCE_MANIFEST.json', 0, 50000)])
        self.manifest['file_sha256'] = self.manifest.pop('files')
        self.assertEqual(self.c.deployment()['source_commit'], COMMIT)

    def test_the_deployment_has_exactly_its_fields(self):
        for change in (dict(extra=1), dict(schema_version=2), dict(source_commit='C' * 40), dict(source_commit='c' * 39)):
            with self.subTest(change=change):
                self.setUp()
                self.doc.update(change)
                self.refused('deployment_fields')
        self.setUp()
        del self.doc['limits']
        self.refused('deployment_fields')

    def test_the_release_is_a_real_directory_in_the_releases_folder(self):
        other = self.root / 'elsewhere' / COMMIT
        other.mkdir(parents=True)
        cases = {'outside': other, 'missing': self.releases / ('d' * 40), 'file': self.release / 'b.txt',
                 'nested': self.release / 'executor'}
        for name, path in cases.items():
            with self.subTest(name=name):
                self.doc['release_root'] = str(path)
                self.refused('fixed_release')
        link = self.releases / 'link'
        link.symlink_to(self.release)
        self.doc['release_root'] = str(link)
        self.refused('fixed_release')
        self.doc['release_root'] = str(self.releases / 'x' / '..' / COMMIT)
        self.refused('fixed_release')

    def test_the_manifest_belongs_to_the_deployed_commit(self):
        self.manifest['source_commit'] = 'd' * 40
        self.refused('release_commit_binding')
        del self.manifest['source_commit']
        self.refused('release_commit_binding')

    def test_the_manifest_lists_files(self):
        for files in ({}, [], None, ['b.txt']):
            with self.subTest(files=files):
                self.manifest['files'] = files
                self.refused('release_manifest')
        del self.manifest['files']
        self.refused('release_manifest')

    def test_each_listed_file_stays_inside_the_release(self):
        for name in ('../b.txt', 'executor/../../x', str(self.release / 'b.txt')):
            with self.subTest(name=name):
                self.manifest['files'] = {name: sha256(b'b')}
                self.refused('release_path')
        self.manifest['files'] = {('b.txt',): sha256(b'b')}
        self.refused('release_path')

    def test_each_listed_file_has_its_pinned_bytes(self):
        (self.release / 'b.txt').write_bytes(b'B')
        self.refused('release_content_changed')
        (self.release / 'b.txt').write_bytes(b'b')
        (self.release / 'executor/a.py').write_bytes(b'A')
        self.refused('release_content_changed')
        (self.release / 'executor/a.py').write_bytes(b'a')
        (self.release / 'c.txt').symlink_to(self.release / 'b.txt')
        self.manifest['files']['c.txt'] = sha256(b'b')
        self.refused('release_content_changed')
        del self.manifest['files']['c.txt']
        self.manifest['files']['missing.txt'] = sha256(b'')
        with self.assertRaises(FileNotFoundError):
            self.c.deployment()


class TransitionLock(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = L.Controller(self.root, reader_factory=object)
        self.c.cfg.mkdir(parents=True)
        self.path = self.c.cfg / 'live_transition.lock'
        self.owner = 0
        real = os.fstat

        def fstat(fd):
            st = real(fd)
            try:
                same = os.readlink('/proc/self/fd/%d' % fd) == str(self.path)
            except OSError:
                same = False
            if not same:
                return st
            values = list(st)
            values[4] = self.owner
            return os.stat_result(values + [st.st_atime, st.st_mtime, st.st_ctime])
        p = patch.object(L.os, 'fstat', fstat)
        p.start()
        self.addCleanup(p.stop)

    def held_elsewhere(self):
        fd = os.open(self.path, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        except BlockingIOError:
            return True
        finally:
            os.close(fd)

    def test_the_lock_is_created_private_and_held_inside_only(self):
        before = len(os.listdir('/proc/self/fd'))
        with self.c.lock():
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            self.assertTrue(self.held_elsewhere())
        self.assertFalse(self.held_elsewhere())
        self.assertEqual(len(os.listdir('/proc/self/fd')), before)

    def test_the_lock_is_released_after_an_error_inside(self):
        with self.assertRaises(KeyError):
            with self.c.lock():
                raise KeyError('x')
        self.assertFalse(self.held_elsewhere())

    def test_a_held_lock_blocks_only_the_non_blocking_caller(self):
        self.path.write_bytes(b'')
        os.chmod(self.path, 0o600)
        fd = os.open(self.path, os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with self.assertRaises(BlockingIOError):
            with self.c.lock(blocking=False):
                self.fail('entered')
        fcntl.flock(fd, fcntl.LOCK_UN)
        with self.c.lock(blocking=False):
            self.assertTrue(self.held_elsewhere())

    def test_a_blocking_caller_waits_for_the_holder(self):
        import threading
        self.path.write_bytes(b'')
        os.chmod(self.path, 0o600)
        fd = os.open(self.path, os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        entered, errors = threading.Event(), []

        def waiter():
            try:
                with self.c.lock():
                    entered.set()
            except Exception as error:
                errors.append(error)
        thread = threading.Thread(target=waiter)
        thread.start()
        self.assertFalse(entered.wait(0.3))
        fcntl.flock(fd, fcntl.LOCK_UN)
        thread.join(10)
        self.assertEqual(errors, [])
        self.assertTrue(entered.is_set())

    def test_an_unsafe_lock_file_is_refused(self):
        self.owner = 1000
        with self.assertRaises(ValueError) as caught:
            with self.c.lock():
                self.fail('entered')
        self.assertEqual(str(caught.exception), 'qf_live_transition_lock')
        self.owner = 0
        for mode in (0o640, 0o604, 0o610, 0o601):
            os.chmod(self.path, mode)
            with self.subTest(mode=oct(mode)), self.assertRaises(ValueError):
                with self.c.lock():
                    self.fail('entered')
            self.assertFalse(self.held_elsewhere())
        os.chmod(self.path, 0o600)
        os.link(self.path, self.root / 'second')
        with self.assertRaises(ValueError):
            with self.c.lock():
                self.fail('entered')
        os.unlink(self.root / 'second')
        with self.c.lock():
            pass

    def test_a_symlinked_lock_is_not_followed(self):
        target = self.root / 'target'
        target.write_bytes(b'')
        self.path.symlink_to(target)
        with self.assertRaises(OSError) as caught:
            with self.c.lock():
                self.fail('entered')
        self.assertEqual(caught.exception.errno, errno.ELOOP)


if __name__ == '__main__':
    unittest.main()
