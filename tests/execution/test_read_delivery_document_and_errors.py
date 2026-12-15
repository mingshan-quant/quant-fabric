"""read_delivery_v1: the pinned protected document read, the private pending save and the delivery error record.
Temporary files only; no route, server, credential or venue."""
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

import executor.read_delivery_v1 as R
from producer.contract_v1 import ContractError

REL = 'configs/feedback/policy.json'
RAW = b'{"schema_version":1}\n'
REAL_READ = os.read
REAL_OPEN = os.open
REAL_FSTAT = os.fstat
REAL_LSTAT = Path.lstat
FIELDS = ('st_mode', 'st_ino', 'st_dev', 'st_nlink', 'st_uid', 'st_gid', 'st_size', 'st_mtime_ns', 'st_ctime_ns')


def with_uid(result, uid):
    return SimpleNamespace(**dict({name: getattr(result, name) for name in FIELDS}, st_uid=uid))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class FixedDocument(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.uid = os.geteuid()
        self.write(RAW)

    def write(self, raw, mode=0o600):
        path = self.root / REL
        for part in (self.root / 'configs', self.root / 'configs/feedback'):
            part.mkdir(exist_ok=True)
            part.chmod(0o755)
        path.unlink(missing_ok=True)
        path.write_bytes(raw)
        path.chmod(mode)
        return path

    def read(self, raw=RAW, **kw):
        kw.setdefault('owner', self.uid)
        return R.fixed_document(self.root, REL, digest(raw), **kw)

    def refused(self, reason, raw=RAW, **kw):
        with self.assertRaises(ContractError) as caught:
            self.read(raw, **kw)
        self.assertEqual(str(caught.exception), reason)

    def test_a_pinned_protected_file_is_returned(self):
        self.assertEqual(self.read(), RAW)
        self.assertEqual(self.read(private=True), RAW)

    def test_the_pin_must_match(self):
        self.refused('feedback_policy_pin', raw=b'other')
        with self.assertRaises(ContractError) as caught:
            R.fixed_document(self.root, REL, None, owner=self.uid)
        self.assertEqual(str(caught.exception), 'feedback_policy_pin')
        with self.assertRaises(ContractError) as caught:
            R.fixed_document(self.root, REL, digest(RAW).upper(), owner=self.uid)
        self.assertEqual(str(caught.exception), 'feedback_policy_pin')

    def test_a_missing_file_is_not_a_contract_answer(self):
        (self.root / REL).unlink()
        with self.assertRaises(FileNotFoundError):
            self.read()
        (self.root / REL).symlink_to(self.root / 'nowhere.json')
        with self.assertRaises(FileNotFoundError):
            self.read()

    def test_a_linked_file_or_directory_is_refused(self):
        real = self.root / 'real.json'
        real.write_bytes(RAW)
        real.chmod(0o600)
        (self.root / REL).unlink()
        (self.root / REL).symlink_to(real)
        self.refused('feedback_policy_physical')
        (self.root / REL).unlink()
        moved = self.root / 'moved'
        (self.root / 'configs/feedback').rename(moved)
        (moved / 'policy.json').write_bytes(RAW)
        (moved / 'policy.json').chmod(0o600)
        (self.root / 'configs/feedback').symlink_to(moved)
        self.refused('feedback_policy_physical')

    def test_each_parent_must_be_owned_and_not_group_or_other_writable(self):
        for part in ('configs', 'configs/feedback'):
            for mode in (0o775, 0o757, 0o777):
                with self.subTest(part=part, mode=oct(mode)):
                    self.write(RAW)
                    (self.root / part).chmod(mode)
                    self.refused('feedback_policy_protection')
            (self.root / part).chmod(0o755)
        for mode in (0o750, 0o700, 0o711):
            (self.root / 'configs').chmod(mode)
            self.assertEqual(self.read(), RAW)
        self.refused('feedback_policy_protection', owner=self.uid + 1)

    def test_a_parent_owned_by_someone_else_is_refused(self):
        other = self.root / 'configs'

        def lstat(path):
            result = REAL_LSTAT(path)
            return with_uid(result, self.uid + 1) if path == other else result
        with patch.object(R.Path, 'lstat', lstat):
            self.refused('feedback_policy_protection')
        self.assertEqual(self.read(), RAW)

    def test_a_file_owned_by_someone_else_is_refused(self):
        def fstat(fd):
            return with_uid(REAL_FSTAT(fd), self.uid + 1)
        with patch('executor.read_delivery_v1.os.fstat', fstat):
            self.refused('feedback_policy_protection')
        self.assertEqual(self.read(), RAW)

    def test_the_root_itself_is_not_a_checked_parent(self):
        os.chmod(self.root, 0o777)
        try:
            self.assertEqual(self.read(), RAW)
        finally:
            os.chmod(self.root, 0o700)

    def test_the_file_must_be_owned_single_linked_and_not_writable_by_others(self):
        for mode in (0o620, 0o602, 0o666):
            with self.subTest(mode=oct(mode)):
                self.write(RAW, mode)
                self.refused('feedback_policy_protection')
        self.write(RAW, 0o644)
        self.assertEqual(self.read(), RAW)
        os.link(self.root / REL, self.root / 'second.json')
        self.refused('feedback_policy_protection')
        (self.root / 'second.json').unlink()
        self.assertEqual(self.read(), RAW)

    def test_a_private_document_must_be_exactly_owner_read_write(self):
        for mode in (0o640, 0o400, 0o644, 0o700):
            with self.subTest(mode=oct(mode)):
                self.write(RAW, mode)
                self.refused('feedback_policy_protection', private=True)
                if not mode & 0o022:
                    self.assertEqual(self.read(), RAW)

    def test_size_is_between_one_and_sixteen_kibibytes(self):
        largest = b'x' * 16384
        self.write(largest)
        self.assertEqual(self.read(largest), largest)
        self.write(largest + b'x')
        self.refused('feedback_policy_protection', raw=largest + b'x')
        self.write(b'')
        self.refused('feedback_policy_protection', raw=b'')

    def test_a_fifo_is_opened_without_blocking_and_refused(self):
        path = self.root / REL
        path.unlink()
        os.mkfifo(path, 0o600)
        flags = []

        def guarded(target, flag, *rest):
            flags.append(flag)
            # Checked before the real open: a FIFO opened without it would wait for a writer instead of failing.
            if not flag & os.O_NONBLOCK:
                raise AssertionError('opened without O_NONBLOCK')
            return REAL_OPEN(target, flag, *rest)
        with patch('executor.read_delivery_v1.os.open', guarded):
            self.refused('feedback_policy_protection')
        self.assertEqual(len(flags), 1)
        self.assertTrue(flags[0] & os.O_NOFOLLOW)

    def test_only_the_file_type_differs(self):
        def as_type(kind):
            def fstat(fd):
                result = REAL_FSTAT(fd)
                fields = {name: getattr(result, name) for name in FIELDS}
                return SimpleNamespace(**dict(fields, st_mode=kind | stat.S_IMODE(result.st_mode)))
            return fstat
        with patch('executor.read_delivery_v1.os.fstat', as_type(stat.S_IFREG)):
            self.assertEqual(self.read(), RAW)
        for kind in (stat.S_IFIFO, stat.S_IFCHR, stat.S_IFSOCK):
            with self.subTest(kind=oct(kind)), patch('executor.read_delivery_v1.os.fstat', as_type(kind)):
                self.refused('feedback_policy_protection')

    def test_a_file_that_grows_while_read_is_refused(self):
        def read(fd, size):
            with open(self.root / REL, 'ab') as more:
                more.write(b' ')
            return REAL_READ(fd, size)
        with patch('executor.read_delivery_v1.os.read', read):
            self.refused('feedback_policy_protection')

    def test_a_file_touched_while_read_is_refused(self):
        def read(fd, size):
            os.utime(self.root / REL, ns=(10**9, 10**9))
            return REAL_READ(fd, size)
        with patch('executor.read_delivery_v1.os.read', read):
            self.refused('feedback_policy_protection')

    def test_a_file_replaced_after_its_second_check_is_refused(self):
        spare = self.root / 'configs/feedback/spare.json'
        spare.write_bytes(RAW)
        spare.chmod(0o600)
        original = (self.root / REL).stat()
        os.utime(spare, ns=(original.st_atime_ns, original.st_mtime_ns))
        calls = []

        def fstat(fd):
            result = REAL_FSTAT(fd)
            calls.append(fd)
            if len(calls) == 2:
                os.replace(spare, self.root / REL)
            return result
        with patch('executor.read_delivery_v1.os.fstat', fstat):
            self.refused('feedback_policy_protection')
        self.assertEqual(len(calls), 2)

    def test_a_link_swapped_in_after_the_path_check_is_not_followed(self):
        spare = self.root / 'configs/feedback/spare.json'
        spare.write_bytes(RAW)
        spare.chmod(0o600)
        real_open = os.open

        def swap_then_open(path, flags, *args):
            os.unlink(path)
            os.symlink(spare, path)
            return real_open(path, flags, *args)
        with patch('executor.read_delivery_v1.os.open', swap_then_open):
            with self.assertRaises(OSError) as caught:
                self.read()
        self.assertNotIsInstance(caught.exception, ContractError)
        self.assertEqual(caught.exception.errno, errno.ELOOP)

    def test_a_short_read_is_refused(self):
        with patch('executor.read_delivery_v1.os.read', lambda fd, size: REAL_READ(fd, size)[:-1]):
            self.refused('feedback_policy_protection', raw=RAW[:-1])

    def test_a_file_replaced_while_read_is_refused(self):
        spare = self.root / 'configs/feedback/spare.json'
        spare.write_bytes(RAW)
        spare.chmod(0o600)

        def read(fd, size):
            os.replace(spare, self.root / REL)
            return REAL_READ(fd, size)
        with patch('executor.read_delivery_v1.os.read', read):
            self.refused('feedback_policy_protection')

    def test_the_file_is_closed_on_every_path(self):
        opened, closed = [], []
        real_open, real_close = os.open, os.close

        def track_open(*args, **kw):
            fd = real_open(*args, **kw)
            opened.append(fd)
            return fd

        def track_close(fd):
            closed.append(fd)
            real_close(fd)
        with patch('executor.read_delivery_v1.os.open', track_open), \
                patch('executor.read_delivery_v1.os.close', track_close):
            self.read()
            self.write(RAW, 0o666)
            self.refused('feedback_policy_protection')
        self.assertEqual(len(opened), 2)
        self.assertEqual(closed, opened)


class SavePending(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / 'pending.json'

    def test_document_is_written_privately_in_native_form_and_synced(self):
        synced = []
        real_fsync = os.fsync

        def fsync(fd):
            synced.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            real_fsync(fd)
        old = os.umask(0)
        try:
            with patch('executor.read_delivery_v1.os.fsync', fsync):
                R._save_pending(self.path, {'b': None, 'a': [1.5, 'é']})
        finally:
            os.umask(old)
        self.assertEqual(self.path.read_bytes(), '{"a":[1.5,"é"],"b":null}'.encode())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(synced, [False, True])
        self.assertEqual(os.listdir(self.dir), ['pending.json'])

    def test_an_existing_read_only_pending_is_replaced(self):
        self.path.write_bytes(b'old')
        self.path.chmod(0o444)
        R._save_pending(self.path, {'new': 1})
        self.assertEqual(self.path.read_bytes(), b'{"new":1}')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_the_temporary_file_is_private_before_the_rename(self):
        seen = []
        real_replace = os.replace

        def replace(source, target):
            self.parents = [Path(source).parent]
            seen.append((Path(source).name, stat.S_IMODE(os.stat(source).st_mode), Path(source).read_bytes()))
            real_replace(source, target)
        with patch('executor.read_delivery_v1.os.replace', replace):
            R._save_pending(self.path, {'x': 1})
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0][0].startswith('.feedback-pending-'))
        self.assertEqual(self.parents, [self.dir])
        self.assertEqual(seen[0][1:], (0o600, b'{"x":1}'))

    def test_a_failed_write_leaves_the_old_file_and_no_temporary(self):
        self.path.write_bytes(b'old')
        with self.assertRaises(ValueError):
            R._save_pending(self.path, {'bad': float('nan')})
        self.assertEqual(self.path.read_bytes(), b'old')
        self.assertEqual(os.listdir(self.dir), ['pending.json'])

    def test_a_failed_rename_leaves_no_temporary(self):
        self.path.mkdir()
        (self.path / 'keep').write_bytes(b'')
        with self.assertRaises(OSError):
            R._save_pending(self.path, {'x': 1})
        self.assertEqual(os.listdir(self.dir), ['pending.json'])


