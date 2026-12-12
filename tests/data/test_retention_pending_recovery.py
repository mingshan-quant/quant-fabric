"""Real SQLite and process exits during the existing archive copy."""
from pathlib import Path
import errno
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
                    if not args or args[0] != 'wb':
                        return original_fdopen(fd, *args, **kwargs)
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
        physical = self.pending.stat().st_size
        if self.target.exists() and not os.path.samefile(self.pending, self.target):
            physical += self.target.stat().st_size
        self.assertEqual(usage['uncommitted_or_extra_recovery_bytes'], physical)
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
        new_inodes = set()

        def observe_sync(fd):
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode):
                self.assertNotEqual(info.st_ino, inode)
                new_inodes.add(info.st_ino)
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
        if failure:
            self.assertNotIn('sql_retirement', calls)
            self.assertEqual(self.rows(), before)
            unfinished = self.pending if self.pending.exists() else self.target
            self.assertEqual(unfinished.read_bytes(), self.raw)
            previous_inode = unfinished.stat().st_ino
            self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
        else:
            self.assertIn('sql_retirement', calls)
            self.assertIn(self.target.stat().st_ino, new_inodes)
            previous_inode = inode
        self.assertNotEqual(self.target.stat().st_ino, previous_inode)
        self.assertEqual(self.target.read_bytes(), self.raw)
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

    def _repeated_writeback_errors(self, published):
        before = self.rows()
        original_inode = self._unsynced_complete_copy(published)
        original_sync = os.fsync
        failed = set()
        held = []

        def fail_once_per_new_inode(fd):
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode):
                identity = (info.st_dev, info.st_ino)
                if identity not in failed and len(failed) < 2:
                    failed.add(identity)
                    # Keep identities observable across retries, including an
                    # unlinked failed inode; no synthetic file implementation.
                    held.append(os.dup(fd))
                    raise OSError(errno.EIO, 'injected once per recovery inode')
            return original_sync(fd)

        try:
            with patch.object(R.os, 'fsync', fail_once_per_new_inode):
                for _ in range(2):
                    with self.assertRaisesRegex(OSError, 'once per recovery inode'):
                        self.store.package(self.incoming)
                    self.assertEqual(self.rows(), before)
                    unfinished = self.pending if self.pending.exists() else self.target
                    self.assertEqual(unfinished.read_bytes(), self.raw)
                    if published:
                        self.assertEqual(self.target.stat().st_ino, original_inode)
                        self.assertEqual(self.target.read_bytes(), self.raw)
                    with self.store.connect() as c:
                        R.retention_usage(c)
                self.assertEqual(len(failed), 2)
                self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
            self.assertNotIn((self.target.stat().st_dev, self.target.stat().st_ino), failed)
            self.assertFalse(self.pending.exists())
            with self.store.connect() as c:
                self.assertEqual(R.read_retired_payload(self.store, c, self.digest), self.raw)
            after = self.rows()
            self.assertTrue(self.store.package(self.incoming)['duplicate'])
            self.assertEqual(self.rows(), after)
        finally:
            for fd in held:
                os.close(fd)

    def test_pending_two_writeback_errors_require_two_fresh_retries(self):
        self._repeated_writeback_errors(False)

    def test_published_two_writeback_errors_require_two_fresh_retries(self):
        self._repeated_writeback_errors(True)

    def test_initial_parent_errors_recreate_empty_directory_before_retry(self):
        before = self.rows()
        original_open, original_close, original_sync = os.open, os.close, os.fsync
        original_mkdir, original_rmdir = Path.mkdir, Path.rmdir
        original_commit = R._commit_retirement
        parent_fds, directory_fds, failed, held = set(), set(), set(), []
        metadata_parent = None
        old_inode = None
        synchronized = []

        def observe_open(path, flags, *args, **kwargs):
            fd = original_open(path, flags, *args, **kwargs)
            if flags & os.O_DIRECTORY:
                if Path(path) == self.store.directory:
                    parent_fds.add(fd)
                elif Path(path) == self.recovery:
                    directory_fds.add(fd)
            return fd

        def observe_close(fd):
            parent_fds.discard(fd)
            directory_fds.discard(fd)
            return original_close(fd)

        def observe_rmdir(path, *args, **kwargs):
            nonlocal metadata_parent, old_inode
            if path == self.recovery:
                self.assertEqual(len(parent_fds), 1)
                metadata_parent = next(iter(parent_fds))
                old_inode = path.stat().st_ino
            return original_rmdir(path, *args, **kwargs)

        def observe_mkdir(path, *args, **kwargs):
            nonlocal metadata_parent
            if path == self.recovery:
                self.assertEqual(len(parent_fds), 1)
                metadata_parent = next(iter(parent_fds))
                if old_inode is not None:
                    self.assertTrue(any(os.fstat(fd).st_ino == old_inode for fd in directory_fds))
            result = original_mkdir(path, *args, **kwargs)
            if path == self.recovery and old_inode is not None:
                self.assertNotEqual(path.stat().st_ino, old_inode)
            return result

        def observe_sync(fd):
            if fd in parent_fds:
                self.assertEqual(fd, metadata_parent)
                inode = self.recovery.stat().st_ino
                if inode not in failed and len(failed) < 2:
                    failed.add(inode)
                    held.append(original_open(self.recovery, os.O_RDONLY | os.O_DIRECTORY))
                    raise OSError(errno.EIO, 'injected initialization writeback failure')
                synchronized.append('parent')
            elif fd in directory_fds:
                synchronized.append('recovery')
            return original_sync(fd)

        def observe_commit(*args, **kwargs):
            self.assertEqual(synchronized, ['parent', 'recovery'])
            return original_commit(*args, **kwargs)

        try:
            with patch.object(R.os, 'open', observe_open), patch.object(R.os, 'close', observe_close), \
                    patch.object(R.os, 'fsync', observe_sync), patch.object(Path, 'mkdir', observe_mkdir), \
                    patch.object(Path, 'rmdir', observe_rmdir), patch.object(R, '_commit_retirement', observe_commit):
                for _ in range(2):
                    with self.assertRaisesRegex(OSError, 'initialization writeback failure'):
                        self.store.package(self.incoming)
                    self.assertEqual(self.rows(), before)
                    self.assertEqual(list(self.recovery.iterdir()), [])
                    self.assertEqual(synchronized, [])
                self.assertEqual(len(failed), 2)
                self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
            self.assertNotIn(self.recovery.stat().st_ino, failed)
            self.assertEqual(self.target.read_bytes(), self.raw)
            self.assertTrue(self.store.package(self.incoming)['duplicate'])
        finally:
            for fd in held:
                original_close(fd)

    def _publication_uses_open_directory(self, published):
        self._unsynced_complete_copy(published)
        original_open, original_close, original_sync = os.open, os.close, os.fsync
        original_link, original_replace, original_unlink = os.link, os.replace, Path.unlink
        original_commit = R._commit_retirement
        directory_fds = set()
        mutation_fds, synced = [], []

        def require_directory():
            self.assertEqual(len(directory_fds), 1)
            mutation_fds.append(next(iter(directory_fds)))

        def observe_open(path, flags, *args, **kwargs):
            if Path(path).parent == self.recovery and flags & os.O_CREAT:
                require_directory()
            fd = original_open(path, flags, *args, **kwargs)
            if Path(path) == self.recovery and flags & os.O_DIRECTORY:
                directory_fds.add(fd)
            return fd

        def observe_close(fd):
            directory_fds.discard(fd)
            return original_close(fd)

        def observe_link(source, target, *args, **kwargs):
            require_directory()
            return original_link(source, target, *args, **kwargs)

        def observe_replace(source, target, *args, **kwargs):
            require_directory()
            return original_replace(source, target, *args, **kwargs)

        def observe_unlink(path, *args, **kwargs):
            if path.parent == self.recovery:
                require_directory()
            return original_unlink(path, *args, **kwargs)

        def observe_sync(fd):
            if fd in directory_fds:
                self.assertTrue(mutation_fds)
                self.assertEqual(set(mutation_fds), {fd})
                synced.append(fd)
            return original_sync(fd)

        def observe_commit(*args, **kwargs):
            self.assertEqual(len(synced), 1)
            return original_commit(*args, **kwargs)

        with patch.object(R.os, 'open', observe_open), patch.object(R.os, 'close', observe_close), \
                patch.object(R.os, 'fsync', observe_sync), patch.object(R.os, 'link', observe_link), \
                patch.object(R.os, 'replace', observe_replace), patch.object(Path, 'unlink', observe_unlink), \
                patch.object(R, '_commit_retirement', observe_commit):
            self.assertEqual(self.store.package(self.incoming)['status'], 'VERIFIED')
        self.assertEqual(self.target.read_bytes(), self.raw)

    def test_pending_publication_synchronizes_directory_open_before_mutations(self):
        self._publication_uses_open_directory(False)

    def test_published_replacement_synchronizes_directory_open_before_mutations(self):
        self._publication_uses_open_directory(True)

    def test_nonempty_recovery_directory_and_registered_copy_are_not_recreated(self):
        self.store.package(self.incoming)
        directory_inode, file_inode = self.recovery.stat().st_ino, self.target.stat().st_ino
        with patch.object(Path, 'rmdir', side_effect=AssertionError('nonempty directory recreated')):
            self.assertEqual(self.store.package(self.make('next-with-registered-recovery'))['status'], 'VERIFIED')
        self.assertEqual(self.recovery.stat().st_ino, directory_inode)
        self.assertEqual(self.target.stat().st_ino, file_inode)
        self.assertEqual(self.target.read_bytes(), self.raw)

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

    def test_partial_copy_reserves_a_full_fresh_copy_before_retry(self):
        prefix = self.raw[:len(self.raw)//2]
        self._pending(prefix)
        before = self.rows()
        with self.store.connect() as c:
            usage = R.retention_usage(c)
        maximum = usage['total_retained_bytes'] + len(self.raw) - 1
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES', maximum):
            with self.assertRaisesRegex(ContractError, 'intake_capacity_reached'):
                R.retire_not_selected(self.store, self.digest,
                    consumer_directory=self.consumer.directory,
                    evidence_sha256='b'*64, actor='Main')
        self.assertEqual(self.pending.read_bytes(), prefix)
        self.assertEqual(self.rows(), before)
        self.assertFalse(self.target.exists())

    def test_published_copy_reserves_a_full_fresh_copy_before_retry(self):
        self._unsynced_complete_copy(True)
        before = self.rows()
        inode = self.target.stat().st_ino
        with self.store.connect() as c:
            usage = R.retention_usage(c)
        maximum = usage['total_retained_bytes'] + len(self.raw) - 1
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES', maximum):
            with self.assertRaisesRegex(ContractError, 'intake_capacity_reached'):
                R.retire_not_selected(self.store, self.digest,
                    consumer_directory=self.consumer.directory,
                    evidence_sha256='b'*64, actor='Main')
        self.assertEqual(self.target.stat().st_ino, inode)
        self.assertEqual(self.target.read_bytes(), self.raw)
        self.assertEqual(self.rows(), before)
        self.assertFalse(self.pending.exists())

    def test_published_with_partial_retry_copy_recovers_after_process_exit(self):
        self._unsynced_complete_copy(True)
        original_inode = self.target.stat().st_ino
        self._crash_copy('partial')
        self.assertNotEqual(self.target.stat().st_ino, original_inode)

    def test_published_with_unknown_pending_keeps_both_and_sql(self):
        self._unsynced_complete_copy(True)
        self.pending.write_bytes(b'UNKNOWN-NOT-THE-ORIGINAL')
        self.pending.chmod(0o600)
        before = self.rows()
        target_inode = self.target.stat().st_ino
        with self.assertRaisesRegex(ContractError, 'retention_backup_hash'):
            self.store.package(self.incoming)
        self.assertEqual(self.target.stat().st_ino, target_inode)
        self.assertEqual(self.target.read_bytes(), self.raw)
        self.assertEqual(self.pending.read_bytes(), b'UNKNOWN-NOT-THE-ORIGINAL')
        self.assertEqual(self.rows(), before)

    def test_registered_recovery_is_read_without_rewriting(self):
        self.store.package(self.incoming)
        before = self.rows()
        inode = self.target.stat().st_ino
        with patch.object(R, '_write_recovery', side_effect=AssertionError('registered copy rewritten')):
            with self.store.connect() as c:
                self.assertEqual(R.read_retired_payload(self.store, c, self.digest), self.raw)
            self.assertTrue(self.store.package(self.raw)['duplicate'])
        self.assertEqual(self.target.stat().st_ino, inode)
        self.assertEqual(self.rows(), before)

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
