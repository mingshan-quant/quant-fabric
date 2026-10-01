#!/usr/bin/env python3
"""Collect a bounded, read-only final audit for the 2026-07-28 delivery."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
DELIVERY = ROOT / "08_backups/CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z"
TASK_ID = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260728-163032"
CANONICAL_EXECUTION_ID = (
    "00c392b9c74e806ac3a395d0b02d7af04ddefacc089d35f558b997fd77a2edaf"
)
EVIDENCE = ROOT / (
    "03_evidence/inbox/"
    "2026-07-28T16-32-02_local-02_5e40311becfa_"
    "freqtrade_min_backtest_local-02_20260728T163159Z.json"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def iter_jsonl(path: Path):
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    yield line_number, value
    except OSError:
        return


def task_snapshot() -> dict[str, Any]:
    latest: dict[str, dict[str, Any]] = {}
    target_events = []
    for line_number, row in iter_jsonl(ROOT / "14_ledgers/tasks.jsonl"):
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        latest[task_id] = row
        if task_id == TASK_ID:
            target_events.append({"line": line_number, "status": row.get("status")})
    statuses = Counter(str(row.get("status") or "unknown").lower() for row in latest.values())
    return {
        "unique_task_count": len(latest),
        "status_counts": dict(sorted(statuses.items())),
        "target_task_lifecycle_event_count": len(target_events),
        "target_task_events": target_events,
        "target_task_final_status": (latest.get(TASK_ID) or {}).get("status"),
        "target_task_target_node": (latest.get(TASK_ID) or {}).get("target_node"),
        "active_count": sum(statuses[name] for name in ("pending", "claimed", "running")),
    }


def matching_rows(path: Path) -> dict[str, int]:
    task_matches = 0
    canonical_matches = 0
    for _, row in iter_jsonl(path):
        encoded = json.dumps(row, ensure_ascii=False, sort_keys=True)
        task_matches += int(TASK_ID in encoded)
        canonical_matches += int(CANONICAL_EXECUTION_ID in encoded)
    return {
        "task_id_rows": task_matches,
        "canonical_execution_id_rows": canonical_matches,
    }


def parse_iso(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def worker_snapshot() -> dict[str, Any]:
    state = read_json(ROOT / "14_ledgers/latest_node_state.json")
    now = datetime.now(timezone.utc)
    workers = {}
    for node_id in ("local-01", "local-02"):
        row = (state.get("workers") or {}).get(node_id) or {}
        timestamp = parse_iso(row.get("last_seen") or row.get("timestamp"))
        age_seconds = (now - timestamp).total_seconds() if timestamp else None
        workers[node_id] = {
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "last_seen": row.get("last_seen") or row.get("timestamp"),
            "heartbeat_age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
            "heartbeat_fresh_180s": bool(age_seconds is not None and age_seconds <= 180),
            "current_task": row.get("current_task"),
            "capability_count": len(row.get("capabilities") or []),
        }
    return workers


def service_snapshot() -> dict[str, str]:
    result = {}
    for service in (
        "cloud-hub-api.service",
        "quant-fabric-self-operating-daemon.service",
        "hermes-gateway-cloud-hub.service",
        "crond.service",
    ):
        completed = subprocess.run(
            ["systemctl", "is-active", service],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        result[service] = completed.stdout.strip()
    return result


def mem_available_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return None


def hash_inventory() -> dict[str, Any]:
    paths = [
        ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt",
        ROOT / "09_configs/schemas/research_mechanism_registry_v1.json",
        ROOT / "10_scripts/research_opportunity_compiler.py",
        ROOT / "10_scripts/strategy_family_proposer.py",
        ROOT / "10_scripts/strategy_research_frontend.py",
        ROOT / "10_scripts/strategy_family_candidate_engine.py",
        ROOT / "10_scripts/observer_candidate_bridge.py",
        ROOT / "10_scripts/hypothesis_execution_gate.py",
        ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py",
        ROOT / "10_scripts/research_identity_v7.py",
        ROOT / "10_scripts/daily_report_v6.py",
        ROOT / "10_scripts/hub_cognitive_observer.py",
        ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
        ROOT / "11_packages/local-worker-client_windows_v1.zip",
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
        ROOT / (
            "11_packages/strategy_family_candidates/"
            "BNBPositioningFlowConfirmationPositioningConfirmedContinuation1888C4D2F7V2.py"
        ),
        ROOT / (
            "11_packages/strategy_family_candidates/"
            "bnb_positioning_flow_confirmation_positioning_confirmed_continuation_"
            "1888c4d2f7_v2.contract.json"
        ),
        EVIDENCE,
    ]
    return {
        str(path): {
            "sha256": sha256_file(path),
            "size": path.stat().st_size,
        }
        for path in paths
        if path.is_file()
    }


def main() -> int:
    compiler = read_json(ROOT / "14_ledgers/research_opportunity_compiler_state.json")
    level = read_json(ROOT / "14_ledgers/level_gate_v2.json")
    evidence = read_json(EVIDENCE)
    factory = read_json(ROOT / "14_ledgers/bnb_factory_state.json")
    integrity = read_json(ROOT / "04_reports/jsonl_incremental_integrity_latest.json")
    disk = shutil.disk_usage(ROOT)
    payload = {
        "schema_version": "codex_open_research_frontier_final_audit_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "delivery_id": "CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z",
        "active_root": read_json(ROOT / "00_root_seed/current_root_package.json"),
        "active_root_sha256": sha256_file(
            ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
        ),
        "services": service_snapshot(),
        "resources": {
            "load_average": [round(value, 3) for value in os.getloadavg()],
            "cpu_count": os.cpu_count(),
            "mem_available_bytes": mem_available_bytes(),
            "disk_total_bytes": disk.total,
            "disk_used_bytes": disk.used,
            "disk_free_bytes": disk.free,
        },
        "tasks": task_snapshot(),
        "chain_rows": {
            name: matching_rows(path)
            for name, path in {
                "results": ROOT / "14_ledgers/results.jsonl",
                "evidence_index": ROOT / "14_ledgers/evidence_index.jsonl",
                "structured": ROOT / "14_ledgers/structured_backtest_results.jsonl",
                "execution_quality": ROOT / "14_ledgers/execution_quality_ledger.jsonl",
            }.items()
        },
        "compiler": {
            "schema_version": compiler.get("schema_version"),
            "status": compiler.get("status"),
            "reason": compiler.get("reason"),
            "selected_opportunity_ids": compiler.get("selected_opportunity_ids"),
            "card_count": len(compiler.get("cards") or []),
            "state_fingerprint": compiler.get("state_fingerprint"),
        },
        "workers": worker_snapshot(),
        "canary_evidence": {
            "path": str(EVIDENCE),
            "result_status": evidence.get("status"),
            "task_id": evidence.get("task_id"),
            "node_id": evidence.get("node_id"),
            "structured_backtest_result": evidence.get("structured_backtest_result"),
            "strategy_parameter_consumption_proof": evidence.get(
                "strategy_parameter_consumption_proof"
            ),
        },
        "factory": {
            "candidate_id": factory.get("candidate_id"),
            "candidate_stage": factory.get("candidate_stage"),
            "verified_positive": factory.get("verified_positive"),
            "forward_candidate": factory.get("forward_candidate"),
            "live_small": factory.get("live_small"),
        },
        "level_gate": level,
        "integrity": integrity,
        "delivery": {
            "path": str(DELIVERY),
            "preimage_exists": (DELIVERY / "SHA256SUMS.before").is_file(),
            "after_exists": (DELIVERY / "SHA256SUMS.after").is_file(),
            "rollback_exists": (DELIVERY / "rollback_open_research_frontier.sh").is_file(),
            "information_density": read_json(
                DELIVERY / "research_information_density_before_after.json"
            ),
        },
        "hash_inventory": hash_inventory(),
        "authorization": {
            "forward_dry_run_triggered": False,
            "live_small_triggered": False,
            "live_trading_triggered": False,
            "api_key_changed": False,
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
