"""Local Main-only retirement of two already-rejected originals; no HTTP route.

Forward policy: 32 loadable retained packages, NOT 32 lifetime identities.
Active plus recovery compressed originals remain inside the same 64 MB cap.
A recovery file is not reclaimed space. No automatic deletion or VERIFIED GC.
"""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat

from producer.contract_v1 import ContractError, HEX64, canonical, identity_hash, sha256

ALLOWED_REJECTED = frozenset({
    "3836f67bc2d3a6b00463e9190d1538ddede2c2a85ae560687b27dcfdfeb43519",
    "069fe04929ae1cdcef441e3a4ff892316cebc8e4998f1ee4cf5026b866e8bd3e",
})
PRODUCER = "local-01-qfthin"
RECOVERY_DIR = "rejected_payload_recovery"
TABLE = "payload_retirements"


def ensure_retention_table(c):
    # An append-only local disposition event, deliberately NOT intake.events:
    # maintenance must not refresh the last business-receipt timestamp.
    c.execute("""CREATE TABLE IF NOT EXISTS payload_retirements (
        digest TEXT PRIMARY KEY REFERENCES packages(digest),
        archive_sha256 TEXT NOT NULL,
        archive_bytes INTEGER NOT NULL CHECK(archive_bytes>0),
        recovery_name TEXT NOT NULL,
        record_sha256 TEXT NOT NULL,
        event BLOB NOT NULL)""")


def retention_usage(c):
    rows = c.execute("""SELECT p.digest,p.producer,p.status,length(p.archive),
        r.archive_sha256,r.archive_bytes,r.recovery_name,r.event
        FROM packages p LEFT JOIN payload_retirements r ON r.digest=p.digest""").fetchall()
    active_count = active_bytes = recovery_count = recovery_bytes = 0
    for digest, producer, state, n, h, size, name, event in rows:
        if n > 0 and h is None:
            active_count += 1
            active_bytes += n
            continue
        if (n != 0 or digest not in ALLOWED_REJECTED or producer != PRODUCER
                or state != "REJECTED" or type(h) is not str or not HEX64.fullmatch(h)
                or type(size) is not int or size <= 0 or name != digest + ".zip"
                or type(event) is not bytes):
            raise ContractError("retention_ledger_inconsistent")
        recovery_count += 1
        recovery_bytes += size
    if c.execute("SELECT COUNT(*) FROM payload_retirements").fetchone()[0] != recovery_count:
        raise ContractError("retention_ledger_inconsistent")
    # A crash after fsync but before SQL commit leaves a real, unregistered
    # recovery copy. Count it too; moving bytes cannot evade the same total cap.
    database = [r[2] for r in c.execute("PRAGMA database_list") if r[1] == "main"]
    if len(database) != 1 or not database[0]:
        raise ContractError("retention_database_path_unknown")
    recovery_root = Path(database[0]).parent / RECOVERY_DIR
    entries = {}
    physical = 0
    seen_inodes = set()
    allowed_names = {d + suffix for d in ALLOWED_REJECTED for suffix in (".zip", ".zip.pending")}
    if recovery_root.exists() or recovery_root.is_symlink():
        _safe_path(recovery_root, directory=True)
        for path in recovery_root.iterdir():
            if path.name not in allowed_names:
                raise ContractError("retention_recovery_unknown_entry")
            path = _safe_path(path)
            info = path.stat()
            if not 0 < info.st_size <= 2_000_000:
                raise ContractError("retention_backup_size")
            inode = (info.st_dev, info.st_ino)
            if inode not in seen_inodes:
                physical += info.st_size
                seen_inodes.add(inode)
            entries[path.name] = path
    for digest, producer, state, n, h, size, name, event in rows:
        if h is None:
            continue
        if name not in entries:
            raise ContractError("retention_backup_missing")
        saved = _read_original(entries[name], size)
        if len(saved) != size or sha256(saved) != h:
            raise ContractError("retention_backup_hash")
    return {"active_packages": active_count, "active_archive_bytes": active_bytes,
            "recovery_packages": recovery_count, "recovery_archive_bytes": physical,
            "retired_archive_bytes": recovery_bytes,
            "uncommitted_or_extra_recovery_bytes": physical - recovery_bytes,
            "total_package_identities": len(rows),
            "total_retained_archive_bytes": active_bytes + physical}


