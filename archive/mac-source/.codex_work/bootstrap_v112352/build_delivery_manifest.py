import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import main

ROOT = Path("/opt/quant-fabric")
NOW = datetime.now(timezone.utc)
BJT = NOW.astimezone(ZoneInfo("Asia/Shanghai"))
STAMP = "20260817T131500Z"
DELIVERY_ID = "CODEX-BOOTSTRAP-DEADLOCK-V112352-" + STAMP

PATHS = {
    "active_root": ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt",
    "active_package_zip": ROOT / "11_packages/local-worker-client_windows_v1.zip",
    "active_package_manifest": ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    "active_package_source": ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    "safe_task_ingestion": ROOT / "10_scripts/safe_task_ingestion.py",
    "self_operating_daemon": ROOT / "10_scripts/self_operating_daemon.py",
    "api_main": ROOT / "06_services/cloud-hub-api/main.py",
    "rollback_script": ROOT / "10_scripts/rollback_codex_bootstrap_v112352.sh",
    "self_update_payload": ROOT / "04_reports/codex_bootstrap_v112352_self_update_payload_20260817T130415Z.json",
    "self_update_dry_run": ROOT / "04_reports/codex_bootstrap_v112352_self_update_dry_run_20260817T130415Z.json",
    "package_activation_dry_run": ROOT / "04_reports/codex_bootstrap_v112352_activate_dry_run_20260817T130203Z.json",
    "hub_control_dry_run": ROOT / "04_reports/codex_bootstrap_v112352_hub_control_dry_run_20260817T131146Z.json",
    "hub_control_dry_run_b": ROOT / "04_reports/codex_bootstrap_v112352b_hub_control_dry_run_20260817T131327Z.json",
    "stale_recovery_evidence": ROOT / "03_evidence/inbox/2026-08-17T12-35-18_local-01_8a8801257f20_worker_startup_governance_check_local-01_20260817T123514Z.json",
}


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


