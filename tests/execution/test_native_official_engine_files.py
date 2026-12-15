"""Native supervisor: the official read-only engine rootfs, its pinned files, and the live process's own engine bytes."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError, sha256

SDK = 'persistence/trade_model.py'


def refused(case, reason, call, *args, **kwargs):
    with case.assertRaises(ContractError) as caught:
        call(*args, **kwargs)
    case.assertEqual(str(caught.exception), reason)


class Official(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.root = self.top / 'ft11/rootfs'
        self.root.mkdir(parents=True)
        self.site = self.root.parent / 'official-site'
        self.site.mkdir()
        self.entry = self.root / 'usr/local/bin/python3.12'
        self.sdk = self.root / 'freqtrade/freqtrade' / SDK
        for path, raw in ((self.entry, b'interpreter'), (self.sdk, b'trade model')):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        for path in self.top.rglob('*'):
            os.chmod(path, 0o755 if path.is_dir() else 0o644)
        self.owner, self.device, self.writable = {}, {}, set()
        real_stat = Path.stat

        def fake_stat(path, *a, **k):
            st = real_stat(path, *a, **k)
            values = list(st)
            values[4] = self.owner.get(path, 0)
            values[2] = self.device.get(path, st.st_dev)
            return os.stat_result(values + [st.st_atime, st.st_mtime, st.st_ctime])
        self.vfs = []

        def statvfs(path):
            self.vfs.append(Path(path))
            return SimpleNamespace(f_flag=0 if Path(path) in self.writable else os.ST_RDONLY | os.ST_NOSUID)
        for target, name, value in ((Path, 'stat', fake_stat), (N.os, 'statvfs', statvfs)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.engine = dict(rootfs=str(self.root), python_entry='/usr/local/bin/python3.12',
                           python_entry_sha256=sha256(b'interpreter'), sdk_sha256={SDK: sha256(b'trade model')},
                           sdk_bytes={SDK: len(b'trade model')})

    def readonly(self, path, directory=None):
        return N._official_readonly(path, self.root, directory=directory)

    def test_root_files_and_the_sibling_site_are_accepted(self):
        self.assertEqual(self.readonly(self.root, True), self.root)
        self.assertEqual(self.readonly(self.entry, False), self.entry)
        self.assertEqual(self.readonly(self.entry), self.entry)
        self.assertEqual(self.readonly(self.entry.parent), self.entry.parent)
        self.owner[self.entry] = 1000
        self.assertEqual(self.readonly(self.entry, False), self.entry)
        self.assertEqual(self.readonly(self.site, True), self.site)
        self.assertEqual(self.vfs[-1], self.site)

    def test_the_kind_must_match_when_it_is_named(self):
        refused(self, 'native_official_readonly_source_required', self.readonly, self.entry, True)
        refused(self, 'native_official_readonly_source_required', self.readonly, self.entry.parent, False)

    def test_only_root_or_image_owner_and_no_group_or_world_write(self):
        for owner in (1, 999, 1001, 65532):
            with self.subTest(owner=owner):
                self.owner[self.entry] = owner
                refused(self, 'native_official_readonly_source_required', self.readonly, self.entry, False)
        self.owner.clear()
        for mode in (0o664, 0o646, 0o666):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.entry, mode)
                refused(self, 'native_official_readonly_source_required', self.readonly, self.entry, False)
        os.chmod(self.entry, 0o600)
        self.readonly(self.entry, False)

    def test_the_filesystem_must_be_mounted_read_only(self):
        self.writable.add(self.entry)
        refused(self, 'native_official_readonly_source_required', self.readonly, self.entry, False)

    def test_the_path_must_be_plain_physical_and_inside_the_root(self):
        outside = self.top / 'outside.py'
        outside.write_bytes(b'x')
        os.chmod(outside, 0o644)
        for path in (outside, self.root.parent, self.top / 'ft11/official-site-2'):
            with self.subTest(path=path):
                if not path.exists():
                    path.mkdir()
                refused(self, 'native_official_physical_source', self.readonly, path)
        link = self.root / 'link.py'
        link.symlink_to(self.entry)
        refused(self, 'native_official_physical_source', self.readonly, link)
        for path in (str(self.root) + '/usr/../usr/local', str(self.root) + '/a b', 'relative/path', str(self.root) + '/'):
            with self.subTest(path=path):
                refused(self, 'native_path_boundary', self.readonly, path)
        with self.assertRaises(FileNotFoundError):
            self.readonly(self.root / 'missing')

    def test_the_site_must_share_the_root_filesystem(self):
        self.device[self.site] = 4242
        refused(self, 'native_official_site_not_same_filesystem', self.readonly, self.site, True)
        self.device.clear()
        self.device[self.root] = 4242
        refused(self, 'native_official_site_not_same_filesystem', self.readonly, self.site, True)
        self.readonly(self.entry, False)

    def test_pinned_engine_files_must_be_exact(self):
        self.assertIsNone(N._check_official_files(dict(engine=self.engine)))
        self.assertEqual(self.vfs, [self.root, self.entry, self.sdk])
        for path, raw in ((self.entry, b'interpreted'), (self.sdk, b'trade modeL'), (self.sdk, b'trade model!'),
                          (self.sdk, b'trade mode')):
            with self.subTest(path=path.name, raw=raw):
                original = path.read_bytes()
                path.write_bytes(raw)
                refused(self, 'native_official_engine_file_changed', N._check_official_files, dict(engine=self.engine))
                path.write_bytes(original)

    def test_the_declared_size_and_the_unsized_bound_are_checked_beside_the_hash(self):
        for size in (len(b'trade model') - 1, len(b'trade model') + 1):
            with self.subTest(size=size):
                engine = dict(self.engine, sdk_bytes={SDK: size})
                refused(self, 'native_official_engine_file_changed', N._check_official_files, dict(engine=engine))
        raw = b'x' * 16_000_001
        self.entry.write_bytes(raw)
        engine = dict(self.engine, python_entry_sha256=sha256(raw[:16_000_000]))
        refused(self, 'native_official_engine_file_changed', N._check_official_files, dict(engine=engine))

    def test_every_pinned_file_is_itself_an_official_read_only_file(self):
        for path in (self.root, self.entry, self.sdk):
            with self.subTest(path=path):
                self.writable = {path}
                refused(self, 'native_official_readonly_source_required', N._check_official_files, dict(engine=self.engine))
        self.writable = set()
        self.sdk.unlink()
        self.sdk.mkdir()
        refused(self, 'native_official_readonly_source_required', N._check_official_files, dict(engine=self.engine))

    def test_an_unsized_entry_is_bounded_at_sixteen_million_bytes(self):
        for size, ok in ((16_000_000, True), (16_000_001, False)):
            with self.subTest(size=size):
                raw = b'x' * size
                self.entry.write_bytes(raw)
                engine = dict(self.engine, python_entry_sha256=sha256(raw))
                if ok:
                    N._check_official_files(dict(engine=engine))
                else:
                    refused(self, 'native_official_engine_file_changed', N._check_official_files, dict(engine=engine))


class ProcessEngine(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.fake = Path(temp.name).resolve()
        self.base = self.fake / '131'
        (self.base / 'root/freqtrade/freqtrade/persistence').mkdir(parents=True)
        self.stats = []
        self.write_stat('131 (a) b) S ' + ' '.join(str(i) for i in range(30)))
        (self.base / 'exe').write_bytes(b'interpreter')
        (self.base / 'root/freqtrade/freqtrade' / SDK).write_bytes(b'trade model')
        self.engine = dict(python_entry_sha256=sha256(b'interpreter'), sdk_sha256={SDK: sha256(b'trade model')},
                           sdk_bytes={SDK: len(b'trade model')})
        real = Path
        p = patch.object(N, 'Path', side_effect=lambda value: self.fake if value == '/proc' else real(value))
        p.start()
        self.addCleanup(p.stop)
        real_text = Path.read_text

        def read_text(path, *a, **k):
            if path == self.base / 'stat' and self.stats:
                return self.stats.pop(0)
            return real_text(path, *a, **k)
        p = patch.object(Path, 'read_text', read_text)
        p.start()
        self.addCleanup(p.stop)

    def write_stat(self, text):
        (self.base / 'stat').write_text(text)

    def check(self):
        return N._check_process_engine(131, dict(engine=self.engine))

    def test_the_live_namespace_bytes_and_birth_must_match(self):
        self.assertIsNone(self.check())

    def test_changed_engine_bytes_are_refused(self):
        for path, raw in ((self.base / 'exe', b'interpreted'), (self.base / 'root/freqtrade/freqtrade' / SDK, b'trade modeL'),
                          (self.base / 'root/freqtrade/freqtrade' / SDK, b'trade model!'),
                          (self.base / 'root/freqtrade/freqtrade' / SDK, b'trade mode')):
            with self.subTest(path=path.name, raw=raw):
                original = path.read_bytes()
                path.write_bytes(raw)
                refused(self, 'native_actual_engine_file_changed', self.check)
                path.write_bytes(original)

    def test_the_exe_is_bounded_at_sixteen_million_bytes(self):
        for size, ok in ((16_000_000, True), (16_000_001, False)):
            with self.subTest(size=size):
                raw = b'x' * size
                (self.base / 'exe').write_bytes(raw)
                self.engine['python_entry_sha256'] = sha256(raw)
                if ok:
                    self.check()
                else:
                    refused(self, 'native_actual_engine_file_changed', self.check)

    def test_the_declared_size_and_the_unsized_bound_are_checked_beside_the_hash(self):
        for size in (len(b'trade model') - 1, len(b'trade model') + 1):
            with self.subTest(size=size):
                self.engine['sdk_bytes'] = {SDK: size}
                refused(self, 'native_actual_engine_file_changed', self.check)
        self.engine['sdk_bytes'] = {SDK: len(b'trade model')}
        raw = b'x' * 16_000_001
        (self.base / 'exe').write_bytes(raw)
        self.engine['python_entry_sha256'] = sha256(raw[:16_000_000])
        refused(self, 'native_actual_engine_file_changed', self.check)

    def test_a_new_process_birth_between_reads_is_refused(self):
        fields = [str(i) for i in range(30)]
        later = list(fields)
        later[18] = '999'
        self.write_stat('131 (a) b) S ' + ' '.join(later))
        self.stats = ['131 (a) b) S ' + ' '.join(fields), '131 (a) b) S ' + ' '.join(later)]
        refused(self, 'native_actual_engine_birth_changed', self.check)
        other = list(fields)
        other[17] = other[19] = '999'
        self.stats = ['131 (a) b) S ' + ' '.join(fields), '131 (x) S ' + ' '.join(other)]
        self.assertIsNone(self.check())


if __name__ == '__main__':
    unittest.main()
