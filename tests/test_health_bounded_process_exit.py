"""Extract only bounded_process; no candidate fixture, FT engine or API import."""
import ast
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest


WORKER = Path(__file__).resolve().parents[1] / "runtime/worker"
spec = importlib.util.spec_from_file_location("isolated_health_process_scope", WORKER / "qf_process_scope.py")
scope_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope_module)


class ObservationError(Exception):
    pass


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Root:
    def __init__(self, code=0, stdout=b"ok", error=None):
        self.returncode = code
        self.stdout, self.stderr = io.BytesIO(stdout), io.BytesIO()
        self.error = error

    def poll(self):
        error, self.error = self.error, None
        if error is not None:
            raise error
        return self.returncode


class Scope:
    def __init__(self, proc=None, confirmed=True, close=True, launch_error=None):
        self.proc = proc or Root()
        self.confirmed, self.close_ok, self.launch_error = confirmed, close, launch_error
        self.exit_receipt = None
        self.budgets = []
        self.release = None
        self.closed = False

    def launch(self, *args, **kwargs):
        self.options = kwargs
        if self.launch_error:
            raise self.launch_error
        return self.proc

    def finish(self, timeout=2.0):
        self.budgets.append(timeout)
        if self.proc.returncode is None:
            self.proc.returncode = -9
        self.exit_receipt = dict(schema="qf_process_scope_exit_v1",
            status="CONFIRMED" if self.confirmed else "UNKNOWN",
            tree_exit_confirmed=self.confirmed, root_returncode=self.proc.returncode,
            active_processes=0 if self.confirmed else 1, query_count=1,
            close_succeeded=self.close_ok, cleanup_timeout_seconds=timeout)
        self.closed = True
        if self.release:
            self.release.set()
        return dict(self.exit_receipt)

    def close(self):
        self.closed = True


def runner(factory, clock=time):
    tree = ast.parse((WORKER / "qf_freqtrade_candidate_health.py").read_bytes())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name == "bounded_process"]
    if len(nodes) != 1:
        raise AssertionError("bounded_process extraction incomplete")
    namespace = dict(ProcessScope=factory, subprocess=subprocess, threading=threading,
                     time=clock, MAX_CHILD_OUTPUT_BYTES=256 * 1024,
                     observation=types.SimpleNamespace(ObservationError=ObservationError))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<actual-bounded-process>", "exec"), namespace)
    return namespace["bounded_process"]


