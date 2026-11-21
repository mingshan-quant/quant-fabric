"""Bounded read-only daily projection of the existing local-producer intake.

No database/runtime constructor, scheduler, sender, refresh, signing or trading.
Collection time never replaces a research, receipt or resource fact's time.
The existing five-file report closure can embed this reviewed source at build
time; it need not add an unpinned runtime module. Frozen old reports have no
``research_operating_v1`` marker and retain their previous renderer.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import stat
import time
from datetime import datetime, timezone

from producer.research_activity_v1 import evaluate_research_activity

RI_SCHEMA = "research_operating_v1"
RI_PRODUCER = "local-01-qfthin"
RI_CURRENT_PRODUCER = "research-01"
RI_MAX_ROWS = 4096
RI_MAX_DB_BYTES = 256 * 1024 * 1024
RI_MAX_JSON_BYTES = 50_000
RI_MAX_JSON_DEPTH = 32
RI_MAX_JSON_NODES = 10_000
RI_MAX_SUMMARY_REVISIONS = 128
RI_MAX_SUMMARY_HISTORY_BYTES = 512_000
RI_FLOOR_NAMES = ("自动续研", "策略包成功接收", "真实策略模拟开平仓",
                  "中枢脱离上传独立运行", "本人真实交易回执")


def _ri_time(value):
    if isinstance(value, datetime):
        parsed = value
    elif type(value) is str:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("RI_TIMESTAMP")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("RI_NAIVE_TIMESTAMP")
    return parsed.astimezone(timezone.utc)


def _ri_z(value):
    return _ri_time(value).isoformat().replace("+00:00", "Z")


def _ri_json(raw, limit=RI_MAX_JSON_BYTES):
    if type(raw) is str:
        raw = raw.encode("utf-8")
    if not isinstance(raw, bytes) or len(raw) > limit:
        raise ValueError("RI_JSON_BOUND")
    # Bound nesting *before* recursive json.loads/object construction. Brackets
    # inside JSON strings, including escaped quotes, are not container depth.
    text = raw.decode("utf-8")
    depth, quoted, escaped = 0, False, False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > RI_MAX_JSON_DEPTH:
                raise ValueError("RI_JSON_DEPTH")
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise ValueError("RI_JSON_STRUCTURE")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("RI_DUPLICATE_KEY")
            result[key] = value
        return result
    try:
        result = json.loads(text, object_pairs_hook=pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError("RI_JSON_NUMBER")))
    except RecursionError:
        raise ValueError("RI_JSON_DEPTH") from None
    pending, nodes = [result], 0
    max_nodes = min(100_000, max(RI_MAX_JSON_NODES, limit // 4))
    while pending:
        item = pending.pop()
        nodes += 1
        if nodes > max_nodes:
            raise ValueError("RI_JSON_NODE_BOUND")
        if type(item) is dict:
            pending.extend(item.values())
        elif type(item) is list:
            pending.extend(item)
    return result


def _ri_dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _ri_readonly(path, *, result_capacity=False):
    """Never create a missing DB; reject indirection, bound every SQL scan."""
    maximum = RI_MAX_DB_BYTES
    if result_capacity is not False:
        fields = {'schema_version', 'results', 'transports', 'logical_bytes',
            'full_retained_bytes', 'physical_bytes', 'write_reserve_bytes', 'backup_paths'}
        if (type(result_capacity) is not dict or set(result_capacity) != fields
                or type(result_capacity.get('schema_version')) is not int
                or result_capacity['schema_version'] != 1
                or any(type(result_capacity[k]) is not int or not 0 < result_capacity[k] <= 2**53 - 1
                       for k in fields - {'schema_version', 'backup_paths'})
                or result_capacity['full_retained_bytes'] < result_capacity['logical_bytes']
                or result_capacity['write_reserve_bytes'] < 12000
                or type(result_capacity['backup_paths']) is not list
                or any(type(v) is not str or not Path(v).is_absolute() or '..' in Path(v).parts or '\0' in v
                       for v in result_capacity['backup_paths'])
                or len(set(result_capacity['backup_paths'])) != len(result_capacity['backup_paths'])):
            raise ValueError('RI_RESULT_CAPACITY_POLICY')
        maximum = result_capacity['physical_bytes']
    path = Path(path)
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
            or path.resolve() != path.absolute()
            or (st.st_size if result_capacity is False else max(st.st_size, st.st_blocks * 512)) > maximum):
        raise ValueError("RI_DATABASE_BOUND")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25)
    try:
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA trusted_schema=OFF")
        began = time.monotonic()
        calls = [0]
        def stop():
            calls[0] += 1
            instruction_limit = 2000
            if result_capacity is not False:
                instruction_limit *= max(1, (result_capacity['results'] + RI_MAX_ROWS - 1) // RI_MAX_ROWS)
            return int(calls[0] > instruction_limit or time.monotonic() - began > 2)
        connection.set_progress_handler(stop, 1000)
        connection.execute("BEGIN")
        return connection
    except Exception:
        connection.close()
        raise


def _ri_latest(values):
    values = [v for v in values if v is not None]
    return _ri_z(max(map(_ri_time, values))) if values else None


def _ri_count(value):
    if type(value) is not int or not 0 <= value <= 2**53 - 1:
        raise ValueError("RI_COUNTER")
    return value


def _ri_unknown(reason):
    return {"status": "UNKNOWN", "reason": reason, "source_at": None}


def _ri_research_result_receipts(connection, *, start, end, observed, result_capacity=False):
    """Accepted immutable result identities, on the existing read transaction.

    Transport retries, worker heartbeat and payload byte length are not output.
    A producer completion may be ahead of the server receipt under the original
    transport clock tolerance; first_received_at alone determines receipt time.
    """
    result = {"schema": "research_result_receipts_v1", "status": "UNKNOWN",
        "reason": "RESEARCH_RESULT_SOURCE_NOT_READ", "source_at": None,
        "observed_at": _ri_z(observed), "accepted_total_as_of_observed": None,
        "window_first_received": None, "window_original_decisions": None,
        "last_first_received_at": None, "last_receipt": None,
        "coverage_complete": False, "ledger_projection_sha256": None,
        "evidence_level": "REGISTERED_PRODUCER_RESULT_ACCEPTED_BY_EXISTING_INTAKE",
        "execution_qualification": "NOT_GRANTED",
        "reproducibility_and_economic_qualification": "UNKNOWN",
        "effective_research_bytes": None}
    try:
        producers = (RI_PRODUCER,)
        if result_capacity is not False:
            fields = {'schema_version', 'results', 'transports', 'logical_bytes',
                'full_retained_bytes', 'physical_bytes', 'write_reserve_bytes', 'backup_paths'}
            if (type(result_capacity) is not dict or set(result_capacity) != fields
                    or type(result_capacity.get('schema_version')) is not int
                    or result_capacity['schema_version'] != 1
                    or any(type(result_capacity[k]) is not int or not 0 < result_capacity[k] <= 2**53 - 1
                           for k in fields - {'schema_version', 'backup_paths'})
                    or result_capacity['full_retained_bytes'] < result_capacity['logical_bytes']
                    or result_capacity['write_reserve_bytes'] < 12000
                    or type(result_capacity['backup_paths']) is not list
                    or any(type(v) is not str or not Path(v).is_absolute() or '..' in Path(v).parts or '\0' in v
                           for v in result_capacity['backup_paths'])
                    or len(set(result_capacity['backup_paths'])) != len(result_capacity['backup_paths'])):
                raise ValueError('RI_RESULT_CAPACITY_POLICY')
            producers = ('local-01-qfthin', 'research-01')
            result['scope'] = {'producer_ids': list(producers),
                'unique_identity': 'ORIGINAL_PRODUCER_DIGEST',
                'cross_identity_candidate_dedup': False, 'global_trial_denominator': 'UNKNOWN'}
            result['capacity_policy_sha256'] = hashlib.sha256(_ri_dump(result_capacity)).hexdigest()
        placeholders = ','.join('?' for _ in producers)
        selected = 'producer IN (' + placeholders + ')'
        if connection is None:
            raise ValueError("RI_RESULT_DATABASE_UNAVAILABLE")
        kind = connection.execute("SELECT type FROM sqlite_master WHERE name='research_results_v1'").fetchall()
        registered = {row[0] for row in connection.execute(
            'SELECT producer FROM producers WHERE ' + selected, producers)}
        if kind != [("table",)] or RI_PRODUCER not in registered:
            raise ValueError("RI_RESULT_SOURCE_IDENTITY")
        if any(producer not in registered for producer, in connection.execute(
                'SELECT DISTINCT producer FROM research_results_v1 WHERE ' + selected, producers)):
            raise ValueError("RI_RESULT_SOURCE_IDENTITY")
        columns = {r[1] for r in connection.execute("PRAGMA table_info(research_results_v1)")}
        if columns != {"producer", "digest", "receipt", "result", "first_received_at"}:
            raise ValueError("RI_RESULT_SCHEMA")
        # Counts and denominators are SQL aggregates; bodies are validated in
        # keyset pages in this SAME read transaction. No snapshot truncation.
        count, size, bad = connection.execute("""SELECT COUNT(*),COALESCE(SUM(length(result)),0),COALESCE(SUM(
            typeof(result)!='blob' OR length(result)<=0 OR length(result)>12000),0)
            FROM research_results_v1 WHERE """ + selected, producers).fetchone()
        if bad:
            raise ValueError("RI_RESULT_BODY_COVERAGE")
        if result_capacity is not False and (count > result_capacity['results']
                or size > result_capacity['logical_bytes']):
            raise ValueError('RI_RESULT_POLICY_BOUND')
        for field in ('producer,digest', 'receipt'):
            if connection.execute('SELECT 1 FROM research_results_v1 WHERE ' + selected +
                ' GROUP BY '+field+' HAVING COUNT(*)>1 LIMIT 1', producers).fetchone():
                raise ValueError('RI_RESULT_RECEIPT_BINDING')
        def pages():
            # Equality on the first PK column lets SQLite seek by digest on
            # every page. IN plus a tuple cursor repeatedly scanned prefixes.
            for producer in sorted(producers):
                cursor = ""
                while True:
                    rows = connection.execute("""SELECT producer,digest,receipt,result,first_received_at
                        FROM research_results_v1 WHERE producer=? AND digest>?
                        ORDER BY digest LIMIT 128""", (producer, cursor)).fetchall()
                    if not rows:
                        break
                    yield from rows
                    cursor = rows[-1][1]
        fields = {"candidate_sha256", "input_sha256", "evaluation_sha256",
                  "original_decision", "result_file_sha256", "completed_at", "original_ref"}
        hash_fields = ("candidate_sha256", "input_sha256", "evaluation_sha256", "result_file_sha256")
        projection = hashlib.sha256(b'[')
        known_count = scanned = 0
        last = None
        for producer, digest, receipt, raw, received in pages():
            scanned += 1
            body = _ri_json(raw, limit=12000)
            if (type(body) is not dict or set(body) != fields
                    or any(type(body[k]) is not str or len(body[k]) != 64
                           or any(c not in "0123456789abcdef" for c in body[k]) for k in hash_fields)
                    or body["original_decision"] not in ("KEEP", "TEST", "REJECT")
                    or type(body["original_ref"]) is not str or not 1 <= len(body["original_ref"]) <= 512
                    or any(0xD800 <= ord(c) <= 0xDFFF or 0xFDD0 <= ord(c) <= 0xFDEF
                           or ord(c) & 0xFFFF in (0xFFFE, 0xFFFF) for c in body["original_ref"])
                    or type(body["completed_at"]) is not str
                    or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", body["completed_at"])):
                raise ValueError("RI_RESULT_BODY_FIELDS")
            _ri_time(body["completed_at"])
            if (producer not in producers or raw != _ri_dump(body)
                    or digest != hashlib.sha256(_ri_dump(body)).hexdigest()
                    or receipt != "research-result-" + hashlib.sha256(_ri_dump([producer, digest])).hexdigest()
                    ):
                raise ValueError("RI_RESULT_RECEIPT_BINDING")
            received_at = _ri_time(received)
            if received_at <= observed:
                entry = {"producer_id": producer, "result_sha256": digest,
                    "receipt_id": receipt, "first_received_at": _ri_z(received_at),
                    "original_decision": body["original_decision"],
                    "original_completed_at": body["completed_at"],
                    "completion_is_producer_claim": True}
                if known_count:
                    projection.update(b',')
                projection.update(_ri_dump(entry))
                known_count += 1
                if last is None or (received_at, producer, digest) > (_ri_time(last['first_received_at']), last['producer_id'], last['result_sha256']):
                    last = entry
        if scanned != count:
            raise ValueError('RI_RESULT_BODY_COVERAGE')
        projection.update(b']')
        # Normalize offsets and microseconds exactly (SQLite julianday loses
        # submillisecond boundary precision). Validation above covers every row.
        def stamp(value):
            return _ri_time(value).isoformat(timespec='microseconds')
        connection.create_function('qf_result_time', 1, stamp, deterministic=True)
        totals = connection.execute("""SELECT COUNT(*),
            COALESCE(SUM(qf_result_time(first_received_at)>=? AND qf_result_time(first_received_at)<?),0),
            COALESCE(SUM(qf_result_time(first_received_at)>=? AND qf_result_time(first_received_at)<? AND json_extract(CAST(result AS TEXT),'$.original_decision')='KEEP'),0),
            COALESCE(SUM(qf_result_time(first_received_at)>=? AND qf_result_time(first_received_at)<? AND json_extract(CAST(result AS TEXT),'$.original_decision')='TEST'),0),
            COALESCE(SUM(qf_result_time(first_received_at)>=? AND qf_result_time(first_received_at)<? AND json_extract(CAST(result AS TEXT),'$.original_decision')='REJECT'),0)
            FROM research_results_v1 WHERE """ + selected + " AND qf_result_time(first_received_at)<=?",
            (*([stamp(_ri_z(start)), stamp(_ri_z(end))] * 4), *producers, stamp(_ri_z(observed)))).fetchone()
        if totals[0] != known_count:
            raise ValueError('RI_RESULT_BODY_COVERAGE')
        result.update(status="READ", reason=None, coverage_complete=True,
            accepted_total_as_of_observed=totals[0], window_first_received=totals[1],
            window_original_decisions=dict(zip(("KEEP", "TEST", "REJECT"), totals[2:])),
            last_first_received_at=last["first_received_at"] if last else None,
            source_at=last["first_received_at"] if last else None, last_receipt=last,
            ledger_projection_sha256=projection.hexdigest())
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, UnicodeError) as exc:
        result.update(reason="RESEARCH_RESULT_READ_OR_INTEGRITY_FAILED",
                      error_class=type(exc).__name__)
    result["projection_sha256"] = hashlib.sha256(_ri_dump(result)).hexdigest()
    return result


def _ri_daily_summary(connection, producer, start, end, observed):
    """Read one identity's revision chain from the existing bounded read-only snapshot."""
    result = {"summary_history": [], "summary": None}
    # business_date labels the JST 07:00 close, whose UTC date is the preceding day.
    from datetime import timedelta
    day = (end + timedelta(hours=9)).date().isoformat()
    size = connection.execute("""SELECT COUNT(*),COALESCE(SUM(length(report)),0)
        FROM summary_v2_documents WHERE producer=? AND business_date=?""",
        (producer, day)).fetchone()
    if size[0] > RI_MAX_SUMMARY_REVISIONS or size[1] > RI_MAX_SUMMARY_HISTORY_BYTES:
        raise ValueError("RI_SUMMARY_HISTORY_BOUND")
    rows = connection.execute("""SELECT revision,report,body_sha256,receipt,first_received_at
        FROM summary_v2_documents WHERE producer=? AND business_date=?
        AND length(report)<=50000 ORDER BY revision LIMIT ?""",
        (producer, day, RI_MAX_SUMMARY_REVISIONS + 1)).fetchall()
    if len(rows) != size[0]:
        raise ValueError("RI_SUMMARY_HISTORY_COVERAGE")
    heads = connection.execute("""SELECT revision,body_sha256,receipt FROM summary_v2_heads
        WHERE producer=? AND business_date=?""", (producer, day)).fetchall()
    if (len(heads) > 1 or bool(rows) != bool(heads)
            or (rows and heads[0] != (rows[-1][0], rows[-1][2], rows[-1][3]))):
        raise ValueError("RI_SUMMARY_HEAD_CONFLICT")
    previous_hash, previous_received = "", None
    for expected_revision, (revision, raw, body_hash, receipt, received) in enumerate(rows, 1):
        report = _ri_json(raw)
        if type(report) is not dict or hashlib.sha256(_ri_dump(report)).hexdigest() != body_hash:
            raise ValueError("RI_SUMMARY_HASH")
        if producer == RI_CURRENT_PRODUCER:
            # The v2 writer binds the registered producer and report together in this receipt.
            expected = "daily-v2-" + hashlib.sha256(_ri_dump({
                "schema_version": 2, "producer_id": producer, "report": report})).hexdigest()
            if report.get("business_date") != day or receipt != expected:
                raise ValueError("RI_CURRENT_SUMMARY_IDENTITY")
        if (type(revision) is not int or revision != expected_revision
                or report.get("revision") != revision
                or report.get("previous_report_sha256") != previous_hash
                or (previous_received is not None and _ri_time(received) < previous_received)):
            raise ValueError("RI_SUMMARY_REVISION_CHAIN")
        if (_ri_time(report["window_start"]) != start or _ri_time(report["window_end"]) != end
                or _ri_time(report["event_at"]) > _ri_time(received)):
            raise ValueError("RI_SUMMARY_WINDOW_OR_CUTOFF")
        summary = report["summary"]
        keys = {"research_count", "keep_count", "reject_count", "effective_bytes",
                "first_blocker", "next_step"}
        if type(summary) is not dict or set(summary) != keys:
            raise ValueError("RI_SUMMARY_FIELDS")
        for name in keys - {"first_blocker", "next_step"}:
            _ri_count(summary[name])
        if (summary["keep_count"] + summary["reject_count"] > summary["research_count"]
                or any(type(summary[name]) is not str for name in ("first_blocker", "next_step"))):
            raise ValueError("RI_SUMMARY_VALUES")
        document = {"schema_version": 2, "business_date": day,
            "revision": report["revision"], "body_sha256": body_hash,
            "receipt_id": receipt, "received_at": _ri_z(received),
            "event_at": _ri_z(report["event_at"]), "window_start": _ri_z(start),
            "window_end": _ri_z(end), "counts": summary,
            "evidence_level": "REGISTERED_PRODUCER_SIGNED_SUMMARY_ACCEPTED_BY_EXISTING_INTAKE",
            "reproducibility_and_economic_qualification": "UNKNOWN"}
        previous_hash, previous_received = body_hash, _ri_time(received)
        if previous_received <= observed:
            result["summary_history"].append(document)
    if result["summary_history"]:
        result["summary"] = result["summary_history"][-1]
    else:
        result["summary_reason"] = "NO_VERIFIED_V2_SUMMARY_FOR_THIS_EXACT_WINDOW"
    return result


