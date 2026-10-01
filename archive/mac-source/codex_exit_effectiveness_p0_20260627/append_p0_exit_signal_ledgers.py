#!/usr/bin/env python3
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORT = ROOT / "04_reports/P0-EXIT-SIGNAL-PARAMETER-EFFECTIVENESS-20260627.md"
MANIFEST = (
    ROOT
    / "04_reports/P0-EXIT-SIGNAL-PARAMETER-EFFECTIVENESS-MANIFEST-20260627.json"
)
EVIDENCE = (
    ROOT
    / "03_evidence/inbox/20260627T154500Z_cloud-hub-01_p0_exit_signal_parameter_effectiveness_v112318.md"
)
PATCH_ID = "p0_exit_signal_parameter_effectiveness_v1123_18"


def now():
    return datetime.now(timezone.utc).isoformat()


def append_once(path, record, identity_key, identity_value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if identity_value not in line:
                    continue
                try:
                    existing = json.loads(line)
                except Exception:
                    continue
                if existing.get(identity_key) == identity_value:
                    return False
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True)
    json.loads(encoded)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(encoded + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


timestamp = now()
report_sha = hashlib.sha256(REPORT.read_bytes()).hexdigest()
manifest_doc = json.loads(MANIFEST.read_text(encoding="utf-8"))

engineering = {
    **manifest_doc,
    "event": "engineering_manifest",
    "timestamp": timestamp,
    "report_sha256": report_sha,
    "evidence_path": str(EVIDENCE),
}
self_audit = {
    "event": "self_audit_action",
    "action_id": PATCH_ID,
    "timestamp": timestamp,
    "status": "completed",
    "root_cause": "generated strategy EMA-or-RSI exit masked sell_rsi; evidence classifier also omitted threshold-specific exit_tag values",
    "action": "deployed V1.1.23.18, ran research-only matrix, absorbed proof into EQ/factory/daily",
    "parameter_effective": True,
    "exit_signal_variance": 57,
    "verified_positive": 0,
    "forward_candidate": 0,
    "live_small_readiness": "NOT_READY",
    "report_path": str(REPORT),
}
failure_resolution = {
    "event": "failure_pattern_resolution",
    "pattern_id": "exit_signal_parameter_invariance_after_matrix",
    "resolution_id": PATCH_ID,
    "timestamp": timestamp,
    "status": "resolved_and_absorbed",
    "root_cause": "EMA branch dominated generated strategy exits; threshold-specific exit tags were not normalized by the first classifier",
    "immunity_rule": "U006_EXIT_SIGNAL_PARAMETER_EFFECTIVENESS",
    "parameter_effective": True,
    "exit_signal_variance": 57,
    "evidence_path": str(EVIDENCE),
}
evidence_index = {
    "event": "evidence_upload",
    "node_id": "cloud-hub-01",
    "task_id": "codex-p0-exit-signal-effectiveness-v112318-20260627-001",
    "evidence_type": "engineering_report",
    "filename": EVIDENCE.name,
    "stored_as": EVIDENCE.name,
    "size_bytes": EVIDENCE.stat().st_size,
    "content_sha256": hashlib.sha256(EVIDENCE.read_bytes()).hexdigest(),
    "timestamp": timestamp,
    "patch_id": PATCH_ID,
}

results = {
    "engineering_manifest": append_once(
        LEDGERS / "engineering_manifest.jsonl",
        engineering,
        "patch_id",
        PATCH_ID,
    ),
    "self_audit_actions": append_once(
        LEDGERS / "self_audit_actions.jsonl",
        self_audit,
        "action_id",
        PATCH_ID,
    ),
    "failure_patterns": append_once(
        LEDGERS / "failure_patterns.jsonl",
        failure_resolution,
        "resolution_id",
        PATCH_ID,
    ),
    "evidence_index": append_once(
        LEDGERS / "evidence_index.jsonl",
        evidence_index,
        "patch_id",
        PATCH_ID,
    ),
}
print(json.dumps(results, ensure_ascii=False, sort_keys=True))
