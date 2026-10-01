#!/usr/bin/env python3
"""Track fee-sensitivity research canaries without polluting EQ.

Failed fee-sensitivity attempts are useful engineering evidence, but they are
not execution-quality proof.  This watcher keeps retry/cooldown and visibility
state in one small JSON artifact consumed by observer/factory/report organs.
"""
# LEDGER_READER_MODE: bounded_tail

import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
STATE = LEDGERS / "fee_sensitivity_research_state.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
SOURCE = "fee_sensitivity_research_watcher_v3"
sys.path.insert(0, str(ROOT / "10_scripts"))
from jsonl_safe_reader import read_jsonl_tail


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def parse_ts(value):
    try:
        return datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except Exception:
        return None


def append_jsonl(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return default if default is not None else {}


def iter_jsonl_tail(path, max_bytes=16 * 1024 * 1024):
    if not path.exists():
        return
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open("rb") as handle:
        handle.seek(start)
        if start:
            handle.readline()
        for raw in handle.read().splitlines():
            try:
                yield json.loads(raw)
            except Exception:
                continue


def classify_text(text, rc=None):
    blob = str(text or "").lower()
    if "untrusted" in blob and ("mount" in blob or "装入点" in blob):
        return "worker_path_junction_untrusted_mount"
    if "winerror 448" in blob or "不受信任的装入点" in blob:
        return "worker_path_junction_untrusted_mount"
    if (
        "exchangeinfo" in blob
        or "fetch_markets" in blob
        or "load_markets" in blob
        or "could not load markets" in blob
        or "exchangenotavailable" in blob
    ):
        if "testnet.binancefuture.com" in blob:
            return "exchange_testnet_market_metadata_unreachable"
        return "exchange_market_metadata_unreachable"
    hard_timeout_markers = (
        "process_timeout",
        "subprocess.timeout",
        "subprocess timed out",
        "timeout expired",
        "timed out after",
        "command timed out",
        "read timed out",
        "connection timed out",
        "request timed out",
        "operation timed out",
    )
    benign_timeout_markers = (
        "unfilledtimeout",
        "entry/exit timeouts",
        "entry timeouts",
        "exit timeouts",
        "timeout_count",
        "exit_timeout_count",
        "entry_timeout_count",
    )
    if rc == 124:
        return "process_timeout"
    if any(marker in blob for marker in hard_timeout_markers):
        if not any(marker in blob for marker in benign_timeout_markers):
            return "process_timeout"
    if "jwt_secret_key" in blob or "ws_token" in blob:
        return "config_schema_error"
    if "configuration" in blob or "operationalexception" in blob:
        return "config_error"
    if "no_backtest_export_file_found" in blob:
        return "export_missing"
    return ""
def classify_attempt(doc):
    samples = [row for row in doc.get("samples") or [] if isinstance(row, dict)]
    counts = {}
    sample_status = []
    any_structured = False
    for sample in samples:
        structured = sample.get("structured_backtest_result") or {}
        any_structured = any_structured or bool(structured)
        returncode = sample.get("returncode")
        classified = classify_text(
            "\n".join(
                str(sample.get(key) or "")
                for key in ("stdout_tail", "stderr_tail", "parse_error")
            ),
            returncode,
        )
        field_completeness = sample.get("field_completeness") or {}
        fields_complete = (
            all(field_completeness.values())
            if isinstance(field_completeness, dict) and field_completeness
            else bool(structured)
        )
        complete_export = bool(
            structured
            and sample.get("export_ok") is True
            and returncode == 0
            and fields_complete
        )
        raw_reason = sample.get("failure_reason") or ""
        reason = classified or raw_reason or "unknown"
        effective_status_ok = bool(sample.get("status_ok"))
        baseline_drift_warning = False
        if effective_status_ok:
            reason = ""
        elif complete_export and raw_reason == "process_timeout" and not sample.get("backtest_command_timeout"):
            if sample.get("baseline_trade_count_match") is False:
                reason = ""
                effective_status_ok = True
                baseline_drift_warning = True
            else:
                reason = ""
                effective_status_ok = True
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
        sample_status.append({
            "sample_id": sample.get("sample_id") or sample.get("label"),
            "fee": sample.get("fee"),
            "status_ok": effective_status_ok,
            "returncode": returncode,
            "failure_reason": reason,
            "raw_failure_reason": raw_reason,
            "export_ok": sample.get("export_ok"),
            "baseline_trade_count_match": sample.get("baseline_trade_count_match"),
            "baseline_trade_count_drift_warning": baseline_drift_warning,
            "has_structured": bool(structured),
        })
    if sample_status and not counts and all(row.get("status_ok") for row in sample_status):
        result_status = "success"
    elif any_structured:
        result_status = "partial"
    else:
        result_status = "failed"
    failure_class = ""
    if counts:
        failure_class = sorted(
            counts.items(), key=lambda item: (item[1], item[0]), reverse=True
        )[0][0]
    retryable = failure_class.startswith("exchange_") or failure_class in {
        "process_timeout",
        "returncode_nonzero",
    }
    retry_after_seconds = 6 * 3600 if retryable else 0
    if failure_class == "worker_path_junction_untrusted_mount":
        retry_after_seconds = 24 * 3600
    return {
        "task_id": doc.get("task_id"),
        "node_id": doc.get("node_id"),
        "timestamp": doc.get("created_at") or doc.get("timestamp"),
        "result_status": result_status,
        "failure_class": failure_class,
        "failure_counts": counts,
        "retryable": retryable,
        "retry_after_seconds": retry_after_seconds,
        "sample_count": len(samples),
        "samples": sample_status,
        "false_process_timeout_guard": True,
        "baseline_trade_count_drift_count": sum(
            1 for row in sample_status if row.get("baseline_trade_count_drift_warning")
        ),
        "best_sample": doc.get("best_sample") or {},
        "strategy_artifact_id": doc.get("strategy_artifact_id"),
        "baseline_lineage_id": doc.get("baseline_lineage_id"),
        "research_only": bool(doc.get("research_only")),
        "live_forbidden": bool(doc.get("live_forbidden")),
    }


def load_attempts():
    attempts = {}
    audit = read_jsonl_tail(EVIDENCE_INDEX, limit=None, max_bytes=24 * 1024 * 1024)
    load_attempts.reader_audit = {
        "errors": audit.get("errors", []),
        "quarantined": audit.get("quarantined", []),
    }
    for rec in audit.get("records", []):
        filename = str(rec.get("filename") or rec.get("stored_as") or "")
        evidence_type = str(rec.get("evidence_type") or "")
        if evidence_type != "freqtrade_fee_sensitivity" and "freqtrade_fee_sensitivity" not in filename:
            continue
        stored = rec.get("stored_as") or filename
        path = INBOX / stored
        if not path.exists():
            continue
        doc = read_json(path, {})
        if not isinstance(doc, dict):
            continue
        task_id = doc.get("task_id") or rec.get("task_id")
        if not task_id:
            continue
        attempt = classify_attempt(doc)
        attempt["evidence_ref"] = f"03_evidence/inbox/{stored}"
        attempt["evidence_index_timestamp"] = rec.get("timestamp")
        attempt["content_sha256"] = rec.get("content_sha256")
        previous = attempts.get(task_id)
        ts = str(attempt.get("timestamp") or attempt.get("evidence_index_timestamp") or "")
        if not previous or ts >= str(previous.get("timestamp") or previous.get("evidence_index_timestamp") or ""):
            attempts[task_id] = attempt
    return sorted(
        attempts.values(),
        key=lambda row: str(row.get("timestamp") or row.get("evidence_index_timestamp") or ""),
    )


def main():
    previous = read_json(STATE, {})
    attempts = load_attempts()
    latest = attempts[-1] if attempts else {}
    next_retry_after = ""
    natural_retry_blocked = False
    if latest and latest.get("retry_after_seconds"):
        ts = parse_ts(latest.get("timestamp") or latest.get("evidence_index_timestamp"))
        if ts:
            next_retry = ts + timedelta(seconds=int(latest["retry_after_seconds"]))
            next_retry_after = next_retry.isoformat()
            natural_retry_blocked = datetime.now(timezone.utc) < next_retry
        else:
            natural_retry_blocked = True
    payload = {
        "event": "fee_sensitivity_research_state",
        "updated_at": now_iso(),
        "source": SOURCE,
        "attempt_count": len(attempts),
        "latest_attempt": latest,
        "recent_attempts": attempts[-8:],
        "natural_retry_blocked": natural_retry_blocked,
        "next_retry_after": next_retry_after,
        "eq_pollution_guard": "failed_or_partial_fee_sensitivity_attempts stay in research_state/failure_patterns until structured samples exist",
        "reader_audit": getattr(load_attempts, "reader_audit", {"errors": [], "quarantined": []}),
        "hard_gates_unchanged": True,
    }
    signature = hashlib.sha256(
        json.dumps({
            "latest": latest,
            "natural_retry_blocked": natural_retry_blocked,
            "watcher_schema_version": "v1123_29",
        }, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    payload["signature"] = signature
    write_json(STATE, payload)
    write_json(REPORTS / "fee_sensitivity_research_latest.json", payload)
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "timestamp": payload["updated_at"],
        "source": SOURCE,
        "action": "fee_sensitivity_research_watcher_refresh",
        "status": "completed",
        "attempt_count": len(attempts),
        "latest_task_id": latest.get("task_id"),
        "latest_failure_class": latest.get("failure_class"),
        "natural_retry_blocked": natural_retry_blocked,
        "state_path": str(STATE),
    })
    failure_pattern_worthy = bool(
        latest.get("failure_class")
        and latest.get("result_status") in {"failed", "partial"}
    )
    if (
        failure_pattern_worthy
        and signature != previous.get("signature")
    ):
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern_observed",
            "timestamp": payload["updated_at"],
            "source": SOURCE,
            "pattern_name": "fee_sensitivity_research_blocker",
            "severity": "medium",
            "status": "active" if natural_retry_blocked else "observed",
            "task_id": latest.get("task_id"),
            "failure_class": latest.get("failure_class"),
            "failure_counts": latest.get("failure_counts"),
            "immunity_rule": "observer must not repeat natural fee-sensitivity tasks while the latest blocker is inside cooldown",
            "result_status": latest.get("result_status"),
            "partial_failures_are_formalized": True,
            "next_retry_after": next_retry_after,
            "evidence_ref": latest.get("evidence_ref"),
        })
    print(json.dumps({
        "ok": True,
        "state_path": str(STATE),
        "latest_task_id": latest.get("task_id"),
        "latest_failure_class": latest.get("failure_class"),
        "natural_retry_blocked": natural_retry_blocked,
        "next_retry_after": next_retry_after,
    }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