def _ri_intake(path, *, start, end, observed, result_capacity=False, include_current_summary=False):
    result = {"status": "UNKNOWN", "source_at": None,
        "producer_registered": None, "package_total": None,
        "window_received": None, "window_verified": None,
        "window_rejected": None, "last_supply_at": None,
        "package_receipts": [], "summary": None, "summary_history": [],
        "historical_verified_total": None, "last_event_status": None,
        "reason": "RESEARCH_INTAKE_NOT_READ"}
    if include_current_summary:
        current = {"producer_id": RI_CURRENT_PRODUCER, "status": "UNKNOWN", "summary": None,
                   "summary_history": [], "reason": "CURRENT_SUMMARY_NOT_READ"}
        result["current_daily_summary"] = current
    connection = None
    try:
        connection = _ri_readonly(path, result_capacity=result_capacity)
        producer = connection.execute(
            "SELECT producer FROM producers WHERE producer=?", (RI_PRODUCER,)).fetchone()
        result["producer_registered"] = producer is not None
        packages = connection.execute("""SELECT digest,receipt,status,manifest
            FROM packages WHERE producer=? AND length(manifest)<=8192
            ORDER BY rowid DESC LIMIT ?""", (RI_PRODUCER, RI_MAX_ROWS + 1)).fetchall()
        total = connection.execute("SELECT COUNT(*) FROM packages WHERE producer=?",
                                   (RI_PRODUCER,)).fetchone()[0]
        if total != len(packages) or total > RI_MAX_ROWS:
            raise ValueError("RI_PACKAGE_COVERAGE_BOUND")
        rows = connection.execute("""SELECT e.id,e.receipt,e.status,e.at
            FROM events e JOIN packages p ON p.receipt=e.receipt
            WHERE p.producer=? ORDER BY e.id LIMIT ?""",
            (RI_PRODUCER, RI_MAX_ROWS + 1)).fetchall()
        if len(rows) > RI_MAX_ROWS:
            raise ValueError("RI_EVENT_COVERAGE_BOUND")
        receipts = {}
        for digest, receipt, status_, raw in packages:
            manifest = _ri_json(raw)
            if (type(manifest) is not dict or manifest.get("producer_id") != RI_PRODUCER
                    or type(manifest.get("strategy_class")) is not str
                    or type(manifest.get("test")) is not bool):
                raise ValueError("RI_PACKAGE_PRODUCER")
            receipts[receipt] = {"package_sha256": digest, "receipt_id": receipt,
                "status": None, "strategy_class": manifest.get("strategy_class"),
                "test": manifest.get("test"), "first_received_at": None,
                "last_event_at": None}
        events = []
        for eid, receipt, status_, at in rows:
            at = _ri_time(at)
            if at > observed:
                continue
            events.append((eid, receipt, status_, at))
            item = receipts[receipt]
            item["last_event_at"] = _ri_z(at)
            item["status"] = status_
            if status_ == "RECEIVED" and item["first_received_at"] is None:
                item["first_received_at"] = _ri_z(at)
        # The packages row is a current mutable head. A later receipt or later
        # VERIFIED head cannot become historical/current evidence at observed.
        if any(x[1] in receipts and receipts[x[1]]["first_received_at"] is None for x in events):
            raise ValueError("RI_OBSERVED_PACKAGE_WITHOUT_RECEIVED_EVENT")
        receipts = {key: item for key, item in receipts.items()
                    if item["first_received_at"] is not None}
        events = [event for event in events if event[1] in receipts]
        in_window = lambda at: at is not None and start <= _ri_time(at) < end
        result.update(status="READ", reason=None, package_total=len(receipts),
            window_received=sum(in_window(x["first_received_at"]) for x in receipts.values()),
            window_verified=len({r for _, r, s, at in events if s == "VERIFIED" and start <= at < end}),
            window_rejected=len({r for _, r, s, at in events if s == "REJECTED" and start <= at < end}),
            last_supply_at=_ri_latest([x["first_received_at"] for x in receipts.values()]),
            source_at=_ri_latest([_ri_z(x[3]) for x in events]),
            historical_verified_total=len({r for _, r, s, _ in events if s == "VERIFIED"}),
            last_event_status=events[-1][2] if events else None,
            package_receipts=list(receipts.values()))
        result.update(_ri_daily_summary(connection, RI_PRODUCER, start, end, observed))
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, UnicodeError) as exc:
        result.update(status="UNKNOWN", reason="RESEARCH_INTAKE_READ_OR_INTEGRITY_FAILED",
            error_class=type(exc).__name__, window_received=None, window_verified=None,
            window_rejected=None, summary=None, summary_history=[])
    finally:
        result["research_result_receipts"] = _ri_research_result_receipts(
            connection, start=start, end=end, observed=observed, result_capacity=result_capacity)
        if include_current_summary and connection is not None:
            try:
                registered = connection.execute("SELECT producer FROM producers WHERE producer=?",
                                                (RI_CURRENT_PRODUCER,)).fetchone()
                if registered is None:
                    current["reason"] = "CURRENT_SUMMARY_PRODUCER_UNREGISTERED"
                else:
                    current.update(_ri_daily_summary(connection, RI_CURRENT_PRODUCER, start, end, observed),
                                   status="READ", reason=None)
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, UnicodeError) as exc:
                current.update(reason="CURRENT_SUMMARY_READ_OR_INTEGRITY_FAILED", error_class=type(exc).__name__)
        if connection is not None:
            connection.close()
    return result


