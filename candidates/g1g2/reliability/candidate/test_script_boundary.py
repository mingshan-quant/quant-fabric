"""Execute both scripts only with relocated fixtures and an in-memory gate."""

import ast
import builtins
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import datetime
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import r70_complete_tail as helper


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / "fresh-source/09_configs/hermes/scripts/dual_machine_flow.py"
SOURCE_SHA256 = "3553be4e739582523482e92d89c457f1604bd57564a27dd1958435d70f8eae4d"
MEASUREMENTS = {}


def row(data):
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


class FrozenDateTime(datetime.datetime):
    @classmethod
    def utcnow(cls):
        return cls(2026, 9, 26, 18, 0, 0)


class ScriptBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {"original": SOURCE.read_bytes(),
                       "candidate": (HERE / "dual_machine_flow.py").read_bytes()}
        if hashlib.sha256(cls.sources["original"]).hexdigest() != SOURCE_SHA256:
            raise AssertionError("fresh source differs from the bound preimage")
        if Path(helper.__file__).resolve() != HERE / "r70_complete_tail.py":
            raise AssertionError("tests must exercise the candidate helper copy")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="boundary-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ledgers = self.root / "14_ledgers"
        self.inbox = self.root / "inbox"
        self.ledgers.mkdir()
        self.inbox.mkdir()
        self.out = self.root / "dual_machine_flow.txt"
        self.normal_inputs()
        self.out.write_text("STALE_FROM_PREVIOUS_RUN")
        self.out.chmod(0o640)

    def normal_inputs(self):
        self.write("heartbeats.jsonl", row({
            "timestamp": "2026-09-26T18:00:00", "worker_version": "fixture",
            "runtime_pid": 70, "process_started_at": "2026-09-26T17:00:00",
            "current_task": "task-short", "current_claim_id": "claim-short",
        }))
        self.write("tasks.jsonl", row({"timestamp": "2026-09-26T18:00:00",
                                      "task_id": "task-short", "task_type": "fixture",
                                      "status": "completed"}))
        self.write("results.jsonl", row({"timestamp": "2026-09-26T18:00:00",
                                        "node_id": "fixture-node", "task_id": "task-short",
                                        "status_ok": True}))
        (self.inbox / "fixture.json").write_bytes(row({"node_id": "fixture-node",
                                                     "task_type": "fixture"}))

    def write(self, name, content):
        (self.ledgers / name).write_bytes(content)

    def run_script(self, kind="candidate", *, gate_result=False, gate_error=None,
                   fail_import=None, as_main=True, file_open=builtins.open,
                   print_hook=builtins.print, gate_callback=None):
        output_path = str(self.out)

        class IsolatedOutput:
            def __fspath__(self):
                return output_path

            def __str__(self):
                return "/tmp/dual_machine_flow.txt"

        mappings = {
            "/tmp/dual_machine_flow.txt": str(self.out),
            "/opt/quant-fabric/14_ledgers": str(self.ledgers),
            "/opt/quant-fabric/03_evidence/inbox/*.json": str(self.inbox / "*.json"),
            "/opt/quant-fabric/10_scripts": str(self.root / "fake_scripts"),
        }
        replacements = {key: 0 for key in mappings}

        class Relocate(ast.NodeTransformer):
            def visit_Constant(self, node):
                if isinstance(node.value, str) and node.value in mappings:
                    replacements[node.value] += 1
                    if node.value == "/tmp/dual_machine_flow.txt":
                        return ast.copy_location(ast.Name(id="_fixture_output", ctx=ast.Load()), node)
                    return ast.copy_location(ast.Constant(mappings[node.value]), node)
                return node

        tree = Relocate().visit(ast.parse(self.sources[kind]))
        ast.fix_missing_locations(tree)
        self.assertEqual(set(replacements.values()), {1})
        gate_calls, imports = [], []

        def gate(*args):
            gate_calls.append(args)
            if gate_error is not None:
                raise gate_error
            if gate_callback is not None:
                return gate_callback(*args)
            return gate_result

        fake_gate = types.ModuleType("owner_attention_gate")
        fake_gate.should_deliver = gate

        def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            imports.append(name)
            if name == fail_import:
                raise ImportError("INJECTED_DEPENDENCY_FAILURE")
            if name == "owner_attention_gate":
                return fake_gate
            if name == "r70_complete_tail":
                return helper
            if level or name not in {"datetime", "glob", "json", "os", "secrets", "stat", "sys"}:
                raise AssertionError("script import outside isolated allowlist: " + name)
            return builtins.__import__(name, globals, locals, fromlist, level)

        namespace = {"__name__": "__main__" if as_main else "isolated_candidate",
                     "_fixture_output": IsolatedOutput(),
                     "__builtins__": dict(vars(builtins), __import__=safe_import,
                                          open=file_open, print=print_hook)}
        stdout, stderr = io.StringIO(), io.StringIO()
        exit_code = 0
        with ExitStack() as stack:
            stack.enter_context(redirect_stdout(stdout))
            stack.enter_context(redirect_stderr(stderr))
            stack.enter_context(patch.object(sys, "path", list(sys.path)))
            stack.enter_context(patch.object(datetime, "datetime", FrozenDateTime))
            try:
                exec(compile(tree, str(SOURCE if kind == "original" else HERE / "dual_machine_flow.py"),
                             "exec"), namespace)
            except SystemExit as error:
                exit_code = error.code
        return types.SimpleNamespace(code=exit_code, stdout=stdout.getvalue(),
                                     stderr=stderr.getvalue(), calls=gate_calls, imports=imports)

    def assert_failed(self, result, stage, reason, *, calls=0, exit_code=1):
        self.assertEqual(result.code, exit_code)
        self.assertEqual(result.stdout, "")
        self.assertIn("DUAL_MACHINE_FLOW_FAILED", result.stderr)
        self.assertIn("stage=" + stage, result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertIn("out_state=ABSENT", result.stderr)
        self.assertEqual(len(result.calls), calls)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.root.glob(".dual_machine_flow.txt.*")), [])

    def test_bound_source_and_helper_unchanged(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), SOURCE_SHA256)
        self.assertEqual((HERE / "r70_complete_tail.py").read_bytes(),
                         (HERE.parent / "r70_complete_tail.py").read_bytes())

    def test_candidate_import_has_no_report_or_gate_side_effect(self):
        result = self.run_script(as_main=False)
        self.assertEqual(result.code, 0)
        self.assertEqual(result.stdout + result.stderr, "")
        self.assertEqual(result.calls, [])
        self.assertNotIn("owner_attention_gate", result.imports)
        self.assertNotIn("r70_complete_tail", result.imports)
        self.assertEqual(self.out.read_text(), "STALE_FROM_PREVIOUS_RUN")

    def test_gate_false_preserves_original_silence_and_normal_report(self):
        original = self.run_script("original")
        original_report = self.out.read_bytes()
        self.out.write_text("STALE_FROM_PREVIOUS_RUN")
        candidate = self.run_script()
        self.assertEqual((candidate.code, candidate.stdout, candidate.stderr), (0, "", ""))
        self.assertEqual(candidate.calls, original.calls)
        self.assertEqual(len(candidate.calls), 1)
        self.assertEqual(self.out.read_bytes(), original_report)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o640)
        MEASUREMENTS["normal_gate_false"] = {
            "report_byte_equal_to_original": True, "gate_calls": len(candidate.calls),
            "stdout_bytes": len(candidate.stdout), "stderr_bytes": len(candidate.stderr),
        }

    def test_gate_true_preserves_single_original_message_and_identity(self):
        original = self.run_script("original", gate_result=True)
        candidate = self.run_script(gate_result=True)
        self.assertEqual(candidate.code, 0)
        self.assertEqual(candidate.stderr, "")
        self.assertEqual(candidate.stdout, original.stdout)
        self.assertEqual(candidate.calls, original.calls)
        self.assertEqual(len(candidate.calls), 1)
        self.assertEqual(candidate.calls[0][0], "dual-machine-flow")
        self.assertEqual(candidate.calls[0][2], "dual_machine_flow")
        self.assertEqual(candidate.stdout, candidate.calls[0][1] + "\n")

    def test_exact_original_long_record_defect_and_integrated_repair(self):
        records = [row({"blob": "x" * 1_800_000, "task_id": "LONG" + str(i),
                        "node_id": "node-end", "status_ok": True}) for i in range(3)]
        self.write("results.jsonl", b"".join(records))
        original = self.run_script("original")
        self.assertEqual(original.code, 0)
        self.assertNotIn("LONG", self.out.read_text())
        observed = {}
        real_tail = helper.tail

        def checked_tail(path, n):
            self.assertFalse(self.out.exists(), "old OUT must be removed before any tail")
            lines = real_tail(path, n)
            observed[Path(path).name] = (n, [line.encode() for line in lines])
            return lines

        with patch.object(helper, "tail", checked_tail):
            candidate = self.run_script()
        self.assertEqual(candidate.code, 0)
        self.assertEqual(candidate.stderr, "")
        self.assertEqual(observed["results.jsonl"], (3, records))
        self.assertEqual(observed["heartbeats.jsonl"][0], 3)
        self.assertEqual(observed["tasks.jsonl"][0], 20)
        report = self.out.read_text()
        for i in range(3):
            self.assertIn("LONG" + str(i), report)
        self.assertEqual(report.count("| ok: True"), 3)
        self.assertLess(len(report), 5000)
        MEASUREMENTS["long_record_boundary"] = {
            "record_bytes": [len(record) for record in records],
            "original_exit": original.code, "original_visible_result_records": 0,
            "candidate_exit": candidate.code, "candidate_visible_result_records": 3,
            "candidate_full_tail_byte_exact": True,
            "record_sha256": [hashlib.sha256(record).hexdigest() for record in records],
        }

    def test_display_limit_is_applied_after_full_fact_parsing(self):
        full_id = "\u4e2d\u6587" * 50 + "FACT_AT_END"
        self.write("results.jsonl", row({"task_id": full_id, "status_ok": "FACT_PARSED"}))
        seen = []
        original_preview = helper.display_preview

        def preview(value, limit):
            seen.append((value, limit))
            return original_preview(value, limit)

        with patch.object(helper, "display_preview", preview):
            result = self.run_script()
        self.assertEqual(result.code, 0)
        self.assertIn((full_id, 40), seen)
        self.assertIn("DISPLAY_TRUNCATED original_chars=", self.out.read_text())
        self.assertIn("| ok: FACT_PARSED", self.out.read_text())
        self.assertNotIn("FACT_AT_END", self.out.read_text())
        self.assertEqual(json.loads(helper.tail(self.ledgers / "results.jsonl", 3)[0])["task_id"], full_id)

    def test_tail_failure_matrix_invalidates_old_output_and_never_calls_gate(self):
        cases = [
            ("heartbeats.jsonl", b'{broken}\n', "MALFORMED_RECORD"),
            ("tasks.jsonl", b'{broken}\n', "MALFORMED_RECORD"),
            ("results.jsonl", b'{broken}\n', "MALFORMED_RECORD"),
            ("results.jsonl", b'{"pending":true}', "PARTIAL_APPEND"),
            ("results.jsonl", b'{"text":"\xff"}\n', "INVALID_UTF8"),
            ("results.jsonl", None, "IO_ERROR"),
            ("results.jsonl", row({"blob": "x" * helper.DEFAULT_MAX_BYTES}), "RESOURCE_CAP"),
        ]
        for filename, content, code in cases:
            with self.subTest(file=filename, code=code):
                self.normal_inputs()
                self.out.write_text("STALE_FROM_PREVIOUS_RUN")
                if content is None:
                    (self.ledgers / filename).unlink()
                else:
                    self.write(filename, content)
                result = self.run_script()
                self.assert_failed(result, "tail:" + filename, "code=" + code)
                self.assertNotIn("owner_attention_gate", result.imports)
                self.assertNotIn("- RAW", result.stderr)
                if code == "RESOURCE_CAP":
                    self.assertIn("requested=3 scanned_bytes=8388608", result.stderr)

    def test_render_type_failure_is_explicit_not_raw_record_fallback(self):
        self.write("tasks.jsonl", row({"timestamp": 70, "task_id": "DO_NOT_ECHO"}))
        result = self.run_script()
        self.assert_failed(result, "parse_render:tasks.jsonl", "TypeError")
        self.assertNotIn("DO_NOT_ECHO", result.stderr)

    def test_helper_import_failure_does_not_leave_old_output(self):
        result = self.run_script(fail_import="r70_complete_tail")
        self.assert_failed(result, "helper_import", "ImportError")

    def test_gate_import_failure_does_not_publish_output(self):
        result = self.run_script(fail_import="owner_attention_gate")
        self.assert_failed(result, "owner_gate_import", "ImportError")

    def test_gate_exception_removes_published_report_without_retry_or_fallback(self):
        result = self.run_script(gate_error=RuntimeError("DO_NOT_ECHO"))
        self.assert_failed(result, "owner_gate", "RuntimeError", calls=1)
        self.assertNotIn("DO_NOT_ECHO", result.stderr)

    def test_gate_exit_zero_is_not_misreported_as_success(self):
        result = self.run_script(gate_error=SystemExit(0))
        self.assert_failed(result, "owner_gate", "SystemExit", calls=1)

    def test_keyboard_interrupt_invalidates_output(self):
        result = self.run_script(gate_error=KeyboardInterrupt())
        self.assert_failed(result, "owner_gate", "KeyboardInterrupt", calls=1, exit_code=130)

    def test_write_error_removes_temp_and_old_output(self):
        def broken_file(path, mode="r", *args, **kwargs):
            handle = builtins.open(path, mode, *args, **kwargs)
            if mode == "x":
                def fail_write(text):
                    raise OSError(errno.ENOSPC, "synthetic")
                handle.write = fail_write
            return handle

        result = self.run_script(file_open=broken_file)
        self.assert_failed(result, "write_output", "errno=28")

    def test_flush_error_removes_temp_and_old_output(self):
        def broken_file(path, mode="r", *args, **kwargs):
            handle = builtins.open(path, mode, *args, **kwargs)
            if mode == "x":
                def fail_flush():
                    raise OSError(errno.EIO, "synthetic")
                handle.flush = fail_flush
            return handle

        result = self.run_script(file_open=broken_file)
        self.assert_failed(result, "write_output", "errno=5")

    def test_chmod_error_removes_temp_and_old_output(self):
        with patch.object(os, "fchmod", side_effect=PermissionError(errno.EACCES, "synthetic")):
            result = self.run_script()
        self.assert_failed(result, "write_output", "errno=13")

    def test_new_output_mode_matches_original_umask(self):
        self.out.unlink()
        original = self.run_script("original")
        original_mode = stat.S_IMODE(self.out.stat().st_mode)
        self.out.unlink()
        result = self.run_script()
        self.assertEqual(original.code, 0)
        self.assertEqual(result.code, 0)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), original_mode)

    def test_stdout_failure_removes_published_report_without_second_gate_call(self):
        def fail_stdout(*args, **kwargs):
            if kwargs.get("file") is sys.stderr:
                return builtins.print(*args, **kwargs)
            raise BrokenPipeError(errno.EPIPE, "synthetic")

        result = self.run_script(gate_result=True, print_hook=fail_stdout)
        self.assert_failed(result, "stdout_message", "BrokenPipeError errno=32", calls=1)

    def test_temp_cleanup_failure_is_explicit_not_claimed_clean(self):
        real_unlink = os.unlink

        def block_temp_cleanup(path, *args, **kwargs):
            if Path(path).name.startswith(".dual_machine_flow.txt."):
                raise PermissionError(errno.EACCES, "synthetic")
            return real_unlink(path, *args, **kwargs)

        with patch.object(os, "unlink", block_temp_cleanup):
            with patch.object(os, "replace", side_effect=OSError(errno.EIO, "synthetic")):
                result = self.run_script()
        self.assertEqual(result.code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("stage=publish_output", result.stderr)
        self.assertIn("out_state=ABSENT", result.stderr)
        self.assertIn("cleanup=temp:PermissionError:errno=13", result.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(result.calls, [])
        self.assertEqual(len(list(self.root.glob(".dual_machine_flow.txt.*"))), 1)

    def test_temp_creation_collision_does_not_delete_someone_elses_file(self):
        import secrets
        collision = self.root / ".dual_machine_flow.txt.fixed"
        collision.write_text("OTHER_WRITER_CONTENT")
        with patch.object(secrets, "token_hex", return_value="fixed"):
            result = self.run_script()
        self.assertEqual(result.code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("stage=write_output", result.stderr)
        self.assertIn("FileExistsError", result.stderr)
        self.assertEqual(result.calls, [])
        self.assertFalse(self.out.exists())
        self.assertEqual(collision.read_text(), "OTHER_WRITER_CONTENT")

    def test_nonseekable_ledger_fails_without_gate(self):
        path = self.ledgers / "results.jsonl"
        path.unlink()
        os.mkfifo(path)
        result = self.run_script()
        self.assert_failed(result, "tail:results.jsonl", "code=NON_REGULAR")

    def test_next_run_after_partial_append_commit_recovers_without_retry_loop(self):
        path = self.ledgers / "results.jsonl"
        committed = path.read_bytes()
        path.write_bytes(committed[:-1])
        result = self.run_script()
        self.assert_failed(result, "tail:results.jsonl", "code=PARTIAL_APPEND")
        path.write_bytes(committed)
        recovered = self.run_script()
        self.assertEqual((recovered.code, recovered.stdout, recovered.stderr), (0, "", ""))
        self.assertEqual(len(recovered.calls), 1)
        self.assertIn("| ok: True", self.out.read_text())

    def test_atomic_replace_error_removes_temp_and_old_output(self):
        with patch.object(os, "replace", side_effect=OSError(errno.EIO, "synthetic")):
            result = self.run_script()
        self.assert_failed(result, "publish_output", "errno=5")

    def test_publish_is_atomic_and_contains_completed_report_before_gate(self):
        real_replace = os.replace
        publications = []

        def checked_replace(source, destination):
            self.assertFalse(self.out.exists())
            self.assertEqual(Path(source).parent, self.out.parent)
            self.assertEqual(Path(destination), self.out)
            contents = Path(source).read_text()
            self.assertIn("| ok: True", contents)
            self.assertNotIn("STALE_FROM_PREVIOUS_RUN", contents)
            publications.append(contents)
            real_replace(source, destination)

        with patch.object(os, "replace", checked_replace):
            result = self.run_script()
        self.assertEqual(result.code, 0)
        self.assertEqual(len(publications), 1)
        self.assertEqual(self.out.read_text(), publications[0])
        self.assertEqual(len(result.calls), 1)

    def test_unremovable_old_output_is_explicitly_unsafe_and_no_work_continues(self):
        real_unlink = os.unlink

        def blocked_out(path, *args, **kwargs):
            if os.fspath(path) == str(self.out):
                raise PermissionError(errno.EACCES, "synthetic")
            return real_unlink(path, *args, **kwargs)

        with patch.object(os, "unlink", blocked_out):
            result = self.run_script()
        self.assertEqual(result.code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("stage=invalidate_output", result.stderr)
        self.assertIn("out_state=UNSAFE", result.stderr)
        self.assertIn("cleanup=out:PermissionError:errno=13", result.stderr)
        self.assertEqual(result.calls, [])
        self.assertNotIn("r70_complete_tail", result.imports)
        self.assertEqual(self.out.read_text(), "STALE_FROM_PREVIOUS_RUN")

    def test_unremovable_new_output_after_gate_error_is_not_claimed_absent(self):
        real_unlink = os.unlink
        attempts = []

        def block_cleanup(path, *args, **kwargs):
            if os.fspath(path) == str(self.out):
                attempts.append(path)
                if len(attempts) > 1:
                    raise PermissionError(errno.EACCES, "synthetic")
            return real_unlink(path, *args, **kwargs)

        with patch.object(os, "unlink", block_cleanup):
            result = self.run_script(gate_error=RuntimeError())
        self.assertEqual(result.code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("stage=owner_gate", result.stderr)
        self.assertIn("out_state=UNSAFE", result.stderr)
        self.assertNotIn("STALE_FROM_PREVIOUS_RUN", self.out.read_text())
        self.assertEqual(len(result.calls), 1)

    def test_evidence_enumeration_exception_invalidates_output(self):
        import glob
        with patch.object(glob, "glob", side_effect=OSError(errno.EIO, "synthetic")):
            result = self.run_script()
        self.assert_failed(result, "evidence", "errno=5")

    def test_evidence_per_file_parse_note_is_preserved_from_original(self):
        (self.inbox / "fixture.json").write_bytes(b"NOT JSON")
        original = self.run_script("original")
        original_report = self.out.read_bytes()
        candidate = self.run_script()
        self.assertEqual((candidate.code, candidate.stdout, candidate.stderr), (0, "", ""))
        self.assertEqual(candidate.calls, original.calls)
        self.assertEqual(self.out.read_bytes(), original_report)
        self.assertIn("PARSE_ERR", self.out.read_text())

    def test_missing_output_parent_fails_without_gate_call(self):
        self.out = self.root / "missing_parent" / "dual_machine_flow.txt"
        result = self.run_script()
        self.assert_failed(result, "write_output", "FileNotFoundError")