class Outer:
    class Failure(RuntimeError):
        pass


def deepest(exc):
    def inner():
        raise exc
    line = inner.__code__.co_firstlineno + 1
    try:
        inner()
    except BaseException as raised:
        return raised, line


class DeliveryError(unittest.TestCase):
    def test_a_sqlite_error_names_the_deepest_statement(self):
        def inner():
            connection.execute('SELECT * FROM missing')
        line = inner.__code__.co_firstlineno + 1
        connection = sqlite3.connect(':memory:')
        self.addCleanup(connection.close)
        try:
            inner()
        except sqlite3.Error as error:
            exc = error
        before = datetime.now(timezone.utc)
        record = R._delivery_error(exc, 'read_feedback')
        after = datetime.now(timezone.utc)
        self.assertEqual(set(record), {'observed_at', 'error_class', 'error_message', 'operation',
                                       'sql_statement_id', 'sqlite_errorcode', 'sqlite_errorname'})
        self.assertEqual(record['error_class'], 'sqlite3.OperationalError')
        self.assertEqual(record['error_message'], 'no such table: missing')
        self.assertEqual(record['operation'], 'read_feedback')
        self.assertEqual(record['sql_statement_id'], '%s:inner:%d' % (Path(__file__).name, line))
        self.assertEqual(record['sqlite_errorcode'], exc.sqlite_errorcode)
        self.assertEqual(record['sqlite_errorname'], exc.sqlite_errorname)
        self.assertIsNotNone(record['sqlite_errorname'])
        observed = datetime.fromisoformat(record['observed_at'])
        self.assertEqual(observed.utcoffset(), timedelta(0))
        self.assertTrue(before <= observed <= after)

    def test_a_subclass_of_the_sqlite_error_counts(self):
        exc, line = deepest(sqlite3.IntegrityError('duplicate'))
        record = R._delivery_error(exc, 'save')
        self.assertEqual(record['error_class'], 'sqlite3.IntegrityError')
        self.assertEqual(record['sql_statement_id'], '%s:inner:%d' % (Path(__file__).name, line))
        self.assertIsNone(record['sqlite_errorcode'])
        self.assertIsNone(record['sqlite_errorname'])

    def test_other_errors_carry_no_statement(self):
        exc, _ = deepest(Outer.Failure('boom'))
        record = R._delivery_error(exc, 'deliver')
        self.assertEqual(record['error_class'], __name__ + '.Outer.Failure')
        self.assertEqual(record['error_message'], 'boom')
        self.assertIsNone(record['sql_statement_id'])
        self.assertIsNone(record['sqlite_errorcode'])
        self.assertIsNone(record['sqlite_errorname'])

    def test_an_error_never_raised_has_no_statement(self):
        record = R._delivery_error(sqlite3.OperationalError('locked'), 'save')
        self.assertIsNone(record['sql_statement_id'])
        self.assertEqual(record['error_message'], 'locked')

    def test_an_earlier_traceback_keeps_its_deepest_frame(self):
        exc, line = deepest(sqlite3.OperationalError('first'))
        try:
            raise exc
        except sqlite3.Error as again:
            record = R._delivery_error(again, 'x')
        self.assertEqual(record['sql_statement_id'], '%s:inner:%d' % (Path(__file__).name, line))

    def test_a_raise_in_the_caller_names_the_caller(self):
        try:
            raise sqlite3.DatabaseError('here')
        except sqlite3.Error as exc:
            line = sys._getframe().f_lineno - 2
            record = R._delivery_error(exc, 'x')
        self.assertEqual(record['sql_statement_id'],
                         '%s:test_a_raise_in_the_caller_names_the_caller:%d' % (Path(__file__).name, line))


if __name__ == '__main__':
    unittest.main()