def _ri_simulation(path, intake, *, start, end, observed):
    result = {**_ri_unknown("SIMULATION_CONSUMER_SOURCE_NOT_BOUND"),
        "window_order_events": None, "prepared_runs": None, "orders": [],
        "round_trips": None, "qualification": "UNKNOWN"}
    if path is None or intake.get("status") != "READ":
        return result
    connection = None
    try:
        connection = _ri_readonly(path)
        bound = {x["package_sha256"]: x for x in intake["package_receipts"]}
        runs = connection.execute("SELECT digest,run_id,status,prepared_at,record FROM runs WHERE length(record)<=50000 LIMIT ?",
                                  (RI_MAX_ROWS + 1,)).fetchall()
        if len(runs) > RI_MAX_ROWS or connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] != len(runs):
            raise ValueError("RI_RUN_COVERAGE_BOUND")
        bindings = {}
        for digest, rid, status_, at, raw in runs:
            if digest not in bound or _ri_time(at) > observed:
                continue
            record = _ri_json(raw)
            if (type(record) is not dict or record.get("producer_id") != RI_PRODUCER
                    or record.get("package_sha256") != digest
                    or record.get("run_id") != rid or record.get("mode") != "DRYRUN"
                    or record.get("strategy_class") != bound[digest]["strategy_class"]):
                raise ValueError("RI_RUN_PACKAGE_BINDING")
            bindings[rid] = (digest, record["strategy_class"])
        rows = connection.execute("SELECT event_id,run_id,body FROM order_events WHERE length(body)<=50000 LIMIT ?",
                                  (RI_MAX_ROWS + 1,)).fetchall()
        if len(rows) > RI_MAX_ROWS or connection.execute("SELECT COUNT(*) FROM order_events").fetchone()[0] != len(rows):
            raise ValueError("RI_ORDER_COVERAGE_BOUND")
        selected = []
        for eid, rid, raw in rows:
            if rid not in bindings:
                continue
            row = _ri_json(raw)
            if type(row) is not dict:
                raise ValueError("RI_ORDER_BODY")
            at = _ri_time(row["order_at"])
            if (row.get("mode") != "DRYRUN" or row.get("run_id") != rid
                    or (row.get("package_sha256"), row.get("strategy_class")) != bindings[rid]):
                raise ValueError("RI_ORDER_PACKAGE_BINDING")
            if start <= at < end and at <= observed:
                selected.append({key: row.get(key) for key in
                    ("package_sha256", "run_id", "strategy_class", "order_id", "trade_id",
                     "status", "order_at", "signal_at")})
        # Count one submitted order identity once, not repeated fill/status events.
        order_ids = {x.get("order_id") for x in selected if type(x.get("order_id")) is str
                     and x["order_id"]}
        result.update(status="READ", reason=None, prepared_runs=len(bindings),
            window_order_events=len(selected), window_order_count=len(order_ids), orders=selected,
            source_at=_ri_latest([x["order_at"] for x in selected]))
        # An order status/event does not prove two open-close cycles or risk reconciliation.
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, UnicodeError) as exc:
        result.update(status="UNKNOWN", reason="SIMULATION_READ_OR_BINDING_FAILED",
            error_class=type(exc).__name__, window_order_events=None, prepared_runs=None, orders=[])
    finally:
        if connection is not None:
            connection.close()
    return result


