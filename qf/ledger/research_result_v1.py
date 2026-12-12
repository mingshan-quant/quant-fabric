"""Bounded signed per-candidate receipts; no strategy ZIP or qualification claim.

Uses the existing registered producer and intake SQLite. Original decisions are
data: TEST is not rewritten to REJECT and KEEP here cannot authorize execution.
Immutable result identity is separate from a fresh signed transport nonce.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
import stat
import logging

from producer.contract_v1 import (ContractError, HEX64, IDENTIFIER, canonical,
    identity_hash, sha256, strict_json, utc, verify)

MAX_RESULT_BYTES = 12_000
MAX_RESULTS = 4096
MAX_TRANSPORTS = 8192
MAX_RETAINED_BYTES = 8_000_000
MIN_FREE_BYTES = 512 * 1024 * 1024
ENVELOPE = {"schema_version", "kind", "producer_id", "result", "result_sha256",
            "sent_at", "nonce", "signature"}
RESULT = {"candidate_sha256", "input_sha256", "evaluation_sha256",
          "original_decision", "result_file_sha256", "completed_at", "original_ref"}
LEGACY_CAPACITY = object()


@dataclass(frozen=True)
class Capacity:
    """Explicit local policy. No guessed throughput or automatic adoption.

    physical_limit includes the SQLite file (and indexes), WAL, SHM, rollback
    journal and every retained backup supplied by the adopting operator.
    """
    results: int
    transports: int
    logical_bytes: int
    full_retained_bytes: int
    physical_bytes: int
    write_reserve_bytes: int
    backup_paths: tuple = ()

    def __post_init__(self):
        for name in ('results', 'transports', 'logical_bytes', 'full_retained_bytes',
                     'physical_bytes', 'write_reserve_bytes'):
            if type(getattr(self, name)) is not int or not 0 < getattr(self, name) <= 2**53 - 1:
                raise ContractError('research_result_capacity_policy')
        if self.full_retained_bytes < self.logical_bytes or self.write_reserve_bytes < MAX_RESULT_BYTES:
            raise ContractError('research_result_capacity_policy')
        if type(self.backup_paths) is not tuple:
            raise ContractError('research_result_backup_inventory')

    def to_document(self):
        return {'schema_version': 1, **{name: getattr(self, name) for name in
            ('results', 'transports', 'logical_bytes', 'full_retained_bytes',
             'physical_bytes', 'write_reserve_bytes')},
            'backup_paths': [str(path) for path in self.backup_paths]}

    @classmethod
    def from_document(cls, value):
        fields = {'results', 'transports', 'logical_bytes', 'full_retained_bytes',
                  'physical_bytes', 'write_reserve_bytes'}
        if (type(value) is not dict or set(value) != fields | {'schema_version', 'backup_paths'}
                or type(value['schema_version']) is not int or value['schema_version'] != 1
                or type(value['backup_paths']) is not list
                or any(type(path) is not str or '\0' in path or not Path(path).is_absolute()
                       or '..' in Path(path).parts for path in value['backup_paths'])
                or len(set(value['backup_paths'])) != len(value['backup_paths'])):
            raise ContractError('research_result_capacity_policy')
        return cls(**{name: value[name] for name in fields}, backup_paths=tuple(value['backup_paths']))


def physical_usage(c, backup_paths=()):
    """Account allocated files, without opening backup contents or secrets."""
    db = Path(c.execute('PRAGMA database_list').fetchone()[2])
    if not db.is_absolute():
        raise ContractError('research_result_storage_path')
    paths = [db, *(Path(str(db) + suffix) for suffix in ('-wal', '-shm', '-journal'))]
    # Recovery ZIPs coexist outside SQLite and may be created after adoption.
    # retention_usage validates their identities before any writer calls here.
    from executor.rejected_retention_v1 import RECOVERY_DIR
    recovery = db.parent / RECOVERY_DIR
    recovery_paths = set()
    if recovery.exists() or recovery.is_symlink():
        if recovery.is_symlink() or recovery.resolve() != recovery or not recovery.is_dir():
            raise ContractError('research_result_storage_path')
        recovery_paths = set(recovery.iterdir())
        paths.extend(sorted(recovery_paths))
    for value in backup_paths:
        path = Path(value)
        if not path.is_absolute() or path in paths:
            raise ContractError('research_result_backup_inventory')
        paths.append(path)
    total = 0
    seen = set()
    for index, path in enumerate(paths):
        try:
            info = path.lstat()
        except FileNotFoundError:
            if index == 0 or index >= 4:
                raise ContractError('research_result_backup_inventory') from None
            continue
        if not stat.S_ISREG(info.st_mode) or path.resolve() != path:
            raise ContractError('research_result_storage_path')
        if info.st_nlink != 1:
            # Original recovery publication links pending -> ZIP before unlink.
            # Only that exact crash pair is allowed; backup/DB links still refuse.
            stem = path.name.removesuffix('.pending')
            partner = path.with_name(stem if path.name.endswith('.pending') else stem+'.pending')
            if (path not in recovery_paths or info.st_nlink != 2
                    or not stem.endswith('.zip') or not HEX64.fullmatch(stem[:-4])
                    or partner not in recovery_paths
                    or (partner.stat().st_dev,partner.stat().st_ino) != (info.st_dev,info.st_ino)):
                raise ContractError('research_result_storage_path')
        if (info.st_dev,info.st_ino) in seen:
            continue
        seen.add((info.st_dev,info.st_ino))
        total += max(info.st_size, info.st_blocks * 512)
    return total


def check_retained_write(c, capacity, usage, added_bytes):
    """One explicitly adopted budget for package/recovery/result writers."""
    if capacity is LEGACY_CAPACITY:
        return
    if not isinstance(capacity, Capacity):
        raise ContractError('research_result_capacity_policy_required')
    physical = physical_usage(c, capacity.backup_paths)
    if (type(added_bytes) is not int or added_bytes < 0
            or added_bytes > capacity.write_reserve_bytes
            or (usage['total_retained_bytes'] + added_bytes) * 100 >= capacity.full_retained_bytes * 80
            or (physical + capacity.write_reserve_bytes) * 100 >= capacity.physical_bytes * 80):
        logging.getLogger(__name__).warning('research_result_capacity_pressure shared_retained_or_physical')
        raise ContractError('intake_capacity_reached')


def seven_day_headroom(*, daily_results, daily_transports, daily_logical_bytes,
                       daily_physical_bytes, daily_full_retained_bytes, usage, capacity, physical_retained_bytes):
    """Main supplies measured net rates, including retries and backup retention.

    Require room BELOW the 80% pressure point; UNKNOWN never becomes zero.
    """
    rates = (daily_results, daily_transports, daily_logical_bytes, daily_full_retained_bytes, daily_physical_bytes)
    if any(type(rate) not in (int, float) or not 0 <= rate < float('inf') for rate in rates):
        raise ContractError('research_result_throughput_UNKNOWN')
    used = (usage['result_documents'], usage['result_transports'],
            usage['total_research_result_bytes'], usage['total_retained_bytes'], physical_retained_bytes)
    if any(type(value) is not int or value < 0 for value in used):
        raise ContractError('research_result_usage_UNKNOWN')
    limits = (capacity.results, capacity.transports, capacity.logical_bytes, capacity.full_retained_bytes, capacity.physical_bytes)
    projected = [current + 7 * rate for current, rate in zip(used, rates)]
    return {'days': 7, 'projected': projected,
            'below_pressure_point': all(value * 100 < limit * 80 for value, limit in zip(projected, limits)),
            'execution_qualification': 'NOT_GRANTED'}


def validate(value):
    canonical(value)
    if (type(value) is not dict or set(value) != ENVELOPE
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or value["kind"] != "RESEARCH_RESULT"):
        raise ContractError("research_result_schema")
    if any(type(value[k]) is not str or not IDENTIFIER.fullmatch(value[k])
           for k in ("producer_id", "nonce")):
        raise ContractError("research_result_identity")
    result = value["result"]
    if type(result) is not dict or set(result) != RESULT:
        raise ContractError("research_result_fields")
    for name in ("candidate_sha256", "input_sha256", "evaluation_sha256", "result_file_sha256"):
        if type(result[name]) is not str or not HEX64.fullmatch(result[name]):
            raise ContractError("research_result_hash")
    if (type(result["original_decision"]) is not str
            or result["original_decision"] not in ("KEEP", "TEST", "REJECT")
            or type(result["original_ref"]) is not str
            or not 1 <= len(result["original_ref"]) <= 512):
        raise ContractError("research_result_decision_or_reference")
    if utc(result["completed_at"]) > utc(value["sent_at"]):
        raise ContractError("research_result_time_order")
    if value["result_sha256"] != sha256(canonical(result)):
        raise ContractError("research_result_body_hash")
    return value


def ensure_tables(connect):
    with connect() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS research_results_v1 (
                producer TEXT NOT NULL, digest TEXT NOT NULL,
                receipt TEXT UNIQUE NOT NULL, result BLOB NOT NULL,
                first_received_at TEXT NOT NULL,
                PRIMARY KEY(producer,digest));
            CREATE TABLE IF NOT EXISTS research_result_transports_v1 (
                producer TEXT NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
                receipt TEXT NOT NULL, envelope BLOB NOT NULL,
                received_at TEXT NOT NULL, PRIMARY KEY(producer,nonce));
        """)


