"""Publish the already-durable Mini daily research scope over its existing signed route."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import time as monotonic_clock
from urllib.error import HTTPError

import supply_core as S


PATH = "/api/research/daily_summary"
SCOPE = "NATIVE_REGISTERED_DECISIONS_FULL_COUNT_UNKNOWN"
ACTOR = "research-01"
JST = timezone(timedelta(hours=9))
RETRY_SECONDS = (60, 120, 240)  # Final exact replay is at least 420s after the first send.
MAX_SENDS = 1 + len(RETRY_SECONDS)
TRANSPORT_EXPIRED = "summary_v2_transport_time_window"
TRANSPORT_FIELDS = ("sent_at", "nonce", "signature")
QUEUE_SCOPE = "NATIVE_RESIDENT_CLOSED_WAITS_ONLY"
QUEUE_CLASSES = ("EMPTY_QUEUE", "VALID_WAIT", "BLOCKED", "UNKNOWN")
DAY_MS = 86_400_000

# Optional, rebuildable local projection. Neither file is a business ledger or
# input to admission, eligibility, signing, the Hub, or the sealed daily report.
OPERATIONAL_CACHE = "state/native_operational.sqlite3"
# state/ is an existing writable mount. Backup excludes this exact rebuildable
# database and its DELETE-mode rollback journal, while retaining the snapshot.
OPERATIONAL_SNAPSHOT = "state/native_operational_snapshot.json"
OPERATIONAL_SCHEMA = "native_operational_snapshot/v1"
COARSE_KIND = "NATIVE_GENERATED_COARSE_V1"
OFFLINE_KIND = "OFFLINE_EVALUATE_BATCH_V1"
OPERATIONAL_READ_BYTES = 4 * 1024 * 1024
OPERATIONAL_READ_ROWS = 512


def _op_time(value):
    return _utc(value).timestamp() if value is not None else None


def _op_meta(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def _op_set(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))


def _op_schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS seen (record_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL,
            origin TEXT NOT NULL, latest TEXT NOT NULL, result_id TEXT,
            members TEXT, output TEXT, recipe TEXT,
            started REAL, completed REAL, decided REAL, action TEXT, clock_issue TEXT,
            clock_observed_at REAL, clock_last_observed_at REAL,
            registered REAL, member_count INTEGER,
            result_wall_seconds REAL, result_process_cpu_seconds REAL,
            resource_recorded REAL, resource_coverage TEXT,
            resource_closed INTEGER, resource_unclosed INTEGER,
            resource_cpu REAL, resource_wall REAL,
            qualification TEXT,
            linked INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS exp_state ON experiments(kind,state);
        CREATE INDEX IF NOT EXISTS exp_started ON experiments(kind,started);
        CREATE INDEX IF NOT EXISTS exp_decided ON experiments(kind,decided);
        CREATE INDEX IF NOT EXISTS exp_link_state ON experiments(linked,kind,state);
        CREATE INDEX IF NOT EXISTS exp_link_started ON experiments(linked,kind,started);
        CREATE INDEX IF NOT EXISTS exp_link_decided ON experiments(linked,kind,decided);
        CREATE INDEX IF NOT EXISTS exp_untimed_decisions ON experiments(decided) WHERE state='DECIDED' AND decided IS NULL;
        CREATE INDEX IF NOT EXISTS exp_untimed_nonready ON experiments(decided) WHERE state!='READY' AND started IS NULL;
        CREATE INDEX IF NOT EXISTS exp_clock_unknown ON experiments(started,completed,decided) WHERE clock_issue IS NOT NULL;
        CREATE TABLE IF NOT EXISTS quarantine (
            offset INTEGER PRIMARY KEY, length INTEGER NOT NULL, sha256 TEXT NOT NULL,
            experiment TEXT, issue TEXT NOT NULL, observed_at REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS quarantine_experiment ON quarantine(experiment,offset);
        CREATE TABLE IF NOT EXISTS science (
            id TEXT PRIMARY KEY, active_block TEXT NOT NULL, state TEXT NOT NULL,
            started REAL, decided REAL, verdict TEXT, clock_issue TEXT);
        CREATE INDEX IF NOT EXISTS science_block ON science(active_block);
        CREATE INDEX IF NOT EXISTS science_state ON science(state);
        CREATE INDEX IF NOT EXISTS science_decided ON science(decided);
    """)


@contextmanager
def _op_cache(cache, reader_sha, deadline):
    """Close/rollback and disposable-cache repair remain inside the writer fence."""
    db = None
    try:
        db = sqlite3.connect(cache, timeout=0)
        db.row_factory = sqlite3.Row
        has_meta = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
        if has_meta and _op_meta(db, "reader_sha256") != reader_sha:
            db.close()
            cache.unlink()
            db = sqlite3.connect(cache, timeout=0)
            db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=DELETE")
        db.set_progress_handler(lambda: int(monotonic_clock.perf_counter() >= deadline), 1000)
        yield db
    except sqlite3.DatabaseError as error:
        if db is not None:
            db.close()
            db = None
        if not isinstance(error, sqlite3.OperationalError) and not cache.is_symlink():
            cache.unlink(missing_ok=True)
        raise
    finally:
        if db is not None:
            db.close()


def _op_pin(root, pin, budget):
    """Read the producer's small, frozen result manifest, never trade payloads."""
    if type(pin) is not dict or set(pin) != {"path", "bytes", "sha256"}:
        raise ValueError("operational_result_pin")
    path = Path(pin["path"])
    if (not path.is_absolute() or path.is_symlink()
            or not path.resolve().is_relative_to((root / "records").resolve())
            or type(pin["bytes"]) is not int or not 0 < pin["bytes"] <= S.MAX_STATE):
        raise ValueError("operational_result_boundary")
    if pin["bytes"] + 1 > budget["remaining"]:
        raise ValueError("operational_poll_budget")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("operational_result_file_type")
        raw = stream.read(pin["bytes"] + 1)
    budget["remaining"] -= len(raw)
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("operational_result_changed")
    return json.loads(raw)


def _op_seconds(value):
    # Optional measurements must not quarantine an otherwise valid old fact.
    try:
        return float(value) if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None
    except OverflowError:
        return None


def _op_registered(body, observed_at):
    try:
        value = _op_time(body.get("registered_at"))
        return value if value is not None and value <= observed_at else None
    except (ValueError, TypeError, OverflowError, AttributeError):
        return None


def _op_attempt_fields(body):
    """Keep producer attempt coverage separate from complete work-unit cost.

    Optional legacy or malformed metadata must not hide valid research facts.
    The original ledger binds this projection; it is not an independent meter.
    """
    usage = body.get("resource_usage")
    if (type(usage) is not dict or usage.get("schema") != "coarse_attempt_resources/v1"
            or usage.get("scope") != "CURRENT_PROCESS_ALL_THREADS_COARSE_ATTEMPT"
            or usage.get("includes_concurrent_preparation") is not True
            or usage.get("work_unit_cost_status") != "UNKNOWN"
            or usage.get("work_unit_cpu_seconds", "MISSING") is not None
            or usage.get("ranking_eligible") is not False):
        return (None,) * 5
    closed, unclosed = usage.get("closed_attempts"), usage.get("unclosed_attempts")
    attempts = usage.get("attempts")
    coverage, gaps = usage.get("coverage"), usage.get("gaps")
    cpu, wall = (_op_seconds(usage.get(key)) for key in
                 ("observed_process_cpu_seconds", "observed_wall_seconds"))
    if (type(closed) is not int or type(unclosed) is not int or min(closed, unclosed) < 0
            or type(attempts) is not list or len(attempts) != closed + unclosed
            or cpu is None or wall is None
            or type(gaps) is not list or any(type(gap) is not str or not gap for gap in gaps)
            or type(coverage) is not str or coverage not in {"RECORDED_ATTEMPTS_CLOSED", "GAPS"}
            or closed + unclosed == 0 and gaps != ["NO_RECORDED_ATTEMPTS"]
            or closed == 0 and (cpu != 0 or wall != 0)
            or coverage == "RECORDED_ATTEMPTS_CLOSED" and (unclosed or gaps)
            or coverage == "GAPS" and not gaps):
        return (None,) * 5
    return coverage, closed, unclosed, cpu, wall


