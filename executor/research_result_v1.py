"""Bounded signed per-candidate receipts; no strategy ZIP or qualification claim.

Uses the existing registered producer and intake SQLite. Original decisions are
data: TEST is not rewritten to REJECT and KEEP here cannot authorize execution.
Immutable result identity is separate from a fresh signed transport nonce.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import sqlite3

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
        return _receipt(receipt, value, old[1] if old else at, duplicate=bool(old))


def _receipt(receipt, value, at, *, duplicate):
    return {"schema_version": 1, "receipt_id": receipt, "status": "VERIFIED",
            "purpose": "RESEARCH_RESULT_ONLY", "result_sha256": value["result_sha256"],
            "candidate_sha256": value["result"]["candidate_sha256"],
            "original_decision": value["result"]["original_decision"],
            "first_received_at": at, "duplicate": duplicate,
            "execution_qualification": "NOT_GRANTED", "live": False}
