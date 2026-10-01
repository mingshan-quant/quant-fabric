"""Offline transport tests. All scratch files stay beside this test module."""

import contextlib
import copy
import io
import json
import multiprocessing
import os
from pathlib import Path
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import jev_transport as jt


ROOT = Path(__file__).resolve().parent
FAKE_KEY = "offline-test-token-not-a-real-credential"
REQUEST = {
    "model": jt.MODEL,
    "state": {"text": "synthetic transport test"},
    "questions": {"q": {"type": "choice", "instructions": "Pick a label.",
                         "criteria": {"a": None, "b": "Other"}}},
}
RESPONSE = {
    "model": jt.MODEL,
    "answers": {"q": {"type": "choice", "choice": "a", "confidence": 0.6,
                       "probabilities": {"a": 0.8, "b": 0.2}}},
    "usage": {"input_tokens": 300, "output_tokens": 17},
}
RAW = json.dumps(RESPONSE, indent=2).encode()


class FakeResponse:
    def __init__(self, raw=RAW, status=200, headers=None, chunk=8192):
        self.raw = raw
        self.status = status
        self.headers = headers or {}
        self.offset = 0
        self.reads = 0
        self.closed = False
        self.chunk = chunk

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read1(self, size):
        self.reads += 1
        piece = self.raw[self.offset:self.offset + min(size, self.chunk)]
        self.offset += len(piece)
        return piece

    def close(self):
        self.closed = True

    def isclosed(self):
        return self.closed


class WireSocket:
    """In-memory socket with the HTTP file/socket close lifetime relationship."""

    def __init__(self, wire):
        self.stream = io.BytesIO(wire)
        self.closed = False

    def makefile(self, mode):
        return self.stream

    def sendall(self, data):
        pass

    def settimeout(self, value):
        if self.closed and self.stream.closed:
            raise OSError("closed socket")

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, response, before_send=None, error=None):
        self.response = response
        self.before_send = before_send
        self.error = error
        self.sock = mock.Mock()
        self.sent = []
        self.closed = False
        self.debuglevel = None

    def connect(self):
        pass

    def set_debuglevel(self, level):
        self.debuglevel = level

    def request(self, method, path, body, headers):
        if self.before_send:
            self.before_send()
        self.sent.append((method, path, body, headers))
        if self.error:
            raise self.error

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


def process_call(request, state, key, counter, ready, blocked, release, results, budget):
    def before_send():
        with counter.get_lock():
            counter.value += 1
        ready.set()
        if not release.wait(10):
            raise RuntimeError("test synchronization failed")

    connection = FakeConnection(FakeResponse(), before_send=before_send)
    real_flock = jt.fcntl.flock

    def observe_lock(fd, flags):
        try:
            return real_flock(fd, flags)
        except BlockingIOError:
            blocked.set()
            raise

    with mock.patch.object(jt.fcntl, "flock", side_effect=observe_lock):
        with mock.patch.object(jt.http.client, "HTTPSConnection", return_value=connection):
            results.put(jt.run(request, state, key, budget))