def collect_research_operating_v1(root, *, window_start, window_end, observed_at,
        consumer_db=None, activity_snapshot=None, previous_activity=None,
        activity_policy=None, status_v1=None, result_capacity=False, include_current_summary=False):
    """Collect only existing ledgers. Optional status/activity must be bound by caller.

    No path guessing for Windows state, money receipts or the consumer database.
    Signed daily counters describe their exact closed window; they do not claim
    present progress, qualification, independently verified bytes or profitability.
    """
    root = Path(root).resolve()
    start, end, observed = map(_ri_time, (window_start, window_end, observed_at))
    if end <= start or observed < end or (end - start).total_seconds() != 86400:
        raise ValueError("RI_WINDOW")
    db = root / "14_ledgers/research_intake_v1/intake.sqlite3"
    intake = _ri_intake(db, start=start, end=end, observed=observed, result_capacity=result_capacity,
                        include_current_summary=include_current_summary)
    result_receipts = intake.pop("research_result_receipts")
    source = {"path": str(db), "status": intake["status"],
        "source_at": intake["source_at"], "source_observed_at": _ri_z(observed),
        "semantics": "READ_TIME_IS_NOT_WORKER_PROGRESS_OR_NEW_BUSINESS_EVIDENCE"}
    supplied = activity_snapshot if activity_snapshot is not None else {
        "owner": "研究工蜂·一号／工蜂驻场工程师", "station_id": "candidate_generation",
        "next_action": "读取工蜂本机研究账及有源进度；不由心跳推供给"}
    activity = evaluate_research_activity(supplied, now=_ri_z(observed),
        policy=activity_policy, previous=previous_activity)
    freshness_limit = (activity_policy or {}).get("source_stale_after_seconds", 900)
    result_at = result_receipts.get("source_at")
    result_age = int((observed - _ri_time(result_at)).total_seconds()) if result_at else None
    result_receipts["current_health"] = {
        "state": ("UNKNOWN" if result_receipts["status"] != "READ" or result_age is None
                  else "STALE" if result_age > freshness_limit else "FRESH"),
        "source_at": result_at, "age_seconds": result_age,
        "stale_after_seconds": freshness_limit, "observed_at": _ri_z(observed),
        "semantics": "RECEIPT_RECENCY_ONLY_NOT_WORKER_LIVENESS_OR_QUALIFICATION"}
    result_receipts.pop("projection_sha256", None)
    result_receipts["projection_sha256"] = hashlib.sha256(_ri_dump(result_receipts)).hexdigest()
    source_at = intake.get("source_at")
    age = int((observed - _ri_time(source_at)).total_seconds()) if source_at else None
    intake["current_health"] = {
        "state": ("UNKNOWN" if intake["status"] != "READ" or age is None
                  else "STALE" if age > freshness_limit else "FRESH"),
        "source_at": source_at, "age_seconds": age,
        "stale_after_seconds": freshness_limit, "observed_at": _ri_z(observed),
        "last_event_status": intake.get("last_event_status"),
        "historical_success_is_current_health": False}
    if consumer_db is not None:
        candidate = Path(consumer_db)
        if not candidate.is_absolute() or not candidate.is_relative_to(root / "14_ledgers"):
            consumer_db = None
    simulation = _ri_simulation(consumer_db, intake, start=start, end=end, observed=observed)
    # Reuse a supplied status_v1 only as a view/source reference. It grants no new pass.
    status_source = _ri_unknown("STATUS_V1_SOURCE_NOT_BOUND")
    if status_v1 is not None:
        status_v1 = _ri_json(_ri_dump(status_v1))
        if (type(status_v1) is not dict or status_v1.get("schema_version") != 1
                or _ri_time(status_v1["generated_at"]) > observed):
            raise ValueError("RI_STATUS_SOURCE")
        status_source = {"status": "SOURCE_REPORTED", "source_at": status_v1["generated_at"],
            "sha256": hashlib.sha256(_ri_dump(status_v1)).hexdigest(),
            "floor": status_v1.get("floor"), "acceptance": "NOT_INDEPENDENTLY_REQUALIFIED"}
    summary = intake.get("summary")
    counts = summary["counts"] if summary else {}
    floor = [{"item": i + 1, "name": name, "passed": None, "receipt": None}
             for i, name in enumerate(RI_FLOOR_NAMES)]
    first_blocker = activity["first_blocker"]
    result = {"schema": RI_SCHEMA, "observed_at": _ri_z(observed),
        "window": {"start": _ri_z(start), "end": _ri_z(end), "interval": "[start,end)"},
        "producer_id": RI_PRODUCER, "intake": intake, "research_activity": activity,
        "simulation": simulation, "live": {**_ri_unknown("OWNER_REAL_TRADE_RECEIPT_NOT_BOUND"),
            "window_order_count": None, "authority": "OWNER_ONLY_NOT_AUTOMATIC_PROMOTION"},
        "risk_reconcile": _ri_unknown("INDEPENDENT_MARKET_POSITION_RISK_RECONCILIATION_RECEIPT_NOT_BOUND"),
        "counts": {name: counts.get(name) for name in
            ("research_count", "keep_count", "reject_count", "effective_bytes")},
        "last_worker_supply_at": intake.get("last_supply_at"),
        "last_worker_supply_semantics": "FIRST_ACCEPTED_PACKAGE_RECEIPT_NOT_HEARTBEAT_OR_SUMMARY_CREATION",
        "first_blocker": first_blocker,
        "next_action": activity["next_action"], "floor": {"items": floor, "total": 5},
        "status_v1_source": status_source, "research_result_receipts": result_receipts,
        "last_research_result_received_at": result_receipts["last_first_received_at"],
        "sources": {"research_intake": source, "research_result_receipts": {
            "path": str(db), "table": "research_results_v1", "status": result_receipts["status"],
            "source_at": result_receipts["source_at"], "source_observed_at": _ri_z(observed),
            "coverage_complete": result_receipts["coverage_complete"],
            "ledger_projection_sha256": result_receipts["ledger_projection_sha256"],
            "projection_sha256": result_receipts["projection_sha256"],
            "semantics": "FIRST_ACCEPTED_RESEARCH_RESULT_RECEIPT_NOT_TRANSPORT_OR_HEARTBEAT"}},
        "scope": "NEW_ARCHITECTURE_READ_ONLY_NOT_CONTROL_OR_ECONOMIC_ACCEPTANCE"}
    result["projection_sha256"] = hashlib.sha256(_ri_dump(result)).hexdigest()
    return result