def _safe_path(path, *, directory=False):
    p = Path(path).absolute()
    try:
        if p.resolve(strict=True) != p:
            raise ContractError("retention_path_or_symlink")
        s = p.lstat()
    except OSError as e:
        raise ContractError("retention_path_unavailable") from e
    if (s.st_uid != os.geteuid() or stat.S_IMODE(s.st_mode) & 0o022
            or (not stat.S_ISDIR(s.st_mode) if directory else not stat.S_ISREG(s.st_mode))):
        raise ContractError("retention_path_owner_or_mode")
    return p


def _read_original(path, maximum):
    p = _safe_path(path)
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_size <= 0 or s.st_size > maximum:
            raise ContractError("retention_backup_size")
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(maximum + 1)
        if len(raw) != s.st_size:
            raise ContractError("retention_backup_size")
        return raw
    finally:
        os.close(fd)


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_recovery(directory, digest, raw, expected_hash):
    directory = Path(directory)
    if not directory.exists():
        directory.mkdir(mode=0o700)
        _fsync_dir(directory.parent)
    directory = _safe_path(directory, directory=True)
    target = directory / (digest + ".zip")
    temporary = directory / (digest + ".zip.pending")
    if target.exists() and temporary.exists():
        if not os.path.samefile(target, temporary):
            raise ContractError("retention_backup_extra_pending")
        temporary.unlink()
        _fsync_dir(directory)
    if not target.exists() and not target.is_symlink():
        if not temporary.exists() and not temporary.is_symlink():
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, "wb", closefd=False) as f:
                    f.write(raw); f.flush(); os.fsync(f.fileno())
            finally:
                os.close(fd)
        prior = _read_original(temporary, len(raw))
        if len(prior) != len(raw) or sha256(prior) != expected_hash:
            raise ContractError("retention_backup_conflict")
        # No replacement of an existing original, including on crash recovery.
        os.link(temporary, target, follow_symlinks=False)
        temporary.unlink()
        _fsync_dir(directory)
    saved = _read_original(target, len(raw))
    if saved != raw or sha256(saved) != expected_hash:
        raise ContractError("retention_backup_hash")
    return target


def _consumer_absence(directory, digest):
    root = _safe_path(directory, directory=True)
    db = _safe_path(root / "consumer.sqlite3")
    if (root / digest).exists() or (root / digest).is_symlink():
        raise ContractError("retention_consumer_directory_reference")
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
            c.execute("PRAGMA query_only=ON")
            schema = {r[1] for r in c.execute("PRAGMA table_info(runs)")}
            if not {"digest", "run_id", "status", "prepared_at", "record"}.issubset(schema):
                raise ContractError("retention_consumer_schema_unknown")
            if c.execute("SELECT 1 FROM runs WHERE digest=? LIMIT 1", (digest,)).fetchone():
                raise ContractError("retention_consumer_reference")
    except sqlite3.Error as e:
        raise ContractError("retention_consumer_unreadable") from e
    return {"consumer_database": str(db), "package_digest": digest,
            "runs_matching": 0, "package_directory_exists": False}


def _record(row):
    digest, producer, receipt, status_, reason, checks, manifest, _ = row
    return {"digest": digest, "producer": producer, "receipt": receipt, "status": status_,
            "reason": reason, "checks_sha256": sha256(checks.encode("utf-8")),
            "manifest_sha256": sha256(manifest)}


def _commit_retirement(c, row, event):
    digest = row[0]
    c.execute("INSERT INTO payload_retirements VALUES(?,?,?,?,?,?)",
        (digest, event["archive_sha256"], event["archive_bytes"], digest + ".zip",
         event["record_sha256"], canonical(event)))
    changed = c.execute("UPDATE packages SET archive=? WHERE digest=? AND status='REJECTED' AND archive=?",
                        (b"", digest, row[7])).rowcount
    if changed != 1:
        raise ContractError("retention_compare_and_swap")