def crash_call(request, state, key, after_save):
    def die():
        os._exit(73)

    connection = FakeConnection(FakeResponse(), before_send=None if after_save else die)
    original = jt.Journal.save_response

    def save_then_die(self, identity, raw):
        original(self, identity, raw)
        die()

    with mock.patch.object(jt.http.client, "HTTPSConnection", return_value=connection):
        if after_save:
            with mock.patch.object(jt.Journal, "save_response", save_then_die):
                jt.run(request, state, key)
        else:
            jt.run(request, state, key)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".offline-test-", dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.request = self.root / "request.json"
        self.key = self.root / "key"
        self.key.write_text(FAKE_KEY + "\n")
        self.key.chmod(0o600)
        self.state = self.root / "state"
        self.write_request()
        # Even an accidental escape from the fake HTTP layer cannot reach a network.
        self.network_guard = mock.patch.object(socket, "create_connection",
                                              side_effect=AssertionError("NETWORK FORBIDDEN"))
        self.network_guard.start()
        self.addCleanup(self.network_guard.stop)

    def write_request(self, value=None):
        self.request.write_text(json.dumps(REQUEST if value is None else value))

    def call(self, response=None, error=None, before_send=None, budget="0.10"):
        connection = FakeConnection(response or FakeResponse(), before_send, error)
        with mock.patch.object(jt.http.client, "HTTPSConnection", return_value=connection) as factory:
            result = jt.run(self.request, self.state, self.key, budget)
        return result, connection, factory

    def records(self):
        return [json.loads(line) for line in (self.state / "ledger.jsonl").read_bytes().splitlines()]

    def assert_no_key(self, output):
        self.assertNotIn(FAKE_KEY, output)
        self.assertNotIn("Authorization", output)
        self.assertNotIn("Traceback", output)

    def test_success_exact_wire_tls_durable_reservation_and_raw_cache(self):
        durable = []

        def before_send():
            records = self.records()
            self.assertEqual([r["kind"] for r in records], ["policy", "reserve"])
            self.assertEqual(records[1]["reserved_nano_usd"], 2_688_000)
            self.assertIn(("ledger.jsonl", "reserve"), durable)
            self.assertIn(("lock", records[1]["digest"]), durable)

        fsync = os.fsync

        def observe_fsync(fd):
            fsync(fd)
            for name in ("ledger.jsonl", "lock"):
                path = self.state / name
                if path.exists() and path.stat().st_ino == os.fstat(fd).st_ino:
                    raw = path.read_bytes()
                    if name == "ledger.jsonl":
                        durable.append((name, json.loads(raw.splitlines()[-1])["kind"]))
                    else:
                        durable.append((name, raw.splitlines()[-1].decode()))

        with mock.patch.object(jt.os, "fsync", side_effect=observe_fsync) as synced:
            result, conn, factory = self.call(before_send=before_send)
        self.assertEqual(result["status"], "success")
        self.assertGreaterEqual(synced.call_count, 8)
        self.assertEqual(result["reserved_usd_total"], "0.002688000")
        self.assertEqual(result["estimated_cost_usd"], "0.000012600")
        self.assertEqual((self.state / result["response_file"]).read_bytes(), RAW)
        self.assertEqual((self.state / result["response_file"]).stat().st_mode & 0o777, 0o400)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.state / "ledger.jsonl").stat().st_mode & 0o777, 0o600)
        self.assertEqual(factory.call_args.args, ("api.typesafe.ai",))
        context = factory.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(factory.call_args.kwargs["port"], 443)
        self.assertEqual(conn.debuglevel, 0)
        method, path, body, headers = conn.sent[0]
        self.assertEqual((method, path), ("POST", "/v1/systemone"))
        self.assertEqual(json.loads(body), REQUEST)
        self.assertEqual(headers["Authorization"], "Bearer " + FAKE_KEY)
        self.assertTrue(conn.closed)
        self.assertTrue(conn.response.closed)
        self.assert_no_key(json.dumps(result) + (self.state / "ledger.jsonl").read_text())

    def test_cache_restart_without_key_and_canonical_order(self):
        first, _, _ = self.call()
        before = (self.state / "ledger.jsonl").read_bytes()
        self.key.unlink()
        self.request.write_text(json.dumps(REQUEST, indent=4, sort_keys=True))
        second, _, factory = self.call()
        self.assertEqual(second["status"], "cached")
        self.assertEqual(first["response_file"], second["response_file"])
        factory.assert_not_called()
        self.assertEqual(before, (self.state / "ledger.jsonl").read_bytes())

    def test_tls_keylog_and_proxy_environment_cannot_leak_credentials(self):
        keylog = self.root / "forbidden-tls-keylog"
        with mock.patch.dict(os.environ, {"SSLKEYLOGFILE": str(keylog),
                                         "HTTPS_PROXY": "http://attacker.invalid:8000"}):
            result, _, factory = self.call()
        self.assertEqual(result["status"], "success")
        self.assertFalse(keylog.exists())
        context = factory.call_args.kwargs["context"]
        self.assertIsNone(context.keylog_filename)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(factory.call_args.args, (jt.HOST,))

    def test_real_stdlib_parser_content_length_chunked_and_close_delimited(self):
        bodies = [
            (b"Content-Length: " + str(len(RAW)).encode() + b"\r\n", RAW),
            (b"Transfer-Encoding: chunked\r\n",
             format(len(RAW), "x").encode() + b"\r\n" + RAW + b"\r\n0\r\n\r\n"),
            (b"", RAW),
        ]
        for index, (headers, body) in enumerate(bodies):
            with self.subTest(index=index):
                self.state = self.root / ("wire-" + str(index))
                wire = b"HTTP/1.1 200 OK\r\nConnection: close\r\n" + headers + b"\r\n" + body

                def connect(connection):
                    connection.sock = WireSocket(wire)

                with mock.patch.object(jt.http.client.HTTPSConnection, "connect", connect):
                    result = jt.run(self.request, self.state, self.key)
                self.assertEqual(result["status"], "success", result)
                self.assertEqual((self.state / result["response_file"]).read_bytes(), RAW)

    def test_cache_key_covers_endpoint_model_prompt_and_state(self):
        _, _, original = jt.validate_request(json.dumps(REQUEST).encode())
        for section in ("state", "questions"):
            request = copy.deepcopy(REQUEST)
            if section == "state":
                request[section]["text"] += " change"
            else:
                request[section]["q"]["instructions"] += " change"
            self.assertNotEqual(original, jt.validate_request(json.dumps(request).encode())[2])
        with mock.patch.object(jt, "ENDPOINT", "https://example.invalid"):
            self.assertNotEqual(original, jt.validate_request(json.dumps(REQUEST).encode())[2])
        with mock.patch.object(jt, "MODEL", "jev-test-pinned"):
            request = dict(REQUEST, model="jev-test-pinned")
            self.assertNotEqual(original, jt.validate_request(json.dumps(request).encode())[2])

    def test_process_concurrency_same_request_makes_one_call(self):
        results, count = self.concurrent(same=True)
        self.assertEqual(count, 1)
        self.assertEqual(sorted(r["status"] for r in results), ["cached", "success"])
        self.assertEqual(len(self.records()), 3)

    def test_concurrent_distinct_requests_enforce_shared_budget(self):
        results, count = self.concurrent(same=False, budget="0.002688")
        self.assertEqual(count, 1)
        self.assertEqual(sorted(r["status"] for r in results), ["denied", "success"])

    def concurrent(self, same, budget="0.10"):
        ctx = multiprocessing.get_context("fork")
        counter, ready, blocked, release = ctx.Value("i", 0), ctx.Event(), ctx.Event(), ctx.Event()
        results = ctx.Queue()
        other = self.root / "other.json"
        other.write_text(json.dumps(dict(REQUEST, state="different")))
        common = (str(self.state), str(self.key), counter, ready, blocked, release, results, budget)
        first = ctx.Process(target=process_call, args=(str(self.request), *common))
        second = ctx.Process(target=process_call,
                             args=(str(self.request if same else other), *common))
        try:
            first.start()
            self.assertTrue(ready.wait(10))
            second.start()
            self.assertTrue(blocked.wait(10))
            release.set()
            received = [results.get(timeout=15), results.get(timeout=15)]
            first.join(10)
            second.join(10)
            self.assertEqual((first.exitcode, second.exitcode), (0, 0))
            return received, counter.value
        finally:
            for process in (first, second):
                if process.is_alive():
                    process.kill()
                    process.join(5)
            results.close()
            results.join_thread()

    def test_budget_and_request_count_never_replenished_by_low_usage(self):
        for number in range(32):
            self.write_request(dict(REQUEST, state=str(number)))
            self.assertEqual(self.call()[0]["status"], "success")
        self.write_request(dict(REQUEST, state="one more"))
        result, _, factory = self.call()
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["reserved_usd_total"], "0.086016000")
        factory.assert_not_called()
        self.assertEqual(len([r for r in self.records() if r["kind"] == "reserve"]), 32)

    def test_lower_budget_and_invalid_budget(self):
        result, _, factory = self.call(budget="0.002687999")
        self.assertEqual(result["status"], "denied")
        factory.assert_not_called()
        for value in ("5", "0.100000001", "-1", "0", "NaN", "Infinity", "0.0000000001"):
            with self.subTest(value=value):
                result, _, factory = self.call(budget=value)
                self.assertEqual(result["code"], "invalid_budget")
                factory.assert_not_called()

    def test_existing_policy_cannot_be_raised_or_silently_changed(self):
        self.call(budget="0.01")
        self.write_request(dict(REQUEST, state="different"))
        result, _, factory = self.call(budget="0.10")
        self.assertEqual(result["code"], "policy_mismatch")
        factory.assert_not_called()

    def test_401_429_529_unknown_status_and_redirect_do_not_read_body_or_retry(self):
        for status in (401, 429, 529, 599, 301, 302, 303, 307, 308):
            with self.subTest(status=status):
                self.state = self.root / ("status-" + str(status))
                response = FakeResponse(("Authorization Bearer " + FAKE_KEY).encode(), status,
                                        {"Location": "https://attacker.invalid/collect"})
                result, conn, _ = self.call(response)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["http_status"], status)
                self.assertEqual(response.reads, 0)
                self.assertEqual(len(conn.sent), 1)
                self.assertEqual(result["reserved_usd_total"], "0.002688000")
                replay, _, factory = self.call()
                self.assertEqual(replay["status"], "failed")
                factory.assert_not_called()
                self.assert_no_key(json.dumps(result) + (self.state / "ledger.jsonl").read_text())

    def test_timeout_network_unknown_errors_and_interruptions_remain_reserved(self):
        errors = [TimeoutError(FAKE_KEY), OSError(FAKE_KEY),
                  jt.http.client.RemoteDisconnected(FAKE_KEY), RuntimeError(FAKE_KEY),
                  KeyboardInterrupt(FAKE_KEY), jt.Interrupted(), SystemExit(9)]
        codes = ["timeout", "transport_error", "transport_error", "unexpected_error",
                 "interrupted", "interrupted", "interrupted"]
        for index, (error, code) in enumerate(zip(errors, codes)):
            with self.subTest(code=code, index=index):
                self.state = self.root / str(index)
                stdout, stderr = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    result, _, _ = self.call(error=error)
                self.assertEqual(result["status"], "uncertain")
                self.assertEqual(result["code"], code)
                self.assertEqual(result["reserved_usd_total"], "0.002688000")
                _, _, factory = self.call()
                factory.assert_not_called()
                self.assert_no_key(stdout.getvalue() + stderr.getvalue()
                                   + json.dumps(result) + (self.state / "ledger.jsonl").read_text())

    def test_kill_and_crash_after_response_write_return_uncertain_not_cached(self):
        for after_save in (False, True):
            with self.subTest(after_save=after_save):
                self.state = self.root / str(after_save)
                process = multiprocessing.get_context("fork").Process(
                    target=crash_call,
                    args=(str(self.request), str(self.state), str(self.key), after_save))
                process.start()
                process.join(10)
                if process.is_alive():
                    process.kill()
                    process.join(5)
                    self.fail("crash test hung")
                self.assertEqual(process.exitcode, 73)
                self.assertEqual([r["kind"] for r in self.records()], ["policy", "reserve"])
                result, _, factory = self.call()
                self.assertEqual(result["status"], "uncertain")
                self.assertEqual(result["code"], "stale_pending")
                self.assertEqual(result["reserved_usd_total"], "0.002688000")
                factory.assert_not_called()
                self.assertEqual(len(self.records()), 3)

    def test_sigterm_cli_receipt(self):
        connection = FakeConnection(FakeResponse(), before_send=lambda: os.kill(os.getpid(), signal.SIGTERM))
        stdout = io.StringIO()
        with mock.patch.object(jt.http.client, "HTTPSConnection", return_value=connection):
            with contextlib.redirect_stdout(stdout):
                exit_code = jt.main(["--request", str(self.request), "--state-dir", str(self.state),
                                     "--key-file", str(self.key)])
        self.assertEqual(exit_code, 2)
        self.assertEqual(json.loads(stdout.getvalue())["code"], "interrupted")
        self.assertEqual(self.records()[-1]["code"], "interrupted")

    def test_invalid_request_schema_model_and_json(self):
        cases = [[], {}, dict(REQUEST, model="jev-latest"), dict(REQUEST, state=None),
                 dict(REQUEST, questions={}), dict(REQUEST, extra=True)]
        for field, value in (("type", "noul"), ("instructions", True), ("criteria", {}),
                             ("criteria", {"a": None}), ("criteria", {"a": 7, "b": None}),
                             ("criteria", {str(i): None for i in range(256)})):
            request = copy.deepcopy(REQUEST)
            request["questions"]["q"][field] = value
            cases.append(request)
        for value in cases:
            with self.subTest(value=value):
                self.write_request(value)
                result, _, factory = self.call()
                self.assertEqual(result["status"], "error")
                factory.assert_not_called()
        for raw in (b'{"state":1,"state":2}', b'NaN', b'{', b'"\xff"',
                    b'{"state":1e999}', b'"\\ud800"'):
            self.request.write_bytes(raw)
            self.assertEqual(self.call()[0]["code"], "invalid_request")
        self.assertFalse(self.state.exists())

    def test_request_byte_limit_and_fifo(self):
        self.request.write_bytes(b" " * (jt.MAX_REQUEST_BYTES + 1))
        result, _, factory = self.call()
        self.assertEqual(result["code"], "request_too_large")
        factory.assert_not_called()
        self.request.unlink()
        os.mkfifo(self.request)
        self.assertEqual(self.call()[0]["code"], "invalid_request_file")

    def test_structured_instructions_unicode_and_multiple_questions(self):
        request = copy.deepcopy(REQUEST)
        request["questions"]["q"]["instructions"] = {"task": ["Choose", "\u6d4b\u8bd5"]}
        request["questions"]["other"] = copy.deepcopy(request["questions"]["q"])
        response = copy.deepcopy(RESPONSE)
        response["answers"]["other"] = copy.deepcopy(response["answers"]["q"])
        self.write_request(request)
        result, _, _ = self.call(FakeResponse(json.dumps(response).encode(), chunk=3))
        self.assertEqual(result["status"], "success")

    def test_response_model_schema_usage_probabilities_and_duplicate_keys(self):
        mutations = [
            ("invalid_model", lambda r: r.update(model="jev-latest")),
            ("invalid_response", lambda r: r.update(extra=FAKE_KEY + "-extra")),
            ("invalid_response", lambda r: r.update(answers={})),
            ("invalid_response", lambda r: r["usage"].update(input_tokens=-1)),
            ("invalid_response", lambda r: r["usage"].update(input_tokens=True)),
            ("invalid_response", lambda r: r["usage"].update(input_tokens=64001)),
            ("invalid_response", lambda r: r["usage"].pop("output_tokens")),
            ("invalid_response", lambda r: r["answers"]["q"].update(choice="missing")),
            ("invalid_response", lambda r: r["answers"]["q"].update(type="noul")),
            ("invalid_probabilities", lambda r: r["answers"]["q"].update(choice="b")),
            ("invalid_probabilities", lambda r: r["answers"]["q"].update(confidence=True)),
            ("invalid_probabilities", lambda r: r["answers"]["q"].update(confidence=1.1)),
        ]
        for probabilities in ({"a": .9, "b": .2}, {"a": -.1, "b": 1.1},
                              {"a": True, "b": 0}, {"a": .8}, {"a": .8, "b": .2, "c": 0}):
            mutations.append(("invalid_probabilities",
                              lambda r, p=probabilities: r["answers"]["q"].update(probabilities=p)))
        for index, (code, mutate) in enumerate(mutations):
            with self.subTest(index=index):
                self.state = self.root / ("invalid-" + str(index))
                value = copy.deepcopy(RESPONSE)
                mutate(value)
                raw = json.dumps(value).encode()
                result, _, _ = self.call(FakeResponse(raw))
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["code"], "credential_echo" if FAKE_KEY.encode() in raw else code)
                self.assertEqual(result["reserved_usd_total"], "0.002688000")
                self.assertEqual(list(self.state.glob("*.json")), [])
                _, _, factory = self.call()
                factory.assert_not_called()
        for index, raw in enumerate((b"not JSON", b'{"model":1,"model":2}',
                                     b'{"value":NaN}', b'{"value":1e999}')):
            self.state = self.root / ("badjson-" + str(index))
            self.assertEqual(self.call(FakeResponse(raw))[0]["code"], "invalid_response")

    def test_response_bounds_content_length_encoding_and_deadline(self):
        cases = [
            (FakeResponse(b"x" * (jt.MAX_RESPONSE_BYTES + 1)), "response_too_large"),
            (FakeResponse(headers={"Content-Length": str(jt.MAX_RESPONSE_BYTES + 1)}), "response_too_large"),
            (FakeResponse(headers={"Content-Length": "garbage"}), "invalid_response"),
            (FakeResponse(headers={"Content-Length": str(len(RAW) + 1)}), "invalid_response"),
            (FakeResponse(headers={"Content-Encoding": "gzip"}), "response_encoding"),
        ]
        for index, (response, code) in enumerate(cases):
            self.state = self.root / ("bounds-" + str(index))
            result, _, _ = self.call(response)
            self.assertEqual(result["code"], code)
        with mock.patch.object(jt.time, "monotonic", return_value=100):
            with self.assertRaises(TimeoutError):
                jt._remaining(99)

    def test_key_permissions_symlink_parent_hardlink_and_injection(self):
        for mode in (0o644, 0o640, 0o400, 0o660):
            self.key.chmod(mode)
            result, _, factory = self.call()
            self.assertEqual(result["code"], "invalid_keyfile")
            factory.assert_not_called()
        self.key.chmod(0o600)
        real = self.root / "real-key"
        self.key.rename(real)
        self.key.symlink_to(real)
        self.assertEqual(self.call()[0]["code"], "invalid_keyfile")
        self.key.unlink()
        os.link(real, self.key)
        self.assertEqual(self.call()[0]["code"], "invalid_keyfile")
        self.key.unlink()
        real.rename(self.key)
        link = self.root / "parent-link"
        link.symlink_to(self.root, target_is_directory=True)
        original = self.key
        self.key = link / "key"
        self.assertEqual(self.call()[0]["code"], "invalid_keyfile")
        self.key = original
        for value in ("", "key\r\nX-Header: leak", "key space", "x" * 4097):
            self.key.write_text(value)
            self.assertEqual(self.call()[0]["code"], "invalid_keyfile")
        self.assertEqual([r["kind"] for r in self.records()], ["policy"])

    def test_keyfile_fifo_and_wrong_owner(self):
        self.key.unlink()
        os.mkfifo(self.key, 0o600)
        self.assertEqual(self.call()[0]["code"], "invalid_keyfile")
        self.key.unlink()
        self.key.write_text(FAKE_KEY)
        self.key.chmod(0o600)
        with mock.patch.object(jt.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaises(jt.SafeError):
                jt._key(self.key)

    def test_credential_cannot_be_in_request_or_success_body(self):
        self.write_request(dict(REQUEST, state=FAKE_KEY))
        result, _, factory = self.call()
        self.assertEqual(result["code"], "credential_in_request")
        factory.assert_not_called()
        self.write_request()
        response = dict(RESPONSE, echoed=FAKE_KEY)
        result, _, _ = self.call(FakeResponse(json.dumps(response).encode()))
        self.assertEqual(result["code"], "credential_echo")
        self.assert_no_key((self.state / "ledger.jsonl").read_text())
        self.assertEqual(list(self.state.glob("*.json")), [])

    def test_ledger_truncation_bitflip_missing_and_cache_corruption_fail_closed(self):
        for variant in ("torn", "bitflip", "missing", "empty", "raw", "raw_missing", "raw_mode",
                        "whole_tail", "witness_tail"):
            with self.subTest(variant=variant):
                self.state = self.root / variant
                result, _, _ = self.call()
                ledger = self.state / "ledger.jsonl"
                cached = self.state / result["response_file"]
                if variant == "torn":
                    with ledger.open("ab") as out:
                        out.write(b'{"torn":')
                elif variant == "bitflip":
                    ledger.write_bytes(ledger.read_bytes().replace(b'"attempt":1', b'"attempt":2', 1))
                elif variant == "missing":
                    ledger.unlink()
                elif variant == "empty":
                    ledger.write_bytes(b"")
                elif variant == "raw":
                    cached.chmod(0o600)
                    cached.write_bytes(b"{}")
                    cached.chmod(0o400)
                elif variant == "raw_missing":
                    cached.unlink()
                elif variant == "whole_tail":
                    ledger.write_bytes(ledger.read_bytes().splitlines(keepends=True)[0])
                elif variant == "witness_tail":
                    witness = self.state / "lock"
                    witness.write_bytes(witness.read_bytes().splitlines(keepends=True)[0])
                else:
                    cached.chmod(0o600)
                result, _, factory = self.call()
                self.assertEqual(result["code"], "state_corrupt")
                factory.assert_not_called()

    def test_corrupt_ledger_with_valid_hash_but_illegal_transition(self):
        self.call()
        records = self.records()
        records[-1]["attempt"] = 2
        records[-1]["digest"] = jt._sha(jt._canonical({k: v for k, v in records[-1].items() if k != "digest"}))
        (self.state / "ledger.jsonl").write_bytes(b"".join(jt._canonical(r) + b"\n" for r in records))
        result, _, factory = self.call()
        self.assertEqual(result["code"], "state_corrupt")
        factory.assert_not_called()

    def test_witness_sync_failure_after_reserve_fails_closed_before_http(self):
        self.key.chmod(0o644)
        self.call()  # Initialize a valid policy without an attempt.
        self.key.chmod(0o600)
        original = jt._write
        witness_inode = (self.state / "lock").stat().st_ino

        def fail_witness(fd, raw):
            if os.fstat(fd).st_ino == witness_inode:
                raise OSError(FAKE_KEY)
            return original(fd, raw)

        with mock.patch.object(jt, "_write", fail_witness):
            result, _, factory = self.call()
        self.assertEqual(result["code"], "local_error")
        factory.assert_not_called()
        result, _, factory = self.call()
        self.assertEqual(result["code"], "state_corrupt")
        factory.assert_not_called()

    def test_response_and_ledger_symlinks_are_rejected(self):
        for variant in ("ledger", "response"):
            self.state = self.root / variant
            result, _, _ = self.call()
            path = self.state / ("ledger.jsonl" if variant == "ledger" else result["response_file"])
            real = self.root / (variant + "-target")
            path.rename(real)
            original = real.read_bytes()
            path.symlink_to(real)
            result, _, factory = self.call()
            self.assertEqual(result["code"], "state_corrupt")
            factory.assert_not_called()
            self.assertEqual(real.read_bytes(), original)

    def test_state_symlink_permissions_and_lock_timeout(self):
        target = self.root / "target"
        target.mkdir(mode=0o700)
        self.state.symlink_to(target, target_is_directory=True)
        self.assertEqual(self.call()[0]["status"], "error")
        self.state.unlink()
        self.state.mkdir(mode=0o755)
        self.assertEqual(self.call()[0]["code"], "unsafe_state_directory")
        self.state.chmod(0o700)
        with mock.patch.object(jt.fcntl, "flock", side_effect=BlockingIOError()):
            with mock.patch.object(jt, "LOCK_TIMEOUT_SECONDS", 0):
                self.assertEqual(self.call()[0]["code"], "lock_timeout")

    def test_reserve_sync_failure_never_sends(self):
        original = jt.Journal.append

        def fail_reserve(self, payload):
            if payload["kind"] == "reserve":
                raise OSError(FAKE_KEY)
            return original(self, payload)

        with mock.patch.object(jt.Journal, "append", fail_reserve):
            result, _, factory = self.call()
        self.assertEqual(result["code"], "local_error")
        factory.assert_not_called()
        self.assert_no_key(json.dumps(result))

    def test_response_or_finish_persistence_failure_never_resends(self):
        with mock.patch.object(jt.Journal, "save_response", side_effect=OSError(FAKE_KEY)):
            result, _, _ = self.call()
        self.assertEqual(result["code"], "persistence_error")
        _, _, factory = self.call()
        factory.assert_not_called()
        self.state = self.root / "finish-failure"
        original = jt.Journal.append

        def fail_finish(self, payload):
            if payload["kind"] == "finish":
                raise OSError(FAKE_KEY)
            return original(self, payload)

        with mock.patch.object(jt.Journal, "append", fail_finish):
            result, _, _ = self.call()
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["code"], "persistence_error")
        result, _, factory = self.call()
        self.assertEqual(result["code"], "stale_pending")
        factory.assert_not_called()

    def test_cli_fresh_process_cache_and_sanitized_errors(self):
        self.call()
        self.key.unlink()
        argv = [sys.executable, "-B", str(ROOT / "jev_transport.py"), "--request", str(self.request),
                "--state-dir", str(self.state), "--key-file", str(self.key)]
        process = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(json.loads(process.stdout)["status"], "cached")
        self.assertEqual(process.stderr, "")
        process = subprocess.run(argv + ["--unknown", FAKE_KEY], capture_output=True,
                                 text=True, timeout=10)
        self.assertEqual(process.returncode, 2)
        self.assertEqual(json.loads(process.stdout)["code"], "invalid_arguments")
        self.assert_no_key(process.stdout + process.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
