#!/usr/bin/env python3
"""Bounded, at-most-once local TypeSafe Choice transport (Python stdlib/POSIX)."""

import argparse
import contextlib
import decimal
import fcntl
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import signal
import ssl
import stat
import time


ENDPOINT = "https://api.typesafe.ai/v1/systemone"
HOST = "api.typesafe.ai"
MODEL = "jev-1.13.0"
MAX_REQUEST_BYTES = 16_384
MAX_RESPONSE_BYTES = 262_144
MAX_REQUESTS = 32
MAX_INPUT_TOKENS = 64_000
NANO_USD_PER_TOKEN = 42
RESERVATION_NANO_USD = MAX_INPUT_TOKENS * NANO_USD_PER_TOKEN
MAX_BUDGET_NANO_USD = 100_000_000
MAX_LEDGER_BYTES = 1_048_576
MAX_WITNESS_BYTES = 16_384
TIMEOUT_SECONDS = 20.0
LOCK_TIMEOUT_SECONDS = 30.0
MARKER = b"jev-transport-v1\n"
ZERO_HASH = "0" * 64
HEX = re.compile(r"[0-9a-f]{64}\Z")
FAILURE_CODES = {
    "http_error", "redirect_blocked", "invalid_response", "invalid_model",
    "invalid_probabilities", "response_too_large", "response_encoding",
    "credential_echo",
}
UNCERTAIN_CODES = {
    "timeout", "transport_error", "unexpected_error", "interrupted",
    "persistence_error", "stale_pending",
}


class SafeError(Exception):
    """Only a locally defined code, never a remote error string."""


class Interrupted(BaseException):
    pass


def _fail(code):
    raise SafeError(code)


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _json(raw, code):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                           parse_constant=lambda _: _fail(code))
        _canonical(value)  # Also rejects overflowing floats and lone surrogates.
        return value
    except (ValueError, UnicodeError, RecursionError, TypeError):
        _fail(code)


def _shape(value):
    return type(value) in (str, dict, list)


def _integer(value, minimum=0, maximum=None):
    return (type(value) is int and value >= minimum
            and (maximum is None or value <= maximum))


def _hash_string(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def _usd(nano):
    return format(decimal.Decimal(nano) / 1_000_000_000, ".9f")


def _budget(value):
    try:
        number = decimal.Decimal(value) * 1_000_000_000
        if (not number.is_finite() or number != number.to_integral_value()
                or not 0 < number <= MAX_BUDGET_NANO_USD):
            _fail("invalid_budget")
        return int(number)
    except (decimal.InvalidOperation, TypeError, ValueError):
        _fail("invalid_budget")


def validate_request(raw):
    if not raw or len(raw) > MAX_REQUEST_BYTES:
        _fail("request_too_large")
    request = _json(raw, "invalid_request")
    if type(request) is not dict or set(request) != {"state", "questions", "model"}:
        _fail("invalid_request")
    if request["model"] != MODEL:
        _fail("invalid_request_model")
    if not _shape(request["state"]):
        _fail("invalid_request")
    questions = request["questions"]
    if type(questions) is not dict or not questions:
        _fail("invalid_request")
    for qid, question in questions.items():
        if not qid or type(question) is not dict:
            _fail("invalid_request")
        if set(question) != {"type", "instructions", "criteria"}:
            _fail("invalid_request")
        if question["type"] != "choice" or not _shape(question["instructions"]):
            _fail("invalid_request")
        criteria = question["criteria"]
        if type(criteria) is not dict or not 2 <= len(criteria) <= 255:
            _fail("invalid_request")
        if any(not key or not (_shape(value) or value is None)
               for key, value in criteria.items()):
            _fail("invalid_request")
    wire = _canonical(request)
    if len(wire) > MAX_REQUEST_BYTES:
        _fail("request_too_large")
    identity = {
        "endpoint": ENDPOINT, "model": MODEL,
        "prompt_sha256": _sha(_canonical(questions)),
        "state_sha256": _sha(_canonical(request["state"])),
    }
    return request, wire, _sha(_canonical(identity))


def _probability(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def validate_response(raw, request):
    response = _json(raw, "invalid_response")
    if type(response) is not dict or set(response) != {"model", "answers", "usage"}:
        _fail("invalid_response")
    if response["model"] != MODEL:
        _fail("invalid_model")
    usage = response["usage"]
    if (type(usage) is not dict or set(usage) != {"input_tokens", "output_tokens"}
            or not _integer(usage["input_tokens"], maximum=MAX_INPUT_TOKENS)
            or not _integer(usage["output_tokens"])):
        _fail("invalid_response")
    answers = response["answers"]
    if type(answers) is not dict or set(answers) != set(request["questions"]):
        _fail("invalid_response")
    for qid, question in request["questions"].items():
        answer = answers[qid]
        if (type(answer) is not dict
                or set(answer) != {"type", "choice", "confidence", "probabilities"}
                or answer["type"] != "choice"
                or type(answer["choice"]) is not str
                or answer["choice"] not in question["criteria"]):
            _fail("invalid_response")
        probabilities = answer["probabilities"]
        if (type(probabilities) is not dict
                or set(probabilities) != set(question["criteria"])
                or not all(_probability(p) for p in probabilities.values())
                or not _probability(answer["confidence"])
                or not math.isclose(math.fsum(probabilities.values()), 1.0,
                                    rel_tol=0, abs_tol=1e-6)
                or probabilities[answer["choice"]] < max(probabilities.values())):
            _fail("invalid_probabilities")
    return usage


@contextlib.contextmanager
def _directory(path):
    """Walk with directory FDs; reject symlinks at every path component."""
    path = os.fspath(path)
    if ".." in Path(path).parts:
        _fail("unsafe_path")
    absolute = Path(os.path.abspath(path))
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in absolute.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _file(fd, name, flags, mode=0o600):
    result = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK,
                     mode, dir_fd=fd)
    info = os.fstat(result)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != mode or info.st_nlink != 1):
        os.close(result)
        _fail("unsafe_file")
    return result


