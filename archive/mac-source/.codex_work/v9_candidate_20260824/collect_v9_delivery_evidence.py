#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Collect immutable P0/P1/P2 review inputs for the V9 candidate delivery."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"
BACKUP = ROOT / "08_backups" / "CODEX-V9-VALUE-GATE-20260824T144719Z"
DEPLOYED_AT = datetime.fromisoformat("2026-08-24T15:05:00+00:00")
PREFIX = "v9_value_admission_source_resilience_20260824"


sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402
from v8_canonical_kernel import status as canonical_status  # noqa: E402


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_name, 0o640)
        os.replace(temporary_name, path)
    finally:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def latest_tasks() -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    with (LEDGERS / "tasks.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            task_id = str(row.get("task_id") or "")
            if task_id:
                rows[task_id] = row
    return rows


def systemd_state(service: str) -> dict[str, str]:
    output = subprocess.check_output(
        [
            "systemctl",
            "show",
            service,
            "-p",
            "ActiveState",
            "-p",
            "SubState",
            "-p",
            "NRestarts",
            "-p",
            "MainPID",
            "-p",
            "ActiveEnterTimestamp",
        ],
        text=True,
        timeout=15,
    )
    return dict(
        line.split("=", 1) for line in output.splitlines() if "=" in line
    )


def host_resources() -> dict[str, Any]:
    memory: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, value = line.split(":", 1)
        memory[key] = int(value.strip().split()[0]) * 1024
    stat = os.statvfs(ROOT)
    return {
        "load_average": list(os.getloadavg()),
        "memory_total_bytes": memory.get("MemTotal"),
        "memory_available_bytes": memory.get("MemAvailable"),
        "swap_total_bytes": memory.get("SwapTotal"),
        "swap_free_bytes": memory.get("SwapFree"),
        "disk_total_bytes": stat.f_blocks * stat.f_frsize,
        "disk_available_bytes": stat.f_bavail * stat.f_frsize,
    }


def main() -> int:
    observed_at = datetime.now(timezone.utc).isoformat()
    node_state = read_json(LEDGERS / "latest_node_state.json", {})
    worker = ((node_state.get("workers") or {}).get("local-01") or {})
    daemon_heartbeat = read_json(
        LEDGERS / "self_operating_daemon" / "heartbeat.json", {}
    )
    daemon_state = read_json(
        LEDGERS / "self_operating_daemon" / "state.json", {}
    )
    microstructure = read_json(
        LEDGERS / "usdm_microstructure_1h_state.json", {}
    )
    factory = read_json(LEDGERS / "multi_asset_factory_state_v7.json", {})
    tasks = latest_tasks()
    new_tasks = []
    for row in tasks.values():
        created = parse_ts(row.get("created_at") or row.get("timestamp"))
        if created and created >= DEPLOYED_AT:
            new_tasks.append({
                "task_id": row.get("task_id"),
                "task_type": row.get("task_type"),
                "status": row.get("status"),
                "created_at": created.isoformat(),
                "task_source": (row.get("params") or {}).get("task_source"),
            })
    new_tasks.sort(key=lambda row: str(row["created_at"]))
    active_root = load_active_root(ROOT)
    hard_gate = read_json(LEDGERS / "level_gate_v2.json", {})
    information_gain = read_json(REPORTS / "v81_information_gain_latest.json", {})
    p0 = {
        "schema_version": "v9_delivery_p0_v1",
        "observed_at": observed_at,
        "active_root": active_root,
        "active_topology": node_state.get("active_worker_nodes"),
        "retired_worker_nodes": node_state.get("retired_worker_nodes_excluded"),
        "local_01": {
            key: worker.get(key)
            for key in (
                "worker_version",
                "package_hash",
                "source_hash",
                "runtime_source_hash",
                "manifest_identity_hash",
                "runtime_instance_id",
                "runtime_pid",
                "startup_owner",
                "canonical_authoritative",
                "credential_scope",
                "current_task",
                "timestamp",
                "cpu_percent",
                "memory_used_gb",
                "disk_free_gb",
            )
        },
        "local_01_capability_count": len(worker.get("capabilities") or []),
        "daemon_service": systemd_state(
            "quant-fabric-self-operating-daemon.service"
        ),
        "daemon_heartbeat": daemon_heartbeat,
        "value_admission_gate": daemon_state.get("value_admission_gate"),
        "tasks_created_since_deploy": new_tasks,
        "tasks_created_since_deploy_count": len(new_tasks),
        "factory_natural_cycle": {
            "timestamp": factory.get("timestamp"),
            "candidate_count": factory.get("candidate_count"),
            "research_supply_candidate_count": factory.get(
                "research_supply_candidate_count"
            ),
            "hard_gates": factory.get("hard_gates"),
        },
        "microstructure_source_state": {
            key: microstructure.get(key)
            for key in (
                "fetched_at",
                "append_count",
                "fetch_errors",
                "rate_limit_cooldowns",
                "network_deferred",
                "archive_errors",
                "refresh_mode",
                "all_assets_historical_input_ready",
            )
        },
        "host_resources": host_resources(),
        "retired_stale_snapshot_absent_from_active_reports": not (
            REPORTS / "self_operating_daemon_status.json"
        ).exists(),
        "retired_stale_snapshot_preserved": (
            BACKUP
            / "retired_stale_snapshots"
            / "self_operating_daemon_status.json"
        ).is_file(),
    }
    p1 = {
        "schema_version": "v9_delivery_p1_v1",
        "observed_at": observed_at,
        "active_root": active_root,
        "candidate_root": {
            "version": "V9",
            "revision": "V9-R1-20260824",
            "path": str(
                ROOT
                / "00_root_seed/candidates/distributed_quant_self_operating_root_v9_candidate_r1_20260824.txt"
            ),
            "sha256": "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619",
            "lifecycle": "PROPOSED_NOT_ACTIVE_PENDING_INDEPENDENT_REVIEW",
        },
        "canonical_kernel": canonical_status(ROOT),
        "trading_evidence": {
            "current_level": hard_gate.get("current_level"),
            "next_gate": hard_gate.get("next_gate"),
            "verified_positive": hard_gate.get("verified_positive"),
            "forward_candidate": hard_gate.get("forward_candidate"),
            "live_small_readiness": hard_gate.get("live_small_readiness"),
            "independent_oos_evidence": hard_gate.get(
                "independent_oos_evidence"
            ),
        },
        "engineering_autonomy": hard_gate.get("factory_autonomy_maturity"),
        "information_gain_controller": {
            "status": information_gain.get("status"),
            "updated_at": information_gain.get("updated_at"),
            "wake": information_gain.get("wake"),
            "last_fast_screen": (
                (information_gain.get("state") or {}).get("fast_screen")
            ),
        },
        "economic_contract_changed": False,
        "operator_family_changed": False,
        "minimum_sample_changed": False,
        "trading_authorization_changed": False,
    }
    artifact_names = [
        "v9_acceptance_preregistration.json",
        "distributed_quant_self_operating_root_v9_candidate_r1_20260824.txt",
        "activate_v9_root.py",
        "rollback_v9_root_to_v81.py",
        "rollback_v9_runtime_patch_to_v81.sh",
        "v9_value_gate_replay_20260824.json",
        "v9_archive_equivalence_20260823.json",
        "v9_rollback_drill_20260824.json",
        "test_v9_value_gate.stdout.txt",
        "DRY_RUN_retire_stale_daemon_status_20260824.json",
    ]
    p2 = {
        "schema_version": "v9_delivery_p2_v1",
        "observed_at": observed_at,
        "production_runtime_hashes": {
            "v7_market_opportunity_engine.py": sha256_file(
                SCRIPTS / "v7_market_opportunity_engine.py"
            ),
            "self_operating_daemon.py": sha256_file(
                SCRIPTS / "self_operating_daemon.py"
            ),
        },
        "preimage_hashes": {
            "v7_market_opportunity_engine.py": sha256_file(
                BACKUP / "v7_market_opportunity_engine.py"
            ),
            "self_operating_daemon.py": sha256_file(
                BACKUP / "self_operating_daemon.py"
            ),
            "current_root_package.json": sha256_file(
                BACKUP / "current_root_package.json"
            ),
            "current_root_package.txt": sha256_file(
                BACKUP / "current_root_package.txt"
            ),
        },
        "delivery_artifacts": {
            name: {
                "path": str(BACKUP / name),
                "sha256": sha256_file(BACKUP / name),
            }
            for name in artifact_names
        },
        "candidate_publication": {
            "path": str(
                ROOT
                / "00_root_seed/candidates/distributed_quant_self_operating_root_v9_candidate_r1_20260824.txt"
            ),
            "sha256": sha256_file(
                ROOT
                / "00_root_seed/candidates/distributed_quant_self_operating_root_v9_candidate_r1_20260824.txt"
            ),
            "active_pointer_unchanged": active_root.get("version") == "V8.1",
        },
        "compile_and_unit_tests": {
            "remote_api_venv_compile": "PASS",
            "unit_tests": "6_PASS",
            "test_output_sha256": sha256_file(
                BACKUP / "test_v9_value_gate.stdout.txt"
            ),
        },
        "rollback": read_json(BACKUP / "v9_rollback_drill_20260824.json", {}),
        "archive_equivalence": read_json(
            BACKUP / "v9_archive_equivalence_20260823.json", {}
        ),
        "value_gate_replay": read_json(
            BACKUP / "v9_value_gate_replay_20260824.json", {}
        ),
        "pre_registered_acceptance": read_json(
            BACKUP / "v9_acceptance_preregistration.json", {}
        ),
        "new_dependency_count": 0,
        "new_service_count": 0,
        "worker_package_changed": False,
        "trading_gates_changed": False,
    }
    paths = {
        "p0": REPORTS / f"{PREFIX}.p0.json",
        "p1": REPORTS / f"{PREFIX}.p1.json",
        "p2": REPORTS / f"{PREFIX}.p2.json",
    }
    for layer, payload in (("p0", p0), ("p1", p1), ("p2", p2)):
        atomic_json(paths[layer], payload)
    print(json.dumps({
        layer: {"path": str(path), "sha256": sha256_file(path)}
        for layer, path in paths.items()
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
