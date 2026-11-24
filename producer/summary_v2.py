"""Candidate daily-summary v2. V1, package signatures and intake remain unchanged.

The report is immutable; a new transport can carry the same report with a fresh
sent_at/nonce. event_at is the original creation time of this report revision,
not a rewritten research occurrence time. Risk accounting keeps its UTC day.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import os
import re

from producer.contract_v1 import (ContractError, HEX64, IDENTIFIER, canonical,
    identity_hash, sha256, strict_json, utc, verify)

JST = timezone(timedelta(hours=9))
MAX_TRANSPORTS = 2048
MAX_DOCUMENTS = 1024
MAX_SUMMARY_BYTES = 16_000_000
MIN_FREE_BYTES = 512 * 1024 * 1024
ENVELOPE_KEYS = frozenset(("schema_version", "producer_id", "report",
    "body_sha256", "sent_at", "nonce", "signature"))
REPORT_KEYS = frozenset(("business_date", "window_start", "window_end", "event_at",
    "revision", "previous_report_sha256", "summary"))
SUMMARY_KEYS = frozenset(("research_count", "keep_count", "reject_count",
    "effective_bytes", "first_blocker", "next_step"))


def validate_queue_wait(value):
    keys = {"scope", "status", "queue_id", "empty_queue_ms", "valid_wait_ms", "blocked_ms",
            "observed_ms", "unknown_ms", "window_complete", "interval_count", "instance_ids", "source_sha256"}
    if (type(value) is not dict or set(value) != keys
            or value["scope"] != "NATIVE_RESIDENT_CLOSED_WAITS_ONLY"
            or type(value["window_complete"]) is not bool):
        raise ContractError("summary_v2_queue_wait_fields")
    for key in ("observed_ms", "unknown_ms", "interval_count"):
        if type(value[key]) is not int or value[key] < 0:
            raise ContractError("summary_v2_queue_wait_counter")
    identities = value["instance_ids"]
    if (type(identities) is not list or len(identities) > 64
            or any(type(item) is not str or not re.fullmatch(r"[0-9a-f]{32}", item) for item in identities)
            or len(set(identities)) != len(identities)):
        raise ContractError("summary_v2_queue_wait_instances")
    numbers = [value[key] for key in ("empty_queue_ms", "valid_wait_ms", "blocked_ms")]
    if value["status"] == "UNKNOWN":
        if (numbers != ["UNKNOWN"]*3 or value["queue_id"] != "UNKNOWN" or value["source_sha256"] != "UNKNOWN"
                or value["observed_ms"] != 0 or value["unknown_ms"] != 86_400_000
                or value["window_complete"] or value["interval_count"] or identities):
            raise ContractError("summary_v2_queue_wait_unknown")
    elif value["status"] == "OBSERVED_LOWER_BOUND":
        if (any(type(item) is not int or item < 0 for item in numbers)
                or not sum(numbers) <= value["observed_ms"] <= 86_400_000
                or value["unknown_ms"] != 86_400_000-sum(numbers)
                or value["window_complete"] != (value["unknown_ms"] == 0)
                or not identities or not value["interval_count"]
                or any(type(value[k]) is not str or not HEX64.fullmatch(value[k])
                       for k in ("queue_id", "source_sha256"))):
            raise ContractError("summary_v2_queue_wait_coverage")
    else:
        raise ContractError("summary_v2_queue_wait_status")
    return value


def stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def business_window(business_date):
    """Date names the JST 07:00 closing day; window is [previous 07:00, 07:00)."""
    if type(business_date) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\d", business_date):
        raise ContractError("summary_v2_business_date")
    try:
        day = date.fromisoformat(business_date)
        end = datetime.combine(day, time(7), tzinfo=JST).astimezone(timezone.utc)
        start = end - timedelta(days=1)
    except (ValueError, OverflowError) as e:
        raise ContractError("summary_v2_business_date") from e
    return tuple(x.isoformat(timespec="seconds").replace("+00:00", "Z") for x in (start, end))


def validate_summary_v2(value):
    """Structural validation only. Freshness belongs to a *new* transport."""
    canonical(value)  # Same fixed RFC8785 safe-integer subset as v1.
    if (type(value) is not dict or set(value) != ENVELOPE_KEYS
            or type(value["schema_version"]) is not int or value["schema_version"] != 2):
        raise ContractError("summary_v2_schema")
    if any(type(value[k]) is not str or not IDENTIFIER.fullmatch(value[k])
           for k in ("producer_id", "nonce")):
        raise ContractError("summary_v2_identity")
    report = value["report"]
    if type(report) is not dict or set(report) != REPORT_KEYS:
        raise ContractError("summary_v2_report_fields")
    start, end = business_window(report["business_date"])
    if (report["window_start"], report["window_end"]) != (start, end):
        raise ContractError("summary_v2_business_window")
    event, sent = utc(report["event_at"]), utc(value["sent_at"])
    if event < utc(end) or event > sent:
        raise ContractError("summary_v2_event_order")
    revision = report["revision"]
    previous = report["previous_report_sha256"]
    if type(revision) is not int or revision < 1:
        raise ContractError("summary_v2_revision")
    if ((revision == 1 and previous != "") or
            (revision > 1 and (type(previous) is not str or not HEX64.fullmatch(previous)))):
        raise ContractError("summary_v2_previous_hash")
    summary = report["summary"]
    if type(summary) is not dict or set(summary) not in (SUMMARY_KEYS, SUMMARY_KEYS | {"queue_wait"}):
        raise ContractError("summary_v2_body_fields")
    if "queue_wait" in summary:
        validate_queue_wait(summary["queue_wait"])
    for key in ("research_count", "keep_count", "reject_count", "effective_bytes"):
        if type(summary[key]) is not int or summary[key] < 0:
            raise ContractError("summary_v2_counter")
    if (summary["keep_count"] + summary["reject_count"] > summary["research_count"]
            or any(type(summary[k]) is not str for k in ("first_blocker", "next_step"))):
        raise ContractError("summary_v2_counts_or_text")
    if (type(value["body_sha256"]) is not str or not HEX64.fullmatch(value["body_sha256"])
            or value["body_sha256"] != sha256(canonical(report))):
        raise ContractError("summary_v2_body_hash")
    if type(value["signature"]) is not str or not re.fullmatch(r"[0-9a-f]{128}", value["signature"]):
        raise ContractError("signature_format")
    return value


def ensure_summary_v2_tables(connect):
    """Call once during intake initialization, outside any in-flight transaction."""
    with connect() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS summary_v2_documents (
                producer TEXT NOT NULL, business_date TEXT NOT NULL, revision INTEGER NOT NULL,
                body_sha256 TEXT NOT NULL, receipt TEXT UNIQUE NOT NULL,
                report BLOB NOT NULL, first_received_at TEXT NOT NULL,
                PRIMARY KEY(producer,business_date,revision));
            CREATE TABLE IF NOT EXISTS summary_v2_transports (
                producer TEXT NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
                receipt TEXT NOT NULL, sent_at TEXT NOT NULL, received_at TEXT NOT NULL,
                envelope BLOB NOT NULL, PRIMARY KEY(producer,nonce));
            CREATE TABLE IF NOT EXISTS summary_v2_heads (
                producer TEXT NOT NULL, business_date TEXT NOT NULL, revision INTEGER NOT NULL,
                body_sha256 TEXT NOT NULL, receipt TEXT NOT NULL,
                PRIMARY KEY(producer,business_date));
        """)


