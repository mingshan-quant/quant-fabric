#!/usr/bin/env python3
"""Regression test for canonical worker identity authority."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
from pathlib import Path


SOURCE = Path(__file__).with_name("cloud_hub_api_main.py")


def append(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="qf-registration-authority-") as raw_root:
        root = Path(raw_root)
        os.environ["QUANT_FABRIC_ROOT"] = str(root)
        registry = root / "01_registry"
        registry.mkdir(parents=True)
        (registry / "local-01_governance.json").write_text(
            json.dumps({
                "bound_hostname": "trusted-host",
                "governance_mode": "enabled",
                "can_claim_task": True,
            }),
            encoding="utf-8",
        )

        spec = importlib.util.spec_from_file_location("cloud_hub_api_registration_test", SOURCE)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        proven = {
            "event": "node_register",
            "node_id": "local-01",
            "hostname": "trusted-host",
            "worker_version": "V1.1.23.38",
            "package_hash": "a" * 64,
            "capabilities": ["doctor"],
            "supported_task_types": ["worker_doctor"],
            "timestamp": "2026-07-26T00:00:00+00:00",
        }
        degraded = {
            "event": "node_register",
            "node_id": "local-01",
            "hostname": "local-01",
            "worker_version": "v1",
            "package_hash": "",
            "capabilities": [],
            "supported_task_types": [],
            "timestamp": "2026-07-26T00:01:00+00:00",
        }
        heartbeat = {
            "event": "heartbeat",
            "node_id": "local-01",
            "worker_version": "V1.1.23.38",
            "package_hash": "a" * 64,
            "capabilities": ["doctor"],
            "supported_task_types": ["worker_doctor"],
            "current_task": "",
            "timestamp": "2026-07-26T00:02:00+00:00",
        }
        degraded_heartbeat = {
            "event": "heartbeat",
            "node_id": "local-01",
            "worker_version": "",
            "package_hash": "",
            "capabilities": [],
            "supported_task_types": [],
            "status": "idle",
            "cpu_percent": 7.5,
            "current_task": "",
            "timestamp": "2026-07-26T00:03:00+00:00",
        }
        append(module.NODES_LEDGER, proven)
        append(module.NODES_LEDGER, degraded)
        append(module.HEARTBEATS_LEDGER, heartbeat)
        append(module.HEARTBEATS_LEDGER, degraded_heartbeat)

        assert module.node_registration_authority(proven) == (
            True,
            "worker_package_identity_proven",
        )
        accepted, reason = module.node_registration_authority(degraded)
        assert not accepted and reason == "governance_hostname_mismatch"
        workers = module.build_latest_node_state_from_ledgers()
        current = workers["local-01"]
        assert current["hostname"] == "trusted-host", current
        assert current["worker_version"] == "V1.1.23.38", current
        assert current["package_hash"] == "a" * 64, current
        assert current["capabilities"] == ["doctor"], current
        assert current["current_task"] == "", current
        assert current["cpu_percent"] == 7.5, current
        assert current["timestamp"] == "2026-07-26T00:03:00+00:00", current
        assert current["latest_observation_authoritative"] is False, current
        assert module.heartbeat_identity_authority(heartbeat) == (
            True,
            "heartbeat_worker_package_identity_proven",
        )
        accepted, reason = module.heartbeat_identity_authority(degraded_heartbeat)
        assert not accepted and reason == "heartbeat_worker_version_unproven"
        module.PACKAGE_DIR.mkdir(parents=True, exist_ok=True)
        package = module.PACKAGE_DIR / "local-worker-client_windows_v1.zip"
        package.write_bytes(b"deterministic-small-worker-package")
        (module.PACKAGE_DIR / "local-worker-client_windows_v1_manifest.json").write_text(
            json.dumps({
                "current_worker_version": "V1.1.23.39",
                "package_hash": "b" * 64,
                "source_hash": "c" * 64,
                "package_size_bytes": package.stat().st_size,
                "download_url": "https://example.invalid/package.zip",
                "large_unused_field": "x" * 5000,
            }),
            encoding="utf-8",
        )
        response = module.package_download(package.name)
        assert response.body == package.read_bytes()
        assert response.headers["content-length"] == str(package.stat().st_size)
        assert response.headers["x-content-sha256"]
        update_response = module.package_download(
            "local-worker-client_windows_v1_update_manifest.json"
        )
        update_manifest = json.loads(update_response.body)
        assert update_manifest["worker_version"] == "V1.1.23.39"
        assert update_manifest["package_hash"] == "b" * 64
        assert len(update_response.body) < 1024
        assert update_response.headers["x-derived-from"] == (
            "local-worker-client_windows_v1_manifest.json"
        )
        print("PASS registration authority preserves proven canonical identity")


if __name__ == "__main__":
    main()