def project_research_operating_v1(view, *, as_of):
    """Late collection cannot backdate a summary that arrived after the seal.

    Current-state intake/health is explicitly observed_at, separate from the
    closed-window counters. Old immutable reports are never re-collected here.
    """
    result = _ri_json(_ri_dump(view), limit=2_000_000)
    known = _ri_time(as_of)
    history = result["intake"].get("summary_history", [])
    eligible = [doc for doc in history if _ri_time(doc["received_at"]) <= known]
    summary = max(eligible, key=lambda doc: doc["revision"]) if eligible else None
    result["intake"]["summary"] = summary
    result["counts"] = {key: summary["counts"].get(key) if summary else None
                        for key in result["counts"]}
    if summary is None:
        result["intake"]["summary_reason"] = "NO_SUMMARY_KNOWN_AT_KNOWLEDGE_CUTOFF"
    else:
        result["intake"].pop("summary_reason", None)
    current = result["intake"].get("current_daily_summary")
    if current is not None and current["status"] == "READ":
        history = [doc for doc in current["summary_history"] if _ri_time(doc["received_at"]) <= known]
        current["summary_history"] = history
        current["summary"] = history[-1] if history else None
        if not history:
            current["summary_reason"] = "NO_SUMMARY_KNOWN_AT_KNOWLEDGE_CUTOFF"
    result["window_knowledge_cutoff"] = _ri_z(known)
    result.pop("projection_sha256", None)
    result["projection_sha256"] = hashlib.sha256(_ri_dump(result)).hexdigest()
    return result


