"""Recheck the repaired source without rewriting the original review evidence."""
import fcntl
import os
import stat
import subprocess
import unittest

import test_deployer as prior

SUBJECT_SHA = 'e45fbef7b306a8bcf174bed829ed0acd924d8046a81668fd78b43e87f2a4e759'
prior.SUBJECT_SHA = SUBJECT_SHA


class RevisedDeployerTests(prior.DeployerTests):
    def test_preswitch_foreign_CAS_preserves_foreign_bytes(self):
        original = self.m.host_identity
        count = 0
        def inject():
            nonlocal count
            result = original()
            count += 1
            # New main checks identity once before acquiring the operator lock.
            if count == 3:
                self.m.LIVE.write_bytes(prior.FOREIGN)
            return result
        self.m.host_identity = inject
        with self.assertRaisesRegex(ValueError, 'pre_switch_CAS'):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), prior.FOREIGN)
        self.assertEqual(self.receipt()['status'], 'ABORTED_BEFORE_SWITCH')
        self.assertEqual(self.runtime.restarts, 0)

    def test_foreign_change_after_restore_CAS_must_not_be_overwritten(self):
        self.runtime.fail_health = True
        original = self.m.install
        def inject(path, raw, info, expected_sha256=None):
            if path == self.m.LIVE and raw == prior.OLD:
                self.m.LIVE.write_bytes(prior.FOREIGN)
            return original(path, raw, info, expected_sha256=expected_sha256)
        self.m.install = inject
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), prior.FOREIGN)
        self.assertEqual(self.receipt()['status'], 'ROLLBACK_INCOMPLETE')

    def test_deployment_lock_contention_refuses_second_operator(self):
        with self.m.deployment_lock():
            with self.assertRaises(BlockingIOError):
                self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), prior.OLD)
        self.assertEqual(self.runtime.restarts, 0)
        self.assertFalse(list(self.m.D.glob('api-backoff-transition-*')))
        self.assert_unchanged_authorities()

    def test_lock_mode_stable_inode_and_release(self):
        lock = self.m.LIVE.parent / '.api-deployment.lock'
        with self.m.deployment_lock():
            before = lock.stat()
            self.assertEqual(stat.S_IMODE(before.st_mode), 0o600)
        with self.m.deployment_lock():
            after = lock.stat()
            self.assertEqual((before.st_dev, before.st_ino), (after.st_dev, after.st_ino))
        self.assertTrue(lock.exists())

    def test_lock_is_held_during_forward_and_restore_restart(self):
        original = self.runtime.run
        seen = []
        def run(args, **kwargs):
            if args[1] == 'restart':
                with (self.m.LIVE.parent / '.api-deployment.lock').open('rb') as handle:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen.append('held')
            return original(args, **kwargs)
        self.runtime.run = run
        self.m.subprocess.run = run
        self.runtime.fail_health = True
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(seen, ['held', 'held'])
        self.assert_functional_restore()

    def test_failed_inactive_unit_does_not_prevent_restore_attempt(self):
        original = self.runtime.run
        self.runtime.fail_restart = True
        def run(args, **kwargs):
            try:
                result = original(args, **kwargs)
                if args[1] == 'restart':
                    for unit in self.m.UNITS:
                        self.runtime.units[unit]['ActiveState'] = 'active'
                return result
            except subprocess.CalledProcessError:
                first = self.m.UNITS[0]
                self.runtime.units[first].update(MainPID='0', ActiveState='failed')
                raise
        self.m.subprocess.run = run
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke()
        self.assertEqual(self.runtime.restarts, 2)
        self.assert_functional_restore()

    def test_one_unchanged_restore_PID_is_rejected(self):
        original = self.runtime.run
        self.runtime.fail_health = True
        def run(args, **kwargs):
            before = {u: v['MainPID'] for u, v in self.runtime.units.items()}
            result = original(args, **kwargs)
            if args[1] == 'restart' and self.runtime.restarts == 2:
                first = self.m.UNITS[0]
                self.runtime.units[first]['MainPID'] = before[first]
            return result
        self.m.subprocess.run = run
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.receipt()['status'], 'ROLLBACK_INCOMPLETE')
        self.assertEqual(self.m.LIVE.read_bytes(), prior.OLD)
        self.assert_unchanged_authorities()


if __name__ == '__main__':
    unittest.main(verbosity=2)