def _op_index_row(db, root, row, observed_at, budget):
    body = row.get("result") if type(row) is dict else None
    if type(body) is not dict or body.get("kind") not in (COARSE_KIND, OFFLINE_KIND):
        return  # Core summaries, queue measurements and other ledger types stay intact.
    from producer import freqai_research as research
    name, kind, state = row.get("experiment_id"), body["kind"], body.get("state")
    record = row.get("record_id")
    if (type(name) is not str or not name or len(name) > 512
            or not research._offline_record_digest_valid(row)):
        raise ValueError("operational_record_identity")
    if db.execute("SELECT 1 FROM seen WHERE record_id=?", (record,)).fetchone():
        return
    old = db.execute("SELECT * FROM experiments WHERE id=?", (name,)).fetchone()
    if old is None:
        if (state != "READY" or row.get("correction_of") is not None
                or row.get("classification") != "FREQAI_EXPERIMENT"):
            raise ValueError("operational_registration_missing")
        members = body.get("members") if kind == COARSE_KIND else None
        if kind == COARSE_KIND:
            if (type(members) is not list or len(set(members)) != len(members)
                    or any(type(m) is not str or not m or len(m) > 512 for m in members)):
                raise ValueError("operational_coarse_members")
            # A failed attempt did not complete this scientific identity. A later
            # valid attempt can supply its first completion; completed identities
            # remain fixed and cannot be counted again under another block.
            db.executemany("""INSERT INTO science(id,active_block,state) VALUES (?,?,'READY')
                ON CONFLICT(id) DO UPDATE SET active_block=excluded.active_block,state='READY',started=NULL,clock_issue=NULL
                WHERE science.state='FAILED' AND science.decided IS NULL""",
                           ((member, name) for member in members))
            db.executemany("UPDATE experiments SET linked=1 WHERE id=? AND kind=?",
                           ((member, OFFLINE_KIND) for member in members))
        elif type(body.get("spec")) is not dict:
            raise ValueError("operational_offline_spec")
        linked = int(kind == OFFLINE_KIND and db.execute("SELECT 1 FROM science WHERE id=?", (name,)).fetchone() is not None)
        db.execute("INSERT INTO experiments(id,kind,state,origin,latest,members,linked,registered,member_count) VALUES (?,?,?,?,?,?,?,?,?)",
                   (name, kind, state, record, record, json.dumps(members), linked,
                    _op_registered(body, observed_at), len(members) if members is not None else None))
    else:
        allowed = {"READY": {"RUNNING"}, "RUNNING": {"RESULT", "FAILED"}, "RESULT": {"DECIDED"}}
        reserved = (kind == COARSE_KIND and old["state"] == "READY" and state == "FAILED"
                    and body.get("failure_kind") == "RESERVED_WINDOW")
        if (kind != old["kind"] or row.get("correction_of") != old["latest"]
                or row.get("classification") != "FREQAI_EXPERIMENT_CORRECTION"
                or body.get("registration_record_id") != old["origin"]
                or (state not in allowed.get(old["state"], set()) and not reserved)):
            raise ValueError("operational_lifecycle")
        recipe = body.get("recipe_key")
        if kind == OFFLINE_KIND and (not recipe or old["recipe"] not in (None, recipe)):
            raise ValueError("operational_recipe_changed")
        started, completed, decided = old["started"], old["completed"], old["decided"]
        clock_issue = old["clock_issue"]
        clock_observed_at = old["clock_observed_at"]
        result_id, output, action = old["result_id"], old["output"], old["action"]
        result_wall, result_cpu = old["result_wall_seconds"], old["result_process_cpu_seconds"]
        resource_fields = tuple(old[key] for key in
            ("resource_coverage", "resource_closed", "resource_unclosed", "resource_cpu", "resource_wall"))
        resource_recorded = old["resource_recorded"]
        qualification = old["qualification"]
        if state == "RUNNING":
            started = _op_time(body.get("started_at"))
        elif state == "RESULT":
            completed = _op_time(body.get("completed_at"))
            result_id = record
            output = json.dumps(body.get("output")) if kind == COARSE_KIND else None
            result_wall = _op_seconds(body.get("wall_seconds"))
            result_cpu = _op_seconds(body.get("process_cpu_seconds"))
        elif state == "DECIDED":
            if body.get("result" if kind == COARSE_KIND else "result_record_id") != result_id:
                raise ValueError("operational_decision_result")
            decided = _op_time(body.get("decided_at"))
            action = body.get("decision")
            if type(action) is dict:
                qualification = ("NOT_GRANTED" if action.get("economic_qualification") == "NOT_GRANTED" else None)
                action = action.get("action")
            if kind == COARSE_KIND:
                # Every newly indexed terminal block must bind its frozen result.
                # Wall clocks decide measurement coverage, never whether its
                # result identity is checked. A failed read retries this row.
                members = json.loads(old["members"])
                summary = _op_pin(root, json.loads(output), budget)
                observed, screened = summary.get("members"), summary.get("screened", [])
                if (type(observed) is not list or type(screened) is not list
                        or len(observed) + len(screened) != len(members)
                        or any(type(item) is not dict for item in observed + screened)
                        or {item.get("trial") for item in observed + screened} != set(members)):
                    raise ValueError("operational_result_members")
                for group, fast in ((observed, False), (screened, True)):
                    for member in group:
                        verdict = member.get("state")
                        if (verdict not in {"ADVANCE", "REJECT", "INSUFFICIENT"}
                                or type(member.get("trades")) is not int or member["trades"] < 0
                                or not re.fullmatch("[0-9a-f]{64}", str(member.get("sha256")))
                                or (fast and (verdict == "ADVANCE"
                                    or member.get("source") != "FAST_SCREEN_NOT_SDK"))):
                            raise ValueError("operational_member_result")
                        db.execute("UPDATE science SET decided=?,verdict=? WHERE id=? AND active_block=?",
                                   (decided, f"SCREENED_{verdict}" if fast else verdict, member["trial"], name))
                output = None
        if kind == COARSE_KIND and state in {"RESULT", "FAILED"}:
            resource_recorded = _op_registered({"registered_at": body.get("completed_at")}, observed_at)
            resource_fields = _op_attempt_fields(body)
        # Legal ledger links establish event order. Wall clocks do not: old
        # writers can sample DECIDED before the RESULT timestamp is sampled.
        # Keep original times and evidence checks; exclude only time-derived
        # counts for this identity, never hold up the valid journal suffix.
        if state in {"RUNNING", "RESULT", "DECIDED"} and {
                "RUNNING": started, "RESULT": completed, "DECIDED": decided}[state] is None:
            clock_issue = clock_issue or "EVENT_TIME_MISSING"
        if any(value is not None and value > observed_at for value in (started, completed, decided)):
            clock_issue = clock_issue or "EVENT_TIME_FUTURE_AT_INDEXING"
        if (started is not None and completed is not None and completed < started
                or completed is not None and decided is not None and decided < completed
                or started is not None and decided is not None and decided < started):
            clock_issue = clock_issue or "EVENT_TIME_ORDER_UNKNOWN"
        if clock_issue and clock_observed_at is None:
            clock_observed_at = observed_at
        db.execute("UPDATE experiments SET state=?,latest=?,result_id=?,output=?,recipe=?,started=?,completed=?,decided=?,action=?,clock_issue=?,clock_observed_at=?,clock_last_observed_at=?,result_wall_seconds=?,result_process_cpu_seconds=?,resource_recorded=?,resource_coverage=?,resource_closed=?,resource_unclosed=?,resource_cpu=?,resource_wall=?,qualification=? WHERE id=?",
                   (state, record, result_id, output, recipe, started, completed, decided, action,
                    clock_issue, clock_observed_at, observed_at if clock_issue else None,
                    result_wall, result_cpu, resource_recorded, *resource_fields, qualification, name))
        if kind == COARSE_KIND:
            db.execute("UPDATE science SET state=?,started=COALESCE(started,?),clock_issue=? WHERE active_block=?",
                       (state, started, clock_issue, name))
    db.execute("INSERT INTO seen VALUES (?)", (record,))


