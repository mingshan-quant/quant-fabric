#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from fastapi import HTTPException


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def expect_http(status: int, callback) -> None:
    try:
        callback()
    except HTTPException as exc:
        assert exc.status_code == status, exc
    else:
        raise AssertionError(f"expected HTTP {status}")


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="qf-node-auth-"))
    os.environ["QUANT_FABRIC_ROOT"] = str(root)
    os.environ["WORKER_API_TOKEN"] = "m" * 64
    os.environ["WORKER_SHARED_TOKEN_ACCEPT"] = "1"
    os.environ["WORKER_DERIVED_NODE_TOKEN_ACCEPT"] = "1"
    os.environ["WORKER_HTTPS_BASE_URL"] = "https://47.239.19.85:18443"
    registry = root / "worker_node_credentials.json"
    node_tokens = {"local-01": "a" * 64, "local-02": "b" * 64}
    registry.write_text(json.dumps({
        "nodes": {
            node: {
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "credential_id": hashlib.sha256(token.encode()).hexdigest()[:16],
            }
            for node, token in node_tokens.items()
        }
    }))
    os.environ["WORKER_NODE_CREDENTIALS_FILE"] = str(registry)
    package_dir = root / "11_packages"
    package_dir.mkdir(parents=True)
    (package_dir / "cloud_hub_worker_ca.pem").write_bytes(b"test-ca")
    api = load("qf_cloud_hub_auth_test", Path(sys.argv[1]))
    worker = load("qf_worker_auth_test", Path(sys.argv[2]))

    local01 = node_tokens["local-01"]
    local02 = node_tokens["local-02"]
    assert local01 != local02
    legacy01 = worker.derive_node_bound_token(
        api.WORKER_API_TOKEN, "local-01"
    )

    principal01 = api.verify_token(f"Bearer {local01}")
    assert principal01["scope"] == "node_bound"
    assert principal01["node_id"] == "local-01"
    api.require_node_auth(principal01, "local-01")
    expect_http(403, lambda: api.require_node_auth(principal01, "local-02"))
    expect_http(403, lambda: api.require_admin_auth(principal01))

    legacy = api.verify_token(f"Bearer {legacy01}")
    assert legacy["scope"] == "node_bound_legacy"
    api.require_node_auth(legacy, "local-01")

    admin = api.verify_token(f"Bearer {api.WORKER_API_TOKEN}")
    assert api.require_node_auth(admin, "local-01")["scope"] == "bootstrap_shared"
    api.WORKER_SHARED_TOKEN_ACCEPT = False
    expect_http(403, lambda: api.require_node_auth(admin, "local-01"))
    api.require_admin_auth(admin)
    api.WORKER_DERIVED_NODE_TOKEN_ACCEPT = False
    expect_http(401, lambda: api.verify_token(f"Bearer {legacy01}"))
    assert api.verify_token(f"Bearer {local01}")["scope"] == "node_bound"

    contract = api.worker_auth_response(principal01, "local-01")
    assert contract["secure_transport"]["required"] is True
    assert contract["secure_transport"]["ca_sha256"] == hashlib.sha256(b"test-ca").hexdigest()

    failed_task = {
        "task_id": "worker-self-update-local-02-001-003",
        "target_node": "local-02",
        "task_type": "worker_self_update",
        "status": "failed",
        "completed_at": "2026-07-29T18:53:58+00:00",
        "params": {
            "target_worker_version": "1.1.23.46",
            "package_hash": "package-v46",
        },
    }
    api.latest_result_for_task_light = lambda *_: {
        "details": {
            "error": "persistent supervisor install failed: elevation required"
        }
    }
    intervention = api.self_update_admin_intervention(
        "local-02",
        "1.1.23.46",
        "package-v46",
        {failed_task["task_id"]: failed_task},
    )
    assert intervention["status"] == "ADMIN_RECOVERY_REQUIRED"
    assert intervention["classification"] == "persistent_supervisor_install_failed"
    assert api.record_worker_upgrade_intervention(intervention) is True
    assert api.record_worker_upgrade_intervention(intervention) is False
    intervention_state = json.loads(
        api.WORKER_UPGRADE_INTERVENTION_STATE.read_text(encoding="utf-8")
    )
    assert intervention_state["nodes"]["local-02"]["status"] == (
        "ADMIN_RECOVERY_REQUIRED"
    )
    carried = api.persisted_worker_upgrade_intervention(
        "local-02", "1.1.23.47", "package-v47"
    )
    assert carried["status"] == "ADMIN_RECOVERY_REQUIRED"
    assert carried["target_package_hash"] == "package-v47"
    api.latest_node_record = lambda *_: {
        "worker_version": "1.1.23.47",
        "package_hash": "package-v47",
        "runtime_source_hash": "source-v47",
        "startup_owner": "system_watchdog",
    }
    proved, _ = api.worker_admin_recovery_proved(
        "local-02", "1.1.23.47", "package-v47", "source-v47"
    )
    assert proved is False
    api.latest_node_record = lambda *_: {
        "worker_version": "1.1.23.47",
        "package_hash": "package-v47",
        "runtime_source_hash": "source-v47",
        "startup_owner": "task_scheduler_worker_host",
    }
    proved, _ = api.worker_admin_recovery_proved(
        "local-02", "1.1.23.47", "package-v47", "source-v47"
    )
    assert proved is True

    pending_task = {
        "task_id": "daemon-manifest-check-selfupdate-local-01-v46",
        "target_node": "local-01",
        "task_type": "worker_self_update",
        "status": "pending_activation",
        "completed_at": "2026-07-29T18:51:15+00:00",
        "params": {
            "target_version": "V1.1.23.46",
            "package_sha256": "package-v46",
        },
    }
    assert api.self_update_task_target(pending_task) == (
        "1.1.23.46", "package-v46"
    )
    api.latest_result_for_task_light = lambda *_: {
        "details": {
            "supervisor_contract": {
                "durability_level": "USER_STARTUP_FALLBACK",
                "parsed_result": {"reason": "拒绝访问。"},
            }
        }
    }
    fallback_intervention = api.self_update_admin_intervention(
        "local-01",
        "1.1.23.46",
        "package-v46",
        {pending_task["task_id"]: pending_task},
    )
    assert fallback_intervention["status"] == "ADMIN_RECOVERY_REQUIRED"
    assert fallback_intervention["source_task_id"] == pending_task["task_id"]
    assert fallback_intervention["classification"] in {
        "persistent_supervisor_admin_required", "administrator_access_denied"
    }

    print({
        "status": "PASS",
        "node_tokens_distinct": True,
        "cross_node_rejected": True,
        "worker_admin_rejected": True,
        "shared_cutover_fail_closed": True,
        "legacy_derived_cutover_fail_closed": True,
        "random_registry_credential_survives_cutover": True,
        "pinned_tls_contract": True,
        "admin_failure_retry_storm_blocked": True,
        "pending_activation_fallback_fail_closed": True,
        "admin_intervention_survives_package_change": True,
        "admin_intervention_requires_canonical_runtime_proof": True,
    })


if __name__ == "__main__":
    main()
