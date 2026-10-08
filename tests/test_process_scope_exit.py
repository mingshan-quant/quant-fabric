"""Scoped exit ABI/doubles and POSIX checks; no Windows-native claim.

Run this file only. No global os/subprocess/time monkeypatches or API imports.
"""
import ctypes
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "runtime/worker/qf_process_scope.py"
spec = importlib.util.spec_from_file_location("isolated_process_scope_exit", SOURCE)
scope_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope_module)


class Clock:
    def __init__(self):
        self.value = 0.0

    def monotonic(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class Root:
    pid = 424242
    _handle = 11

    def __init__(self, code=0):
        self.returncode = code
        self.killed = False

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class Job:
    def __init__(self, counts=(0,), terminate=True, query=True, close=True, assign=True):
        self.counts = list(counts)
        self.terminate, self.query, self.close, self.assign = terminate, query, close, assign
        self.calls = []

    def TerminateJobObject(self, handle, code):
        self.calls.append("terminate")
        return self.terminate

    def QueryInformationJobObject(self, handle, kind, buffer, size, length):
        self.calls.append("query")
        assert kind == 1 and size == 48 and handle == 37
        if not self.query:
            return 0
        info = ctypes.cast(buffer, ctypes.POINTER(scope_module._JobAccountingInfo)).contents
        info.ActiveProcesses = self.counts.pop(0) if len(self.counts) > 1 else self.counts[0]
        return 1

    def CloseHandle(self, handle):
        self.calls.append("close")
        return self.close

    def AssignProcessToJobObject(self, handle, proc):
        self.calls.append("assign")
        return self.assign


class ScopeExitTests(unittest.TestCase):
    def job_scope(self, root=None, **options):
        # Bypass Windows DLL creation only; execute actual stop/query/finish/close.
        scope = scope_module.ProcessScope.__new__(scope_module.ProcessScope)
        scope.job, scope.proc, scope.kernel = 37, root or Root(), Job(**options)
        scope.platform, scope.containment_established = "windows_job", True
        scope.exit_receipt = scope.close_succeeded = scope.close_error = None
        scope._closed = False
        clock = Clock()
        patch = mock.patch.object(scope_module, "time", clock)
        patch.start()
        self.addCleanup(patch.stop)
        return scope, clock

    def test_windows_accounting_abi_has_exact_width_and_active_offset(self):
        self.assertEqual(ctypes.sizeof(scope_module._JobAccountingInfo), 48)
        self.assertEqual(scope_module._JobAccountingInfo.ActiveProcesses.offset, 40)

    def test_query_zero_precedes_close_and_receipt_survives_close(self):
        scope, _ = self.job_scope()
        receipt = scope.finish()
        self.assertEqual(scope.kernel.calls, ["terminate", "query", "close"])
        self.assertEqual(receipt["status"], "CONFIRMED")
        self.assertTrue(receipt["tree_exit_confirmed"])
        self.assertEqual(receipt["active_processes"], 0)
        self.assertEqual(receipt["root_returncode"], 0)
        self.assertIsNone(scope.job)
        receipt["status"] = "tampered-copy"
        scope.close()
        self.assertEqual(scope.finish()["status"], "CONFIRMED")
        self.assertEqual(scope.kernel.calls.count("query"), 1)

    def test_root_exits_before_child_queries_until_zero(self):
        scope, clock = self.job_scope(counts=(1, 1, 0))
        receipt = scope.finish(timeout=.1)
        self.assertEqual(receipt["query_count"], 3)
        self.assertTrue(receipt["tree_exit_confirmed"])
        self.assertAlmostEqual(clock.value, .04)

    def test_active_child_timeout_is_unknown_even_after_close(self):
        scope, clock = self.job_scope(counts=(1,))
        receipt = scope.finish(timeout=.04)
        self.assertEqual(receipt["status"], "UNKNOWN")
        self.assertFalse(receipt["tree_exit_confirmed"])
        self.assertTrue(receipt["cleanup_timed_out"])
        self.assertTrue(receipt["close_succeeded"])
        self.assertLessEqual(clock.value, .04)

    def test_query_failure_not_zero_or_close_proof(self):
        scope, _ = self.job_scope(query=False)
        receipt = scope.finish()
        self.assertEqual(receipt["query_error"], "scope_exit_query_failed")
        self.assertIsNone(receipt["active_processes"])
        self.assertFalse(receipt["tree_exit_confirmed"])
        self.assertTrue(receipt["close_succeeded"])

    def test_terminate_failure_remains_unknown_even_when_query_zero(self):
        scope, _ = self.job_scope(terminate=False)
        receipt = scope.finish()
        self.assertEqual(receipt["termination_error"], "scope_termination_failed")
        self.assertEqual(receipt["active_processes"], 0)
        self.assertFalse(receipt["tree_exit_confirmed"])

    def test_close_failure_is_separate_from_preclose_zero_proof(self):
        scope, _ = self.job_scope(close=False)
        receipt = scope.finish()
        self.assertTrue(receipt["tree_exit_confirmed"])
        self.assertFalse(receipt["close_succeeded"])
        self.assertEqual(receipt["close_error"], "scope_close_failed")

    def test_close_alone_never_proves_exit(self):
        scope, _ = self.job_scope()
        scope.close()
        self.assertIsNone(scope.exit_receipt)
        self.assertFalse(scope.finish()["tree_exit_confirmed"])
        self.assertNotIn("query", scope.kernel.calls)

    def test_closed_windows_scope_rejects_before_popen_even_when_close_failed(self):
        for close_ok in (True, False):
            with self.subTest(close_ok=close_ok):
                scope, _ = self.job_scope(close=close_ok)
                scope.proc, scope.containment_established = None, False
                scope.close()
                popen = mock.Mock(return_value=Root(None))
                with mock.patch.object(scope_module, "os", types.SimpleNamespace(name="nt")), \
                        mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=popen)), \
                        mock.patch.object(scope, "_resume_primary_thread") as resume:
                    with self.assertRaisesRegex(RuntimeError, "process_scope_not_reusable"):
                        scope.launch(["fixture.exe"])
                popen.assert_not_called()
                resume.assert_not_called()
                self.assertFalse(scope.containment_established)
                self.assertNotIn("assign", scope.kernel.calls)

    def test_closed_posix_scope_rejects_before_popen(self):
        scope, _ = self.job_scope()
        scope.platform, scope.job, scope.proc = "posix_process_group", None, None
        scope.close()
        popen = mock.Mock()
        with mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=popen)):
            with self.assertRaisesRegex(RuntimeError, "process_scope_not_reusable"):
                scope.launch(["fixture"])
        popen.assert_not_called()

    def test_missing_windows_job_rejects_before_popen(self):
        scope, _ = self.job_scope()
        scope.job, scope.proc, scope.containment_established = None, None, False
        popen = mock.Mock()
        with mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=popen)):
            with self.assertRaisesRegex(RuntimeError, "job_handle_unavailable"):
                scope.launch(["fixture.exe"])
        popen.assert_not_called()
        self.assertFalse(scope.containment_established)

    def test_zero_without_root_exit_cannot_confirm(self):
        scope, _ = self.job_scope(root=Root(None))
        receipt = scope.finish(timeout=.02)
        self.assertFalse(receipt["root_exit_confirmed"])
        self.assertFalse(receipt["tree_exit_confirmed"])

    def test_cleanup_bound_rejects_invalid_and_nonfinite_values(self):
        for value in (-1, 3.1, float("nan"), float("inf"), True, "2"):
            scope, _ = self.job_scope()
            with self.assertRaises(ValueError):
                scope.finish(value)
            self.assertEqual(scope.kernel.calls, [])

    def test_cancellation_during_query_closes_and_preserves_unknown_receipt(self):
        scope, _ = self.job_scope()
        with mock.patch.object(scope, "_active_processes", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                scope.finish()
        self.assertFalse(scope.exit_receipt["tree_exit_confirmed"])
        self.assertTrue(scope.exit_receipt["close_succeeded"])

    def test_job_is_assigned_before_resume(self):
        scope, _ = self.job_scope()
        scope.proc, scope.containment_established = None, False
        root = Root(None)
        def popen(argv, **kwargs):
            self.assertEqual(kwargs["creationflags"] & 4, 4)
            return root
        with mock.patch.object(scope_module, "os", types.SimpleNamespace(name="nt")), \
                mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=popen)), \
                mock.patch.object(scope, "_resume_primary_thread", side_effect=lambda: scope.kernel.calls.append("resume")):
            scope.launch(["fixture.exe"])
        self.assertEqual(scope.kernel.calls, ["assign", "resume"])
        self.assertTrue(scope.containment_established)

    def test_assignment_failure_kills_suspended_root_without_resume(self):
        scope, _ = self.job_scope(assign=False)
        scope.proc, scope.containment_established = None, False
        root = Root(None)
        with mock.patch.object(scope_module, "os", types.SimpleNamespace(name="nt")), \
                mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=lambda *a, **k: root)), \
                mock.patch.object(scope, "_resume_primary_thread") as resume:
            with self.assertRaisesRegex(OSError, "job_assignment_failed"):
                scope.launch(["fixture.exe"])
        resume.assert_not_called()
        self.assertTrue(root.killed)
        self.assertFalse(scope.exit_receipt["tree_exit_confirmed"])

    def test_resume_failure_keeps_error_and_cleans_assigned_job(self):
        scope, _ = self.job_scope()
        scope.proc, scope.containment_established = None, False
        root = Root(None)
        error = OSError("primary_thread_resume_unconfirmed")
        with mock.patch.object(scope_module, "os", types.SimpleNamespace(name="nt")), \
                mock.patch.object(scope_module, "subprocess", types.SimpleNamespace(Popen=lambda *a, **k: root)), \
                mock.patch.object(scope, "_resume_primary_thread", side_effect=error):
            with self.assertRaises(OSError) as caught:
                scope.launch(["fixture.exe"])
        self.assertIs(caught.exception, error)
        self.assertEqual(scope.kernel.calls, ["assign", "terminate", "query", "close"])
        self.assertTrue(root.killed)
        self.assertTrue(scope.exit_receipt["tree_exit_confirmed"])

    def test_close_interruption_still_retains_preclose_receipt(self):
        scope, _ = self.job_scope()
        with mock.patch.object(scope, "close", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                scope.finish()
        self.assertTrue(scope.exit_receipt["tree_exit_confirmed"])
        self.assertIsNone(scope.exit_receipt["close_succeeded"])

    def test_posix_absent_group_confirms_but_permission_error_does_not(self):
        for error, expected in ((ProcessLookupError(), True), (PermissionError(), False)):
            scope, _ = self.job_scope()
            scope.platform, scope.job = "posix_process_group", None
            def killpg(pid, sig):
                if sig == 0:
                    raise error
            with mock.patch.object(scope_module, "os", types.SimpleNamespace(killpg=killpg)):
                receipt = scope.finish(timeout=.04)
            self.assertEqual(receipt["tree_exit_confirmed"], expected)

    def test_posix_existing_group_cannot_be_proved_by_root_exit(self):
        scope, _ = self.job_scope()
        scope.platform, scope.job = "posix_process_group", None
        with mock.patch.object(scope_module, "os", types.SimpleNamespace(killpg=lambda *args: None)):
            receipt = scope.finish(timeout=.04)
        self.assertFalse(receipt["tree_exit_confirmed"])
        self.assertIsNone(receipt["active_processes"])
        self.assertTrue(receipt["cleanup_timed_out"])

    @unittest.skipUnless(os.name == "posix", "actual POSIX group check only")
    def test_actual_posix_root_is_reaped_and_group_disappears(self):
        with tempfile.TemporaryDirectory() as directory:
            scope = scope_module.ProcessScope()
            try:
                proc = scope.launch([sys.executable, "-I", "-c", "pass"], cwd=directory,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
                proc.wait(timeout=3)
                receipt = scope.finish()
                self.assertEqual(receipt["root_returncode"], 0)
                self.assertTrue(receipt["tree_exit_confirmed"], receipt)
            finally:
                scope.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
