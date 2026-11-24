"""Publish the already-durable Mini daily research scope over its existing signed route."""
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import os
from pathlib import Path
import re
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