def render_research_operating_v1(report, *, test_draft=False, frontpage=False):
    """One screen, six blocks from exactly the persisted new snapshot, no sender."""
    view = report["research_operating_v1"]
    if view.get("schema") != RI_SCHEMA:
        raise ValueError("RI_RENDER_SCHEMA")
    def text(value, limit=130):
        return str("UNKNOWN" if value is None else value).replace("\r", " ").replace("\n", " ")[:limit]
    activity, intake, sim, live, risk = (view[k] for k in
        ("research_activity", "intake", "simulation", "live", "risk_reconcile"))
    counts = view["counts"]
    health = intake.get("current_health") or {}
    historical_pass = intake.get("historical_verified_total")
    current_state = health.get("state", "UNKNOWN")
    latest_status = health.get("last_event_status")
    intake_light = ("待核" if current_state == "UNKNOWN" else "黄" if current_state == "STALE"
        else "红" if latest_status == "REJECTED" else "绿"
        if latest_status in ("VERIFIED", "DRYRUN", "LIVE") else "黄")
    conclusion = ("中枢新鲜收包通过；真实策略模拟及独立运行按回执核验。" if intake_light == "绿"
        else "历史收包通过，当前来源陈旧或待核；闭环健康未证。" if historical_pass
        else "尚无已验策略包闭环；本机研究与中枢接收分别核验。")
    color = {"green": "绿", "yellow": "黄", "red": "红", "gray": "待核"}
    first = (conclusion + " 供给/收包/模拟/真钱/风控=" + color.get(activity.get("color"), "待核")
        + "/" + intake_light + "/待核/待核/待核；工蜂最后供包=" + text(view["last_worker_supply_at"], 28))
    window = view["window"]
    lines = [first]
    if test_draft:
        lines.append("**测试样稿／非正式封口日报；不代自然触发、发送或投递回执。**")
    lines += ["统计窗 " + text(window["start"], 30) + " → " + text(window["end"], 30)
        + " [start,end)，JST07:00=北京时间06:00封口；生成不刷新证据。",
        "1．工蜂研究供给：研究/KEEP/REJECT=" + "/".join(text(counts.get(k), 20) for k in
            ("research_count", "keep_count", "reject_count")) + "；签收摘要有效研究="
            + text(counts.get("effective_bytes"), 24) + "B（独立复现/经济资格另验）。",
        "   状态=" + text(activity["state"], 20) + "；" + text(activity["first_blocker"], 220),
        "2．收包与幂等回执：登记=" + text(intake["producer_registered"], 8)
            + "；历史验签通过=" + text(historical_pass, 16)
            + "；当前=" + text(current_state, 12) + "@" + text(health.get("source_at"), 28)
            + "，年龄=" + text(health.get("age_seconds"), 16) + "秒；本窗接收/验签/拒绝="
            + "/".join(text(intake[k], 16) for k in
                ("window_received", "window_verified", "window_rejected"))
            + "；重传同receipt消费不增的在线回证=UNKNOWN。",
        "3．真实策略模拟：本窗模拟下单=" + text(sim.get("window_order_count"), 16)
            + "（订单事件=" + text(sim["window_order_events"], 16) + "）"
            + "；开平仓/撤单/对账完整链=" + text(sim["qualification"], 16)
            + "（准备计划、验签和事件数不代完整链）。",
        "4．真钱实际回执：本窗真实下单=" + text(live["window_order_count"], 16)
            + "；" + text(live["reason"], 80) + "；TEST不升LIVE，资金开关由Owner掌控。",
        "5．风控对账与独立运行：" + text(risk["status"], 12) + "；"
            + text(risk["reason"], 110) + "；暂停上传60分钟的独立运行另验。",
        "6．G1/G2/O1·资源费用·接续：利润/新任务后效/无人接续=UNKNOWN；资源与费用须绑定原事实时刻，旧样本不当新证。",
        "   首阻塞：" + text(view["first_blocker"], 230) + "；下一步：" + text(view["next_action"], 160),
        "详情：" + text(report.get("report_id"), 65) + " 同源JSON；来源投影SHA256="
            + text(view["projection_sha256"], 64) + "。"]
    if frontpage:
        lines[:0] = frontpage_research_operating_v1(report)["lines"] + [""]
    if "research_result_receipts" in view:
        receipts = view["research_result_receipts"]
        decisions = receipts.get("window_original_decisions") or {}
        lines.append("研究结果回执：来源=" + text(receipts.get("status"), 12)
            + "/" + text((receipts.get("current_health") or {}).get("state"), 12)
            + "；本窗首收=" + text(receipts.get("window_first_received"), 16)
            + "；原裁决KEEP/TEST/REJECT=" + "/".join(text(decisions.get(k), 16)
                for k in ("KEEP", "TEST", "REJECT"))
            + "；最后首收=" + text(receipts.get("last_first_received_at"), 30)
            + "；已收结果不代策略包、有效研究字节或经济/交易资格。")
        if receipts.get('scope'):
            lines[-1] += " 身份范围=" + "/".join(text(v, 24) for v in receipts['scope']['producer_ids']) + "；按原producer,digest计数，非全球试验分母。"
    rendered = "\n".join(lines) + "\n"
    if len(rendered) > 3900:
        raise ValueError("RI_RENDER_BOUND")
    return rendered


