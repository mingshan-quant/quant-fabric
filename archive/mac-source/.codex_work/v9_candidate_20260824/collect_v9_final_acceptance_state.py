#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Collect a bounded, read-only final V9 acceptance state."""

from __future__ import annotations

import hashlib
import hmac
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
ACTIVATED_AT = datetime.fromisoformat("2026-08-24T15:50:55.301892+00:00")
ROOT_ACCEPTANCE = ROOT / "15_hub_acceptance/955005a263f9e9d550d0fd6f0128c7738ced989694aec07241f5fdc756e510c9.5190a19333e843819a810950c335bfba.json"
SUPPLEMENT_ACCEPTANCE = ROOT / "15_hub_acceptance/1684f57f5cd24fc7b9d240e19abd7b10e76534067a33bdec7cd389e7e59d3f68.814cd28031a7481591e8db46f3e0927a.json"
OUTPUT = REPORTS / "v9_final_acceptance_state_20260825.json"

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


def signing_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        {key: value for key, value in payload.items() if key != "signature"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def acceptance_state(path: Path, key: bytes) -> dict[str, Any]:
    payload = read_json(path)
    expected = hmac.new(key, signing_payload(payload), hashlib.sha256).hexdigest()
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "delivery_id": payload.get("delivery_id"),
        "delivery_identity": payload.get("delivery_identity"),
        "decision": payload.get("decision"),
        "reviewed_at": payload.get("reviewed_at"),
        "signature_valid": hmac.compare_digest(expected, str(payload.get("signature"))),
    }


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
            "UnitFileState",
        ],
        text=True,
        timeout=15,
    )
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def api_health(url: str) -> dict[str, Any]:
    context = ssl._create_unverified_context() if url.startswith("https:") else None
    with urllib.request.urlopen(url, timeout=10, context=context) as response:
        return json.loads(response.read().decode("utf-8"))


def tasks_since_activation() -> list[dict[str, Any]]:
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
    rows: list[dict[str, Any]] = []
    for row in latest.values():
        raw = row.get("created_at") or row.get("timestamp")
        try:
            created = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if created >= ACTIVATED_AT:
            rows.append(
                {
                    "task_id": row.get("task_id"),
                    "task_type": row.get("task_type"),
                    "status": row.get("status"),
                    "created_at": created.isoformat(),
                }
            )
    return sorted(rows, key=lambda row: str(row["created_at"]))


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def host_resources() -> dict[str, Any]:
    memory: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, value = line.split(":", 1)
        memory[key] = int(value.strip().split()[0]) * 1024
    stat = os.statvfs(ROOT)
    used_blocks = stat.f_blocks - stat.f_bfree
    user_unavailable_blocks = stat.f_blocks - stat.f_bavail
    return {
        "load_average": list(os.getloadavg()),
        "memory_available_bytes": memory.get("MemAvailable"),
        "swap_used_bytes": (memory.get("SwapTotal") or 0) - (memory.get("SwapFree") or 0),
        "disk_available_bytes": stat.f_bavail * stat.f_frsize,
        "disk_raw_blocks_used_percent": round(100.0 * used_blocks / stat.f_blocks, 2),
        "disk_df_user_visible_used_percent": round(
            100.0 * user_unavailable_blocks / stat.f_blocks, 2
        ),
    }


