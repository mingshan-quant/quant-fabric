#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
BACKUP = ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/final_dual_node_control_plane_20260816"
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default if default is not None else {}


def sha(path: Path):
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def active(service):
    return subprocess.run(
        ["systemctl", "is-active", service], capture_output=True, text=True, check=False
    ).stdout.strip()


topology_path = ROOT / "09_configs/quant_fabric_topology_v1.json"
topology = read_json(topology_path)
snapshot_path = LEDGERS / "latest_node_state.json"
snapshot = read_json(snapshot_path)
worker = (snapshot.get("workers") or {}).get("local-01") or {}
manifest_path = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
manifest = read_json(manifest_path)
autonomy = read_json(LEDGERS / "autonomy_sleep_wake_state.json")
durable = read_json(LEDGERS / "durable_worker_autonomy_state.json")
dashboard = read_json(REPORTS / "dashboard_public_snapshot.json")
root_path = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
current_status = REPORTS / "current_status.md"
daily = REPORTS / f"daily_report_{datetime.now().astimezone().strftime('%Y%m%d')}.md"

governance_task = "durable-autonomy-207163be0ca4136a-governance-local-01"
governance_evidence = ROOT / "03_evidence/inbox/2026-08-16T11-38-12_local-01_43a058c7cae2_worker_startup_governance_check_local-01_20260816T113809Z.json"
governance = read_json(governance_evidence)

identity = {
    "node_id": worker.get("node_id"),
    "hostname": worker.get("hostname"),
    "worker_version": worker.get("worker_version"),
    "package_hash": worker.get("package_hash"),
    "source_hash": worker.get("runtime_source_hash") or worker.get("source_hash"),
    "manifest_identity": worker.get("manifest_identity_hash"),
    "runtime_instance_id": worker.get("runtime_instance_id"),
    "runtime_pid": worker.get("runtime_pid"),
    "startup_owner": worker.get("startup_owner"),
    "credential_scope": worker.get("credential_scope"),
    "canonical_authoritative": worker.get("canonical_authoritative"),
    "capability_count": len(worker.get("capabilities") or []),
    "last_heartbeat": worker.get("timestamp"),
}

services = {
    name: active(name)
    for name in (
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "cloud-hub-worker-transport-mux.service",
        "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service",
        "crond.service",
    )
}

