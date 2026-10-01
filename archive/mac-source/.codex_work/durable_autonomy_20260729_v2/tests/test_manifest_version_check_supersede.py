#!/usr/bin/env python3
import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/manifest_version_check.py"


def main():
    spec = importlib.util.spec_from_file_location("manifest_version_check", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as temporary:
        ledger = Path(temporary) / "tasks.jsonl"
        module.TASKS_14 = str(ledger)
        desired_hash = "f" * 64
        states = {
            "old-pending": {
                "task_id": "old-pending",
                "task_type": "worker_self_update",
                "target_node": "local-01",
                "status": "pending",
                "params": {"target_version": "V1.1.23.42", "package_sha256": "a" * 64},
            },
            "old-activation": {
                "task_id": "old-activation",
                "task_type": "worker_self_update",
                "target_node": "local-01",
                "status": "pending_activation",
                "activation_target_version": "1.1.23.43",
                "params": {"package_sha256": "b" * 64},
            },
            "desired-pending": {
                "task_id": "desired-pending",
                "task_type": "worker_self_update",
                "target_node": "local-01",
                "status": "pending",
                "params": {"target_version": "V1.1.23.45", "package_sha256": desired_hash},
            },
        }
        superseded = module.supersede_obsolete_update_tasks(
            states,
            "local-01",
            "V1.1.23.45",
            desired_hash,
            "2026-07-28T20:40:00+00:00",
        )
        assert superseded == ["old-pending", "old-activation"], superseded
        assert states["old-pending"]["status"] == "superseded"
        assert states["old-activation"]["status"] == "superseded"
        assert states["desired-pending"]["status"] == "pending"
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        assert len(rows) == 2
        assert all(row["append_only_correction"] is True for row in rows)
        assert all(row["supersede_reason"] == "desired_worker_identity_changed" for row in rows)

        task_id, active_id, _, reason = module.retry_task_identity(
            "activation-base",
            {
                "activation-base": {
                    "task_id": "activation-base",
                    "status": "pending_activation",
                }
            },
        )
        assert task_id == "" and active_id == "activation-base" and reason == "active"

    print(json.dumps({
        "status": "PASS",
        "obsolete_active_updates_superseded": 2,
        "desired_update_preserved": True,
        "append_only_history_preserved": True,
    }, indent=2))


if __name__ == "__main__":
    main()
