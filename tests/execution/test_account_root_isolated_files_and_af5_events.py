"""Native account Root isolated stopped-history helpers, on temporary files and an in-memory database: the file pin
shape, the streaming rehash of one stopped physical file with its protection checks and cache, and the check that
the retained af5 run left no execution or scope behind.  The source module and the fixed reference are stand-ins;
no account, venue, order, credential or real stopped file is touched."""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from collections import OrderedDict

from executor import account_native_root as A
from producer.contract_v1 import ContractError

SHA = 'a' * 64


def identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def source(stat=identity):
    return SimpleNamespace(_stat=stat)


def open_fds():
    return len(os.listdir('/proc/self/fd'))


class FilePin(unittest.TestCase):
    def test_valid_pins_are_returned_as_given(self):
        for pin, empty in (({'bytes': 1, 'sha256': SHA}, False), ({'bytes': 160000000, 'sha256': SHA}, False),
                           ({'bytes': 0, 'sha256': SHA}, True), ({'bytes': 5, 'sha256': '0123456789abcdef' * 4}, True)):
            with self.subTest(pin=pin, empty=empty):
                self.assertIs(A._isolated_file_pin(pin, allow_empty=empty), pin)

    def test_empty_needs_permission(self):
        with self.assertRaisesRegex(ContractError, '^isolated_file_pin$'):
            A._isolated_file_pin({'bytes': 0, 'sha256': SHA})

    def test_malformed_pins_are_refused(self):
        bad = [None, [], {'bytes': 1}, {'sha256': SHA}, {'bytes': 1, 'sha256': SHA, 'x': 1},
               {'bytes': True, 'sha256': SHA}, {'bytes': 1.0, 'sha256': SHA}, {'bytes': '1', 'sha256': SHA},
               {'bytes': -1, 'sha256': SHA}, {'bytes': 160000001, 'sha256': SHA},
               {'bytes': 1, 'sha256': SHA.upper()}, {'bytes': 1, 'sha256': SHA[:63]}, {'bytes': 1, 'sha256': SHA + 'a'},
               {'bytes': 1, 'sha256': SHA + '\n'}, {'bytes': 1, 'sha256': 'g' * 64}, {'bytes': 1, 'sha256': None},
               {'bytes': 1, 'sha256': SHA.encode()}, {'bytes': 1, 'sha256': 10 ** 63},
               OrderedDict(bytes=1, sha256=SHA)]
        for pin in bad:
            for empty in (False, True):
                with self.subTest(pin=pin, empty=empty):
                    with self.assertRaisesRegex(ContractError, '^isolated_file_pin$'):
                        A._isolated_file_pin(pin, allow_empty=empty)


