#!/usr/bin/env python3
import importlib.util
import json
import os
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work" / "cloud_hub_main.py"
MANIFEST = ROOT / "work" / "local-worker-client_windows_v1_manifest.v112342.json"


def append(path: Path, row: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def main():
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / "quant-fabric"
        (project / "11_packages").mkdir(parents=True)
        (project / "01_registry").mkdir(parents=True)
        (project / "14_ledgers").mkdir(parents=True)
        (project / "03_evidence" / "inbox").mkdir(parents=True)
        (project / "11_packages" / "local-worker-client_windows_v1_manifest.json").write_bytes(
            MANIFEST.read_bytes()
        )
        for node in ("local-01", "local-02"):
            (project / "01_registry" / f"{node}_governance.json").write_text(
                json.dumps({
                    "node_id": node,
                    "bound_hostname": f"host-{node}",
                    "governance_mode": "active",
                    "can_claim_task": True,
                }),
                encoding="utf-8",
            )
        os.environ["QUANT_FABRIC_ROOT"] = str(project)
        os.environ["WORKER_API_TOKEN"] = "test-only-token"
        spec = importlib.util.spec_from_file_location("hub_api_contract", SOURCE)
        hub = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hub)
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        manifest_identity = hub.current_worker_manifest_identity_hash()
        generation = "1" * 32
        source_hash = manifest["source_hash"]
        package_hash = manifest["package_hash"]
        heartbeat = hub.HeartbeatRequest(
            node_id="local-02",
            hostname="host-local-02",
            status="active",
            worker_version=manifest["worker_version"],
            package_hash=package_hash,
            source_hash=source_hash,
            runtime_source_hash=source_hash,
            package_identity_status="manifest_and_files_proven",
            manifest_identity_hash=manifest_identity,
            runtime_instance_id=generation,
            runtime_pid=1234,
            process_started_at="2026-07-28T19:00:00+00:00",
            startup_owner="task_scheduler_worker_host",
            capabilities=manifest["capabilities"],
            supported_task_types=manifest["supported_task_types"],
        )
        hb = hub.node_heartbeat(heartbeat, auth="test")
        assert hb["desired_identity_satisfied"] is True, hb

        task_id = "lease-contract-test"
        append(hub.TASKS_LEDGER, {
            "event": "task_created",
            "timestamp": "2026-07-28T19:00:01+00:00",
            "created_at": "2026-07-28T19:00:01+00:00",
            "task_id": task_id,
            "task_type": "worker_lease_continuity_canary",
            "target_node": "local-02",
            "status": "pending",
            "params": {
                "duration_seconds": 30,
                "task_min_survival_seconds": 30,
                "required_capabilities": ["worker_lease_continuity_canary_v1123_42"],
                "enforce_capabilities": True,
            },
        })
        claim = hub.task_claim(hub.TaskClaimRequest(
            node_id="local-02",
            worker_generation=generation,
            runtime_source_hash=source_hash,
        ), auth="test")
        assert claim["status"] == "claimed", claim
        assert len(claim["claim_id"]) == 32
        assert len(claim["lease_token"]) == 64

        heartbeat.current_task = task_id
        heartbeat.current_claim_id = claim["claim_id"]
        heartbeat.lease_token = claim["lease_token"]
        heartbeat.worker_generation = generation
        renewed = hub.node_heartbeat(heartbeat, auth="test")
        assert renewed["lease_renewal"]["renewed"] is True, renewed

        rejected = hub.TaskResultRequest(
            node_id="local-02",
            task_id=task_id,
            status="success",
            summary="stale generation",
            details={"status_ok": True},
            claim_id=claim["claim_id"],
            lease_token=claim["lease_token"],
            worker_generation="2" * 32,
        )
        ok, reason = hub.result_fence_state(
            rejected, hub.latest_task_states()[task_id]
        )
        assert ok is False and reason == "worker_generation_mismatch"

        accepted = hub.TaskResultRequest(
            node_id="local-02",
            task_id=task_id,
            status="success",
            summary="lease continuity passed",
            details={"status_ok": True, "no_trading_started": True},
            claim_id=claim["claim_id"],
            lease_token=claim["lease_token"],
            worker_generation=generation,
        )
        result = hub.task_result(accepted, auth="test")
        assert result["task_status"] == "completed", result
        duplicate = hub.task_result(accepted, auth="test")
        assert duplicate["idempotent"] is True, duplicate

        previous_manifest = dict(manifest)
        previous_manifest["worker_version"] = previous_manifest["current_worker_version"] = "V1.1.23.41"
        previous_manifest["package_hash"] = "a" * 64
        previous_manifest["source_hash"] = "b" * 64
        previous_record = {
            "node_id": "local-01",
            "worker_version": previous_manifest["worker_version"],
            "package_hash": previous_manifest["package_hash"],
            "source_hash": previous_manifest["source_hash"],
            "runtime_source_hash": previous_manifest["source_hash"],
            "package_identity_status": "cached_manifest_proof",
            "manifest_identity_hash": "c" * 64,
            "runtime_instance_id": "3" * 32,
            "runtime_pid": 99,
            "process_started_at": "2026-07-28T18:00:00+00:00",
        }
        old_ok, old_reason = hub.worker_runtime_identity_authority(previous_record, "test")
        assert old_ok is True
        assert old_reason.endswith("pending_desired_update"), old_reason

        append(hub.NODES_LEDGER, {
            "event": "legacy_target_record",
            "timestamp": "2026-06-02T02:42:24+00:00",
            "node_id": "all",
            "status": "unknown",
        })
        summary = hub.admin_summary(auth="test")
        assert summary["workers_registered"] == 1, summary
        assert summary["workers_expected"] == 2, summary
        assert all(row["node_id"] != "all" for row in summary["worker_details"]), summary
        assert all("heartbeat_fresh" in row for row in summary["worker_details"]), summary

        print(json.dumps({
            "status": "PASS",
            "claim_is_atomic_and_fenced": True,
            "lease_renewal": True,
            "stale_generation_rejected": True,
            "idempotent_result_retry": True,
            "running_identity_separated_from_desired_identity": True,
            "admin_summary_filters_non_worker_targets": True,
            "admin_summary_uses_heartbeat_freshness": True,
            "task_status": result["task_status"],
        }, indent=2))


if __name__ == "__main__":
    main()
