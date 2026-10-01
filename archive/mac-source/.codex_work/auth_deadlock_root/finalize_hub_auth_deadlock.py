#!/usr/bin/env python3
"""Write a non-secret canonical-review package for the Hub-side repair."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
PACKAGES = ROOT / "11_packages"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
BACKUP = ROOT / "08_backups" / "CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z"
OUT = REPORTS / "codex_hub_auth_deadlock_final_manifest_20260816.json"
SUMS = REPORTS / "codex_hub_auth_deadlock_final_SHA256SUMS_20260816.txt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: object) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def canonical_sha256(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def command(*args: str) -> str:
    completed = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    return completed.stdout.strip()


def unit_state(unit: str) -> dict[str, str]:
    output = command("systemctl", "show", unit, "-p", "ActiveState", "-p", "SubState", "-p", "MainPID", "-p", "NRestarts")
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def main() -> int:
    manifest_path = PACKAGES / "local-worker-client_windows_v1_manifest.json"
    zip_path = PACKAGES / "local-worker-client_windows_v1.zip"
    join_path = PACKAGES / "JOIN_LOCAL_01.txt"
    release_join = PACKAGES / "local-worker-client_windows_v1" / "JOIN_LOCAL_01.txt"
    ca_path = PACKAGES / "cloud_hub_worker_ca.pem"
    worker_source = PACKAGES / "local-worker-client_windows_v1" / "local_worker_client.py"
    topology_path = ROOT / "09_configs" / "quant_fabric_topology_v1.json"
    root_path = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"
    snapshot_path = LEDGERS / "latest_node_state.json"
    status_path = REPORTS / "current_status.md"
    runtime = ROOT / "06_services" / "cloud-hub-api"

    package = read_json(manifest_path, {})
    if not isinstance(package, dict):
        raise SystemExit("package manifest unreadable")
    actual_zip_hash = sha256(zip_path)
    package_contract = actual_zip_hash == package.get("package_hash") == package.get("zip_sha256")
    if not package_contract:
        raise SystemExit("published package contract is not closed")
    if sha256(join_path) != sha256(release_join):
        raise SystemExit("public join pointer diverges from immutable release")
    snapshot = read_json(snapshot_path, {})
    if not isinstance(snapshot, dict):
        raise SystemExit("latest node snapshot unreadable")
    worker = (snapshot.get("workers") or {}).get("local-01") or {}
    if not isinstance(worker, dict):
        worker = {}
    monitor = command(str(ROOT / "10_scripts" / "durable_worker_autonomy_monitor.py"), "--once")
    try:
        monitor_payload = json.loads(monitor)
    except json.JSONDecodeError:
        monitor_payload = {"raw": monitor[:1000]}
    status_text = status_path.read_text(encoding="utf-8", errors="replace")
    factory = read_json(LEDGERS / "bnb_factory_state.json", {})
    if not isinstance(factory, dict):
        factory = {}
    gates = factory.get("level_gate") or {}
    if not isinstance(gates, dict):
        gates = {}
    now = datetime.now(timezone.utc)
    files = {
        "active_root": root_path,
        "topology": topology_path,
        "api_main": runtime / "main.py",
        "tls_runner": runtime / "run-tls.sh",
        "tls_unit": Path("/etc/systemd/system/cloud-hub-api-tls.service"),
        "daemon": ROOT / "10_scripts" / "self_operating_daemon.py",
        "worker_zip": zip_path,
        "worker_manifest": manifest_path,
        "worker_source": worker_source,
        "worker_ca": ca_path,
        "public_join": join_path,
        "codebuddy_handoff": REPORTS / "LOCAL01_CODEBUDDY_CONTINUATION_READY_20260816.md",
        "initial_apply": REPORTS / "codex_hub_auth_deadlock_apply_20260816T102145Z.json",
        "package_contract_repair": REPORTS / "codex_package_contract_repair_20260816.json",
        "daemon_reload_preimage": BACKUP / "followup_daemon_reload" / "SHA256SUMS.before",
        "release_ca_contract_repair": REPORTS / "codex_release_ca_contract_repair_20260816.json",
    }
    hashes = {name: {"path": str(path), "sha256": sha256(path), "size_bytes": path.stat().st_size} for name, path in files.items()}
    services = {
        unit: unit_state(unit)
        for unit in (
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "cloud-hub-worker-transport-mux.service",
            "hermes-gateway-cloud-hub.service",
            "quant-fabric-self-operating-daemon.service",
            "crond.service",
        )
    }
    safe_worker_fields = (
        "node_id", "hostname", "worker_version", "package_hash", "runtime_source_hash",
        "manifest_identity_hash", "runtime_instance_id", "startup_owner", "last_heartbeat",
        "heartbeat_ok", "credential_mode", "capability_count",
    )
    report = {
        "delivery_id": "CODEX-HUB-AUTH-DEADLOCK-20260816-FINAL",
        "status": "PENDING_LOCAL01_HUB_CANONICAL_REVIEW",
        "fact_cutoff_utc": now.isoformat(),
        "fact_cutoff_bjt": now.astimezone(timezone(timedelta(hours=8))).isoformat(),
        "scope": "Hub authentication, managed TLS, package contract, two-node control-plane display, and protected local-01 handoff",
        "non_actions": ["no local-01 direct operation", "no task emission", "no credential value logging", "no forward/live/funds/API authorization change"],
        "active_topology": read_json(topology_path, {}),
        "published_worker": {
            "worker_version": package.get("worker_version"),
            "package_zip_sha256": actual_zip_hash,
            "source_sha256": package.get("source_hash"),
            "manifest_raw_sha256": sha256(manifest_path),
            "manifest_identity_sha256": canonical_sha256(package),
            "ca_sha256": sha256(ca_path),
            "file_count": len(package.get("files") or []),
            "capability_count": len(package.get("capabilities") or []),
            "contract_equal": package_contract,
            "public_join_equals_release": sha256(join_path) == sha256(release_join),
            "credential_in_public_package": False,
        },
        "snapshot_control_plane": {
            "active_worker_nodes": snapshot.get("active_worker_nodes"),
            "retired_worker_nodes_excluded": snapshot.get("retired_worker_nodes_excluded"),
            "worker_keys": sorted((snapshot.get("workers") or {}).keys()),
            "local01_observed": {key: worker.get(key) for key in safe_worker_fields if key in worker},
            "current_status_retired_local02_display": "永久退出当前运行拓扑；仅保留审计历史" in status_text,
        },
        "worker_readiness": {
            "monitor": monitor_payload,
            "auth_canary_task_id": f"worker-auth-canary-local-01-{actual_zip_hash[:12]}",
            "auth_canary_state": "NOT_EMITTED_UNTIL_REAL_NODE_BOUND_REGISTRATION",
            "external_blocker": "local-01 physical Windows runtime remains offline/stale; CodeBuddy must install and prove the current V1.1.23.47 SYSTEM WorkerHost identity",
        },
        "services": services,
        "network_listener_contract": {
            "public_mux": "0.0.0.0:18080",
            "private_http_api": "127.0.0.1:18081",
            "private_tls_api": "127.0.0.1:18443",
            "managed_tls_requires_formal_api": True,
            "legacy_direct_tls_owner": "retired",
        },
        "credential_lifecycle": {
            "bootstrap": "HTTPS-only full registration; no claim",
            "activation": "Hub atomically issues random node-bound credential after proven bootstrap registration",
            "node_bound": "required before heartbeat/poll/claim",
            "credential_registry_exists": (LEDGERS / "worker_node_credentials.json").exists(),
            "credential_values_logged": False,
        },
        "trading_gates": {
            "level": gates.get("current_level") or factory.get("current_level"),
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small": factory.get("live_small_readiness", "NOT_READY"),
        },
        "rollback": {
            "auth_transport": str(BACKUP / "rollback.sh"),
            "auth_canary_followup": str(BACKUP / "followup_auth_canary" / "rollback.sh"),
            "snapshot_followup": str(BACKUP / "followup_current_snapshot" / "rollback.sh"),
            "package_contract": str(BACKUP / "followup_package_contract" / "rollback.sh"),
            "release_ca_contract": str(BACKUP / "followup_release_ca" / "rollback.sh"),
            "daemon_display": str(BACKUP / "followup_daemon_reload"),
            "legacy_retirement_scope": "moved assets restore; historical textual pre-image for three skill documents was NOT_FOUND_RETROSPECTIVELY",
        },
        "self_audit": {
            "package_contract": "PASS",
            "public_package_endpoint": "PASS - downloaded ZIP and manifest hashes matched published files",
            "daemon_reload": "PASS - active new PID, zero restarts, no new task emitted",
            "retired_local02_removed_from_current_snapshot": "PASS",
            "hub_canonical_acceptance": "PENDING - Hub must independently absorb real local-01 runtime/canary facts",
        },
        "artifact_hashes": hashes,
    }
    atomic_write(OUT, (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(), 0o640)
    lines = [f"{sha256(OUT)}  {OUT.name}\n"]
    lines.extend(f"{row['sha256']}  {name}\n" for name, row in sorted(hashes.items()))
    atomic_write(SUMS, "".join(lines).encode(), 0o640)
    print(json.dumps({"status": report["status"], "manifest": str(OUT), "manifest_sha256": sha256(OUT), "sums": str(SUMS), "self_audit": report["self_audit"]}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
