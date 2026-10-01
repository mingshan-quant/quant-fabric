"""Offline review tests for Main's wrapper; every execution artifact is in memory.

Run: python3 -B -m unittest -v test_runner
Only the sibling runner source is read. No Hub, credentials, subprocesses,
network requests, existing manifests, execution records, or paid state are used.
Negative tests express the required fail-closed behavior, not expected failures.
"""

import contextlib
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import importlib.util
import io
import itertools
import json
from pathlib import Path, PurePosixPath
import posixpath
import socket
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock


RUNNER_SOURCE = Path(__file__).resolve().parent.parent / "jev-adoption" / "run_frozen_comparison.py"
SOURCE_BYTES = RUNNER_SOURCE.read_bytes()
RUNNER_SHA256 = hashlib.sha256(SOURCE_BYTES).hexdigest()
PRIVATE_MARKER = "untrusted-child-diagnostic-must-not-be-persisted"
MODEL = "jev-1.13.0"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def imported_runner(optimize=0):
    # Compile the one imported snapshot without producing pyc files.
    spec = importlib.util.spec_from_file_location("isolated_review_runner", RUNNER_SOURCE)
    module = importlib.util.module_from_spec(spec)
    exec(compile(SOURCE_BYTES, str(RUNNER_SOURCE), "exec", optimize=optimize), module.__dict__)
    return module


class MemoryWriter(io.BytesIO):
    def __init__(self, filesystem, path):
        super().__init__()
        self.filesystem = filesystem
        self.path = path

    def write(self, raw):
        length = super().write(raw)
        self.filesystem.files[self.path] = self.getvalue()
        return length

    def fileno(self):
        return 917  # Only the fake os.fsync sees this number.


class MemoryPath:
    def __init__(self, filesystem, value):
        self.filesystem = filesystem
        self.value = PurePosixPath(value)

    def __str__(self):
        return str(self.value)

    def __fspath__(self):
        return str(self)

    def __truediv__(self, other):
        return MemoryPath(self.filesystem, self.value / other)

    def resolve(self):
        return MemoryPath(self.filesystem, posixpath.normpath(str(self)))

    def is_relative_to(self, other):
        return self.value.is_relative_to(other.value)

    def read_bytes(self):
        name = str(self)
        self.filesystem.reads.append(name)
        if name.endswith("NEVER_READ.key"):
            raise AssertionError("Key access is forbidden")
        if name not in self.filesystem.files:
            raise FileNotFoundError(name)
        return self.filesystem.files[name]

    def exists(self):
        return str(self) in self.filesystem.files

    def mkdir(self, **kwargs):
        self.filesystem.directories.append((str(self), kwargs))

    def glob(self, pattern):
        if pattern != "*.json":
            raise AssertionError("Unexpected discovery outside synthetic records")
        return [
            MemoryPath(self.filesystem, name)
            for name in sorted(self.filesystem.files)
            if PurePosixPath(name).parent == self.value and name.endswith(".json")
        ]

    def open(self, mode):
        if mode != "xb":
            raise AssertionError("Only exclusive immutable record creation is permitted")
        name = str(self)
        if name in self.filesystem.files:
            raise FileExistsError(name)
        if not self.resolve().is_relative_to(self.filesystem.root / "execution-records"):
            raise AssertionError("Write outside synthetic execution records")
        self.filesystem.files[name] = b""
        self.filesystem.writes.append(name)
        return MemoryWriter(self.filesystem, name)