def _op_cursor_guard(stream, offset):
    stream.seek(max(0, offset - 4096))
    return hashlib.sha256(stream.read(min(offset, 4096))).hexdigest()


def _op_advance(db, root, now, max_bytes, max_rows, deadline):
    journal = root / "records/qfthin_research.jsonl"
    if journal.is_symlink() or not journal.is_file():
        raise ValueError("operational_journal_missing")
    with journal.open("rb") as stream:
        frozen = os.fstat(stream.fileno())
        identity = [frozen.st_dev, frozen.st_ino]
        cursor = _op_meta(db, "cursor", {"offset": 0, "rows": 0, "chain_sha256": ""})
        offset = cursor["offset"]
        changed = (cursor.get("identity", identity) != identity or frozen.st_size < offset
                   or (offset and cursor.get("tail_sha256") != _op_cursor_guard(stream, offset)))
        if changed:
            for table in ("seen", "experiments", "science", "quarantine"):
                db.execute("DELETE FROM " + table)
            db.execute("DELETE FROM meta WHERE key!='reader_sha256'")
            cursor = {"offset": 0, "rows": 0, "chain_sha256": ""}
            offset = 0
        read_bytes = rows = indexed = retried = 0
        budget = {"remaining": max_bytes}
        issue = None

        def index(raw, position, observed_at):
            # This is a disposable index of original byte ranges, not another
            # ledger. Failed rows never enter seen; dependent rows wait in order.
            row, name = None, None
            db.execute("SAVEPOINT observation_row")
            try:
                row = json.loads(raw)
                if (type(row) is dict and type(row.get("experiment_id")) is str
                        and 0 < len(row["experiment_id"]) <= 512):
                    name = row["experiment_id"]
                if name is not None and db.execute(
                        "SELECT 1 FROM quarantine WHERE experiment=? AND offset<? LIMIT 1",
                        (name, position)).fetchone():
                    raise ValueError("operational_dependency_quarantined")
                _op_index_row(db, root, row, observed_at, budget)
            except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
                db.execute("ROLLBACK TO observation_row")
                if str(error) == "operational_poll_budget":
                    return False, False
                db.execute("INSERT OR REPLACE INTO quarantine VALUES (?,?,?,?,?,?)",
                           (position, len(raw), hashlib.sha256(raw).hexdigest(), name,
                            str(error)[:160], observed_at))
                return True, False
            finally:
                if db.in_transaction:
                    db.execute("RELEASE observation_row")
            db.execute("DELETE FROM quarantine WHERE offset=?", (position,))
            return True, True

        # One original quarantined row per poll, rotating across independent
        # identities. Alternate priority with new source rows so max_rows=1 and
        # a permanently broken old manifest cannot starve either stream.
        retry_first = not _op_meta(db, "retry_first", False)
        _op_set(db, "retry_first", retry_first)
        previous_retry = _op_meta(db, "retry_offset", -1)
        query = """SELECT q.* FROM quarantine q WHERE NOT EXISTS (
            SELECT 1 FROM quarantine earlier WHERE earlier.experiment=q.experiment
            AND earlier.offset<q.offset)"""
        pending = db.execute(query + " AND q.offset>? ORDER BY q.offset LIMIT 1", (previous_retry,)).fetchone()
        if pending is None:
            pending = db.execute(query + " ORDER BY q.offset LIMIT 1").fetchone()

        def retry():
            nonlocal retried, indexed
            if (pending is None or rows + retried >= max_rows or pending["length"] > budget["remaining"]
                    or monotonic_clock.perf_counter() >= deadline-0.1):
                return
            stream.seek(pending["offset"])
            raw = stream.read(pending["length"])
            budget["remaining"] -= len(raw)
            if len(raw) != pending["length"] or hashlib.sha256(raw).hexdigest() != pending["sha256"]:
                raise ValueError("operational_quarantine_source_changed")
            accepted, valid = index(raw, pending["offset"], pending["observed_at"])
            retried += 1
            indexed += int(valid)
            if accepted:
                _op_set(db, "retry_offset", pending["offset"])

        if retry_first:
            retry()
        stream.seek(offset)
        while (offset < frozen.st_size and rows + retried < max_rows and budget["remaining"] > 0
               and monotonic_clock.perf_counter() < deadline-0.1):
            amount = min(S.MAX_STATE + 1, budget["remaining"], frozen.st_size - offset)
            raw = stream.readline(amount)
            budget["remaining"] -= len(raw)
            if not raw.endswith(b"\n"):
                if len(raw) > S.MAX_STATE:
                    issue = "operational_record_bound"
                break  # Torn tails or this poll's byte boundary never advance.
            accepted, valid = index(raw, offset, now.timestamp())
            if not accepted:
                break
            cursor["chain_sha256"] = S.digest([cursor["chain_sha256"], hashlib.sha256(raw).hexdigest()])
            offset += len(raw)
            read_bytes += len(raw)
            rows += 1
            indexed += int(valid)
        if not retry_first:
            retry()
        after = os.fstat(stream.fileno())
        if [after.st_dev, after.st_ino] != identity or after.st_size < frozen.st_size:
            raise ValueError("operational_journal_changed_during_read")
        cursor.update(offset=offset, rows=cursor["rows"] + rows, identity=identity,
                      tail_sha256=_op_cursor_guard(stream, offset))
        _op_set(db, "cursor", cursor)
        quarantine = db.execute("SELECT COUNT(*), MIN(offset) FROM quarantine").fetchone()
        if quarantine[0]:
            first = db.execute("SELECT issue FROM quarantine WHERE offset=?", (quarantine[1],)).fetchone()
            issue = first[0]
        return dict(path="records/qfthin_research.jsonl", **cursor,
                    frozen_bytes=frozen.st_size, bytes_read_this_poll=max_bytes-budget["remaining"],
                    committed_journal_bytes_this_poll=read_bytes, rows_read_this_poll=rows,
                    indexed_rows_this_poll=indexed, quarantined_rows=quarantine[0],
                    first_quarantined_offset=quarantine[1], retried_rows_this_poll=retried,
                    scan_caught_up=offset == frozen.st_size,
                    caught_up=offset == frozen.st_size and not quarantine[0],
                    unconsumed_bytes=frozen.st_size-offset, issue=issue,
                    contract="APPEND_ONLY_JOURNAL_WITH_CURSOR_TAIL_HASH",
                    quarantine_contract="ORIGINAL_OFFSET_LENGTH_SHA256_ORDERED_DEPENDENCY_RETRY_NO_FULL_COVERAGE")