class BoundedExitTests(unittest.TestCase):
    def invoke(self, scope, **options):
        return runner(lambda: scope, Clock())(["fixture.exe"], cwd="fixture", env={},
                                              timeout=options.pop("timeout", 1), **options)

    def test_confirmed_receipt_export_preserves_root_code_and_output(self):
        scope = Scope(Root(code=7))
        result = self.invoke(scope)
        self.assertEqual(result["returncode"], 7)
        self.assertEqual(result["_stdout_full"], "ok")
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertEqual(result["tree_exit_receipt"]["status"], "CONFIRMED")
        self.assertFalse(scope.options["shell"])
        self.assertEqual(scope.options["stdin"], subprocess.DEVNULL)
        self.assertLessEqual(scope.budgets[0], 2)

    def test_default_and_explicit_required_mode_reject_unknown_after_root_zero(self):
        for options in ({}, {"require_tree_exit": True}):
            scope = Scope(confirmed=False)
            with self.assertRaisesRegex(ObservationError, "health_process_tree_exit_unconfirmed") as caught:
                self.invoke(scope, **options)
            metadata = caught.exception.process_result
            self.assertEqual(metadata["returncode"], 0)
            self.assertFalse(metadata["tree_exit_confirmed"])
            self.assertEqual(metadata["tree_exit_receipt"]["status"], "UNKNOWN")
            self.assertTrue(scope.closed)

    def test_optional_diagnostic_mode_exports_unknown_not_proof(self):
        result = self.invoke(Scope(confirmed=False), require_tree_exit=False)
        self.assertEqual(result["returncode"], 0)
        self.assertFalse(result["tree_exit_confirmed"])
        self.assertEqual(result["tree_exit_receipt"]["status"], "UNKNOWN")

    def test_missing_receipt_never_succeeds(self):
        scope = Scope()
        scope.finish = lambda **kwargs: None
        with self.assertRaisesRegex(ObservationError, "health_process_tree_exit_unconfirmed"):
            self.invoke(scope)

    def test_close_failure_does_not_overwrite_query_proof_or_succeed(self):
        with self.assertRaisesRegex(ObservationError, "health_process_scope_close_failed") as caught:
            self.invoke(Scope(close=False))
        self.assertTrue(caught.exception.process_result["tree_exit_confirmed"])
        self.assertFalse(caught.exception.process_result["tree_exit_receipt"]["close_succeeded"])

    def test_timeout_keeps_timeout_and_actual_killed_root_code(self):
        scope = Scope(Root(None))
        result = self.invoke(scope, timeout=.04)
        self.assertTrue(result["timeout"])
        self.assertEqual(result["returncode"], -9)
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertLessEqual(scope.budgets[0], 2)

    def test_timeout_plus_unknown_retains_both_facts(self):
        with self.assertRaisesRegex(ObservationError, "health_process_tree_exit_unconfirmed") as caught:
            self.invoke(Scope(Root(None), confirmed=False), timeout=.02)
        self.assertTrue(caught.exception.process_result["timeout"])
        self.assertEqual(caught.exception.process_result["returncode"], -9)

    def test_original_exception_and_cancellation_survive_cleanup(self):
        for error in (OSError("synthetic-root-failure"), KeyboardInterrupt(), SystemExit(2)):
            scope = Scope(Root(error=error))
            with self.assertRaises(type(error)) as caught:
                self.invoke(scope)
            self.assertIs(caught.exception, error)
            self.assertTrue(scope.closed)
            self.assertTrue(error.process_result["tree_exit_confirmed"])

    def test_cleanup_poll_error_still_calls_scope_finish(self):
        scope = Scope()
        calls = []
        def poll():
            calls.append(True)
            if len(calls) == 2:
                raise OSError("synthetic-cleanup-poll")
            return 0
        scope.proc.poll = poll
        with self.assertRaisesRegex(OSError, "synthetic-cleanup-poll") as caught:
            self.invoke(scope)
        self.assertEqual(len(scope.budgets), 1)
        self.assertTrue(caught.exception.process_result["tree_exit_confirmed"])

    def test_launch_failure_retains_original_error_and_exit_metadata(self):
        error = OSError("synthetic-launch-failure")
        scope = Scope(launch_error=error)
        with self.assertRaises(OSError) as caught:
            self.invoke(scope)
        self.assertIs(caught.exception, error)
        self.assertTrue(scope.closed)
        self.assertIn("tree_exit_receipt", error.process_result)

    def test_primary_cancellation_is_not_replaced_by_cleanup_exception(self):
        error = KeyboardInterrupt()
        scope = Scope(Root(error=error))
        def fail_finish(**kwargs):
            raise OSError("synthetic-cleanup-failure")
        scope.finish = fail_finish
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.invoke(scope)
        self.assertIs(caught.exception, error)
        self.assertTrue(scope.closed)
        self.assertFalse(error.process_result["tree_exit_confirmed"])
        self.assertIsNone(error.process_result["tree_exit_receipt"])

    def invoke_final_join_failure(self, scope, error):
        class FinalJoinFailure:
            def __init__(self, **kwargs):
                pass

            def start(self):
                pass

            def is_alive(self):
                return False

            def join(self, timeout=None):
                if scope.exit_receipt is not None:
                    raise error

        run = runner(lambda: scope, Clock())
        run.__globals__["threading"] = types.SimpleNamespace(
            Event=threading.Event, Thread=FinalJoinFailure)
        return run(["fixture"], cwd="fixture", env={}, timeout=1)

    def test_final_join_error_keeps_original_exception_and_completed_receipt(self):
        for original in (OSError("synthetic-root-error"), KeyboardInterrupt("synthetic-root-cancel")):
            with self.subTest(original=type(original).__name__):
                scope = Scope(Root(error=original))
                with self.assertRaises(type(original)) as caught:
                    self.invoke_final_join_failure(scope, RuntimeError("synthetic-final-join"))
                self.assertIs(caught.exception, original)
                self.assertTrue(original.process_result["tree_exit_confirmed"])
                self.assertEqual(original.process_result["tree_exit_receipt"], scope.exit_receipt)
                self.assertEqual(original.process_result["returncode"], 0)

    def test_final_join_first_failure_or_cancel_has_metadata_and_cannot_succeed(self):
        for error in (RuntimeError("synthetic-final-join"), KeyboardInterrupt("synthetic-final-cancel")):
            with self.subTest(error=type(error).__name__):
                scope = Scope()
                with self.assertRaises(type(error)) as caught:
                    self.invoke_final_join_failure(scope, error)
                self.assertIs(caught.exception, error)
                self.assertTrue(error.process_result["tree_exit_confirmed"])
                self.assertEqual(error.process_result["tree_exit_receipt"], scope.exit_receipt)

    def test_fallback_scope_close_error_keeps_first_failure_and_existing_receipt(self):
        for primary in (None, KeyboardInterrupt("synthetic-first-cancel")):
            scope = Scope(Root(error=primary))
            finish = scope.finish
            finish_error = OSError("synthetic-finish-failure")
            def fail_finish(**kwargs):
                finish(**kwargs)
                raise finish_error
            def fail_close():
                raise RuntimeError("synthetic-secondary-close")
            scope.finish, scope.close = fail_finish, fail_close
            expected = primary if primary is not None else finish_error
            with self.assertRaises(type(expected)) as caught:
                self.invoke(scope)
            self.assertIs(caught.exception, expected)
            self.assertTrue(expected.process_result["tree_exit_confirmed"])
            self.assertEqual(expected.process_result["tree_exit_receipt"], scope.exit_receipt)

    def test_stream_close_failure_keeps_first_error_and_closes_other_stream(self):
        for primary in (None, OSError("synthetic-root-error"), KeyboardInterrupt()):
            for closing in (OSError("synthetic-stream-close"), KeyboardInterrupt()):
                scope = Scope(Root(error=primary))
                class CloseFailure(io.BytesIO):
                    def close(self):
                        raise closing
                stream = CloseFailure()
                scope.proc.stdout = stream
                expected = primary if primary is not None else closing
                try:
                    with self.assertRaises(type(expected)) as caught:
                        self.invoke(scope)
                    self.assertIs(caught.exception, expected)
                    self.assertTrue(expected.process_result["tree_exit_confirmed"])
                    self.assertTrue(scope.proc.stderr.closed)
                finally:
                    io.BytesIO.close(stream)

    def test_final_thread_state_failure_reaches_metadata_assembly(self):
        scope = Scope()
        error = RuntimeError("synthetic-final-state-query")
        class StateFailure:
            def __init__(self, **kwargs):
                pass

            def start(self):
                pass

            def join(self, timeout=None):
                pass

            def is_alive(self):
                if scope.exit_receipt is not None:
                    raise error
                return False
        run = runner(lambda: scope, Clock())
        run.__globals__["threading"] = types.SimpleNamespace(
            Event=threading.Event, Thread=StateFailure)
        with self.assertRaises(RuntimeError) as caught:
            run(["fixture"], cwd="fixture", env={}, timeout=1)
        self.assertIs(caught.exception, error)
        self.assertTrue(error.process_result["tree_exit_confirmed"])
        self.assertFalse(scope.proc.stdout.closed)
        scope.proc.stdout.close()
        scope.proc.stderr.close()

    def test_output_overflow_keeps_original_guard_and_safe_receipt(self):
        scope = Scope(Root(stdout=b"x" * (256 * 1024 + 1)))
        with self.assertRaisesRegex(ObservationError, "child_output_bound") as caught:
            self.invoke(scope)
        self.assertTrue(caught.exception.process_result["tree_exit_confirmed"])
        self.assertNotIn("_stdout_full", caught.exception.process_result)

    def test_pipe_read_failure_keeps_capture_failure(self):
        class Broken(io.BytesIO):
            def read(self, *args):
                raise OSError("synthetic-private-output")
        scope = Scope()
        scope.proc.stdout = Broken()
        with self.assertRaisesRegex(ObservationError, "child_output_capture_failed") as caught:
            self.invoke(scope)
        self.assertNotIn("synthetic-private-output", str(caught.exception))
        self.assertTrue(caught.exception.process_result["tree_exit_confirmed"])

    def test_root_first_descendant_pipe_guard_survives_tree_cleanup(self):
        released = threading.Event()
        class HeldPipe(io.BytesIO):
            def read(self, *args):
                released.wait(3)
                return b""
        scope = Scope()
        scope.proc.stdout, scope.release = HeldPipe(), released
        try:
            with self.assertRaisesRegex(ObservationError, "health_descendant_or_pipe_unconfirmed") as caught:
                self.invoke(scope)
            self.assertTrue(caught.exception.process_result["tree_exit_confirmed"])
        finally:
            released.set()

    def test_non_boolean_require_flag_is_rejected_before_launch(self):
        scope = Scope()
        for value in (0, 1, None, "false"):
            with self.assertRaises(ValueError):
                self.invoke(scope, require_tree_exit=value)
        self.assertEqual(scope.budgets, [])

    @unittest.skipUnless(os.name == "posix", "actual POSIX subprocess only")
    def test_actual_posix_success_exports_group_zero_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            result = runner(scope_module.ProcessScope)(
                [sys.executable, "-I", "-c", "print('fixture')"],
                cwd=directory, env=None, timeout=2, require_tree_exit=True)
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["_stdout_full"].strip(), "fixture")
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertEqual(result["tree_exit_receipt"]["active_processes"], 0)

    @unittest.skipUnless(os.name == "posix", "actual POSIX subprocess only")
    def test_actual_timeout_does_not_extend_engine_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            started = time.monotonic()
            result = runner(scope_module.ProcessScope)(
                [sys.executable, "-I", "-c", "import time; time.sleep(10)"],
                cwd=directory, env=None, timeout=.05)
        self.assertTrue(result["timeout"])
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertLess(time.monotonic() - started, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
