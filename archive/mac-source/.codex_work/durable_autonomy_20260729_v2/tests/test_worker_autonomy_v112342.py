#!/usr/bin/env python3
import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work" / "package" / "local_worker_client.py"
MANIFEST = ROOT / "work" / "local-worker-client_windows_v1_manifest.v112342.json"


def load_worker_module():
    spec = importlib.util.spec_from_file_location("worker_v112342", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def config(root: Path) -> Path:
    payload = {
        "node_id": "local-02",
        "display_name": "test worker",
        "hub_api_url": "http://127.0.0.1:9",
        "worker_api_token": "test-only-not-production",
        "work_dir": str(root / "work"),
        "evidence_dir": str(root / "evidence"),
        "log_dir": str(root / "logs"),
        "outbox_dir": str(root / "outbox"),
        "task_poll_interval_sec": 1,
    }
    path = root / "worker_config.local-02.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def main():
    module = load_worker_module()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        config_path = config(root)
        worker = module.LocalWorker(str(config_path))
        worker._fetch_worker_manifest = lambda *args, **kwargs: manifest
        identity = worker._local_package_identity(force=True)
        assert identity["package_identity_status"] == "manifest_and_files_proven", identity
        assert identity["runtime_source_hash"] == manifest["source_hash"]
        assert identity["disk_source_hash"] == manifest["source_hash"]
        assert identity["package_hash"] == manifest["package_hash"]

        newer = dict(manifest)
        newer["worker_version"] = newer["current_worker_version"] = "V9.9.9.9"
        newer["source_hash"] = "f" * 64
        newer["package_hash"] = "e" * 64
        worker._fetch_worker_manifest = lambda *args, **kwargs: newer
        worker._package_identity_cache = {}
        cached = worker._local_package_identity(force=True)
        assert cached["package_identity_status"] == "cached_manifest_proof", cached
        assert cached["package_hash"] == manifest["package_hash"]

        second = module.LocalWorker(str(config_path))
        assert worker._acquire_instance_lock() is True
        assert second._acquire_instance_lock() is False
        assert worker._dedupe_legacy_worker_processes()["destructive_action"] is False
        worker._release_instance_lock()
        assert second._acquire_instance_lock() is True
        second._release_instance_lock()

        task = {
            "task_id": "lease-continuity-test",
            "task_type": "worker_lease_continuity_canary",
            "claim_id": "claim-test",
            "lease_token": "lease-secret",
            "worker_generation": "generation-test",
            "params": {"duration_seconds": 15},
        }
        worker._write_active_task_state(task, "RUNNING_CHECKPOINT")
        restored = worker._restore_durable_task_state()
        assert restored["restored"] is True
        assert worker.config["current_task"] == task["task_id"]
        assert worker._current_claim_context["lease_token"] == "lease-secret"

    installer = (ROOT / "work" / "package" / "Install-WorkerHostScheduledTask.ps1").read_text()
    host = (ROOT / "work" / "package" / "WorkerHost.ps1").read_text()
    starter = (ROOT / "work" / "package" / "Start-QuantFabricWorker.ps1").read_text()
    assert "New-ScheduledTaskTrigger -Once" not in installer
    assert "-RepetitionInterval" not in installer
    assert "New-ScheduledTaskTrigger -Once" not in installer
    assert "MultipleInstances IgnoreNew" in installer
    assert "ExecutionTimeLimit ([TimeSpan]::Zero)" in installer
    assert "System.Threading.Mutex" in host
    assert "2>&1 | Tee-Object" in host
    assert "Install-WorkerHostScheduledTask.ps1" in starter
    assert "Start-Process" not in starter
    print(json.dumps({
        "status": "PASS",
        "worker_version": module.VERSION,
        "package_identity": "actual_source_and_manifest_files_proven",
        "cached_identity_survives_desired_manifest_change": True,
        "single_instance_lock": True,
        "destructive_process_dedupe": False,
        "durable_task_state_restore": True,
        "periodic_restart_trigger": False,
        "persistent_foreground_supervisor": True,
    }, indent=2))


if __name__ == "__main__":
    main()