class MemoryFilesystem:
    def __init__(self):
        self.files = {}
        self.reads = []
        self.writes = []
        self.directories = []
        self.root = MemoryPath(self, "/synthetic-runner-review")

    def put(self, path, value):
        self.files[str(path)] = value if isinstance(value, bytes) else encoded(value)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.fs = MemoryFilesystem()
        self.base = self.fs.root
        self.calls = []
        self.replies = []
        self.stdout = ""
        self.stderr = ""
        self.items = []
        self.split = "calibration"
        self.configure_runner()
        self.install_manifest(2)

    def configure_runner(self, optimize=0):
        self.runner = imported_runner(optimize)
        self.runner.BASE = self.base
        self.runner.STATE = self.base / "paid-state-v1"
        self.runner.KEY = self.base / "NEVER_READ.key"
        self.runner.socket = SimpleNamespace(gethostname=lambda: "cloud-hub-01")
        self.runner.subprocess = SimpleNamespace(
            run=self.fake_child, PIPE=subprocess.PIPE,
            TimeoutExpired=subprocess.TimeoutExpired,
        )
        self.runner.os = SimpleNamespace(fsync=mock.Mock())
        self.runner.time = SimpleNamespace(monotonic=itertools.count(100, 0.125).__next__)
        fixed = datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)
        self.runner.datetime = SimpleNamespace(now=lambda tz: fixed)

    def install_manifest(self, count, split="calibration"):
        self.split = split
        self.items = []
        for index in range(count):
            request = {
                "model": MODEL, "state": {"synthetic": index},
                "questions": {"q": {"type": "choice", "instructions": "Pick a label.",
                                    "criteria": {"a": None, "b": None}}},
            }
            raw = encoded(request)
            item = {"qid": "synthetic-q" + str(index), "file": str(index) + ".json",
                    "sha256": sha(raw), "bytes": len(raw)}
            self.fs.put(self.base / "requests" / split / item["file"], raw)
            self.items.append(item)
        self.manifest = {"model": MODEL, "requests": self.items}
        self.save_manifest()

    def save_manifest(self):
        self.fs.put(self.base / "requests" / self.split / "manifest.json", self.manifest)

    def record_path(self, qid):
        return self.base / "execution-records" / (qid + ".json")

    def seed_record(self, item=None, status="success", qid=None):
        item = self.items[0] if item is None else item
        qid = item["qid"] if qid is None else qid
        self.fs.put(self.record_path(qid), {
            "qid": qid, "request_file_sha256": item["sha256"],
            "transport_receipt": {"status": status, "code": "synthetic"},
            "response": {}, "cost_usd": "0.0000042",
        })

    def stored(self, index=0):
        return json.loads(self.fs.files[str(self.record_path(self.items[index]["qid"]))])

    def complete(self, receipt, returncode=0):
        raw = receipt if isinstance(receipt, bytes) else encoded(receipt)
        return SimpleNamespace(stdout=raw, stderr=PRIVATE_MARKER.encode(), returncode=returncode)

    def success(self, status="success", input_tokens=100, output_tokens=5000):
        response = {
            "model": MODEL,
            "answers": {"q": {"type": "choice", "choice": "a", "confidence": 0.6,
                              "probabilities": {"a": 0.8, "b": 0.2}}},
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        }
        raw = encoded(response)
        name = sha(raw) + ".json"
        self.fs.put(self.runner.STATE / name, raw)
        receipt = {
            "status": status, "code": "ok", "response_file": name,
            "request_sha256": "a" * 64, "attempt": 1,
            "replayed": status == "cached", "reserved_usd_total": "0.002688000",
            "estimated_cost_usd": str(Decimal(input_tokens) * Decimal("0.000000042")),
        }
        return self.complete(receipt)

    def fake_child(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if not self.replies:
            raise AssertionError("Unexpected child invocation; no transport is ever started")
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    def invoke(self, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["runner-review", "--split", self.split, *extra]
        try:
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(sys, "argv", argv))
                stack.enter_context(mock.patch.object(socket, "create_connection",
                                                      side_effect=AssertionError("Network forbidden")))
                stack.enter_context(mock.patch.object(subprocess, "Popen",
                                                      side_effect=AssertionError("Real child forbidden")))
                stack.enter_context(mock.patch("builtins.open",
                                               side_effect=AssertionError("Real file open forbidden")))
                stack.enter_context(contextlib.redirect_stdout(stdout))
                stack.enter_context(contextlib.redirect_stderr(stderr))
                return self.runner.main()
        finally:
            self.stdout, self.stderr = stdout.getvalue(), stderr.getvalue()

    def expect_preflight_failure(self, code):
        with self.assertRaisesRegex(ValueError, "^" + code + "$"):
            self.invoke()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fs.writes, [])

    def assert_uncertain_saved(self, expected_code=None):
        try:
            result = self.invoke()
        except Exception as error:
            self.fail("Runner escaped as " + type(error).__name__
                      + " instead of persisting an uncertain receipt")
        self.assertEqual(result, 2)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.fs.writes), 1)
        record = self.stored()
        self.assertEqual(record["transport_receipt"]["status"], "uncertain")
        if expected_code:
            self.assertEqual(record["transport_receipt"]["code"], expected_code)
        self.assertEqual(record["response"], {})
        self.assertNotIn("cost_usd", record)  # Unknown is not zero cost.
        self.assertNotIn(PRIVATE_MARKER, self.stdout + self.stderr + json.dumps(record))
        previous = dict(self.fs.files)
        self.calls.clear()
        self.fs.writes.clear()
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fs.writes, [])
        self.assertEqual(self.fs.files, previous)

    def test_success_accounting_uses_input_only_and_preserves_raw_hash(self):
        self.replies = [self.success()]
        self.assertEqual(self.invoke("--limit", "1"), 0)
        record = self.stored()
        self.assertEqual(Decimal(record["cost_usd"]), Decimal("0.0000042"))
        self.assertEqual(record["output_tokens"], 5000)
        self.assertEqual(record["response_sha256"], sha(encoded(record["response"])))
        self.assertEqual(record["latency_ms"], 125.0)
        self.assertIn("not_invoice", record["cost_basis"])
        self.assertNotIn(PRIVATE_MARKER, self.stdout + self.stderr + json.dumps(record))
        self.runner.os.fsync.assert_called_once_with(917)

    def test_child_command_shares_state_and_budget_and_has_outer_timeout(self):
        self.replies = [self.success(), self.success()]
        self.assertEqual(self.invoke(), 0)
        for command, kwargs in self.calls:
            self.assertEqual(command[:3], [sys.executable, "-B", str(self.base / "jev_transport.py")])
            self.assertEqual(command[command.index("--state-dir") + 1], str(self.runner.STATE))
            self.assertEqual(command[command.index("--key-file") + 1], str(self.runner.KEY))
            self.assertEqual(command[command.index("--budget-usd") + 1], "0.10")
            self.assertEqual(kwargs["timeout"], 55)
            self.assertFalse(kwargs["check"])
        self.assertFalse(any(name.endswith(".key") for name in self.fs.reads))

    def test_all_18_successful_records_replay_without_child_or_history_rewrite(self):
        self.install_manifest(18)
        for item in self.items:
            self.seed_record(item)
        before = dict(self.fs.files)
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fs.writes, [])
        self.assertEqual(self.fs.files, before)
        self.assertEqual(self.stdout.count("saved_record_reused"), 18)

    def test_cached_record_replay_is_nonbillable_and_unchanged(self):
        self.install_manifest(1)
        self.seed_record(status="cached")
        before = dict(self.fs.files)
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fs.files, before)

    def test_global_prior_non_success_blocks_even_another_split(self):
        for status in ("failed", "uncertain", "denied", "error", "unknown", None):
            with self.subTest(status=status):
                self.seed_record(status=status, qid="other-split-record")
                before = dict(self.fs.files)
                self.assertEqual(self.invoke(), 2)
                self.assertIn("prior_non_success_requires_review", self.stdout)
                self.assertEqual(self.calls, [])
                self.assertEqual(self.fs.writes, [])
                self.assertEqual(self.fs.files, before)

    def test_new_failures_return_two_save_once_and_latch_future_runs(self):
        for status in ("failed", "uncertain", "denied", "error"):
            with self.subTest(status=status):
                self.fs.files.pop(str(self.record_path(self.items[0]["qid"])), None)
                self.fs.writes.clear()
                self.calls.clear()
                self.replies = [self.complete({"status": status, "code": "synthetic_failure"}, 2)]
                self.assertEqual(self.invoke(), 2)
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(len(self.fs.writes), 1)
                self.assertEqual(self.stored()["transport_receipt"]["status"], status)
                before = dict(self.fs.files)
                self.calls.clear()
                self.assertEqual(self.invoke(), 2)
                self.assertEqual(self.calls, [])
                self.assertEqual(self.fs.files, before)

    def test_outer_timeout_persists_uncertain_without_zero_cost_or_retry(self):
        self.replies = [subprocess.TimeoutExpired("synthetic-child", 55,
                                                  output=PRIVATE_MARKER.encode())]
        self.assert_uncertain_saved("outer_deadline")

    def test_empty_child_stdout_persists_uncertain(self):
        self.replies = [self.complete(b"", -9)]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_malformed_child_json_persists_uncertain(self):
        self.replies = [self.complete(b'{"unfinished":', 2)]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_invalid_utf8_child_output_persists_uncertain(self):
        self.replies = [self.complete(bytes([255]), 2)]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_non_object_child_json_persists_uncertain(self):
        self.replies = [self.complete(["unexpected", PRIVATE_MARKER], 2)]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_child_start_failure_persists_uncertain(self):
        self.replies = [OSError(PRIVATE_MARKER)]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_success_with_nonzero_child_exit_persists_uncertain(self):
        reply = self.success()
        reply.returncode = 2
        self.replies = [reply]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_cached_with_signal_child_exit_persists_uncertain(self):
        reply = self.success(status="cached")
        reply.returncode = -9
        self.replies = [reply]
        self.assert_uncertain_saved("child_output_or_start_failure")

    def test_success_receipt_missing_response_path_persists_uncertain(self):
        self.replies = [self.complete({"status": "success", "code": "ok"})]
        self.assert_uncertain_saved()

    def test_missing_response_file_persists_uncertain(self):
        reply = self.success()
        receipt = json.loads(reply.stdout)
        del self.fs.files[str(self.runner.STATE / receipt["response_file"])]
        self.replies = [reply]
        self.assert_uncertain_saved()

    def test_corrupt_response_file_persists_uncertain(self):
        reply = self.success()
        receipt = json.loads(reply.stdout)
        self.fs.put(self.runner.STATE / receipt["response_file"], b"{broken")
        self.replies = [reply]
        self.assert_uncertain_saved()

    def test_response_path_escape_is_rejected_before_read(self):
        outside = self.base / "outside.json"
        self.replies = [self.complete({"status": "success", "response_file": "../outside.json"})]
        self.assert_uncertain_saved("response_collection_failed")
        self.assertNotIn(str(outside), self.fs.reads)

    def test_missing_usage_persists_response_collection_uncertainty(self):
        reply = self.success()
        receipt = json.loads(reply.stdout)
        self.fs.put(self.runner.STATE / receipt["response_file"], {"model": MODEL})
        self.replies = [reply]
        self.assert_uncertain_saved("response_collection_failed")

    def test_nonnumeric_usage_persists_response_collection_uncertainty(self):
        reply = self.success()
        receipt = json.loads(reply.stdout)
        self.fs.put(self.runner.STATE / receipt["response_file"], {
            "model": MODEL, "usage": {"input_tokens": "not-a-number", "output_tokens": 0},
        })
        self.replies = [reply]
        self.assert_uncertain_saved("response_collection_failed")

    def test_saved_request_identity_mismatch_stops_without_rewrite(self):
        self.seed_record()
        name = str(self.record_path(self.items[0]["qid"]))
        record = json.loads(self.fs.files[name])
        record["request_file_sha256"] = "0" * 64
        self.fs.put(self.record_path(self.items[0]["qid"]), record)
        before = dict(self.fs.files)
        self.expect_preflight_failure("saved_request_identity")
        self.assertEqual(self.fs.files, before)

    def test_limit_bounds_are_explicit(self):
        for limit in ("0", "-1", "19"):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "^invalid_limit$"):
                    self.invoke("--limit", limit)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fs.writes, [])

    def test_request_count_model_and_path_gates(self):
        self.install_manifest(19)
        self.expect_preflight_failure("request_count")
        self.install_manifest(2)
        self.manifest["model"] = "jev-latest"
        self.save_manifest()
        self.expect_preflight_failure("wrong_model")
        self.manifest["model"] = MODEL
        self.items[0]["file"] = "../escape.json"
        self.save_manifest()
        self.expect_preflight_failure("request_path")

    def test_every_request_is_preflighted_before_any_child(self):
        self.items[-1]["sha256"] = "0" * 64
        self.save_manifest()
        self.expect_preflight_failure("request_identity")

    def test_request_byte_count_is_checked_separately_from_hash(self):
        self.items[0]["bytes"] += 1
        self.save_manifest()
        self.expect_preflight_failure("request_identity")

    def test_host_gate_survives_python_optimization(self):
        self.configure_runner(optimize=1)
        self.runner.socket = SimpleNamespace(gethostname=lambda: "wrong-synthetic-host")
        self.expect_preflight_failure("wrong_host")

    def test_request_identity_gate_survives_python_optimization(self):
        self.configure_runner(optimize=1)
        self.items[-1]["sha256"] = "0" * 64
        self.save_manifest()
        self.expect_preflight_failure("request_identity")

    def test_frozen_write_cannot_replace_existing_history(self):
        path = self.record_path("immutable-synthetic-record")
        self.runner.frozen_write(path, {"old": True})
        before = self.fs.files[str(path)]
        with self.assertRaises(FileExistsError):
            self.runner.frozen_write(path, {"replacement": True})
        self.assertEqual(self.fs.files[str(path)], before)


if __name__ == "__main__":
    print("Reviewed runner SHA-256: " + RUNNER_SHA256, flush=True)
    unittest.main(verbosity=2)