class StoppedFile(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        cache = mock.patch.dict(A._ISOLATED_FILES, clear=True)
        cache.start()
        self.addCleanup(cache.stop)
        self.source = source()
        patcher = mock.patch.object(A, '_isolated_source', lambda: self.source)
        patcher.start()
        self.addCleanup(patcher.stop)

    def file(self, raw=b'stopped-history', name='f', mode=0o644):
        path = self.dir / name
        path.write_bytes(raw)
        os.chmod(path, mode)
        return path, {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

    def refused(self, message, path, pin, owner=None):
        before = open_fds()
        with self.assertRaisesRegex(ContractError, '^' + message + '$'):
            A._isolated_file(path, pin, os.getuid() if owner is None else owner)
        self.assertEqual(open_fds(), before)
        self.assertEqual(A._ISOLATED_FILES, {})

    def test_matching_file_is_hashed_once_and_cached_by_its_identity(self):
        path, pin = self.file(b'x' * 200000)
        before = open_fds()
        self.assertIsNone(A._isolated_file(str(path), pin, os.getuid()))
        self.assertEqual(open_fds(), before)
        self.assertEqual(A._ISOLATED_FILES, {(str(path), pin['bytes'], pin['sha256'], os.getuid()): identity(path.lstat())})
        with mock.patch.object(A.os, 'read', side_effect=AssertionError('reread')):
            self.assertIsNone(A._isolated_file(path, pin, os.getuid()))

    def test_empty_file_is_allowed(self):
        path, pin = self.file(b'')
        self.assertIsNone(A._isolated_file(path, pin, os.getuid()))
        self.assertEqual(len(A._ISOLATED_FILES), 1)

    def test_largest_pinned_size_is_allowed(self):
        path = self.dir / 'large'
        with open(path, 'wb') as handle:
            handle.truncate(160000000)
        os.chmod(path, 0o644)
        digest = hashlib.sha256()
        chunk = bytes(1 << 20)
        for _ in range(152):
            digest.update(chunk)
        digest.update(bytes(160000000 - 152 * (1 << 20)))
        self.assertIsNone(A._isolated_file(path, {'bytes': 160000000, 'sha256': digest.hexdigest()}, os.getuid()))

    def test_owner_only_writable_modes_are_allowed(self):
        for mode in (0o644, 0o600, 0o400, 0o755):
            with self.subTest(mode=oct(mode)):
                path, pin = self.file(name='m%o' % mode, mode=mode)
                self.assertIsNone(A._isolated_file(path, pin, os.getuid()))

    def test_malformed_pin_is_refused_before_the_file_is_touched(self):
        self.refused('isolated_file_pin', self.dir / 'missing', {'bytes': 1, 'sha256': 'A' * 64})

    def test_link_or_relative_path_is_not_the_physical_file(self):
        path, pin = self.file()
        link = self.dir / 'link'
        link.symlink_to(path)
        self.refused('isolated_stopped_physical_file', link, pin)
        cwd = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, cwd)
        self.refused('isolated_stopped_physical_file', Path('f'), pin)

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            A._isolated_file(self.dir / 'missing', {'bytes': 1, 'sha256': SHA}, os.getuid())

    def test_a_path_through_a_missing_directory_fails_strict_resolution(self):
        path, pin = self.file()
        opened = []
        with mock.patch.object(A.os, 'open', lambda *a, **k: opened.append(a)):
            with self.assertRaises(OSError) as caught:
                A._isolated_file(self.dir / 'missing' / '..' / path.name, pin, os.getuid())
        self.assertIs(type(caught.exception), FileNotFoundError)
        self.assertEqual(opened, [])
        self.assertEqual(A._ISOLATED_FILES, {})

    def test_protection_failures(self):
        path, pin = self.file()
        self.refused('isolated_stopped_file_protection', path, pin, owner=os.getuid() + 1)
        self.refused('isolated_stopped_file_protection', path, dict(pin, bytes=pin['bytes'] + 1))
        self.refused('isolated_stopped_file_protection', path, dict(pin, bytes=pin['bytes'] - 1))
        for mode in (0o664, 0o646, 0o666, 0o620):
            with self.subTest(mode=oct(mode)):
                os.chmod(path, mode)
                self.refused('isolated_stopped_file_protection', path, pin)
        os.chmod(path, 0o644)
        os.link(path, self.dir / 'second')
        self.refused('isolated_stopped_file_protection', path, pin)

    def test_directory_and_fifo_are_not_regular_files(self):
        directory = self.dir / 'd'
        directory.mkdir(mode=0o755)
        self.refused('isolated_stopped_file_protection', directory, {'bytes': 0, 'sha256': SHA})
        fifo = self.dir / 'p'
        os.mkfifo(fifo, 0o644)
        flags = []
        real = os.open

        def guarded(path, flag, *args, **kwargs):
            flags.append(flag)
            self.assertTrue(flag & os.O_NONBLOCK, 'blocking open')
            self.assertTrue(flag & os.O_NOFOLLOW, 'following open')
            self.assertEqual(flag & os.O_ACCMODE, os.O_RDONLY)
            return real(path, flag, *args, **kwargs)
        with mock.patch.object(A.os, 'open', guarded):
            self.refused('isolated_stopped_file_protection', fifo, {'bytes': 0, 'sha256': SHA})
        self.assertEqual(len(flags), 1)

    def test_same_size_with_other_content_is_changed(self):
        path, pin = self.file(b'abc')
        self.refused('isolated_stopped_file_changed', path, dict(pin, sha256=hashlib.sha256(b'abd').hexdigest()))

    def test_reading_more_than_pinned_is_growth(self):
        path, pin = self.file(b'abc')
        reads = iter([b'abc', b'd', b''])
        with mock.patch.object(A.os, 'read', lambda fd, n: next(reads)):
            self.refused('isolated_stopped_file_growth', path, pin)

    def test_reading_less_than_pinned_is_changed(self):
        path, pin = self.file(b'abc')
        reads = iter([b'ab', b''])
        with mock.patch.object(A.os, 'read', lambda fd, n: next(reads)):
            self.refused('isolated_stopped_file_changed', path, pin)

    def test_a_short_read_is_changed_even_when_its_digest_matches(self):
        path, pin = self.file(b'abc')
        pin = dict(pin, sha256=hashlib.sha256(b'ab').hexdigest())
        reads = iter([b'ab', b''])
        with mock.patch.object(A.os, 'read', lambda fd, n: next(reads)):
            self.refused('isolated_stopped_file_changed', path, pin)

    def test_reads_are_bounded_chunks(self):
        path, pin = self.file(b'x' * 70000)
        sizes = []
        real = os.read

        def read(fd, n):
            sizes.append(n)
            return real(fd, n)
        with mock.patch.object(A.os, 'read', read):
            A._isolated_file(path, pin, os.getuid())
        self.assertEqual(sizes, [65536, 65536, 65536])

    def test_identity_changes_during_the_check_are_a_race(self):
        for late in (1, 2, 3):
            with self.subTest(changed_call=late):
                path, pin = self.file(name='race%d' % late)
                calls = []

                def stat(st, late=late):
                    calls.append(1)
                    return ('moved',) if len(calls) == late else identity(st)
                self.source = source(stat)
                before = open_fds()
                with self.assertRaisesRegex(ContractError, '^isolated_stopped_file_race$'):
                    A._isolated_file(path, pin, os.getuid())
                self.assertEqual(open_fds(), before)
                A._ISOLATED_FILES.clear()

    def test_the_first_sample_comes_from_the_open_descriptor(self):
        path, pin = self.file()
        seen = []

        class FromDescriptor:
            def __init__(self, st):
                self._st = st

            def __getattr__(self, name):
                return getattr(self._st, name)
        real_fstat = os.fstat

        def stat(st):
            from_fd = isinstance(st, FromDescriptor)
            seen.append(from_fd)
            if not from_fd and True not in seen[:-1]:
                return ('path-before-descriptor',)
            return identity(st._st if from_fd else st)
        self.source = source(stat)
        with mock.patch.object(A.os, 'fstat', lambda fd: FromDescriptor(real_fstat(fd))):
            self.assertIsNone(A._isolated_file(path, pin, os.getuid()))
        self.assertEqual(seen, [True, True, False])
        self.assertEqual(list(A._ISOLATED_FILES.values()), [identity(path.lstat())])

    def test_a_changed_cached_identity_is_rehashed(self):
        path, pin = self.file(b'abc')
        key = (str(path), pin['bytes'], pin['sha256'], os.getuid())
        A._ISOLATED_FILES[key] = ('older',)
        self.assertIsNone(A._isolated_file(path, pin, os.getuid()))
        self.assertEqual(A._ISOLATED_FILES[key], identity(path.lstat()))
        A._ISOLATED_FILES[key] = ('older',)
        self.assertEqual(path.read_bytes(), b'abc')
        with self.assertRaisesRegex(ContractError, '^isolated_stopped_file_changed$'):
            A._isolated_file(path, dict(pin, sha256=SHA), os.getuid())

    def test_cache_holds_at_most_128_files(self):
        path, pin = self.file()
        for i in range(127):
            A._ISOLATED_FILES[('other', i)] = i
        self.assertIsNone(A._isolated_file(path, pin, os.getuid()))
        self.assertEqual(len(A._ISOLATED_FILES), 128)
        second, second_pin = self.file(b'second', name='g')
        before = open_fds()
        with self.assertRaisesRegex(ContractError, '^isolated_cache_bound$'):
            A._isolated_file(second, second_pin, os.getuid())
        self.assertEqual(open_fds(), before)
        key = (str(path), pin['bytes'], pin['sha256'], os.getuid())
        A._ISOLATED_FILES[key] = ('older',)
        self.assertIsNone(A._isolated_file(path, pin, os.getuid()))
        self.assertEqual(A._ISOLATED_FILES[key], identity(path.lstat()))


class Af5NoEvents(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.c.row_factory = sqlite3.Row
        self.addCleanup(self.c.close)
        for table in ('order_events', 'account_gate_intents'):
            self.c.execute('CREATE TABLE %s(run_id TEXT, scope TEXT, body TEXT)' % table)
        self.c.execute('CREATE TABLE account_gate_scope(scope TEXT)')
        self.sql = []
        self.p = SimpleNamespace(_rows=self.rows, _json_sql=json.loads)
        patcher = mock.patch.object(A, '_isolated_af5_reference', lambda: {'scope': 'AF5-SCOPE'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def rows(self, c, sql):
        self.sql.append(sql)
        return [dict(row) for row in c.execute(sql)]

    def add(self, table, row=None, body=None):
        row = dict({'run_id': 'other-run', 'scope': 'other-scope'}, **(row or {}))
        body = dict({'run_id': 'other-run', 'scope': 'other-scope'}, **(body or {}))
        self.c.execute('INSERT INTO %s VALUES(?,?,?)' % table, (row['run_id'], row['scope'], json.dumps(body)))

    def test_unrelated_events_pass_and_both_tables_are_read_with_a_bound(self):
        self.add('order_events')
        self.add('account_gate_intents', body={'package_sha256': 'b' * 64})
        self.c.execute("INSERT INTO account_gate_scope VALUES('other-scope')")
        self.assertIsNone(A._isolated_af5_no_events(self.p, self.c))
        self.assertEqual(self.sql, ['SELECT * FROM order_events LIMIT 8193',
                                    'SELECT * FROM account_gate_intents LIMIT 8193'])

    def test_events_naming_the_af5_run_package_or_scope_are_refused(self):
        cases = {
            'row run': ({'run_id': A._ISOLATED_AF5_RUN}, {}),
            'body run': ({}, {'run_id': A._ISOLATED_AF5_RUN}),
            'body package': ({}, {'package_sha256': A._ISOLATED_AF5_PACKAGE}),
            'row scope': ({'scope': 'AF5-SCOPE'}, {}),
            'body scope': ({}, {'scope': 'AF5-SCOPE'}),
        }
        for table in ('order_events', 'account_gate_intents'):
            for name, (row, body) in cases.items():
                with self.subTest(table=table, case=name):
                    self.setUp()
                    self.add('order_events' if table == 'account_gate_intents' else 'account_gate_intents')
                    self.add(table, row, body)
                    with self.assertRaisesRegex(ContractError, '^isolated_af5_execution_or_scope_changed$'):
                        A._isolated_af5_no_events(self.p, self.c)

    def test_event_bodies_must_be_objects(self):
        for table in ('order_events', 'account_gate_intents'):
            for raw in ('[]', '1', 'null', '"x"'):
                with self.subTest(table=table, body=raw):
                    self.setUp()
                    self.c.execute('INSERT INTO %s VALUES(?,?,?)' % table, ('r', 's', raw))
                    with self.assertRaisesRegex(ContractError, '^isolated_af5_event_body$'):
                        A._isolated_af5_no_events(self.p, self.c)

    def test_each_table_holds_at_most_8192_events(self):
        for table in ('order_events', 'account_gate_intents'):
            with self.subTest(table=table):
                self.setUp()
                self.c.executemany('INSERT INTO %s VALUES(?,?,?)' % table, [('r', 's', '{}')] * 8192)
                self.assertIsNone(A._isolated_af5_no_events(self.p, self.c))
                self.c.execute('INSERT INTO %s VALUES(?,?,?)' % table, ('r', 's', '{}'))
                with self.assertRaisesRegex(ContractError, '^isolated_af5_event_bound$'):
                    A._isolated_af5_no_events(self.p, self.c)

    def test_initialized_af5_scope_is_refused(self):
        self.c.execute("INSERT INTO account_gate_scope VALUES('AF5-SCOPE')")
        with self.assertRaisesRegex(ContractError, '^isolated_af5_scope_initialized$'):
            A._isolated_af5_no_events(self.p, self.c)

    def test_rows_without_run_or_scope_columns_are_read_through_the_body(self):
        self.c.execute('DROP TABLE order_events')
        self.c.execute('CREATE TABLE order_events(body TEXT)')
        self.c.execute('INSERT INTO order_events VALUES(?)', (json.dumps({'other': 1}),))
        self.assertIsNone(A._isolated_af5_no_events(self.p, self.c))
        self.c.execute('INSERT INTO order_events VALUES(?)', (json.dumps({'run_id': A._ISOLATED_AF5_RUN}),))
        with self.assertRaisesRegex(ContractError, '^isolated_af5_execution_or_scope_changed$'):
            A._isolated_af5_no_events(self.p, self.c)


if __name__ == '__main__':
    unittest.main()
