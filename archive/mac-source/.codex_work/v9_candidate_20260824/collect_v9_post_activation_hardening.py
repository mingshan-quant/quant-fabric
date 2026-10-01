#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Collect post-activation runtime-integrity evidence without mutating control state."""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
BACKUP = ROOT / "08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z"
PREIMAGE = BACKUP / "sqlite_runtime_preimage"
PREFIX = "v9_post_activation_runtime_integrity_20260825"
ACTIVATED_AT = datetime.fromisoformat("2026-08-24T15:50:55.301892+00:00")

sys.path.insert(0, str(ROOT / "10_scripts"))
from active_root_contract import load_active_root  # noqa: E402
from v8_canonical_kernel import status as kernel_status  # noqa: E402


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


def tree_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    for item in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        relative = item.relative_to(path).as_posix()
        digest.update(relative.encode("utf-8") + b"\0")
        if item.is_symlink():
            digest.update(b"L" + os.readlink(item).encode("utf-8") + b"\0")
        elif item.is_file():
            digest.update(b"F" + sha256_file(item).encode("ascii") + b"\0")
        elif item.is_dir():
            digest.update(b"D\0")
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o640)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def systemd_state(service: str) -> dict[str, str]:
    output = subprocess.check_output(
        [
            "systemctl",
            "show",
            service,
            "-p",
            "Id",
            "-p",
            "ActiveState",
            "-p",
            "SubState",
            "-p",
            "MainPID",
            "-p",
            "NRestarts",
            "-p",
            "ActiveEnterTimestamp",
            "-p",
            "UnitFileState",
        ],
        text=True,
        timeout=15,
    )
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def interpreter_identity(python: Path) -> dict[str, str]:
    code = (
        "import json,sqlite3,sys;"
        "print(json.dumps({'python':sys.version,'sqlite':sqlite3.sqlite_version," 
        "'executable':sys.executable,'prefix':sys.prefix},sort_keys=True))"
    )
    return json.loads(subprocess.check_output([str(python), "-c", code], text=True))


def api_health(url: str) -> dict[str, Any]:
    context = ssl._create_unverified_context() if url.startswith("https:") else None
    with urllib.request.urlopen(url, timeout=10, context=context) as response:
        return json.loads(response.read().decode("utf-8"))