def retire_rejected(intake, digest, *, expected_archive_sha256,
                    consumer_directory, evidence_sha256, actor):
    """No HTTP exposure. Main must also review the complete deployed consumer inventory.

    Fixed allowlist is this incident's two objects only. Evidence hash binds
    Main's independent no-other-consumer/authority receipt, not a bearer token.
    The known native consumer ledger and package directory are checked again.
    """
    from executor.intake_v1 import MAX_UPLOAD, MAX_STORED_ARCHIVE_BYTES, MIN_FREE_BYTES, unpack
    if (actor != "Main" or digest not in ALLOWED_REJECTED
            or type(expected_archive_sha256) is not str or not HEX64.fullmatch(expected_archive_sha256)
            or type(evidence_sha256) is not str or not HEX64.fullmatch(evidence_sha256)):
        raise ContractError("retention_local_authority_or_scope")
    root = _safe_path(intake.directory, directory=True)
    backup_root = root / RECOVERY_DIR
    _safe_path(intake.db)
    with intake.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM packages WHERE digest=?", (digest,)).fetchone()
        if not row or row[1] != PRODUCER or row[3] != "REJECTED":
            raise ContractError("retention_rejected_terminal_required")
        old = c.execute("SELECT event FROM payload_retirements WHERE digest=?", (digest,)).fetchone()
        usage = retention_usage(c)
        if old:
            event = json.loads(old[0])
            if (row[7] != b"" or event["archive_sha256"] != expected_archive_sha256
                    or event["record_sha256"] != sha256(canonical(_record(row)))):
                raise ContractError("retention_ledger_inconsistent")
            saved = _read_original(backup_root / (digest + ".zip"), MAX_UPLOAD)
            if sha256(saved) != expected_archive_sha256 or len(saved) != event["archive_bytes"]:
                raise ContractError("retention_backup_hash")
            return {**event, "duplicate": True, "usage": usage}
        raw = row[7]
        if not 0 < len(raw) <= MAX_UPLOAD or sha256(raw) != expected_archive_sha256:
            raise ContractError("retention_original_hash")
        manifest, _ = unpack(raw)
        if identity_hash(manifest) != digest or canonical(manifest) != row[6]:
            raise ContractError("retention_original_identity")
        # Reserve the temporary coexistence of the original and recovery copy.
        copy_exists = any((backup_root / (digest + suffix)).exists()
                          for suffix in (".zip", ".zip.pending"))
        additional_copy_bytes = 0 if copy_exists else len(raw)
        if usage["total_retained_archive_bytes"] + additional_copy_bytes > MAX_STORED_ARCHIVE_BYTES:
            raise ContractError("intake_capacity_reached")
        free = os.statvfs(root)
        if free.f_bavail * free.f_frsize - 2 * len(raw) < MIN_FREE_BYTES:
            raise ContractError("intake_capacity_reached")
        absent = _consumer_absence(consumer_directory, digest)
        target = _write_recovery(backup_root, digest, raw, expected_archive_sha256)
        now = datetime.now(timezone.utc)
        event = {"schema_version": 1, "kind": "REJECTED_PAYLOAD_RETIRED",
            "digest": digest, "receipt_id": row[2], "status_preserved": "REJECTED",
            "actor": "Main", "archive_sha256": expected_archive_sha256,
            "archive_bytes": len(raw), "recovery_path": str(target),
            "record_sha256": sha256(canonical(_record(row))),
            "consumer_evidence_sha256": evidence_sha256, "consumer_probe": absent,
            "retired_at": now.isoformat(),
            "delete_not_before": (now + timedelta(days=14)).isoformat(),
            "physical_bytes_reclaimed_claimed": 0}
        _commit_retirement(c, row, event)
        usage = retention_usage(c)
    return {**event, "duplicate": False, "usage": usage}
