"""Offline R70 candidate: complete JSONL object records or explicit failure.

Only LF-terminated records in an observed-stable regular file are accepted.
No import-time I/O, delivery, subprocesses, retries, or production defaults.
"""

import json
import os
import stat


DEFAULT_MAX_BYTES = 8 * 1024 * 1024
DEFAULT_CHUNK_BYTES = 64 * 1024


class TailCoverageError(RuntimeError):
    """No records were returned; callers must not claim successful coverage."""

    def __init__(self, code, requested, scanned_bytes=0):
        self.code = code
        self.requested = requested
        self.scanned_bytes = scanned_bytes
        super().__init__(
            "TAIL_COVERAGE_FAILURE code={} requested={} scanned_bytes={}".format(
                code, requested, scanned_bytes
            )
        )


def _stamp(info):
    return (
        info.st_dev, info.st_ino, info.st_size,
        info.st_mtime_ns, info.st_ctime_ns,
    )


def _reject_constant(value):
    raise ValueError("non-JSON numeric constant")


def tail(path, n=20, *, max_bytes=DEFAULT_MAX_BYTES,
         chunk_bytes=DEFAULT_CHUNK_BYTES):
    """Return the last min(n, available) complete, valid JSON object lines.

    Preserve UTF-8 text and LF/CRLF exactly. Fewer than n is successful only
    after reaching byte zero. The scan cap includes boundary lookbehind;
    exceeding it raises rather than returning a subset. An unterminated EOF
    is uncommitted even when its bytes happen to form valid JSON.

    Memory and I/O are bounded by max_bytes, not file size. Python strings
    and the transient JSON validation object add bounded allocation overhead;
    max_bytes is NOT an RSS limit. Validation is not business-schema approval.
    Metadata checks detect ordinary append/truncate/rename races, not an
    atomic filesystem snapshot against adversarial same-metadata rewriting.
    """
    for name, value, minimum in (
        ("n", n, 0), ("max_bytes", max_bytes, 1),
        ("chunk_bytes", chunk_bytes, 1),
    ):
        if type(value) is not int or value < minimum:
            raise ValueError("{} must be an integer >= {}".format(name, minimum))
    if n == 0:
        return []

    scanned = 0
    try:
        # O_NONBLOCK prevents a substituted FIFO from hanging before fstat.
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode):
                raise TailCoverageError("NON_REGULAR", n)

            position = before.st_size
            remaining = n + 1  # Terminal LF plus one boundary per record.
            chunks = []
            while position:
                amount = min(position, chunk_bytes, max_bytes - scanned)
                if amount == 0:
                    raise TailCoverageError("RESOURCE_CAP", n, scanned)
                position -= amount
                os.lseek(fd, position, os.SEEK_SET)
                block = os.read(fd, amount)
                scanned += len(block)
                if len(block) != amount:
                    raise TailCoverageError("SHORT_READ", n, scanned)
                if not chunks and not block.endswith(b"\n"):
                    raise TailCoverageError("PARTIAL_APPEND", n, scanned)

                end = len(block)
                while remaining:
                    boundary = block.rfind(b"\n", 0, end)
                    if boundary < 0:
                        break
                    remaining -= 1
                    end = boundary
                if remaining == 0:
                    chunks.append(block[boundary + 1:])
                    break
                chunks.append(block)

            payload = b"".join(reversed(chunks))
            del chunks
            try:
                lines = payload.decode("utf-8", errors="strict").split("\n")
            except UnicodeDecodeError:
                raise TailCoverageError("INVALID_UTF8", n, scanned) from None
            del payload
            lines.pop()  # Empty suffix after the required terminal LF.
            for index, line in enumerate(lines):
                try:
                    value = json.loads(line, parse_constant=_reject_constant)
                    if not isinstance(value, dict):
                        raise ValueError("ledger record is not a JSON object")
                    del value
                except ValueError:
                    raise TailCoverageError("MALFORMED_RECORD", n, scanned) from None
                except RecursionError:
                    raise TailCoverageError("VALIDATION_LIMIT", n, scanned) from None
                lines[index] = line + "\n"

            try:
                current_path = os.stat(path)
            except OSError:
                raise TailCoverageError("INPUT_CHANGED", n, scanned) from None
            if (_stamp(before) != _stamp(os.fstat(fd))
                    or _stamp(before) != _stamp(current_path)):
                raise TailCoverageError("INPUT_CHANGED", n, scanned)
            return lines
        finally:
            os.close(fd)
    except OSError:
        raise TailCoverageError("IO_ERROR", n, scanned) from None
    except MemoryError:
        raise TailCoverageError("ALLOCATION_FAILURE", n, scanned) from None


def display_preview(record, max_chars=120):
    """Presentation only; never feed this preview back into fact parsing."""
    if type(max_chars) is not int or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")
    if len(record) <= max_chars:
        return record
    return record[:max_chars] + " [DISPLAY_TRUNCATED original_chars={}]".format(
        len(record)
    )