def _read(fd, maximum):
    pieces = []
    length = 0
    while length <= maximum:
        piece = os.read(fd, min(8192, maximum + 1 - length))
        if not piece:
            return b"".join(pieces)
        pieces.append(piece)
        length += len(piece)
    _fail("file_too_large")


def _write(fd, raw):
    view = memoryview(raw)
    while view:
        count = os.write(fd, view)
        if count <= 0:
            raise OSError("short write")
        view = view[count:]
    os.fsync(fd)


def _key(path):
    try:
        path = Path(path)
        with _directory(path.parent) as parent:
            fd = _file(parent, path.name, os.O_RDONLY)
            try:
                raw = _read(fd, 4096)
            finally:
                os.close(fd)
        # One optional final newline, never embedded whitespace/header injection.
        value = raw.removesuffix(b"\n")
        if not re.fullmatch(rb"[A-Za-z0-9._~+/=-]{1,4096}", value):
            _fail("invalid_keyfile")
        return value.decode("ascii")
    except (OSError, SafeError, ValueError):
        _fail("invalid_keyfile")


def _policy(budget):
    return {
        "kind": "policy", "version": 1, "endpoint": ENDPOINT, "model": MODEL,
        "budget_nano_usd": budget, "max_requests": MAX_REQUESTS,
        "max_request_bytes": MAX_REQUEST_BYTES,
        "max_response_bytes": MAX_RESPONSE_BYTES,
        "reserved_input_tokens": MAX_INPUT_TOKENS,
        "reservation_nano_usd": RESERVATION_NANO_USD,
        "nano_usd_per_input_token": NANO_USD_PER_TOKEN,
    }


