"""Copyable R3 helpers, not a new service or persistence owner.

Main supplies existing canonical_bytes/read_bounded/parse/require/MAX_OUTPUT.
The guard factory must hold the SAME per-allocation OS/process custody lock
used by all execution, delivery and recovery writers. A bool is not a lock.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import uuid


def _custody_parent_sync(parent):
    # File fsync and atomic links still apply on Windows. Do not claim a POSIX
    # directory-fsync or power-loss durability guarantee that Windows lacks here.
    if os.name == "nt":
        return False
    fd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return True


def _custody_no_links(path):
    for part in (path, *path.parents):
        st = part.lstat()
        require(not stat.S_ISLNK(st.st_mode) and
                not (getattr(st, "st_file_attributes", 0) & 0x400),
                "custody_link_or_junction")


def _custody_snapshot(path):
    _custody_no_links(path)
    before = path.stat()
    require(stat.S_ISREG(before.st_mode), "custody_not_regular")
    raw = read_bounded(path, MAX_OUTPUT, "paired_custody")
    after = path.stat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    require(identity(before) == identity(after), "custody_changed_during_read")
    return raw, identity(after)


def immutable(path, value):
    """Same existing API: full fsynced bytes, atomic no-overwrite publication."""
    path = Path(path)
    _custody_no_links(path.parent)
    raw = canonical_bytes(value)
    require(len(raw) <= MAX_OUTPUT, "custody_output_limit")
    temporary = path.with_name("." + path.name + ".part-" + uuid.uuid4().hex)
    try:
        with temporary.open("xb") as handle:
            require(handle.write(raw) == len(raw), "custody_short_write")
            handle.flush()
            os.fsync(handle.fileno())
        require(_custody_snapshot(temporary)[0] == raw, "custody_partial_changed")
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            require(_custody_snapshot(path)[0] == raw, "immutable_custody_conflict")
        _custody_parent_sync(path.parent)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def read_derived_or_quarantine(path, *, verify_original, custody_guard):
    """Return (raw_or_none, quarantine_ref_or_none); NEVER build a result/ACK.

    verify_original is Main's STRICT no-recalculation verifier; it must validate
    the immutable original execution binding/start/CLI marker, input pins, core
    result identity/schema/quality/metering, and return (report, original_bytes).
    custody_guard is a context-manager factory, not a new claim authorization.
    A missing/invalid execution fence must fail before calling this function.
    """
    path = Path(path)
    require(path.name in ("evidence.json", "delivery.json"),
            "only_derived_receipts_may_be_quarantined")
    with custody_guard():
        try:
            raw, identity = _custody_snapshot(path)
        except FileNotFoundError:
            return None, None
        try:
            parse(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
        else:
            # Parseable conflicts, duplicates-key errors and failed outcomes are
            # not torn writes. Main's normal identity/schema checks still apply.
            return raw, None

        report, original = verify_original()
        require(type(report) is dict and type(original) is bytes and bool(original),
                "validated_original_required")
        original_path = path.parent / "engine-output.json"
        require(_custody_snapshot(original_path)[0] == original,
                "original_changed_before_derived_recovery")
        original_hash = hashlib.sha256(original).hexdigest()
        old_hash = hashlib.sha256(raw).hexdigest()
        quarantine = path.with_name(path.name + ".quarantine-" + old_hash)
        require(_custody_snapshot(path) == (raw, identity),
                "derived_changed_before_quarantine")
        try:
            os.link(path, quarantine, follow_symlinks=False)
        except FileExistsError:
            require(_custody_snapshot(quarantine)[0] == raw,
                    "quarantine_identity_conflict")
        require(_custody_snapshot(quarantine)[0] == raw,
                "quarantine_bytes_mismatch")
        synced = _custody_parent_sync(path.parent)
        # Adding a hardlink may change ctime/link-count. Compare inode, mtime,
        # size and bytes after the link, under the same writer lock.
        current, current_identity = _custody_snapshot(path)
        require(current == raw and current_identity[:4] == identity[:4],
                "derived_changed_before_unlink")
        require(_custody_snapshot(original_path)[0] == original,
                "original_changed_before_quarantine_commit")
        path.unlink()
        _custody_parent_sync(path.parent)
        return None, {
            "classification": "MALFORMED_DERIVED_JSON_CAUSE_NOT_PROVEN",
            "original_name": path.name, "path": str(quarantine),
            "sha256": old_hash, "bytes": len(raw),
            "validated_original_sha256": original_hash,
            "parent_directory_fsynced": synced,
            "engine_reexecuted": False, "receipt_synthesized": False,
        }
