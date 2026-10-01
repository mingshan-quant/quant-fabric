#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
FAILURES = ROOT / "14_ledgers/failure_patterns.jsonl"
AUDIT = ROOT / "14_ledgers/self_audit_actions.jsonl"
DELIVERY_ID = "CODEX-SYSTEM-BASELINE-20260801T170712Z"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def append_once(path: Path, identity_key: str, identity_value: str, record: dict) -> dict:
    before_lines = 0
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        existing = []
        for raw in handle:
            if not raw.strip():
                continue
            before_lines += 1
            try:
                existing.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
        found = any(row.get(identity_key) == identity_value for row in existing)
        if not found:
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return {
        "path": str(path),
        "appended": not found,
        "before_lines": before_lines,
        "after_lines": before_lines + (0 if found else 1),
        "sha256": sha256(path),
    }


def main() -> int:
    timestamp = now_iso()
    failure = {
        "event": "failure_pattern_observed",
        "timestamp": timestamp,
        "pattern_id": "canonical_worker_identity_transport_conflation_v1",
        "pattern_name": "canonical_worker_identity_transport_conflation_and_poll_amplification",
        "delivery_id": DELIVERY_ID,
        "root_cause": "untrusted transport heartbeats refreshed a stale canonical identity, multiple consumers read raw heartbeat state, two task-generation owners overlapped, and blocked claim polling amplified an unchanged failure into the ledger",
        "impact": "false worker freshness, ambiguous dispatch eligibility, duplicate-owner risk, and append-only ledger growth without new information",
        "immunity_rule": "all hot-path consumers use worker_dispatch_gate; only the dedicated locked observer emits research tasks; sleep/wake reads canonical identity; claim failures append on material transition only",
        "status": "mitigated_pending_local02_administrator_recovery",
        "trading_impact": "none",
    }
    audit = {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "action_id": "codex-system-baseline-20260801-root-cause-closure",
        "action_type": "cross_organ_runtime_identity_and_sleep_wake_closure",
        "delivery_id": DELIVERY_ID,
        "status": "engineering_closed_pending_hub_review_and_local02_admin_recovery",
        "checks": {
            "canonical_dispatch_gate": "local-01 ALLOW; local-02 DEFER_EXTERNAL_BLOCKER",
            "task_generation_owner": "dedicated flocked 10-minute observer cron only",
            "natural_observer": "zero candidate and zero task; task ledger hash unchanged",
            "natural_sleep_sentinel": "BLOCKED_EXTERNAL with exact local-02 recovery command",
            "failure_pattern_dedup": "unchanged claim state appends no repeated row",
            "trading_gates": "L5; verified_positive=0; forward_candidate=0; live_small=NOT_READY",
            "sqlite_preimage": "online backup hashed and bounded-read verified; full PRAGMA quick_check not claimed because the bounded attempt timed out",
        },
        "external_blocker": "local-02 administrator must run the SHA-pinned recovery wrapper before credential cutover and lease-continuity canaries",
        "live_forbidden": True,
    }
    credential_failure = {
        "event": "failure_pattern_observed",
        "timestamp": timestamp,
        "pattern_id": "legacy_shared_credential_recovery_path_residue_v1",
        "pattern_name": "legacy_shared_credential_recovery_path_residue",
        "delivery_id": DELIVERY_ID,
        "root_cause": "inactive incident scripts retained a fixed V1.1.23.45 identity and could regenerate shared-token payloads while legacy JOIN artifacts remained mode 0644",
        "impact": "manual recovery could reintroduce stale identity or expose a credential to unrelated local users",
        "immunity_rule": "legacy generators fail closed; JOIN artifacts are mode 0600; canary schema validates shape and safe_task_ingestion matches the current manifest exactly",
        "status": "mitigated",
        "credential_value_changed": False,
        "trading_impact": "none",
    }
    credential_audit = {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "action_id": "codex-system-baseline-20260801-legacy-credential-retirement",
        "action_type": "legacy_shared_credential_path_retirement",
        "delivery_id": DELIVERY_ID,
        "status": "completed_pending_hub_review",
        "checks": {
            "active_consumers": 0,
            "legacy_generators": "RETIRED_FAIL_CLOSED",
            "legacy_artifact_modes": "0600",
            "package_http_access": "DENIED_HTTP_400",
            "worker_package_hash_unchanged": True,
            "worker_manifest_hash_unchanged": True,
            "task_ledger_hash_unchanged": True,
        },
        "live_forbidden": True,
    }
    output = {
        "failure_patterns": append_once(
            FAILURES, "pattern_id", failure["pattern_id"], failure
        ),
        "self_audit_actions": append_once(
            AUDIT, "action_id", audit["action_id"], audit
        ),
        "credential_failure_pattern": append_once(
            FAILURES,
            "pattern_id",
            credential_failure["pattern_id"],
            credential_failure,
        ),
        "credential_self_audit": append_once(
            AUDIT,
            "action_id",
            credential_audit["action_id"],
            credential_audit,
        ),
    }
    print(json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
