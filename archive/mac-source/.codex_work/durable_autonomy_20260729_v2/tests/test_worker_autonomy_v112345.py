#!/usr/bin/env python3
import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "work" / "package_v112345"
SOURCE = PACKAGE / "local_worker_client.py"
MANIFEST = ROOT / "work" / "local-worker-client_windows_v1_manifest.v112345.json"


def load_worker_module():
    spec = importlib.util.spec_from_file_location("worker_v112345", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def config(root: Path) -> Path:
    path = root / "worker_config.local-02.json"
    path.write_text(
        json.dumps(
            {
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
        ),
        encoding="utf-8",
    )
    return path


def main():
    module = load_worker_module()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert module.VERSION == "1.1.23.45"
    assert "worker_transactional_supervisor_install_v1123_44" in manifest["capabilities"]
    assert "worker_preexit_host_handoff_v1123_44" in manifest["capabilities"]
    assert "worker_node_local_token_rotation_v1123_45" in manifest["capabilities"]

    with tempfile.TemporaryDirectory() as temporary:
        worker = module.LocalWorker(str(config(Path(temporary))))
        original_platform = module.platform.system
        module.platform.system = lambda: "Windows"
        try:
            worker._run_process = lambda *args, **kwargs: {
                "returncode": 0,
                "stdout": "",
                "stderr": "Register-ScheduledTask: Access denied",
            }
            false_success = worker._ensure_persistent_supervisor_contract()
            assert false_success["status"] == "failed", false_success

            fallback = {
                "schema_version": "worker_supervisor_install_result_v1",
                "status": "USER_STARTUP_FALLBACK",
            }
            worker._run_process = lambda *args, **kwargs: {
                "returncode": 0,
                "stdout": json.dumps(fallback),
                "stderr": "",
            }
            fallback_result = worker._ensure_persistent_supervisor_contract()
            assert fallback_result["status"] == "installed", fallback_result
            assert fallback_result["durability_level"] == "USER_STARTUP_FALLBACK"

            full = dict(fallback, status="SCHEDULED_TASK_FULL")
            worker._run_process = lambda *args, **kwargs: {
                "returncode": 0,
                "stdout": json.dumps(full),
                "stderr": "",
            }
            full_result = worker._ensure_persistent_supervisor_contract()
            assert full_result["durability_level"] == "SCHEDULED_TASK_FULL"
        finally:
            module.platform.system = original_platform

    installer = (PACKAGE / "Install-WorkerHostScheduledTask.ps1").read_text()
    source = SOURCE.read_text()
    recovery = (PACKAGE / "Recover-QuantFabricWorker.ps1").read_text()
    register_at = installer.index("Register-ScheduledTask")
    retire_at = installer.index("Unregister-ScheduledTask", register_at)
    assert register_at < retire_at
    assert "USER_STARTUP_FALLBACK" in installer
    assert "S-1-5-18" in installer
    assert "self_update_handoff.ps1" not in source
    assert "CREATE_NO_WINDOW" in source
    assert "stdin=subprocess.DEVNULL" in source
    assert "Administrator PowerShell is required" in recovery
    assert "ExpectedPackageSha256" in recovery
    assert "Restore-Preimage" in recovery
    assert "QF_RECOVERY_WORKER_API_TOKEN" in recovery
    print(
        json.dumps(
            {
                "status": "PASS",
                "version": module.VERSION,
                "false_success_rejected": True,
                "legacy_retired_only_after_new_owner": True,
                "non_admin_fallback_explicit": True,
                "preexit_host_handoff": True,
                "sha_pinned_admin_recovery": True,
                "node_local_token_rotation": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