def _op_counts(db, now):
    start, end = now.timestamp() - DAY_MS / 1000, now.timestamp()
    def count(sql, args=()):
        return db.execute(sql, args).fetchone()[0]
    fine = " FROM experiments WHERE linked=1 AND kind=?"
    unlocated = "clock_issue IS NOT NULL AND (clock_issue='EVENT_TIME_FUTURE_AT_INDEXING' OR started IS NULL OR (state IN ('RESULT','DECIDED') AND completed IS NULL) OR (state='DECIDED' AND decided IS NULL))"
    coarse = {"ready_registered": count("SELECT COUNT(*) FROM science WHERE state='READY'"),
              "running": count("SELECT COUNT(*) FROM science WHERE state='RUNNING'"),
              "result_waiting_decision": count("SELECT COUNT(*) FROM science WHERE state='RESULT'"),
              "failed_registered": count("SELECT COUNT(*) FROM science WHERE state='FAILED'"),
              "unique_completed_trial_ids": count("SELECT COUNT(*) FROM science WHERE decided>=? AND decided<? AND clock_issue IS NULL AND verdict IN ('ADVANCE','REJECT','INSUFFICIENT')", (start, end)),
              "unique_screened_trial_ids": count("SELECT COUNT(*) FROM science WHERE decided>=? AND decided<? AND clock_issue IS NULL AND verdict IN ('SCREENED_REJECT','SCREENED_INSUFFICIENT')", (start, end)),
              "advance_candidates": count("SELECT COUNT(*) FROM science WHERE decided>=? AND decided<? AND clock_issue IS NULL AND verdict='ADVANCE'", (start, end)),
              "insufficient": count("SELECT COUNT(*) FROM science WHERE decided>=? AND decided<? AND clock_issue IS NULL AND verdict='INSUFFICIENT'", (start, end))}
    coarse["target_net_new_completed"] = "UNKNOWN_COST_DERIVATION_AND_WINDOW_ELIGIBILITY_NOT_CONNECTED"
    coarse["compliance"] = {
        "eligible_lower_bound": 0,
        "unknown_count": coarse["unique_completed_trial_ids"],
        "clock_unknown_completed_ids_all_history": count("SELECT COUNT(*) FROM science WHERE state='DECIDED' AND clock_issue IS NOT NULL AND verdict IN ('ADVANCE','REJECT','INSUFFICIENT')"),
        "coverage": "VERIFIED_TIMED_TRIAL_IDS_NOT_PROVEN_DISTINCT_EVALUATION_RELEVANT_SCIENCE",
        "unknown_count_excludes_unlocated_clocks_and_unread_or_quarantined_source": True,
        "missing_producer_evidence": ["EVALUATION_RELEVANT_SCIENTIFIC_IDENTITY_AND_EQUIVALENT_REEVALUATION", "EXECUTION_TIME_WINDOW_AND_INPUT_ELIGIBILITY"],
        "exact_target_gap_available": False}
    detailed = {"scope": "OFFLINE_IDENTITIES_LINKED_TO_COARSE_SCIENCE_IDS",
                "ready_registered": count("SELECT COUNT(*)" + fine + " AND state='READY'", (OFFLINE_KIND,)),
                "running": count("SELECT COUNT(*)" + fine + " AND state='RUNNING'", (OFFLINE_KIND,)),
                "new_claims": count("SELECT COUNT(*)" + fine + " AND started>=? AND started<? AND clock_issue IS NULL", (OFFLINE_KIND, start, end)),
                "completed_decisions": count("SELECT COUNT(*)" + fine + " AND decided>=? AND decided<? AND clock_issue IS NULL AND state='DECIDED'", (OFFLINE_KIND, start, end)),
                "new_hypotheses": 0, "economic_qualified": "UNKNOWN"}
    not_granted = count("SELECT COUNT(*)" + fine + " AND decided>=? AND decided<? AND clock_issue IS NULL AND state='DECIDED' AND qualification='NOT_GRANTED'", (OFFLINE_KIND, start, end))
    detailed["qualification"] = {
        "eligible_lower_bound": 0, "explicit_not_granted": not_granted,
        "unknown_count": detailed["completed_decisions"] - not_granted,
        "coverage": "TIMED_LINKED_FINE_DECISIONS_ONLY_POSITIVE_QUALIFICATION_NOT_REVALIDATED",
        "unseen_confirmation_cost_and_risk_evidence": "NOT_OBSERVED_BY_THIS_READER"}
    return {"coarse": coarse, "fine": detailed,
            "other_offline_identities": count("SELECT COUNT(*) FROM experiments WHERE kind=? AND linked=0", (OFFLINE_KIND,)),
            "untimed_decisions": count("SELECT COUNT(*) FROM experiments WHERE state='DECIDED' AND decided IS NULL"),
            "untimed_nonready": count("SELECT COUNT(*) FROM experiments WHERE state!='READY' AND started IS NULL AND (decided IS NULL OR decided>=?)", (start,)),
            "clock_issue_experiments": count("SELECT COUNT(*) FROM experiments WHERE clock_issue IS NOT NULL"),
            "clock_issue_window_candidates": count("SELECT COUNT(*) FROM experiments WHERE clock_issue IS NOT NULL AND ((started>=? AND started<?) OR (completed>=? AND completed<?) OR (decided>=? AND decided<?))", (start, end, start, end, start, end)),
            "clock_issue_unlocated_experiments": count("SELECT COUNT(*) FROM experiments WHERE " + unlocated),
            "clock_issue_recently_observed_unlocated_experiments": count("SELECT COUNT(*) FROM experiments WHERE " + unlocated + " AND clock_last_observed_at>=? AND clock_last_observed_at<=?", (start, end)),
            "ready_executable": "UNKNOWN", "ready_coverage_seconds": "UNKNOWN",
            "middle_forward_live_comparison_feedback": "NOT_OBSERVED_BY_THIS_RESEARCH_READER",
            "counts_are_development_not_economic_qualification": True}


def _op_performance(db, now):
    """Report original block measurements without inventing per-member timings.

    Lifecycle intervals include waits/restarts. RESULT's monotonic counters cover
    only its last execution attempt: recovery can reuse completed member files.
    Neither quantity is a complete service-time or parallel-capacity estimate.
    """
    start, end = now.timestamp() - DAY_MS / 1000, now.timestamp()
    where = " FROM experiments WHERE kind=? AND state='DECIDED' AND decided>=? AND decided<? AND clock_issue IS NULL"
    args = (COARSE_KIND, start, end)
    intervals = {key: f"CASE WHEN {left}<={right} THEN {right}-{left} END"
                 for key, left, right in (("ready_to_running", "registered", "started"),
                                         ("running_to_result", "started", "completed"),
                                         ("result_to_decision", "completed", "decided"),
                                         ("ready_to_decision", "registered", "decided"))}
    expressions = {**intervals, "attempt_wall": "result_wall_seconds",
                   "attempt_cpu": "result_process_cpu_seconds"}
    columns = ["COUNT(*) AS blocks"]
    for key, expression in expressions.items():
        columns.extend(f"{operation}({expression}) AS {key}_{label}"
                       for label, operation in (("samples", "COUNT"), ("min", "MIN"),
                                                ("mean", "AVG"), ("max", "MAX"), ("sum", "SUM")))
    # SQLite keeps aggregation under the existing deadline. Never materialize
    # member payloads or a Python list/sort of all historical block timings.
    row = db.execute("SELECT " + ",".join(columns) + where, args).fetchone()
    def summary(key):
        samples = row[f"{key}_samples"]
        value = {label: _op_seconds(row[f"{key}_{label}"]) for label in ("min", "mean", "max", "sum")}
        return dict(value, samples=samples, missing_or_invalid=row["blocks"] - samples)
    # Bound only the diagnostic JSON, never the allowed block size or work.
    groups = db.execute("SELECT member_count,COUNT(*) AS blocks" + where +
                        " AND member_count IS NOT NULL GROUP BY member_count ORDER BY member_count LIMIT 65", args).fetchall()
    distribution = [{"members": group["member_count"], "blocks": group["blocks"]} for group in groups[:64]]
    return {
        "scope": "TIMED_DECIDED_COARSE_BLOCKS_IN_THIS_JOURNAL_ROLLING_24H",
        "completed_blocks": row["blocks"],
        "registered_members_per_block": distribution,
        "member_distribution_omitted_blocks": row["blocks"] - sum(group["blocks"] for group in distribution),
        "member_distribution_truncated": len(groups) > 64,
        "member_counts_are_registrations_not_new_scientific_identities": True,
        "aggregation": "SQL_MIN_MEAN_MAX_SUM_NOT_MEDIAN_OR_PERCENTILE",
        "lifecycle_seconds": {key: summary(key) for key in intervals},
        "result_attempt_seconds": {
            "wall": summary("attempt_wall"), "self_process_cpu": summary("attempt_cpu")},
        "result_attempt_coverage": "LAST_ATTEMPT_ONLY_SEE_RECORDED_ATTEMPT_RESOURCES_FOR_PRIOR_COVERAGE",
        "recorded_attempt_resources": _op_attempt_resources(db, now),
        "lifecycle_coverage": "INCLUDES_WAITS_RESTARTS_AND_RESULT_PUBLICATION_NOT_ACTIVE_EVALUATION_ONLY",
        "per_member_service_time": "NOT_RECORDED_DO_NOT_DIVIDE_BLOCK_WALL_BY_MEMBERS",
        "active_evaluator_process_concurrency": "NOT_OBSERVED",
        "complete_evaluation_cpu_or_capacity_estimate_available": False}


