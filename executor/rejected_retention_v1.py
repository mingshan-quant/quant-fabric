"""Local Main-only fixed incident retirement; no HTTP route.

Forward policy: 32 loadable retained packages, NOT 32 lifetime identities.
Active plus recovery compressed originals share the adopted storage budget.
A recovery file is not reclaimed space. No automatic deletion or general VERIFIED GC.
"""
from __future__ import annotations
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
import re
from pathlib import Path
import sqlite3
import stat

from producer.contract_v1 import ContractError, HEX64, canonical, identity_hash, sha256

ALLOWED_REJECTED = frozenset({
    "3836f67bc2d3a6b00463e9190d1538ddede2c2a85ae560687b27dcfdfeb43519",
    "069fe04929ae1cdcef441e3a4ff892316cebc8e4998f1ee4cf5026b866e8bd3e",
})
# R40 exact six evidence-only superseded originals, authorized forward by Main.
# Not general VERIFIED garbage collection. Replacement or consumer-bound bytes stay active.
ALLOWED_SUPERSEDED = {'dace66c91a848eac71fcd32727c0efc93e22f47ddd33766f90c217d3da3ca39f': {'replacement': '293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379', 'old_archive_sha256': '3a69b77b2938506db5d125fbc97d2617f0d84a29ebc5d74c903837cd0b6d1f9b', 'new_archive_sha256': 'acafa9925929ddb89471f7a110d8ab576e18aa63b9b20c236b77b2875cff3157'}, '4f5693e8871e0f4c43f565eb1c77514730e9ed8cca15cd4f00a6c136c74a5884': {'replacement': '39ff494e5942f11bc8c030d125ae1d62d75f9c0c99af7a5dcacf539183314ab1', 'old_archive_sha256': '137d1b06bd9af0e25e6bfb29ed6da149222f3048c9cd056bb787b9a13f0c1558', 'new_archive_sha256': '2a0b526360b3306e62ee768245ff4c3c7f2c388c6ac13c4ac578a82e1938d9ac'}, '254544fb531bb729b24524ea136ab8bf5ad721cc8f9ba27b8c999c0d4c2dd1a3': {'replacement': '2f15b75f1147490b47bff800375a69a330d6231f50ee8f4130fd3ceaa6349101', 'old_archive_sha256': '9f307eefa2db8771760e5f4d4794fc3281c5c80af9ae06d9fba6ea204b076ae6', 'new_archive_sha256': '940b575661ee62264f4097c7dcefab05885cb95faa80bc5a8859ad2a0a7f2150'}, 'b8fe33e97c77f50d2e0339d691d62a12ad41234b2e0d5a15f2d7d71dcf1be499': {'replacement': '434a33f24dc1bb82c54affaff8815603d5de1119c4521a42a426745c3cfb08d5', 'old_archive_sha256': 'b968e30d40c6bf1de320267d183f16d5e17513dcbbfdbfab345f67bc6a65e487', 'new_archive_sha256': '12e56bf512983259b6f2bb3e0dc2e73ea8bbaeec9bd8dae2cea5019cb380158c'}, '5c0adfd099f07d67ce4153fbe3de076e3bab5b76da5de1d3d58e6dd84a19220d': {'replacement': 'de25090549c9aa82214b95b9d5a3be9273935b763d07c7c860ac90c2f07c5a4d', 'old_archive_sha256': '459d3217709a8ae06944d9da909bcf1116f0f8ee539131c243db6843360a90df', 'new_archive_sha256': '1fa6c4d8f33d7670c02d7fd45029f5ecfdfe40d0049e94e82c750bde00cec1de'}, '4c54545d0b0e1b459bc9e5e78151407b8408208f79b5a48a5432c190aca966d9': {'replacement': 'd8d20c679f1dc6469837d8c28bb2ccf9968028cf3691578b9b48e016ed8a3990', 'old_archive_sha256': '8ac469fb10dfa8f8b785a3a4073222b0cd6548ce520064e8ea7a96cbd62e6cac', 'new_archive_sha256': 'f6a8dc71a7e0d92e32a2bcda2c66346fc385670919ddab0cf4739ce40ac6a2b2'}}