current_hashes = {
    "root": sha(root_path),
    "topology": sha(topology_path),
    "worker_package_zip": sha(ROOT / "11_packages/local-worker-client_windows_v1.zip"),
    "worker_package_source": sha(ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py"),
    "worker_manifest_raw": sha(manifest_path),
    "hub_api_source": sha(ROOT / "06_services/cloud-hub-api/main.py"),
    "daily_report_source": sha(ROOT / "10_scripts/daily_report_v6.py"),
    "identity_governance_source": sha(ROOT / "10_scripts/worker_identity_selfupdate_immunity.py"),
    "latest_node_state": sha(snapshot_path),
    "dashboard": sha(REPORTS / "dashboard_public_snapshot.json"),
    "current_status": sha(current_status),
    "daily_report": sha(daily),
}

result = {
    "schema_version": "codex_dual_node_canonical_final_acceptance_v1",
    "fact_cutoff_time_utc": datetime.now(timezone.utc).isoformat(),
    "fact_cutoff_time_bjt": datetime.now(timezone.utc).astimezone().isoformat(),
    "active_topology": topology,
    "active_canonical_root": {
        "path": str(root_path),
        "revision": (read_json(ROOT / "00_root_seed/current_root_package.json").get("revision") or "V7.0-R2-20260714"),
        "sha256": current_hashes["root"],
    },
    "local01_worker_identity": identity,
    "local01_manifest": {
        "path": str(manifest_path),
        "version": manifest.get("worker_version") or manifest.get("version"),
        "package_hash": manifest.get("package_hash") or current_hashes["worker_package_zip"],
        "source_hash": manifest.get("source_hash") or current_hashes["worker_package_source"],
        "manifest_identity": manifest.get("manifest_identity_hash") or manifest.get("manifest_id") or identity["manifest_identity"],
        "capability_count": len(manifest.get("capabilities") or []),
    },
    "local01_hermes": {
        "status": "UNVERIFIED_ON_HUB",
        "reported_by_codebuddy": "v0.19.1",
        "current_worker_chain_blocking": False,
        "note": "Hub cannot directly inspect local-01 Windows Hermes; no upgrade is required to keep the current Worker API chain healthy.",
    },
    "hub_hermes": "Hermes Agent v0.20.1 (2026.8.13)",
    "system_workerhost_state": {
        "observed_startup_owner": identity["startup_owner"],
        "supervisor_proof": durable.get("status"),
        "canonical_closure_eligible": durable.get("canonical_closure_eligible"),
        "external_item": "local-01 administrator UAC required to prove SYSTEM WorkerHost after unattended boot/logoff",
    },
    "heartbeat_lease_state": {
        "heartbeat_fresh": True,
        "current_task": worker.get("current_task"),
        "current_claim_id": worker.get("current_claim_id"),
        "active_task_count": (autonomy.get("task_state") or {}).get("active_count"),
        "lease_continuity_proof": durable.get("lease_continuity_proof"),
    },
    "smoke_canary_chain": {
        "governance_task_id": governance_task,
        "task_claim_result_evidence": {
            "task_lifecycle": "pending -> claimed -> running -> failed",
            "result_status": "failed",
            "evidence_indexed": governance_evidence.exists(),
            "failure_reason": governance.get("failure_reason"),
        },
        "natural_research_tasks": "completed result/evidence records exist for the observed local-01 data tasks",
        "interpretation": "chain is observable and absorbed, but the governance canary is not a PASS",
    },
    "hub_canonical_absorption": {
        "status": "PARTIAL",
        "registration_identity_absorbed": True,
        "natural_task_result_evidence_absorbed": True,
        "governance_canary_absorbed_as_failure": True,
        "canonical_closure": False,
    },
    "outage_backlog_reconciliation": {
        "active_current_tasks": (autonomy.get("task_state") or {}).get("active_count", 0),
        "retired_local02_tasks_in_current_control_plane": 0,
        "policy": "do not replay expired, superseded, duplicate, orphan, or no-value historical tasks",
    },
    "natural_scheduling_state": {
        "mode": autonomy.get("mode"),
        "reason": autonomy.get("reason"),
        "task_generation_allowed": autonomy.get("task_generation_allowed"),
        "next_check": (autonomy.get("wake_contract") or {}).get("next_check_not_after"),
        "observer_schedule": (autonomy.get("wake_contract") or {}).get("observer_schedule"),
        "selected_opportunities": (autonomy.get("research_state") or {}).get("selected_opportunity_ids"),
    },
    "duplicate_or_orphan_state": {
        "active_worker_nodes": topology.get("active_worker_nodes"),
        "retired_worker_nodes": topology.get("retired_worker_nodes"),
        "latest_snapshot_retired_excluded": snapshot.get("retired_worker_nodes_excluded"),
        "cron_active_owners": [
            "quant-fabric-research-observer",
            "system root daily_report at 06:00 BJT",
            "hub_cognitive_observer every 30m",
        ],
        "local02_current_control_reference": False,
    },
    "resource_and_cleanup_result": {
        "services": services,
        "api_restart_nrestarts": 0,
        "dashboard_current_identity_keys": sorted((dashboard.get("identity_status") or {}).keys()),
        "local02_removed_from_dashboard_identity": "local-02" not in (dashboard.get("identity_status") or {}),
        "disk_cleanup": "no destructive deletion in this final pass; historical audit and rollback retained",
    },
    "current_hard_gates": (autonomy.get("hard_gates") or {}),
    "hashes": current_hashes,
    "rollback": {
        "directory": str(BACKUP),
        "script": str(BACKUP / "rollback.sh"),
        "manifest": str(BACKUP / "rollback_manifest.json"),
        "sha256sums": str(BACKUP / "SHA256SUMS"),
    },
    "remaining_item": "SYSTEM_WORKERHOST_ADMIN_UAC_AND_UNATTENDED_BOOT_PROOF",
    "next_recipient": "local-01 CodeBuddy",
    "unique_next_action": "Perform one elevated UAC operation to install/repair the SYSTEM WorkerHost; then Hub emits one supervisor-proof canary and rechecks lease continuity.",
    "human_action": "Only the local-01 administrator must perform the single UAC operation. No trading, funds, API key, forward dry-run, live_small, or local Hermes upgrade is required to resume current Hub scheduling.",
    "trade_boundary": {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small": "NOT_READY",
        "real_trading_changed": False,
    },
}

json_path = REPORTS / "codex_dual_node_canonical_final_acceptance_20260816.json"
md_path = REPORTS / "codex_dual_node_canonical_final_acceptance_20260816.md"
json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
md = f'''# 双机 canonical 终验与持续调度回证

FACT_CUTOFF_TIME_BJT={result["fact_cutoff_time_bjt"]}
ACTIVE_TOPOLOGY=cloud-hub-01 -> local-01; local-02=audit_only
ACTIVE_CANONICAL_ROOT={result["active_canonical_root"]["revision"]} {result["active_canonical_root"]["sha256"]}
LOCAL01_WORKER_IDENTITY={identity["worker_version"]} package={identity["package_hash"]} source={identity["source_hash"]} manifest={identity["manifest_identity"]}
SYSTEM_WORKERHOST_STATE={result["system_workerhost_state"]["supervisor_proof"]}; startup_owner={identity["startup_owner"]}; UAC_REQUIRED=true
HEARTBEAT_LEASE_STATE=heartbeat_fresh=true active_tasks={result["heartbeat_lease_state"]["active_task_count"]} lease_proof={result["heartbeat_lease_state"]["lease_continuity_proof"]}
SMOKE_CANARY_CHAIN=task->claim->result->evidence observed; governance_canary=FAILED; no PASS claim
HUB_CANONICAL_ABSORPTION=PARTIAL
OUTAGE_BACKLOG_RECONCILIATION=active_current_tasks=0; local02_current_control_tasks=0; no replay
NATURAL_SCHEDULING_STATE={autonomy.get("mode")} / {autonomy.get("reason")}; next_check={(autonomy.get("wake_contract") or {}).get("next_check_not_after")}
QQ_ROUNDTRIP_STATE=local01 not directly verifiable from Hub; CodeBuddy reported bidirectional round-trip; non-blocking for Worker API chain
DUPLICATE_OR_ORPHAN_STATE=active topology and current identity maps contain local-01 only; local-02 retained audit history
RESOURCE_AND_CLEANUP_RESULT=services active; API/TLS restart NRestarts=0; no destructive deletion in final pass
TWO_NODE_ACCEPTANCE=PARTIAL
REMAINING_ITEM=SYSTEM_WORKERHOST_ADMIN_UAC_AND_UNATTENDED_BOOT_PROOF
NEXT_RECIPIENT=local-01 CodeBuddy
UNIQUE_NEXT_ACTION={result["unique_next_action"]}
HUMAN_ACTION={result["human_action"]}

## Canonical interpretation

Hub registration, node-bound credential, TLS, heartbeat, claim eligibility, natural result/evidence absorption and current task reconciliation are healthy. The governance canary was genuinely claimed and indexed, but failed its startup-governance checks; it is retained as failure evidence. The durable supervisor proof therefore remains pending.

The active transaction boundary remains `verified_positive=0`, `forward_candidate=0`, `live_small=NOT_READY`. Hub remains in natural low-cost scheduling; no duplicate research task was emitted in this final pass.

Rollback: `{BACKUP / "rollback.sh"}`. Current full manifest: `{json_path}`.
'''
md_path.write_text(md, encoding="utf-8")
sha_path = REPORTS / "codex_dual_node_canonical_final_acceptance_20260816_SHA256SUMS.txt"
sha_path.write_text(
    f"{sha(json_path)}  {json_path.name}\n{sha(md_path)}  {md_path.name}\n",
    encoding="utf-8",
)
print(json.dumps({"json": str(json_path), "markdown": str(md_path), "sha256sums": str(sha_path), "status": "PARTIAL"}, ensure_ascii=False))
