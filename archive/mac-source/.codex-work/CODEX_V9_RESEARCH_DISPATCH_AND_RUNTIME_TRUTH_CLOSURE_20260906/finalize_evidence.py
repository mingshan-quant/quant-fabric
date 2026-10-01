#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pathlib
import py_compile
import re
import subprocess
import tempfile
from datetime import datetime, timezone


ROOT = pathlib.Path("/opt/quant-fabric")
DELIVERY = ROOT / "04_reports" / "CODEX_V9_RESEARCH_DISPATCH_AND_RUNTIME_TRUTH_CLOSURE_20260906"
TESTS = DELIVERY / "tests"
PREIMAGE = DELIVERY / "preimage"
TASK_ID = "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260906-022921"
CANDIDATE_ID = "btc_positioning_flow_confirmation_positioning_confirmed_continuation_1888c4d2f7_v2"


def read_json(path: pathlib.Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl(path: pathlib.Path) -> list[dict]:
    rows = []
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                rows.append(value)
    except OSError:
        pass
    return rows


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value))


def main() -> None:
    TESTS.mkdir(parents=True, exist_ok=True)

    lock_path = pathlib.Path("/run/lock/quant-fabric-research-observer.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        contender = subprocess.run(
            [
                "python3",
                "-c",
                (
                    "import fcntl,pathlib,sys;"
                    "f=pathlib.Path(sys.argv[1]).open('a+');"
                    "\ntry: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB); sys.exit(0)"
                    "\nexcept BlockingIOError: sys.exit(73)"
                ),
                str(lock_path),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        lock_result = {
            "lock_path": str(lock_path),
            "contender_returncode": contender.returncode,
            "duplicate_observer_blocked": contender.returncode == 73,
        }

    task_rows = [row for row in read_jsonl(ROOT / "14_ledgers" / "tasks.jsonl") if row.get("task_id") == TASK_ID]
    task_definition = next((row for row in task_rows if isinstance(row.get("params"), dict)), {})
    task_params = task_definition.get("params") or {}
    latest_node = read_json(ROOT / "14_ledgers" / "latest_node_state.json")
    node = (latest_node.get("workers") or {}).get("local-01") or {}
    required_version = str(task_params.get("required_worker_version") or "V1.1.23.39")
    actual_version = str(node.get("worker_version") or "")
    required_caps = set(
        task_params.get("required_worker_capabilities")
        or (task_params.get("data_requirements") or {}).get("required_worker_capabilities")
        or []
    )
    actual_caps = set(node.get("capabilities") or node.get("worker_capabilities") or [])
    if not actual_caps:
        actual_caps = set((node.get("runtime") or {}).get("capabilities") or [])
    worker_gate = {
        "node_id": "local-01",
        "actual_worker_version": actual_version,
        "required_worker_version": required_version,
        "version_match": bool(actual_version) and version_tuple(actual_version) >= version_tuple(required_version),
        "required_capabilities": sorted(required_caps),
        "missing_capabilities": sorted(required_caps - actual_caps),
        "capability_match": not (required_caps - actual_caps),
        "runtime_instance_id": node.get("runtime_instance_id"),
        "startup_owner": node.get("startup_owner"),
    }

    result_rows = [row for row in read_jsonl(ROOT / "14_ledgers" / "results.jsonl") if row.get("task_id") == TASK_ID]
    evidence_rows = [
        row
        for row in read_jsonl(ROOT / "14_ledgers" / "evidence_index.jsonl")
        if row.get("task_id") == TASK_ID or row.get("source_task_id") == TASK_ID
    ]
    economic_rows = [
        row
        for row in read_jsonl(ROOT / "14_ledgers" / "structured_backtest_results.jsonl")
        if row.get("task_id") == TASK_ID or row.get("source_task_id") == TASK_ID
    ]
    created = [row for row in task_rows if row.get("event") in {"task_created", "task_lifecycle"} and row.get("created_at")]
    unique_created = {str(row.get("created_at")) for row in created}
    terminal = [row for row in task_rows if row.get("completed_at")]
    result = result_rows[-1] if result_rows else {}
    details = result.get("details") or {}
    structured = details.get("structured_backtest_result") or {}
    economic = next((row for row in reversed(economic_rows) if row.get("verdict")), economic_rows[-1] if economic_rows else {})
    idempotency = {
        "task_id": TASK_ID,
        "candidate_id": CANDIDATE_ID,
        "task_lifecycle_row_count": len(task_rows),
        "unique_task_creation_count": len(unique_created),
        "terminal_count": len(terminal),
        "result_count": len(result_rows),
        "evidence_index_count": len(evidence_rows),
        "structured_economic_result_count": len(economic_rows),
        "single_task_id_has_one_creation_event": len(unique_created) == 1,
        "single_terminal_result": len(result_rows) == 1,
        "economic_summary": {
            "verdict": economic.get("verdict"),
            "verified_positive": economic.get("verified_positive"),
            "experiment_type": economic.get("experiment_type"),
            "independent_mechanism_increment": (economic.get("research_identity_v7") or {}).get("independent_mechanism_increment"),
            "total_trades": structured.get("total_trades", details.get("total_trades")),
            "profit_factor": structured.get("profit_factor", details.get("profit_factor")),
            "profit_total_abs": structured.get("profit_total_abs", details.get("profit_total_abs")),
        },
    }

    restored = []
    with tempfile.TemporaryDirectory(prefix="qf-dispatch-rollback-") as temp_dir:
        destination = pathlib.Path(temp_dir)
        for source in sorted(PREIMAGE.glob("*.py")):
            target = destination / source.name
            target.write_bytes(source.read_bytes())
            py_compile.compile(str(target), doraise=True)
            restored.append({"name": source.name, "sha256": sha256(target), "compile": "PASS"})
    rollback = {
        "mode": "isolated_restore_no_live_swap",
        "reason_live_swap_not_run": "completed production evidence chain must not be disturbed for a destructive demonstration",
        "preimages_restored_and_compiled": restored,
        "new_file_on_rollback": "remove /opt/quant-fabric/10_scripts/research_lifecycle_truth.py",
        "status": "PASS",
    }

    daily = ROOT / "04_reports" / "v9_daily_acceptance_20260906.json"
    payload = {
        "schema_version": "codex_dispatch_final_regression_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "task_id": "CODEX_V9_RESEARCH_DISPATCH_AND_RUNTIME_TRUTH_CLOSURE_20260906",
        "lock_test": lock_result,
        "worker_gate": worker_gate,
        "idempotency_and_result": idempotency,
        "rollback_test": rollback,
        "historical_daily_acceptance": {
            "path": str(daily),
            "sha256": sha256(daily),
            "expected_unchanged_sha256": "714b57b2ed44c3f9158f4c43d59a2a9ed89cc8b9d0b9d70476206027ed92e8de",
            "unchanged": sha256(daily) == "714b57b2ed44c3f9158f4c43d59a2a9ed89cc8b9d0b9d70476206027ed92e8de",
        },
    }
    output = TESTS / "final_regression.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