def _op_attempt_resources(db, now):
    """Aggregate small indexed fields, including failed work, without payload reads."""
    row = db.execute("""SELECT COUNT(*) AS blocks, COUNT(resource_coverage) AS known,
        SUM(CASE WHEN resource_coverage='GAPS' THEN 1 ELSE 0 END) AS gaps,
        SUM(resource_closed) AS closed, SUM(resource_unclosed) AS unclosed,
        SUM(resource_cpu) AS cpu, SUM(resource_wall) AS wall
        FROM experiments WHERE kind=? AND resource_recorded>=? AND resource_recorded<?
        AND clock_issue IS NULL""", (COARSE_KIND, now.timestamp() - DAY_MS / 1000, now.timestamp())).fetchone()
    return dict(scope="COARSE_RESULT_OR_FAILED_RESOURCE_RECEIPTS_IN_THIS_JOURNAL_ROLLING_24H",
        window_basis="TERMINAL_RECEIPT_TIME_ATTEMPTS_MAY_PRECEDE_WINDOW",
        receipt_blocks=row["blocks"], blocks_with_resource_usage=row["known"],
        legacy_or_invalid_resource_blocks=row["blocks"] - row["known"],
        blocks_with_gaps=row["gaps"], closed_attempts=row["closed"], unclosed_attempts=row["unclosed"],
        observed_process_cpu_seconds=_op_seconds(row["cpu"]), observed_wall_seconds=_op_seconds(row["wall"]),
        cpu_scope="PROCESS_INTERVALS_INCLUDE_CONCURRENT_PREPARATION_NOT_EXCLUSIVE_ARM_CPU",
        active_unpublished_attempts="NOT_OBSERVED_BY_TERMINAL_RECEIPTS",
        complete_work_unit_cpu_seconds="UNKNOWN", ranking_eligible=False)


def _op_resource_sample(root):
    value = {"monotonic_ns": monotonic_clock.perf_counter_ns()}
    try:
        path = Path("/sys/fs/cgroup/cpu.stat")
        fields = dict(line.split() for line in path.read_text().splitlines())
        stat = path.stat()
        value["cpu"] = {"identity": [stat.st_dev, stat.st_ino], "usage_usec": int(fields["usage_usec"])}
    except (OSError, ValueError, KeyError):
        value["cpu"] = None
    try:
        disk = os.statvfs(root)
        value["disk"] = {"device": root.stat().st_dev,
                         "used_bytes": (disk.f_blocks-disk.f_bfree)*disk.f_frsize}
    except OSError:
        value["disk"] = None
    return value


def _op_resources(previous, sample, session, now):
    result = {"window_start": "UNKNOWN", "window_end": _wire_time(now),
              "observed_cgroup_cpu_seconds": "UNKNOWN", "observed_cgroup_average_cores": "UNKNOWN",
              "research_total_cores": "UNKNOWN", "cpu_scope": "OBSERVED_CGROUP_COUNTER_MEMBERSHIP_UNVERIFIED",
              "cpu_source_path": "/sys/fs/cgroup/cpu.stat", "cpu_membership_verified": False,
              "cpu_source_identity": (sample["cpu"]["identity"] if sample.get("cpu") else "UNKNOWN"),
              "filesystem_device": (sample["disk"]["device"] if sample.get("disk") else "UNKNOWN"),
              "sibling_containers_and_host": "NOT_OBSERVED",
              "filesystem_physical_net_bytes": "UNKNOWN", "disk_added_bytes": "UNKNOWN",
              "disk_reclaimed_bytes": "UNKNOWN", "disk_attribution": "WHOLE_FILESYSTEM_NOT_RESEARCH_ONLY"}
    if previous and previous.get("session") == session:
        elapsed = (sample["monotonic_ns"]-previous["sample"]["monotonic_ns"])/1e9
        if elapsed > 0:
            result.update(window_start=previous["as_of"], wall_seconds=elapsed)
            before, after = previous["sample"].get("cpu"), sample.get("cpu")
            if before and after and before["identity"] == after["identity"] and after["usage_usec"] >= before["usage_usec"]:
                cpu = (after["usage_usec"]-before["usage_usec"])/1e6
                result.update(observed_cgroup_cpu_seconds=cpu, observed_cgroup_average_cores=cpu/elapsed)
            before, after = previous["sample"].get("disk"), sample.get("disk")
            if before and after and before["device"] == after["device"]:
                result["filesystem_physical_net_bytes"] = after["used_bytes"]-before["used_bytes"]
    return result


