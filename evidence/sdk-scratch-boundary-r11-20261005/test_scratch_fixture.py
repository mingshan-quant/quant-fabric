"""Pinned SDK maintenance branch, synthetic home, no SDK/provider/kill."""
import contextlib
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from isolation_boundary import Boundary, BoundaryViolation, SYSTEM_PROBES
from qualify_isolated_import import prepare_empty_scratch_fixture, verify_empty_scratch_fixture


def native_branch(home, prune):
    # The two actual SDK functions execute unchanged; their external directory
    # policy is a synthetic no-op and prune is an explicit test-only sentinel.
    scope = {'Path': Path, 'sys': sys, 'contextlib': contextlib,
             '_SCRATCH_PRUNE_STAMP': '.last_prune', '_SCRATCH_PRUNE_INTERVAL_SECONDS': 3600,
             '_scratch_pruned_once': False, 'get_hermes_home': lambda: home,
             'apply_secure_dir_policy': lambda *a, **k: None, 'prune_scratch_dir': prune}
    source = Path(__file__).with_name('fixture-native-scratch-branch.py')
    exec(compile(source.read_bytes(), str(source), 'exec'), scope)
    return scope


class ScratchFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'new-home'; self.home.mkdir(mode=0o700)

    def test_exact_sdk_branch_uses_new_empty_fixture_without_prune(self):
        fixture = prepare_empty_scratch_fixture(self.home)
        calls = []
        scope = native_branch(self.home, lambda path: calls.append(path))
        self.assertEqual(scope['get_scratch_dir'](), self.home / 'cache' / 'scratch')
        self.assertTrue(scope['_scratch_pruned_once'])
        self.assertEqual(calls, [])
        verify_empty_scratch_fixture(self.home, fixture)
        self.assertFalse(fixture['cold_prune_executed'])
        self.assertFalse(fixture['historical_recovery_qualified'])

    def test_unseeded_or_expired_native_branch_still_attempts_prune(self):
        # A denial swallowed by the SDK must remain latched in the boundary.
        for expired in (False, True):
            home = self.home / ('expired' if expired else 'cold'); home.mkdir(mode=0o700)
            if expired:
                fixture = prepare_empty_scratch_fixture(home)
                stamp = Path(fixture['stamp_path']); then = time.time() - 3601
                os.utime(stamp, (then, then))
            boundary = Boundary(home, ())
            calls = []
            def synthetic_prune(path):
                calls.append(path)
                boundary.audit('open', ('/proc/' + str(os.getpid()) + '/stat', 'r', 0))
            scope = native_branch(home, synthetic_prune)
            scope['get_scratch_dir']()
            self.assertEqual(calls, [home / 'cache' / 'scratch'])
            self.assertEqual(boundary.denied, ['file_read_outside_bound_roots'])

    def test_stamp_drift_future_and_expiry_reject(self):
        fixture = prepare_empty_scratch_fixture(self.home)
        for delta in (3601, -3601):
            stamp = Path(fixture['stamp_path']); value = time.time() + delta
            os.utime(stamp, (value, value))
            changed = dict(fixture, stamp_mtime_ns=stamp.stat().st_mtime_ns,
                           stamp_ctime_ns=stamp.stat().st_ctime_ns)
            with self.assertRaisesRegex(ValueError, 'stamp_age'):
                verify_empty_scratch_fixture(self.home, changed)
        with self.assertRaisesRegex(ValueError, 'stamp_drift'):
            verify_empty_scratch_fixture(self.home, fixture)

    def test_existing_history_is_never_relabelled_as_empty(self):
        (self.home / 'cache').mkdir(mode=0o700)
        (self.home / 'cache' / 'scratch').mkdir(mode=0o700)
        old = self.home / 'cache' / 'scratch' / 'history'; old.write_bytes(b'synthetic history')
        with self.assertRaises(FileExistsError): prepare_empty_scratch_fixture(self.home)
        self.assertEqual(old.read_bytes(), b'synthetic history')

    def test_history_symlink_and_nonprivate_directory_hold(self):
        fixture = prepare_empty_scratch_fixture(self.home)
        scratch = Path(fixture['path']); history = scratch / 'history'; history.write_bytes(b'old')
        with self.assertRaisesRegex(ValueError, 'not_empty'):
            verify_empty_scratch_fixture(self.home, fixture)
        history.unlink(); stamp = Path(fixture['stamp_path']); stamp.unlink()
        stamp.symlink_to(self.home / 'missing')
        with self.assertRaisesRegex(ValueError, 'stamp_drift'):
            verify_empty_scratch_fixture(self.home, fixture)
        scratch.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'fixture_directory'):
            verify_empty_scratch_fixture(self.home, fixture)

    def test_no_pid_or_production_scratch_permission_added(self):
        boundary = Boundary(self.home, ())
        self.assertEqual(SYSTEM_PROBES, ('/proc/1/cgroup', '/proc/stat', '/proc/self/mountinfo'))
        for path in ('/proc/' + str(os.getpid()) + '/stat', '/proc/1/stat',
                     '/proc/self/stat', '/proc/' + str(os.getppid()) + '/stat',
                     '/opt/quant-fabric/09_configs/hermes/cache/scratch/.last_prune'):
            with self.assertRaises(BoundaryViolation): boundary.audit('open', (path, 'r', 0))
        for event, arguments in (('os.kill', (os.getpid(), 0)), ('os.killpg', (1, 0)),
                                 ('socket.connect', (None, ('127.0.0.1', 1)))):
            with self.assertRaises(BoundaryViolation): boundary.audit(event, arguments)
        self.assertEqual(len(boundary.denied), 8)


if __name__ == '__main__': unittest.main()
