"""Bounded signed per-candidate receipts; no strategy ZIP or qualification claim.

Uses the existing registered producer and intake SQLite. Original decisions are
data: TEST is not rewritten to REJECT and KEEP here cannot authorize execution.
Immutable result identity is separate from a fresh signed transport nonce.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import stat

from producer.contract_v1 import (ContractError, HEX64, IDENTIFIER, canonical,
    identity_hash, sha256, strict_json, utc, verify)

MAX_RESULT_BYTES = 12_000
MAX_RESULTS = 16_384
MAX_TRANSPORTS = 32_768
MAX_RETAINED_BYTES = 64_000_000
CAPACITY_VERSION = "research-result-capacity-v2"
MAX_DATABASE_BYTES = 160_000_000
SIDECAR_HIGH_WATER_BYTES = 64 * 1024 * 1024
# DELETE, one main DB/no triggers/no auto-vacuum, P>=4096: N<=D/P original
# pages, each journalled once, P+8 bytes/record. Allow a header+alignment of
# 2*S per record plus 4*S, S<=65536 (SQLite pager clamp): J<33.002*D+262144.
# Add one DB-sized statement journal and one DB growth allowance; 40*D covers
# these at D=160000000. See sqlite.org/fileformat.html#the_rollback_journal
# and sqlite/sqlite src/pager.c (MAX_SECTOR_SIZE, syncJournal/pInJournal).
# This is sampled free-disk headroom, NOT a 64MiB sidecar/OS hard quota,
# exclusive disk reservation, backup allowance or proof of restore/7 days.
TRANSACTION_RESERVE_BYTES = 40 * MAX_DATABASE_BYTES
MIN_FREE_BYTES = 512 * 1024 * 1024
ENVELOPE = {"schema_version", "kind", "producer_id", "result", "result_sha256",
            "sent_at", "nonce", "signature"}
RESULT = {"candidate_sha256", "input_sha256", "evaluation_sha256",
          "original_decision", "result_file_sha256", "completed_at", "original_ref"}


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


def storage_usage(c):
    """Observe this intake's actual pages and sidecars, without checkpointing.

    The sidecar value is a sampled growth guard, not a SQLite/WAL hard quota.
    A caller consuming capacity checks it before and after its bounded write.
    Existing receipts and non-capacity business updates need no new headroom.
    """
    try:
        databases = list(c.execute('PRAGMA database_list'))
        dbs = [r[2] for r in databases if r[1] == 'main']
        if len(dbs) != 1 or len(databases) != 1 or not dbs[0]:
            raise ContractError('research_result_database_identity_unknown')
        path = Path(dbs[0])
        before = path.lstat()
        if (path.resolve() != path.absolute() or not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1 or before.st_mode & 0o022):
            raise ContractError('research_result_database_identity_unknown')
        page_size = c.execute('PRAGMA page_size').fetchone()[0]
        page_count = c.execute('PRAGMA page_count').fetchone()[0]
        if any(type(v) is not int or v <= 0 for v in (page_size, page_count)):
            raise ContractError('research_result_database_pages_unknown')
        sidecars = {}
        for suffix in ('-wal', '-shm', '-journal'):
            try:
                info = Path(str(path) + suffix).lstat()
            except FileNotFoundError:
                sidecars[suffix] = 0
                continue
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != before.st_uid or info.st_mode & 0o022):
                raise ContractError('research_result_sidecar_identity_unknown')
            sidecars[suffix] = info.st_size
        after = path.lstat()
        identity = lambda v: (v.st_dev, v.st_ino, v.st_uid, v.st_mode, v.st_nlink)
        if identity(before) != identity(after):
            raise ContractError('research_result_database_identity_changed')
        space = os.statvfs(path)
        return {'database_file_bytes': after.st_size,
                'database_page_bytes': page_size * page_count,
                'page_size': page_size, 'journal_mode': c.execute('PRAGMA journal_mode').fetchone()[0],
                'locking_mode': c.execute('PRAGMA locking_mode').fetchone()[0],
                'auto_vacuum': c.execute('PRAGMA auto_vacuum').fetchone()[0],
                'triggers': c.execute("SELECT COUNT(*) FROM sqlite_schema WHERE type='trigger'").fetchone()[0],
                'free_bytes': space.f_bavail * space.f_frsize,
                'sidecar_bytes': sum(sidecars.values()), 'sidecars': sidecars}
    except (OSError, sqlite3.Error) as exc:
        raise ContractError('research_result_physical_storage_unknown') from exc


def guard_storage_growth(c):
    usage = storage_usage(c)
    if (usage['journal_mode'] != 'delete' or usage['locking_mode'] != 'normal'
            or usage['auto_vacuum'] != 0 or usage['page_size'] < 4096 or usage['triggers']):
        raise ContractError('research_result_storage_mode_requires_review')
    if (max(usage['database_file_bytes'], usage['database_page_bytes']) > MAX_DATABASE_BYTES
            or usage['sidecar_bytes'] >= SIDECAR_HIGH_WATER_BYTES
            or usage['free_bytes'] < TRANSACTION_RESERVE_BYTES + MIN_FREE_BYTES):
        raise ContractError('research_result_physical_capacity_reached')
    return usage


def capacity_status(c, *, full_retained_usage, full_retained_limit):
    """Read-only handoff to the existing monitor; this does not send an alert.

    Stable event keys support recipient deduplication. No delivery/restore or
    seven-day claim, producer grant, daemon, deletion, or automatic resume.
    """
    light = retained_usage(c)
    full = full_retained_usage(c)
    physical = storage_usage(c)
    dimensions = {
        'results': (light['result_documents'], MAX_RESULTS),
        'transports': (light['result_transports'], MAX_TRANSPORTS),
        'light_bytes': (light['total_research_result_bytes'], MAX_RETAINED_BYTES),
        'retained_bytes': (full['total_retained_bytes'], full_retained_limit),
        'database_bytes': (max(physical['database_file_bytes'], physical['database_page_bytes']), MAX_DATABASE_BYTES),
        'sidecar_bytes': (physical['sidecar_bytes'], SIDECAR_HIGH_WATER_BYTES)}
    alerts = [{'event_id': CAPACITY_VERSION + ':' + name,
               'dimension': name, 'used': used, 'limit': limit,
               'severity': 'RED' if used >= limit else 'YELLOW'}
              for name, (used, limit) in dimensions.items() if used * 5 >= limit * 4]
    return {'schema': CAPACITY_VERSION, 'dimensions': dimensions, 'physical': physical,
            'transaction_reserve_bytes': TRANSACTION_RESERVE_BYTES,
            'required_free_bytes': TRANSACTION_RESERVE_BYTES + MIN_FREE_BYTES,
            'alerts': alerts, 'notification_delivery': 'UNKNOWN',
            'seven_day_capacity': 'UNKNOWN', 'restore_verified': 'UNKNOWN',
            'producer_admission': 'NOT_GRANTED'}


def receive(connect, raw, key_lookup, *, now=None, full_retained_usage=None,
            full_retained_limit=None):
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
        if abs((now - utc(value["sent_at"])).total_seconds()) > 300:
            raise ContractError("research_result_transport_time_window")
        old = c.execute("SELECT receipt,first_received_at FROM research_results_v1 "
                        "WHERE producer=? AND digest=?", (producer, body_hash)).fetchone()
        usage = retained_usage(c)
        documents, transports = usage['result_documents'], usage['result_transports']
        if not callable(full_retained_usage) or type(full_retained_limit) is not int:
            raise ContractError('research_result_full_budget_required')
        full_usage = full_retained_usage(c)
        guard_storage_growth(c)
        body = canonical(value["result"])
        added_bytes = len(raw) + (0 if old else len(body))
        space = os.statvfs(c.execute("PRAGMA database_list").fetchone()[2])
        if (transports >= MAX_TRANSPORTS or (not old and documents >= MAX_RESULTS)
                or usage['total_research_result_bytes'] + added_bytes > MAX_RETAINED_BYTES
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
            raise ContractError("research_result_nonce_replay") from exc
        guard_storage_growth(c)
        return _receipt(receipt, value, old[1] if old else at, duplicate=bool(old))


def _receipt(receipt, value, at, *, duplicate):
    return {"schema_version": 1, "receipt_id": receipt, "status": "VERIFIED",
            "purpose": "RESEARCH_RESULT_ONLY", "result_sha256": value["result_sha256"],
            "candidate_sha256": value["result"]["candidate_sha256"],
            "original_decision": value["result"]["original_decision"],
            "first_received_at": at, "duplicate": duplicate,
            "execution_qualification": "NOT_GRANTED", "live": False}
