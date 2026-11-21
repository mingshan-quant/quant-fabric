"""Publish the already-durable Mini daily research scope over its existing signed route."""
from datetime import datetime, time, timedelta, timezone
import hashlib
import os
from pathlib import Path

import supply_core as S


PATH = "/api/research/daily_summary"
SCOPE = "NATIVE_REGISTERED_DECISIONS_FULL_COUNT_UNKNOWN"
ACTOR = "research-01"
JST = timezone(timedelta(hours=9))
RETRY_SECONDS = (60, 120, 240)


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


def _freeze(root, path, *, day, start, end, now, signer):
    with S.lock(root / "state/.core-write.lock", wait=False):
        if path.exists():
            return S.load(path)
        summary, proof = registered_scope(root, start, end)
        report = {"business_date": day, "window_start": _wire_time(start),
                  "window_end": _wire_time(end), "event_at": _wire_time(now),
                  "revision": 1, "previous_report_sha256": "", "summary": summary}
        envelope = {"schema_version": 2, "producer_id": ACTOR, "report": report,
                    "body_sha256": S.digest(report), "sent_at": _wire_time(now),
                    "nonce": os.urandom(16).hex()}
        envelope["signature"] = signer.sign(S.canonical(envelope)).hex()
        formatted = {"envelope": envelope, "scope_proof": proof}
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


def publish_closed_day(root, *, signer, post, now=None):
    """Retain exact requests across lost replies. The receiver deduplicates by nonce."""
    from refresh_hub_status import _native_json

    root = Path(root)
    now = _utc(_wire_time(now or datetime.now(timezone.utc)))
    day, start, end = closed_window(now)
    directory = root / "outbox/daily_summary_v2"
    path = directory / (day + ".request.json")
    receipt = directory / (day + ".receipt.json")
    attempts = directory / (day + ".attempt.json")

    if not path.exists() and not (root / "records/qfthin_research.jsonl").is_file():
        return {"state": "DAILY_SUMMARY_WAIT_JOURNAL"}
    original = S.load(path) if path.exists() else _freeze(root, path, day=day, start=start,
                                                          end=end, now=now, signer=signer)
    envelope = original["envelope"]
    report = envelope["report"]
    if (envelope["producer_id"] != ACTOR or report["business_date"] != day
            or envelope["body_sha256"] != S.digest(report)):
        raise ValueError("daily_summary_original_changed")
    if receipt.exists():
        return {"state": "DAILY_SUMMARY_VERIFIED", "business_date": day,
                "receipt_id": _receipt(envelope, S.load(receipt))["receipt_id"]}

    attempt = S.load(attempts, {})
    number = attempt.get("count", 0)
    wire = S.canonical(envelope)
    wire_hash = S.digest(wire)
    if (type(number) is not int or not 0 <= number <= len(RETRY_SECONDS)
            or (attempt and attempt.get("request_sha256") != wire_hash)):
        raise ValueError("daily_summary_attempt_changed")
    if number >= len(RETRY_SECONDS):
        return {"state": "DAILY_SUMMARY_RECEIPT_UNKNOWN", "business_date": day}
    if now.timestamp() < attempt.get("next_attempt_epoch", 0):
        return {"state": "DAILY_SUMMARY_WAIT_RETRY", "business_date": day}
    S.atomic(attempts, {"count": number + 1, "request_sha256": wire_hash,
                        "next_attempt_epoch": int(now.timestamp()) + RETRY_SECONDS[number]})
    result = _receipt(envelope, _native_json(post(PATH, wire)))
    S.exclusive(receipt, S.canonical(result) + b"\n")
    return {"state": "DAILY_SUMMARY_VERIFIED", "business_date": day, "receipt_id": result["receipt_id"]}
