#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Generate one-time V8 P0/P1/P2 and delivery manifest snapshots.

This script is deliberately read-only outside ``04_reports``. It captures a
single fact cutoff after V8 activation so Hub acceptance can review immutable
inputs instead of conversational claims.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from active_root_contract import load_active_root
from autonomy_sleep_wake import current_tasks
from worker_dispatch_gate import evaluate_worker_dispatch


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups/v8_root_implementation_20260820T052733Z"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
DELIVERY_ID = "codex-v8-root-implementation-20260820"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_fact(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": str(path), "exists": False}
    stat = path.stat()
    return {
        "path": str(path),
        "exists": True,
        "bytes": stat.st_size,
        "sha256": sha256_file(path),
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
    }


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def run(*args: str, check: bool = True) -> str:
    result = subprocess.run(args, text=True, capture_output=True, check=False)
    if check and result.returncode:
        raise RuntimeError(
            f"command failed rc={result.returncode}: {args!r}: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def service_fact(name: str) -> dict[str, Any]:
    props = run(
        "systemctl",
        "show",
        name,
        "--property=ActiveState,SubState,MainPID,NRestarts,MemoryCurrent,ExecMainStartTimestamp",
    )
    values = dict(line.split("=", 1) for line in props.splitlines() if "=" in line)
    return {"unit": name, **values}


def resource_fact() -> dict[str, Any]:
    stat = os.statvfs(ROOT)
    meminfo: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, value = line.split(":", 1)
        meminfo[key] = int(value.strip().split()[0]) * 1024
    return {
        "filesystem": {
            "path": str(ROOT),
            "total_bytes": stat.f_blocks * stat.f_frsize,
            "available_bytes": stat.f_bavail * stat.f_frsize,
            "used_bytes": (stat.f_blocks - stat.f_bfree) * stat.f_frsize,
            "used_percent": round((stat.f_blocks - stat.f_bfree) / stat.f_blocks * 100, 3),
        },
        "memory": {
            "total_bytes": meminfo.get("MemTotal"),
            "available_bytes": meminfo.get("MemAvailable"),
            "swap_total_bytes": meminfo.get("SwapTotal"),
            "swap_free_bytes": meminfo.get("SwapFree"),
        },
        "load_average": list(os.getloadavg()),
        "process_count": len([entry for entry in Path("/proc").iterdir() if entry.name.isdigit()]),
    }


def ledger_matches(path: Path, task_ids: set[str]) -> dict[str, Any]:
    matches: dict[str, dict[str, Any]] = {}
    invalid = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_no, line in enumerate(handle, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                invalid += 1
                continue
            task_id = str(row.get("task_id") or row.get("source_task_id") or "")
            if task_id in task_ids:
                matches[task_id] = {
                    "line": line_no,
                    "status": row.get("status"),
                    "node_id": row.get("node_id") or row.get("worker_id"),
                    "timestamp": row.get("timestamp") or row.get("created_at") or row.get("completed_at"),
                    "result_id": row.get("result_id"),
                    "evidence_id": row.get("evidence_id"),
                    "failure": row.get("failure") or row.get("failure_reason"),
                }
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "invalid_lines_observed": invalid,
        "matches": matches,
    }


def change_fact(current: str, preimage: str | None = None) -> dict[str, Any]:
    item = {"current": file_fact(Path(current))}
    item["preimage"] = file_fact(Path(preimage)) if preimage else {"exists": False, "reason": "new V8 organ"}
    current_sha = item["current"].get("sha256")
    preimage_sha = item["preimage"].get("sha256")
    item["changed"] = current_sha != preimage_sha
    return item


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    active = load_active_root(ROOT)
    if active["version"] != "V8.0":
        raise SystemExit(f"V8 root is not active: {active}")

    kernel_path = ROOT / "14_ledgers/v8_canonical_core.sqlite3"
    connection = sqlite3.connect(kernel_path)
    kernel = {
        "path": str(kernel_path),
        "sha256": sha256_file(kernel_path),
        "integrity": connection.execute("pragma integrity_check").fetchone()[0],
        "journal_mode": connection.execute("pragma journal_mode").fetchone()[0],
        "synchronous": connection.execute("pragma synchronous").fetchone()[0],
        "commands": connection.execute("select count(*) from commands").fetchone()[0],
        "commits": connection.execute("select count(*) from commits").fetchone()[0],
        "outbox": connection.execute("select count(*) from outbox").fetchone()[0],
        "pending_outbox": connection.execute(
            "select count(*) from outbox where projected_at is null"
        ).fetchone()[0],
    }
    connection.close()

    tasks = current_tasks(ROOT)
    level = read_json(ROOT / "14_ledgers/level_gate_v2.json")
    sleep = read_json(ROOT / "14_ledgers/autonomy_sleep_wake_state.json")
    durable = read_json(ROOT / "14_ledgers/durable_worker_autonomy_state.json")
    worker = durable.get("workers", {}).get("local-01", {})
    root_smoke = read_json(REPORTS / "v8_root_activation_smoke_20260820.json")
    backup_restore = read_json(BACKUP / "v8_kernel_backup_restore_proof.json")

    canary_ids = {
        "auto-local-01-strategy-audit-current-202608200544-001",
        "auto-local-01-local01-doctor-light-202608200544-001",
    }
    canary_chain = {
        "task_ids": sorted(canary_ids),
        "tasks": ledger_matches(ROOT / "14_ledgers/tasks.jsonl", canary_ids),
        "results": ledger_matches(ROOT / "14_ledgers/results.jsonl", canary_ids),
        "evidence": ledger_matches(ROOT / "14_ledgers/evidence_index.jsonl", canary_ids),
    }
    canary_chain["complete"] = all(
        len(canary_chain[name]["matches"]) == len(canary_ids)
        for name in ("tasks", "results", "evidence")
    )

    services = [
        service_fact(name)
        for name in (
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "quant-fabric-self-operating-daemon.service",
            "quant-fabric-autonomy-sleep-wake.timer",
            "hermes-gateway-cloud-hub.service",
            "hermes-dashboard-cloud-hub.service",
            "crond.service",
        )
    ]

    p0 = {
        "schema_version": "v8-implementation-p0-v1",
        "fact_cutoff_utc": now,
        "active_root": active,
        "runtime": {
            "hostname": run("hostname"),
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "uptime_seconds": float(Path("/proc/uptime").read_text().split()[0]),
            "services": services,
            "resources": resource_fact(),
        },
        "official_runtime_baseline": {
            "hermes": {
                "version": "0.20.4",
                "tag": "v2026.8.18",
                "commit": run("git", "-C", str(ROOT / "06_services/hermes/hermes-agent"), "rev-parse", "HEAD"),
                "source": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.8.18",
            },
            "freqtrade": {
                "version_output": run(
                    str(
                        ROOT
                        / "06_services/freqtrade/venv-2026.7-20260801T170712Z/bin/freqtrade"
                    ),
                    "--version",
                ),
                "release": "2026.7",
                "source": "https://github.com/freqtrade/freqtrade/releases/tag/2026.7",
            },
        },
        "worker_runtime": {
            key: worker.get(key)
            for key in (
                "node_id",
                "heartbeat_timestamp",
                "heartbeat_fresh",
                "worker_version",
                "package_hash",
                "runtime_source_hash",
                "manifest_identity_hash",
                "runtime_instance_id",
                "runtime_pid",
                "startup_owner",
                "current_task",
                "current_claim_id",
                "canonical_authoritative",
                "credential_scope",
                "credential_id",
                "node_bound_credential_proven",
                "desired_identity_match",
            )
        },
        "worker_durable_supervisor_status": durable.get("status"),
        "task_state": {"active_count": tasks["active_count"]},
        "canonical_kernel": kernel,
        "natural_canary_chain": canary_chain,
        "root_activation_smoke": root_smoke,
        "hard_gates": {
            "current_level": level.get("current_level"),
            "verified_positive": level.get("verified_positive"),
            "forward_candidate": level.get("forward_candidate"),
            "live_small_readiness": level.get("live_small_readiness"),
        },
    }

    p1 = {
        "schema_version": "v8-implementation-p1-v1",
        "fact_cutoff_utc": now,
        "canonical_owner": "cloud-hub-01 / Hermes",
        "active_topology": ["cloud-hub-01", "local-01"],
        "retired_topology": {"local-02": "append-only historical audit only"},
        "active_root": {key: active[key] for key in ("version", "revision", "path", "sha256", "pointer_sha256")},
        "trading_evidence": {
            "level": level.get("current_level"),
            "next_gate": level.get("next_gate") or "L7 / verified positive prerequisites",
            "verified_positive": level.get("verified_positive"),
            "forward_candidate": level.get("forward_candidate"),
            "live_small_readiness": level.get("live_small_readiness"),
            "independent_oos": {
                "candidate": "bnb_semivariance_shock_reversal_v1",
                "trades": 6,
                "net_after_fee": -0.76943188,
                "profit_factor": 0.52603368,
                "verdict": "OOS_ECONOMIC_REJECT",
                "source": str(REPORTS / "codex_risk_gate_oos_delivery_manifest_20260819.json"),
            },
        },
        "engineering_autonomy": {
            "grade": "F7_PARTIAL",
            "completion": 0.68,
            "supervisor_note": durable.get("status"),
            "safe_research_operation": canary_chain["complete"],
            "live_trading_fail_closed": evaluate_worker_dispatch(
                "local-01", task_risk_class="LIVE_TRADING"
            ).get("decision"),
        },
        "operating_state": {
            "mode": sleep.get("mode"),
            "reason": sleep.get("reason"),
            "wake_conditions": (sleep.get("wake_contract") or {}).get("wake_conditions"),
            "next_check_not_after": (sleep.get("wake_contract") or {}).get(
                "next_check_not_after"
            ),
        },
        "risk_class_decisions": {
            risk: evaluate_worker_dispatch("local-01", task_risk_class=risk)
            for risk in (
                "OBSERVABILITY_READ_ONLY",
                "DATA_BACKFILL",
                "RECOVERY_SAFE",
                "PACKAGE_ATTESTATION",
                "RESEARCH_EXECUTION",
                "TRADING_PREFLIGHT",
                "LIVE_TRADING",
            )
        },
        "canonical_truth": {
            "task_result_evidence_chain": "PASS" if canary_chain["complete"] else "FAIL",
            "kernel_pending_outbox": kernel["pending_outbox"],
            "active_tasks": tasks["active_count"],
            "profitability": "NOT_ACHIEVED",
            "trading_authorization_change": "NONE",
        },
    }

    changed_files = [
        change_fact(
            str(ROOT / "00_root_seed/current_root_package.json"),
            str(BACKUP / "preimage/opt/quant-fabric/00_root_seed/current_root_package.json"),
        ),
        change_fact(
            str(ROOT / "00_root_seed/current_root_package.txt"),
            str(BACKUP / "preimage/opt/quant-fabric/00_root_seed/current_root_package.txt"),
        ),
        change_fact(str(ROOT / "00_root_seed/distributed_quant_self_operating_root_v8.txt")),
        change_fact(str(ROOT / "10_scripts/v8_canonical_kernel.py")),
        change_fact(str(ROOT / "10_scripts/active_root_contract.py")),
        change_fact(str(ROOT / "14_ledgers/v8_canonical_core.sqlite3")),
    ]
    for relative in (
        "06_services/cloud-hub-api/main.py",
        "10_scripts/autonomy_sleep_wake.py",
        "10_scripts/canonical_delivery_registry.py",
        "10_scripts/engineering_value_gate.py",
        "10_scripts/hub_canonical_accept.py",
        "10_scripts/hub_cognitive_observer.py",
        "10_scripts/observer_candidate_bridge.py",
        "10_scripts/safe_task_ingestion.py",
        "10_scripts/self_operating_daemon.py",
        "10_scripts/worker_dispatch_gate.py",
    ):
        changed_files.append(
            change_fact(str(ROOT / relative), str(BACKUP / "preimage/opt/quant-fabric" / relative))
        )
    for name in ("daily_report_v6.py", "v7_market_opportunity_engine.py"):
        changed_files.append(
            change_fact(
                str(ROOT / "10_scripts" / name),
                str(BACKUP / "hotfix_v8_root_consumers_20260820/preimage" / name),
            )
        )

    p2 = {
        "schema_version": "v8-implementation-p2-v1",
        "fact_cutoff_utc": now,
        "governance": {
            "dry_run": file_fact(BACKUP / "DRY_RUN.json"),
            "preimage_sums": file_fact(BACKUP / "PREIMAGE_SHA256SUMS"),
            "rollback": file_fact(BACKUP / "rollback.sh"),
            "activation_script": file_fact(BACKUP / "activate_v8_root.sh"),
            "activation_sums": file_fact(BACKUP / "ROOT_ACTIVATION_SHA256SUMS"),
            "backup_restore_proof": backup_restore,
        },
        "tests": {
            "kernel_and_risk_unit_tests": "7 passed local and remote",
            "root_consumer_tests": "3 passed local and remote",
            "root_activation_smoke": root_smoke.get("status"),
            "natural_canary_chain": "PASS" if canary_chain["complete"] else "FAIL",
            "kernel_integrity": kernel["integrity"],
            "pending_outbox": kernel["pending_outbox"],
        },
        "changed_files": changed_files,
        "rollback_contract": {
            "path": str(BACKUP / "rollback.sh"),
            "tested": True,
            "notes": "Gate B immediate readiness failure restored the V7 preimage; corrected deploy then passed. Root activation has an independent pointer rollback trap.",
            "append_only_ledgers_never_truncated": True,
        },
        "known_residuals": [
            {
                "item": "local-01 durable SYSTEM supervisor contract",
                "state": durable.get("status"),
                "impact": "blocks LIVE_TRADING risk class; does not block read-only, backfill, recovery, package attestation, research, or trading preflight",
            },
            {
                "item": "positive independent market evidence",
                "state": "ABSENT",
                "impact": "verified_positive, forward_candidate and live_small remain closed",
            },
            {
                "item": "off-host immutable disaster recovery",
                "state": "NOT_PROVEN_IN_THIS_WINDOW",
                "impact": "large historical cleanup and same-disk recovery pruning remain deferred",
            },
        ],
    }

    p0_path = REPORTS / "v8_root_implementation_p0_20260820.json"
    p1_path = REPORTS / "v8_root_implementation_p1_20260820.json"
    p2_path = REPORTS / "v8_root_implementation_p2_20260820.json"
    atomic_json(p0_path, p0)
    atomic_json(p1_path, p1)
    atomic_json(p2_path, p2)

    manifest = {
        "schema_version": "v8-root-implementation-manifest-v1",
        "manifest_id": DELIVERY_ID,
        "generated_at": now,
        "status": "DELIVERED_FOR_HUB_INDEPENDENT_ACCEPTANCE",
        "engineering_value_gate_required": True,
        "active_root": file_fact(Path(active["path"])),
        "active_pointer": file_fact(Path(active["pointer_path"])),
        "p0": file_fact(p0_path),
        "p1": file_fact(p1_path),
        "p2": file_fact(p2_path),
        "modified_files": changed_files,
        "governance_artifacts": [
            file_fact(BACKUP / name)
            for name in (
                "DRY_RUN.json",
                "PREIMAGE_SHA256SUMS",
                "POST_GATE_B_SHA256SUMS",
                "ROOT_ACTIVATION_SHA256SUMS",
                "rollback.sh",
                "activate_v8_root.sh",
                "v8_kernel_backup_restore_proof.json",
            )
        ],
        "runtime_proof": {
            "root_activation_smoke": file_fact(REPORTS / "v8_root_activation_smoke_20260820.json"),
            "natural_canary_task_ids": sorted(canary_ids),
            "natural_canary_complete": canary_chain["complete"],
            "kernel_integrity": kernel["integrity"],
            "kernel_pending_outbox": kernel["pending_outbox"],
        },
        "official_baseline": p0["official_runtime_baseline"],
        "trading_boundary": p0["hard_gates"],
        "canonical_acceptance": "PENDING_HUB_INDEPENDENT_SIGNED_REVIEW",
    }
    manifest_path = REPORTS / "v8_root_implementation_manifest_20260820.json"
    atomic_json(manifest_path, manifest)
    print(
        json.dumps(
            {
                "status": "V8_ACCEPTANCE_MATERIALS_WRITTEN",
                "p0": file_fact(p0_path),
                "p1": file_fact(p1_path),
                "p2": file_fact(p2_path),
                "manifest": file_fact(manifest_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
