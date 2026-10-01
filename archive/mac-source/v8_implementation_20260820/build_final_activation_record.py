#!/usr/bin/env python3
"""Build the final V8 activation record from current Hub canonical facts."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/v8_final_activation_and_acceptance_20260820.json"
V8_ROOT = ROOT / "00_root_seed/distributed_quant_self_operating_root_v8.txt"
POINTER = ROOT / "00_root_seed/current_root_package.json"
KERNEL = ROOT / "14_ledgers/v8_canonical_core.sqlite3"

EXPECTED_ROOT_SHA256 = "aeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1"
EXPECTED_POINTER_SHA256 = "17129cd6f334133c5bfe736435220b2ccfe22aa5a6da259aa164ca1f445f8943"

MAIN_ACCEPTANCE = ROOT / (
    "15_hub_acceptance/"
    "ba8eb29ef5679c3622c6ab2a04a991501ec88af40bced945d069c6069cccffe0."
    "ee39f7d6e6a2420eaf72bfc88e3986cd.json"
)
REGISTRY_ACCEPTANCE = ROOT / (
    "15_hub_acceptance/"
    "f763c243d02d55208ec948e7b3c93e486ac7c5c1c0373ff35dcd5811bee3b6a4."
    "95ef5bdb4dc7464fac10e06a66438f72.json"
)


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def service_state(unit: str) -> dict:
    output = subprocess.check_output(
        [
            "systemctl",
            "show",
            unit,
            "-p",
            "ActiveState",
            "-p",
            "SubState",
            "-p",
            "NRestarts",
            "-p",
            "MainPID",
        ],
        text=True,
    )
    values = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    values["unit"] = unit
    return values


def write_atomic(path: Path, payload: dict) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_bytes(encoded)
    os.chmod(temp, 0o640)
    os.replace(temp, path)


pointer = load(POINTER)
latest_node = load(ROOT / "14_ledgers/latest_node_state.json")
worker = latest_node["workers"]["local-01"]
durable = load(ROOT / "14_ledgers/durable_worker_autonomy_state.json")
sleep_wake = load(ROOT / "14_ledgers/autonomy_sleep_wake_state.json")
level = load(ROOT / "14_ledgers/level_gate_v2.json")
registry = load(ROOT / "14_ledgers/canonical_delivery_registry_state.json")
cleanup_path = ROOT / "08_backups/v8_regenerable_cache_cleanup_20260820T064300Z/cleanup_result.json"
cleanup = load(cleanup_path)
p0 = load(ROOT / "04_reports/v8_root_implementation_p0_20260820.json")
main_acceptance = load(MAIN_ACCEPTANCE)
registry_acceptance = load(REGISTRY_ACCEPTANCE)

root_sha = sha256(V8_ROOT)
pointer_sha = sha256(POINTER)
assert root_sha == EXPECTED_ROOT_SHA256
assert pointer_sha == EXPECTED_POINTER_SHA256
assert pointer["version"] == "V8.0"
assert pointer["revision"] == "V8.0-20260820"
assert pointer["sha256"] == root_sha

connection = sqlite3.connect(KERNEL)
kernel = {
    "schema_version": connection.execute(
        "select value from kernel_meta where key='schema_version'"
    ).fetchone()[0],
    "integrity": connection.execute("pragma integrity_check").fetchone()[0],
    "commands": connection.execute("select count(*) from commands").fetchone()[0],
    "commits": connection.execute("select count(*) from commits").fetchone()[0],
    "outbox_rows": connection.execute("select count(*) from outbox").fetchone()[0],
    "pending_outbox": connection.execute(
        "select count(*) from outbox where projected_at is null"
    ).fetchone()[0],
}
connection.close()
assert kernel["integrity"] == "ok"
assert kernel["pending_outbox"] == 0

units = [
    "cloud-hub-api.service",
    "cloud-hub-api-tls.service",
    "cloud-hub-worker-transport-mux.service",
    "quant-fabric-self-operating-daemon.service",
    "hermes-gateway-cloud-hub.service",
    "hermes-dashboard-cloud-hub.service",
    "crond.service",
]
services = [service_state(unit) for unit in units]
assert all(item["ActiveState"] == "active" for item in services)
assert all(item["NRestarts"] == "0" for item in services)

assert worker["canonical_authoritative"] is True
assert worker["canonical_runtime_freshness_proven"] is True
assert worker["current_task"] == ""
assert worker["current_claim_id"] == ""
assert worker["credential_scope"] == "node_bound"
assert durable["status"] == "SUPERVISOR_PROOF_PENDING"

assert level["current_level"] == "L6"
assert level["verified_positive"] == 0
assert level["forward_candidate"] == 0
assert level["live_small_readiness"] == "NOT_READY"
assert sleep_wake["mode"] == "LOW_COST_WAIT"
assert sleep_wake["task_state"]["active_count"] == 0
assert sleep_wake["root"]["sha256"] == root_sha

assert main_acceptance["decision"] == "ACCEPTED_WITH_NOTES"
assert registry_acceptance["decision"] == "ACCEPTED"
assert main_acceptance["active_root_sha256"] == root_sha
assert registry_acceptance["active_root_sha256"] == root_sha
assert registry["changed_this_refresh"] == 0

disk = shutil.disk_usage(ROOT)
canary = p0["natural_canary_chain"]
assert canary["complete"] is True

record = {
    "schema_version": "quant-fabric-v8-final-activation-record-v1",
    "fact_cutoff_utc": datetime.now(timezone.utc).isoformat(),
    "canonical_owner": "cloud-hub-01 / Hermes",
    "active_topology": ["cloud-hub-01", "local-01"],
    "retired_topology": {"local-02": "append-only historical audit only"},
    "active_root": {
        "title": pointer["current_root_package_title"],
        "version": pointer["version"],
        "revision": pointer["revision"],
        "path": str(V8_ROOT),
        "sha256": root_sha,
        "pointer_path": str(POINTER),
        "pointer_sha256": pointer_sha,
        "activated_at": pointer["activated_at"],
    },
    "implemented_architecture": {
        "canonical_writer": "v8 embedded SQLite transaction kernel on cloud-hub-01",
        "kernel": kernel,
        "compatibility_projection": "append-only JSONL; not a second writer",
        "worker_role": "local-01 disposable research and validation executor",
        "hermes_role": "human and agent gateway; not canonical truth",
        "freqtrade_role": "deterministic research/backtest engine",
        "quantfabric_decision": "THIN",
        "added_distributed_infrastructure": [],
    },
    "official_runtime_baseline": p0["official_runtime_baseline"],
    "hub_services": services,
    "local01_runtime": {
        "worker_version": worker["worker_version"],
        "package_hash": worker["package_hash"],
        "runtime_source_hash": worker["runtime_source_hash"],
        "manifest_identity_hash": worker["manifest_identity_hash"],
        "runtime_instance_id": worker["runtime_instance_id"],
        "runtime_pid": worker["runtime_pid"],
        "startup_owner": worker["startup_owner"],
        "credential_scope": worker["credential_scope"],
        "credential_id_fingerprint": worker["credential_id"],
        "heartbeat_timestamp": worker.get("heartbeat_timestamp", worker.get("timestamp")),
        "heartbeat_fresh": worker.get(
            "heartbeat_fresh", worker["canonical_runtime_freshness_proven"]
        ),
        "canonical_authoritative": worker["canonical_authoritative"],
        "current_task": worker["current_task"],
        "current_claim_id": worker["current_claim_id"],
        "durable_supervisor_status": durable["status"],
    },
    "natural_task_result_evidence_chain": canary,
    "dispatch_policy": {
        "allowed": [
            risk
            for risk, allowed in sleep_wake["task_generation_by_risk_class"].items()
            if allowed
        ],
        "blocked": [
            risk
            for risk, allowed in sleep_wake["task_generation_by_risk_class"].items()
            if not allowed
        ],
        "active_tasks": sleep_wake["task_state"]["active_count"],
    },
    "operating_state": {
        "mode": sleep_wake["mode"],
        "reason": sleep_wake["reason"],
        "wake_conditions": sleep_wake["wake_contract"]["wake_conditions"],
        "next_check_not_after": sleep_wake["wake_contract"]["next_check_not_after"],
    },
    "trading_evidence": {
        "level": level["current_level"],
        "verified_positive": level["verified_positive"],
        "forward_candidate": level["forward_candidate"],
        "live_small": level["live_small_readiness"],
        "independent_oos": level["independent_oos_evidence"],
        "verdict": "ECONOMIC_REJECT",
        "authorization_change": "NONE",
        "capital_change": "NONE",
        "exchange_credential_change": "NONE",
    },
    "engineering_autonomy": {
        "grade": level["factory_autonomy_maturity"]["grade"],
        "completion": level["factory_autonomy_maturity"]["completion"],
        "safe_research_operation": "PASS",
        "unattended_live_trading": "NOT_PROVEN_AND_NOT_AUTHORIZED",
    },
    "canonical_acceptance": {
        "overall": "ACCEPTED_WITH_NOTES",
        "v8_root_delivery": {
            "decision": main_acceptance["decision"],
            "delivery_identity": main_acceptance["delivery_identity"],
            "path": str(MAIN_ACCEPTANCE),
            "sha256": sha256(MAIN_ACCEPTANCE),
        },
        "registry_root_binding_fix": {
            "decision": registry_acceptance["decision"],
            "delivery_identity": registry_acceptance["delivery_identity"],
            "path": str(REGISTRY_ACCEPTANCE),
            "sha256": sha256(REGISTRY_ACCEPTANCE),
        },
        "registry_projection": {
            "delivery_count": registry["delivery_count"],
            "canonical_accepted_count": registry["canonical_accepted_count"],
            "new_unreviewed_count": registry["new_unreviewed_count"],
            "changed_this_refresh": registry["changed_this_refresh"],
            "append_only_root_binding_corrections": 66,
        },
    },
    "complexity_and_cleanup": {
        "root_cron_entries_before": 14,
        "root_cron_entries_after": 13,
        "duplicate_ica_guard_owner_retired": True,
        "regenerable_cache_cleanup_path": str(cleanup_path),
        "regenerable_cache_cleanup_sha256": sha256(cleanup_path),
        "bytes_reclaimed": cleanup["bytes_reclaimed"],
        "disk_after": {
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "available_bytes": disk.free,
            "used_percent": round(disk.used * 100 / disk.total, 3),
        },
        "protected_from_cleanup": [
            "canonical ledgers",
            "non-regenerable evidence",
            "Hermes databases",
            "official versioned releases",
            "rollback and pre-image assets",
        ],
    },
    "before_after": {
        "dispatchable_safe_risk_classes": {"before": 0, "after": 6},
        "natural_v8_task_result_evidence_chains": {"before": 0, "after": 2},
        "kernel_commands": {"before": 0, "after": kernel["commands"]},
        "pending_outbox": {"before": 0, "after": kernel["pending_outbox"]},
        "root_cron_entries": {"before": 14, "after": 13},
        "false_historical_root_rebindings": {"before": 65, "after": 0},
        "trading_gate_bypasses": {"before": 0, "after": 0},
    },
    "rollback_and_recovery": {
        "root_preimage": "/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z",
        "root_rollback": "/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z/rollback.sh",
        "registry_fix_preimage": "/opt/quant-fabric/08_backups/v8_registry_root_binding_fix_20260820T062300Z",
        "kernel_online_backup_restore_proof_sha256": "aec73e07ab528a94dafc2dd86750a601d082377a86c58677dee7425e494c6507",
        "off_host_immutable_disaster_recovery": "NOT_PROVEN",
    },
    "remaining_items": [
        "local-01 durable SYSTEM supervisor contract remains SUPERVISOR_PROOF_PENDING; LIVE_TRADING stays fail-closed",
        "no independent fee-after positive OOS exists; current semivariance OOS is an economic reject",
        "off-host immutable disaster recovery has not been proven",
    ],
    "human_action": "NONE",
    "unique_next_action": (
        "NATURAL_CONTINUOUS_OPERATION: auto-wake on a new independent typed opportunity or "
        "runtime proof change, execute fee-after OOS through the canonical chain, and keep LIVE "
        "closed until both positive evidence and authorization independently exist"
    ),
}

write_atomic(REPORT, record)
print(
    json.dumps(
        {
            "report": str(REPORT),
            "sha256": sha256(REPORT),
            "bytes": REPORT.stat().st_size,
            "verdict": record["canonical_acceptance"]["overall"],
        },
        ensure_ascii=False,
    )
)
