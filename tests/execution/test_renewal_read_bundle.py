"""Native renewal bundle read: a retained fit bundle is read back only from a private physical directory owned by the
custody user, as its export (at most 64,000 bytes) and its metadata (at most 1,000,000 bytes), each a private plain
file.  A bundle that does not exist yet stays a FileNotFoundError, which the publisher reads as "not written".  Real
files in a temporary folder only; no process, account, venue or order is touched."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from executor import native_renewal_custody as N
from producer.contract_v1 import ContractError

EXPORT_MAX = 64_000
META_MAX = 1_000_000


class Base(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.owner = os.geteuid()
        self.bundle = self.make('a' * 64)

    def make(self, name, export=b'{"export":1}', metadata=b'{"metadata":1}'):
        bundle = self.root / name
        bundle.mkdir(mode=0o700)
        os.chmod(bundle, 0o700)
        for file, raw in (('export.json', export), ('metadata.json', metadata)):
            if raw is not None:
                (bundle / file).write_bytes(raw)
                os.chmod(bundle / file, 0o600)
        return bundle

    def read(self, bundle=None, owner=None):
        return N._read_bundle(self.bundle if bundle is None else bundle, self.owner if owner is None else owner)

    def refused(self, reason, **kw):
        with self.assertRaises(ContractError) as caught:
            self.read(**kw)
        self.assertEqual(str(caught.exception), reason)


class Accepted(Base):
    def test_the_export_and_metadata_bytes_are_returned_in_that_order(self):
        self.assertEqual(self.read(), (b'{"export":1}', b'{"metadata":1}'))

    def test_each_file_may_fill_its_own_bound(self):
        bundle = self.make('b' * 64, b'e' * EXPORT_MAX, b'm' * META_MAX)
        export, metadata = self.read(bundle)
        self.assertEqual((len(export), len(metadata)), (EXPORT_MAX, META_MAX))

    def test_empty_files_are_returned_as_they_are(self):
        bundle = self.make('c' * 64, b'', b'')
        self.assertEqual(self.read(bundle), (b'', b''))

    def test_a_readable_but_not_writable_directory_mode_is_accepted(self):
        for mode in (0o700, 0o755, 0o500, 0o711):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.bundle, mode)
                self.assertEqual(self.read(), (b'{"export":1}', b'{"metadata":1}'))
        os.chmod(self.bundle, 0o700)


class Directory(Base):
    def test_a_group_or_world_writable_directory_is_refused(self):
        for mode in (0o720, 0o702, 0o777, 0o770, 0o707):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.bundle, mode)
                self.refused('live_renewal_original_custody')
        os.chmod(self.bundle, 0o700)

    def test_another_owner_is_refused(self):
        self.refused('live_renewal_original_custody', owner=self.owner + 1)

    def test_the_files_are_checked_against_the_given_owner_not_the_process(self):
        with mock.patch.object(N.os, 'geteuid', return_value=self.owner + 1):
            self.assertEqual(self.read(), (b'{"export":1}', b'{"metadata":1}'))

    def test_a_symlinked_directory_is_refused(self):
        link = self.root / 'link'
        link.symlink_to(self.bundle, target_is_directory=True)
        self.refused('live_renewal_original_custody', bundle=link)

    def test_a_path_that_is_not_its_own_physical_path_is_refused(self):
        (self.root / 'side').mkdir()
        self.refused('live_renewal_original_custody', bundle=self.root / 'side' / '..' / self.bundle.name)

    def test_a_relative_path_is_refused_even_from_its_own_folder(self):
        here = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, here)
        self.refused('live_renewal_original_custody', bundle=Path(self.bundle.name))

    def test_a_plain_file_in_place_of_the_directory_is_refused(self):
        plain = self.root / 'plain'
        plain.write_bytes(b'x')
        os.chmod(plain, 0o600)
        self.refused('live_renewal_original_custody', bundle=plain)

    def test_the_directory_is_checked_before_any_file(self):
        bundle = self.make('d' * 64, None, None)
        os.chmod(bundle, 0o777)
        with self.assertRaises(ContractError) as caught:
            self.read(bundle)
        self.assertEqual(str(caught.exception), 'live_renewal_original_custody')
        os.chmod(bundle, 0o700)

    def test_a_link_left_behind_after_its_bundle_moved_is_refused_not_missing(self):
        target = self.make('h' * 64)
        link = self.root / ('i' * 64)
        link.symlink_to(target, target_is_directory=True)
        for name in ('export.json', 'metadata.json'):
            (target / name).unlink()
        target.rmdir()
        self.assertTrue(os.path.lexists(link))
        self.assertFalse(link.exists())
        self.refused('live_renewal_original_custody', bundle=link)

    def test_a_missing_bundle_stays_not_found(self):
        with self.assertRaises(FileNotFoundError):
            self.read(self.root / ('e' * 64))


class Files(Base):
    def test_an_export_over_its_bound_is_refused(self):
        for size in (EXPORT_MAX + 1, META_MAX):
            with self.subTest(size=size):
                bundle = self.make('f%d' % size, b'e' * size, b'{}')
                self.refused('native_profile_protected_source', bundle=bundle)

    def test_metadata_over_its_bound_is_refused(self):
        bundle = self.make('g' * 64, b'{}', b'm' * (META_MAX + 1))
        self.refused('native_profile_protected_source', bundle=bundle)

    def test_a_shared_or_linked_file_is_refused(self):
        for name in ('export.json', 'metadata.json'):
            for mode in (0o620, 0o602, 0o666):
                with self.subTest(name=name, mode=oct(mode)):
                    os.chmod(self.bundle / name, mode)
                    self.refused('native_profile_protected_source')
                    os.chmod(self.bundle / name, 0o600)
            with self.subTest(name=name, link='hard'):
                os.link(self.bundle / name, self.root / ('hard-' + name))
                self.refused('native_profile_protected_source')
                os.unlink(self.root / ('hard-' + name))
        self.assertEqual(self.read(), (b'{"export":1}', b'{"metadata":1}'))

    def test_a_symlinked_file_is_refused(self):
        for name in ('export.json', 'metadata.json'):
            with self.subTest(name=name):
                bundle = self.make('h-' + name, b'{}', b'{}')
                target = self.root / ('target-' + name)
                target.write_bytes(b'{}')
                os.chmod(target, 0o600)
                os.unlink(bundle / name)
                (bundle / name).symlink_to(target)
                self.refused('native_profile_physical_path', bundle=bundle)

    def test_a_directory_in_place_of_a_file_is_refused(self):
        bundle = self.make('i' * 64, None, b'{}')
        (bundle / 'export.json').mkdir(mode=0o700)
        self.refused('native_profile_protected_source', bundle=bundle)

    def test_a_missing_file_stays_not_found_and_the_export_is_read_first(self):
        bundle = self.make('j' * 64, None, b'm' * (META_MAX + 1))
        with self.assertRaises(FileNotFoundError):
            self.read(bundle)
        bundle = self.make('k' * 64, b'{}', None)
        with self.assertRaises(FileNotFoundError):
            self.read(bundle)
        bundle = self.make('l' * 64, b'e' * (EXPORT_MAX + 1), None)
        self.refused('native_profile_protected_source', bundle=bundle)


if __name__ == '__main__':
    unittest.main()