class Journal:
    def __init__(self, directory, fd, witness, budget):
        self.directory = directory
        self.fd = fd
        self.witness = witness
        self.budget = budget
        self.records = []
        self.attempts = {}

    def append(self, payload):
        record = dict(payload, seq=len(self.records),
                      prev=self.records[-1]["digest"] if self.records else ZERO_HASH)
        record["digest"] = _sha(_canonical(record))
        _write(self.fd, _canonical(record) + b"\n")
        # A separate append-only witness detects loss of whole ledger tail rows.
        _write(self.witness, record["digest"].encode("ascii") + b"\n")
        self.records.append(record)

    def load(self):
        self.records = []
        self.attempts = {}
        os.lseek(self.fd, 0, os.SEEK_SET)
        raw = _read(self.fd, MAX_LEDGER_BYTES)
        if not raw or not raw.endswith(b"\n"):
            _fail("state_corrupt")
        previous = ZERO_HASH
        for seq, line in enumerate(raw.splitlines()):
            record = _json(line, "state_corrupt")
            if type(record) is not dict:
                _fail("state_corrupt")
            payload = {k: v for k, v in record.items() if k not in {"seq", "prev", "digest"}}
            unsigned = {k: v for k, v in record.items() if k != "digest"}
            if (type(record.get("seq")) is not int or record["seq"] != seq
                    or record.get("prev") != previous
                    or record.get("digest") != _sha(_canonical(unsigned))):
                _fail("state_corrupt")
            previous = record["digest"]
            if seq == 0:
                if payload != _policy(self.budget):
                    _fail("policy_mismatch")
            else:
                self._check_event(payload)
            self.records.append(record)
        if (len(self.attempts) > MAX_REQUESTS
                or len(self.attempts) * RESERVATION_NANO_USD > self.budget):
            _fail("state_corrupt")
        os.lseek(self.witness, 0, os.SEEK_SET)
        expected = MARKER + b"".join(r["digest"].encode("ascii") + b"\n" for r in self.records)
        if _read(self.witness, MAX_WITNESS_BYTES) != expected:
            _fail("state_corrupt")

    def _check_event(self, event):
        key = event.get("request_sha256")
        if not _hash_string(key):
            _fail("state_corrupt")
        if event.get("kind") == "reserve":
            if (set(event) != {"kind", "request_sha256", "attempt", "reserved_nano_usd", "request_bytes"}
                    or key in self.attempts
                    or not _integer(event["attempt"], 1)
                    or event["attempt"] != len(self.attempts) + 1
                    or event["reserved_nano_usd"] != RESERVATION_NANO_USD
                    or not _integer(event["request_bytes"], 1, MAX_REQUEST_BYTES)):
                _fail("state_corrupt")
            self.attempts[key] = [event, None]
            return
        entry = self.attempts.get(key)
        if (event.get("kind") != "finish" or entry is None or entry[1] is not None
                or type(event.get("attempt")) is not int
                or event["attempt"] != entry[0]["attempt"]):
            _fail("state_corrupt")
        fields = {"kind", "request_sha256", "attempt", "outcome", "code"}
        outcome, code = event.get("outcome"), event.get("code")
        if outcome == "success":
            fields |= {"raw_sha256", "usage", "estimated_cost_nano_usd"}
            usage = event.get("usage")
            if (code != "ok" or not _hash_string(event.get("raw_sha256"))
                    or type(usage) is not dict
                    or set(usage) != {"input_tokens", "output_tokens"}
                    or not _integer(usage["input_tokens"], maximum=MAX_INPUT_TOKENS)
                    or not _integer(usage["output_tokens"])
                    or type(event.get("estimated_cost_nano_usd")) is not int
                    or event["estimated_cost_nano_usd"] != usage["input_tokens"] * NANO_USD_PER_TOKEN):
                _fail("state_corrupt")
            raw = self.read_response(key)
            if _sha(raw) != event["raw_sha256"]:
                _fail("state_corrupt")
        elif outcome == "failed" and code in FAILURE_CODES:
            if code in {"http_error", "redirect_blocked"}:
                fields.add("http_status")
                status_code = event.get("http_status")
                if (not _integer(status_code, 100, 599) or status_code == 200
                        or ((300 <= status_code < 400) != (code == "redirect_blocked"))):
                    _fail("state_corrupt")
        elif outcome != "uncertain" or code not in UNCERTAIN_CODES:
            _fail("state_corrupt")
        if set(event) != fields:
            _fail("state_corrupt")
        entry[1] = event

    def read_response(self, key):
        try:
            fd = _file(self.directory, key + ".json", os.O_RDONLY, 0o400)
            try:
                return _read(fd, MAX_RESPONSE_BYTES)
            finally:
                os.close(fd)
        except (OSError, SafeError):
            _fail("state_corrupt")

    def save_response(self, key, raw):
        fd = _file(self.directory, key + ".json", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        try:
            _write(fd, raw)
            os.fchmod(fd, 0o400)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(self.directory)


@contextlib.contextmanager
def _journal(path, budget):
    path = Path(path)
    with _directory(path.parent) as parent:
        try:
            os.mkdir(path.name, 0o700, dir_fd=parent)
            os.fsync(parent)
        except FileExistsError:
            pass
        directory = os.open(path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=parent)
    lock = ledger = None
    try:
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            _fail("unsafe_state_directory")
        lock = _file(directory, "lock", os.O_RDWR | os.O_APPEND | os.O_CREAT)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    _fail("lock_timeout")
                time.sleep(0.02)
        marker = _read(lock, MAX_WITNESS_BYTES)
        if not marker:
            if set(os.listdir(directory)) != {"lock"}:
                _fail("state_corrupt")
            # Persist an anchor first: a subsequently missing ledger is corruption.
            _write(lock, MARKER)
            os.fsync(directory)
            ledger = _file(directory, "ledger.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_EXCL)
            journal = Journal(directory, ledger, lock, budget)
            journal.append(_policy(budget))
            os.fsync(directory)
        else:
            if not marker.startswith(MARKER):
                _fail("state_corrupt")
            try:
                ledger = _file(directory, "ledger.jsonl", os.O_RDWR | os.O_APPEND)
            except (OSError, SafeError):
                _fail("state_corrupt")
            journal = Journal(directory, ledger, lock, budget)
        journal.load()
        yield journal
    finally:
        if ledger is not None:
            os.close(ledger)
        if lock is not None:
            os.close(lock)
        os.close(directory)


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError()
    return remaining


def _post(wire, key):
    # HTTPSConnection neither follows redirects nor consults proxy/netrc settings.
    # Unlike create_default_context(), this does not honor SSLKEYLOGFILE.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_default_certs()
    connection = http.client.HTTPSConnection(HOST, port=443,
                                              timeout=TIMEOUT_SECONDS, context=context)
    connection.set_debuglevel(0)
    response = None
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        connection.connect()
        sock = connection.sock
        sock.settimeout(_remaining(deadline))
        connection.request("POST", "/v1/systemone", body=wire, headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json", "Accept": "application/json",
            "Accept-Encoding": "identity", "Connection": "close",
        })
        sock.settimeout(_remaining(deadline))
        response = connection.getresponse()
        status_code = response.status
        if not _integer(status_code, 100, 599):
            _fail("invalid_response")
        if 300 <= status_code < 400:
            return {"outcome": "failed", "code": "redirect_blocked", "http_status": status_code}, None
        if status_code != 200:
            return {"outcome": "failed", "code": "http_error", "http_status": status_code}, None
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            _fail("response_encoding")
        content_length = response.getheader("Content-Length")
        if content_length is not None:
            if not re.fullmatch(r"[0-9]{1,9}", content_length):
                _fail("invalid_response")
            content_length = int(content_length)
            if content_length > MAX_RESPONSE_BYTES:
                _fail("response_too_large")
        pieces = []
        size = 0
        while not response.isclosed():
            sock.settimeout(_remaining(deadline))
            piece = response.read1(min(8192, MAX_RESPONSE_BYTES + 1 - size))
            if not piece:
                break
            pieces.append(piece)
            size += len(piece)
            if size > MAX_RESPONSE_BYTES:
                _fail("response_too_large")
        if content_length is not None and content_length != size:
            _fail("invalid_response")
        return None, b"".join(pieces)
    finally:
        with contextlib.suppress(Exception):
            if response is not None:
                response.close()
        with contextlib.suppress(Exception):
            connection.close()


def _attempt(journal, request, wire, key, identity):
    try:
        failure, raw = _post(wire, key)
        if failure is not None:
            return failure
        if key.encode("ascii") in raw:
            _fail("credential_echo")
        usage = validate_response(raw, request)
        try:
            journal.save_response(identity, raw)
        except (OSError, SafeError):
            return {"outcome": "uncertain", "code": "persistence_error"}
        return {"outcome": "success", "code": "ok", "raw_sha256": _sha(raw),
                "usage": usage,
                "estimated_cost_nano_usd": usage["input_tokens"] * NANO_USD_PER_TOKEN}
    except SafeError as error:
        code = error.args[0]
        if code in FAILURE_CODES:
            return {"outcome": "failed", "code": code}
        return {"outcome": "uncertain", "code": "persistence_error"}
    except TimeoutError:
        return {"outcome": "uncertain", "code": "timeout"}
    except (Interrupted, KeyboardInterrupt, SystemExit):
        return {"outcome": "uncertain", "code": "interrupted"}
    except (OSError, http.client.HTTPException):
        return {"outcome": "uncertain", "code": "transport_error"}
    except Exception:
        return {"outcome": "uncertain", "code": "unexpected_error"}


def _receipt(finish, count, replayed=False):
    result = {
        "status": "cached" if replayed and finish["outcome"] == "success" else finish["outcome"],
        "code": finish["code"], "request_sha256": finish["request_sha256"],
        "attempt": finish["attempt"], "replayed": replayed,
        "reserved_usd_total": _usd(count * RESERVATION_NANO_USD),
    }
    if finish["outcome"] == "success":
        result["response_file"] = finish["request_sha256"] + ".json"
        result["estimated_cost_usd"] = _usd(finish["estimated_cost_nano_usd"])
    if "http_status" in finish:
        result["http_status"] = finish["http_status"]
    return result


def run(request_file, state_dir, key_file, budget_usd="0.10"):
    """No retries. Return a small receipt; successful raw JSON lives in state_dir."""
    try:
        budget = _budget(budget_usd)
        source = os.open(request_file, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISREG(os.fstat(source).st_mode):
                _fail("invalid_request_file")
            raw = _read(source, MAX_REQUEST_BYTES + 1)
        finally:
            os.close(source)
        request, wire, identity = validate_request(raw)
        with _journal(state_dir, budget) as journal:
            existing = journal.attempts.get(identity)
            count = len(journal.attempts)
            if existing is not None:
                reserve, finish = existing
                if finish is None:
                    finish = {"kind": "finish", "request_sha256": identity,
                              "attempt": reserve["attempt"], "outcome": "uncertain",
                              "code": "stale_pending"}
                    journal.append(finish)
                if finish["outcome"] == "success":
                    usage = validate_response(journal.read_response(identity), request)
                    if usage != finish["usage"]:
                        _fail("state_corrupt")
                return _receipt(finish, count, replayed=True)
            if count >= MAX_REQUESTS or (count + 1) * RESERVATION_NANO_USD > budget:
                return {"status": "denied", "code": "local_limit",
                        "reserved_usd_total": _usd(count * RESERVATION_NANO_USD)}
            key = _key(key_file)
            if key.encode("ascii") in wire:
                _fail("credential_in_request")
            reserve = {"kind": "reserve", "request_sha256": identity,
                       "attempt": count + 1, "reserved_nano_usd": RESERVATION_NANO_USD,
                       "request_bytes": len(wire)}
            journal.append(reserve)
            finish = dict(_attempt(journal, request, wire, key, identity), kind="finish",
                          request_sha256=identity, attempt=count + 1)
            try:
                journal.append(finish)
            except (OSError, Interrupted, KeyboardInterrupt, SystemExit):
                finish = dict(reserve, outcome="uncertain", code="persistence_error")
            return _receipt(finish, count + 1)
    except SafeError as error:
        return {"status": "error", "code": error.args[0]}
    except (Interrupted, KeyboardInterrupt, SystemExit):
        return {"status": "uncertain", "code": "interrupted"}
    except Exception:
        return {"status": "error", "code": "local_error"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        _fail("invalid_arguments")


def _signal(signum, frame):
    raise Interrupted()


def main(argv=None):
    parser = _Parser(description="One bounded TypeSafe Choice request; never retries.")
    parser.add_argument("--request", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--key-file", required=True)
    parser.add_argument("--budget-usd", default="0.10")
    try:
        args = parser.parse_args(argv)
        previous = {sig: signal.signal(sig, _signal) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            result = run(args.request, args.state_dir, args.key_file, args.budget_usd)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    except SafeError:
        result = {"status": "error", "code": "invalid_arguments"}
    except (Interrupted, KeyboardInterrupt):
        result = {"status": "uncertain", "code": "interrupted"}
    except Exception:
        result = {"status": "error", "code": "local_error"}
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["status"] in {"success", "cached"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