# Main reviewed 2026-10-23T22:20:09Z; exact eight old unselected TEST packages.
# Source receipt SHA256: efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496
# Not caller-supplied; all superseded replacement and native-run objects excluded.
ALLOWED_NOT_SELECTED = {'f685f01316e476619c62b9ae1dc6c9ebf95d7330bddd6809789ebe1c70a8ef67': {'archive_sha256': '1c18b4d8e4badfa5dd108962186b0e85d59a0b6acd19110a3b4e2037aec4cecc', 'archive_bytes': 2730, 'record_sha256': 'c182b9ecb24c604cdb5930b0c7f28b30e276c9d07b9f58aa3986c2e7b19e52d4', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, 'e28ac759c544f7e0c32ac5702ee7d27b13ef5159a3de16e5f5bb182314158da1': {'archive_sha256': 'd4a9fe684704b74ffa475bebb4f311b2e6ab69cf31e0f2d3d5783f69e2a41fe5', 'archive_bytes': 2733, 'record_sha256': 'e785990bf20255ae94713f3d8ee88a5d46b598baa7413f8eebb21f1b86e89ee1', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, '8f933df495e5a09def7b4dac1a3b63b7d2a0d204d9748c55472d2144a454888a': {'archive_sha256': 'b6db8da6f4c3f562efd54d342234ea9fbdda844f5535c28c2afdf6c6b1520f1b', 'archive_bytes': 2577, 'record_sha256': 'e4c90f647fad7b3fe91a2b01464b77967ee4cf501a5b51bbc3a5a1d02b88ece9', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, '51a958fe1ebb6ac3bb06d3e60bc3cd0fc7ebce6457e6ffdd0e194c979e68f0d3': {'archive_sha256': '201d9a33f3266bd11adc7d5c7f50114171569b33d52994e9307daafce30f8f7d', 'archive_bytes': 2549, 'record_sha256': 'ceeb25696c08d0af5aed686e727f477a9dfda3fee1831a8b793b137ccd784dbe', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, '6582ec4cde56f91c85b40c706ae65581a93582af2fff45b946a03e065071c414': {'archive_sha256': 'f56066314c09a52c419b6966e197b1c8e1e23cee1179734680d53b11afeeff00', 'archive_bytes': 2734, 'record_sha256': '7b82189e096c69ff08e7eaa7c0d1579d5e1918532fa5e3e249f814884dafa1d8', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, '57bb2142cd8d71f3c85014c63180207a5f35d61533ac31b5c581d7ae9b3c483a': {'archive_sha256': '9e8347b9522ac4893bd4a3edd7cd728481a37dbbd65254f4af586cd6fefeb942', 'archive_bytes': 2576, 'record_sha256': '65b52d12c8ce33c10ae9c85fea26a40acf1148f15bcb72829fcacb9b5e9bdb87', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, '424b9f4908ce29cc5206e0675fb5ba2277753898c1bbe9bf55a559aea04e11d5': {'archive_sha256': 'cf01d47a1e27b617a1dc40481edb3ff6dfb2ec3f9bdd7437e1782466200f872c', 'archive_bytes': 2546, 'record_sha256': '108874624300d4781f6190fbad42b00df854ee3d12066ca33e7d2febe870af5a', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, 'af4fa8e762c17954017771e6be6cf4b5e1ba074017620410241ad63aa89e11c2': {'archive_sha256': '3bd7d2d5636838db90fc1d0292134fedc286f11241ad1b96bd8dc998f21e7476', 'archive_bytes': 2568, 'record_sha256': 'bbeb29f123c67723d38dfcd11351f499b7fd868c462f0e097c13b561b52dbcae', 'consumer_evidence_sha256': 'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496'}, 'cbb60b434f5536b4f25b60b83624014f49b54d6e117640eba8490154aa84b2c1': {'archive_sha256': '6bc75697f654f3f0de0c68906e58073574540f961bdec04dd1e0b3a9f6089ec0', 'archive_bytes': 2730, 'record_sha256': '8968cf83921154a988c7092b719db9fbed916f08bb018aad139433a6ced85be5', 'consumer_evidence_sha256': 'b72e7cd5db40aaf3f8153df4d19384ac547387409717b1b5021dae31e4c7a2ae'}, 'f0b349da37e63e7eb2d48e7b283f83e5768ff46cbc60f7a03c2644963c22d118': {'archive_sha256': 'a7e0b1c6c62f0138b803aa3334e8b05ebfd1ed60fba39352dc7a5ffc814a2148', 'archive_bytes': 2726, 'record_sha256': '27a1a8e16d7777bd3e7da44c61aa00167f34182c5132eac6c49831abf0ef07d6', 'consumer_evidence_sha256': '67c9c1cb12ae58d5c544d2c3588b69b7ad56f5c9b3de12c5aff903d78f7a90d8'}}

PRODUCER = "local-01-qfthin"
RECOVERY_DIR = "rejected_payload_recovery"
TABLE = "payload_retirements"


def _automatic_event(raw, digest, producer, state, h, size):
    if type(raw) is not bytes:
        return False
    try:
        e = json.loads(raw)
        at = datetime.fromisoformat(e['retired_at'])
        until = datetime.fromisoformat(e['delete_not_before'])
        return (e.get('schema_version') == 2 and e.get('kind') == 'UNREFERENCED_TEST_PAYLOAD_RETIRED'
            and e.get('actor') == 'Intake.bounded_turnover'
            and (producer == PRODUCER or e.get('producer_id') == producer)
            and state in ('VERIFIED', 'DRYRUN') and e.get('status_preserved') == 'VERIFIED'
            and e.get('digest') == digest and e.get('receipt_id') == 'package-' + digest
            and e.get('archive_sha256') == h and e.get('archive_bytes') == size
            and e.get('economic_rejection_claimed') is False
            and e.get('original_decision') == 'TEST'
            and e.get('physical_bytes_reclaimed_claimed') == 0
            and type(e.get('consumer_inventory_sha256')) is str
            and HEX64.fullmatch(e['consumer_inventory_sha256'])
            and type(e.get('record_sha256')) is str and HEX64.fullmatch(e['record_sha256'])
            and at.tzinfo is not None and until >= at + timedelta(days=14))
    except (ValueError, KeyError, TypeError):
        return False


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
    from executor.research_result_v1 import retained_usage as result_retained_usage
    query = """SELECT p.digest,p.producer,p.status,length(p.archive),
        r.archive_sha256,r.archive_bytes,r.recovery_name,r.event
        FROM packages p LEFT JOIN payload_retirements r ON r.digest=p.digest"""
    active_count = active_bytes = recovery_count = recovery_bytes = 0
    identities = 0
    for digest, producer, state, n, h, size, name, event in c.execute(query):
        identities += 1
        if n > 0 and h is None:
            active_count += 1
            active_bytes += n
            continue
        auto = _automatic_event(event, digest, producer, state, h, size)
        if (n != 0 or not (auto or (digest in ALLOWED_REJECTED and state == "REJECTED")
                         or (digest in ALLOWED_SUPERSEDED and state in ("VERIFIED", "DRYRUN"))
                         or (digest in ALLOWED_NOT_SELECTED and state in ("VERIFIED", "DRYRUN")))
                or (producer != PRODUCER and not auto) or type(h) is not str or not HEX64.fullmatch(h)
                or type(size) is not int or size <= 0 or name != digest + ".zip"
                or type(event) is not bytes):
            raise ContractError("retention_ledger_inconsistent")
        row = c.execute('SELECT * FROM packages WHERE digest=?', (digest,)).fetchone()
        try:
            disposition = json.loads(event)
        except (ValueError, UnicodeError):
            raise ContractError('retention_ledger_inconsistent')
        if not _retired_record_matches(c, row, disposition):
            raise ContractError('retention_ledger_inconsistent')
        if digest in ALLOWED_NOT_SELECTED and not auto:
            pins = _not_selected_pins(digest)
            try:
                disposition = json.loads(event)
            except (ValueError, UnicodeError):
                raise ContractError("retention_ledger_inconsistent")
            if (h != pins['archive_sha256'] or size != pins['archive_bytes']
                    or not _not_selected_event(disposition, digest, pins)):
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
    physical = 0
    # Crash-before-commit files may belong to a still-active, verified row.
    # Their bytes are rechecked below and count against the same 64 MB cap.
    if recovery_root.exists() or recovery_root.is_symlink():
        _safe_path(recovery_root, directory=True)
        for path in recovery_root.iterdir():
            match = re.fullmatch(r'([0-9a-f]{64})\.zip(?:\.pending)?', path.name)
            if match is None:
                raise ContractError("retention_recovery_unknown_entry")
            d = match[1]
            owner = c.execute(query + ' WHERE p.digest=?', (d,)).fetchone()
            if owner is None:
                raise ContractError("retention_recovery_unknown_entry")
            path = _safe_path(path)
            info = path.stat()
            # Only the exact link-before-unlink crash pair can share bytes.
            partner = path.with_name(d + '.zip') if path.name.endswith('.pending') else None
            # A fresh rewrite may have crashed beside an older, complete
            # unregistered target. Only its pending prefix may be incomplete.
            unfinished = partner is not None and owner[4] is None
            if not (0 if unfinished else 1) <= info.st_size <= 2_000_000:
                raise ContractError("retention_backup_size")
            duplicate = (partner is not None and partner.exists()
                and (partner.stat().st_dev, partner.stat().st_ino) == (info.st_dev, info.st_ino))
            if not duplicate:
                physical += info.st_size
            if owner[4] is None:
                original = c.execute("SELECT archive FROM packages WHERE digest=?", (d,)).fetchone()[0]
                saved = _read_original(path, 2_000_000, allow_empty=unfinished)
                # A crash during the copy leaves only an unpublished prefix;
                # the intact SQLite original remains authoritative.
                if saved != original and not (unfinished and original.startswith(saved)):
                    raise ContractError("retention_backup_hash")
    for digest, producer, state, n, h, size, name, event in c.execute(query):
        if h is None:
            continue
        path = recovery_root / name
        if not path.exists():
            raise ContractError("retention_backup_missing")
        saved = _read_original(path, size)
        if len(saved) != size or sha256(saved) != h:
            raise ContractError("retention_backup_hash")
    result_usage = result_retained_usage(c)
    # Optional feedback migration uses this same intake DB. Keep the old
    # eleven-table return shape byte-for-byte when the migration is absent.
    feedback = {}
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    fields = {'research_feedback_sources_v1':('body',),'research_feedback_events_v1':('payload',),
              'research_feedback_ack_transports_v1':('envelope','receipt')}
    feedback_tables = set(fields) | {'research_feedback_ack_v1'}
    if feedback_tables & tables:
        if not feedback_tables <= tables:
            raise ContractError('feedback_storage_schema')
        total = 0
        for table, blobs in fields.items():
            for field in blobs:
                n, bad = c.execute('SELECT COALESCE(SUM(length('+field+')),0),'
                    'COALESCE(SUM(CASE WHEN typeof('+field+")!='blob' OR length("+field+")<=0 THEN 1 ELSE 0 END),0) FROM "+table).fetchone()
                if bad or type(n) is not int or n < 0:
                    raise ContractError('feedback_storage_integrity')
                total += n
        total += c.execute('SELECT COALESCE(SUM(length(actor)+length(updated_at)+length(scope_sha256)+8),0) FROM research_feedback_ack_v1').fetchone()[0]
        feedback = {'feedback_retained_bytes':total}
    return {"active_packages": active_count, "active_archive_bytes": active_bytes,
            "recovery_packages": recovery_count, "recovery_archive_bytes": physical,
            "retired_archive_bytes": recovery_bytes,
            "uncommitted_or_extra_recovery_bytes": physical - recovery_bytes,
            "total_package_identities": identities,
            "total_retained_archive_bytes": active_bytes + physical,
            **result_usage,
            **feedback,
            "total_retained_bytes": active_bytes + physical + result_usage['total_research_result_bytes']
                + feedback.get('feedback_retained_bytes',0)}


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


def _read_original(path, maximum, *, allow_empty=False, sync=False):
    p = _safe_path(path)
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        s = os.fstat(fd)
        if (not stat.S_ISREG(s.st_mode) or s.st_size < (0 if allow_empty else 1)
                or s.st_size > maximum):
            raise ContractError("retention_backup_size")
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(maximum + 1)
        if len(raw) != s.st_size:
            raise ContractError("retention_backup_size")
        if sync:
            os.fsync(fd)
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
    exists = directory.exists() or directory.is_symlink()
    if exists:
        directory = _safe_path(directory, directory=True)
    with ExitStack() as descriptors:
        if not exists or not any(directory.iterdir()):
            # Open before metadata changes so this descriptor observes their
            # writeback errors. An empty failed initialization is rewritten;
            # registered or unknown contents are never removed here.
            parent_fd = os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.callback(os.close, parent_fd)
            if exists:
                old_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    directory.rmdir()  # Refuses a concurrent nonempty directory.
                    directory.mkdir(mode=0o700)
                finally:
                    os.close(old_fd)
            else:
                directory.mkdir(mode=0o700)
            os.fsync(parent_fd)
        directory = _safe_path(directory, directory=True)
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.callback(os.close, directory_fd)
        target = directory / (digest + ".zip")
        temporary = directory / (digest + ".zip.pending")
        published = target.exists() or target.is_symlink()
        if published:
            saved = _read_original(target, len(raw))
            if saved != raw or sha256(saved) != expected_hash:
                raise ContractError("retention_backup_hash")
        stale_fd = None
        try:
            if temporary.exists() or temporary.is_symlink():
                pending = _read_original(temporary, len(raw), allow_empty=True)
                if not raw.startswith(pending):
                    raise ContractError("retention_backup_conflict")
                # Keep the old inode alive until the new one exists. A later
                # successful fsync of a previously failed inode is not a rewrite.
                stale_fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
                temporary.unlink()
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        finally:
            if stale_fd is not None:
                os.close(stale_fd)
        try:
            with os.fdopen(fd, "wb", closefd=False) as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
        finally:
            os.close(fd)
        # All callers hold the original locks and still have the complete SQL
        # package. Registered recoveries never enter this writer. Validate the
        # fresh copy on the descriptor synchronized before its publication.
        saved = _read_original(temporary, len(raw), sync=True)
        if saved != raw or sha256(saved) != expected_hash:
            raise ContractError("retention_backup_hash")
        if published:
            os.replace(temporary, target)
        else:
            os.link(temporary, target, follow_symlinks=False)
            temporary.unlink()
        # Keep the descriptor opened before create/link/replace/unlink; opening
        # it after publication could miss an earlier writeback error.
        os.fsync(directory_fd)
        return target


def _additional_copy_bytes(directory, digest, size):
    """Reserve the full fresh inode while validated old copies still exist."""
    return size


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


def _retired_record_matches(c, row, event):
    current = _record(row)
    expected = event.get('record_sha256') if type(event) is dict else None
    if sha256(canonical(current)) == expected:
        return True
    # The existing intake can later accept a real DRYRUN receipt. That forward
    # state transition does not change the archived signature or original event.
    if row[3] != 'DRYRUN' or row[4] != '' or event.get('status_preserved') != 'VERIFIED':
        return False
    if not c.execute("SELECT 1 FROM events WHERE receipt=? AND status='DRYRUN' LIMIT 1", (row[2],)).fetchone():
        return False
    original = {**current, 'status': 'VERIFIED', 'reason': 'awaiting_isolated_dryrun'}
    return sha256(canonical(original)) == expected


def _commit_retirement(c, row, event):
    digest = row[0]
    c.execute("INSERT INTO payload_retirements VALUES(?,?,?,?,?,?)",
        (digest, event["archive_sha256"], event["archive_bytes"], digest + ".zip",
         event["record_sha256"], canonical(event)))
    changed = c.execute("UPDATE packages SET archive=? WHERE digest=? AND status=? AND archive=?",
                        (b"", digest, row[3], row[7])).rowcount
    if changed != 1:
        raise ContractError("retention_compare_and_swap")


def retire_rejected(intake, digest, *, expected_archive_sha256,
                    consumer_directory, evidence_sha256, actor):
    """No HTTP exposure. Main must also review the complete deployed consumer inventory.

    Fixed allowlist is this incident's two objects only. Evidence hash binds
    Main's independent no-other-consumer/authority receipt, not a bearer token.
    The known native consumer ledger and package directory are checked again.
    """
    from executor.intake_v1 import MAX_UPLOAD, MIN_FREE_BYTES, unpack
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
        additional_copy_bytes = _additional_copy_bytes(backup_root, digest, len(raw))
        if usage["total_retained_bytes"] + additional_copy_bytes > intake.retained_limit():
            raise ContractError("intake_capacity_reached")
        intake.reserve_retained_write(c, usage, additional_copy_bytes)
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


def _evidence_data(raw):
    """Evidence is hash-bound data, not the RFC8785 signed-object subset."""
    from executor.intake_v1 import _json_data
    from producer.contract_v1 import _valid_string
    value = _json_data(raw)  # Duplicate keys, nonfinite numbers and bad UTF-8 reject.
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            _valid_string(item)
        elif isinstance(item, dict):
            for key, child in item.items():
                _valid_string(key)
                pending.append(child)
        elif isinstance(item, list):
            pending.extend(item)
    return value


def _superseded_pair(intake, old, replacement, pins):
    """Exact approved original bytes and semantic relation, not just class/name."""
    from executor.intake_v1 import unpack, validate_file_bindings
    from producer.contract_v1 import verify, utc
    if (old[1] != PRODUCER or replacement[1] != PRODUCER
            or old[3] != 'VERIFIED' or replacement[3] not in ('VERIFIED', 'DRYRUN')
            or not old[7] or not replacement[7]
            or sha256(old[7]) != pins['old_archive_sha256']
            or sha256(replacement[7]) != pins['new_archive_sha256']):
        raise ContractError('retention_superseded_original_hash_or_state')
    om, of = unpack(old[7]); nm, nf = unpack(replacement[7])
    if (identity_hash(om) != old[0] or identity_hash(nm) != replacement[0]
            or canonical(om) != old[6] or canonical(nm) != replacement[6]):
        raise ContractError('retention_superseded_original_identity')
    key = intake.key(PRODUCER)
    verify(om, key); verify(nm, key)
    validate_file_bindings(om, of); validate_file_bindings(nm, nf)
    if (om.get('test') is not True or nm.get('test') is not True
            or set(of) != set(nf)
            or any(of[n] != nf[n] for n in ('strategy.py', 'params.json', 'config_fragment.json'))
            or {k for k in set(om) | set(nm) if om.get(k) != nm.get(k)}
               != {'expires_at', 'files', 'signature'}
            or utc(nm['expires_at']) <= utc(om['expires_at'])):
        raise ContractError('retention_superseded_semantics_not_exact')
    oe, ne = _evidence_data(of['evidence.json']), _evidence_data(nf['evidence.json'])
    if (type(oe) is not dict or type(ne) is not dict
            or set(oe) != set(ne)
            or {k for k in oe if oe[k] != ne[k]} != {'data_sha256', 'funding_basis'}):
        raise ContractError('retention_superseded_evidence_delta')
    return {'strategy_class': om['strategy_class'], 'package_version': om['package_version'],
            'same_bytes': ['strategy.py', 'params.json', 'config_fragment.json'],
            'changed_evidence_fields': ['data_sha256', 'funding_basis'],
            'changed_manifest_fields': ['expires_at', 'files', 'signature'],
            'economic_rejection_claimed': False}


def retire_superseded(intake, digest, *, consumer_directory, evidence_sha256, actor):
    """Main local fixed-six handoff; consumer DB lock precedes intake lock.

    Uses Consumer.prepare's lock ordering to prevent checking zero references
    while another producer prepares the same old payload. No HTTP/auto GC.
    Existing receipt/status/events remain byte-identical; payload only moves to
    retained recovery under the same total cap, with a separate forward event.
    """
    from executor.intake_v1 import MAX_UPLOAD, MIN_FREE_BYTES
    if (actor != 'Main' or digest not in ALLOWED_SUPERSEDED
            or type(evidence_sha256) is not str or not HEX64.fullmatch(evidence_sha256)):
        raise ContractError('retention_local_authority_or_scope')
    pins = ALLOWED_SUPERSEDED[digest]
    root = _safe_path(intake.directory, directory=True); _safe_path(intake.db)
    cr = _safe_path(consumer_directory, directory=True)
    cdb = _safe_path(cr / 'consumer.sqlite3')
    # Explicitly open existing DB; lock only, never create/migrate/clear it.
    with closing(sqlite3.connect(cdb.as_uri()+'?mode=rw', uri=True, timeout=5,
                                isolation_level=None)) as cc:
        cc.execute('PRAGMA trusted_schema=OFF'); cc.execute('BEGIN IMMEDIATE')
        try:
            with intake.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                row = c.execute('SELECT * FROM packages WHERE digest=?', (digest,)).fetchone()
                replacement = c.execute('SELECT * FROM packages WHERE digest=?',
                                        (pins['replacement'],)).fetchone()
                if not row or not replacement or row[1] != PRODUCER or row[3] != 'VERIFIED':
                    raise ContractError('retention_superseded_original_hash_or_state')
                usage = retention_usage(c)
                previous = c.execute('SELECT event FROM payload_retirements WHERE digest=?',
                                     (digest,)).fetchone()
                if previous:
                    event = json.loads(previous[0])
                    if (row[7] != b'' or event.get('kind') != 'SUPERSEDED_VERIFIED_PAYLOAD_RETIRED'
                            or event.get('replacement_digest') != pins['replacement']
                            or event.get('archive_sha256') != pins['old_archive_sha256']
                            or event.get('record_sha256') != sha256(canonical(_record(row)))):
                        raise ContractError('retention_ledger_inconsistent')
                    return {**event, 'duplicate': True, 'usage': usage}
                relation = _superseded_pair(intake, row, replacement, pins)
                raw = row[7]
                if not 0 < len(raw) <= MAX_UPLOAD:
                    raise ContractError('retention_backup_size')
                absent = _consumer_absence(cr, digest)
                backup_root = root / RECOVERY_DIR
                additional_copy_bytes = _additional_copy_bytes(backup_root, digest, len(raw))
                if usage['total_retained_bytes'] + additional_copy_bytes > intake.retained_limit():
                    raise ContractError('intake_capacity_reached')
                intake.reserve_retained_write(c, usage, additional_copy_bytes)
                free = os.statvfs(root)
                if free.f_bavail * free.f_frsize - 2*len(raw) < MIN_FREE_BYTES:
                    raise ContractError('intake_capacity_reached')
                target = _write_recovery(backup_root, digest, raw, pins['old_archive_sha256'])
                now = datetime.now(timezone.utc)
                event = {'schema_version': 1, 'kind': 'SUPERSEDED_VERIFIED_PAYLOAD_RETIRED',
                    'digest': digest, 'receipt_id': row[2], 'status_preserved': 'VERIFIED',
                    'actor': 'Main', 'archive_sha256': pins['old_archive_sha256'],
                    'archive_bytes': len(raw), 'recovery_path': str(target),
                    'record_sha256': sha256(canonical(_record(row))),
                    'replacement_digest': pins['replacement'],
                    'replacement_archive_sha256': pins['new_archive_sha256'],
                    'replacement_record_sha256': sha256(canonical(_record(replacement))),
                    'relation': relation, 'consumer_evidence_sha256': evidence_sha256,
                    'consumer_probe': absent, 'retired_at': now.isoformat(),
                    'delete_not_before': (now+timedelta(days=14)).isoformat(),
                    'physical_bytes_reclaimed_claimed': 0}
                _commit_retirement(c, row, event)
                usage = retention_usage(c)
            return {**event, 'duplicate': False, 'usage': usage}
        finally:
            cc.rollback()


def _not_selected_pins(digest):
    pins = ALLOWED_NOT_SELECTED.get(digest)
    keys = {'archive_sha256', 'archive_bytes', 'record_sha256', 'consumer_evidence_sha256'}
    if (type(digest) is not str or not HEX64.fullmatch(digest)
            or digest in ALLOWED_REJECTED or digest in ALLOWED_SUPERSEDED
            or any(p.get('replacement') == digest for p in ALLOWED_SUPERSEDED.values())
            or type(pins) is not dict or set(pins) != keys
            or type(pins['archive_bytes']) is not int or not 0 < pins['archive_bytes'] <= 2_000_000
            or any(type(pins[k]) is not str or not HEX64.fullmatch(pins[k]) for k in keys - {'archive_bytes'})):
        raise ContractError('retention_local_authority_or_scope')
    return pins


SELECTION_LOCK_PROTOCOL = 'CONSUMER_SQLITE_SELECTION_CAS_V1'


def _selection_writer_inventory(policy):
    """Verify Main's deployed writer closure, not a producer authorization claim.

    Main must audit that every listed entrypoint actually takes the same lock,
    and that this list includes ALL legitimate writers. A source hash or a
    protocol string alone cannot prove that property. Missing/changed sources
    fail closed; no automatic inventory repair or acceptance is provided.
    """
    from producer.contract_v1 import strict_json
    path = policy['selection_writer_inventory']
    raw = _read_original(path, 50_000)
    if sha256(raw) != policy['selection_writer_inventory_sha256']:
        raise ContractError('retention_selection_writer_inventory_changed')
    value = strict_json(raw)
    keys = {'schema_version', 'lock_protocol', 'consumer_db', 'selection_files',
            'writers', 'review_ref'}
    if (type(value) is not dict or set(value) != keys
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or value['lock_protocol'] != SELECTION_LOCK_PROTOCOL
            or value['consumer_db'] != str(policy['consumer_directory'] / 'consumer.sqlite3')
            or value['selection_files'] != [str(p) for p in policy['selection_files']]
            or type(value['review_ref']) is not str or not 1 <= len(value['review_ref']) <= 512
            or type(value['writers']) is not list or not 1 <= len(value['writers']) <= 16):
        raise ContractError('retention_selection_writer_inventory_unknown')
    seen = set()
    for writer in value['writers']:
        if (type(writer) is not dict or set(writer) != {'source_path', 'source_sha256', 'entrypoint'}
                or type(writer['source_path']) is not str or not Path(writer['source_path']).is_absolute()
                or type(writer['source_sha256']) is not str or not HEX64.fullmatch(writer['source_sha256'])
                or type(writer['entrypoint']) is not str or not 1 <= len(writer['entrypoint']) <= 128
                or not writer['entrypoint'].isascii()
                or any(not (ch.isalnum() or ch in '._') for ch in writer['entrypoint'])):
            raise ContractError('retention_selection_writer_inventory_unknown')
        identity = (writer['source_path'], writer['entrypoint'])
        if identity in seen:
            raise ContractError('retention_selection_writer_inventory_unknown')
        seen.add(identity)
        if sha256(_read_original(writer['source_path'], 256_000)) != writer['source_sha256']:
            raise ContractError('retention_selection_writer_source_changed')
    return value


def checked_turnover_policy(consumer_directory, inventory_sha256, selection_files,
                            selection_writer_inventory=None,
                            selection_writer_inventory_sha256=None):
    """Main-only deployment policy, never a producer-supplied object list.

    Main must first attest that all deployed readers support archived payloads
    and this is their complete consumer inventory. Fresh references are still
    re-read on every operation; the inventory hash is not a liveness lease.
    """
    if type(inventory_sha256) is not str or not HEX64.fullmatch(inventory_sha256):
        raise ContractError('retention_consumer_inventory_required')
    root = _safe_path(consumer_directory, directory=True)
    _safe_path(root / 'consumer.sqlite3')
    if type(selection_files) not in (list, tuple) or not 1 <= len(selection_files) <= 8:
        raise ContractError('retention_selection_inventory_required')
    if (selection_writer_inventory is None or type(selection_writer_inventory_sha256) is not str
            or not HEX64.fullmatch(selection_writer_inventory_sha256)):
        raise ContractError('retention_selection_writer_inventory_required')
    policy = {'consumer_directory': root, 'inventory_sha256': inventory_sha256,
              'selection_files': tuple(_safe_path(p) for p in selection_files),
              'selection_writer_inventory': _safe_path(selection_writer_inventory),
              'selection_writer_inventory_sha256': selection_writer_inventory_sha256}
    _selection_writer_inventory(policy)
    _selection_refs(policy)
    return policy


def _selection_refs(policy):
    from producer.contract_v1 import strict_json
    selected, snapshots = set(), []
    for path in policy['selection_files']:
        raw = _read_original(path, 50_000)
        value = strict_json(raw)
        if (type(value) is not dict or type(value.get('selected_package_sha256')) is not str
                or not HEX64.fullmatch(value['selected_package_sha256'])):
            raise ContractError('retention_selection_schema_unknown')
        selected.add(value['selected_package_sha256'])
        snapshots.append({'path': str(path), 'sha256': sha256(raw)})
    return selected, snapshots


@contextmanager
def turnover_consumer_lock(policy, *, nonblocking=False):
    """Exact same consumer-before-intake order as Consumer.prepare."""
    root = _safe_path(policy['consumer_directory'], directory=True)
    db = _safe_path(root / 'consumer.sqlite3')
    with closing(sqlite3.connect(db.as_uri()+'?mode=rw', uri=True, timeout=0 if nonblocking else 5,
                                isolation_level=None)) as c:
        c.execute('PRAGMA trusted_schema=OFF')
        try:
            c.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError as exc:
            code = getattr(exc, 'sqlite_errorcode', None)
            if nonblocking and type(code) is int and code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ContractError('retention_consumer_busy_retry') from None
            raise
        try:
            columns = {r[1] for r in c.execute('PRAGMA table_info(runs)')}
            if not {'digest', 'run_id', 'status', 'prepared_at', 'record'}.issubset(columns):
                raise ContractError('retention_consumer_schema_unknown')
            # Every legitimate selection writer must take this SAME transaction
            # before changing a selection file, including its atomic replace.
            _selection_writer_inventory(policy)
            yield
        finally:
            c.rollback()


def selection_compare_and_swap(policy, *, selection_file, expected_sha256,
                               selected_package_sha256):
    """Local Main-only, fixed-file/fixed-field selection update under the lock.

    This is not an HTTP endpoint, a command runner, or a general file writer.
    Full native-config writers retain their existing schema/CAS and must wrap
    their original write with turnover_consumer_lock. They cannot use this
    single-field operation to silently change run/config identity.

    A crash after atomic replace can leave the new file with no returned
    receipt. The caller must read/reconcile the actual hash; a stale expected
    hash is never silently retried or reported as a completed transaction.
    """
    from producer.contract_v1 import strict_json
    path = Path(selection_file).absolute()
    if (path not in policy['selection_files'] or type(expected_sha256) is not str
            or not HEX64.fullmatch(expected_sha256)
            or type(selected_package_sha256) is not str or not HEX64.fullmatch(selected_package_sha256)):
        raise ContractError('retention_selection_cas_scope')
    with turnover_consumer_lock(policy):
        raw = _read_original(path, 50_000)
        if sha256(raw) != expected_sha256:
            raise ContractError('retention_selection_cas_conflict')
        value = strict_json(raw)
        if (type(value) is not dict or type(value.get('selected_package_sha256')) is not str
                or not HEX64.fullmatch(value['selected_package_sha256'])):
            raise ContractError('retention_selection_schema_unknown')
        previous = value['selected_package_sha256']
        value['selected_package_sha256'] = selected_package_sha256
        new = canonical(value)
        if len(new) > 50_000:
            raise ContractError('retention_selection_cas_size')
        if new != raw:
            # Existing originals remain authoritative until one atomic replace.
            temporary = path.with_name(path.name + '.selection-cas-' + os.urandom(12).hex())
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         stat.S_IMODE(path.stat().st_mode))
            try:
                with os.fdopen(fd, 'wb', closefd=False) as f:
                    f.write(new); f.flush(); os.fsync(f.fileno())
                os.replace(temporary, path); _fsync_dir(path.parent)
            finally:
                os.close(fd)
                if temporary.exists():
                    temporary.unlink(); _fsync_dir(path.parent)
        observed = _read_original(path, 50_000)
        if observed != new:
            raise ContractError('retention_selection_cas_readback')
        return {'schema_version': 1, 'kind': 'SELECTION_CAS_APPLIED',
                'lock_protocol': SELECTION_LOCK_PROTOCOL, 'selection_file': str(path),
                'before_sha256': expected_sha256, 'after_sha256': sha256(observed),
                'previous_selected_package_sha256': previous,
                'selected_package_sha256': selected_package_sha256,
                'writer_inventory_sha256': policy['selection_writer_inventory_sha256'],
                'applied_at': datetime.now(timezone.utc).isoformat(), 'changed': raw != new}


def retire_one_unreferenced(intake, c, policy):
    """Called under both existing locks; at most one payload, no history deletion.

    Every historical run, selected object, unknown state, package directory and
    known recovery dependency is protected. No run-terminal inference is made
    from ROUND_CLOSED or STOPPED. Full protected inventory causes backpressure.
    """
    from executor.intake_v1 import (MAX_UPLOAD,
        MIN_FREE_BYTES, unpack, validate_file_bindings)
    from producer.contract_v1 import validate_manifest, verify, utc
    root = _safe_path(intake.directory, directory=True)
    selected, selection_snapshots = _selection_refs(policy)
    replacements = {v['replacement'] for v in ALLOWED_SUPERSEDED.values()}
    prior = c.execute("SELECT event FROM payload_retirements "
                      "WHERE json_extract(event,'$.replacement_digest') IS NOT NULL")
    for (raw_event,) in prior:
        event = json.loads(raw_event)
        replacement = event.get('replacement_digest')
        if replacement:
            replacements.add(replacement)
    # Active payloads remain bounded by the original 32 slots. Historical
    # retirement identities do not impose a second, hidden lifetime limit.
    rows = c.execute('SELECT * FROM packages WHERE length(archive)>0 ORDER BY rowid')
    protected, protected_count = [], 0
    def protect(digest, reason):
        nonlocal protected_count
        protected_count += 1
        if len(protected) < 32:
            protected.append({'package_sha256': digest if type(digest) is str and HEX64.fullmatch(digest) else 'UNKNOWN',
                              'reason': reason})
    def protection_summary(complete):
        return {'protected_candidate_count': protected_count, 'protected_candidates': protected,
                'protected_candidates_truncated': protected_count > len(protected),
                'protection_scan_complete': complete}
    for row in rows:
        digest, raw = row[0], row[7]
        if row[3] != 'VERIFIED':
            protect(digest, 'state_not_eligible'); continue
        if digest in selected | replacements:
            protect(digest, 'selection_or_recovery_reference'); continue
        try:
            absent = _consumer_absence(policy['consumer_directory'], digest)
        except ContractError as exc:
            if str(exc) in ('retention_consumer_reference', 'retention_consumer_directory_reference'):
                protect(digest, str(exc)); continue
            raise
        # Registration/key errors are global, not a candidate's ineligibility.
        key = intake.key(row[1])
        if type(key) is not str or not HEX64.fullmatch(key):
            raise ContractError('public_key_format')
        stage = 'archive'
        try:
            manifest, files = unpack(raw)
            stage = 'manifest'
            if type(manifest) is not dict:
                raise ContractError('manifest_object_required')
            validate_manifest(manifest, now=utc(manifest.get('generated_at')))
            stage = 'signature'
            verify(manifest, key)
            stage = 'files'
            validate_file_bindings(manifest, files)
            stage = 'identity'
            if (identity_hash(manifest) != digest or canonical(manifest) != row[6]
                    or manifest['producer_id'] != row[1]):
                raise ContractError('retention_original_identity')
            stage = 'evidence'
            evidence = _evidence_data(files['evidence.json'])
        except ContractError as exc:
            # Old admitted data is not necessarily eligible under the stricter
            # retirement reader. Keep its bytes/receipt and try the next row.
            # No DB/selector/consumer/custody operations are inside this catch.
            code = str(exc)
            if code not in ('illegal_unicode', 'signature_invalid', 'signature_format',
                            'file_bytes_or_hash', 'retention_original_identity'):
                code = 'candidate_' + stage + '_invalid'
            protect(digest, code)
            continue
        if (manifest.get('test') is not True or type(evidence) is not dict
                or evidence.get('decision') != 'TEST'):
            protect(digest, 'not_unreferenced_test_verdict'); continue
        usage = retention_usage(c)
        backup_root = root / RECOVERY_DIR
        additional_copy_bytes = _additional_copy_bytes(backup_root, digest, len(raw))
        if usage['total_retained_bytes'] + additional_copy_bytes > intake.retained_limit():
            raise ContractError('intake_capacity_reached')
        intake.reserve_retained_write(c, usage, additional_copy_bytes)
        free = os.statvfs(root)
        if free.f_bavail*free.f_frsize - 2*len(raw) < MIN_FREE_BYTES:
            raise ContractError('intake_capacity_reached')
        target = _write_recovery(backup_root, digest, raw, sha256(raw))
        # The audited writer closure shares the consumer lock. This comparison
        # is additional corruption detection, NOT the source of atomicity.
        if _selection_refs(policy) != (selected, selection_snapshots):
            raise ContractError('retention_selection_changed')
        _consumer_absence(policy['consumer_directory'], digest)
        now = datetime.now(timezone.utc)
        event = {'schema_version': 2, 'kind': 'UNREFERENCED_TEST_PAYLOAD_RETIRED',
            'producer_id': row[1],
            'digest': digest, 'receipt_id': row[2], 'status_preserved': row[3],
            'actor': 'Intake.bounded_turnover', 'archive_sha256': sha256(raw),
            'archive_bytes': len(raw), 'recovery_path': str(target),
            'record_sha256': sha256(canonical(_record(row))),
            'consumer_inventory_sha256': policy['inventory_sha256'],
            'selection_snapshots': selection_snapshots, 'consumer_probe': absent,
            'original_decision': 'TEST', 'economic_rejection_claimed': False,
            'retired_at': now.isoformat(), 'delete_not_before': (now+timedelta(days=14)).isoformat(),
            'physical_bytes_reclaimed_claimed': 0}
        event.update(protection_summary(False))
        _commit_retirement(c, row, event)
        return event
    failure = ContractError('intake_capacity_protected_set_full')
    # Same fixed remote reason; bounded local diagnostic survives transaction
    # rollback. Do not append maintenance to business events or add a new table.
    failure.retention_protection = protection_summary(True)
    raise failure


def read_retired_payload(intake, c, digest):
    """Original consumer's hash-verified archive read; never re-admits a slot.

    Consumer.prepare already owns the consumer lock. It subsequently rechecks
    signature, manifest, file bindings, expiry and configuration as normal.
    """
    row = c.execute('SELECT * FROM packages WHERE digest=?', (digest,)).fetchone()
    if not row or row[7] != b'':
        raise ContractError('retention_retired_payload_required')
    retention_usage(c)  # Original ledger/recovery integrity, including all caps.
    old = c.execute('SELECT archive_sha256,archive_bytes,recovery_name,record_sha256 '
                    'FROM payload_retirements WHERE digest=?', (digest,)).fetchone()
    if not old or old[2] != digest+'.zip':
        raise ContractError('retention_restore_record_binding')
    raw = _read_original(intake.directory / RECOVERY_DIR / old[2], old[1])
    if len(raw) != old[1] or sha256(raw) != old[0]:
        raise ContractError('retention_backup_hash')
    return raw


def _not_selected_event(event, digest, pins):
    return (type(event) is dict
        and event.get('kind') == 'NOT_SELECTED_TEST_PAYLOAD_RETIRED'
        and event.get('disposition') == 'ARCHIVED_NOT_SELECTED'
        and event.get('economic_rejection_claimed') is False
        and event.get('digest') == digest and event.get('receipt_id') == 'package-' + digest
        and event.get('status_preserved') == 'VERIFIED' and event.get('actor') == 'Main'
        and event.get('archive_sha256') == pins['archive_sha256']
        and event.get('archive_bytes') == pins['archive_bytes']
        and event.get('record_sha256') == pins['record_sha256']
        and event.get('consumer_evidence_sha256') == pins['consumer_evidence_sha256'])


def retire_not_selected(intake, digest, *, consumer_directory, evidence_sha256, actor):
    """Local Main-only exact-list cold archive. Not an economic rejection.

    Main's fixed evidence pin covers ALL deployed consumers and the reviewed
    not-selected decision. Actor text or proof-of-hash is not authorization.
    The original consumer ledger is locked and rechecked; any historical run
    protects the package. No automatic selection, upload route or deletion.
    """
    from executor.intake_v1 import (MAX_UPLOAD,
        MIN_FREE_BYTES, unpack, validate_file_bindings)
    from producer.contract_v1 import validate_manifest, verify
    pins = _not_selected_pins(digest)
    if actor != 'Main' or evidence_sha256 != pins['consumer_evidence_sha256']:
        raise ContractError('retention_local_authority_or_scope')
    root = _safe_path(intake.directory, directory=True); _safe_path(intake.db)
    cr = _safe_path(consumer_directory, directory=True)
    cdb = _safe_path(cr / 'consumer.sqlite3')
    with closing(sqlite3.connect(cdb.as_uri()+'?mode=rw', uri=True, timeout=5,
                                isolation_level=None)) as cc:
        cc.execute('PRAGMA trusted_schema=OFF'); cc.execute('BEGIN IMMEDIATE')
        try:
            with intake.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                row = c.execute('SELECT * FROM packages WHERE digest=?', (digest,)).fetchone()
                if (not row or row[1] != PRODUCER or row[3] != 'VERIFIED'
                        or sha256(canonical(_record(row))) != pins['record_sha256']):
                    raise ContractError('retention_not_selected_original_hash_or_state')
                usage = retention_usage(c)
                absent = _consumer_absence(cr, digest)
                previous = c.execute('SELECT event FROM payload_retirements WHERE digest=?',
                                     (digest,)).fetchone()
                if previous:
                    event = json.loads(previous[0])
                    if row[7] != b'' or not _not_selected_event(event, digest, pins):
                        raise ContractError('retention_ledger_inconsistent')
                    return {**event, 'duplicate': True, 'usage': usage}
                raw = row[7]
                if (not 0 < len(raw) <= MAX_UPLOAD or len(raw) != pins['archive_bytes']
                        or sha256(raw) != pins['archive_sha256']):
                    raise ContractError('retention_original_hash')
                manifest, files = unpack(raw)
                validate_manifest(manifest); verify(manifest, intake.key(PRODUCER))
                validate_file_bindings(manifest, files)
                if (identity_hash(manifest) != digest or canonical(manifest) != row[6]
                        or manifest.get('test') is not True or manifest.get('producer_id') != PRODUCER):
                    raise ContractError('retention_not_selected_test_identity')
                backup_root = root / RECOVERY_DIR
                additional_copy_bytes = _additional_copy_bytes(backup_root, digest, len(raw))
                if usage['total_retained_bytes'] + additional_copy_bytes > intake.retained_limit():
                    raise ContractError('intake_capacity_reached')
                intake.reserve_retained_write(c, usage, additional_copy_bytes)
                free = os.statvfs(root)
                if free.f_bavail * free.f_frsize - 2*len(raw) < MIN_FREE_BYTES:
                    raise ContractError('intake_capacity_reached')
                target = _write_recovery(backup_root, digest, raw, pins['archive_sha256'])
                now = datetime.now(timezone.utc)
                event = {'schema_version': 1, 'kind': 'NOT_SELECTED_TEST_PAYLOAD_RETIRED',
                    'disposition': 'ARCHIVED_NOT_SELECTED', 'economic_rejection_claimed': False,
                    'digest': digest, 'receipt_id': row[2], 'status_preserved': 'VERIFIED',
                    'actor': 'Main', 'archive_sha256': pins['archive_sha256'],
                    'archive_bytes': len(raw), 'recovery_path': str(target),
                    'record_sha256': pins['record_sha256'],
                    'consumer_evidence_sha256': evidence_sha256, 'consumer_probe': absent,
                    'retired_at': now.isoformat(),
                    'delete_not_before': (now+timedelta(days=14)).isoformat(),
                    'physical_bytes_reclaimed_claimed': 0}
                _commit_retirement(c, row, event)
                usage = retention_usage(c)
            return {**event, 'duplicate': False, 'usage': usage}
        finally:
            cc.rollback()
