import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from exact_purge import purge_exact


def rows(base):
    result = []
    for path in [base]+sorted(base.rglob('*')):
        s = path.lstat()
        row = {'relative':str(path.relative_to(base)), 'stage':{k:getattr(s,'st_'+k)
            for k in ('dev','ino','mode','size','mtime_ns')}}
        if path.is_symlink():
            row['stage']['link'] = os.readlink(path)
        elif path.is_file():
            row['stage_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        result.append(row)
    return result


class PurgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.base = self.root/'candidate'
        (self.base/'dir').mkdir(parents=True)
        (self.base/'dir/file').write_bytes(b'recoverable fixture')
        self.progress = {'removed_files':0, 'removed_directories':0}

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_purge_keeps_external_hardlink_and_noop(self):
        os.link(self.base/'dir/file', self.root/'retained')
        manifest = rows(self.base)
        self.assertEqual(purge_exact(self.base, manifest, self.progress)['status'], 'PURGED_EXACT_MANIFEST')
        self.assertEqual((self.root/'retained').read_bytes(), b'recoverable fixture')
        self.assertEqual(purge_exact(self.base, manifest, self.progress)['status'], 'ALREADY_ABSENT')

    def test_changed_hash_refused_even_same_stat_size_and_mtime(self):
        manifest = rows(self.base)
        p = self.base/'dir/file'
        before = p.stat()
        p.write_bytes(b'x'*before.st_size)
        os.utime(p, ns=(before.st_atime_ns,before.st_mtime_ns))
        with self.assertRaisesRegex(ValueError,'preunlink_hash_changed'):
            purge_exact(self.base, manifest, self.progress)
        self.assertTrue(p.exists())

    def test_parent_symlink_race_never_traverses_outside(self):
        manifest = rows(self.base)
        (self.base/'dir').rename(self.root/'retained')
        (self.base/'dir').symlink_to(self.root/'retained', target_is_directory=True)
        with self.assertRaises((OSError,ValueError)):
            purge_exact(self.base, manifest, self.progress)
        self.assertEqual((self.root/'retained/file').read_bytes(), b'recoverable fixture')

    def test_unmanifested_new_file_never_deleted(self):
        manifest = rows(self.base)
        (self.base/'dir/new').write_bytes(b'new unique data')
        with self.assertRaises(OSError):
            purge_exact(self.base, manifest, self.progress)
        self.assertEqual((self.base/'dir/new').read_bytes(), b'new unique data')

    def test_root_symlink_refused(self):
        manifest = rows(self.base)
        self.base.rename(self.root/'retained')
        self.base.symlink_to(self.root/'retained', target_is_directory=True)
        with self.assertRaises(OSError):
            purge_exact(self.base, manifest, self.progress)
        self.assertTrue((self.root/'retained/dir/file').is_file())


if __name__ == '__main__':
    unittest.main(verbosity=2)