def write_operational_snapshot(root, *, session, action, now=None,
                               max_bytes=OPERATIONAL_READ_BYTES, max_rows=OPERATIONAL_READ_ROWS):
    """Bounded incremental observation in the existing unsigned resident only.

    The SQLite file can be deleted and rebuilt from the original journal. A
    lagging, torn, missing or corrupt source is UNKNOWN/partial, never an empty
    queue. The cache and projection are not consumed by any business decision.
    The cache can grow with history and is excluded from Mini data backups;
    this local observation does not promise unbounded scale or retention.
    """
    root = Path(root).resolve()
    started_tick = monotonic_clock.perf_counter()
    deadline = started_tick + 0.5
    now = now or datetime.now(timezone.utc)
    snapshot = {"schema": OPERATIONAL_SCHEMA, "as_of": _wire_time(now),
                "window_start": _wire_time(now-timedelta(days=1)), "window_end": _wire_time(now),
                "status": "UNKNOWN", "action": action, "session": session,
                "reader_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "loaded_node_manifest_sha256": os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256", "UNKNOWN"),
                "counts": "UNKNOWN", "source": "UNKNOWN", "resources": "UNKNOWN"}
    snapshot.update(projection_scope="THIS_MINI_UNSIGNED_RESEARCH_JOURNAL_ONLY",
                    other_stages={key: "NOT_OBSERVED" for key in
                                  ("data", "proposal_universe", "middle", "forward", "live", "comparison", "feedback")},
                    expiry="UNKNOWN_SOURCE_NOT_CONNECTED",
                    measurement_budget={"journal_and_manifest_bytes": max_bytes,
                        "journal_rows": max_rows, "sqlite_deadline_ms": 500,
                        "filesystem_waits_are_not_hard_bounded": True})
    cache = root / OPERATIONAL_CACHE
    try:
        if (type(max_bytes) is not int or not S.MAX_STATE <= max_bytes <= OPERATIONAL_READ_BYTES
                or type(max_rows) is not int or not 1 <= max_rows <= OPERATIONAL_READ_ROWS):
            raise ValueError("operational_read_budget")
        with S.snapshot_writes(root, wait=False), S.lock(root / "state/.native-operational.lock", wait=False):
            cache.parent.mkdir(parents=True, exist_ok=True)
            if cache.is_symlink():
                raise ValueError("operational_cache_boundary")
            with _op_cache(cache, snapshot["reader_sha256"], deadline) as db:
                _op_schema(db)
                db.execute("BEGIN")
                _op_set(db, "reader_sha256", snapshot["reader_sha256"])
                prior = _op_meta(db, "measurement")
                if prior and _op_time(prior["as_of"]) > now.timestamp():
                    raise ValueError("operational_clock_reversed")
                source = _op_advance(db, root, now, max_bytes, max_rows, deadline)
                sample = _op_resource_sample(root)
                snapshot.update(source=source, counts=_op_counts(db, now), performance=_op_performance(db, now),
                                resources=_op_resources(prior, sample, session, now),
                                status="OBSERVED" if source["caught_up"] and not source["issue"] else "PARTIAL_SOURCE_UNKNOWN")
                clock_unknown = (snapshot["counts"]["clock_issue_window_candidates"]
                                 or snapshot["counts"]["clock_issue_recently_observed_unlocated_experiments"])
                snapshot["count_coverage"] = {
                    "current_queue_complete_to_frozen_source": source["caught_up"] and not source["issue"],
                    "rolling_window": ("TIMED_ROWS_ONLY_CLOCK_UNKNOWN_EXCLUDED"
                        if clock_unknown else "TIMED_ROWS_ONLY"),
                    "event_time_order": ("UNKNOWN" if clock_unknown
                        else "NO_OBSERVED_ORDER_CONFLICT_IN_LOCATED_WINDOW_ROWS"),
                    "unlocated_clock_history": ("EXCLUDED_EVENT_TIMES_UNKNOWN_NOT_PROVEN_OUTSIDE_WINDOW"
                        if snapshot["counts"]["clock_issue_unlocated_experiments"] else "NONE_OBSERVED"),
                    "observation_age_is_not_event_time": True,
                    "fine_evidence": "VERIFIED_LIFECYCLE_ONLY_RESULT_PAYLOAD_NOT_REVALIDATED",
                    "partial_counts_are_observed_prefix_not_full_queue": not source["scan_caught_up"] and not source["quarantined_rows"],
                    "partial_counts_are_verified_subset_not_full_queue": not source["caught_up"],
                    "evidence": "FIRST_INDEXING_VERIFIED_LIFECYCLE_AND_COARSE_RESULT_MANIFEST_NOT_REEXECUTION",
                    "revalidation": "NO_FULL_PREFIX_OR_PREVIOUS_RESULT_RESCAN",
                    "source_assumptions": "APPEND_ONLY_JOURNAL_AND_FROZEN_RESULT_ARTIFACTS",
                    "clock_basis": "FIRST_OBSERVATION_IN_REBUILDABLE_INDEX_NOT_HISTORICAL_INGESTION",
                    "clock_correction": "NO_MATURATION_WITHIN_INDEX;REBUILD_IS_NOT_SOURCE_CLOCK_REPAIR"}
                _op_set(db, "measurement", dict(session=session, as_of=_wire_time(now), sample=sample))
                db.commit()
            try:
                supply = S.load(root / "state/native_generated_supply.json", {})
                snapshot["supply"] = {key: supply.get(key, "UNKNOWN") for key in
                                      ("scope", "stop", "fine_handoff_complete")}
                terminal = supply.get("terminal")
                snapshot["supply"]["terminal"] = ({key: terminal.get(key, "UNKNOWN") for key in
                    ("state", "space_sha256", "ranges", "completion_policy", "unscanned_coordinates")}
                    if type(terminal) is dict else "UNKNOWN")
                snapshot["supply"]["source_sha256"] = S.digest(supply)
            except (OSError, ValueError, TypeError, AttributeError):
                snapshot["supply"] = "UNKNOWN"
            snapshot["observer_elapsed_ms_before_publish"] = (monotonic_clock.perf_counter()-started_tick)*1000
            S.atomic(root / OPERATIONAL_SNAPSHOT, snapshot)
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError) as error:
        snapshot.update(status="UNKNOWN", issue=type(error).__name__ + ":" + str(error)[:160])
        snapshot["observer_elapsed_ms_before_publish"] = (monotonic_clock.perf_counter()-started_tick)*1000
        try:
            with S.snapshot_writes(root, wait=False):
                S.atomic(root / OPERATIONAL_SNAPSHOT, snapshot)
        except (OSError, ValueError):
            pass  # A stale on-disk as_of remains visible when even observation cannot write.
    return snapshot


def queue_wait_source(root):
    """Pin the original queue inputs before and after its wait, not a heartbeat."""
    root = Path(root)
    state = S.state_locked(root)
    inputs = {key: state.get(key) for key in
              ("supply", "native_test", "nr_evaluation", "input_version_current", "input_update")}
    for relative in ("records/qfthin_research.jsonl", "config/node_research.json", "state/research_control.json"):
        path = root / relative
        if path.exists():
            if path.is_symlink() or not path.is_file():raise ValueError("queue_source_boundary")
            stat = path.stat()
            inputs[relative] = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
        else:
            inputs[relative] = None
    return S.digest(inputs)


def queue_wait_class(root, action):
    """Classify this original loop's completed sweep, never a feedback-only WAIT."""
    state = S.state_locked(root)
    registered = state.get("nr_evaluation", {})
    native = state.get("native_test", {})
    if (registered.get("state") != "NO_READY_EVALUATION"
            or registered.get("bounded_observations") != []
            or native.get("fresh_waits") or native.get("feedback_followup_wait")):
        return "UNKNOWN"
    if action == "WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED":
        return "EMPTY_QUEUE"
    if action in {"WAIT_NEXT_PREREGISTERED_CLOSED_UTC_DAY", "WAIT_INPUT_RECOVERY",
                  "WAIT_NATIVE_HISTORY_RUNNING"}:
        return "VALID_WAIT"
    if action in {"WAIT_PAUSE", "WAIT_RESULT_CAPACITY_POLICY", "WAIT_RESULT_DELIVERY_POLICY",
                  "WAIT_NATIVE_REPAIR", "WAIT_RECOVERY"}:
        return "BLOCKED"
    return "UNKNOWN"


def _archive_queue_days(root, queue_id, days):
    """One final day row in the existing journal, never one row per poll."""
    if not days:
        return True
    journal = Path(root) / "records/qfthin_research.jsonl"
    if journal.is_symlink() or not journal.is_file():
        return False  # Do not create a research journal or fabricate a zero trial count.
    for day, bucket in days.items():
        body = {"classification": "NATIVE_QUEUE_WAIT_DAY", "business_date": day,
                "queue_id": queue_id, "bucket": bucket}
        body["record_id"] = S.digest(body)
        S.append_once(journal, body, "record_id", body["record_id"])
    return True


def record_queue_wait(root, *, session, action, classification, started_at, ended_at,
                      elapsed_ms, queue_source=None):
    """Accumulate actual closed waits in the original state; no per-poll journal.

    The loop owns its original exclusive slot. Unmeasured execution/checking,
    crash tails and restart gaps are never extended from a last WAIT snapshot.
    Live state retains three closing days. Retired final day totals go once to
    the existing research journal; sealed reports preserve their original cutoff.
    """
    root = Path(root)
    start, end = _utc(started_at), _utc(ended_at)
    wall_ms = int((end - start).total_seconds() * 1000)
    if (classification not in QUEUE_CLASSES or type(session) is not str or len(session) != 32
            or type(elapsed_ms) is not int or elapsed_ms < 0 or wall_ms <= 0
            or abs(wall_ms - elapsed_ms) > 1000):
        return False
    identity = S.digest({"session": session, "action": action, "classification": classification,
                         "started_at": started_at, "ended_at": ended_at, "elapsed_ms": elapsed_ms})
    stat = root.stat()
    queue_id = S.digest({"root": str(root.resolve()), "device": stat.st_dev, "inode": stat.st_ino})
    try:
        with S.snapshot_writes(root, wait=False), S.lock(root / "state/.core-write.lock", wait=False):
            if queue_source is None or queue_wait_source(root) != queue_source or elapsed_ms > 31_000:
                classification = "UNKNOWN"
            state = S.state_locked(root)
            measured = state.get("research_queue_wait_v1", {})
            if type(measured) is not dict:
                return False
            if measured.get("queue_id") != queue_id:
                if not _archive_queue_days(root, measured.get("queue_id"), measured.get("days", {})):
                    return False
                measured = {"scope": QUEUE_SCOPE, "queue_id": queue_id, "days": {}}
            previous = measured.get("last_closed")
            if previous:
                if previous["identity"] == identity:
                    return False
                if start < _utc(previous["ended_at"]):
                    return False  # Overlap/replay/clock reversal does not add hours.
            left = start
            while left < end:
                day, window_start, window_end = closed_window(left + timedelta(days=1))
                right = min(end, window_end)
                duration = int((right - left).total_seconds() * 1000)
                bucket = measured["days"].setdefault(day, {
                    "window_start": _wire_time(window_start), "window_end": _wire_time(window_end),
                    "duration_ms": {key: 0 for key in QUEUE_CLASSES}, "interval_count": 0,
                    "first_started_at": _wire_time(left), "last_ended_at": _wire_time(right),
                    "instance_ids": [], "chain_sha256": ""})
                if session not in bucket["instance_ids"]:
                    if len(bucket["instance_ids"]) == 64:
                        return False  # Keep the unrecorded remainder UNKNOWN.
                    bucket["instance_ids"].append(session)
                bucket["duration_ms"][classification] += duration
                bucket["interval_count"] += 1
                bucket["last_ended_at"] = _wire_time(right)
                bucket["chain_sha256"] = S.digest([bucket["chain_sha256"], identity,
                                                   _wire_time(left), _wire_time(right), duration])
                left = right
            measured["last_closed"] = {"identity": identity, "ended_at": ended_at}
            retired = {day: measured["days"][day] for day in sorted(measured["days"])[:-3]}
            if not _archive_queue_days(root, queue_id, retired):
                return False
            measured["days"] = {day: measured["days"][day] for day in sorted(measured["days"])[-3:]}
            state["research_queue_wait_v1"] = measured
            S.save_state(root, state)
    except S.LockBusy:
        return False  # Unrecorded interval stays in the report's UNKNOWN complement.
    return True