def main() -> int:
    now = datetime.now(timezone.utc)
    active = load_active_root(ROOT)
    node_state = read_json(LEDGERS / "latest_node_state.json")
    worker = (node_state.get("workers") or {}).get("local-01") or {}
    worker_time = parse_time(worker.get("latest_observation_timestamp"))
    controller = read_json(REPORTS / "v81_information_gain_latest.json")
    market = read_json(LEDGERS / "usdm_microstructure_1h_state.json")
    gateway = read_json(ROOT / "09_configs/hermes/gateway_state.json")
    daemon = read_json(LEDGERS / "self_operating_daemon/heartbeat.json")
    key = (ROOT / "09_configs/canonical_delivery_acceptance.key").read_text(encoding="utf-8").strip().encode()
    cooldowns = {}
    for metric, value in (market.get("rate_limit_cooldowns") or {}).items():
        until_ms = int((value or {}).get("blocked_until_ms") or 0)
        cooldowns[metric] = {
            **dict(value),
            "blocked_until": datetime.fromtimestamp(until_ms / 1000, timezone.utc).isoformat() if until_ms else None,
            "open_at_observation": until_ms > int(now.timestamp() * 1000),
        }
    services = {
        name: systemd_state(name)
        for name in (
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "cloud-hub-worker-transport-mux.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "hermes-dashboard-cloud-hub.service",
        )
    }
    payload = {
        "schema_version": "quant_fabric_v9_final_acceptance_state_v1",
        "observed_at_utc": now.isoformat(),
        "observed_at_bjt": now.astimezone().isoformat(),
        "active_root": active,
        "active_topology": (active.get("pointer") or {}).get("active_topology"),
        "retired_worker_nodes": node_state.get("retired_worker_nodes_excluded"),
        "canonical_acceptance": {
            "root": acceptance_state(ROOT_ACCEPTANCE, key),
            "post_activation_supplement": acceptance_state(SUPPLEMENT_ACCEPTANCE, key),
        },
        "canonical_kernel": kernel_status(ROOT),
        "services": services,
        "api_health": {
            "http": api_health("http://127.0.0.1:18081/health"),
            "tls": api_health("https://127.0.0.1:18443/health"),
        },
        "gateway": {
            "code_version": gateway.get("code_version"),
            "code_sha": gateway.get("code_sha"),
            "gateway_state": gateway.get("gateway_state"),
            "platforms": gateway.get("platforms"),
        },
        "local_01": {
            key_name: worker.get(key_name)
            for key_name in (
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
            )
        },
        "local_01_heartbeat_age_seconds": round((now - worker_time).total_seconds(), 3) if worker_time else None,
        "local_01_capability_count": len(worker.get("capabilities") or []),
        "daemon_heartbeat": daemon,
        "tasks_created_since_v9_activation": tasks_since_activation(),
        "information_gain_controller": {
            key_name: controller.get(key_name)
            for key_name in ("status", "updated_at", "dataset_changed", "wake", "last_fast_screen")
        },
        "microstructure_input": {
            "fetched_at": market.get("fetched_at"),
            "total_row_count": market.get("total_row_count"),
            "append_count": market.get("append_count"),
            "refresh_mode": market.get("refresh_mode"),
            "all_assets_historical_input_ready": market.get("all_assets_historical_input_ready"),
            "rate_limit_cooldowns": cooldowns,
            "fetch_errors": market.get("fetch_errors"),
            "archive_errors": market.get("archive_errors"),
            "archive_repair_dates": market.get("archive_repair_dates"),
            "asset_state": market.get("asset_state"),
            "current_snapshot_is_not_historical_evidence": market.get("current_snapshot_is_not_historical_evidence"),
            "live_forbidden": market.get("live_forbidden"),
        },
        "trading_evidence": (active.get("pointer") or {}).get("trading_evidence"),
        "engineering_autonomy": (active.get("pointer") or {}).get("engineering_autonomy"),
        "operating_state": (active.get("pointer") or {}).get("operating_state"),
        "resources": host_resources(),
        "independent_review": {
            "path": "/opt/quant-fabric/04_reports/v9_hermes_post_activation_runtime_integrity_review_20260825.json",
            "sha256": sha256_file(REPORTS / "v9_hermes_post_activation_runtime_integrity_review_20260825.json"),
            "usage": read_json(REPORTS / "v9_hermes_post_activation_runtime_integrity_review_usage_20260825.json"),
        },
        "claims": {
            "v9_active_and_independently_accepted": True,
            "post_activation_runtime_integrity_canonically_accepted": True,
            "new_framework_added": False,
            "worker_package_changed": False,
            "economic_alpha_created": False,
            "trading_gate_changed": False,
            "hermes_state_integrity_pass": False,
        },
    }
    atomic_json(OUTPUT, payload)
    print(json.dumps({"status": "COLLECTED", "path": str(OUTPUT), "observed_at": now.isoformat()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