file_hashes = {key: sha(path) for key, path in PATHS.items() if path.is_file()}
package_manifest = json.loads(PATHS["active_package_manifest"].read_text())
manifest_identity = hashlib.sha256(
    json.dumps(package_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
level = json.loads((ROOT / "14_ledgers/level_gate_v2.json").read_text())
tasks = main.latest_task_states()
node = main.latest_node_state().get("local-01", {})
worker_state = main.worker_state_info("local-01")
old_id = "codex-network-p0-local-01-v112351-20260817T123200Z-001"
reset_id = "worker-state-reset-local-01-001"
new_id = "codex-bootstrap-self-update-local-01-v112352-20260817T130415Z-001"

report = {
    "schema": "codex_bootstrap_v112352_delivery_manifest_v1",
    "delivery_id": DELIVERY_ID,
    "fact_cutoff_utc": NOW.isoformat(),
    "fact_cutoff_bjt": BJT.isoformat(),
    "active_topology": {"active_worker_nodes": ["local-01"], "retired_audit_only_nodes": ["local-02"]},
    "active_root": {
        "path": str(PATHS["active_root"]),
        "revision": "V7.0-R2-20260714",
        "sha256": file_hashes.get("active_root"),
    },
    "package": {
        "worker_version": package_manifest.get("worker_version"),
        "zip_sha256": package_manifest.get("package_hash"),
        "source_sha256": package_manifest.get("source_hash"),
        "manifest_file_sha256": file_hashes.get("active_package_manifest"),
        "manifest_identity": manifest_identity,
        "capability_count": len(package_manifest.get("capabilities") or []),
        "file_count": len(package_manifest.get("files") or []),
    },
    "changes": [
        {"path": str(PATHS["active_package_source"]), "purpose": "topology-aware governance and bounded network P0 budget", "sha256": file_hashes.get("active_package_source")},
        {"path": str(PATHS["safe_task_ingestion"]), "purpose": "exact stale bootstrap bridge admission", "sha256": file_hashes.get("safe_task_ingestion")},
        {"path": str(PATHS["self_operating_daemon"]), "purpose": "periodic canonical lease reaper", "sha256": file_hashes.get("self_operating_daemon")},
        {"path": str(PATHS["api_main"]), "purpose": "heartbeat freshness is time-bounded instead of historical-timestamp truth", "sha256": file_hashes.get("api_main")},
    ],
    "preimages": {
        "package_v51": {"zip": "47f639b66086e55b7d123daad8c9b920d7423ba5cff2925e112b808fd30348d2", "source": "9de3f966299ffbcdaac642a40ce69feb7572085a0c5f40e09354851dca0cf44b", "manifest_file": "3baed9d9db31e5f4aa0a8e03e0d0c3e939ae8b16a3e41f38bde2854f0639a051", "manifest_identity": "eb58062a4fc8b562d3aa90bc00b91e75530c72e84d6823143b21085fc43aa8d2"},
        "hub_scripts": {"safe_task_ingestion": "ca667e28cc9ab156c7fe3603de9845c8dd6b08878275d96a8b4582a44da12b12", "self_operating_daemon": "99dbd4d0fbd03105d0c809af912f752efb06b7c2da05e19fa3f151637cbdb13f", "api_main": "6526bf28ae973f342f2f62b62b143c2c8b982e4679418f773ad81e623707ea0e"},
    },
    "task_chain": {
        "stale_task_id": old_id,
        "stale_task_status": tasks.get(old_id, {}).get("status"),
        "state_reset_task_id": reset_id,
        "state_reset_status": tasks.get(reset_id, {}).get("status"),
        "self_update_task_id": new_id,
        "self_update_status": tasks.get(new_id, {}).get("status"),
        "self_update_payload_sha256": file_hashes.get("self_update_payload"),
        "stale_recovery_evidence": str(PATHS["stale_recovery_evidence"]),
    },
    "worker_runtime": {
        "latest_node_record": {key: node.get(key) for key in ["timestamp", "worker_version", "package_hash", "runtime_source_hash", "manifest_identity_hash", "runtime_instance_id", "runtime_pid", "startup_owner", "current_task"]},
        "worker_state": worker_state,
        "monitor": {"status": "BLOCKED_NODE_OFFLINE", "canonical_closure_eligible": False, "desired_worker_version": package_manifest.get("worker_version"), "worker_blockers": {"local-01": ["heartbeat_stale"]}},
    },
    "verification": {"candidate_py_compile": "PASS", "hub_venv_import": "PASS", "active_manifest_endpoint": "HTTP 200 and v52 package hash matched", "active_zip_endpoint": "HTTP 200, 117757 bytes, SHA matched", "api_heartbeat_freshness": "PASS; 180-second threshold", "services": {"cloud_hub_api": "active", "cloud_hub_api_tls": "active", "worker_transport_mux": "active", "self_operating_daemon": "active"}, "service_restarts": 0, "lease_reaper": "active; last cycle recorded"},
    "trading_boundary": {"L": level.get("current_level"), "verified_positive": level.get("verified_positive"), "forward_candidate": level.get("forward_candidate"), "live_small": level.get("live_small_readiness"), "no_trading": True, "no_forward_dry_run": True, "no_live_small": True, "no_real_capital": True, "no_api_key_change": True},
    "rollback": {"script": str(PATHS["rollback_script"]), "script_sha256": file_hashes.get("rollback_script"), "package_backup": "/opt/quant-fabric/08_backups/CODEX-BOOTSTRAP-V112352-ACTIVATE-20260817T130203Z", "hub_control_backup": "/opt/quant-fabric/08_backups/CODEX-BOOTSTRAP-V112352-HUB-CONTROL-20260817T131146Z", "api_main_backup": "/opt/quant-fabric/08_backups/CODEX-BOOTSTRAP-V112352-API-MAIN-20260817T132232Z", "ledger_policy": "append-only; rollback does not rewrite tasks/results/evidence"},
    "canonical_state": "HUB_CANONICAL_REVIEW_REQUIRED / local-01 runtime proof pending; Codex does not self-accept",
    "external_blocker": "local-01 last heartbeat 2026-08-17T12:37:11.696986Z; v1.1.23.51 still holds the stale network P0 current_task; Hub cannot inspect or restart the Windows child process directly.",
    "file_hashes": file_hashes,
}

output = ROOT / "04_reports" / ("codex_bootstrap_v112352_delivery_manifest_" + STAMP + ".json")
output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
sha_file = ROOT / "04_reports" / ("codex_bootstrap_v112352_SHA256SUMS_" + STAMP + ".txt")
sha_file.write_text("\n".join([f"{value}  {key}" for key, value in sorted(file_hashes.items())] + [f"{sha(output)}  {output}"]) + "\n")
print(json.dumps({"manifest": str(output), "manifest_sha256": sha(output), "sha256sums": str(sha_file), "sha256sums_sha256": sha(sha_file), "task_statuses": {old_id: tasks.get(old_id, {}).get("status"), reset_id: tasks.get(reset_id, {}).get("status"), new_id: tasks.get(new_id, {}).get("status")}, "fact_cutoff_bjt": BJT.isoformat()}, ensure_ascii=False, indent=2))