def _unknown_queue_wait():
    return {"scope": QUEUE_SCOPE, "status": "UNKNOWN", "queue_id": "UNKNOWN",
              "empty_queue_ms": "UNKNOWN", "valid_wait_ms": "UNKNOWN", "blocked_ms": "UNKNOWN",
              "observed_ms": 0, "unknown_ms": DAY_MS, "window_complete": False,
              "interval_count": 0, "instance_ids": [], "source_sha256": "UNKNOWN"}


def _queue_wait_bucket(root, end):
    measured = S.state_locked(root).get("research_queue_wait_v1", {})
    day = end.astimezone(JST).date().isoformat()
    bucket = measured.get("days", {}).get(day)
    if bucket is not None:
        if measured.get("scope") != QUEUE_SCOPE:raise ValueError("daily_queue_wait_scope")
        return measured["queue_id"], bucket
    journal = Path(root) / "records/qfthin_research.jsonl"
    archived = {}
    if journal.is_file() and not journal.is_symlink():
        for row in S.journal_rows(journal):
            if row.get("classification") != "NATIVE_QUEUE_WAIT_DAY" or row.get("business_date") != day:
                continue
            original = {key: value for key, value in row.items() if key != "record_id"}
            if S.digest(original) != row["record_id"]:raise ValueError("daily_queue_archive_identity")
            archived[row["record_id"]] = row
    if len(archived) > 1:raise ValueError("daily_queue_multiple_scopes")
    if archived:
        row = next(iter(archived.values()))
        return row["queue_id"], row["bucket"]
    return None, None


def _queue_wait_scope(root, start, end):
    queue_id, bucket = _queue_wait_bucket(root, end)
    result = _unknown_queue_wait()
    if bucket is None:
        return result
    if (bucket["window_start"] != _wire_time(start)
            or bucket["window_end"] != _wire_time(end)):
        raise ValueError("daily_queue_wait_scope")
    durations = bucket["duration_ms"]
    if (set(durations) != set(QUEUE_CLASSES) or any(type(v) is not int or v < 0 for v in durations.values())
            or sum(durations.values()) > DAY_MS):
        raise ValueError("daily_queue_wait_duration")
    instances = bucket["instance_ids"]
    if (type(instances) is not list or not 1 <= len(instances) <= 64
            or any(type(item) is not str or not re.fullmatch(r"[0-9a-f]{32}", item) for item in instances)
            or len(set(instances)) != len(instances)
            or type(bucket["interval_count"]) is not int or bucket["interval_count"] <= 0
            or type(queue_id) is not str or not re.fullmatch(r"[0-9a-f]{64}", queue_id)):
        raise ValueError("daily_queue_wait_identity")
    classified = sum(durations[key] for key in QUEUE_CLASSES if key != "UNKNOWN")
    result.update(status="OBSERVED_LOWER_BOUND", queue_id=queue_id,
                  empty_queue_ms=durations["EMPTY_QUEUE"], valid_wait_ms=durations["VALID_WAIT"],
                  blocked_ms=durations["BLOCKED"], observed_ms=sum(durations.values()),
                  unknown_ms=DAY_MS-classified, window_complete=classified == DAY_MS,
                  interval_count=bucket["interval_count"], instance_ids=bucket["instance_ids"],
                  source_sha256=S.digest(bucket))
    return result


def queue_wait_scope(root, start, end):
    """A damaged optional measurement never suppresses the original research report."""
    try:
        return _queue_wait_scope(root, start, end)
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return _unknown_queue_wait()