def frontpage_research_operating_v1(report):
    """Six display lines from the same persisted daily JSON; never a ledger.

    The original collector does not bind R39 completion receipts, automatic-new
    task classification, independently qualified round trips or Owner actions.
    Keep these UNKNOWN even when a supplied status/floor or order count is
    positive. This function cannot accept extra receipts or turn CI into passes.
    Main must separately adopt this renderer in the original five-file closure.
    """
    view = _ri_json(_ri_dump(report["research_operating_v1"]), limit=2_000_000)
    if view.get("schema") != RI_SCHEMA:
        raise ValueError("RI_FRONT_SCHEMA")
    digest = view.pop("projection_sha256", None)
    if type(digest) is not str or hashlib.sha256(_ri_dump(view)).hexdigest() != digest:
        raise ValueError("RI_FRONT_SOURCE_HASH")
    observed = _ri_time(view["observed_at"])
    start, end = (_ri_time(view["window"][key]) for key in ("start", "end"))
    if end > observed or (end - start).total_seconds() != 86400:
        raise ValueError("RI_FRONT_WINDOW")

    def text(value, limit=130):
        value = "UNKNOWN" if value in (None, "") else str(value)
        return "".join(" " if ord(c) < 32 or c in "\u2028\u2029" else c
                       for c in value)[:limit]

    activity, counts = view["research_activity"], view["counts"]
    effective = counts.get("effective_bytes")
    if effective is not None:
        _ri_count(effective)
    # This is time since a known observation transition, not proven fault onset.
    dwell = None
    transition = activity.get("transition_started_at")
    if (transition and activity.get("transition_key")
            and view.get("first_blocker") == activity.get("first_blocker")
            and view.get("first_blocker")):
        began, activity_at = _ri_time(transition), _ri_time(activity["as_of"])
        if began > activity_at or activity_at > observed:
            raise ValueError("RI_FRONT_TRANSITION_TIME")
        dwell = int((activity_at - began).total_seconds())
    retry = (activity.get("retry_at") if activity.get("state") == "waiting"
             and activity.get("waiting_valid") is True else None)
    if retry and _ri_time(retry) <= _ri_time(activity["as_of"]):
        raise ValueError("RI_FRONT_RETRY_TIME")
    metrics = {
        "round_completion": None, "floor_completion": None,
        "automatic_new_research_24h": None, "simulated_round_trips": None,
        "real_round_trips": None, "owner_interventions": None,
        "blocker_dwell_seconds": None,
        "blocker_observed_dwell_seconds": dwell,
        "unknown_reason": "ORIGINAL_DAILY_JSON_HAS_NO_INDEPENDENT_RECEIPT_BINDING",
    }
    health = view["intake"].get("current_health") or {}
    lines = [
        "工蜂：" + text(view.get("producer_id"), 48) + "；收包" + text(health.get("state"), 12)
            + "；本轮交付UNKNOWN/5，一楼UNKNOWN/5",
        "研究：" + text(activity.get("state"), 16)
            + "；24h自动新研究UNKNOWN；模拟／真单回合UNKNOWN／UNKNOWN",
        "今日有效产出：" + text(effective, 24) + "B（签收摘要；独立复现／经济资格UNKNOWN）"
            + "；原日窗" + text(view["window"]["start"], 30) + "→" + text(view["window"]["end"], 30),
        "首阻塞：" + text(view.get("first_blocker"), 180)
            + "；停留UNKNOWN秒；状态已观测" + text(dwell, 16) + "秒",
        "下一事件与时间：" + text(view.get("next_action"), 140) + "；时间" + text(retry, 30),
        "负责者：" + text(activity.get("owner"), 80)
            + "；Owner介入UNKNOWN次；事实观察" + text(view["observed_at"], 30),
    ]
    if len(("\n".join(lines) + "\n").encode("utf-8")) > 8192:
        raise ValueError("RI_FRONT_BYTE_CAP")
    return {
        "lines": lines, "metrics": metrics, "source_report_id": report.get("report_id"),
        "source_projection_sha256": digest, "observed_at": view["observed_at"],
        "window": view["window"],
        "window_knowledge_cutoff": view.get("window_knowledge_cutoff"),
        "scope": "DISPLAY_OF_ORIGINAL_DAILY_JSON_NOT_NEW_AUTHORITY",
    }
