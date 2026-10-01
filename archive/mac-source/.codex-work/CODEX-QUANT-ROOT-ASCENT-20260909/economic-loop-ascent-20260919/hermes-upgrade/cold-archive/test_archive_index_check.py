"""Offline synthetic index tests; no Hub access or extraction."""
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from archive_index_check import check

B = Path(__file__).resolve().parent
PREFIX = 'hermes-agent-v0.21.0-20260902T003000+0800'


class ArchiveIndexTests(unittest.TestCase):
    def run_check(self, entries):
        with tempfile.TemporaryDirectory(prefix='index-fixture-', dir=B) as folder:
            path = Path(folder) / 'fixture.tar.gz'
            with tarfile.open(path, 'w:gz') as archive:
                for name, kind, target in entries:
                    item = tarfile.TarInfo(name)
                    item.type = kind
                    item.linkname = target
                    if kind == tarfile.REGTYPE:
                        item.size = 3
                        archive.addfile(item, io.BytesIO(b'abc'))
                    else:
                        archive.addfile(item)
            return check(path, PREFIX)

    def test_valid_tree_hardlink_and_external_python_symlink(self):
        value = self.run_check([(PREFIX, tarfile.DIRTYPE, ''),
            (PREFIX + '/file', tarfile.REGTYPE, ''),
            (PREFIX + '/alias', tarfile.LNKTYPE, PREFIX + '/file'),
            (PREFIX + '/python', tarfile.SYMTYPE, '/retained/shared/python')])
        self.assertEqual(value['members'], 4)
        self.assertEqual(value['symlinks'], 1)

    def test_traversal_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/../escape', tarfile.REGTYPE, '')])

    def test_absolute_path_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([('/' + PREFIX + '/file', tarfile.REGTYPE, '')])

    def test_wrong_release_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([('hermes-agent-v0.21.2/file', tarfile.REGTYPE, '')])

    def test_duplicate_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/a', tarfile.REGTYPE, '')] * 2)

    def test_symlink_ancestor_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/dir', tarfile.SYMTYPE, '/outside'),
                            (PREFIX + '/dir/file', tarfile.REGTYPE, '')])

    def test_special_file_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/fifo', tarfile.FIFOTYPE, '')])

    def test_external_hardlink_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/link', tarfile.LNKTYPE, '/outside')])

    def test_missing_hardlink_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/link', tarfile.LNKTYPE, PREFIX + '/missing')])

    def test_hardlink_cycle_rejected(self):
        with self.assertRaises(AssertionError):
            self.run_check([(PREFIX + '/a', tarfile.LNKTYPE, PREFIX + '/b'),
                            (PREFIX + '/b', tarfile.LNKTYPE, PREFIX + '/a')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