def receive_summary_v2(connect, raw, public_key_hex, *, now=None):
    """Atomic receipt/correction, using only a previously registered public key.

    Main's intake does registration lookup and schema-version dispatch. This
    function creates no producer identity, route, scheduler, report or LIVE state.
    Unknown stale transports are rejected even if their report body is known.
    Only an exact transport already verified earlier bypasses freshness checks.
    """
    value = strict_json(raw)
    validate_summary_v2(value)
    verify(value, public_key_hex)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ContractError("summary_v2_aware_now_required")
    report = value["report"]
    producer, day, revision = value["producer_id"], report["business_date"], report["revision"]
    body_hash, digest = value["body_sha256"], identity_hash(value)
    received = stamp(now)
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        transport = connection.execute(
            "SELECT digest,receipt FROM summary_v2_transports WHERE producer=? AND nonce=?",
            (producer, value["nonce"])).fetchone()
        if transport:
            if transport[0] != digest:
                raise ContractError("summary_v2_nonce_replay")
            row = connection.execute(
                "SELECT first_received_at FROM summary_v2_documents WHERE receipt=?",
                (transport[1],)).fetchone()
            if not row:
                raise ContractError("summary_v2_receipt_integrity")
            return _receipt(transport[1], value, row[0], received, duplicate=True)
        if abs((now - utc(value["sent_at"])).total_seconds()) > 300:
            raise ContractError("summary_v2_transport_time_window")
        transports, transport_bytes = connection.execute(
            "SELECT COUNT(*),COALESCE(SUM(length(envelope)),0) FROM summary_v2_transports").fetchone()
        documents, document_bytes = connection.execute(
            "SELECT COUNT(*),COALESCE(SUM(length(report)),0) FROM summary_v2_documents").fetchone()
        database = connection.execute("PRAGMA database_list").fetchone()[2]
        space = os.statvfs(database)
        if (transports >= MAX_TRANSPORTS or documents >= MAX_DOCUMENTS
                or transport_bytes + document_bytes + 2 * len(raw) > MAX_SUMMARY_BYTES
                or space.f_bavail * space.f_frsize - 2 * len(raw) < MIN_FREE_BYTES):
            raise ContractError("summary_v2_capacity_reached")
        old = connection.execute(
            "SELECT body_sha256,receipt,first_received_at FROM summary_v2_documents "
            "WHERE producer=? AND business_date=? AND revision=?", (producer, day, revision)).fetchone()
        if old:
            if old[0] != body_hash:
                raise ContractError("summary_v2_revision_conflict")
            receipt, first_received, duplicate = old[1], old[2], True
        else:
            head = connection.execute(
                "SELECT revision,body_sha256 FROM summary_v2_heads WHERE producer=? AND business_date=?",
                (producer, day)).fetchone()
            if revision == 1:
                if head:
                    raise ContractError("summary_v2_revision_conflict")
            elif not head or head != (revision - 1, report["previous_report_sha256"]):
                raise ContractError("summary_v2_missing_or_conflicting_previous")
            receipt = "daily-v2-" + sha256(canonical({"schema_version": 2,
                "producer_id": producer, "report": report}))
            first_received, duplicate = received, False
            connection.execute("INSERT INTO summary_v2_documents VALUES(?,?,?,?,?,?,?)",
                (producer, day, revision, body_hash, receipt, canonical(report), received))
            connection.execute("INSERT INTO summary_v2_heads VALUES(?,?,?,?,?) "
                "ON CONFLICT(producer,business_date) DO UPDATE SET "
                "revision=excluded.revision,body_sha256=excluded.body_sha256,receipt=excluded.receipt",
                (producer, day, revision, body_hash, receipt))
        connection.execute("INSERT INTO summary_v2_transports VALUES(?,?,?,?,?,?,?)",
            (producer, value["nonce"], digest, receipt, value["sent_at"], received, raw))
        return _receipt(receipt, value, first_received, received, duplicate=duplicate)


def _receipt(receipt, value, first_received, received, *, duplicate):
    return {"receipt_id": receipt, "status": "VERIFIED", "schema_version": 2,
        "business_date": value["report"]["business_date"], "revision": value["report"]["revision"],
        "body_sha256": value["body_sha256"], "first_received_at": first_received,
        "received_at": received, "duplicate": duplicate}