def _utc(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError("daily_summary_utc")
    return parsed


def closed_window(now):
    """Use the same 07:00 JST business window as the v2 intake."""
    day = (now.astimezone(JST) - timedelta(hours=7)).date()
    end = datetime.combine(day, time(7), JST).astimezone(timezone.utc)
    return day.isoformat(), end - timedelta(days=1), end


def _wire_time(value):
    return value.isoformat().replace("+00:00", "Z")


def registered_scope(root, start, end):
    """Only completed, hash-bound registered evaluations with a known decision time."""
    from producer import freqai_research as research

    journal = root / "records/qfthin_research.jsonl"
    if journal.is_symlink() or not journal.is_file():
        raise ValueError("daily_summary_journal_missing")
    def snapshot_identity(stat):
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    original = journal.stat()
    if not original.st_size:
        raise ValueError("daily_summary_journal_empty")
    candidates = {}
    untimed = 0
    for row in S.journal_rows(journal):
        item = row.get("result", {})
        if (type(item) is not dict or item.get("kind") != research.OFFLINE_BATCH_KIND
                or item.get("state") != "DECIDED"):
            continue
        value = item.get("decided_at")
        if value is None:
            untimed += 1
            continue
        if start <= _utc(value) < end:
            name = row["experiment_id"]
            if name in candidates:
                raise ValueError("daily_summary_duplicate_decision")
            candidates[name] = row["record_id"]

    counted, approved, rejected, total_bytes = [], 0, 0, 0
    names = sorted(candidates)
    for index in range(0, len(names), 8):
        group = names[index:index + 8]
        records, _ = research._offline_records(root, set(group))
        for name in group:
            item = records[name]
            decision, result = item["latest"], item["result"]
            if (decision["record_id"] != candidates[name] or result is None
                    or _utc(result["result"]["completed_at"]) > _utc(decision["result"]["decided_at"])):
                raise ValueError("daily_summary_decision_source")
            action = decision["result"]["decision"]["action"]
            approved += int(action == "KEEP")
            rejected += int(action == "REJECT")
            total_bytes += len(S.canonical(result["result"]["output"]))
            counted.append([name, result["record_id"], decision["record_id"]])

    with journal.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if snapshot_identity(journal.stat()) != snapshot_identity(original):
        raise ValueError("daily_summary_journal_changed")
    return (
        {"research_count": len(counted), "keep_count": approved, "reject_count": rejected,
         "effective_bytes": total_bytes, "first_blocker": SCOPE,
         "next_step": "VERIFY_OTHER_DAILY_RESEARCH_SOURCES"},
        {"journal_sha256": digest, "journal_bytes": original.st_size,
         "result_and_decision_ids": counted, "untimed_decision_rows": untimed},
    )


def _signed_transport(report, now, signer):
    envelope = {"schema_version": 2, "producer_id": ACTOR, "report": report,
                "body_sha256": S.digest(report), "sent_at": _wire_time(now),
                "nonce": os.urandom(16).hex()}
    envelope["signature"] = signer.sign(S.canonical(envelope)).hex()
    return envelope


def _prior_coverage(path, day):
    suffix = ".request.json"
    previous = max((prior.name.removesuffix(suffix) for prior in
                    path.parent.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" + suffix)
                    if prior.name < path.name and prior.is_file() and not prior.is_symlink()), default=None)
    if previous is None:
        return {}
    first_missing = date.fromisoformat(previous) + timedelta(days=1)
    current = date.fromisoformat(day)
    proof = {}
    if first_missing < current:
        proof["unobserved_request_days"] = {"from": first_missing.isoformat(),
                                            "through": (current - timedelta(days=1)).isoformat()}
    if not (path.parent / (previous + ".receipt.json")).is_file():
        proof["previous_receipt_unobserved"] = previous
    return proof


def _freeze(root, path, *, day, start, end, now, signer):
    with S.lock(root / "state/.core-write.lock", wait=False):
        if path.exists():
            return S.load(path)
        summary, proof = registered_scope(root, start, end)
        summary["queue_wait"] = queue_wait_scope(root, start, end)
        proof["queue_wait_source"] = (None if summary["queue_wait"]["status"] == "UNKNOWN" else
            _queue_wait_bucket(root, end)[1])
        report = {"business_date": day, "window_start": _wire_time(start),
                  "window_end": _wire_time(end), "event_at": _wire_time(now),
                  "revision": 1, "previous_report_sha256": "", "summary": summary}
        proof.update(_prior_coverage(path, day))
        formatted = {"envelope": _signed_transport(report, now, signer), "scope_proof": proof}
        raw = S.canonical(formatted) + b"\n"
        if len(raw) > S.MAX_STATE:
            raise ValueError("daily_summary_scope_bound")
        S.exclusive(path, raw)
        return formatted


def _receipt(envelope, response):
    report = envelope["report"]
    expected = {"receipt_id": "daily-v2-" + S.digest({"schema_version": 2, "producer_id": ACTOR,
                                                     "report": report}),
                "schema_version": 2, "status": "VERIFIED",
                "business_date": report["business_date"], "revision": report["revision"],
                "body_sha256": envelope["body_sha256"]}
    if (type(response.get("revision")) is not int
            or any(response.get(key) != value for key, value in expected.items())):
        raise ValueError("daily_summary_receipt_identity")
    if (type(response.get("duplicate")) is not bool
            or _utc(response["first_received_at"]) > _utc(response["received_at"])):
        raise ValueError("daily_summary_receipt_clock")
    return response


def _attempt_state(path, wire):
    attempt = S.load(path, {})
    count = attempt.get("count", 0)
    if (type(count) is not int or not 0 <= count <= MAX_SENDS
            or (attempt and attempt.get("request_sha256") != S.digest(wire))):
        raise ValueError("daily_summary_attempt_changed")
    return attempt


def _replacement_transport(path, original, original_wire, now, signer):
    original_sha256 = S.digest(original_wire)
    if not path.exists():
        saved = {"original_request_sha256": original_sha256,
                 "envelope": _signed_transport(original["report"], now, signer)}
        S.exclusive(path, S.canonical(saved) + b"\n")
    saved = S.load(path)
    envelope = saved["envelope"]
    if (saved["original_request_sha256"] != original_sha256
            or envelope["nonce"] == original["nonce"]
            or {k: v for k, v in envelope.items() if k not in TRANSPORT_FIELDS}
               != {k: v for k, v in original.items() if k not in TRANSPORT_FIELDS}):
        raise ValueError("daily_summary_replacement_changed")
    return envelope


def _send(day, envelope, wire, attempt, path, receipt, post, now):
    from refresh_hub_status import _content_encoding, _native_json

    number = attempt.get("count", 0)
    rejection = attempt.get("rejection", {})
    if rejection.get("detail") == TRANSPORT_EXPIRED:
        return {"state": "DAILY_SUMMARY_TRANSPORT_EXPIRED", "business_date": day}
    if number == MAX_SENDS or (number == len(RETRY_SECONDS) and rejection):
        state = "DAILY_SUMMARY_REJECTED" if rejection else "DAILY_SUMMARY_RECEIPT_UNKNOWN"
        return {"state": state, "business_date": day}
    if now.timestamp() < attempt.get("next_attempt_epoch", 0):
        return {"state": "DAILY_SUMMARY_WAIT_RETRY", "business_date": day}
    next_attempt = {"count": number + 1, "request_sha256": S.digest(wire)}
    if number < len(RETRY_SECONDS):
        next_attempt["next_attempt_epoch"] = int(now.timestamp()) + RETRY_SECONDS[number]
    S.atomic(path, next_attempt)
    try:
        response = _native_json(post(PATH, wire))
    except HTTPError as error:
        if error.code != 422:
            raise
        with error:
            encoding = _content_encoding(error)
            raw = error.read(4097)
        if encoding != "identity" or len(raw) > 4096:
            raise ValueError("daily_summary_rejection_boundary") from error
        answer = _native_json(raw)
        if set(answer) != {"detail"} or type(answer["detail"]) is not str:
            raise ValueError("daily_summary_rejection_shape") from error
        detail = answer["detail"]
        next_attempt["rejection"] = {"detail": detail, "http_status": 422,
                                     "body_sha256": S.digest(raw), "observed_at": _wire_time(now)}
        S.atomic(path, next_attempt)
        state = ("DAILY_SUMMARY_TRANSPORT_EXPIRED" if detail == TRANSPORT_EXPIRED
                 else "DAILY_SUMMARY_REJECTED")
        return {"state": state, "business_date": day}
    result = _receipt(envelope, response)
    S.exclusive(receipt, S.canonical(result) + b"\n")
    return {"state": "DAILY_SUMMARY_VERIFIED", "business_date": day, "receipt_id": result["receipt_id"]}


def publish_closed_day(root, *, signer, post, now=None):
    """Retry exact bytes first. A typed expiry permits one new transport of the same report."""
    root = Path(root)
    now = _utc(_wire_time(now or datetime.now(timezone.utc)))
    day, start, end = closed_window(now)
    directory = root / "outbox/daily_summary_v2"
    path = directory / (day + ".request.json")
    receipt = directory / (day + ".receipt.json")
    attempts = directory / (day + ".attempt.json")

    if path.exists():
        original = S.load(path)
    else:
        if not (root / "records/qfthin_research.jsonl").is_file():
            return {"state": "DAILY_SUMMARY_WAIT_JOURNAL"}
        try:
            original = _freeze(root, path, day=day, start=start, end=end, now=now, signer=signer)
        except S.LockBusy:
            raise
        except Exception as error:
            return {"state": "DAILY_SUMMARY_NOT_SENT", "business_date": day,
                    "reason": type(error).__name__}
    envelope = original["envelope"]
    report = envelope["report"]
    if (envelope["producer_id"] != ACTOR or report["business_date"] != day
            or envelope["body_sha256"] != S.digest(report)):
        raise ValueError("daily_summary_original_changed")
    if receipt.exists():
        return {"state": "DAILY_SUMMARY_VERIFIED", "business_date": day,
                "receipt_id": _receipt(envelope, S.load(receipt))["receipt_id"]}

    wire = S.canonical(envelope)
    attempt = _attempt_state(attempts, wire)
    if attempt.get("rejection", {}).get("detail") == TRANSPORT_EXPIRED:
        envelope = _replacement_transport(directory / (day + ".replacement.json"),
                                          envelope, wire, now, signer)
        wire = S.canonical(envelope)
        attempts = directory / (day + ".replacement.attempt.json")
        attempt = _attempt_state(attempts, wire)
    return _send(day, envelope, wire, attempt, attempts, receipt, post, now)

