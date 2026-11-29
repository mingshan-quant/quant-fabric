"""Real SQLite and process exits during the existing archive copy."""
from pathlib import Path
import os
import stat
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]),
               str(Path(__file__).resolve().parent)]
import test_r41_capacity as capacity_fixture
from executor.intake_v1 import Intake
from executor import rejected_retention_v1 as R
from producer.contract_v1 import ContractError


class PendingCopyRecovery(unittest.TestCase):
    tearDown = capacity_fixture.Capacity.tearDown
    make = capacity_fixture.Capacity.make
    rows = capacity_fixture.Capacity.rows
    configure = capacity_fixture.Capacity.configure
    fill = capacity_fixture.Capacity.fill

    def setUp(self):
        capacity_fixture.Capacity.setUp(self)
        self.configure()
        self.fill()
        self.incoming = self.make('after-copy-interruption')
        self.recovery = self.store.directory/R.RECOVERY_DIR
        self.pending = self.recovery/(self.digest+'.zip.pending')
        self.target = self.recovery/(self.digest+'.zip')

    def _crash_copy(self, phase):
        before = self.rows()
        original = R._write_recovery
        original_fdopen = os.fdopen
        pid = os.fork()
        if pid == 0:
            def crash_writer(directory, digest, raw, expected_hash):
                def crash_fdopen(fd, *args, **kwargs):
                    if phase != 'created':
                        stream = original_fdopen(fd, *args, **kwargs)
                        stream.write(raw if phase == 'complete' else raw[:len(raw)//2])
                        stream.flush()
                        os.fsync(stream.fileno())
                    os._exit(81)
                with patch.object(R.os, 'fdopen', crash_fdopen):
                    return original(directory, digest, raw, expected_hash)
            R._write_recovery = crash_writer
            try:
                self.store.package(self.incoming)
            except BaseException:
                os._exit(99)
            os._exit(98)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 81)
        self.assertEqual(self.rows(), before)
        self.assertTrue(self.raw.startswith(self.pending.read_bytes()))
        with self.store.connect() as c:
            usage = R.retention_usage(c)
        self.assertEqual(usage['uncommitted_or_extra_recovery_bytes'], self.pending.stat().st_size)
        self.store = Intake(self.store.directory)
        self.configure()
        result = self.store.package(self.incoming)
        self.assertEqual(result['status'], 'VERIFIED')
        self.assertFalse(result['duplicate'])
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.target.read_bytes(), self.raw)
        after = self.rows()
        old = next(row for row in before[0] if row[0] == self.digest)
        retired = next(row for row in after[0] if row[0] == self.digest)
        self.assertEqual(retired[:-1], old[:-1])
        self.assertEqual(retired[-1], b'')
        self.assertEqual(after[1][:len(before[1])], before[1])
        self.assertEqual(len(after[1]), len(before[1])+2)
        self.assertEqual(len(after[2]), 1)
        with self.store.connect() as c:
            self.assertEqual(R.read_retired_payload(self.store, c, self.digest), self.raw)
        self.assertTrue(self.store.package(self.incoming)['duplicate'])
        self.assertEqual(self.rows(), after)

    def test_exit_after_pending_create_retries_original_transaction(self):
        self._crash_copy('created')

    def test_exit_after_partial_write_retries_original_transaction(self):
        self._crash_copy('partial')

    def test_exit_after_complete_pending_copy_preserves_original_recovery(self):
        self._crash_copy('complete')

    def _unsynced_complete_copy(self, published):
        self.recovery.mkdir(mode=0o700)
        path = self.target if published else self.pending
        pid = os.fork()
        if pid == 0:
            with path.open('wb') as stream:
                os.chmod(path, 0o600)
                stream.write(self.raw)
                stream.flush()
                os._exit(83)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 83)
        self.assertEqual(path.read_bytes(), self.raw)
        return path.stat().st_ino

    def _check_durable_retry(self, published, failure=None):
        before = self.rows()
        inode = self._unsynced_complete_copy(published)
        calls = []
        original_sync = os.fsync
        original_commit = R._commit_retirement

        def observe_sync(fd):
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode) and info.st_ino == inode:
                calls.append('file')
                if failure == 'file':
                    raise OSError('injected recovery file sync failure')
            elif stat.S_ISDIR(info.st_mode) and info.st_ino == self.recovery.stat().st_ino:
                calls.append('directory')
                if failure == 'directory' and 'file' in calls:
                    raise OSError('injected recovery directory sync failure')
            return original_sync(fd)

        def observe_commit(*args, **kwargs):
            self.assertEqual(calls[-2:], ['file', 'directory'])
            calls.append('sql_retirement')
            return original_commit(*args, **kwargs)

        with patch.object(R.os, 'fsync', observe_sync), patch.object(R, '_commit_retirement', observe_commit):
            if failure:
                with self.assertRaisesRegex(OSError, 'injected recovery'):
                    self.store.package(self.incoming)
            else:
                self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
        self.assertEqual(self.target.stat().st_ino, inode)
        self.assertEqual(self.target.read_bytes(), self.raw)
        if failure:
            self.assertNotIn('sql_retirement', calls)
            self.assertEqual(self.rows(), before)
            self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
        else:
            self.assertIn('sql_retirement', calls)
        with self.store.connect() as c:
            self.assertEqual(R.read_retired_payload(self.store, c, self.digest), self.raw)
        self.assertTrue(self.store.package(self.incoming)['duplicate'])

    def test_complete_pending_without_fsync_is_durable_before_sql_retirement(self):
        self._check_durable_retry(False)

    def test_published_copy_without_fsync_is_durable_before_sql_retirement(self):
        self._check_durable_retry(True)

    def test_pending_file_sync_failure_preserves_sql_original(self):
        self._check_durable_retry(False, 'file')

    def test_pending_directory_sync_failure_preserves_sql_original(self):
        self._check_durable_retry(False, 'directory')

    def test_published_file_sync_failure_preserves_sql_original(self):
        self._check_durable_retry(True, 'file')

    def test_published_directory_sync_failure_preserves_sql_original(self):
        self._check_durable_retry(True, 'directory')

    def _pending(self, raw):
        self.recovery.mkdir(mode=0o700)
        self.pending.write_bytes(raw)
        self.pending.chmod(0o600)

    def test_unknown_pending_bytes_are_not_deleted_or_replaced(self):
        unknown = b'UNKNOWN-NOT-THE-ORIGINAL'
        self._pending(unknown)
        before = self.rows()
        with self.assertRaisesRegex(ContractError, 'retention_backup_hash'):
            self.store.package(self.incoming)
        with self.assertRaisesRegex(ContractError, 'retention_backup_conflict'):
            R._write_recovery(self.recovery, self.digest, self.raw, R.sha256(self.raw))
        self.assertEqual(self.pending.read_bytes(), unknown)
        self.assertEqual(self.rows(), before)
        self.assertFalse(self.target.exists())

    def test_partial_copy_still_reserves_the_missing_bytes_before_retry(self):
        prefix = self.raw[:len(self.raw)//2]
        self._pending(prefix)
        before = self.rows()
        with self.store.connect() as c:
            usage = R.retention_usage(c)
        maximum = usage['total_retained_bytes'] + len(self.raw) - len(prefix) - 1
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES', maximum):
            with self.assertRaisesRegex(ContractError, 'intake_capacity_reached'):
                R.retire_not_selected(self.store, self.digest,
                    consumer_directory=self.consumer.directory,
                    evidence_sha256='b'*64, actor='Main')
        self.assertEqual(self.pending.read_bytes(), prefix)
        self.assertEqual(self.rows(), before)
        self.assertFalse(self.target.exists())

    def test_published_partial_archive_is_not_treated_as_unfinished_copy(self):
        self._pending(self.raw[:len(self.raw)//2])
        self.pending.rename(self.target)
        before = self.rows()
        with self.assertRaisesRegex(ContractError, 'retention_backup_hash'):
            self.store.package(self.incoming)
        self.assertEqual(self.target.read_bytes(), self.raw[:len(self.raw)//2])
        self.assertEqual(self.rows(), before)

    def test_committed_recovery_still_requires_complete_bytes(self):
        self.store.package(self.incoming)
        self.target.write_bytes(self.raw[:len(self.raw)//2])
        before = self.rows()
        with self.assertRaisesRegex(ContractError, 'retention_backup_hash'):
            self.store.package(self.make('next-after-corruption'))
        self.assertEqual(self.rows(), before)
        self.assertEqual(self.target.read_bytes(), self.raw[:len(self.raw)//2])

    def test_pending_symlink_is_never_used_or_deleted(self):
        self.recovery.mkdir(mode=0o700)
        outside = self.root/'outside'
        outside.write_bytes(self.raw[:len(self.raw)//2])
        self.pending.symlink_to(outside)
        before = self.rows()
        with self.assertRaisesRegex(ContractError, 'symlink'):
            self.store.package(self.incoming)
        self.assertTrue(self.pending.is_symlink())
        self.assertEqual(outside.read_bytes(), self.raw[:len(self.raw)//2])
        self.assertEqual(self.rows(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