def latest_tasks() -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    with (LEDGERS / "tasks.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            task_id = str(row.get("task_id") or "")
            if task_id:
                latest[task_id] = row
    output = []
    for row in latest.values():
        try:
            created = datetime.fromisoformat(
                str(row.get("created_at") or row.get("timestamp")).replace("Z", "+00:00")
            )
        except (TypeError, ValueError):
            continue
        if created >= ACTIVATED_AT:
            output.append(
                {
                    "task_id": row.get("task_id"),
                    "task_type": row.get("task_type"),
                    "status": row.get("status"),
                    "created_at": created.isoformat(),
                }
            )
    return sorted(output, key=lambda row: str(row["created_at"]))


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


def artifact(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "exists": path.is_file(),
        "bytes": path.stat().st_size if path.is_file() else None,
        "sha256": sha256_file(path) if path.is_file() else None,
    }


def main() -> int:
    observed = datetime.now(timezone.utc).isoformat()
    active = load_active_root(ROOT)
    node = read_json(LEDGERS / "latest_node_state.json")
    worker = (node.get("workers") or {}).get("local-01") or {}
    daemon_heartbeat = read_json(LEDGERS / "self_operating_daemon/heartbeat.json")
    daemon_state = read_json(LEDGERS / "self_operating_daemon/state.json")
    gateway = read_json(ROOT / "09_configs/hermes/gateway_state.json")
    controller = read_json(REPORTS / "v81_information_gain_latest.json")
    quick_check = read_json(
        REPORTS / "v9_hermes_state_preimage_quick_check_20260825.status.json"
    )

    service_names = [
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "cloud-hub-worker-transport-mux.service",
        "quant-fabric-self-operating-daemon.service",
        "hermes-gateway-cloud-hub.service",
        "hermes-dashboard-cloud-hub.service",
    ]
    services = {name: systemd_state(name) for name in service_names}
    p0 = {
        "schema_version": "v9_post_activation_p0_v1",
        "observed_at": observed,
        "active_root": active,
        "active_topology": node.get("active_worker_nodes"),
        "retired_worker_nodes": node.get("retired_worker_nodes_excluded"),
        "services": services,
        "api_health": {
            "http": api_health("http://127.0.0.1:18081/health"),
            "tls": api_health("https://127.0.0.1:18443/health"),
        },
        "runtime_identity": {
            "canonical_api": interpreter_identity(
                ROOT / "06_services/cloud-hub-api/venv/bin/python"
            ),
            "hermes": interpreter_identity(
                ROOT / "06_services/hermes/hermes-agent/venv/bin/python"
            ),
        },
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
                "latest_observation_timestamp",
                "cpu_percent",
                "memory_used_gb",
                "disk_free_gb",
            )
        },
        "local_01_capability_count": len(worker.get("capabilities") or []),
        "daemon_heartbeat": daemon_heartbeat,
        "value_admission_gate": daemon_state.get("value_admission_gate"),
        "tasks_created_since_v9_activation": latest_tasks(),
        "gateway": {
            "code_version": gateway.get("code_version"),
            "code_sha": gateway.get("code_sha"),
            "gateway_state": gateway.get("gateway_state"),
            "platforms": gateway.get("platforms"),
            "pid": gateway.get("pid"),
        },
        "dashboard_retirement": read_json(
            REPORTS / "v9_dashboard_retirement_20260825.json"
        ),
        "host_resources": host_resources(),
    }
    p1 = {
        "schema_version": "v9_post_activation_p1_v1",
        "observed_at": observed,
        "active_root": active,
        "canonical_kernel": kernel_status(ROOT),
        "trading_evidence": (active.get("pointer") or {}).get("trading_evidence"),
        "engineering_autonomy": (active.get("pointer") or {}).get(
            "engineering_autonomy"
        ),
        "operating_state": (active.get("pointer") or {}).get("operating_state"),
        "information_gain_controller": {
            key: controller.get(key)
            for key in ("status", "updated_at", "wake", "last_fast_screen")
        },
        "economic_contract_changed": False,
        "trading_gates_changed": False,
        "trading_authorization_changed": False,
        "root_transition_changed_by_supplement": False,
    }

    artifact_paths = [
        BACKUP / "DRY_RUN_halt_hermes_dashboard_restart_storm_20260824.json",
        BACKUP / "DRY_RUN_sqlite_wal_runtime_repair_20260825.json",
        BACKUP / "DRY_RUN_api_stable_python_runtime_20260825.json",
        BACKUP / "DRY_RUN_sqlite_preimage_compaction_20260825.json",
        BACKUP / "hermes-dashboard-cloud-hub.service.preimage",
        REPORTS / "v9_hermes_sqlite_runtime_repair_20260825.log",
        REPORTS / "v9_hermes_sqlite_runtime_repair_correction_20260825.json",
        REPORTS / "v9_dashboard_retirement_20260825.json",
        REPORTS / "v9_api_sqlitefixed_candidate_health_20260825.json",
        REPORTS / "v9_api_shared_runtime_candidate_health_20260825.json",
        REPORTS / "v9_api_sqlite_runtime_cutover_20260825.json",
        PREIMAGE / "api_requirements.freeze.txt",
        PREIMAGE / "v8_canonical_core_before_runtime_cutover.sqlite3",
        PREIMAGE / "canonical_stopped_preimage/v8_canonical_core.sqlite3",
        BACKUP / "cutover_api_sqlite_runtime_20260825.sh",
        BACKUP / "rollback_v9_sqlite_runtime_hardening_20260825.sh",
        REPORTS / "v9_hermes_state_preimage_quick_check_20260825.json",
        REPORTS / "v9_hermes_state_preimage_quick_check_20260825.status.json",
        REPORTS / "v9_sqlite_preimage_compaction_result_20260825.json",
    ]
    p2 = {
        "schema_version": "v9_post_activation_p2_v1",
        "observed_at": observed,
        "artifacts": {str(path): artifact(path) for path in artifact_paths},
        "runtime_tree_hashes": {
            "hub_shared_python": tree_sha256(
                ROOT
                / "06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205"
            ),
            "api_live_venv": tree_sha256(
                ROOT / "06_services/cloud-hub-api/venv"
            ),
            "api_preimage_venv": tree_sha256(PREIMAGE / "api_venv_sqlite3504"),
            "hermes_live_venv": tree_sha256(
                ROOT
                / "06_services/hermes/hermes-agent-v0.20.5-20260822T045623Z/venv"
            ),
            "hermes_preimage_venv": tree_sha256(PREIMAGE / "hermes_v0205_venv"),
        },
        "database_checks": {
            "canonical": kernel_status(ROOT),
            "hermes_state_preimage": quick_check,
        },
        "rollback": {
            "root": str(BACKUP / "rollback_v9_root_to_v81.py"),
            "v9_runtime": str(BACKUP / "rollback_v9_runtime_patch_to_v81.sh"),
            "sqlite_runtime": str(
                BACKUP / "rollback_v9_sqlite_runtime_hardening_20260825.sh"
            ),
            "runtime_preimages_present": (
                (PREIMAGE / "api_venv_sqlite3504").is_dir()
                and (PREIMAGE / "hermes_v0205_venv").is_dir()
            ),
            "live_destructive_rollback_not_invoked": True,
        },
        "new_service_count": 0,
        "retired_broken_service_count": 1,
        "new_framework_count": 0,
        "worker_package_changed": False,
        "economic_contract_changed": False,
        "trading_gates_changed": False,
        "known_failure_semantics": [
            "The first local invocation of the Hermes review used a remote path as a local working directory and never reached Hub.",
            "The Hermes repair wrapper failed after successful cutover because PosixPath was not JSON serializable; append-only correction preserves both facts.",
            "Both the live and backup Hermes state quick-checks were stopped by bounded time/I/O guards; no Hermes state integrity PASS is claimed. Only the canonical QuantFabric database has a completed integrity result.",
        ],
    }
    for layer, payload in (("p0", p0), ("p1", p1), ("p2", p2)):
        atomic_json(REPORTS / f"{PREFIX}.{layer}.json", payload)
    print(json.dumps({"status": "COLLECTED", "prefix": PREFIX, "observed_at": observed}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