def retained_usage(c):
    """Exact byte aggregation under the caller's existing SQLite transaction.

    Unknown/missing schema or non-BLOB payloads are not an empty budget.
    This module does not import retention or Intake; the enclosing full budget
    is supplied by Intake, preserving one direction in the module dependency.
    """
    expected = {
        'research_results_v1': {'producer','digest','receipt','result','first_received_at'},
        'research_result_transports_v1': {'producer','nonce','digest','receipt','envelope','received_at'}}
    totals = []
    try:
        for table, columns in expected.items():
            if {r[1] for r in c.execute('PRAGMA table_info('+table+')')} != columns:
                raise ContractError('research_result_storage_schema_unknown')
            field = 'result' if table == 'research_results_v1' else 'envelope'
            count, bad, size = c.execute('SELECT COUNT(*),COALESCE(SUM(CASE WHEN typeof('
                +field+")!='blob' OR length("+field+")<=0 THEN 1 ELSE 0 END),0),"
                +'COALESCE(SUM(length('+field+')),0) FROM '+table).fetchone()
            if bad or type(size) is not int or size < 0:
                raise ContractError('research_result_storage_integrity')
            totals.append((count,size))
    except sqlite3.Error as exc:
        raise ContractError('research_result_storage_unknown') from exc
    return {'result_documents':totals[0][0], 'result_transports':totals[1][0],
            'result_document_bytes':totals[0][1], 'result_transport_bytes':totals[1][1],
            'total_research_result_bytes':totals[0][1]+totals[1][1]}


