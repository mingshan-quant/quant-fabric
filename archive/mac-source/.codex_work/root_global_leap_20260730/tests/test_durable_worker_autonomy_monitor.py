#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def load(path: Path):
    spec = importlib.util.spec_from_file_location("durable_worker_monitor_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    module = load(Path(sys.argv[1]))
    root = Path(tempfile.mkdtemp(prefix="qf-durable-worker-monitor-"))
    module.EVIDENCE_INBOX = root
    desired = {
        "worker_version": "V1.1.23.46",
        "package_hash": "package-v46",
        "source_hash": "source-v46",
    }
    start = datetime.now(timezone.utc) - timedelta(minutes=4)
    end = start + timedelta(minutes=3)
    task_id = "lease-local-01"
    tasks = [{
        "task_id": task_id,
        "task_type": "worker_lease_continuity_canary",
        "target_node": "local-01",
        "status": "completed",
        "claimed_at": start.isoformat(),
        "completed_at": end.isoformat(),
        "result_fence_status": "lease_fence_match",
        "lease_renewed_at": (start + timedelta(minutes=2)).isoformat(),
    }]
    heartbeats = [
        {
            "node_id": "local-01",
            "timestamp": (start + timedelta(seconds=offset)).isoformat(),
            "runtime_instance_id": "runtime-1",
            "runtime_pid": 101,
            "runtime_source_hash": "source-v46",
        }
        for offset in (30, 90, 150)
    ]
    evidence_name = "lease.json"
    (root / evidence_name).write_text(json.dumps({
        "status_ok": True,
        "runtime_source_hashes": ["source-v46"],
        "current_task_consistent": True,
    }), encoding="utf-8")
    evidence_rows = [{
        "task_id": task_id,
        "evidence_type": "worker_lease_continuity",
        "stored_as": evidence_name,
    }]
    proof = module.lease_canary_proof(
        "local-01", tasks, heartbeats, evidence_rows, desired
    )
    assert proof["pass"] is True, proof

    heartbeat = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "worker_version": "1.1.23.46",
        "package_hash": "package-v46",
        "runtime_source_hash": "source-v46",
        "canonical_authoritative": True,
        "startup_owner": "task_scheduler_worker_host",
        "credential_scope": "node_bound_legacy",
        "credential_id": "credential-local-01",
    }
    worker = module.worker_state("local-01", heartbeat, desired, {})
    assert worker["node_bound_credential_proven"] is True
    update = module.update_proof(
        "local-01",
        [],
        [],
        worker,
        desired,
        {
            "status": "RESOLVED",
            "resolution_reason": "canonical supervisor recovery proved owner=task_scheduler_worker_host",
            "source_task_id": "old-update",
        },
    )
    assert update["administrative_recovery_proved"] is True
    assert update["completed_only_after_runtime_proof"] is True

    module.NODE_STATE = root / "latest_node_state.json"
    module.NODE_STATE.write_text(json.dumps({
        "workers": {
            "local-01": heartbeat,
        },
    }), encoding="utf-8")
    raw_unproved = {
        **heartbeat,
        "package_hash": "",
        "canonical_authoritative": False,
    }
    observations = module.current_worker_observations([
        {"node_id": "local-01", **raw_unproved},
        {"node_id": "local-02", **raw_unproved},
    ])
    assert observations["local-01"]["package_hash"] == "package-v46"
    assert observations["local-01"]["canonical_authoritative"] is True
    assert observations["local-01"]["_identity_source"] == "latest_node_state"
    assert observations["local-02"]["package_hash"] == ""
    assert observations["local-02"]["_identity_source"] == "heartbeats_jsonl_fallback"
    print({
        "status": "PASS",
        "lease_evidence_list_semantics": True,
        "derived_node_credential_isolation": True,
        "admin_recovery_counts_as_update_proof": True,
        "canonical_current_identity_source": True,
    })


if __name__ == "__main__":
    main()
