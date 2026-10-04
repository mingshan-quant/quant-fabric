#!/usr/bin/env python3
"""Bounded POSIX stream-json capture. Observation receipts are not acceptance."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import selectors
import signal
import stat
import subprocess
import sys
import time


SCHEMA = "native-run/v1"
MAX_INPUT = 65536
MAX_META = 262144
MAX_ATTEMPTS = 128
LIMIT_BOUNDS = {"max_bytes": (1, 64 * 1024 * 1024), "max_line": (16, 1024 * 1024),
                "max_events": (1, 100000), "timeout": (0.05, 3600),
                "grace": (0.05, 5), "input_timeout": (0.05, 30),
                "memory_mib": (128, 4096)}


class Refused(Exception):
    pass


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def constant(_):
        raise ValueError("non-finite JSON number")

    return json.loads(data, object_pairs_hook=pairs, parse_constant=constant)


def checked_path(path):
    path = Path(os.path.abspath(path))
    for part in [*reversed(path.parents), path]:
        if part.is_symlink():
            raise Refused("symlink path refused")
    return path


def regular(path):
    path = checked_path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Refused("regular file required")
    return os.fdopen(fd, "rb")


def read_json(path, cap=MAX_META):
    with regular(path) as stream:
        data = stream.read(cap + 1)
    if len(data) > cap:
        raise Refused("metadata exceeds bound")
    try:
        return strict_json(data)
    except (ValueError, RecursionError) as exc:
        raise Refused("invalid metadata") from exc


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_bytes(path, data):
    path = checked_path(path)
    temp = path.with_name(path.name + ".tmp-" + os.urandom(8).hex())
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        sync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, value):
    atomic_bytes(path, encoded(value))


def label(value):
    if not value or len(value.encode("utf-8")) > 256 or any(ord(c) < 32 for c in value):
        raise Refused("identity labels must be 1..256 UTF-8 bytes without controls")
    return value


def validate_limits(limits):
    for name, (low, high) in LIMIT_BOUNDS.items():
        value = limits[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise Refused(name + " outside bounds")
        if name in ("max_bytes", "max_line", "max_events", "memory_mib") and not isinstance(value, int):
            raise Refused(name + " must be an integer")


def identity(args):
    binding = {key: label(getattr(args, key)) for key in ("task_id", "source_id", "run_id")}
    return binding, sha(encoded(binding))


@contextlib.contextmanager
def locked_run(args):
    binding, run_key = identity(args)
    label(args.attempt_id)
    root = checked_path(args.state_dir)
    run = root / run_key
    if args.mode != "collect":
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        checked_path(run).mkdir(exist_ok=True, mode=0o700)
    else:
        checked_path(run)
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if args.mode != "collect":
        flags |= os.O_CREAT
    fd = os.open(checked_path(run / "lock"), flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused("regular lock file required")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Refused("run is locked; no concurrent attempt permitted") from exc
        yield binding, run_key, run
    finally:
        os.close(fd)


def alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def reserve(args, binding, run_key, run):
    registry_path = run / "attempts.json"
    entries = read_json(registry_path) if registry_path.exists() else []
    auth = label(args.authorization_ref)
    if any(e["attempt_id"] == args.attempt_id for e in entries):
        raise Refused("attempt already consumed; use collect, never rerun this attempt")
    if any(e["authorization_ref"] == auth for e in entries):
        raise Refused("a new attempt requires a distinct, newly authorized reference")
    if len(entries) >= MAX_ATTEMPTS:
        raise Refused("attempt ledger is full")
    # A crashed wrapper may leave its native child alive after flock is released.
    for entry in entries:
        old = run / sha(entry["attempt_id"].encode())
        if not (old / "execution.json").exists():
            raise Refused("previous attempt lacks termination evidence; collect only")
    attempt = checked_path(run / sha(args.attempt_id.encode()))
    entries.append({"attempt_id": args.attempt_id, "authorization_ref": auth})
    write_json(registry_path, entries)
    attempt.mkdir(mode=0o700)
    sync_dir(run)
    manifest = {
        "schema": SCHEMA, "binding": {**binding, "run_key": run_key,
            "attempt_id": args.attempt_id, "authorization_ref": auth},
        "mode": args.mode, "expected_session_id": args.session_id,
        "wrapper_pid": os.getpid(), "limits": {name: getattr(args, name) for name in LIMIT_BOUNDS},
        "child_resources": {"address_space_limit": "RLIMIT_AS" if sys.platform.startswith("linux")
                            else "unavailable_on_this_platform", "open_files": 128,
                            "cpu_seconds": math.ceil(args.timeout + args.grace + 1),
                            "core_bytes": 0, "native_file_size_limit": "inherited",
                            "captured_stream_bytes": args.max_bytes},
    }
    if args.mode == "import" and args.source_journal:
        manifest["journal_provenance"] = {"sha256": args.source_sha256, "bytes": args.source_bytes}
    write_json(attempt / "manifest.json", manifest)
    return attempt, manifest


class Lines:
    """Only one bounded line and one result are retained in memory."""

    def __init__(self, manifest, native=True):
        self.manifest = manifest
        self.native = native
        self.buffer = bytearray()
        self.offset = 0
        self.lines = 0
        self.events = 0
        self.result_count = 0
        self.result = None
        self.result_raw = None
        self.result_range = None
        self.session = manifest["expected_session_id"]
        self.issues = []
        self.halted = False

    def issue(self, code):
        if code not in self.issues and len(self.issues) < 32:
            self.issues.append(code)

    def feed(self, data):
        if self.halted:
            return
        start = 0
        while start < len(data):
            end = data.find(b"\n", start)
            stop = len(data) if end < 0 else end + 1
            piece = data[start:stop]
            if len(self.buffer) + len(piece) > self.manifest["limits"]["max_line"]:
                self.issue("line_limit")
                self.halted = True
                self.buffer.clear()
                return
            self.buffer.extend(piece)
            start = stop
            if end < 0:
                return
            raw = bytes(self.buffer)
            self.buffer.clear()
            self.lines += 1
            if self.lines > self.manifest["limits"]["max_events"]:
                self.issue("event_limit")
                self.halted = True
                return
            if self.native:
                self.event(raw)
            self.offset += len(raw)

    def event(self, raw):
        try:
            event = strict_json(raw.decode("utf-8"))
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise ValueError("native object with type required")
        except (ValueError, RecursionError):
            self.issue("invalid_json_event")
            return
        self.events += 1
        session = event.get("session_id")
        if session is not None:
            try:
                if not isinstance(session, str):
                    raise Refused("session must be a string")
                label(session)
            except (Refused, UnicodeError):
                self.issue("invalid_session")
            else:
                if self.session is None:
                    self.session = session
                elif session != self.session:
                    self.issue("session_conflict")
        for key in ("task_id", "source_id"):
            if key in event and event[key] != self.manifest["binding"][key]:
                self.issue(key + "_conflict")
        if event["type"] == "result":
            self.result_count += 1
            if self.result_count > 1:
                self.issue("duplicate_result")
            else:
                self.result = event
                self.result_raw = raw
                self.result_range = [self.offset, self.offset + len(raw)]
            if not isinstance(session, str) or not session:
                self.issue("result_missing_session")

    def finish(self):
        if self.buffer:
            self.issue("partial_line")


def bounded_stdin(args):
    if args.stdin_file:
        with regular(args.stdin_file) as stream:
            data = stream.read(MAX_INPUT + 1)
    elif args.stdin:
        fd = sys.stdin.fileno()
        previous = os.get_blocking(fd)
        os.set_blocking(fd, False)
        chunks = bytearray()
        end = time.monotonic() + args.input_timeout
        try:
            while True:
                if time.monotonic() >= end:
                    raise Refused("stdin input timeout")
                try:
                    chunk = os.read(fd, min(8192, MAX_INPUT + 1 - len(chunks)))
                except BlockingIOError:
                    time.sleep(0.01)
                    continue
                if not chunk:
                    break
                chunks.extend(chunk)
                if len(chunks) > MAX_INPUT:
                    break
            data = bytes(chunks)
        finally:
            os.set_blocking(fd, previous)
    else:
        data = b""
    if len(data) > MAX_INPUT:
        raise Refused("stdin exceeds 65536 bytes")
    return data


def group_signal(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def child_limits(args):
    def cap(which, value):
        _, hard = resource.getrlimit(which)
        value = value if hard == resource.RLIM_INFINITY else min(value, hard)
        resource.setrlimit(which, (value, value))

    cap(resource.RLIMIT_CORE, 0)
    cap(resource.RLIMIT_NOFILE, 128)
    # Capture quotas must not cap unrelated native session/database artifacts.
    # Preserve the inherited file-size limit; stream quotas are enforced below.
    cap(resource.RLIMIT_CPU, math.ceil(args.timeout + args.grace + 1))
    if sys.platform.startswith("linux"):
        cap(resource.RLIMIT_AS, args.memory_mib * 1024 * 1024)


def execute(args, attempt, manifest, data):
    parsers = {name: Lines(manifest, name == "stdout") for name in ("stdout", "stderr")}
    streams = {}
    proc = None
    interrupted = []
    reason = "exited"
    captured = 0
    truncated = False
    handlers = {}
    start = time.monotonic()
    term_at = None
    kill_at = None
    with contextlib.ExitStack() as stack:
        for name in parsers:
            streams[name] = stack.enter_context(open(attempt / (name + ".raw"), "xb", buffering=0))
            os.chmod(attempt / (name + ".raw"), 0o600)
        sync_dir(attempt)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            handlers[sig] = signal.signal(sig, lambda signum, frame: interrupted.__setitem__(slice(None), [signum]))
        try:
            proc = subprocess.Popen(args.command, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    cwd=attempt, start_new_session=True, close_fds=True,
                                    preexec_fn=lambda: child_limits(args))
            write_json(attempt / "process.json", {"pid": proc.pid})
            sel = stack.enter_context(selectors.DefaultSelector())
            for name in parsers:
                pipe = getattr(proc, name)
                stack.callback(pipe.close)
                os.set_blocking(pipe.fileno(), False)
                sel.register(pipe, selectors.EVENT_READ, name)
            stack.callback(proc.stdin.close)
            os.set_blocking(proc.stdin.fileno(), False)
            pending = memoryview(data)
            if pending:
                sel.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
            else:
                proc.stdin.close()
            while sel.get_map() or proc.poll() is None:
                now = time.monotonic()
                if term_at is None:
                    if interrupted:
                        reason = "interrupted"
                    elif now - start >= args.timeout:
                        reason = "timeout"
                    if reason != "exited":
                        group_signal(proc, signal.SIGTERM)
                        term_at = now
                if term_at is not None and kill_at is None and now - term_at >= args.grace:
                    group_signal(proc, signal.SIGKILL)
                    kill_at = now
                if kill_at is not None and now - kill_at >= args.grace:
                    truncated = truncated or bool(sel.get_map())
                    break
                for key, _ in sel.select(0.02):
                    if key.data == "stdin":
                        try:
                            count = os.write(key.fd, pending[:8192])
                            pending = pending[count:]
                        except BrokenPipeError:
                            pending = pending[:0]
                        except BlockingIOError:
                            continue
                        if not pending:
                            sel.unregister(key.fileobj)
                            key.fileobj.close()
                        continue
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        sel.unregister(key.fileobj)
                        continue
                    remaining = args.max_bytes - captured
                    kept = chunk[:remaining]
                    if kept:
                        streams[key.data].write(kept)
                        os.fsync(streams[key.data].fileno())
                        captured += len(kept)
                        parsers[key.data].feed(kept)
                    if len(chunk) > remaining or parsers[key.data].halted:
                        reason = "output_limit" if term_at is None else reason
                        truncated = True
                        if term_at is None:
                            group_signal(proc, signal.SIGTERM)
                            term_at = time.monotonic()
                        # Stop reading this pipe after the bound; never spool discarded data.
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
            if proc.poll() is None:
                group_signal(proc, signal.SIGKILL)
            proc.wait(timeout=args.grace + 1)
        except (OSError, subprocess.SubprocessError) as exc:
            reason = "spawn_error" if proc is None else "capture_error"
            if proc is not None:
                group_signal(proc, signal.SIGKILL)
                proc.wait(timeout=args.grace + 1)
            error = type(exc).__name__
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
    return {"origin": "observed_process", "native_exit_code": proc.returncode if proc else None,
            "reason": reason, "wrapper_signal": interrupted[0] if interrupted else None,
            "raw_complete": not truncated, "error": locals().get("error")}


def import_journal(args, attempt):
    if args.source_journal:
        with regular(args.source_journal) as source:
            original = source.read(args.max_bytes + 1)
        if len(original) > args.max_bytes or len(original) != args.source_bytes or sha(original) != args.source_sha256:
            raise Refused("source journal differs from pinned size/hash")
        atomic_bytes(attempt / "source-journal.raw", original)
        with regular(args.source_map) as source:
            mapping = source.read(MAX_META + 1)
        if len(mapping) > MAX_META:
            raise Refused("source map exceeds bound")
        atomic_bytes(attempt / "source-map.json", mapping)
    count = 0
    complete = True
    with regular(args.journal) as source, open(attempt / "stdout.raw", "xb", buffering=0) as out:
        os.chmod(attempt / "stdout.raw", 0o600)
        while True:
            chunk = source.read(min(65536, args.max_bytes - count + 1))
            if not chunk:
                break
            kept = chunk[:args.max_bytes - count]
            out.write(kept)
            os.fsync(out.fileno())
            count += len(kept)
            if len(kept) != len(chunk):
                complete = False
                break
    atomic_bytes(attempt / "stderr.raw", b"")
    return {"origin": "offline_jsonl", "native_exit_code": None,
            "reason": "imported" if complete else "output_limit", "raw_complete": complete,
            "wrapper_signal": None, "error": None}


def provenance(attempt, manifest):
    pinned = manifest.get("journal_provenance")
    if pinned is None:
        return None
    with regular(attempt / "source-journal.raw") as source:
        journal = source.read(manifest["limits"]["max_bytes"] + 1)
    if len(journal) > manifest["limits"]["max_bytes"] or len(journal) != pinned["bytes"] or sha(journal) != pinned["sha256"]:
        raise Refused("stored journal differs from pinned size/hash")
    mapping = read_json(attempt / "source-map.json")
    if mapping.get("version") != 1 or not isinstance(mapping.get("records"), list):
        raise Refused("invalid source map")
    if not 1 <= len(mapping["records"]) <= manifest["limits"]["max_events"]:
        raise Refused("source map record count exceeds bound")
    cursor, line, line_start = 0, 1, 0
    with regular(attempt / "stdout.raw") as extracted:
        for record in mapping["records"]:
            start, end, expected_line = (record[k] for k in ("byte_start", "byte_end", "journal_line"))
            if any(type(v) is not int for v in (start, end, expected_line)):
                raise Refused("source offsets must be integers")
            if not cursor <= start < end <= len(journal) or end - start > manifest["limits"]["max_line"]:
                raise Refused("invalid or overlapping source range")
            gap = journal[cursor:start]
            line += gap.count(b"\n")
            if b"\n" in gap:
                line_start = cursor + gap.rfind(b"\n") + 1
            payload = journal[start:end]
            if expected_line != line or record.get("prefix_byte_start") != line_start:
                raise Refused("journal line/prefix offset mismatch")
            if not payload.endswith(b"\n") or payload.count(b"\n") != 1:
                raise Refused("source range must contain one complete native LF record")
            if extracted.readline(manifest["limits"]["max_line"] + 1) != payload:
                raise Refused("extracted JSONL differs from original journal bytes")
            cursor, line, line_start = end, line + 1, end
        if extracted.read(1):
            raise Refused("unmapped native records")
    reported = mapping.get("reported_execution")
    if reported is not None:
        if not isinstance(reported, dict) or len(encoded(reported)) > 1024:
            raise Refused("invalid reported execution")
        code = reported.get("native_exit_code")
        if type(code) is not int or not -255 <= code <= 255:
            raise Refused("invalid reported exit code")
    with regular(attempt / "source-map.json") as source:
        mapping_bytes = source.read(MAX_META + 1)
    return {"journal": {"file": "source-journal.raw", **pinned},
            "map": {"file": "source-map.json", "sha256": sha(mapping_bytes), "bytes": len(mapping_bytes)},
            "mapped_records": len(mapping["records"]),
            "reported_execution": reported, "exit_basis": "caller_reported_not_process_observed",
            "coverage": "all supplied JSONL records; syslog extraction completeness is caller responsibility"}


def analyze(attempt, manifest):
    raw = {}
    parsers = {}
    total = 0
    for name in ("stdout", "stderr"):
        parser = parsers[name] = Lines(manifest, name == "stdout")
        digest = hashlib.sha256()
        count = 0
        path = attempt / (name + ".raw")
        if not path.exists():
            parser.issue("missing_raw")
        else:
            with regular(path) as stream:
                while True:
                    chunk = stream.read(min(65536, manifest["limits"]["max_bytes"] - total + 1))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > manifest["limits"]["max_bytes"]:
                        raise Refused("stored raw exceeds bound")
                    count += len(chunk)
                    digest.update(chunk)
                    parser.feed(chunk)
        parser.finish()
        raw[name] = {"file": name + ".raw", "bytes": count, "sha256": digest.hexdigest(),
                     "lines": parser.lines, "issues": parser.issues}
    return raw, parsers["stdout"], parsers["stderr"]


def finalize(attempt, manifest, execution):
    raw, parser, stderr = analyze(attempt, manifest)
    issues = parser.issues + ["stderr_" + item for item in stderr.issues if item != "partial_line"]
    source = None
    try:
        source = provenance(attempt, manifest)
    except (Refused, OSError, ValueError, KeyError, TypeError):
        issues.append("invalid_journal_provenance")
    if execution["raw_complete"] is False:
        issues.append("raw_incomplete")
    if parser.result_count == 0:
        issues.append("missing_result")
    available = parser.result_count == 1 and not issues
    summary = {"schema": SCHEMA, "binding": manifest["binding"],
               "session_id": parser.session, "events": parser.events,
               "result_count": parser.result_count, "issues": issues,
               "result_available": available,
               "native_result_flags": {key: parser.result[key] for key in
                   ("is_error", "subtype", "status") if parser.result and key in parser.result}}
    summary_data = encoded(summary)
    result_slice = None
    if available:
        result_slice = {"file": "result.jsonl", "bytes": len(parser.result_raw),
                        "sha256": sha(parser.result_raw), "stdout_byte_range": parser.result_range}
    receipt = {"schema": SCHEMA, "authority": "capture_only_not_acceptance",
               "manifest_sha256": sha(encoded(manifest)),
               "binding": manifest["binding"], "session_id": parser.session,
               "binding_basis": {"session": "native_event",
                   "task_source": "invocation_manifest; native fields checked when present"},
               "execution": execution, "result_available": available,
               "journal_provenance": source,
               "raw": raw, "result_slice": result_slice,
               "summary": {"file": "summary.json", "sha256": sha(summary_data),
                           "bytes": len(summary_data)}}
    if (attempt / "receipt.json").exists() and read_json(attempt / "receipt.json") != receipt:
        raise Refused("evidence differs from existing receipt; refusing to re-attest")
    atomic_bytes(attempt / "summary.json", summary_data)
    if available:
        atomic_bytes(attempt / "result.jsonl", parser.result_raw)
    else:
        checked_path(attempt / "result.jsonl").unlink(missing_ok=True)
    write_json(attempt / "receipt.json", receipt)
    return receipt


def collect(attempt, binding, run_key, args):
    manifest = read_json(attempt / "manifest.json")
    if manifest.get("schema") != SCHEMA:
        raise Refused("unknown manifest schema")
    validate_limits(manifest["limits"])
    if manifest["expected_session_id"] is not None:
        label(manifest["expected_session_id"])
    expected = {**binding, "run_key": run_key, "attempt_id": args.attempt_id}
    if any(manifest["binding"].get(k) != v for k, v in expected.items()):
        raise Refused("manifest binding conflict")
    execution_path = attempt / "execution.json"
    if execution_path.exists():
        execution = read_json(execution_path)
    else:
        if alive(manifest["wrapper_pid"]):
            raise Refused("wrapper may still be alive")
        process = attempt / "process.json"
        if process.exists() and alive(read_json(process)["pid"]):
            raise Refused("native process may still be alive")
        execution = {"origin": "recovery_without_exit_evidence", "native_exit_code": None,
                     "reason": "unknown_after_interruption", "raw_complete": None,
                     "wrapper_signal": None, "error": None}
    return finalize(attempt, manifest, execution)


def exit_code(receipt, mode):
    if mode != "run":
        return 0 if receipt["result_available"] else 65
    execution = receipt["execution"]
    if execution["reason"] == "timeout":
        return 124
    if execution["reason"] == "interrupted":
        return 128 + execution["wrapper_signal"]
    code = execution["native_exit_code"]
    if code:
        return code if code > 0 else 128 - code
    if execution["reason"] != "exited" or not receipt["result_available"]:
        return 65
    return 0


def arguments(argv):
    if len(argv) > 256 or sum(len(s.encode()) + 1 for s in argv) > MAX_INPUT:
        raise Refused("argv exceeds bound")
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "import", "collect"):
        p = modes.add_parser(mode)
        for name in ("state-dir", "task-id", "source-id", "run-id", "attempt-id"):
            p.add_argument("--" + name, required=True)
        if mode == "collect":
            continue
        p.add_argument("--authorization-ref", required=True)
        p.add_argument("--session-id", required=mode == "import")
        p.add_argument("--max-bytes", type=int, default=8 * 1024 * 1024)
        p.add_argument("--max-line", type=int, default=256 * 1024)
        p.add_argument("--max-events", type=int, default=10000)
        p.add_argument("--timeout", type=float, default=300)
        p.add_argument("--grace", type=float, default=0.5)
        p.add_argument("--input-timeout", type=float, default=3)
        p.add_argument("--memory-mib", type=int, default=768)
        if mode == "run":
            group = p.add_mutually_exclusive_group()
            group.add_argument("--stdin", action="store_true")
            group.add_argument("--stdin-file")
            p.add_argument("command", nargs=argparse.REMAINDER)
        else:
            p.add_argument("--journal", required=True)
            p.add_argument("--source-journal")
            p.add_argument("--source-map")
            p.add_argument("--source-sha256")
            p.add_argument("--source-bytes", type=int)
    args = parser.parse_args(argv)
    if args.mode != "collect":
        validate_limits(vars(args))
        if args.session_id is not None:
            label(args.session_id)
    if args.mode == "run":
        if args.command[:1] == ["--"]:
            args.command = args.command[1:]
        if not args.command:
            raise Refused("an argv command is required; no shell is used")
    if args.mode == "import":
        source_options = [args.source_journal, args.source_map, args.source_sha256, args.source_bytes]
        if any(v is not None for v in source_options) and not all(v is not None for v in source_options):
            raise Refused("source journal, map, pinned SHA256 and size must be supplied together")
        if args.source_journal and (not 0 <= args.source_bytes <= args.max_bytes or
                len(args.source_sha256) != 64 or any(c not in "0123456789abcdef" for c in args.source_sha256)):
            raise Refused("invalid pinned journal size/hash")
    return args


def main(argv=None):
    try:
        args = arguments(sys.argv[1:] if argv is None else argv)
        with locked_run(args) as (binding, run_key, run):
            attempt = run / sha(args.attempt_id.encode())
            if args.mode == "collect":
                receipt = collect(attempt, binding, run_key, args)
            else:
                attempt, manifest = reserve(args, binding, run_key, run)
                try:
                    if args.mode == "run":
                        data = bounded_stdin(args)
                        manifest["input"] = {"bytes": len(data), "sha256": sha(data),
                                             "argv_sha256": sha(encoded(args.command))}
                        write_json(attempt / "manifest.json", manifest)
                        execution = execute(args, attempt, manifest, data)
                    else:
                        execution = import_journal(args, attempt)
                except (Refused, OSError) as exc:
                    execution = {"origin": "wrapper", "native_exit_code": None,
                                 "reason": "input_error", "raw_complete": False,
                                 "wrapper_signal": None, "error": type(exc).__name__}
                write_json(attempt / "execution.json", execution)
                receipt = finalize(attempt, manifest, execution)
            print(json.dumps({"receipt": str(attempt / "receipt.json"),
                              "result_available": receipt["result_available"],
                              "execution": receipt["execution"]}, sort_keys=True))
            return exit_code(receipt, args.mode)
    except (Refused, OSError, ValueError, KeyError, TypeError) as exc:
        print("native-run refused: " + str(exc)[:300], file=sys.stderr)
        return 73


if __name__ == "__main__":
    sys.exit(main())