def receive_for_intake(store, raw, capacity=LEGACY_CAPACITY):
    """Capacity-only API adapter; original intake and package policy stay intact."""
    if capacity is not LEGACY_CAPACITY and capacity != store.research_result_capacity:
        raise ContractError('research_result_capacity_policy_mismatch')
    return store.research_result(raw)


def receive(connect, raw, key_lookup, *, now=None, full_retained_usage=None,
            full_retained_limit=None, capacity=LEGACY_CAPACITY):
    if capacity is not LEGACY_CAPACITY and capacity is not None and not isinstance(capacity, Capacity):
        raise ContractError('research_result_capacity_policy')
    value = validate(strict_json(raw, limit=MAX_RESULT_BYTES))
    verify(value, key_lookup(value["producer_id"]))
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ContractError("research_result_aware_now")
    producer, body_hash = value["producer_id"], value["result_sha256"]
    digest, at = identity_hash(value), now.isoformat()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old_transport = c.execute("SELECT digest,receipt FROM research_result_transports_v1 "
                                 "WHERE producer=? AND nonce=?", (producer, value["nonce"])).fetchone()
        if old_transport:
            if old_transport[0] != digest:
                raise ContractError("research_result_nonce_replay")
            old = c.execute("SELECT receipt,first_received_at FROM research_results_v1 "
                            "WHERE producer=? AND digest=?", (producer, body_hash)).fetchone()
            if not old or old[0] != old_transport[1]:
                raise ContractError("research_result_receipt_integrity")
            return _receipt(old[0], value, old[1], duplicate=True)
        # Explicit expanded adoption without its policy cannot accept new
        # identities/transports. Original exact transport receipts remain readable.
        if capacity is None:
            raise ContractError('research_result_capacity_policy_required')
        if abs((now - utc(value["sent_at"])).total_seconds()) > 300:
            raise ContractError("research_result_transport_time_window")
        old = c.execute("SELECT receipt,first_received_at FROM research_results_v1 "
                        "WHERE producer=? AND digest=?", (producer, body_hash)).fetchone()
        usage = retained_usage(c)
        documents, transports = usage['result_documents'], usage['result_transports']
        if not callable(full_retained_usage) or type(full_retained_limit) is not int:
            raise ContractError('research_result_full_budget_required')
        full_usage = full_retained_usage(c)
        body = canonical(value["result"])
        added_bytes = len(raw) + (0 if old else len(body))
        expanded = isinstance(capacity, Capacity)
        limits = (capacity.results, capacity.transports, capacity.logical_bytes) if expanded else (
            MAX_RESULTS, MAX_TRANSPORTS, MAX_RETAINED_BYTES)
        projected = (documents + (not old), transports + 1,
                     usage['total_research_result_bytes'] + added_bytes)
        pressure = any(value * 100 >= limit * 80 for value, limit in zip(projected, limits))
        physical = physical_usage(c, capacity.backup_paths) if expanded else None
        if expanded:
            pressure = pressure or (full_usage['total_retained_bytes'] + added_bytes) * 100 >= capacity.full_retained_bytes * 80
            pressure = pressure or (physical + capacity.write_reserve_bytes) * 100 >= capacity.physical_bytes * 80
        if pressure:
            logging.getLogger(__name__).warning('research_result_capacity_pressure results=%d transports=%d logical_bytes=%d', *projected)
        if expanded and (pressure or physical + capacity.write_reserve_bytes > capacity.physical_bytes):
            raise ContractError('research_result_capacity_reached')
        space = os.statvfs(c.execute("PRAGMA database_list").fetchone()[2])
        if (transports >= limits[1] or (not old and documents >= limits[0])
                or usage['total_research_result_bytes'] + added_bytes > limits[2]
                or full_usage['total_retained_bytes'] + added_bytes > full_retained_limit
                or space.f_bavail * space.f_frsize - 2 * added_bytes < MIN_FREE_BYTES):
            raise ContractError("research_result_capacity_reached")
        receipt = old[0] if old else "research-result-" + sha256(canonical([producer, body_hash]))
        if not old:
            c.execute("INSERT INTO research_results_v1 VALUES(?,?,?,?,?)",
                      (producer, body_hash, receipt, body, at))
        try:
            c.execute("INSERT INTO research_result_transports_v1 VALUES(?,?,?,?,?,?)",
                      (producer, value["nonce"], digest, receipt, raw, at))
        except sqlite3.IntegrityError as exc:
            if (getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_CONSTRAINT_TRIGGER
                    and str(exc) == 'producer_new_writes_frozen'):
                raise ContractError('producer_new_writes_frozen') from None
            raise ContractError("research_result_nonce_replay") from exc
        return _receipt(receipt, value, old[1] if old else at, duplicate=bool(old))


def _receipt(receipt, value, at, *, duplicate):
    return {"schema_version": 1, "receipt_id": receipt, "status": "VERIFIED",
            "purpose": "RESEARCH_RESULT_ONLY", "result_sha256": value["result_sha256"],
            "candidate_sha256": value["result"]["candidate_sha256"],
            "original_decision": value["result"]["original_decision"],
            "first_received_at": at, "duplicate": duplicate,
            "execution_qualification": "NOT_GRANTED", "live": False}
