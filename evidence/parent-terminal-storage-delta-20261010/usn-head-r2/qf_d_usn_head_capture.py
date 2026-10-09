"""One fixed head child, using the caller's original absolute 8s deadline."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

# Reuse the frozen candidate's byte-bounded Windows-compatible pipe mechanism,
# not its profile-specific command/binding/environment or generic Popen API.
from qf_profile_bounded_runner import _Pipe, _plain, _identity

HELPER = "qf_d_usn_head_native.py"
SCHEMA = "D_USN_head_only_observation_v2"
FLAGS = {"coherence_qualified": False, "admission_issued": False,
         "state_changes": False, "whole_Windows_future_writer_absence_proven": False}
_LOCK = threading.Lock()
_PENDING = None


def window(seconds, absolute=None):
    now = time.monotonic()
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= 8:
        raise ValueError("observation_deadline_invalid")
    if absolute is None:
        return now + seconds
    if type(absolute) not in (int, float) or not math.isfinite(absolute):
        raise ValueError("observation_deadline_invalid")
    return min(absolute, now + seconds)


def remaining(deadline):
    return max(0.0, deadline - time.monotonic())


def not_attempted(probe):
    return {"status": "NOT_ATTEMPTED_DEADLINE", "probe": probe,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "timestamp_role": "LOCAL_SKIP_DECISION_NOT_NATIVE_SAMPLE",
            "observation_attempted": False, "records": [], "admission_issued": False}


def _held(code, attempted=False, child_reaped=True, pipes_closed=True, cleanup_code=None, readers_done=True):
    return {"schema": SCHEMA, "status": "NOT_ATTEMPTED_DEADLINE" if code == "DEADLINE" else "UNKNOWN",
        "primary": {"status": "NOT_ATTEMPTED" if not attempted else "ERROR", "stage": "CAPTURE",
                    "code": code, "winerror": None},
        "cleanup": {"status": "UNKNOWN" if attempted else "NOT_OPENED",
                    "code": "NATIVE_CLOSE_NOT_OBSERVED" if attempted else "NOT_OPENED", "winerror": None},
        "head": None, "child_capture": {"attempted": attempted, "child_reaped": child_reaped,
            "pipes_closed": pipes_closed, "automatic_retry": False,
            "readers_done": readers_done,
            "cleanup_code": cleanup_code or ("REAPED_AND_CLOSED" if attempted else "NOT_STARTED")}, **FLAGS}


def _reaped(child):
    try:
        return child.poll() is not None
    except Exception:
        return False


def _stream_closed(stream):
    # Reader.done is not evidence of a successful close. Unknown wrappers fail closed.
    try:
        return stream is not None and stream.closed is True
    except Exception:
        return False


def _reader_finished(pipe):
    try:
        return pipe.thread.ident is None or (pipe.done.is_set() and not pipe.thread.is_alive())
    except Exception:
        return False


def _cleanup_state(child, streams, pipes):
    return (_reaped(child), len(streams) == 2 and all(_stream_closed(s) for s in streams),
            all(_reader_finished(p) for p in pipes))


def _verify(pin):
    if type(pin) is not str or not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("head_source_unbound")
    path = Path(__file__).absolute().with_name(HELPER)
    _plain(path)
    info = path.stat()
    if not path.is_file() or info.st_nlink != 1 or not 0 < info.st_size <= 65536:
        raise ValueError("head_source_bound")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(65537)
    _plain(path)
    if (_identity(info) != _identity(opened) or _identity(info) != _identity(path.stat())
            or hashlib.sha256(raw).hexdigest() != pin):
        raise ValueError("head_source_drift")
    return path, _identity(info)


def protocol(raw, returncode):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate")
            out[key] = value
        return out
    def need(ok):
        if not ok: raise ValueError("head_protocol")
    need(type(raw) is bytes and len(raw) <= 4096)
    v = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
    need(type(v) is dict and set(v) == {"schema", "status", "primary", "cleanup", "head", *FLAGS})
    need(v["schema"] == SCHEMA and all(v[k] is False for k in FLAGS))
    p, c = v["primary"], v["cleanup"]
    need(type(p) is dict and set(p) == {"status", "stage", "code", "winerror"})
    need(type(c) is dict and set(c) == {"status", "code", "winerror"})
    for x in (p, c):
        need(x["winerror"] is None or type(x["winerror"]) is int and 0 <= x["winerror"] <= 0xFFFFFFFF)
    good = p == {"status": "OK", "stage": "QUERY", "code": "HEAD_OBSERVED", "winerror": None}
    failures = {"INITIALIZE": {"PLATFORM_UNAVAILABLE", "NATIVE_FAILURE"},
                "OPEN": {"OPEN_UNAVAILABLE", "NATIVE_FAILURE"},
                "QUERY": {"QUERY_UNAVAILABLE", "HEAD_SIZE_UNKNOWN", "NATIVE_FAILURE"},
                "CLI": {"INVALID_INVOCATION"}}
    need(good or p["status"] == "ERROR" and p["stage"] in failures and p["code"] in failures[p["stage"]])
    need((c["status"], c["code"]) in {("NOT_OPENED", "NOT_OPENED"),
                                          ("CLOSED", "HANDLE_CLOSED"), ("ERROR", "CLOSE_UNCONFIRMED")})
    need(c["status"] == "ERROR" or c["winerror"] is None)
    need(not good or c["status"] in {"CLOSED", "ERROR"})
    expected = "UNKNOWN" if c["status"] == "ERROR" else "OBSERVED" if good else "UNAVAILABLE"
    need(v["status"] == expected and returncode == (0 if expected == "OBSERVED" else 2))
    if good:
        h = v["head"]
        unsigned = {"journal_id", "maximum_bytes", "allocation_delta"}
        signed = {"first_usn", "next_usn", "lowest_valid_usn", "maximum_usn"}
        need(type(h) is dict and set(h) == unsigned | signed | {"observed_at", "raw_sha256"})
        need(all(type(h[k]) is int and 0 <= h[k] < 2**64 for k in unsigned))
        need(all(type(h[k]) is int and -(2**63) <= h[k] < 2**63 for k in signed))
        need(type(h["raw_sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", h["raw_sha256"]))
        need(type(h["observed_at"]) is str and len(h["observed_at"]) <= 40)
        need(datetime.fromisoformat(h["observed_at"]).utcoffset() is not None)
    else:
        need(v["head"] is None)
    return v


def observe_head(deadline, *, helper_sha256):
    global _PENDING
    if type(deadline) not in (int, float) or not math.isfinite(deadline) or deadline > time.monotonic()+8:
        return _held("INVALID_DEADLINE")
    if not remaining(deadline):
        return _held("DEADLINE")
    if not _LOCK.acquire(False):
        return _held("HEAD_BUSY")
    child, streams, pipes, code, cleanup_code = None, (), [], None, None
    reaped, closed, readers_done = True, True, True
    try:
        if _PENDING is not None:
            reaped, closed, readers_done = _cleanup_state(*_PENDING)
            if not (reaped and closed and readers_done):
                return _held("PREVIOUS_CLEANUP_UNKNOWN", child_reaped=reaped,
                             pipes_closed=closed, readers_done=readers_done,
                             cleanup_code="PREVIOUS_CLEANUP_UNKNOWN")
            _PENDING = None
        try:
            path, before = _verify(helper_sha256)
        except Exception:
            return _held("SOURCE_UNVERIFIED")
        if not remaining(deadline):
            return _held("DEADLINE")
        wake = threading.Event()
        try:
            child = subprocess.Popen([sys.executable, "-I", "-B", str(path), "--native-head-only"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                shell=False, close_fds=True, bufsize=0,
                env={k:os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ},
                creationflags=0x08000000 if os.name == "nt" else 0)
            # Own the raw streams BEFORE either reader constructor/start can fail.
            streams = (child.stdout, child.stderr)
            for stream, limit, keep in ((streams[0], 4096, True), (streams[1], 1024, False)):
                pipes.append(_Pipe(stream, limit, keep, wake))
            for p in pipes: p.thread.start()
            while True:
                if any(p.exceeded or p.error for p in pipes):
                    code = "CAPTURE_BOUND_OR_ERROR"; break
                if not remaining(deadline):
                    code = "HEAD_TIMEOUT"; break
                if all(p.done.is_set() for p in pipes) and child.poll() is not None:
                    break
                wake.wait(min(.01, remaining(deadline))); wake.clear()
        except Exception:
            code = "CAPTURE_EXCEPTION"
        finally:
            if child is not None:
                cleanup_end = time.monotonic()+1
                if not _reaped(child):
                    try: child.kill()
                    except Exception: cleanup_code = "KILL_UNCONFIRMED"
                try: child.wait(timeout=max(.001, cleanup_end-time.monotonic()))
                except Exception: cleanup_code = "REAP_UNCONFIRMED"
                for index, stream in enumerate(streams):
                    pipe = pipes[index] if index < len(pipes) else None
                    if pipe is not None and pipe.thread.ident is not None:
                        try: pipe.thread.join(max(0, cleanup_end-time.monotonic()))
                        except Exception: cleanup_code = cleanup_code or "READER_JOIN_UNCONFIRMED"
                    else:
                        # No reader owns this stream after construction/start failure.
                        try:
                            if not _stream_closed(stream): stream.close()
                        except Exception:
                            cleanup_code = cleanup_code or "PIPE_CLOSE_UNCONFIRMED"
                reaped, closed, readers_done = _cleanup_state(child, streams, pipes)
                if not (reaped and closed and readers_done):
                    _PENDING = (child, streams, pipes)
                    cleanup_code = cleanup_code or "CLEANUP_UNCONFIRMED"
        if cleanup_code:
            return _held(code or "CAPTURE_CLEANUP_UNKNOWN", child is not None,
                         reaped, closed, cleanup_code, readers_done)
        if code:
            return _held(code, child is not None)
        try:
            _, after = _verify(helper_sha256)
            if before != after or pipes[1].count:
                raise ValueError("head_changed_or_stderr")
            value = protocol(bytes(pipes[0].raw), child.returncode)
            value["child_capture"] = {"attempted": True, "child_reaped": True,
                "pipes_closed": True, "readers_done": True,
                "automatic_retry": False, "cleanup_code": "REAPED_AND_CLOSED"}
            return value
        except Exception:
            return _held("HEAD_PROTOCOL_OR_PIN_UNKNOWN", child is not None)
    finally:
        _LOCK.release()
