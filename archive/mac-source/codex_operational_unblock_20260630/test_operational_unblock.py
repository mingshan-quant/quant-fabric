#!/usr/bin/env python3
import json
import importlib.util
import os
import subprocess
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
PYTHON = os.environ.get("PYTHON", "python3")


def run_guard(root, command):
    env = dict(os.environ)
    env["QF_ROOT"] = str(root)
    return subprocess.run(
        [PYTHON, str(HERE / "append_only_guard.py"), command],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout


def test_rolling_prefix_guard():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ledger = root / "14_ledgers"
        ledger.mkdir(parents=True)
        protected = ledger / "self_audit_actions.jsonl"
        protected.write_text(
            json.dumps({"event": "one"}) + "\n", encoding="utf-8"
        )
        assert "Snapshot saved" in run_guard(root, "snapshot")
        with protected.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": "two"}) + "\n")
        assert "rolling snapshot advanced" in run_guard(root, "check")
        data = protected.read_bytes()
        protected.write_bytes(b"X" + data[1:])
        output = run_guard(root, "check")
        assert "APPEND_ONLY_PREFIX_MODIFIED" in output


def test_pool_health_is_latest_state_and_append_only():
    spec = importlib.util.spec_from_file_location(
        "pool_health_clean", HERE / "pool_health_clean.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        module.TASKS_PATH = str(root / "tasks.jsonl")
        module.RESULTS_PATH = str(root / "results.jsonl")
        module.ACTIONS_PATH = str(root / "self_audit_actions.jsonl")
        module.STATE_PATH = str(root / "pool_health_state.json")
        module.BACKUP_PATH = str(root / "tasks.jsonl.bak")
        module.run_reliable_bridges = lambda now: {"alerts": []}
        module.archive_legacy_02_tasks = lambda now: {"archived": 0}
        rows = []
        for index in range(12):
            rows.append({
                "task_id": f"low-{index}",
                "task_type": "retry_probe" if index == 0 else "maintenance",
                "status": "pending",
                "priority": 10,
                "created_at": "2026-01-01T00:00:00+00:00",
            })
        rows.append({
            "task_id": "hot",
            "task_type": "freqtrade_min_backtest",
            "status": "pending",
            "priority": 98,
            "created_at": "2026-01-01T00:00:00+00:00",
        })
        rows.append({
            "task_id": "finished",
            "task_type": "maintenance",
            "status": "pending",
            "priority": 1,
            "created_at": "2026-01-01T00:00:00+00:00",
        })
        rows.append({
            "task_id": "finished",
            "task_type": "maintenance",
            "status": "completed",
            "priority": 1,
            "timestamp": "2026-06-30T00:00:00+00:00",
        })
        rows.append({
            "task_id": "truth-backed-running",
            "task_type": "strategy_audit",
            "status": "running",
            "priority": 20,
            "timestamp": "2026-06-30T00:00:00+00:00",
        })
        Path(module.TASKS_PATH).write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )
        Path(module.RESULTS_PATH).write_text(
            json.dumps({
                "task_id": "truth-backed-running",
                "node_id": "local-01",
                "status": "success",
                "timestamp": "2026-06-30T00:10:00+00:00",
            }) + "\n",
            encoding="utf-8",
        )
        prefix = Path(module.TASKS_PATH).read_bytes()
        module.main()
        after = Path(module.TASKS_PATH).read_bytes()
        assert after.startswith(prefix)
        latest = module.latest_by_task(module.read_jsonl(module.TASKS_PATH))
        assert latest["hot"]["status"] == "pending"
        assert latest["finished"]["status"] == "completed"
        assert latest["truth-backed-running"]["status"] == "completed"
        assert all(latest[f"low-{index}"]["status"] == "archived" for index in range(12))


def test_exit_cost_failure_attribution():
    spec = importlib.util.spec_from_file_location(
        "matrix_absorber", HERE / "evidence_index_parameter_matrix_absorber.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    structured = {
        "cost_failure_reason": "",
        "exit_reason_stdout_tag_stats": {
            "roi": {"profit_abs": "12.0"},
            "ema_only_sell_rsi_76": {"profit_abs": "-20.0"},
        },
    }
    assert module.derive_cost_failure_reason(
        structured, -10.0, 2.0
    ) == "exit_signal_loss_dominant"
    assert module.derive_cost_failure_reason(
        structured, -1.0, 2.0
    ) == "fee_wall_dominant"


if __name__ == "__main__":
    test_rolling_prefix_guard()
    test_pool_health_is_latest_state_and_append_only()
    test_exit_cost_failure_attribution()
    print("operational_unblock_tests=PASS")
