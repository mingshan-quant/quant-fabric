"""Isolated lifecycle tests: AST-extracted Worker methods, fake HTTP, temp files.

Run only: python3 -B tests/test_worker_lifecycle_custody.py
No Worker/API import, task execution, real credentials, network or installation.
"""
import ast
import copy
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
from types import MethodType, SimpleNamespace
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime/worker"))
import qf_worker_lifecycle as lifecycle

SOURCE = ROOT / "runtime/worker/local_worker_client.py"


def extracted(*names):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    namespace = {"Path": Path, "json": json, "hashlib": hashlib, "time": mock.Mock(),
                 "logging": logging, "now_iso": lambda: "2026-10-08T00:00:00+00:00",
                 "URLError": URLError, "HTTPError": HTTPError, "RETRY_BASE_DELAY": 0,
                 "RETRY_BACKOFF": 1, "RETRY_MAX_DELAY": 0, "__file__": str(SOURCE),
                 "VERSION": "1.1.23.139", "file_hash": lambda p: lifecycle._sha(Path(p).read_bytes()),
                 "atomic_write_json": lambda p, d: lifecycle._atomic(p, lifecycle._encoded(d))}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace


def client(reply=None, error=None):
    def opened(request, timeout):
        if error is not None:
            raise HTTPError(request.full_url, error[0], "fixture HTTP failure", {}, io.BytesIO(error[1]))
        return io.BytesIO(lifecycle._encoded(reply))
    return SimpleNamespace(base_url="https://original-hub.invalid", token="SECRET_AUTH_FIXTURE",
                           default_timeout=15, open=mock.Mock(side_effect=opened))


class CustodyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.out = self.root / "results"
        self.out.mkdir()
        self.payload = {"task_id": "original-install", "node_id": "local-01", "claim_id": "original-claim",
                        "worker_generation": "original-generation", "lease_token": "SECRET_ORIGINAL_TOKEN",
                        "status": "success", "summary": "SECRET_SUMMARY", "details": {"private": "SECRET_BODY"}}
        meta = {"kind": "result", "payload": self.payload, "attempts": 197, "error": "HTTPError409", "padding": ""}
        raw = lifecycle._encoded(meta)
        meta["padding"] = "x" * (19533 - len(raw))
        self.raw = lifecycle._encoded(meta)
        self.assertEqual(len(self.raw), 19533)
        self.path = self.out / "pending_result_original-install_1791368381.json"
        self.path.write_bytes(self.raw)
        self.detail = {"detail": {"error": "stale_worker_generation_rejected",
                                  "task_id": "original-install", "reason": "task_not_active:completed"}}
        self.client = client(error=(409, lifecycle._encoded(self.detail)))
        ns = extracted("_flush_result_outbox", "_task_outbox_pending", "retry_request",
                       "_queue_pending_result", "submit_result")
        self.worker = SimpleNamespace(result_outbox_dir=self.out, evidence_outbox_dir=self.root / "evidence",
                                      client=self.client, logger=mock.Mock(), node_id="local-01",
                                      config={"result_max_retries": 2}, _runtime_instance_id="new-generation",
                                      _record_hub_http_success=mock.Mock(), _record_hub_http_failure=mock.Mock(),
                                      _ensure_autonomy_result_fields=lambda *args: args[-1])
        for name in ("_flush_result_outbox", "_task_outbox_pending", "_queue_pending_result", "submit_result"):
            setattr(self.worker, name, MethodType(ns[name], self.worker))

    def flush(self):
        self.worker._flush_result_outbox()

    def test_exact_19533_bytes_held_once_survive_restart_and_block_false_ack(self):
        self.flush()
        self.assertEqual(self.client.open.call_count, 1)
        directory = lifecycle._hold_dir(self.path)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual((directory / "original.json").read_bytes(), self.raw)
        marker = json.loads((directory / "hold.json").read_bytes())
        self.assertEqual(marker["identity"]["worker_generation"], "original-generation")
        self.assertEqual(marker["status"], "HELD_NOT_ACCEPTED")
        self.assertNotIn("SECRET", json.dumps(marker))
        self.assertNotIn("SECRET", str(self.worker.logger.mock_calls))
        self.assertTrue(self.worker._task_outbox_pending("original-install"))
        self.assertFalse(self.worker._task_outbox_pending("new-unrelated-task"))
        for _ in range(3):
            self.flush()
        self.assertEqual(self.client.open.call_count, 1)
        # No process-local cache is involved in the persistent skip decision.
        self.assertTrue(lifecycle.result_is_held(Path(str(self.path))))

    def test_same_endpoint_tls_client_and_exact_payload_not_reclaimed(self):
        self.flush()
        request = self.client.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://original-hub.invalid/api/task/result")
        self.assertEqual(json.loads(request.data), self.payload)
        self.assertEqual(request.get_header("Authorization"), "Bearer SECRET_AUTH_FIXTURE")
        self.assertEqual(self.client.open.call_args.kwargs["timeout"], 15)

    def test_409_attribute_does_not_turn_conflict_into_retryable_exception(self):
        ns = extracted("retry_request")
        exception = lifecycle.ResultConflict("claim_id_mismatch")
        self.assertEqual(exception.code, 409)
        self.assertNotIsInstance(exception, (HTTPError, URLError, OSError, TimeoutError))
        call = mock.Mock(side_effect=exception)
        with self.assertRaises(lifecycle.ResultConflict):
            ns["retry_request"](call, mock.Mock(), max_retries=6)
        call.assert_called_once()
        ns["time"].sleep.assert_not_called()

    def test_initial_submit_stops_retry_and_queues_held_original_claim(self):
        self.path.unlink()
        response = self.worker.submit_result("original-install", "success", "SECRET_SUMMARY",
                                              {"private": "SECRET_BODY"}, task=self.payload)
        self.assertEqual(response["status"], "queued_pending_result")
        self.assertTrue(response["conflict_held"])
        self.assertEqual(self.client.open.call_count, 1)
        queued = Path(response["outbox_meta"])
        _, meta = lifecycle.read_result(queued)
        self.assertEqual(meta["payload"], self.payload)
        self.assertTrue(lifecycle.result_is_held(queued))
        self.flush()
        self.assertEqual(self.client.open.call_count, 1)

    def test_unproven_http_errors_remain_retryable_not_fence_holds(self):
        invalid = [(401, b"SECRET"), (403, b"SECRET"), (500, b"SECRET"), (409, b"not-json"),
                   (409, b"x" * (lifecycle.MAX_RESPONSE_BYTES + 1)),
                   (409, lifecycle._encoded({"detail": "conflict"})),
                   (409, lifecycle._encoded({"detail": dict(self.detail["detail"], task_id="other")})),
                   (409, lifecycle._encoded({"detail": dict(self.detail["detail"], reason="unknown")})),
                   (409, lifecycle._encoded({"detail": dict(self.detail["detail"], error="other")}))]
        for error in invalid:
            with self.subTest(code=error[0], size=len(error[1])):
                self.worker.client = client(error=error)
                self.path.write_bytes(self.raw)
                self.flush()
                self.assertFalse(lifecycle.result_is_held(self.path))
                self.assertEqual(self.worker.client.open.call_count, 2)
                meta = json.loads(self.path.read_bytes())
                self.assertEqual(meta["attempts"], 198)
                self.assertEqual(meta["payload"], self.payload)
                self.assertEqual(meta["last_error"], "HTTPError")

    def test_transport_failure_retains_payload_and_safe_error(self):
        self.client.open.side_effect = URLError("SECRET_URL")
        self.flush()
        self.assertFalse(lifecycle.result_is_held(self.path))
        self.assertEqual(json.loads(self.path.read_bytes())["payload"], self.payload)
        self.assertNotIn("SECRET_URL", self.path.read_text())

    def test_retry_error_text_must_not_expose_original_token(self):
        token = self.payload["lease_token"]
        self.client.open.side_effect = URLError("transport echoed credential=" + token)
        self.flush()
        self.assertNotIn(token, str(self.worker.logger.mock_calls))
        self.assertEqual(self.client.open.call_count, 2)
        self.assertEqual(json.loads(self.path.read_bytes())["payload"], self.payload)
        self.assertFalse(lifecycle.result_is_held(self.path))

    def test_submit_health_failure_must_not_expose_original_token(self):
        token = self.payload["lease_token"]
        self.worker._hub_http_health = {}
        health = extracted("_record_hub_http_failure")["_record_hub_http_failure"]
        self.worker._record_hub_http_failure = MethodType(health, self.worker)
        self.worker.config["result_max_retries"] = 1
        self.client.open.side_effect = URLError("transport echoed credential=" + token)
        reply = self.worker.submit_result("original-install", "success", "fixture", {}, task=self.payload)
        self.assertNotIn(token, json.dumps(self.worker._hub_http_health))
        self.assertNotIn(token, str(self.worker.logger.mock_calls))
        self.assertEqual(self.worker._hub_http_health["status"], "degraded")
        self.assertEqual(self.worker._hub_http_health["consecutive_failures"], 1)
        self.assertEqual(reply["status"], "queued_pending_result")
        self.assertFalse(reply["conflict_held"])
        self.assertEqual(self.client.open.call_count, 1)
        self.assertEqual(json.loads(Path(reply["outbox_meta"]).read_bytes())["payload"]["lease_token"], token)

    def test_result_http_codes_safe_fields_and_retry_contract_preserved(self):
        for code in (401, 403, 409, 429, 500, 503):
            with self.subTest(code=code):
                streams = []
                def failed_open(*args, **kwargs):
                    stream = io.BytesIO(b"SECRET_HTTP_BODY")
                    streams.append(stream)
                    raise HTTPError("https://SECRET_HOST/?token=SECRET_URL", code, "SECRET_REASON",
                                    {"Authorization": "SECRET_HEADER"}, stream)
                self.client.open = mock.Mock(side_effect=failed_open)
                retry = extracted("retry_request")["retry_request"]
                logger = mock.Mock()
                try:
                    retry(lambda: lifecycle.post_result(self.client, self.payload), logger, max_retries=2)
                except HTTPError as error:
                    self.assertEqual(error.code, code)
                    self.assertEqual(error.url, "/api/task/result")
                    self.assertIsNone(error.headers)
                    self.assertNotIn("SECRET", str(error) + repr(vars(error)))
                    self.assertIsNone(error.__context__)
                    self.assertIsNone(error.__cause__)
                    self.assertNotIn("SECRET", "".join(traceback.format_exception(error)))
                    error.close()
                else:
                    self.fail("HTTP failure must not be accepted")
                self.assertEqual(self.client.open.call_count, 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertNotIn("SECRET", str(logger.mock_calls))

    def test_retryable_transport_families_have_no_raw_exception_chain(self):
        for error in (URLError("SECRET_REASON"), OSError("SECRET_PATH"), TimeoutError("SECRET_TIMEOUT")):
            with self.subTest(family=type(error).__name__):
                self.client.open = mock.Mock(side_effect=error)
                retry = extracted("retry_request")["retry_request"]
                logger = mock.Mock()
                try:
                    retry(lambda: lifecycle.post_result(self.client, self.payload), logger, max_retries=2)
                except URLError as safe:
                    self.assertEqual(safe.reason, "result_transport_failure")
                    self.assertIsNone(safe.__context__)
                    self.assertIsNone(safe.__cause__)
                    self.assertNotIn("SECRET", repr(vars(safe)) + "".join(traceback.format_exception(safe)))
                else:
                    self.fail("transport failure must not be accepted")
                self.assertEqual(self.client.open.call_count, 2)
                self.assertNotIn("SECRET", str(logger.mock_calls))

    def test_response_read_and_close_errors_are_safe_and_retryable(self):
        for phase in ("read", "close"):
            with self.subTest(phase=phase):
                response = mock.Mock()
                response.read.return_value = lifecycle._encoded({"status": "received", "task_id": "original-install"})
                getattr(response, phase).side_effect = OSError("SECRET_RESPONSE_FAILURE")
                self.client.open = mock.Mock(return_value=response)
                self.flush()
                self.assertEqual(self.client.open.call_count, 2)
                self.assertEqual(response.close.call_count, 2)
                self.assertNotIn("SECRET_RESPONSE_FAILURE", str(self.worker.logger.mock_calls))
                self.assertTrue(self.path.exists())
                self.assertFalse(lifecycle.result_is_held(self.path))

    def test_nonretryable_errors_remain_nonretryable_and_safe(self):
        self.client.open.side_effect = ValueError("SECRET_PROTOCOL_FAILURE")
        retry = extracted("retry_request")["retry_request"]
        try:
            retry(lambda: lifecycle.post_result(self.client, self.payload), self.worker.logger, max_retries=6)
        except lifecycle.CustodyError as error:
            self.assertEqual(str(error), "result_protocol_failure")
            self.assertIsNone(error.__context__)
            self.assertIsNone(error.__cause__)
            self.assertNotIn("SECRET", "".join(traceback.format_exception(error)))
        else:
            self.fail("protocol failure must not be accepted")
        self.client.open.assert_called_once()

    def test_deterministic_conflict_keeps_safe_reason_without_http_context(self):
        try:
            lifecycle.post_result(self.client, self.payload)
        except lifecycle.ResultConflict as error:
            self.assertEqual(error.code, 409)
            self.assertEqual(error.reason, self.detail["detail"]["reason"])
            self.assertIsNone(error.__context__)
            self.assertIsNone(error.__cause__)
            self.assertNotIn("SECRET", repr(vars(error)) + "".join(traceback.format_exception(error)))
        else:
            self.fail("proven conflict must be held, not accepted")
        self.client.open.assert_called_once()

    def test_unknown_success_or_wrong_task_does_not_delete(self):
        for reply in ({}, {"status": "pending"}, {"status": "received", "task_id": "other"}):
            self.worker.client = client(reply=reply)
            self.flush()
            self.assertTrue(self.path.exists())
            self.assertFalse(lifecycle.result_is_held(self.path))

    def test_real_ack_removes_only_exact_pending_file(self):
        self.worker.client = client(reply={"status": "received", "task_id": "original-install", "idempotent": True})
        self.flush()
        self.assertFalse(self.path.exists())
        self.assertFalse(self.worker._task_outbox_pending("original-install"))

    def test_recovery_one_shot_409_keeps_hold_and_exact_bytes(self):
        self.flush()
        with self.assertRaises(lifecycle.ResultConflict):
            lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), self.client)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertTrue(self.worker._task_outbox_pending("original-install"))
        self.assertEqual(self.client.open.call_count, 2)

    def test_recovery_requires_hash_and_real_ack_not_new_claim(self):
        self.flush()
        good = client(reply={"status": "received", "task_id": "original-install"})
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.recover_held_result(self.path, "0" * 64, good)
        good.open.assert_not_called()
        result = lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)
        self.assertTrue(result["accepted"])
        self.assertEqual(json.loads(good.open.call_args.args[0].data), self.payload)
        self.assertEqual((lifecycle._hold_dir(self.path) / "original.json").read_bytes(), self.raw)
        self.assertFalse(self.path.exists())
        self.assertEqual(lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)["status"],
                         "already_settled")
        self.assertEqual(good.open.call_count, 1)

    def test_crash_during_preservation_holds_without_mutating_original(self):
        real = lifecycle._immutable
        def fail(path, raw):
            if path.name == "hold.json":
                raise OSError("crash before marker")
            real(path, raw)
        with mock.patch.object(lifecycle, "_immutable", side_effect=fail):
            self.flush()
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual((lifecycle._hold_dir(self.path) / "original.json").read_bytes(), self.raw)
        self.flush()
        self.assertEqual(self.client.open.call_count, 1)
        # Explicit repair with the already established original rejection is idempotent.
        lifecycle.hold_result(self.path, self.raw, self.detail["detail"]["reason"], "repair")
        self.assertTrue((lifecycle._hold_dir(self.path) / "hold.json").exists())

    def test_settlement_crash_after_ack_is_idempotent_via_original_endpoint(self):
        self.flush()
        good = client(reply={"status": "received", "task_id": "original-install", "idempotent": True})
        with mock.patch.object(lifecycle, "remove_acked_result", side_effect=OSError("crash")):
            with self.assertRaises(OSError):
                lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)
        self.assertTrue(self.path.exists())
        lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)
        self.assertFalse(self.path.exists())

    def test_nonregular_malformed_and_changed_custody_never_post(self):
        self.path.unlink()
        self.path.mkdir()
        self.flush()
        self.path.rmdir()
        self.path.write_bytes(b"[]")
        self.flush()
        self.path.unlink()
        target = self.root / "private.json"
        target.write_bytes(self.raw)
        self.path.symlink_to(target)
        self.flush()
        self.client.open.assert_not_called()
        self.assertEqual(target.read_bytes(), self.raw)

    def test_queue_collisions_preserve_existing_bytes(self):
        with mock.patch.object(lifecycle.time, "time", return_value=1791368381):
            queued = lifecycle.queue_result(self.out, self.payload, OSError("SECRET"), "now")
        self.assertNotEqual(Path(queued["outbox_meta"]), self.path)
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_settled_hold_filename_is_not_reused_by_queue(self):
        self.flush()
        lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw),
                                     client(reply={"status": "received", "task_id": "original-install"}))
        with mock.patch.object(lifecycle.time, "time", return_value=1791368381):
            queued = lifecycle.queue_result(self.out, self.payload, OSError(), "now")
        self.assertNotEqual(Path(queued["outbox_meta"]), self.path)

    def test_recovery_tampered_current_or_archive_never_posts(self):
        self.flush()
        good = client(reply={"status": "received", "task_id": "original-install"})
        self.path.write_bytes(self.raw + b" ")
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)
        self.path.write_bytes(self.raw)
        (lifecycle._hold_dir(self.path) / "original.json").write_bytes(self.raw + b" ")
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.recover_held_result(self.path, lifecycle._sha(self.raw), good)
        good.open.assert_not_called()

    def test_result_limit_and_reparse_flag_are_fail_closed(self):
        with mock.patch.object(lifecycle, "MAX_RESULT_BYTES", 19532):
            self.flush()
        original_lstat = Path.lstat
        def reparse(path):
            info = original_lstat(path)
            if path == self.path:
                return SimpleNamespace(st_mode=info.st_mode, st_nlink=1, st_file_attributes=0x400)
            return info
        with mock.patch.object(Path, "lstat", reparse):
            self.flush()
        self.client.open.assert_not_called()
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_oversized_success_and_duplicate_error_keys_not_accepted(self):
        self.client.open.side_effect = lambda *a, **k: io.BytesIO(b"x" * (lifecycle.MAX_RESPONSE_BYTES + 1))
        self.flush()
        self.assertTrue(self.path.exists())
        ambiguous = b'{"detail":null,"detail":{"error":"stale_worker_generation_rejected"}}'
        self.worker.client = client(error=(409, ambiguous))
        self.flush()
        self.assertFalse(lifecycle.result_is_held(self.path))


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.path = self.work / "active_worker_release.json"
        previous = {"release_dir": "C:/releases/initial", "worker_version": "initial", "source_hash": "0" * 64}
        for i in range(70):
            previous = dict(self.pending(i), previous_release=previous)
        self.legacy = previous
        self.raw = (json.dumps(previous, indent=2) + "\r\n").encode()
        self.path.write_bytes(self.raw)
        self.assertGreater(len(self.raw), 65536)

    def pending(self, number):
        return {"schema_version": "worker_pending_release_v1", "status": "STAGED", "node_id": "local-01",
                "task_id": "update-" + str(number), "worker_version": str(number),
                "release_dir": "C:/releases/" + str(number), "source_hash": "a" * 64,
                "package_hash": "b" * 64, "manifest_identity_hash": "c" * 64,
                "task_pinned_manifest_identity_hash": "c" * 64, "activation_nonce": "nonce-" + str(number)}

    def archive(self, raw):
        return self.work / "worker_release_history" / (lifecycle._sha(raw) + ".json")

    def activate(self, number=100):
        return lifecycle.activate_pointer(self.work, self.pending(number), {}, "now")

    def test_legacy_first_update_preserves_exact_bytes_current_is_small(self):
        active = self.activate()
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)
        self.assertNotIn("previous_release", active)
        self.assertLess(self.path.stat().st_size, 65536)
        self.assertEqual(active["schema_version"], "worker_active_release_pointer_v1")
        for key in ("node_id", "release_dir", "package_hash", "source_hash", "manifest_identity_hash",
                    "task_pinned_manifest_identity_hash", "activation_nonce"):
            self.assertEqual(active[key], self.pending(100)[key])

    def test_continuous_updates_have_linear_history_not_recursive_current(self):
        for number in range(100, 130):
            self.activate(number)
            self.assertLess(self.path.stat().st_size, 1500)
        history = list((self.work / "worker_release_history").glob("*.json"))
        self.assertEqual(len(history), 30)
        self.assertEqual(sum(p.stat().st_size > 65536 for p in history), 1)
        for expected in reversed(range(100, 129)):
            restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))
            self.assertEqual(restored["worker_version"], str(expected))
            self.assertLess(self.path.stat().st_size, 65536)
        restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))
        self.assertEqual(restored["worker_version"], "69")
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)

    def test_explicit_legacy_migration_and_full_rollback_chain(self):
        migrated = lifecycle.migrate_active_pointer(self.work, lifecycle._sha(self.raw))
        self.assertEqual(migrated["worker_version"], "69")
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)
        for number in reversed(range(69)):
            restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))
            self.assertEqual(restored["worker_version"], str(number))
        restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))
        self.assertEqual(restored["worker_version"], "initial")
        self.assertNotIn("previous_release_ref", restored)

    def test_crash_after_archive_before_current_replace_is_recoverable(self):
        real = lifecycle._atomic
        def fail(path, raw):
            if path == self.path:
                raise OSError("crash before publication")
            real(path, raw)
        with mock.patch.object(lifecycle, "_atomic", side_effect=fail):
            with self.assertRaises(OSError):
                self.activate()
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)
        self.activate()
        self.assertLess(self.path.stat().st_size, 65536)

    def test_crash_after_current_replace_reentry_does_not_grow_chain(self):
        real = lifecycle._atomic
        def fail(path, raw):
            real(path, raw)
            if path == self.path:
                raise OSError("crash after publication")
        with mock.patch.object(lifecycle, "_atomic", side_effect=fail):
            with self.assertRaises(OSError):
                self.activate()
        before = self.path.read_bytes()
        count = len(list((self.work / "worker_release_history").glob("*.json")))
        self.activate()
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(count, len(list((self.work / "worker_release_history").glob("*.json"))))

    def test_history_tamper_missing_reference_and_path_escape_fail_closed(self):
        active = self.activate()
        original = self.path.read_bytes()
        history = self.archive(self.raw)
        history.write_bytes(self.raw + b"x")
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.rollback_pointer(self.work, lifecycle._sha(original))
        self.assertEqual(self.path.read_bytes(), original)
        history.unlink()
        with self.assertRaises(FileNotFoundError):
            self.activate(101)
        bad = copy.deepcopy(active)
        bad["previous_release_ref"]["sha256"] = "../../private"
        self.path.write_bytes(lifecycle._encoded(bad))
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))

    def test_corrupt_legacy_and_wrong_preimage_never_silently_fallback(self):
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.migrate_active_pointer(self.work, "0" * 64)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.path.write_bytes(b"{bad")
        with self.assertRaises(ValueError):
            self.activate()
        self.assertEqual(self.path.read_bytes(), b"{bad")

    def test_nonce_reuse_for_different_release_is_refused(self):
        self.activate()
        other = self.pending(100)
        other["source_hash"] = "d" * 64
        before = self.path.read_bytes()
        with self.assertRaises(lifecycle.CustodyError):
            lifecycle.activate_pointer(self.work, other, {}, "later")
        self.assertEqual(self.path.read_bytes(), before)

    def test_same_nonce_legacy_pointer_is_compacted_without_extra_activation(self):
        active = lifecycle.activate_pointer(self.work, self.pending(69), {}, "later")
        self.assertEqual(active["worker_version"], "69")
        self.assertEqual(active["activation_nonce"], "nonce-69")
        self.assertEqual(active["previous_release_ref"]["legacy_depth"], 1)
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)
        self.assertLess(self.path.stat().st_size, 65536)
        self.assertEqual(lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))["worker_version"], "68")

    def test_missing_initial_pointer_uses_exact_fallback_not_corrupt_fallback(self):
        self.path.unlink()
        fallback = {"release_dir": "C:/initial", "worker_version": "initial", "source_hash": "e" * 64}
        lifecycle.activate_pointer(self.work, self.pending(100), fallback, "now")
        restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(self.path.read_bytes()))
        self.assertEqual(restored, fallback)

    def test_archive_write_failure_leaves_original_pointer_untouched(self):
        with mock.patch.object(lifecycle, "_immutable", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.activate()
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_invalid_pending_and_size_caps_preserve_current(self):
        for pending in (dict(self.pending(100), previous_release={}),
                        dict(self.pending(100), activation_nonce=""),
                        dict(self.pending(100), huge="x" * 65536)):
            with self.assertRaises(lifecycle.CustodyError):
                lifecycle.activate_pointer(self.work, pending, {}, "now")
            self.assertEqual(self.path.read_bytes(), self.raw)

    def test_symlink_hardlink_and_directory_current_refused(self):
        self.path.unlink()
        target = self.work / "outside.json"
        target.write_bytes(self.raw)
        self.path.symlink_to(target)
        with self.assertRaises(lifecycle.CustodyError):
            self.activate()
        self.path.unlink()
        os.link(target, self.path)
        with self.assertRaises(lifecycle.CustodyError):
            self.activate()
        self.path.unlink()
        self.path.mkdir()
        with self.assertRaises(lifecycle.CustodyError):
            self.activate()
        self.assertEqual(target.read_bytes(), self.raw)

    def test_actual_worker_handoff_and_pending_write_crash(self):
        release = self.work / "new-release"
        release.mkdir()
        (release / "local_worker_client.py").write_bytes(b"fixture-source")
        pending = dict(self.pending(100), release_dir=str(release), source_hash=lifecycle._sha(b"fixture-source"))
        pending_path = self.work / "pending_worker_release.json"
        pending_path.write_bytes(lifecycle._encoded(pending))
        ns = extracted("_activate_staged_release_and_handoff")
        worker = SimpleNamespace(work_dir=self.work, _runtime_source_hash="old", _startup_owner="task_scheduler_worker_host")
        activate = ns["_activate_staged_release_and_handoff"]
        ns["atomic_write_json"] = mock.Mock(side_effect=OSError("crash writing pending"))
        with self.assertRaises(OSError):
            activate(worker)
        before = self.path.read_bytes()
        ns["atomic_write_json"] = lambda p, d: lifecycle._atomic(p, lifecycle._encoded(d))
        result = activate(worker)
        self.assertTrue(result["ok"])
        self.assertEqual(result["restart_owner"], "task_scheduler_worker_host")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(json.loads(pending_path.read_bytes())["status"], "ACTIVATING")

    def test_actual_worker_failed_migration_host_rolls_back_bounded_pointer(self):
        release = self.work / "new-release"
        release.mkdir()
        (release / "local_worker_client.py").write_bytes(b"fixture-source")
        pending = dict(self.pending(100), release_dir=str(release), source_hash=lifecycle._sha(b"fixture-source"))
        pending_path = self.work / "pending_worker_release.json"
        pending_path.write_bytes(lifecycle._encoded(pending))
        ns = extracted("_activate_staged_release_and_handoff")
        ns["platform"] = SimpleNamespace(system=lambda: "Linux")
        host = SimpleNamespace(pid=123, returncode=1, poll=lambda: 1)
        ns["subprocess"] = SimpleNamespace(Popen=mock.Mock(return_value=host), DEVNULL=-3)
        worker = SimpleNamespace(work_dir=self.work, _runtime_source_hash="old", _startup_owner="legacy",
                                 node_id="local-01", config_path=self.work / "fixture-config.json")
        result = ns["_activate_staged_release_and_handoff"](worker)
        self.assertFalse(result["ok"])
        self.assertTrue(result["active_pointer_rolled_back"])
        restored = json.loads(self.path.read_bytes())
        self.assertEqual(restored["worker_version"], "69")
        self.assertLess(self.path.stat().st_size, 65536)
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)
        self.assertEqual(json.loads(pending_path.read_bytes())["status"], "STAGED_HANDOFF_RETRY")

    def test_existing_host_reads_top_level_and_recovery_includes_history(self):
        host = (ROOT / "runtime/worker/WorkerHost.ps1").read_text()
        self.assertIn("$Pointer.release_dir", host)
        self.assertIn("$Pointer.activation_nonce", host)
        self.assertNotIn("previous_release", host)
        recovery = (ROOT / "runtime/worker/Recover-QuantFabricWorker.ps1").read_text()
        call = recovery.index("        Copy-LifecyclePreimage $Relative")
        self.assertLess(call, recovery.index("[IO.File]::WriteAllText($PointerPath"))
        for relative in (r"work\worker_release_history", r"work\pending_worker_release.json", r"outbox\results"):
            self.assertIn('"' + relative + '"', recovery)
        self.assertIn("[IO.FileAttributes]::ReparsePoint", recovery)
        self.assertIn("(Get-Sha256 $Current.FullName) -ne (Get-Sha256 $Target)", recovery)
        self.assertIn("Get-ChildItem -Path $BackupDir -File -Recurse", recovery)

    def test_minimum_recovery_set_restores_hash_referenced_chain(self):
        # Filesystem replay of the fixed copy/Restore-Preimage contract, not a
        # claim to have executed PowerShell on this non-Windows test host.
        import shutil
        self.activate()
        expected = self.path.read_bytes()
        backup = self.work / "backup"
        backup.mkdir()
        shutil.copy2(self.path, backup / self.path.name)
        shutil.copytree(self.work / "worker_release_history", backup / "worker_release_history")
        self.activate(101)
        for source in backup.rglob("*"):
            if source.is_file():
                target = self.work / source.relative_to(backup)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        self.assertEqual(self.path.read_bytes(), expected)
        restored = lifecycle.rollback_pointer(self.work, lifecycle._sha(expected))
        self.assertEqual(restored["worker_version"], "69")
        self.assertEqual(self.archive(self.raw).read_bytes(), self.raw)


if __name__ == "__main__":
    unittest.main()
