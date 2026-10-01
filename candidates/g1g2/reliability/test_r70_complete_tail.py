"""Synthetic fixtures only. Run through run_offline_tests.py for audit guards."""

import ast
import hashlib
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

import r70_complete_tail as candidate


HERE = Path(__file__).resolve().parent
MEASUREMENTS = {}


def row(value, ending="\n"):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            + ending).encode("utf-8")


class ReadProbe:
    def __init__(self, callback=None):
        self.real_read = os.read
        self.callback = callback
        self.requests = []
        self.total = 0

    def __call__(self, fd, size):
        if size < 0:
            raise AssertionError("unbounded read")
        self.requests.append(size)
        data = self.real_read(fd, size)
        self.total += len(data)
        if self.callback is not None:
            callback, self.callback = self.callback, None
            callback()
        return data


class CompleteTailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fixture-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "ledger.jsonl"

    def put(self, data):
        self.path.write_bytes(data)

    def failure(self, code, n=3, **kwargs):
        with self.assertRaises(candidate.TailCoverageError) as caught:
            candidate.tail(self.path, n, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertIn("TAIL_COVERAGE_FAILURE", str(caught.exception))
        return caught.exception

    def test_empty_and_short_file_are_verified_at_bof(self):
        for data in (b"", row({"i": 1}), row({"i": 1}) + row({"i": 2})):
            with self.subTest(size=len(data)):
                self.put(data)
                expected = data.decode().splitlines(keepends=True)
                self.assertEqual(candidate.tail(self.path, 20), expected)

    def test_last_twenty_in_original_order(self):
        records = [row({"i": i}) for i in range(100)]
        self.put(b"".join(records))
        self.assertEqual(candidate.tail(self.path),
                         [r.decode() for r in records[-20:]])

    def test_zero_needs_no_file_access(self):
        with patch.object(candidate.os, "open", side_effect=AssertionError("I/O")):
            self.assertEqual(candidate.tail(self.path, 0), [])

    def test_invalid_arguments(self):
        for kwargs in ({"n": -1}, {"n": True}, {"n": 1.0},
                       {"max_bytes": 0}, {"max_bytes": False},
                       {"chunk_bytes": 0}, {"chunk_bytes": 1.5}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                candidate.tail(self.path, **kwargs)

    def test_utf8_chunk_boundaries_and_unicode_line_separators(self):
        records = [row({"i": i, "text": "\u4e2d\u6587\U0001f642\u00e9\u2028\u0085"})
                   for i in range(5)]
        self.put(b"".join(records))
        for chunk in range(1, 24):
            with self.subTest(chunk=chunk):
                self.assertEqual(candidate.tail(self.path, 3, chunk_bytes=chunk),
                                 [r.decode() for r in records[-3:]])

    def test_crlf_is_preserved(self):
        records = [row({"i": i}, "\r\n") for i in range(5)]
        self.put(b"".join(records))
        self.assertEqual(candidate.tail(self.path, 3, chunk_bytes=7),
                         [r.decode() for r in records[-3:]])

    def test_three_records_above_166mb_are_byte_exact(self):
        records = [row({"blob": "x" * 1_800_000, "task_id": str(i),
                        "status_ok": True}) for i in range(3)]
        self.put(row({"older": True}) + b"".join(records))
        probe = ReadProbe()
        tracemalloc.start()
        try:
            with patch.object(candidate.os, "read", probe):
                result = candidate.tail(self.path, 3)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual([r.encode() for r in result], records)
        self.assertEqual([json.loads(r)["task_id"] for r in result], ["0", "1", "2"])
        self.assertLessEqual(probe.total, candidate.DEFAULT_MAX_BYTES)
        self.assertLessEqual(max(probe.requests), candidate.DEFAULT_CHUNK_BYTES)
        self.assertLess(peak, 64 * 1024 * 1024)
        MEASUREMENTS["three_long_records"] = {
            "record_bytes": [len(r) for r in records],
            "record_sha256": [hashlib.sha256(r).hexdigest() for r in records],
            "returned_records": len(result), "scanned_bytes": probe.total,
            "max_read_request": max(probe.requests), "tracemalloc_peak_bytes": peak,
        }

    def test_256k_window_is_not_a_record_and_cap_is_explicit(self):
        data = row({"blob": "x" * 1_800_000, "fact_at_end": "retained"})
        self.put(data)
        with self.assertRaises(json.JSONDecodeError):
            json.loads(data[-256 * 1024:])
        probe = ReadProbe()
        with patch.object(candidate.os, "read", probe):
            error = self.failure("RESOURCE_CAP", n=1, max_bytes=256 * 1024)
        self.assertEqual(probe.total, 256 * 1024)
        self.assertEqual(error.scanned_bytes, probe.total)
        self.assertEqual(candidate.tail(self.path, 1), [data.decode()])

    def test_default_resource_cap_on_oversize_record(self):
        self.put(row({"blob": "x" * candidate.DEFAULT_MAX_BYTES}))
        probe = ReadProbe()
        with patch.object(candidate.os, "read", probe):
            error = self.failure("RESOURCE_CAP", n=1)
        self.assertEqual(error.scanned_bytes, candidate.DEFAULT_MAX_BYTES)
        self.assertLessEqual(max(probe.requests), candidate.DEFAULT_CHUNK_BYTES)

    def test_boundary_lookbehind_is_included_in_budget(self):
        older, latest = row({"i": 1}), row({"i": 2})
        self.put(older + latest)
        self.assertEqual(candidate.tail(self.path, 1, max_bytes=len(latest) + 1),
                         [latest.decode()])
        self.failure("RESOURCE_CAP", n=1, max_bytes=len(latest))

    def test_exact_cap_at_bof_and_larger_chunk(self):
        data = row({"i": 1}) + row({"i": 2})
        self.put(data)
        self.assertEqual(candidate.tail(self.path, 20, max_bytes=len(data),
                                        chunk_bytes=1000),
                         data.decode().splitlines(keepends=True))

    def test_cap_does_not_return_only_the_small_newest_record(self):
        self.put(row({"blob": "x" * 1000}) + row({"newest": True}))
        self.failure("RESOURCE_CAP", n=2, max_bytes=100)

    def test_partial_append_never_falls_back_to_older_records(self):
        for suffix in (b'{"unfinished":', b'{"valid_but_uncommitted":true}',
                       b'{"utf8":"\xe4\xb8'):
            with self.subTest(suffix=suffix):
                self.put(row({"older": True}) + suffix)
                self.failure("PARTIAL_APPEND", n=1)

    def test_next_call_after_newline_commit_succeeds(self):
        data = row({"i": 1})
        self.put(data[:-1])
        self.failure("PARTIAL_APPEND", n=1)
        with self.path.open("ab") as handle:
            handle.write(b"\n")
        self.assertEqual(candidate.tail(self.path, 1), [data.decode()])

    def test_malformed_records_are_not_skipped_or_returned_as_raw_facts(self):
        for bad in (b"\n", b"[]\n", b"null\n", b'{"x":NaN}\n',
                    b'{"x":Infinity}\n', b'{"secret":"DO_NOT_ECHO",}\n'):
            with self.subTest(length=len(bad)):
                self.put(row({"older": True}) + bad + row({"newest": True}))
                error = self.failure("MALFORMED_RECORD", n=2)
                self.assertNotIn("DO_NOT_ECHO", str(error))

    def test_parser_resource_errors_are_not_labeled_malformed(self):
        self.put(row({"valid": True}))
        for error, code in ((RecursionError, "VALIDATION_LIMIT"),
                            (MemoryError, "ALLOCATION_FAILURE")):
            with self.subTest(code=code):
                with patch.object(candidate.json, "loads", side_effect=error):
                    self.failure(code, n=1)

    def test_allocation_failure_during_read_is_explicit(self):
        self.put(row({"valid": True}))
        with patch.object(candidate.os, "read", side_effect=MemoryError):
            self.failure("ALLOCATION_FAILURE", n=1)

    def test_invalid_utf8_is_not_replaced(self):
        self.put(b'{"text":"\xff"}\n')
        self.failure("INVALID_UTF8", n=1)

    def test_unrequested_prefix_is_outside_validation_scope(self):
        data = row({"valid": True})
        self.put(b"\xff NOT JSON\n" + data)
        self.assertEqual(candidate.tail(self.path, 1), [data.decode()])

    def test_sparse_three_gib_file_reads_only_tail(self):
        data = row({"at_end": True})
        with self.path.open("wb") as handle:
            handle.seek(3 * 1024 ** 3)
            handle.write(b"\n" + data)
        probe = ReadProbe()
        tracemalloc.start()
        try:
            with patch.object(candidate.os, "read", probe):
                result = candidate.tail(self.path, 1)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result, [data.decode()])
        self.assertLessEqual(probe.total, candidate.DEFAULT_CHUNK_BYTES)
        self.assertLess(peak, 2 * 1024 * 1024)
        MEASUREMENTS["sparse_three_gib"] = {
            "logical_file_bytes": self.path.stat().st_size,
            "allocated_file_bytes": self.path.stat().st_blocks * 512,
            "scanned_bytes": probe.total, "tracemalloc_peak_bytes": peak,
        }

    def test_rotation_during_read_is_explicit_failure(self):
        self.put(row({"old_inode": True}))
        replacement = self.root / "replacement.jsonl"
        replacement.write_bytes(row({"new_inode": True}))
        with patch.object(candidate.os, "read", ReadProbe(
                lambda: replacement.replace(self.path))):
            self.failure("INPUT_CHANGED", n=1)
        self.assertEqual(candidate.tail(self.path, 1), [row({"new_inode": True}).decode()])

    def test_append_during_read_is_explicit_failure(self):
        self.put(row({"original": True}))

        def append():
            with self.path.open("ab") as handle:
                handle.write(row({"appended": True}))

        with patch.object(candidate.os, "read", ReadProbe(append)):
            self.failure("INPUT_CHANGED", n=1)

    def test_copytruncate_during_read_is_explicit_failure(self):
        self.put(row({"original": True}))
        with patch.object(candidate.os, "read", ReadProbe(lambda: self.put(b""))):
            self.failure("INPUT_CHANGED", n=1)

    def test_same_size_rewrite_during_read_is_detected(self):
        self.put(row({"i": 1}))
        before = self.path.stat()

        def rewrite():
            self.put(row({"i": 2}))
            os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns + 10_000_000))

        with patch.object(candidate.os, "read", ReadProbe(rewrite)):
            self.failure("INPUT_CHANGED", n=1)

    def test_unlink_during_read_is_explicit_failure(self):
        self.put(row({"i": 1}))
        with patch.object(candidate.os, "read", ReadProbe(self.path.unlink)):
            self.failure("INPUT_CHANGED", n=1)

    def test_short_read_is_not_accepted(self):
        self.put(row({"i": 1}))
        with patch.object(candidate.os, "read", return_value=b""):
            self.failure("SHORT_READ", n=1)

    def test_io_and_seek_errors_are_explicit(self):
        self.failure("IO_ERROR", n=1)
        self.put(row({"i": 1}))
        with patch.object(candidate.os, "lseek", side_effect=OSError("not seekable")):
            self.failure("IO_ERROR", n=1)

    def test_fifo_nonseekable_is_rejected_without_waiting_for_writer(self):
        os.mkfifo(self.path)
        with patch.object(candidate.os, "read", side_effect=AssertionError("FIFO read")):
            self.failure("NON_REGULAR", n=1)

    def test_directory_is_rejected(self):
        self.path.mkdir()
        self.failure("NON_REGULAR", n=1)

    def test_display_truncation_does_not_remove_facts_from_record(self):
        data = row({"blob": "\u4e2d" * 300, "fact_at_end": "still_present"})
        self.put(data)
        full = candidate.tail(self.path, 1)[0]
        preview = candidate.display_preview(full, 120)
        self.assertIn("DISPLAY_TRUNCATED", preview)
        self.assertNotIn("still_present", preview)
        self.assertEqual(full.encode(), data)
        self.assertEqual(json.loads(full)["fact_at_end"], "still_present")
        self.assertEqual(candidate.display_preview("short", 120), "short")
        for bad in (0, -1, True):
            with self.assertRaises(ValueError):
                candidate.display_preview(full, bad)

    def test_deterministic_boundary_matrix_against_whole_fixture_truth(self):
        rng = random.Random(70)
        cases = 0
        for _ in range(35):
            records = [row({"i": i, "text": "\u4e2d\U0001f642" * rng.randrange(30)},
                           rng.choice(("\n", "\r\n"))) for i in range(rng.randrange(25))]
            raw = b"".join(records)
            self.put(raw)
            n = rng.randrange(1, 30)
            for chunk in (1, 7, 64, 257):
                self.assertEqual(candidate.tail(self.path, n, chunk_bytes=chunk),
                                 [r.decode() for r in records[-n:]])
                cases += 1
        MEASUREMENTS["boundary_matrix_cases"] = cases

    def test_candidate_has_only_pure_stdlib_imports(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        imports = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                   for alias in node.names}
        self.assertEqual(imports, {"json", "os", "stat"})
        self.assertFalse(any(isinstance(node, ast.ImportFrom) for node in ast.walk(tree)))

    def test_runner_guard_blocks_synthetic_network_and_process_events(self):
        if os.environ.get("R70_OFFLINE_GUARD") != "active":
            self.fail("Use run_offline_tests.py; unguarded execution is not evidence")
        for event, args in (("socket.connect", (None, ("invalid", 0))),
                            ("socket.__new__", (None, 2, 1, 0)),
                            ("subprocess.Popen", ("NEVER_RUN", [], None, None)),
                            ("os.system", ("NEVER_RUN",)),
                            ("os.posix_spawn", ("NEVER_RUN", [], {})),
                            ("os.fork", ())):
            with self.subTest(event=event), self.assertRaises(PermissionError):
                sys.audit(event, *args)

    def test_runner_guard_blocks_out_of_scope_writes_and_production_imports(self):
        for event, args in (("open", (str(HERE.parent / "NEVER_WRITE"), "w", os.O_WRONLY)),
                            ("import", ("owner_attention_gate", None, [], [], [])),
                            ("import", ("dual_machine_flow", None, [], [], []))):
            with self.subTest(event=event), self.assertRaises(PermissionError):
                sys.audit(event, *args)
